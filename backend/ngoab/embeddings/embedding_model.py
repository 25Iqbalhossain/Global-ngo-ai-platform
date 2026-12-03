import hashlib
import os
import re
import time
from typing import List

import numpy as np
import requests

from ngoab.config.settings import settings
from ngoab.utils.logger import logger


class EmbeddingModel:
    HASH_BACKEND = "hash"
    DEFAULT_HASH_DIMENSION = 384
    MAX_FALLBACK_DEPTH = 2
    TOKEN_PATTERN = re.compile(r"\w+", flags=re.UNICODE)

    def __init__(self, model_name: str | None = None, required_dimension: int | None = None):
        self.provider_mode = (settings.embedding_provider or "auto").lower()
        self.ollama_model_name = model_name or settings.embedding_model
        self.fallback_model_name = settings.fallback_embedding_model
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.embedding_batch_size = max(
            1,
            int(getattr(settings, "embedding_batch_size", 16) or 16),
        )
        self.allow_model_download = bool(getattr(settings, "embedding_allow_download", True))
        cache_dir = (getattr(settings, "embedding_cache_dir", "") or "").strip()
        self.model_cache_dir = cache_dir or None
        self.required_dimension = required_dimension
        self.ollama_embedding_endpoint: str | None = None
        self.http = self._build_http_session()

        self.backend = None
        self.st_model = None
        self.dimension = None

        logger.info(
            f"Initializing embedding model. "
            f"provider_mode={self.provider_mode}, "
            f"ollama_model={self.ollama_model_name}, "
            f"fallback_model={self.fallback_model_name}, "
            f"required_dimension={self.required_dimension}"
        )

        self._initialize_backend()

    @staticmethod
    def _build_http_session() -> requests.Session:
        """Create a requests.Session with connection pooling for Ollama requests."""
        from urllib3.util.retry import Retry
        from requests.adapters import HTTPAdapter

        session = requests.Session()
        adapter = HTTPAdapter(
            pool_connections=10,   # distinct host pools
            pool_maxsize=20,       # connections per host
            pool_block=True,       # block instead of creating unbounded conns
            max_retries=Retry(
                total=2,
                backoff_factor=0.3,
                status_forcelist=[502, 503, 504],
            ),
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        return session

    def _initialize_backend(self) -> None:
        backend_errors: list[str] = []

        # Ollama is only used when explicitly requested (EMBEDDING_PROVIDER=ollama).
        # "auto" and "sentence_transformers" both go straight to the local
        # sentence-transformers model (FALLBACK_EMBEDDING_MODEL), so there is no
        # failed Ollama connection attempt delaying start-up.
        if self.provider_mode == "ollama":
            try:
                self._init_ollama_backend()
                return
            except Exception as e:
                backend_errors.append(f"ollama={e}")
                logger.warning(f"Ollama embedding unavailable. Error: {e}")

        if self.provider_mode in {"sentence_transformers", "auto"}:
            try:
                self._init_sentence_transformer_backend()
                return
            except Exception as e:
                backend_errors.append(f"sentence_transformers={e}")
                logger.warning(f"sentence-transformers embedding unavailable. Error: {e}")

        if self.provider_mode not in {"ollama", "sentence_transformers", "auto"}:
            backend_errors.append(f"unsupported provider_mode={self.provider_mode}")
            logger.warning(
                f"Unknown embedding provider '{self.provider_mode}'. Falling back to hash backend."
            )

        self._init_hash_backend(backend_errors)

    def _validate_dimension(self, dimension: int, backend_name: str) -> None:
        if self.required_dimension is not None and dimension != self.required_dimension:
            raise ValueError(
                f"{backend_name} dimension {dimension} does not match existing vector index "
                f"dimension {self.required_dimension}."
            )

    def _validate_runtime_vec(self, vec: list[float]) -> list[float]:
        """Catch a backend silently returning a different dimension mid-run.

        Raising here (instead of just logging) is intentional: the caller
        sites already wrap this in try/except and treat any exception as a
        signal to fail over to the next backend, so a dimension mismatch
        gets routed to fallback the same way a connection error would.
        """
        if self.dimension and len(vec) != self.dimension:
            raise ValueError(
                f"Embedding dimension mismatch: got {len(vec)}, expected {self.dimension}."
            )
        return vec

    def _init_ollama_backend(self) -> None:
        test_vec = self._embed_one_ollama("hello")
        self._validate_dimension(len(test_vec), "Ollama")
        self.backend = "ollama"
        self.dimension = len(test_vec)
        endpoint_label = self.ollama_embedding_endpoint or "/api/embed"
        legacy_label = " (legacy)" if endpoint_label == "/api/embeddings" else ""
        logger.info(f"Detected Ollama embedding endpoint: {endpoint_label}{legacy_label}")
        logger.info(f"Ollama backend active. Dimension: {self.dimension}")

    def _instantiate_sentence_transformer(self, *, local_only: bool):
        """Construct a SentenceTransformer.

        local_only=True  -> offline; succeeds only if the model is already
                            cached on disk. Never hits the network.
        local_only=False -> permitted to download from Hugging Face and
                            populate the local cache.
        """
        from sentence_transformers import SentenceTransformer

        if local_only:
            # Force offline for this attempt so a missing model fails fast
            # instead of silently reaching out to the network.
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
        else:
            # Permit network access for the download attempt. Use pop so a
            # value inherited from the environment doesn't pin us offline.
            os.environ.pop("HF_HUB_OFFLINE", None)
            os.environ.pop("TRANSFORMERS_OFFLINE", None)

        return SentenceTransformer(
            self.fallback_model_name,
            local_files_only=local_only,
            cache_folder=self.model_cache_dir,
        )

    def _build_sentence_transformer(self):
        """Load the fallback model following this order:

            1. Load from local cache (offline, no network).
            2. If absent and downloads are allowed, download from Hugging
               Face into the cache, then load it.
            3. If that fails (no internet, HF down, downloads disabled),
               raise so the caller falls through to the hash backend.
        """
        # --- Step 1: try the local cache first (fast, offline) -------------
        try:
            model = self._instantiate_sentence_transformer(local_only=True)
            logger.info(
                f"Loaded sentence-transformers model from local cache: "
                f"{self.fallback_model_name}"
            )
            return model
        except Exception as local_error:
            logger.info(
                f"sentence-transformers model not found in local cache "
                f"({self.fallback_model_name}): {local_error}"
            )

        # --- Step 2: download from Hugging Face, then load ----------------
        if not self.allow_model_download:
            raise RuntimeError(
                "Fallback embedding model is not cached locally and "
                "EMBEDDING_ALLOW_DOWNLOAD is disabled. Pre-cache the model "
                "or enable downloads."
            )

        logger.info(
            f"Attempting to download sentence-transformers model from "
            f"Hugging Face: {self.fallback_model_name}"
        )
        try:
            # First instantiation with local_files_only=False both downloads
            # into the cache and returns a usable model.
            model = self._instantiate_sentence_transformer(local_only=False)
            logger.info(
                f"Downloaded and cached sentence-transformers model: "
                f"{self.fallback_model_name}"
                + (f" (cache_dir={self.model_cache_dir})" if self.model_cache_dir else "")
            )
            return model
        except Exception as download_error:
            raise RuntimeError(
                f"Failed to download fallback embedding model "
                f"'{self.fallback_model_name}' from Hugging Face: {download_error}"
            ) from download_error

    def _load_sentence_transformer_model(self):
        """Load the ST model into memory only. Does NOT touch self.backend or
        self.dimension — that's _init_sentence_transformer_backend's job.
        Safe to call repeatedly; only builds the model once.
        """
        if self.st_model is None:
            self.st_model = self._build_sentence_transformer()
        return self.st_model

    def _init_sentence_transformer_backend(self) -> None:
        """Loads the model AND activates it as the current backend
        (validates dimension, sets self.backend/self.dimension, logs).
        """
        logger.info(
            f"Loading sentence-transformers model: {self.fallback_model_name}"
        )
        model = self._load_sentence_transformer_model()
        test_vec = model.encode("hello", convert_to_numpy=True)
        self._validate_dimension(len(test_vec), "sentence-transformers")
        previous_backend = self.backend
        self.backend = "sentence_transformers"
        self.dimension = len(test_vec)
        logger.info(
            f"sentence-transformers backend active. Dimension: {self.dimension}"
        )
        if previous_backend and previous_backend != self.backend:
            logger.info(f"Switched embedding backend -> {self.backend}")

    def _init_hash_backend(self, errors: list[str]) -> None:
        if os.getenv("ENV", "production") == "production":
            raise RuntimeError(
                "Refusing to start with hash embeddings in production. "
                "Check EMBEDDING_PROVIDER / OLLAMA_BASE_URL."
            )

        previous_backend = self.backend
        self.backend = self.HASH_BACKEND
        self.st_model = None
        self.dimension = self.DEFAULT_HASH_DIMENSION
        error_summary = "; ".join(errors or []) or "no backend details"
        logger.warning(
            "DEGRADED: hash embedding backend active. "
            "Semantic search is disabled. "
            f"dimension={self.dimension}. "
            f"Backend errors: {error_summary}"
        )
        if previous_backend and previous_backend != self.backend:
            logger.info(f"Switched embedding backend -> {self.backend}")

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        tokens = EmbeddingModel.TOKEN_PATTERN.findall(text.lower())
        if tokens:
            return tokens
        normalized = text.strip().lower()
        return [normalized] if normalized else ["__empty__"]

    def _embed_one_hash(self, text: str) -> list[float]:
        dimension = self.dimension or self.required_dimension or self.DEFAULT_HASH_DIMENSION
        vec = np.zeros(dimension, dtype=np.float32)

        for token in self._tokenize(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
            index = int.from_bytes(digest[:8], "big") % dimension
            sign = 1.0 if digest[8] % 2 == 0 else -1.0
            weight = 1.0 + (digest[9] / 255.0)
            vec[index] += sign * weight

        norm = np.linalg.norm(vec)
        if norm > 0:
            vec /= norm
        return vec.tolist()

    @staticmethod
    def _estimate_token_count(text: str) -> int:
        return max(1, (len(text) + 3) // 4)

    def _embed_one_ollama(
        self,
        text: str,
        batch_number: int | None = None,
        total_batches: int | None = None,
    ) -> list[float]:
        endpoint = self.ollama_embedding_endpoint or "/api/embed"
        url = f"{self.base_url}{endpoint}"
        payload_key = "prompt" if endpoint == "/api/embeddings" else "input"
        payload = {
            "model": self.ollama_model_name,
            payload_key: text,
        }
        safe_payload = {
            "model": self.ollama_model_name,
            f"{payload_key}_characters": len(text),
        }
        batch_label = (
            f"{batch_number}/{total_batches}"
            if batch_number is not None and total_batches is not None
            else "n/a"
        )
        started_at = time.perf_counter()

        logger.debug(
            "Ollama embedding request starting. "
            f"url={url} model={self.ollama_model_name} backend={self.backend} "
            f"batch={batch_label} text_characters={len(text)} "
            f"estimated_tokens={self._estimate_token_count(text)} "
            f"payload={safe_payload}"
        )

        try:
            response = self.http.post(url, json=payload, timeout=60)
        except requests.Timeout as exc:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            logger.error(
                "Ollama embedding network timeout. "
                f"url={url} model={self.ollama_model_name} backend={self.backend} "
                f"batch={batch_label} text_characters={len(text)} "
                f"estimated_tokens={self._estimate_token_count(text)} "
                f"duration_ms={duration_ms} payload={safe_payload} error={exc}"
            )
            raise RuntimeError(f"Ollama embedding network timeout: {exc}") from exc
        except requests.ConnectionError as exc:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            logger.error(
                "Ollama embedding network connection error. "
                f"url={url} model={self.ollama_model_name} backend={self.backend} "
                f"batch={batch_label} text_characters={len(text)} "
                f"estimated_tokens={self._estimate_token_count(text)} "
                f"duration_ms={duration_ms} payload={safe_payload} error={exc}"
            )
            raise RuntimeError(f"Ollama embedding network error: {exc}") from exc
        except requests.RequestException as exc:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            logger.error(
                "Ollama embedding request failed before receiving a response. "
                f"url={url} model={self.ollama_model_name} backend={self.backend} "
                f"batch={batch_label} text_characters={len(text)} "
                f"estimated_tokens={self._estimate_token_count(text)} "
                f"duration_ms={duration_ms} payload={safe_payload} error={exc}"
            )
            raise RuntimeError(f"Ollama embedding request error: {exc}") from exc

        duration_ms = int((time.perf_counter() - started_at) * 1000)
        response_body = response.text
        if (
            self.ollama_embedding_endpoint is None
            and endpoint == "/api/embed"
            and response.status_code == 404
        ):
            logger.warning(
                "Ollama /api/embed endpoint returned 404; retrying legacy "
                "/api/embeddings endpoint once."
            )
            self.ollama_embedding_endpoint = "/api/embeddings"
            return self._embed_one_ollama(
                text,
                batch_number=batch_number,
                total_batches=total_batches,
            )

        if self.ollama_embedding_endpoint is None:
            self.ollama_embedding_endpoint = endpoint

        if response.status_code >= 400:
            logger.error(
                "Ollama embedding server error. "
                f"url={url} status_code={response.status_code} "
                f"model={self.ollama_model_name} backend={self.backend} "
                f"batch={batch_label} text_characters={len(text)} "
                f"estimated_tokens={self._estimate_token_count(text)} "
                f"duration_ms={duration_ms} payload={safe_payload} "
                f"response_body={response_body}"
            )
            raise RuntimeError(
                "Ollama embedding failed\n"
                f"Status: {response.status_code}\n"
                f"Response: {response_body}"
            )

        logger.debug(
            "Ollama embedding request completed. "
            f"url={url} status_code={response.status_code} "
            f"model={self.ollama_model_name} backend={self.backend} "
            f"batch={batch_label} text_characters={len(text)} "
            f"estimated_tokens={self._estimate_token_count(text)} "
            f"duration_ms={duration_ms}"
        )

        data = response.json()
        if endpoint == "/api/embeddings":
            vec = data["embedding"]
        else:
            vec = data["embeddings"][0]

        expected_dimension = self.dimension or self.required_dimension
        if expected_dimension is not None and len(vec) != expected_dimension:
            raise ValueError(
                f"Ollama embedding dimension mismatch: got {len(vec)}, "
                f"expected {expected_dimension}."
            )
        return vec

    def _embed_ollama_batch(
        self,
        texts: list[str],
        batch_number: int,
        total_batches: int,
    ) -> list[list[float]]:
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                logger.info(
                    f"Embedding batch {batch_number}/{total_batches} "
                    f"({len(texts)} texts)"
                )
                vectors = [
                    self._validate_runtime_vec(
                        self._embed_one_ollama(
                            text,
                            batch_number=batch_number,
                            total_batches=total_batches,
                        )
                    )
                    for text in texts
                ]
                return vectors
            except Exception as exc:
                logger.warning(
                    f"Ollama embedding batch {batch_number}/{total_batches} "
                    f"failed on attempt {attempt}/{max_attempts}: {exc}"
                )
                if attempt >= max_attempts:
                    raise
                time.sleep(2 ** (attempt - 1))

        raise RuntimeError(
            f"Ollama embedding batch {batch_number}/{total_batches} failed unexpectedly."
        )

    def _embed_one_st(self, text: str) -> list[float]:
        model = self._load_sentence_transformer_model()
        vec = model.encode(text, convert_to_numpy=True)
        return vec.tolist()

    def warm_up_fallback(self) -> bool:
        """Eagerly load (and if needed download) the SentenceTransformer
        fallback model into memory, WITHOUT changing the active backend.

        In ``auto`` mode Ollama is the primary backend and the ST model is
        only loaded lazily the first time Ollama fails at runtime. That first
        post-failure request would otherwise pay the full load/download cost
        inline. Calling this at startup moves that cost off the request path.

        Safe to call regardless of the active backend. Returns True if the
        fallback model is loaded and ready, False if it could not be prepared
        (e.g. not cached and no network) — in which case the runtime path
        will still fall through to the hash backend as before.

        This never raises: warm-up is best-effort and must not break startup.
        """
        # If sentence-transformers is already the active backend, the model
        # is loaded; nothing to warm.
        if self.backend == "sentence_transformers" or self.st_model is not None:
            return True

        # Don't bother warming if ST can't be the fallback for this config.
        if self.provider_mode not in {"ollama", "auto"}:
            return self.st_model is not None

        try:
            self._load_sentence_transformer_model()
            logger.info(
                "[EmbeddingModel] Fallback sentence-transformers model warmed "
                f"up and ready ({self.fallback_model_name})."
            )
            return True
        except Exception as exc:
            logger.warning(
                "[EmbeddingModel] Fallback model warm-up skipped: "
                f"{exc}. Runtime fallback will use hash backend if Ollama fails."
            )
            return False

    def _switch_from_ollama(self, error: Exception) -> None:
        logger.warning(
            f"Ollama failed during embedding request. "
            f"Falling back to sentence-transformers or hash backend. Error: {error}"
        )
        try:
            self._init_sentence_transformer_backend()
        except Exception as fallback_error:
            self._init_hash_backend(
                [
                    f"ollama_runtime={error}",
                    f"sentence_transformers_runtime={fallback_error}",
                ]
            )

    def _embed_one(self, text: str, _depth: int = 0) -> list[float]:
        # _depth is a LOCAL recursion counter, not an instance attribute.
        # This instance is shared across concurrent asyncio.to_thread()
        # calls from different requests, so a self.* counter would be a
        # race condition. A call-stack-local counter avoids that entirely.
        if _depth > self.MAX_FALLBACK_DEPTH:
            logger.error(
                "[EmbeddingModel] Max fallback depth exceeded for this call; "
                "forcing hash backend for this text."
            )
            return self._embed_one_hash(text)

        if self.backend == "ollama":
            try:
                vec = self._embed_one_ollama(text)
                return self._validate_runtime_vec(vec)
            except Exception as e:
                self._switch_from_ollama(e)
                return self._embed_one(text, _depth=_depth + 1)

        if self.backend == "sentence_transformers":
            try:
                vec = self._embed_one_st(text)
                return self._validate_runtime_vec(vec)
            except Exception as e:
                logger.warning(
                    f"sentence-transformers failed during embedding request. "
                    f"Switching to hash backend. Error: {e}"
                )
                self._init_hash_backend([f"sentence_transformers_runtime={e}"])
                return self._embed_one_hash(text)

        return self._embed_one_hash(text)

    def embed(
        self,
        texts: List[str],
        batch_size: int | None = None,
        show_progress: bool = True,
    ) -> np.ndarray:
        if not texts:
            if self.dimension is None:
                return np.empty((0, 0), dtype=np.float32)
            return np.empty((0, self.dimension), dtype=np.float32)

        if self.backend == "sentence_transformers":
            try:
                model = self._load_sentence_transformer_model()
                vectors = model.encode(
                    texts,
                    batch_size=batch_size or self.embedding_batch_size,
                    show_progress_bar=show_progress,
                    convert_to_numpy=True,
                )
                if self.dimension and vectors.shape[1] != self.dimension:
                    raise ValueError(
                        f"Embedding dimension mismatch: got {vectors.shape[1]}, "
                        f"expected {self.dimension}."
                    )
                return np.array(vectors, dtype=np.float32)
            except Exception as e:
                logger.warning(
                    f"sentence-transformers batch embedding failed. "
                    f"Switching to hash backend. Error: {e}"
                )
                self._init_hash_backend([f"sentence_transformers_batch={e}"])
                return np.array(
                    [self._embed_one_hash(text) for text in texts],
                    dtype=np.float32,
                )

        if self.backend == "ollama":
            try:
                configured_batch_size = max(1, int(batch_size or self.embedding_batch_size))
                total_batches = (len(texts) + configured_batch_size - 1) // configured_batch_size
                vectors: list[list[float]] = []
                for start in range(0, len(texts), configured_batch_size):
                    end = min(start + configured_batch_size, len(texts))
                    batch_number = (start // configured_batch_size) + 1
                    batch_vectors = self._embed_ollama_batch(
                        texts[start:end],
                        batch_number=batch_number,
                        total_batches=total_batches,
                    )
                    vectors.extend(batch_vectors)
                arr = np.array(vectors, dtype=np.float32)
                if self.dimension and arr.shape[1] != self.dimension:
                    raise ValueError(
                        f"Embedding dimension mismatch: got {arr.shape[1]}, "
                        f"expected {self.dimension}."
                    )
                return arr
            except Exception as e:
                logger.warning(
                    f"Ollama batch embedding failed. "
                    f"Falling back to sentence-transformers or hash backend. Error: {e}"
                )
                self._switch_from_ollama(e)
                return self.embed(
                    texts,
                    batch_size=batch_size,
                    show_progress=show_progress,
                )

        return np.array(
            [self._embed_one_hash(text) for text in texts],
            dtype=np.float32,
        )

    def embed_single(self, text: str) -> np.ndarray:
        return np.array(self._embed_one(text), dtype=np.float32)

    def close(self) -> None:
        self.http.close()
