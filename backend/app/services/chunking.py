"""Cuts text into passages that are small enough to search and large enough to understand."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from app.services.embeddings import Embedder
from app.services.parsing import Block

# About 350 tokens of English; the usual embedding model reads 512.
TARGET_CHARACTERS = 1_400

_SENTENCE_END = re.compile(r"(?<=[.!?…])[\"'”’)\]]*\s+")


@dataclass(frozen=True, slots=True)
class Chunk:
    ordinal: int
    text: str
    page: int | None
    heading: str | None
    # What the embedding model reads: the passage, and where it stands.
    to_embed: str


def chunk_document(name: str, blocks: Iterable[Block], embedder: Embedder) -> list[Chunk]:
    chunks: list[Chunk] = []
    for block in blocks:
        place = _place(name, block.heading, embedder)
        chunks += (
            Chunk(ordinal, text, block.page, block.heading, place + text)
            for ordinal, text in enumerate(_split_to_fit(block.text, place, embedder, TARGET_CHARACTERS), len(chunks))
        )
    return chunks


def _place(name: str, heading: str | None, embedder: Embedder) -> str:
    """A passage like "It is 30 days." only means something together with where it stands.

    That may take a quarter of what the model reads. Otherwise there would be no room for the passage.
    """
    for parts in ((name, heading), (heading,), (name,)):
        place = "".join(f"{part}\n" for part in parts if part)
        if place and embedder.count_tokens(place) <= embedder.max_tokens // 4:
            return place
    return ""


def _split_to_fit(text: str, place: str, embedder: Embedder, target: int) -> Iterator[str]:
    """English is the exception: most languages, and columns of numbers, need more tokens for the same length."""
    for piece in split_text(text, target):
        tokens = embedder.count_tokens(place + piece)
        if tokens <= embedder.max_tokens:
            yield piece
        else:
            shorter = max(int(len(piece) * embedder.max_tokens / tokens * 0.9), 1)
            yield from _split_to_fit(piece, place, embedder, shorter)


def split_text(text: str, target: int = TARGET_CHARACTERS) -> Iterator[str]:
    """Pack whole paragraphs, or sentences where a paragraph is too long, up to the target size."""
    current = ""
    fresh = False  # does `current` hold anything besides the overlap?
    for unit, separator in _units(text, target):
        if fresh and len(current) + len(separator) + len(unit) > target:
            yield current
            current, fresh = _tail(current, target // 7), False
            if current and len(current) + len(separator) + len(unit) > target:
                current = ""
        current = f"{current}{separator}{unit}" if current else unit
        fresh = True
    if fresh:
        yield current


def _units(text: str, target: int) -> Iterator[tuple[str, str]]:
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        separator = "\n\n"
        if len(paragraph) <= target:
            yield paragraph, separator
            continue
        for sentence in _SENTENCE_END.split(paragraph):
            for part in _hard_split(sentence, target):
                yield part, separator
                separator = " "


def _hard_split(sentence: str, target: int) -> Iterator[str]:
    """Text without sentence ends, such as a table or a base64 blob."""
    while len(sentence) > target:
        cut = max(sentence.rfind("\n", 0, target), sentence.rfind(" ", 0, target))
        cut = cut if cut > target // 2 else target
        yield sentence[:cut].strip()
        sentence = sentence[cut:].strip()
    if sentence:
        yield sentence


def _tail(text: str, size: int) -> str:
    """The last whole sentences or lines, up to this size. The next passage repeats them, so that
    a fact sitting on the border is complete in at least one of the two."""
    if len(text) <= size:
        return text
    window = text[-size:] if size else ""
    starts = [match.end() for match in re.finditer(r"\n+|(?<=[.!?…])\s+", window)]
    return window[starts[0] :].strip() if starts else ""
