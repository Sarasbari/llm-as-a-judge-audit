"""Provider-specific JSON schema adapters for strict structured output."""

import copy
from typing import Any

GEMINI_UNSUPPORTED_KEYWORDS = frozenset({"$defs", "$schema", "additionalProperties", "definitions"})


def inline_local_defs(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve local #/$defs/... references inline and reject unsupported $ref targets."""
    root = copy.deepcopy(schema)
    defs: dict[str, Any] = {}
    for key in ("$defs", "definitions"):
        raw_defs = root.pop(key, None)
        if isinstance(raw_defs, dict):
            defs.update(raw_defs)

    def _resolve(node: Any, visiting: set[str]) -> Any:
        if isinstance(node, list):
            return [_resolve(item, visiting) for item in node]
        if not isinstance(node, dict):
            return node

        ref = node.get("$ref")
        if ref is not None:
            if not isinstance(ref, str):
                raise ValueError(f"Unsupported non-string $ref: {ref!r}")
            if ref.startswith("#/$defs/"):
                def_name = ref.removeprefix("#/$defs/")
            elif ref.startswith("#/definitions/"):
                def_name = ref.removeprefix("#/definitions/")
            else:
                raise ValueError(f"Unsupported external or relative $ref: '{ref}'")

            if def_name in visiting:
                raise ValueError(f"Cyclic $ref detected while resolving '{ref}'")
            if def_name not in defs:
                raise ValueError(f"Unknown local $ref target: '{ref}'")

            resolved_target = _resolve(copy.deepcopy(defs[def_name]), visiting | {def_name})
            if not isinstance(resolved_target, dict):
                raise ValueError(f"Resolved $ref target '{ref}' must be a JSON Schema object")

            siblings = {k: _resolve(v, visiting) for k, v in node.items() if k != "$ref"}
            merged = dict(resolved_target)
            merged.update(siblings)
            return merged

        return {k: _resolve(v, visiting) for k, v in node.items()}

    resolved = _resolve(root, set())
    if not isinstance(resolved, dict):
        raise ValueError("Top-level JSON schema must be a JSON object")
    return resolved


def mark_all_object_properties_required(schema: dict[str, Any]) -> dict[str, Any]:
    """Ensure every object schema lists all of its properties in 'required' in order."""

    def _walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                _walk(item)
            return
        if not isinstance(node, dict):
            return

        props = node.get("properties")
        if node.get("type") == "object" and isinstance(props, dict):
            node["required"] = list(props.keys())

        for value in node.values():
            _walk(value)

    _walk(schema)
    return schema


def ensure_strict_additional_properties_false(schema: dict[str, Any]) -> dict[str, Any]:
    """Ensure every object schema explicitly sets additionalProperties=False."""

    def _walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                _walk(item)
            return
        if not isinstance(node, dict):
            return

        if node.get("type") == "object" and "properties" in node:
            node["additionalProperties"] = False

        for value in node.values():
            _walk(value)

    _walk(schema)
    return schema


def remove_unsupported_keywords(
    schema: dict[str, Any],
    unsupported: set[str] | frozenset[str],
) -> dict[str, Any]:
    """Recursively strip keywords rejected by a provider's schema validator."""

    def _clean(node: Any) -> Any:
        if isinstance(node, list):
            return [_clean(item) for item in node]
        if not isinstance(node, dict):
            return node
        return {k: _clean(v) for k, v in node.items() if k not in unsupported}

    cleaned = _clean(schema)
    if not isinstance(cleaned, dict):
        raise ValueError("Cleaned schema must remain a JSON object")
    return cleaned


def provider_schema(provider: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Adapt a Pydantic JSON schema for the target provider's structured-output API."""
    resolved = inline_local_defs(schema)
    mark_all_object_properties_required(resolved)
    if provider == "groq":
        ensure_strict_additional_properties_false(resolved)
        return resolved
    if provider == "gemini":
        return remove_unsupported_keywords(resolved, GEMINI_UNSUPPORTED_KEYWORDS)
    return resolved
