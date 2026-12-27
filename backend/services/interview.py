from __future__ import annotations

import uuid
from typing import Any

from core.errors import BadRequestError
from models.enums import INTERVIEW_CATEGORIES
from prompts.interview import INTERVIEW_SYSTEM_PROMPT, build_interview_followup_prompt
from repositories.base import DataRepository
from services.sarvam_llm import SarvamLLMService


def get_categories() -> list[dict[str, str]]:
    return INTERVIEW_CATEGORIES


def get_starter_question(category_id: str, language: str = "hi-IN") -> str:
    match = next((c for c in INTERVIEW_CATEGORIES if c["id"] == category_id), None)
    if not match:
        raise BadRequestError(
            code="INVALID_INTERVIEW_CATEGORY",
            message=f"Unsupported interview category '{category_id}'.",
            details={"supported_categories": [c["id"] for c in INTERVIEW_CATEGORIES]},
        )
    if language.lower().startswith("hi"):
        return match["starter_question_hi"]
    return match["starter_question_en"]


class InterviewService:
    """Adaptive oral-history interviewer backed by persisted history and Sarvam 105B."""

    def __init__(self, repo: DataRepository, llm: SarvamLLMService) -> None:
        self.repo = repo
        self.llm = llm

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
        starter = get_starter_question(category, language)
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

        # Persist user's latest response in authoritative backend history first
        self.repo.add_interview_message(
            {
                "interview_id": iid,
                "role": "answer",
                "content": latest_response.strip(),
                "language": language,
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
            language=language,
            history=prompt_history,
            latest_response=latest_response.strip(),
        )
        parsed, _ = self.llm.complete_json(
            system_prompt=INTERVIEW_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.4,
            max_tokens=300,
        )
        question_text = str(parsed.get("question") or "").strip()
        if not question_text:
            question_text = (
                "उस पल के बारे में आपको और क्या याद है?"
                if language.lower().startswith("hi")
                else "What else do you remember most vividly about that moment?"
            )

        q_msg = self.repo.add_interview_message(
            {
                "interview_id": iid,
                "role": "question",
                "content": question_text,
                "language": str(parsed.get("language") or language),
                "is_follow_up": True,
                "sequence_number": next_seq + 1,
                "recording_id": None,
            }
        )
        return {
            "question_id": q_msg.get("message_id") or str(uuid.uuid4()),
            "question": q_msg["content"],
            "language": q_msg["language"],
            "category": interview["category"],
            "is_follow_up": True,
        }
