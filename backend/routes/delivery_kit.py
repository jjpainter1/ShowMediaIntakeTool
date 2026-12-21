"""Client Delivery Kit (.zip) preview and build endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from modules.delivery_kit import DeliveryKitError, build_delivery_kit, preview_delivery_kit

router = APIRouter(prefix="/delivery-kit", tags=["delivery-kit"])


class ExtraUpload(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content_base64: str


class BuildKitBody(BaseModel):
    path: str = Field(..., min_length=1)
    zip_filename: str | None = None
    version: str = "v1"
    initials: str = ""
    include_spec_doc: bool = True
    spec_doc_path: str | None = None
    generate_spec_if_missing: bool = False
    include_pattern_paths: list[str] | None = None
    extra_file_paths: list[str] | None = None
    extra_uploads: list[ExtraUpload] | None = None
    overwrite: bool = True


def _http_error(exc: DeliveryKitError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/preview")
def preview_endpoint(path: str = Query(..., min_length=1)) -> dict:
    """List the delivery spec .docx files, exported test patterns, and existing kits."""
    try:
        return preview_delivery_kit(Path(path))
    except DeliveryKitError as exc:
        raise _http_error(exc) from exc


@router.post("/build")
def build_endpoint(body: BuildKitBody) -> dict:
    """Build a flat delivery kit .zip in the show folder."""
    try:
        return build_delivery_kit(
            Path(body.path),
            zip_filename=body.zip_filename,
            version=body.version,
            initials=body.initials,
            include_spec_doc=body.include_spec_doc,
            spec_doc_path=body.spec_doc_path,
            generate_spec_if_missing=body.generate_spec_if_missing,
            include_pattern_paths=body.include_pattern_paths,
            extra_file_paths=body.extra_file_paths,
            extra_uploads=[u.model_dump() for u in body.extra_uploads] if body.extra_uploads else None,
            overwrite=body.overwrite,
        )
    except DeliveryKitError as exc:
        raise _http_error(exc) from exc
