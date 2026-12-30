"""Join already verified native evidence without awarding additional credit."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re


OUTCOMES = {"state_live", "state_v3", "case_summary", "case_rows", "reconciliation", "native_boundary",
            "standalone_isolation", "native_semantic", "app_http", "app_browser"}
STATE_KINDS = {"state_live": "native-live-state-coverage", "state_v3": "native-v3-state-coverage"}
NATIVE_KINDS = {"native_boundary": "native-boundary", "standalone_isolation": "standalone-isolation",
                "native_semantic": "native-semantic"}


def require(condition, description):
    if not condition:
        raise ValueError(description)


def decode(raw):
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "Duplicate JSON field in evidence")
        return data

    return json.loads(raw, object_pairs_hook=unique)


def open_pinned(root, record):
    relative = Path(record["file"])
    require(not relative.is_absolute() and ".." not in relative.parts, "Evidence must be relative to its declared root")
    path = (root / relative).resolve(strict=True)
    require(path.is_relative_to(root) and path.is_file(), f"Evidence escapes its authorized root: {relative}")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == record["sha256"], f"Evidence SHA-256 differs: {relative}")
    return raw


def keyed(rows, key, label):
    values = {key(row): row for row in rows}
    require(len(values) == len(rows), f"Duplicate {label} identity")
    return values


def same_source(row, source, *, state=False):
    candidate = row["source"]
    return (candidate["accepted_commit" if state else "commit"], candidate["tree"]) == (source["commit"], source["tree"])


def field_rows(evidence, source):
    available = {}
    for name, kind in STATE_KINDS.items():
        if name not in evidence:
            continue
        body = evidence[name]
        require(body["kind"] == kind and body["schema_version"] == 1 and same_source(body, source, state=True),
                f"State report is not sealed against the exact source: {name}")
        keys = keyed(body["fields"], lambda row: (row["model"], row["field"]), name)
        require(len(keys) == 370 and len(body["supplements"]) == 8 and len(body["open_carriers"]) == 7,
                f"State report changes the 370/8/7 denominator: {name}")
        if name == "state_v3":
            require(body["marker_slots"] == 78 and sum(row.get("wire_version_marker") is True for row in keys.values()) == 78,
                    "Historical version marker coverage differs")
        available[name] = keys
    if set(available) == set(STATE_KINDS):
        left, right = evidence["state_live"], evidence["state_v3"]
        require(available["state_live"].keys() == available["state_v3"].keys()
                and left["source"] == right["source"] and left["test_receipts"] == right["test_receipts"],
                "Current and v3 state claims use different evidence sources")
    return available


def candidate_receipts(evidence, source, binaries, app_pack):
    native = set(NATIVE_KINDS).intersection(evidence)
    require(not native or native == NATIVE_KINDS.keys(), "The native graph, isolation and semantic receipts are a bound group")
    for name in native:
        body = evidence[name]
        require(body["schema_version"] == 1 and body["kind"] == NATIVE_KINDS[name] and body["result"] == "passed"
                and same_source(body, source) and body["binary_sha256"] == binaries["linux_native"], f"Wrong native proof binding: {name}")
    if native:
        boundary, isolation = evidence["native_boundary"], evidence["standalone_isolation"]
        require(not boundary["selected_graph"]["python_packages"] and not boundary["linkage"]["python_libraries"]
                and boundary["strict_execution"]["result"] == "passed" and isolation["python_unavailable"] is True
                and isolation["completed_scenarios"] > 0 and isolation["attempted_rules_fallbacks"] == 0,
                "Standalone authority is outside the verified executable scope")
    for name, suite in (("app_http", "Http"), ("app_browser", "Browser")):
        if name not in evidence:
            continue
        body = evidence[name]
        version = body.get("schema_version", 1)
        require(type(version) is int and version == 1 and body["suite"] == suite and body["source_commit"] == source["commit"]
                and body["adapter_sha256"] == binaries["windows_adapter"] and body["pack_sha256"] == app_pack
                and type(body["test_exit"]) is int and body["test_exit"] == 0
                and not body["remaining_ports"] and body["log_sha256"], f"Wrong isolated application proof: {name}")


def join(root, manifest):
    source, binaries = manifest["source"], manifest["binaries"]
    require(type(manifest["schema_version"]) is int and manifest["schema_version"] == 1
            and all(re.fullmatch(r"[0-9a-f]{40}", source[key]) for key in ("commit", "tree")),
            "Unknown or incomplete accepted evidence source")
    require(all(re.fullmatch(r"[0-9a-f]{64}", value) for value in binaries.values()), "Invalid packaged binary SHA-256")
    refs = keyed(manifest["evidence"], lambda row: row["kind"], "report kind")
    require(refs.keys() <= OUTCOMES and len({row["sha256"] for row in refs.values()}) == len(refs), "Unknown or duplicate evidence receipt")
    raw = {name: open_pinned(root, entry) for name, entry in refs.items()}
    evidence = {name: decode(data) for name, data in raw.items() if name != "case_rows"}
    candidate_receipts(evidence, source, binaries, manifest.get("app_pack_sha256"))
    state = field_rows(evidence, source)
    selected_fields = []
    for claim in keyed(manifest["field_claims"], lambda row: (row["report"], row["model"], row["field"]), "field claim").values():
        identity = claim["model"], claim["field"]
        report = claim["report"]
        require(report in state and identity in state[report], f"Claimed field has no exact sealed disposition: {identity}")
        selected_fields.append({"report": report, "disposition": state[report][identity]})

    groups = {"case_rows", "case_summary", "reconciliation"}
    require(not groups.intersection(refs) or groups <= refs.keys(), "Capability evidence requires the full diagnostic and reconciliation join")
    claims = keyed(manifest["capability_claims"], lambda row: (row["id"], row["profile"]), "capability claim")
    selected_capabilities = []
    if groups <= refs.keys():
        catalog, canonical = evidence["case_summary"], evidence["reconciliation"]
        require(catalog["schema_version"] == canonical["schema_version"] == 1 and same_source(canonical, source)
                and catalog["baseline_capabilities"] == canonical["baseline_count"] == 4488
                and catalog["baseline_ledger_sha256"] == canonical["baseline_ledger_sha256"]
                and catalog["capability_case_map_sha256"] == refs["case_rows"]["sha256"], "Capability denominator/source differs")
        rows = keyed([decode(line) for line in gzip.decompress(raw["case_rows"]).splitlines()], lambda row: row["id"], "registry line")
        require(len(rows) == 4488 and len(canonical["certified"]) == canonical["certified_count"], "Capability receipts do not reconcile")
        for (identity, profile), claim in claims.items():
            row = rows[identity]
            require(profile in row["registry_profiles"], f"Wrong capability profile: {identity}/{profile}")
            requested = claim["case_ids"]
            available = {case for case, _ in row["partial_cases"] if catalog["case_catalog"][case]["review_provenance"] == profile}
            require(isinstance(requested, list) and requested and len(requested) == len(set(requested)) and set(requested) <= available,
                    f"No same-profile bounded evidence for {identity}/{profile}")
            existing = canonical["certified"].get(identity)
            if existing is not None:
                require(profile in existing["profiles"] and NATIVE_KINDS.keys() <= refs.keys()
                        and bool({"app_http", "app_browser"}.intersection(refs)),
                        f"Canonical credit for {identity}/{profile} needs its bound native and application evidence")
            selected_capabilities.append({"id": identity, "profile": profile, "bounded_case_ids": requested,
                                          "existing_canonical_review": existing})
    else:
        require(not claims, "Cannot join capability claims without canonical receipts")
    return {"schema_version": 1, "kind": "native-runtime-evidence-join", "source": source, "binaries": binaries,
            "receipt_sha256": {name: entry["sha256"] for name, entry in refs.items()}, "selected_fields": selected_fields,
            "selected_capabilities": selected_capabilities}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = args.manifest.read_bytes()
    require(sha256(data).hexdigest() == args.manifest_sha256, "Evidence manifest does not match its pin")
    result = join(args.root.resolve(strict=True), decode(data))
    result["manifest_sha256"] = args.manifest_sha256
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(result, output, indent=2, sort_keys=True)
        output.write("\n")


if __name__ == "__main__":
    main()
