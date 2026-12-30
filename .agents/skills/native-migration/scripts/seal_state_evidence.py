"""Seal native storage and historical state claims against accepted source and tests."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess


SUMMARY = re.compile(
    r"^test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored; "
    r"(\d+) measured; (\d+) filtered out", re.M,
)
TARGET = re.compile(r"^\s*(?:Running (?:unittests )?([^\s(]+\.rs)(?= )|Doc-tests ([^\s]+))", re.M)
PASSED = re.compile(r"^test (\S+) \.\.\. ok$", re.M)
LIVE_STATUS = {"native", "native_derived", "native_subset", "typed_only", "archive"}
LEGACY_STATUS = {"typed", "checked_boundary", "neutral_required", "wire_only", "unavailable"}


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def load(path: Path) -> tuple[dict, str]:
    data = path.read_bytes()
    return json.loads(data), digest(data)


def check(condition: bool, description: str) -> None:
    if not condition:
        raise ValueError(description)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=repo)


def accepted_source(args, source: dict) -> str:
    commit = args.commit
    check(bool(re.fullmatch(r"[a-f0-9]{40}", commit)), "pass the full accepted Git commit")
    check(git(args.repo, "cat-file", "-t", commit).strip() == b"commit", "source identity is not a Git commit")
    tree = git(args.repo, "rev-parse", f"{commit}^{{tree}}").decode().strip()
    check(tree == source["source"]["candidate_tree"], "accepted Git tree differs from the packaged source")
    return tree


def verified_tests(expected: dict, path: Path) -> tuple[set[str], dict]:
    raw = path.read_bytes()
    check(digest(raw) == expected["sha256"], f"test log differs from sealed evidence: {path}")
    text = "\n".join(raw.decode("utf-8-sig").splitlines())
    summary = SUMMARY.findall(text)
    passed = PASSED.findall(text)
    targets = TARGET.findall(text)
    counted = sum(int(row[1]) for row in summary)
    check(bool(summary) and bool(passed), f"missing test evidence: {path}")
    check(counted == len(passed) == expected["passed"], f"test totals differ: {path}")
    check(len(summary) == len(targets) == expected["suites"], f"suite totals differ: {path}")
    check(all(row[0] == "ok" and not any(map(int, row[2:])) for row in summary), f"failed, filtered, ignored, or measured test: {path}")
    check(not re.search(r"^error(?:\[|:)", text, re.M), f"Cargo error present: {path}")
    return set(passed), {"sha256": expected["sha256"], "passed": counted, "suites": len(summary)}


def declarations(legacy: dict, previous: dict, inventory: dict, m0_counts: dict, m0_contract: dict) -> dict:
    core = m0_counts["by_core_type"]
    check(len(core) == 12 and sum(core.values()) == 370, "unexpected M0 core type counts")
    baseline = {
        (model.rsplit(".", 1)[1], row["field"]): f"{inventory['models'][model]['file']}:{row['line']}"
        for model in core
        for row in inventory["models"][model]["fields"]
    }
    check(len(baseline) == 370, "expected 370 exact M0 declaration identities")
    check(inventory["commit"] == m0_counts["commit"] == m0_contract["commit"], "M0 source identity differs")
    identity = {"baseline_commit": inventory["commit"], "declarations": 370, "supplements": 8, "open_carriers": 7}
    for report, sealed_kind in ((legacy, "native-v3-state-coverage"), (previous, "native-live-state-coverage")):
        ids = {(row["model"], row["field"]): row["origin"] for row in report["fields"]}
        check(len(report["fields"]) == len(ids) == 370 and ids == baseline, "field identities differ from M0 inventory")
        if "identity" in report:
            check(report.get("kind") == sealed_kind and report.get("schema_version") == 1,
                  "unknown sealed state identity format")
            check(report["identity"] == identity, "sealed M0 source identity or denominators differ")
        if "baseline_commit" in report or "identity" not in report:
            check(report.get("baseline_commit") == identity["baseline_commit"], "M0 source identity differs")
    groups = (("supplements", "supplemental_state_roots", "root", 8),
              ("open_carriers", "open_carrier_contracts", "field", 7))
    for group, contract_group, key, count in groups:
        m0 = {row[key] for row in m0_contract[contract_group]}
        for report in (legacy, previous):
            actual = {row[key] for row in report[group]}
            check(len(report[group]) == len(actual) == len(m0) == count and actual == m0,
                  f"unexpected {group} membership")
    return identity


def normalize_line_hashes(data: bytes) -> set[str]:
    lf = data.replace(b"\r\n", b"\n")
    return {digest(data), digest(lf), digest(lf.replace(b"\n", b"\r\n"))}


def source_anchor(repo: Path, commit: str, evidence: dict, inputs: dict, cache: dict) -> dict:
    path = evidence["path"]
    requested = Path(path)
    check(not requested.is_absolute() and ".." not in requested.parts and "\\" not in path,
          f"source anchor is not a repository-relative path: {path}")
    if path not in cache:
        cache[path] = git(repo, "show", f"{commit}:{path}")
    raw = cache[path]
    kind = evidence["binding"]
    check(kind == "accepted_source" or kind in inputs, f"unknown compilation input binding: {kind}")
    compiled = inputs.get(kind, {}).get(path)
    if kind != "accepted_source":
        check(compiled in normalize_line_hashes(raw), f"source anchor differs from tested input: {path}")
    needle = evidence.get("needle")
    text = "\n".join(raw.decode("utf-8-sig").splitlines())
    if needle and "\n" in needle:
        matching = [text.count("\n", 0, occurrence.start()) + 1 for occurrence in re.finditer(re.escape(needle), text)]
    else:
        matching = [i for i, row in enumerate(text.splitlines(), 1) if needle and needle in row]
    check(not needle or len(matching) == 1, f"source anchor is absent or ambiguous: {path}: {needle}")
    return {"path": path, "line": matching[0] if matching else None, "needle": needle,
            "binding": kind, "git_blob_sha256": digest(raw), "compiled_input_sha256": compiled}


def verified_proofs(args, delta: dict, results: dict, inputs: dict) -> dict:
    cache = {}
    proofs = {}
    for label, proof in delta["proofs"].items():
        selectors = proof["selectors"]
        check(bool(selectors), f"proof has no named executed test: {label}")
        for suite, needed in selectors.items():
            check(bool(needed) and set(needed) <= results[suite], f"passing proof selector missing: {label}")
        anchors = [source_anchor(args.repo, args.commit, item, inputs, cache) for item in proof["anchors"]]
        check(bool(anchors), f"proof lacks exact source anchors: {label}")
        proofs[label] = {"passing_selectors": selectors, "anchors": anchors}
    return proofs


def delta_rows(previous: list[dict], changes: list[dict], proofs: dict) -> list[dict]:
    merged = {(row["model"], row["field"]): dict(row) for row in previous}
    used = set()
    for change in changes:
        key = change["model"], change["field"]
        check(key in merged and key not in used, f"unknown or duplicate native field delta: {key}")
        used.add(key)
        row = merged[key]
        status, location = change["native_status"], change["native_location"]
        check(status in LIVE_STATUS and (status == "archive") == (location is None), f"invalid live disposition: {key}")
        check((status, location) != (row["native_status"], row["native_location"]), f"redundant live delta: {key}")
        check(change["proof"] in proofs and bool(change["rationale"].strip()), f"unproved live delta: {key}")
        row.update(previous_native_status=row["native_status"], previous_native_location=row["native_location"],
                   native_status=status, native_location=location,
                   storage_delta={"proof": change["proof"], "rationale": change["rationale"]})
    return list(merged.values())


def seal(args) -> tuple[dict, dict]:
    source, source_sha = load(args.source_receipt)
    suite, suite_sha = load(args.suite_receipt)
    declared, declared_sha = load(args.delta)
    legacy, legacy_sha = load(args.historical_admission)
    previous, previous_sha = load(args.previous_storage)
    inventory, inventory_sha = load(args.m0_inventory)
    counts, _ = load(args.m0_counts)
    contract, contract_sha = load(args.m0_contract)
    tree = accepted_source(args, source)
    verification = source["verification"]
    check(declared["schema_version"] == 1 and declared["kind"] == "native-state-coverage-delta", "unknown state evidence declaration format")
    check(declared["previous_storage_sha256"] == previous_sha and declared["historical_admission_sha256"] == legacy_sha,
          "declared coverage inputs differ from the supplied reports")
    check(suite["kind"] == "native-game-full-strict-verification" and suite["result"] == "pass"
          and suite["candidate_tree"] == tree and suite["source_receipt_sha256"] == source_sha
          and suite["strict_log_sha256"] == verification["strict"]["sha256"], "test receipt is not bound to accepted source")
    compiled = source["rust_input_sha256"]
    map_sha = digest(json.dumps(compiled, sort_keys=True, separators=(",", ":")).encode())
    check(verification["rust_input_map_sha256"] == map_sha, "strict compile source inputs changed")
    inputs = {"compiled_rust": compiled}
    if "record_input_sha256" in source:
        record_inputs = source["record_input_sha256"]
        check(verification["record_input_map_sha256"] == digest(json.dumps(record_inputs, sort_keys=True, separators=(",", ":")).encode()),
              "record compile source inputs changed")
        inputs["compiled_record"] = record_inputs
    logs = {"strict": args.strict_log, "legacy_record": args.record_log}
    results, receipts = {}, {}
    for name, path in logs.items():
        results[name], receipts[name] = verified_tests(verification[name], path)
    identity = declarations(legacy, previous, inventory, counts, contract)
    proofs = verified_proofs(args, declared, results, inputs)
    rows = delta_rows(previous["fields"], declared["live_changes"], proofs)
    legacy_proof = declared["historical_proof"]
    historical_selectors = proofs[legacy_proof]["passing_selectors"].get("legacy_record", [])
    gate = legacy.get("ordinary_gate") or legacy.get("historical_execution_gate") or {}
    check(gate.get("sha256") == receipts["legacy_record"]["sha256"] and gate.get("selector") in historical_selectors,
          "historical admission claims are not grounded in their sealed record test")
    statuses = Counter(row["legacy_priority_import"] for row in legacy["fields"])
    check(set(statuses) <= LEGACY_STATUS and statuses == legacy["counts"], "historical admission disposition counts differ")
    check(sum(row.get("wire_version_marker", False) for row in legacy["fields"]) == 78, "missing or duplicated historical marker coverage")
    shared = {"schema_version": 1, "source": {"accepted_commit": args.commit, "tree": tree,
               "packaged_source_sha256": source_sha, "strict_suite_receipt_sha256": suite_sha,
               "state_delta_sha256": declared_sha, "m0_inventory_sha256": inventory_sha, "m0_contract_sha256": contract_sha},
              "identity": identity, "test_receipts": receipts, "proofs": proofs,
              "supplements": previous["supplements"], "open_carriers": previous["open_carriers"]}
    live = {**shared, "kind": "native-live-state-coverage", "previous_storage_sha256": previous_sha,
            "previous_counts": Counter(row["native_status"] for row in previous["fields"]),
            "counts": Counter(row["native_status"] for row in rows), "fields": rows,
            "delta_declarations": len(declared["live_changes"])}
    # Live in-memory disposition lives in its independent report.
    boundary_fields = [{key: value for key, value in row.items() if key not in {"native_status", "native_location"}}
                       for row in legacy["fields"]]
    historical = {**shared, "kind": "native-v3-state-coverage", "historical_admission_sha256": legacy_sha,
                  "record_profile": legacy["record_profile"], "historical_proof": legacy_proof,
                  "counts": statuses, "marker_slots": 78, "fields": boundary_fields}
    return live, historical


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    for name in ("repo", "source-receipt", "suite-receipt", "strict-log", "record-log", "m0-counts",
                 "m0-inventory", "m0-contract", "previous-storage", "historical-admission", "delta", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    options = parser.parse_args()
    current, legacy = seal(options)
    check(not options.output.exists() or options.output.is_dir() and not any(options.output.iterdir()),
          "state coverage output directory must be empty")
    options.output.mkdir(parents=True, exist_ok=True)
    for name, content in (("live-storage.json", current), ("v3-admission.json", legacy)):
        (options.output / name).write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"live": current["counts"], "historical": legacy["counts"]}, sort_keys=True))
