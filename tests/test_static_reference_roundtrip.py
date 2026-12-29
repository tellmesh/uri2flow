"""Check transport of static fixture references, without resolving an operation."""
import json

from uri2flow.cli import main
from uri2flow.io_contract import validate_and_export_graph


def test_markpact_reference_roundtrip(tmp_path, capsys):
    step = {
        "id": "total",
        "uri": "https://example.invalid/process/product-total/v2",
        "operation": "resolve",
        "with": {
            "input": "urn:example:uri2flow:schema:product-lines:v1",
            "action": "urn:example:uri2flow:logic:product-total:policy-v1",
            "output": "urn:example:uri2flow:schema:money:v1",
            "runtimeRef": "urn:example:runtime:policy-static:v1",
        },
    }
    source = {"flow": {"id": "products"}, "do": [step]}
    path = tmp_path / "sample.md"
    path.write_text("```yaml markpact:flow\n" + json.dumps(source) + "\n```\n", encoding="utf-8")
    assert main(["expand", f"markpact://{path}#products", "--json"]) == 0
    node, = json.loads(capsys.readouterr().out)["graph"]["nodes"]
    assert (node["id"], node["uri"], node["operation"]) == (step["id"], step["uri"], "resolve")
    assert node["payload"] == step["with"]
    refs = node["payload"]
    export = validate_and_export_graph(
        source="fixture:products", version="2",
        operations=[{"id": node["id"], "inputs": [refs["input"]], "outputs": [refs["output"]]}],
    )
    assert export["executed_on_export"] is False
    assert export["operations"] == [{
        "id": "total", "inputs": [step["with"]["input"]], "outputs": [step["with"]["output"]]
    }]
