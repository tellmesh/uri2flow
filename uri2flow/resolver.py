from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from uri3.config.uri_yaml import unwrap_uri_yaml_document

_CONFIG_NAME = "config/flow_defaults.uri.yaml"
ALLOWED_KINDS = frozenset({"query", "command"})


class AmbiguousOperationError(ValueError):
    """Raised when a URI flow step has no unambiguous operation/kind classification."""


def _find_repo_root(start: Path | None = None) -> Path:
    current = (start or Path(__file__)).resolve()
    if current.is_file():
        current = current.parent

    candidates: list[Path] = []

    def add(path: Path) -> None:
        resolved = path.expanduser().resolve()
        if resolved not in candidates:
            candidates.append(resolved)

    if raw := os.getenv("HYPERVISOR_REPO_ROOT"):
        add(Path(raw))
    add(current)
    add(current.parent)
    add(Path.cwd())
    for base in (current, Path.cwd(), *current.parents):
        add(base / "hypervisor")
        add(base / "wronai" / "hypervisor")

    for path in candidates:
        if (path / _CONFIG_NAME).exists():
            return path
        if (path / "contracts").is_dir() and (path / "schemas").is_dir():
            return path
    return Path.cwd()


@dataclass(frozen=True)
class OperationDefaults:
    operation: str
    kind: str
    requires_approval: bool = False


def _pattern_to_regex(pattern: str) -> re.Pattern[str]:
    parts = []
    for chunk in re.split(r"(\{[^}]+\})", pattern):
        if chunk.startswith("{") and chunk.endswith("}"):
            parts.append("[^/]+")
        else:
            parts.append(re.escape(chunk))
    return re.compile("^" + "".join(parts) + "$")


def _match_pattern(pattern: str, uri: str) -> bool:
    if "{" in pattern:
        return _pattern_to_regex(pattern).match(uri) is not None
    return fnmatch.fnmatch(uri, pattern)


@lru_cache(maxsize=1)
def _load_flow_defaults_config() -> dict[str, Any]:
    path = _find_repo_root() / _CONFIG_NAME
    if not path.exists():
        return {"defaults": {}, "patterns": [], "fallback": {}}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        return {"defaults": {}, "patterns": [], "fallback": {}}
    return unwrap_uri_yaml_document(data)


def _explicit_segment_kind(uri: str) -> str | None:
    """Return 'query' or 'command' only when exactly one appears as a URI path segment."""
    segments = {seg.lower() for seg in urlparse(uri).path.split("/") if seg}
    has_query = "query" in segments
    has_command = "command" in segments
    if has_query == has_command:
        return None
    return "query" if has_query else "command"


def _defaults_from_entry(entry: dict[str, Any]) -> OperationDefaults:
    operation = entry.get("operation")
    kind = entry.get("kind")
    if not operation or kind not in ALLOWED_KINDS:
        raise AmbiguousOperationError(
            f"Incomplete flow default entry: operation={operation!r}, kind={kind!r}"
        )
    return OperationDefaults(
        operation=str(operation),
        kind=str(kind),
        requires_approval=bool(entry.get("requires_approval", False)),
    )


def _defaults_from_scheme(scheme: str) -> OperationDefaults | None:
    entry = (_load_flow_defaults_config().get("defaults") or {}).get(scheme)
    if not isinstance(entry, dict):
        return None
    return _defaults_from_entry(entry)


def _defaults_from_patterns(uri: str) -> OperationDefaults | None:
    for item in _load_flow_defaults_config().get("patterns") or []:
        if not isinstance(item, dict):
            continue
        pattern = str(item.get("match") or "")
        if pattern and _match_pattern(pattern, uri):
            return _defaults_from_entry(item)
    return None


def lookup_configured_defaults(uri: str) -> OperationDefaults | None:
    """Return matching pattern or scheme default from config, or None when unmatched."""
    matched = _defaults_from_patterns(uri)
    if matched is not None:
        return matched

    scheme = urlparse(uri).scheme
    return _defaults_from_scheme(scheme)


def default_operation_for_uri(uri: str) -> OperationDefaults:
    """Resolve operation/kind fail-closed without defaulting unknown URIs to query."""
    matched = lookup_configured_defaults(uri)
    if matched is not None:
        return matched

    segment_kind = _explicit_segment_kind(uri)
    if segment_kind is not None:
        return OperationDefaults(
            operation=segment_kind,
            kind=segment_kind,
            requires_approval=(segment_kind == "command"),
        )

    raise AmbiguousOperationError(
        f"Ambiguous operation type for URI {uri!r}: declare explicit 'operation' and "
        "'kind' ('query' or 'command'), configure a flow default, or encode exactly one "
        "'/query/' or '/command/' path segment."
    )


def resolve_step_operation(
    *,
    uri: str,
    operation: str | None = None,
    kind: str | None = None,
    step_id: str | None = None,
) -> OperationDefaults:
    """Resolve a flow step's operation/kind fail-closed before building a graph node."""
    label = f"step {step_id!r} ({uri!r})" if step_id else repr(uri)
    if kind is not None and kind not in ALLOWED_KINDS:
        raise AmbiguousOperationError(
            f"Unsupported kind {kind!r} for {label}; expected 'query' or 'command'."
        )
    if operation is not None and kind is not None:
        matched = lookup_configured_defaults(uri)
        return OperationDefaults(
            operation=operation,
            kind=kind,
            requires_approval=bool(matched.requires_approval if matched is not None else False),
        )
    try:
        inferred = default_operation_for_uri(uri)
    except AmbiguousOperationError as exc:
        raise AmbiguousOperationError(
            f"Cannot infer unambiguous operation/kind for {label}: "
            f"got operation={operation!r}, kind={kind!r}. Declare both explicitly or "
            "encode exactly one '/query/' or '/command/' path segment."
        ) from exc
    return OperationDefaults(
        operation=operation or inferred.operation,
        kind=kind or inferred.kind,
        requires_approval=inferred.requires_approval,
    )


def clear_defaults_cache() -> None:
    _load_flow_defaults_config.cache_clear()
