from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class MemoryTurn:
    user: str
    assistant: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict[str, str]:
        return {
            "user": self.user,
            "assistant": self.assistant,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, str]) -> "MemoryTurn":
        return cls(
            user=str(payload.get("user", "")),
            assistant=str(payload.get("assistant", "")),
            created_at=str(payload.get("created_at", datetime.now(timezone.utc).isoformat())),
        )

    def to_prompt_text(self) -> str:
        # Defensively strip any truncation notice that an older (pre-fix)
        # session may have persisted, so poisoned history already in Redis
        # cannot leak back into the prompt and make the model parrot it.
        from ngoab.utils.response_sanitizer import strip_truncation_notice

        assistant = strip_truncation_notice(self.assistant)
        return f"User: {self.user}\nAssistant: {assistant}"


@dataclass
class MemorySnapshot:
    summary: str = ""
    recent_turns: list[MemoryTurn] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)
    first_user_message: str = ""

    def state_payload(self) -> dict[str, object]:
        return {
            "summary": self.summary,
            "recent_turns": [turn.to_dict() for turn in self.recent_turns],
            "first_user_message": self.first_user_message,
        }

    @classmethod
    def from_payload(cls, state: dict[str, object] | None, facts: list[str] | None = None) -> "MemorySnapshot":
        state = state or {}
        raw_turns = state.get("recent_turns", [])
        turns = []
        if isinstance(raw_turns, list):
            for item in raw_turns:
                if isinstance(item, dict):
                    turns.append(MemoryTurn.from_dict(item))
        return cls(
            summary=str(state.get("summary", "")),
            recent_turns=turns,
            facts=[fact for fact in (facts or []) if isinstance(fact, str) and fact.strip()],
            first_user_message=str(state.get("first_user_message", "")).strip(),
        )
