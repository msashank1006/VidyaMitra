import hashlib
import importlib.util
import logging
import math
import os
from pathlib import Path
import re
import time
from typing import List, Optional, Sequence
import httpx
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import Settings, get_settings

logger = logging.getLogger("vidyamitra.rag.embeddings")

DEFAULT_CHUNK_SIZE_CHARS = 750
DEFAULT_CHUNK_OVERLAP_CHARS = 120
HF_INFERENCE_BASE = "https://router.huggingface.co/hf-inference/models"


class EmbeddingError(Exception):
    """Raised when embedding model loading or encoding fails."""


class BaseEmbeddingProvider:
    model_name: str = "base"
    model_version: str = "1"
    normalization: str = "l2"
    provider_kind: str = "base"
    expected_dim: Optional[int] = None
    is_semantic: bool = False

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        raise NotImplementedError

    def embed_query(self, query: str) -> List[float]:
        results = self.embed_texts([query])
        if not results:
            raise EmbeddingError("Failed to generate query embedding.")
        return results[0]


def _onnx_deps_available() -> bool:
    return (
        importlib.util.find_spec("onnxruntime") is not None
        and importlib.util.find_spec("tokenizers") is not None
        and importlib.util.find_spec("numpy") is not None
    )


def _canonical_model_family(name: str) -> str:
    low = (name or "").strip().lower()
    if "hash" in low:
        return "lightweight-hash-128"
    if "onnx" in low or "quint8" in low or "int8" in low:
        return "minilm-l6-v2-onnx-quint8"
    if "minilm" in low:
        return "minilm-l6-v2-fp32"
    return low


def is_vector_compatible(
    stored_dim: int,
    stored_model: str,
    active_provider: BaseEmbeddingProvider,
) -> bool:
    """Strictly validate dimension AND exact model space provenance (never assume same dim == compatible)."""
    active_dim = active_provider.expected_dim
    if active_dim is not None and stored_dim > 0 and int(stored_dim) != int(active_dim):
        return False
    stored_low = (stored_model or "").strip().lower()
    active_low = (active_provider.model_name or "").strip().lower()
    if stored_low and active_low:
        return _canonical_model_family(stored_low) == _canonical_model_family(active_low)
    return True


def _validate_and_normalize_vector(raw_vec: Sequence[float], expected_dim: Optional[int] = None) -> List[float]:
    vec = [float(x) for x in raw_vec]
    if not vec:
        raise EmbeddingError("Embedding provider returned an empty vector.")
    if expected_dim is not None and len(vec) != expected_dim:
        raise EmbeddingError(f"Embedding dimension mismatch: expected {expected_dim}, got {len(vec)}.")
    if not all(math.isfinite(x) for x in vec):
        raise EmbeddingError("Embedding vector contains non-finite NaN or Inf values.")
    norm = math.sqrt(sum(x * x for x in vec))
    if norm <= 0.0:
        raise EmbeddingError("Embedding vector has zero L2 norm.")
    return [x / norm for x in vec]


class HuggingFaceEmbeddingProvider(BaseEmbeddingProvider):
    """Lazy-loading local SentenceTransformers embedding provider (used when sentence_transformers is installed)."""

    provider_kind = "local_minilm"
    expected_dim = 384
    is_semantic = True

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self.expected_dim = 384 if "minilm" in model_name.lower() else None
        self._model = None

    def _get_model(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer

                logger.info("Loading Hugging Face embedding model: %s", self.model_name)
                self._model = SentenceTransformer(self.model_name)
            except Exception as exc:
                raise EmbeddingError(
                    f"Unable to load embedding model '{self.model_name}'."
                ) from exc
        return self._model

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        cleaned = [preprocess_text(t) for t in texts if preprocess_text(t)]
        if not cleaned:
            return []
        try:
            model = self._get_model()
            vectors = model.encode(cleaned, normalize_embeddings=True, show_progress_bar=False)
            return [vec.tolist() for vec in vectors]
        except EmbeddingError:
            raise
        except Exception as exc:
            raise EmbeddingError("Embedding generation failed.") from exc


class HuggingFaceInferenceEmbeddingProvider(BaseEmbeddingProvider):
    """Zero-RAM Hugging Face Router HTTP embedding provider compatible with 512MB hosts."""

    provider_kind = "huggingface_inference_api"
    expected_dim = 384
    is_semantic = True

    def __init__(
        self,
        model_name: str,
        api_token: str,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ) -> None:
        self.model_name = model_name
        self.expected_dim = 384 if "minilm" in model_name.lower() else None
        self._token = api_token.strip()
        self._url = f"{HF_INFERENCE_BASE}/{model_name}/pipeline/feature-extraction"
        self.timeout_seconds = max(3.0, float(timeout_seconds))
        self.max_retries = max(0, int(max_retries))

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        cleaned = [preprocess_text(t) for t in texts if preprocess_text(t)]
        if not cleaned:
            return []
        if not self._token or "your_hf" in self._token.lower() or "your_huggingface" in self._token.lower():
            raise EmbeddingError("HUGGINGFACE_API_TOKEN is missing or placeholder.")

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._token}",
        }
        payload = {"inputs": cleaned, "options": {"wait_for_model": True}}

        last_error = "Hugging Face Inference API embedding failed."
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for attempt in range(self.max_retries + 1):
                try:
                    resp = client.post(self._url, headers=headers, json=payload)
                    if resp.status_code == 200:
                        raw = resp.json()
                        if not isinstance(raw, list) or len(raw) != len(cleaned):
                            raise EmbeddingError("Hugging Face Inference API returned unexpected batch shape.")
                        vectors: List[List[float]] = []
                        for row in raw:
                            if row and isinstance(row[0], list):
                                dims = len(row[0])
                                avg = [sum(float(tok[i]) for tok in row) / len(row) for i in range(dims)]
                                vec_raw = avg
                            else:
                                vec_raw = [float(x) for x in row]
                            vectors.append(_validate_and_normalize_vector(vec_raw, expected_dim=self.expected_dim))
                        return vectors

                    if resp.status_code in (401, 403):
                        raise EmbeddingError(
                            "Hugging Face Inference authentication failed. Verify HUGGINGFACE_API_TOKEN permissions."
                        )
                    if resp.status_code == 402:
                        raise EmbeddingError("Hugging Face free-tier inference quota exceeded.")
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                        wait_s = 1.0 * (2**attempt)
                        retry_hdr = resp.headers.get("Retry-After")
                        if retry_hdr:
                            try:
                                wait_s = max(wait_s, min(float(retry_hdr), 10.0))
                            except ValueError:
                                pass
                        elif resp.status_code == 503:
                            try:
                                est = float((resp.json() or {}).get("estimated_time") or wait_s)
                                wait_s = min(max(wait_s, est), 8.0)
                            except Exception:
                                pass
                        time.sleep(wait_s)
                        continue
                    if resp.status_code == 429:
                        raise EmbeddingError("Hugging Face Inference API rate limit exceeded (HTTP 429).")
                    raise EmbeddingError(f"Hugging Face Inference API returned HTTP {resp.status_code}.")
                except EmbeddingError:
                    raise
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_error = f"Hugging Face Inference request timed out or encountered a network error."
                    if attempt < self.max_retries:
                        time.sleep(0.8 * (2**attempt))
                        continue
                    raise EmbeddingError(last_error) from exc
                except (ValueError, TypeError, KeyError) as exc:
                    raise EmbeddingError("Malformed vector response from Hugging Face Inference API.") from exc

        raise EmbeddingError(last_error)


class ONNXEmbeddingProvider(BaseEmbeddingProvider):
    """Low-RAM Quantized INT8 ONNX Runtime CPU embedder for all-MiniLM-L6-v2 (no PyTorch)."""

    provider_kind = "onnx_minilm_int8"
    expected_dim = 384
    normalization = "l2"
    is_semantic = True

    def __init__(
        self,
        *,
        model_repo: str = "sentence-transformers/all-MiniLM-L6-v2",
        model_filename: str = "onnx/model_quint8_avx2.onnx",
        cache_dir: Optional[Path] = None,
        max_seq_length: int = 256,
        batch_size: int = 8,
        intra_threads: int = 1,
        inter_threads: int = 1,
    ) -> None:
        self.model_repo = model_repo.strip()
        self.model_filename = model_filename.strip()
        self.model_version = f"{self.model_filename}@int8"
        self.model_name = f"{self.model_repo} (onnx-quint8)"
        self.cache_dir = Path(cache_dir or Path("../vector_storage/onnx_minilm")).resolve()
        self.max_seq_length = max(32, min(int(max_seq_length), 512))
        self.batch_size = max(1, min(int(batch_size), 32))
        self.intra_threads = max(1, min(int(intra_threads), 2))
        self.inter_threads = max(1, min(int(inter_threads), 2))
        self._tokenizer = None
        self._session = None
        self._input_names: List[str] = []

    def _download_if_missing(self, url: str, target_path: Path) -> None:
        if target_path.is_file() and target_path.stat().st_size > 100:
            return
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target_path.with_suffix(target_path.suffix + ".tmp")
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as resp:
                resp.raise_for_status()
                with tmp_path.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=65536):
                        if chunk:
                            fh.write(chunk)
            tmp_path.replace(target_path)
        except Exception as exc:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise EmbeddingError(f"Failed to download ONNX model artifact '{target_path.name}'.") from exc

    def _ensure_initialized(self) -> None:
        if self._session is not None and self._tokenizer is not None:
            return
        try:
            os.environ.setdefault("OMP_NUM_THREADS", str(self.intra_threads))
            os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
            os.environ.setdefault("MKL_NUM_THREADS", "1")

            import onnxruntime as ort
            from tokenizers import Tokenizer

            local_model_name = Path(self.model_filename).name
            model_path = self.cache_dir / local_model_name
            tok_path = self.cache_dir / "tokenizer.json"
            base_url = f"https://huggingface.co/{self.model_repo}/resolve/main"
            self._download_if_missing(f"{base_url}/{self.model_filename}", model_path)
            self._download_if_missing(f"{base_url}/tokenizer.json", tok_path)

            tok = Tokenizer.from_file(str(tok_path))
            tok.enable_truncation(max_length=self.max_seq_length)
            tok.enable_padding(pad_id=0, pad_token="[PAD]")

            so = ort.SessionOptions()
            so.intra_op_num_threads = self.intra_threads
            so.inter_op_num_threads = self.inter_threads
            so.enable_mem_pattern = False
            so.enable_cpu_mem_arena = False

            sess = ort.InferenceSession(
                str(model_path),
                sess_options=so,
                providers=["CPUExecutionProvider"],
            )
            self._input_names = [inp.name for inp in sess.get_inputs()]
            self._tokenizer = tok
            self._session = sess
            logger.info("Initialized ONNX INT8 embedder: %s (%s)", self.model_name, model_path.name)
        except EmbeddingError:
            raise
        except Exception as exc:
            raise EmbeddingError(f"Unable to initialize ONNX INT8 embedding runtime: {exc}") from exc

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        cleaned = [preprocess_text(t) for t in texts if preprocess_text(t)]
        if not cleaned:
            return []
        self._ensure_initialized()
        import numpy as np

        assert self._tokenizer is not None and self._session is not None
        out_vectors: List[List[float]] = []

        for start in range(0, len(cleaned), self.batch_size):
            batch = cleaned[start : start + self.batch_size]
            encodings = self._tokenizer.encode_batch(batch)
            input_ids = np.array([enc.ids for enc in encodings], dtype=np.int64)
            attention_mask = np.array([enc.attention_mask for enc in encodings], dtype=np.int64)
            type_ids = np.array([enc.type_ids for enc in encodings], dtype=np.int64)

            feed: dict = {}
            if "input_ids" in self._input_names:
                feed["input_ids"] = input_ids
            if "attention_mask" in self._input_names:
                feed["attention_mask"] = attention_mask
            if "token_type_ids" in self._input_names:
                feed["token_type_ids"] = type_ids

            outputs = self._session.run(None, feed)
            hidden = outputs[0]
            if hidden.ndim == 3:
                mask_f = attention_mask[..., None].astype(np.float32)
                summed = (hidden.astype(np.float32) * mask_f).sum(axis=1)
                counts = np.clip(mask_f.sum(axis=1), a_min=1e-9, a_max=None)
                pooled = summed / counts
            elif hidden.ndim == 2:
                pooled = hidden.astype(np.float32)
            else:
                raise EmbeddingError(f"Unexpected ONNX output tensor rank: {hidden.ndim}.")

            for row in pooled:
                out_vectors.append(_validate_and_normalize_vector(row.tolist(), expected_dim=self.expected_dim))

        return out_vectors


class LightweightHashEmbeddingProvider(BaseEmbeddingProvider):
    """Memory-minimal (0 MB ML model) deterministic 128-d hashed token embedder (non-semantic fallback)."""

    provider_kind = "lightweight_hash_128"
    expected_dim = 128
    is_semantic = False

    def __init__(self, dims: int = 128) -> None:
        self.model_name = "lightweight-hash-128"
        self.dims = dims
        self.expected_dim = dims

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        vectors: List[List[float]] = []
        for raw in texts:
            cleaned = preprocess_text(raw).lower()
            if not cleaned:
                continue
            vec = [0.0] * self.dims
            tokens = re.findall(r"[a-z0-9_+#]+", cleaned)
            for tok in tokens:
                idx = int(hashlib.sha256(tok.encode("utf-8")).hexdigest()[:8], 16) % self.dims
                vec[idx] += 1.0
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            vectors.append([x / norm for x in vec])
        return vectors


def preprocess_text(text: str) -> str:
    """Normalize whitespace for consistent embedding indexing and querying."""
    return re.sub(r"\s+", " ", (text or "")).strip()


def chunk_document(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE_CHARS,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP_CHARS,
) -> List[str]:
    """Split text into overlapping chunks compatible with all-MiniLM-L6-v2 sequence limits."""
    normalized = (text or "").strip()
    if not normalized:
        return []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return [c.strip() for c in splitter.split_text(normalized) if c.strip()]


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


_cached_provider: Optional[BaseEmbeddingProvider] = None
_cached_fallback_onnx: Optional[ONNXEmbeddingProvider] = None
_override_provider: Optional[BaseEmbeddingProvider] = None


def set_embedding_provider_override(provider: Optional[BaseEmbeddingProvider]) -> None:
    """Inject a lightweight deterministic embedding provider during automated tests."""
    global _override_provider
    _override_provider = provider


def get_embedding_provider(settings: Optional[Settings] = None) -> BaseEmbeddingProvider:
    global _cached_provider
    if _override_provider is not None:
        return _override_provider

    cfg = settings or get_settings()
    mode = (cfg.EMBEDDING_PROVIDER or "auto").strip().lower()

    if mode == "onnx":
        if not _onnx_deps_available():
            raise EmbeddingError("EMBEDDING_PROVIDER=onnx requires onnxruntime, tokenizers, and numpy.")
        target_name = f"{cfg.ONNX_MODEL_REPO} (onnx-quint8)"
        if not isinstance(_cached_provider, ONNXEmbeddingProvider) or _cached_provider.model_name != target_name:
            _cached_provider = ONNXEmbeddingProvider(
                model_repo=cfg.ONNX_MODEL_REPO,
                model_filename=cfg.ONNX_MODEL_FILENAME,
                cache_dir=cfg.resolved_onnx_cache_dir,
                max_seq_length=cfg.ONNX_MAX_SEQ_LENGTH,
                batch_size=cfg.ONNX_BATCH_SIZE,
                intra_threads=cfg.ONNX_INTRA_THREADS,
                inter_threads=cfg.ONNX_INTER_THREADS,
            )
        return _cached_provider

    if mode == "huggingface_api":
        if not isinstance(_cached_provider, HuggingFaceInferenceEmbeddingProvider) or _cached_provider.model_name != cfg.EMBEDDING_MODEL_NAME:
            _cached_provider = HuggingFaceInferenceEmbeddingProvider(
                cfg.EMBEDDING_MODEL_NAME, cfg.HUGGINGFACE_API_TOKEN
            )
        return _cached_provider

    if mode == "local" or (mode == "auto" and importlib.util.find_spec("sentence_transformers") is not None):
        if not isinstance(_cached_provider, HuggingFaceEmbeddingProvider) or _cached_provider.model_name != cfg.EMBEDDING_MODEL_NAME:
            _cached_provider = HuggingFaceEmbeddingProvider(cfg.EMBEDDING_MODEL_NAME)
        return _cached_provider

    if mode == "auto" and _onnx_deps_available():
        target_name = f"{cfg.ONNX_MODEL_REPO} (onnx-quint8)"
        if not isinstance(_cached_provider, ONNXEmbeddingProvider) or _cached_provider.model_name != target_name:
            _cached_provider = ONNXEmbeddingProvider(
                model_repo=cfg.ONNX_MODEL_REPO,
                model_filename=cfg.ONNX_MODEL_FILENAME,
                cache_dir=cfg.resolved_onnx_cache_dir,
                max_seq_length=cfg.ONNX_MAX_SEQ_LENGTH,
                batch_size=cfg.ONNX_BATCH_SIZE,
                intra_threads=cfg.ONNX_INTRA_THREADS,
                inter_threads=cfg.ONNX_INTER_THREADS,
            )
        return _cached_provider

    if mode == "auto" and cfg.HUGGINGFACE_API_TOKEN.strip():
        if not isinstance(_cached_provider, HuggingFaceInferenceEmbeddingProvider) or _cached_provider.model_name != cfg.EMBEDDING_MODEL_NAME:
            _cached_provider = HuggingFaceInferenceEmbeddingProvider(
                cfg.EMBEDDING_MODEL_NAME, cfg.HUGGINGFACE_API_TOKEN
            )
        return _cached_provider

    if not isinstance(_cached_provider, LightweightHashEmbeddingProvider):
        _cached_provider = LightweightHashEmbeddingProvider()
    return _cached_provider


def get_fallback_embedding_provider(
    settings: Optional[Settings] = None,
    *,
    exclude_kind: str = "",
) -> BaseEmbeddingProvider:
    """Return an authorized local fallback embedder when remote inference fails."""
    global _cached_fallback_onnx
    cfg = settings or get_settings()
    if exclude_kind != "onnx_minilm_int8" and _onnx_deps_available():
        target_name = f"{cfg.ONNX_MODEL_REPO} (onnx-quint8)"
        target_cache = Path(cfg.resolved_onnx_cache_dir).resolve()
        if (
            _cached_fallback_onnx is None
            or _cached_fallback_onnx.model_name != target_name
            or _cached_fallback_onnx.cache_dir != target_cache
        ):
            _cached_fallback_onnx = ONNXEmbeddingProvider(
                model_repo=cfg.ONNX_MODEL_REPO,
                model_filename=cfg.ONNX_MODEL_FILENAME,
                cache_dir=cfg.resolved_onnx_cache_dir,
                max_seq_length=cfg.ONNX_MAX_SEQ_LENGTH,
                batch_size=cfg.ONNX_BATCH_SIZE,
                intra_threads=cfg.ONNX_INTRA_THREADS,
                inter_threads=cfg.ONNX_INTER_THREADS,
            )
        return _cached_fallback_onnx
    return LightweightHashEmbeddingProvider()
