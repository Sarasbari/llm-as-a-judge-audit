"""Dataset Studio routes: list, inspect, validate upload, and immutable import."""

import asyncio
import hashlib
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from judge_audit.application.datasets import (
    get_track_a_page,
    get_track_b_page,
    list_builtin_datasets,
    validate_datasets,
    validate_jsonl_lines,
)
from judge_audit.web_api.dependencies import WebSettings, get_jobs_repo, get_settings
from judge_audit.web_api.schemas import DatasetImportConfirmRequest
from judge_audit.web_jobs.repository import WebJobsRepository

router = APIRouter(prefix="/api/v1/datasets", tags=["datasets"])


@router.get("")
async def list_datasets(
    settings: WebSettings = Depends(get_settings),  # noqa: B008
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> dict[str, Any]:
    """List built-in datasets and immutable uploaded versions."""
    builtins = await asyncio.to_thread(
        list_builtin_datasets,
        track_a_path=settings.track_a_path,
        track_b_path=settings.track_b_path,
    )
    uploaded = await asyncio.to_thread(repo.list_dataset_versions)
    return {
        "builtin": builtins,
        "uploaded_versions": [u.model_dump() for u in uploaded],
    }


@router.post("/validate-builtin")
async def validate_builtin_datasets(
    expected_per_category: int = Query(default=25, ge=1, le=200),
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Validate built-in Track A and Track B JSONL files."""
    try:
        summary = await asyncio.to_thread(
            validate_datasets,
            track_a_path=settings.track_a_path,
            track_b_path=settings.track_b_path,
            expected_per_category=expected_per_category,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "valid": True,
        "track_a_count": summary.track_a_count,
        "track_a_categories": summary.track_a_categories,
        "track_b_count": summary.track_b_count,
        "track_b_unique_questions": summary.track_b_unique_questions,
    }


@router.get("/{dataset_id}/records")
async def get_dataset_records(
    dataset_id: str,
    search: str = Query(default=""),
    category: str | None = Query(default=None),
    turn: int | None = Query(default=None, ge=1, le=2),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=100),
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Return paginated Track A or Track B records."""
    if dataset_id == "track_a":
        items_a, total = await asyncio.to_thread(
            get_track_a_page,
            track_a_path=settings.track_a_path,
            search=search,
            category=category,
            offset=offset,
            limit=limit,
        )
        return {
            "dataset_id": "track_a",
            "total": total,
            "offset": offset,
            "limit": limit,
            "records": [q.model_dump() for q in items_a],
        }
    if dataset_id == "track_b":
        items_b, total = await asyncio.to_thread(
            get_track_b_page,
            track_b_path=settings.track_b_path,
            search=search,
            turn=turn,
            offset=offset,
            limit=limit,
        )
        return {
            "dataset_id": "track_b",
            "total": total,
            "offset": offset,
            "limit": limit,
            "records": [c.model_dump() for c in items_b],
        }
    raise HTTPException(status_code=404, detail=f"Unknown dataset_id: {dataset_id}")


@router.post("/validate-upload")
async def validate_upload(
    file: UploadFile = File(...),  # noqa: B008
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Validate uploaded Track A JSONL file size, UTF-8 encoding, and schema without importing."""
    raw_bytes = await file.read(settings.max_upload_bytes + 1)
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds size limit")
    try:
        raw_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="File must be UTF-8 encoded") from exc

    preview = validate_jsonl_lines(raw_text)
    return {
        "filename": (file.filename or "upload.jsonl").split("/")[-1].split("\\")[-1],
        "valid_count": preview["valid_count"],
        "error_count": preview["error_count"],
        "errors": preview["errors"],
        "ready_to_import": preview["error_count"] == 0 and preview["valid_count"] > 0,
    }


@router.post("/import")
async def confirm_dataset_import(
    body: DatasetImportConfirmRequest,
    settings: WebSettings = Depends(get_settings),  # noqa: B008
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> dict[str, Any]:
    """Validate and store an immutable uploaded dataset version with server-controlled path."""
    raw_bytes = body.raw_jsonl.encode("utf-8")
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Dataset payload exceeds size limit")

    preview = validate_jsonl_lines(body.raw_jsonl)
    if preview["error_count"] > 0 or preview["valid_count"] == 0:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Dataset validation failed; no records imported",
                "errors": preview["errors"],
            },
        )

    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    safe_name = body.filename.split("/")[-1].split("\\")[-1]
    uploads_dir = settings.uploads_dir
    await asyncio.to_thread(uploads_dir.mkdir, parents=True, exist_ok=True)
    artifact_path = (
        uploads_dir / f"{body.dataset_id}_{sha256_hex[:12]}_{uuid.uuid4().hex[:6]}.jsonl"
    )
    await asyncio.to_thread(artifact_path.write_text, body.raw_jsonl, "utf-8")

    record = await asyncio.to_thread(
        repo.register_dataset_version,
        dataset_id=body.dataset_id,
        track="track_a",
        filename=safe_name,
        sha256=sha256_hex,
        record_count=int(preview["valid_count"]),
        provenance={"source": "web_upload", "original_filename": safe_name},
        artifact_path=str(artifact_path),
    )
    return record.model_dump()
