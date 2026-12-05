import logging
import math
import re
from typing import List, Optional, Sequence
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import Settings, get_settings

logger = logging.getLogger("vidyamitra.rag.embeddings")

# sentence-transformers/all-MiniLM-L6-v2 has max_seq_length = 256 wordpieces (~800-900 chars)
DEFAULT_CHUNK_SIZE_CHARS = 750
DEFAULT_CHUNK_OVERLAP_CHARS = 120


class EmbeddingError(Exception):
    """Raised when embedding model loading or encoding fails."""


class BaseEmbeddingProvider:
    model_name: str = "base"

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        raise NotImplementedError

    def embed_query(self, query: str) -> List[float]:
        results = self.embed_texts([query])
        if not results:
            raise EmbeddingError("Failed to generate query embedding.")
        return results[0]


class HuggingFaceEmbeddingProvider(BaseEmbeddingProvider):
    """Lazy-loading, cached SentenceTransformers embedding provider."""

    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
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


_cached_provider: Optional[HuggingFaceEmbeddingProvider] = None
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
    if _cached_provider is None or _cached_provider.model_name != cfg.EMBEDDING_MODEL_NAME:
        _cached_provider = HuggingFaceEmbeddingProvider(cfg.EMBEDDING_MODEL_NAME)
    return _cached_provider
