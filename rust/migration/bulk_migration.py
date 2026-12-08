"""Generate one pinned migration batch and verify it at a shared checkpoint."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha256
import importlib.machinery
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import perf_counter

from migration_inventory import git, inventory, read_blob


TOOLS = Path(__file__).resolve().parent
SCOPE = ("quorune", "server", "platform", "simctl.py")
GENERATED = {
    "portable": ("translation-report.json", "output_sha256"),
    "models": ("model-report.json", "output_sha256"),
    "browser": ("browser-report.json", "generated_sha256"),
    "module_initializers": ("module-initializer-report.json", "generated_sha256"),
}


def read_report(path, revision):
    value = json.loads(path.read_bytes())
    if value["source_commit"] != revision:
        raise ValueError(f"Report is from a different source revision: {path}")
    return value


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_report(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_step(output, name, command, cwd, *, env=None):
    log = output / f"{name}.log"
    start = perf_counter()
    with log.open("wb") as stream:
        result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
    elapsed = round(perf_counter() - start, 3)
    print(f"{name} exited {result.returncode} after {elapsed}s", flush=True)
    return {"command": [str(arg) for arg in command], "exit_code": result.returncode,
            "elapsed_seconds": elapsed, "log": str(log)}


def prepared_regions(baseline, backend, portable, models, browser, module_initializers, repo):
    ranges, blocked, comments = defaultdict(list), defaultdict(list), defaultdict(set)
    for row in backend["emitted"]:
        path, _ = row["function"].split(":", 1)
        ranges[path].append((row["line"], row["end"]))
    for row in portable["emitted_functions"]:
        ranges[row["path"]].append((row["begin"], row["end"]))
    for row in models.get("source_regions", ()):
        ranges[row["path"]].append((row["begin"], row["end"]))
    for row in browser["emitted"]:
        ranges[row["path"]].append((row["begin"], row["end"]))
    for row in browser.get("hosted", ()):
        ranges[row["path"]].append((row["begin"], row["end"]))
    for row in module_initializers["emitted"]:
        ranges[row["path"]].append((row["begin"], row["end"]))
    for row in module_initializers.get("preserved_comments", ()):
        comments[row["path"]].add(row["line"])
    for row in backend["unrepresented"]:
        path, name = row["function"].split(":", 1)
        blocked[path].append(("python", name, row["line"], row.get("end"), row["reason"]))
    for row in (*browser.get("hosted_blocked", ()), *browser["blocked"]):
        blocked[row["path"]].append(("browser", row.get("name"), row.get("begin"), row.get("end"), row["reason"]))
    for row in module_initializers["unrepresented"]:
        blocked[row["path"]].append(("python module", row["kind"], row["begin"], row["end"], row["reason"]))

    files, owners = [], defaultdict(lambda: {
        "files": 0, "baseline_lines": 0, "prepared_lines": 0,
        "blocked_function_lines": 0, "outside_located_function_ranges": 0, "preserved_comment_lines": 0,
    })
    repairs = {}
    with subprocess.Popen(("git", "-C", str(repo), "cat-file", "--batch"),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as blobs:
        for entry in baseline["files"]:
            path = entry["path"]
            weight = entry["baseline_nonblank_lines"]
            prepared, blocked_lines, preserved = 0, 0, 0
            if ranges[path] or blocked[path] or comments[path]:
                lines = read_blob(blobs, entry["blob"].encode()).splitlines()
                remaining = {index for index, line in enumerate(lines, 1) if line.strip()}
                for begin, end in ranges[path]:
                    if begin < 1 or end > len(lines) or end < begin:
                        raise ValueError(f"Candidate source range falls outside {path}")
                    remaining.difference_update(range(begin, end + 1))
                retained = remaining.intersection(comments[path])
                preserved = len(retained)
                remaining.difference_update(retained)
                prepared = weight - len(remaining)
                for language, name, begin, end, reason in blocked[path]:
                    affected = set()
                    if begin is not None and end is not None:
                        if not 1 <= begin <= end <= len(lines):
                            raise ValueError(f"Blocked source range falls outside {path}")
                        affected = remaining.intersection(range(begin, end + 1))
                        remaining.difference_update(affected)
                    batch = repairs.setdefault((language, reason), {
                        "language": language, "reason": reason, "blocked_function_lines": 0, "functions": [],
                    })
                    batch["blocked_function_lines"] += len(affected)
                    batch["functions"].append({"path": path, "name": name, "begin": begin, "end": end,
                                               "remaining_lines": len(affected)})
                blocked_lines = weight - prepared - len(remaining)
            outside_scanned_functions = weight - prepared - blocked_lines
            totals = owners[entry["owner"]]
            totals["files"] += 1
            totals["baseline_lines"] += weight
            totals["prepared_lines"] += prepared
            totals["blocked_function_lines"] += blocked_lines
            totals["outside_located_function_ranges"] += outside_scanned_functions
            totals["preserved_comment_lines"] += preserved
            files.append({"path": path, "baseline_lines": weight, "prepared_lines": prepared,
                          "unrepresented_lines": weight - prepared, "blocked_function_lines": blocked_lines,
                          "outside_located_function_ranges": outside_scanned_functions,
                          "preserved_comment_lines": preserved})
        blobs.stdin.close()
        if blobs.wait():
            raise ValueError("Git could not read the migration baseline")
    regions = {"prepared_lines": sum(row["prepared_lines"] for row in files), "owners": dict(owners), "files": files}
    queue = sorted(repairs.values(), key=lambda row: (-row["blocked_function_lines"], row["language"], row["reason"]))
    return regions, queue


def backend_artifact(args, revision, output, stages):
    if args.backend_receipt:
        receipt = read_report(args.backend_report, revision)
        build = json.loads(args.backend_receipt.read_bytes())
        if build["candidate_report_sha256"] != digest(args.backend_report) or build["binary_sha256"] != digest(args.backend_library):
            raise ValueError("The reused backend report or library does not match its verified build receipt")
        return receipt, args.backend_report.resolve(), args.backend_library.resolve()

    directory = output / "object-functions"
    report_path = directory / "object-function-report.json"
    name = "_quorune_object_functions"
    extension = ".pyd" if sys.platform == "win32" else importlib.machinery.EXTENSION_SUFFIXES[-1]
    library_path = directory / (name + extension)
    receipt_path = directory / "build-receipt.json"
    if args.reuse_prepared:
        report = read_report(report_path, revision)
        verify_generated_source(directory, report, "generated_sha256", "object functions")
        previous = read_report(output / "sweep.json", revision)
        stages["object_functions"] = previous["stages"]["object_functions"]
        if previous["prepared"] and digest(report_path) != previous["backend_report_sha256"]:
            raise ValueError("The prepared sweep does not match its backend report")
        if previous.get("backend_binary_sha256") is not None:
            build = json.loads(receipt_path.read_bytes())
            if (build["binary_sha256"] != previous["backend_binary_sha256"]
                    or build["binary_sha256"] != digest(library_path)
                    or build["candidate_report_sha256"] != digest(report_path)):
                raise ValueError("The prepared sweep does not match its built backend library")
            if "backend_build" in previous["stages"]:
                stages["backend_build"] = previous["stages"]["backend_build"]
            return report, report_path, library_path
    else:
        command = [sys.executable, "-B", TOOLS / "batch_object_functions.py", "--repo", args.repo,
                   "--revision", revision, "--output", directory, "--methods", "--generation-bodies",
                   "--link-local-calls", "--shard-lines", str(args.shard_lines)]
        for prefix in SCOPE:
            command.extend(("--prefix", prefix))
        stages["object_functions"] = run_step(output, "object-functions", command, args.repo)
        if stages["object_functions"]["exit_code"] != 0:
            raise RuntimeError(f"Bulk backend generation failed: {stages['object_functions']['log']}")
        report = read_report(report_path, revision)
    library = None
    if args.verify or args.build_backend:
        environment_target = os.environ.get("CARGO_TARGET_DIR")
        target = Path(environment_target).resolve() if environment_target else directory / "target"
        stages["backend_build"] = run_step(output, "backend-build", [
            args.cargo, "build", "--release", "--offline", "--manifest-path", directory / "Cargo.toml",
            "--target-dir", target, "--jobs", str(args.jobs),
        ], args.repo, env={**os.environ, "PYO3_PYTHON": sys.executable})
        if stages["backend_build"]["exit_code"] != 0:
            raise RuntimeError(f"Bulk backend compilation failed: {stages['backend_build']['log']}")
        library = library_path
        if sys.platform == "win32":
            shutil.copyfile(target / "release" / (name + ".dll"), library)
        else:
            suffix = ".dylib" if sys.platform == "darwin" else ".so"
            shutil.copyfile(target / "release" / ("lib" + name + suffix), library)
        write_report(receipt_path, {
            "candidate_report_sha256": digest(report_path), "binary_sha256": digest(library),
        })
    return report, report_path, library


def application_receipt(path, revision, library_hash, trace=None):
    execution = read_report(path, revision)
    if execution["mode"] != "execute" or execution["library_sha256"] != library_hash:
        raise ValueError("The application receipt does not describe the verified native candidate library")
    routes = execution["readers"]
    if trace is not None and set(routes) != {row["function"] for row in trace["witnesses"]}:
        raise ValueError("The application receipt does not exercise the requested reachability selection")
    return {
        "passed": execution["tests_passed"] and not execution["mismatches"], "tests": execution["tests_run"],
        "test_elapsed_seconds": execution.get("test_elapsed_seconds"),
        "failed_tests": execution.get("failed_tests", []),
        "selected": len(routes), "reached": sum(row["executed"] > 0 for row in routes.values()),
        "native_calls": sum(row["executed"] for row in routes.values()),
        "unreached": sorted(name for name, row in routes.items() if not row["executed"]),
        "receipt": str(path.resolve()), "receipt_sha256": digest(path),
    }


def verify_missing(joint, receipts, revision, library_hash):
    missing = set(joint["unreached"])
    resolved, evidence = set(), []
    for path in receipts:
        focused = application_receipt(path, revision, library_hash)
        if not focused["passed"]:
            raise ValueError(f"Expected a passing focused test receipt: {path}")
        run = read_report(path, revision)
        reached = {name for name, row in run["readers"].items() if row["executed"] > 0}
        newly_reached = (missing & reached) - resolved
        if newly_reached:
            resolved.update(newly_reached)
            evidence.append({"receipt": focused["receipt"], "receipt_sha256": focused["receipt_sha256"],
                             "functions": sorted(newly_reached)})
    return {"reached": len(resolved), "unreached": sorted(missing - resolved), "receipts": evidence}


def verify_generated_source(directory, report, checksum, name):
    if file_checksums := report.get("generated_file_sha256"):
        directory = directory.resolve()
        for relative, expected in file_checksums.items():
            source = (directory / relative).resolve()
            if not source.is_relative_to(directory) or digest(source) != expected:
                raise ValueError(f"Prepared shard source differs for {name}: {relative}")
        if sha256(json.dumps(file_checksums, sort_keys=True).encode()).hexdigest() != report[checksum]:
            raise ValueError(f"Prepared shard manifest does not match the {name} report")
    elif sha256((directory / "src" / "lib.rs").read_text(encoding="utf-8").encode()).hexdigest() != report[checksum]:
        raise ValueError(f"Prepared crate source does not match the {name} report")


def generated_report(directory, name, revision):
    filename, checksum = GENERATED[name]
    report = read_report(directory / filename, revision)
    if hosted_checksum := report.get("hosted_generated_sha256"):
        if digest(directory / "hosted" / "src" / "lib.rs") != hosted_checksum:
            raise ValueError("Prepared hosted browser source differs from its report")
    verify_generated_source(directory, report, checksum, name)
    return report


def check_generated(args, output, directories, browser, backend_report, stages):
    crates = {"object_functions": backend_report.parent, **directories}
    commands = {
        name: [args.cargo, "check", "--offline", "--jobs", str(args.jobs),
               "--manifest-path", directory / "Cargo.toml"]
        for name, directory in crates.items()
    }
    if browser.get("hosted_generated_sha256"):
        commands["browser_hosted"] = [args.cargo, "check", "--offline", "--target", "wasm32-unknown-unknown",
                                       "--manifest-path", directories["browser"] / "hosted" / "Cargo.toml"]
    environment = {**os.environ, "PYO3_PYTHON": sys.executable}
    for name, command in commands.items():
        stage = f"{name}_check"
        stages[stage] = run_step(output, stage, command, args.repo, env=environment)
    return all(stages[f"{name}_check"]["exit_code"] == 0 for name in commands)


def audit_command(reader, library, backend_report, receipt, tests):
    return [sys.executable, "-B", TOOLS / "audit_object_readers.py", "--repo", reader,
            "--library", library, "--report", backend_report, "--execute", "--max-calls", "8",
            "--output", receipt, *(part for test in tests for part in ("--test", test))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--backend-only", action="store_true", help="Generate only engine, compiler, server, persistence and CLI code")
    parser.add_argument("--backend-report", type=Path)
    parser.add_argument("--backend-library", type=Path)
    parser.add_argument("--backend-receipt", type=Path)
    parser.add_argument("--observed-types", type=Path)
    parser.add_argument("--reuse-prepared", action="store_true", help="Resume using already generated crates in --output")
    parser.add_argument("--refresh-stage", action="append", default=[], choices=tuple(GENERATED),
                        help="Regenerate a specific stage when resuming a sweep")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--verify", action="store_true", help="Run a grouped application checkpoint after generation")
    checks.add_argument("--check-generated", action="store_true", help="Type-check all generated crates without running the app")
    checks.add_argument("--build-backend", action="store_true", help="Build the prepared backend extension without application tests")
    parser.add_argument("--reader-repo", type=Path, help="An isolated checkout at the selected source revision")
    parser.add_argument("--reachability", type=Path, help="Exact-source reachability receipt for the grouped tests")
    parser.add_argument("--test", action="append", default=[])
    parser.add_argument("--execution-receipt", type=Path, help="Reuse an existing joint execution receipt")
    parser.add_argument("--focused-receipt", type=Path, action="append", default=[],
                        help="Verify unreached owners using an exact native library receipt")
    parser.add_argument("--retry-test", action="append", default=[],
                        help="After a passing joint run, retry only owners still unreached with these tests")
    parser.add_argument("--shard-lines", type=int, default=18_000)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--cargo", default="cargo")
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    supplied_backend = (args.backend_report, args.backend_library, args.backend_receipt)
    if any(supplied_backend) and not all(supplied_backend):
        parser.error("reusing a backend needs its source report, library, and verified build receipt")
    if args.build_backend and any(supplied_backend):
        parser.error("--build-backend builds the backend generated by this sweep")
    if args.verify and not (args.execution_receipt or args.reader_repo and args.reachability and args.test):
        parser.error("verification needs a joint execution receipt or a reader checkout, reachability report, and tests")
    if args.execution_receipt and not all(supplied_backend):
        parser.error("reusing an application receipt needs the original backend report, library, and build receipt")
    if args.reuse_prepared and args.verify and not all(supplied_backend):
        parser.error("application verification of a prepared sweep needs the original backend build receipt")
    if args.refresh_stage and not args.reuse_prepared:
        parser.error("--refresh-stage requires --reuse-prepared")
    if args.backend_only and "browser" in args.refresh_stage:
        parser.error("--backend-only excludes the browser stage")
    if args.retry_test and (not args.verify or not args.reader_repo):
        parser.error("retry tests require verification and the exact reader checkout")
    if args.jobs < 1 or args.shard_lines < 1:
        parser.error("use positive build parallelism and shard limits")

    args.repo = args.repo.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    baseline = inventory(args.repo, args.revision, backend_only=args.backend_only)
    revision = baseline["source_commit"]
    previous = read_report(output / "sweep.json", revision) if args.reuse_prepared else None
    if previous is not None and previous.get("scope", "application") != baseline["scope"]:
        raise ValueError("The prepared sweep has a different source scope")
    write_report(output / "inventory.json", baseline)
    stages = {}
    backend, backend_report, library = backend_artifact(args, revision, output, stages)
    backend_hash = digest(backend_report)
    library_hash = digest(library) if library else None

    directories = {name: output / name for name in GENERATED if not args.backend_only or name != "browser"}
    common = ("--repo", args.repo, "--revision", revision)
    portable = [sys.executable, "-B", TOOLS / "batch_translate.py", *common, "--output",
                directories["portable"], "--infer-primitives", "--project-readers", "--link-local"]
    if args.observed_types:
        portable.extend(("--observed-types", args.observed_types.resolve()))
    generation = {
        "portable": portable,
        "models": [sys.executable, "-B", TOOLS / "batch_models.py", *common, "--output", directories["models"]],
        "module_initializers": [
            sys.executable, "-B", TOOLS / "batch_module_initializers.py", *common,
            "--output", directories["module_initializers"],
        ],
    }
    if "browser" in directories:
        generation["browser"] = [args.node, TOOLS / "batch_browser.mjs", args.repo, revision, directories["browser"]]
    if previous is not None:
        if previous["prepared"]:
            if previous["backend_report_sha256"] != backend_hash:
                raise ValueError("The prepared sweep does not match the supplied backend report")
            attaching_first_build = args.build_backend and previous["backend_binary_sha256"] is None
            if not attaching_first_build and previous["backend_binary_sha256"] != library_hash:
                raise ValueError("The prepared sweep does not match the supplied backend library")
        stages.update((name, previous["stages"][name]) for name in generation
                      if name not in args.refresh_stage and previous["stages"].get(name, {}).get("exit_code") == 0)
    with ThreadPoolExecutor(max_workers=len(generation)) as executor:
        generated = {name: executor.submit(run_step, output, name, command, args.repo)
                     for name, command in generation.items() if name not in stages}
        stages.update((name, task.result()) for name, task in generated.items())
    if any(stages[name]["exit_code"] for name in generation):
        write_report(output / "sweep.json", {"source_commit": revision, "scope": baseline["scope"],
                                            "stages": stages, "prepared": False})
        raise SystemExit("A candidate generator failed. See the recorded stage logs.")

    reports = {name: generated_report(directory, name, revision) for name, directory in directories.items()}
    portable_report = reports["portable"]
    model_report = reports["models"]
    browser_report = reports.get("browser", {"emitted": (), "blocked": ()})
    module_report = reports["module_initializers"]
    regions, repairs = prepared_regions(
        baseline, backend, portable_report, model_report, browser_report, module_report, args.repo,
    )
    write_report(output / "source-regions.json", regions)
    repair_report = output / "repair-queue.json"
    write_report(repair_report, {"source_commit": revision, "source_tree": baseline["source_tree"], "scope": baseline["scope"],
                               "owners": regions["owners"], "generator_blockers": repairs})
    result = {
        "source_commit": revision, "source_tree": baseline["source_tree"], "scope": baseline["scope"], "prepared": True,
        "baseline_lines": baseline["baseline_weight"], "prepared_candidate_lines": regions["prepared_lines"],
        "prepared_candidate_percent": round(100 * regions["prepared_lines"] / baseline["baseline_weight"], 3),
        "generated_object_functions": len(backend["emitted"]), "generated_portable_functions": len(portable_report["emitted_functions"]),
        "generated_model_types": len(model_report["emitted"]), "generated_browser_functions": len(browser_report["emitted"]),
        "generated_hosted_browser_functions": sum(not row.get("module_initializer") for row in browser_report.get("hosted", ())),
        "generated_browser_module_initializers": sum(bool(row.get("module_initializer")) for row in browser_report.get("hosted", ())),
        "generated_module_initializers": len(module_report["emitted"]),
        "preserved_comment_lines": sum(row["preserved_comment_lines"] for row in regions["files"]),
        "backend_report_sha256": backend_hash, "backend_binary_sha256": library_hash,
        "repair_queue_sha256": digest(repair_report),
        "stages": stages,
    }
    if args.build_backend:
        result["backend_library"] = str(library)
        result["backend_build_receipt"] = str(library.with_name("build-receipt.json"))
        if previous is not None and previous.get("generated_typecheck_passed") and not args.refresh_stage:
            result["generated_typecheck_passed"] = True
            stages.update((name, stage) for name, stage in previous["stages"].items() if name.endswith("_check"))
    write_report(output / "sweep.json", result)
    if args.check_generated:
        result["generated_typecheck_passed"] = check_generated(args, output, directories, browser_report, backend_report, stages)
        write_report(output / "sweep.json", result)
        if not result["generated_typecheck_passed"]:
            raise SystemExit("A generated crate failed type checking. See the sweep receipt and stage logs.")
    if args.verify:
        reader = args.reader_repo.resolve() if args.reader_repo else None
        if reader and git(reader, "rev-parse", "HEAD").decode().strip() != revision:
            raise ValueError("Grouped application tests require the exact baseline checkout")
        for name, directory in directories.items():
            stages[f"{name}_tests"] = run_step(output, f"{name}-tests", [
                args.cargo, "check" if name == "module_initializers" else "test",
                "--offline", "--manifest-path", directory / "Cargo.toml",
            ], args.repo, env={**os.environ, "PYO3_PYTHON": sys.executable})
        if browser_report.get("hosted_generated_sha256"):
            stages["browser_hosted_check"] = run_step(output, "browser-hosted-check", [
                args.cargo, "check", "--offline", "--target", "wasm32-unknown-unknown",
                "--manifest-path", directories["browser"] / "hosted" / "Cargo.toml",
            ], args.repo)
        receipt = args.execution_receipt
        trace = read_report(args.reachability, revision) if args.reachability else None
        if receipt is None:
            receipt = output / "joint-application-execution.json"
            receipt.unlink(missing_ok=True)
            command = audit_command(reader, library, backend_report, receipt, args.test)
            command.extend(("--selection-from", args.reachability.resolve(), "--selection-limit", str(len(trace["witnesses"]))))
            stages["application"] = run_step(output, "application-tests", command, reader)
        if receipt.is_file():
            joint = application_receipt(receipt, revision, library_hash, trace)
            result["joint_application_tests"] = joint
            if joint["passed"] and joint["unreached"] and (args.focused_receipt or args.retry_test):
                focused = verify_missing(joint, args.focused_receipt, revision, library_hash)
                if focused["unreached"] and args.retry_test:
                    retry = output / "focused-application-execution.json"
                    retry.unlink(missing_ok=True)
                    selection = output / "focused-application-selection.json"
                    write_report(selection, {"source_commit": revision, "tests_passed": True,
                                             "witnesses": [{"function": name} for name in focused["unreached"]]})
                    command = audit_command(reader, library, backend_report, retry, args.retry_test)
                    command.extend(("--selection-from", selection, "--selection-limit", str(len(focused["unreached"]))))
                    stages["application_retry"] = run_step(output, "focused-application-tests", command, reader)
                    if retry.is_file() and application_receipt(retry, revision, library_hash)["passed"]:
                        focused = verify_missing(joint, [*args.focused_receipt, retry], revision, library_hash)
                result["focused_application_tests"] = focused
        write_report(output / "sweep.json", result)
    print(f"Prepared {result['prepared_candidate_lines']}/{result['baseline_lines']} baseline lines. Receipt: {output / 'sweep.json'}")
    if args.verify:
        joint = result.get("joint_application_tests", {})
        focused = result.get("focused_application_tests", joint)
        if (any(stage["exit_code"] for name, stage in stages.items() if name not in {"application", "application_retry"})
                or not joint.get("passed") or focused.get("unreached")):
            raise SystemExit("Grouped verification has issues. See the sweep receipt and stage logs.")


if __name__ == "__main__":
    main()
