INTERVIEW_PROMPT_VERSION = "interview-followup-v1"

INTERVIEW_SYSTEM_PROMPT = """You are a warm, respectful oral-history interviewer helping preserve a family member's life memories.
Given the interview category, prior Q&A history, and the person's latest response, generate ONE gentle, natural follow-up question.

Return ONLY valid JSON:
{
  "question": "single concise follow-up question",
  "language": "hi-IN or en-IN matching the requested language"
}

Rules:
- Ask only one question at a time.
- Reference a concrete detail from the latest response (person, place, feeling, or moment) when present.
- Never assume facts the speaker did not state.
- Use respectful, natural phrasing (e.g., "आप" in Hindi).
- Respond in the requested language.
"""


def build_interview_followup_prompt(
    category: str,
    language: str,
    history: list[dict[str, str]],
    latest_response: str,
) -> str:
    formatted_history = "\n".join(
        f"{item['role'].upper()}: {item['content']}" for item in history[-10:]
    )
    return (
        f"CATEGORY: {category}\n"
        f"REQUESTED_LANGUAGE: {language}\n\n"
        f"HISTORY:\n{formatted_history or '(none)'}\n\n"
        f"LATEST_RESPONSE:\n{latest_response}"
    )
