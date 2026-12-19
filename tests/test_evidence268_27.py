"""Keyword outcomes at payment, attack declaration and token entry."""

import json
import unittest

from tests import test_enlist_rules as enlist
from tests import test_fixed_attachment_actions as equipment
from tests import test_fixed_combat_entry_keyword_lifecycles as combat


class KeywordOutcomeTests(unittest.TestCase):
    def fixture(self, suite):
        self.addCleanup(suite.doClassCleanups)
        suite.setUpClass()
        self.addCleanup(suite.tearDownClass)
        return suite()

    def test_granted_blitz_with_printed_instance_and_normal_control(self):
        w = self.fixture(combat.FixedCombatEntryKeywordLifecycleRuntimeTests)
        for price, remaining, paid in (("blitz-granted", 1, True), ("normal", 0, False)):
            with self.subTest(price=price):
                game, commander = w.henzie_fixture(2682701, mana={"C": 3, "R": 1})
                engine = game.engine
                body = w.add_card(engine, name="Generic Blitz Adept", ref="two-prices")
                w.prepare_main(game)
                w.henzie_cast_commander(game, commander)
                self.assertEqual({"normal", "blitz", "blitz-granted"},
                                 set(w.henzie_cast_options(game, body)[1]))
                w.henzie_cast(game, body, cost_option=price)
                w.resolve_stack_with_passes(game)
                current = game.state.cards[body.object_id]
                self.assertEqual("battlefield", current.zone)
                self.assertEqual(remaining, game.state.players["A"].mana_pool["C"])
                self.assertEqual(paid, "haste" in engine._combat_keywords(current))
                self.assertEqual(int(paid), len(game.state.delayed_triggers))
                before = set(game.state.players["A"].zones["hand"])
                w.begin_end_step(engine)
                w.resolve_stack_with_passes(game)
                self.assertEqual("graveyard" if paid else "battlefield",
                                 game.state.cards[body.object_id].zone)
                drawn = set(game.state.players["A"].zones["hand"]) - before
                self.assertEqual(int(paid), len(drawn))
                for uid in drawn:
                    for seat in "BCD":
                        self.assertNotIn(game.state.cards[uid].ref,
                                         json.dumps(game.packet("pilot:" + seat, full=True)))

    def test_enlist_payment_marks_one_trigger_and_growth_expires(self):
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects

        w = self.fixture(enlist.EnlistRuntimeTests)
        for paid in (False, True):
            with self.subTest(paid=paid):
                game = w.session(2682702)
                engine = game.engine
                source = w.add(engine, "Benalish Faithbonder")
                donor = w.add(engine, "Generic Bound Body")
                source.acquired_control_turn_count = donor.acquired_control_turn_count = -1
                w.attacks(game)
                w.checkpoint(game)
                command = {"action_id": "attack", "attackers": {source.ref: "B"}}
                if paid:
                    command["enlist"] = {source.ref: donor.ref}
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(paid, game.state.cards[donor.object_id].tapped)
                self.assertEqual([(source.object_id, "combat.enlist")] if paid else [],
                                 [(i.source_object_id, i.context.get("event"))
                                  for i in game.state.stack])
                if paid:
                    w.resolve(game)
                current = game.state.cards[source.object_id]
                self.assertEqual(3 if paid else 1, int(engine._effective_card_data(current)["power"]))
                w.replay(game, load=True)
                expire_end_of_turn_continuous_effects(game.state)
                self.assertEqual(1, int(engine._effective_card_data(current)["power"]))

    def test_halberd_creates_one_red_two_two_rebel_on_trigger_resolution(self):
        w = self.fixture(equipment.AttachedTokenChoiceNativeTests)
        game = w.session(2682703)
        game.state.config.semantic_policy = "trusted_only"
        source = w.add(game.engine, "Hexgold Halberd", zone="hand")
        w.assert_closed(game, source)
        w.prepare(game, mana={"C": 1, "R": 1})
        w.checkpoint(game)
        w._open_entry_trigger(game, source)
        self.assertFalse(w._tokens(game, "Rebel Token"))
        self.assertIsNone(game.state.cards[source.object_id].attached_to)
        self.assertIsNone(w.resolve(game))
        rebel, = w._tokens(game, "Rebel Token")
        self.assertEqual(rebel.object_id, game.state.cards[source.object_id].attached_to)
        data = game.engine._effective_card_data(rebel)
        self.assertEqual(["R"], data["colors"])
        self.assertEqual((2, 2), (int(data["power"]), int(data["toughness"])))
        self.assertIn("creature", data["type_line"].lower())
        self.assertIn("rebel", data["type_line"].lower())
        w.replay(game, load=True)

    def test_copy_grants_hexproof_but_not_preceding_flash(self):
        from quorune.keyword_abilities import normalized_effective_keywords
        from tests import test_backup_rules as backup

        w = self.fixture(backup.BackupRuntimeTests)
        game = w.session(2682704)
        engine = game.engine
        original = w.add(engine, "Saiba Cryptomancer")
        target = w.add(engine, "Generic Bound Body", seat="B")
        spell = w.add(engine, "Cackling Counterpart", zone="hand")
        action = w.ready(game, spell, {"U": 2, "C": 1})
        self.assertTrue({"flash", "hexproof"} <= set(normalized_effective_keywords(engine, original)))
        self.assertNotIn("hexproof", normalized_effective_keywords(engine, target))
        w.checkpoint(game)
        result = game.act("pilot:A", {"action_id": action["id"], "targets": [original.ref],
                                      "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", w.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertTrue(result.ok, result.summary)
        w.resolve(game)
        current = game.state.cards[target.object_id]
        self.assertEqual(1, current.counters["+1/+1"])
        keywords = normalized_effective_keywords(engine, current)
        self.assertIn("hexproof", keywords)
        self.assertNotIn("flash", keywords)
        w.replay(game, load=True)
