"""Exercise selected generated functions during ordinary application tests."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import replace
from functools import partial
from hashlib import sha256
import importlib
import importlib.util
import inspect
import json
from os.path import normcase, normpath
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import mkdtemp
from time import perf_counter_ns
import unittest
from unittest.mock import patch
from verify_object_functions import original_function, source_region


def extension_module(library):
    spec = importlib.util.spec_from_file_location("_quorune_object_functions", library)
    extension = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extension)
    return extension


def source_row(repo, identity, row):
    relative, name = identity.split(":", 1)
    module = importlib.import_module(relative.removesuffix(".py").replace("/", "."))
    owner = original_function(module, name)
    source = source_region(owner)
    if sha256(source.encode()).hexdigest() != row["source_sha256"]:
        raise ValueError(f"Source changed since candidate generation: {identity}")
    location = Path(inspect.getfile(owner)).resolve()
    if not location.is_relative_to(repo):
        raise ValueError(f"Reader loaded outside the specified repository: {identity}")
    return owner


def load_migration_binding():
    runtime = Path(__file__).resolve().parents[2] / "quorune" / "migration_bindings.py"
    spec = importlib.util.spec_from_file_location("_quorune_migration_binding_tools", runtime)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.bind_generated_owner


bind_generated_owner = load_migration_binding()


def original_call_arguments(original, arguments):
    parameters = inspect.signature(original, follow_wrapped=False).parameters
    kinds = [(index, name, parameters[name].kind) for index, name in enumerate(arguments)]

    def prepare(values):
        positional, keywords = [], {}
        for index, name, kind in kinds:
            value = values[index]
            if kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
                positional.append(value)
            elif kind is inspect.Parameter.VAR_POSITIONAL:
                positional.extend(value)
            elif kind is inspect.Parameter.KEYWORD_ONLY:
                keywords[name] = value
            else:
                keywords.update(value)
        return positional, keywords

    return prepare


def equal(left, right):
    if left is right:
        return True
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return tuple(left) == tuple(right) and all(equal(left[key], right[key]) for key in left)
    if type(left) in (list, tuple):
        return len(left) == len(right) and all(equal(a, b) for a, b in zip(left, right))
    return bool(left == right)


class ReaderAudit:
    def __init__(self, targets, maximum_calls):
        self.targets = targets
        self.maximum_calls = maximum_calls
        self.active = {}
        self.errors = []
        self.results = {target["id"]: {"compared": 0, "skipped_none": 0, "rust_ns": []}
                        for target in targets.values()}

    def profile(self, frame, event, value):
        if event not in {"call", "return"}:
            return
        target = self.targets.get(frame.f_code)
        if target is None:
            return
        result = self.results[target["id"]]
        if event == "call":
            if result["compared"] >= self.maximum_calls:
                return
            self.active[frame] = tuple(frame.f_locals[name] for name in target["parameters"])
            return
        if frame not in self.active:
            return
        arguments = self.active.pop(frame)
        if value is None:
            # A Python profile return can signal an exception or a None return.
            result["skipped_none"] += 1
            return
        original = target["original"]
        try:
            start = perf_counter_ns()
            rust = target["native"](arguments, original.__globals__, original.__builtins__)
            result["rust_ns"].append(perf_counter_ns() - start)
            if not equal(value, rust):
                self.errors.append({"function": target["id"], "failure": "different result"})
        except Exception as error:
            self.errors.append({"function": target["id"], "failure": type(error).__name__})
        result["compared"] += 1


def prepare_candidate(target, metrics, *, record_calls, reference):
    relative, qualified_name = target["id"].split(":", 1)
    module = importlib.import_module(relative.removesuffix(".py").replace("/", "."))
    owner = module
    *containers, name = qualified_name.split(".")
    for container in containers:
        owner = getattr(owner, container)
    descriptor = inspect.getattr_static(owner, name)
    original, native = target["original"], target["native"]
    timing_limit = target.get("timing_limit", 100)
    prepare_original = original_call_arguments(original, target["parameters"]) if reference else None

    def measured(values, source_globals, source_builtins):
        metrics["executed"] += 1
        if prepare_original is not None:
            positional, keywords = prepare_original(values)
        timed = len(metrics["rust_ns"]) < timing_limit
        start = perf_counter_ns() if timed else 0
        try:
            if prepare_original is not None:
                return original(*positional, **keywords)
            return native(values, source_globals, source_builtins)
        finally:
            if timed:
                metrics["rust_ns"].append(perf_counter_ns() - start)

    invoke = bind_generated_owner(original, measured if record_calls or reference else native, target["parameters"])
    if isinstance(descriptor, property):
        replacement = descriptor.getter(invoke)
    elif isinstance(descriptor, (classmethod, staticmethod)):
        replacement = type(descriptor)(invoke)
    else:
        replacement = invoke
    return module, owner, name, replacement, original, invoke


def install_candidate(resources, target, metrics, *, record_calls=True, reference=False):
    install_candidates(resources, (target,), {target["id"]: metrics}, record_calls=record_calls, reference=reference)


def install_candidates(resources, targets, results, *, record_calls=True, reference=False):
    """Install exact entry points and update their registered aliases in one pass."""
    bindings = [
        prepare_candidate(target, results[target["id"]], record_calls=record_calls, reference=reference)
        for target in targets
    ]
    aliases = {}
    module_aliases = defaultdict(dict)
    for module, owner, name, replacement, original, invoke in bindings:
        resources.enter_context(patch.object(owner, name, replacement))
        if owner is module:
            aliases[id(original)] = invoke
            module_aliases[module][id(original)] = invoke
    if not aliases:
        return
    for module_name, namespace in tuple(sys.modules.items()):
        if not module_name.startswith(("quorune.", "server.")) or namespace is None:
            continue
        owned = module_aliases.get(namespace)
        for attribute, value in tuple(vars(namespace).items()):
            if attribute.startswith("__"):
                continue
            replacement = aliases.get(id(value))
            if replacement is not None:
                resources.enter_context(patch.object(namespace, attribute, replacement))
            elif type(value) is tuple and any(id(item) in aliases for item in value):
                routes = tuple(aliases.get(id(item), item) for item in value)
                resources.enter_context(patch.object(namespace, attribute, routes))
            elif type(value) is type and value.__module__ == module_name:
                rebind_class_members(resources, value, aliases)
            elif owned and type(value) is dict and any(id(item) in owned for item in value.values()):
                routes = {key: owned.get(id(item), item) for key, item in value.items()}
                resources.enter_context(patch.object(namespace, attribute, routes))
            elif owned and type(value) is partial:
                callback = rebind_partial(value, owned)
                if callback is not None:
                    resources.enter_context(patch.object(namespace, attribute, callback))
    install_effect_family_candidates(resources, aliases)


def rebind_class_members(resources, owner, aliases):
    for name, binding in tuple(vars(owner).items()):
        replacement = aliases.get(id(binding))
        if isinstance(binding, (classmethod, staticmethod)):
            callback = aliases.get(id(binding.__func__))
            if callback is not None:
                replacement = type(binding)(callback)
        elif isinstance(binding, property):
            callback = aliases.get(id(binding.fget))
            if callback is not None:
                replacement = binding.getter(callback)
        if replacement is not None:
            resources.enter_context(patch.object(owner, name, replacement))


def rebind_partial(value, aliases):
    arguments = tuple(aliases.get(id(item), item) for item in value.args)
    keywords = {key: aliases.get(id(item), item) for key, item in value.keywords.items()}
    if (id(value.func) not in aliases and not any(id(item) in aliases for item in value.args)
            and not any(id(item) in aliases for item in value.keywords.values())):
        return None
    callback = partial(aliases.get(id(value.func), value.func), *arguments, **keywords)
    callback.__dict__.update(value.__dict__)
    return callback


def install_effect_family_candidates(resources, aliases):
    registry = sys.modules.get("quorune.effect_runtime.registry")
    if registry is None:
        return
    replacements = {
        family.family_id: replace(family, apply=aliases[id(family.apply)])
        for family in registry.FAMILIES if id(family.apply) in aliases
    }
    if replacements:
        resources.enter_context(patch.object(registry, "FAMILIES", tuple(
            replacements.get(family.family_id, family) for family in registry.FAMILIES
        )))
        resources.enter_context(patch.object(registry, "_BY_OPERATION", {
            operation: replacements.get(family.family_id, family)
            for operation, family in registry._BY_OPERATION.items()
        }))


def primitive_shape(value):
    kind = type(value)
    if kind in (int, bool, str):
        return kind.__name__
    if kind is dict and 0 < len(value) <= 128:
        item = type(next(iter(value.values())))
        if item in (int, bool, str) and all(type(key) is str and type(entry) is item for key, entry in value.items()):
            return f"dict[str, {item.__name__}]"
        return None
    if kind not in (list, tuple) or not 0 < len(value) <= 128:
        return None
    element = type(value[0])
    if element not in (int, bool, str) or any(type(item) is not element for item in value):
        return None
    return f"list[{element.__name__}]" if kind is list else f"tuple[{element.__name__}, ...]"


def record_reachability(args, repo, report):
    selected = {}
    for row in report["emitted"]:
        relative, qualified_name = row["function"].split(":", 1)
        if (row.get("ordered_dispatch") or row.get("ordered_tag_dispatch")
                or not any(relative.startswith(prefix) for prefix in args.record_prefix)):
            continue
        selected[(normcase(normpath(repo / relative)), qualified_name)] = row
    if not selected:
        raise ValueError("The requested prefixes have no generated candidates")
    codes = {}
    calls = {}
    typed_attempts = Counter()
    typed_calls = {}
    shapes = {}
    sample_limit = args.record_call_types

    def profile(frame, event, _value):
        if event == "return" and sample_limit and frame in typed_calls:
            function, arguments = typed_calls.pop(frame)
            result = primitive_shape(_value)
            if result is not None:
                shapes.setdefault(function, Counter())[(arguments, result)] += 1
            return
        if event != "call":
            return
        code = frame.f_code
        if code not in codes:
            identity = (normcase(normpath(code.co_filename)), code.co_qualname)
            codes[code] = selected.get(identity)
        row = codes[code]
        if row is not None:
            function = row["function"]
            calls[function] = calls.get(function, 0) + 1
            if (sample_limit and sample_limit > typed_attempts[function]
                    and "." not in function.rsplit(":", 1)[-1] and row["parameters"]):
                typed_attempts[function] += 1
                values = frame.f_locals
                arguments = tuple(primitive_shape(values.get(name)) for name in row["parameters"])
                if None not in arguments:
                    typed_calls[frame] = function, arguments

    suite = unittest.defaultTestLoader.loadTestsFromNames(args.test)
    previous = sys.getprofile()
    sys.setprofile(profile)
    try:
        tests = unittest.TextTestRunner(verbosity=1).run(suite)
    finally:
        sys.setprofile(previous)
    witnesses = []
    for row in selected.values():
        identity = row["function"]
        if identity in calls:
            source_row(repo, identity, row)
            witnessed = {"function": identity, "python_calls": calls[identity],
                         "baseline_lines": row["baseline_lines"], "source_sha256": row["source_sha256"]}
            if identity in shapes:
                witnessed["primitive_signatures"] = [
                    {"arguments": dict(zip(row["parameters"], inputs, strict=True)), "result": result, "calls": count}
                    for (inputs, result), count in shapes[identity].most_common()
                ]
            witnesses.append(witnessed)
    witnesses.sort(key=lambda row: (-row["baseline_lines"], -row["python_calls"], row["function"]))
    result = {"source_commit": report["source_commit"], "mode": "record",
              "candidate_count": len(selected), "tests_run": tests.testsRun, "tests_passed": tests.wasSuccessful(),
              "witnesses": witnesses}
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    if not tests.wasSuccessful() or not witnesses:
        raise SystemExit("The Python reachability controls did not pass or reached no selected candidate")
    print(f"{len(witnesses)} generated functions reached in {sum(calls.values())} normal Python calls")


def run(args):
    repo = args.repo.resolve()
    sys.path[:0] = [str(repo), str(repo / "tests")]
    report = json.loads(args.report.read_bytes())
    if args.record_prefix:
        record_reachability(args, repo, report)
        return
    library = args.library.resolve()
    extension = extension_module(library)
    readers = list(args.reader)
    if args.selection_from:
        evidence = json.loads(args.selection_from.read_bytes())
        if evidence["source_commit"] != report["source_commit"] or not evidence["tests_passed"]:
            raise ValueError("The reachability report does not match the candidate source and passed tests")
        selected = evidence["witnesses"][args.selection_offset:args.selection_offset + args.selection_limit]
        if not selected:
            raise ValueError("The selected reachability interval is empty")
        readers.extend(row["function"] for row in selected)
    manifest = {row["function"]: row for row in report["emitted"]}
    targets = {}
    for identity in dict.fromkeys(readers):
        row = manifest.get(identity)
        if row is None or row.get("ordered_dispatch") or row.get("ordered_tag_dispatch"):
            raise ValueError(f"No ordinary generated candidate for {identity}")
        original = source_row(repo, identity, row)
        targets[original.__code__] = {"id": identity, "original": original, "parameters": row["parameters"],
                                      "native": getattr(extension, row["symbol"]), "timing_limit": args.max_calls}
    audit = ReaderAudit(targets, args.max_calls)
    with ExitStack() as resources:
        if args.execute:
            for target in targets.values():
                metrics = audit.results[target["id"]]
                metrics["executed"] = 0
            install_candidates(resources, targets.values(), audit.results)
        suite = unittest.defaultTestLoader.loadTestsFromNames(args.test)
        previous = sys.getprofile()
        if not args.execute:
            sys.setprofile(audit.profile)
        started = perf_counter_ns()
        try:
            tests = unittest.TextTestRunner(verbosity=1).run(suite)
        finally:
            if not args.execute:
                sys.setprofile(previous)
        elapsed = round((perf_counter_ns() - started) / 1_000_000_000, 3)
    checked = {
        name: {"compared": metrics["compared"], "executed": metrics.get("executed", 0),
               "skipped_none": metrics["skipped_none"],
               "median_observed_rust_ns": median(metrics["rust_ns"]) if metrics["rust_ns"] else None}
        for name, metrics in audit.results.items()
    }
    mode = "execute" if args.execute else "shadow"
    result = {"source_commit": report["source_commit"], "library_sha256": sha256(library.read_bytes()).hexdigest(),
              "mode": mode,
              "tests_run": tests.testsRun, "tests_passed": tests.wasSuccessful(), "readers": checked,
              "test_elapsed_seconds": elapsed,
              "test_targets": args.test, "failed_tests": [test.id() for test, _ in tests.failures + tests.errors],
              "mismatches": audit.errors}
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    count = "executed" if args.execute else "compared"
    if audit.errors or not tests.wasSuccessful() or any(not metrics[count] for metrics in checked.values()):
        raise SystemExit("Reader parity was incomplete or differed from the original application")
    print(f"{sum(metrics[count] for metrics in checked.values())} normal application calls {count}")


def run_sweep(args):
    """Qualify successive ranges in fresh interpreters with separate receipts."""
    reachability = json.loads(args.selection_from.read_bytes())
    manifest = json.loads(args.report.read_bytes())
    if reachability["source_commit"] != manifest["source_commit"] or not reachability["tests_passed"]:
        raise ValueError("The sweep requires passing reachability evidence at the candidate source")
    stop = min(len(reachability["witnesses"]), args.selection_offset + args.selection_limit)
    if args.selection_offset >= stop:
        raise ValueError("The selected reachability interval is empty")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix=output.stem + "-", dir=output.parent))
    common = [
        sys.executable, "-B", str(Path(__file__).resolve()), "--repo", str(args.repo.resolve()),
        "--library", str(args.library.resolve()), "--report", str(args.report.resolve()),
        "--execute", "--selection-from", str(args.selection_from.resolve()),
    ]
    common.extend(part for test in args.test for part in ("--test", test))
    batches = []
    summary = {"source_commit": manifest["source_commit"], "selection_offset": args.selection_offset,
               "selection_stop": stop, "sweep_completed": False, "batches": batches}
    for start in range(args.selection_offset, stop, args.batch_size):
        limit = min(args.batch_size, stop - start)
        child = directory / f"batch-{start}.json"
        log = child.with_suffix(".log")
        with log.open("wb") as stream:
            result = subprocess.run([
                *common, "--selection-offset", str(start), "--selection-limit", str(limit),
                "--output", str(child),
            ], cwd=args.repo, stdout=stream, stderr=subprocess.STDOUT, check=False)
        receipt = json.loads(child.read_bytes()) if child.is_file() else {}
        readers = receipt.get("readers", {})
        exercised = [name for name, metrics in readers.items() if metrics["executed"]]
        batches.append({
            "offset": start,
            "selected": limit,
            "return_code": result.returncode,
            "tests_passed": receipt.get("tests_passed", False),
            "functions_executed": len(exercised),
            "native_calls": sum(metrics["executed"] for metrics in readers.values()),
            "receipt": str(child) if child.is_file() else None,
            "log": str(log),
        })
        output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"Rows {start} to {start + limit - 1}: {len(exercised)}/{limit} reached", flush=True)
    summary["sweep_completed"] = True
    output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if any(batch["return_code"] for batch in batches):
        raise SystemExit("At least one candidate batch has a failing test or an unreached owner")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--reader", action="append", default=[], help="Exact path:function for an application owner")
    parser.add_argument("--record-prefix", action="append", default=[],
                        help="Observe matching Python owners and rank the reachable generated functions")
    parser.add_argument("--record-call-types", type=int, default=0,
                        help="Sample exact primitive input and result shapes during reachability checks")
    parser.add_argument("--selection-from", type=Path, help="Use witnessed function names from a reachability report")
    parser.add_argument("--selection-limit", type=int, default=20, help="Limit automatically selected functions")
    parser.add_argument("--selection-offset", type=int, default=0, help="Skip this many ranked witnessed functions")
    parser.add_argument("--batch-size", type=int, default=0, help="Use a fresh test interpreter for each selected range")
    parser.add_argument("--test", action="append", required=True, help="unittest test name")
    parser.add_argument("--execute", action="store_true",
                        help="Use Rust as the owner under test instead of shadowing a read-only owner")
    parser.add_argument("--max-calls", type=int, default=100)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    if options.max_calls < 1 or options.selection_limit < 1 or options.selection_offset < 0:
        parser.error("use positive call and selection limits and a nonnegative offset")
    if options.record_call_types < 0 or (options.record_call_types and not options.record_prefix):
        parser.error("type observations require a nonnegative sample count and --record-prefix")
    if options.batch_size < 0 or (options.batch_size and (
        not options.execute or not options.selection_from or options.reader or options.record_prefix
    )):
        parser.error("batch execution needs --execute and a reachability selection range")
    if options.record_prefix:
        if options.reader or options.selection_from or options.execute:
            parser.error("reachability uses --record-prefix independently of extension execution")
    elif not options.library or not (options.reader or options.selection_from):
        parser.error("an extension audit needs a library and at least one selected function")
    if options.batch_size:
        run_sweep(options)
    else:
        run(options)
