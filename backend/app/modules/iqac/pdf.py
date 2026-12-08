"""Plain text-only PDFs (meeting minutes, demo documents), written without a PDF library.

Helvetica, A4, wrapped lines, as many pages as needed. Characters outside Latin-1 are
replaced, which is enough for minutes and synthetic documents.
"""
import textwrap

_PAGE_LINES = 52
_WIDTH = 95  # characters per line at 11 pt on A4 with 56 pt margins


def _escape(text: str) -> str:
    text = text.replace("–", "-").replace("—", "-").replace("’", "'").replace("“", '"')
    text = text.replace("”", '"').replace("•", "-")
    text = text.encode("latin-1", "replace").decode("latin-1")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def wrap(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        if not line.strip():
            out.append("")
            continue
        indent = len(line) - len(line.lstrip())
        out.extend(textwrap.wrap(line, _WIDTH, subsequent_indent=" " * indent) or [""])
    return out


def text_pdf(title: str, lines: list[str]) -> bytes:
    """A PDF with a 16 pt title on the first page and the lines below it, wrapped."""
    body = wrap(lines)
    pages: list[list[str]] = []
    first = _PAGE_LINES - 3
    pages.append(body[:first])
    rest = body[first:]
    while rest:
        pages.append(rest[:_PAGE_LINES])
        rest = rest[_PAGE_LINES:]

    streams = []
    for number, page in enumerate(pages):
        ops = ["BT", "/F1 11 Tf", "14 TL", "56 780 Td"]
        if number == 0:
            ops += ["/F1 16 Tf", f"({_escape(title)}) Tj", "/F1 11 Tf", "T*", "T*"]
        for line in page:
            ops += [f"({_escape(line)}) Tj", "T*"]
        ops.append("ET")
        streams.append("\n".join(ops).encode("latin-1"))

    # Objects: 1 catalog, 2 pages, 3 font, then a page and its content per page.
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [" + b" ".join(f"{p} 0 R".encode() for p in page_ids)
        + f"] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for page_id, stream in zip(page_ids, streams):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>".encode()
        )
        objects.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
            .encode())
    return bytes(out)
