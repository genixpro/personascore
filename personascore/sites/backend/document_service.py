# pyright: strict
"""Private Cloud Run service. The scanner and Office sidecars are reachable only over loopback."""

import asyncio
import socket
import struct
import tempfile
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request

from personascore.sites.backend.document_intake import Rendered
from personascore.sites.backend.documents import FORMATS, MAX_BYTES, prepare_document

app = FastAPI(openapi_url=None)


class SidecarOfficeRenderer:
    """Use the pinned Gotenberg sidecar over the Cloud Run instance's loopback interface."""

    def convert(self, source: Path) -> bytes:
        """Stream and bound the converter output before decoding the PDF."""
        with (
            source.open("rb") as handle,
            httpx.stream(
                "POST",
                "http://127.0.0.1:3000/forms/libreoffice/convert",
                files={"files": (source.name, handle)},
                timeout=90,
                trust_env=False,
            ) as response,
        ):
            if response.status_code in {400, 415, 422}:
                raise ValueError("The document could not be converted.")
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_BYTES:
                    raise ValueError("The prepared document exceeds 20 MiB.")
            return bytes(content)


def _scan(content: bytes) -> None:
    """Release input only on an explicit clean verdict from ClamAV INSTREAM."""
    with socket.create_connection(("127.0.0.1", 3310), timeout=60) as scanner:
        scanner.sendall(b"zINSTREAM\0")
        for start in range(0, len(content), 65536):
            part = content[start : start + 65536]
            scanner.sendall(struct.pack("!I", len(part)) + part)
        # The zero-length chunk terminates INSTREAM and requests a verdict.
        scanner.sendall(bytes(4))
        with scanner.makefile("rb") as response:
            verdict = response.read(2048).rstrip(b"\0\n")
    if verdict.endswith(b" FOUND"):
        raise ValueError("The file failed the malware scan.")
    if verdict != b"stream: OK":
        raise RuntimeError("Document scanner unavailable.")


def _prepare(content: bytes, suffix: str) -> Rendered:
    _scan(content)
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / ("original" + suffix)
        source.write_bytes(content)
        result = prepare_document(source, SidecarOfficeRenderer())
    return Rendered(pdf=result.pdf, cover=result.cover, pages=result.pages)


@app.post("/prepare")
async def prepare(request: Request, suffix: str) -> Rendered:
    """Validate size during receipt, scan, then convert outside the request event loop."""
    if suffix not in FORMATS:
        raise HTTPException(422, "Unsupported file format.")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "The document exceeds 20 MiB.")
    try:
        return await asyncio.to_thread(_prepare, bytes(data), suffix)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
