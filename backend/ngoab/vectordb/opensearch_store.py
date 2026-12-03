from __future__ import annotations

import json
import os
import threading
import time
import unicodedata
from typing import Any, List

import numpy as np
try:
    from opensearchpy import OpenSearch
except Exception as exc:  # pragma: no cover - defensive fallback
    OpenSearch = Any  # type: ignore[assignment]
    _OPENSEARCH_IMPORT_ERROR = exc
else:
    _OPENSEARCH_IMPORT_ERROR = None

from ngoab.config.settings import settings
from ngoab.utils.logger import logger


class OpenSearchStore:
    """
    OpenSearch-backed vector store for semantic retrieval.
    """

    VECTOR_FIELD = "embedding"
    METADATA_FIELD = "metadata"

    @classmethod
    def _build_client(cls) -> Any:
        """
        Build an OpenSearch client that works with:
        1) local single Docker image with security OFF -> http://localhost:9200 no auth
        2) managed or secured OpenSearch deployments    -> https://... + auth when configured

        Recommended local .env values:
            OPENSEARCH_HOSTS=http://localhost:9200
            OPENSEARCH_USERNAME=
            OPENSEARCH_PASSWORD=
            OPENSEARCH_USE_SSL=false
            OPENSEARCH_VERIFY_CERTS=false
        """
        if _OPENSEARCH_IMPORT_ERROR is not None:
            raise RuntimeError(
                "OpenSearch dependency missing. Install requirements with "
                "`pip install -r requirements.txt`."
            ) from _OPENSEARCH_IMPORT_ERROR

        raw_hosts = getattr(settings, "opensearch_hosts", "") or os.getenv(
            "OPENSEARCH_HOSTS", "http://localhost:9200"
        )
        hosts = [h.strip() for h in str(raw_hosts).split(",") if h.strip()]
        if not hosts:
            hosts = ["http://localhost:9200"]

        # Infer SSL from the host URL unless explicitly configured.
        configured_use_ssl = getattr(settings, "opensearch_use_ssl", None)
        use_ssl = (
            bool(configured_use_ssl)
            if configured_use_ssl is not None
            else any(host.lower().startswith("https://") for host in hosts)
        )

        verify_certs = bool(
            getattr(settings, "opensearch_verify_certs", False)
        )

        username = (
            getattr(settings, "opensearch_username", None)
            or os.getenv("OPENSEARCH_USERNAME")
            or ""
        )
        password = (
            getattr(settings, "opensearch_password", None)
            or os.getenv("OPENSEARCH_PASSWORD")
            or ""
        )

        client_kwargs: dict[str, Any] = {
            "hosts": hosts,
            "timeout": getattr(settings, "opensearch_timeout_seconds", 30),
            "max_retries": 3,
            "retry_on_timeout": True,
            "use_ssl": use_ssl,
            "verify_certs": verify_certs,
            "ssl_show_warn": False,
            # --- Connection pooling ---
            # Increase the urllib3 pool so concurrent requests reuse
            # existing TCP + TLS sessions instead of opening new ones.
            "pool_connections": 10,
            "pool_maxsize": 20,
            "pool_block": True,         # block instead of creating unbounded conns
            "http_compress": True,      # gzip request/response bodies
        }

        # Only set hostname assertion when SSL is enabled.
        if use_ssl:
            client_kwargs["ssl_assert_hostname"] = False

        # Required when OpenSearch security plugin is enabled.
        if username and password:
            client_kwargs["http_auth"] = (username, password)

        logger.info(
            "Connecting to OpenSearch. "
            f"hosts={hosts} use_ssl={use_ssl} verify_certs={verify_certs} "
            f"username={'set' if username else 'empty'} "
            f"pool_maxsize=20 http_compress=True"
        )

        return OpenSearch(**client_kwargs)

    @classmethod
    def _close_client(cls, client: Any | None) -> None:
        if client is None:
            return
        try:
            client.close()
        except Exception:
            pass

    @classmethod
    def _extract_dimension_from_mapping(cls, mapping: dict[str, Any]) -> int | None:
        if not mapping:
            return None

        first_index_mapping = next(iter(mapping.values()), {})
        properties = (
            first_index_mapping.get("mappings", {})
            .get("properties", {})
        )
        vector_field = properties.get(cls.VECTOR_FIELD, {})
        raw_dimension = vector_field.get("dimension")
        if raw_dimension is None:
            return None

        try:
            return int(raw_dimension)
        except (TypeError, ValueError):
            return None

    @classmethod
    def get_persisted_dimension(cls, store_path: str | None = None) -> int | None:
        """
        Returns the existing OpenSearch index vector dimension if the index exists.
        """
        del store_path  # Backward-compatible no-op.
        client = None
        try:
            client = cls._build_client()
            index_name = settings.opensearch_index_name
            if not client.indices.exists(index=index_name):
                return None

            mapping = client.indices.get_mapping(index=index_name)
            return cls._extract_dimension_from_mapping(mapping)
        except Exception as exc:
            logger.warning(
                "Unable to inspect persisted OpenSearch dimension "
                f"(index={settings.opensearch_index_name}): {exc}"
            )
            return None
        finally:
            cls._close_client(client)

    # Cache total_vectors for this many seconds before re-querying OpenSearch.
    _COUNT_CACHE_TTL: float = 30.0
    # Maximum documents per bulk sub-batch to avoid body-size / timeout issues.
    _BULK_CHUNK_SIZE: int = 500

    def __init__(self, dimension: int, store_path: str | None = None):
        del store_path  # Backward-compatible no-op.
        self.dimension = dimension
        self.index_name = settings.opensearch_index_name
        self._lock = threading.RLock()
        self.client = self._build_client()

        # Cached vector count — avoids an OpenSearch count() on every search.
        self._cached_total_vectors: int | None = None
        self._cached_total_vectors_ts: float = 0.0

        # Keep a stable attribute for older log calls that referenced `.index`.
        self.index = self.index_name

        self._ensure_index(expected_dimension=dimension)
        logger.info(
            "OpenSearchStore initialized. "
            f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name} "
            f"dimension={self.dimension}"
        )

    def close(self) -> None:
        self._close_client(self.client)

    def _index_exists(self) -> bool:
        return bool(self.client.indices.exists(index=self.index_name))

    def _create_index(self, dimension: int) -> None:
        body = {
            "settings": {
                "index": {
                    "knn": True,
                    "number_of_shards": 1,
                    "number_of_replicas": 0,
                }
            },
            "mappings": {
                "properties": {
                    self.VECTOR_FIELD: {
                        "type": "knn_vector",
                        "dimension": dimension,
                        "method": {
                            "name": "hnsw",
                            "space_type": "cosinesimil",
                            "engine": "lucene",
                        },
                    },
                    "text": {"type": "text"},
                    "source": {"type": "keyword"},
                    "source_type": {"type": "keyword"},
                    # RC-1 FIX: Promote section fields to top-level searchable
                    # mappings so BM25 heading boost (RC-4) can actually see them.
                    # Previously these were buried inside metadata:{enabled:false}
                    # which made them completely invisible to the search engine.
                    "section_title": {"type": "text", "analyzer": "standard"},
                    "section_heading": {"type": "text", "analyzer": "standard"},
                    "chunk_index": {"type": "integer"},
                    # Keep metadata object but now enabled=true (searchable).
                    # Individual critical fields are promoted above for boost queries.
                    self.METADATA_FIELD: {"type": "object", "enabled": True},
                }
            },
        }
        self.client.indices.create(index=self.index_name, body=body)
        logger.info(
            f"Created OpenSearch index '{self.index_name}' with dimension {dimension}."
        )

    def _get_index_dimension(self) -> int | None:
        if not self._index_exists():
            return None
        mapping = self.client.indices.get_mapping(index=self.index_name)
        return self._extract_dimension_from_mapping(mapping)

    def _ensure_index(self, expected_dimension: int) -> None:
        if not self._index_exists():
            self._create_index(dimension=expected_dimension)
            return

        existing_dimension = self._get_index_dimension()
        if existing_dimension is None:
            raise RuntimeError(
                "OpenSearch index exists but vector mapping is missing a dimension. "
                f"index={self.index_name}"
            )

        if existing_dimension != expected_dimension:
            raise ValueError(
                "Embedding dimension mismatch between application and OpenSearch index. "
                f"index={self.index_name} expected={expected_dimension} existing={existing_dimension}"
            )

        self.dimension = existing_dimension

    @staticmethod
    def _nfc(text: str) -> str:
        """Apply Unicode NFC normalization to a string.

        C-2 FIX: Bangla text can arrive in multiple canonically equivalent
        Unicode representations (NFC vs NFD vs NFKC, etc.).  OpenSearch's
        standard analyser does NOT normalise these, so the same word encoded
        differently will not match.  Applying NFC at both index time and query
        time makes all representations converge to a single canonical form
        before the text reaches the analyser.
        """
        if not isinstance(text, str):
            return str(text)
        return unicodedata.normalize("NFC", text)

    @staticmethod
    def _normalize_metadata(item: dict) -> dict:
        if not isinstance(item, dict):
            item = {"text": str(item)}
        return json.loads(json.dumps(item, default=str, ensure_ascii=False))

    def reload_if_updated_on_disk(self) -> bool:
        # Compatibility no-op; OpenSearch is already multi-process safe.
        return False

    def add(self, embeddings: np.ndarray, metadata: List[dict]) -> None:
        if len(embeddings) != len(metadata):
            raise ValueError("embeddings and metadata must have the same length.")

        embeddings_array = np.ascontiguousarray(embeddings, dtype=np.float32)
        if embeddings_array.ndim != 2 or embeddings_array.shape[1] != self.dimension:
            raise ValueError(
                f"Embeddings must have shape (N, {self.dimension}). Got {embeddings_array.shape}."
            )

        if len(embeddings_array) == 0:
            return

        with self._lock:
            self._ensure_index(expected_dimension=self.dimension)

            # --- Chunked bulk writes ---
            # Split into sub-batches so no single HTTP body exceeds
            # OpenSearch's default 100 MB limit or triggers a timeout.
            total = len(embeddings_array)
            chunk_size = self._BULK_CHUNK_SIZE
            total_indexed = 0

            for start in range(0, total, chunk_size):
                end = min(start + chunk_size, total)
                operations: list[dict[str, Any]] = []
                for vector, item in zip(
                    embeddings_array[start:end], metadata[start:end]
                ):
                    normalized_metadata = self._normalize_metadata(item)
                    operations.append({"index": {"_index": self.index_name}})
                    operations.append(
                        {
                            self.VECTOR_FIELD: vector.astype(np.float32).tolist(),
                            # C-2 FIX: Apply NFC normalization at ingestion time
                            # to all text fields that carry Bangla content.
                            "text": self._nfc(str(normalized_metadata.get("text", ""))),
                            "source": str(normalized_metadata.get("source", "")),
                            "source_type": str(normalized_metadata.get("source_type", "")),
                            # RC-1 FIX: Hoist section fields to top-level so they are
                            # searchable and boostable — not buried in disabled metadata.
                            "section_title": self._nfc(str(normalized_metadata.get("section_title", ""))),
                            "section_heading": self._nfc(str(normalized_metadata.get("section_heading", ""))),
                            "chunk_index": normalized_metadata.get("chunk_index", 0),
                            self.METADATA_FIELD: normalized_metadata,
                        }
                    )

                # Use refresh=false for intermediate sub-batches; only the
                # final sub-batch waits for a refresh so subsequent searches
                # see all documents.
                is_last_chunk = (end >= total)
                refresh_policy = "wait_for" if is_last_chunk else "false"

                response = self.client.bulk(
                    body=operations,
                    refresh=refresh_policy,
                    request_timeout=settings.opensearch_timeout_seconds,
                )
                if response.get("errors"):
                    first_error = next(
                        (
                            item.get("index", {}).get("error")
                            for item in response.get("items", [])
                            if item.get("index", {}).get("error")
                        ),
                        "unknown_bulk_error",
                    )
                    raise RuntimeError(
                        f"OpenSearch bulk index failed at sub-batch "
                        f"[{start}:{end}]: {first_error}"
                    )
                total_indexed += (end - start)

            # Invalidate cached count after writes.
            self._invalidate_count_cache()
            logger.info(
                "Added vectors to OpenSearch. "
                f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name} "
                f"added={total_indexed} bulk_chunks={-(-total // chunk_size)} "
                f"total={self.total_vectors}"
            )

    @classmethod
    def _hit_to_result(cls, hit: dict[str, Any]) -> dict:
        source_payload = hit.get("_source", {})
        metadata = source_payload.get(cls.METADATA_FIELD)
        if not isinstance(metadata, dict):
            metadata = {}

        result = dict(metadata)
        if "text" not in result and source_payload.get("text"):
            result["text"] = source_payload.get("text")
        if "source" not in result and source_payload.get("source"):
            result["source"] = source_payload.get("source")
        if "source_type" not in result and source_payload.get("source_type"):
            result["source_type"] = source_payload.get("source_type")
        doc_id = hit.get("_id")
        if doc_id:
            result["_doc_id"] = str(doc_id)
        result["score"] = float(hit.get("_score", 0.0))
        return result

    @classmethod
    def _extract_results_from_hits(cls, hits: list[dict[str, Any]]) -> list[dict]:
        return [cls._hit_to_result(hit) for hit in hits]

    @staticmethod
    def _normalize_scores(scores: list[float]) -> list[float]:
        """Min-max normalize a list of scores to [0, 1].

        .. deprecated::
            This method is unused within OpenSearchStore. The active copy
            lives in :class:`Retriever._normalize_scores`. Kept here for
            backward compatibility with external callers.
        """
        if not scores:
            return []
        if len(scores) == 1:
            return [1.0]

        low = min(scores)
        high = max(scores)
        span = high - low

        if span < 1e-9:
            return [1.0 for _ in scores]

        return [(score - low) / span for score in scores]

    @staticmethod
    def _result_key(result: dict[str, Any]) -> str:
        doc_id = result.get("_doc_id")
        if doc_id:
            return f"doc::{doc_id}"

        chunk_id = result.get("chunk_id")
        if chunk_id:
            return f"chunk::{chunk_id}"

        source = str(result.get("source", ""))
        text = str(result.get("text", ""))[:220]
        return f"{source}::{text}"

    def _fuse_vector_and_lexical_results(
        self,
        vector_results: list[dict],
        lexical_results: list[dict],
        top_k: int,
    ) -> list[dict]:
        """
        Implements Reciprocal Rank Fusion (RRF) to combine vector and lexical results.
        RRF is more robust than linear combination as it doesn't depend on score normalization.
        """
        # Constant for RRF (standard is 60)
        K = 60
        
        rrf_scores: dict[str, float] = {}
        # Keep track of the original items to reconstruct results
        item_map: dict[str, dict[str, Any]] = {}

        # Process vector results (rank 1 to N)
        for rank, item in enumerate(vector_results, 1):
            key = self._result_key(item)
            rrf_scores[key] = rrf_scores.get(key, 0.0) + (1.0 / (K + rank))
            if key not in item_map:
                item_map[key] = dict(item)
            item_map[key]["vector_rank"] = rank
            item_map[key]["vector_score"] = float(item.get("score", 0.0))

        # Process lexical results (rank 1 to N)
        for rank, item in enumerate(lexical_results, 1):
            key = self._result_key(item)
            rrf_scores[key] = rrf_scores.get(key, 0.0) + (1.0 / (K + rank))
            if key not in item_map:
                item_map[key] = dict(item)
            item_map[key]["lexical_rank"] = rank
            item_map[key]["lexical_score"] = float(item.get("score", 0.0))
            
            # Ensure text/metadata from lexical result is preserved if vector hit was missing it
            if not item_map[key].get("text") and item.get("text"):
                item_map[key]["text"] = item.get("text")
            if not item_map[key].get("source") and item.get("source"):
                item_map[key]["source"] = item.get("source")

        # Reconstruct final results
        fused_results: list[dict] = []
        for key, rrf_score in rrf_scores.items():
            entry = item_map[key]
            entry["score"] = rrf_score
            entry["rrf_score"] = rrf_score
            fused_results.append(entry)

        # Sort by RRF score descending
        fused_results.sort(key=lambda x: x["rrf_score"], reverse=True)
        
        return fused_results[:top_k]

    def search(
        self,
        query_embedding: np.ndarray,
        top_k: int | None = None,
        query_text: str | None = None,
    ) -> List[dict]:
        # Prefer the new RAG-specific threshold; fall back to the legacy
        # top_k_results for any non-RAG call paths that omit top_k.
        k = top_k or settings.rag_vector_k or settings.top_k_results
        if k <= 0:
            return []

        query = np.asarray(query_embedding, dtype=np.float32)
        if query.ndim != 1 or query.shape[0] != self.dimension:
            raise ValueError(
                f"query_embedding must have shape ({self.dimension},). Got {query.shape}."
            )

        with self._lock:
            total_vectors = self.total_vectors
            if total_vectors == 0:
                logger.warning(
                    "OpenSearch index is empty. No results returned. "
                    f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name}"
                )
                return []

            # RC-1 FIX: Include the promoted top-level section fields in source
            # so they are available for heading-boost and chunk ordering (RC-2).
            source_fields = [
                self.METADATA_FIELD, "text", "source", "source_type",
                "section_title", "section_heading", "chunk_index",
            ]
            vector_body = {
                "size": k,
                "query": {
                    "knn": {
                        self.VECTOR_FIELD: {
                            "vector": query.tolist(),
                            "k": k,
                        }
                    }
                },
                "_source": source_fields,
            }

            normalized_query_text = (
                # C-2 FIX: Apply NFC normalization at query time so Bangla
                # characters typed by the user in any representation are
                # canonicalized before reaching the OpenSearch analyser.
                self._nfc(str(query_text).strip()) if query_text is not None else ""
            )

            # --- _msearch: batch vector + lexical into one round-trip ---
            if normalized_query_text:
                # RC-4 FIX: Upgraded from match/operator:or (all tokens match equally,
                # no section awareness) to multi_match with:
                #   - section_title^2.5 boost so section-specific chunks rank higher
                #   - minimum_should_match: "30%" to filter out low-overlap noise
                #   - "text" as the primary field for full content matching
                lexical_body = {
                    "size": k,
                    "query": {
                        "multi_match": {
                            "query": normalized_query_text,
                            "fields": ["text", "section_title^2.5", "section_heading^1.5"],
                            "type": "best_fields",
                            "minimum_should_match": "30%",
                        }
                    },
                    "_source": source_fields,
                }
                msearch_body = [
                    {"index": self.index_name},
                    vector_body,
                    {"index": self.index_name},
                    lexical_body,
                ]
                try:
                    msearch_response = self.client.msearch(
                        body=msearch_body,
                        request_timeout=settings.opensearch_timeout_seconds,
                    )
                    responses = msearch_response.get("responses", [])

                    # --- Parse vector response ---
                    vec_resp = responses[0] if len(responses) > 0 else {}
                    if vec_resp.get("error"):
                        logger.warning(
                            "_msearch vector sub-query failed: "
                            f"{vec_resp['error']}"
                        )
                        vector_results: list[dict] = []
                    else:
                        vector_hits = vec_resp.get("hits", {}).get("hits", [])
                        vector_results = self._extract_results_from_hits(vector_hits)

                    # --- Parse lexical response ---
                    lex_resp = responses[1] if len(responses) > 1 else {}
                    if lex_resp.get("error"):
                        logger.warning(
                            "_msearch lexical sub-query failed: "
                            f"{lex_resp['error']}"
                        )
                        lexical_results: list[dict] = []
                    else:
                        lexical_hits = lex_resp.get("hits", {}).get("hits", [])
                        lexical_results = self._extract_results_from_hits(lexical_hits)

                    lexical_count = len(lexical_results)
                    if lexical_results:
                        results = self._fuse_vector_and_lexical_results(
                            vector_results=vector_results,
                            lexical_results=lexical_results,
                            top_k=k,
                        )
                    else:
                        results = vector_results

                except Exception as exc:
                    logger.warning(
                        "OpenSearch _msearch failed; falling back to single vector search. "
                        f"index_name={self.index_name} error={exc}"
                    )
                    response = self.client.search(
                        index=self.index_name,
                        body=vector_body,
                        request_timeout=settings.opensearch_timeout_seconds,
                    )
                    vector_hits = response.get("hits", {}).get("hits", [])
                    vector_results = self._extract_results_from_hits(vector_hits)
                    results = vector_results
                    lexical_count = 0
            else:
                # Vector-only mode: single search call.
                response = self.client.search(
                    index=self.index_name,
                    body=vector_body,
                    request_timeout=settings.opensearch_timeout_seconds,
                )
                vector_hits = response.get("hits", {}).get("hits", [])
                vector_results = self._extract_results_from_hits(vector_hits)
                results = vector_results
                lexical_count = 0

            logger.info(
                "OpenSearch search completed. "
                f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name} "
                f"k={k} total_vectors={total_vectors} vector_returned={len(vector_results)} "
                f"lexical_returned={lexical_count} returned={len(results)} "
                f"mode={'msearch_hybrid' if normalized_query_text else 'vector_only'}"
            )
            return results

    def save(self) -> None:
        # Compatibility no-op; OpenSearch writes immediately.
        self.client.indices.refresh(index=self.index_name)

    def load(self) -> bool:
        with self._lock:
            if not self._index_exists():
                logger.warning(
                    "No existing OpenSearch index found. Starting fresh. "
                    f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name}"
                )
                return False

            self._ensure_index(expected_dimension=self.dimension)
            self.save()
            logger.info(
                "OpenSearch index ready. "
                f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name} "
                f"vectors={self.total_vectors}"
            )
            return True

    def clear(self) -> None:
        with self._lock:
            if self._index_exists():
                self.client.indices.delete(index=self.index_name)
            self._create_index(dimension=self.dimension)
            self._invalidate_count_cache()
            logger.info(
                "OpenSearch index cleared. "
                f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name}"
            )

    def remove_by_source(self, source_name: str) -> int:
        if not source_name:
            return 0

        with self._lock:
            if not self._index_exists():
                return 0

            body = {"query": {"term": {"source": source_name}}}
            response = self.client.delete_by_query(
                index=self.index_name,
                body=body,
                refresh=True,
                conflicts="proceed",
                request_timeout=settings.opensearch_timeout_seconds,
            )
            removed = int(response.get("deleted", 0))
            if removed:
                self._invalidate_count_cache()
            logger.info(
                "Removed vectors by source in OpenSearch. "
                f"pid={os.getpid()} store_id={id(self)} index_name={self.index_name} "
                f"source={source_name} removed={removed} total={self.total_vectors}"
            )
            return removed

    def _invalidate_count_cache(self) -> None:
        """Force the next total_vectors access to re-query OpenSearch."""
        self._cached_total_vectors = None
        self._cached_total_vectors_ts = 0.0

    @property
    def total_vectors(self) -> int:
        """Return the document count, served from a short-lived cache to keep
        count() off the hot search path."""
        now = time.monotonic()
        if (
            self._cached_total_vectors is not None
            and (now - self._cached_total_vectors_ts) < self._COUNT_CACHE_TTL
        ):
            return self._cached_total_vectors

        if not self._index_exists():
            self._cached_total_vectors = 0
            self._cached_total_vectors_ts = now
            return 0

        response = self.client.count(index=self.index_name, body={"query": {"match_all": {}}})
        count = int(response.get("count", 0))
        self._cached_total_vectors = count
        self._cached_total_vectors_ts = now
        return count
