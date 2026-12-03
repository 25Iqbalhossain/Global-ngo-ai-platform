"""Live latency benchmark for the chatbot API.

Run it against your running server (it needs real OpenSearch / Redis / LLM keys,
so it cannot be run offline):

    python scripts/benchmark_chat_latency.py --base-url http://127.0.0.1:8000 \
        --queries-file scripts/benchmark_queries.txt --repeat 2

Prints per-query time-to-first-byte (TTFB, streaming) and total time, plus
p50 / p95 / max. Run it BEFORE and AFTER deploying the changes and compare.
"""
from __future__ import annotations

import argparse
import statistics
import time
import uuid

import requests

# Bangla, English and Banglish questions about the NGOAB user manual.
DEFAULT_QUERIES = [
    "এনজিও নিবন্ধন ফি কত?",
    "How do I renew my NGO registration (FD-8)?",
    "registration fee koto?",
    "password vule gechi ki korbo",
    "FD-1 form kivabe puron korbo",
    "How can I pay the registration fee online?",
    "সনদপত্র কোথা থেকে ডাউনলোড করব?",
    "attachment file size koto MB hote hobe",
    "What documents are needed to appoint a foreign national (FD-9)?",
    "অনুসন্ধানী চিঠির উত্তর কিভাবে দেব?",
]


def pct(values, p):
    values = sorted(values)
    if not values:
        return float("nan")
    k = max(0, min(len(values) - 1, int(round(p / 100 * (len(values) - 1)))))
    return values[k]


def run_one(base_url, query, timeout):
    url = f"{base_url.rstrip('/')}/api/v1/chat/stream"
    started = time.perf_counter()
    ttfb = None
    chars = 0
    with requests.post(
        url,
        json={"query": query, "session_id": f"bench-{uuid.uuid4().hex[:8]}"},
        stream=True,
        timeout=timeout,
    ) as resp:
        resp.raise_for_status()
        for chunk in resp.iter_content(chunk_size=None):
            if chunk:
                if ttfb is None:
                    ttfb = time.perf_counter() - started
                chars += len(chunk)
    return (ttfb or 0.0), time.perf_counter() - started, chars


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--queries-file")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--target-seconds", type=float, default=6.0, help="pass/fail p95 target in seconds (default 6)")
    args = ap.parse_args()

    queries = DEFAULT_QUERIES
    if args.queries_file:
        with open(args.queries_file, encoding="utf-8") as fh:
            queries = [l.strip() for l in fh if l.strip()]

    totals, ttfbs = [], []
    print(f"{'#':>3} {'TTFB(s)':>8} {'TOTAL(s)':>9} {'chars':>6}  query")
    n = 0
    for _ in range(args.repeat):
        for q in queries:
            n += 1
            try:
                ttfb, total, chars = run_one(args.base_url, q, args.timeout)
            except Exception as exc:  # noqa: BLE001
                print(f"{n:>3} {'ERR':>8} {'':>9} {'':>6}  {q[:50]} -> {exc}")
                continue
            ttfbs.append(ttfb)
            totals.append(total)
            print(f"{n:>3} {ttfb:8.2f} {total:9.2f} {chars:6d}  {q[:50]}")

    if not totals:
        raise SystemExit("No successful requests.")
    print("\n--- summary ---")
    print(f"requests ok : {len(totals)}")
    print(f"TTFB  p50/p95/max : {pct(ttfbs,50):.2f} / {pct(ttfbs,95):.2f} / {max(ttfbs):.2f} s")
    print(f"TOTAL p50/p95/max : {pct(totals,50):.2f} / {pct(totals,95):.2f} / {max(totals):.2f} s")
    print(f"TOTAL mean        : {statistics.mean(totals):.2f} s")
    ok = pct(totals, 95) <= args.target_seconds
    print(f"target p95 <= {args.target_seconds:.0f}s : {'PASS' if ok else 'FAIL'}")


if __name__ == "__main__":
    main()
