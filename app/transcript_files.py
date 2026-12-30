"""Reading the words out of an uploaded transcript. Files come from anyone, so sizes are capped before and after opening."""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree

MAX_FILE_BYTES = 4_000_000  # the website can't pass on more than about 4.5 MB
MAX_UNPACKED_BYTES = 30_000_000
MAX_PDF_PAGES = 300
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CANT_OPEN = "That file couldn't be opened. Check it isn't damaged or password-protected, or paste the text instead."


class TranscriptFileError(ValueError):
    pass


def read_transcript_file(kind: str, data: bytes) -> str:
    """The plain text of a .txt, .md, .vtt, .srt, .docx or .pdf file."""
    if len(data) > MAX_FILE_BYTES:
        raise TranscriptFileError("Files can be up to 4 MB. Save it as a text or Word file, or paste the text instead.")
    reader = {"docx": _word, "pdf": _pdf, "vtt": _captions, "srt": _captions, "txt": _plain, "md": _plain}.get(kind)
    if not reader:
        raise TranscriptFileError("Choose a Word (.docx), PDF, text or captions file (.txt, .vtt, .srt).")
    text = re.sub(r"\n{3,}", "\n\n", reader(data).replace("\x00", "").replace("\r\n", "\n")).strip()
    if len(text) < 10:
        raise TranscriptFileError("There's no text in that file. If it's a scan or a photo, type or paste the words instead.")
    return text


def _plain(data: bytes) -> str:
    encodings = ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252")
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise TranscriptFileError(CANT_OPEN)


def _captions(data: bytes) -> str:
    """Zoom, Teams and Meet captions: drop the numbers and times, keep who said what."""
    lines: list[str] = []
    skipping = False
    for raw in _plain(data).splitlines():
        line = raw.strip()
        if not line:
            skipping = False
            continue
        if skipping or line.startswith("WEBVTT") or line.isdigit() or "-->" in line:
            continue
        if re.match(r"(NOTE|STYLE|REGION)\b", line):
            skipping = True
            continue
        line = re.sub(r"<v(?:\.[^\s>]*)?\s+([^>]+)>", r"\1: ", line)
        line = re.sub(r"</?[a-z0-9.:]+>", "", line).strip()
        speaker, colon, words = line.partition(": ")
        previous = lines[-1].partition(": ") if lines else ("", "", "")
        if colon and previous[1] and previous[0] == speaker:
            lines[-1] += f" {words.strip()}"  # captions split one sentence into many
        elif line:
            lines.append(line)
    return "\n".join(lines)


def _word(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.getinfo("word/document.xml").file_size > MAX_UNPACKED_BYTES:
                raise TranscriptFileError(CANT_OPEN)
            with archive.open("word/document.xml") as document:
                xml = document.read(MAX_UNPACKED_BYTES)
        if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:  # Word never writes these; they're how a tiny file blows up in memory
            raise TranscriptFileError(CANT_OPEN)
        root = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError, NotImplementedError, OSError, EOFError) as exc:
        raise TranscriptFileError(CANT_OPEN) from exc
    paragraphs = []
    for paragraph in root.iter(f"{WORD}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{WORD}t":
                parts.append(node.text or "")
            elif node.tag == f"{WORD}tab":
                parts.append("\t")
            elif node.tag in (f"{WORD}br", f"{WORD}cr"):
                parts.append("\n")
        paragraphs.append("".join(parts))
    return "\n".join(paragraphs)


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > MAX_PDF_PAGES:
            raise TranscriptFileError(f"PDFs can be up to {MAX_PDF_PAGES} pages. Upload the part you need minuted.")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except TranscriptFileError:
        raise
    except Exception as exc:  # damaged PDFs fail in many different ways
        raise TranscriptFileError(CANT_OPEN) from exc
