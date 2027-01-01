from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .expander import dump_yaml, expand_flow
from .parser import load_flow
from .registry_projection import DEFAULT_PILOT_NODES, load_and_project_two_node_flow
from .validator import validate_flow


def cmd_validate(args: argparse.Namespace) -> int:
    warnings = validate_flow(args.path)
    payload = {"ok": True, "warnings": warnings}
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else dump_yaml(payload))
    return 0


def cmd_expand(args: argparse.Namespace) -> int:
    graph = expand_flow(args.path)
    output = json.dumps(graph, ensure_ascii=False, indent=2) if args.json else dump_yaml(graph)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(output, encoding="utf-8")
    else:
        print(output)
    return 0


def cmd_print(args: argparse.Namespace) -> int:
    flow = load_flow(args.path)
    print(dump_yaml(flow.to_dict()))
    return 0


def cmd_project_registry(args: argparse.Namespace) -> int:
    target_nodes = (
        [item.strip() for item in args.nodes.split(",") if item.strip()]
        if args.nodes
        else list(DEFAULT_PILOT_NODES)
    )
    projected = load_and_project_two_node_flow(
        registry_projection_path=args.registry_projection,
        flow_manifest_path=args.flow,
        target_nodes=target_nodes,
        correlation_id=args.correlation_id,
    )
    output = json.dumps(projected, ensure_ascii=False, indent=2) if args.json else dump_yaml(projected)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(output, encoding="utf-8")
    else:
        print(output)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="uri2flow", description="Compile compact URI flow YAML into workflow graph YAML")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("validate", help="validate compact *.uri.flow.yaml")
    p.add_argument(
        "path",
        help="Flow file or markpact://path/to/README.md[#flow.id]",
    )
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("expand", help="expand compact flow into full workflow graph")
    p.add_argument(
        "path",
        help="Flow file or markpact://path/to/README.md[#flow.id]",
    )
    p.add_argument("--out")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_expand)

    p = sub.add_parser("print", help="normalize and print compact flow")
    p.add_argument(
        "path",
        help="Flow file or markpact://path/to/README.md[#flow.id]",
    )
    p.set_defaults(func=cmd_print)

    p = sub.add_parser(
        "project-registry",
        help="project a deterministic two-node flow from existing Registry manifests",
    )
    p.add_argument("registry_projection", help="Path to wellmanifest.registry/projection/v1 JSON")
    p.add_argument("--flow", help="Optional path to cotutorial/registry flows/*.json manifest")
    p.add_argument(
        "--nodes",
        default=",".join(DEFAULT_PILOT_NODES),
        help="Comma-separated target node names (default: nvidia,heyasa-mini-pc)",
    )
    p.add_argument("--correlation-id", help="Optional explicit shared correlation ID")
    p.add_argument("--out", help="Write projected workflow to file")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_project_registry)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
