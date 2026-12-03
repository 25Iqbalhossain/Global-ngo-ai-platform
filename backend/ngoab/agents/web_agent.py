import re
from typing import List
from ngoab.utils.logger import logger
from ngoab.utils.url_safety import UnsafeURL, assert_public_url


class WebAgent:
    """
    Handles on-demand URL reading when the knowledge base lacks sufficient context.
    Detects URLs in queries and fetches their text content via httpx.
    Live scraping is disabled by default; enable WEB_AGENT_LIVE_SCRAPING_ENABLED=true in .env.
    """

    URL_PATTERN = re.compile(r"https?://[^\s]+")
    DISABLED_MESSAGE = "Live URL reading is currently disabled."

    def __init__(self):
        try:
            from ngoab.config.settings import settings
            self._enabled = bool(getattr(settings, "web_agent_live_scraping_enabled", False))
        except Exception:
            self._enabled = False
        logger.info(f"WebAgent initialized (live_scraping={self._enabled}).")

    def extract_urls(self, text: str) -> List[str]:
        """Extract all URLs found in a text string."""
        return self.URL_PATTERN.findall(text)

    @staticmethod
    def _fetch_text(httpx, url: str, max_redirects: int = 3) -> str:
        """GET with manual redirect handling so EVERY hop is validated, not just the first URL."""
        current = url
        for _ in range(max_redirects + 1):
            assert_public_url(current)
            resp = httpx.get(current, timeout=15, follow_redirects=False)
            if resp.is_redirect and resp.headers.get("location"):
                current = str(httpx.URL(current).join(resp.headers["location"]))
                continue
            resp.raise_for_status()
            text = re.sub(r"<[^>]+>", " ", resp.text)
            return re.sub(r"\s+", " ", text).strip()
        raise UnsafeURL("too many redirects")

    def run(self, urls: List[str], max_pages: int = 5) -> List[dict] | str:
        """
        Fetch a list of URLs and return their text content.
        If live scraping is disabled, returns a friendly message string.
        """
        if not urls:
            return []

        if not self._enabled:
            logger.info("[WebAgent] Live scraping is disabled; returning status message.")
            return self.DISABLED_MESSAGE

        import httpx
        results: list[dict] = []
        for url in urls[:max_pages]:
            try:
                text = self._fetch_text(httpx, url)
                results.append({"url": url, "text": text[:5000]})
                logger.info(f"[WebAgent] Fetched {url} ({len(text)} chars)")
            except UnsafeURL as exc:
                # SSRF guard (unified platform): never fetch private / internal addresses.
                logger.warning(f"[WebAgent] Blocked unsafe URL {url}: {exc}")
            except Exception as exc:
                logger.warning(f"[WebAgent] Failed to fetch {url}: {exc}")

        logger.info(f"[WebAgent] Returned {len(results)} page(s).")
        return results
