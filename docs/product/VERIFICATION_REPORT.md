# Phase 1 follow-up verification

- Inherited repository contains two test suites and five product documents; no Git metadata.
- New change: production legacy public chat endpoints are not mounted; WebSocket closes with 1008 before accept. Legacy Composer authorization cannot be disabled in production. Development compatibility remains configurable.
- Added three regression tests. Full pytest attempted before and after patch; collection blocked by missing sqlglot. pip installation unsuccessful (no available distribution in environment).
- Frontend build attempted: missing vite/client and node type definitions. Offline npm ci failed because required dependencies were not cached. No frontend code changed.
- Static AST parse of all 159 backend Python files using UTF-8-sig succeeded. Static checks do not prove runtime security.
- No actual PostgreSQL, MySQL, OpenSearch, Redis, Docker, LLM, or network integration verification performed.
- No populated .env or runtime auth/platform databases found in current archive. Historical exposure requires operator rotation confirmation. Limited pattern scan is not a full audit.
- Remaining P0: clean dependency installation, regression execution, complete route/UI audit, session isolation, upload limits, quota enforcement, CI, external security review.
- Deployment impact: production public widget clients must migrate; development endpoints remain available. No global launch claim.


## Subsequent increment
See [Phase 2 incremental delivery](PHASE_2_INCREMENT_REPORT.md) for current column authorization, CI, compatibility decisions and verification limits. Historical status above is not evidence of a current passing test run.
