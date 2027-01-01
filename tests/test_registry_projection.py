"""Isolated tests for dynamic two-node Registry projection (PILOT-2N-02, PLF-44698)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from uri2flow import (
    REGISTRY_PROJECTION_SCHEMA,
    load_and_project_two_node_flow,
    project_to_io_contract,
    project_two_node_flow,
)
from uri2flow.cli import main

DIGEST_A = "sha256:" + "a" * 64
DIGEST_B = "sha256:" + "b" * 64
DIGEST_C = "sha256:" + "c" * 64
DIGEST_SPEC = "sha256:" + "1" * 64


def _sample_registry_projection() -> dict:
    return {
        "schema": "wellmanifest.registry/projection/v1",
        "projection_id": "PILOT_CATALOG_V1",
        "target_schema": "wellmanifest.scope/service-catalog/v1",
        "authority": "catalog_only_no_execution_grant",
        "grants_execution_authority": False,
        "source_dsl": "ecosystem.registry.policy",
        "spec_sha256": DIGEST_SPEC,
        "generated_by": "wellmanifest-registry/0.1.0",
        "ttl": None,
        "entry_count": 2,
        "entries": [
            {
                "id": "svc-observe",
                "uri": "service://example.test/pilot/observe",
                "source_id": "PILOT_SVC",
                "source_kind": "soa-service",
                "source_path": "fixtures/observe.json",
                "content_sha256": DIGEST_A,
                "effects": ["read"],
            },
            {
                "id": "svc-dispatch",
                "uri": "service://example.test/pilot/dispatch",
                "source_id": "PILOT_SVC",
                "source_kind": "soa-service",
                "source_path": "fixtures/dispatch.json",
                "content_sha256": DIGEST_B,
                "effects": ["write"],
            },
        ],
    }


def _sample_flow_manifest() -> dict:
    return {
        "id": "pilot-sync",
        "nodes": [
            {
                "ref": "urn:cotutorial:pilot:verify",
                "pin": DIGEST_B,
                "gate": "evidence-required",
                "depends_on": ["urn:cotutorial:pilot:integrity"],
            },
            {
                "ref": "urn:cotutorial:pilot:integrity",
                "pin": DIGEST_A,
                "gate": "evidence-required",
                "depends_on": [],
            },
        ],
    }


def test_project_two_node_flow_is_deterministic_and_uses_both_nodes() -> None:
    reg = _sample_registry_projection()
    flow = _sample_flow_manifest()

    first = project_two_node_flow(registry_projection=reg, flow_manifest=flow)
    second = project_two_node_flow(registry_projection=reg, flow_manifest=flow)

    assert first == second
    assert first["schema"] == REGISTRY_PROJECTION_SCHEMA
    assert first["authority"] == "catalog_only_no_execution_grant"
    assert first["grants_execution_authority"] is False
    assert first["executed_on_projection"] is False
    assert first["production_gate"] == "HOLD"
    assert first["target_nodes"] == ["nvidia", "heyasa-mini-pc"]
    assert first["correlation_id"].startswith("urn:correlation:pilot-2n:")
    assert first["inputs_sha256"].startswith("sha256:")
    assert first["projection_sha256"].startswith("sha256:")

    nodes = first["graph"]["nodes"]
    assert [n["ref"] for n in nodes] == [
        "urn:cotutorial:pilot:integrity",
        "urn:cotutorial:pilot:verify",
    ]
    assert {n["target_node"] for n in nodes} == {"nvidia", "heyasa-mini-pc"}
    assert all(n["correlation_id"] == first["correlation_id"] for n in nodes)
    assert all(n["lifecycle_state"] == "SELECTED" for n in nodes)
    assert nodes[1]["depends_on"] == [nodes[0]["id"]]
    assert first["graph"]["edges"] == [
        {"from": nodes[0]["id"], "to": nodes[1]["id"], "type": "depends_on"}
    ]


def test_project_without_flow_manifest_maps_effects_and_node_metadata() -> None:
    reg = _sample_registry_projection()
    reg["entries"][0]["tags"] = ["node:heyasa-mini-pc"]
    reg["entries"][1]["tags"] = ["node:nvidia"]

    projected = project_two_node_flow(registry_projection=reg)
    nodes = projected["graph"]["nodes"]
    by_uri = {n["uri"]: n for n in nodes}

    assert by_uri["service://example.test/pilot/observe"]["kind"] == "query"
    assert by_uri["service://example.test/pilot/observe"]["target_node"] == "heyasa-mini-pc"
    assert "requires_approval" not in by_uri["service://example.test/pilot/observe"]

    assert by_uri["service://example.test/pilot/dispatch"]["kind"] == "command"
    assert by_uri["service://example.test/pilot/dispatch"]["target_node"] == "nvidia"
    assert by_uri["service://example.test/pilot/dispatch"]["requires_approval"] is True


def test_digest_changes_when_pin_or_content_sha_changes() -> None:
    base = project_two_node_flow(
        registry_projection=_sample_registry_projection(),
        flow_manifest=_sample_flow_manifest(),
    )

    reg_changed = _sample_registry_projection()
    reg_changed["entries"][0]["content_sha256"] = DIGEST_C
    after_reg = project_two_node_flow(
        registry_projection=reg_changed,
        flow_manifest=_sample_flow_manifest(),
    )
    assert after_reg["inputs_sha256"] != base["inputs_sha256"]
    assert after_reg["projection_sha256"] != base["projection_sha256"]

    flow_changed = _sample_flow_manifest()
    flow_changed["nodes"][0]["pin"] = DIGEST_C
    after_flow = project_two_node_flow(
        registry_projection=_sample_registry_projection(),
        flow_manifest=flow_changed,
    )
    assert after_flow["inputs_sha256"] != base["inputs_sha256"]
    assert after_flow["projection_sha256"] != base["projection_sha256"]


def test_explicit_correlation_id_and_node_assignments() -> None:
    projected = project_two_node_flow(
        registry_projection=_sample_registry_projection(),
        flow_manifest=_sample_flow_manifest(),
        node_assignments={
            "urn:cotutorial:pilot:integrity": "heyasa-mini-pc",
            "urn:cotutorial:pilot:verify": "nvidia",
        },
        correlation_id="urn:correlation:custom:pilot-42",
    )
    assert projected["correlation_id"] == "urn:correlation:custom:pilot-42"
    by_ref = {n["ref"]: n for n in projected["graph"]["nodes"]}
    assert by_ref["urn:cotutorial:pilot:integrity"]["target_node"] == "heyasa-mini-pc"
    assert by_ref["urn:cotutorial:pilot:verify"]["target_node"] == "nvidia"


@pytest.mark.parametrize(
    "mutator,match",
    [
        (lambda r, f: r.__setitem__("grants_execution_authority", True), "grants_execution_authority"),
        (lambda r, f: r.__setitem__("authority", "admin"), "authority"),
        (lambda r, f: r["entries"][0].__setitem__("content_sha256", "bad"), "content_sha256"),
        (lambda r, f: f["nodes"][0].__setitem__("pin", "bad"), "pin"),
        (lambda r, f: f["nodes"][0].__setitem__("depends_on", ["urn:missing"]), "unknown ref"),
        (lambda r, f: r.__setitem__("token", "nope"), "forbidden secret"),
    ],
)
def test_fail_closed_validation(mutator, match: str) -> None:
    reg = copy.deepcopy(_sample_registry_projection())
    flow = copy.deepcopy(_sample_flow_manifest())
    mutator(reg, flow)
    with pytest.raises(ValueError, match=match):
        project_two_node_flow(registry_projection=reg, flow_manifest=flow)


def test_cycle_and_node_errors() -> None:
    reg = _sample_registry_projection()
    cyclic = {
        "id": "cyclic",
        "nodes": [
            {"ref": "urn:a", "pin": DIGEST_A, "depends_on": ["urn:b"]},
            {"ref": "urn:b", "pin": DIGEST_B, "depends_on": ["urn:a"]},
        ],
    }
    with pytest.raises(ValueError, match="cycle"):
        project_two_node_flow(registry_projection=reg, flow_manifest=cyclic)

    with pytest.raises(ValueError, match="at least 2"):
        project_two_node_flow(registry_projection=reg, target_nodes=["nvidia"])

    with pytest.raises(ValueError, match="unknown target node"):
        project_two_node_flow(
            registry_projection=reg,
            flow_manifest=_sample_flow_manifest(),
            node_assignments={"urn:cotutorial:pilot:integrity": "ghost-node"},
        )


def test_project_to_io_contract_is_non_executing() -> None:
    projected = project_two_node_flow(
        registry_projection=_sample_registry_projection(),
        flow_manifest=_sample_flow_manifest(),
    )
    exported = project_to_io_contract(projected, version="2")
    assert exported["schema"] == "tellmesh.uri2flow.io-contract/v1"
    assert exported["executed_on_export"] is False
    assert exported["deployment_status"] == "NOT_DEPLOYED"
    assert exported["status"] == "VALIDATED_DRAFT"
    assert len(exported["export_sha256"]) == 64
    assert all(op["logic_urn"].startswith("urn:") for op in exported["operations"])


def test_cli_project_registry_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    reg_path = tmp_path / "reg.json"
    flow_path = tmp_path / "flow.json"
    reg_path.write_text(json.dumps(_sample_registry_projection()), encoding="utf-8")
    flow_path.write_text(json.dumps(_sample_flow_manifest()), encoding="utf-8")

    rc = main(["project-registry", str(reg_path), "--flow", str(flow_path), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == REGISTRY_PROJECTION_SCHEMA
    assert payload["production_gate"] == "HOLD"
    assert len(payload["graph"]["nodes"]) == 2


def test_registry_flow_04_and_soa_envelope_contract_parity(tmp_path: Path) -> None:
    """Self-contained parity check matching wellmanifest/registry SOA_CATALOG_V1 and Registry Flow 0.4."""
    reg_payload = {
        "schema": "wellmanifest.registry/projection/v1",
        "projection_id": "SOA_CATALOG_V1",
        "target_schema": "wellmanifest.scope/service-catalog/v1",
        "authority": "catalog_only_no_execution_grant",
        "grants_execution_authority": False,
        "source_dsl": "ecosystem.registry.policy",
        "spec_sha256": "sha256:47e811db84091ff4da0021f2c37f40e6cb63defaf29181ccb47b1eddd2f2eb43",
        "generated_by": "wellmanifest-registry/0.1.0",
        "ttl": None,
        "entry_count": 1,
        "entries": [
            {
                "id": "control-panel",
                "name": "Control Panel",
                "uri": "service://subactor.com/subactor/platform/prod/control",
                "scope_uri": "service://subactor.com/subactor/platform/prod/control",
                "endpoint_url": "https://control.subactor.com/health",
                "health_path": "/health",
                "environment": "production",
                "credential_mode": "ref",
                "credential_refs": ["mtls:vault:subactor-control-mtls"],
                "source_id": "SOA_SERVICES",
                "source_kind": "soa-service",
                "source_path": "fixtures/soa/service-health.json",
                "content_sha256": "sha256:f5bb65e882bbced33372f7422720fffff8f766ead835b3b68c7ab99230fb22ae",
                "effects": ["read"],
            }
        ],
    }
    flow_payload = {
        "id": "tickets",
        "nodes": [
            {
                "ref": "urn:cotutorial:atlas:integrity",
                "pin": "sha256:54f59e94080050119da8627efddf0a28bf1ac62a62fb24c4a8c4d9d956c8f8dc",
                "gate": "evidence-required",
                "depends_on": [],
            },
            {
                "ref": "urn:cotutorial:atlas:inventory",
                "pin": "sha256:15d4a8223ce59c872bf81dd1ae0a187cd1b39c27ed6c00daff116928e4cccd7f",
                "gate": "evidence-required",
                "depends_on": ["urn:cotutorial:atlas:integrity"],
            },
            {
                "ref": "urn:cotutorial:atlas:history",
                "pin": "sha256:55b5dd39844126dc994b69d35aaeb2322205d97ef006dc99767c560a32d9341f",
                "gate": "evidence-required",
                "depends_on": ["urn:cotutorial:atlas:inventory"],
            },
            {
                "ref": "urn:cotutorial:atlas:ticket-reconciliation",
                "pin": "sha256:f1c16cb460d8c0a0775d0b3852c1b6618f5a77eeb55fb4181c6959d31618ed4a",
                "gate": "evidence-required",
                "depends_on": ["urn:cotutorial:atlas:history"],
            },
            {
                "ref": "urn:cotutorial:atlas:result-gaps",
                "pin": "sha256:02c5e48c8f3f479597409fa164555be6cf9fdb726bbd1494dbe39341c43c1c2b",
                "gate": "evidence-required",
                "depends_on": ["urn:cotutorial:atlas:ticket-reconciliation"],
            },
        ],
    }
    reg_path = tmp_path / "soa-services.json"
    flow_path = tmp_path / "tickets.json"
    reg_path.write_text(json.dumps(reg_payload), encoding="utf-8")
    flow_path.write_text(json.dumps(flow_payload), encoding="utf-8")

    projected = load_and_project_two_node_flow(
        registry_projection_path=reg_path,
        flow_manifest_path=flow_path,
    )
    assert projected["grants_execution_authority"] is False
    assert projected["production_gate"] == "HOLD"
    assert projected["registry_sources"]["flow_id"] == "tickets"
    assert len(projected["graph"]["nodes"]) == 5
    assert [n["ref"] for n in projected["graph"]["nodes"]] == [
        "urn:cotutorial:atlas:integrity",
        "urn:cotutorial:atlas:inventory",
        "urn:cotutorial:atlas:history",
        "urn:cotutorial:atlas:ticket-reconciliation",
        "urn:cotutorial:atlas:result-gaps",
    ]
    assert {n["target_node"] for n in projected["graph"]["nodes"]} == {"nvidia", "heyasa-mini-pc"}
    exported = project_to_io_contract(projected)
    assert exported["executed_on_export"] is False
