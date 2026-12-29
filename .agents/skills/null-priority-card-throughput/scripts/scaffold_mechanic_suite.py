"""Generate a minimal, lint-clean (NP001-NP016) e2e_catalog_action test scaffold.

Eliminates authors rewriting the same ~150 lines of InheritedNativeFixture,
_active_card_db_path, privacy sentinel, replay(load=True), and rollback hash
scaffolding from scratch on every new mechanic suite.

Defaults to printing to stdout (safe read-only); pass --out to write a file.

Usage:
    python scaffold_mechanic_suite.py --slug etb_tap_draw --cards "Card One,Card Two"
    python scaffold_mechanic_suite.py --slug etb_tap_draw --cards-json packet.json --out tests/test_etb_tap_draw.py
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CAMPAIGN_SUFFIX_RE = re.compile(r"(?:_m28|_gem\d+|_w\d+|_slice\d+)$", re.I)


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return re.sub(r"_+", "_", s)


def camel_case(slug: str) -> str:
    return "".join(part.capitalize() for part in slug.split("_") if part)


def build_scaffold(slug: str, cards: list[dict], rule_module: str | None) -> str:
    if CAMPAIGN_SUFFIX_RE.search(slug):
        raise ValueError(f"Refusing campaign/wave suffix in slug: {slug!r}")
    cls_name = f"{camel_case(slug)}EngineTests"
    rm = rule_module or f"quorune.rules.{slug}"
    card_entries = "\n".join(
        f'    {{"name": {c["name"]!r}, "oracle_id": {c.get("oracle_id", "")!r}}},'
        for c in cards
    )
    e2e_methods = []
    for c in cards:
        cs = slugify(c["name"])
        e2e_methods.append(
            f'''    def test_e2e_catalog_action_{cs}_{slug}(self) -> None:
        """Real catalog card -> legal.actions offer -> visibility/timing -> replay -> result."""
        card_name = {c["name"]!r}
        self._require_catalog_card(card_name)
        # TODO: Stage real lands & prerequisites BEFORE prepare_checkpoint (CR 500.4).
        # TODO: Obtain real legal offer from packet["decision"]["ctx"]["legal"]["actions"] and submit it.
        # TODO: Assert opponent view redacts hidden info using PRIVACY_SENTINEL.
        # TODO: Assert priority/timing window and expected Oracle effect.
        # TODO: Assert replay(load=True) authoritative_state_hash matches live hash.
        raise NotImplementedError(f"Wire real legal-action witness for {{card_name}}")
'''
        )

    methods_block = "\n".join(e2e_methods)
    return f'''"""Canonical neutral E2E tests for `{slug}` (`{rm}`).

Evidence contract:
- Every accepted card needs an `e2e_catalog_action` witness loading the real
  catalog card, submitting an unmodified legal engine offer, checking opponent
  visibility/timing, verifying effect + `replay(load=True)` hash match, and
  including a plausible-mistake negative control with unchanged rollback hash.
- Zero test-local compiler/rules hooks (NP016).
"""
from __future__ import annotations

import os
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    is_compact_profile,
    make_unique_sentinel,
    require_catalog_card,
)

CARDS = (
{card_entries}
)

# Unique sentinel that cannot collide with starter commander/basic-land fixtures.
PRIVACY_SENTINEL = make_unique_sentinel({slug!r})


class {cls_name}(InheritedNativeFixture, unittest.TestCase):
    """End-to-end catalog-action & negative rollback tests for `{slug}`."""

    def _require_catalog_card(self, db, name: str):
        return require_catalog_card(self, db, name)

{methods_block}
    def test_negative_rollback_and_invalid_choice_{slug}(self) -> None:
        """Plausible mistake fails closed without mutating authoritative_state_hash."""
        # TODO: Capture pre_hash = session.authoritative_state_hash (or equivalent).
        # TODO: Submit invalid target / timing / seat / unpaid cost.
        # TODO: Assert rejection AND post_hash == pre_hash.
        raise NotImplementedError("Wire plausible-mistake rollback check")

    def test_pinned_oracle_texts_compile_{slug}(self) -> None:
        """All pinned Oracle records compile under commander_review without material residuals."""
        # TODO: Assert ir.status == "exact" and no material residuals for CARDS.
        raise NotImplementedError("Wire exact compilation assertion")


if __name__ == "__main__":
    unittest.main()
'''


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Generate lint-clean e2e_catalog_action test scaffold.")
    ap.add_argument("--slug", required=True, help="Neutral mechanic slug (snake_case, no wave/m28 suffix)")
    ap.add_argument("--card", action="append", default=[], help="Repeatable exact card name (safe for names containing commas)")
    ap.add_argument("--cards", default="", help="Pipe-delimited ('A|B') or comma-delimited list (prefer --card or | for legendary names)")
    ap.add_argument("--cards-json", type=Path, default=None, help="JSON list of {name, oracle_id}")
    ap.add_argument("--rule-module", default=None, help="Optional production module path")
    ap.add_argument("--out", type=Path, default=None, help="Output file (defaults to stdout)")
    args = ap.parse_args(argv)

    cards: list[dict] = []
    if args.cards_json:
        loaded = json.loads(args.cards_json.read_text(encoding="utf-8"))
        cards = loaded["cards"] if isinstance(loaded, dict) and "cards" in loaded else loaded
    elif args.card:
        cards = [{"name": n.strip(), "oracle_id": ""} for n in args.card if n.strip()]
    elif args.cards:
        sep = "|" if "|" in args.cards else ("\n" if "\n" in args.cards else ",")
        cards = [{"name": n.strip(), "oracle_id": ""} for n in args.cards.split(sep) if n.strip()]
    if not cards:
        raise SystemExit("Provide --card, --cards, or --cards-json")

    content = build_scaffold(args.slug.strip(), cards, args.rule_module)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(content, encoding="utf-8", newline="\n")
        print(f"WROTE {args.out} ({len(cards)} card(s), {len(content.splitlines())} lines)")
    else:
        sys.stdout.write(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
