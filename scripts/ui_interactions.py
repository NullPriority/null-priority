"""Validate the UI registry and emit a review table or a machine-readable discovery report."""
from __future__ import annotations

import argparse
import ast
import inspect
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

if __package__:
    from .tooling_io import read_json
else:
    import sys as _sys
    _scripts_dir = str(Path(__file__).resolve().parent)
    if _scripts_dir not in _sys.path:
        _sys.path.insert(0, _scripts_dir)
    from tooling_io import read_json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def load(path):
    return read_json(ROOT / path)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def check_owner(owner):
    path, symbol = owner.split("#")
    require(re.search(rf"\b{re.escape(symbol)}\b", read(path)), owner)


def form_controls():
    tree = ast.parse(read("quorune/choice_forms.py"))
    values = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            values.extend(v for k, v in zip(node.keys, node.values)
                          if isinstance(k, ast.Constant) and k.value == "control")
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    if target.slice.value == "control":
                        values.append(node.value)
    return {item.value for value in values
            for item in ([value.body, value.orelse] if isinstance(value, ast.IfExp) else [value])
            if isinstance(item, ast.Constant) and isinstance(item.value, str)}


def inventory(data, calls):
    from scripts.ui_operation_index import dispatch_check
    from scripts.ui_continuation_review import review as review_completion
    from scripts.ui_choice_discovery import discover
    from quorune.semantic_choices import default_semantic_choice_registry
    from quorune.semantic_choices.vote import VOTE_REGISTRY

    manifest = load("quorune/rules/capability-registry.json")
    capabilities = {row["id"] for shard in manifest["shards"]
                    for row in load("quorune/rules/" + shard["path"])["capabilities"]}
    for family, names in data["capabilities"].items():
        require(set(names) <= capabilities, (family, set(names) - capabilities))
    rows = {}
    fields = ("handler_id", "schema_version", "capability_dependencies", "continuation_fields",
              "private_data", "projected_fields", "mutation_path", "replay_fixture", "test_modules")
    # Some local handlers implement only part of describe(). Keep every signature visible.
    for name, registry in (("default", default_semantic_choice_registry()), ("isolated", VOTE_REGISTRY)):
        for operation in registry.operations:
            handler = registry.handler_for_operation(operation)
            owner = type(handler)
            path = Path(inspect.getfile(owner)).resolve().relative_to(ROOT).as_posix()
            meta = {field: getattr(handler, field, None) for field in fields}
            require(operation not in rows, f"Ambiguous operation {operation}")
            structure = discover(operation, handler, data["controls"],
                                 data["native_producers"].get(operation), data["context_probes"].get(operation))
            for variant in structure["variants"]:
                for field in variant["candidate_fields"]:
                    control = field["control"]
                    field["response"] = data["response_shapes"].get(control)
                    field["renderer"] = data["controls"].get(control)
            dispatch = dispatch_check(handler, calls) if name == "default" else {"status": "isolated"}
            if dispatch["status"] in {"binds", "parameter_review"}:
                dispatch["completion"] = review_completion(handler)
            rows[operation] = dict(meta, structure=structure, registry=name, dispatch=dispatch, owner=f"{path}#{owner.__name__}",
                                   metadata_gaps=[k for k, v in meta.items() if v is None],
                                   unresolved_capabilities=sorted(set(meta["capability_dependencies"] or ()) - capabilities))
    return rows


def report(*, db_path=None, cards=(), browser_report=None):
    data = load("platform/ui-interactions.json")
    schema = load("platform/" + data["$schema"])
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(data)
    families = data["families"]
    ids = {f["id"] for f in families}
    require(len(ids) == len(families) and {f"F{i:02}" for i in range(1, 49)} <= ids, "Family IDs")
    require({v["family"] for v in data["variants"]} | set(data["capabilities"]) <= ids, "Family links")
    require(len({s["id"] for s in data["scenarios"]}) == len(data["scenarios"]), "Duplicate scenario")
    for scenario in data["scenarios"]:
        require(set(scenario["family_ids"]) <= ids, scenario["id"])
    for owner in data["owners"].values():
        check_owner(owner)
    for test in data["witnesses"]:
        require(set(test["families"]) <= ids and test["test"] in read(test["file"]), test)
    require(f'FORM_VERSION = {data["defaults"]["form_version"]}' in read("quorune/choice_forms.py"),
            "Form version changed")
    for name, symbol in data["controls"].items():
        check_owner(data["owners"]["priority" if name.startswith("turn_pass_") else "renderer"].split("#")[0] + "#" + symbol)
    for family in families:
        for owner in ("source", "reader"):
            if family[owner]:
                check_owner(family[owner])
        if family["lab"]:
            require(family["lab"] in read("web/src/tabletop/dev/interactionFixtures.ts"), family["lab"])
        require(set(family["controls"] + family["reusable_general_controls"]) <= set(data["controls"]), family["id"])
    require(set(data["response_shapes"]) == set(data["controls"]), "Control response shapes")
    for entry in data["native_producers"].values():
        check_owner(entry["owner"])
        require(set(entry["fields"].values()) <= set(data["controls"]), entry)
    from scripts.ui_choice_discovery import grouped_index, dispatch_gaps
    from scripts.ui_operation_index import dispatcher_calls, index_operations
    from scripts.ui_continuation_review import ROUTES
    calls = dispatcher_calls(ROOT)
    operations = inventory(data, calls)
    documents = {path: load(path) for path in data["operation_groups"].values()}
    operation_index = index_operations(data, operations, documents)
    require(set(data["native_producers"]) <= set(operations), "Unknown native producer")
    require(set(data["context_probes"]) <= set(operations), "Unknown context probe")
    for op, review in data["contract_reviews"].items():
        require(op in operations and review["family"] in ids, op)
        require(review.get("parent", op) in operations, op)
        require("request_contract" in operations[op]["structure"]["review"], f"Revisit resolved warning: {op}")
        require(bool(operations[op]["unresolved_capabilities"]) == (review["status"] == "missing_capability"),
                f"Review capability change for {op}")
        check_owner(review["witness"])
    from scripts.ui_decision_routes import inventory as decision_inventory
    from scripts.ui_order_review import report as order_review
    routes = decision_inventory(ROOT)
    observed = {
        "operations": set(operations), "controls": form_controls(), "decisions": set(routes["routes"]),
        "results": {s["properties"]["kind"]["const"] for s in load("schemas/outcome-v1.schema.json")["oneOf"]},
    }
    indexed = {
        "operations": set(operation_index["mapped"]),
        "decisions": {d for f in families for d in f["decisions"]},
        "controls": set(data["controls"]),
        "results": {f["result"] for f in families + data["variants"]} - {"unclassified", "unsupported", "missing"},
    }
    for key in observed:
        require(indexed[key] <= observed[key], (key, indexed[key] - observed[key]))
    from scripts.ui_persistent_discovery import report as persistent_report
    from scripts.ui_operation_reach import report as reach_report
    reach = reach_report(operations, db_path=db_path, cards=cards)
    if browser_report:
        from scripts.ui_command_evidence import join
        proof = reach["browser"] = join(browser_report, reach["operations"])
        for label in ("decisions", "controls"):
            proof[f"unobserved_{label}"] = sorted(observed[label] - proof[label].keys())
            proof[f"unclassified_{label}"] = sorted(proof[label].keys() - observed[label])
        proof["unsubmitted_controls"] = sorted(observed["controls"] - proof["submitted"].keys())
        proof["unclassified_submissions"] = sorted(proof["submitted"].keys() - observed["controls"])
        for kind, route in routes["routes"].items():
            route["observations"] = [
                {key: case[key] for key in ("browser", "file", "line")}
                for case in proof["cases"] if any(o["kind"] == kind for o in case["offers"])
            ]
    for op, operation in operations.items():
        operation["reach"] = reach["operations"][op]
    del reach["operations"]
    from scripts.ui_scenario_status import report as scenario_report
    return dict(catalogue=data, decision_routes=routes, form_review=order_review(ROOT),
                scenario_status=scenario_report(data, reach.get("browser")),
                signatures=operations, reach=reach, persistent=persistent_report(), **grouped_index(operations),
                family_index=operation_index, dispatch_sites=calls, route_legend=ROUTES,
                missing_dispatch=dispatch_gaps(read(data["owners"]["renderer"].split("#")[0]), data["controls"]),
                snapshot=load(data["snapshot"])["card_data_snapshot"]["oracle_bulk"],
                counts={key: len(values) for key, values in observed.items()},
                unmapped={key: sorted(values - indexed[key]) for key, values in observed.items()})


def review(result):
    print("| Family | Scope | Source | Result | Next |")
    print("|---|---|---|---|---|")
    for row in sorted(result["catalogue"]["families"], key=lambda f: (f["priority"], f["id"])):
        print(f"| {row['priority']} {row['id']} {row['title']} | {row['scope']} | "
              f"{row['status']} {row['source']} | {row['result']} | {row['next']} |")
    scenarios = result["scenario_status"]
    print("\n## Scenario evidence\n")
    for note in scenarios["notes"]:
        print(note)
    print("\nFamilies without a live witness · " + ", ".join(scenarios["missing_live_families"]))
    print("\nScenarios without a live slice · " + ", ".join(scenarios["missing_live_slices"]))
    print("\n## Decision routes\n")
    print("Browser columns count passing test runs with an accepted answer in the supplied reports.")
    print("No observation in these runs leaves support open for review.\n")
    print("| Kind | Issue sites | Completion sites | Browser runs |")
    print("|---|---|---|---|")
    for kind, route in result["decision_routes"]["routes"].items():
        sites = [", ".join(f"{r['owner']}:{r['line']}" for r in rows) or "Unclassified"
                 for rows in (route["issuers"], route["completions"])]
        runs = len(route["observations"]) if "observations" in route else "No report"
        print(f"| {kind} | {sites[0]} | {sites[1]} | {runs} |")
    for unknown in result["decision_routes"]["unresolved"]:
        print(f"| Unclassified | {unknown['owner']}:{unknown['line']} | Review | — |")
    print("\n## Representative form and delegation checks\n")
    matrix = result["form_review"]
    for note in matrix["notes"]:
        print(note)
    print("\n| Example | Decision | Field | Control | Status |")
    print("|---|---|---|---|---|")
    for label, probe in matrix["probes"].items():
        print(f"| {label} | {probe['kind']} | {probe['field']} | {probe['control']} | {probe['status']} |")
    persistent = result["persistent"]
    print("\n## Persistent state\n")
    print("Direct source reads include logic-only uses. Review missing and dynamic reads independently.")
    print("\n| Field | Family | Source status | Reader or review scope |")
    print("|---|---|---|---|")
    for name, field in persistent["fields"].items():
        readers = ", ".join(field["readers"]) or field["limits"] or "Needs review"
        if alt := field.get("alternative"):
            readers = f"{alt['kind']} · {alt['source']} · {alt['scope']}"
        print(f"| `{name}` | {field['family'] or '—'} | {field['status']} | {readers} |")
    print("\n## Registered semantic operations\n")
    print("Structural probes are review candidates only. Counts can overlap between controls and review groups.")
    print("Family links explain a producer's purpose. They do not establish gameplay admission or a working call.")
    reach = result["reach"]
    print("\n### Compiler and handler evidence\n")
    print(f"Profile `{reach['profile']}`, snapshot `{reach['snapshot']['status']}`. "
          "Wire declarations, capability closure and direct compiled operations are separate from commands.")
    for key, count in reach["counts"].items():
        print(f"- {key}: {count}")
    if proof := reach.get("browser"):
        print("\n### Observed browser answers\n")
        print(f"{len(proof['cases'])} passing cases with annotations. {proof['excluded']} excluded. "
              "Only observed semantic.choice context identifiers are joined. A context can be an alias.")
        print("\nTop-level offers include optional fields. Submissions count matching keys in accepted commands, "
              "including defaults and active cost variants. They do not prove a user changed each field.")
        print(f"{proof['legacy_offers']} older offers have no submission metadata.")
        print("\n| Control | Top-level offers | Accepted submissions |")
        print("|---|---|---|")
        for control in sorted(result["catalogue"]["controls"]):
            print(f"| {control} | {proof['controls'].get(control, 0)} | {proof['submitted'].get(control, 0)} |")
        print("\n| Project | Test source | Accepted decisions | Submitted controls | Duplicate checks |")
        print("|---|---|---|---|---|")
        for case in proof["cases"]:
            kinds = ", ".join(sorted({offer["kind"] for offer in case["offers"]}))
            duplicate = sum(offer["duplicate"] for offer in case["offers"])
            controls = sorted({name for offer in case["offers"] for name in offer.get("submitted", [])})
            print(f"| {case['browser']} | `{case['file']}:{case['line']}` | {kinds} | "
                  f"{', '.join(controls) or '—'} | {duplicate} |")
    if reach["cards"]:
        print("\n| Card | Program | Direct effects | Nested or modal | Ordinary call review |")
        print("|---|---|---|---|---|")
        for card in reach["cards"]:
            ops = sorted({site["operation"] for site in card.get("operations", []) if site["direct"]})
            nested = sorted({s["operation"] for s in card.get("operations", []) if not s["direct"]})
            status = card["status"]
            if status == "compiled":
                status = "trusted" if card["trusted"] else "not trusted"
            calls = [op + " · " + result["signatures"][op]["dispatch"]["status"] for op in ops]
            print(f"| {card['name']} | {status} | {', '.join(ops) or 'none observed'} | {', '.join(nested) or '—'} | {' / '.join(calls)} |")
    print("\n### Registered call compatibility\n")
    print("The two registered call sites supply the actual arguments for a non-executing signature check.")
    print("A binding failure blocks that path. A parameter review is a warning only. A binding success proves no semantics.")
    for status, names in result["family_index"]["by_dispatch"].items():
        print(f"- {status} ({len(names)})")
    print("\n### Completion reads on bindable handlers\n")
    print("Ordinary dispatch supplies a typed continuation. A mapping read is a source warning. "
          "Alternate, automatic and conditional routes require independent review.")
    for status, names in result["family_index"]["completion"].items():
        print(f"- {status} ({len(names)})")
    print("\n### Family joins and call boundaries\n")
    print("| Operation | Families | Dispatch | Mapping evidence |")
    print("|---|---|---|---|")
    for op, row in sorted(result["signatures"].items()):
        dispatch = row["dispatch"]
        reasons = "; ".join(method + " " + detail for method, detail in dispatch.get("incompatible", {}).items())
        if dispatch.get("completion"):
            reasons = dispatch["completion"]["status"]
        evidence = row.get("family_review", {}).get("evidence", "See contract review or unmapped list")
        print(f"| `{op}` | {', '.join(row['family_ids'])} | {dispatch['status']} {reasons} | {evidence} |")
    print("\n### Missing group reviews\n")
    for op in result["family_index"]["missing_group_review"]:
        print(f"- `{op}`")
    for section in ("classification", "control_candidates", "review_groups"):
        print(f"\n### {section.replace('_', ' ').capitalize()}\n")
        for key, operations in result[section].items():
            print(f"- {key} ({len(operations)})")
    print("\n### Operations requiring contract review\n")
    for op in result["classification"].get("contract_review", []):
        row = result["signatures"][op]["structure"]
        print(f"- {op} at {row['prepare']} ({', '.join(row['review'])})")
        decision = result["catalogue"]["contract_reviews"].get(op)
        if decision:
            print(f"  - {decision['family']} · {decision['status']} · {decision['gate']}")
            print(f"  - `{decision['witness']}` · {decision['scope']}")
            print(f"  - {decision['repair']}")
        for warning in row["contract_warnings"]:
            print(f"  - {warning}")
    for control in result["missing_dispatch"]:
        print(f"- Missing renderer dispatch for {control}")
    for key, gaps in result["unmapped"].items():
        print(f"\n### Unmapped {key} ({len(gaps)} of {result['counts'][key]})\n")
        if key == "operations":
            for status, members in result["classification"].items():
                pending = sorted(set(members) & set(gaps))
                if not pending:
                    continue
                print(f"\n#### {status.replace('_', ' ').capitalize()} ({len(pending)})\n")
                for gap in pending:
                    row = result["signatures"][gap]["structure"]
                    controls = sorted({field["control"] for variant in row["variants"]
                                       for field in variant["candidate_fields"]})
                    print(f"- `{gap}` · {', '.join(controls) or 'no control traced'} · `{row['prepare']}`")
        else:
            for gap in gaps:
                print(f"- {gap}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Include handler metadata and capability joins")
    parser.add_argument("--check", action="store_true", help="Only validate and summarize gaps")
    parser.add_argument("--probe-contracts", action="store_true",
                        help="Run reviewed wire preparations against a synthetic snapshot without issuing commands")
    parser.add_argument("--db", type=Path, help="Read-only card database for the selected program review")
    parser.add_argument("--browser-report", type=Path, action="append", help="Optional Playwright JSON with issued-action observations")
    parser.add_argument("--card", action="append", default=[], help="Exact card name to inspect. Repeat to add a card.")
    args = parser.parse_args()
    if args.card and not args.db:
        parser.error("--card requires --db")
    output = report(db_path=args.db, cards=args.card, browser_report=args.browser_report)
    if args.probe_contracts:
        from scripts.ui_choice_contracts import probe
        results = {op: probe(op, review) for op, review in output["catalogue"]["contract_reviews"].items()}
        print(json.dumps(results, indent=2))
    elif args.json:
        print(json.dumps(output, indent=2))
    elif args.check:
        print("Scenario evidence", output["scenario_status"]["counts"])
        print("Form probes", output["form_review"]["counts"], "review", output["form_review"]["gaps"])
        print("Compiler and gates", output["reach"]["snapshot"]["status"], output["reach"]["counts"])
        print("Registered calls", {key: len(names) for key, names in output["family_index"]["by_dispatch"].items()})
        print("Completion reads", {key: len(names) for key, names in output["family_index"]["completion"].items()})
        print("Persistent fields", output["persistent"]["counts"])
        print("No direct or alternate reader identified", output["persistent"]["needs_reader_review"])
        print("Producer classification", {key: len(rows) for key, rows in output["classification"].items()})
        require(not output["decision_routes"]["unresolved"], output["decision_routes"]["unresolved"])
        require(not output["unmapped"]["decisions"], output["unmapped"]["decisions"])
        require(not output["missing_dispatch"], output["missing_dispatch"])
        gaps = output["family_index"]["missing_group_review"]
        require(not gaps, f"Missing operation reviews: {gaps}")
        print(output["counts"], "unmapped", {key: len(rows) for key, rows in output["unmapped"].items()})
    else:
        review(output)
