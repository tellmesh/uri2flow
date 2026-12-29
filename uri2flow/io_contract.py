"""Workflow graph validation contract with explicit I/O and non-executing export (U2F-01)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

IO_CONTRACT_SCHEMA = "tellmesh.uri2flow.io-contract/v1"
_URI_RE = re.compile(r"^[a-z][a-z0-9+.-]*://\S+$")
_URN_RE = re.compile(r"^urn:[a-z0-9][a-z0-9-]{0,31}:\S+$")
_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_URN_FIELDS = ("inputs_urn", "logic_urn", "outputs_urn")
FORBIDDEN_SECRET_KEYS = frozenset({
    "password", "passwd", "secret", "client_secret", "token",
    "access_token", "refresh_token", "private_key", "api_key", "credentials",
})


def _check_no_secrets(node: Any) -> None:
    if isinstance(node, Mapping):
        for key, value in node.items():
            if isinstance(key, str) and key.lower() in FORBIDDEN_SECRET_KEYS:
                raise ValueError(f"forbidden secret field in runtimeRef: {key}")
            _check_no_secrets(value)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _check_no_secrets(item)


def _validate_runtime_ref(value: Any, idx: int) -> str | dict[str, Any]:
    if isinstance(value, str):
        stripped = value.strip()
        if not (_URN_RE.fullmatch(stripped) or _SHA256_RE.fullmatch(stripped)):
            raise ValueError(f"operations[{idx}].runtimeRef must be a valid URN or sha256 digest")
        return stripped
    if isinstance(value, Mapping):
        _check_no_secrets(value)
        ref_val = value.get("ref") if "ref" in value else value.get("id")
        ver_val = value.get("version")
        if not isinstance(ref_val, str) or not ref_val.strip():
            raise ValueError(f"operations[{idx}].runtimeRef requires non-empty 'ref' or 'id'")
        if not isinstance(ver_val, str) or not ver_val.strip():
            raise ValueError(f"operations[{idx}].runtimeRef requires non-empty 'version'")
        copied = dict(value)
        json.dumps(copied, allow_nan=False)
        return copied
    raise ValueError(f"operations[{idx}].runtimeRef must be a URN/sha256 string or mapping")


def _extract_metadata(op: Mapping[str, Any], idx: int, *, required: bool) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if "uri" in op and op["uri"] is not None:
        uri = op["uri"]
        if not isinstance(uri, str) or not _URI_RE.fullmatch(uri.strip()):
            raise ValueError(f"operations[{idx}].uri must be a valid URI with scheme")
        meta["uri"] = uri.strip()
    elif required:
        raise ValueError(f"operations[{idx}].uri is required when require_urn_metadata=True")

    for field in _URN_FIELDS:
        if field in op and op[field] is not None:
            val = op[field]
            if not isinstance(val, str) or not _URN_RE.fullmatch(val.strip()):
                raise ValueError(f"operations[{idx}].{field} must be a valid URN")
            meta[field] = val.strip()
        elif required:
            raise ValueError(f"operations[{idx}].{field} is required when require_urn_metadata=True")

    if "runtimeRef" in op and op["runtimeRef"] is not None:
        meta["runtimeRef"] = _validate_runtime_ref(op["runtimeRef"], idx)
    elif required:
        raise ValueError(f"operations[{idx}].runtimeRef is required when require_urn_metadata=True")
    return meta


def validate_and_export_graph(
    *,
    source: str,
    version: str,
    operations: Sequence[Mapping[str, Any]],
    deployed: bool = False,
    require_urn_metadata: bool = False,
) -> dict[str, Any]:
    """Validate that every operation declares explicit inputs/outputs; export never runs ops."""
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be a non-empty string")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("version must be a non-empty string")
    if not operations:
        raise ValueError("operations must be non-empty")

    exported_ops: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, op in enumerate(operations):
        if not isinstance(op, Mapping):
            raise ValueError(f"operations[{idx}] must be a mapping")
        op_id = op.get("id")
        inputs = op.get("inputs")
        outputs = op.get("outputs")
        if not isinstance(op_id, str) or not op_id.strip() or op_id in seen_ids:
            raise ValueError(f"operations[{idx}].id must be a unique non-empty string")
        if not isinstance(inputs, list) or not inputs or not all(isinstance(x, str) and x.strip() for x in inputs):
            raise ValueError(f"operations[{idx}].inputs must be a non-empty list of strings")
        if not isinstance(outputs, list) or not outputs or not all(isinstance(x, str) and x.strip() for x in outputs):
            raise ValueError(f"operations[{idx}].outputs must be a non-empty list of strings")
        seen_ids.add(op_id)
        entry: dict[str, Any] = {"id": op_id.strip(), "inputs": list(inputs), "outputs": list(outputs)}
        entry.update(_extract_metadata(op, idx, required=require_urn_metadata))
        exported_ops.append(entry)

    body = {
        "schema": IO_CONTRACT_SCHEMA,
        "source": source.strip(),
        "version": version.strip(),
        "operations": exported_ops,
        "executed_on_export": False,
        "status": "VALIDATED_DRAFT" if not deployed else "DEPLOYED",
        "deployment_status": "DEPLOYED" if deployed else "NOT_DEPLOYED",
    }
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return {**body, "export_sha256": hashlib.sha256(encoded).hexdigest()}
