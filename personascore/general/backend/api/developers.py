# pyright: strict
"""Register the customer surface explicitly and publish its contract independently of the web-client schema."""

from functools import cache
from typing import Any

from fastapi import APIRouter, FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, RedirectResponse

from personascore.general.backend.api.public import router as jobs
from personascore.general.backend.api.public_references import describe
from personascore.general.backend.api.reference import EXAMPLES
from personascore.personas.backend.public import router as personas
from personascore.scorecards.backend.public import router as scores
from personascore.sites.backend.document_routes import document_router
from personascore.sites.backend.public import router as captures
from personascore.workspace.backend.public import router as projects

# The guides and the generated reference are published with the website (personascore-website, /docs/). The guide
# used to be served here, so its old addresses stay as permanent redirects for links and bookmarks.
DOCS = "https://personascore.app/docs/"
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
    """Mount the contract and the guide's redirects before the SPA catch-all so both keep stable public URLs."""
    for router in PUBLIC:
        app.include_router(router, include_in_schema=False)
    docs = APIRouter(include_in_schema=False)

    @docs.get("/api/v1/openapi.json")
    async def contract() -> JSONResponse:
        return JSONResponse(schema())

    @docs.get("/developers")
    async def guide() -> RedirectResponse:
        return RedirectResponse(DOCS, status_code=301)

    @docs.get("/developers/reference")
    async def reference() -> RedirectResponse:
        return RedirectResponse(DOCS + "api/", status_code=301)

    app.include_router(docs)
