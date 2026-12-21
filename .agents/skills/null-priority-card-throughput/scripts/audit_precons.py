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
    from quorune.oracle_ir import compile_oracle_card
    from quorune.rules.capabilities import load_default_capability_registry
    from server.deck_readiness import assess_deck, programs_ready, _trusted_row

    decks = {d.precon_id: d for d in load_precon_cache(args.precons)}
    unknown = set(args.ids) - set(decks)
    if unknown:
        parser.error("Unknown precon IDs: " + ", ".join(sorted(unknown)))
    with CardDatabase(args.db) as db, db.pinned_reads():
        index = build_scryfall_id_index(db)
        registry = load_default_capability_registry()
        clauses = {}
        for deck_id in dict.fromkeys(args.ids):
            result = {"precon": deck_id, "evidence": "triage_only", "issues": []}
            try:
                resolved = resolve_precon_cards(decks[deck_id], db, scryfall_id_index=index)
                if resolved.unresolved_cards:
                    raise ValueError("Unresolved catalog references")
                result["format_issues"] = DeckLoader(db).validate_commander_deck(resolved.deck)
                report = assess_deck(db, resolved.deck)
                result["programs_ready"] = programs_ready(report)
                result["card_rules_ready"] = report.get("card_rules_ready")
                result["trusted_only_ready"] = report.get("trusted_only_ready")
                result["match_blockers"] = report.get("strict_binding_blockers", [])
                result["copies"] = sum(r["quantity"] for r in report["cards"])
                for row in report["cards"]:
                    oid = row["oracle_id"]
                    if oid not in clauses:
                        ir = compile_oracle_card(db.by_oracle_id(oid), capability_registry=registry,
                                                 capability_profile="commander_review")
                        clauses[oid] = (ir.status == "exact" and not ir.material_residuals, [
                            [face.face_id, node.node_id, node.template_id]
                            for face in ir.faces for node in face.nodes
                            if not node.lowerable and (node.effects or node.handlers)
                        ])
                    exact, deferred = clauses[oid]
                    binding = row.get("card_program_runtime_binding") or {}
                    strict = binding.get("strict_capability_ready") is True
                    if exact and strict and _trusted_row(row) and not deferred and binding.get("ability_bindings"):
                        continue
                    result["issues"].append(dict(oracle_id=oid, name=row["name"], exact=exact,
                        strict=strict, preflight=row["status"], reasons=row.get("unresolved", []),
                        bindings=len(binding.get("ability_bindings", [])), check_native_or_missing=deferred))
            except (KeyError, RuntimeError, ValueError) as exc:
                result["error"] = str(exc)
                result["programs_ready"] = False
            print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
