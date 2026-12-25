"""Small files made for the tests. Every name and number in them is invented."""

import io
import zipfile

import docx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

AGREEMENT = [
    [
        "Master Services Agreement",
        "This agreement is between Northgate Logistics and the provider.",
        "It starts on 1 March 2026 and runs for twenty-four months.",
    ],
    [
        "Leaving the contract",
        "Either party may end this agreement by giving ninety days written notice.",
        "Unused prepaid hours are not refunded.",
    ],
    [
        "Service levels",
        "Critical incidents receive a first response within fifteen minutes.",
        "The replacement part for the core switch is NX-7731-B.",
    ],
]


def pdf(pages: list[list[str]] = AGREEMENT, password: str | None = None) -> bytes:
    buffer = io.BytesIO()
    sheet = canvas.Canvas(buffer, pagesize=A4, encrypt=password)
    for lines in pages:
        for row, line in enumerate(lines):
            sheet.drawString(72, 760 - row * 20, line)
        sheet.showPage()
    sheet.save()
    return buffer.getvalue()


def word() -> bytes:
    document = docx.Document()
    document.add_heading("Onboarding handbook", 0)
    document.add_paragraph("Welcome to the team.")
    document.add_heading("Equipment", 1)
    document.add_paragraph("Every employee receives a laptop and a badge.")
    document.add_heading("Returning equipment", 2)
    document.add_paragraph("Return the laptop on your last day.")
    table = document.add_table(rows=2, cols=2)
    for cell, text in zip(
        [*table.rows[0].cells, *table.rows[1].cells], ["Item", "Owner", "Badge", "Security"], strict=True
    ):
        cell.text = text
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


_NAMESPACES = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
)


def word_from_xml(body: str, footnotes: str = "") -> bytes:
    """A Word file whose body is exactly this XML, for what python-docx cannot write."""
    plain = io.BytesIO()
    docx.Document().save(plain)
    result = io.BytesIO()
    with zipfile.ZipFile(plain) as source, zipfile.ZipFile(result, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "word/document.xml":
                data = f"<w:document {_NAMESPACES}><w:body>{body}</w:body></w:document>".encode()
            if footnotes and name == "word/_rels/document.xml.rels":
                kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes"
                link = f'<Relationship Id="rIdNotes" Type="{kind}" Target="footnotes.xml"/></Relationships>'
                data = data.replace(b"</Relationships>", link.encode())
            if footnotes and name == "[Content_Types].xml":
                kind = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
                part = f'<Override PartName="/word/footnotes.xml" ContentType="{kind}"/></Types>'
                data = data.replace(b"</Types>", part.encode())
            target.writestr(name, data)
        if footnotes:
            target.writestr("word/footnotes.xml", f"<w:footnotes {_NAMESPACES}>{footnotes}</w:footnotes>")
    return result.getvalue()
