"""Workflow graph validation contract with explicit I/O and non-executing export (U2F-01)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, Sequence

IO_CONTRACT_SCHEMA = "tellmesh.uri2flow.io-contract/v1"


def validate_and_export_graph(
    *,
    source: str,
    version: str,
    operations: Sequence[Mapping[str, Any]],
    deployed: bool = False,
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
        exported_ops.append({"id": op_id.strip(), "inputs": list(inputs), "outputs": list(outputs)})

    body = {
        "schema": IO_CONTRACT_SCHEMA,
        "source": source.strip(),
        "version": version.strip(),
        "operations": exported_ops,
        "executed_on_export": False,
        "status": "VALIDATED_DRAFT" if not deployed else "DEPLOYED",
        "deployment_status": "DEPLOYED" if deployed else "NOT_DEPLOYED",
    }
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return {**body, "export_sha256": hashlib.sha256(encoded).hexdigest()}
