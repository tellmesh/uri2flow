"""Tests for U2F-01 workflow graph I/O validation and non-executing export."""

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "uri2flow_io_contract", Path(__file__).resolve().parents[1] / "uri2flow" / "io_contract.py"
)
_MOD = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(_MOD)
validate_and_export_graph = _MOD.validate_and_export_graph


def test_valid_draft_exports_without_execution_or_fake_pass():
    res = validate_and_export_graph(
        source="fixture:flow-alpha",
        version="1.0.0",
        operations=[
            {"id": "read_sensor", "inputs": ["sensor_uri"], "outputs": ["reading"]},
            {"id": "log_reading", "inputs": ["reading"], "outputs": ["receipt"]},
        ],
        deployed=False,
    )
    assert res["executed_on_export"] is False
    assert res["status"] == "VALIDATED_DRAFT"
    assert res["deployment_status"] == "NOT_DEPLOYED"
    assert len(res["export_sha256"]) == 64


def test_missing_io_is_rejected():
    with pytest.raises(ValueError, match="inputs"):
        validate_and_export_graph(
            source="fixture:bad",
            version="1.0.0",
            operations=[{"id": "op1", "inputs": [], "outputs": ["out"]}],
        )


def test_full_uri_three_urns_and_runtime_ref_preserved_and_hashed():
    base_op = {"id": "quote", "inputs": ["spec"], "outputs": ["totals"]}
    full_op = {
        **base_op,
        "uri": "proc://fabless/quote/v1",
        "inputs_urn": "urn:fabless:input:spec:v1",
        "logic_urn": "urn:fabless:logic:quote:v1",
        "outputs_urn": "urn:fabless:output:totals:v1",
        "runtimeRef": {"ref": "urn:runtime:python:3.12", "version": "1.0.0"},
    }
    plain = validate_and_export_graph(source="fixture:meta", version="1.0.0", operations=[base_op])
    enriched = validate_and_export_graph(
        source="fixture:meta", version="1.0.0", operations=[full_op], require_urn_metadata=True
    )
    assert enriched["executed_on_export"] is False
    assert enriched["operations"][0] == full_op
    assert enriched["export_sha256"] != plain["export_sha256"]

    digest_ref_op = {**full_op, "runtimeRef": "sha256:" + "a" * 64}
    by_digest = validate_and_export_graph(
        source="fixture:meta", version="1.0.0", operations=[digest_ref_op], require_urn_metadata=True
    )
    assert by_digest["operations"][0]["runtimeRef"] == "sha256:" + "a" * 64
    assert by_digest["export_sha256"] != enriched["export_sha256"]


@pytest.mark.parametrize("missing_key", ["uri", "inputs_urn", "logic_urn", "outputs_urn", "runtimeRef"])
def test_require_urn_metadata_rejects_missing_fields(missing_key):
    op = {
        "id": "quote",
        "inputs": ["spec"],
        "outputs": ["totals"],
        "uri": "proc://fabless/quote/v1",
        "inputs_urn": "urn:fabless:input:spec:v1",
        "logic_urn": "urn:fabless:logic:quote:v1",
        "outputs_urn": "urn:fabless:output:totals:v1",
        "runtimeRef": "urn:runtime:python:3.12",
    }
    del op[missing_key]
    with pytest.raises(ValueError, match=missing_key):
        validate_and_export_graph(
            source="fixture:missing", version="1.0.0", operations=[op], require_urn_metadata=True
        )


@pytest.mark.parametrize(
    "bad_override",
    [
        {"uri": "no-scheme-uri"},
        {"inputs_urn": "not-a-urn"},
        {"logic_urn": "http://wrong-scheme"},
        {"outputs_urn": "urn:"},
        {"runtimeRef": "plain-label"},
        {"runtimeRef": {"ref": "urn:runtime:py"}},
        {"runtimeRef": {"ref": "x", "version": "1", "token": "nope"}},
        {"runtimeRef": 123},
    ],
)
def test_malformed_or_secret_metadata_rejected(bad_override):
    op = {"id": "op1", "inputs": ["in"], "outputs": ["out"], **bad_override}
    with pytest.raises(ValueError):
        validate_and_export_graph(source="fixture:invalid", version="1.0.0", operations=[op])
