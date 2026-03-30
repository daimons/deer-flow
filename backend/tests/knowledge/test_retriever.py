"""Tests for knowledge base retrieval engine."""

from deerflow.knowledge.retriever import rrf_fusion, SearchResult


def test_rrf_fusion_basic():
    vector_results = [
        SearchResult(chunk_id="a", content="A", score=0.9, metadata={}, is_public=True),
        SearchResult(chunk_id="b", content="B", score=0.8, metadata={}, is_public=False),
        SearchResult(chunk_id="c", content="C", score=0.7, metadata={}, is_public=False),
    ]
    fts_results = [
        SearchResult(chunk_id="b", content="B", score=3.0, metadata={}, is_public=False),
        SearchResult(chunk_id="d", content="D", score=2.0, metadata={}, is_public=False),
    ]
    merged = rrf_fusion(vector_results, fts_results, k=60, top_k=5, public_boost=1.1)
    ids = [r.chunk_id for r in merged]
    assert "b" in ids
    assert set(ids) == {"a", "b", "c", "d"}


def test_rrf_fusion_public_boost():
    vector_results = [
        SearchResult(chunk_id="pub", content="Public", score=0.8, metadata={}, is_public=True),
        SearchResult(chunk_id="priv", content="Private", score=0.85, metadata={}, is_public=False),
    ]
    merged = rrf_fusion(vector_results, [], k=60, top_k=5, public_boost=1.5)
    assert merged[0].chunk_id == "pub"


def test_rrf_fusion_dedup():
    vector_results = [
        SearchResult(chunk_id="x", content="X", score=0.9, metadata={}, is_public=False),
    ]
    fts_results = [
        SearchResult(chunk_id="x", content="X", score=3.0, metadata={}, is_public=False),
    ]
    merged = rrf_fusion(vector_results, fts_results, k=60, top_k=5)
    assert len(merged) == 1
    single_rrf = 1.0 / (60 + 1)
    assert merged[0].rrf_score > single_rrf


def test_rrf_fusion_top_k():
    results = [
        SearchResult(chunk_id=str(i), content=f"C{i}", score=1.0 - i * 0.1, metadata={}, is_public=False)
        for i in range(10)
    ]
    merged = rrf_fusion(results, [], k=60, top_k=3)
    assert len(merged) == 3
