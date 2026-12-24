import unittest
from dataclasses import replace

from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
    ContinuousObjectIdentity, ContinuousOperation, Layer, evaluate_continuous_effects,
)
from quorune.object_predicate import ObjectQuerySpec


def component(key, stage, timestamp, *operations, **options):
    return ContinuousEffect(key, "giver", Layer(int(stage[0])), stage, timestamp, operations, **options)


class LayerRepairTests(unittest.TestCase):
    def test_retained_grant_does_not_freeze_unrelated_dependencies(self):
        common = dict(origin=ContinuousEffectOrigin.STATIC_ABILITY, recipient_scope_anchor="start",
                      applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                              controller="A", controlled_by_nonowner=True))
        plan = (
            component("start", "4", 3, ContinuousOperation("add_types", ("Pirate",), field="subtypes"), **common),
            component("grant", "6", 3, ContinuousOperation("add_ability", "Flying"), **common),
            component("reward", "6", 1, ContinuousOperation("add_ability", "Vigilance"),
                      applies=ObjectQuerySpec(keywords_all=("flying",))),
            component("loss", "6", 2, ContinuousOperation("remove_ability", "Vigilance")),
        )
        # A redundant grant cannot postpone reward until after loss. An
        # effective grant must do so. Recompute for every subject and read.
        for owner, initial, expected in (
            ("B", True, ["Flying"]), ("B", False, ["Flying", "Vigilance"]),
            ("A", False, []), ("A", True, ["Flying"]), ("B", True, ["Flying"]),
        ):
            for effects in (plan, plan[::-1]):
                state = CharacteristicState("Body", controller="A", card_types={"Creature"},
                                            abilities=["Flying"] if initial else [])
                result = evaluate_continuous_effects(state, effects, context={"owner": owner})
                self.assertEqual(result.characteristics["abilities"], expected)

    def test_prohibition_cleans_last_variant_and_keeps_other_grants(self):
        grant = component("grant", "6", 2, ContinuousOperation("add_ability", "Islandwalk"),
                          ContinuousOperation("add_ability", "Vigilance"),
                          origin=ContinuousEffectOrigin.RESOLUTION,
                          duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                          locked_objects=(ContinuousObjectIdentity("body", "body@1"),))
        for stamp in (1, 3):
            ban = component("ban", "6", stamp, ContinuousOperation("prohibit_ability", "islandwalk"))
            for extra in ([], ["Forestwalk"]):
                state = CharacteristicState("Body", controller="A", abilities=["Landwalk", "Islandwalk", *extra])
                result = evaluate_continuous_effects(state, (grant, ban),
                    context={"object_id": "body", "logical_object_id": "body@1"})
                self.assertEqual(result.characteristics["abilities"],
                                 (["Landwalk", *extra] if extra else []) + ["Vigilance"])

    def test_locked_tie_and_copy_snapshot_survive_replay(self):
        own = component("z", "5", 5, ContinuousOperation("set_colors", ("R",)),
                        origin=ContinuousEffectOrigin.STATIC_ABILITY)
        setter = replace(own, effect_id="a", source_id="spell", origin=ContinuousEffectOrigin.RESOLUTION,
                         operations=(ContinuousOperation("set_colors", ("U",)),),
                         duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                         locked_objects=(ContinuousObjectIdentity("giver", "giver@1"),))
        copy = component("copy", "1a", 9, ContinuousOperation("copy_values", {"colors": ["G"]}))
        for incarnation, color in (("giver@1", "U"), ("giver@2", "R"), ("giver@1", "U")):
            context = {"object_id": "giver", "logical_object_id": incarnation}
            plan = [ContinuousEffect.from_dict(item.to_dict()) for item in (setter, own, copy)]
            view = evaluate_continuous_effects(CharacteristicState("Body", controller="A"), plan,
                                               context=context).characteristics
            self.assertEqual(view["colors"], [color])
            self.assertEqual(view["copiable_values"]["colors"], ["G"])
