"""Verify incremental Rust field evidence without awarding unreviewed completion."""

import argparse
import json
import math
from pathlib import Path
import re

from join_runtime_evidence import decode, keyed, open_pinned, require
from reconcile_native import checked_digest, digest, source_identity
from seal_state_evidence import source_anchor


CONTRACT_SHA256 = "39243cd81a362dc088b23144e038365e38b046466b8c03c6b4ed6b00117cf0c5"
COMPLETE = {"native", "native_derived"}
LIFECYCLE = {"mutable": "mutate", "immutable": "retain", "derived": "derive"}
MARKER_CASES = {"current", "prior", "default", "incompatible"}
PASSED = re.compile(r"^test (\S+) \.\.\. ok$", re.M)
SUMMARY = re.compile(r"^test result: ok\. (\d+) passed; 0 failed; 0 ignored; 0 measured; \d+ filtered out;", re.M)
BAD_REPLACEMENT = re.compile(r"~(?![01])")
SECRET_FIELDS = {
    "access_token", "authorization", "bearer", "capability_id", "capability_token", "cookie",
    "csrf_token", "credential", "credentials", "password", "private_key", "refresh_token",
    "seat_token", "secret", "session_key",
}


def pin_json(root, entry):
    checked_digest(entry["sha256"])
    return decode(open_pinned(root, entry))


def declaration_id(row):
    return f"{row['model']}.{row['field']}"


def baseline(contract_path, live_path, history_path):
    contract_bytes, live_bytes, history_bytes = (path.read_bytes() for path in (contract_path, live_path, history_path))
    require(digest(contract_bytes) == CONTRACT_SHA256, "Wrong fixed state-first field contract")
    contract, live, history = map(decode, (contract_bytes, live_bytes, history_bytes))
    require(digest(live_bytes) == contract["prior_state_sha256"]
            and digest(history_bytes) == contract["prior_history_sha256"], "Prior accepted state/history changed")
    identity = keyed(contract["declarations"], lambda row: row["id"], "original declaration")
    previous = keyed(live["fields"], declaration_id, "prior live declaration")
    historical = keyed(history["fields"], declaration_id, "prior historical declaration")
    require(len(identity) == 370 and identity.keys() == previous.keys() == historical.keys()
            and all(key == declaration_id(row) for key, row in identity.items())
            and sum(row["start"] in COMPLETE for row in identity.values()) == 64,
            "Expected exact 370 declarations, including 64 retained and 306 open")
    for identifier, row in identity.items():
        require(previous[identifier]["native_status"] == row["start"]
                and previous[identifier]["origin"] == historical[identifier]["origin"] == row["origin"],
                f"Changed field identity or starting grade: {identifier}")
    markers = {identifier for identifier, row in historical.items() if row.get("wire_version_marker") is True}
    require(len(markers) == 78 and history["marker_slots"] == 78, "Changed historical marker identity")
    for collection, key, prior_key, count, prefix in (
        ("additional", "root", "supplements", 8, "supplement"),
        ("dynamic", "field", "open_carriers", 7, "carrier"),
    ):
        rows = keyed(contract[collection], lambda row: row[key], collection)
        require(len(rows) == count and all(
            rows.keys() == keyed(report[prior_key], lambda row: row[key], prior_key).keys() for report in (live, history)
        ), f"Changed fixed {prefix} identities")
        identity.update({f"{prefix}:{identifier}": {"owner": None, "start": "tracked_separately"}
                         for identifier in rows})
    return identity, markers


def run_bindings(root, manifest, source):
    package = pin_json(root, manifest["packaged_source"])
    require(package["source"]["candidate_tree"] == source["tree"], "Compiled package differs from accepted tree")
    bundle = pin_json(root, manifest["runs"])
    require(bundle["kind"] == "native-state-field-runs" and type(bundle["schema_version"]) is int
            and bundle["schema_version"] == 1
            and bundle["source"] == source
            and bundle["packaged_source_sha256"] == manifest["packaged_source"]["sha256"],
            "Run bundle differs from accepted package")
    runs = {}
    checked_artifacts = set()
    checked_executables = set()
    for identifier, run in bundle["runs"].items():
        binary, log = run["executable"], run["log"]
        executable_id = binary["file"], binary["sha256"]
        if executable_id not in checked_executables:
            image = open_pinned(root, binary)
            require(image.startswith((b"MZ", b"\x7fELF")), f"Expected a compiled native test executable: {identifier}")
            checked_executables.add(executable_id)
        text = "\n".join(open_pinned(root, log).decode("utf-8-sig").splitlines())
        argv = run["argv"]
        require(run["execution"] == "libtest" and isinstance(argv, list) and bool(argv)
                and all(isinstance(arg, str) and arg for arg in argv)
                and Path(argv[0].replace("\\", "/")).name == Path(binary["file"]).name,
                f"Missing exact grouped executable/argv binding: {identifier}")
        passed = PASSED.findall(text)
        counts = SUMMARY.findall(text)
        selected = run["passed_selectors"]
        require(len(counts) == len(re.findall(r"^test result:", text, re.M)) == 1
                and int(counts[0]) == len(passed) == len(set(passed))
                and isinstance(selected, list) and len(selected) == len(passed) and set(selected) == set(passed)
                and bool(passed) and not re.search(r"^error(?:\[|:)|^test \S+ \.\.\. FAILED", text, re.M),
                f"Passing selectors don't match one successful executable log: {identifier}")
        profile = run["profile"]
        require(isinstance(run["artifact_roles"], dict) and isinstance(run["test_source_sha256"], dict)
                and isinstance(profile, dict) and isinstance(profile.get("format"), str) and profile["format"]
                and "review" in profile
                and profile["review"] in {None, "traditional", "commander_duel", "commander_review"},
                f"Missing actual role, test source or profile binding: {identifier}")
        for entry in run["artifact_roles"].values():
            identity = entry["file"], entry["sha256"]
            if identity not in checked_artifacts:
                open_pinned(root, entry)
                checked_artifacts.add(identity)
        outputs = keyed(run["outputs"], lambda item: item["file"], "run observation output")
        for entry in outputs.values():
            checked_digest(entry["sha256"])
            require(entry["selector"] in passed, f"Captured output lacks a passing selector: {identifier}")
        runs[identifier] = {**run, "passed_selectors": set(passed), "outputs": outputs}
    return runs


def protected_observation(value):
    if isinstance(value, dict):
        for name, item in value.items():
            normalized = name.casefold().replace("-", "_")
            require(normalized not in SECRET_FIELDS or item is None or type(item) is bool,
                    "Raw bearer or credential material is not an observation")
            protected_observation(item)
    elif isinstance(value, list):
        for item in value:
            protected_observation(item)
    elif isinstance(value, str):
        require(not value.lstrip().casefold().startswith("bearer "), "Raw bearer material is not an observation")
    elif isinstance(value, float):
        require(math.isfinite(value), "Nonfinite value in state evidence")


def lookup(document, pointer):
    require(isinstance(pointer, str) and (not pointer or pointer.startswith("/"))
            and not BAD_REPLACEMENT.search(pointer), "Invalid JSON Pointer")
    value = document
    for part in pointer.split("/")[1:]:
        name = part.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict) and name in value:
            value = value[name]
        elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", name) and len(name) <= 10 and int(name) < len(value):
            value = value[int(name)]
        else:
            return False, None
    return True, value


def asserted_value(raw, expected):
    require(type(expected["present"]) is bool
            and set(expected) == ({"pointer", "present", "value"} if expected["present"] else {"pointer", "present"}),
            "An observation must distinguish absent from explicit null")
    actual, value = lookup(raw, expected["pointer"])
    require(actual is expected["present"], f"Wrong presence at {expected['pointer']}")
    token = json.dumps(value, sort_keys=True, allow_nan=False)
    if actual:
        require(token == json.dumps(expected["value"], sort_keys=True, allow_nan=False),
                f"Captured value differs at {expected['pointer']}")
    return actual, token


def observation(raw, entry):
    require(entry["before"]["pointer"] != entry["after"]["pointer"],
            "Before and after must identify distinct captured observation points")
    before = asserted_value(raw, entry["before"])
    after = asserted_value(raw, entry["after"])
    relation = entry["relation"]
    if relation == "changed":
        require(before != after, "Claimed transition has no captured change")
    elif relation == "same":
        require(before == after and before[0], "Unobserved values cannot prove continuity")
    elif relation == "denied":
        error = asserted_value(raw, entry["error"])
        require(before == after and before[0] and error[0]
                and isinstance(entry["error"]["value"], str) and entry["error"]["value"].strip(),
                "Denial requires the exact refusal code and unchanged captured state")
    else:
        raise ValueError(f"Unknown observation relation: {relation}")
    return relation


def owner_cases(repo, source, owner, runs, root, source_cache, raw_cache):
    cases = {}
    for identifier, item in owner["cases"].items():
        run = runs[item["run"]]
        require(item["selector"] in run["passed_selectors"] and item["caller"].strip() and item["scope"].strip(),
                f"Missing actual passing test, caller, or scope: {identifier}")
        anchor = item["anchor"]
        require(isinstance(anchor.get("needle"), str) and anchor["needle"].strip(),
                f"Expected an exact compiled test anchor: {identifier}")
        bound = source_anchor(repo, source["commit"], {**anchor, "binding": "compiled_test"},
                              {"compiled_test": run["test_source_sha256"]}, source_cache)
        leaf = item["selector"].rsplit("::", 1)[-1]
        require(re.search(rf"\bfn\s+{re.escape(leaf)}\b", anchor["needle"]),
                f"Compiled anchor does not identify the actual selector: {identifier}")
        key = item["raw"]["file"], item["raw"]["sha256"]
        produced = run["outputs"].get(item["raw"]["file"])
        require(produced is not None and produced["selector"] == item["selector"]
                and produced["sha256"] == item["raw"]["sha256"],
                f"Raw observation was not captured for the named executed selector: {identifier}")
        if key not in raw_cache:
            raw = pin_json(root, item["raw"])
            protected_observation(raw)
            raw_cache[key] = raw
        raw = raw_cache[key]
        relates = {key: observation(raw, value) for key, value in item["observations"].items()}
        require(relates, f"Missing observed field values: {identifier}")
        cases[identifier] = {"selector": item["selector"], "run": item["run"], "caller": item["caller"],
                             "scope": item["scope"], "anchor": bound, "raw": item["raw"], "observations": relates}
    return cases


def case_references(entries, cases):
    return {role: cases[reference["case"]]["observations"][reference["observation"]]
            for role, reference in entries.items()}


def field_claim(identifier, row, baseline_row, owner, cases, markers):
    require(baseline_row["owner"] in (None, owner) and row["start"] == baseline_row["start"],
            f"Wrong owner or starting grade: {identifier}")
    mode = row["lifecycle"]
    check_roles = {"create", "consume", "invalidate", "restore", "negative", LIFECYCLE.get(mode)}
    require(mode in LIFECYCLE and row["disposition"] in COMPLETE and row["native_location"].strip() and row["contract"].strip()
            and (mode == "derived") == (row["disposition"] == "native_derived"),
            f"Missing native authority or declared lifecycle: {identifier}")
    refs = row["evidence"]
    require(refs.keys() == check_roles
            and len({(ref["case"], ref["observation"]) for ref in refs.values()}) == len(check_roles),
            f"Incomplete or reused field lifecycle observations: {identifier}")
    results = case_references(refs, cases)
    require(results["negative"] == "denied"
            and results["create"] != "denied" and results["consume"] != "denied" and results["restore"] != "denied"
            and (mode == "immutable" or results["invalidate"] in {"changed", "denied"})
            and results[LIFECYCLE[mode]] == ("same" if mode == "immutable" else "changed"),
            f"Captured transitions do not prove the requested lifecycle: {identifier}")
    if identifier in markers:
        marker = row.get("marker", {})
        require(marker.keys() == MARKER_CASES | {"prior_scope"}, f"Incomplete operational marker proof: {identifier}")
        scope = marker["prior_scope"]
        require(scope in {"compatible", "setup_only", "intentionally_unsupported"}
                and len({(marker[role]["case"], marker[role]["observation"]) for role in MARKER_CASES}) == 4,
                f"Marker needs distinct actual current, prior, default and incompatible observations: {identifier}")
        meanings = case_references({role: marker[role] for role in MARKER_CASES}, cases)
        require(meanings["current"] != "denied" and meanings["default"] != "denied"
                and meanings["incompatible"] == "denied"
                and (meanings["prior"] == "denied") == (scope == "intentionally_unsupported"),
                f"Marker proof disagrees with the actual supported predecessor scope: {identifier}")
    else:
        require("marker" not in row, f"Uninventoried marker: {identifier}")
    case_references(row.get("historical", {}), cases)


def verify(repo, root, manifest, manifest_sha256, baseline_rows, markers, review):
    source = source_identity(repo, manifest["source"]["commit"])
    require(manifest["source"] == source and manifest["contract_sha256"] == CONTRACT_SHA256
            and type(manifest["schema_version"]) is int and manifest["schema_version"] == 1,
            "Manifest differs from accepted Git or the state contract")
    runs = run_bindings(root, manifest, source)
    claims = {}
    owners = {}
    source_cache, raw_cache = {}, {}
    leads = {row["owner"] for row in baseline_rows.values() if row["owner"] is not None}
    for entry in manifest["owners"]:
        body = pin_json(root, entry)
        owner = body["owner"]
        require(body["kind"] == "native-state-field-evidence" and type(body["schema_version"]) is int
                and body["schema_version"] == 1
                and body["source"] == source and owner in leads and owner not in owners,
                "Owner receipt differs from exact source or repeats an owner")
        cases = owner_cases(repo, source, body, runs, root, source_cache, raw_cache)
        owners[owner] = {"receipt_sha256": entry["sha256"], "cases": cases}
        for identifier, row in body["fields"].items():
            require(identifier in baseline_rows and identifier not in claims, f"Unknown or duplicate field: {identifier}")
            field_claim(identifier, row, baseline_rows[identifier], owner, cases, markers)
            claims[identifier] = {**row, "owner": owner, "receipt_sha256": entry["sha256"]}

    approved = {}
    if review is not None:
        require(review["kind"] == "native-state-field-review" and type(review["schema_version"]) is int
                and review["schema_version"] == 1 and review["manifest_sha256"] == manifest_sha256
                and review["source"] == source and review["contract_sha256"] == CONTRACT_SHA256
                and isinstance(review["reviewer"], str) and review["reviewer"].strip(),
                "Review differs from exact candidate or lacks an independent reviewer")
        for identifier, item in review["accepted"].items():
            row = claims.get(identifier)
            require(row is not None and review["reviewer"] not in {row["owner"], f"native-{row['owner']}"}
                    and item["owner_receipt_sha256"] == row["receipt_sha256"]
                    and item["disposition"] == row["disposition"] and item["rationale"].strip(),
                    f"Review does not bind the exact independent field verdict: {identifier}")
            approved[identifier] = {**row, "review": item}
    core = {identifier for identifier, row in baseline_rows.items() if row["owner"] is not None}
    confirmed = core.intersection(approved)
    return {
        "kind": "native-state-field-authority-review", "schema_version": 1, "source": source,
        "contract_sha256": CONTRACT_SHA256, "manifest_sha256": manifest_sha256,
        "declarations": 370, "starting_retained": 64, "starting_open": 306,
        "supplements": 8, "open_carriers": 7, "marker_ids": sorted(markers),
        "candidate_claims": claims, "owner_evidence": owners, "approved_fields": approved,
        "confirmed_current_declarations": len(confirmed),
        "newly_complete_declarations": sum(baseline_rows[key]["start"] not in COMPLETE for key in confirmed),
        "unconfirmed_declarations": sorted(core.difference(confirmed)),
        "confirmed_protected_markers": sorted(markers.intersection(confirmed)),
        "confirmed_additional_roots_or_carriers": sorted(approved.keys() - core),
        "all_370_confirmed": len(confirmed) == 370,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "contract", "prior-live", "prior-history", "manifest", "evidence-root", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--review-sha256")
    args = parser.parse_args()
    require(bool(args.review) == bool(args.review_sha256), "Supply both the independent review and its exact SHA-256")
    manifest = args.manifest.read_bytes()
    require(digest(manifest) == checked_digest(args.manifest_sha256), "Manifest changed")
    expected, markers = baseline(args.contract, args.prior_live, args.prior_history)
    review = None
    if args.review:
        raw = args.review.read_bytes()
        require(digest(raw) == checked_digest(args.review_sha256), "Independent review changed")
        review = decode(raw)
    report = verify(args.repo, args.evidence_root.resolve(strict=True), decode(manifest),
                    args.manifest_sha256, expected, markers, review)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"{report['confirmed_current_declarations']} of 370 current Rust fields independently confirmed")


if __name__ == "__main__":
    main()
