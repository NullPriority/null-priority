"""Find literal decision payloads and probe their production form and field delegation.

A source scan cannot prove an action was issued or accepted. Helper-generated
and spread payloads are retained as indirect sites, never treated as plain
actions. Probes use invented references and contain no actual game data.
"""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _literal(node, constants):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def _array(node):
    return (isinstance(node, (ast.List, ast.Tuple, ast.ListComp))
            or isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in {"list", "tuple", "sorted"})


def _dict(node):
    if isinstance(node, ast.Dict):
        return {_literal(k, {}): v for k, v in zip(node.keys, node.values)}
    return {}


def scan(source, path):
    """Return locations and shape keys only. Do not serialize AST expressions."""
    tree = ast.parse(source)
    constants = {node.targets[0].id: node.value.value for node in tree.body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)}
    if path == "quorune/selection/controlled_search.py":
        from quorune.library_search_control import RESULT_CHOICE
        constants["RESULT_CHOICE"] = RESULT_CHOICE
    results = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            schema = _dict(node).get("choice_schema")
            if _array(schema):
                results.append(("list_descriptors", {"source": f"{path}:{schema.lineno}", "field": None}))
            # A field-named schema's legal_values and options are metadata.
            fields = _dict(schema)
            if "field" not in fields:
                for key, value in fields.items():
                    if key not in {"cast_options", "search_candidates", "example"} and _array(value):
                        results.append(("list_descriptors", {"source": f"{path}:{value.lineno}", "field": key}))
        if isinstance(node, ast.Assign) and _array(node.value):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id == "choice_schema":
                    results.append(("list_descriptors", {"source": f"{path}:{node.lineno}",
                                                         "field": _literal(target.slice, constants)}))
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "issue"):
            continue
        kwargs = {kw.arg: kw.value for kw in node.keywords}
        if not {"kind", "payload_by_actor", "allowed_actions"} <= kwargs.keys():
            continue
        kind = _literal(kwargs["kind"], constants)
        actions = kwargs["allowed_actions"]
        action_ids = [_literal(a, constants) for a in actions.elts] if isinstance(actions, (ast.Tuple, ast.List)) else []
        payload = kwargs["payload_by_actor"]
        for context in payload.values if isinstance(payload, ast.Dict) else [payload]:
            keys = _dict(context)
            if "legal_actions" in keys or "legal" in keys:
                continue
            source = {"source": f"{path}:{node.lineno}", "kind": kind, "actions": action_ids,
                      "context_keys": sorted(k for k in keys if k is not None)}
            # This helper returns a plain options catalog, without legal_actions.
            election = (isinstance(context, ast.Call) and isinstance(context.func, ast.Attribute)
                        and context.func.attr == "election_payload" and kind == "search.exile_replacement")
            if election:
                source["context_keys"] = ["found_card", "options", "prompt"]
            if kind and action_ids and all(action_ids) and (election or (keys and None not in keys)):
                results.append(("fallback_sites", source))
            else:
                results.append(("indirect_sites", source))
    return results


def probe(kind, action, field, context, *, schema=None, ordered=False, cardinalities=None):
    from quorune.choice_forms import build_action_form, delegated_choice_fields

    offer = {"id": action, "action": action}
    if schema is not None:
        offer["choice_schema"] = schema
    form = build_action_form(offer, decision_kind=kind, context=context)
    delegated = delegated_choice_fields(offer, decision_kind=kind, context=context)
    observed = next((f for f in (form or {}).get("fields", ()) if f["name"] == field), None)
    if not observed or field not in delegated:
        status = "missing_or_undelegated_field"
    elif ordered and not observed.get("ordered"):
        status = "missing_order"
    elif cardinalities is not None and observed.get("allowed_cardinalities") != cardinalities:
        status = "unrepresented_cardinalities"
    else:
        status = "field_found"
    return {"kind": kind, "action": action, "field": field, "status": status,
            "control": observed.get("control") if observed else None, "ordered": bool(observed and observed.get("ordered"))}


def _probes():
    from quorune.semantic_choices.model import OrderingChoice
    from quorune.semantic_choices.physical_ordering import physical_order_schema
    from quorune.transform_timestamp_order import _schema as timestamp_schema

    refs = ["A1", "A2"]
    options = [{"id": ref, "label": f"Example {i}"} for i, ref in enumerate(refs)]
    sequence = OrderingChoice("order", tuple(refs), visibility="public").choice_schema()
    hand = OrderingChoice("cards", tuple(refs), visibility="public").choice_schema()
    return {
        "copy_order": probe("semantic.choice", "choose", "order",
                            {"operation": "copy_stack_item", "target_stack": "S1"}, schema=sequence, ordered=True),
        "role_order": probe("semantic.choice", "choose", "order",
                            {"tokens": [{"id": ref, "name": "Role"} for ref in refs]}, schema=sequence, ordered=True),
        "legacy_connive_order": probe("semantic.choice", "choose", "cards",
                                      {"operation": "convoked_creatures_connive", "objects": options},
                                      schema=hand, ordered=True),
        "team": probe("draw.team_order", "order", "order", {"players": ["A", "B"]}, ordered=True),
        "library": probe("draw.library_bottom", "order", "order", {"options": options},
                         schema={"order": refs}, ordered=True),
        "graveyard": probe("graveyard.order", "order", "cards", {"choice_schema": {
            "kind": "order", "field": "cards", "options": refs, "order": "bottom_to_top"}}, ordered=True),
        "scheme": probe("scheme.bottom", "order", "order", {"sources": refs}, ordered=True),
        "triggers": probe("trigger.order", "order", "triggers", {"triggers": options}, ordered=True),
        "composition": probe("permanent.composition_order", "order", "cards", {},
                             schema=physical_order_schema(tuple(refs)), ordered=True),
        "timestamp": probe("permanent.timestamp_order", "order", "cards", {},
                           schema=timestamp_schema(tuple(refs)), ordered=True),
        "relative": probe("choice.apnap", "choose", "cards",
                          {"count": 2, "options": refs, "order": "first_to_last"}, ordered=True),
        "arrivals": probe("choice.apnap", "choose", "cards",
                          {"count": 2, "options": refs, "order": "top_to_bottom"}, ordered=True),
        "legend": probe("state.legend", "choose", "card", {"keep_one": refs}),
        "discard": probe("cleanup.discard", "discard", "cards", {"hand": options, "count": 1}),
        "mulligan": probe("mulligan.bottom", "bottom", "cards", {"hand": options, "count": 1}),
        "pile": probe("exile.pile_choice", "choose", "pile_id", {
            "piles": [{"option_id": ref, "face_up_count": 1, "face_down_count": 0} for ref in refs],
            "choice_schema": {"kind": "choose", "field": "pile_id", "options": refs}}),
        "election": probe("search.exile_replacement", "choose", "choice", {"options": options, "found_card": "B1"}),
        "search_pair": probe("semantic.search", "choose", "search_cards", {}, schema={
            "field": "search_cards", "shape": "ref_array", "minimum": 0, "maximum": 2,
            "legal_refs": refs, "allowed_counts": [0, 2]}, cardinalities=[0, 2]),
        "entry_name": probe("replacement.order", "choose", "card_name",
                            {"card_name_choices": {"A1": {"nonland": True}}}, schema={
                                "replacement": {"legal_values": ["A1"]},
                                "card_name": {"value_type": "card_name", "required": False, "nonempty": True}}),
        "attack": probe("combat.attackers", "attack", "attackers", {"defenders": ["B"], "candidates": refs}),
        "block": probe("combat.blockers", "block", "blocks", {"blockers": refs}),
        "entry": probe("combat.block_entry", "choose", "attacker", {"attacker_refs": refs}),
        "payment": probe("combat.block_payment", "choose", "pay", {}),
        "damage": probe("combat.damage", "assign_damage", "assignments", {"combat": {}}),
    }


def report(root=ROOT):
    """Review literal Python issue sites alongside an independent adapter probe matrix."""
    root = Path(root)
    result = {"fallback_sites": [], "list_descriptors": [], "indirect_sites": []}
    for path in sorted((root / "quorune").rglob("*.py")):
        raw = path.read_bytes()
        if b".issue(" not in raw and b"choice_schema" not in raw:
            continue
        for key, row in scan(raw.decode("utf-8-sig"), path.relative_to(root).as_posix()):
            result[key].append(row)
    probes = _probes()
    checked = {(row["kind"], row["action"]) for row in probes.values()}
    for site in result["fallback_sites"]:
        site["unprobed"] = [a for a in site["actions"] if (site["kind"], a) not in checked]
    return {
        **result, "probes": probes,
        "counts": {**{key: len(rows) for key, rows in result.items()},
                   "probe_status": dict(Counter(probe["status"] for probe in probes.values()))},
        "gaps": sorted(key for key, value in probes.items() if value["status"] != "field_found"),
        "notes": [
            "Literal Python issue sites and direct list-valued descriptors only. Dynamic builders need separate review.",
            "An unprobed action may be a valid no-input action or restricted to the arbiter.",
            "Representative synthetic probes check fields and delegation. They do not prove reachability or acceptance.",
        ],
    }
