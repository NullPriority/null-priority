"""Structural discovery for registered semantic choices. No game, handler or Oracle execution.

Trace local helper calls from the real prepare/complete methods. Probe the production
form adapter with representative descriptors. A probe is never a reachability,
legality, acceptance, visibility or rendering witness.
"""
from __future__ import annotations

import ast
import inspect
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import get_args

from quorune.semantic_choices import model as choice_model
from quorune.choice_forms import build_action_form
from quorune.semantic_choices.model import ChoiceModel, SemanticChoiceRequest

ROOT = Path(__file__).resolve().parents[1]
MODELS = {cls.__name__: cls for cls in get_args(ChoiceModel)}
UNKNOWN = object()
PREPARATION_FACTORIES = tuple(
    factory for name in ("automatic_preparation", "requested_preparation")
    if (factory := getattr(choice_model, name, None)) is not None
)


@lru_cache(maxsize=32)
def functions(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    rows = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for cls in tree.body:
        if isinstance(cls, ast.ClassDef):
            rows.update({f"{cls.name}.{n.name}": n for n in cls.body if isinstance(n, ast.FunctionDef)})
    return rows


def location(fn):
    return f"{Path(inspect.getfile(fn)).resolve().relative_to(ROOT).as_posix()}#{fn.__qualname__}"


def literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return UNKNOWN


def arguments(call, model):
    parameters = inspect.signature(MODELS[model]).parameters
    values = {**dict(zip(parameters, call.args)),
              **{kw.arg: kw.value for kw in call.keywords if kw.arg}}
    if any(kw.arg is None for kw in call.keywords) or any(isinstance(arg, ast.Starred) for arg in call.args):
        return values
    # An omitted literal default is still part of the model's wire contract.
    # Never invoke factories or evaluate an arbitrary producer expression.
    def plain(value):
        return (value is None or type(value) in {bool, int, float, str}
                or type(value) is tuple and all(plain(item) for item in value))

    for name, parameter in parameters.items():
        if name not in values and plain(parameter.default):
            values[name] = ast.parse(repr(parameter.default), mode="eval").body
    return values


@lru_cache(maxsize=32)
def _preparation_imports(path):
    """Read the explicit model imports of a forwarded function's module."""
    bindings = {}
    model_path = ROOT / "quorune/semantic_choices/model.py"
    for statement in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(statement, ast.ImportFrom) and statement.module:
            base = path.parents[statement.level - 1] if statement.level else ROOT
            target = base.joinpath(*statement.module.split(".")).with_suffix(".py")
            for alias in statement.names:
                name = alias.asname or alias.name
                value = getattr(choice_model, alias.name, None) if target == model_path else None
                bindings[name] = value if any(value is factory for factory in PREPARATION_FACTORIES) else None
        elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bindings.pop(statement.name, None)
        else:
            for item in ast.walk(statement):
                if isinstance(item, ast.Name) and isinstance(item.ctx, (ast.Store, ast.Del)):
                    bindings.pop(item.id, None)
                elif isinstance(item, (ast.Import, ast.ImportFrom)):
                    for alias in item.names:
                        bindings.pop(alias.asname or alias.name.split(".")[0], None)
    return bindings


def preparation_factory(call, node, fn, path=None):
    """Resolve only the canonical imported protocols, without calling them."""
    if fn is None and path is None:
        return None
    target = call.func
    if isinstance(target, ast.Name):
        name = target.id
        value = fn.__globals__.get(name) if fn else _preparation_imports(path).get(name)
    elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
        name = target.value.id
        namespace = fn.__globals__.get(name) if fn else None
        value = inspect.getattr_static(namespace, target.attr, None) if inspect.ismodule(namespace) else None
    else:
        return None
    if not any(value is factory for factory in PREPARATION_FACTORIES):
        return None
    # A local binding or a parameter can shadow an otherwise matching import.
    for item in ast.walk(node):
        if (isinstance(item, ast.Name) and item.id == name and isinstance(item.ctx, (ast.Store, ast.Del))
                or isinstance(item, ast.arg) and item.arg == name
                or isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and item is not node and item.name == name):
            return None
        if isinstance(item, (ast.Import, ast.ImportFrom)):
            if any((alias.asname or alias.name.split(".")[0]) == name for alias in item.names):
                return None
    return value


def bind_preparation(call, factory):
    """Bind source expressions only; spread arguments remain unclassified."""
    if any(kw.arg is None for kw in call.keywords) or any(isinstance(arg, ast.Starred) for arg in call.args):
        raise TypeError("dynamic preparation arguments require review")
    return inspect.signature(factory).bind(*call.args, **{kw.arg: kw.value for kw in call.keywords})


def literal_options(node):
    """Resolve literal alternatives without guessing arbitrary names or calling code."""
    if isinstance(node, ast.IfExp):
        for branch in (node.body, node.orelse):
            yield from literal_options(branch)
        return
    value = literal(node)
    if isinstance(value, (list, tuple)) and value:
        yield value


def probes(model, args, probe):
    """Return representative choice schemas without evaluating producer expressions."""
    values = {key: literal(node) for key, node in args.items()}
    field = values.get("field_name")
    name = field if isinstance(field, str) else "sample"
    cls = MODELS[model]
    refs = ("A1", "A2")
    if model == "ScalarChoice":
        kind = values.get("value_type")
        if kind is UNKNOWN:
            return
        options = values.get("legal_values", ())
        candidates = [options]
        if options is UNKNOWN:
            candidates = list(literal_options(args["legal_values"]))
            if not candidates:
                # Opaque IDs are representative. A boolean requires an actual
                # boolean descriptor or visible boolean alternatives.
                candidates = [probe.get("legal_values", ("first", "second"))]
        for options in candidates:
            if options or kind:
                yield cls(name, legal_values=options, value_type=kind, optional=values.get("optional") is True)
    elif model == "ObjectChoice":
        # A scalar and a plural field have different response shapes even at count one.
        low, high = values.get("minimum", 1), values.get("maximum", 1)
        if (low in (1, UNKNOWN) and high in (1, UNKNOWN)
                and values.get("optional") is not True):
            yield cls(name, refs, ("hand",))
        if low != 1 or high != 1 or values.get("optional") is True:
            yield cls(name, refs, ("hand",), minimum=0, maximum=1 if high == 1 else 2,
                      optional=values.get("optional") is True)
    elif model == "OrderingChoice":
        yield cls(name, refs, complete_permutation=values.get("complete_permutation") is not False)
    elif model in {"ReferenceSetChoice", "LibraryPartitionChoice"}:
        yield cls(name, refs)
    elif model == "CastOrDeclineChoice":
        yield cls(({"id": "example"},))
    elif model == "TargetAssignmentChoice":
        yield cls({"groups": []}, may_retain_each_default=values.get("may_retain_each_default") is True)
    elif model == "DecisionMapChoice":
        yield cls(name, refs, 1, ("first", "second"))
    elif model == "OptionalVariableManaChoice":
        yield cls(2)
    elif model == "DistributionChoice":
        yield cls(name, refs, exact_total=2)
    elif model == "ManaBundleChoice":
        yield cls(name, ("W", "U"), 2)


def describe(operation, call, model, controls, probe):
    args = arguments(call, model)
    flags = set()
    fields = set()
    if any(k.arg is None for k in call.keywords) or any(isinstance(x, ast.Starred) for x in call.args):
        flags.add("spread_arguments")
    if "legal_values" in args and literal(args["legal_values"]) is UNKNOWN:
        flags.add("dynamic_options")
    if "field_name" in args and literal(args["field_name"]) is UNKNOWN:
        flags.add("dynamic_field")
    if {"schema_extras", "companion_schema"} & args.keys():
        flags.add("schema_extensions")
    if probe and ("field_name" not in args or literal(args["field_name"]) != probe["field"]):
        probe = None
    context = probe["context"] if probe else {"operation": operation}
    for choice in probes(model, args, probe or {}):
        descriptor = choice.choice_schema()
        action = {"id": "choose", "action": "choose", "choice_schema": descriptor}
        form = build_action_form(action, decision_kind="semantic.choice", context=context)
        if not form:
            flags.add("no_form")
            continue
        for field in form["fields"]:
            control = field["control"]
            fields.add((field["name"], control))
            if control not in controls:
                flags.add("unknown_control")
            if control == "text" and descriptor.get("legal_values"):
                flags.add("enumerated_text")
            if descriptor.get("type") in {"list", "tuple"} and control not in {"refs", "ordered_partition"}:
                flags.add("collection_as_scalar")
        if form.get("variants"):
            flags.add("nested_variants")
    if not fields and "no_form" not in flags:
        flags.add("unclassified_descriptor")
    return {
        "model": model,
        "facets": {k: ast.unparse(v)[:180] for k, v in args.items() if k not in {"legal_refs", "predicates"}},
        "candidate_fields": [{"name": key, "control": control} for key, control in sorted(fields)],
        "review": sorted(flags),
    }


def imported_functions(path, node, method):
    """Resolve function-local forwarding imports without loading the target module."""
    for statement in ast.walk(node):
        if not isinstance(statement, ast.ImportFrom) or not statement.module:
            continue
        base = path.parents[statement.level - 1] if statement.level else ROOT
        target = base.joinpath(*statement.module.split(".")).with_suffix(".py")
        if not target.is_relative_to(ROOT / "quorune") or not target.is_file():
            continue
        for item in statement.names:
            if (item.asname or item.name).startswith(method):
                yield target, item.name


def helper(call, fn, handler):
    target = call.func
    if isinstance(target, ast.Name):
        obj = fn.__globals__.get(target.id)
    elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
        base = handler if target.value.id == "self" else fn.__globals__.get(target.value.id)
        if not (base is handler or inspect.ismodule(base) or inspect.isclass(base)):
            return None
        obj = inspect.getattr_static(base, target.attr, None)
        if isinstance(obj, (staticmethod, classmethod)):
            obj = obj.__func__
    elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Call) and (
            isinstance(target.value.func, ast.Name) and target.value.func.id == "super"):
        owner = fn.__globals__.get(fn.__qualname__.split(".")[0])
        if not inspect.isclass(owner):
            return None
        obj = getattr(super(owner, handler), target.attr, None)
        obj = getattr(obj, "__func__", obj)
    else:
        return None
    if inspect.isfunction(obj) and obj.__module__.startswith("quorune.semantic_choices."):
        return obj
    return None


def _scan(handler, method):
    """Follow bounded in-package calls only. Include all branches, even mutually exclusive ones."""
    root = getattr(handler, method, None)
    if not root:
        return
    def entry(fn):
        return Path(inspect.getfile(fn)), fn.__qualname__, fn

    queue = [entry(getattr(root, "__func__", root))]
    visited = set()
    while queue:
        path, symbol, fn = queue.pop()
        if (path, symbol) in visited:
            continue
        visited.add((path, symbol))
        rows = functions(path)
        node = rows.get(symbol)
        if not node:
            continue
        queue.extend((p, name, None) for p, name in imported_functions(path, node, method))
        for expr in ast.walk(node):
            if not isinstance(expr, ast.Call):
                continue
            if preparation_factory(expr, node, fn, path):
                # The call itself owns this producer. Traversing its shared
                # constructor would merge branches and hide choice arguments.
                continue
            if isinstance(expr.func, ast.Name) and expr.func.id in rows:
                queue.append((path, expr.func.id, fn))
            elif fn and (child := helper(expr, fn, handler)):
                if not any(child is factory for factory in PREPARATION_FACTORIES):
                    queue.append(entry(child))
            elif isinstance(expr.func, ast.Attribute) and expr.func.attr == "choice":
                # Only a unique, locally defined choice() is a plausible adapter.
                candidates = [name for name in rows if name.endswith(".choice")]
                if len(candidates) == 1:
                    queue.append((path, candidates[0], fn))
        yield f"{path.relative_to(ROOT).as_posix()}#{symbol}", node, fn, path


def scan(handler, method):
    for owner, node, _, _ in _scan(handler, method):
        yield owner, node


def response_fields(node):
    for expr in ast.walk(node):
        if isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Name) and expr.value.id == "response":
            value = literal(expr.slice)
        elif (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute)
              and expr.func.attr in {"get", "pop"} and isinstance(expr.func.value, ast.Name)
              and expr.func.value.id == "response" and expr.args):
            value = literal(expr.args[0])
        else:
            continue
        if isinstance(value, str):
            yield value


def discover(operation, handler, controls, native=None, probe=None):
    calls, requests, automatic, variants = set(), set(), set(), []
    contract_warnings = []
    for owner, node, fn, path in _scan(handler, "prepare"):
        for call in (n for n in ast.walk(node) if isinstance(n, ast.Call)):
            name = ast.unparse(call.func).split(".")[-1]
            site = f"{owner}:{call.lineno}"
            factory = preparation_factory(call, node, fn, path)
            if factory is not None:
                automatic_factory = factory.__name__ == "automatic_preparation"
                (automatic if automatic_factory else requests).add(site)
                try:
                    bound = bind_preparation(call, factory)
                except TypeError as exc:
                    contract_warnings.append(f"{site} {exc}")
                else:
                    model = bound.arguments.get("choice")
                    if (not automatic_factory and isinstance(model, ast.Call)
                            and ast.unparse(model.func) == "AutoContinue"):
                        contract_warnings.append(f"{site} AutoContinue has no choice_schema")
            elif name == "SemanticChoiceRequest":
                requests.add(site)
                if all(kw.arg for kw in call.keywords) and not any(isinstance(arg, ast.Starred) for arg in call.args):
                    try:
                        bound = inspect.signature(SemanticChoiceRequest).bind(*call.args, **{
                            kw.arg: kw.value for kw in call.keywords})
                    except TypeError as exc:
                        contract_warnings.append(f"{site} {exc}")
                    else:
                        model = bound.arguments["choice"]
                        if isinstance(model, ast.Call) and ast.unparse(model.func) == "AutoContinue":
                            contract_warnings.append(f"{site} AutoContinue has no choice_schema")
            elif name.endswith("Request") and any(kw.arg == "choice" for kw in call.keywords):
                requests.add(site)
            elif name == "AutoContinue":
                automatic.add(site)
            elif name == "call_native":
                calls.add(site)
            elif name in MODELS:
                variants.append(dict(site=site, **describe(operation, call, name, controls, probe)))
    response = {key for _, node in scan(handler, "complete") for key in response_fields(node)}
    flags = {flag for variant in variants for flag in variant["review"]}
    if contract_warnings:
        flags.add("request_contract")
    if native:
        calls.add(native["owner"])
        flags.add("native_bridge")
        if native["fields"]:
            variants.append({
                "site": native["owner"], "model": "native", "facets": {"scope": native["scope"]},
                "candidate_fields": [{"name": key, "control": value} for key, value in native["fields"].items()],
                "review": ["native_bridge"],
            })
        if native["automatic_only"]:
            automatic.add(native["owner"])
        elif not native["fields"]:
            flags.add("dynamic_field")
    elif calls:
        flags.add("unmapped_native_bridge")
    if not variants:
        flags.add("unresolved_producer" if requests or not automatic else "automatic_path_only_observed")
    if not requests and variants and not native:
        flags.add("request_not_traced")
    if len(requests) > len(variants):
        flags.add("indirect_request")
    if not response and variants:
        flags.add("indirect_response")
    if "request_contract" in flags or "no_form" in flags or "collection_as_scalar" in flags:
        status = "contract_review"
    elif "automatic_path_only_observed" in flags:
        status = "automatic_path_only_observed"
    elif "unresolved_producer" in flags:
        status = "unclassified"
    else:
        status = "source_candidate"
    return {
        "status": status, "prepare": location(handler.prepare), "complete": location(handler.complete),
        "request_sites": sorted(requests), "automatic_sites": sorted(automatic),
        "native_sites": sorted(calls), "response_keys_read": sorted(response),
        "contract_warnings": contract_warnings, "variants": variants, "review": sorted(flags),
    }


def dispatch_gaps(source, controls):
    # Constant-backed mana payment and dedicated priority fields have separate owners.
    branches = set(re.findall(r'\bcontrol\s*===\s*["\'](\w+)["\']', source))
    if re.search(r"\bcontrol\s*===\s*MANA_POOL_PAYMENT_FIELD\b", source):
        branches.add("mana_pool_payment")
    return sorted(set(controls) - branches - {"turn_pass_scope", "turn_pass_ignored_activations"})


def group_by(rows, keys):
    groups = defaultdict(list)
    for operation, row in sorted(rows.items()):
        for key in sorted(set(keys(row["structure"]))):
            groups[key].append(operation)
    return dict(sorted(groups.items()))


def grouped_index(rows):
    return {
        "classification": group_by(rows, lambda s: [s["status"]]),
        "review_groups": group_by(rows, lambda s: s["review"]),
        "control_candidates": group_by(rows, lambda s: (
            f["control"] for v in s["variants"] for f in v["candidate_fields"]
        )),
    }
