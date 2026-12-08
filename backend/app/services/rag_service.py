import asyncio
import hashlib
import json
import logging
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx
from google import genai
from google.genai.errors import APIError

from app.core.config import settings


logger = logging.getLogger(__name__)
VECTOR_STORE_PATH = Path(__file__).resolve().parents[2] / "vector_store.json"
EMBEDDING_MODEL = "text-embedding-004"
FALLBACK_DIMENSIONS = 64
_store_lock = asyncio.Lock()


@dataclass(frozen=True, slots=True)
class VectorEntry:
    title: str
    text: str
    embedding: list[float]


def chunk_text(
    text: str,
    chunk_size: int = 350,
    overlap: int = 50,
) -> list[str]:
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size pozitif, overlap ise 0 ile chunk_size arasında olmalı")

    normalized = " ".join(text.split())
    chunks: list[str] = []
    start = 0

    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        if end < len(normalized):
            boundary = max(
                normalized.rfind(mark, start + chunk_size // 2, end)
                for mark in (".", "!", "?")
            )
            if boundary >= start + chunk_size // 2:
                end = boundary + 1
            else:
                whitespace = normalized.rfind(" ", start, end)
                if whitespace > start:
                    end = whitespace

        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(normalized):
            break

        next_start = max(start + 1, end - overlap)
        whitespace = normalized.find(" ", next_start, end)
        if whitespace >= 0:
            next_start = whitespace + 1
        start = next_start

    return chunks


def _fallback_embedding(text: str) -> list[float]:
    vector = [0.0] * FALLBACK_DIMENSIONS
    for word in re.findall(r"\w+", text.casefold()):
        bucket = int.from_bytes(
            hashlib.sha256(word.encode("utf-8")).digest()[:8],
            "big",
        ) % FALLBACK_DIMENSIONS
        vector[bucket] += 1.0

    magnitude = math.sqrt(sum(value * value for value in vector))
    if magnitude:
        vector = [value / magnitude for value in vector]
    return vector


async def _embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if not settings.gemini_api_key:
        return [_fallback_embedding(text) for text in texts]

    client = genai.Client(api_key=settings.gemini_api_key)
    try:
        response = await client.aio.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=texts,
        )
        embeddings = response.embeddings
        if embeddings is None or len(embeddings) != len(texts):
            raise ValueError("Embedding yanıtı beklenen sayıda vektör içermiyor")

        vectors: list[list[float]] = []
        for embedding in embeddings:
            if embedding.values is None:
                raise ValueError("Embedding yanıtında vektör değeri eksik")
            vector = [float(value) for value in embedding.values]
            if not vector or not all(math.isfinite(value) for value in vector):
                raise ValueError("Embedding yanıtında geçersiz vektör")
            vectors.append(vector)
        return vectors
    except (APIError, httpx.HTTPError, TimeoutError, AttributeError, TypeError, ValueError) as exc:
        logger.warning("Gemini embedding failed; using local vectors: %s", exc)
        return [_fallback_embedding(text) for text in texts]
    finally:
        await client.aio.aclose()


def _load_entries() -> list[VectorEntry]:
    if not VECTOR_STORE_PATH.exists():
        return []

    payload = json.loads(VECTOR_STORE_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("vector_store.json biçimi geçersiz")

    entries: list[VectorEntry] = []
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Vektör kaydı biçimi geçersiz")
        title = item.get("title")
        text = item.get("text")
        embedding = item.get("embedding")
        if (
            not isinstance(title, str)
            or not isinstance(text, str)
            or not isinstance(embedding, list)
        ):
            raise ValueError("Vektör kaydında zorunlu alan eksik")
        vector = [float(value) for value in embedding]
        if not all(math.isfinite(value) for value in vector):
            raise ValueError("Vektör kaydında geçersiz sayı")
        entries.append(VectorEntry(title=title, text=text, embedding=vector))
    return entries


def _save_entries(entries: list[VectorEntry]) -> None:
    VECTOR_STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = VECTOR_STORE_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(
        json.dumps(
            [asdict(entry) for entry in entries],
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    temporary_path.replace(VECTOR_STORE_PATH)


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0

    left_magnitude = math.sqrt(sum(value * value for value in left))
    right_magnitude = math.sqrt(sum(value * value for value in right))
    if not left_magnitude or not right_magnitude:
        return 0.0

    similarity = sum(a * b for a, b in zip(left, right)) / (
        left_magnitude * right_magnitude
    )
    return min(1.0, max(0.0, similarity))


async def ingest_strategy(title: str, content: str) -> dict[str, int | str]:
    chunks = chunk_text(content)
    if not chunks:
        return {"title": title, "chunks_created": 0}

    embeddings = await _embed_texts(chunks)
    new_entries = [
        VectorEntry(title=title, text=chunk, embedding=embedding)
        for chunk, embedding in zip(chunks, embeddings)
    ]
    async with _store_lock:
        entries = await asyncio.to_thread(_load_entries)
        entries.extend(new_entries)
        await asyncio.to_thread(_save_entries, entries)

    return {"title": title, "chunks_created": len(new_entries)}


async def semantic_search(
    query: str,
    top_k: int = 3,
) -> list[dict[str, float | str]]:
    normalized_query = query.strip()
    if not normalized_query or top_k <= 0:
        return []

    query_embedding = (await _embed_texts([normalized_query]))[0]
    async with _store_lock:
        entries = await asyncio.to_thread(_load_entries)

    results = [
        {
            "text": entry.text,
            "title": entry.title,
            "score": _cosine_similarity(query_embedding, entry.embedding),
        }
        for entry in entries
    ]
    results.sort(key=lambda result: result["score"], reverse=True)
    return results[: min(top_k, 20)]
