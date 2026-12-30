"""Map pinned native producer declarations and bounded case references.

This tool generates a diagnostic map. It cannot grant full capability credit,
run a test, or turn a producer declaration into observed execution.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path


def sha(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Repeated JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def baseline(summary_path: Path):
    summary = read_json(summary_path)
    filename = summary["ledger"]
    if not filename or filename != Path(filename).name or "\\" in filename:
        raise ValueError("Expected the sibling ledger filename")
    ledger = summary_path.with_name(filename)
    if sha(ledger) != summary["sha256"]:
        raise ValueError("Baseline ledger hash does not match")
    rows = {}
    with gzip.open(ledger, "rt", encoding="utf-8") as stream:
        for line in stream:
            entry = json.loads(line, object_pairs_hook=unique_object)
            capability = entry["id"]
            frozen = entry["baseline"]
            if capability in rows or frozen["id"] != capability or entry["certified"] is not False:
                raise ValueError(f"Invalid frozen capability row: {capability}")
            rows[capability] = frozen
    profiles = Counter(profile for row in rows.values() for profile in row["supported_profiles"])
    if (
        len(rows) != summary["capabilities"]
        or dict(profiles) != summary["profiles"]
        or summary["certified"] != 0
        or summary["exclusions"]
    ):
        raise ValueError("Baseline summary does not describe its frozen capability population")
    return summary, rows


def producers(requests, baseline_rows):
    references = defaultdict(lambda: defaultdict(set))
    anchors = defaultdict(set)
    metadata = {}
    for identifier, receipt_path, pack_path in requests:
        if not identifier or identifier in metadata:
            raise ValueError(f"Empty or repeated producer name: {identifier!r}")
        receipt = read_json(receipt_path)
        pack = read_json(pack_path)
        pack_hash = sha(pack_path)
        if (
            pack_hash != receipt["output_sha256"]
            or pack["fingerprint"] != receipt["fingerprint"]
            or pack["provenance"] != receipt["provenance"]
        ):
            raise ValueError(f"Pack does not match producer receipt: {identifier}")
        profile = receipt["provenance"]["profile"]
        pack_cards = {card["id"]: card["name"] for card in pack["cards"]}
        seen = set()
        mentioned = set()
        for card in receipt["cards"]:
            oracle_id = card["oracle_id"]
            name = card["name"]
            if oracle_id in seen or pack_cards.get(oracle_id) != name:
                raise ValueError(f"Duplicate or unbound producer card: {identifier}/{name}")
            seen.add(oracle_id)
            for ability in card["source_abilities"]:
                for capability in ability["capabilities"]:
                    if capability not in baseline_rows:
                        raise ValueError(f"Producer capability not in frozen ledger: {capability}")
                    mentioned.add(capability)
                    references[capability][identifier].add((oracle_id, name, ability["key"]))
                    anchors[(profile, name, capability)].add(oracle_id)
        if seen != pack_cards.keys() or len(pack_cards) != len(pack["cards"]):
            raise ValueError(f"Producer population does not match packed cards: {identifier}")
        metadata[identifier] = {
            "receipt_sha256": sha(receipt_path),
            "pack_sha256": pack_hash,
            "fingerprint": receipt["fingerprint"],
            "producer_source_revision": receipt["provenance"]["source_revision"],
            "authoring_review_profile": profile,
            "cards": len(seen),
            "direct_capability_id_count": len(mentioned),
            "direct_capability_ids": sorted(mentioned),
            "source_ability_rows": sum(len(card["source_abilities"]) for card in receipt["cards"]),
            "source_ability_rows_with_capabilities": sum(
                bool(ability["capabilities"]) for card in receipt["cards"] for ability in card["source_abilities"]
            ),
        }
    return references, anchors, metadata


def case_references(document, root, anchors, baseline_rows):
    if document["schema_version"] != 1:
        raise ValueError("Unsupported bounded case input schema")
    partial = defaultdict(set)
    catalog = {}
    for identifier, row in document["cases"].items():
        profile = row["review_provenance"]
        if not row["source_case"].strip() or not row["observed_runtime_context"].strip() or not row["scope"].strip():
            raise ValueError(f"Case requires an explicit selector and scoped behavior: {identifier}")
        if not row["evidence"] or not row["anchors"]:
            raise ValueError(f"Missing case evidence or anchors: {identifier}")
        for name, capabilities in row["anchors"].items():
            for capability in capabilities:
                matches = anchors.get((profile, name, capability), ())
                if len(matches) != 1:
                    raise ValueError(f"Case lacks an exact same-profile producer ability: {identifier}/{name}/{capability}")
                partial[capability].add((identifier, next(iter(matches))))
        catalog[identifier] = {
            **row,
            "exact_evidence_file_sha256": {path: sha(root / path) for path in row["evidence"]},
        }
    controls = {}
    for identity, row in document.get("synthetic_controls", {}).items():
        if identity not in baseline_rows:
            raise ValueError(f"Control refers to an unknown baseline capability: {identity}")
        controls[identity] = {**row, "evidence_sha256": sha(root / row["evidence"])}
    return partial, catalog, controls


def reach(rows, requested):
    pending = list(requested)
    reached = set()
    while pending:
        identity = pending.pop()
        if identity not in reached:
            reached.add(identity)
            pending.extend(rows[identity]["dependencies"])
    return reached


def build(args):
    manifest, rows = baseline(args.baseline)
    requests = [(name, Path(receipt), Path(pack)) for name, receipt, pack in args.producer]
    references, anchors, producer_info = producers(requests, rows)
    cases = read_json(args.cases) if args.cases else {"schema_version": 1, "cases": {}}
    partial, catalog, controls = case_references(cases, args.evidence_root, anchors, rows)
    direct = set(references)
    transitive = reach(rows, direct)
    statuses = Counter()
    directory = args.output
    directory.mkdir(parents=True, exist_ok=True)
    matrix = directory / "capability-case-map.jsonl.gz"
    summary_file = directory / "capability-case-summary.json"
    if matrix.exists() or summary_file.exists():
        raise ValueError("Choose an unused output directory to preserve earlier diagnostic evidence")

    with matrix.open("xb") as target:
        with gzip.GzipFile(fileobj=target, filename="", mode="wb", mtime=0) as compressed:
            for identity, row in sorted(rows.items()):
                if identity in direct:
                    structural = "direct_source_descriptor"
                elif identity in transitive:
                    structural = "transitive_registry_dependency_only"
                else:
                    structural = "not_identified_from_these_receipts"
                statuses[structural] += 1
                output_row = {
                    "id": identity,
                    "registry_profiles": sorted(row["supported_profiles"]),
                    "structural_status": structural,
                    "producer_mentions": {name: len(items) for name, items in sorted(references[identity].items())},
                    "partial_cases": sorted(partial.get(identity, ())),
                    "synthetic_control": controls.get(identity),
                    "full_cases": [],
                    "independently_certified": False,
                }
                compressed.write(json.dumps(output_row, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n")

    summary = {
        "schema_version": 1,
        "scope": "Diagnostic producer and observed case map. Independent certification is a separate receipt.",
        "baseline_commit": manifest["head"],
        "baseline_ledger_sha256": manifest["sha256"],
        "baseline_capabilities": len(rows),
        "capability_case_map_sha256": sha(matrix),
        "case_input_sha256": sha(args.cases) if args.cases else None,
        "producer_receipts": producer_info,
        "structural_status_counts": statuses,
        "case_catalog": catalog,
        "synthetic_controls": controls,
        "adjacent_controls": [
            {**control, "evidence_sha256": sha(args.evidence_root / control["evidence"])}
            for control in cases.get("adjacent_controls", [])
        ],
        "partial_case_ids": sorted(partial),
        "partial_capability_count": len(partial),
        "full_capability_count": 0,
        "independently_certified_count": 0,
    }
    with summary_file.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(summary, output, indent=2, sort_keys=True, ensure_ascii=False)
        output.write("\n")
    print(
        f"{len(rows)} baseline IDs, {len(direct)} direct, {len(transitive - direct)} dependency-only, "
        f"{len(catalog)} bounded cases across {len(partial)} capability IDs"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="Frozen baseline JSON summary")
    parser.add_argument(
        "--producer", action="append", nargs=3, metavar=("NAME", "RECEIPT", "PACK"), required=True,
        help="Repeat for each pinned producer and actual pack",
    )
    parser.add_argument("--cases", type=Path, help="Separate JSON definitions of bounded, reviewed evidence references")
    parser.add_argument("--evidence-root", type=Path, default=Path.cwd(), help="Root for paths inside case definitions")
    parser.add_argument("--output", type=Path, required=True, help="Fresh diagnostic output directory")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
