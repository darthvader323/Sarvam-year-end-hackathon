"""Hide identity and account numbers before a document's text is stored or sent to a language model."""
from __future__ import annotations

import re

HIDDEN = "[number hidden]"

# \d also matches Devanagari and other Indian digits.
_PATTERNS = [
    re.compile(r"(?<!\d)\d{4}[ \-]?\d{4}[ \-]?\d{4}(?!\d)"),  # Aadhaar
    re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Za-z0-9])"),  # PAN
    re.compile(r"(?<![A-Za-z0-9])[A-Z] ?\d{7}(?![A-Za-z0-9])"),  # passport
    re.compile(r"(?<!\d)(?:\+?91[ \-]?)?\d{5}[ \-]?\d{5}(?!\d)"),  # phone
    re.compile(r"(?<!\d)\d{9,}(?!\d)"),  # bank and other account numbers
]


def hide_numbers(text: str) -> tuple[str, int]:
    """Years and dates are left alone."""
    total = 0
    for pattern in _PATTERNS:
        text, count = pattern.subn(HIDDEN, text)
        total += count
    return text, total
