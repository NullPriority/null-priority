"""Certify the actual /duel featured lists against a local Commander catalog.

Example: python -m scripts.duel_deck_audit --db path/to/pinned.sqlite3
Optional --manifest writes the exact lists for scripts.local_ai_eval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path

from quorune import CardDatabase, CommanderSession, DeckLoader, GameConfig, parse_deck_text
from quorune.characteristic_read_frames import pinned_oracle_program_reads
from quorune.record import database_fingerprint
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import PreparedDeckRules
from scripts.local_ai_eval import offline
from server.codex_deck_review import _construction_issues, commander_build_issues
from server.deck_readiness import assess_deck, programs_ready
from server.duel_decks import practice_lists
from server.room_rules import BROWSER_REVIEW_PROFILE


def audit(db: CardDatabase) -> dict:
    blocked, rows, reviewed = [], [], []
    identities = set()
    with offline(blocked), _capability_validation_snapshot():
        loader = DeckLoader(db)
        for preset in practice_lists():
            deck = parse_deck_text(preset["list"], name=preset["name"], commander=preset["commander"],
                                   source="browser-upload", card_db=db)
            loader.resolve_names(deck)
            # Exercise the existing offline deck-builder checks, including the
            # commander designation and the bracket limits when one is claimed.
            issues = commander_build_issues({
                "validation": {"issues": _construction_issues(loader, deck), "starting_count": deck.total_cards()},
                "proposed_entries": [entry.to_dict() for entry in deck.entries],
            }, preset["bracket"])
            construction, legality = loader.check_commander_deck(deck)
            issues = list(dict.fromkeys([*issues, *construction, *(row["message"] for row in legality)]))
            if db.lookup(preset["commander"], fuzzy=False).oracle_id != preset["cid"]:
                issues.append("Commander identity mismatch")
            registry, checked = SemanticRegistry(), {}
            with pinned_oracle_program_reads(registry, catalog=db):
                report = assess_deck(db, deck, registry=registry, checked_card_programs=checked)
                prepared = PreparedDeckRules.from_preflight(db, deck, registry, report, checked)
            cards = report.get("cards", [])
            identities.update(row["oracle_id"] for row in cards)
            incomplete = [row["name"] for row in cards if row["status"] != "fully_playable"
                          or not row.get("card_program_strict_capability_ready") or not row.get("source_hash_match")]
            ready = (not issues and not incomplete and prepared is not None and programs_ready(report)
                     and report.get("card_rules_ready") and report.get("fully_playable_cards") == 100
                     and deck.total_cards() == 100)
            rows.append({
                "commander": preset["commander"], "bracket": preset["bracket"], "issues": issues,
                "list": report.get("deck_list_fingerprint"), "cards": deck.total_cards(),
                "fully_playable": report.get("fully_playable_cards"), "partial": report.get("partial_cards"),
                "unresolved": report.get("unresolved_cards"), "incomplete": incomplete,
                "card_rules_ready": report.get("card_rules_ready"), "room_ready": programs_ready(report),
                "strict_format_ready": report.get("trusted_only_ready"),
                "format_blocks": report.get("strict_binding_blockers", [])[:3],
                "bindings": dict(Counter(row.get("card_program_trust_basis") for row in cards)),
                "passed": bool(ready),
            })
            reviewed.append((deck, prepared))
        opened = 0
        if rows and all(row["passed"] for row in rows):
            # Every featured list starts on both sides of a real Commander duel.
            for i, (player, bot) in enumerate(zip(reviewed, reviewed[1:] + reviewed[:1], strict=True)):
                decks = {"A": player[0], "B": bot[0]}
                rules = CommanderSession.prepare_rules(
                    db, decks, review_profile=BROWSER_REVIEW_PROFILE, submitted_decks=(player[1], bot[1]),
                )
                config = GameConfig(seed=40610 + i, starting_life=40, auto_pass_empty_priority=True,
                                    profile="commander_duel", review_profile=BROWSER_REVIEW_PROFILE,
                                    semantic_policy="trusted_only", manual_active_main_phase=True)
                game = CommanderSession.create(db, decks, config=config, first_player="A", prepared_rules=rules)
                if (game.state.game_over or not game.pending_principals()
                        or any(player.life != 40 for player in game.state.players.values())):
                    raise ValueError("Unexpected opening for " + rows[i]["commander"])
                opened += 1
    return {"catalog": database_fingerprint(db)["metadata_hash"], "featured": rows, "unique_oracle_ids": len(identities),
            "initialized_duels": opened, "external_attempts": len(blocked),
            "passed": bool(rows) and opened == len(rows) and not blocked}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.getenv("MTG_CARD_DB", "data/scryfall-current.sqlite3"))
    parser.add_argument("--report", type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    with CardDatabase(args.db.resolve(strict=True)) as db:
        result = audit(db)
    for path, payload in ((args.report, result), (args.manifest, practice_lists())):
        if path:
            with path.open("x", encoding="utf-8") as out:
                json.dump(payload, out, indent=2, ensure_ascii=False)
                out.write("\n")
    for deck in result["featured"]:
        print(deck["commander"], deck["fully_playable"], "pass" if deck["passed"] else deck)
    print("Initialized duels", result["initialized_duels"], "External attempts", result["external_attempts"])
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
