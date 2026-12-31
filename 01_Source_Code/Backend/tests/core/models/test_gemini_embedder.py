from types import SimpleNamespace

import numpy as np
import pytest

from app.core.models.embeddings import GeminiEmbedder, HashEmbedder, get_embedder


class FakeModels:
    def __init__(self, dim=8, fail=False):
        self.calls, self.dim, self.fail = [], dim, fail

    def embed_content(self, model, contents, config):
        if self.fail:
            raise RuntimeError("quota")
        self.calls.append({"model": model, "n": len(contents), "task": config.task_type, "dim": config.output_dimensionality})
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[float(len(t) % 7 + 1)] + [1.0] * (self.dim - 1))
                                           for t in contents])


def emb(fake, **kw):
    return GeminiEmbedder(api_key="k", client=SimpleNamespace(models=fake), dim=fake.dim, **kw)


def test_gemini_embedder_batches_and_normalises():
    fake = FakeModels()
    vecs = emb(fake, batch_size=100).embed([f"text {i}" for i in range(250)], "passage")
    assert vecs.shape == (250, 8) and np.allclose(np.linalg.norm(vecs, axis=1), 1.0)
    assert [c["n"] for c in fake.calls] == [100, 100, 50]
    assert {c["task"] for c in fake.calls} == {"RETRIEVAL_DOCUMENT"}


def test_gemini_query_task_type():
    fake = FakeModels()
    emb(fake).embed(["pothole"], "query")
    assert fake.calls[0]["task"] == "RETRIEVAL_QUERY" and fake.calls[0]["model"] == "gemini-embedding-001"


def test_gemini_errors_propagate_for_caller_fallback():
    with pytest.raises(RuntimeError):
        emb(FakeModels(fail=True)).embed(["x"], "query")


def test_get_embedder_gemini_without_key_raises():
    with pytest.raises(ValueError):
        get_embedder("gemini", api_key="")


def test_get_embedder_hash():
    assert isinstance(get_embedder("hash"), HashEmbedder)


class RateLimited(Exception):
    code = 429


class Flaky(FakeModels):
    def __init__(self, fails):
        super().__init__()
        self.fails = fails

    def embed_content(self, model, contents, config):
        if self.fails:
            self.fails -= 1
            raise RateLimited("RESOURCE_EXHAUSTED")
        return super().embed_content(model, contents, config)


def test_backoff_retries_429_then_succeeds():
    sleeps = []
    e = emb(Flaky(2), sleep=sleeps.append, max_retries=5)
    assert e.embed(["a", "b"], "passage").shape == (2, 8)
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0]


def test_backoff_gives_up_after_max_retries():
    e = emb(Flaky(10), sleep=lambda s: None, max_retries=3)
    with pytest.raises(RateLimited):
        e.embed(["a"], "query")


def test_non_rate_limit_errors_not_retried():
    sleeps = []
    with pytest.raises(RuntimeError):
        emb(FakeModels(fail=True), sleep=sleeps.append).embed(["x"], "query")
    assert sleeps == []
