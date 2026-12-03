"""Pluggable web-search providers for the Web agent.

The original WebAgent could only read URLs it was handed. Research needs search, so this module adds
provider adapters behind one tiny interface. Which one runs is an operator decision (WEB_SEARCH_PROVIDER);
the default `none` keeps the platform's original "no outbound web access unless enabled" posture.

  duckduckgo  no key; scrapes the public HTML endpoint (best effort, may be rate limited)
  brave       Brave Search API   (BRAVE_API_KEY)
  tavily      Tavily search API  (TAVILY_API_KEY)
  searxng     self-hosted SearXNG with JSON output enabled (SEARXNG_URL), the privacy-friendly choice
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

from gateway.config import PlatformSettings


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str = ""


class WebSearchProvider(Protocol):
    name: str

    async def search(self, query: str, limit: int) -> list[SearchHit]: ...


class SearchError(RuntimeError):
    pass


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


class _Base:
    name = ""

    def __init__(self, timeout: float = 10.0, transport: httpx.AsyncBaseTransport | None = None):
        self.timeout = timeout
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout, transport=self.transport, follow_redirects=True,
                                 headers={"User-Agent": "GlobalNGOPlatform/1.0 (+research assistant)"})

    async def _req(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            async with self._client() as c:
                r = await c.request(method, url, **kw)
                r.raise_for_status()
                return r
        except httpx.HTTPError as exc:
            raise SearchError(f"{self.name} search failed: {type(exc).__name__}") from exc


class DuckDuckGoProvider(_Base):
    name = "duckduckgo"
    _A = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
    _S = re.compile(r'class="result__snippet"[^>]*>(.*?)</a>', re.S)

    async def search(self, query: str, limit: int) -> list[SearchHit]:
        r = await self._req("POST", "https://html.duckduckgo.com/html/", data={"q": query})
        links = self._A.findall(r.text)
        snippets = self._S.findall(r.text)
        hits: list[SearchHit] = []
        for i, (href, title) in enumerate(links):
            url = href
            if "uddg=" in href:
                qs = parse_qs(urlsplit(html.unescape(href)).query)
                url = unquote(qs.get("uddg", [href])[0])
            if url.startswith("//"):
                url = "https:" + url
            if not url.startswith("http"):
                continue
            hits.append(SearchHit(_clean(title), url, _clean(snippets[i]) if i < len(snippets) else ""))
            if len(hits) >= limit:
                break
        return hits


class BraveProvider(_Base):
    name = "brave"

    def __init__(self, api_key: str, **kw):
        super().__init__(**kw)
        self.api_key = api_key

    async def search(self, query: str, limit: int) -> list[SearchHit]:
        r = await self._req("GET", "https://api.search.brave.com/res/v1/web/search",
                            params={"q": query, "count": limit}, headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"})
        items = (r.json().get("web") or {}).get("results") or []
        return [SearchHit(_clean(i.get("title", "")), i.get("url", ""), _clean(i.get("description", ""))) for i in items[:limit] if i.get("url")]


class TavilyProvider(_Base):
    name = "tavily"

    def __init__(self, api_key: str, **kw):
        super().__init__(**kw)
        self.api_key = api_key

    async def search(self, query: str, limit: int) -> list[SearchHit]:
        r = await self._req("POST", "https://api.tavily.com/search", json={"query": query, "max_results": limit},
                            headers={"Authorization": f"Bearer {self.api_key}"})
        items = r.json().get("results") or []
        return [SearchHit(_clean(i.get("title", "")), i.get("url", ""), _clean(i.get("content", ""))[:500]) for i in items[:limit] if i.get("url")]


class SearxngProvider(_Base):
    name = "searxng"

    def __init__(self, base_url: str, **kw):
        super().__init__(**kw)
        self.base_url = base_url.rstrip("/")

    async def search(self, query: str, limit: int) -> list[SearchHit]:
        r = await self._req("GET", f"{self.base_url}/search", params={"q": query, "format": "json"})
        items = r.json().get("results") or []
        return [SearchHit(_clean(i.get("title", "")), i.get("url", ""), _clean(i.get("content", ""))[:500]) for i in items[:limit] if i.get("url")]


class ApifyProvider(_Base):
    name = "apify"

    def __init__(self, token: str, *, max_total_charge_usd: float = 0.50, max_search_results: int = 5,
                 cache_ttl_seconds: int = 3600, **kw):
        super().__init__(**kw)
        self.token = token
        self.max_total_charge_usd = max_total_charge_usd
        self.max_search_results = max_search_results
        self.cache_ttl_seconds = cache_ttl_seconds

    async def search(self, query: str, limit: int) -> list[SearchHit]:
        from gateway.integrations.apify import ApifyError, ApifyService
        try:
            rows = await ApifyService(self.token, timeout=min(300, max(10, self.timeout)),
                                      max_total_charge_usd=self.max_total_charge_usd,
                                      max_search_results=self.max_search_results,
                                      cache_ttl_seconds=self.cache_ttl_seconds,
                                      transport=self.transport).search(query, limit)
            return [SearchHit(r["title"], r["url"], r["snippet"]) for r in rows]
        except ApifyError as exc:
            raise SearchError(f"Apify {exc.code}: {exc}") from exc


def build_provider(s: PlatformSettings, transport: httpx.AsyncBaseTransport | None = None) -> WebSearchProvider | None:
    """Returns None when web search is not configured (or its key / URL is missing)."""
    name = (s.web_search_provider or "none").strip().lower()
    kw = {"timeout": s.web_search_timeout_seconds, "transport": transport}
    if name == "apify" and s.apify_token:
        return ApifyProvider(s.apify_token, timeout=s.apify_timeout_seconds,
                             max_total_charge_usd=s.apify_max_total_charge_usd,
                             max_search_results=s.apify_max_search_results,
                             cache_ttl_seconds=s.apify_cache_ttl_seconds, transport=transport)
    if name == "duckduckgo":
        return DuckDuckGoProvider(**kw)
    if name == "brave" and s.brave_api_key:
        return BraveProvider(s.brave_api_key, **kw)
    if name == "tavily" and s.tavily_api_key:
        return TavilyProvider(s.tavily_api_key, **kw)
    if name == "searxng" and s.searxng_url:
        return SearxngProvider(s.searxng_url, **kw)
    return None
