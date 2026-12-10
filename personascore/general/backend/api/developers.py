# pyright: strict
"""Register the customer surface explicitly and generate its reference independently of the web-client schema."""

from functools import cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from personascore.general.backend.api.public import router as jobs
from personascore.general.backend.api.public_references import describe
from personascore.general.backend.api.reference import EXAMPLES, render
from personascore.general.backend.config import REPO_ROOT
from personascore.personas.backend.public import router as personas
from personascore.scorecards.backend.public import router as scores
from personascore.sites.backend.document_routes import document_router
from personascore.sites.backend.public import router as captures
from personascore.workspace.backend.public import router as projects

GUIDE = Path(__file__).with_name("developers.html")
PUBLIC = (projects, personas, scores, captures, jobs, document_router(public=True))


@cache
def schema() -> dict[str, Any]:
    """Build the downloadable contract from the same explicit registrations used for serving requests."""
    spec = get_openapi(
        title="PersonaScore API",
        version="1.0.0",
        description="Automate project setup, persona research and website scoring with workspace-owned credentials.",
        routes=[route for router in PUBLIC for route in router.routes],
    )

    for operations in spec["paths"].values():
        for details in operations.values():
            if example := EXAMPLES.get(details["operationId"]):
                details["requestBody"]["content"]["application/json"]["example"] = example
    describe(spec)
    return spec


def register(app: FastAPI) -> None:
    """Mount the reference before the SPA catch-all so documentation has a stable public URL."""
    for router in PUBLIC:
        app.include_router(router, include_in_schema=False)
    docs = APIRouter(include_in_schema=False)

    @docs.get("/api/v1/openapi.json")
    async def contract() -> JSONResponse:
        return JSONResponse(schema())

    @docs.get("/developers/reference")
    async def reference() -> HTMLResponse:
        return HTMLResponse(render(schema()))

    @docs.get("/developers/style.css")
    def stylesheet() -> Response:
        # Standalone docs share the app scales without importing its bundled JavaScript or font packages.
        tokens = (REPO_ROOT / "personascore/general/frontend/styles/tokens.css").read_text()
        scales = "\n".join(line for line in tokens.splitlines() if not line.startswith("@import"))
        return Response(scales + GUIDE.with_suffix(".css").read_text(), media_type="text/css")

    @docs.get("/developers")
    async def guide() -> FileResponse:
        return FileResponse(GUIDE, media_type="text/html")

    app.include_router(docs)
