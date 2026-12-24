import scenario_protocol_fixture as scenario
import unittest
from unittest.mock import patch

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.record import authoritative_state_hash


class DesertAnimationTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "precons-finish-cards.json"

    def test_robot_copy(self):
        game = self.session(602595)
        source = self.add(game.engine, "Shore Leave Planet")
        own = self.add(game.engine, "Generic Bound Commander", ref="own")
        foreign = self.add(game.engine, "Generic Bound Body", seat="B", ref="foreign")
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "C": 4})
        ability, = [a for a in game.engine._activated_abilities(source) if a.target_schema]
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": action, "targets": [foreign.ref], "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, targets=[own.ref], pay="auto")
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        types, subtypes, supertypes = game.engine._effective_type_parts(game.state.cards[source.object_id])
        self.assertEqual({"creature", "artifact"}, types)
        self.assertTrue({"robot", "human"} <= subtypes)
        self.assertNotIn("legendary", supertypes)
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertEqual({"land"}, game.engine._effective_type_parts(game.state.cards[source.object_id])[0])

    def test_commander_max(self):
        game = self.session(602295)
        source = self.add(game.engine, "Cactus Preserve")
        scenario.prepare_checkpoint(self, game, mana={"C": 3})
        ability, = [a for a in game.engine._activated_abilities(source) if not a.mana_ability]
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, pay="auto")
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        types, subtypes, _ = game.engine._effective_type_parts(game.state.cards[source.object_id])
        self.assertEqual({"land", "creature"}, types)
        self.assertIn("plant", subtypes)
        self.assertIn("Reach", game.engine._effective_card_data(game.state.cards[source.object_id])["keywords"])
        self.assertEqual([1, 1], [game.engine._numeric_stat(source.object_id, stat)
                                  for stat in ("power", "toughness")])
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertEqual({"land"}, game.engine._effective_type_parts(game.state.cards[source.object_id])[0])

    def test_max_withdrawal(self):
        self.assert_requires_capability("8da29533-f389-4bc2-ab9b-b469f893a362",
                                        "continuous.resolution.commander_max_animation")

    def test_max_mutation(self):
        from quorune import resolution_characteristic_model as model
        with patch.object(model, "commander_plant_settings", return_value=model.FixedResolutionCharacteristicsSpec()):
            from test_fixed_source_characteristic_effects import FixedSourceCharacteristicCompilerTests as Case
            self.assert_mutation_detected(Case("test_plant_settings"))

    def test_positive_land_x(self):
        game = self.session(602126)
        source = self.add(game.engine, "Lair of the Hydra")
        # Auto-payment could otherwise tap this land to pay for X=5.
        source.tapped = True
        scenario.prepare_checkpoint(self, game, mana={"G": 1, "C": 4})
        ability, = [a for a in game.engine._activated_abilities(source) if a.announced_x_minimum]
        action = f"activate:{source.ref}:{ability.ability_id}"
        for amount in (0, -1, True, 5):
            before = authoritative_state_hash(game.state)
            result = game.act("pilot:A", {"action_id": action, "x": amount, "pay": "auto"})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, x=4, pay="auto")
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        current = game.state.cards[source.object_id]
        types, subtypes, _ = game.engine._effective_type_parts(current)
        self.assertEqual({"land", "creature"}, types)
        self.assertIn("hydra", subtypes)
        self.assertEqual([4, 4], [game.engine._numeric_stat(current.object_id, stat)
                                  for stat in ("power", "toughness")])
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[source.object_id])[0])

    def test_desert_withdrawal(self):
        self.assert_shared_capability_required(
            "41459587-7509-404e-bd7d-fb8831dee789",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        )

    def test_desert_owner_type_replay(self):
        game = self.session(6024145)
        source = self.add(game.engine, "Hostile Desert")
        own = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="own")
        foreign = self.add(game.engine, "Generic Bound Plains", seat="B", zone="graveyard", ref="foreign")
        body = self.add(game.engine, "Generic Bound Body", zone="graveyard", ref="body")
        scenario.prepare_checkpoint(self, game, mana={"C": 2})
        ability, = [a for a in game.engine._activated_abilities(source) if a.choices]
        action = f"activate:{source.ref}:{ability.ability_id}"
        for seat, payment in (("A", foreign.ref), ("A", body.ref), ("B", own.ref), ("A", "stale")):
            before = authoritative_state_hash(game.state)
            result = game.act("pilot:" + seat, {"action_id": action, "cost_cards": [payment], "pay": "auto"})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, cost_cards=[own.ref], pay="auto")
        self.assertEqual("exile", game.state.cards[own.object_id].zone)
        self.assertNotIn("creature", game.engine._effective_type_parts(source)[0])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        current = game.state.cards[source.object_id]
        types, subtypes, _ = game.engine._effective_type_parts(current)
        self.assertEqual({"land", "creature"}, types)
        self.assertTrue({"desert", "elemental"} <= subtypes)
        self.assertEqual([3, 4], [game.engine._numeric_stat(current.object_id, stat)
                                  for stat in ("power", "toughness")])
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[source.object_id])[0])

    def test_desert_cost_mutation(self):
        from quorune.compiler import activated_zone_change_costs as costs
        original = costs._zone_change_descriptor

        def changed(text):
            descriptor = original(text)
            if descriptor and "land card from your graveyard" in text.casefold():
                descriptor["predicate"]["types_all"] = ["creature"]
            return descriptor

        with patch.object(costs, "_zone_change_descriptor", changed):
            from test_fixed_source_characteristic_effects import FixedSourceCharacteristicCompilerTests as Case; self.assert_mutation_detected(Case("test_land_exile_payment_shape"))
