"""Campaign acquisition is independent of animations, retries and deck experiments."""

from __future__ import annotations

from itertools import product
from random import Random
import unittest

from server import campaign_rewards as rewards
from server.campaign_state import CampaignError, apply_action, new_campaign, view
from tests.test_campaign_state import expanded_content, fixture_content, reload_save


def make_choice(kind="raid", town=None, count=0):
    return {"kind": kind, "enemy": "foundry", "town": town, "reward": {"choose": count}}


class SlotTests(unittest.TestCase):
    def test_last_constrained_slot_can_move_a_previously_matched_card(self):
        slots = [["only", "other"], ["old"], ["old"], ["old"], ["only"]]
        self.assertEqual(["other", "old", "old", "old", "only"],
                         rewards.allocate_slots(slots, {"other", "only"}))

    def test_bounded_matching_meets_the_exhaustive_optimum_under_slot_constraints(self):
        rng = Random(31337)
        for _ in range(240):
            slots = [rng.sample("ABCDE", rng.randrange(1, 5)) for _ in range(5)]
            available = set(rng.sample("ABCDE", rng.randrange(6)))
            expected = max((min(2, len(set(row) & available)), len(set(row))) for row in product(*slots))
            actual = rewards.allocate_slots(slots, available)
            self.assertTrue(all(card in slot for card, slot in zip(actual, slots, strict=True)))
            self.assertEqual(expected, (min(2, len(set(actual) & available)), len(set(actual))))


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.content = fixture_content()
        self.state = new_campaign(self.content, "campaign", 611, "host")

    def action(self, op, **fields):
        apply_action(self.state, self.content, dict(op=op, **fields))

    def grant(self, kind="raid", focus="balanced", town=None):
        pack_id = f"pack-{len(self.state['packs']) + 1}"
        rewards.grant_pack(self.state, self.content, make_choice(kind, town), pack_id, focus)
        return self.state["packs"][-1]

    def test_focus_and_early_compatibility_across_seeded_packs(self):
        for seed in range(80):
            self.state = new_campaign(self.content, "chapter", seed, "host")
            focus = rewards.FOCUS[seed % 4]
            for _ in range(2):
                pack = self.grant("raid", focus)
                self.assertEqual(0, pack["shortfall"])
                self.assertEqual(5, len(pack["cards"]))
                self.assertEqual(5, len({grant["id"] for grant in pack["cards"]}))
                self.assertTrue(all(grant["compatible"] for grant in pack["cards"]))
                self.assertGreaterEqual(sum(grant["new"] for grant in pack["cards"]), 2)
                utility = self.content["cards"][pack["cards"][2]["id"]]
                self.assertIn(utility["role"], ("land", "ramp", "draw", "interaction", "reset", "protection"))
                if focus != "balanced":
                    self.assertIn(focus, self.content["cards"][pack["cards"][4]["id"]]["focus"])
            themed = self.grant("expedition", focus, "archive")
            self.assertEqual("draw", self.content["cards"][themed["cards"][4]["id"]]["role"])

    def test_exhaustion_grants_every_available_new_copy_and_discloses_the_shortfall(self):
        for remaining in range(3):
            self.state = new_campaign(self.content, "chapter", 8000, "host")
            for card in self.content["starters"]["host"]["compatible"][remaining:]:
                self.state["collection"][card] = 1
            pack = self.grant()
            self.assertEqual(remaining, sum(g["new"] and g["compatible"] for g in pack["cards"]))
            self.assertEqual(2 - remaining, pack["shortfall"])
            self.assertEqual(remaining < 2, bool(pack["seal"]))
            self.assertEqual(60 + 10 * (5 - remaining), self.state["gold"])
            self.assertEqual(5, len(pack["cards"]))
            self.assertFalse(pack["presented"])
            self.state = reload_save(self.state)
            self.action("present", id=pack["id"])
            after = reload_save(self.state)
            self.action("present", id=pack["id"])
            self.assertEqual(after, self.state)
            self.assertTrue(self.state["packs"][0]["presented"])

    def test_dual_color_and_colorless_grants_follow_focus_and_canonical_ownership(self):
        self.content = expanded_content(self.content)
        self.content["rewards"] = ["plain", "blue", "dual", "dual", "elsewhere", "neutral", "ember"]
        for seed in range(12):
            self.state = new_campaign(self.content, "duo", seed, "tides")
            first = self.grant(focus="artifacts")
            self.assertEqual("dual", first["cards"][4]["id"])
            self.assertEqual({"dual", "elsewhere", "neutral"},
                             {g["id"] for g in first["cards"] if g["compatible"]})
            self.assertTrue(all(g["id"] not in ("plain", "blue") for g in first["cards"]))
            self.assertEqual(1, self.state["collection"]["dual"])
            self.state = reload_save(self.state)
            before = self.state["gold"]
            second = self.grant(focus="artifacts")
            self.assertEqual(10, second["cards"][4]["converted"])
            self.assertEqual(1, self.state["collection"]["dual"])
            self.assertLessEqual(self.state["collection"]["neutral"], 3)
            self.assertEqual(before + sum(g["converted"] for g in second["cards"]), self.state["gold"])

    def test_grants_use_canonical_copy_allowance_and_never_pay_for_basics(self):
        for card, limit, copies, earned in (("squad", 3, 3, 30), ("repeat", None, 6, 0)):
            # One copy is already in reserve. A one-card pool necessarily repeats within the pack.
            self.content["cards"][card].update(tier="utility", limit=limit)
            self.content["starters"]["host"]["compatible"] = [card]
            self.content["rewards"] = [card, "plain", card]
            self.state = new_campaign(self.content, "chapter", 16, "host")
            pack = self.grant()
            self.assertTrue(all(grant["id"] == card for grant in pack["cards"]))
            self.assertEqual(copies, self.state["collection"][card])
            self.assertEqual(60 + earned, self.state["gold"])
            self.assertEqual(earned, sum(row["converted"] for row in pack["cards"]))
            self.assertNotIn("plain", self.state["collection"])
            self.action("save_loadout", name="Boss", flex=[card], deck={
                "commander": "host", "name": "Multi-copy", "cards": {"plain": 99 - copies, card: copies},
            })
            with self.assertRaises(CampaignError):
                self.action("save_loadout", name="Boss", flex=[], deck={
                    "commander": "host", "name": "Too many", "cards": {"plain": 98 - copies, card: copies + 1},
                })

    def test_utility_choice_and_signature_are_stable_distinct_and_idempotent(self):
        for aid, kind, count, tier in (("town", "liberation", 2, "utility"), ("boss", "boss", 1, "signature")):
            rewards.offer_cards(self.state, self.content, make_choice(kind, "archive", count), aid, "balanced")
            offer = reload_save(self.state["pending"])
            self.state = reload_save(self.state)
            self.action("focus", focus="creatures")
            self.assertEqual(offer, view(self.state, self.content)["pending"])
            self.assertTrue(all(self.content["cards"][option]["tier"] == tier for option in offer["options"]))
            picks = offer["options"][:count]
            self.assertEqual(count, len(set(picks)))
            before = reload_save(self.state)
            for bad in ([], ["elsewhere"], picks + [picks[0]], ["gift35", "gift35"]):
                with self.assertRaises(CampaignError):
                    self.action("claim", id=aid, cards=bad)
            with self.assertRaises(CampaignError):
                self.action("claim", id="wrong", cards=picks)
            self.assertEqual(before, self.state)
            self.action("claim", id=aid, cards=picks)
            self.assertIsNone(self.state["pending"])
            self.assertTrue(all(self.state["collection"][card] == 1 for card in picks))
            self.state = reload_save(self.state)
            after = reload_save(self.state)
            self.action("claim", id=aid, cards=picks[::-1])
            with self.assertRaises(CampaignError):
                self.action("claim", id=aid, cards=offer["options"][1:1 + count])
            self.assertEqual(after, self.state)

    def test_exhausted_utility_offer_never_blocks_the_next_expedition(self):
        for card in self.content["starters"]["host"]["compatible"]:
            self.state["collection"][card] = 1
        rewards.offer_cards(self.state, self.content, make_choice("liberation", "sanctuary", 2), "offer", "artifacts")
        cards = self.state["pending"]["options"][:2]
        self.action("claim", id="offer", cards=cards)
        self.assertEqual(80, self.state["gold"])
        self.state = reload_save(self.state)
        self.action("claim", id="offer", cards=cards)
        self.assertEqual(80, self.state["gold"])
        self.assertIsNone(self.state["pending"])

    def test_affordability_and_stock_are_server_owned(self):
        start = view(self.state, self.content)["shop"]
        self.assertEqual({"utility", "specialist", "signature"}, {item["tier"] for item in start})
        self.assertTrue(all(item["price"] == {"utility": 40, "specialist": 100, "signature": 200}[item["tier"]]
                            for item in start))
        essential = next(item for item in start if item["town"] is None)
        specialist = next(item for item in start if item["tier"] == "specialist")
        self.action("focus", focus="artifacts")
        self.assertEqual(start, view(self.state, self.content)["shop"])
        for item in ("fake", specialist["id"]):
            with self.assertRaises(CampaignError):
                self.action("buy", id=item)
        self.action("buy", id=essential["id"])
        self.assertEqual(20, self.state["gold"])
        self.assertEqual(1, self.state["collection"][essential["card"]])
        self.assertEqual([row for row in start if row != essential], view(self.state, self.content)["shop"])
        with self.assertRaises(CampaignError):
            self.action("buy", id=essential["id"])
        self.state["gold"] = 500
        self.state["towns"][specialist["town"]]["occupied"] = True
        with self.assertRaises(CampaignError):
            self.action("buy", id=specialist["id"])
        self.assertEqual(500, self.state["gold"])
