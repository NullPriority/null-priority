"""Heading traceability is deliberately separate from executable rule witnesses."""

import hashlib
import json
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_creature_planeswalker_sacrifice_discard as sacrifice_fixture
import test_all_player_turn_rules as turn_fixture


class RuleHeadingTraceTests(unittest.TestCase):
    def test_foundation_headings_bind_their_complete_pinned_child_sets(self):
        # This is a structural assertion only. It never admits a child rule.
        indexed = json.loads((ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8"))
        pin = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
        for root, title, suffixes in (
            ("101", "The Magic Golden Rules", "1 2 2a 3 4 4a 4b 4c 4d 4e"),
            ("102", "Players", "1 2 3 4"),
            ("105", "Colors", "1 2 2a 2b 2c 3 4 5"),
        ):
            with self.subTest(section=root):
                members = [
                    row for row in indexed["rules"]
                    if row["rule_id"] == root or row["rule_id"].startswith(root + ".")
                ]
                self.assertCountEqual(
                    [root, *(root + "." + suffix for suffix in suffixes.split())],
                    [row["rule_id"] for row in members],
                )
                heading, = (row for row in members if row["rule_id"] == root)
                self.assertIsNone(heading["parent_rule_id"])
                self.assertEqual(title, heading["heading"])
                self.assertEqual(hashlib.sha256(title.encode("utf-8")).hexdigest(), heading["text_sha256"])
                for row in members:
                    self.assertEqual(pin, row["source_sha256"])
                    self.assertEqual({"id": root, "title": title}, row["section"])
                    if row["rule_id"] != root:
                        rule = row["rule_id"]
                        expected_parent = rule[:-1] if rule[-1].isalpha() else root
                        self.assertEqual(expected_parent, row["parent_rule_id"])


class ApnapDisclosureTests(InheritedNativeFixture, unittest.TestCase):
    # Reuse the native fixture's original commands and checked deck.
    setUpClass = classmethod(
        sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.setUpClass.__func__
    )
    empty_hand = sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.empty_hand
    ready = sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.ready
    entry = sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.entry
    stage = sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.stage
    choose = sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.choose
    reject = sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.reject
    zone = sacrifice_fixture.CreaturePlaneswalkerSacrificeDiscardTests.zone

    def test_duplicate_hidden_names_require_exact_reference_and_stay_private_after_reload(self):
        game = self.session(12018023)
        self.empty_hand(game, "C", "D")
        spell = self.add(game.engine, "Plaguecrafter", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="visible-first")
        second = self.add(game.engine, "Grizzly Bears", seat="B", ref="visible-second")
        private = [
            self.add(game.engine, "Forest", zone="hand", seat="C", ref=f"hidden-c-{index}")
            for index in (1, 2)
        ]
        other = self.add(game.engine, "Island", zone="hand", seat="D", ref="hidden-d")
        self.ready(game, spell)
        self.entry(game, spell)
        self.assertEqual([spell.ref], self.stage(game, "A")["options"])
        self.choose(game, "A", spell)
        public = self.stage(game, "B")
        self.assertEqual([spell.ref], public["prior_public_choices"]["A"])
        self.assertEqual({first.ref, second.ref}, set(public["options"]))
        self.assertEqual("battlefield", self.zone(game, spell))
        self.choose(game, "B", second)
        hidden = self.stage(game, "C")
        self.assertEqual("graveyard", self.zone(game, spell))
        self.assertEqual("graveyard", self.zone(game, second))
        self.assertEqual("battlefield", self.zone(game, first))
        self.assertEqual({}, hidden["prior_public_choices"])
        self.assertEqual({card.ref for card in private}, set(hidden["options"]))
        for offered in (["Forest"], [private[0].ref, private[0].ref], [other.ref]):
            self.reject(game, "C", {"action_id": "choose", "cards": offered})
        self.choose(game, "C", private[1])
        self.assertEqual([other.ref], self.stage(game, "D")["options"])
        game = self.replay(game, load=True)
        decision = game.packet("pilot:D", full=True)["decision"]
        self.assertEqual({}, decision["ctx"]["prior_public_choices"])
        for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            for card in private:
                self.assertNotIn(card.ref, packet)
                self.assertNotIn(card.object_id, packet)
                self.assertEqual("hand", self.zone(game, card))
        self.reject(game, "D", {"action_id": "choose", "cards": [private[1].ref]})
        self.choose(game, "D", other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.zone(game, private[1]))
        self.assertEqual("hand", self.zone(game, private[0]))
        self.assertEqual("graveyard", self.zone(game, other))
        self.replay(game, load=True)


class InstructionPriorityTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(turn_fixture.AllPlayerTurnRuleTests.setUpClass.__func__)
    witnessed_match = turn_fixture.AllPlayerTurnRuleTests.witnessed_match

    def test_one_turn_restriction_changes_life_loss_without_preventing_concession(self):
        from quorune.record import authoritative_state_hash
        from quorune.rules.match_outcome_restrictions import current_match_outcome_restrictions

        for protected in (False, True):
            with self.subTest(protected=protected):
                game = self.witnessed_match(12018024)
                protection = self.add(game.engine, "Everybody Lives!", zone="hand")
                bolt = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand")
                self.assert_closed(game, protection)
                self.assert_closed(game, bolt)
                self.prepare(game, mana={"C": 2, "W": 1})
                game.state.players["C"].mana_pool["R"] = 1
                self.checkpoint(game)
                if protected:
                    self.cast_for(game, "A", protection)
                    self.assertIsNone(self.resolve(game))
                rules = current_match_outcome_restrictions(game.engine)
                self.assertEqual(protected, "C" in rules.loss_prohibited)
                life = game.state.players["C"].life
                # Self-targeting remains legal with hexproof. The loss
                # prohibition changes the result but never counters the spell.
                self.cast_for(game, "C", bolt, ["C"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
                self.assertEqual(life if protected else life - 3, game.state.players["C"].life)
                self.priority(game, "C")
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": False}})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertFalse(game.state.players["C"].in_game)
                self.assertTrue(all(game.state.players[s].in_game for s in "ABD"))
                self.replay(game, load=True)
