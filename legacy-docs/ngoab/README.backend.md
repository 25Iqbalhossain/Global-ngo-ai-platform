# NGOAB Knowledge Assistant — Backend

A fast, grounded question-answering chatbot for the **NGO Affairs Bureau (NGOAB) knowledge base**: the portal user manuals, the laws / gazette notifications (e.g. the Foreign Donations Act 2016 and its 2025 amendment ordinance), the system SRS, and **any other document you add later**.

- Answers **only** from the documents you ingest (hybrid BM25 + vector search over OpenSearch, then one OpenAI call). It never answers from general knowledge.
- Works across documents and languages: ask in Bangla, English or Banglish about a Bangla manual **or** an English law / SRS and get the answer in *your* language.
- Understands and replies in **Bangla**, **English** and **Banglish** (Bangla typed with English letters). Ask in Banglish, get a Banglish answer.
- Runs on **OpenAI `gpt-4o-mini` only** — no Groq / Gemini / Ollama. Embeddings come from a local sentence-transformers model.
- Built for **5–6 second answers**: one LLM call per question, streamed word-by-word.

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [How a question is answered](#how-a-question-is-answered)
3. [Languages: Bangla, English, Banglish](#languages-bangla-english-banglish)
4. [Prompts and fallback messages (where to edit)](#prompts-and-fallback-messages-where-to-edit)
5. [Teaching the bot new words (glossary)](#teaching-the-bot-new-words-glossary)
6. [Environment Variables](#environment-variables)
7. [Adding documents to the knowledge base](#adding-documents-to-the-knowledge-base)
8. [Checking speed and quality](#checking-speed-and-quality)
9. [Running Tests](#running-tests)
10. [Troubleshooting](#troubleshooting)
11. [Project Structure](#project-structure)

---

## Quick Start

Requirements: Python 3.10+, an **OpenSearch** server, a **Redis** server (chat memory), an **OpenAI API key**.

```bash
cd backend

# 1. Virtual environment
python -m venv .venv
source .venv/bin/activate          # Linux / macOS
# .\.venv\Scripts\Activate.ps1     # Windows PowerShell

# 2. Dependencies
python -m pip install --upgrade pip setuptools wheel
pip install -r requirements.txt

# 3. Configure
cp .env.example .env               # Windows: Copy-Item .env.example .env
#    then edit .env and set at least:
#      DEFAULT_ADMIN_USERNAME / DEFAULT_ADMIN_PASSWORD
#      OPENAI_API_KEY
#      OPENSEARCH_HOSTS (+ username / password if needed)
#      REDIS_URL

# 4. Create the admin user
python scripts/create_admin.py

# 5. Ingest the documents (IMPORTANT: use --clear the first time after upgrading)
python scripts/ingest_documents.py --clear

# 6. Start the server
uvicorn main:app --host 0.0.0.0 --port 8000
```

API: **http://localhost:8000** · Swagger: **http://localhost:8000/docs**

> **Upgrading from the previous version?** You must re-ingest with `--clear` (step 5). Chunks now carry the document name and a heading breadcrumb (so "Step 1" of FD-1 and FD-8, or a section of the Act and a section of the SRS, are no longer confused) and the old index does not have that.

---

## How a question is answered

```
question
  ├─ empty?                    → friendly prompt                         (no LLM)
  ├─ "hi / thanks / who are you" → instant reply in the user's language   (no LLM)
  ├─ "what did I ask before?"  → answered from chat memory                (no LLM)
  ├─ retrieval                                                            (no LLM, ~0.2–0.5 s)
  │    1. glossary expansion: "registration fee koto?" → + নিবন্ধন ফি ভ্যাট …
  │    2. hybrid search (BM25 + vectors) in OpenSearch
  │    3. fast Bangla-aware re-scoring (section title, FD-form code, term overlap)
  │    4. document diversity: a relevant second document (e.g. the Act) is never crowded out by the manual
  ├─ nothing found             → polished fallback message                (no LLM)
  └─ ONE streamed gpt-4o-mini call
        ├─ real answer         → streamed to the user
        └─ "not in manual" / "off-topic" signal → polished fallback       (no 2nd LLM call)
```

The old pipeline could make up to **four** sequential OpenAI calls per question (greeting check, answer, retry with the next chunk window, fallback agent) and ran a slow cross-encoder reranker. The new one makes **at most one**.

Rough time budget on a normal CPU server (typical, not guaranteed — see [Checking speed](#checking-speed-and-quality)):

| Stage | Time |
|---|---|
| Glossary expansion + embedding + OpenSearch + re-scoring | 0.2 – 0.6 s |
| OpenAI time-to-first-word (streamed) | 0.6 – 1.2 s |
| Writing the answer (Bangla ≈ 150–300 tokens) | 2 – 4 s |
| **Total** | **≈ 3 – 6 s** (first words appear after ≈ 1–2 s) |

What makes it fast: one LLM call · answer capped at 700 tokens · de-duplicated, smaller prompt context · no cross-encoder · no second retrieval pass unless the first looks weak · fallbacks are canned (no extra call) · embedding model + OpenSearch warmed up at start-up · streaming in both the dashboard and the widget.

---

## Languages: Bangla, English, Banglish

| User writes | Example | Bot replies |
|---|---|---|
| Bangla script | `নিবন্ধন ফি কত?` | Bangla |
| English | `How much is the registration fee?` | English |
| Banglish | `registration fee koto?` | **Banglish** (e.g. "Bangladeshi NGO-r nibondhon fee 50,000 taka…") |
| Mixed, Bangla-built sentence | `FD-6 form কিভাবে submit করব?` | Bangla |
| Mixed, English-built sentence | `How to upload নথি in FD-1?` | English |
| Very short follow-up (`kobe?`) | | same language as the previous turn |

- Detection is in `app/utils/language_detector.py` + `app/utils/banglish.py` (a word list of romanised Bangla; no model call).
- **Fallbacks, greetings, memory answers and error messages are all localized** in the three styles (`_MESSAGES` in `language_detector.py`).
- Banglish spelling is free-form ("kivabe / kibhabe / kibabe"). The query expander compares a normalised "skeleton" of each word, so spelling variants of the portal's vocabulary still match.
- **Design choice:** in a Banglish answer the *names of buttons/menus* the user has to find on screen stay in Bangla script inside quotes (e.g. click "নিবন্ধন করুন"), because that is exactly how they appear on the portal. Everything else is in English letters. To make it 100 % Latin, delete that bullet in the "Banglish rules" of `app/prompts/system_prompt.py`.

---

## Prompts and fallback messages (where to edit)

| What | File |
|---|---|
| Bot identity, grounding rules, how to use several documents (manual / law / SRS), language rules, Banglish spelling list, answer style | `backend/app/prompts/system_prompt.py` |
| Per-question prompt (language reminder, memory, excerpts, question) + verbatim mode for fees | `backend/app/prompts/qa_prompt.py` |
| Every user-facing message (no-info, off-topic, greeting, thanks, errors, busy…) in Bangla / English / Banglish | `backend/app/utils/language_detector.py` → `_MESSAGES` |
| What the knowledge base is about (topic lists inside those messages) | `backend/app/config/knowledge_base.json` |
| Which "small talk" is recognised | `backend/app/agents/greeting_agent.py` |
| How the fallback is chosen / related-topic suggestions | `backend/app/agents/fallback_agent.py` |

The model never writes the fallback text itself. It outputs a short signal (`__NOT_IN_MANUAL__` or `__OUT_OF_SCOPE__`), the code swaps in the polished localized message, and if retrieval found nearby sections it also suggests them ("You may be looking for: …").

---

## Teaching the bot new words (glossary)

`backend/app/config/domain_vocabulary.json` maps what people type to the Bangla terms used in the manual. Each entry:

```json
{
  "id": "fee",
  "en":    ["fee", "fees", "charge", "cost", "how much"],
  "roman": ["fi", "fee", "khoroch", "dam"],
  "bn":    ["ফি", "খরচ", "চার্জ", "টাকা"],
  "expand": "নিবন্ধন ফি ভ্যাট মোট পেমেন্ট টাকা ফি",
  "expand_en": "registration fee VAT payment amount Taka",
  "scope": true
}
```

If the question contains any `en`/`roman`/`bn` word, the `expand` (Bangla terms) **and** `expand_en` (English terms) are added to the search query, so the question finds Bangla and English documents alike. Put in `expand_en` the exact English wording your English documents use (e.g. `10 (ten) years`). `scope: true` marks a concept as specific to this knowledge base (used to stop the bot from calling a real question "off-topic"); use `false` for generic words such as "report" or "time". If users keep writing a word the bot misses, add it here — **no code change and no re-ingest needed**, just restart.

---

## Environment Variables

Copy `backend/.env.example` → `backend/.env`. The important ones:

| Variable | Default | Meaning |
|---|---|---|
| `DEFAULT_ADMIN_USERNAME` / `DEFAULT_ADMIN_PASSWORD` | — (required) | Admin login |
| `PROVIDER_NAME` | `openai` | Keep `openai` |
| `OPENAI_API_KEY` | — (required) | Your OpenAI key |
| `OPENAI_MODEL_NAME` | `gpt-4o-mini` | Chat model |
| `LLM_MAX_OUTPUT_TOKENS` | `700` | Max answer length. **Lower = faster** (e.g. 500) |
| `LLM_REQUEST_TIMEOUT_SECONDS` | `15` | Retry once if OpenAI is slower than this |
| `EMBEDDING_PROVIDER` | `sentence_transformers` | Local model, no Ollama |
| `FALLBACK_EMBEDDING_MODEL` | `paraphrase-multilingual-MiniLM-L12-v2` | Embedding model (384-dim) |
| `RETRIEVAL_RERANKER_ENABLED` | `false` | Cross-encoder; only enable with a GPU |
| `RAG_CONTEXT_K` / `RAG_WORKFLOW_CONTEXT_K` | `5` / `8` | Chunks sent to the LLM (normal / "how do I…" questions) |
| `OPENSEARCH_HOSTS`, `OPENSEARCH_INDEX_NAME`, … | | OpenSearch connection |
| `REDIS_URL` | `redis://localhost:6379` | Chat memory |
| `CORS_ORIGINS` | empty | Extra allowed website origins, comma separated |
| `PDF_STRUCTURE_ENABLED` | `true` | Strip PDF headers/footers/TOC and detect headings during ingestion |
| `KNOWLEDGE_BASE_CONFIG_PATH` | `app/config/knowledge_base.json` | Topic lists shown in fallback / greeting messages |
| `FOLLOWUP_CONTEXT_ENABLED` | `true` | Understand "ar fee koto?" using the previous question |

---

## Adding documents to the knowledge base

The chatbot answers **only** from what is in the OpenSearch index, so adding knowledge = ingesting documents. Supported: **PDF, DOCX, PPTX** (scanned PDFs and images use OCR).

```bash
cd backend
# 1. Put the files in the folders (copies of the current documents are already there):
#      backend/data/raw/docx/   NGOAB_User_Manuals.docx, Bangladesh_Gazette__Extra__December_11__2025.docx
#      backend/data/raw/pdf/    NGOAB_SRS.pdf
#      backend/data/raw/pptx/
# 2. Ingest
python scripts/ingest_documents.py --clear
```

- **`--clear`** wipes the index first. Use it after upgrading, changing `OPENSEARCH_INDEX_NAME`, or replacing a document. Without `--clear` new files are simply added.
- Admins can also upload a file through the API (`POST /api/v1/upload`, see Swagger) without touching the server.
- **Give each file a meaningful name** — it becomes the `[Document: ...]` label the AI sees and uses to tell the user manual from the law from the SRS (`Bangladesh_Gazette__Extra__December_11__2025.docx` → "Bangladesh Gazette Extra December 11 2025").
- The language of the document does not matter. The glossary adds both Bangla and English search terms, so a Banglish question finds an English Act and a Bangla manual equally.

**How structure is recovered automatically (no per-document setup):**

| Document type | What the loader does |
|---|---|
| DOCX with Heading styles (user manual) | Breadcrumb `Guide title › Sub-heading`, e.g. `4. FD-8 ফরম ব্যবহারের নির্দেশিকা › ধাপ ১: সংস্থার বিবরণ` |
| DOCX without headings (gazette, Act, ordinance) | Numbered bold clauses (`3. Substitution of section 4 …`, `8A. Foreign travel …`) become sections, so the answer can cite the section |
| PDF (SRS, reports) | Removes the repeated page header/footer, page numbers and the table of contents; detects headings from font size / bold; builds `Business Flow › (FD8) NGO Renew Registration`-style breadcrumbs; keeps a section together across pages |
| Scanned PDF / images | OCR, one record per page |

**After adding documents, do these two optional things (5 minutes, no code):**

1. **`app/config/knowledge_base.json`** — add the new subject to the `topics` lists (English / Bangla / Banglish). They appear in the "I can help with …" fallback and greeting messages.
2. **`app/config/domain_vocabulary.json`** — if the new documents use terms people will ask about in other words (see [glossary](#teaching-the-bot-new-words-glossary)), add an entry.

Then restart the server and check retrieval offline (no OpenSearch / OpenAI needed):

```bash
python scripts/offline_retrieval_check.py data/raw/docx data/raw/pdf --queries scripts/benchmark_queries.txt
```

It chunks every file with the production code and prints, for each question, the best-matching sections **with the document name**, so you can see whether the right part of the right document is found.

---

## Checking speed and quality

With the server running and the manual ingested:

```bash
cd backend
python scripts/benchmark_chat_latency.py --base-url http://127.0.0.1:8000 --queries-file scripts/benchmark_queries.txt
```

It prints time-to-first-word and total time per question and a PASS/FAIL against a 6-second p95 target. The server log also prints one line per question:

```
[Orchestrator][timing] outcome=answer lang=banglish intent=fee_lookup retrieval_ms=310 llm_first_text_ms=900 llm_total_ms=3100 total_ms=3500
```

If you are slower than 6 s, look at that line:
- `retrieval_ms` high (> 1000) → the server is CPU-starved or OpenSearch is far away; make sure `RETRIEVAL_RERANKER_ENABLED=false`.
- `llm_first_text_ms` high → network latency to OpenAI (host the server closer to OpenAI, e.g. a US/EU region) or an OpenAI rate limit.
- `llm_total_ms` high → the answer is long: lower `LLM_MAX_OUTPUT_TOKENS` (e.g. 500) or `RAG_WORKFLOW_CONTEXT_K` (e.g. 6).

---

## Running Tests

```bash
cd backend
pytest
```

227 tests, no OpenAI / OpenSearch / Redis needed: language detection (Bangla / English / Banglish), glossary expansion, fallback & small-talk messages, orchestrator behaviour (one LLM call, tokens never shown, language-aware fallbacks, follow-ups), API contract, auth, upload.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Wrong form's / wrong document's text is returned | Re-ingest with `--clear` (needed once after upgrading) |
| A new PDF answers badly | Run `scripts/offline_retrieval_check.py` on it. If its section titles look wrong, the PDF has no real headings: give the file a meaningful name and add glossary terms; scanned PDFs need OCR (slower) |
| First answer after start-up is slow | Normal for ~10 s: the embedding model warms up in the background |
| Banglish word not understood | Add it to `domain_vocabulary.json` (`roman` list) and restart |
| Bot says "not in manual" for something that is in it | Run `scripts/offline_retrieval_check.py` with that question to see which section is found; add the missing words to the glossary |
| `429` / "assistant is busy" | OpenAI rate limit; the bot retries once and then shows a localized "try again" message |
| Browser blocked by CORS | Set `CORS_ORIGINS=https://your-site` in `.env` |

---

## Project Structure

```
backend/
├── app/
│   ├── agents/
│   │   ├── orchestrator_agent.py   # One fast pipeline: small talk / memory / retrieval / ONE LLM call
│   │   ├── retrieval_agent.py      # Glossary expansion, intent, hybrid retrieval, fast re-scoring
│   │   ├── reasoning_agent.py      # Builds the prompt and calls gpt-4o-mini (streamed)
│   │   ├── fallback_agent.py       # Polished localized "no info" / "off-topic" messages
│   │   ├── greeting_agent.py       # Instant small talk (hi, thanks, who are you) in 3 styles
│   │   └── web_agent.py            # Optional URL reading (off by default)
│   ├── api/                        # FastAPI routers (chat, chat/stream, upload, auth, health)
│   ├── chunking/text_chunker.py    # Heading-aware chunker
│   ├── config/
│   │   ├── settings.py             # All env vars
│   │   ├── domain_vocabulary.json  # English / Banglish / Bangla glossary (editable)
│   │   └── knowledge_base.json     # What the knowledge base covers (editable)
│   ├── embeddings/                 # Local sentence-transformers model
│   ├── ingestion/                  # DOCX / PDF / PPTX loaders; pdf_structure.py = header/footer/TOC/heading recovery
│   ├── llm/                        # OpenAI provider (+ optional legacy providers)
│   ├── memory/                     # Redis session memory, prompt budget
│   ├── prompts/                    # system_prompt.py, qa_prompt.py
│   ├── utils/
│   │   ├── language_detector.py    # Bangla / English / Banglish detection + ALL localized messages
│   │   ├── banglish.py             # Romanised-Bangla detection + spelling-variant matching
│   │   ├── query_expander.py       # Glossary-based query expansion
│   │   ├── text_utils.py           # Bangla-safe tokenizer, stemmer, form-code extraction
│   │   ├── context_builder.py      # De-duplicated LLM context
│   │   └── response_sanitizer.py   # Output cleanup (+ streaming version)
│   └── vectordb/                   # OpenSearch store + retriever
├── data/raw/docx/                  # The manual (gitignored)
├── scripts/
│   ├── ingest_documents.py
│   ├── offline_retrieval_check.py  # Check retrieval without OpenSearch / OpenAI
│   ├── benchmark_chat_latency.py   # Live latency test (6 s target)
│   └── benchmark_queries.txt
├── tests/
├── .env.example
├── main.py
└── requirements.txt
frontend/user-dashboard/            # React chat UI (streams answers)
Chatbot.js, index.html              # Embeddable chat widget (streams answers)
```
