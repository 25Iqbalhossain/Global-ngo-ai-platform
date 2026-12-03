# Agent Workflow

## Selection
1. **Explicit** (`agent_id` or `/agents/{id}/chat`): exactly that agent runs; no routing.
2. **Auto** (NGO agent): `IntentClassifier` returns `knowledge | analytics | web | smalltalk` with confidence and reasons.
   - Composer's parser says "I understood this as a statistics question" → analytics. Cue lexicons (EN/BN/Banglish) handle the rest: "latest / news / website / http…" → web; "how to / fee / law / কীভাবে" → knowledge.
   - A short follow-up ("and by gender?") sticks to the previous agent; analytics follow-ups are combined with the previous question when the subject can be inferred.

## Execution
```
permission check → run ONE specialist (timeout, error isolation)
   knowledge ungrounded + web configured + user may search → chain to Web agent
   analytics did not understand the question               → chain to Knowledge agent
→ save conversation/messages → response with routing + sources + warnings
```
Chaining happens only in those two cases; `routing.chain` and `agents_invoked` always show what ran. A denied permission returns 403 for explicit calls and a polite denial inside auto chains.

## Analytics agent specifics
Banglish→English bridge → Composer rules → spec → SQL guard → read-only SQL → KPIs, chart, table, narrative, insights. The SQL is exposed as a source and a "Show query" toggle. LLM fallback only if `allow_llm_fallback=true` and enabled in config.

## Web agent specifics
Provider (`duckduckgo|brave|tavily|searxng`) → results → URL safety check (public IPs only, redirects re-validated) → cited summary. With `WEB_SEARCH_PROVIDER=none` the agent reports itself as `disabled`/unconfigured and answers only for URLs the user pastes (if live scraping is enabled).

## Streaming
`start` → `routing` → `chunk`* → `done`. Analytics/web results arrive in `done`.
