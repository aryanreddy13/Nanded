from types import SimpleNamespace

import numpy as np
import pytest

from app.core.models.embeddings import OpenAIEmbedder, get_embedder


class Fake:
    def __init__(self, fails=0, error=None, dim=4):
        self.calls, self.fails, self.error, self.dim = [], fails, error, dim

    def create(self, model, input, **kw):
        if self.fails:
            self.fails -= 1
            raise self.error
        self.calls.append({"model": model, "n": len(input)})
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=[float(len(t) % 5 + 1)] + [1.0] * (self.dim - 1))
                                     for i, t in enumerate(input)])


class RateLimit(Exception):
    status_code = 429
    body = {"code": "rate_limit_exceeded"}


class NoQuota(Exception):
    status_code = 429
    body = {"code": "insufficient_quota", "type": "insufficient_quota"}


def emb(fake, **kw):
    return OpenAIEmbedder(api_key="k", client=SimpleNamespace(embeddings=fake), dim=fake.dim, **kw)


def test_openai_embedder_batches_normalises_and_uses_model():
    fake = Fake()
    v = emb(fake, batch_size=100).embed([f"t{i}" for i in range(230)], "passage")
    assert v.shape == (230, 4) and np.allclose(np.linalg.norm(v, axis=1), 1.0)
    assert [c["n"] for c in fake.calls] == [100, 100, 30]
    assert fake.calls[0]["model"] == "text-embedding-3-small"


def test_openai_backoff_on_rate_limit():
    sleeps = []
    v = emb(Fake(fails=2, error=RateLimit()), sleep=sleeps.append).embed(["a"], "query")
    assert v.shape == (1, 4) and len(sleeps) == 2 and sleeps[1] > sleeps[0]


def test_openai_insufficient_quota_not_retried():
    sleeps = []
    with pytest.raises(NoQuota):
        emb(Fake(fails=1, error=NoQuota()), sleep=sleeps.append).embed(["a"], "query")
    assert sleeps == []


def test_empty_strings_replaced_not_sent_blank():
    fake = Fake()
    emb(fake).embed(["", "ok"], "passage")
    assert fake.calls[0]["n"] == 2


def test_get_embedder_openai():
    assert isinstance(get_embedder("openai", openai_api_key="k"), OpenAIEmbedder)
    with pytest.raises(ValueError):
        get_embedder("openai", openai_api_key="")
