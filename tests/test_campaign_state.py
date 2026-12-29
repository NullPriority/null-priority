"""The chapter boundary is independent of a live room or an external card database."""

from __future__ import annotations

from itertools import product
import json
import unittest
from unittest.mock import patch

from server import campaign_rewards
from server.campaign_frontier import TOWNS, crisis_fronts, initial_towns
from server.campaign_state import (
    CampaignError, apply_action, commit_encounter, drop_bridge, new_campaign, player_deck,
    recruited_siege, saved_decks, settle_encounter, view,
)


def fixture_content() -> dict:
    def card(role, tier="base", *, basic=False, limit=1, color="W", focus="creatures"):
        return dict(name=role.title(), role=role, tier=tier, basic=basic, limit=limit, colors=[color], focus=[focus])

    cards = {
        "host": card("commander"), "plain": card("land", basic=True, limit=None),
        "blue": card("land", basic=True, limit=None, color="U"),
        "bench": card("threat"), "squad": card("threat", limit=3), "repeat": card("threat", limit=None),
    }
    tags = ("land", "ramp", "draw", "interaction", "reset", "protection", "threat")
    for i in range(42):
        tier = "utility" if i < 21 else "specialist" if i < 35 else "signature"
        cards[f"gift{i}"] = card(tags[i % 7], tier, focus=("creatures", "spells", "artifacts")[i % 3])
    compatible = [c for c in cards if c.startswith("gift")]
    cards["elsewhere"] = card("threat", "utility", color="U")
    enemy_counts = {"plain": 87}
    packages = {}
    for town in TOWNS:
        original = [f"before-{town}-{i}" for i in range(3)]
        upgraded = [f"after-{town}-{i}" for i in range(3)]
        packages[town] = {"out": original, "in": upgraded}
        enemy_counts.update(dict.fromkeys(original, 1))
        cards.update({oid: card("threat") for oid in original + upgraded})
    enemies = (*TOWNS, "liberation", "practice", "boss")
    town_roles = (["land", "ramp"], ["draw"], ["interaction", "reset", "threat"], ["protection"])
    return {
        "version": "test", "chapter": "Test chapter", "refuge": "Refuge",
        "initial_starters": ["host"], "allies": {},
        "rules": {"id": "test-rules", "life": 40},
        "cards": cards, "basics": ["plain", "blue"], "rewards": [*compatible, "elsewhere"],
        "starters": {"host": {
            "deck": {"name": "Field", "commander": "host", "cards": {"plain": 99}},
            "reserves": ["bench", "squad", "repeat"], "compatible": compatible,
        }},
        "towns": {t: {"name": t.title(), "environment": t, "specialty": roles[0], "roles": roles}
                  for t, roles in zip(TOWNS, town_roles, strict=True)},
        "enemies": {k: {"environment": k, "packages": {} if k in ("liberation", "practice") else packages}
                    for k in enemies},
        "enemy_bases": {k: {"name": k, "commander": "host", "cards": enemy_counts} for k in enemies},
    }


def reload_save(state):
    return json.loads(json.dumps(state, sort_keys=True))


def expanded_content(original):
    """Append a second commander and identities without changing any existing cards."""
    content = reload_save(original)
    cards = content["cards"]
    colors = ["U", "W"]
    cards["tides"] = dict(cards["host"], name="Alizé, Keeper of Tides", colors=colors)
    cards["harbor"] = dict(cards["bench"], name="Harbor", colors=colors)
    cards["dual"] = dict(cards["gift0"], name="Dual device", colors=colors, focus=["artifacts"])
    cards["ember"] = dict(cards["gift0"], name="Ember", colors=["R"])
    cards["neutral"] = dict(cards["gift0"], name="Rune", colors=[], limit=3)
    content["rewards"].extend(["dual", "neutral", "ember"])
    content["initial_starters"].append("tides")
    content["starters"]["host"]["compatible"].append("neutral")
    content["starters"]["tides"] = {
        "deck": {"name": "L'île · Rising tide", "commander": "tides", "cards": {"plain": 50, "blue": 49}},
        "reserves": ["harbor", "bench", "repeat"],
        "compatible": [c for c in content["rewards"] if set(cards[c]["colors"]) <= set(colors)],
    }
    return content


def alliance_content():
    data = expanded_content(fixture_content())
    data["starters"]["tides"]["deck"]["cards"] = {"blue": 47, "plain": 50, "squad": 2}
    data["allies"] = {"tides": {"origins": ["host"]}}
    for key, colors in (("forge", ["R", "W"]), ("off-color", ["U", "R"]), ("single", ["W"])):
        data["cards"][key] = dict(data["cards"]["host"], colors=colors)
        data["starters"][key] = {
            "deck": {"name": key, "commander": key, "cards": {"plain": 99}},
            "reserves": [], "compatible": [],
        }
        data["allies"][key] = {"origins": ["host"]}
    return data


def mentor_content():
    data = alliance_content()
    for key, color in (("guide", "W"), ("warden", "W"), ("outsider", "U")):
        data["cards"][key] = dict(data["cards"]["host"], name=key, colors=[color])
        data["initial_starters"].append(key)
        data["starters"][key] = {
            "deck": {"name": key, "commander": key,
                     "cards": {"plain": 97, "bench": 1, "squad": 1} if color == "W" else {"blue": 99}},
            "reserves": [f"gift{i}" for i in range(12)] if color == "W" else [],
            "compatible": list(data["starters"]["host"]["compatible"]) if color == "W" else [],
        }
    return data


def siege_content():
    data = mentor_content()
    cards = data["cards"]
    cards["red"] = dict(cards["plain"], colors=["R"])
    data["basics"].append("red")
    data["starters"]["forge"]["compatible"] = ["neutral", "ember"]
    roles = ("draw", "interaction", "protection", "threat", "ramp")
    for leader, lands, color in (("host", {"plain": 35}, "W"), ("guide", {"plain": 35}, "W"),
                                 ("tides", {"plain": 20, "blue": 18}, "U"),
                                 ("forge", {"plain": 20, "red": 18}, "R")):
        deck = data["starters"][leader]["deck"]
        deck["cards"] = dict(lands)
        for i in range(99 - sum(lands.values())):
            key = f"{leader}-{i}"
            cards[key] = dict(cards["bench"], name=key, role=roles[i % len(roles)], colors=[color],
                              mv=i % 5 + 1, mana_cost="{" + color + "}")
            deck["cards"][key] = 1
    return data


class SiegeTests(unittest.TestCase):
    def setUp(self):
        self.content = siege_content()
        self.state = new_campaign(self.content, "edited", 75, "host")
        for kind in ("defense", "raid"):
            choice = next(c["id"] for c in self.state["choices"] if c["kind"] == kind)
            lock = commit_encounter(self.state, self.content, choice)
            settle_encounter(self.state, self.content, lock["id"], f"result-{kind}", "loss")

    def action(self, op, **values):
        apply_action(self.state, self.content, dict(op=op, **values))

    def test_second_alliance_preserves_four_leaders_and_never_crosses_two_color_decks(self):
        def active_build():
            return reload_save([self.state["selected"], self.state["loadouts"]])

        self.action("select_loadout", name="Boss")
        builds = {"host": active_build()}
        self.action("mentor", starter="guide")
        self.action("save_loadout", name="Siege", deck=dict(player_deck(self.state), name="My white deck"),
                    flex=["guide-0", "plain"])
        builds["guide"] = active_build()
        self.action("recruit", starter="tides", loadout="Siege")
        self.action("save_loadout", name="Boss", deck=dict(player_deck(self.state), name="My blue deck"),
                    flex=["blue"])
        builds["tides"] = active_build()
        blue_bridge = reload_save(self.state["bridges"]["tides"])
        self.assertTrue(blue_bridge["available"])
        for step in (3, 4, 5):
            self.assertEqual(step, self.state["step"])
            self.assertEqual([], view(self.state, self.content)["alliance_choices"])
            with self.assertRaises(CampaignError):
                self.action("recruit", starter="forge")
            lock = commit_encounter(self.state, self.content, self.state["choices"][0]["id"])
            settle_encounter(self.state, self.content, lock["id"], f"loss-{step}", "loss")
        self.assertEqual(6, self.state["step"])
        # A new identity with the already chosen secondary color is never a second alliance.
        self.content["starters"]["harbor"] = {
            **self.content["starters"]["tides"],
            "deck": dict(self.content["starters"]["tides"]["deck"], commander="harbor"),
        }
        self.content["allies"]["harbor"] = {"origins": ["host"]}
        public = view(self.state, self.content)
        self.assertEqual(["forge"], public["alliance_choices"])
        self.assertFalse(public["bridges"]["forge"]["available"])
        before = reload_save(self.state)
        for target in ("tides", "forge", "harbor", "off-color"):
            with self.assertRaises(CampaignError):
                self.action("recruit", starter=target, loadout="Siege")
        self.assertEqual(before, self.state)
        full = reload_save(self.state)
        apply_action(full, self.content, {"op": "recruit", "starter": "forge", "loadout": "Field"})
        self.assertIsNone(recruited_siege(full))
        self.assertTrue(all(row["deck"] == player_deck(full) for row in full["loadouts"].values()))
        self.assertEqual(blue_bridge, full["bridges"]["tides"])

        self.action("lead", starter="guide")
        preview = view(self.state, self.content)["bridges"]["forge"]
        self.assertTrue(preview["available"])
        self.state = reload_save(self.state)
        self.action("recruit", starter="forge", loadout="Siege")
        self.assertEqual(["tides", "forge"], self.state["recruits"])
        self.assertEqual([], view(self.state, self.content)["alliance_choices"])
        self.assertEqual({"forge": preview, "tides": blue_bridge}, self.state["bridges"])
        self.assertEqual(["guide-0", "plain"], self.state["loadouts"]["Siege"]["flex"])
        self.assertEqual(12, len(saved_decks(self.state)))
        self.assertTrue(all(set(self.content["cards"][c]["colors"]) <= {"W", "R"}
                            for c in recruited_siege(self.state)["cards"]))
        builds["forge"] = active_build()
        for field in ("gold", "step", "stock", "packs", "choices", "towns", "history"):
            self.assertEqual(before[field], self.state[field])
        collection = reload_save(self.state["collection"])
        for name in ("tides", "host", "guide", "forge"):
            self.state = reload_save(self.state)
            self.action("lead", starter=name)
            self.assertEqual(builds[name], active_build())
            self.assertEqual(collection, self.state["collection"])
            self.assertEqual(before["stock"], self.state["stock"])
        with self.assertRaises(CampaignError):
            self.action("recruit", starter="harbor")

        self.action("restore_starter")
        self.assertEqual({"tides": blue_bridge}, self.state["bridges"])
        lock = commit_encounter(self.state, self.content, self.state["choices"][0]["id"])
        settle_encounter(self.state, self.content, lock["id"], "last-front", "loss")
        stock = self.state["stock"]
        self.assertEqual(len(stock), len({row["id"] for row in stock}))
        red = next(row for row in view(self.state, self.content)["shop"] if row["card"] == "ember")
        self.action("lead", starter="tides")
        self.assertEqual(builds["tides"], active_build())
        with self.assertRaises(CampaignError):
            self.action("buy", id=red["id"])
        self.action("lead", starter="forge")
        self.action("buy", id=red["id"])
        self.assertNotIn(red, self.state["stock"])

    def test_pre_mentor_save_preserves_the_recruited_leader_and_manual_siege(self):
        self.action("recruit", starter="tides", loadout="Field")
        self.action("save_loadout", name="Siege", deck=dict(player_deck(self.state), name="Saved before update"),
                    flex=["blue"])
        self.state.pop("mentor")
        before = reload_save(self.state)
        self.assertIn("guide", view(self.state, self.content)["mentor_choices"])
        self.assertEqual(before, self.state)
        self.action("mentor", starter="guide")
        self.state = reload_save(self.state)
        self.action("lead", starter="tides")
        for key in ("selected", "loadouts", "origin", "recruits", "stock", "bridges", "choices", "gold"):
            self.assertEqual(before[key], self.state[key])
        self.assertIsNone(recruited_siege(self.state))
        self.assertEqual(9, len(saved_decks(self.state)))

    def test_exact_preview_keeps_edited_and_flexible_cards_and_preserves_the_full_kit(self):
        source = player_deck(self.state)
        del source["cards"]["host-0"]
        source["cards"]["bench"] = 1
        source["name"] = "My current plan"
        flex = ["host-1", "bench", "plain"]
        self.action("save_loadout", name="Siege", deck=source, flex=flex)
        before = reload_save(self.state)
        preview = view(self.state, self.content)["bridges"]["tides"]
        self.assertEqual(before, self.state)
        self.assertTrue(preview["available"])
        self.assertEqual(("Siege", 10, 4), (preview["origin_slot"], preview["lands"], preview["spells"]))
        self.assertEqual({"out": "plain", "in": "blue", "count": 10}, preview["swaps"][0])
        expected = dict(source["cards"])
        kit = self.content["starters"]["tides"]["deck"]
        for swap in preview["swaps"]:
            old, new, count = swap["out"], swap["in"], swap["count"]
            self.assertIn(new, kit["cards"])
            expected[old] -= count
            if not expected[old]:
                del expected[old]
            expected[new] = count
            if old != "plain":
                cards = self.content["cards"]
                self.assertEqual(cards[old]["role"], cards[new]["role"])
                self.assertLessEqual(abs(cards[new]["mv"] - cards[old]["mv"]), 1)
                self.assertIn("U", cards[new]["colors"])
                self.assertNotIn(old, flex)
        self.state = before
        self.action("recruit", starter="tides")
        self.assertEqual(preview, view(self.state, self.content)["bridges"]["tides"])
        self.assertEqual(("Field", kit), (self.state["selected"], player_deck(self.state)))
        self.assertEqual(kit, self.state["loadouts"]["Boss"]["deck"])
        siege = recruited_siege(self.state)
        self.assertEqual(expected, siege["cards"])
        self.assertEqual("tides", siege["commander"])
        self.assertEqual(flex, self.state["loadouts"]["Siege"]["flex"])
        self.assertEqual(99, sum(expected.values()))
        self.assertTrue(all(self.content["cards"][c]["basic"] or self.state["collection"][c] >= n
                            for c, n in expected.items()))
        self.action("lead", starter="host")
        self.assertEqual(("Siege", source), (self.state["selected"], player_deck(self.state)))
        self.action("restore_starter")
        self.assertEqual(preview, view(self.state, self.content)["bridges"]["tides"])
        self.action("lead", starter="tides")
        self.action("select_loadout", name="Siege")
        self.assertEqual(siege, commit_encounter(self.state, self.content, "practice")["decks"]["A"])

    def test_recruit_can_start_with_the_previewed_adaptation_in_one_action(self):
        original = reload_save(self.state)
        for invalid in ("Boss", None, True, ["Siege"]):
            with self.assertRaises(CampaignError):
                self.action("recruit", starter="tides", loadout=invalid)
            self.assertEqual(original, self.state)
        self.action("recruit", starter="tides", loadout="Siege")
        self.state = reload_save(self.state)
        self.assertEqual("Siege", self.state["selected"])
        self.assertEqual(recruited_siege(self.state), player_deck(self.state))
        self.assertEqual(original["choices"], self.state["choices"])
        self.assertEqual(original["gold"], self.state["gold"])
        self.assertEqual(original["loadouts"], self.state["other_leaders"]["host"]["loadouts"])
        with self.assertRaises(CampaignError):
            self.action("lead", starter="host", loadout="Field")
        self.assertEqual(recruited_siege(self.state), commit_encounter(self.state, self.content, "practice")["decks"]["A"])

    def test_few_basics_or_no_safe_cuts_keep_the_ally_kit_available(self):
        before = reload_save(self.state)
        for reason in ("land_mix", "all_flexible", "commander_conflict"):
            self.state = reload_save(before)
            source = player_deck(self.state)
            flex = []
            if reason == "land_mix":
                source["cards"] = {"plain": 99}
            elif reason == "all_flexible":
                flex = list(source["cards"])
            else:
                # A conflicting legacy library must never be copied into the new leader's deck.
                source["cards"]["plain"] -= 1
                source["cards"]["tides"] = 1
            self.state["loadouts"]["Field"] = {"deck": source, "flex": flex}
            preview = view(self.state, self.content)["bridges"]["tides"]
            self.assertFalse(preview["available"])
            self.assertTrue(preview["reason"])
            original = reload_save(self.state)
            with self.assertRaises(CampaignError):
                self.action("recruit", starter="tides", loadout="Siege")
            self.assertEqual(original, self.state)
            self.action("recruit", starter="tides", loadout="Field")
            self.assertIsNone(recruited_siege(self.state))
            self.assertEqual(player_deck(self.state), self.state["loadouts"]["Siege"]["deck"])

    def test_failed_engine_review_drops_only_optional_siege_and_never_grants_extra_copies(self):
        self.action("recruit", starter="tides")
        self.assertIsNotNone(recruited_siege(self.state))
        before = reload_save(self.state)
        drop_bridge(self.state, self.content)
        self.assertIsNone(recruited_siege(self.state))
        self.assertEqual(player_deck(self.state), self.state["loadouts"]["Siege"]["deck"])
        self.assertFalse(view(self.state, self.content)["bridges"]["tides"]["available"])
        for key in ("collection", "gold", "stock", "selected", "starter", "recruits", "other_leaders", "choices"):
            self.assertEqual(before[key], self.state[key])
        after = reload_save(self.state)
        drop_bridge(self.state, self.content)
        self.assertEqual(after, self.state)

    def test_manual_changes_invalidate_only_the_recruited_siege_summary(self):
        self.action("recruit", starter="tides")
        self.action("save_loadout", name="Boss", deck=player_deck(self.state), flex=[])
        before = reload_save(self.state)
        self.assertIsNotNone(recruited_siege(self.state))
        for op in ("save_loadout", "restore_starter"):
            self.state = reload_save(before)
            self.action("select_loadout", name="Siege")
            if op == "save_loadout":
                deck = player_deck(self.state)
                deck["name"] = "Custom siege"
                self.action(op, name="Siege", deck=deck, flex=[])
            else:
                self.action(op)
            self.assertIsNone(recruited_siege(self.state))
            self.assertEqual({}, view(self.state, self.content)["bridges"])


class FrontierTests(unittest.TestCase):
    def test_routes_compare_the_same_six_outcomes_with_distinct_tradeoffs(self):
        from scripts.campaign_balance import structural_trials

        losses = structural_trials(4, 100000, 0)
        self.assertTrue(all(row == {"occupied": 4, "packs": 0, "targeted_cards": 0} for row in losses.values()))
        trials = structural_trials(100, 100000, .7)
        for more, less in (("liberate", "mixed"), ("mixed", "raid")):
            self.assertLess(trials[more]["occupied"], trials[less]["occupied"])
            self.assertLess(trials[more]["packs"], trials[less]["packs"])
            self.assertGreater(trials[more]["targeted_cards"], trials[less]["targeted_cards"])

    def test_damage_and_protection_never_duplicate_or_invent_a_front(self):
        # Exhaust every occupancy pattern and up to two protected towns mechanically possible.
        for flags in product(("friendly", "occupied", "safe"), repeat=4):
            if flags.count("safe") > 2:
                continue
            towns = initial_towns()
            for town, flag in zip(TOWNS, flags, strict=True):
                towns[town]["occupied"] = flag == "occupied"
                towns[town]["protected_through"] = 2 if flag == "safe" else None
            chosen = crisis_fronts(towns, 71, 2)
            self.assertEqual(2, len(set(chosen)))
            self.assertTrue(all(towns[t]["protected_through"] is None for t in chosen))
            self.assertEqual(min(2, flags.count("friendly")), sum(not towns[t]["occupied"] for t in chosen))
            self.assertEqual(chosen, crisis_fronts(reload_save(towns), 71, 2))


class ChapterTests(unittest.TestCase):
    def setUp(self):
        self.content = fixture_content()
        self.state = new_campaign(self.content, "run", 50, "host")

    def commit(self, kind=None, **options):
        if kind in ("practice", "boss"):
            choice_id = kind
        else:
            choice_id = next(c["id"] for c in self.state["choices"] if kind is None or c["kind"] == kind)
        return commit_encounter(self.state, self.content, choice_id, **options)

    def finish(self, lock, outcome="win"):
        self.state = reload_save(self.state)
        receipt = settle_encounter(self.state, self.content, lock["id"], "match-" + lock["id"], outcome)
        self.state = reload_save(self.state)
        return receipt

    def action(self, op, **fields):
        apply_action(self.state, self.content, dict(op=op, **fields))

    def test_two_winners_protected_for_exactly_the_next_crisis(self):
        lock = self.commit("defense")
        first = lock["town"]
        ignored = next(t for t in lock["fronts"] if t != first)
        receipt = self.finish(lock)
        self.assertEqual(([{"town": ignored, "occupied": True}], 60), (receipt["changes"], receipt["gold"]))
        self.assertEqual([ignored], view(self.state, self.content)["boss"]["doctrines"])
        self.assertTrue(all(item["town"] != ignored for item in view(self.state, self.content)["shop"]))
        recapture = self.commit("liberation")
        self.assertEqual((ignored, []), (recapture["town"], recapture["doctrines"]))
        self.finish(recapture)
        self.assertEqual([], view(self.state, self.content)["boss"]["doctrines"])
        self.assertEqual(160, self.state["gold"])
        self.assertEqual(1, len(self.state["packs"]))
        self.assertEqual(2, self.state["pending"]["count"])
        self.assertEqual({first, ignored}, {t for t, row in self.state["towns"].items() if row["protected_through"] == 2})
        self.assertEqual(set(TOWNS) - {first, ignored}, {c["town"] for c in self.state["choices"]})
        with self.assertRaises(CampaignError):
            self.commit()
        offer = self.state["pending"]
        self.action("claim", id=offer["id"], cards=offer["options"][:2])
        self.finish(self.commit(), "draw")
        self.assertTrue(all(not row["protected_through"] for row in self.state["towns"].values()))

    def test_ignored_occupied_front_stays_occupied_and_rescue_never_also_pays_defense(self):
        for kind in (None, "raid", None, "raid"):
            self.finish(self.commit(kind), "loss")
        self.assertTrue(all(row["occupied"] for row in self.state["towns"].values()))
        self.assertEqual(["liberation", "liberation"], [c["kind"] for c in self.state["choices"]])
        lock = self.commit("liberation")
        self.assertEqual([], lock["doctrines"])
        result = self.finish(lock)
        self.assertEqual(40, result["gold"])
        self.assertEqual([], self.state["packs"])
        self.assertEqual("liberation", self.state["pending"]["kind"])
        self.assertEqual(3, sum(t["occupied"] for t in self.state["towns"].values()))
        self.assertFalse(self.state["towns"][lock["town"]]["occupied"])

    def test_technical_interruption_and_duplicate_results_do_not_advance(self):
        lock = self.commit()
        saved = reload_save(self.state)
        for outcome in ("timeout", "technical", "unsupported", "disconnected"):
            with self.assertRaises(CampaignError):
                self.finish(lock, outcome)
            self.assertEqual(saved, self.state)
        with self.assertRaises(CampaignError):
            settle_encounter(self.state, self.content, "wrong", "result", "win")
        first = self.finish(lock, "surrender")
        after = reload_save(self.state)
        self.assertEqual(80, after["gold"])
        self.assertEqual(2, after["step"])
        self.assertEqual(2, len(first["changes"]))
        self.assertEqual(first, self.finish(lock, "surrender"))
        with self.assertRaises(CampaignError):
            self.finish(lock, "win")
        self.assertEqual(after, self.state)
        self.assertEqual([], after["packs"])
        next_lock = self.commit("raid")
        with self.assertRaises(CampaignError):
            settle_encounter(self.state, self.content, next_lock["id"], "match-" + lock["id"], "win")
        self.assertEqual(next_lock, self.state["active"])

    def test_interrupted_pack_creation_keeps_the_exact_unsettled_encounter(self):
        self.action("focus", focus="artifacts")
        lock = self.commit()
        before = reload_save(self.state)
        grant = campaign_rewards.grant_pack
        partial = []

        def interrupt(state, *args):
            grant(state, *args)
            partial.append(reload_save(state["packs"][0]))
            raise OSError("Interrupted after creating the grants")

        with patch.object(campaign_rewards, "grant_pack", interrupt), self.assertRaises(OSError):
            self.finish(lock)
        self.assertEqual(before, self.state)
        self.finish(lock)
        self.assertEqual(partial, self.state["packs"])
        self.action("focus", focus="spells")
        self.action("present", id=partial[0]["id"])
        self.assertEqual("artifacts", self.state["packs"][0]["focus"])
        self.assertEqual(partial[0]["cards"], self.state["packs"][0]["cards"])

    def test_an_occupied_doctrine_changes_exactly_three_cards_and_never_an_active_deck(self):
        self.finish(self.commit("defense"))
        first = self.state["history"][0]
        occupation = first["changes"][0]["town"]
        locked = self.commit("raid")
        before = self.content["enemy_bases"]["foundry"]["cards"]
        after = locked["decks"]["B"]["cards"]
        self.assertEqual([occupation], locked["doctrines"])
        self.assertEqual(99, sum(after.values()))
        self.assertEqual({f"before-{occupation}-{i}" for i in range(3)}, before.keys() - after.keys())
        self.assertEqual({f"after-{occupation}-{i}" for i in range(3)}, after.keys() - before.keys())
        self.finish(locked)
        self.assertEqual(80, self.state["last_result"]["gold"])
        self.assertTrue(self.state["towns"][occupation]["occupied"])
        self.assertEqual([occupation], locked["doctrines"])
        with self.assertRaises(CampaignError):
            commit_encounter(self.state, self.content, locked["choice_id"])

    def test_practice_and_edits_never_reroll_announced_fronts_setup_or_pack(self):
        original = reload_save(self.state)
        keys = ("choices", "pending", "stock", "gold", "towns", "step", "packs", "collection", "history")
        for outcome in ("loss", "win", "surrender", "draw"):
            self.finish(self.commit("practice"), outcome)
            self.assertTrue(all(original[k] == self.state[k] for k in keys))
        self.action("save_loadout", name="Siege", flex=["bench"],
                    deck={"name": "Flank", "commander": "host", "cards": {"plain": 98, "bench": 1}})
        self.assertEqual(original["choices"], self.state["choices"])
        self.assertEqual(1, player_deck(self.state)["cards"]["bench"])
        self.assertEqual(["bench"], self.state["loadouts"]["Siege"]["flex"])
        lock = self.commit("defense")
        self.assertEqual("Flank", lock["decks"]["A"]["name"])
        self.finish(lock)
        fresh = commit_encounter(original, self.content, lock["choice_id"])
        self.assertEqual(fresh["seed"], lock["seed"])
        self.assertEqual(fresh["decks"]["B"], lock["decks"]["B"])
        settle_encounter(original, self.content, fresh["id"], "independent", "win")
        self.assertEqual(original["packs"], self.state["packs"])
        self.action("restore_starter")
        self.assertEqual({"plain": 99}, player_deck(self.state)["cards"])
        self.assertEqual(1, self.state["collection"]["bench"])

    def test_additive_starters_preserve_frozen_decks_shops_grants_and_choices(self):
        self.action("focus", focus="spells")
        self.finish(self.commit())
        rescue = self.commit("liberation")
        self.finish(rescue)
        practice = self.commit("practice")
        before = view(self.state, self.content)
        self.state = reload_save(self.state)
        self.content = expanded_content(self.content)
        self.assertEqual(before, view(self.state, self.content))
        self.assertEqual(practice, self.state["active"])
        self.assertNotIn("neutral", self.state["collection"])
        self.finish(practice)
        self.assertEqual(before["pending"], self.state["pending"])
        self.assertEqual(before["packs"], self.state["packs"])
        offer = self.state["pending"]
        selected = offer["options"][:2]
        self.action("claim", id=offer["id"], cards=selected)
        self.action("present", id=before["packs"][0]["id"])
        saved = reload_save(self.state)
        self.finish(rescue)
        self.action("claim", id=offer["id"], cards=selected)
        self.assertEqual(saved, self.state)

    def test_dual_identity_uses_both_basics_and_only_owned_in_color_cards(self):
        self.content = expanded_content(self.content)
        self.state = new_campaign(self.content, "bicolor", 841, "tides")
        self.assertEqual("L'île · Rising tide", player_deck(self.state)["name"])
        deck = {"name": "Éclat · 霧", "commander": "tides", "cards": {"plain": 10, "blue": 88, "harbor": 1}}
        self.action("save_loadout", name="Siege", deck=deck, flex=["harbor"])
        self.state = reload_save(self.state)
        self.assertEqual(deck, player_deck(self.state))
        self.assertEqual(deck, self.commit("practice")["decks"]["A"])
        self.finish(self.state["active"])
        self.state["collection"]["ember"] = 1  # A legal off-color discovery.
        for invalid in ("ember", "dual"):  # Owned but off-color, or in-color but not owned.
            change = dict(deck, cards={"plain": 98, invalid: 1})
            with self.assertRaises(CampaignError):
                self.action("save_loadout", name="Siege", deck=change, flex=[])
        with self.assertRaises(CampaignError):
            self.action("save_loadout", name="Field", deck=self.content["starters"]["host"]["deck"], flex=[])
        self.assertEqual(deck, player_deck(self.state))

    def test_mentor_joins_after_one_scheduled_duel_and_never_rerolls_rewards(self):
        self.content = mentor_content()
        self.finish(self.commit("practice"))
        self.assertEqual([], view(self.state, self.content)["mentor_choices"])
        with self.assertRaises(CampaignError):
            self.action("mentor", starter="guide")
        self.finish(self.commit(), "loss")
        first = {"name": "Held in reserve", "commander": "host", "cards": {"plain": 98, "squad": 1}}
        self.action("save_loadout", name="Boss", deck=first, flex=["squad"])
        # A pre-alliance save has no leader metadata and must not be rewritten by a read.
        for key in ("origin", "mentor", "recruits", "other_leaders"):
            self.state.pop(key)
        before = reload_save(self.state)
        offered = view(self.state, self.content)
        self.assertEqual("test", offered["content_version"])
        self.assertEqual(["guide", "warden"], offered["mentor_choices"])
        self.assertIsNone(offered["mentor"])
        self.assertEqual(before, self.state)
        for target in ("host", "single", "tides", "outsider", "missing", 1, [], None):
            with self.assertRaises(CampaignError):
                self.action("mentor", starter=target)
        for extra in ({"gold": 50}, {"loadout": "Siege"}, {"deck": first}):
            with self.assertRaises(CampaignError):
                self.action("mentor", starter="guide", **extra)
        self.assertEqual(before, self.state)
        self.action("mentor", starter="guide")
        public = view(self.state, self.content)
        self.assertEqual(("host", "guide", "guide", "Field"), tuple(public[k] for k in (
            "origin", "mentor", "starter", "selected")))
        self.assertEqual([], public["mentor_choices"])
        self.assertEqual([], public["recruits"])
        self.assertNotIn("other_leaders", public)
        for field in ("gold", "stock", "packs", "history", "focus", "choices", "towns", "step"):
            self.assertEqual(before[field], self.state[field])
        self.assertEqual({**before["collection"], "guide": 1, **dict.fromkeys(
            self.content["starters"]["guide"]["reserves"], 1)}, self.state["collection"])
        self.assertEqual(6, len(saved_decks(self.state)))
        self.assertEqual(self.content["starters"]["guide"]["deck"], player_deck(self.state))
        new_deck = dict(player_deck(self.state), name="Alternate field")
        self.action("save_loadout", name="Siege", deck=new_deck, flex=["bench"])
        self.assertNotEqual(new_deck["name"], self.state["loadouts"]["Field"]["deck"]["name"])
        owned = reload_save(self.state)
        for target in ("guide", "warden"):
            with self.assertRaises(CampaignError):
                self.action("mentor", starter=target)
        with self.assertRaises(CampaignError):
            self.action("lead", starter="warden")
        self.assertEqual(owned, self.state)
        for _ in range(2):
            self.state = reload_save(self.state)
            self.action("lead", starter="host")
            self.assertEqual(before["loadouts"], self.state["loadouts"])
            self.assertEqual(("Boss", first), (self.state["selected"], player_deck(self.state)))
            self.action("lead", starter="guide")
            self.assertEqual(owned, self.state)

    def test_mentor_is_blocked_during_duels_unclaimed_choices_and_after_victory(self):
        self.content = mentor_content()
        self.finish(self.commit())
        locked = self.commit("liberation")
        for status in ("active", "pending"):
            if status == "pending":
                self.finish(locked)
            before = reload_save(self.state)
            self.assertEqual([], view(self.state, self.content)["mentor_choices"])
            with self.assertRaises(CampaignError):
                self.action("mentor", starter="guide")
            self.assertEqual(before, self.state)
        pending = self.state["pending"]
        self.action("claim", id=pending["id"], cards=pending["options"][:pending["count"]])
        self.assertIn("guide", view(self.state, self.content)["mentor_choices"])
        while self.state["step"] < 7:
            self.finish(self.commit(), "loss")
        self.finish(self.commit("boss", assisted=True))
        pending = self.state["pending"]
        self.action("claim", id=pending["id"], cards=pending["options"][:pending["count"]])
        with self.assertRaises(CampaignError):
            self.action("mentor", starter="guide")
        self.assertEqual([], view(self.state, self.content)["mentor_choices"])

    def test_legacy_mono_peers_inherit_only_the_registered_adjacent_colors(self):
        self.content = mentor_content()
        for origin in ("guide", "outsider", "tides"):
            self.state = new_campaign(self.content, "legacy", 186, origin)
            for _ in range(2):
                self.finish(self.commit(), "loss")
            public = view(self.state, self.content)
            self.assertEqual({"forge", "tides"} if origin == "guide" else set(), set(public["alliance_choices"]))
            if origin == "tides":
                self.assertEqual([], public["mentor_choices"])

    def test_alliance_after_two_losses_preserves_leaders_stock_and_owned_copies(self):
        self.content = alliance_content()
        first_deck = {"name": "Vanguard", "commander": "host", "cards": {"plain": 98, "bench": 1}}
        self.action("save_loadout", name="Siege", deck=first_deck, flex=["bench"])
        for kind in ("defense", "raid"):
            self.assertEqual([], view(self.state, self.content)["alliance_choices"])
            with self.assertRaises(CampaignError):
                self.action("recruit", starter="tides")
            self.finish(self.commit(kind), "loss")
        self.assertEqual({"tides", "forge"}, set(view(self.state, self.content)["alliance_choices"]))
        bought = next(item for item in self.state["stock"] if item["town"] is None)
        self.action("buy", id=bought["id"])
        before = reload_save(self.state)
        self.action("recruit", starter="tides")
        self.assertEqual(("host", ["tides"], "tides"), tuple(self.state[k] for k in ("origin", "recruits", "starter")))
        self.assertEqual([], view(self.state, self.content)["alliance_choices"])
        self.assertEqual(self.content["starters"]["tides"]["deck"], player_deck(self.state))
        self.assertEqual(6, len(saved_decks(self.state)))
        self.assertEqual(2, self.state["collection"]["squad"])
        self.assertEqual(1, self.state["collection"]["bench"])
        self.assertEqual(1, self.state["collection"]["repeat"])
        self.assertNotIn("plain", self.state["collection"])
        self.assertNotIn("blue", self.state["collection"])
        self.assertEqual(1, self.state["collection"][bought["card"]])
        locked = reload_save(self.state["collection"])
        other_deck = {"name": "High tide", "commander": "tides", "cards": {"blue": 98, "harbor": 1}}
        self.action("save_loadout", name="Boss", deck=other_deck, flex=["harbor"])
        for _ in range(3):
            self.state = reload_save(self.state)
            self.action("lead", starter="host")
            self.assertEqual(before["loadouts"], self.state["loadouts"])
            self.assertEqual(("Siege", first_deck), (self.state["selected"], player_deck(self.state)))
            with self.assertRaises(CampaignError):
                self.action("buy", id=bought["id"])
            self.action("lead", starter="tides")
            self.assertEqual(("Boss", other_deck), (self.state["selected"], player_deck(self.state)))
            self.assertEqual(["harbor"], self.state["loadouts"]["Boss"]["flex"])
        self.assertEqual(locked, self.state["collection"])
        for key in ("gold", "stock", "choices", "step", "focus", "history", "packs", "towns"):
            self.assertEqual(before[key], self.state[key])
        public = view(self.state, self.content)
        self.assertNotIn("other_leaders", public)
        saved_decks(self.state)[0]["cards"].clear()
        self.assertEqual(self.content["starters"]["tides"]["deck"], self.state["loadouts"]["Field"]["deck"])

    def test_recruitment_and_switches_cannot_reroll_a_duel_reward_or_shop(self):
        self.content = alliance_content()
        self.finish(self.commit())
        self.finish(self.commit("liberation"))
        pending = reload_save(self.state)
        for op, target in (("recruit", "tides"), ("lead", "host")):
            with self.assertRaises(CampaignError):
                self.action(op, starter=target)
        self.assertEqual(pending, self.state)
        offer = self.state["pending"]
        self.action("claim", id=offer["id"], cards=offer["options"][:2])
        self.action("recruit", starter="tides")
        self.assertEqual(pending["packs"], self.state["packs"])
        trial = self.commit()
        self.assertEqual("tides", trial["decks"]["A"]["commander"])
        with self.assertRaises(CampaignError):
            self.action("lead", starter="host")
        self.assertEqual(trial, self.state["active"])
        self.finish(trial)
        saved = reload_save(self.state)
        self.action("lead", starter="host")
        self.assertTrue(all(i["card"] in self.content["starters"]["host"]["compatible"]
                            for i in view(self.state, self.content)["shop"]))
        self.action("lead", starter="tides")
        self.assertEqual(saved, self.state)
        with self.assertRaises(CampaignError):
            self.action("recruit", starter="forge")
        self.assertEqual(saved, self.state)

    def test_legacy_save_defaults_are_read_only_and_two_color_leaders_get_no_alliance(self):
        self.content = alliance_content()
        for starter in ("host", "tides"):
            self.state = new_campaign(self.content, "legacy", 23, starter)
            for kind in ("defense", "raid"):
                self.finish(self.commit(kind), "loss")
            for key in ("origin", "other_leaders", "recruits"):
                del self.state[key]
            before = reload_save(self.state)
            public = view(self.state, self.content)
            self.assertEqual(starter, public["origin"])
            self.assertEqual([], public["recruits"])
            self.assertEqual(3, len(saved_decks(self.state)))
            self.assertEqual(before, self.state)
            if starter == "host":
                self.action("recruit", starter="tides")
                self.assertEqual("host", self.state["origin"])
            else:
                self.assertEqual([], public["alliance_choices"])
                with self.assertRaises(CampaignError):
                    self.action("recruit", starter="forge")
            self.commit("practice")
            self.state["active"].pop("starter")
            self.finish(self.state["active"])

    def test_leader_actions_reject_unearned_off_color_extra_and_malformed_inputs(self):
        self.content = alliance_content()
        with self.assertRaises(CampaignError):
            new_campaign(self.content, "fraud", 9, "forge")
        self.finish(self.commit(), "draw")
        self.finish(self.commit("raid"), "surrender")
        rejected = [None, [], {"op": {}}, {"op": []}, {"op": 1}, {"op": True},
                    {"op": "lead", "starter": "tides"}, {"op": "recruit", "starter": "unknown"},
                    {"op": "recruit", "starter": "off-color"}, {"op": "recruit", "starter": "single"},
                    {"op": "recruit", "starter": "tides", "gold": 5000}]
        rejected.extend({"op": op, "starter": val} for op in ("lead", "recruit") for val in (False, 1, [], {}, None))
        before = reload_save(self.state)
        for body in rejected:
            with self.assertRaises(CampaignError):
                apply_action(self.state, self.content, body)
        self.assertEqual(before, self.state)
        self.action("recruit", starter="forge")
        self.action("lead", starter="host")
        saved = reload_save(self.state)
        for key in ("tides", "forge"):
            with self.assertRaises(CampaignError):
                self.action("recruit", starter=key)
        self.assertEqual(saved, self.state)

    def test_finale_allows_one_last_alliance_and_practice_but_no_new_kit_after_clear(self):
        self.content = alliance_content()
        for step in range(6):
            self.finish(self.commit("raid" if step % 2 else None), "loss")
        self.assertIn("tides", view(self.state, self.content)["alliance_choices"])
        before = reload_save(self.state)
        for recruited in (True, False):
            self.state = reload_save(before)
            if recruited:
                self.action("recruit", starter="tides")
            self.finish(self.commit("boss", assisted=True))
            offer = self.state["pending"]
            self.action("claim", id=offer["id"], cards=offer["options"][:1])
            self.assertEqual([], view(self.state, self.content)["alliance_choices"])
            with self.assertRaises(CampaignError):
                self.action("recruit", starter="forge")
            if recruited:
                prior = reload_save(self.state)
                self.action("lead", starter="host")
                self.finish(self.commit("practice"))
                self.action("lead", starter="tides")
                for key in ("packs", "claimed", "gold", "collection", "secured"):
                    self.assertEqual(prior[key], self.state[key])

    def test_lock_is_detached_and_public_view_has_no_durable_or_hidden_identity(self):
        lock = self.commit()
        snapshot = reload_save(self.state)
        lock["decks"]["B"].clear()
        public = view(self.state, self.content)
        self.assertEqual(lock["choice_id"], public["active"]["id"])
        for field in ("seed", "decks", "settled", "result_id", "attempts", "fronts"):
            self.assertNotIn(f'"{field}":', json.dumps(public))
        public["active"]["reward"]["gold"] = -999
        public["loadouts"]["Field"]["deck"].clear()
        for op, fields in (("restore_starter", {}), ("focus", {"focus": "spells"}),
                           ("select_loadout", {"name": "Boss"}), ("buy", {"id": self.state["stock"][0]["id"]})):
            with self.assertRaises(CampaignError):
                self.action(op, **fields)
        with self.assertRaises(CampaignError):
            self.commit("practice")
        self.assertEqual(snapshot, self.state)
        with self.assertRaises(CampaignError):
            view(self.state, {**self.content, "version": "changed"})
        with self.assertRaises(CampaignError):
            view(self.state, {**self.content, "rules": {"id": "different"}})

    def test_worst_save_free_assistance_only_changes_future_boss_deck_and_ends_once(self):
        for i in range(6):
            self.finish(self.commit("raid" if i % 2 else None), ("surrender", "loss", "draw")[i % 3])
            if i == 1:
                specialty = next(row for row in self.state["stock"] if row["price"] == 100)
                self.action("buy", id=specialty["id"])
        self.assertEqual(80, self.state["gold"])
        self.assertEqual(7, self.state["step"])
        self.assertEqual(["boss"], [row["id"] for row in self.state["choices"]])
        for item in view(self.state, self.content)["shop"][:2]:
            self.assertIsNone(item["town"])
            self.action("buy", id=item["id"])
        self.assertEqual(0, self.state["gold"])
        self.action("restore_starter")
        normal = self.commit("boss")
        self.assertEqual(list(TOWNS), normal["doctrines"])
        self.assertEqual(12, sum(c.startswith("after-") for c in normal["decks"]["B"]["cards"]))
        self.finish(normal, "loss")
        self.assertEqual(0, self.state["gold"])
        self.assertEqual(6, len(self.state["history"]))
        assisted = self.commit("boss", assisted=True)
        self.assertEqual(self.content["enemy_bases"]["boss"], assisted["decks"]["B"])
        self.assertEqual(list(TOWNS), view(self.state, self.content)["boss"]["doctrines"])
        self.finish(assisted, "draw")
        self.assertEqual(0, self.state["gold"])
        self.assertEqual(list(TOWNS), self.finish(self.commit("boss"), "surrender")["doctrines"])
        final = self.commit("boss", assisted=True)
        victory = self.finish(final)
        self.assertEqual(120, victory["gold"])
        self.assertEqual(2, len(victory["packs"]))
        self.assertEqual("signature", self.state["pending"]["kind"])
        self.assertTrue(self.state["assisted"] and self.state["complete"])
        self.assertEqual([], self.state["choices"])
        self.assertEqual(7, len(self.state["history"]))
        self.assertEqual([self.content["chapter"]], self.state["secured"])
        self.assertTrue(all(not row["occupied"] for row in self.state["towns"].values()))
        before = reload_save(self.state)
        self.assertEqual(victory, self.finish(final))
        self.assertEqual(before, self.state)
        with self.assertRaises(CampaignError):
            self.commit("boss")

    def test_no_deck_grant_or_currency_can_be_supplied_by_an_action(self):
        before = reload_save(self.state)
        for cards in ({"plain": 98}, {"plain": 100}, {"plain": 98, "host": 1}, {"plain": 98, "bench": True},
                      {"plain": 98, "blue": 1}, {"plain": 98, "forged": 1}, {"plain": 98, "gift3": 1},
                      {"plain": 97, "bench": 2}, {"plain": 98, "bench": 1.0}):
            with self.assertRaises(CampaignError):
                self.action("save_loadout", name="Field", flex=[],
                            deck={"name": "Test", "commander": "host", "cards": cards})
        for op, fields in (("buy", {"id": "free", "price": 0}), ("present", {"id": "other"}),
                           ("win", {}), ("focus", {"focus": "treasure"}), ("select_loadout", {"name": "Other"}),
                           ("save_loadout", {"name": "Boss", "flex": ["bench"], "deck": player_deck(self.state)})):
            with self.assertRaises(CampaignError):
                self.action(op, **fields)
        with self.assertRaises(CampaignError):
            self.commit(assisted=True)
        self.assertEqual(before, self.state)
