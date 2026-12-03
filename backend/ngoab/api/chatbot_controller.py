import os
from fastapi import Request
from ngoab.agents.fallback_agent import FallbackAgent
from ngoab.agents.greeting_agent import GreetingAgent
from ngoab.agents.orchestrator_agent import OrchestratorAgent
from ngoab.agents.reasoning_agent import ReasoningAgent
from ngoab.agents.retrieval_agent import RetrievalAgent
from ngoab.agents.web_agent import WebAgent
from ngoab.chunking.text_chunker import TextChunker
from ngoab.config.settings import settings
from ngoab.embeddings.embedding_model import EmbeddingModel
from ngoab.ingestion.cleaner import TextCleaner
from ngoab.ingestion.debug_export import (
    SUPPORTED_DEBUG_SOURCE_TYPES,
    save_grouped_document_chunks_debug_json,
)
from ngoab.llm.llm_provider import LLMProvider
from ngoab.memory.store import BoundedMemoryStore
from ngoab.uploads.upload_store import upsert_uploaded_files
from ngoab.utils.logger import logger
from ngoab.vectordb.opensearch_store import OpenSearchStore
from ngoab.vectordb.retriever import Retriever


class ChatbotController:
    """
    Wires together all components and exposes a single `handle(query)` method.
    Instantiated once at startup and reused across requests.
    """

    def __init__(self):
        logger.info("Initializing ChatbotController...") 

        persisted_dimension = OpenSearchStore.get_persisted_dimension()
        self.embedder = EmbeddingModel(required_dimension=persisted_dimension)
        self.vector_store = OpenSearchStore(
            dimension=persisted_dimension or self.embedder.dimension
        )
        self.vector_store.load()
        self.retriever = Retriever(self.vector_store, self.embedder)
        # Warm the embedding model + OpenSearch connection in the background so
        # the very first user question is as fast as every later one (loading a
        # sentence-transformers model lazily costs several seconds).
        import threading

        def _warm_up() -> None:
            try:
                self.retriever._cached_embed("warm up")
                self.vector_store.total_vectors  # noqa: B018 - primes the count cache / connection
                logger.info("[Controller] Embedding + OpenSearch warm-up complete.")
            except Exception as exc:  # warm-up is best effort
                logger.warning(f"[Controller] warm-up skipped: {exc}")

        threading.Thread(target=_warm_up, daemon=True, name="retrieval-warmup").start()

        if settings.retrieval_reranker_enabled and not settings.retrieval_low_latency_mode:
            threading.Thread(
                target=self.retriever._get_reranker,
                daemon=True,
                name="reranker-warmup",
            ).start()
            logger.info("[Controller] Cross-encoder reranker warm-up thread started.")
        else:
            logger.info("[Controller] Cross-encoder reranker disabled; using fast lexical re-scoring.")
        self.llm = LLMProvider.get_llm()
        self.cleaner = TextCleaner()
        self.chunker = TextChunker()

        self.memory_store = BoundedMemoryStore(
            redis_url=settings.redis_url,
            session_ttl_minutes=settings.session_ttl_minutes,
            facts_ttl_minutes=settings.memory_facts_ttl_minutes,
        )

        retrieval_agent = RetrievalAgent(self.retriever)
        web_agent = WebAgent()
        reasoning_agent = ReasoningAgent(
            self.llm,
            memory_store=self.memory_store if settings.enable_chat_history else None,
        )
        greeting_agent = GreetingAgent()
        fallback_agent = FallbackAgent()

        self.orchestrator = OrchestratorAgent(
            retrieval_agent=retrieval_agent,
            web_agent=web_agent,
            reasoning_agent=reasoning_agent,
            retriever=self.retriever,
            greeting_agent=greeting_agent,
            fallback_agent=fallback_agent,
        )
        # Log all RAG pipeline thresholds at startup for easy auditing.
        logger.info(
            "[Controller] Latency profile "
            f"fast_response_mode={settings.fast_response_mode} "
            f"low_latency={settings.retrieval_low_latency_mode} "
            f"reranker={settings.retrieval_reranker_enabled} "
            f"fallback_retrieval={settings.retrieval_fallback_enabled} "
            f"rag_vector_k={settings.rag_vector_k} "
            f"rag_rerank_k={settings.rag_rerank_k} "
            f"rag_context_k={settings.rag_context_k} "
            f"top_k_legacy={settings.top_k_results} "
            f"chunk_cap_legacy={settings.retrieval_chunk_cap} "
            f"output_reserve={settings.prompt_output_token_reserve}"
        )
        logger.info(
            "ChatbotController ready. "
            f"pid={os.getpid()} controller_id={id(self)} "
            f"store_id={id(self.vector_store)} index_name={self.vector_store.index_name} "
            f"vectors={self.vector_store.total_vectors}"
        )

    async def setup_async(self) -> None:
        if not settings.enable_chat_history:
            logger.warning("Bounded conversation memory disabled by config.")
            return

        if self.memory_store.redis is not None:
            return
        
        try: 
                await self.memory_store.setup()
                logger.info(
                    "Bounded conversation memory initialized "
                    f"(redis_url={settings.redis_url}, recent_turns={settings.memory_recent_turns}, "
                    f"summary_max_tokens={settings.memory_summary_max_tokens}, facts_limit={settings.memory_facts_limit})."
                )
        except Exception as exc:
            logger.error(f"Failed to initialize bounded memory store: {exc}")
            raise RuntimeError("Memory store initialization failed") from exc
    
    async def shutdown(self) -> None:
        try:
            await self.memory_store.close()
        except Exception as exc:
            logger.warning(f"Failed to close bounded memory store cleanly: {exc}")

        close_store = getattr(self.vector_store, "close", None)
        if callable(close_store):
            try:
                close_store()
            except Exception as exc:
                logger.warning(f"Failed to close vector store resources cleanly: {exc}")

        close_embedder = getattr(self.embedder, "close", None)
        if callable(close_embedder):
            try:
                close_embedder()
            except Exception as exc:
                logger.warning(f"Failed to close embedding resources cleanly: {exc}")

    async def handle(self, query: str, session_id: str | None = None) -> dict:
        return await self.orchestrator.run(query, session_id=session_id)

    async def handle_stream(self, query: str, session_id: str | None = None):
        """Streaming version of handle."""
        async for chunk in self.orchestrator.run_stream(query, session_id=session_id):
            yield chunk

    def _normalize_uploaded_documents(
        self, documents: list[dict]
    ) -> tuple[list[dict], list[dict], dict[str, str]]:
        normalized_store_records = []
        raw_docs = []
        debug_source_types: dict[str, str] = {}

        for item in documents:
            file_name = item.get("file_name")
            content = item.get("content")
            if not isinstance(file_name, str) or not isinstance(content, str) or not content.strip():
                continue

            normalized_store_records.append({"fileName": file_name, "content": content})

            source_type = str(item.get("source_type", "upload")).lower()
            raw_segments = item.get("segments")
            if isinstance(raw_segments, list) and raw_segments:
                for segment in raw_segments:
                    if not isinstance(segment, dict):
                        continue

                    text = segment.get("text", "")
                    if not isinstance(text, str):
                        continue

                    normalized_segment = {k: v for k, v in segment.items() if k != "text"}
                    normalized_segment["text"] = text
                    normalized_segment["source"] = file_name
                    normalized_segment["source_type"] = source_type
                    raw_docs.append(normalized_segment)
            else:
                raw_docs.append(
                    {
                        "text": content,
                        "source": file_name,
                        "source_type": source_type,
                    }
                )

            if source_type in SUPPORTED_DEBUG_SOURCE_TYPES:
                debug_source_types[file_name] = source_type

        return normalized_store_records, raw_docs, debug_source_types

    def _save_supported_chunk_debug_exports(
        self, chunks: list[dict], debug_source_types: dict[str, str]
    ) -> None:
        if not debug_source_types:
            return

        try:
            save_grouped_document_chunks_debug_json(
                chunks=chunks,
                source_types=debug_source_types,
            )
        except Exception as exc:
            logger.warning(f"[ChunkDebug] Failed to save debug chunk export: {exc}")

    @staticmethod
    def _estimate_embedding_tokens(text: str) -> int:
        return max(1, (len(text) + 3) // 4)

    def _log_embedding_chunk_diagnostics(self, chunks: list[dict]) -> None:
        if not chunks:
            return

        token_limit = int(getattr(settings, "embedding_context_token_limit", 8192) or 8192)
        max_chars = 0
        max_tokens = 0
        oversized_chunks = 0

        for chunk in chunks:
            text = str(chunk.get("text", ""))
            char_count = len(text)
            estimated_tokens = self._estimate_embedding_tokens(text)
            max_chars = max(max_chars, char_count)
            max_tokens = max(max_tokens, estimated_tokens)
            if estimated_tokens > token_limit:
                oversized_chunks += 1

        logger.info(
            "[Upload] Embedding chunk diagnostics. "
            f"chunks={len(chunks)} max_chunk_characters={max_chars} "
            f"max_estimated_tokens={max_tokens} "
            f"embedding_context_token_limit={token_limit} "
            f"chunks_larger_than_limit={oversized_chunks}"
        )

    def add_documents(self, documents: list[dict]) -> int:
        """
        Store uploaded file contents and index them into OpenSearch.

        Expected input item shape: {"file_name": str, "content": str}
        """
        normalized_store_records, raw_docs, debug_source_types = self._normalize_uploaded_documents(
            documents
        )

        if not raw_docs:
            return 0

        upsert_uploaded_files(normalized_store_records)

        cleaned_docs = self.cleaner.clean(raw_docs)
        if not cleaned_docs:
            self._save_supported_chunk_debug_exports([], debug_source_types)
            logger.warning("[Upload] No clean text remained after preprocessing.")
            return 0

        chunks = self.chunker.chunk(cleaned_docs)
        self._save_supported_chunk_debug_exports(chunks, debug_source_types)
        if not chunks:
            logger.warning("[Upload] No chunks generated from uploaded content.")
            return 0

        self._log_embedding_chunk_diagnostics(chunks)
        before_vectors = self.vector_store.total_vectors
        batch_size = max(1, int(getattr(settings, "embedding_batch_size", 16) or 16))
        total_batches = (len(chunks) + batch_size - 1) // batch_size
        indexed_chunks = 0

        for start in range(0, len(chunks), batch_size):
            end = min(start + batch_size, len(chunks))
            batch_number = (start // batch_size) + 1
            chunk_batch = chunks[start:end]
            batch_texts = [chunk["text"] for chunk in chunk_batch]
            batch_metadata = [{k: v for k, v in chunk.items()} for chunk in chunk_batch]
            logger.info(
                f"Embedding batch {batch_number}/{total_batches} "
                f"({len(batch_texts)} texts)"
            )
            batch_embeddings = self.embedder.embed(
                batch_texts,
                batch_size=batch_size,
                show_progress=False,
            )
            if batch_embeddings is None or len(batch_embeddings) == 0:
                logger.warning(
                    f"[Upload] Embedding produced no vectors for batch "
                    f"{batch_number}; skipping index for this batch."
                )
                continue
            self.vector_store.add(batch_embeddings, batch_metadata)
            indexed_chunks += len(batch_metadata)

        if indexed_chunks == 0:
            logger.warning("[Upload] Embedding produced no vectors; skipping index.")
            return 0

        self.vector_store.save()
        logger.info(
            "[Upload] Indexed chunks into OpenSearch. "
            f"pid={os.getpid()} controller_id={id(self)} store_id={id(self.vector_store)} "
            f"index_name={self.vector_store.index_name} before={before_vectors} after={self.vector_store.total_vectors} "
            f"added_chunks={indexed_chunks}"
        )
        return indexed_chunks

        
    @property
    def total_vectors(self) -> int:
        return self.vector_store.total_vectors


def get_controller(request: Request) -> ChatbotController:
    """
    FastAPI dependency. Returns the single ChatbotController instance that
    was already built once, in a background thread, during app startup
    (see lifespan() in main.py). This function must NEVER construct a
    ChatbotController itself — doing so on a request thread blocks the
    entire event loop for the duration of model loading + OpenSearch
    connection setup, freezing every other in-flight request.
    """
    controller = getattr(request.app.state, "controller", None)
    if controller is None:
        raise RuntimeError(
            "ChatbotController is not initialized. The app may still be "
            "starting up, or startup failed — check server logs."
        )
    return controller
