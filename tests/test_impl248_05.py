"""Check November subtype domains and serialized operations against both evaluators."""
import unittest
from unittest.mock import patch

from quorune import continuous_native
from quorune.characteristic_evaluation import type_parts
from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousOperation, Layer,
)
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.object_predicate import ObjectQuerySpec
from quorune.type_subtype_vocabulary import (
    CARD_TYPE_SUBTYPES, CORRELATED_CARD_TYPE_SUBTYPES, correlated_subtypes,
)


class LayerFamilyTests(unittest.TestCase):
    def assert_layers(self, printed, operations, expected):
        context = {
            "object_id": "subject", "logical_object_id": "subject@0", "owner": "A", "zone": "battlefield",
        }
        effect = ContinuousEffect(
            effect_id="change", source_id="subject", layer=Layer.TYPE, sublayer="4", timestamp=1,
            operations=operations, duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        snow_probe = ContinuousEffect(
            effect_id="snow-probe", source_id="probe", layer=Layer.COLOR, sublayer="5", timestamp=2,
            applies=ObjectQuerySpec(supertypes_all=("snow",)),
            operations=(ContinuousOperation("set_colors", ["U"]),),
        )
        saved = effect.to_dict()
        for active in (effect, ContinuousEffect.from_dict(saved)):
            def initial():
                types, terms, supers = type_parts(printed)
                stat = 2 if "creature" in types else None
                return CharacteristicState(
                    name="Frost" if "Snow" in printed else "Snow in the name", controller="B", card_types=types, subtypes=terms,
                    supertypes=supers, power=stat, toughness=stat,
                )

            native = continuous_native.evaluate_static_layers(
                initial(), (active, snow_probe), context, (), track_temporary_pt=False,
            )
            self.assertIsNotNone(native)
            with patch.object(continuous_native, "evaluate_static_layers", return_value=None):
                python = evaluate_continuous_effects(initial(), (active, snow_probe), context=context)
            for result in (native, python):
                actual = tuple(set(result.characteristics[field])
                               for field in ("card_types", "subtypes", "supertypes"))
                self.assertEqual(expected, actual)
                self.assertEqual({"U"} if "snow" in expected[2] else set(),
                                 set(result.characteristics["colors"]))
            self.assertEqual(saved, active.to_dict())

    def test_empty_family_cannot_gain_battle_subtype(self):
        for kind in ("phenomenon", "vanguard", "scheme", "conspiracy"):
            for action in ("add_types", "set_types"):
                with self.subTest(kind=kind, action=action):
                    grant = ContinuousOperation(action, ["siege"], field="subtypes")
                    self.assert_layers(kind, (grant,), ({kind}, set(), set()))
                    self.assert_layers(kind, (
                        ContinuousOperation("add_types", ["battle"], field="card_types"), grant,
                    ), ({kind, "battle"}, {"siege"}, set()))

    def test_november_domains_filter_foreign_terms_at_runtime_only(self):
        cases = (
            ("artifact", {"communicator", "heartwood"}, "aura"),
            ("planeswalker", {"arzakon", "dyfed", "feroz", "greensleeves", "sifa", "thomil", "worzel"}, "siege"),
            ("plane", {"alfava metraxis"}, "metraxis"),
            ("dungeon", {"undercity"}, "siege"),
        )
        for kind, valid, invalid in cases:
            with self.subTest(kind=kind):
                self.assertTrue(valid.isdisjoint(CARD_TYPE_SUBTYPES.get(kind, ())))
                self.assert_layers(kind, (
                    ContinuousOperation("add_types", sorted(valid | {invalid}), field="subtypes"),
                ), ({kind}, valid, set()))
        self.assertEqual(({"dungeon"}, set(), set()), type_parts("Dungeon"))
        self.assertEqual(({"dungeon"}, {"undercity"}, set()), type_parts("Dungeon — Undercity"))

    def test_supertype_loss_and_type_replacement_are_independent(self):
        replace = ContinuousOperation("set_types", ["artifact"], field="card_types")
        remove = ContinuousOperation("remove_types", ["snow"], field="supertypes")
        printed = "Legendary Snow Creature — Elf"
        self.assert_layers(printed, (replace,), ({"artifact"}, set(), {"legendary", "snow"}))
        self.assert_layers(printed, (remove,), ({"creature"}, {"elf"}, {"legendary"}))
        for order in ((replace, remove), (remove, replace)):
            self.assert_layers(printed, order, ({"artifact"}, set(), {"legendary"}))

    def test_snow_query_uses_live_supertype_only(self):
        grant = ContinuousOperation("add_types", ["equipment"], field="subtypes")
        self.assert_layers("Snow Artifact", (grant,), ({"artifact"}, {"equipment"}, {"snow"}))
        self.assert_layers("Artifact", (grant,), ({"artifact"}, {"equipment"}, set()))
        remove = ContinuousOperation("remove_types", ["snow"], field="supertypes")
        self.assert_layers("Snow Artifact", (remove,), ({"artifact"}, set(), set()))

    def test_full_artifact_and_planeswalker_sets(self):
        artifact = (
            "attraction blood bobblehead book clue communicator contraption equipment food fortification "
            "gold heartwood incubator infinity junk lander map mutagen powerstone spacecraft stone "
            "treasure vehicle vibranium"
        )
        walker = (
            "ajani aminatou angrath arlinn arzakon ashiok bahamut basri bolas calix chandra comet dack "
            "dakkon daretti davriel dellian dihada domri dovin dyfed ellywick elminster elspeth estrid "
            "feroz freyalise garruk gideon greensleeves grist guff huatli jace jared jaya jeska kaito "
            "karn kasmina kaya kiora koth liliana lolth lukka minsc mordenkainen nahiri narset niko "
            "nissa nixilis oko quintorius ral rowan saheeli samut sarkhan serra sifa sivitri sorin szat "
            "tamiyo tasha teferi teyo tezzeret thomil tibalt tyvar ugin urza venser vivien vraska vronos "
            "will windgrace worzel wrenn xenagos yanggu yanling zariel"
        )
        for kind, names in (("artifact", artifact), ("planeswalker", walker)):
            with self.subTest(kind=kind):
                self.assertCountEqual(names.split(), CORRELATED_CARD_TYPE_SUBTYPES[kind])
                self.assertEqual(set(names.split()), correlated_subtypes(names.split(), {kind}))
