"""Dynamic two-node workflow projection from existing Registry manifests (PILOT-2N-02)."""

from __future__ import annotations

import hashlib
import heapq
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .io_contract import (
    _SHA256_RE,
    _URI_RE,
    _URN_RE,
    _check_no_secrets,
    validate_and_export_graph,
)

REGISTRY_PROJECTION_SCHEMA = "tellmesh.uri2flow.registry-projection/v1"
WELLMANIFEST_PROJECTION_SCHEMA = "wellmanifest.registry/projection/v1"
EXPECTED_AUTHORITY = "catalog_only_no_execution_grant"
DEFAULT_PILOT_NODES: tuple[str, ...] = ("nvidia", "heyasa-mini-pc")

_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _require_non_empty_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def _require_sha256(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value.strip()):
        raise ValueError(f"{label} must be a sha256:<64-hex> digest")
    return value.strip()


def _normalize_target_nodes(target_nodes: Sequence[str]) -> tuple[str, ...]:
    if isinstance(target_nodes, (str, bytes)) or not isinstance(target_nodes, Sequence):
        raise ValueError("target_nodes must be a sequence of node names")
    out: list[str] = []
    seen: set[str] = set()
    for idx, raw in enumerate(target_nodes):
        name = _require_non_empty_str(raw, f"target_nodes[{idx}]")
        if name in seen:
            raise ValueError(f"target_nodes contains duplicate node {name!r}")
        seen.add(name)
        out.append(name)
    if len(out) < 2:
        raise ValueError("target_nodes must contain at least 2 unique nodes")
    return tuple(out)


def _normalize_node_assignments(
    node_assignments: Mapping[str, str] | None,
    allowed_nodes: set[str],
) -> dict[str, str]:
    if node_assignments is None:
        return {}
    if not isinstance(node_assignments, Mapping):
        raise ValueError("node_assignments must be a mapping")
    cleaned: dict[str, str] = {}
    for raw_key, raw_node in node_assignments.items():
        key = _require_non_empty_str(raw_key, "node_assignments key")
        node = _require_non_empty_str(raw_node, f"node_assignments[{key!r}]")
        if node not in allowed_nodes:
            raise ValueError(
                f"node_assignments[{key!r}] references unknown target node {node!r}; "
                f"allowed: {sorted(allowed_nodes)}"
            )
        cleaned[key] = node
    return cleaned


def _validate_registry_projection(registry_projection: Mapping[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(registry_projection, Mapping):
        raise ValueError("registry_projection must be a mapping")
    _check_no_secrets(registry_projection)

    schema = registry_projection.get("schema")
    if schema != WELLMANIFEST_PROJECTION_SCHEMA:
        raise ValueError(
            f"registry_projection.schema must be {WELLMANIFEST_PROJECTION_SCHEMA!r}, got {schema!r}"
        )
    authority = registry_projection.get("authority")
    if authority != EXPECTED_AUTHORITY:
        raise ValueError(
            f"registry_projection.authority must be {EXPECTED_AUTHORITY!r}, got {authority!r}"
        )
    if registry_projection.get("grants_execution_authority") is not False:
        raise ValueError("registry_projection.grants_execution_authority must be strictly False")

    _require_non_empty_str(registry_projection.get("projection_id"), "registry_projection.projection_id")
    _require_sha256(registry_projection.get("spec_sha256"), "registry_projection.spec_sha256")

    entries = registry_projection.get("entries")
    if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence) or not entries:
        raise ValueError("registry_projection.entries must be a non-empty list")

    validated: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise ValueError(f"registry_projection.entries[{idx}] must be a mapping")
        for field in ("source_id", "source_kind", "source_path"):
            _require_non_empty_str(entry.get(field), f"registry_projection.entries[{idx}].{field}")
        _require_sha256(
            entry.get("content_sha256"),
            f"registry_projection.entries[{idx}].content_sha256",
        )
        effects = entry.get("effects")
        if (
            isinstance(effects, (str, bytes))
            or not isinstance(effects, Sequence)
            or not effects
            or not all(isinstance(eff, str) and eff.strip() for eff in effects)
        ):
            raise ValueError(
                f"registry_projection.entries[{idx}].effects must be a non-empty list of strings"
            )
        has_uri = isinstance(entry.get("uri"), str) and bool(entry["uri"].strip())
        has_id = isinstance(entry.get("id"), str) and bool(entry["id"].strip())
        if not (has_uri or has_id):
            raise ValueError(
                f"registry_projection.entries[{idx}] must declare non-empty 'uri' or 'id'"
            )
        validated.append(dict(entry))
    return validated


def _step_id_from_ref(ref: str, used: set[str]) -> str:
    base = _SLUG_RE.sub("-", ref).strip("-").lower() or "step"
    candidate = base
    counter = 2
    while candidate in used:
        candidate = f"{base}-{counter}"
        counter += 1
    used.add(candidate)
    return candidate


def _kind_and_operation(effects: Sequence[str]) -> tuple[str, str, bool]:
    normalized = {str(eff).strip().lower() for eff in effects if str(eff).strip()}
    if normalized == {"read"}:
        return "query", "query", False
    return "command", "command", True


def _node_from_entry_metadata(entry: Mapping[str, Any] | None, allowed_nodes: set[str]) -> str | None:
    if not entry:
        return None
    direct = entry.get("node")
    if isinstance(direct, str) and direct.strip() in allowed_nodes:
        return direct.strip()
    tags = entry.get("tags")
    if isinstance(tags, Sequence) and not isinstance(tags, (str, bytes)):
        for tag in tags:
            if isinstance(tag, str) and tag.startswith("node:"):
                candidate = tag[5:].strip()
                if candidate in allowed_nodes:
                    return candidate
    return None


def _validate_and_sort_flow_manifest(
    flow_manifest: Mapping[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(flow_manifest, Mapping):
        raise ValueError("flow_manifest must be a mapping")
    _check_no_secrets(flow_manifest)

    flow_id = _require_non_empty_str(flow_manifest.get("id"), "flow_manifest.id")
    raw_nodes = flow_manifest.get("nodes")
    if isinstance(raw_nodes, (str, bytes)) or not isinstance(raw_nodes, Sequence) or not raw_nodes:
        raise ValueError("flow_manifest.nodes must be a non-empty list")

    by_ref: dict[str, dict[str, Any]] = {}
    deps_by_ref: dict[str, list[str]] = {}
    for idx, node in enumerate(raw_nodes):
        if not isinstance(node, Mapping):
            raise ValueError(f"flow_manifest.nodes[{idx}] must be a mapping")
        ref = _require_non_empty_str(node.get("ref"), f"flow_manifest.nodes[{idx}].ref")
        if ref in by_ref:
            raise ValueError(f"flow_manifest.nodes contains duplicate ref {ref!r}")
        pin = _require_sha256(node.get("pin"), f"flow_manifest.nodes[{idx}].pin")
        raw_deps = node.get("depends_on", [])
        if isinstance(raw_deps, (str, bytes)) or not isinstance(raw_deps, Sequence):
            raise ValueError(f"flow_manifest.nodes[{idx}].depends_on must be a list")
        deps: list[str] = []
        seen_deps: set[str] = set()
        for d_idx, raw_dep in enumerate(raw_deps):
            dep = _require_non_empty_str(
                raw_dep, f"flow_manifest.nodes[{idx}].depends_on[{d_idx}]"
            )
            if dep == ref:
                raise ValueError(f"flow_manifest node {ref!r} cannot depend on itself")
            if dep not in seen_deps:
                seen_deps.add(dep)
                deps.append(dep)
        entry_copy = dict(node)
        entry_copy["ref"] = ref
        entry_copy["pin"] = pin
        entry_copy["depends_on"] = deps
        by_ref[ref] = entry_copy
        deps_by_ref[ref] = deps

    in_degree: dict[str, int] = {ref: 0 for ref in by_ref}
    children: dict[str, list[str]] = {ref: [] for ref in by_ref}
    for ref, deps in deps_by_ref.items():
        for dep in deps:
            if dep not in by_ref:
                raise ValueError(
                    f"flow_manifest node {ref!r} depends_on unknown ref {dep!r}"
                )
            children[dep].append(ref)
            in_degree[ref] += 1

    ready: list[str] = sorted(ref for ref, deg in in_degree.items() if deg == 0)
    heapq.heapify(ready)
    ordered_refs: list[str] = []
    while ready:
        current = heapq.heappop(ready)
        ordered_refs.append(current)
        for nxt in sorted(children[current]):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                heapq.heappush(ready, nxt)

    if len(ordered_refs) != len(by_ref):
        raise ValueError("cycle detected in flow_manifest depends_on graph")

    return flow_id, [by_ref[ref] for ref in ordered_refs]


def project_two_node_flow(
    *,
    registry_projection: Mapping[str, Any],
    flow_manifest: Mapping[str, Any] | None = None,
    target_nodes: Sequence[str] = DEFAULT_PILOT_NODES,
    node_assignments: Mapping[str, str] | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Project a deterministic two-node workflow from existing Registry manifests."""
    entries = _validate_registry_projection(registry_projection)
    nodes_tuple = _normalize_target_nodes(target_nodes)
    allowed_nodes = set(nodes_tuple)
    assignments = _normalize_node_assignments(node_assignments, allowed_nodes)

    if correlation_id is not None:
        corr_id = _require_non_empty_str(correlation_id, "correlation_id")
        if any(ch.isspace() for ch in corr_id):
            raise ValueError("correlation_id must not contain whitespace")
    else:
        corr_id = None

    inputs_payload = {
        "registry_projection": dict(registry_projection),
        "flow_manifest": dict(flow_manifest) if flow_manifest is not None else None,
        "target_nodes": list(nodes_tuple),
        "node_assignments": dict(sorted(assignments.items())),
    }
    inputs_sha256 = _canonical_sha256(inputs_payload)
    if corr_id is None:
        corr_id = f"urn:correlation:pilot-2n:{inputs_sha256[7:23]}"

    entry_index: dict[str, dict[str, Any]] = {}
    for entry in entries:
        for key_field in ("uri", "id", "source_path"):
            val = entry.get(key_field)
            if isinstance(val, str) and val.strip():
                entry_index.setdefault(val.strip(), entry)

    used_ids: set[str] = set()
    projected_nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []

    if flow_manifest is not None:
        flow_id, ordered_flow_nodes = _validate_and_sort_flow_manifest(flow_manifest)
        ref_to_id: dict[str, str] = {}
        for fnode in ordered_flow_nodes:
            ref_to_id[fnode["ref"]] = _step_id_from_ref(fnode["ref"], used_ids)

        for idx, fnode in enumerate(ordered_flow_nodes):
            ref = fnode["ref"]
            step_id = ref_to_id[ref]
            matched_entry = entry_index.get(ref)
            effects = matched_entry["effects"] if matched_entry else ["read"]
            kind, operation, requires_approval = _kind_and_operation(effects)
            uri = (
                matched_entry["uri"].strip()
                if matched_entry and isinstance(matched_entry.get("uri"), str) and matched_entry["uri"].strip()
                else ref
            )
            assigned_node = (
                assignments.get(step_id)
                or assignments.get(ref)
                or _node_from_entry_metadata(matched_entry, allowed_nodes)
                or nodes_tuple[idx % len(nodes_tuple)]
            )
            dep_ids = [ref_to_id[dep_ref] for dep_ref in fnode["depends_on"]]
            node_obj: dict[str, Any] = {
                "id": step_id,
                "uri": uri,
                "ref": ref,
                "operation": operation,
                "kind": kind,
                "target_node": assigned_node,
                "correlation_id": corr_id,
                "pin": fnode["pin"],
                "gate": str(fnode.get("gate") or "evidence-required"),
                "depends_on": dep_ids,
                "lifecycle_state": "SELECTED",
            }
            if requires_approval:
                node_obj["requires_approval"] = True
            projected_nodes.append(node_obj)
            for dep_id in dep_ids:
                edges.append({"from": dep_id, "to": step_id, "type": "depends_on"})
    else:
        flow_id = None
        sorted_entries = sorted(
            entries,
            key=lambda e: (
                str(e.get("id") or e.get("uri") or ""),
                str(e.get("uri") or e.get("id") or ""),
                str(e["source_path"]),
            ),
        )
        for idx, entry in enumerate(sorted_entries):
            ref = str(entry.get("uri") or entry.get("id")).strip()
            step_key = str(entry.get("id") or ref).strip()
            step_id = _step_id_from_ref(step_key, used_ids)
            kind, operation, requires_approval = _kind_and_operation(entry["effects"])
            assigned_node = (
                assignments.get(step_id)
                or assignments.get(step_key)
                or assignments.get(ref)
                or _node_from_entry_metadata(entry, allowed_nodes)
                or nodes_tuple[idx % len(nodes_tuple)]
            )
            node_obj = {
                "id": step_id,
                "uri": ref,
                "ref": ref,
                "operation": operation,
                "kind": kind,
                "target_node": assigned_node,
                "correlation_id": corr_id,
                "pin": entry["content_sha256"].strip(),
                "gate": "evidence-required",
                "depends_on": [],
                "lifecycle_state": "SELECTED",
            }
            if requires_approval:
                node_obj["requires_approval"] = True
            projected_nodes.append(node_obj)

    body: dict[str, Any] = {
        "schema": REGISTRY_PROJECTION_SCHEMA,
        "authority": EXPECTED_AUTHORITY,
        "grants_execution_authority": False,
        "executed_on_projection": False,
        "production_gate": "HOLD",
        "correlation_id": corr_id,
        "inputs_sha256": inputs_sha256,
        "target_nodes": list(nodes_tuple),
        "registry_sources": {
            "projection_id": registry_projection["projection_id"],
            "spec_sha256": registry_projection["spec_sha256"],
            "source_dsl": registry_projection.get("source_dsl"),
            "target_schema": registry_projection.get("target_schema"),
            "flow_id": flow_id,
            "entry_count": len(entries),
        },
        "graph": {
            "id": f"pilot-2n-{flow_id}" if flow_id else f"pilot-2n-{registry_projection['projection_id'].lower()}",
            "version": 1,
            "kind": "workflow",
            "nodes": projected_nodes,
            "edges": edges,
        },
    }
    projection_sha256 = _canonical_sha256(body)
    return {**body, "projection_sha256": projection_sha256}


def load_and_project_two_node_flow(
    *,
    registry_projection_path: str | Path,
    flow_manifest_path: str | Path | None = None,
    target_nodes: Sequence[str] = DEFAULT_PILOT_NODES,
    node_assignments: Mapping[str, str] | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Load JSON manifests from disk and produce a deterministic two-node projection."""
    reg_path = Path(registry_projection_path)
    registry_projection = json.loads(reg_path.read_text(encoding="utf-8"))
    flow_manifest = (
        json.loads(Path(flow_manifest_path).read_text(encoding="utf-8"))
        if flow_manifest_path is not None
        else None
    )
    return project_two_node_flow(
        registry_projection=registry_projection,
        flow_manifest=flow_manifest,
        target_nodes=target_nodes,
        node_assignments=node_assignments,
        correlation_id=correlation_id,
    )


def project_to_io_contract(
    projected: Mapping[str, Any],
    *,
    version: str = "1",
) -> dict[str, Any]:
    """Export a projected two-node workflow as a non-executing io-contract/v1 envelope."""
    if not isinstance(projected, Mapping):
        raise ValueError("projected must be a mapping")
    graph = projected.get("graph")
    sources = projected.get("registry_sources")
    if not isinstance(graph, Mapping) or not isinstance(sources, Mapping):
        raise ValueError("projected must include 'graph' and 'registry_sources' mappings")
    nodes = graph.get("nodes")
    if isinstance(nodes, (str, bytes)) or not isinstance(nodes, Sequence) or not nodes:
        raise ValueError("projected.graph.nodes must be a non-empty list")

    operations: list[dict[str, Any]] = []
    for idx, node in enumerate(nodes):
        if not isinstance(node, Mapping):
            raise ValueError(f"projected.graph.nodes[{idx}] must be a mapping")
        node_id = _require_non_empty_str(node.get("id"), f"projected.graph.nodes[{idx}].id")
        deps = list(node.get("depends_on") or [])
        op: dict[str, Any] = {
            "id": node_id,
            "inputs": [f"dep:{dep}" for dep in deps] if deps else [f"input:{node_id}"],
            "outputs": [f"output:{node_id}"],
            "runtimeRef": node.get("pin"),
        }
        uri = node.get("uri")
        if isinstance(uri, str) and _URI_RE.fullmatch(uri.strip()):
            op["uri"] = uri.strip()
        ref = node.get("ref")
        if isinstance(ref, str) and _URN_RE.fullmatch(ref.strip()):
            op["logic_urn"] = ref.strip()
        operations.append(op)

    source_name = str(sources.get("projection_id") or graph.get("id") or "registry-projection")
    return validate_and_export_graph(
        source=source_name,
        version=version,
        operations=operations,
        deployed=False,
    )
