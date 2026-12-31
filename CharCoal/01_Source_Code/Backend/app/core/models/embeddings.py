"""Embedding providers. API: OpenAI (EMBEDDER=openai) or Gemini (EMBEDDER=gemini) (multilingual, no local model). Optional:
multilingual-e5-small via sentence-transformers (requirements-optional.txt). Tests/offline: HashEmbedder."""
import hashlib
import re
import time
from typing import Literal, Protocol

import numpy as np

from app.llm.base import retryable_429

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


_STOP = frozenset("""a an and are as at be been but by for from has have in is it its of on or our that the
their there this to was were will with my me we i you your he she they them his her not no so very near
since from about into over under after before also please sir madam""".split())


def _stem(w: str) -> str:
    """Tiny suffix stripper: plurals and common verb endings fold together (potholes ~ pothole)."""
    if len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("es") and w[:-2].endswith(("sh", "ch", "x", "ss", "z")):
        return w[:-2]
    if w.endswith("ing") and len(w) > 5:
        return w[:-3]
    if w.endswith("ed") and len(w) > 4:
        return w[:-2]
    if w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def bm25_tokens(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 1]


class BM25Embedder:
    """Corpus-fitted BM25 in numpy, no downloads. Fitted on the first "passage" batch (the English history);
    passages get BM25 term weights, queries idf weights, both L2-normalised, so a dot product is a normalised
    BM25 score. Words outside the history vocabulary (e.g. untranslated Marathi) give a zero vector, which
    case memory treats as "no relevant precedent". State is saved with the index cache."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.vocab: dict[str, int] = {}
        self.idf = np.zeros(0, dtype=np.float32)
        self.avgdl = 1.0

    @property
    def dim(self) -> int:
        return max(1, len(self.vocab))

    @property
    def fitted(self) -> bool:
        return bool(self.vocab)

    def fit(self, texts: list[str]) -> "BM25Embedder":
        docs = [bm25_tokens(t) for t in texts]
        df: dict[str, int] = {}
        for d in docs:
            for w in set(d):
                df[w] = df.get(w, 0) + 1
        self.vocab = {w: i for i, w in enumerate(sorted(df))}
        n = max(1, len(docs))
        self.idf = np.array([np.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5)) for w in sorted(df)], dtype=np.float32)
        self.avgdl = float(np.mean([len(d) for d in docs])) if docs else 1.0
        return self

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        if not self.fitted and kind == "passage":
            self.fit(texts)
        m = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            toks = [t for t in bm25_tokens(text) if t in self.vocab]
            if not toks:
                continue
            counts: dict[str, int] = {}
            for t in toks:
                counts[t] = counts.get(t, 0) + 1
            for t, tf in counts.items():
                j = self.vocab[t]
                if kind == "passage":
                    norm = 1 - self.b + self.b * len(toks) / self.avgdl
                    m[row, j] = self.idf[j] * tf * (self.k1 + 1) / (tf + self.k1 * norm)
                else:
                    m[row, j] = self.idf[j]
        return _normalise(m)

    def state(self) -> dict:
        return {"k1": self.k1, "b": self.b, "avgdl": self.avgdl, "vocab": sorted(self.vocab, key=self.vocab.get),
                "idf": [float(x) for x in self.idf]}

    def load_state(self, st: dict) -> None:
        self.k1, self.b, self.avgdl = st["k1"], st["b"], st["avgdl"]
        self.vocab = {w: i for i, w in enumerate(st["vocab"])}
        self.idf = np.array(st["idf"], dtype=np.float32)


class GeminiEmbedder:
    """Gemini embedding API. Raises on API errors; callers fall back (no precedents / hash embedder)."""

    TASKS = {"query": "RETRIEVAL_QUERY", "passage": "RETRIEVAL_DOCUMENT"}

    def __init__(self, api_key: str, model: str = "gemini-embedding-001", dim: int = 768, batch_size: int = 100,
                 client=None, max_retries: int = 6, base_delay: float = 2.0, sleep=None):
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        self._client, self.model, self.dim, self.batch_size = client, model, dim, batch_size
        self.max_retries, self.base_delay = max_retries, base_delay
        self._sleep = sleep or time.sleep

    @staticmethod
    def _rate_limited(e: Exception) -> bool:
        return _retryable_429(e)

    def _call(self, contents, cfg):
        for attempt in range(self.max_retries + 1):
            try:
                return self._client.models.embed_content(model=self.model, contents=contents, config=cfg)
            except Exception as e:
                if not self._rate_limited(e) or attempt == self.max_retries:
                    raise
                self._sleep(min(60.0, self.base_delay * 2 ** attempt))  # exponential backoff on 429

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        from google.genai import types

        cfg = types.EmbedContentConfig(task_type=self.TASKS[kind], output_dimensionality=self.dim)
        rows: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            res = self._call(texts[i:i + self.batch_size], cfg)
            rows.extend(e.values for e in res.embeddings)
        return _normalise(np.asarray(rows, dtype=np.float32).reshape(len(texts), self.dim))


_retryable_429 = retryable_429


class OpenAIEmbedder:
    """OpenAI embeddings (text-embedding-3-small, multilingual). Batched, backoff on 429 rate limits."""

    def __init__(self, api_key: str, model: str = "text-embedding-3-small", dim: int = 1536, batch_size: int = 100,
                 client=None, max_retries: int = 6, base_delay: float = 2.0, sleep=None):
        if client is None:
            import openai

            client = openai.OpenAI(api_key=api_key, max_retries=0, timeout=60)
        self._client, self.model, self.dim, self.batch_size = client, model, dim, batch_size
        self.max_retries, self.base_delay = max_retries, base_delay
        self._sleep = sleep or time.sleep

    def _call(self, batch: list[str]):
        for attempt in range(self.max_retries + 1):
            try:
                return self._client.embeddings.create(model=self.model, input=batch)
            except Exception as e:
                if not _retryable_429(e) or attempt == self.max_retries:
                    raise
                self._sleep(min(60.0, self.base_delay * 2 ** attempt))

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        rows: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = [t if t.strip() else "(empty)" for t in texts[i:i + self.batch_size]]  # API rejects ""
            res = self._call(batch)
            rows.extend(d.embedding for d in sorted(res.data, key=lambda d: d.index))
        return _normalise(np.asarray(rows, dtype=np.float32).reshape(len(texts), -1))


class E5Embedder:
    def __init__(self, model_name: str = "intfloat/multilingual-e5-small"):
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, device="cpu")
        self.dim = self._model.get_sentence_embedding_dimension()

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        prefixed = [f"{kind}: {t}" for t in texts]
        vecs = self._model.encode(prefixed, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)


def get_embedder(name: str, api_key: str = "", openai_api_key: str = "") -> Embedder:
    if name == "hash":
        return HashEmbedder()
    if name == "bm25":
        return BM25Embedder()
    if name == "openai":
        if not openai_api_key:
            raise ValueError("OPENAI_API_KEY is not set")
        return OpenAIEmbedder(openai_api_key)
    if name == "gemini":
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not set")
        return GeminiEmbedder(api_key)
    return E5Embedder(name)  # a sentence-transformers model name (optional extra)
