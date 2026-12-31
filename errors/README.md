# Error Catalog

`uri2flow` raises `FlowParseError`, `AmbiguousOperationError`, and standard `ValueError` exceptions during flow parsing, resolution, validation, and contract checks.

| Exception / Condition | Where emitted | Cause | Remediation |
| --- | --- | --- | --- |
| `FlowParseError` | `uri2flow/parser.py` | Malformed or invalid compact URI flow YAML input. | Fix flow YAML syntax and required fields before re-running `uri2flow validate`. |
| `AmbiguousOperationError` | `uri2flow/resolver.py` | Ambiguous operation or kind matched during expansion (fail-closed instead of defaulting to `query`). | Specify an unambiguous URI operation or explicit kind/rule. |
| Invalid URI / duplicate step ID | `uri2flow/validator.py` (`ValueError`) | A flow step contains an invalid URI or repeats an existing step ID. | Fix the step URI scheme/format or assign unique step IDs. |
| Forbidden secret field in `runtimeRef` | `uri2flow/io_contract.py` (`ValueError`) | `runtimeRef` contains a disallowed secret-bearing field. | Replace inline secrets with a URN or SHA-256 reference. |
| Invalid `runtimeRef`, `uri`, `source`, `version`, or `operations` contract field | `uri2flow/io_contract.py` (`ValueError`) | Missing or malformed URN/digest/mapping field in an IO contract payload. | Populate required non-empty strings, URNs, and unique operation IDs. |
