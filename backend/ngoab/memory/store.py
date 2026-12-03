import json

from redis.asyncio import ConnectionPool, Redis

from ngoab.memory.models import MemorySnapshot
from ngoab.utils.logger import logger


class BoundedMemoryStore:
    """Redis-backed bounded memory store.

    Invariant:
    - Never persist retrieval context into memory.
    - Never replay full RAG prompts as conversation history.
    """

    def __init__(
        self,
        redis_url: str,
        session_ttl_minutes: int,
        facts_ttl_minutes: int,
        key_prefix: str = "ngoab:memory",
    ) -> None:
        self.redis_url = redis_url
        self.session_ttl_seconds = max(60, int(session_ttl_minutes * 60))
        self.facts_ttl_seconds = max(self.session_ttl_seconds, int(facts_ttl_minutes * 60))
        self.key_prefix = key_prefix.rstrip(":")
        self.pool = ConnectionPool.from_url(
            self.redis_url,
            decode_responses=True,
            health_check_interval=30,
            max_connections=64,
        )
        self.redis: Redis | None = None

    async def setup(self) -> None:
        if self.redis is not None:
            return

        self.redis = Redis(connection_pool=self.pool)
        await self.redis.ping()
        logger.info(
            "[MemoryStore] Redis connected "
            f"(ttl_seconds={self.session_ttl_seconds}, facts_ttl_seconds={self.facts_ttl_seconds})"
        )

    async def close(self) -> None:
        if self.redis is not None:
            close_client = getattr(self.redis, "aclose", None)
            if close_client is not None:
                await close_client()
            else:
                await self.redis.close()
            self.redis = None

    def _require_client(self) -> Redis:
        if self.redis is None:
            raise RuntimeError("BoundedMemoryStore.setup() must be called before use.")
        return self.redis

    def _state_key(self, session_id: str) -> str:
        return f"{self.key_prefix}:{session_id}:state"

    def _facts_key(self, session_id: str) -> str:
        return f"{self.key_prefix}:{session_id}:facts"

    async def load_snapshot(self, session_id: str)-> MemorySnapshot:
        if self.redis is None:
             await self.setup()
        client = self._require_client()
        raw_state, raw_facts = await client.mget(
            self._state_key(session_id),
            self._facts_key(session_id),
        )

        state_payload: dict[str, object] | None = None
        facts_payload: list[str] = []

        if raw_state:
            try:
                decoded_state = json.loads(raw_state)
                if isinstance(decoded_state, dict):
                    state_payload = decoded_state
            except Exception as exc:
                logger.warning(f"[MemoryStore] Failed to decode session state for {session_id}: {exc}")

        if raw_facts:
            try:
                decoded_facts = json.loads(raw_facts)
                if isinstance(decoded_facts, list):
                    facts_payload = [
                        item.strip()
                        for item in decoded_facts
                        if isinstance(item, str) and item.strip()
                    ]
            except Exception as exc:
                logger.warning(f"[MemoryStore] Failed to decode facts for {session_id}: {exc}")

        return MemorySnapshot.from_payload(state_payload, facts_payload)

    async def save_snapshot(self, session_id: str, snapshot: MemorySnapshot)-> None:
        if self.redis is None:
          await self.setup()
        client = self._require_client()
        pipeline = client.pipeline(transaction=False)
        pipeline.set(
            self._state_key(session_id),
            json.dumps(snapshot.state_payload(), ensure_ascii=False, separators=(",", ":")),
            ex=self.session_ttl_seconds,
        )
        pipeline.set(
            self._facts_key(session_id),
            json.dumps(snapshot.facts, ensure_ascii=False, separators=(",", ":")),
            ex=self.facts_ttl_seconds,
        )
        await pipeline.execute()
        logger.info(
            "[MemoryStore] Saved snapshot "
            f"session_id={session_id} summary_chars={len(snapshot.summary)} "
            f"recent_turns={len(snapshot.recent_turns)} facts={len(snapshot.facts)}"
        )
