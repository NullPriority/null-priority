"""Verify the authored Commander chapter with the installed rules and pinned card DB.

Run from the repository root with
    python -m scripts.campaign_content_audit --db path/to/pinned.sqlite3

To author a revision, edit server/campaign_data. In cards.json, map each exact
printed name to [canonical Oracle UUID, primary role, acquisition tier]. Use
base for nonrewards. No basic land may be sold or awarded. In ember_march.json
put repeated basics in lands and each single copy in library. Keep the commander
and 12 distinct reserves separate. Each enemy package is [three outgoing names,
three incoming names]. Reserve different slots and new cards for each town.
Add a short label under archetypes for each leader. For an alliance, specify
two compatible mono origins and a full replacement deck with an empty reserve
list. An existing starter can also be an alliance by referencing its key and
providing just origins. Keep these paths usable without a shop purchase.
Append new IDs to preserve
the existing pools. Change the chapter version for incompatible revisions and
coordinate existing saves. Re-run this audit and actual paired gameplay
before shipping. Passing establishes admission and initialization, not strength.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
import time

from quorune import CardDatabase, CommanderSession
from quorune.record import database_fingerprint
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import PreparedDeckRules
from scripts.local_ai_eval import offline
from server.campaign_content import DATA, enemy_deck, legal_deck, load_content
from server.campaign_match import frontier_duel
from server.deck_readiness import assess_deck, programs_ready
from server.room_rules import BROWSER_REVIEW_PROFILE


def configurations(content):
    """Enumerate every permitted occupation subset, including no reinforcements."""
    for key, row in content["enemies"].items():
        count = 4 if key == "boss" else 0 if key in ("liberation", "practice") else 1
        if set(row["packages"]) != (set(content["towns"]) if count else set()):
            raise ValueError(f"Unexpected occupation options for {key}")
        seen = set()
        for size in range(count + 1):
            for subset in combinations(content["towns"], size):
                deck = enemy_deck(content, key, subset)
                slots = frozenset(deck["cards"].items())
                if slots in seen or not set(row["signature"]).issubset(deck["cards"]):
                    raise ValueError(f"Duplicate variant or missing signature in {key}")
                seen.add(slots)
                yield key, subset, deck


def _review(db, content, deck):
    definition = legal_deck(db, content, deck)
    registry, programs = SemanticRegistry(), {}
    result = assess_deck(db, definition, registry=registry, checked_card_programs=programs)
    if not (programs_ready(result) and result["card_rules_ready"] and result["fully_playable_cards"] == 100):
        issues = [r["name"] for r in result.get("cards", ())
                  if r["status"] != "fully_playable" or not r.get("card_program_strict_capability_ready")]
        raise ValueError(f"Campaign rules preflight failed for {deck['name']} ({', '.join(issues)})")
    prepared = PreparedDeckRules.from_preflight(db, definition, registry, result, programs)
    return definition, prepared


def _start(db, player, opponent, seed):
    decks = {"A": player[0], "B": opponent[0]}
    submissions = (player[1], opponent[1])
    prepared = CommanderSession.prepare_rules(
        db, decks, review_profile=BROWSER_REVIEW_PROFILE,
        submitted_decks=submissions if all(submissions) else None,
    )
    session = CommanderSession.create(db, decks, prepared_rules=prepared,
                                      config=frontier_duel(seed), first_player="A")
    if (session.state.game_over or not session.pending_principals()
            or any(p.life != 40 for p in session.state.players.values())):
        raise ValueError("Duel did not open on the expected campaign rules")


def _collection(db, content, starter):
    cards, deck = content["cards"], starter["deck"]
    additions = starter["reserves"] + starter["compatible"]
    if len(additions) != len(set(additions)) or set(additions).intersection(deck["cards"]):
        raise ValueError("A reward is already in the starting collection")
    flexible = next(oid for oid in deck["cards"] if cards[oid]["role"] == "threat")
    for card in additions:
        swapped = deepcopy(deck)
        del swapped["cards"][flexible]
        swapped["cards"][card] = 1
        legal_deck(db, content, swapped)
    # Cover every award under the real readiness gate in full-size test decks.
    # This is a composition probe, not a proposed loadout.
    basic = next(k for k in deck["cards"] if cards[k]["basic"])
    colorless = [oid for oid in content["basics"] if not cards[oid]["colors"]]
    picks = additions + colorless
    for offset in range(0, len(picks), 98):
        members = picks[offset:offset + 98]
        body = {oid: 1 for oid in members}
        body[basic] = 99 - len(body)
        _review(db, content, dict(deck, name="Collection probe", cards=body))
    role_counts = Counter()
    for oid, count in deck["cards"].items():
        role_counts[cards[oid]["role"]] += count
    options = [cards[key] for key in starter["compatible"]]
    focuses = Counter(label for card in options for label in card["focus"])
    shops = {key: sum(card["role"] in row["roles"] and card["tier"] == "specialist" for card in options)
             for key, row in content["towns"].items()}
    if (len(options) < 50 or set(focuses) != {"creatures", "spells", "artifacts"}
            or not all(shops.values())):
        raise ValueError(f"Insufficient focused rewards or shop choices for {starter['name']}")
    return dict(library_roles=dict(role_counts), reserves=len(starter["reserves"]),
                single_substitutions=len(additions), compatible=len(starter["compatible"]),
                colors=cards[deck["commander"]]["colors"], focus=dict(focuses),
                specialists_by_town=shops, tiers=dict(Counter(c["tier"] for c in options)))


def _sources():
    root = DATA.parent.parent
    files = ["scripts/campaign_content_audit.py", "server/campaign_content.py", "server/campaign_match.py",
             "server/deck_readiness.py", "quorune/deck.py", "quorune/session.py", "quorune/preflight.py"]
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in files}


def _alliance_paths(db, content):
    """Check each upgrade against the full old library and the available reserve."""
    paths = {}
    starts = content["starters"]
    cards = content["cards"]
    for origin in content["initial_starters"]:
        old = starts[origin]
        if len(cards[old["deck"]["commander"]]["colors"]) != 1:
            continue
        paths[origin] = []
        for key, offer in content["allies"].items():
            if origin not in offer["origins"]:
                continue
            commander = offer["deck"]["commander"]
            colors = set(cards[commander]["colors"])
            origins = {c for root in offer["origins"] for c in cards[starts[root]["deck"]["commander"]]["colors"]}
            if len(colors) != 2 or colors != origins:
                raise ValueError(f"Commander identity mismatch for {key}")
            if any(not colors.issuperset(cards[oid]["colors"]) for oid in old["reserves"]):
                raise ValueError(f"Off-color reserve on path from {origin} to {key}")
            # The old library is an identity witness, not a suggested two-color mana base.
            legal_deck(db, content, dict(old["deck"], commander=commander))
            paths[origin].append(key)
        if len(paths[origin]) < 2:
            raise ValueError(f"Missing alliance route for {origin}")
    return paths


def audit(db):
    started = time.perf_counter()
    sources = _sources()
    blocked = []
    with offline(blocked), db.pinned_reads(), _capability_validation_snapshot():
        content = load_content(db)
        paths = _alliance_paths(db, content)
        starters = []
        growth = {}
        for key, starter in content["starters"].items():
            starters.append(_review(db, content, starter["deck"]))
            growth[key] = _collection(db, content, starter)
        games, seen = [], set()
        for starter in content["starters"].values():
            seen.update((starter["deck"]["commander"], *starter["deck"]["cards"], *starter["reserves"]))
        seen.update(content["rewards"])
        seen.update(k for k in content["basics"] if not content["cards"][k]["colors"])
        for i, (key, subset, deck) in enumerate(configurations(content)):
            result = _review(db, content, deck)
            _start(db, starters[i % len(starters)], result, 60100 + i)
            games.append({"enemy": key, "doctrines": list(subset)})
            seen.update((deck["commander"], *deck["cards"]))
        if seen != set(content["cards"]) or blocked:
            raise ValueError("Some content is unaccounted for or made an external request")
        return dict(
            version=content["version"], database=database_fingerprint(db)["metadata_hash"],
            sources=sources, sources_unchanged=sources == _sources(),
            inputs={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(DATA.glob("*.json"))},
            identities=len(seen), rewards=len(content["rewards"]), starters=growth,
            initial_starters=content["initial_starters"], alliance_paths=paths,
            certified_decks=len(starters) + len(games), initialized_duels=len(games),
            configurations=games, external_attempts=len(blocked), seconds=round(time.perf_counter()-started, 3),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", type=Path, default=os.environ.get("MTG_CARD_DB", "data/scryfall-current.sqlite3"))
    parser.add_argument("--report", type=Path, help="Also write JSON to a new local report file.")
    args = parser.parse_args()
    with CardDatabase(args.db.resolve(strict=True)) as db:
        report = audit(db)
    serialized = json.dumps(report, indent=2)
    if args.report:
        with args.report.open("x", encoding="utf-8") as output:
            output.write(serialized + "\n")
    print(serialized)


if __name__ == "__main__":
    main()
