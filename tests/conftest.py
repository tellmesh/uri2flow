from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

_DEFAULT_MONOREPO = Path("/home/tom/github/tellmesh/tellmesh")
CHECKOUT_ROOT = Path(__file__).resolve().parents[1]


def _has_uri2flow_fixtures(root: Path) -> bool:
    return (
        (root / "examples" / "15_compact_uri_flow" / "weather.uri.flow.yaml").is_file()
        and (root / "examples" / "22_markpact_weather" / "README.md").is_file()
        and (root / "config" / "flow_defaults.uri.yaml").is_file()
    )


def _hypervisor_root() -> Path:
    env = os.environ.get("HYPERVISOR_REPO_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    if _has_uri2flow_fixtures(CHECKOUT_ROOT):
        return CHECKOUT_ROOT.resolve()
    current = Path(__file__).resolve()
    for base in (Path.cwd(), current.parent, *current.parents):
        for candidate in (
            base,
            base / "tellmesh" / "tellmesh",
            base / "hypervisor",
            base / "wronai" / "hypervisor",
        ):
            resolved = candidate.resolve()
            if _has_uri2flow_fixtures(resolved) and (resolved / "contracts").is_dir():
                return resolved
    if _DEFAULT_MONOREPO.is_dir() and _has_uri2flow_fixtures(_DEFAULT_MONOREPO):
        return _DEFAULT_MONOREPO.resolve()
    return CHECKOUT_ROOT.resolve()


def _tellmesh_root(checkout_root: Path) -> Path:
    for parent in (checkout_root.parent, *checkout_root.parents):
        if (parent / "uri3").is_dir() or (parent / "uri2pact").is_dir():
            return parent
    return checkout_root.parent


HYPERVISOR_ROOT = _hypervisor_root()
if (HYPERVISOR_ROOT / "schemas" / "workflow_graph.schema.json").is_file():
    os.environ.setdefault("HYPERVISOR_REPO_ROOT", str(HYPERVISOR_ROOT))
elif (_DEFAULT_MONOREPO / "schemas" / "workflow_graph.schema.json").is_file():
    os.environ.setdefault("HYPERVISOR_REPO_ROOT", str(_DEFAULT_MONOREPO.resolve()))
TELL_MESH_ROOT = _tellmesh_root(CHECKOUT_ROOT)

for path in (
    TELL_MESH_ROOT / "urigen",
    TELL_MESH_ROOT / "nl2uri",
    TELL_MESH_ROOT / "uri2verify",
    TELL_MESH_ROOT / "uri2run",
    TELL_MESH_ROOT / "uri2ops",
    TELL_MESH_ROOT / "uri2pact",
    TELL_MESH_ROOT / "uri3",
    TELL_MESH_ROOT / "touri",
    TELL_MESH_ROOT / "resource-agent-factory",
    TELL_MESH_ROOT / "resource-agent-hypervisor",
    TELL_MESH_ROOT / "hypervisor",
    HYPERVISOR_ROOT,
    CHECKOUT_ROOT,
):
    if path.is_dir() and str(path) not in sys.path:
        sys.path.insert(0, str(path))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return HYPERVISOR_ROOT
