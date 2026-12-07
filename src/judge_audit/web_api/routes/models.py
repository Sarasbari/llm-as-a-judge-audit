"""Model registry, preflight check, and stateless playground comparison routes."""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from judge_audit.application.models import list_models_and_roles, run_preflight
from judge_audit.application.playground import compare_models_in_playground
from judge_audit.config import ConfigurationError
from judge_audit.web_api.dependencies import WebSettings, get_settings
from judge_audit.web_api.schemas import PlaygroundCompareRequest, PreflightRequest

router = APIRouter(prefix="/api/v1", tags=["models"])


@router.get("/models")
async def get_models(
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Return configured providers, models, and role assignments without secrets."""
    return await asyncio.to_thread(
        list_models_and_roles,
        providers_path=settings.providers_path,
        models_path=settings.models_path,
    )


@router.post("/models/preflight")
async def post_models_preflight(
    body: PreflightRequest,
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Run an explicit bounded preflight check against one or all configured roles."""
    try:
        outcomes = await run_preflight(
            providers_path=settings.providers_path,
            models_path=settings.models_path,
            role=body.role,
            use_mock=body.use_mock,
        )
    except ConfigurationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"results": outcomes}


@router.post("/playground/compare")
async def post_playground_compare(
    body: PlaygroundCompareRequest,
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Run an isolated side-by-side comparison without entering benchmark tables."""
    try:
        return await compare_models_in_playground(
            prompt=body.prompt,
            model_key_a=body.model_key_a,
            model_key_b=body.model_key_b,
            providers_path=settings.providers_path,
            models_path=settings.models_path,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            use_mock=body.use_mock,
        )
    except ConfigurationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
