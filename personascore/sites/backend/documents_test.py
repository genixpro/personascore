"""Native file validation and the exact visual evidence contract."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from personascore.sites.backend.documents import ContainerOfficeRenderer, prepare_document


def _pdf(count: int = 1, *, password: str | None = None) -> bytes:
    writer = PdfWriter()
    for _ in range(count):
        writer.add_blank_page(400, 200)
    if password:
        writer.encrypt(password)
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def _package(*entries: str) -> bytes:
    stream = BytesIO()
    with ZipFile(stream, "w") as package:
        for entry in entries:
            package.writestr(entry, "<test/>")
    return stream.getvalue()


class Renderer:
    def __init__(self, pages=2):
        self.pages = pages
        self.calls = []

    def convert(self, source: Path) -> bytes:
        self.calls.append((source.suffix, source.read_bytes()))
        return _pdf(self.pages)


@pytest.mark.component
@pytest.mark.subprocess
@pytest.mark.parametrize(
    ("ext", "content", "printed"),
    [
        ("docx", _package("word/document.xml"), "docx"),
        ("pptx", _package("ppt/presentation.xml"), "pptx"),
        ("xlsx", _package("xl/workbook.xml"), "xlsx"),
        ("odt", _package("content.xml"), "odt"),
        ("odp", _package("content.xml"), "odp"),
        ("ods", _package("content.xml"), "ods"),
        ("txt", b"Quarterly pricing", "txt"),
        ("md", b"# Quarterly pricing", "txt"),
    ],
)
def test_pages_returned_by_the_adapter_become_inert_pdf_and_cover(tmp_path, ext, content, printed):
    path = tmp_path / ("draft." + ext)
    path.write_bytes(content)
    renderer = Renderer()
    result = prepare_document(path, renderer)
    assert renderer.calls == [("." + printed, content)]
    assert result.original == content and result.pages == len(PdfReader(BytesIO(result.pdf)).pages) == 2
    with Image.open(BytesIO(result.cover)) as image:
        assert image.width == 320 and abs(image.height - 160) <= 1 and image.format == "WEBP"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("ext", "content"),
    [
        ("zip", b"bad"),
        ("txt", b"binary\x00data"),
        ("docx", _package("word/document.xml", "../foreign")),
        ("docx", b""),
        ("docx", b"not a zip"),
        ("docx", _package("content.xml")),
        ("docx", _package("word/document.xml", "word/vbaProject.bin")),
        ("odt", _package("content.xml", "Basic/Standard")),
        ("pdf", _pdf(password="secret")),
        ("pdf", _pdf(13)),
        ("pdf", b"bad"),
        ("png", b"bad"),
        ("txt", b"\xff\xfe"),
    ],
)
def test_invalid_native_files_fail_before_conversion(tmp_path, ext, content):
    path = tmp_path / ("draft." + ext)
    path.write_bytes(content)
    renderer = Renderer()
    with pytest.raises(ValueError, match=r".+"):
        prepare_document(path, renderer)
    assert not renderer.calls


@pytest.mark.component
@pytest.mark.subprocess
def test_direct_pdf_keeps_all_printed_pages_and_drops_document_actions(tmp_path):
    path = tmp_path / "draft.pdf"
    path.write_bytes(_pdf(3))
    result = prepare_document(path, ContainerOfficeRenderer())
    assert result.pages == 3
    reader = PdfReader(BytesIO(result.pdf))
    assert "/OpenAction" not in reader.root_object and len(reader.pages) == 3


@pytest.mark.unit
@pytest.mark.parametrize(("output", "error"), [(b"%PDF-1.7", None), (b"not pdf", None), (b"", OSError("missing"))])
def test_foreground_converter_uses_isolated_container(tmp_path, monkeypatch, output, error):
    from types import SimpleNamespace

    from personascore.sites.backend import documents

    source = tmp_path / "draft.docx"
    source.write_bytes(b"bounded input")

    def run(args, *, stdin, **kwargs):
        assert "--network=none" in args and "--read-only" in args and stdin.read() == b"bounded input"
        assert documents.OFFICE_IMAGE in args and args[-1] == "docx"
        if error:
            raise error
        return SimpleNamespace(stdout=output)

    monkeypatch.setattr(documents.subprocess, "run", run)
    if error or not output.startswith(b"%PDF-"):
        with pytest.raises(ValueError, match=r"Office conversion failed|prepared document"):
            ContainerOfficeRenderer().convert(source)
    else:
        assert ContainerOfficeRenderer().convert(source) == output
