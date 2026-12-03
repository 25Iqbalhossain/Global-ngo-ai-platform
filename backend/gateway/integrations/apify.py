from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit
import hashlib
import time
import asyncio
import logging

import httpx

logger = logging.getLogger(__name__)


class ApifyError(RuntimeError):
    def __init__(self, code: str, message: str, *, status: int | None = None):
        super().__init__(message); self.code = code; self.status = status


@dataclass(frozen=True)
class ApprovedActor:
    actor_id: str
    name: str
    max_results: int = 10


APPROVED_ACTORS = {"apify~google-search-scraper": ApprovedActor("apify~google-search-scraper", "Google Search", 10)}


class ApifyService:
    base_url = "https://api.apify.com/v2"

    _cache: dict[str, tuple[float, list[dict]]] = {}
    _cache_lock = asyncio.Lock()

    def __init__(self, token: str, *, actor_id: str = "apify~google-search-scraper", timeout: float = 60,
                 max_total_charge_usd: float = 0.50, max_search_results: int = 5, cache_ttl_seconds: int = 3600,
                 transport: httpx.AsyncBaseTransport | None = None):
        if not token.strip(): raise ApifyError("missing_token", "APIFY_TOKEN is not configured")
        if max_total_charge_usd < 0.50: raise ApifyError("invalid_cost_limit", "Apify maxTotalChargeUsd must be at least $0.50")
        if actor_id not in APPROVED_ACTORS: raise ApifyError("actor_not_approved", "The selected Actor is not approved")
        self.token = token; self.actor = APPROVED_ACTORS[actor_id]; self.timeout = timeout; self.transport = transport
        self.max_total_charge_usd = max_total_charge_usd; self.max_search_results = min(max_search_results, self.actor.max_results); self.cache_ttl_seconds = cache_ttl_seconds

    def _headers(self) -> dict[str, str]: return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    async def test_connection(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport, trust_env=False) as client:
                response = await client.get(f"{self.base_url}/users/me", headers=self._headers())
            if response.status_code in (401, 403): raise ApifyError("authentication_failed", "Apify rejected the configured token", status=response.status_code)
            response.raise_for_status()
            return {"status": "ok", "provider": "apify"}
        except ApifyError: raise
        except httpx.TimeoutException as exc: raise ApifyError("network_timeout", "Apify connection timed out") from exc
        except httpx.HTTPError as exc: raise ApifyError("network_error", "Could not reach Apify") from exc

    async def search(self, query: str, limit: int = 5) -> list[dict]:
        limit = min(max(1, limit), self.max_search_results, self.actor.max_results)
        cache_key = hashlib.sha256(f"{self.actor.actor_id}|{query.strip().lower()}|{limit}".encode()).hexdigest()
        if self.cache_ttl_seconds:
            async with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached and time.monotonic() - cached[0] < self.cache_ttl_seconds:
                    logger.info("Apify search cache hit actor=%s limit=%s", self.actor.actor_id, limit)
                    return [dict(row) for row in cached[1]]
        # Google Search Scraper accepts the documented `queries` and `maxPagesPerQuery`
        # fields. Result bounding is enforced locally after dataset normalization.
        payload = {"queries": " ".join(query.split())[:500], "maxPagesPerQuery": 1}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport, follow_redirects=False, trust_env=False) as client:
                response = await client.post(f"{self.base_url}/actors/{self.actor.actor_id}/run-sync-get-dataset-items",
                                              params={"maxTotalChargeUsd": f"{self.max_total_charge_usd:.2f}"}, headers={**self._headers(), "Content-Type": "application/json"}, json=payload)
            if response.status_code in (401, 403): raise ApifyError("authentication_failed", "Apify rejected the configured token", status=response.status_code)
            if response.status_code == 429: raise ApifyError("rate_limited", "Apify rate limit exceeded", status=429)
            if response.status_code >= 400:
                detail = "Approved Apify Actor could not be started"
                try:
                    body = response.json(); error = body.get("error") if isinstance(body, dict) else None
                    detail = (error or {}).get("message") or (error or {}).get("type") or detail
                except ValueError: pass
                raise ApifyError("actor_start_failed", detail[:240], status=response.status_code)
            items = response.json()
            if not isinstance(items, list): raise ApifyError("invalid_dataset", "Apify returned an unexpected dataset shape")
            out: list[dict] = []
            seen: set[str] = set()
            for row in items:
                for item in row.get("organicResults", row.get("nonPromotedSearchResults", [])) if isinstance(row, dict) else []:
                    url = str(item.get("url", "")); parsed = urlsplit(url)
                    if parsed.scheme not in {"http", "https"} or not parsed.hostname or url in seen: continue
                    seen.add(url); out.append({"title": str(item.get("title", ""))[:300], "url": url, "snippet": str(item.get("description", ""))[:500]})
                    if len(out) >= limit: break
                if len(out) >= limit: break
            if self.cache_ttl_seconds:
                async with self._cache_lock: self._cache[cache_key] = (time.monotonic(), [dict(row) for row in out])
            return out
        except ApifyError: raise
        except (httpx.TimeoutException, httpx.NetworkError) as exc: raise ApifyError("network_error", "Apify request failed before dataset retrieval") from exc
        except (ValueError, TypeError) as exc: raise ApifyError("response_parse_failed", "Apify response could not be parsed") from exc
