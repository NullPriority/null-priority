"""CR 707.9 through 707.9d, November 2026. Exercise the native recipe boundary."""

import scenario_protocol_fixture as scenario
from copy import deepcopy
import json
import unittest

import test_copiable_entry_ability_grants as grants
from quorune.haste import has_effective_haste
from quorune.record import authoritative_state_hash
from quorune.ability_fragments import ability_fragment_to_dict as wire
from quorune.all_colors import AllColorsCharacteristicDefinitionSpec
from quorune.basic_land_types import AllNonbasicLandTypesDefinitionSpec
from quorune.characteristic_fragments import (
    AllCreatureTypesCharacteristicDefinitionSpec,
    CharacteristicCountKind,
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
    ColorlessCharacteristicDefinitionSpec,
    DynamicPowerToughnessSpec,
    FixedCreatureSubtypeDefinitionSpec,
    PowerToughnessCalculation,
    QueryPowerToughnessDefinitionSpec,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.color_retaining_copy import apply_color_retaining_copy
from quorune.token_copy_recipes import (
    TokenCopyExceptionSpec as Recipe,
    TokenCopyRecipeError,
    apply_copy_exception as copy_values,
)


class CopyExceptionMaskTests(unittest.TestCase):
    def test_legendary_and_artifact_are_independent_and_survive_recopy(self):
        source = {"type_line": "Legendary Creature — Elf", "colors": ["G"]}
        for remove in (True, False):
            for artifact in (True, False):
                with self.subTest(remove=remove, artifact=artifact):
                    recipe = Recipe(remove_legendary=remove, add_card_types=("artifact",) if artifact else ())
                    first = copy_values(source, recipe)
                    expected = ("" if remove else "Legendary ") + ("Artifact " if artifact else "") + "Creature — Elf"
                    self.assertEqual(expected, first["type_line"])
                    second = copy_values(first, Recipe())
                    self.assertEqual(expected, second["type_line"])
                    self.assertEqual(first, copy_values(source, Recipe.from_dict(json.loads(json.dumps(recipe.to_dict())))))
                    second["colors"].clear()
                    self.assertEqual(["G"], first["colors"])
        self.assertEqual({"type_line": "Legendary Creature — Elf", "colors": ["G"]}, source)

    def test_only_layer_one_artifact_survives_later_type_and_keyword_grants(self):
        from quorune.characteristic_evaluation import evaluate_card_characteristics, type_parts
        from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
        from quorune.model import CardInstance

        card = CardInstance("body", "ref", "fixture:body", "Body", "A", "A", "battlefield")
        base = copy_values({"name": "Body", "type_line": "Creature", "power": "2",
                            "toughness": "3", "colors": [], "activated_abilities": []},
                           Recipe(add_card_types=("artifact",)))
        effects = (
            ContinuousEffect("type", "other", Layer.TYPE, "4", 1,
                             (ContinuousOperation("add_types", ("Enchantment",), field="card_types"),)),
            ContinuousEffect("grant", "other", Layer.ABILITY, "6", 2,
                             (ContinuousOperation("add_ability", "Flying"),)),
        )
        visible = evaluate_card_characteristics(card, base, runtime_effects=effects)
        self.assertEqual({"artifact", "creature", "enchantment"}, type_parts(visible["type_line"])[0])
        self.assertIn("flying", {k.casefold() for k in visible["keywords"]})
        snapshot = evaluate_card_characteristics(card, base, runtime_effects=effects, maximum_layer=Layer.COPY)
        second = copy_values(snapshot, Recipe())
        self.assertEqual({"artifact", "creature"}, type_parts(second["type_line"])[0])
        self.assertNotIn("flying", {k.casefold() for k in second["keywords"]})

    def test_retention_and_fixed_color_suppress_the_same_definitions(self):
        green = {"type_line": "Creature", "colors": ["G"], "color_indicator": ["G"]}
        normal = copy_values(green, Recipe())
        self.assertEqual((["G"], ["G"]), (normal["colors"], normal["color_indicator"]))
        retained = apply_color_retaining_copy({"colors": ["U"]}, green, Recipe())
        self.assertEqual(["U"], retained["colors"])
        self.assertNotIn("color_indicator", retained)
        self.assertEqual(retained, copy_values(retained, Recipe()))
        for definition, palette, words in (
            (AllColorsCharacteristicDefinitionSpec(), list("WUBRG"), []),
            (ColorlessCharacteristicDefinitionSpec(), [], ["Devoid"]),
        ):
            model = {"type_line": "Creature", "colors": palette, "keywords": words,
                     "ability_fragments": [wire(definition)]}
            self.assertEqual(model, copy_values(model, Recipe()))
            for colors in ((), ("U",)):
                with self.subTest(definition=definition, colors=colors):
                    fixed = copy_values(model, Recipe(colors=colors))
                    self.assertEqual(list(colors), fixed["colors"])
                    self.assertEqual([], fixed["ability_fragments"])
                    self.assertEqual([], fixed["keywords"])
                    self.assertEqual(fixed, apply_color_retaining_copy({"colors": colors}, model, Recipe()))
                    self.assertEqual(fixed, copy_values(fixed, Recipe()))

    def test_recopy_cannot_restore_a_suppressed_color_at_layer_five(self):
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        from quorune.model import CardInstance

        card = CardInstance("body", "ref", "fixture:body", "Body", "A", "A", "battlefield")
        model = {"name": "Body", "type_line": "Creature", "power": "2", "toughness": "3",
                 "colors": ["G"], "keywords": [], "activated_abilities": [],
                 "ability_fragments": [wire(AllColorsCharacteristicDefinitionSpec())]}
        ordinary = copy_values(model, Recipe())
        self.assertEqual(set("WUBRG"), set(evaluate_card_characteristics(card, ordinary)["colors"]))
        retained = apply_color_retaining_copy({"colors": ["U"]}, model, Recipe())
        fixed = copy_values(model, Recipe(colors=("U",)))
        for first in (retained, fixed):
            for generation in (first, copy_values(first, Recipe())):
                self.assertEqual(["U"], evaluate_card_characteristics(card, generation)["colors"])
        self.assertEqual(set("WUBRG"), set(evaluate_card_characteristics(card, model)["colors"]))

    def test_newly_added_definition_is_not_an_inherited_fragment(self):
        changeling = wire(AllCreatureTypesCharacteristicDefinitionSpec())
        model = {"type_line": "Creature", "ability_fragments": [], "keywords": []}
        first = copy_values(model, Recipe(schema_version=4, add_supertypes=("legendary", "snow"),
                                          add_ability_fragments=(changeling,)))
        self.assertEqual([changeling], first["ability_fragments"])
        self.assertEqual(["Changeling"], first["keywords"])
        ordinary = copy_values(first, Recipe(add_subtypes=("zombie",)))
        self.assertEqual([changeling], ordinary["ability_fragments"])
        self.assertEqual(["Changeling"], ordinary["keywords"])
        reset = copy_values(first, Recipe(creature_subtypes=("zombie",)))
        self.assertEqual([], reset["ability_fragments"])
        self.assertEqual([], reset["keywords"])
        self.assertEqual([], copy_values(reset, Recipe())["ability_fragments"])

    def test_retention_rejects_missing_or_malformed_palettes_before_copying(self):
        model = {"type_line": "Creature", "colors": ["G"]}
        for palette in (None, [""], ["WU"], ["U", "U"], ["X"]):
            with self.subTest(palette=palette), self.assertRaisesRegex(ValueError, "canonical source palette"):
                apply_color_retaining_copy({"colors": palette}, model, Recipe())
        self.assertEqual({"type_line": "Creature", "colors": ["G"]}, model)
        colorless = apply_color_retaining_copy({"colors": []}, model, Recipe())
        self.assertEqual([], colorless["colors"])

    def test_fixed_seven_keeps_dynamic_bonus_but_omits_defining_stats(self):
        definition = wire(QueryPowerToughnessDefinitionSpec(
            quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",)),
            ),
            define_power=True, define_toughness=True,
        ))
        bonus = wire(DynamicPowerToughnessSpec(
            CharacteristicCountKind.CONTROLLER_BATTLEFIELD_ARTIFACTS,
            PowerToughnessCalculation.PER_MATCHING_OBJECT, 1, 1,
        ))
        model = {"type_line": "Creature", "power": "*", "toughness": "*",
                 "ability_fragments": [bonus, definition]}
        fixed = copy_values(model, Recipe(power=7, toughness=7))
        self.assertEqual(("7", "7"), (fixed["power"], fixed["toughness"]))
        self.assertEqual([bonus], fixed["ability_fragments"])
        self.assertEqual(fixed, copy_values(fixed, Recipe()))
        self.assertEqual([bonus, definition], copy_values(model, Recipe(colors=()))["ability_fragments"])

    def test_creature_type_replacement_and_addition_have_distinct_masks(self):
        land = wire(AllNonbasicLandTypesDefinitionSpec())
        for definition, keywords in (
            (AllCreatureTypesCharacteristicDefinitionSpec(), ["Changeling"]),
            (FixedCreatureSubtypeDefinitionSpec(("elf", "wizard")), []),
        ):
            model = {"type_line": "Land Creature", "ability_fragments": [land, wire(definition)],
                     "keywords": keywords}
            additive = copy_values(model, Recipe(add_subtypes=("zombie",)))
            self.assertIn("Zombie", additive["type_line"])
            self.assertEqual(model["ability_fragments"], additive["ability_fragments"])
            self.assertEqual(keywords, additive["keywords"])
            replaced = copy_values(model, Recipe(creature_subtypes=("zombie",)))
            self.assertIn("Zombie", replaced["type_line"])
            self.assertEqual([land], replaced["ability_fragments"])
            self.assertEqual([], replaced["keywords"])
            artifact = copy_values(model, Recipe(schema_version=3, card_types=("artifact",)))
            self.assertEqual("Artifact", artifact["type_line"])
            self.assertEqual([], artifact["ability_fragments"])
            self.assertEqual([], artifact["keywords"])

    def test_malformed_fragment_does_not_partially_rewrite_model(self):
        model = {"type_line": "Legendary Creature", "colors": ["G"], "color_indicator": ["G"],
                 "ability_fragments": [wire(AllColorsCharacteristicDefinitionSpec()), None]}
        before = deepcopy(model)
        with self.assertRaisesRegex(TokenCopyRecipeError, "Copied ability fragments"):
            copy_values(model, Recipe(remove_legendary=True, colors=()))
        self.assertEqual(before, model)


class CopyGrantInheritanceTests(unittest.TestCase):
    # Share the registered commander fixture and replay helpers without
    # inheriting or rediscovering its other test methods.
    register_fixture_cards_on_add = True
    setUpClass = classmethod(grants.CopiableEntryAbilityRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(grants.CopiableEntryAbilityRuntimeTests.tearDownClass.__func__)
    session = grants.CopiableEntryAbilityRuntimeTests.session
    add = grants.CopiableEntryAbilityRuntimeTests.add
    prepare = grants.CopiableEntryAbilityRuntimeTests.prepare
    checkpoint = grants.CopiableEntryAbilityRuntimeTests.checkpoint
    cast = grants.CopiableEntryAbilityRuntimeTests.cast
    replay = grants.CopiableEntryAbilityRuntimeTests.replay
    resolve = grants.CopiableEntryAbilityRuntimeTests.resolve
    choose_copy = grants.CopiableEntryAbilityRuntimeTests.choose_copy
    return_actions = grants.CopiableEntryAbilityRuntimeTests.return_actions
    assert_closed = grants.CopiableEntryAbilityRuntimeTests.assert_closed

    def test_recopy_grant_is_intrinsic_and_external_haste_is_not(self):
        session = self.session(70709381)
        model = self.add(session.engine, "Generic Bound Body")
        fervor = self.add(session.engine, "Fervor")
        first = self.add(session.engine, "Mercurial Pretender", zone="hand")
        clone = self.add(session.engine, "Clone", zone="hand")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand",
                           ref="copy-mask-private")
        for card in (fervor, first, clone):
            self.assert_closed(session, card)
        for source, target, generic in ((first, model, 4), (clone, first, 3)):
            scenario.prepare_checkpoint(self, session, mana={"C": generic, "U": 1})
            self.cast(session, "A", session.state.cards[source.object_id])
            session = self.choose_copy(session, session.state.cards[target.object_id])
            current = session.state.cards[source.object_id]
            self.assertTrue(has_effective_haste(session.engine, current))
            values = session.engine._copyable_characteristics(current)
            self.assertNotIn("haste", {word.casefold() for word in values["keywords"]})
            self.assertEqual(1, sum(fragment["kind"] == "granted_activated"
                                    for fragment in values["ability_fragments"]))

        scenario.prepare_checkpoint(self, session, mana={"C": 2, "U": 2})
        self.assertEqual([], self.return_actions(session, session.state.cards[model.object_id]))
        original, = self.return_actions(session, session.state.cards[first.object_id])
        copied, = self.return_actions(session, session.state.cards[clone.object_id])
        self.assertNotEqual(original["id"], copied["id"])
        before = authoritative_state_hash(session.state)
        command = {"action_id": copied["id"], "pay": "auto"}
        self.assertFalse(session.act("pilot:B", dict(command)).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        for viewer in "ABD":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual("hand", session.state.cards[clone.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[first.object_id].zone)
        self.replay(session, load=True)
