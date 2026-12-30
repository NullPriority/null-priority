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


def selected_starters(names):
    """Reuse a published list for complete-game tests. The census always calls roster()."""
    full = roster()
    if not names:
        return full
    lookup = {row["name"]: row for row in full["decks"]}
    require(len(lookup) == len(full["decks"]), "Duplicate starter name")
    require(len(names) == len(set(names)), "Repeated starter request")
    missing = sorted(set(names).difference(lookup))
    require(not missing, f"Unknown published starter names: {missing}")
    return {"cards": [], "decks": [lookup[name] for name in names]}


def registered_starters(names, db):
    """Preserve the host's mainboard and Commander copy order before opening shuffles."""
    from quorune import DeckLoader, parse_deck_text
    from quorune.carddb import CardDatabase
    from server.duel_decks import practice_lists

    requested = selected_starters(names)["decks"]
    entries_by_name = {row["name"]: row for row in practice_lists()}
    require(db.is_file(), "An existing pinned card database is required")
    registrations = []
    with CardDatabase(db) as database, database.pinned_reads():
        loader = DeckLoader(database)
        for basis in requested:
            row = entries_by_name[basis["name"]]
            deck = parse_deck_text(row["list"], commander=row["commander"], name=row["name"], card_db=database)
            loader.resolve_names(deck)
            require(not loader.validate_commander_deck(deck), f"Registration denied for {deck.name}")
            entries = []
            actual = Counter()
            for entry in deck.entries:
                require(entry.board in ("mainboard", "commander") and not entry.circled,
                        "Starter requires additional registration semantics")
                role = {"kind": "main"} if entry.board == "mainboard" else {"kind": "commander", "ordinal": 0}
                item = {"card": entry.name, "quantity": entry.quantity, "role": role}
                if entry.printing is not None:
                    item["printing"] = entry.printing.to_dict()
                entries.append(item)
                actual[entry.board, entry.name] += entry.quantity
            prior = {("mainboard", value["card"]): value["quantity"] for value in basis["main"]}
            prior["commander", basis["commander"]] = 1
            require(actual == prior and actual.total() == 100, f"Published starter differs from {deck.name}")
            registrations.append({"name": deck.name, "scope": "commander", "entries": entries})
    return {"cards": [], "decks": [], "registrations": registrations}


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


def joined_storage(args, credits, reconciliation_sha256):
    """Reuse the pinned runtime manifest. Native storage and v3 admission are different claims."""
    from join_runtime_evidence import decode, field_rows, join, open_pinned
    from rust.migration.state_schema import M0, declarations, verify_independent_roots
    from seal_state_evidence import LEGACY_STATUS, LIVE_STATUS

    require(args.state_root and args.state_sha256, "Supply both --state-root and --state-sha256")
    require(not any((args.source_receipt, args.verification_log, args.suite_receipt)),
            "Use either sealed state reports or the original storage evidence")
    root = args.state_root.resolve(strict=True)
    raw = args.state.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == args.state_sha256, "State manifest pin differs")
    manifest = decode(raw)
    joined = join(root, manifest)
    require(all(joined["source"][field] == credits["source"][field] for field in ("commit", "tree")),
            "Coverage source differs from the state manifest")
    pins = joined["receipt_sha256"]
    if "reconciliation" in pins:
        require(pins["reconciliation"] == reconciliation_sha256, "Reconciliation differs from state evidence")
    reports = {ref["kind"]: decode(open_pinned(root, ref)) for ref in manifest["evidence"]
               if ref["kind"] in ("state_live", "state_v3")}
    require(len(reports) == 2, "Both live storage and historical admission reports are required")
    rows = field_rows(reports, credits["source"])
    data = (ROOT / "rust/migration/state_contract.json").read_bytes()
    contract = decode(data)
    verify_independent_roots(contract)
    fields = ("origin", "family", "python_type", "legacy_location")
    expected = {(r["model"], r["field"]): tuple(r[k] for k in fields)
                for r in declarations(ROOT, contract["models"])}
    require(contract["commit"] == credits["baseline_source"]["commit"] == M0, "State baseline differs")
    for tag, field, statuses in (("state_live", "native_status", LIVE_STATUS),
                                 ("state_v3", "legacy_priority_import", LEGACY_STATUS)):
        report = reports[tag]
        counts = Counter(r[field] for r in rows[tag].values())
        require(set(counts) <= statuses and counts == report["counts"], f"Incorrect {tag} status totals")
        require(report["identity"]["baseline_commit"] == M0
                and report["source"]["m0_contract_sha256"] == hashlib.sha256(data).hexdigest()
                and {k: tuple(r[f] for f in fields) for k, r in rows[tag].items()} == expected,
                f"Unmatched {tag} declaration identities")
        for table, origin, key in (("supplements", "supplemental_state_roots", "root"),
                                   ("open_carriers", "open_carrier_contracts", "field")):
            require({r[key]: r for r in report[table]} == {r[key]: r for r in contract[origin]},
                    f"Unmatched {tag} {table}")
    return reports["state_live"], {
        "storage_source": reports["state_live"]["source"],
        "storage_version": reports["state_live"]["kind"],
        "state_receipts": {key: pins[key] for key in reports},
        "state_reconciliation_binding": "digest" if "reconciliation" in pins else "source",
        "historical_admission": reports["state_v3"]["counts"],
        "historical_profile": reports["state_v3"]["record_profile"],
    }


def summarize(args):
    raw_credits = args.reconciliation.read_bytes()
    credits, inv = json.loads(raw_credits), load(args.inventory)
    credit_pin = hashlib.sha256(raw_credits).hexdigest()
    require(inv["provenance"]["source_revision"] == credits["source"]["commit"], "Wrong candidate source")
    if args.state_root or args.state_sha256:
        state, storage_fields = joined_storage(args, credits, credit_pin)
    else:
        state = load(args.state)
        validate_storage(args, state, credits["baseline_source"]["commit"])
        storage = state.get("storage_source")
        if storage:
            source = credits["source"]
            require(source["tree"] == storage["candidate_tree"]
                    or (source["commit"], source["tree"]) == (storage["base_commit"], storage["base_tree"]),
                    "Storage was captured on a different source")
        storage_fields = {"storage_source": storage, "storage_version": state["version"]}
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
        "inputs": {"reconciliation": credit_pin, **{k: digest(getattr(args, k)) for k in ("state", "inventory", "roster")}},
        "commander_programs": frontier["card_program_status_counts"],
        "incomplete_programs_with_exact_nodes": incomplete, "exact_nodes_on_incomplete_programs": exact,
        "census": pins, "frontier_fingerprint": frontier["fingerprint"],
        **storage_fields,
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
    registration = sub.add_parser("registrations", help="Ordered stock registration for issued gameplay trials")
    registration.add_argument("--db", required=True, type=Path)
    registration.add_argument("--output", required=True, type=Path)
    registration.add_argument("--deck", required=True, action="append", help="Exact published name, in seat order")
    starters = sub.add_parser("starters")
    starters.add_argument("--output", type=Path, required=True)
    starters.add_argument("--deck", action="append",
                          help="Exact published name for a gameplay fixture. Omit to retain every deck in coverage.")
    report = sub.add_parser("report")
    for name in ("census", "inventory", "state", "reconciliation", "roster", "output"):
        report.add_argument("--" + name, type=Path, required=True)
    report.add_argument("--state-root", type=Path, help="Evidence directory for a sealed manifest supplied to --state")
    report.add_argument("--state-sha256", help="Reviewed SHA-256 of the sealed manifest supplied to --state")
    report.add_argument("--source-receipt", type=Path)
    report.add_argument("--verification-log", type=Path)
    report.add_argument("--suite-receipt", type=Path)
    args = cli.parse_args()
    if args.mode == "registrations":
        result = registered_starters(args.deck, args.db)
    elif args.mode == "starters":
        result = selected_starters(args.deck)
    else:
        result = summarize(args)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
