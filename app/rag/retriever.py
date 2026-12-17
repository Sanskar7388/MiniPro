"""Hybrid retriever combining BM25 and ChromaDB vector search with Reciprocal Rank Fusion."""

import hashlib
import logging
import math
import re
from typing import Any, Callable, Optional

from rank_bm25 import BM25Okapi

from app.schemas.claim import PolicyChunk

logger = logging.getLogger("claimsense.rag")


def _fallback_bow_embed(texts: list[str]) -> list[list[float]]:
    """Lightweight normalized bag-of-words embedding fallback."""
    vectors: list[list[float]] = []
    for t in texts:
        vec = [0.0] * 64
        for tok in re.findall(r"[a-z0-9]+", t.lower()):
            idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % 64
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        vectors.append([v / norm for v in vec])
    return vectors


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1e-9
    nb = math.sqrt(sum(y * y for y in b)) or 1e-9
    return dot / (na * nb)


class _InMemoryVectorIndex:
    """Fallback vector index when ChromaDB native extensions are blocked by OS policy."""

    def __init__(self) -> None:
        self._vectors: dict[str, list[float]] = {}

    def get(self, ids: list[str]) -> dict[str, list[str]]:
        return {"ids": [i for i in ids if i in self._vectors]}

    def add(self, ids: list[str], embeddings: list[list[float]], **_kwargs: Any) -> None:
        for cid, emb in zip(ids, embeddings):
            self._vectors[cid] = emb

    def query(self, query_embeddings: list[list[float]], n_results: int = 5) -> dict[str, list[list[str]]]:
        q = query_embeddings[0]
        scored = sorted(
            self._vectors.items(),
            key=lambda kv: _cosine_sim(q, kv[1]),
            reverse=True,
        )[:n_results]
        return {"ids": [[cid for cid, _ in scored]]}


_CHROMADB_AVAILABLE: Optional[bool] = None


def _get_chromadb():
    global _CHROMADB_AVAILABLE
    if _CHROMADB_AVAILABLE is False:
        return None
    try:
        import chromadb
        _CHROMADB_AVAILABLE = True
        return chromadb
    except ImportError:
        _CHROMADB_AVAILABLE = False
        return None


class HybridRetriever:
    """Hybrid BM25 + ChromaDB vector retriever merged via RRF."""

    def __init__(
        self,
        chunks: list[PolicyChunk],
        persist_dir: Optional[str] = None,
        collection_name: str = "motor_policy_clauses",
        model_name: str = "all-MiniLM-L6-v2",
        embed_fn: Optional[Callable[[list[str]], list[list[float]]]] = None,
    ) -> None:
        self.chunks = chunks
        self._chunk_by_id: dict[str, PolicyChunk] = {c.clause_id: c for c in chunks}
        self._tokenized_corpus = [_tokenize(c.text) for c in chunks]
        self._bm25 = BM25Okapi(self._tokenized_corpus) if chunks else None

        if embed_fn is not None:
            self._embed_fn = embed_fn
        else:
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(model_name)
                self._embed_fn = lambda texts: self._model.encode(texts, normalize_embeddings=True).tolist()
            except Exception as exc:
                logger.warning(f"SentenceTransformer unavailable ({exc}); using BoW fallback embeddings.")
                self._embed_fn = _fallback_bow_embed

        chromadb = _get_chromadb() if persist_dir else None
        if chromadb is not None:
            self._chroma_client = chromadb.PersistentClient(path=persist_dir)
            self._collection: Any = self._chroma_client.get_or_create_collection(
                name=collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            self.using_chromadb = True
        else:
            self._collection = _InMemoryVectorIndex()
            self.using_chromadb = False

        self._index_chunks()

    def _index_chunks(self) -> None:
        if not self.chunks:
            return
        ids = [c.clause_id for c in self.chunks]
        existing = set(self._collection.get(ids=ids)["ids"])
        missing = [c for c in self.chunks if c.clause_id not in existing]
        if not missing:
            return
        embeddings = self._embed_fn([c.text for c in missing])
        self._collection.add(
            ids=[c.clause_id for c in missing],
            documents=[c.text for c in missing],
            embeddings=embeddings,
            metadatas=[
                {
                    "clause_id": c.clause_id,
                    "title": c.title,
                    "section": c.section,
                    "doc": c.doc,
                    "page": c.page,
                }
                for c in missing
            ],
        )

    def retrieve(self, query: str, top_k: int = 5, rrf_k: int = 60) -> list[PolicyChunk]:
        """Retrieve top_k policy clauses using BM25 + vector search + RRF."""
        if not self.chunks:
            return []

        n_candidates = min(len(self.chunks), max(top_k * 2, 10))
        rrf_scores: dict[str, float] = {}

        if self._bm25 is not None:
            tokens = _tokenize(query)
            bm25_scores = self._bm25.get_scores(tokens)
            ranked_bm25 = [
                i
                for i in sorted(
                    range(len(self.chunks)),
                    key=lambda idx: bm25_scores[idx],
                    reverse=True,
                )
                if bm25_scores[i] > 0
            ][:n_candidates]
            for rank, idx in enumerate(ranked_bm25, start=1):
                cid = self.chunks[idx].clause_id
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

        query_emb = self._embed_fn([query])[0]
        vec_res = self._collection.query(
            query_embeddings=[query_emb],
            n_results=n_candidates,
        )
        vec_ids = vec_res.get("ids", [[]])[0]
        for rank, cid in enumerate(vec_ids, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

        sorted_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)[:top_k]
        results: list[PolicyChunk] = []
        for cid in sorted_ids:
            base = self._chunk_by_id[cid]
            results.append(base.model_copy(update={"score": round(rrf_scores[cid], 6)}))
        return results
