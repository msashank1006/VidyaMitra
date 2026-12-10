"""Academic report-ready Matplotlib PNG chart exporter using measured evaluation JSON only."""

from pathlib import Path
from typing import Any, Dict, List


AURORA_PALETTE = {
    "navy": "#101D35",
    "indigo": "#312E81",
    "purple": "#8B5CF6",
    "cyan": "#22D3EE",
    "emerald": "#059669",
    "amber": "#D97706",
    "slate": "#64748B",
}


def generate_evaluation_charts(
    report: Dict[str, Any],
    output_dir: Path,
    *,
    backend_tests_passed: int = 0,
    frontend_tests_passed: int = 0,
) -> List[str]:
    """Render high-resolution (300 DPI) white-background PNG charts strictly from measured data."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "axes.edgecolor": "#CBD5E1",
            "axes.labelcolor": "#101D35",
            "xtick.color": "#1E293B",
            "ytick.color": "#1E293B",
            "text.color": "#101D35",
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
        }
    )

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    generated: List[str] = []

    def _save_bar(filename: str, title: str, labels: List[str], values: List[float], colors: List[str], ylabel: str, fmt: str = "{:.1f}%") -> None:
        fig, ax = plt.subplots(figsize=(7.2, 4.2), dpi=300)
        bars = ax.bar(labels, values, color=colors, width=0.52, edgecolor="#101D35", linewidth=0.5)
        ax.set_title(title, pad=12)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
        ax.set_axisbelow(True)
        top_val = max(values) if values else 100
        ax.set_ylim(0, max(105, top_val * 1.18) if "%" in fmt else top_val * 1.22 + 1)
        for bar, v in zip(bars, values):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + (ax.get_ylim()[1] * 0.02),
                fmt.format(v),
                ha="center",
                va="bottom",
                fontsize=9,
                fontweight="bold",
            )
        plt.xticks(rotation=14, ha="right")
        plt.tight_layout()
        target = out_dir / filename
        fig.savefig(target, dpi=300, facecolor="#FFFFFF")
        plt.close(fig)
        generated.append(target.name)

    before = report.get("retrieval_before_optimization") or {}
    det = report.get("deterministic_retrieval") or {}
    prod_fb = report.get("production_fallback_retrieval") or {}

    # 1. Context Precision & Recall: Before vs After Optimization (and Production Fallback)
    if before and det:
        fig, ax = plt.subplots(figsize=(7.8, 4.5), dpi=300)
        categories = ["Context Precision", "Context Recall", "Hit Rate@K", "MRR"]
        before_vals = [
            (before.get("context_precision", 0) * 100),
            (before.get("recall_at_k", 0) * 100),
            (before.get("hit_rate_at_k", 0) * 100),
            (before.get("mrr", 0) * 100),
        ]
        after_vals = [
            (det.get("context_precision", 0) * 100),
            (det.get("context_recall", 0) * 100),
            (det.get("hit_rate_at_k", 0) * 100),
            (det.get("mrr", 0) * 100),
        ]
        x = list(range(len(categories)))
        w = 0.34
        b1 = ax.bar([i - w / 2 for i in x], before_vals, width=w, label="Before (Fixed k=6, Vector Only)", color=AURORA_PALETTE["slate"])
        b2 = ax.bar([i + w / 2 for i in x], after_vals, width=w, label=f"After (Adaptive Hybrid k<={det.get('top_k', 4)})", color=AURORA_PALETTE["purple"])
        ax.set_xticks(x)
        ax.set_xticklabels(categories)
        ax.set_ylabel("Score (%)")
        ax.set_ylim(0, 118)
        ax.set_title("Retrieval Optimization: Before vs After (Measured)", pad=12)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.legend(frameon=False, loc="upper left")
        for bar in list(b1) + list(b2):
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h:.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
        plt.tight_layout()
        p = out_dir / "retrieval_before_vs_after.png"
        fig.savefig(p, dpi=300, facecolor="#FFFFFF")
        plt.close(fig)
        generated.append(p.name)

        _save_bar(
            "context_precision_before_vs_after.png",
            "Context Precision: Before vs After Optimization",
            ["Before (Fixed k=6, Vector)", f"After (Adaptive Hybrid k<={det.get('top_k', 4)})"],
            [float(before.get("context_precision", 0)) * 100, float(det.get("context_precision", 0)) * 100],
            [AURORA_PALETTE["slate"], AURORA_PALETTE["purple"]],
            "Context Precision (%)",
        )
        _save_bar(
            "context_recall_comparison.png",
            "Context Recall Comparison Across Retrieval Strategies",
            ["Before (Fixed k=6)", f"After (Adaptive k<={det.get('top_k', 4)})", "Render Zero-ML Fallback"],
            [
                float(before.get("recall_at_k", 0)) * 100,
                float(det.get("context_recall", 0)) * 100,
                float(prod_fb.get("context_recall", 0)) * 100,
            ],
            [AURORA_PALETTE["slate"], AURORA_PALETTE["emerald"], AURORA_PALETTE["cyan"]],
            "Context Recall (%)",
        )

    # 2. Top-K Configuration Comparison
    tk_rows = report.get("top_k_comparison") or []
    if tk_rows:
        fig, ax = plt.subplots(figsize=(8.6, 4.6), dpi=300)
        labels = [r["label"] for r in tk_rows]
        prec_vals = [r["context_precision"] * 100 for r in tk_rows]
        rec_vals = [r["context_recall"] * 100 for r in tk_rows]
        mrr_vals = [r["mrr"] * 100 for r in tk_rows]
        x = list(range(len(labels)))
        w = 0.25
        ax.bar([i - w for i in x], prec_vals, width=w, label="Precision (%)", color=AURORA_PALETTE["indigo"])
        ax.bar(x, rec_vals, width=w, label="Recall (%)", color=AURORA_PALETTE["purple"])
        ax.bar([i + w for i in x], mrr_vals, width=w, label="MRR (%)", color=AURORA_PALETTE["cyan"])
        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=16, ha="right")
        ax.set_ylim(0, 118)
        ax.set_ylabel("Percentage (%)")
        ax.set_title("Top-K & Adaptive Hybrid Retrieval Tradeoff", pad=12)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.legend(frameon=False, ncol=3, loc="upper left")
        plt.tight_layout()
        p = out_dir / "top_k_comparison.png"
        fig.savefig(p, dpi=300, facecolor="#FFFFFF")
        plt.close(fig)
        generated.append(p.name)

    # 3. Chunking Ablation Comparison
    abl_rows = report.get("chunking_ablation") or []
    if abl_rows:
        fig, ax = plt.subplots(figsize=(7.6, 4.4), dpi=300)
        labels = [r["label"] for r in abl_rows]
        x = list(range(len(labels)))
        w = 0.25
        ax.bar([i - w for i in x], [r["context_precision"] * 100 for r in abl_rows], width=w, label="Precision (%)", color=AURORA_PALETTE["navy"])
        ax.bar(x, [r["context_recall"] * 100 for r in abl_rows], width=w, label="Recall (%)", color=AURORA_PALETTE["purple"])
        ax.bar([i + w for i in x], [r["mrr"] * 100 for r in abl_rows], width=w, label="MRR (%)", color=AURORA_PALETTE["emerald"])
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_xlabel("Chunk Size / Overlap (chars)")
        ax.set_ylabel("Score (%)")
        ax.set_ylim(0, 118)
        ax.set_title("Chunking Ablation Comparison (400/60 vs 650/100 vs 1000/150)", pad=12)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.legend(frameon=False, ncol=3, loc="upper left")
        plt.tight_layout()
        p = out_dir / "chunking_ablation.png"
        fig.savefig(p, dpi=300, facecolor="#FFFFFF")
        plt.close(fig)
        generated.append(p.name)

    # 4. Local MiniLM Semantic vs Production Lightweight Fallback Comparison
    if det and prod_fb:
        fig, ax = plt.subplots(figsize=(7.6, 4.4), dpi=300)
        metrics = ["Hit Rate", "Precision", "Recall", "MRR"]
        local_vals = [det.get("hit_rate_at_k", 0) * 100, det.get("context_precision", 0) * 100, det.get("context_recall", 0) * 100, det.get("mrr", 0) * 100]
        prod_vals = [prod_fb.get("hit_rate_at_k", 0) * 100, prod_fb.get("context_precision", 0) * 100, prod_fb.get("context_recall", 0) * 100, prod_fb.get("mrr", 0) * 100]
        x = list(range(len(metrics)))
        w = 0.34
        b1 = ax.bar([i - w / 2 for i in x], local_vals, width=w, label="Local (MiniLM-L6-v2 + Chroma + Hybrid)", color=AURORA_PALETTE["indigo"])
        b2 = ax.bar([i + w / 2 for i in x], prod_vals, width=w, label="Render Fallback (Hash-128 + Lexical + Turso)", color=AURORA_PALETTE["cyan"])
        ax.set_xticks(x)
        ax.set_xticklabels(metrics)
        ax.set_ylim(0, 118)
        ax.set_ylabel("Score (%)")
        ax.set_title("Local Semantic RAG vs Production Zero-ML Fallback", pad=12)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.legend(frameon=False, loc="upper left")
        for bar in list(b1) + list(b2):
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h:.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
        plt.tight_layout()
        p = out_dir / "local_vs_production_fallback.png"
        fig.savefig(p, dpi=300, facecolor="#FFFFFF")
        plt.close(fig)
        generated.append(p.name)

    # 5. Retrieval Latency Comparison
    if before and det and prod_fb:
        _save_bar(
            "retrieval_latency_comparison.png",
            "Average Query Retrieval Latency (ms)",
            ["Before (k=6)", f"Optimized Hybrid (k<={det.get('top_k', 4)})", "Render Hash Fallback"],
            [
                float(before.get("avg_query_latency_ms", 0)),
                float(det.get("avg_query_latency_ms", 0)),
                float(prod_fb.get("avg_query_latency_ms", 0)),
            ],
            [AURORA_PALETTE["slate"], AURORA_PALETTE["purple"], AURORA_PALETTE["cyan"]],
            "Latency (ms)",
            fmt="{:.2f} ms",
        )

    # 6. Automated Test Verification Chart
    if backend_tests_passed or frontend_tests_passed:
        _save_bar(
            "automated_test_results.png",
            "Automated Verification Suite Results (Passed Tests)",
            ["Backend Pytest Suite", "Frontend Vitest Suite", "Security Checks Verified"],
            [float(backend_tests_passed), float(frontend_tests_passed), float(len(report.get("security_checks") or []))],
            [AURORA_PALETTE["indigo"], AURORA_PALETTE["purple"], AURORA_PALETTE["emerald"]],
            "Count (Passed)",
            fmt="{:.0f}",
        )

    # 7. Live LLM Comparison + RAGAS Charts (ONLY when live comparison actually completed)
    llm = report.get("llm_comparison") or {}
    if llm.get("status") == "completed" and llm.get("baseline_answer_correctness") is not None:
        _save_bar(
            "baseline_vs_rag_correctness.png",
            f"Baseline LLM vs Document RAG: Answer Correctness ({llm.get('baseline_model', '')})",
            ["System A: Baseline (No Retrieval)", "System B: Adaptive Hybrid RAG"],
            [float(llm["baseline_answer_correctness"]) * 100, float(llm["rag_answer_correctness"]) * 100],
            [AURORA_PALETTE["amber"], AURORA_PALETTE["emerald"]],
            "Judge Correctness (%)",
        )
        _save_bar(
            "baseline_vs_rag_faithfulness.png",
            "Baseline LLM vs Document RAG: Faithfulness Comparison",
            ["System A: Baseline (No Retrieval)", "System B: Adaptive Hybrid RAG"],
            [float(llm.get("baseline_faithfulness", 0)) * 100, float(llm.get("rag_faithfulness", 0)) * 100],
            [AURORA_PALETTE["amber"], AURORA_PALETTE["purple"]],
            "Faithfulness (%)",
        )
        _save_bar(
            "baseline_vs_rag_relevance.png",
            "Baseline LLM vs Document RAG: Answer Relevance",
            ["System A: Baseline (No Retrieval)", "System B: Adaptive Hybrid RAG"],
            [float(llm.get("baseline_answer_relevance", 0)) * 100, float(llm.get("rag_answer_relevance", 0)) * 100],
            [AURORA_PALETTE["slate"], AURORA_PALETTE["indigo"]],
            "Answer Relevance (%)",
        )
        _save_bar(
            "end_to_end_latency_comparison.png",
            "End-to-End LLM Response Latency (ms)",
            ["System A: Baseline LLM", "System B: Retrieval + LLM"],
            [float(llm.get("baseline_avg_latency_ms", 0)), float(llm.get("rag_avg_latency_ms", 0))],
            [AURORA_PALETTE["cyan"], AURORA_PALETTE["navy"]],
            "Latency (ms)",
            fmt="{:.0f} ms",
        )
        _save_bar(
            "citation_and_missing_handling.png",
            "Grounded Citation Validity & Missing-Info Handling",
            ["Citation Validity", "RAG Missing-Info Acc.", "Baseline Missing-Info Acc."],
            [
                float(llm.get("citation_correctness", 0)) * 100,
                float(llm.get("rag_missing_info_accuracy", 0)) * 100,
                float(llm.get("baseline_missing_info_accuracy", 0)) * 100,
            ],
            [AURORA_PALETTE["emerald"], AURORA_PALETTE["purple"], AURORA_PALETTE["amber"]],
            "Rate (%)",
        )
        _save_bar(
            "citation_verification.png",
            "Grounded Source Citation Verification Rate",
            ["Valid Grounded Citations", "Fabricated Citation Rate"],
            [
                float(llm.get("citation_correctness", 0)) * 100,
                max(0.0, (1.0 - float(llm.get("citation_correctness", 0))) * 100),
            ],
            [AURORA_PALETTE["emerald"], AURORA_PALETTE["slate"]],
            "Rate (%)",
        )
        _save_bar(
            "missing_information_handling.png",
            "Missing-Information Handling & Unsupported Claim Rate",
            ["RAG Missing-Info Acc.", "Baseline Missing-Info Acc.", "RAG Unsupported Claims", "Baseline Unsupported Claims"],
            [
                float(llm.get("rag_missing_info_accuracy", 0)) * 100,
                float(llm.get("baseline_missing_info_accuracy", 0)) * 100,
                float(llm.get("rag_unsupported_claim_rate", 0)) * 100,
                float(llm.get("baseline_unsupported_claim_rate", 0)) * 100,
            ],
            [AURORA_PALETTE["purple"], AURORA_PALETTE["slate"], AURORA_PALETTE["cyan"], AURORA_PALETTE["amber"]],
            "Rate (%)",
        )

        ragas = llm.get("ragas") or {}
        if ragas.get("status") == "completed":
            r_labels = []
            r_vals = []
            for key, lbl in (
                ("faithfulness", "Faithfulness"),
                ("answer_relevancy", "Answer Relevancy"),
                ("context_precision", "Context Precision"),
                ("context_recall", "Context Recall"),
            ):
                if ragas.get(key) is not None:
                    r_labels.append(lbl)
                    r_vals.append(float(ragas[key]) * 100)
            if r_labels:
                _save_bar(
                    "ragas_framework_scores.png",
                    f"RAGAS Framework Evaluation ({ragas.get('framework', 'ragas')})",
                    r_labels,
                    r_vals,
                    [AURORA_PALETTE["purple"], AURORA_PALETTE["indigo"], AURORA_PALETTE["cyan"], AURORA_PALETTE["emerald"]][: len(r_labels)],
                    "RAGAS Score (%)",
                )

    return generated
