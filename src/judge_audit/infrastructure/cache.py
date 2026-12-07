"""Content-addressed SHA-256 response cache over canonicalized request payloads."""

import hashlib
import json
from typing import Any

from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.providers.base import NormalizedResponse, ProviderRequest


def compute_cache_key(
    *,
    provider: str,
    request: ProviderRequest,
    prompt_version: str = "1.0",
    schema_version: str = "1.0",
    returned_model_version: str | None = None,
    extra_params: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 hex digest from canonicalized request fields."""
    material: dict[str, Any] = {
        "provider": provider,
        "model_id": request.model_id,
        "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        "temperature": request.temperature,
        "max_tokens": request.max_tokens,
        "json_mode": request.json_mode,
        "json_schema": request.json_schema,
        "prompt_version": prompt_version,
        "schema_version": schema_version,
    }
    if returned_model_version is not None:
        material["returned_model_version"] = returned_model_version
    if extra_params:
        material["extra_params"] = extra_params

    canonical_json = json.dumps(
        material,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


class ResponseCache:
    """SQLite-backed content-addressed cache for NormalizedResponse objects."""

    def __init__(self, db: AuditDatabase) -> None:
        self._db = db

    def get(self, cache_key: str) -> NormalizedResponse | None:
        """Return cached NormalizedResponse or None on miss."""
        payload = self._db.get_cache_entry(cache_key)
        if payload is None:
            return None
        return NormalizedResponse.model_validate(payload)

    async def aget(self, cache_key: str) -> NormalizedResponse | None:
        """Async wrapper around get()."""
        payload = await self._db.a_get_cache_entry(cache_key)
        if payload is None:
            return None
        return NormalizedResponse.model_validate(payload)

    def put(self, cache_key: str, response: NormalizedResponse) -> None:
        """Persist NormalizedResponse under its content-addressed SHA-256 key."""
        self._db.put_cache_entry(
            cache_key=cache_key,
            provider=response.provider,
            model_id=response.model_id,
            returned_model_version=response.returned_model_version,
            response_payload=response.model_dump(),
        )

    async def aput(self, cache_key: str, response: NormalizedResponse) -> None:
        """Async wrapper around put()."""
        await self._db.a_put_cache_entry(
            cache_key=cache_key,
            provider=response.provider,
            model_id=response.model_id,
            returned_model_version=response.returned_model_version,
            response_payload=response.model_dump(),
        )
