# pyright: strict
"""Prepare native drafts as inert visual evidence. File paths belong to the caller's isolated work directory."""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import Protocol
from zipfile import BadZipFile, ZipFile

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 12
OFFICE = {".docx", ".pptx", ".xlsx", ".odt", ".odp", ".ods"}
FORMATS = OFFICE | {".pdf", ".txt", ".md", ".png", ".jpg", ".jpeg"}
OFFICE_IMAGE = "gotenberg/gotenberg@sha256:53073e798c8ef39ea2187e44cb67bab77894ea2509100b94c4fe3b461f7b2996"


class OfficeRenderer(Protocol):
    """Convert one validated Office or text file into a paginated PDF."""

    def convert(self, source: Path) -> bytes:
        """Return printable pages in reading order."""
        ...


def _run(args: list[str], *, cwd: Path) -> None:
    try:
        subprocess.run(args, cwd=cwd, check=True, timeout=90, capture_output=True)  # noqa: S603
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Document conversion failed. Check that {args[0]} is installed and the file is readable.") from exc


class ContainerOfficeRenderer:
    """Run the pinned LibreOffice executable without network or access to the caller's workspace."""

    def convert(self, source: Path) -> bytes:
        """Give the container only document bytes through stdin and receive the printed PDF on stdout."""
        script = (
            'cd /tmp && cat > "draft.$1" && '
            'soffice -env:UserInstallation=file:///tmp/profile --headless --convert-to pdf --outdir /tmp "draft.$1" >&2 '
            "&& cat draft.pdf"
        )
        args = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--network=none",
            "--memory=1g",
            "--cpus=1",
            "--pids-limit=160",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--read-only",
            "--tmpfs",
            "/tmp:size=256m",  # noqa: S108
            "--env",
            "XDG_CACHE_HOME=/tmp/cache",
            "--ulimit",
            f"fsize={MAX_BYTES}:{MAX_BYTES}",
            "--entrypoint",
            "sh",
            OFFICE_IMAGE,
            "-ec",
            script,
            "render",
            source.suffix[1:],
        ]
        try:
            with source.open("rb") as stream:
                result = subprocess.run(args, stdin=stream, capture_output=True, check=True, timeout=90)  # noqa: S603
        except (OSError, subprocess.SubprocessError) as error:
            raise ValueError("Office conversion failed. Check Docker and the document format.") from error
        if not result.stdout.startswith(b"%PDF-") or len(result.stdout) > MAX_BYTES:
            raise ValueError("The prepared document exceeds the PDF limits.")
        return result.stdout


def read_original(path: Path) -> bytes:
    """Read a bounded original, even if the source changes after selection."""
    with path.open("rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Choose a nonempty document of at most 20 MiB.")
    return data


@dataclass(frozen=True)
class PreparedDocument:
    """The original bytes and the immutable visual evidence derived from them."""

    original: bytes
    pdf: bytes
    cover: bytes
    pages: int

    @property
    def original_digest(self) -> str:
        """Identify the native version, including changes invisible in the rendered PDF."""
        return hashlib.sha256(self.original).hexdigest()


def _office_package(data: bytes, suffix: str) -> None:
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 5000 or sum(e.file_size for e in entries) > MAX_BYTES * 5:
                raise ValueError("The expanded document is too large.")
            # Require the native package entry before invoking the converter.
            names = {e.filename.lower() for e in entries}
            if len(names) != len(entries) or any(
                PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts or "\\" in name for name in names
            ):
                raise ValueError("Invalid archive paths in document.")
            required = {".docx": "word/document.xml", ".pptx": "ppt/presentation.xml", ".xlsx": "xl/workbook.xml"}
            if required.get(suffix, "content.xml") not in names:
                raise ValueError("The file contents do not match the selected format.")
            # OpenDocument records encryption in its manifest even when the ZIP itself is readable.
            if "META-INF/manifest.xml" in archive.namelist() and b"encryption-data" in archive.read("META-INF/manifest.xml"):
                raise ValueError("Remove encryption before scoring.")
            if any(e.flag_bits & 1 for e in entries) or any(
                "vbaproject" in name or name.startswith(("scripts/", "basic/")) for name in names
            ):
                raise ValueError("Remove encryption and macros before scoring.")
    except BadZipFile as exc:
        raise ValueError("Choose a readable, unencrypted Office document.") from exc


def _picture(data: bytes, suffix: str) -> Image.Image:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format != ("PNG" if suffix == ".png" else "JPEG") or image.width * image.height > 24_000_000:
                raise ValueError("Choose a PNG or JPEG image of at most 24 megapixels.")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Choose a still image for scoring.")
            # Composite transparency on paper and honor the original orientation.
            layer = ImageOps.exif_transpose(image).convert("RGBA")
            paper = Image.new("RGB", layer.size, "white")
            paper.paste(layer, mask=layer.getchannel("A"))
            return paper
    except (Image.DecompressionBombError, UnidentifiedImageError) as exc:
        raise ValueError("Choose a readable PNG or JPEG image of at most 24 megapixels.") from exc


def _pages(pdf: bytes, folder: Path) -> list[Image.Image]:
    from pypdf import PdfReader  # noqa: PLC0415  # The isolated renderer owns PDF parsing.
    from pypdf.errors import PyPdfError  # noqa: PLC0415

    try:
        reader = PdfReader(BytesIO(pdf), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_PAGES:
            raise ValueError("Choose an unencrypted document with 1 to 12 printed pages.")
    except PyPdfError as exc:
        raise ValueError("Choose a readable PDF.") from exc
    source = folder / "evidence.pdf"
    source.write_bytes(pdf)
    _run(["pdftoppm", "-scale-to", "1800", "-png", str(source), str(folder / "page")], cwd=folder)
    # Poppler names its output by page number, which may have more than one digit.
    pages: list[Image.Image] = []
    for path in sorted(folder.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1])):
        with Image.open(path) as image:
            pages.append(image.convert("RGB"))
    if len(pages) != len(reader.pages):
        raise ValueError("The document could not be rendered in full.")
    return pages


def prepare_document(path: Path, renderer: OfficeRenderer) -> PreparedDocument:
    """Bound the original and every rendered page before producing evidence for the grader."""
    suffix = path.suffix.lower()
    if suffix not in FORMATS:
        raise ValueError("Supported files: " + ", ".join(sorted(FORMATS)))
    original = read_original(path)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        if suffix in {".jpg", ".jpeg", ".png"}:
            pages = [_picture(original, suffix)]
        else:
            # PDFs are already paginated; the other formats need a print conversion.
            if suffix == ".pdf":
                pdf = original
            else:
                if suffix in OFFICE:
                    _office_package(original, suffix)
                else:
                    if "\x00" in original.decode("utf-8-sig"):
                        raise ValueError("Choose a UTF-8 text document.")
                    suffix = ".txt"
                # Only this validated, server-named input reaches the Office renderer.
                source = folder / f"draft{suffix}"
                source.write_bytes(original)
                pdf = renderer.convert(source)
            pages = _pages(pdf, folder)
        # Only pixels reach the scoring PDF, so document actions and attachments cannot survive.
        stream = BytesIO()
        pages[0].save(stream, format="PDF", save_all=True, append_images=pages[1:], resolution=150, quality=90)
        if stream.tell() > MAX_BYTES:
            raise ValueError("The prepared PDF exceeds 20 MiB.")
        evidence = stream.getvalue()
        return PreparedDocument(original, evidence, pdf_cover(evidence), len(pages))


def pdf_cover(pdf: bytes) -> bytes:
    """Render page one of retained scoring evidence, preserving its full aspect ratio."""
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        source = folder / "evidence.pdf"
        source.write_bytes(pdf)
        _run(
            [
                "pdftoppm",
                "-f",
                "1",
                "-l",
                "1",
                "-scale-to",
                "320",
                "-singlefile",
                "-png",
                str(source),
                str(folder / "cover"),
            ],
            cwd=folder,
        )
        with Image.open(folder / "cover.png") as image:
            stream = BytesIO()
            image.save(stream, format="WEBP", quality=82)
            return stream.getvalue()
