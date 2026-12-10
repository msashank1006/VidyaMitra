r"""
Standalone CLI runner for VidyaMitra's RAG Evaluation, Optimization Sweeps & Chart Export.

Runs deterministic synthetic retrieval evaluation locally (zero billable LLM calls).
Pass --live-llm ONLY after explicit user approval of estimated Groq API requests/tokens.

Usage (PowerShell):
  .\backend\venv\Scripts\python.exe .\backend\scripts\run_rag_evaluation.py --charts-dir evaluation_results
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rag.charts import generate_evaluation_charts  # noqa: E402
from app.rag.evaluation import export_evaluation_csv, run_rag_benchmark_suite  # noqa: E402


async def _async_main() -> int:
    parser = argparse.ArgumentParser(description="Run VidyaMitra RAG benchmark suite.")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--chunk-size", type=int, default=650)
    parser.add_argument("--chunk-overlap", type=int, default=100)
    parser.add_argument("--live-llm", action="store_true", help="Run billable Groq Baseline vs RAG comparison.")
    parser.add_argument("--ragas", action="store_true", help="Run dev-only RAGAS metrics when --live-llm is enabled.")
    parser.add_argument("--live-limit", type=int, default=20, help="Number of cases for live LLM evaluation.")
    parser.add_argument("--max-requests", type=int, default=130, help="Explicit max API request budget for live eval.")
    parser.add_argument("--max-tokens", type=int, default=95000, help="Explicit max token budget for live eval.")
    parser.add_argument("--json-out", type=str, default="", help="Optional path to save JSON report.")
    parser.add_argument("--csv-out", type=str, default="", help="Optional path to save CSV table.")
    parser.add_argument("--charts-dir", type=str, default="", help="Optional directory for 300-DPI report PNG charts.")
    parser.add_argument("--backend-tests", type=int, default=0)
    parser.add_argument("--frontend-tests", type=int, default=0)
    args = parser.parse_args()

    report = await run_rag_benchmark_suite(
        run_live_llm=bool(args.live_llm),
        top_k=args.top_k,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        live_case_limit=args.live_limit,
        run_ragas=bool(args.ragas),
        max_api_requests=args.max_requests,
        max_total_tokens=args.max_tokens,
    )
    before = report["retrieval_before_optimization"]
    det = report["deterministic_retrieval"]
    tune = report["tuning_split_retrieval"]
    hold = report["held_out_split_retrieval"]
    prod_fb = report["production_fallback_retrieval"]
    est = report["llm_comparison"]["live_cost_estimate"]

    print("=== VidyaMitra Synthetic RAG Evaluation ===")
    print(f"Dataset           : {report['dataset_summary']['documents_count']} docs / {report['dataset_summary']['cases_count']} cases ({report['dataset_summary']['tuning_cases_count']} tuning, {report['dataset_summary']['held_out_cases_count']} held_out)")
    print(f"Embedding Model   : {det['embedding_model']}")
    print(f"BEFORE (k=6 vec)  : Hit={before['hit_rate_at_k']:.2%} Recall={before['recall_at_k']:.2%} Precision={before['context_precision']:.2%} MRR={before['mrr']:.4f} ({before['avg_query_latency_ms']} ms)")
    print(f"AFTER (Adaptive)  : Hit={det['hit_rate_at_k']:.2%} Recall={det['recall_at_k']:.2%} Precision={det['context_precision']:.2%} MRR={det['mrr']:.4f} ({det['avg_query_latency_ms']} ms)")
    print(f"  -> Tuning Split : Precision={tune['context_precision']:.2%} Recall={tune['context_recall']:.2%} MRR={tune['mrr']:.4f}")
    print(f"  -> Held-Out     : Precision={hold['context_precision']:.2%} Recall={hold['context_recall']:.2%} MRR={hold['mrr']:.4f}")
    print(f"Prod Fallback     : {prod_fb['implementation']} -> Hit={prod_fb['hit_rate_at_k']:.2%} Precision={prod_fb['context_precision']:.2%} Recall={prod_fb['context_recall']:.2%} MRR={prod_fb['mrr']:.4f}")
    print(f"LLM Comparison    : {report['llm_comparison']['status']}")
    llm = report["llm_comparison"]
    if llm["status"] == "completed":
        print(f"  -> Correctness  : Baseline={llm['baseline_answer_correctness']:.2%} vs RAG={llm['rag_answer_correctness']:.2%}")
        print(f"  -> Faithfulness : Baseline={llm['baseline_faithfulness']:.2%} vs RAG={llm['rag_faithfulness']:.2%}")
        print(f"  -> Relevance    : Baseline={llm['baseline_answer_relevance']:.2%} vs RAG={llm['rag_answer_relevance']:.2%}")
        print(f"  -> Citations    : {llm['citation_correctness']:.2%} | Missing-Info RAG={llm['rag_missing_info_accuracy']:.2%} Base={llm['baseline_missing_info_accuracy']:.2%}")
        print(f"  -> Latency (ms) : Baseline={llm['baseline_avg_latency_ms']} ms vs RAG={llm['rag_avg_latency_ms']} ms")
        usage = llm.get("api_usage") or {}
        print(f"  -> API Usage    : requests={usage.get('combined_total_requests')} (direct={usage.get('direct_requests_succeeded')}/{usage.get('direct_requests_attempted')}, failed={usage.get('direct_requests_failed')}, ragas={usage.get('ragas_requests_succeeded')}), tokens={usage.get('combined_total_tokens')}, duration={usage.get('duration_seconds')}s")
        rg = llm.get("ragas") or {}
        print(f"  -> RAGAS ({rg.get('status')}): faith={rg.get('faithfulness')}, rel={rg.get('answer_relevancy')}, prec={rg.get('context_precision')}, rec={rg.get('context_recall')}")
    else:
        print(f"Live Cost Estimate: {est['request_breakdown']['total_api_requests']} API calls (~{est['estimated_total_tokens']} tokens, ~${est['estimated_cost_usd_paid_tier']} paid estimate / $0 Groq Free Dev tier)")

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.csv_out:
        csv_p = Path(args.csv_out)
        csv_p.parent.mkdir(parents=True, exist_ok=True)
        csv_p.write_text(export_evaluation_csv(report), encoding="utf-8")
    if args.charts_dir:
        charts = generate_evaluation_charts(
            report,
            Path(args.charts_dir),
            backend_tests_passed=args.backend_tests,
            frontend_tests_passed=args.frontend_tests,
        )
        print(f"Generated Charts  : {', '.join(charts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_async_main()))
