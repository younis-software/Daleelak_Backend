import zlib

import numpy as np
import pytest

from search_engine.semantic_engine import ConceptBackend, EmbeddingBackend, SemanticEngine


@pytest.fixture(scope="module")
def parsed(engine):
    return engine.parser.parse


def test_concept_scores_follow_data_not_invention(engine, parsed):
    p = parsed("مكان هادي")
    res = engine.semantic.score(p)
    assert res.has_signal and res.backends == ["concept"]
    df = engine.df
    best = [df.at[i, "categories"] for i in np.argsort(-res.scores)[:10]]
    assert all(set(c) & {"حدائق", "كافيهات"} for c in best)
    assert all(res.scores[i] == 0 for i in df.index if not set(df.at[i, "categories"]) & {"حدائق", "كافيهات"}
               and "طبيعة" not in df.at[i, "tag_list"])


def test_noisy_or_two_concepts_beat_one(engine, parsed):
    one = engine.semantic.score(parsed("مكان هادي")).scores
    two = engine.semantic.score(parsed("مكان هادي للدراسة")).scores
    cafes = [i for i in engine.df.index if "كافيهات" in engine.df.at[i, "categories"]]
    assert all(two[i] >= one[i] for i in cafes) and any(two[i] > one[i] for i in cafes)


def test_no_concept_no_signal(engine, parsed):
    res = engine.semantic.score(parsed("متحف الأردن"))
    assert not res.has_signal and res.scores.max() == 0


def test_reasons_in_both_languages(engine, parsed):
    ar = engine.semantic.score(parsed("بدي مكان هادي"))
    en = engine.semantic.score(parsed("a quiet place"))
    i = int(np.argmax(ar.scores))
    assert "يناسب" in ar.reasons[i][0]
    j = int(np.argmax(en.scores))
    assert "fits" in en.reasons[j][0]


def test_name_hint_uses_real_names(engine, parsed):
    res = engine.semantic.score(parsed("مكان لمشاهدة الغروب"))
    top_names = [engine.df.at[i, "الاسم بالإنجليزي"].lower() for i in np.argsort(-res.scores)[:6]]
    assert any("roof" in n for n in top_names)


class _FakeEncoder:
    def __init__(self):
        self.calls = 0

    def __call__(self, texts):
        self.calls += 1
        out = np.zeros((len(texts), 256))
        for k, t in enumerate(texts):
            t = t.lower()
            for a in range(len(t) - 2):
                out[k, zlib.crc32(t[a:a + 3].encode()) % 256] += 1
        return out


def test_embedding_backend_plumbing_and_cache(engine, tmp_path):
    enc = _FakeEncoder()
    emb = EmbeddingBackend(engine.df, engine.repo.version(), encoder=enc, cache_dir=tmp_path)
    scores, reasons = emb.score("roman theater")
    assert scores.shape == (len(engine.df),) and 0 <= scores.min() and scores.max() == pytest.approx(1.0)
    calls_after_first = enc.calls
    emb2 = EmbeddingBackend(engine.df, engine.repo.version(), encoder=enc, cache_dir=tmp_path)
    emb2.score("another query")
    assert enc.calls == calls_after_first + 1


def test_semantic_engine_combines_backends(engine, parsed):
    emb = EmbeddingBackend(engine.df, engine.repo.version(), encoder=_FakeEncoder())
    sem = SemanticEngine(engine.df, embedding_backend=emb)
    res = sem.score(parsed("بدي مكان هادي للدراسة"))
    assert res.backends == ["concept", "embedding"] and res.has_signal


def test_embedding_availability_flag_is_honest():
    try:
        import sentence_transformers  # noqa: F401
        expected = True
    except Exception:
        expected = False
    assert EmbeddingBackend.available() is expected
