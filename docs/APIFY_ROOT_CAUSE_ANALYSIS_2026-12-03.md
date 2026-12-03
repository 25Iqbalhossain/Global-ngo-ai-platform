# Apify integration root-cause analysis — 2026-12-03

## Reproduced code-path findings

- Configuration defaults `WEB_SEARCH_PROVIDER=apify`, but `build_provider()` returns `None` when `APIFY_TOKEN` is empty. The Web Agent then reports an unconfigured/disabled state; setting `WEB_AGENT_ENABLED=true` alone cannot enable Apify.
- The existing adapter sends a single `run-sync-get-dataset-items` request and catches every exception as the same generic `SearchError`. This hides authentication failures, actor access errors, invalid input, quota/rate-limit errors, timeouts, malformed responses, and dataset failures.
- The adapter hardcodes a Google Search Actor input (`queries`, `maxPagesPerQuery`) and assumes a response shaped as a list of objects containing `organicResults` or `nonPromotedSearchResults`. It does not validate the approved actor schema or normalize the documented dataset API response.
- No run ID, actor status, dataset ID, usage, provider trace, or terminal state is persisted or returned. A successful HTTP response is therefore treated as success without independently proving a successful run.
- The frontend has an Apify service and operations page, but the inspected gateway route set does not provide the expected `/scraping/apify/*` endpoints in the active unified API. That is a disconnected frontend execution path.
- The available repository evidence contains mocked Apify coverage only. No live token, account permission, actor access, billing, DNS/TLS, or real dataset retrieval has been verified in this environment.

## Official API alignment

Apify documents Actor run, run status, abort, and dataset retrieval as separate API resources. Its official Python client also exposes async Actor calls and dataset `list_items()` operations. The implementation should therefore retain run identity and terminal state instead of collapsing the lifecycle into an opaque request.

References: [Apify API v2](https://docs.apify.com/api/v2), [official Python client](https://docs.apify.com/api/client/python).

## Verification status

Live integration is blocked until an operator supplies a valid token and confirms an approved Actor, account limits, and permitted spend. Mock transport tests are not evidence of live success.
