"""List Commander precons with complete, exact and trusted card coverage.

Run from a checkout with a pinned catalog and an offline managed precon cache.
Card coverage, Commander registration and format certification are separate.
This read-only check does not provide gameplay or replay evidence.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

if __package__:
    from .tooling_io import run_git as _tooling_run_git
else:
    _repo_root = str(Path(__file__).resolve().parents[1])
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)
    from scripts.tooling_io import run_git as _tooling_run_git


def _tally(copies):
    result = Counter()
    for oid, quantity in copies:
        result[oid] += quantity
    return result


def coverage(db, resolved, registry):
    from scripts.deck_clause_audit import assess_commander_list, inspect_card
    from server.precon_catalog import _precon_cardset_fingerprint

    base = dict(id=resolved.precon.precon_id, name=resolved.precon.name,
                release=resolved.precon.release_date, covered=False, review=[],
                legal=False, registration_ready=False, trusted_only_ready=False)
    if resolved.unresolved_cards:
        return dict(base, error="unresolved catalog references", missing=len(resolved.unresolved_cards))
    try:
        inventory = _precon_cardset_fingerprint(resolved, db)
        expected = _tally((oid, qty) for _, oid, qty in inventory)
        report, programs, checks = assess_commander_list(db, resolved.deck)
        actual = _tally((r["oracle_id"], r["quantity"]) for r in report["cards"])
        if not expected or actual != expected:
            return dict(base, error="preflight inventory mismatch")
        base.update(checks, copies=sum(actual.values()), unique=len(actual),
                    legal=not checks["format_issues"] and checks["registration_ready"])
        if not checks["programs_ready"] or not checks["card_rules_ready"]:
            return dict(base, error="card rules or program admission incomplete")
        for row in report["cards"]:
            oid = row["oracle_id"]
            issue = inspect_card(db, db.by_oracle_id(oid), row, programs.get(oid), registry)
            if issue is None:
                continue
            if issue["disposition"] == "blocked":
                return dict(base, error="card failed exact or trusted checks", blocker=issue)
            if issue["name"] not in base["review"]:
                base["review"].append(issue["name"])
        base["covered"] = True
        return base
    except (LookupError, TypeError, ValueError, RuntimeError) as exc:
        return dict(base, error=type(exc).__name__)


def scan(db, decks, registry, *, progress=False):
    from server.precon_catalog import _groups

    groups = _groups(decks, db)
    groups.sort(key=lambda group: group[0].precon.release_date or "", reverse=True)
    for index, group in enumerate(groups, start=1):
        # Grouping uses board, Oracle identity and summed copies. Evaluate all
        # distinct products so a missing printing or invalid variant stays visible.
        members = [coverage(db, resolved, registry) for resolved in group]
        if progress:
            print(f"{index}/{len(groups)} {members[0]['id']}", file=sys.stderr, flush=True)
        yield dict(canonical=members[0]["id"], members=members)


def summarize(groups):
    eligible = [r for g in groups for r in g["members"] if r["covered"]]
    return dict(groups=len(groups), products=sum(len(g["members"]) for g in groups),
                covered_groups=sum(any(r["covered"] for r in g["members"]) for g in groups),
                covered_products=len(eligible), legal_products=sum(r["legal"] for r in eligible),
                review_products=sum(bool(r["review"]) for r in eligible),
                trusted_only_products=sum(r["trusted_only_ready"] for r in eligible))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="pinned Oracle and rulings SQLite catalog")
    parser.add_argument("--precons", type=Path, required=True, help="managed offline precon cache")
    parser.add_argument("--json", action="store_true", help="include all groups, failed checks and edition IDs")
    parser.add_argument("--progress", action="store_true", help="report progress to stderr")
    parser.add_argument("--ids", nargs="+", help="restrict to specific MTGJSON precon IDs")
    args = parser.parse_args()
    root = Path.cwd()
    if not (root / "quorune/preflight.py").is_file() or not args.db.is_file():
        parser.error("Run from the repository root with a real pinned database")
    sys.path.insert(0, str(root))
    from quorune.carddb import CardDatabase
    from quorune.mtgjson_precons import load_precon_cache
    from quorune.oracle_ir import ORACLE_COMPILER_VERSION
    from quorune.rules.capabilities import load_default_capability_registry

    decks = list(load_precon_cache(args.precons))
    if args.ids:
        selected = set(args.ids)
        unknown = selected - {deck.precon_id for deck in decks}
        if unknown:
            parser.error("Unknown precon IDs: " + ", ".join(sorted(unknown)))
        decks = [deck for deck in decks if deck.precon_id in selected]
    if not decks:
        parser.error("No precons found in the supplied cache")
    head = _tooling_run_git(Path.cwd(), "rev-parse", "HEAD", check=False, text=True, strip=True)
    registry = load_default_capability_registry()
    with CardDatabase(args.db) as db, db.pinned_reads():
        groups = list(scan(db, decks, registry, progress=args.progress))
    totals = summarize(groups)
    if args.json:
        print(json.dumps(dict(head=head or None, utc=datetime.now(timezone.utc).isoformat(),
                              profile="commander_review", compiler=ORACLE_COMPILER_VERSION,
                              registry=registry.fingerprint, evidence=registry.evidence_fingerprint,
                              summary=totals, results=groups), ensure_ascii=True))
        return
    print(f"Exact and trusted card coverage for {totals['covered_groups']}/{totals['groups']} lists "
          f"({totals['covered_products']}/{totals['products']} products)")
    for group in groups:
        covered = [m for m in group["members"] if m["covered"]]
        if not covered:
            continue
        print(f"\n{covered[0]['name']}")
        for member in covered:
            legal = "pass" if member["legal"] else "blocked"
            strict = "pass" if member["trusted_only_ready"] else "blocked"
            print(f"  {member['id']}  {member['copies']} copies  Commander {legal}  trusted-only {strict}")
            if member["review"]:
                print("  Review execution owner for " + ", ".join(member["review"]))
    print("\nCoverage does not certify gameplay. Use --json to see excluded lists.")


if __name__ == "__main__":
    main()
