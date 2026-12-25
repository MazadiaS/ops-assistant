"""Turns an uploaded file into text blocks.

Files come from outside and the parsers are large, so a broken or hostile file
is read in a child process: it has a time limit, a memory limit, and none of our
secrets in its environment.
"""

import asyncio
import csv
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass
from itertools import zip_longest
from pathlib import Path, PurePosixPath
from typing import Any

from app.core.language import Sentence, pack, say, unpack

CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
}
MAX_PAGES = 1_000
MAX_CHARACTERS = 4_000_000
MAX_CSV_ROWS = 20_000
_MAX_UNPACKED_BYTES = 200 * 1024 * 1024
# Every passage repeats the headings above it. Longer than this, it is a paragraph that somebody has made large.
_MAX_HEADING = 200
_TIME_LIMIT_SECONDS = 120
_BACKEND_FOLDER = Path(__file__).resolve().parents[2]
_MEMORY_LIMIT_BYTES = 1536 * 1024 * 1024


class UnreadableFileError(Exception):
    """The message is written for the person who uploaded the file."""


@dataclass(frozen=True, slots=True)
class Block:
    """A page of a PDF, or the text under one heading."""

    text: str
    page: int | None = None
    heading: str | None = None


# The level of a heading, 0 for the title of the document, None for ordinary text.
Line = tuple[int | None, str]


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    blocks: list[Block]
    page_count: int | None
    # What people should know about a file that could be read, but not completely.
    warning: str | None = None


def clean_filename(name: str) -> str:
    base = PurePosixPath(name.replace("\\", "/")).name
    # Category C: control characters, and the invisible ones that can fake an extension.
    visible = "".join(character for character in base if unicodedata.category(character)[0] != "C").strip()
    stem, dot, extension = visible.rpartition(".")
    return f"{stem[:200]}{dot}{extension[:20]}" if dot else visible[:220]


def detect_kind(filename: str, data: bytes) -> str:
    """The extension says what the file claims to be; the first bytes must agree."""
    kind = Path(filename).suffix.lower()
    if kind == ".markdown":
        kind = ".md"
    if kind not in CONTENT_TYPES:
        raise UnreadableFileError(say("This file type is not supported. Use PDF, Word (.docx), text, Markdown or CSV."))
    if not data.strip():
        raise UnreadableFileError(say("This file is empty."))
    looks_right = {
        # The PDF standard allows some bytes before the marker.
        ".pdf": b"%PDF-" in data[:1024],
        ".docx": data.startswith(b"PK\x03\x04"),
    }.get(kind, b"\x00" not in data[:4096] or data.startswith((b"\xff\xfe", b"\xfe\xff")))
    if not looks_right:
        raise UnreadableFileError(say("The content of this file does not match its {kind} extension.", kind=kind))
    return kind


async def parse(kind: str, data: bytes) -> ParsedDocument:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.services.parsing",
        kind,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=_BACKEND_FOLDER,
        env={"PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"},
    )
    try:
        output, errors = await asyncio.wait_for(process.communicate(data), timeout=_TIME_LIMIT_SECONDS)
    except TimeoutError as exc:
        raise UnreadableFileError(say("Reading this file took too long.")) from exc
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode != 0:
        detail = errors.decode(errors="replace").strip().splitlines()[-1:] or [f"exit code {process.returncode}"]
        raise UnreadableFileError(say("This file is damaged or too complex to read.")) from RuntimeError(detail[0])

    result = json.loads(output)
    if error := result.get("error"):
        raise UnreadableFileError(unpack(error))
    blocks = [Block(**block) for block in result["blocks"]]
    return ParsedDocument(blocks, result["page_count"], unpack(result["warning"]))


# --- Inside the child process ------------------------------------------------


def _parse(kind: str, data: bytes) -> ParsedDocument:
    page_count = None
    match kind:
        case ".pdf":
            blocks = _parse_pdf(data)
            page_count = len(blocks)
        case ".docx":
            blocks = _parse_docx(data)
        case ".md":
            blocks = _parse_markdown(decode_text(data))
        case ".csv":
            blocks = _parse_csv(decode_text(data))
        case _:
            blocks = [Block(decode_text(data))]

    cleaned = [Block(_tidy(block.text), block.page, block.heading) for block in blocks]
    readable = [block for block in cleaned if block.text]
    total = sum(len(block.text) for block in readable)
    if total < 3:
        if kind == ".pdf":
            raise UnreadableFileError(
                say("No text was found in this file. It is probably a scan; text in images cannot be read.")
            )
        raise UnreadableFileError(say("No text was found in this file."))
    if total + sum(len(block.heading or "") for block in readable) > MAX_CHARACTERS:
        raise UnreadableFileError(say("This file contains too much text. Split it into smaller files."))
    return ParsedDocument(
        readable, page_count, _about_empty_pages(len(cleaned) - len(readable)) if page_count else None
    )


def _about_empty_pages(count: int) -> Sentence | None:
    if not count:
        return None
    pages = say(
        "{count} page has no text that can be read. | {count} pages have no text that can be read.", count=count
    )
    return say(
        "{pages} If there is something on them, it is probably a scan; text in images cannot be read.", pages=pages
    )


# Line and page breaks under other names, and control characters that nobody can see.
_BREAKS = re.compile(r"\r\n?|[\x0b\x0c\x85\u2028\u2029]")
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f]")


def _tidy(text: str) -> str:
    text = _CONTROL.sub("", _BREAKS.sub("\n", text)).replace("\xa0", " ")
    # Lone surrogates come out of broken PDFs and cannot be stored as UTF-8.
    text = text.encode("utf-8", "ignore").decode("utf-8")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def decode_text(data: bytes) -> str:
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        return data.decode(encoding)
    except UnicodeDecodeError as exc:
        raise UnreadableFileError(
            say("This text file is not saved as UTF-8. Save it as UTF-8 and upload it again.")
        ) from exc


def _parse_pdf(data: bytes) -> list[Block]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        # Many PDFs are "encrypted" with an empty password and open normally.
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnreadableFileError(say("This PDF is protected with a password. Remove the password and try again."))
        if len(reader.pages) > MAX_PAGES:
            raise UnreadableFileError(
                say("This PDF has more than {most:,} pages. Split it into smaller files.", most=MAX_PAGES)
            )
        return [Block(_join_lines(page.extract_text() or ""), number) for number, page in enumerate(reader.pages, 1)]
    except PyPdfError as exc:
        raise UnreadableFileError(say("This PDF is damaged and could not be read.")) from exc


def _join_lines(text: str) -> str:
    """PDFs break lines where the page ends, not where the sentence does."""
    text = re.sub(r"(\w)-\n(?=[a-z])", r"\1", text)
    return re.sub(r"(?<=[a-z,;]) ?\n(?=[a-z(])", " ", text)


def _unpacked(data: bytes) -> io.BytesIO:
    """The same document without compression. What a file says about its own size can be wrong, so we measure it."""
    result = io.BytesIO()
    room = _MAX_UNPACKED_BYTES
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(result, "w") as target:
            if "word/document.xml" not in source.namelist():
                raise UnreadableFileError(say("This is not a Word document."))
            for entry in source.infolist():
                with source.open(entry) as part:
                    content = part.read(room + 1)
                room -= len(content)
                if room < 0:
                    raise UnreadableFileError(say("This file unpacks to an unreasonable size."))
                target.writestr(entry.filename, content)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError) as exc:
        raise UnreadableFileError(say("This Word document is damaged and could not be read.")) from exc
    result.seek(0)
    return result


def _parse_docx(data: bytes) -> list[Block]:
    import docx
    from docx.oxml import parse_xml

    document = docx.Document(_unpacked(data))
    notes = {
        (kind, note.get(f"{_W}id")): " ".join(text for _, text in _Word().lines(note)).strip()
        for part in document.part.rels.values()
        if (kind := part.reltype.rpartition("/")[2]) in ("footnotes", "endnotes")
        for _, note in _inside(parse_xml(part.target_part.blob), "footnote", "endnote")
    }
    styles = {style.style_id: style.name or "" for style in document.styles}
    return _by_heading(_Word(styles, notes).lines(document.element.body))


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Deleted while "track changes" was on; only instructions; or the same thing again for old versions of Word.
_NOT_TEXT = {"del", "moveFrom", "pPr", "rPr", "instrText", "delText", "Fallback"}


def _inside(element: Any, *names: str) -> Iterator[tuple[str, Any]]:
    """The nearest elements with these names. Between a document and its paragraphs there can be other
    layers, for fields to fill in, insertions that nobody has accepted yet, or text boxes."""
    for child in element:
        if not isinstance(child.tag, str):  # a comment in the XML
            continue
        name = child.tag.rpartition("}")[2]
        if name in names:
            yield name, child
        elif name not in _NOT_TEXT:
            yield from _inside(child, *names)


class _Word:
    """Reads everything a person would see in Word, in the order of the document."""

    def __init__(self, styles: Mapping[str, str] | None = None, notes: Mapping[tuple[str, str], str] | None = None):
        self.styles = styles or {}
        self.notes = notes or {}

    def lines(self, container: Any) -> Iterator[Line]:
        for name, element in _inside(container, "p", "tbl"):
            if name == "p":
                yield from self._paragraph(element)
            else:
                yield from ((None, " | ".join(row)) for row in self._rows(element))
                yield None, ""

    def _paragraph(self, paragraph: Any) -> Iterator[Line]:
        style_id = paragraph.find(f"{_W}pPr/{_W}pStyle")
        style = self.styles.get(style_id.get(f"{_W}val"), "") if style_id is not None else ""
        match = re.fullmatch(r"Heading (\d)", style)
        level = int(match[1]) if match else 0 if style == "Title" else None
        bullet = "- " if style.startswith("List") else ""
        parts: list[str] = []
        boxes = []
        names = ("t", "tab", "br", "cr", "noBreakHyphen", "footnoteReference", "endnoteReference", "txbxContent")
        for name, element in _inside(paragraph, *names):
            match name:
                case "t":
                    parts.append(element.text or "")
                case "tab":
                    parts.append(" ")
                case "br" | "cr":
                    parts.append("\n")
                case "noBreakHyphen":
                    parts.append("-")
                case "txbxContent":
                    boxes.append(element)
                case _:
                    if note := self.notes.get((name.replace("Reference", "s"), element.get(f"{_W}id"))):
                        parts.append(f" ({note})")
        yield level, f"{bullet}{''.join(parts).strip()}"
        for box in boxes:
            yield from self.lines(box)

    def _rows(self, table: Any) -> Iterator[list[str]]:
        # What a cell that covers several rows says also holds for the rows below.
        above: dict[int, str] = {}
        for _, row in _inside(table, "tr"):
            texts: list[tuple[str, int]] = []
            column = 0
            for _, cell in _inside(row, "tc"):
                width = cell.find(f"{_W}tcPr/{_W}gridSpan")
                columns = int(width.get(f"{_W}val")) if width is not None else 1
                merged = cell.find(f"{_W}tcPr/{_W}vMerge")
                if merged is not None and merged.get(f"{_W}val") != "restart":
                    text = above.get(column, "")
                else:
                    text = " ".join(line for _, line in self.lines(cell) if line).replace("\n", " ").strip()
                above[column] = text
                texts.append((text, columns))
                column += columns
            if len(texts) == 1:  # a line across the whole table
                yield [texts[0][0]]
            elif any(text for text, _ in texts):
                # Empty cells stay, or the values after them would move into the wrong column.
                yield [text for text, columns in texts for _ in range(columns)]


def _parse_markdown(text: str) -> list[Block]:
    def lines() -> Iterator[Line]:
        in_code = False
        for line in text.splitlines():
            if line.lstrip().startswith(("```", "~~~")):
                in_code = not in_code
            match = None if in_code else re.match(r"^(#{1,6})\s+(.*?)\s*#*$", line)
            yield (len(match[1]), match[2]) if match else (None, line)

    return _by_heading(lines())


def _by_heading(lines: Iterator[Line]) -> list[Block]:
    """Collect the text under each heading, remembering the headings above it."""
    path: dict[int, str] = {}
    blocks: list[Block] = []
    buffer: list[str] = []

    def flush() -> None:
        heading = " › ".join(path[level] for level in sorted(path))
        if any(line.strip() for line in buffer):
            blocks.append(Block("\n".join(buffer), None, heading or None))
        buffer.clear()

    for level, line in lines:
        if level is not None and 0 < len(line) <= _MAX_HEADING:
            flush()
            path = {above: title for above, title in path.items() if above < level} | {level: line}
        else:
            buffer.append(line)
    flush()
    # A document of headings only still has text worth finding.
    return blocks or [Block("\n".join(path.values()))]


def _parse_csv(text: str) -> list[Block]:
    """Repeat the column names in every row, so a row still makes sense on its own."""
    try:
        dialect: type[csv.Dialect] = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        rows = [row for row in csv.reader(io.StringIO(text), dialect) if any(cell.strip() for cell in row)]
    except csv.Error as exc:
        raise UnreadableFileError(say("This CSV file could not be read.")) from exc
    if len(rows) > MAX_CSV_ROWS:
        raise UnreadableFileError(say("This CSV file has more than {most:,} rows.", most=MAX_CSV_ROWS))
    if len(rows) < 2:
        return [Block(text)]

    def width(row: list[str]) -> int:
        return max(number for number, cell in enumerate(row, 1) if cell.strip())

    # Many exports begin with a title or a date before the table itself.
    usual = Counter(map(width, rows)).most_common(1)[0][0]
    start = next(number for number, row in enumerate(rows) if width(row) > usual / 2)
    titles, header, body = rows[:start], rows[start], rows[start + 1 :]
    lines = [" ".join(cell.strip() for cell in row if cell.strip()) for row in titles]
    for row in body:
        pairs = ((name.strip(), value.strip()) for name, value in zip_longest(header, row, fillvalue=""))
        lines.append("; ".join(f"{name}: {value}" if name else value for name, value in pairs if value))
    return [Block("\n\n".join(lines))]


def _limit_resources() -> None:
    if sys.platform != "linux":  # macOS does not enforce these reliably
        return
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (_MEMORY_LIMIT_BYTES, _MEMORY_LIMIT_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (_TIME_LIMIT_SECONDS, _TIME_LIMIT_SECONDS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))


def _main() -> None:
    _limit_resources()
    result: dict[str, Any]
    try:
        parsed = _parse(sys.argv[1], sys.stdin.buffer.read())
        result = asdict(parsed) | {"warning": pack(parsed.warning)}
    except UnreadableFileError as exc:
        result = {"error": pack(exc.args[0])}
    sys.stdout.buffer.write(json.dumps(result).encode())


if __name__ == "__main__":
    _main()
