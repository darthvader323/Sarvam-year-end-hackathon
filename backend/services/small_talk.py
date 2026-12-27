"""Greetings and pleasantries in "Check the facts": answered politely, without searching the memories.

A line counts only when every word in it is small talk, so "how are you related to Ramesh?"
is still treated as a question about their life.
"""

from __future__ import annotations

import re

_WORDS = lambda text: set(text.split())  # noqa: E731

_KINDS = {
    "who": (
        {"who are you", "what are you", "aap kaun ho", "aap kaun hain", "tum kaun ho", "आप कौन हो", "आप कौन हैं", "तुम कौन हो"},
        "I'm an AI assistant for {name}'s memory archive, not {name}. I answer from the memories you have approved.",
        "मैं {name} की यादों के संग्रह का AI सहायक हूँ, {name} नहीं। मैं आपकी स्वीकृत यादों से जवाब देता हूँ।",
    ),
    "well": (
        _WORDS("how are kaise kaisi kaisa haal chal chaal thik theek thikk कैसे कैसी कैसा हाल ठीक"),
        "I'm doing well, thank you for asking. What would you like to know about {name}?",
        "मैं ठीक हूँ, पूछने के लिए धन्यवाद। {name} के बारे में आप क्या जानना चाहेंगे?",
    ),
    "thanks": (
        _WORDS("thank thanks thankyou dhanyavad dhanyavaad shukriya धन्यवाद शुक्रिया"),
        "You're welcome. Ask me anything else about {name}.",
        "आपका स्वागत है। {name} के बारे में और कुछ भी पूछिए।",
    ),
    "bye": (
        _WORDS("bye goodbye alvida अलविदा"),
        "Goodbye. Come back whenever you want to hear about {name}.",
        "अलविदा। {name} के बारे में जानना हो तो फिर आइए।",
    ),
    "hello": (
        _WORDS("hi hii hello hey namaste namaskar pranam morning afternoon evening नमस्ते नमस्कार प्रणाम"),
        "Hello! Ask me anything about {name}'s life.",
        "नमस्ते! {name} के जीवन के बारे में कुछ भी पूछिए।",
    ),
}

# Words that may sit beside the ones above without turning the line into a question.
_FILLER = _WORDS(
    "you i am is s all good fine ok okay doing going today there so very much a the lot well and "
    "aap ap tum ho hain hai hu hoon na to toh hona sab kya ji aur bhi accha acha theek thik "
    "आप तुम हो हैं है ना तो होना सब क्या जी और भी अच्छा"
)


def small_talk_reply(message: str, language: str, name: str) -> str | None:
    """The reply to a line that is only small talk, or None if it asks for something."""
    words = [w for w in re.split(r"[\s,.!?;:'\"\-।…]+", message.lower()) if w]
    if not words or len(words) > 8:
        return None
    line = " ".join(words)
    if line in _KINDS["who"][0]:
        kind = "who"
    else:
        chosen = [k for k, (triggers, _, _) in _KINDS.items() if k != "who" and triggers & set(words)]
        known = _FILLER.union(*(_KINDS[k][0] for k in chosen)) if chosen else set()
        if not chosen or not set(words) <= known:
            return None
        kind = chosen[0]
    _, english, hindi = _KINDS[kind]
    return (hindi if language.lower().startswith("hi") else english).format(name=name)
