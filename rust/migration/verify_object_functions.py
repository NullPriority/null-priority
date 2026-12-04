"""Differentially exercise a selected generated object-protocol extension."""
import argparse
import ast
from collections.abc import Mapping
from hashlib import sha256
import importlib
import importlib.util
import inspect
import json
from pathlib import Path
from statistics import median
from textwrap import dedent
import sys
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch


class FailingLookup(dict):
    def get(self, key, default=None):
        raise ValueError("synthetic lookup error")


class TerminatesLookup(dict):
    def get(self, key, default=None):
        raise StopIteration("synthetic generator stop")


class IntentSink:
    def apply_mana_intent(self, intent):
        return ("mana", intent.amount)

    def become_monstrous_intent(self, intent):
        return ("monstrous", intent.value)

    def apply_domain_effect_intent(self, intent):
        return ("domain", intent.operation)

    def place_counters_intent(self, intent):
        return intent.amount


def original_function(module, name):
    parts = name.split(".")
    owner = module
    for part in parts[:-1]:
        owner = getattr(owner, part)
    descriptor = inspect.getattr_static(owner, parts[-1])
    if isinstance(descriptor, (classmethod, staticmethod)):
        return descriptor.__func__
    if isinstance(descriptor, property):
        return descriptor.fget
    return descriptor


def source_region(function):
    raw = inspect.getsource(function)
    node = ast.parse(dedent(raw)).body[0]
    return "\n".join(raw.splitlines()[node.lineno - 1:node.end_lineno])


def dispatch_routes(original, specification):
    def flatten(values):
        for value in values:
            if type(value) is tuple:
                yield from flatten(value)
            elif type(value) is type:
                yield value
            else:
                raise AssertionError("Class dispatch has a dynamic selector")

    def resolve(path):
        owner, *attributes = path.split(".")
        value = original.__globals__[owner]
        for name in attributes:
            value = getattr(value, name)
        return value

    groups = [tuple(resolve(name) for name in names) for names in specification["selectors"]]
    routes = {}
    for case, group in enumerate(groups):
        for kind in flatten(group):
            routes.setdefault(kind, case)
    for kind, case in routes.items():
        first = next(index for index, group in enumerate(groups) if issubclass(kind, group))
        if first != case:
            routes[kind] = first
    for fused in specification.get("fused", ()):
        callee = original.__globals__[fused["callee"]]
        source = source_region(callee)
        if sha256(source.encode()).hexdigest() != fused["source_sha256"]:
            raise AssertionError(f"Fused dispatch helper differs from the selected source for {callee.__name__}")
        nested = [tuple(resolve(name) for name in names) for names in fused["selectors"]]
        for kind, case in routes.items():
            if case == fused["parent_case"]:
                case_index = next((index for index, group in enumerate(nested) if issubclass(kind, group)), None)
                target = fused["routes"][case_index] if case_index is not None else None
                if target is not None:
                    routes[kind] = target
    return routes


def tagged_routes(original, specification):
    routes = {}
    for case in specification["cases"]:
        for tag in case["tags"]:
            value = original.__globals__[tag["global"]] if "global" in tag else tag["literal"]
            if type(value) is not str:
                raise AssertionError("Closed tags must be exact strings")
            routes.setdefault(value, case["index"])
    return routes


def outcome(function, args, kwargs):
    try:
        return ("value", function(*args, **kwargs))
    except (AttributeError, RuntimeError, StopIteration, TypeError, ValueError) as error:
        details = lambda item: (type(item), str(item)) if item is not None else None
        return ("error", details(error), details(error.__cause__), details(error.__context__), error.__suppress_context__)


def verify(library, report, repo):
    sys.path.insert(0, str(repo))
    spec = importlib.util.spec_from_file_location("_quorune_object_functions", library)
    extension = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extension)
    from quorune.semantic_runtime import executor
    from quorune.replacement.immutable import thaw_value
    from quorune.counter_maximums import CounterMaximumSpec
    from quorune.loop_rule_closure import ClosedNumberRange

    sink = IntentSink()
    fixtures = {
        "_positive_int": [((value,), {}) for value in (True, False, 0, -1, 1, 2**100, None, "4")],
        "descriptor_requires_complete_card_program": [((value,), {}) for value in (
            {}, {"requires_complete_card_program": True}, {"requires_complete_card_program": 1},
            object(), FailingLookup(),
        )],
        "owned_zone_exile_condition": [((), {})],
        "grouped_nondeath_departure_condition": [((), {})],
        "physical_card_play_event_condition": [((), {}), ((), {"from_exile": True}), ((), {"from_exile": False})],
        "contains_aftermath_kind": [
            (({"kind": "target"}, "target"), {}),
            (([{"kind": "other"}, {"nested": {"kind": "target"}}], "target"), {}),
            ((({"kind": "other"}, {"nested": {"kind": "other"}}), "target"), {}),
            (([TerminatesLookup(), {"kind": "target"}], "target"), {}),
            (([{"kind": "target"}, TerminatesLookup()], "target"), {}),
        ],
        "ability_fragment_from_dict": [((value,), {}) for value in (
            {"kind": "static_component", "value": {"schema_version": 1, "semantic_key": "synthetic"}},
            {"kind": "counter_maximum", "value": {"schema_version": 1, "counter_name": "test", "maximum": 2}},
            {"kind": "counter_maximum", "value": {"schema_version": 1, "counter_name": "test", "maximum": -1}},
            {"kind": "missing", "value": {}},
            {},
        )],
        "CounterMaximumSpec.from_dict": [((CounterMaximumSpec, value), {}) for value in (
            {"schema_version": 1, "counter_name": "charge", "maximum": 0},
            {"schema_version": 1, "counter_name": "charge", "maximum": -1},
            {"schema_version": 1, "counter_name": "charge"},
        )],
        "_current_card": [((SimpleNamespace(state=SimpleNamespace(cards=records)), wanted), {})
                          for records, wanted in (
            ({"object": SimpleNamespace(ref="visible")}, "visible"), ({}, "missing"),
            ({"other": SimpleNamespace(ref="different"), "object": SimpleNamespace(ref="visible")}, "visible"),
        )],
        "journaled_move_name": [
            ((SimpleNamespace(details={"from": "hand", "to": "stack"}, code="zone.move",
                              summary="R1 Synthetic: hand → stack."), "R1"), {}),
            ((SimpleNamespace(details={"from": "hand", "to": "stack"}, code="zone.move",
                              summary="R2 Other: hand → stack."), "R1"), {}),
        ],
        "_number_comparison": [((ClosedNumberRange(low, high), operation, desired), {})
                               for low, high in ((1, 5), (2, 2), (-10, -2))
                               for operation in ("eq", "gt", "gte", "lt", "lte")
                               for desired in (0, 2, 5)],
        "_execute_single_intent": [
            ((sink, executor.AddManaIntent("A", "C", 3, "A", "synthetic")), {}),
            ((sink, executor.BecomeMonstrousIntent("A", "one", "slot", "id", 4, "synthetic")), {}),
            ((sink, executor.DomainEffectIntent("A", "synthetic", {}, "test")), {}),
            ((sink, executor.PlaceCountersIntent("A", ("slot",), "synthetic", 2, "test")), {}),
            ((sink, object()), {}),
        ],
        "targeted_destruction_node_capabilities": [((), {"effects": effects, "target_schema": target,
                                                        "mechanic_ids": mechanics})
                                                   for effects, target, mechanics in (
            ((), None, ()), (({"op": "destroy", "object": "$target"},), {}, ("targeted-destruction",)),
        )],
    }
    checked = {}
    for row in report["emitted"]:
        path, name = row["function"].split(":")
        module = importlib.import_module(path.removesuffix(".py").replace("/", "."))
        original = original_function(module, name)
        source = source_region(original)
        if sha256(source.encode()).hexdigest() != row["source_sha256"]:
            raise AssertionError(f"Application source differs from the translated source for {name}")
        native = getattr(extension, row["symbol"])
        signature = inspect.signature(original)
        dispatch = row.get("ordered_dispatch")
        tagged = row.get("ordered_tag_dispatch")
        routes = dispatch_routes(original, dispatch) if dispatch else None
        tags = tagged_routes(original, tagged) if tagged else None
        route_index = row["parameters"].index(dispatch["owner"]) if dispatch else None

        def run_bound(values):
            if tags is not None:
                value = thaw_value(values[0])
                if type(value) is dict and set(value) == {tagged["key"], "value"}:
                    key = value[tagged["key"]]
                    if type(key) is str and key in tags and isinstance(value["value"], Mapping):
                        return native((value,), original.__globals__, original.__builtins__, tags[key])
                return original(*values)
            if routes is None:
                return native(values, original.__globals__, original.__builtins__)
            route = routes.get(type(values[route_index]), sys.maxsize)
            return native(values, original.__globals__, original.__builtins__, route)

        def pack(args, kwargs):
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            return tuple(bound.arguments[key] for key in row["parameters"])

        def run(*args, **kwargs):
            return run_bound(pack(args, kwargs))

        examples = fixtures[name]
        for args, kwargs in examples:
            assert outcome(original, args, kwargs) == outcome(run, args, kwargs), (name, args)
        if name == "targeted_destruction_node_capabilities":
            expected = object()
            with patch.object(module, "_targeted_destruction_capabilities", return_value=expected) as delegated:
                assert run(**examples[0][1]) is expected
                delegated.assert_called_once_with(**examples[0][1])
        if name == "owned_zone_exile_condition":
            assert run() is not run()
        if name == "_execute_single_intent":
            tap = executor.SetPermanentTappedIntent("slot", "A", True, "synthetic")
            with patch.object(executor.tap_state, "set_permanent_tapped", return_value=True) as apply:
                assert run(sink, tap) == original(sink, tap)
                assert apply.call_count == 2 and apply.call_args_list[0] == apply.call_args_list[1]
        samples = []
        for iteration in range(8):
            # Production adapters get already-bound arguments. Time the native
            # boundary after argument binding to avoid measuring inspect itself.
            selected = [(args, kwargs) for args, kwargs in examples if outcome(original, args, kwargs)[0] == "value"]
            packed = [pack(args, kwargs) for args, kwargs in selected]
            timings = {}
            for arm in (("rust", "python") if iteration % 2 else ("python", "rust")):
                start = perf_counter_ns()
                if arm == "rust":
                    if tags is not None:
                        for _ in range(2_000):
                            for values in packed:
                                run_bound(values)
                    elif routes is None:
                        for _ in range(2_000):
                            for values in packed:
                                native(values, original.__globals__, original.__builtins__)
                    else:
                        for _ in range(2_000):
                            for values in packed:
                                route = routes.get(type(values[route_index]), sys.maxsize)
                                native(values, original.__globals__, original.__builtins__, route)
                else:
                    for _ in range(2_000):
                        for args, kwargs in selected:
                            original(*args, **kwargs)
                timings[arm] = (perf_counter_ns() - start) / (2_000 * len(packed))
            samples.append(timings)
        checked[name] = {
            "cases": len(examples),
            "prepared_route_count": len(routes or tags or ()),
            "paired_ns_per_call": samples,
            "median_ns_per_call": {arm: median(pair[arm] for pair in samples) for arm in ("python", "rust")},
        }
    return {"source_commit": report["source_commit"], "library_sha256": sha256(library.read_bytes()).hexdigest(),
            "checks": checked}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.library.resolve(), json.loads(args.report.read_bytes()), args.repo.resolve())
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    for name, row in result["checks"].items():
        print(name, row["cases"], row["median_ns_per_call"])
