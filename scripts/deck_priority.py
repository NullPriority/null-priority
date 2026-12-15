"""Derive the private deck-first work queue from current saved deck preflights."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


def demand(store):
    counts = Counter()
    with closing(sqlite3.connect(Path(store).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for (raw,) in db.execute("SELECT preflight_json FROM decks WHERE library_removed_at IS NULL"):
            cards = json.loads(raw or "{}").get("cards", [])
            counts.update({c["oracle_id"] for c in cards if c.get("oracle_id") and (
                c.get("status") != "fully_playable" or c.get("trust_level") != "trusted"
                or not c.get("card_program_strict_capability_ready") or c.get("unresolved")
            )})
    requests = Path(store).resolve().with_name("coverage-requests.sqlite3")
    if requests.is_file():
        with closing(sqlite3.connect(requests.as_uri() + "?mode=ro", uri=True)) as db:
            for (oid,) in db.execute("SELECT oracle_id FROM requests"):
                counts.setdefault(oid, 1)
    return counts


def ordered_candidates(counts, ranked, check, excluded=()):
    """Count each card once per deck. Keep original ranks for existing assignments."""
    by_id = {r["oracle_id"]: r for r in ranked}
    seen = set(excluded)
    for priority, oid in enumerate(sorted(counts, key=lambda x: (
        -counts[x], by_id.get(x, {}).get("rank", float("inf")), x
    )), 1):
        if oid in seen:
            continue
        seen.add(oid)
        row = check(oid)
        if row:
            yield {**by_id.get(oid, {"rank": -priority, "dataset": "saved decks"}),
                   **row, "oracle_id": oid, "deck_priority": counts[oid]}
    for row in ranked:
        if row["oracle_id"] not in seen:
            seen.add(row["oracle_id"])
            yield row


def deck_first(store, catalog, ranked, excluded=()):
    from quorune.carddb import CardDatabase
    from quorune.card_programs.commands import (
        SemanticRegistry, _compile_best_available, load_default_capability_registry,
    )
    counts = demand(store)
    registry = SemanticRegistry()
    caps = load_default_capability_registry()
    with CardDatabase(catalog) as db:
        def check(oid):
            card = db.by_oracle_id(oid)
            if card.legalities.get("commander") != "legal":
                return None
            program = _compile_best_available(db, card, registry=registry, capabilities=caps, profile="commander_review")
            trust = program.trust_closure
            if trust["trusted"] and trust["strict_capability_ready"] and not program.residuals:
                return None
            return dict(name=card.name, pinned_name=card.name, oracle=card.oracle_text, status="candidate",
                        blockers=trust["blockers"], residuals=program.to_dict()["residuals"])
        yield from ordered_candidates(counts, ranked, check, excluded)


def read_rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream]


def merge_snapshot(snapshot, ranked):
    """Use a completed, locally screened snapshot. Do not import deck metadata."""
    gaps = {}
    for row in snapshot:
        oid = row["oracle_id"]
        if not oid or oid in gaps or row["status"] != "candidate" or row["deck_priority"] < 1:
            raise ValueError("Expected distinct screened deck candidates")
        gaps[oid] = row
    counts = {oid: row["deck_priority"] for oid, row in gaps.items()}

    def candidate(oid):
        row = gaps[oid]
        return {key: row[key] for key in (
            "name", "pinned_name", "status", "blockers", "residuals", "oracle"
        ) if key in row}

    yield from ordered_candidates(counts, ranked, candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--store", type=Path, help="read the saved-deck store in read-only mode")
    source.add_argument("--priority-file", type=Path, help="reuse completed deck-only JSONL")
    parser.add_argument("--db", type=Path, help="pinned card catalog for --store")
    parser.add_argument("--ranking", type=Path, help="append remaining EDHREC rows in their original order")
    parser.add_argument("--output", type=Path, help="create a new private JSONL file and report its SHA-256")
    args = parser.parse_args()
    if args.store and not args.db:
        parser.error("--store requires --db")
    ranked = read_rows(args.ranking) if args.ranking else []
    if args.store:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        rows = deck_first(args.store, args.db, ranked)
    else:
        rows = merge_snapshot(read_rows(args.priority_file), ranked)
    if not args.output:
        for row in rows:
            print(json.dumps(row), flush=True)
        return
    payload = b"".join((json.dumps(row) + "\n").encode() for row in rows)
    with args.output.open("xb") as output:
        output.write(payload)
    print(json.dumps({"ranking": str(args.output.resolve()), "ranking_sha256": hashlib.sha256(payload).hexdigest()}))


if __name__ == "__main__":
    main()
