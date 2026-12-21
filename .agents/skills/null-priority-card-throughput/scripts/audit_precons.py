"""Read-only triage for the current checkout. This cannot issue a completion receipt."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--precons", type=Path, required=True)
    parser.add_argument("ids", nargs="+", help="MTGJSON precon IDs to audit")
    args = parser.parse_args()
    if not Path("quorune/preflight.py").is_file() or not args.db.is_file():
        parser.error("Run in the requested repo root with a real offline card catalog")
    sys.path.insert(0, str(Path.cwd()))
    from quorune.carddb import CardDatabase
    from quorune.deck import DeckLoader
    from quorune.mtgjson_precons import build_scryfall_id_index, load_precon_cache, resolve_precon_cards
    from scripts.deck_clause_audit import inspect_card
    from scripts.deck_priority import isolate_deck_issues
    from quorune.rules.capabilities import load_default_capability_registry
    from server.deck_readiness import assess_deck, programs_ready

    decks = {d.precon_id: d for d in load_precon_cache(args.precons)}
    unknown = set(args.ids) - set(decks)
    if unknown:
        parser.error("Unknown precon IDs: " + ", ".join(sorted(unknown)))
    with CardDatabase(args.db) as db, db.pinned_reads():
        index = build_scryfall_id_index(db)
        registry = load_default_capability_registry()
        for deck_id in dict.fromkeys(args.ids):
            result = {"precon": deck_id, "evidence": "triage_only", "issues": []}
            deck = None
            try:
                resolved = resolve_precon_cards(decks[deck_id], db, scryfall_id_index=index)
                if resolved.unresolved_cards:
                    raise ValueError("Unresolved catalog references")
                deck = resolved.deck
                result["format_issues"] = DeckLoader(db).validate_commander_deck(deck)
                programs = {}
                report = assess_deck(db, resolved.deck, checked_card_programs=programs)
                result["programs_ready"] = programs_ready(report)
                result["card_rules_ready"] = report.get("card_rules_ready")
                result["trusted_only_ready"] = report.get("trusted_only_ready")
                result["match_blockers"] = report.get("strict_binding_blockers", [])
                result["copies"] = sum(r["quantity"] for r in report["cards"])
                for row in report["cards"]:
                    oid = row["oracle_id"]
                    issue = inspect_card(db, db.by_oracle_id(oid), row, programs.get(oid), registry)
                    if issue and issue not in result["issues"]:
                        result["issues"].append(issue)
            except (KeyError, RuntimeError, ValueError) as exc:
                result["error"] = str(exc)
                result.update(programs_ready=False, card_rules_ready=False, trusted_only_ready=False)
                if deck is not None:
                    try:
                        result["issues"] = isolate_deck_issues(db, deck, registry)
                    except (KeyError, RuntimeError, ValueError) as detail:
                        result["diagnostic_error"] = type(detail).__name__
            print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
