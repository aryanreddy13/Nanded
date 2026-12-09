"""Embedding providers. Real: multilingual-e5-small (mr/hi/en in one space). Tests: HashEmbedder."""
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


class E5Embedder:
    def __init__(self, model_name: str = "intfloat/multilingual-e5-small"):
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, device="cpu")
        self.dim = self._model.get_sentence_embedding_dimension()

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        prefixed = [f"{kind}: {t}" for t in texts]
        vecs = self._model.encode(prefixed, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)


def get_embedder(name: str) -> Embedder:
    if name == "hash":
        return HashEmbedder()
    return E5Embedder(name)
