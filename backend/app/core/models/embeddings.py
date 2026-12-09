"""Embedding providers. Default: Gemini embedding API (multilingual, no local model). Optional:
multilingual-e5-small via sentence-transformers (requirements-optional.txt). Tests/offline: HashEmbedder."""
import hashlib
import re
from typing import Literal, Protocol

import numpy as np

Kind = Literal["query", "passage"]


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray: ...


def _normalise(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (m / norms).astype(np.float32)


class HashEmbedder:
    """Deterministic bag of hashed word unigrams + character trigrams. No downloads; for tests and offline demos."""

    def __init__(self, dim: int = 256):
        self.dim = dim

    def _features(self, text: str) -> list[str]:
        words = re.findall(r"\w+", text.lower())
        grams = [w[i:i + 3] for w in words for i in range(max(1, len(w) - 2))]
        return words + grams

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        m = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for f in self._features(text):
                h = int.from_bytes(hashlib.md5(f.encode()).digest()[:4], "little")
                m[row, h % self.dim] += 1.0
        return _normalise(m)


class GeminiEmbedder:
    """Gemini embedding API. Raises on API errors; callers fall back (no precedents / hash embedder)."""

    TASKS = {"query": "RETRIEVAL_QUERY", "passage": "RETRIEVAL_DOCUMENT"}

    def __init__(self, api_key: str, model: str = "gemini-embedding-001", dim: int = 768, batch_size: int = 100,
                 client=None):
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        self._client, self.model, self.dim, self.batch_size = client, model, dim, batch_size

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        from google.genai import types

        cfg = types.EmbedContentConfig(task_type=self.TASKS[kind], output_dimensionality=self.dim)
        rows: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            res = self._client.models.embed_content(model=self.model, contents=texts[i:i + self.batch_size], config=cfg)
            rows.extend(e.values for e in res.embeddings)
        return _normalise(np.asarray(rows, dtype=np.float32).reshape(len(texts), self.dim))


class E5Embedder:
    def __init__(self, model_name: str = "intfloat/multilingual-e5-small"):
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, device="cpu")
        self.dim = self._model.get_sentence_embedding_dimension()

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        prefixed = [f"{kind}: {t}" for t in texts]
        vecs = self._model.encode(prefixed, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)


def get_embedder(name: str, api_key: str = "") -> Embedder:
    if name == "hash":
        return HashEmbedder()
    if name == "gemini":
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        return GeminiEmbedder(api_key)
    return E5Embedder(name)  # a sentence-transformers model name (optional extra)
