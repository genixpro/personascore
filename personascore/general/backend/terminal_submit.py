# pyright: strict
"""Submit a local draft to a hosted project using its private upload and quoted scoring APIs."""

import hashlib
import math
import time
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID, uuid4, uuid5

import httpx
import typer
from pydantic import JsonValue, RootModel
from pydantic_settings import SettingsError

from personascore.general.backend.terminal_io import (
    OutPath,
    Output,
    OutputOption,
    Overwrite,
    check_output,
    write_result,
)
from personascore.general.backend.terminal_settings import SubmitSettings
from personascore.sites.backend.documents import FORMATS, MAX_BYTES


def _json(response: httpx.Response) -> dict[str, Any]:
    if not response.is_success:
        try:
            message = response.json()["detail"]
        except (ValueError, KeyError):
            message = f"Server returned HTTP {response.status_code}."
        raise ValueError(message)
    return response.json()


def submit(
    *,
    file: Annotated[Path, typer.Option(help="Native file to upload.")],
    project: Annotated[str, typer.Option(help="Hosted project slug.")],
    card: Annotated[list[str], typer.Option(help="Published scorecard revision, repeatable.")],
    max_scores: Annotated[float | None, typer.Option(help="Maximum approved charge for unattended submission.")] = None,
    request_id: Annotated[UUID | None, typer.Option(help="Reuse this UUID when retrying the same submission.")] = None,
    judge: str | None = None,
    tier: Literal["standard", "premium"] = "standard",
    output: OutputOption = Output.text,
    out: OutPath = None,
    overwrite: Overwrite = False,
) -> None:
    """Upload, prepare and score in the hosted project. The run appears in web History."""
    # Check the caller's approval limit and destination before any hosted work starts.
    if max_scores is not None and (not math.isfinite(max_scores) or max_scores < 0):
        raise typer.BadParameter("Enter a finite, non-negative number of scores.", param_hint="--max-scores")
    check_output(out, overwrite)
    try:
        settings = SubmitSettings()
        origin = settings.submission_origin()
    except (SettingsError, ValueError) as error:
        raise typer.BadParameter(str(error)) from None
    # One retry ID binds the document reservation, quote, and run across invocations.
    retry = request_id or uuid4()
    typer.echo(f"Submission ID {retry}", err=True)
    try:
        with httpx.Client(
            base_url=f"{origin}/api/v1/projects/{quote(project, safe='')}/",
            headers={"Authorization": f"Bearer {settings.personascore_api_key}"},
            timeout=60,
        ) as client:
            result = _submit(client, file, card, tier, retry, maximum=max_scores, judge=judge)
    except (ValueError, OSError, httpx.HTTPError) as error:
        # Storage session URLs carry credentials; transport errors must never echo the request URL.
        typer.echo(
            "Network request failed. Retry with the same submission ID."
            if isinstance(error, httpx.HTTPError)
            else str(error),
            err=True,
        )
        raise typer.Exit(1) from None
    report = RootModel[dict[str, JsonValue]](result)
    write_result(report, output, out, overwrite, summary=f"Started run {result['id']}")


def _submit(
    client: httpx.Client,
    file: Path,
    cards: list[str],
    tier: str,
    retry: UUID,
    *,
    maximum: float | None,
    judge: str | None = None,
) -> dict[str, Any]:
    size = file.stat().st_size
    if file.suffix.lower() not in FORMATS or not 0 < size <= MAX_BYTES:
        raise ValueError("Choose a supported document of at most 20 MiB.")
    # A deterministic reservation lets a restarted CLI recover the same prepared evidence.
    with file.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
        spec = {"filename": file.name, "size": size, "sha256": digest}
        session = _json(client.post("documents", json=spec, headers={"Idempotency-Key": str(uuid5(retry, "upload"))}))
        uid = session["id"]
        state = _json(client.get(f"documents/{uid}"))
        if state["state"] == "waiting":
            handle.seek(0)
            headers = {"Content-Type": "application/octet-stream", "Content-Length": str(size)}
            if url := session["upload_url"]:
                # Use an independent client so the project key cannot reach Cloud Storage.
                response = httpx.put(url, content=handle, headers=headers, timeout=180)
            else:
                response = client.put(f"documents/{uid}/content", content=handle, headers=headers)
            # A create-only cloud upload can already exist when its acknowledgment was lost.
            if not url or response.status_code != 412:
                response.raise_for_status()
            state = _json(client.post(f"documents/{uid}/complete"))
    deadline = time.monotonic() + 600
    while state["state"] == "preparing" and time.monotonic() < deadline:
        time.sleep(2)
        state = _json(client.get(f"documents/{uid}"))
    if state["state"] != "ready":
        raise ValueError(state["detail"] or "Preparation is pending. Retry with the same submission ID.")
    # The maximum and shortfall both come from the server's quote for this immutable source.
    terms = _json(
        client.post(
            "quotes",
            json={
                "action": "score",
                "subject": uid,
                "tier": tier,
                **({"judge_id": judge} if judge else {}),
                "scorecard_ids": cards,
            },
            headers={"Idempotency-Key": str(uuid5(retry, "quote"))},
        )
    )
    if terms.get("maximum_milliscores") is not None:
        terms["maximum"] = terms["maximum_milliscores"] / 1000
        terms["shortfall"] = terms["shortfall_milliscores"] / 1000
    typer.echo(f"Maximum charge {terms['maximum']} scores. Shortfall {terms['shortfall']}.", err=True)
    if terms["shortfall"] or (maximum is not None and terms["maximum"] > maximum):
        raise ValueError("The quote exceeds the available balance or approved maximum.")
    if maximum is None:
        typer.confirm("Start this scoring run?", abort=True, err=True)
    return _json(
        client.post(
            "score-runs",
            json={
                "document_id": uid,
                "tier": tier,
                **({"judge_id": judge} if judge else {}),
                "scorecard_ids": cards,
                "quote_id": terms["id"],
            },
            headers={"Idempotency-Key": str(retry)},
        )
    )
