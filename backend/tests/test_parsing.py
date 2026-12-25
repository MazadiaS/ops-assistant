import io
import re
import zipfile
from itertools import pairwise

import pytest

from app.services.chunking import TARGET_CHARACTERS, chunk_document, split_text
from app.services.parsing import Block, UnreadableFileError, clean_filename, detect_kind, parse
from tests import samples


async def test_pdf_keeps_page_numbers() -> None:
    parsed = await parse(".pdf", samples.pdf())
    assert parsed.page_count == 3
    assert [block.page for block in parsed.blocks] == [1, 2, 3]
    assert "ninety days written notice" in parsed.blocks[1].text


async def test_word_keeps_headings_and_tables() -> None:
    parsed = await parse(".docx", samples.word())
    by_heading = {block.heading: block.text for block in parsed.blocks}
    assert by_heading["Onboarding handbook"] == "Welcome to the team."
    returning = by_heading["Onboarding handbook › Equipment › Returning equipment"]
    assert "Return the laptop" in returning
    assert "Badge | Security" in returning


def _p(content: str) -> str:
    return f"<w:p>{content}</w:p>"


def _r(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def _table(*rows: list[str]) -> str:
    return "<w:tbl>" + "".join(f"<w:tr>{''.join(cells)}</w:tr>" for cells in rows) + "</w:tbl>"


def _cell(text: str = "", properties: str = "") -> str:
    return f"<w:tc><w:tcPr>{properties}</w:tcPr>{_p(_r(text))}</w:tc>"


async def _text_of(body: str, footnotes: str = "") -> str:
    parsed = await parse(".docx", samples.word_from_xml(body, footnotes))
    return "\n\n".join(block.text for block in parsed.blocks)


async def test_word_tables_keep_every_value_in_its_column() -> None:
    header = [_cell("Priority"), _cell("Response"), _cell("Solution")]
    same = [_cell("P1"), _cell("4 hours"), _cell("4 hours")]
    gap = [_cell("P2"), _cell(), _cell("2 days")]
    assert await _text_of(_table(header, same, gap)) == (
        "Priority | Response | Solution\nP1 | 4 hours | 4 hours\nP2 | | 2 days"
    )
    title = [_cell("Prices for 2026", '<w:gridSpan w:val="3"/>')]
    first = [_cell("Support", '<w:vMerge w:val="restart"/>'), _cell("Basic"), _cell("100")]
    second = [_cell("", "<w:vMerge/>"), _cell("Premium"), _cell("250")]
    wide = [_cell("Total"), _cell("350", '<w:gridSpan w:val="2"/>')]
    assert await _text_of(_table(title, first, second, wide)) == (
        "Prices for 2026\nSupport | Basic | 100\nSupport | Premium | 250\nTotal | 350 | 350"
    )


async def test_word_reads_what_a_person_would_see() -> None:
    inserted = f'<w:ins w:id="1" w:author="Lawyer">{_r("ninety")}</w:ins>'
    deleted = '<w:del w:id="2" w:author="Lawyer"><w:r><w:delText>thirty</w:delText></w:r></w:del>'
    moved = f'<w:moveFrom w:id="3" w:author="Lawyer">{_r("Old place.")}</w:moveFrom>'
    assert await _text_of(_p(_r("Notice: ") + inserted + deleted + _r(" days.") + moved)) == "Notice: ninety days."

    field = f"<w:sdt><w:sdtPr/><w:sdtContent>{_r('Northgate')}</w:sdtContent></w:sdt>"
    whole = f"<w:sdt><w:sdtPr/><w:sdtContent>{_p(_r('The fee is 1,250 EUR.'))}</w:sdtContent></w:sdt>"
    link = f"<w:hyperlink>{_r('the terms')}</w:hyperlink>"
    page = "<w:r><w:instrText>PAGE</w:instrText></w:r><w:r><w:t>a</w:t><w:tab/><w:t>b</w:t><w:br/><w:t>c</w:t></w:r>"
    assert await _text_of(_p(_r("Customer: ") + field) + whole + _p(_r("See ") + link) + _p(page)) == (
        "Customer: Northgate\nThe fee is 1,250 EUR.\nSee the terms\na b\nc"
    )

    box = f"<w:txbxContent>{_p(_r('Call 555 0100 first.'))}</w:txbxContent>"
    shape = (
        f"<w:r><mc:AlternateContent><mc:Choice Requires='wps'>{box}</mc:Choice>"
        f"<mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r>"
    )
    note = '<w:r><w:footnoteReference w:id="2"/></w:r>'
    footnotes = f'<w:footnote w:id="2">{_p(_r(" Except on public holidays."))}</w:footnote>'
    assert await _text_of(_p(_r("We answer within an hour.") + note + shape), footnotes) == (
        "We answer within an hour. (Except on public holidays.)\nCall 555 0100 first."
    )


async def test_markdown_ignores_hashes_inside_code() -> None:
    text = "# Setup\nIntro\n```sh\n# not a heading\nrun\n```\n## Next\nMore"
    parsed = await parse(".md", text.encode())
    assert [block.heading for block in parsed.blocks] == ["Setup", "Setup › Next"]
    assert "# not a heading" in parsed.blocks[0].text


async def test_headings_do_not_multiply_the_text() -> None:
    """Every section carries the headings above it, and there can be thousands of sections."""
    paragraph = "This is no heading, but somebody has made it large. " * 5
    parsed = await parse(".md", f"# Rules\n# {paragraph}\nOne\n## Next\nTwo".encode())
    assert [block.heading for block in parsed.blocks] == ["Rules", "Rules › Next"]
    assert paragraph.strip() in parsed.blocks[0].text, "and nothing is lost"
    above = "".join(f"{'#' * level} {'x' * 190}\n" for level in range(1, 6))
    with pytest.raises(UnreadableFileError, match="too much text"):
        await parse(".md", (above + f"###### {'y' * 190}\nz\n" * 4_000).encode())


async def test_csv_rows_carry_their_column_names() -> None:
    parsed = await parse(".csv", "Asset;Owner;City\nLaptop 14;Dana;Oslo\nPhone;;Rome\n".encode("utf-8-sig"))
    assert parsed.blocks[0].text == "Asset: Laptop 14; Owner: Dana; City: Oslo\n\nAsset: Phone; City: Rome"


@pytest.mark.parametrize(
    ("table", "text"),
    [
        # Exports often begin with a title, a date and an empty line.
        (
            "Inventory 2026\n\nName,IP,Warranty\nSRV-01,10.0.0.5,2027-03-01\nSRV-02,10.0.0.6,\n",
            "Inventory 2026\n\nName: SRV-01; IP: 10.0.0.5; Warranty: 2027-03-01\n\nName: SRV-02; IP: 10.0.0.6",
        ),
        # More values than names: nothing is dropped.
        ("Name,IP\nSRV-01,10.0.0.5,out of warranty\n", "Name: SRV-01; IP: 10.0.0.5; out of warranty"),
        # A first column without a name, as pandas writes it.
        (",Name,City\n0,Dana,Oslo\n1,Omar,Rome\n", "0; Name: Dana; City: Oslo\n\n1; Name: Omar; City: Rome"),
        ("Only one column\nfirst\nsecond\n", "Only one column: first\n\nOnly one column: second"),
    ],
)
async def test_csv_files_of_all_kinds(table: str, text: str) -> None:
    assert (await parse(".csv", table.encode())).blocks[0].text == text


async def test_invisible_characters_do_not_get_through() -> None:
    parsed = await parse(".txt", "Kept\u2028for 30\u00a0days.\x02\x03\x1b[0m\r\n\x0cNext page\x85End".encode())
    assert parsed.blocks[0].text == "Kept\nfor 30 days.[0m\n\nNext page\nEnd"


async def test_pages_without_text_are_counted() -> None:
    parsed = await parse(".pdf", samples.pdf([["Some text."], [""], ["More."]]))
    assert parsed.page_count == 3
    assert parsed.warning is not None
    assert str(parsed.warning).startswith("1 page has no text that can be read.")
    assert (await parse(".pdf", samples.pdf())).warning is None


async def test_text_encodings() -> None:
    for encoding in ("utf-8", "utf-8-sig", "utf-16"):
        parsed = await parse(".txt", "Договор № 5 — oʻzbekcha".encode(encoding))
        assert parsed.blocks[0].text == "Договор № 5 — oʻzbekcha"
    with pytest.raises(UnreadableFileError, match="UTF-8"):
        await parse(".txt", "Договор".encode("cp1251"))


async def test_unreadable_files_say_why() -> None:
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"0" * (201 * 1024 * 1024))
    # Says that it has 100 bytes.
    liar = bomb.getvalue().replace((201 * 1024 * 1024).to_bytes(4, "little"), (100).to_bytes(4, "little"))
    assert liar != bomb.getvalue()
    other_zip = io.BytesIO()
    with zipfile.ZipFile(other_zip, "w") as archive:
        archive.writestr("a.txt", "x")
    cases = [
        (".pdf", samples.pdf(password="secret"), "password"),
        (".pdf", samples.pdf([[""]]), "scan"),
        (".pdf", b"%PDF-1.7 broken", "damaged"),
        (".docx", b"PK\x03\x04 broken", "damaged"),
        (".docx", bomb.getvalue(), "unreasonable size"),
        (".docx", liar, "damaged"),
        (".docx", other_zip.getvalue(), "not a Word document"),
        (".txt", b"  \n ", "No text"),
    ]
    for kind, data, message in cases:
        with pytest.raises(UnreadableFileError, match=message):
            await parse(kind, data)


async def test_the_parser_process_does_not_see_our_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    from typing import Any

    seen: dict[str, Any] = {}
    original = asyncio.create_subprocess_exec

    async def spy(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs["env"])
        return await original(*args, **kwargs)

    monkeypatch.setenv("SECRET_KEY", "x" * 40)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    await parse(".txt", b"hello")
    assert set(seen) == {"PATH", "PYTHONIOENCODING"}


@pytest.mark.parametrize(
    ("name", "data", "kind"),
    [
        ("Report.PDF", b"%PDF-1.4", ".pdf"),
        ("notes.markdown", b"# Hi", ".md"),
        ("a.exe", b"MZ", None),
        ("noextension", b"text", None),
        ("fake.pdf", b"<html>", None),
        ("fake.docx", b"%PDF-", None),
        ("binary.txt", b"\x00\x01\x02", None),
        ("empty.txt", b"", None),
    ],
)
def test_the_content_must_match_the_extension(name: str, data: bytes, kind: str | None) -> None:
    if kind:
        assert detect_kind(name, data) == kind
    else:
        with pytest.raises(UnreadableFileError):
            detect_kind(name, data)


def test_file_names_are_cleaned() -> None:
    assert clean_filename("../../etc/passwd.txt") == "passwd.txt"
    assert clean_filename("C:\\Users\\x\\Q3 report.pdf") == "Q3 report.pdf"
    # A right-to-left mark can make "exe.pdf" look like "fdp.exe".
    assert clean_filename("bill\u202efdp.exe\r\n") == "billfdp.exe"
    assert len(clean_filename("a" * 500 + ".pdf")) <= 255


def test_chunks_lose_nothing_and_stay_small() -> None:
    sentences = [f"Sentence number {n} says something about topic {n % 7}." for n in range(400)]
    text = "\n\n".join(" ".join(sentences[i : i + 9]) for i in range(0, 400, 9))
    chunks = list(split_text(text))
    assert all(len(chunk) <= TARGET_CHARACTERS for chunk in chunks)
    assert len(chunks) > 10
    joined = "\n".join(chunks)
    assert all(sentence in joined for sentence in sentences)
    # Neighbours share their border.
    for before, after in pairwise(chunks):
        first = re.split(r"(?<=\.)\s", after)[0]
        assert first in before[-TARGET_CHARACTERS // 7 - 60 :]


def test_text_without_sentences_is_still_cut() -> None:
    chunks = list(split_text("x" * 5_000))
    assert "".join(chunks) == "x" * 5_000
    assert max(map(len, chunks)) <= TARGET_CHARACTERS


class LettersEmbedder:
    """One token for every letter, so that it is easy to see what fits."""

    name = "test-letters"

    def __init__(self, max_tokens: int) -> None:
        self.max_tokens = max_tokens

    def count_tokens(self, text: str) -> int:
        return len(text)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError

    async def embed_query(self, text: str) -> list[float]:
        raise NotImplementedError


def test_chunks_remember_where_they_came_from() -> None:
    blocks = [Block("One.", page=1), Block("Two.", heading="B")]
    chunks = chunk_document("a.pdf", blocks, LettersEmbedder(8_000))
    assert [(chunk.ordinal, chunk.page, chunk.heading) for chunk in chunks] == [(0, 1, None), (1, None, "B")]
    assert [chunk.to_embed for chunk in chunks] == ["a.pdf\nOne.", "a.pdf\nB\nTwo."]


@pytest.mark.parametrize("limit", [60, 128, 512])
def test_the_embedding_model_reads_all_of_every_passage(limit: int) -> None:
    sentences = [f"Sentence number {n} says something." for n in range(200)]
    blocks = [Block(" ".join(sentences), heading="A rather long heading, as contracts have them")]
    embedder = LettersEmbedder(limit)
    chunks = chunk_document("agreement.pdf", blocks, embedder)
    assert max(embedder.count_tokens(chunk.to_embed) for chunk in chunks) <= limit
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))
    joined = " ".join(chunk.text for chunk in chunks)
    assert all(sentence in joined for sentence in sentences)
    # Where it stands is said if there is room for it, and never at the cost of the text.
    name, heading = "agreement.pdf\n", "A rather long heading, as contracts have them\n"
    assert chunks[0].to_embed == {60: name, 128: name, 512: name + heading}[limit] + chunks[0].text
