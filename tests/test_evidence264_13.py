"""CR 612.8 and 613.1. Exercise rules-name consumers and live cross-layer predicates."""
from dataclasses import replace
import unittest

import test_layer_boundaries as boundaries
from quorune.carddb_characteristics import public_object_rules_names, same_rules_name
from quorune.characteristic_evaluation import evaluate_card_characteristics, _object_continuous_effects
from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectError, ContinuousOperation, Layer,
)
from quorune.model import CardInstance
from quorune.object_predicate import ObjectQuerySpec
from quorune.shared_type_doors import SharedTypeDoors


class LayerRecipientTests(unittest.TestCase):
    # The shared boundary harness compares native and per-operation results
    # in both input directions, starting from a fresh p1-controlled object.
    def evaluate(self, effects):
        if not any(item.applies.keywords_all for item in effects):
            return boundaries.LayerBoundaryTests.evaluate(self, effects)
        # keywords_all is outside OBJECT_QUERY_PLAN_FIELDS; verify native cleanly
        # falls back and forward/reverse Python evaluation agree identically.
        from unittest.mock import patch
        from quorune import continuous_native
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects

        def fresh():
            return CharacteristicState("Printed", controller="p1", loyalty=8, defense=9)

        actual = evaluate_continuous_effects(fresh(), effects)
        for plan in (effects, effects[::-1]):
            self.assertIsNone(continuous_native.evaluate_static_layers(
                fresh(), plan, {}, (), track_temporary_pt=False,
            ))
            with patch.object(continuous_native, "evaluate_static_layers", return_value=None) as bulk:
                reference = evaluate_continuous_effects(fresh(), plan)
                bulk.assert_called_once()
            self.assertEqual(actual, reference)
        return actual

    def test_room_rename_replaces_both_rules_names_until_source_departure(self):
        doors = ("Bottomless Pool", "Locker Room")
        printed = " // ".join(doors)
        room = CardInstance("room", "R", "room", printed, "B", "A", "battlefield",
                            shared_type_doors=SharedTypeDoors(doors, doors))
        base = {"name": printed, "type_line": "Enchantment — Room"}
        rename = boundaries.effect("rename", "3", 2, "set_name", "Legitimate Businessperson")

        def names(active, maximum=None):
            data = evaluate_card_characteristics(room, base, runtime_effects=(active,), maximum_layer=maximum)
            return public_object_rules_names(room, data)

        self.assertEqual(doors, names(rename, Layer.CONTROL))
        for limit in (Layer.TEXT, None):
            current = names(rename, limit)
            self.assertEqual(("Legitimate Businessperson",), current)
            for prior in doors:
                self.assertFalse(same_rules_name(current, (prior,)))
        self.assertEqual(doors, names(replace(rename, source_present=False)))
        self.assertEqual(doors, room.shared_type_doors.unlocked)

    def test_control_scopes_rename_animation_paint_grant_and_boost(self):
        effect = boundaries.effect
        copy = effect("copy", "1a", 90, "copy_values", {
            "name": "Relic", "card_types": ["Artifact"], "colors": ["R"],
        })
        control = effect("control", "2", 80, "set_controller", "p4")
        rename = effect("rename", "3", 70, "set_name", "Sentinel",
                        applies=ObjectQuerySpec(controller="p4"))
        animate = ContinuousEffect("animate", "animation", Layer.TYPE, "4", 60, (
            ContinuousOperation("add_types", ["Creature"]),
            ContinuousOperation("add_types", ["Snow"], field="supertypes"),
            ContinuousOperation("set_creature_subtype", "golem"),
        ), applies=ObjectQuerySpec(controller="p4", colors_all=("R",)))
        paint = effect("paint", "5", 50, "set_colors", ["U"], applies=ObjectQuerySpec(
            types_all=("artifact", "creature"), subtypes_all=("golem",), supertypes_all=("snow",),
        ))
        grant = effect("grant", "6", 40, "add_ability", "Flying",
                       applies=ObjectQuerySpec(colors_all=("U",)))
        setting = effect("set", "7b", 30, "set_power_toughness", [2, 2],
                         applies=ObjectQuerySpec(types_all=("creature",)))
        boost = effect("boost", "7c", 20, "modify_power_toughness", [1, 1],
                       applies=ObjectQuerySpec(keywords_all=("flying",)))
        plan = (copy, control, rename, animate, paint, grant, setting, boost)
        full = self.evaluate(plan)
        self.assertEqual(("copy", "control", "rename", "animate", "paint", "grant", "set", "boost"),
                         full.applied_effects)
        current = full.characteristics
        self.assertEqual(("p4", "Sentinel"), (current["controller"], current["name"]))
        self.assertEqual(["Artifact", "Creature"], current["card_types"])
        self.assertEqual((["Snow"], ["Golem"]), (current["supertypes"], current["subtypes"]))
        self.assertEqual((["U"], ["Flying"]), (current["colors"], current["abilities"]))
        self.assertEqual((2, 3, 3), (full.base_power, current["power"], current["toughness"]))
        prior = current["copiable_values"]
        self.assertEqual(("p1", "Relic", ["Artifact"], ["R"]),
                         (prior["controller"], prior["name"], prior["card_types"], prior["colors"]))
        self.assertEqual(([], [], [], None, None), tuple(prior[field] for field in (
            "supertypes", "subtypes", "abilities", "power", "toughness",
        )))
        unchanged = self.evaluate(tuple(item for item in plan if item is not control))
        self.assertEqual(("copy",), unchanged.applied_effects)
        self.assertEqual("Relic", unchanged.characteristics["name"])
        unpainted = self.evaluate(tuple(item for item in plan if item is not paint))
        self.assertEqual(("copy", "control", "rename", "animate", "set"), unpainted.applied_effects)
        self.assertEqual((["R"], [], 2, 2), tuple(unpainted.characteristics[key]
                         for key in ("colors", "abilities", "power", "toughness")))
        with self.assertRaises(ContinuousEffectError):
            replace(animate, layer=Layer.COLOR, sublayer="5")

    def test_keyword_counter_removal_and_prohibition_diverge_before_stats(self):
        card = CardInstance("bird", "B", "bird", "Bird", "p1", "p1", "battlefield",
                            zone_timestamp=2, counters={"flying": 1})
        counter, = _object_continuous_effects(
            card, {}, (), (), has_all_creature_types_definition=False,
            has_all_nonbasic_land_types_definition=False, has_colorless_definition=False,
            has_all_colors_definition=False, fixed_creature_subtypes=(),
        )
        effect = boundaries.effect
        creature = effect("creature", "1a", 9, "copy_values", {
            "card_types": ["Creature"], "power": 1, "toughness": 2,
        })
        remove = effect("loss", "6", 3, "remove_ability", "Flying")
        prohibit = effect("ban", "6", 3, "prohibit_ability", "Flying")
        later = effect("later", "6", 4, "add_ability", "Flying")
        boost = effect("boost", "7c", 1, "modify_power_toughness", [2, 0],
                       applies=ObjectQuerySpec(keywords_all=("flying",)))
        for middle, expected, enabled in (
            ((), (), True),
            ((remove,), ("loss",), False),
            ((remove, later), ("loss", "later"), True),
            ((prohibit, later), ("ban", "later"), False),
        ):
            with self.subTest(sequence=expected):
                result = self.evaluate((creature, counter, *middle, boost))
                tail = ("boost",) if enabled else ()
                self.assertEqual(("creature", "bird:keyword-counters", *expected, *tail),
                                 result.applied_effects)
                view = result.characteristics
                self.assertEqual(["Flying"] if enabled else [], view["abilities"])
                self.assertEqual((3 if enabled else 1, 2), (view["power"], view["toughness"]))
                self.assertEqual(["flying"] if "ban" in expected else [],
                                 view.get("prohibited_keywords", []))
                self.assertEqual({"flying": 1}, card.counters)

    def test_created_thopter_reverts_to_creation_values_when_anthem_dies(self):
        from test_additional_token_definitions import AdditionalTokenDefinitionTests

        AdditionalTokenDefinitionTests.setUpClass()
        self.addCleanup(AdditionalTokenDefinitionTests.tearDownClass)
        fixture = AdditionalTokenDefinitionTests()
        game = fixture.session(2641301)
        source = fixture.add(game.engine, "Stridehangar Automaton")
        evidence = fixture.add(game.engine, "Hard Evidence", zone="hand")
        shocks = [fixture.add(game.engine, "Shock", zone="hand", ref=f"shock-{i}") for i in range(2)]
        private = fixture.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        fixture.prepare(game, mana={"U": 1, "R": 2})
        fixture.checkpoint(game)
        fixture.cast(game, evidence, payment={"U": 1})
        self.assertIsNone(fixture.resolve(game))
        token, = fixture.tokens(game, "Thopter Token")
        identity = token.logical_object_id

        def check(session, size):
            current, = fixture.tokens(session, "Thopter Token")
            self.assertEqual(identity, current.logical_object_id)
            copy = session.engine._copyable_characteristics(current)
            self.assertEqual((1, 1), tuple(int(copy[k]) for k in ("power", "toughness")))
            self.assertIn("flying", session.engine._combat_keywords(current))
            self.assertEqual((size, size), tuple(session.engine._numeric_stat(current.object_id, k)
                                                  for k in ("power", "toughness")))

        check(game, 2)
        for index, spell in enumerate(shocks):
            fixture.cast(game, spell, [source.ref], payment={"R": 1})
            self.assertIsNone(fixture.resolve(game))
            self.assertEqual(("battlefield", "graveyard")[index], game.state.cards[source.object_id].zone)
            check(game, (2, 1)[index])
            if index == 0:
                game = fixture.replay(game, load=True)
                check(game, 2)
        fixture.private_replay(game, private)
