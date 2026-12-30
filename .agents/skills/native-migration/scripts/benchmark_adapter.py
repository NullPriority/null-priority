"""Measure one authored fixed trace through the native CLI and scoped PyO3 adapter."""

import argparse
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def stats(values):
    ordered = sorted(values)
    if not ordered:
        return {"samples": 0, "median_ms": None, "p95_ms": None}
    return {
        "samples": len(ordered),
        "median_ms": median(ordered),
        "p95_ms": ordered[ceil(0.95 * len(ordered)) - 1],
    }


def milliseconds(ns):
    return ns / 1_000_000


def call(binary, arguments, timeout):
    begin = perf_counter_ns()
    result = subprocess.run(
        [str(binary), *map(str, arguments)], capture_output=True, check=False, timeout=timeout,
    )
    try:
        receipt = json.loads(result.stdout)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"native subprocess exited {result.returncode} without a receipt") from error
    return result.returncode, receipt, milliseconds(perf_counter_ns() - begin)


def read_fixture(manifest, artifact):
    source = load(manifest)
    if source.get("version") != 1 or source.get("review_profile") != "commander_review":
        raise ValueError("benchmark requires a sealed Commander Review fixture")
    if load(artifact).get("fingerprint") != source.get("catalog_fingerprint"):
        raise ValueError("fixture uses another catalog")
    paths = {field: (manifest.parent / source[field]).resolve() for field in (
        "start", "terminal", "typed_commands", "browser_commands",
    )}
    if source.get("sha256") != {field: sha(path) for field, path in paths.items()}:
        raise ValueError("paired fixture differs from its sealed input digests")
    typed = load(paths["typed_commands"])
    browser = load(paths["browser_commands"])
    if not typed or len(typed) != len(browser):
        raise ValueError("paired fixture arrays differ in command count")
    for index, (command, response) in enumerate(zip(typed, browser, strict=True), start=1):
        alias = response["command"]
        if command["pilot"] != response["pilot"] or any(command[field] != alias[field] for field in (
            "expected_revision", "decision_id", "offer_id",
        )):
            raise ValueError(f"typed and issued alias headers differ at command {index}")
    return source, paths, typed, browser


def direct_prefix(args, paths, typed, fixture_terminal):
    with tempfile.TemporaryDirectory(prefix="native-fixed-proof-", dir=args.output.parent) as temporary:
        endpoint = Path(temporary) / "native-terminal.json"
        code, receipt, _ = call(args.binary, [
            "checkpoint", "--artifact", args.artifact, "--resume", paths["start"],
            "--commands", paths["typed_commands"], "--output", endpoint,
        ], args.timeout)
        if code != 0 or receipt.get("accepted") != len(typed):
            raise ValueError("clean native fixture did not accept the complete fixed prefix")
        exact_endpoint = endpoint.read_bytes()
        if json.loads(exact_endpoint) != fixture_terminal:
            raise ValueError("native endpoint differs from held certified snapshot")
    return exact_endpoint, receipt["revision"]


def load_adapter(extension, artifact):
    started = perf_counter_ns()
    sys.path.insert(0, str(extension.parent))
    import _quorune_rules_native as native

    if Path(native.__file__).resolve() != extension:
        raise ValueError("adapter import does not match the selected extension artifact")
    imported = milliseconds(perf_counter_ns() - started)
    started = perf_counter_ns()
    catalog = native.NativeGameCatalog(artifact.read_bytes())
    loaded = milliseconds(perf_counter_ns() - started)
    return catalog, imported, loaded


def matched_release_packages(receipt_path, binary, extension, binary_sha, extension_sha):
    receipt_file = receipt_path.resolve(strict=True)
    package = load(receipt_file)
    for path, digest, features in (
        (binary, binary_sha, {"native-game"}),
        (extension, extension_sha, {"native-game", "python"}),
    ):
        rows = [
            row for row in package["artifacts"]
            if (receipt_file.parent / row["path"]).resolve() == path
        ]
        if len(rows) != 1:
            raise ValueError(f"{path.name} is not unique in the matched package")
        row = rows[0]
        if (row["profile"] != "release" or row["default_features"] is not False
                or set(row.get("selected_features", row["features"])) != features
                or row["sha256"] != digest.lower()):
            raise ValueError(f"{path.name} is not the required sealed optimized flavor")
    if not package["source"].get("candidate_tree"):
        raise ValueError("package does not identify its exact source tree")
    return {
        "receipt_sha256": sha(receipt_file),
        "source_tree": package["source"]["candidate_tree"],
        "build_profile": "release",
    }


def adapter_attempt(catalog, initial, encoded):
    setup_start = perf_counter_ns()
    try:
        game = catalog.restore(initial)
        submit_start = perf_counter_ns()
        receipts = [game.submit(seat, data) for seat, data, _ in encoded]
        observe_start = perf_counter_ns()
        observed = game.observe(None)
        end = perf_counter_ns()
    except Exception as error:
        return {"status": "adapter_error", "detail": str(error)}, None
    # Verification and snapshot materialization remain outside both timed phases.
    for receipt, (_, _, revision) in zip(receipts, encoded, strict=True):
        result = json.loads(bytes(receipt))
        if not result.get("ok") or result.get("revision") != revision:
            return {"status": "rejected_or_revision_mismatch", "reply": result}, None
    final = json.loads(bytes(observed))["lifecycle"]["state_revision"]
    return {
        "status": "accepted_prefix",
        "restore_ms": milliseconds(submit_start - setup_start),
        "submit_ms": milliseconds(observe_start - submit_start),
        "observe_ms": milliseconds(end - observe_start),
        "submit_and_observe_ms": milliseconds(end - submit_start),
        "revision": final,
    }, bytes(game._snapshot())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--extension", type=Path, required=True)
    parser.add_argument("--package-receipt", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--binary-sha256", required=True)
    parser.add_argument("--extension-sha256", required=True)
    parser.add_argument("--artifact-sha256", required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--warmups", type=int, default=3)
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=90)
    args = parser.parse_args()
    if args.warmups < 1 or args.samples < 1 or args.timeout <= 0 or args.output.exists():
        parser.error("positive warmups/samples/timeout and a new output path are required")
    args.binary = args.binary.resolve()
    args.extension = args.extension.resolve()
    args.artifact = args.artifact.resolve()
    inputs = {
        "binary": ("binary_sha256", args.binary, args.binary_sha256),
        "extension": ("extension_sha256", args.extension, args.extension_sha256),
        "artifact": ("artifact_sha256", args.artifact, args.artifact_sha256),
    }
    for label, (_, path, pinned) in inputs.items():
        if sha(path) != pinned.lower():
            parser.error(f"{label} does not match its pinned SHA-256")
    matched_release = matched_release_packages(
        args.package_receipt, args.binary, args.extension, args.binary_sha256, args.extension_sha256,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fixture, paths, typed, browser = read_fixture(args.fixture, args.artifact)
    expected, final_revision = direct_prefix(args, paths, typed, load(paths["terminal"]))
    initial = paths["start"].read_bytes()
    catalog, import_ms, load_ms = load_adapter(args.extension, args.artifact)
    if catalog.fingerprint() != fixture["catalog_fingerprint"]:
        raise ValueError("adapter loaded another catalog")
    encoded = [
        (row["pilot"], json.dumps(row["command"], separators=(",", ":")).encode(),
         typed[index]["expected_revision"] + 1)
        for index, row in enumerate(browser)
    ]
    _, verified = adapter_attempt(catalog, initial, encoded)
    if verified != expected:
        raise ValueError("adapter native endpoint differs byte-for-byte before timing")

    repetitions = args.warmups + args.samples
    native_diagnostic = None
    try:
        native_code, native_report, outer_ms = call(args.binary, [
            "play", "--artifact", args.artifact, "--resume", paths["start"],
            "--commands", paths["typed_commands"], "--repeat-fixed", repetitions,
        ], args.timeout)
    except (subprocess.TimeoutExpired, ValueError) as error:
        native_code, native_report, outer_ms = None, {}, None
        native_diagnostic = str(error)
    else:
        if (native_report.get("fixed_repetitions") != repetitions
            or native_report.get("timing_feature_compiled") is not False
            or native_report.get("instrumented") is not False
            or native_report.get("profile") != "optimized"
            or native_report.get("catalog_fingerprint") != fixture["catalog_fingerprint"]
        ):
            native_diagnostic = "unexpected native fixed replay configuration"
    native_valid = [
        row for row in native_report.get("attempts", [])
        if native_diagnostic is None and row["accepted"] == len(typed)
        and row["revision"] == final_revision
        and row["outcome"]["status"] in {"input_exhausted", "win", "draw"}
    ]
    adapter = []
    for _ in range(repetitions):
        row, endpoint = adapter_attempt(catalog, initial, encoded)
        if endpoint is not None and endpoint != expected:
            row["status"] = "snapshot_mismatch"
        adapter.append(row)
    direct_samples = [row["execute_ms"] for row in native_valid if row["index"] >= args.warmups]
    adapter_samples = [row for row in adapter[args.warmups:] if row["status"] == "accepted_prefix"]
    report = {
        "version": 1,
        "catalog_fingerprint": fixture["catalog_fingerprint"],
        "matched_package": matched_release,
        **{field: digest.lower() for field, _, digest in inputs.values()},
        "fixture_input_sha256": {name: sha(path) for name, path in paths.items()},
        "endpoint_sha256": hashlib.sha256(expected).hexdigest(),
        "accepted_commands_per_prefix": len(typed),
        "warmups": args.warmups,
        "samples": args.samples,
        "native_exit_code": native_code,
        "native_diagnostic": native_diagnostic,
        "native_outer_wall_ms": outer_ms,
        "native_execute": stats(direct_samples),
        "native_restore": stats([
            row["setup_ms"] for row in native_valid if row["index"] >= args.warmups
        ]),
        "adapter_import_ms": import_ms,
        "adapter_load_ms": load_ms,
        "adapter_restore": stats([row["restore_ms"] for row in adapter_samples]),
        "adapter_submit": stats([row["submit_ms"] for row in adapter_samples]),
        "adapter_final_observe": stats([row["observe_ms"] for row in adapter_samples]),
        "adapter_submit_and_observe": stats([row["submit_and_observe_ms"] for row in adapter_samples]),
        "native": native_report,
        "adapter_attempts": adapter,
    }
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    return 0 if native_code == 0 and len(native_valid) == repetitions and all(
        row["status"] == "accepted_prefix" for row in adapter
    ) else 3


if __name__ == "__main__":
    raise SystemExit(main())
