import math
from typing import Sequence


def estimate_text_tokens(text: str) -> int:
    clean = str(text or "")
    if not clean:
        return 0

    char_estimate = math.ceil(len(clean) / 3.5)
    word_estimate = math.ceil(len(clean.split()) * 1.3)
    return max(1, max(char_estimate, word_estimate))


def estimate_messages_tokens(messages: Sequence[dict[str, str]]) -> int:
    total = 0
    for message in messages:
        role = str(message.get("role", "user"))
        content = str(message.get("content", ""))
        total += 4 + estimate_text_tokens(role) + estimate_text_tokens(content)
    return total + 2


def trim_text_to_token_limit(text: str, max_tokens: int) -> str:
    clean = str(text or "").strip()
    if not clean or max_tokens <= 0:
        return ""
    if estimate_text_tokens(clean) <= max_tokens:
        return clean

    # Conservative truncation because this app runs without model-specific tokenizers.
    max_chars = max(64, int(max_tokens * 3))
    trimmed = clean[:max_chars].rstrip()

    while estimate_text_tokens(trimmed) > max_tokens and len(trimmed) > 32:
        trimmed = trimmed[:-32].rstrip()

    return trimmed
