import unittest
from dataclasses import replace

from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousOperation, Layer, evaluate_continuous_effects,
    ContinuousEffectDuration, ContinuousEffectOrigin, ContinuousObjectIdentity,
)
from quorune.object_predicate import ObjectQuerySpec


def effect(key, stage, timestamp, *operations, **options):
    return ContinuousEffect(key, "source", Layer(int(stage[0])), stage, timestamp, operations, **options)


class LayerScopeTests(unittest.TestCase):
    def test_band_family_removal_and_prohibition(self):
        variants = [
            "Banding", "Bands With Other Legendary Creatures",
            "Bands with other creatures with flying", "Bands with other nonlegendary creatures",
        ]
        for op in ("remove_ability", "prohibit_ability"):
            loss = effect("loss", "6", 1, ContinuousOperation(op, "banding"))
            grant = effect("grant", "6", 2, ContinuousOperation("add_ability", variants[-1]))
            state = CharacteristicState("Body", controller="C", abilities=[*variants, "Flying"])
            view = evaluate_continuous_effects(state, (grant, loss)).characteristics
            expected = ["Flying"] if op == "prohibit_ability" else ["Flying", variants[-1]]
            self.assertEqual(view["abilities"], expected)

    def test_absorb_copy_grant_and_withdrawal(self):
        copy = effect("copy", "1a", 1, ContinuousOperation(
            "copy_values", {"abilities": ["Absorb 2", "Absorb 2", "Flying"]},
        ))
        grant = effect("grant", "6", 3, ContinuousOperation("add_ability", "Absorb 2"))
        deny = effect("deny", "6", 2, ContinuousOperation("prohibit_ability", "absorb"))
        remove = effect("loss", "6", 2, ContinuousOperation("remove_ability", "Absorb"))

        def abilities(*plan):
            state = CharacteristicState("Copy", controller="C")
            return evaluate_continuous_effects(state, (copy, *plan)).characteristics["abilities"]

        self.assertEqual(abilities(grant), ["Absorb 2", "Absorb 2", "Flying", "Absorb 2"])
        self.assertEqual(abilities(grant, deny), ["Flying"])
        self.assertEqual(abilities(grant, remove), ["Flying", "Absorb 2"])
        self.assertEqual(abilities(grant, replace(remove, timestamp=4)), ["Flying"])
        self.assertEqual(abilities(replace(grant, source_present=False)), ["Absorb 2", "Absorb 2", "Flying"])

    def test_removal_preserves_counters_and_shared_types(self):
        context = {"counters": {"+1/+1": 3}}
        for op in (ContinuousOperation("remove_planeswalker_card_type"),
                   ContinuousOperation("remove_types", ["planeswalker"])):
            state = CharacteristicState("Body", controller="B", card_types={"Planeswalker", "Creature"},
                                        subtypes={"Arzakon", "Dragon"})
            view = evaluate_continuous_effects(state, (effect("loss", "4", 1, op),), context=context)
            self.assertEqual(view.characteristics["subtypes"], ["Dragon"])
            self.assertEqual(context, {"counters": {"+1/+1": 3}})
        state = CharacteristicState("Body", controller="B", card_types={"Kindred", "Creature"},
                                    subtypes={"Dragon"})
        loss = effect("loss", "4", 1, ContinuousOperation("remove_creature_card_type"))
        self.assertEqual(evaluate_continuous_effects(state, (loss,)).characteristics["subtypes"], ["Dragon"])

    def test_replace_subtype_only_in_its_family(self):
        for requested, expected in ((["Dragon"], ["Dragon", "Equipment"]), (["Aura"], ["Elf", "Equipment"]),
                                    ([], [])):
            state = CharacteristicState("Body", controller="B", card_types={"Creature", "Artifact"},
                                        subtypes={"Elf", "Equipment"})
            change = effect("change", "4", 1, ContinuousOperation("set_types", requested, "subtypes"))
            self.assertEqual(evaluate_continuous_effects(state, (change,)).characteristics["subtypes"], expected)

    def test_scope_recomputed_after_animation_and_subtype_change(self):
        follow = effect("follow", "4", 1, ContinuousOperation("add_types", ["Land"]),
                        applies=ObjectQuerySpec(subtypes_any=("dragon",)))
        dragon = effect("dragon", "4", 2, ContinuousOperation("set_creature_subtype", "dragon"))
        animate = effect("animate", "4", 3, ContinuousOperation("add_types", ["Creature"]))

        def evaluate(*plan):
            state = CharacteristicState("Body", controller="C", card_types={"Artifact"}, subtypes={"Equipment"})
            return evaluate_continuous_effects(state, plan)

        actual = evaluate(dragon, animate)
        self.assertEqual(actual.applied_effects, ("animate", "dragon"))
        self.assertEqual(actual.characteristics["subtypes"], ["Dragon", "Equipment"])
        animate = replace(animate, timestamp=1)
        follow = replace(follow, timestamp=2)
        dragon = replace(dragon, timestamp=3)
        actual = evaluate(follow, dragon, animate)
        self.assertEqual(actual.applied_effects, ("animate", "dragon", "follow"))
        replay = [ContinuousEffect.from_dict(item.to_dict()) for item in (animate, dragon, follow)]
        self.assertEqual(actual, evaluate(*replay))
        self.assertEqual(evaluate(follow, dragon).characteristics["card_types"], ["Artifact"])

    def test_no_false_dependency_when_operation_supplies_own_type(self):
        animate = effect("animate", "4", 1, ContinuousOperation("add_types", ["Creature"]),
                         ContinuousOperation("set_creature_subtype", "dragon"))
        second = effect("second", "4", 2, ContinuousOperation("add_types", ["Creature"]))
        state = CharacteristicState("Body", controller="C", card_types={"Artifact"})
        result = evaluate_continuous_effects(state, (second, animate))
        self.assertEqual(result.applied_effects, ("animate", "second"))
        self.assertEqual(result.characteristics["subtypes"], ["Dragon"])

    def test_locked_denial_covers_fragment_only_for_original_recipient(self):
        from quorune.keyword_abilities import triggered_keyword_grant

        label, fragment, _ = triggered_keyword_grant("Bushido 2")
        grant = effect("grant", "6", 3, ContinuousOperation("add_ability", label),
                       ContinuousOperation("add_ability_fragment", fragment),
                       ContinuousOperation("add_ability", "Vigilance"),
                       origin=ContinuousEffectOrigin.RESOLUTION,
                       duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                       locked_objects=(ContinuousObjectIdentity("a", "a@1"), ContinuousObjectIdentity("b", "b@1")),
                       denied_keyword_grants=(("a", "a@1", "bushido 2"),))

        def view(object_id, incarnation):
            context = {"object_id": object_id, "logical_object_id": incarnation}
            state = CharacteristicState("Body", controller="C")
            replay = ContinuousEffect.from_dict(grant.to_dict())
            return evaluate_continuous_effects(state, (replay,), context=context).characteristics

        denied = view("a", "a@1")
        self.assertEqual(denied["abilities"], ["Vigilance"])
        self.assertEqual(denied["ability_fragments"], [])
        allowed = view("b", "b@1")
        self.assertIn(label, allowed["abilities"])
        self.assertEqual(len(allowed["ability_fragments"]), 1)
        self.assertEqual(view("a", "a@2")["abilities"], [])

    def test_resolution_freezes_actual_grants_not_family_names(self):
        from types import SimpleNamespace
        from quorune.keyword_prohibition import denied_resolution_keyword_grants

        a = SimpleNamespace(object_id="a", logical_object_id="a@1")
        b = SimpleNamespace(object_id="b", logical_object_id="b@1")
        host = SimpleNamespace(_effective_card_data=lambda obj: {
            "prohibited_keywords": ["hexproof", "bushido", "bushido 2"] if obj is a else ["hexproof from blue"]
        })
        operations = tuple(ContinuousOperation("add_ability", name) for name in (
            "Hexproof from Blue", "Bushido 2", "Hexproof from Red", "Flying", "Bushido 2",
        ))
        self.assertEqual(denied_resolution_keyword_grants(host, [a, b], operations), (
            ("a", "a@1", "bushido 2"), ("a", "a@1", "hexproof from blue"),
            ("a", "a@1", "hexproof from red"), ("b", "b@1", "hexproof from blue"),
        ))

    def test_keyword_after_type_loss_reads_original_counters(self):
        from quorune.object_predicate import PermanentStatePredicateSpec

        loss = effect("loss", "4", 1, ContinuousOperation("remove_creature_card_type"))
        grant = effect("grant", "6", 2, ContinuousOperation("add_ability", "Flying"),
                       applies=ObjectQuerySpec(
                           zones=("battlefield",), types_all=("artifact",),
                           state_predicate=PermanentStatePredicateSpec(
                               counter_name="+1/+1", minimum_counter_count=1,
                           ),
                       ))
        for counters, expected in (({"+1/+1": 1}, ["Flying"]), ({}, [])):
            state = CharacteristicState("Body", controller="C", card_types={"Creature", "Artifact"})
            view = evaluate_continuous_effects(state, (grant, loss), context={"counters": counters})
            self.assertEqual(view.characteristics["card_types"], ["Artifact"])
            self.assertEqual(view.characteristics["abilities"], expected)

    def test_cycle_uses_timestamp_then_rechecks_subtype(self):
        first = effect("first", "4", 1, ContinuousOperation("set_creature_subtype", "dragon"),
                       depends_on=("second",))
        second = effect("second", "4", 2, ContinuousOperation("add_types", ["Creature"]),
                        depends_on=("first",))
        for order in ((first, second), (second, first)):
            state = CharacteristicState("Body", controller="C", card_types={"Artifact"})
            view = evaluate_continuous_effects(state, order)
            self.assertEqual(view.applied_effects, ("first", "second"))
            self.assertEqual(view.characteristics["subtypes"], [])
            self.assertEqual(len(view.dependency_cycles), 1)
