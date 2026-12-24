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
