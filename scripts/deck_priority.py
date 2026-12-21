"""Derive the private deck-first work queue from current saved deck definitions."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


def demand(store, catalog=None, *, include_removed=False):
    """Count once per definition. Without a catalog return only historical leads."""
    counts = Counter()
    where = "" if include_removed else " WHERE library_removed_at IS NULL"
    with closing(sqlite3.connect(Path(store).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if catalog is None:
            for (raw,) in db.execute("SELECT preflight_json FROM decks" + where):
                cards = json.loads(raw or "{}").get("cards", [])
                counts.update({c["oracle_id"] for c in cards if c.get("oracle_id") and (
                    c.get("status") != "fully_playable" or c.get("trust_level") != "trusted"
                    or not c.get("card_program_strict_capability_ready") or c.get("unresolved")
                )})
        else:
            from quorune.deck import DeckDefinition
            for (raw,) in db.execute("SELECT definition_json FROM decks" + where):
                try:
                    deck = DeckDefinition.from_dict(json.loads(raw))
                    counts.update({catalog.lookup(entry.name, fuzzy=False).oracle_id for entry in deck.entries})
                except (ValueError, TypeError, LookupError):
                    raise ValueError("Cannot resolve a saved deck against the pinned catalog") from None
    requests = Path(store).resolve().with_name("coverage-requests.sqlite3")
    if requests.is_file():
        with closing(sqlite3.connect(requests.as_uri() + "?mode=ro", uri=True)) as db:
            for (oid,) in db.execute("SELECT oracle_id FROM requests"):
                counts.setdefault(oid, 1)
    return counts


def saved_deck_summary(store, catalog, *, include_removed=False):
    """Return aggregate production checks, without names, IDs, card lists or exception messages."""
    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition
    from scripts.deck_clause_audit import assess_commander_list

    where = "" if include_removed else " WHERE library_removed_at IS NULL"
    with closing(sqlite3.connect(Path(store).resolve().as_uri() + "?mode=ro", uri=True)) as store_db:
        rows = store_db.execute("SELECT definition_json FROM decks" + where).fetchall()
    totals = Counter(rows=len(rows), errors=0, legal=0, registration_ready=0,
                     card_rules_ready=0, trusted_only_ready=0, legal_with_rules=0)
    with CardDatabase(catalog) as db, db.pinned_reads():
        for raw, in rows:
            try:
                deck = DeckDefinition.from_dict(json.loads(raw))
                _, _, state = assess_commander_list(db, deck)
            except (LookupError, TypeError, ValueError, RuntimeError):
                totals["errors"] += 1
                continue
            legal = not state["format_issues"] and state["registration_ready"]
            totals["legal"] += int(legal)
            totals["legal_with_rules"] += int(legal and state["card_rules_ready"])
            for flag in ("registration_ready", "card_rules_ready", "trusted_only_ready"):
                totals[flag] += int(state[flag])
    return dict(totals)


def _audit_only(row):
    """Keep playable cards and ownership reviews out of the implementation queue."""
    review = row.get("review") or {}
    return (
        row.get("status") in {"fully_playable", "baseline_ready"}
        or row.get("preflight") == "fully_playable"
        or review.get("preflight") == "fully_playable"
        or review.get("disposition") == "review_owner"
    )


def ordered_candidates(counts, ranked, check, excluded=(), *, all_cards=False):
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
        if row and (all_cards or not _audit_only(row)):
            yield {**by_id.get(oid, {"rank": -priority, "dataset": "saved decks"}),
                   **row, "oracle_id": oid, "deck_priority": counts[oid]}
    for row in ranked:
        if row["oracle_id"] not in seen:
            seen.add(row["oracle_id"])
            if all_cards or not _audit_only(row):
                yield row


def screen_batch(cards, assess):
    """Isolate a broken program without dropping its peers or printing private exceptions."""
    if not cards:
        return {}
    try:
        return assess(cards)
    except (KeyError, ValueError, RuntimeError) as exc:
        if len(cards) == 1:
            card = cards[0]
            return {card.oracle_id: dict(name=card.name, pinned_name=card.name, oracle=card.oracle_text,
                status="candidate", blockers=["assessment_error"], residuals=[],
                review=dict(disposition="blocked", failures=["assessment_error"], error=type(exc).__name__))}
        mid = len(cards) // 2
        return {**screen_batch(cards[:mid], assess), **screen_batch(cards[mid:], assess)}


def screen_cards(db, cards, caps):
    """Reassess a batch, isolating exceptions to one Oracle ID at a time."""
    from quorune.deck import DeckDefinition, DeckEntry
    from scripts.deck_clause_audit import inspect_card
    from server.deck_readiness import assess_deck, has_integrity_blocker

    def assess(cards):
        programs = {}
        deck = DeckDefinition("Review", [DeckEntry(c.name) for c in cards], [])
        report = assess_deck(db, deck, checked_card_programs=programs)
        rows = {row["oracle_id"]: row for row in report["cards"]}
        if set(rows) != {card.oracle_id for card in cards} or has_integrity_blocker(report):
            raise ValueError("Incomplete card assessment")
        issues = {}
        for card in cards:
            oid = card.oracle_id
            row, program = rows[oid], programs.get(oid)
            issue = inspect_card(db, card, row, program, caps)
            if issue:
                binding = row.get("card_program_runtime_binding") or {}
                issues[oid] = dict(name=card.name, pinned_name=card.name, oracle=card.oracle_text,
                    status="candidate", review=issue, blockers=binding.get("blockers", []),
                    residuals=program.to_dict()["residuals"] if program else [])
        return issues

    return screen_batch(cards, assess)


def isolate_deck_issues(db, deck, caps):
    """Retain blocked-deck diagnostics without inferring readiness from independent cards."""
    cards = {}
    for entry in deck.entries:
        if entry.board in {"mainboard", "commander", "companion"}:
            card = db.lookup(entry.name, fuzzy=False)
            cards.setdefault(card.oracle_id, card)
    issues = screen_cards(db, list(cards.values()), caps)
    return [dict(row["review"], oracle_id=oid, name=cards[oid].name) for oid, row in issues.items()]


def deck_first(store, catalog, ranked, excluded=(), *, include_removed=False, all_cards=False):
    from quorune.carddb import CardDatabase
    from quorune.rules.capabilities import load_default_capability_registry

    caps = load_default_capability_registry()
    with CardDatabase(catalog) as db, db.pinned_reads():
        counts = demand(store, db, include_removed=include_removed)
        # Batch distinct cards for the server. This is triage, not whole-deck certification.
        ids = sorted(counts.keys() - set(excluded), key=lambda i: (-counts[i], i))
        candidates = {}
        for start in range(0, len(ids), 90):
            cards = [db.by_oracle_id(i) for i in ids[start:start + 90]]
            selected = cards if all_cards else [c for c in cards if c.legalities.get("commander") == "legal"]
            candidates.update(screen_cards(db, selected, caps))
        yield from ordered_candidates(counts, ranked, candidates.get, excluded, all_cards=all_cards)


def read_rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream]


def merge_snapshot(snapshot, ranked):
    """Use a completed, locally screened snapshot. Do not import deck metadata."""
    gaps = {}
    suppressed = set()
    for row in snapshot:
        oid = row["oracle_id"]
        if not oid or oid in gaps or oid in suppressed or row["deck_priority"] < 1:
            raise ValueError("Expected distinct screened deck candidates")
        if _audit_only(row):
            suppressed.add(oid)
        elif row["status"] == "candidate":
            gaps[oid] = row
        else:
            raise ValueError("Expected distinct screened deck candidates")
    counts = {oid: row["deck_priority"] for oid, row in gaps.items()}

    def candidate(oid):
        row = gaps[oid]
        result = {key: row[key] for key in (
            "name", "pinned_name", "status", "blockers", "residuals", "oracle"
        ) if key in row}

        if "review" in row:
            result["review"] = {key: row["review"][key] for key in (
                "disposition", "failures", "unmatched", "check_native_or_missing", "bindings", "preflight"
            ) if key in row["review"]}
        return result

    yield from ordered_candidates(counts, ranked, candidate, suppressed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--store", type=Path, help="read the saved-deck store in read-only mode")
    source.add_argument("--priority-file", type=Path, help="reuse completed deck-only JSONL")
    parser.add_argument("--deck-summary", action="store_true",
                        help="report whole-list checks including commander eligibility, without ranking")
    parser.add_argument("--all-cards", action="store_true", help="include playable cards with review findings, supplemental and non-Commander IDs in the audit")
    parser.add_argument("--include-removed", action="store_true", help="also inspect removed deck definitions")
    parser.add_argument("--db", type=Path, help="pinned card catalog for --store")
    parser.add_argument("--ranking", type=Path, help="append remaining EDHREC rows in their original order")
    parser.add_argument("--output", type=Path, help="create a new private JSONL file and report its SHA-256")
    args = parser.parse_args()
    if (args.include_removed or args.all_cards) and not args.store:
        parser.error("--include-removed and --all-cards require --store")
    if args.store and not args.db:
        parser.error("--store requires --db")
    if args.deck_summary and (not args.store or args.all_cards or args.ranking):
        parser.error("--deck-summary requires --store and is separate from card ranking")
    ranked = read_rows(args.ranking) if args.ranking else []
    if args.store:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        if args.deck_summary:
            rows = [saved_deck_summary(args.store, args.db, include_removed=args.include_removed)]
        else:
            rows = deck_first(args.store, args.db, ranked, include_removed=args.include_removed, all_cards=args.all_cards)
    else:
        rows = merge_snapshot(read_rows(args.priority_file), ranked)
    if not args.output:
        for row in rows:
            print(json.dumps(row), flush=True)
        return
    payload = b"".join((json.dumps(row) + "\n").encode() for row in rows)
    with args.output.open("xb") as output:
        output.write(payload)
    label = "summary" if args.deck_summary else "ranking"
    print(json.dumps({label: str(args.output.resolve()), label + "_sha256": hashlib.sha256(payload).hexdigest()}))


if __name__ == "__main__":
    main()
