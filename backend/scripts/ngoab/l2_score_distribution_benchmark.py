#!/usr/bin/env python3
"""
L-2 / C-1 Score Distribution Benchmark
========================================
Plots reranker score distributions before/after the model swap (ms-marco -> BGE-v2-m3)
on a Bangla + English query set specifically targeting the known failure patterns.

This provides the repeatable re-tuning process required after any future model swap.

Usage
-----
  cd backend
  python scripts/l2_score_distribution_benchmark.py

Output
------
  - Console: P5/P25/P50/P75/P95 score distribution + suggested threshold
  - File: score_distribution_<timestamp>.json (machine-readable results)
  - Plot: score_distribution_<timestamp>.png (requires matplotlib)
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

# Bangla + English test queries targeting known failure patterns
BENCHMARK_QUERIES: list[dict[str, str]] = [
    # Known failure 1: NGO login chunk not retrieved (Bangla)
    {"query": "NGO login কিভাবে করব", "category": "login_bangla"},
    {"query": "লগইন পেজে যাওয়ার পর কী করতে হবে", "category": "login_bangla"},
    {"query": "পোর্টালে লগইন করার ধাপ", "category": "login_bangla"},
    # Known failure 2: Step cross-contamination
    {"query": "ধাপ ১ কী করতে হবে নিবন্ধনের", "category": "step1_bangla"},
    {"query": "ধাপ ৪ এ কী লিখতে হবে", "category": "step4_bangla"},
    {"query": "ধাপ ৫ এর নির্দেশনা", "category": "step5_bangla"},
    # FD-1 queries (mixed)
    {"query": "FD-1 ফর্ম পূরণের নিয়ম", "category": "fd1_bangla"},
    {"query": "FD-1 form submit করার পদ্ধতি", "category": "fd1_mixed"},
    {"query": "How to fill FD-1 form", "category": "fd1_english"},
    # Payment queries
    {"query": "payment কত টাকা লাগবে", "category": "payment_bangla"},
    {"query": "নিবন্ধন ফি কত", "category": "fee_bangla"},
    {"query": "registration fee amount", "category": "fee_english"},
    # Account queries
    {"query": "account তৈরি করার নিয়ম", "category": "account_bangla"},
    {"query": "How to create account on NGOAB portal", "category": "account_english"},
    {"query": "OTP verification process", "category": "otp_english"},
]


def run_benchmark() -> dict[str, Any]:
    """Run the reranker score distribution benchmark."""
    from ngoab.config.settings import settings
    from ngoab.vectordb.retriever import Retriever
    from ngoab.vectordb.opensearch_store import OpenSearchStore
    from ngoab.embeddings.embedding_model import EmbeddingModel

    model_name = settings.retrieval_reranker_model
    threshold = settings.retrieval_fallback_score_threshold

    print(f"\n[Benchmark] Reranker model: {model_name}")
    print(f"[Benchmark] Current fallback threshold: {threshold}")
    print(f"[Benchmark] Running {len(BENCHMARK_QUERIES)} test queries...\n")

    emb_model = EmbeddingModel()
    store = OpenSearchStore(dimension=emb_model.dimension)
    retriever = Retriever(vector_store=store, embedding_model=emb_model)

    all_top_scores: list[float] = []
    results_by_category: dict[str, list[float]] = {}
    latency_ms: list[float] = []

    for item in BENCHMARK_QUERIES:
        query = item["query"]
        category = item["category"]
        t0 = time.perf_counter()
        raw_results = retriever.retrieve(query, top_k=8, allow_faq_cache=False)
        reranked = retriever.rerank(query, raw_results, top_k=8)
        elapsed = (time.perf_counter() - t0) * 1000
        latency_ms.append(elapsed)

        if reranked:
            top_score = float(reranked[0].get("score", 0.0))
            all_top_scores.append(top_score)
            results_by_category.setdefault(category, []).append(top_score)
            print(f"  [{category}] top_score={top_score:.4f} elapsed_ms={elapsed:.1f}")
        else:
            print(f"  [{category}] NO RESULTS elapsed_ms={elapsed:.1f}")

    # Compute percentiles
    def percentile(data: list[float], p: float) -> float:
        if not data:
            return 0.0
        sorted_data = sorted(data)
        idx = p / 100 * (len(sorted_data) - 1)
        lo, hi = int(idx), min(int(idx) + 1, len(sorted_data) - 1)
        return sorted_data[lo] + (sorted_data[hi] - sorted_data[lo]) * (idx - lo)

    stats = {
        "model": model_name,
        "timestamp": datetime.utcnow().isoformat(),
        "threshold_current": threshold,
        "n_queries": len(BENCHMARK_QUERIES),
        "score_distribution": {
            "p5":  percentile(all_top_scores, 5),
            "p25": percentile(all_top_scores, 25),
            "p50": percentile(all_top_scores, 50),
            "p75": percentile(all_top_scores, 75),
            "p95": percentile(all_top_scores, 95),
            "min": min(all_top_scores) if all_top_scores else 0.0,
            "max": max(all_top_scores) if all_top_scores else 0.0,
        },
        "latency_ms": {
            "p50": percentile(latency_ms, 50),
            "p95": percentile(latency_ms, 95),
            "p99": percentile(latency_ms, 99),
        },
        "scores_by_category": {
            cat: {"mean": sum(v) / len(v), "n": len(v)}
            for cat, v in results_by_category.items()
        },
    }

    # Suggest threshold as p25 rounded to nearest 0.05
    p25 = stats["score_distribution"]["p25"]
    suggested_threshold = round(p25 / 0.05) * 0.05
    stats["suggested_fallback_threshold"] = suggested_threshold

    store.close()
    return stats


def print_stats(stats: dict[str, Any]) -> None:
    dist = stats["score_distribution"]
    lat = stats["latency_ms"]
    print("\n" + "=" * 60)
    print(f"  BENCHMARK RESULTS — {stats['model']}")
    print("=" * 60)
    print(f"  Queries run:  {stats['n_queries']}")
    print(f"\n  Top-1 Score Distribution:")
    print(f"    P5:  {dist['p5']:.4f}")
    print(f"    P25: {dist['p25']:.4f}")
    print(f"    P50: {dist['p50']:.4f}")
    print(f"    P75: {dist['p75']:.4f}")
    print(f"    P95: {dist['p95']:.4f}")
    print(f"    Min: {dist['min']:.4f}   Max: {dist['max']:.4f}")
    print(f"\n  Latency (retrieve + rerank):")
    print(f"    P50: {lat['p50']:.1f} ms")
    print(f"    P95: {lat['p95']:.1f} ms")
    print(f"    P99: {lat['p99']:.1f} ms")
    print(f"\n  Current threshold: {stats['threshold_current']}")
    print(f"  Suggested threshold (P25 rounded to 0.05): {stats['suggested_fallback_threshold']}")
    print("=" * 60)


def save_results(stats: dict[str, Any]) -> None:
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    out_path = BACKEND_ROOT / "scripts" / f"score_distribution_{ts}.json"
    out_path.write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[Benchmark] Results saved to: {out_path}")

    try:
        import matplotlib.pyplot as plt
        import numpy as np

        # Collect all category mean scores
        cats = list(stats["scores_by_category"].keys())
        means = [stats["scores_by_category"][c]["mean"] for c in cats]

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
        ax1.barh(cats, means, color="steelblue")
        ax1.axvline(stats["threshold_current"], color="red", linestyle="--", label=f"Current threshold ({stats['threshold_current']})")
        ax1.axvline(stats["suggested_fallback_threshold"], color="orange", linestyle=":", label=f"Suggested ({stats['suggested_fallback_threshold']})")
        ax1.set_title(f"Mean Top-1 Score by Category\n{stats['model']}")
        ax1.set_xlabel("Score")
        ax1.legend()

        dist = stats["score_distribution"]
        percentiles = [5, 25, 50, 75, 95]
        vals = [dist[f"p{p}"] for p in percentiles]
        ax2.plot(percentiles, vals, "o-", color="steelblue")
        ax2.axhline(stats["threshold_current"], color="red", linestyle="--", label="Current threshold")
        ax2.axhline(stats["suggested_fallback_threshold"], color="orange", linestyle=":", label="Suggested threshold")
        ax2.set_title("Score Distribution Percentiles")
        ax2.set_xlabel("Percentile")
        ax2.set_ylabel("Score")
        ax2.legend()

        plt.tight_layout()
        plot_path = BACKEND_ROOT / "scripts" / f"score_distribution_{ts}.png"
        plt.savefig(str(plot_path), dpi=150)
        print(f"[Benchmark] Plot saved to: {plot_path}")
    except ImportError:
        print("[Benchmark] matplotlib not installed — skipping plot generation.")


if __name__ == "__main__":
    stats = run_benchmark()
    print_stats(stats)
    save_results(stats)
