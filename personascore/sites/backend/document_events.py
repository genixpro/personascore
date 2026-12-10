# pyright: strict
"""Private Eventarc receiver. Cloud Run IAM grants invocation only to the bucket's event identity."""

import re

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel, Field

from personascore.general.backend.config import get_settings
from personascore.general.backend.store import Store
from personascore.ontology.backend.scope import ProjectScope
from personascore.sites.backend.document_intake import quarantine
from personascore.sites.backend.document_routes import queue_preparation

app = FastAPI(openapi_url=None)
_OBJECT = re.compile(
    r"workspaces/(workspace_[a-zA-Z0-9_-]+)/projects/(proj_[a-zA-Z0-9_-]+)/uploads/(doc_[0-9a-f]{16})/original"
)


class Finalized(BaseModel):
    """Cloud Storage finalized-event data in Eventarc's binary delivery format."""

    bucket: str = Field(description="Originating quarantine bucket.")
    name: str = Field(description="Server-generated scoped object name.")
    generation: str = Field(pattern="^[0-9]+$", description="Finalized object generation.")


@app.post("/", status_code=204)
async def finalized(body: Finalized, ce_type: str = Header()) -> Response:
    """Ignore unrelated events and duplicate notifications for expired versions."""
    match = _OBJECT.fullmatch(body.name)
    if ce_type != "google.cloud.storage.object.v1.finalized" or body.bucket != get_settings().quarantine_bucket or not match:
        return Response(status_code=204)
    workspace, project, document_id = match.groups()
    try:
        await queue_preparation(
            document_id, ProjectScope(workspace, project), Store(), quarantine(), expected_generation=body.generation
        )
    except HTTPException as error:
        if error.status_code not in {404, 410}:
            raise
    return Response(status_code=204)
