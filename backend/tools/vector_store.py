"""
RAG Vector Store — ChromaDB + ONNX all-MiniLM-L6-v2

Implements the full Retrieval-Augmented Generation pipeline for document mode:
  1. chunk_text()      — split raw document text into overlapping chunks
  2. index_document()  — embed chunks & store in a per-thread ChromaDB collection
  3. query_collection()— embed query & retrieve top-k semantically similar chunks
  4. delete_collection()— cleanup a thread's collection after pipeline completion

Design:
  - Uses ChromaDB's native DefaultEmbeddingFunction (all-MiniLM-L6-v2 ONNX, 384-dim).
  - Fast, self-contained, runs locally on CPU with zero paid API calls.
  - Persists collections to ./backend/rag_store/.
"""
from __future__ import annotations

import os
import re
import uuid
from typing import List, Dict, Optional

import chromadb
from chromadb.utils import embedding_functions

CHROMA_PERSIST_DIR = os.path.join(os.path.dirname(__file__), "..", "rag_store")

_chroma_client = None
_default_ef = None


def _get_client():
    global _chroma_client
    if _chroma_client is None:
        os.makedirs(CHROMA_PERSIST_DIR, exist_ok=True)
        _chroma_client = chromadb.PersistentClient(path=os.path.abspath(CHROMA_PERSIST_DIR))
    return _chroma_client


def _get_embedding_fn():
    global _default_ef
    if _default_ef is None:
        _default_ef = embedding_functions.DefaultEmbeddingFunction()
    return _default_ef


# ── Chunking ────────────────────────────────────────────────────────────────────

def chunk_text(
    text: str,
    chunk_size: int = 400,
    overlap: int = 80,
    min_chunk_len: int = 40,
) -> List[str]:
    """
    Split text into overlapping fixed-size word chunks.
    Sentence-aware: tries to break at sentence boundaries.
    """
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []

    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: List[str] = []
    current_words: List[str] = []

    for sentence in sentences:
        words = sentence.split()
        current_words.extend(words)

        if len(current_words) >= chunk_size:
            chunk = " ".join(current_words[:chunk_size])
            if len(chunk) >= min_chunk_len:
                chunks.append(chunk)
            current_words = current_words[chunk_size - overlap:]

    if current_words:
        chunk = " ".join(current_words)
        if len(chunk) >= min_chunk_len:
            chunks.append(chunk)

    return chunks


# ── Index ───────────────────────────────────────────────────────────────────────

def index_document(
    thread_id: str,
    sources: List[Dict],
    chunk_size: int = 400,
    overlap: int = 80,
) -> int:
    """
    Chunk + embed + store all source pages for a thread into ChromaDB.
    Returns total number of chunks stored.
    """
    client = _get_client()
    ef = _get_embedding_fn()
    collection_name = f"thread_{thread_id.replace('-', '_')}"

    # Drop existing collection for this thread if it exists
    try:
        client.delete_collection(collection_name)
    except Exception:
        pass

    collection = client.get_or_create_collection(
        name=collection_name,
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )

    all_texts: List[str] = []
    all_ids: List[str] = []
    all_metas: List[Dict] = []

    for src in sources:
        content = (src.get("content") or "").strip()
        if not content:
            continue
        chunks = chunk_text(content, chunk_size=chunk_size, overlap=overlap)
        for i, chunk in enumerate(chunks):
            all_texts.append(chunk)
            all_ids.append(str(uuid.uuid4()))
            all_metas.append({
                "source_id": src.get("source_id", ""),
                "title": src.get("title", ""),
                "page": str(src.get("page", 0)),
                "chunk_index": str(i),
            })

    if not all_texts:
        return 0

    # Add to collection (Chroma embeds all_texts automatically using ef)
    batch_size = 64
    for i in range(0, len(all_texts), batch_size):
        b_ids = all_ids[i: i + batch_size]
        b_texts = all_texts[i: i + batch_size]
        b_metas = all_metas[i: i + batch_size]
        collection.add(
            ids=b_ids,
            documents=b_texts,
            metadatas=b_metas,
        )

    return len(all_texts)


# ── Query ───────────────────────────────────────────────────────────────────────

def query_collection(
    thread_id: str,
    query: str,
    top_k: int = 5,
) -> List[Dict]:
    """
    Semantic search: embeds query and returns top_k most similar chunks.
    """
    client = _get_client()
    ef = _get_embedding_fn()
    collection_name = f"thread_{thread_id.replace('-', '_')}"

    try:
        collection = client.get_collection(
            name=collection_name,
            embedding_function=ef,
        )
    except Exception:
        return []

    count = collection.count()
    if count == 0:
        return []

    results = collection.query(
        query_texts=[query],
        n_results=min(top_k, count),
        include=["documents", "metadatas", "distances"],
    )

    chunks = []
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    for doc, meta, dist in zip(docs, metas, distances):
        # Cosine distance to similarity: 1 - dist
        score = round(max(0.0, 1.0 - dist), 4)
        chunks.append({
            "text": doc,
            "source_id": meta.get("source_id", ""),
            "title": meta.get("title", ""),
            "page": int(meta.get("page", 0)),
            "chunk_index": int(meta.get("chunk_index", 0)),
            "score": score,
        })

    return chunks


# ── Delete ──────────────────────────────────────────────────────────────────────

def delete_collection(thread_id: str) -> None:
    """Remove a thread's ChromaDB collection."""
    client = _get_client()
    collection_name = f"thread_{thread_id.replace('-', '_')}"
    try:
        client.delete_collection(collection_name)
    except Exception:
        pass


def rag_available() -> bool:
    """Check if ChromaDB is available."""
    try:
        import chromadb
        return True
    except ImportError:
        return False
