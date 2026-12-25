"""Turns text into vectors, so that passages can be found by meaning."""

import asyncio
import threading
from functools import lru_cache
from itertools import batched
from typing import Any, Protocol

from app.core.config import OPENAI_URL, get_settings
from app.models import EMBEDDING_DIMENSIONS

# From how similar on a passage is probably about the question. Every model has its own scale, so this has to be
# measured: tests/test_search_quality.py does it for questions with and without an answer in the documents.
_SIMILAR = {"BAAI/bge-small-en-v1.5": 0.62}

# Between two batches, other documents get their turn, and a worker that has to stop can do so.
_LOCAL_BATCH = 32
_OPENAI_BATCH = 128


class Embedder(Protocol):
    # Stored with every vector: vectors of different models cannot be compared.
    name: str
    # None if nobody has measured it for this model.
    similar_from: float | None

    @property
    def max_tokens(self) -> int:
        """How much of a text the model reads. It ignores the rest without an error."""

    def count_tokens(self, text: str) -> int: ...

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class LocalEmbedder:
    """Runs a small model on the CPU. No API key, and no text leaves the server."""

    def __init__(self) -> None:
        self.name = get_settings().embedding_local_model
        self.similar_from = _SIMILAR.get(self.name)
        self._model: Any = None
        self._counter: Any = None
        self._max_tokens = 0
        self._loading = threading.Lock()
        # One batch already uses all processors it may have. More at once would only slow each other down.
        self._computing = threading.Lock()

    def _load(self) -> Any:
        with self._loading:
            if self._model is None:
                from fastembed import TextEmbedding
                from tokenizers import Tokenizer

                settings = get_settings()
                cache = settings.embedding_cache_dir
                cache.mkdir(parents=True, exist_ok=True)
                model = TextEmbedding(self.name, cache_dir=str(cache), threads=settings.embedding_threads)
                tokenizer = model.model.tokenizer  # type: ignore[attr-defined]
                self._max_tokens = tokenizer.truncation["max_length"]
                # A copy that counts everything. The one in use cuts long texts off.
                self._counter = Tokenizer.from_str(tokenizer.to_str())
                self._counter.no_truncation()
                self._counter.no_padding()
                self._model = model
        return self._model

    @property
    def max_tokens(self) -> int:
        self._load()
        return self._max_tokens

    def count_tokens(self, text: str) -> int:
        self._load()
        return len(self._counter.encode(text).ids)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        def run(batch: tuple[str, ...]) -> list[list[float]]:
            model = self._load()
            with self._computing:
                return [vector.tolist() for vector in model.passage_embed(batch, batch_size=len(batch))]

        vectors: list[list[float]] = []
        for batch in batched(texts, _LOCAL_BATCH):
            vectors += await asyncio.to_thread(run, batch)
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        def run() -> list[float]:
            vector: list[float] = next(iter(self._load().query_embed(text))).tolist()
            return vector

        return await asyncio.to_thread(run)


class OpenAIEmbedder:
    # Far more than a passage can have, so there is no need to count exactly.
    max_tokens = 8_191

    def __init__(self) -> None:
        from openai import AsyncOpenAI

        settings = get_settings()
        assert settings.openai_api_key is not None
        self.name = settings.embedding_openai_model
        self.similar_from = _SIMILAR.get(self.name)
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            # Not left out: the library would look at the environment, where an empty variable breaks it.
            base_url=settings.openai_base_url or OPENAI_URL,
        )

    def count_tokens(self, text: str) -> int:
        return len(text)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for batch in batched(texts, _OPENAI_BATCH):
            response = await self._client.embeddings.create(
                model=self.name, input=list(batch), dimensions=EMBEDDING_DIMENSIONS
            )
            vectors += [item.embedding for item in response.data]
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_documents([text]))[0]


@lru_cache
def get_embedder() -> Embedder:
    return OpenAIEmbedder() if get_settings().embedding_provider == "openai" else LocalEmbedder()
