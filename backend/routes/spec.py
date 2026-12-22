"""Delivery specification document generation."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from modules.config import ConfigInvalidError, ConfigNotFoundError, load_config
from modules.setup import open_with_default_app
from modules.spec_generator import (
    SpecGenerationError,
    SpecSheetOptions,
    generate_spec,
    next_spec_version,
    spec_doc_filename,
)

router = APIRouter(prefix="/spec", tags=["spec"])


class SpecSheetOptionsBody(BaseModel):
    folder_structure: bool = True
    naming_convention: bool = True
    test_render: bool = True
    screen_notes_column: bool = True


class GenerateSpecBody(BaseModel):
    path: str = Field(..., min_length=1)
    version: str | None = Field(default=None, max_length=10)
    initials: str = Field(default="", max_length=20)
    options: SpecSheetOptionsBody | None = None


class OpenSpecBody(BaseModel):
    path: str = Field(..., min_length=1)


def _resolve_show_root(path: str) -> Path:
    show_root = Path(path)
    if not show_root.is_dir():
        raise HTTPException(status_code=404, detail="Show folder not found.")
    return show_root


@router.post("/generate")
def generate_spec_endpoint(body: GenerateSpecBody) -> dict:
    """Generate the delivery spec .docx from the show's saved configuration."""
    show_root = _resolve_show_root(body.path)
    try:
        config = load_config(show_root)
    except ConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConfigInvalidError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        output_path = generate_spec(
            show_root,
            config,
            version=body.version,
            initials=body.initials,
            options=SpecSheetOptions.from_mapping(
                body.options.model_dump() if body.options is not None else None
            ),
        )
    except SpecGenerationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="The delivery spec could not be saved. Check that the show folder is writable and try again.",
        ) from exc

    return {
        "path": str(show_root),
        "output_path": str(output_path),
        "show_name": config.show_name,
        "next_version": f"v{next_spec_version(show_root, config.show_name)}",
    }


@router.get("/next-version")
def next_version_endpoint(path: str = Query(..., min_length=1)) -> dict:
    """Suggest the next spec document version from the spec files in the show folder."""
    show_root = _resolve_show_root(path)
    try:
        config = load_config(show_root)
    except ConfigNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConfigInvalidError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    version = next_spec_version(show_root, config.show_name)
    return {
        "show_name": config.show_name,
        "next_version": f"v{version}",
        "filename": spec_doc_filename(config.show_name, version),
    }


@router.post("/open")
def open_spec_endpoint(body: OpenSpecBody) -> dict:
    """Open a generated spec document in the default application."""
    doc_path = Path(body.path)
    if not doc_path.is_file():
        raise HTTPException(status_code=404, detail="Spec document not found.")
    opened = open_with_default_app(doc_path)
    if not opened:
        raise HTTPException(
            status_code=500,
            detail=f"Could not open file: {body.path}",
        )
    return {"opened": opened, "path": str(doc_path)}
