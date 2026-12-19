import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.ability_fragments import (
    SpellCastKeywordTriggerKind, SpellCastKeywordTriggerSpec, ability_fragment_to_dict,
)
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousEffectDuration, ContinuousEffectError,
    ContinuousEffectOrigin, ContinuousObjectIdentity, ContinuousOperation, Layer, TextTransfer,
    evaluate_continuous_effects, project_text_transfer,
)
from quorune.mana_spend_rules import ManaSpendRule, ManaSpendRuleKind
from quorune.object_predicate import ObjectQuerySpec
from quorune.qualified_hexproof import qualified_hexproof_prohibits


def effect(key, stage, stamp, op, value=None, **kwargs):
    return ContinuousEffect(
        key, "donor", Layer(int(stage[0])), stage, stamp, (ContinuousOperation(op, value),), **kwargs,
    )


class LayerInteractionTests(unittest.TestCase):
    def test_withdrawal_and_all_instances(self):
        grant = effect("grant", "6", 2, "add_ability", "Flying")
        loss = effect("loss", "6", 1, "remove_ability", "flying")

        def abilities(*plan):
            state = CharacteristicState("Body", controller="p3", abilities=["Flying", "Vigilance", "Flying"])
            return evaluate_continuous_effects(state, plan).characteristics["abilities"]

        self.assertEqual(abilities(loss, grant), ["Vigilance", "Flying"])
        self.assertEqual(abilities(grant, replace(loss, timestamp=3)), ["Vigilance"])
        self.assertEqual(abilities(loss, replace(grant, source_present=False)), ["Vigilance"])

    def test_trigger_instances_and_prohibition(self):
        trigger = SpellCastKeywordTriggerSpec(SpellCastKeywordTriggerKind.PROWESS)
        grant = effect("trigger", "6", 5, "add_ability_fragment", ability_fragment_to_dict(trigger))
        label = effect("label", "6", 4, "add_ability", "Prowess")
        boost = effect("stats", "7c", 1, "modify_power_toughness", [2, 1])

        def evaluate(op, timestamp):
            state = CharacteristicState("Body", controller="p3", power=1, toughness=1,
                                        abilities=["Prowess", "Vigilance"], ability_fragments=[trigger, trigger])
            loss = effect("loss", "6", timestamp, op, "prowess")
            result = evaluate_continuous_effects(state, (grant, boost, loss, label))
            self.assertEqual((state.power, state.toughness), (3, 2))
            self.assertIn("Vigilance", state.abilities)
            return result.characteristics["ability_fragments"], state.abilities

        self.assertEqual(evaluate("remove_ability", 6), ([], ["Vigilance"]))
        self.assertEqual(evaluate("remove_ability", 2), ([ability_fragment_to_dict(trigger)], ["Vigilance", "Prowess"]))
        for stamp in (2, 6):
            self.assertEqual(evaluate("prohibit_ability", stamp), ([], ["Vigilance"]))

    def test_no_abilities_uses_live_fragments_not_color(self):
        bonus = effect("bonus", "7c", 1, "modify_power_toughness_if_no_abilities", [1, 1],
                       origin=ContinuousEffectOrigin.STATIC_ABILITY)
        red = effect("red", "5", 3, "set_colors", ["R"])
        flying = effect("flight", "6", 4, "add_ability", "Flying")
        reset = effect("reset", "6", 5, "remove_all_abilities")
        trigger = SpellCastKeywordTriggerSpec(SpellCastKeywordTriggerKind.PROWESS)

        def power(*effects, fragments=()):
            state = CharacteristicState("Body", controller="p2", power=2, toughness=2,
                                        ability_fragments=list(fragments))
            return evaluate_continuous_effects(state, (red, bonus, *effects)).characteristics["power"]

        self.assertEqual(power(), 3)
        self.assertEqual(power(flying), 2)
        self.assertEqual(power(fragments=(trigger,)), 2)
        self.assertEqual(power(flying, reset, fragments=(trigger,)), 3)
        with self.assertRaises(ContinuousEffectError):
            replace(bonus, sublayer="7b")

    def test_duration_wire_and_origin(self):
        identity = ContinuousObjectIdentity("a", "a@1")
        for duration in (ContinuousEffectDuration.UNTIL_END_OF_COMBAT,
                         ContinuousEffectDuration.UNTIL_NEXT_UPKEEP):
            plan = effect("gain", "6", 1, "add_ability", "Flying", duration=duration,
                          origin=ContinuousEffectOrigin.RESOLUTION, locked_objects=(identity,))
            self.assertEqual(ContinuousEffect.from_dict(plan.to_dict()), plan)
            self.assertFalse(plan.expires_at_cleanup(None))
            with self.assertRaises(ContinuousEffectError):
                replace(plan, origin=ContinuousEffectOrigin.OBJECT, locked_objects=())

    def test_color_cardinality_and_live_spend(self):
        mono = ManaSpendRule(ManaSpendRuleKind.CHOSEN_MONOCOLORED_SPELL, True, "U")
        multi = ManaSpendRule(ManaSpendRuleKind.MULTICOLORED_SPELL)
        blue = effect("blue", "5", 1, "set_colors", ["U"])
        red = effect("red", "5", 2, "add_colors", ["R"])
        clear = effect("clear", "5", 3, "remove_all_colors")
        again = effect("again", "5", 4, "add_colors", ["U"])

        def colors(*plan):
            return evaluate_continuous_effects(
                CharacteristicState("Body", colors={"G"}), plan,
            ).characteristics["colors"]

        for values, one, many in (
            (colors(blue), True, False), (colors(blue, red), False, True),
            (colors(blue, red, clear), False, False), (colors(clear, again), True, False),
            (["U", "U"], True, False), (list("WUBRG"), False, True),
        ):
            source = SimpleNamespace(colors=values)
            self.assertEqual(mono.allows("spell", (), (), (), colors=values), one)
            self.assertEqual(multi.allows("spell", (), (), (), colors=values), many)
            for quality, expected in (("monocolored", one), ("multicolored", many)):
                self.assertEqual(qualified_hexproof_prohibits(["hexproof from " + quality], source), expected)
        self.assertEqual(colors(blue), ["U"])
        self.assertEqual(colors(blue, red), ["R", "U"])
        self.assertEqual(colors(red, clear), [])
        for invalid in ("C", "Artifact"):
            with self.assertRaises(ContinuousEffectError):
                ContinuousOperation("set_colors", [invalid])

    def test_color_scope_recomputed_and_mixed_definition_ignored(self):
        blue = effect("blue", "5", 1, "set_colors", ["U"], applies=ObjectQuerySpec(colors_any=("R",)))
        red = effect("red", "5", 2, "set_colors", ["R"])
        green = effect("green", "5", 3, "set_colors", ["G"])

        def evaluate(*plan):
            return evaluate_continuous_effects(CharacteristicState("Body", controller="p4"), plan)

        self.assertEqual(evaluate(blue, red).applied_effects, ("red", "blue"))
        self.assertEqual(evaluate(blue, red), evaluate(red, blue))
        self.assertEqual(evaluate(blue, red).characteristics["colors"], ["U"])
        self.assertEqual(evaluate(replace(blue, applies=ObjectQuerySpec()), red).characteristics["colors"], ["R"])
        # Red enables blue, but green now changes its eligibility and must go first.
        result = evaluate(green, blue, red)
        self.assertEqual(result.applied_effects, ("red", "green"))
        self.assertEqual(result.inapplicable_effects, ("blue",))
        defining = replace(blue, characteristic_defining=True, depends_on=("red",))
        self.assertEqual(evaluate(red, defining).applied_effects, ("red",))

    def test_live_cycle_keeps_external_prerequisite(self):
        a = effect("a", "5", 1, "set_colors", ["U"], depends_on=("b", "red"))
        b = effect("b", "5", 2, "set_colors", ["G"], depends_on=("a",))
        red = effect("red", "5", 3, "set_colors", ["R"])
        after = effect("after", "5", 4, "add_colors", ["W"], depends_on=("b",),
                       applies=ObjectQuerySpec(colors_any=("G",)))
        for plan in ((a, b, red, after), (after, red, b, a)):
            result = evaluate_continuous_effects(CharacteristicState("Body", controller="p4"), plan)
            self.assertEqual(result.applied_effects, ("red", "a", "b", "after"))
            self.assertEqual(result.dependency_cycles, (("a", "b"),))
            self.assertEqual(result.characteristics["colors"], ["G", "W"])

    def test_text_boxes_and_full_text_are_distinct(self):
        a = ContinuousObjectIdentity("left", "left@1")
        b = ContinuousObjectIdentity("right", "right@1")
        trigger = SpellCastKeywordTriggerSpec(SpellCastKeywordTriggerKind.PROWESS)
        left = CharacteristicState("Left", controller="p1", text="Flying", executable_text="Flying",
                                   abilities=["Flying"], power=1, toughness=1, loyalty=6)
        right = CharacteristicState("Right", controller="p3", text="Prowess", executable_text="Prowess",
                                    ability_fragments=[trigger], power=4, toughness=3, mana_cost="{U}",
                                    mana_value=1, card_types={"Creature"}, colors={"U"})
        subjects = {a: left, b: right}
        swap = project_text_transfer(subjects, a, b, TextTransfer.EXCHANGE_BOXES)
        self.assertEqual((swap[a].name, swap[a].power, swap[a].text), ("Left", 1, "Prowess"))
        self.assertEqual(swap[a].ability_fragments, [trigger])
        self.assertEqual((swap[b].abilities, swap[b].executable_text), (["Flying"], "Flying"))
        self.assertEqual(swap, project_text_transfer({b: right, a: left}, b, a, TextTransfer.EXCHANGE_BOXES))
        stale = ContinuousObjectIdentity("right", "right@2")
        self.assertEqual(project_text_transfer(subjects, a, stale, TextTransfer.EXCHANGE_BOXES), {})
        full = project_text_transfer(subjects, a, b, TextTransfer.FULL_TEXT)
        self.assertEqual(set(full), {a})
        view = full[a]
        self.assertEqual((view.name, view.mana_cost, view.colors, view.card_types),
                         ("Right", "{U}", {"U"}, {"Creature"}))
        self.assertEqual((view.controller, view.loyalty, view.text), ("p1", 6, "Prowess"))
        boost = effect("boost", "7c", 1, "modify_power_toughness", [1, 2])
        evaluate_continuous_effects(view, (boost,))
        self.assertEqual((view.power, view.toughness), (5, 5))
        self.assertEqual((left.text, right.power, right.controller), ("Flying", 4, "p3"))

    def test_type_enabler_and_stale_incarnation(self):
        visible = ContinuousObjectIdentity("body", "body@3")
        locked = effect("enable", "4", 3, "add_types", ["Creature"],
                        origin=ContinuousEffectOrigin.RESOLUTION,
                        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN, locked_objects=(visible,))
        older = effect("older", "4", 1, "add_types", ["Artifact"],
                       applies=ObjectQuerySpec(types_all=("creature",)))
        newer = effect("newer", "4", 2, "add_types", ["Enchantment"], applies=older.applies)

        def evaluate(identity, plan):
            state = CharacteristicState("Body", controller="p4", card_types={"Land"})
            return evaluate_continuous_effects(state, plan, context=identity.to_dict())

        plan = (newer, older, locked)
        actual = evaluate(visible, plan)
        self.assertEqual(actual.applied_effects, ("enable", "older", "newer"))
        self.assertEqual(actual.characteristics["card_types"], ["Artifact", "Creature", "Enchantment", "Land"])
        replay = tuple(ContinuousEffect.from_dict(item.to_dict()) for item in reversed(plan))
        self.assertEqual(actual, evaluate(visible, replay))
        stale = evaluate(ContinuousObjectIdentity("body", "body@4"), plan)
        self.assertEqual(stale.applied_effects, ())
        self.assertEqual(stale.characteristics["card_types"], ["Land"])

    def test_unchanged_keyword_scope_creates_no_edge(self):
        conditional = effect("condition", "6", 1, "add_ability", "Vigilance",
                             applies=ObjectQuerySpec(keywords_all=("flying",)))
        grant = effect("grant", "6", 3, "add_ability", "Flying")
        present = CharacteristicState("Bird", controller="p2", abilities=["Flying"])
        absent = CharacteristicState("Bird", controller="p2")
        self.assertEqual(evaluate_continuous_effects(present, (grant, conditional)).applied_effects,
                         ("condition", "grant"))
        self.assertEqual(evaluate_continuous_effects(absent, (grant, conditional)).applied_effects,
                         ("grant", "condition"))

    def test_subtype_changes_require_corresponding_card_types(self):
        add = ContinuousEffect(
            "add", "donor", Layer.TYPE, "4", 1,
            (ContinuousOperation("add_types", ["Dragon", "Equipment"], "subtypes"),),
        )
        remove = effect("remove", "4", 2, "remove_types", ["creature"])
        for types, expected in (({"Artifact"}, ["Equipment"]), ({"Creature"}, ["Dragon"])):
            state = CharacteristicState("Body", controller="p2", card_types=types)
            self.assertEqual(evaluate_continuous_effects(state, (add,)).characteristics["subtypes"], expected)
        state = CharacteristicState("Body", controller="p2", card_types={"Creature", "Artifact"})
        view = evaluate_continuous_effects(state, (remove, add)).characteristics
        self.assertEqual((view["card_types"], view["subtypes"]), (["Artifact"], ["Equipment"]))

    def test_new_card_type_changes_unconditional_subtype_grant(self):
        add = ContinuousEffect(
            "dragon", "donor", Layer.TYPE, "4", 1,
            (ContinuousOperation("add_types", ["Dragon"], "subtypes"),),
        )
        animate = effect("animate", "4", 2, "add_types", ["Creature"])
        state = CharacteristicState("Body", controller="p3", card_types={"Artifact"})
        result = evaluate_continuous_effects(state, (add, animate))
        self.assertEqual(result.applied_effects, ("animate", "dragon"))
        self.assertEqual(result.characteristics["subtypes"], ["Dragon"])
