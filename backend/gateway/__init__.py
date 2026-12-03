"""Global NGO AI Assistance Platform: unified gateway.

Wraps two existing, independent engines as internal modules:
  * ngoab     - NGOAB Knowledge Assistant (RAG: OpenSearch + Redis + OpenAI)
  * composer  - NGO Report Composer (deterministic NL -> SQL analytics, read-only)
and adds: one FastAPI app, one auth/RBAC layer, an intent-routing agent orchestrator,
a Web research agent, conversation history and per-subsystem health.
"""
__version__ = "1.0.0"
