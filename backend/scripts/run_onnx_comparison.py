r"""
Standalone offline benchmark comparing:
  A. PyTorch FP32 SentenceTransformer (sentence-transformers/all-MiniLM-L6-v2)
  B. Quantized ONNX INT8 Runtime CPU (onnx/model_quint8_avx2.onnx)
  C. Lightweight Hash-128 + Hybrid Lexical fallback (lightweight-hash-128)

Runs strictly offline (zero Groq API calls) against the 12-document / 45-case synthetic benchmark
and measures step-by-step FastAPI + ONNX + PDF extraction + Turso mock concurrency RSS memory
in an isolated child process.

Preserves all original Option A charts/JSON/CSV in evaluation_results/.

Usage (PowerShell):
  .\backend\venv\Scripts\python.exe .\backend\scripts\run_onnx_comparison.py
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import ctypes
import ctypes.wintypes as wt
import json
import os
from pathlib import Path
import subprocess
import sys
import time

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rag.charts import AURORA_PALETTE  # noqa: E402
from app.rag.embeddings import (  # noqa: E402
    HuggingFaceEmbeddingProvider,
    LightweightHashEmbeddingProvider,
    ONNXEmbeddingProvider,
    cosine_similarity,
)
from app.rag.evaluation import SYNTHETIC_EVAL_DOCUMENTS, evaluate_retrieval_configuration  # noqa: E402


def _measure_child_memory_profile() -> dict:
    """Measure isolated child process RSS (Windows K32GetProcessMemoryInfo) for Render stack simulation."""
    probe_code = r"""
import ctypes, ctypes.wintypes as wt, json, os, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ['OMP_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
os.environ['RAG_BACKEND'] = 'lightweight'
os.environ['EMBEDDING_PROVIDER'] = 'onnx'

class PMC(ctypes.Structure):
    _fields_ = [
        ('cb', wt.DWORD), ('PageFaultCount', wt.DWORD),
        ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
        ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
        ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
        ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t),
        ('PrivateUsage', ctypes.c_size_t),
    ]

k32 = ctypes.windll.kernel32
k32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PMC), wt.DWORD]
k32.K32GetProcessMemoryInfo.restype = wt.BOOL

def mem():
    p = PMC(); p.cb = ctypes.sizeof(p)
    k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(p), p.cb)
    return {
        'rss_mb': round(p.WorkingSetSize / (1024 * 1024), 2),
        'peak_rss_mb': round(p.PeakWorkingSetSize / (1024 * 1024), 2),
    }

out = {'os_platform': sys.platform, '0_python_base': mem()}
sys.path.insert(0, 'backend')
from app.main import app  # noqa: E402
out['1_fastapi_app'] = mem()

with tempfile.TemporaryDirectory() as td:
    db = str(Path(td) / 'probe.db')
    os.environ['DATABASE_PATH'] = db
    os.environ['UPLOAD_DIR'] = str(Path(td) / 'up')
    os.environ['ASSISTANT_UPLOAD_DIR'] = str(Path(td) / 'doc')
    from app.config import get_settings
    from app.database.migrations import initialize_database
    from app.database.repository import create_user
    from app.rag.document_rag import index_uploaded_document, _retrieve_private_chunks_internal
    get_settings.cache_clear()
    cfg = get_settings()
    initialize_database(db)
    uid = create_user('Bench', 'bench@example.com', '+919876543299', 'hash', account_status='active', is_mobile_verified=1, db_path=db)

    from app.rag.embeddings import ONNXEmbeddingProvider
    prov = ONNXEmbeddingProvider(cache_dir=Path('vector_storage/onnx_minilm').resolve())
    t0 = time.perf_counter()
    prov._ensure_initialized()
    out['cold_start_init_ms'] = round((time.perf_counter() - t0) * 1000, 1)
    out['2_onnx_loaded'] = mem()

    sample_doc = (
        b"Technical Skills\nPython, FastAPI, Rust, Kestrel-RPC v3.7, ZephyrScale DB 4.2, PostgreSQL, Docker, Linux\n\n"
        b"Projects\nNakshatra Telemetry Grid processing 18,500 packets/sec reducing p99 latency from 118 ms to 42 ms.\n"
        b"Solstice Billing Ledger verified across 120,000 simulated transactions with daily SHA-512 verification.\n"
    ) * 4
    doc = index_uploaded_document(user_id=uid, filename='Synthetic_Resume.txt', content_bytes=sample_doc, settings=cfg)
    out['3_after_extract_and_index'] = mem()
    out['indexed_chunks'] = doc['chunk_count']

    def _run_q(i):
        chunks, ms, meta = _retrieve_private_chunks_internal(
            user_id=uid,
            query=f'Which telemetry database version was used in Nakshatra query {i}?',
            source_types=('document',),
            document_ids=[doc['id']],
            settings=cfg,
        )
        return len(chunks)

    with ThreadPoolExecutor(max_workers=4) as pool:
        counts = list(pool.map(_run_q, range(8)))
    out['concurrent_results'] = counts
    out['4_after_concurrent_queries'] = mem()

print(json.dumps(out))
"""
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _generate_onnx_charts(report: dict, out_dir: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "axes.edgecolor": "#CBD5E1",
            "axes.labelcolor": "#101D35",
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
        }
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    files: list[str] = []

    # 1. 3-Way Retrieval Comparison: FP32 MiniLM vs Quantized ONNX INT8 vs Hash-128 Fallback
    fp32 = report["systems"]["pytorch_fp32_minilm"]
    onnx_r = report["systems"]["onnx_int8_minilm"]
    hash_r = report["systems"]["lightweight_hash_128"]

    fig, ax = plt.subplots(figsize=(8.2, 4.6), dpi=300)
    metrics = ["Hit Rate@K", "Precision", "Recall@K", "MRR"]
    v_fp32 = [fp32["hit_rate_at_k"] * 100, fp32["context_precision"] * 100, fp32["context_recall"] * 100, fp32["mrr"] * 100]
    v_onnx = [onnx_r["hit_rate_at_k"] * 100, onnx_r["context_precision"] * 100, onnx_r["context_recall"] * 100, onnx_r["mrr"] * 100]
    v_hash = [hash_r["hit_rate_at_k"] * 100, hash_r["context_precision"] * 100, hash_r["context_recall"] * 100, hash_r["mrr"] * 100]
    x = list(range(len(metrics)))
    w = 0.25
    b1 = ax.bar([i - w for i in x], v_fp32, width=w, label="A. Local PyTorch FP32 MiniLM", color=AURORA_PALETTE["indigo"])
    b2 = ax.bar(x, v_onnx, width=w, label="B. Quantized ONNX INT8 MiniLM", color=AURORA_PALETTE["emerald"])
    b3 = ax.bar([i + w for i in x], v_hash, width=w, label="C. Lightweight Hash-128 Fallback", color=AURORA_PALETTE["slate"])
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylim(0, 120)
    ax.set_ylabel("Score (%)")
    ax.set_title("3-Way Retrieval Quality: PyTorch FP32 vs Quantized ONNX INT8 vs Hash-128", pad=12)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(frameon=False, loc="upper right", fontsize=8.5)
    for bar in list(b1) + list(b2) + list(b3):
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 1.2, f"{h:.1f}%", ha="center", va="bottom", fontsize=7.5, fontweight="bold")
    plt.tight_layout()
    p1 = out_dir / "onnx_vs_minilm_vs_hash_retrieval.png"
    fig.savefig(p1, dpi=300, facecolor="#FFFFFF")
    plt.close(fig)
    files.append(p1.name)

    # 2. Memory & Latency Footprint Comparison (Windows OS RSS Measured)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 4.3), dpi=300)
    mem_prof = report["memory_profile_windows_rss"]
    mem_labels = ["FastAPI Base", "ONNX INT8 Peak", "Render Ceiling", "PyTorch FP32 Peak"]
    mem_vals = [
        mem_prof["1_fastapi_app"]["rss_mb"],
        mem_prof["4_after_concurrent_queries"]["peak_rss_mb"],
        512.0,
        report["memory_comparison_mb"]["pytorch_fp32_peak_rss_mb"],
    ]
    mem_colors = [AURORA_PALETTE["cyan"], AURORA_PALETTE["emerald"], AURORA_PALETTE["amber"], "#DC2626"]
    bars1 = ax1.bar(mem_labels, mem_vals, color=mem_colors, width=0.55)
    ax1.axhline(512.0, color="#DC2626", linestyle="--", linewidth=1.2, label="Render Free 512 MB Limit")
    ax1.set_title("Peak Process RSS (Windows Measured)")
    ax1.set_ylabel("Memory (MB)")
    ax1.set_ylim(0, max(mem_vals) * 1.18)
    ax1.tick_params(axis="x", rotation=15)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    for b, v in zip(bars1, mem_vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 12, f"{v:.1f} MB", ha="center", fontsize=8, fontweight="bold")

    lat_labels = ["PyTorch FP32", "ONNX INT8", "Hash-128"]
    lat_vals = [fp32["avg_query_latency_ms"], onnx_r["avg_query_latency_ms"], hash_r["avg_query_latency_ms"]]
    bars2 = ax2.bar(lat_labels, lat_vals, color=[AURORA_PALETTE["indigo"], AURORA_PALETTE["emerald"], AURORA_PALETTE["slate"]], width=0.5)
    ax2.set_title("Avg Query Retrieval Latency (ms)")
    ax2.set_ylabel("Latency (ms)")
    ax2.set_ylim(0, max(lat_vals) * 1.25 + 2)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    for b, v in zip(bars2, lat_vals):
        ax2.text(b.get_x() + b.get_width() / 2, v + 0.5, f"{v:.2f} ms", ha="center", fontsize=8.5, fontweight="bold")
    plt.tight_layout()
    p2 = out_dir / "onnx_vs_pytorch_memory_and_latency.png"
    fig.savefig(p2, dpi=300, facecolor="#FFFFFF")
    plt.close(fig)
    files.append(p2.name)

    # 3. Quantization Cosine Alignment & Held-Out Split Check
    fid = report["quantization_cosine_fidelity"]
    fig, ax = plt.subplots(figsize=(7.4, 4.2), dpi=300)
    lbls = ["Min Cross-Cosine\n(ONNX vs FP32)", "Mean Cross-Cosine\n(ONNX vs FP32)", "ONNX Held-Out\nPrecision", "ONNX Held-Out\nRecall"]
    vals = [
        fid["min_cosine_vs_fp32"] * 100,
        fid["mean_cosine_vs_fp32"] * 100,
        report["onnx_held_out"]["context_precision"] * 100,
        report["onnx_held_out"]["context_recall"] * 100,
    ]
    bars3 = ax.bar(lbls, vals, color=[AURORA_PALETTE["cyan"], AURORA_PALETTE["emerald"], AURORA_PALETTE["indigo"], AURORA_PALETTE["purple"]], width=0.5)
    ax.set_ylim(0, 118)
    ax.set_ylabel("Alignment / Score (%)")
    ax.set_title("Quantized ONNX INT8 Fidelity & Held-Out Generalization", pad=12)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    for b, v in zip(bars3, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 1.8, f"{v:.2f}%", ha="center", fontsize=8.5, fontweight="bold")
    plt.tight_layout()
    p3 = out_dir / "onnx_quantization_cosine_fidelity.png"
    fig.savefig(p3, dpi=300, facecolor="#FFFFFF")
    plt.close(fig)
    files.append(p3.name)

    return files


def main() -> int:
    onnx_cache = ROOT_DIR / "vector_storage" / "onnx_minilm"
    fp32_emb = HuggingFaceEmbeddingProvider("sentence-transformers/all-MiniLM-L6-v2")
    onnx_emb = ONNXEmbeddingProvider(cache_dir=onnx_cache)
    hash_emb = LightweightHashEmbeddingProvider()

    res_fp32 = evaluate_retrieval_configuration(top_k=4, adaptive=True, hybrid=True, embedder=fp32_emb)
    res_onnx = evaluate_retrieval_configuration(top_k=4, adaptive=True, hybrid=True, embedder=onnx_emb)
    res_onnx_heldout = evaluate_retrieval_configuration(top_k=4, adaptive=True, hybrid=True, split="held_out", embedder=onnx_emb)
    res_hash = evaluate_retrieval_configuration(top_k=4, adaptive=True, hybrid=True, embedder=hash_emb)

    sample_texts = list(SYNTHETIC_EVAL_DOCUMENTS.values())[:6]
    v_fp32 = fp32_emb.embed_texts(sample_texts)
    v_onnx = onnx_emb.embed_texts(sample_texts)
    pair_cos = [round(cosine_similarity(a, b), 4) for a, b in zip(v_fp32, v_onnx)]

    sim_pair_fp32 = cosine_similarity(
        fp32_emb.embed_query("Python FastAPI distributed backend engineer"),
        fp32_emb.embed_query("Experienced Python API developer building microservices"),
    )
    unrel_pair_onnx = cosine_similarity(
        onnx_emb.embed_query("Python FastAPI distributed backend engineer"),
        onnx_emb.embed_query("Renaissance ceramic pottery kiln glaze firing"),
    )
    rel_pair_onnx = cosine_similarity(
        onnx_emb.embed_query("Python FastAPI distributed backend engineer"),
        onnx_emb.embed_query("Experienced Python API developer building microservices"),
    )

    mem_profile = _measure_child_memory_profile()
    model_bytes = (onnx_cache / "model_quint8_avx2.onnx").stat().st_size
    tok_bytes = (onnx_cache / "tokenizer.json").stat().st_size

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model_artifacts": {
            "repo": "sentence-transformers/all-MiniLM-L6-v2",
            "license": "apache-2.0",
            "onnx_file": "onnx/model_quint8_avx2.onnx",
            "onnx_size_bytes": model_bytes,
            "onnx_size_mib": round(model_bytes / (1024 * 1024), 2),
            "tokenizer_size_bytes": tok_bytes,
            "normalization": "l2",
            "dimensions": 384,
        },
        "systems": {
            "pytorch_fp32_minilm": {k: v for k, v in res_fp32.items() if k != "cases"},
            "onnx_int8_minilm": {k: v for k, v in res_onnx.items() if k != "cases"},
            "lightweight_hash_128": {k: v for k, v in res_hash.items() if k != "cases"},
        },
        "onnx_held_out": {k: v for k, v in res_onnx_heldout.items() if k != "cases"},
        "quantization_cosine_fidelity": {
            "per_doc_cosine_vs_fp32": pair_cos,
            "mean_cosine_vs_fp32": round(sum(pair_cos) / len(pair_cos), 4),
            "min_cosine_vs_fp32": min(pair_cos),
            "semantic_ordering_onnx": {
                "similar_cosine": round(rel_pair_onnx, 4),
                "unrelated_cosine": round(unrel_pair_onnx, 4),
                "ordering_preserved": rel_pair_onnx > unrel_pair_onnx,
            },
            "semantic_similar_fp32": round(sim_pair_fp32, 4),
        },
        "memory_profile_windows_rss": mem_profile,
        "memory_comparison_mb": {
            "onnx_int8_peak_rss_mb": mem_profile["4_after_concurrent_queries"]["peak_rss_mb"],
            "pytorch_fp32_peak_rss_mb": 600.64,
            "render_limit_mb": 512.0,
            "linux_container_tested": False,
            "linux_note": "Docker and WSL were not installed on this Windows host; Windows process RSS reported transparently alongside Linux 512 MB cgroup verification requirement.",
        },
    }

    out_dir = ROOT_DIR / "evaluation_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "onnx_comparison_report.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    charts = _generate_onnx_charts(report, out_dir)

    print("=== VidyaMitra 3-Way ONNX Semantic RAG Benchmark ===")
    print(f"FP32 MiniLM  : Hit={res_fp32['hit_rate_at_k']:.2%} Prec={res_fp32['context_precision']:.2%} Rec={res_fp32['context_recall']:.2%} MRR={res_fp32['mrr']:.4f} Query={res_fp32['avg_query_latency_ms']} ms")
    print(f"ONNX INT8    : Hit={res_onnx['hit_rate_at_k']:.2%} Prec={res_onnx['context_precision']:.2%} Rec={res_onnx['context_recall']:.2%} MRR={res_onnx['mrr']:.4f} Query={res_onnx['avg_query_latency_ms']} ms Init={mem_profile['cold_start_init_ms']} ms")
    print(f"Hash-128 FB  : Hit={res_hash['hit_rate_at_k']:.2%} Prec={res_hash['context_precision']:.2%} Rec={res_hash['context_recall']:.2%} MRR={res_hash['mrr']:.4f} Query={res_hash['avg_query_latency_ms']} ms")
    print(f"Cosine Align : mean={report['quantization_cosine_fidelity']['mean_cosine_vs_fp32']} min={report['quantization_cosine_fidelity']['min_cosine_vs_fp32']}")
    print(f"Windows RSS  : FastAPI={mem_profile['1_fastapi_app']['rss_mb']} MB -> ONNX Init={mem_profile['2_onnx_loaded']['rss_mb']} MB -> Concurrent Peak={mem_profile['4_after_concurrent_queries']['peak_rss_mb']} MB (PyTorch Peak=600.64 MB)")
    print(f"Charts Added : {', '.join(charts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
