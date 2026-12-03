"""
Offline retrieval check - needs NO OpenSearch, Redis or OpenAI key.

Reads one or more documents (.docx / .pdf, or whole folders of them), chunks
them with the production loaders/chunker, and runs a list of Bangla / English /
Banglish questions through the production QueryExpander + lexical re-scorer
(BM25 stands in for OpenSearch). For every question it prints the best
sections (with the document name) so you can see at a glance whether the right
part of the right document is found.

    python scripts/offline_retrieval_check.py data/raw/docx data/raw/pdf
    python scripts/offline_retrieval_check.py a.docx b.pdf --queries scripts/benchmark_queries.txt
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DEFAULT_ADMIN_USERNAME", "x")
os.environ.setdefault("DEFAULT_ADMIN_PASSWORD", "x")
os.environ.setdefault("DOCX_IMAGE_CAPTIONING_ENABLED", "false")

from ngoab.chunking.text_chunker import TextChunker  # noqa: E402
from ngoab.ingestion.cleaner import TextCleaner  # noqa: E402
from ngoab.ingestion.docx_loader import DocxLoader  # noqa: E402
from ngoab.ingestion.pdf_loader import PDFLoader  # noqa: E402
from ngoab.utils.language_detector import detect_language  # noqa: E402
from ngoab.utils.query_expander import get_query_expander  # noqa: E402
from ngoab.utils.text_utils import document_label, tokenize  # noqa: E402
from ngoab.vectordb.retriever import Retriever  # noqa: E402


class _Bm25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.avg = sum(len(d) for d in docs) / max(1, len(docs))
        df: Counter = Counter()
        for d in docs:
            df.update(set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.tf = [Counter(d) for d in docs]

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for d, tf in zip(self.docs, self.tf):
            s = 0.0
            for t in query:
                if t in tf:
                    f = tf[t]
                    s += self.idf.get(t, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            out.append(s)
        return out


class _Scorer(Retriever):  # only the lexical scorer is used
    def __init__(self):
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", help=".docx / .pdf files or folders containing them")
    ap.add_argument("--queries")
    ap.add_argument("--top", type=int, default=3)
    args = ap.parse_args()

    files: list[str] = []
    for raw in args.paths:
        if os.path.isdir(raw):
            files += sorted(
                os.path.join(raw, f) for f in os.listdir(raw) if f.lower().endswith((".docx", ".pdf"))
            )
        else:
            files.append(raw)
    if not files:
        raise SystemExit("No .docx / .pdf files found.")

    chunks: list[dict] = []
    for path in files:
        loader = PDFLoader() if path.lower().endswith(".pdf") else DocxLoader()
        records = loader.load(path)
        file_chunks = TextChunker().chunk(TextCleaner().clean(records))
        print(f"{os.path.basename(path)}: {len(records)} sections -> {len(file_chunks)} chunks")
        chunks += file_chunks
    print(f"total: {len(chunks)} chunks\n")

    bm25 = _Bm25([tokenize(c["section_title"] + " " + c["section_title"] + " " + c["text"]) for c in chunks])
    expander, scorer = get_query_expander(), _Scorer()

    if args.queries:
        queries = [l.strip() for l in open(args.queries, encoding="utf-8") if l.strip()]
    else:
        queries = [
            "এনজিও নিবন্ধন ফি কত?", "registration fee koto?", "password vule gechi ki korbo",
            "FD-8 nobayon kivabe korbo", "OTP ashche na", "How do I pay online?",
        ]

    for q in queries:
        exp = expander.expand(q)
        raw = bm25.scores(tokenize(exp.expanded))
        top = sorted(range(len(chunks)), key=lambda i: -raw[i])[:12]
        mx = max(raw[top[0]], 1e-9)
        cand = [{**chunks[i], "score": raw[i] / mx} for i in top]
        kw = scorer._normalize_scores(scorer._keyword_affinity_scores(exp.expanded, cand))
        for c, k in zip(cand, kw):
            c["final"] = 0.35 * c["score"] + 0.65 * k
        cand.sort(key=lambda c: -c["final"])
        print(f"Q: {q}   [{detect_language(q)}]  glossary={exp.matched_ids}  portal_term={exp.in_scope_hint}")
        for c in cand[: args.top]:
            print(f"   {c['final']:.2f}  [{document_label(c.get('source', ''))[:28]}] {c['section_title'][:80]}")
        print()


if __name__ == "__main__":
    main()
