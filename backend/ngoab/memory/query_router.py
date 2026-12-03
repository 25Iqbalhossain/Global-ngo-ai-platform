import re
from enum import Enum


class MemoryQueryIntent(str, Enum):
    FIRST_USER_MESSAGE = "first_user_message"
    PREVIOUS_USER_MESSAGE = "previous_user_message"
    LAST_ASSISTANT_MESSAGE = "last_assistant_message"
    CONVERSATION_SUMMARY = "conversation_summary"
    USER_MEMORY = "user_memory"


def _normalize_query(query: str) -> str:
    return " ".join((query or "").casefold().split())


INTENT_PATTERNS: tuple[tuple[MemoryQueryIntent, tuple[re.Pattern[str], ...]], ...] = (
    (
        MemoryQueryIntent.FIRST_USER_MESSAGE,
        (
            re.compile(r"\btell me (the )?first (question|message|thing) i (asked|said)\b"),
            re.compile(r"\bwhat was my first (question|message)\b"),
            re.compile(r"\b(first|earliest) (question|message).*\b(i|i've) (asked|said)\b"),
            re.compile(r"আমার প্রথম (প্রশ্ন|বার্তা|মেসেজ)"),
            re.compile(r"\b(amar|ami) (prothom|first) (proshno|question|message)\b"),
        ),
    ),
    (
        MemoryQueryIntent.PREVIOUS_USER_MESSAGE,
        (
            re.compile(r"\bwhat did i ask (before|previously|last)\b"),
            re.compile(r"\brepeat my previous question\b"),
            re.compile(r"\bwhat was my previous (question|message)\b"),
            re.compile(r"\bwhat did i say before\b"),
            re.compile(r"আমার আগের (প্রশ্ন|বার্তা|মেসেজ)|আগে (কী|কি) জিজ্ঞেস"),
            re.compile(r"\b(amar|ami) ager (proshno|question|message)\b|\bager proshno ki chilo\b|\bage ki jiggesh\b"),
        ),
    ),
    (
        MemoryQueryIntent.LAST_ASSISTANT_MESSAGE,
        (
            re.compile(r"\bwhat was your last answer\b"),
            re.compile(r"\brepeat your previous answer\b"),
            re.compile(r"\bwhat did you say before\b"),
            re.compile(r"\bwhat was your previous response\b"),
        ),
    ),
    (
        MemoryQueryIntent.CONVERSATION_SUMMARY,
        (
            re.compile(r"\bsummarize (our|this) (chat|conversation)\b"),
            re.compile(r"\bsummary of (our|this) (chat|conversation)\b"),
            re.compile(r"\bwhat did we discuss\b"),
            re.compile(r"\brecap (our|this) (chat|conversation)\b"),
            re.compile(r"\bwhat happened in (our|this) (chat|conversation)\b"),
            re.compile(r"আমরা (কী|কি) নিয়ে (কথা|আলোচনা)"),
            re.compile(r"\b(amra|ekhane) ki (niye|nie) (kotha|alochona)\b|\bchat-?er shar ?shonkhep\b"),
        ),
    ),
    (
        MemoryQueryIntent.USER_MEMORY,
        (
            re.compile(r"\bwhat do you remember about me\b"),
            re.compile(r"\bwhat do you know about me\b"),
            re.compile(r"\bwhat have you learned about me\b"),
        ),
    ),
)


def classify_memory_query(query: str) -> MemoryQueryIntent | None:
    normalized = _normalize_query(query)
    if not normalized:
        return None

    for intent, patterns in INTENT_PATTERNS:
        if any(pattern.search(normalized) for pattern in patterns):
            return intent

    return None


def is_memory_query(query: str) -> bool:
    return classify_memory_query(query) is not None
