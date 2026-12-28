from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from core.errors import BadRequestError
from core.logging import get_logger
from models.enums import INTERVIEW_CATEGORIES
from prompts.interview import INTERVIEW_SYSTEM_PROMPT, build_interview_followup_prompt
from repositories.base import DataRepository
from services.mayura import MayuraService, detect_language_simple
from services.sarvam_llm import SarvamLLMService

logger = get_logger(__name__)

SUPPORTED_INTERVIEW_LANGUAGES: dict[str, str] = {
    "hi-in": "hi-IN",
    "hi": "hi-IN",
    "en-in": "en-IN",
    "en": "en-IN",
    "bn-in": "bn-IN",
    "bn": "bn-IN",
    "ta-in": "ta-IN",
    "ta": "ta-IN",
    "te-in": "te-IN",
    "te": "te-IN",
    "mr-in": "mr-IN",
    "mr": "mr-IN",
    "gu-in": "gu-IN",
    "gu": "gu-IN",
    "kn-in": "kn-IN",
    "kn": "kn-IN",
    "ml-in": "ml-IN",
    "ml": "ml-IN",
    "pa-in": "pa-IN",
    "pa": "pa-IN",
}


def _canonical_language(raw: str | None) -> str | None:
    if not raw:
        return None
    return SUPPORTED_INTERVIEW_LANGUAGES.get(raw.strip().lower().replace("_", "-"))


# Cache localized starter questions per (category_id, language_code) so Mayura
# is only called once per category/language pair during a server process lifetime.
_localized_starters: dict[tuple[str, str], str] = {}
_translate_pool = ThreadPoolExecutor(max_workers=5, thread_name_prefix="interview-i18n")


def _localize_question(
    category_id: str,
    english_text: str,
    hindi_text: str,
    language: str,
    mayura: MayuraService | None = None,
) -> str:
    lang = (language or "en-IN").strip()
    lower = lang.lower()
    if lower.startswith("hi"):
        return hindi_text
    if lower.startswith("en"):
        return english_text

    cache_key = (category_id, lang)
    cached = _localized_starters.get(cache_key)
    if cached:
        return cached

    if mayura is None or not mayura.settings.sarvam_configured:
        return english_text

    try:
        res = mayura.translate(
            english_text,
            source_language_code="en-IN",
            target_language_code=lang,
        )
        translated = (res.translated_text or "").strip()
        if translated:
            _localized_starters[cache_key] = translated
            return translated
    except Exception as exc:
        logger.warning(
            "Failed to translate interview starter question",
            extra={"structured": {"category": category_id, "language": lang, "error": type(exc).__name__}},
        )
    return english_text


def get_categories(
    language: str | None = None,
    mayura: MayuraService | None = None,
) -> list[dict[str, str]]:
    if not language:
        return [dict(c) for c in INTERVIEW_CATEGORIES]

    lang = language.strip()
    lower = lang.lower()
    if lower.startswith("hi") or lower.startswith("en"):
        return [
            {
                **c,
                "starter_question": c["starter_question_hi"] if lower.startswith("hi") else c["starter_question_en"],
            }
            for c in INTERVIEW_CATEGORIES
        ]

    # Translate uncached categories concurrently so switching languages is fast.
    def _build(cat: dict[str, str]) -> dict[str, str]:
        return {
            **cat,
            "starter_question": _localize_question(
                cat["id"],
                cat["starter_question_en"],
                cat["starter_question_hi"],
                lang,
                mayura,
            ),
        }

    return list(_translate_pool.map(_build, INTERVIEW_CATEGORIES))


def get_starter_question(
    category_id: str,
    language: str = "hi-IN",
    mayura: MayuraService | None = None,
) -> str:
    match = next((c for c in INTERVIEW_CATEGORIES if c["id"] == category_id), None)
    if not match:
        raise BadRequestError(
            code="INVALID_INTERVIEW_CATEGORY",
            message=f"Unsupported interview category '{category_id}'.",
            details={"supported_categories": [c["id"] for c in INTERVIEW_CATEGORIES]},
        )
    return _localize_question(
        match["id"],
        match["starter_question_en"],
        match["starter_question_hi"],
        language,
        mayura,
    )


class InterviewService:
    """Adaptive oral-history interviewer backed by persisted history and Sarvam 105B."""

    def __init__(
        self,
        repo: DataRepository,
        llm: SarvamLLMService,
        mayura: MayuraService | None = None,
    ) -> None:
        self.repo = repo
        self.llm = llm
        self.mayura = mayura

    def start_interview(
        self,
        *,
        profile_id: str,
        category: str,
        language: str,
        created_by: str,
        question: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        # Also rejects an unknown category when the caller brings its own question.
        starter = get_starter_question(category, language, self.mayura)
        starter = (question or "").strip() or starter
        interview = self.repo.create_interview(
            {
                "profile_id": profile_id,
                "category": category,
                "language": language,
                "status": "active",
                "created_by": created_by,
                "completed_at": None,
            }
        )
        question_msg = self.repo.add_interview_message(
            {
                "interview_id": interview["interview_id"],
                "role": "question",
                "content": starter,
                "language": language,
                "is_follow_up": False,
                "sequence_number": 1,
                "recording_id": None,
            }
        )
        return interview, question_msg

    def generate_next_question(
        self,
        *,
        interview: dict[str, Any],
        latest_response: str,
        language: str,
        recording_id: str | None = None,
    ) -> dict[str, Any]:
        iid = interview["interview_id"]
        history = self.repo.list_interview_messages(iid)
        next_seq = (history[-1]["sequence_number"] + 1) if history else 1
        effective_language = (interview.get("language") or language or "en-IN").strip()

        # Persist user's latest response in authoritative backend history first
        self.repo.add_interview_message(
            {
                "interview_id": iid,
                "role": "answer",
                "content": latest_response.strip(),
                "language": effective_language,
                "is_follow_up": False,
                "sequence_number": next_seq,
                "recording_id": recording_id,
            }
        )

        prompt_history = [
            {"role": m["role"], "content": m["content"]}
            for m in history
        ]
        user_prompt = build_interview_followup_prompt(
            category=interview["category"],
            language=effective_language,
            history=prompt_history,
            latest_response=latest_response.strip(),
        )
        parsed, _ = self.llm.complete_json(
            system_prompt=INTERVIEW_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.4,
            max_tokens=300,
        )

        raw_switched = parsed.get("language_switched")
        flagged_switch = raw_switched is True or (
            isinstance(raw_switched, str) and raw_switched.strip().lower() == "true"
        )
        requested_target = _canonical_language(str(parsed.get("language") or ""))
        current_canonical = _canonical_language(effective_language)
        if flagged_switch and requested_target and requested_target != current_canonical:
            next_language = requested_target
            language_switched = True
            self.repo.update_interview(iid, {"language": next_language})
            logger.info(
                "Interview language switched mid-session",
                extra={
                    "structured": {
                        "interview_id": iid,
                        "from_language": effective_language,
                        "to_language": next_language,
                    }
                },
            )
        else:
            next_language = effective_language
            language_switched = False

        question_text = str(parsed.get("question") or "").strip()
        mayura_settings = getattr(self.mayura, "settings", None)
        if (
            question_text
            and language_switched
            and self.mayura is not None
            and (mayura_settings is None or mayura_settings.sarvam_configured)
        ):
            detected_script = detect_language_simple(question_text, default=next_language)
            ambiguous_devanagari = (
                _canonical_language(effective_language) in {"hi-IN", "mr-IN"}
                and next_language in {"hi-IN", "mr-IN"}
            )
            if detected_script != next_language or ambiguous_devanagari:
                try:
                    source_lang = (
                        effective_language
                        if ambiguous_devanagari
                        else (detected_script if detected_script != next_language else "auto")
                    )
                    translated = self.mayura.translate(
                        question_text,
                        source_language_code=source_lang,
                        target_language_code=next_language,
                    )
                    if (translated.translated_text or "").strip():
                        question_text = translated.translated_text.strip()
                except Exception as exc:
                    logger.warning(
                        "Failed to translate switched interview follow-up question",
                        extra={
                            "structured": {
                                "interview_id": iid,
                                "target_language": next_language,
                                "error": type(exc).__name__,
                            }
                        },
                    )
        if not question_text:
            question_text = _localize_question(
                "_fallback_followup",
                "What else do you remember most vividly about that moment?",
                "उस पल के बारे में आपको और क्या याद है?",
                next_language,
                self.mayura,
            )

        q_msg = self.repo.add_interview_message(
            {
                "interview_id": iid,
                "role": "question",
                "content": question_text,
                "language": next_language,
                "is_follow_up": True,
                "sequence_number": next_seq + 1,
                "recording_id": None,
            }
        )
        return {
            "question_id": q_msg.get("message_id") or str(uuid.uuid4()),
            "question": q_msg["content"],
            "language": q_msg["language"],
            "language_switched": language_switched,
            "category": interview["category"],
            "is_follow_up": True,
        }
