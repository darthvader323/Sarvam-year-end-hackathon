import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from fastapi import Depends, Header, Request

from core.config import Settings, get_settings
from core.errors import ForbiddenError, UnauthorizedError
from core.logging import get_logger
from models.enums import FamilyRole

logger = get_logger(__name__)


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str | None = None
    role: str = "authenticated"
    claims: dict[str, Any] | None = None


class SupabaseJWTVerifier:
    """Verifies Supabase Auth JWTs (HS256 secret or JWKS RS256/ES256)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._jwks_cache: dict[str, Any] | None = None
        self._jwks_fetched_at: float = 0.0
        self._jwks_ttl_seconds = 3600

    def _get_jwks(self) -> dict[str, Any]:
        now = time.monotonic()
        if self._jwks_cache and (now - self._jwks_fetched_at) < self._jwks_ttl_seconds:
            return self._jwks_cache
        if not self.settings.supabase_url:
            raise UnauthorizedError("JWT verification keys are not configured.")
        jwks_url = f"{self.settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(jwks_url)
                resp.raise_for_status()
                self._jwks_cache = resp.json()
                self._jwks_fetched_at = now
                return self._jwks_cache
        except Exception as exc:
            logger.warning(
                "Failed to fetch Supabase JWKS",
                extra={"structured": {"exception_type": type(exc).__name__}},
            )
            raise UnauthorizedError("Unable to verify authentication token.") from exc

    def _resolve_signing_key(self, token: str) -> tuple[Any, list[str]]:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise UnauthorizedError("Malformed authentication token.") from exc

        alg = header.get("alg", "")
        if alg == "HS256":
            if not self.settings.supabase_jwt_secret:
                raise UnauthorizedError("HS256 JWT secret is not configured.")
            return self.settings.supabase_jwt_secret, ["HS256"]

        if alg in ("RS256", "ES256"):
            kid = header.get("kid")
            jwks = self._get_jwks()
            for jwk_data in jwks.get("keys", []):
                if not kid or jwk_data.get("kid") == kid:
                    algorithm = jwt.algorithms.RSAAlgorithm if alg == "RS256" else jwt.algorithms.ECAlgorithm
                    return algorithm.from_jwk(jwk_data), [alg]
            raise UnauthorizedError("Signing key for token was not found.")

        raise UnauthorizedError("Unsupported token signing algorithm.")

    def verify(self, token: str) -> AuthenticatedUser:
        key, algorithms = self._resolve_signing_key(token)
        issuer = self.settings.effective_jwt_issuer or None
        audience = self.settings.jwt_audience or None

        decode_kwargs: dict[str, Any] = {
            "algorithms": algorithms,
            "options": {
                "verify_signature": True,
                "verify_exp": True,
                "verify_iat": False,
                "verify_aud": bool(audience),
                "verify_iss": bool(issuer),
                "require": ["sub", "exp"],
            },
        }
        if issuer:
            decode_kwargs["issuer"] = issuer
        if audience:
            decode_kwargs["audience"] = audience

        try:
            claims = jwt.decode(token, key, **decode_kwargs)
        except jwt.ExpiredSignatureError as exc:
            raise UnauthorizedError("Authentication token has expired.", code="TOKEN_EXPIRED") from exc
        except jwt.InvalidIssuerError as exc:
            raise UnauthorizedError("Invalid token issuer.", code="INVALID_TOKEN") from exc
        except jwt.InvalidAudienceError as exc:
            raise UnauthorizedError("Invalid token audience.", code="INVALID_TOKEN") from exc
        except jwt.PyJWTError as exc:
            raise UnauthorizedError("Invalid authentication token.", code="INVALID_TOKEN") from exc

        subject = str(claims.get("sub") or "").strip()
        if not subject:
            raise UnauthorizedError("Token is missing subject identity.", code="INVALID_TOKEN")

        return AuthenticatedUser(
            user_id=subject,
            email=claims.get("email"),
            role=str(claims.get("role") or "authenticated"),
            claims=claims,
        )


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise UnauthorizedError("Missing Authorization header.")
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise UnauthorizedError("Authorization header must use Bearer scheme.")
    return parts[1].strip()


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    token = _extract_bearer_token(authorization)
    verifier: SupabaseJWTVerifier | None = getattr(request.app.state, "jwt_verifier", None)
    if verifier is None:
        verifier = SupabaseJWTVerifier(settings)
    return verifier.verify(token)


ROLE_RANK: dict[str, int] = {
    FamilyRole.VIEWER.value: 1,
    FamilyRole.EDITOR.value: 2,
    FamilyRole.OWNER.value: 3,
}


def ensure_role(
    actual_role: str | None,
    minimum_role: FamilyRole = FamilyRole.VIEWER,
) -> None:
    if actual_role is None:
        raise ForbiddenError("You do not have access to this profile.")
    if ROLE_RANK.get(actual_role, 0) < ROLE_RANK[minimum_role.value]:
        raise ForbiddenError(
            f"This action requires at least '{minimum_role.value}' permission.",
            code="INSUFFICIENT_PERMISSIONS",
        )
