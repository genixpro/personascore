# pyright: strict
"""Load portable definitions and write deterministic terminal results."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
import yaml
from pydantic import BaseModel, TypeAdapter

from personascore.general.backend.store.local_records import atomic_write


class Output(StrEnum):
    """How reports and definitions are written."""

    text = "text"
    json = "json"
    yaml = "yaml"


OutputOption = Annotated[Output, typer.Option(help="Output format for stdout or --out.")]
OutPath = Annotated[Path | None, typer.Option(help="Write output atomically to this path.")]
Overwrite = Annotated[bool, typer.Option(help="Replace an existing output file.")]


def read_model[M: BaseModel](path: Path, model: type[M]) -> M:
    """Load a JSON or safe YAML definition and validate it before use."""
    match path.suffix.lower():
        case ".json":
            return model.model_validate_json(path.read_bytes())
        case ".yaml" | ".yml":
            return model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        case _:
            raise ValueError(f"Expected a JSON or YAML file: {path}")


def check_output(out: Path | None, overwrite: bool) -> None:
    """Reject an unavailable output destination before an expensive or stateful operation."""
    if out is None:
        return
    if not out.parent.is_dir():
        raise typer.BadParameter(f"Output directory does not exist: {out.parent}", param_hint="--out")
    if out.exists() and (out.is_dir() or not overwrite):
        raise typer.BadParameter(f"Output already exists: {out}", param_hint="--out")


def write_result(
    value: BaseModel | Sequence[BaseModel], output: Output, out: Path | None, overwrite: bool, *, summary: str | None = None
) -> None:
    """Emit one result to stdout or atomically publish it to the requested file."""
    adapter = TypeAdapter(BaseModel | Sequence[BaseModel])
    # A file defaults to a portable encoding even when the terminal default is text.
    if output == Output.text and out is not None:
        output = Output.yaml if out.suffix.lower() in {".yaml", ".yml"} else Output.json
    if output == Output.text and summary is not None:
        body = summary.encode()
    elif output == Output.yaml:
        body = yaml.safe_dump(adapter.dump_python(value, mode="json", serialize_as_any=True), sort_keys=False).encode()
    else:
        body = adapter.dump_json(value, indent=2, serialize_as_any=True)
    body = body.rstrip(b"\n") + b"\n"
    # Send data to stdout only when the caller did not select a file.
    if out is None:
        typer.echo(body, nl=False)
    else:
        try:
            atomic_write(out, body, overwrite=overwrite)
        except OSError as error:
            typer.echo(f"Could not write {out}: {error.strerror}", err=True)
            raise typer.Exit(1) from None
