"""Compare a pinned Commander census, starter projection and native evidence.

This is a diagnostic join. Only reconcile_native.py can award independent credit.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))


def roster():
    from server.duel_decks import practice_lists

    decks = []
    for deck in practice_lists():
        totals = Counter()
        for line in deck["list"].splitlines():
            quantity, name = line.split(" ", 1)
            totals[name] += int(quantity)
        if totals.total() != 99 or deck["commander"] in totals:
            raise ValueError(f"Invalid Commander roster in {deck['name']}")
        decks.append({
            "name": deck["name"], "commander": deck["commander"],
            "main": [{"card": card, "quantity": totals[card]} for card in sorted(totals)],
        })
    return {"cards": [], "decks": decks}


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, error):
    if not condition:
        raise ValueError(error)


def census_identity(directory):
    manifest = directory / "owner-source.json"
    files = {name: digest(directory / name) for name in (
        "oracle-coverage-commander.json", "card-program-coverage-commander.json",
        "card-unlock-frontier.json.gz",
    )}
    pins = load(manifest) if manifest.is_file() else None
    if pins is not None:
        require(all(pins["files"].get(name) == value for name, value in files.items()),
                "Census bytes differ from the source manifest")
    return {"files": files, "head": pins["head"] if pins else None, "tree": pins["tree"] if pins else None}


def load_scope(directory, provenance):
    from quorune.compiler.unlock_frontier import validate_card_unlock_frontier
    from quorune.frontier_storage import unpack_frontier_document
    from scripts.update_card_unlock_frontier import validate_frontier_census

    oracle = load(directory / "oracle-coverage-commander.json")
    programs = load(directory / "card-program-coverage-commander.json")
    with gzip.open(directory / "card-unlock-frontier.json.gz") as stream:
        frontier = unpack_frontier_document(json.load(stream))
    validate_card_unlock_frontier(frontier)
    validate_frontier_census(frontier, oracle, programs)
    for report in (oracle, programs, frontier):
        require(report["commander_legal_only"] and not report["limited"], "Need full Commander census")
        for key in ("capability_registry_fingerprint", "capability_evidence_fingerprint"):
            require(report[key] == provenance[key], f"Unmatched {key}")
        for key in ("oracle_source_sha256", "rulings_source_sha256"):
            require(report["card_data_snapshot"][key] == provenance[key], f"Unmatched {key}")
    for key in ("compiler_version", "profile", "card_program_schema_version"):
        require(programs[key] == provenance[key], f"Unmatched {key}")
    rows = frontier["cards"]
    require(len(rows) == len({row["oracle_id"] for row in rows}) == programs["cards_considered"],
            "Stale or repeated Commander identities")
    require(Counter(row["card_program_status"] for row in rows) == programs["status_counts"],
            "Stale Commander status totals")
    return frontier


def starter_summary(inv, source, known):
    from scripts.native_game_pack import canonical_json

    config = load(source)
    require(config == roster(), "Roster differs from the published practice lists")
    require(hashlib.sha256(canonical_json(config)).hexdigest() == inv["input_sha256"],
            "Starter inventory uses a different input")
    names = {card["name"]: key for key, card in inv["cards"].items()}
    require(len(names) == len(inv["cards"]) and all(known.get(key) == name for name, key in names.items()),
            "Ambiguous or unbound names in starter inventory")
    seen = set()
    decks = []
    for base, row in zip(config["decks"], inv["decks"], strict=True):
        commander = names[base["commander"]]
        cards = {names[entry["card"]]: entry["quantity"] for entry in base["main"]}
        cards[commander] = 1
        require(row["name"] == base["name"] and row["commander_oracle_id"] == commander
                and sorted(cards) == row["card_ids"], f"Wrong inventory for {base['name']}")
        seen.update(cards)
        admitted = {key for key in cards if inv["cards"][key]["status"] == "lowered"}
        decks.append({
            "name": base["name"], "commander": base["commander"], "distinct": len(cards),
            "lowered": len(admitted), "commander_lowered": commander in admitted,
            "lowered_copies": sum(cards[key] for key in admitted),
            "complete_projection": len(admitted) == len(cards) and not row["deck_validation_issues"],
        })
    require(seen == set(inv["cards"]), "Extra cards in starter inventory")
    statuses = Counter(card["status"] for card in inv["cards"].values())
    require(statuses == inv["card_status_counts"], "Invalid inventory totals")
    return {"decks": decks, "card_status_counts": statuses,
            "complete_projections": sum(deck["complete_projection"] for deck in decks),
            "distinct_cards": len(seen)}


def validate_storage(args, state, baseline_commit):
    from rust.migration.state_schema import M0, declarations, m2_storage_report, verify_independent_roots

    contract = load(ROOT / "rust/migration/state_contract.json")
    verify_independent_roots(contract)
    expected = list(declarations(ROOT, contract["models"]))
    require(state["baseline_commit"] == M0 == baseline_commit == contract["commit"],
            "Mismatched state baseline")
    if state["version"] == 2:
        require(args.source_receipt and args.verification_log and args.suite_receipt,
                "Version 2 requires --source-receipt, --verification-log and --suite-receipt")
        metadata = m2_storage_report(
            ROOT, expected, args.source_receipt, args.verification_log, args.suite_receipt,
        )
        require(all(state.get(k) == v for k, v in metadata.items()), "Stale storage proof")
    else:
        require(state["version"] == 1 and not any((args.source_receipt, args.verification_log, args.suite_receipt)),
                "Unknown or mixed storage contract")
    require(state["fields"] == expected and state["supplements"] == contract["supplemental_state_roots"]
            and state["open_carriers"] == contract["open_carrier_contracts"], "State manifest drift")


def summarize(args):
    state, credits, inv = (load(path) for path in (args.state, args.reconciliation, args.inventory))
    validate_storage(args, state, credits["baseline_source"]["commit"])
    require(inv["provenance"]["source_revision"] == credits["source"]["commit"], "Wrong candidate source")
    storage = state.get("storage_source")
    if storage:
        source = credits["source"]
        require(source["tree"] == storage["candidate_tree"]
                or (source["commit"], source["tree"]) == (storage["base_commit"], storage["base_tree"]),
                "Storage was captured on a different source")
    remaining = set(credits["uncertified_ids"])
    require(len(credits["certified"]) == credits["certified_count"]
            and remaining.isdisjoint(credits["certified"])
            and len(remaining) == len(credits["uncertified_ids"]) == credits["remaining_count"]
            and len(remaining) + credits["certified_count"] == credits["tracked_capability_count"],
            "Incomplete capability rollup")
    pins = census_identity(args.census)
    frontier = load_scope(args.census, inv["provenance"])
    trusted, partial = Counter(), Counter()
    incomplete, exact = 0, 0
    names = {}
    for row in frontier["cards"]:
        names[row["oracle_id"]] = row["card_name"]
        material = [ability for ability in row["abilities"] if ability["status"] == "exact"]
        complete = row["card_program_status"] == "trusted"
        if not complete and material:
            incomplete += 1
            exact += len(material)
        (trusted if complete else partial).update({
            cap for ability in material for cap in ability.get("blockers", {}).get("capability_ids", ())
        })
    return {
        "schema_version": 1, "source": credits["source"], "baseline": credits["baseline_source"],
        "notice": "State declarations and compiler projections are diagnostics only. Reach overlaps by ID.",
        "inputs": {k: digest(getattr(args, k)) for k in ("state", "inventory", "reconciliation", "roster")},
        "commander_programs": frontier["card_program_status_counts"],
        "incomplete_programs_with_exact_nodes": incomplete, "exact_nodes_on_incomplete_programs": exact,
        "census": pins, "frontier_fingerprint": frontier["fingerprint"],
        "storage_source": storage, "storage_version": state["version"],
        "state_declarations": Counter(row["native_status"] for row in state["fields"]),
        "supplemental_roots": len(state["supplements"]), "open_carriers": len(state["open_carriers"]),
        "capabilities": {"independently_certified": credits["certified_count"],
                         "tracked": credits["tracked_capability_count"]},
        "starter_projection": starter_summary(inv, args.roster, names),
        "mechanic_reach": [{"capability": cap, "trusted_cards": trusted[cap], "other_programs_with_exact_nodes": partial[cap]}
                           for cap in sorted(trusted.keys() | partial.keys(), key=lambda key: (-trusted[key], key))],
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    sub.add_parser("starters").add_argument("--output", type=Path, required=True)
    report = sub.add_parser("report")
    for name in ("census", "inventory", "state", "reconciliation", "roster", "output"):
        report.add_argument("--" + name, type=Path, required=True)
    report.add_argument("--source-receipt", type=Path)
    report.add_argument("--verification-log", type=Path)
    report.add_argument("--suite-receipt", type=Path)
    args = cli.parse_args()
    result = roster() if args.mode == "starters" else summarize(args)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
