"""Reproduce the frontier's structural trials and optionally exercise the authored catalog.

Run with `python -m scripts.campaign_balance`. Supplying `--db PATH` also walks
each starter through scripted purchases, rewards and loadout edits. Select an
individual starter with `--starter ID`. This tool never starts or scores a Magic duel.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random

from server.campaign_frontier import (
    FINALE, REWARDS, TOWNS, expeditions, initial_towns, occupied, resolve_towns,
)


POLICIES = {"liberate": 1, "mixed": 2, "raid": 5}


def _operation(step, offers, threshold):
    if step % 2:
        return min(offers, key=lambda item: TOWNS.index(item[1]))
    rescues = [item for item in offers if item[0] == "liberation"]
    if len(rescues) >= threshold:
        return rescues[0]
    return next(item for item in offers if item[0] == "raid")


def _outcomes(seed: int, probability: float) -> list[bool]:
    rng = Random(seed)
    return [rng.random() < probability for _ in range(FINALE - 1)]


def _means(counts: Counter, n: int) -> dict:
    return {k: round(v / n, 4) for k, v in sorted(counts.items())}


def structural_trials(trials: int, seed: int, probability: float) -> dict:
    """Use the deployed scheduler and payout contracts with common outcomes across routes."""
    totals = {name: Counter(occupied=0, packs=0, targeted_cards=0) for name in POLICIES}
    for run in range(seed, seed + trials):
        outcomes = _outcomes(run, probability)
        for name, threshold in POLICIES.items():
            counts = totals[name]
            towns = initial_towns()
            for step, won in enumerate(outcomes, 1):
                offers = expeditions(towns, run, step)
                fronts = [town for _, town in offers] if step % 2 else []
                kind, town = _operation(step, offers, threshold)
                contract = REWARDS[kind]
                resolve_towns(towns, step, kind, town, won, fronts)
                if won:
                    counts["packs"] += contract.packs
                    counts["targeted_cards"] += contract.choose
            counts["occupied"] += len(occupied(towns))
    return {name: _means(rows, trials) for name, rows in totals.items()}


def _edit(state: dict, content: dict, route: str, used: set[str]) -> tuple[str, str] | None:
    """One plausible same-role substitution per visit, for editor coverage only."""
    from server.campaign_state import apply_action, player_deck

    deck = player_deck(state)
    library, cards = deck["cards"], content["cards"]
    compatible = content["starters"][state["starter"]]["compatible"]
    reserve = content["starters"][state["starter"]]["reserves"]
    preferences = {"liberate": ("draw", "protection"), "mixed": ("ramp", "interaction"),
                   "raid": ("interaction", "threat")}[route]
    options = []
    for new in sorted(state["collection"]):
        if new in library or new in used or (new not in compatible and new not in reserve):
            continue
        role = cards[new]["role"]
        for old in library:
            if old in used or cards[old]["basic"] or cards[old]["role"] != role:
                continue
            difference = abs(cards[old]["mv"] - cards[new]["mv"])
            if difference <= 2:
                options.append((new in reserve, role not in preferences, difference, old, new))
    if not options:
        return None
    *_, old, new = min(options)
    library[old] -= 1
    if not library[old]:
        del library[old]
    library[new] = 1
    apply_action(state, content, {"op": "save_loadout", "name": "Boss", "deck": deck, "flex": [new]})
    used.update((old, new))
    return old, new


def _walk(content, starter, route, seed, probability):
    from server.campaign_state import apply_action, commit_encounter, new_campaign, player_deck, settle_encounter

    state = new_campaign(content, "structural", seed, starter)
    focus = {"liberate": "spells", "mixed": "balanced", "raid": "creatures"}[route]
    apply_action(state, content, {"op": "focus", "focus": focus})
    used = set()
    counts = Counter(packs=0, new_compatible=0, conversions=0, shortfalls=0, swaps=0, pack_swaps=0)
    changes = []
    for step, won in enumerate(_outcomes(seed, probability), 1):
        offers = [(c["kind"], c["town"]) for c in state["choices"]]
        kind, town = _operation(step, offers, POLICIES[route])
        choice = next(c for c in state["choices"] if c["kind"] == kind and c["town"] == town)
        if step == 2:
            item = next((i for i in state["stock"] if i["town"] is None
                         and not state["collection"].get(i["card"]) and i["price"] <= state["gold"]), None)
            if item:
                apply_action(state, content, {"op": "buy", "id": item["id"]})
                counts["purchases"] += 1
        lock = commit_encounter(state, content, choice["id"])
        receipt = settle_encounter(state, content, lock["id"], f"duel-{step}", "win" if won else "loss")
        if offer := state["pending"]:
            apply_action(state, content, {"op": "claim", "id": offer["id"], "cards": offer["options"][:2]})
        for pack_id in receipt["packs"]:
            pack = next(p for p in state["packs"] if p["id"] == pack_id)
            rows = pack["cards"]
            assert len(rows) == 5 and all(r["compatible"] for r in rows[:3])
            assert all(r["id"] in content["rewards"] and not content["cards"][r["id"]]["basic"] for r in rows)
            assert kind != "raid" or rows[4]["compatible"]
            fresh = sum(r["new"] and r["compatible"] for r in rows)
            assert fresh >= 2 or pack["shortfall"] == 2 - fresh
            counts["packs"] += 1
            counts["new_compatible"] += fresh
            counts["conversions"] += sum(bool(r["converted"]) for r in rows)
            counts["shortfalls"] += bool(pack["shortfall"])
            apply_action(state, content, {"op": "present", "id": pack_id})
        if change := _edit(state, content, route, used):
            old, new = change
            counts["swaps"] += 1
            counts["pack_swaps"] += any(row["id"] == new for p in state["packs"] for row in p["cards"])
            changes.append([content["cards"][old]["name"], content["cards"][new]["name"]])
    counts["occupied"] = len(occupied(state["towns"]))
    counts["gold"] = state["gold"]
    boss = commit_encounter(state, content, "boss")
    assert boss["doctrines"] == occupied(state["towns"]) and boss["decks"]["A"] == player_deck(state)
    return counts, changes, boss["decks"]


def _recovery(content: dict, starter: str, seed: int) -> dict:
    """Reach the zero-gold, fully occupied finale using only available chapter actions."""
    from server.campaign_state import apply_action, commit_encounter, new_campaign, settle_encounter, view

    state = new_campaign(content, "recovery", seed, starter)
    spending = []

    def spend(price):
        item = next(row for row in view(state, content)["shop"] if row["price"] == price)
        apply_action(state, content, {"op": "buy", "id": item["id"]})
        spending.append(price)

    for step in range(1, FINALE):
        selected = state["choices"][0] if step % 2 else next(c for c in state["choices"] if c["kind"] == "raid")
        lock = commit_encounter(state, content, selected["id"])
        settle_encounter(state, content, lock["id"], f"lost-{step}", "loss")
        if step == 2:
            spend(100)
    spend(40)
    spend(40)
    assert state["gold"] == 0 and occupied(state["towns"]) == list(TOWNS)
    apply_action(state, content, {"op": "restore_starter"})
    normal = commit_encounter(state, content, "boss")
    settle_encounter(state, content, normal["id"], "first-attempt", "draw")
    assert state["gold"] == 0 and not state["packs"]
    # Reopen the serialized chapter before opting into assistance for one attempt.
    state = json.loads(json.dumps(state, sort_keys=True))
    assisted = commit_encounter(state, content, "boss", assisted=True)
    assert assisted["decks"]["A"] == content["starters"][starter]["deck"]
    assert assisted["decks"]["B"] == content["enemy_bases"]["boss"]
    removed = normal["decks"]["B"]["cards"].keys() - assisted["decks"]["B"]["cards"].keys()
    assert len(removed) == 12 and not assisted["doctrines"]
    assert occupied(state["towns"]) == list(TOWNS)
    for _ in range(2):
        settle_encounter(state, content, assisted["id"], "assisted", "win")
    assert state["complete"] and state["assisted"] and len(state["packs"]) == 2
    assert state["pending"]["kind"] == "signature"
    return {"losses": 6, "purchases": spending, "gold_before_boss": 0, "occupied_before_boss": len(TOWNS),
            "doctrine_cards_removed": len(removed), "assisted_packs_after_duplicate": len(state["packs"])}


def _check_pack(content, eligible, rows, expected, expected_gold):
    """Independently reconstruct which physical grants the collection should retain."""
    assert len(rows) == 5 and all(row["id"] in eligible for row in rows[:3])
    new = 0
    for row in rows:
        key = row["id"]
        card = content["cards"][key]
        assert key in content["rewards"] and not card["basic"]
        assert row["compatible"] == (key in eligible)
        assert row["new"] == (key not in expected)
        if key not in expected and key in eligible:
            new += 1
        converted = card["limit"] is not None and expected.get(key, 0) >= card["limit"]
        assert row["converted"] == (10 if converted else 0)
        if converted:
            expected_gold += 10
        else:
            expected[key] = expected.get(key, 0) + 1
    return new, expected_gold


def _pack_audit(content: dict, starter: str, samples: int, seed: int) -> dict:
    """Probe all focus settings against the authored color identities and copy limits."""
    from server.campaign_rewards import FOCUS, grant_pack
    from server.campaign_state import apply_action, new_campaign, view

    cards = content["cards"]
    start = content["starters"][starter]
    colors = set(cards[start["deck"]["commander"]]["colors"])
    eligible = {card for card in content["rewards"] if colors.issuperset(cards[card]["colors"])}
    assert eligible == set(start["compatible"])
    counts = {}
    specialty_counts = {town: [] for town in TOWNS}
    essential_roles = set()
    for focus in FOCUS:
        focused = {card for card in eligible if focus == "balanced" or focus in cards[card]["focus"]}
        fresh = []
        matches = 0
        for n in range(samples):
            state = new_campaign(content, "allocation", seed + n, starter)
            apply_action(state, content, {"op": "focus", "focus": focus})
            stock = view(state, content)["shop"]
            assert all(row["card"] in eligible for row in stock)
            essentials = {cards[row["card"]]["role"] for row in stock if row["town"] is None and row["price"] == 40}
            assert "interaction" in essentials and essentials.intersection(("ramp", "draw", "land"))
            essential_roles.update(essentials)
            for town in TOWNS:
                specialty_counts[town].append(sum(row["town"] == town for row in stock))
            for number, (kind, enemy) in enumerate((("defense", "crossroads"), ("raid", "foundry"),
                                                     ("expedition", "archive"), ("boss", "boss")), 1):
                expected = dict(state["collection"])
                before = state["gold"]
                choice = {"kind": kind, "town": enemy if kind in ("defense", "expedition") else None,
                          "enemy": enemy}
                grant_pack(state, content, choice, f"pack-{number}", state["focus"])
                rows = state["packs"][-1]["cards"]
                if kind == "raid":
                    assert rows[-1]["id"] in (focused or eligible)
                    matches += rows[-1]["id"] in focused
                new, expected_gold = _check_pack(content, eligible, rows, expected, before)
                assert state["collection"] == expected and state["gold"] == expected_gold
                assert new >= 2
                fresh.append(new)
        counts[focus] = {"eligible_fifth_slot": len(focused), "matching_raids": matches,
                         "packs": len(fresh), "minimum_new_compatible": min(fresh)}
    return {"commander": cards[start["deck"]["commander"]]["name"], "colors": sorted(colors),
            "compatible": len(eligible), "focus": counts, "essential_roles": sorted(essential_roles),
            "minimum_opening_specialties": {town: min(rows) for town, rows in specialty_counts.items()}}


def _alliance_trials(content: dict, starter: str, seed: int) -> dict:
    """Follow each offered alliance from a losing start and back to the original commander."""
    from server.campaign_state import (
        apply_action, commit_encounter, new_campaign, player_deck, recruited_siege, settle_encounter, view,
    )

    original = new_campaign(content, "alliance", seed, starter)
    for i in range(2):
        choice = original["choices"][0] if not i else next(c for c in original["choices"] if c["kind"] == "raid")
        lock = commit_encounter(original, content, choice["id"])
        settle_encounter(original, content, lock["id"], f"lost-{i}", "loss")
    item = next(row for row in view(original, content)["shop"] if row["town"] is None)
    apply_action(original, content, {"op": "buy", "id": item["id"]})
    apply_action(original, content, {"op": "select_loadout", "name": "Siege"})
    presentation = view(original, content)
    offered = presentation["alliance_choices"]
    colors = set(content["cards"][player_deck(original)["commander"]]["colors"])
    if content.get("allies"):
        assert bool(offered) == (len(colors) == 1)
    results = {}
    for key in offered:
        state = json.loads(json.dumps(original, sort_keys=True))
        apply_action(state, content, {"op": "recruit", "starter": key})
        kit = content["starters"][key]
        assert player_deck(state) == kit["deck"]
        summary = presentation["bridges"][key]
        assert state["bridges"][key] == summary
        siege = recruited_siege(state)
        assert siege is not None and siege["commander"] == kit["deck"]["commander"]
        original_cards = Counter(player_deck(original)["cards"])
        retained = sum((original_cards & Counter(siege["cards"])).values())
        assert retained == 99 - summary["lands"] - summary["spells"]
        identity = set(content["cards"][player_deck(state)["commander"]]["colors"])
        assert len(identity) == 2 and colors < identity
        counts = Counter(kit["deck"]["cards"])
        counts.update(kit["reserves"])
        counts[kit["deck"]["commander"]] += 1
        expected = Counter(original["collection"]) | Counter({
            card: n for card, n in counts.items() if not content["cards"][card]["basic"]
        })
        assert state["collection"] == expected and state["gold"] == original["gold"]
        assert state["stock"] == original["stock"] and state["choices"] == original["choices"]
        apply_action(state, content, {"op": "select_loadout", "name": "Boss"})
        apply_action(state, content, {"op": "lead", "starter": starter})
        assert state["loadouts"] == original["loadouts"] and state["selected"] == "Siege"
        apply_action(state, content, {"op": "lead", "starter": key})
        assert state["selected"] == "Boss" and not view(state, content)["alliance_choices"]
        lock = commit_encounter(state, content, state["choices"][0]["id"])
        assert lock["decks"]["A"] == kit["deck"]
        settle_encounter(state, content, lock["id"], "allied-defense", "win")
        rows = state["packs"][0]["cards"]
        fresh, gold = _check_pack(content, set(kit["compatible"]), rows, expected, original["gold"] + 60)
        assert fresh >= 2 and state["collection"] == expected and state["gold"] == gold
        for leader in (starter, key):
            apply_action(state, content, {"op": "lead", "starter": leader})
            eligible = content["starters"][leader]["compatible"]
            assert all(row["card"] in eligible for row in view(state, content)["shop"])
        results[key] = {"colors": sorted(identity), "earned_compatible": fresh, "post_recruit_gold": original["gold"],
                        "siege_retained": retained, "lands": summary["lands"], "spells": summary["spells"]}
    return results


def catalog_trials(path: Path, samples: int, seed: int, probability: float, *, starter_id: str | None = None) -> dict:
    from quorune import CardDatabase
    from server.campaign_content import load_content, validate_deck

    with CardDatabase(path) as db:
        content = load_content(db)
        result = {}
        recovery = {}
        allocation = {}
        alliances = {}
        initial = content.get("initial_starters", content["starters"])
        if starter_id is not None and starter_id not in initial:
            raise ValueError("Unknown starter. Select one of " + ", ".join(initial))
        starters = initial if starter_id is None else (starter_id,)
        for starter in starters:
            recovery[starter] = _recovery(content, starter, seed)
            allocation[starter] = _pack_audit(content, starter, samples, seed)
            alliances[starter] = _alliance_trials(content, starter, seed)
            result[starter] = {}
            for route in POLICIES:
                totals = Counter()
                first = []
                for n in range(samples):
                    row, swaps, decks = _walk(content, starter, route, seed + n, probability)
                    totals.update(row)
                    if n == 0:
                        for deck in decks.values():
                            validate_deck(db, content, deck)
                        first = swaps
                result[starter][route] = {
                    "mean": _means(totals, samples), "first_seed_swaps": first,
                    "packs_observed": totals["packs"], "shortfalls": totals["shortfalls"],
                }
    return {"content_version": content["version"], "samples_per_route_per_starter": samples,
            "recovery": recovery, "allocation_only": allocation, "alliances": alliances,
            "deck_validation": "first seed for each starter and route, both final decks", "routes": result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=100000)
    parser.add_argument("--probability", type=float, default=.7)
    parser.add_argument("--db", type=Path, help="Pinned local catalog for authored-content walks")
    parser.add_argument("--starter", help="Only walk this chapter starter ID (requires --db)")
    parser.add_argument("--samples", type=int, default=16)
    args = parser.parse_args()
    if not 0 <= args.probability <= 1 or min(args.trials, args.samples) < 1:
        parser.error("Require positive sample counts and a probability between zero and one.")
    if args.starter is not None and not args.db:
        parser.error("--starter selects authored content and requires --db")
    report = {
        "method": "Fixed independent Bernoulli outcomes. No duel simulation or human playtest.",
        "trials_per_route": args.trials, "first_seed": args.seed, "assumed_win_probability": args.probability,
        "scheduled_duels": FINALE - 1, "front_priority": TOWNS,
        "mean_before_boss": structural_trials(args.trials, args.seed, args.probability),
    }
    if args.db:
        report["scripted_preparation"] = catalog_trials(
            args.db, args.samples, args.seed, args.probability, starter_id=args.starter,
        )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
