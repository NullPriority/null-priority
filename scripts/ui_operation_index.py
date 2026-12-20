"""Join reviewed interaction families to concrete handlers without inferring admission."""

from __future__ import annotations

import ast
from collections import defaultdict
import inspect
from pathlib import Path


def dispatcher_calls(root: Path):
    """Extract the calls actually made on the registered semantic handler."""
    path = "quorune/semantic_choices/engine_coordination.py"
    tree = ast.parse((root / path).read_text(encoding="utf-8"))
    owners = {"_begin_registered_semantic_choice": "prepare", "_complete_registered_semantic_choice": "complete"}
    calls = {}
    for method in (m for m in ast.walk(tree) if isinstance(m, ast.FunctionDef) and m.name in owners):
        for call in (c for c in ast.walk(method) if isinstance(c, ast.Call)):
            if ast.unparse(call.func) != "handler." + owners[method.name]:
                continue
            if any(isinstance(arg, ast.Starred) for arg in call.args) or any(k.arg is None for k in call.keywords):
                raise ValueError(f"Review dynamic dispatch in {path}:{call.lineno}")
            shape = (len(call.args), tuple(k.arg for k in call.keywords))
            key = owners[method.name]
            previous = calls.get(key)
            if previous and previous["shape"] != shape:
                raise ValueError(f"Multiple call conventions for {key}")
            entry = calls.setdefault(key, {"shape": shape, "sites": []})
            entry["sites"].append(f"{path}#{method.name}:{call.lineno}")
    if set(calls) != set(owners.values()):
        raise ValueError("Registered choice dispatch moved. Review its new call sites.")
    return calls


def dispatch_check(handler, calls):
    """Binding is exact. Parameter names only suggest a need for manual review."""
    incompatible = {}
    review = {}
    parameters = {}
    for method, call in calls.items():
        signature = inspect.signature(getattr(handler, method), follow_wrapped=False)
        count, keywords = call["shape"]
        parameters[method] = names = list(signature.parameters)
        try:
            signature.bind(*([None] * count), **dict.fromkeys(keywords))
        except TypeError as exc:
            incompatible[method] = str(exc)
            continue
        expected = "effect" if method == "prepare" else "continuation"
        if not names or names[0] != expected:
            review[method] = f"Check first parameter against {expected}"
    status = "incompatible_call" if incompatible else "parameter_review" if review else "binds"
    return dict(status=status, parameters=parameters, incompatible=incompatible, review=review)


def bind_groups(rows, sources, family_ids):
    """A source-level join never changes a handler's dispatch or evidence status."""
    covered = {}
    for path, document in sources.items():
        if not isinstance(document, dict) or set(document) != {"groups"} or not isinstance(document["groups"], list):
            raise ValueError(f"Malformed operation groups in {path}")
        for index, group in enumerate(document["groups"]):
            ref = f"{path}#groups/{index}"
            if (not isinstance(group, dict) or set(group) != {"families", "operations", "evidence"}
                    or not isinstance(group["evidence"], str) or not group["evidence"].strip()):
                raise ValueError(f"Missing review evidence in {ref}")
            for key in ("families", "operations"):
                values = group[key]
                if (not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values)
                        or len(values) != len(set(values))):
                    raise ValueError(f"Invalid {key} in {ref}")
            if set(group["families"]) - family_ids:
                raise ValueError(f"Unknown family in {ref}")
            for operation in group["operations"]:
                if operation not in rows:
                    raise ValueError(f"Unknown operation {operation} in {ref}")
                if operation in covered:
                    raise ValueError(f"Duplicate operation {operation} in {ref} and {covered[operation]['source']}")
                covered[operation] = {"families": group["families"], "evidence": group["evidence"], "source": ref}
    return covered


def index_operations(data, rows, sources):
    family_ids = {f["id"] for f in data["families"]}
    reviews = bind_groups(rows, sources, family_ids)
    for op, review in reviews.items():
        observed = rows[op]["structure"]["status"]
        automatic = review["source"].split("#")[0] == data["operation_groups"]["automatic"]
        if (observed == "automatic_path_only_observed") != automatic or op in data["contract_reviews"]:
            raise ValueError(f"Review changed interaction path for {op}")
    by_op = defaultdict(set)
    for family in data["families"]:
        for op in family["operations"]:
            by_op[op].add(family["id"])
    for variant in data["variants"]:
        by_op[variant["operation"]].add(variant["family"])
    for op, review in data["contract_reviews"].items():
        by_op[op].add(review["family"])
    for op, review in reviews.items():
        by_op[op].update(review["families"])
        rows[op]["family_review"] = review
    by_status = defaultdict(list)
    completion = defaultdict(list)
    for op, row in sorted(rows.items()):
        row["family_ids"] = sorted(by_op.get(op, ()))
        by_status[row["dispatch"]["status"]].append(op)
        if detail := row["dispatch"].get("completion"):
            completion[detail["status"]].append(op)
    return {"completion": dict(completion), "mapped": sorted(by_op), "by_dispatch": dict(by_status),
            "missing_group_review": sorted(set(rows) - set(reviews) - set(data["contract_reviews"]))}
