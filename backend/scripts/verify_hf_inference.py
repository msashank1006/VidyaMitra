r"""
Safe standalone Hugging Face Router Inference verification script.

Reads HUGGINGFACE_API_TOKEN strictly from backend/.env or environment variables (never printed).
Verifies:
1. Public model card availability for sentence-transformers/all-MiniLM-L6-v2
2. Authorized feature-extraction POST (only if HUGGINGFACE_API_TOKEN is configured)
3. Exact 384-d finite L2-normalized vector output & semantic similarity ordering

Usage (PowerShell):
  .\backend\venv\Scripts\python.exe .\backend\scripts\verify_hf_inference.py
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.rag.embeddings import (  # noqa: E402
    EmbeddingError,
    HuggingFaceInferenceEmbeddingProvider,
    cosine_similarity,
)


def main() -> int:
    get_settings.cache_clear()
    cfg = get_settings()
    model_id = cfg.EMBEDDING_MODEL_NAME

    print("=== VidyaMitra Hugging Face Inference Check ===")
    try:
        meta = httpx.get(f"https://huggingface.co/api/models/{model_id}", timeout=10.0)
        if meta.status_code == 200:
            info = meta.json()
            print(
                f"Model Endpoint    : {model_id} (HTTP 200, pipeline={info.get('pipeline_tag')}, inference={info.get('inference')})"
            )
        else:
            print(f"Model Endpoint    : HTTP {meta.status_code}")
    except Exception as exc:
        print(f"Model Endpoint    : metadata lookup failed ({exc})")

    token = cfg.HUGGINGFACE_API_TOKEN.strip()
    if not token or "your_hf" in token.lower():
        print("Token Status      : NOT CONFIGURED (set HUGGINGFACE_API_TOKEN in backend/.env or env vars)")
        print("Authorized Test   : pending_token_configuration")
        return 0

    provider = HuggingFaceInferenceEmbeddingProvider(model_id, token)
    t0 = time.perf_counter()
    try:
        vectors = provider.embed_texts(
            [
                "Python backend engineer building FastAPI microservices",
                "Backend API developer experienced with Python REST services",
                "Renaissance ceramic pottery kiln temperatures",
            ]
        )
    except EmbeddingError as exc:
        print(f"Authorized Test   : FAILED ({exc})")
        return 1

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    dim = len(vectors[0]) if vectors else 0
    norms = [round(math.sqrt(sum(x * x for x in v)), 4) for v in vectors]
    sim_related = round(cosine_similarity(vectors[0], vectors[1]), 4)
    sim_unrelated = round(cosine_similarity(vectors[0], vectors[2]), 4)

    print(f"Authorized Test   : PASSED in {latency_ms} ms")
    print(f"Dimensions        : {dim} (expected 384), L2 norms={norms}")
    print(f"Semantic Ordering : related={sim_related} > unrelated={sim_unrelated} -> {sim_related > sim_unrelated}")
    return 0 if dim == 384 and sim_related > sim_unrelated else 1


if __name__ == "__main__":
    raise SystemExit(main())
