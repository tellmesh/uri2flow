"""Tests for uri2flow defaults loaded from config/flow_defaults.uri.yaml."""

from pathlib import Path

import pytest

from uri2flow import AmbiguousOperationError, expand_flow
from uri2flow.resolver import (
    _find_repo_root,
    clear_defaults_cache,
    default_operation_for_uri,
)


def setup_function() -> None:
    clear_defaults_cache()


def test_pattern_match_hypervisor_run():
    defaults = default_operation_for_uri("hypervisor://local/weather-agent/run")
    assert defaults.operation == "run"
    assert defaults.kind == "command"
    assert defaults.requires_approval is True


def test_pattern_match_hypervisor_restart():
    defaults = default_operation_for_uri("hypervisor://local/weather-agent/restart")
    assert defaults.operation == "restart"
    assert defaults.requires_approval is True


def test_pattern_match_browser_open():
    defaults = default_operation_for_uri("browser://chrome/page/open")
    assert defaults.operation == "open"
    assert defaults.kind == "command"


def test_pattern_match_dom_extract():
    defaults = default_operation_for_uri("dom://chrome/active/body")
    assert defaults.operation == "extract_dom"
    assert defaults.kind == "query"


def test_pattern_match_screen_observe():
    defaults = default_operation_for_uri("screen://chrome/active")
    assert defaults.operation == "observe"
    assert defaults.kind == "query"


def test_specific_screen_frame_pattern_not_shadowed_and_no_duplicates(monkeypatch):
    import yaml

    monkeypatch.delenv("HYPERVISOR_REPO_ROOT", raising=False)
    clear_defaults_cache()
    cfg_path = Path(__file__).resolve().parents[1] / "config" / "flow_defaults.uri.yaml"
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    patterns = [item["match"] for item in data["spec"]["patterns"]]
    assert len(patterns) == len(set(patterns)), f"Duplicate pattern(s): {patterns}"

    frame = default_operation_for_uri("screen://local/monitor/0/query/frame")
    assert frame.operation == "read"
    assert frame.kind == "query"
    assert frame.requires_approval is False


def test_pattern_match_input_type():
    defaults = default_operation_for_uri("input://keyboard/main")
    assert defaults.operation == "type"
    assert defaults.kind == "command"
    assert defaults.requires_approval is True


def test_scheme_default_for_http():
    defaults = default_operation_for_uri("http://localhost:8101/health")
    assert defaults.operation == "read"
    assert defaults.kind == "query"


def test_unknown_scheme_fails_closed_instead_of_defaulting_to_query():
    with pytest.raises(AmbiguousOperationError, match="Ambiguous operation type"):
        default_operation_for_uri("custom://resource/action")
    with pytest.raises(AmbiguousOperationError, match="order-create"):
        default_operation_for_uri("proc://fabless/prototype/order-create/v1")


def test_unambiguous_query_and_command_path_segments_resolve():
    cmd = default_operation_for_uri("proc://fabless/prototype/command/order-create")
    assert cmd.operation == "command"
    assert cmd.kind == "command"
    assert cmd.requires_approval is True

    qry = default_operation_for_uri("proc://fabless/prototype/query/catalog")
    assert qry.operation == "query"
    assert qry.kind == "query"
    assert qry.requires_approval is False

    with pytest.raises(AmbiguousOperationError):
        default_operation_for_uri("proc://fabless/prototype/query/command/ambiguous")


def test_expand_flow_rejects_ambiguous_create_order_before_graph_output():
    for bad_step in (
        {"id": "create_order", "uri": "proc://fabless/prototype/order-create/v1"},
        {"id": "create_order", "uri": "proc://fabless/prototype/order-create/v1", "operation": "create_order"},
        {"id": "create_order", "uri": "proc://fabless/prototype/order-create/v1", "kind": "command"},
        {"id": "create_order", "uri": "proc://fabless/prototype/order-create/v1", "operation": "create_order", "kind": "unknown"},
    ):
        with pytest.raises(AmbiguousOperationError):
            expand_flow({"flow": {"id": "ambiguous-order"}, "do": [bad_step]})


def test_expand_flow_accepts_explicit_command_classification():
    graph = expand_flow({
        "flow": {"id": "explicit-order"},
        "do": [{
            "id": "create_order",
            "uri": "proc://fabless/prototype/order-create/v1",
            "operation": "order.create",
            "kind": "command",
        }],
    })
    node, = graph["graph"]["nodes"]
    assert node["operation"] == "order.create"
    assert node["kind"] == "command"


def test_loads_repo_flow_defaults_independent_of_cwd(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("HYPERVISOR_REPO_ROOT", raising=False)
    monkeypatch.chdir(tmp_path)
    clear_defaults_cache()
    repo_root = _find_repo_root()
    expected_root = Path(__file__).resolve().parents[1]
    assert repo_root == expected_root
    assert (repo_root / "config" / "flow_defaults.uri.yaml").is_file()
    defaults = default_operation_for_uri("http://localhost:8101/health")
    assert defaults.operation == "read"
    assert defaults.kind == "query"
    assert defaults.requires_approval is False
    with pytest.raises(AmbiguousOperationError):
        default_operation_for_uri("custom://resource/action")
