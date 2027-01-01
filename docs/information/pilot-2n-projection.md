---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "pilot-2n-projection",
  "kind": "information",
  "version": 1,
  "title": "Dynamiczna projekcja przepływu 2 węzłów z manifestów Registry (PILOT-2N-02, PLF-44698)",
  "status": "draft",
  "owner": "tellmesh/uri2flow",
  "scope": "repository",
  "created": "2027-01-01",
  "updated": "2027-01-01",
  "review_after": "2027-02-01",
  "source_revision": "48efc37ae41ea27f961212f03cab30f1dc16d1df",
  "affected_repositories": [
    "tellmesh/uri2flow",
    "wellmanifest/registry",
    "cotutorial/registry"
  ],
  "evidence": [
    "https://github.com/tellmesh/uri2flow/issues/9",
    "https://github.com/uritime/urireactor/pull/195"
  ]
}
---

# Informacja: Dynamiczna projekcja przepływu 2 węzłów z manifestów Registry (`PLF-44698`)

<!-- docs:section purpose -->
## Cel

Udostępnienie deterministycznej, wyłącznie katalogowej (`catalog_only_no_execution_grant`) projekcji przepływu dwóch węzłów (`nvidia` ↔ `heyasa-mini-pc`) w `tellmesh/uri2flow` bezpośrednio z istniejących manifestów `wellmanifest/registry` (`wellmanifest.registry/projection/v1`) oraz `cotutorial/registry` (`flows/*.json`, Registry Flow 0.4), bez tworzenia nowego rejestru.

Powiązany ticket: `PLF-44698` (`PILOT-2N-02`, [tellmesh/uri2flow#9](https://github.com/tellmesh/uri2flow/issues/9)), zależny od kontraktu `PLF-44696` ([uritime/urireactor#195](https://github.com/uritime/urireactor/pull/195)).

<!-- docs:section scope -->
## Zakres

- Moduł `uri2flow/registry_projection.py` (`project_two_node_flow`, `load_and_project_two_node_flow`, `project_to_io_contract`).
- Subkomenda CLI `uri2flow project-registry <registry_projection.json> [--flow <flow.json>] [--nodes nvidia,heyasa-mini-pc] [--correlation-id <id>] [--out <path>] [--json]`.
- Testy jednostkowe, fail-closed, CLI i test parzystości na lokalnych manifestach sąsiednich repozytoriów w `tests/test_registry_projection.py`.
- Zero operacji sieciowych i zero uruchomień na węźle `heyasa-mini-pc`.

<!-- docs:section evidence -->
## Dowody

- `wellmanifest/registry/schemas/registry-projection.schema.json` oraz `examples/generated/soa-services.json` (`schema: wellmanifest.registry/projection/v1`, `authority: catalog_only_no_execution_grant`, `grants_execution_authority: false`).
- `cotutorial/registry/packages/registry-flow/flows/tickets.json` (graf 5 kroków z `ref`, `pin`, `gate`, `depends_on`).
- Kontrakt `tellmesh.uri2flow.io-contract/v1` (`uri2flow/io_contract.py`, funkcja `validate_and_export_graph` z `executed_on_export=False` i kontrolą sekretów `_check_no_secrets`).
- Testy lokalne `python3 -m pytest -v` (w tym fikstury izolowane oraz opcjonalny test odczytu rzeczywistych manifestów sąsiednich repozytoriów).

<!-- docs:section content -->
## Treść

### 1. Zasady projekcji fail-closed

1. Projekcja akceptuje wyłącznie kopertę `wellmanifest.registry/projection/v1` z `authority == "catalog_only_no_execution_grant"` i `grants_execution_authority is False` (brak jakiegokolwiek nadania uprawnień wykonania).
2. Reużywa `_check_no_secrets` z `uri2flow/io_contract.py` i odrzuca klucze sekretów w wejściach.
3. Wymaga co najmniej dwóch unikalnych węzłów docelowych (domyślnie `("nvidia", "heyasa-mini-pc")`), poprawnych skrótów `sha256:<64-hex>` dla `spec_sha256`, `content_sha256` oraz `pin`.
4. Jeśli podano `flow_manifest`, kolejność kroków wyznacza deterministyczne sortowanie topologiczne Kahna; nieznane referencje `depends_on`, duplikaty `ref` i cykle kończą się błędem `ValueError`.
5. Przypisanie `target_node` odbywa się w kolejności: jawny `node_assignments`, metadane wpisu (`node` lub tag `node:<nazwa>`), następnie deterministyczne przeplatanie po `target_nodes`. Każdy krok otrzymuje stan `lifecycle_state: "SELECTED"`.

### 2. Deterministyczne skróty i wspólne `correlation_id`

- `inputs_sha256`: `sha256:<hex>` z kanonicznego JSON wejść (`registry_projection`, `flow_manifest`, `target_nodes`, `node_assignments`).
- `correlation_id`: jawnie przekazany identyfikator albo deterministyczny `urn:correlation:pilot-2n:<inputs_sha256[7:23]>` współdzielony przez wszystkie węzły grafu.
- `projection_sha256`: `sha256:<hex>` z kanonicznego JSON wyniku projekcji (bez pola `projection_sha256`).
- Eksport `project_to_io_contract` zwraca `tellmesh.uri2flow.io-contract/v1` z `executed_on_export: false` i `deployment_status: "NOT_DEPLOYED"`.

<!-- docs:section limitations -->
## Ograniczenia

- Projekcja nie wykonuje operacji, nie wysyła komunikatów na `URI Bus`, nie zapisuje do `URTLog` i nie uruchamia `URI Reactor`.
- Testy parzystości w repozytorium działają wyłącznie na wbudowanych, samowystarczalnych fiksturach odpowiadających schematom `wellmanifest/registry` (`SOA_CATALOG_V1`) i `cotutorial/registry` (`flows/tickets.json`), bez zależności od zewnętrznych ścieżek hosta.
- Bramki pozostają bez zmian: `production_gate: HOLD`, `wellmanifest_conformance: INCOMPLETE`, `distributed_services: UNKNOWN`, `authority: false`.
- Wcześniejsze ustalenia repozytorium (`DOCS_ADOPTION` — brak `.governance/docs.json`, brak `.governance/manifest.lock.json`) wykraczają poza zakres tego ticketu.

<!-- docs:section next_actions -->
## Następne kroki

1. Zweryfikować i scalić niniejszy PR w `tellmesh/uri2flow` przez niezależnego Validatora (`onedev/local-verify`).
2. Przejść do `PLF-44699` (`PILOT-2N-03`, `uritime/uribus`), którego obie zależności (`PLF-44697` i `PLF-44698`) będą spełnione.
3. Pozostawić `PLF-44701` (`PILOT-2N-05`, bramka `h3`) wstrzymany do ukończenia `02–04` i przywrócenia łączności `heyasa-mini-pc`.
