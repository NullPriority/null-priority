import unittest

from quorune import continuous_native
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousEffectOrigin, ContinuousOperation,
    Layer, evaluate_continuous_effects,
)
from quorune.type_subtype_vocabulary import CORRELATED_CARD_TYPE_SUBTYPES


def effect(key, stage, op, value, stamp=1, **options):
    return ContinuousEffect(key, "source", Layer(int(stage[0])), stage, stamp,
                            (ContinuousOperation(op, value),), **options)


class JoinedEffectsTests(unittest.TestCase):
    def test_base_pair_before_modify_and_switch(self):
        plan = (
            effect("copy", "1a", "copy_values", {"power": 9, "toughness": 8}),
            effect("definition", "7a", "set_power_toughness", [1, 2], characteristic_defining=True),
            effect("setter", "7b", "set_power_toughness", [3, 5]),
            effect("pump", "7c", "modify_power_toughness", [1, 2]),
            effect("switch", "7d", "switch_power_toughness", None),
        )
        for order in (plan, plan[::-1]):
            state = CharacteristicState("Body", controller="A", card_types={"Creature"})
            result = evaluate_continuous_effects(state, order)
            self.assertEqual((result.base_power, result.base_toughness), (3, 5))
            self.assertEqual((state.power, state.toughness), (7, 4))
            self.assertEqual(state.copiable_values["toughness"], 8)

    def test_missing_stat_before_arithmetic(self):
        pump = effect("pump", "7c", "modify_power_toughness", [2, -1])
        animate = effect("animate", "4", "add_types", ["Creature"])
        for p, t, pair in ((None, 3, (0, 3)), (-2, None, (-2, 0))):
            state = CharacteristicState("Vehicle", controller="A", card_types={"Artifact"}, power=p, toughness=t)
            result = evaluate_continuous_effects(state, (pump, animate))
            self.assertEqual((result.base_power, result.base_toughness), pair)
            self.assertEqual((state.power, state.toughness), (pair[0] + 2, pair[1] - 1))
        dormant = CharacteristicState("Stone", controller="A", card_types={"Artifact"})
        evaluate_continuous_effects(dormant, (pump,))
        self.assertEqual((dormant.power, dormant.toughness), (None, None))

    def test_planeswalker_domain(self):
        terms = set((
            "ajani aminatou angrath arlinn arzakon ashiok bahamut basri bolas calix chandra comet dack "
            "dakkon daretti davriel dellian dihada domri dovin dyfed ellywick elminster elspeth estrid feroz "
            "freyalise garruk gideon greensleeves grist guff huatli jace jared jaya jeska kaito karn kasmina "
            "kaya kiora koth liliana lolth lukka minsc mordenkainen nahiri narset niko nissa nixilis oko "
            "quintorius ral rowan saheeli samut sarkhan serra sifa sivitri sorin szat tamiyo tasha teferi "
            "teyo tezzeret thomil tibalt tyvar ugin urza venser vivien vraska vronos will windgrace worzel wrenn "
            "xenagos yanggu yanling zariel"
        ).split())
        self.assertEqual(terms, CORRELATED_CARD_TYPE_SUBTYPES["planeswalker"])
        plan = (effect("remove", "4", "remove_types", ["battle"]),)
        for native in (False, True):
            state = CharacteristicState("Walker", controller="A", card_types={"Battle", "Planeswalker"},
                                        subtypes=terms | {"siege"})
            if native:
                self.assertIsNotNone(continuous_native.evaluate_static_layers(
                    state, plan, {}, (), track_temporary_pt=False,
                ))
            else:
                evaluate_continuous_effects(state, plan)
            self.assertEqual(state.subtypes, terms)

    def test_quality_and_grant(self):
        bonus = effect("bonus", "7c", "modify_power_toughness_if_no_abilities", [1, 1],
                       origin=ContinuousEffectOrigin.STATIC_ABILITY)
        red = effect("red", "5", "set_colors", ["R"])
        grant = effect("flight", "6", "add_ability", "Flying")
        loss = effect("loss", "6", "remove_all_abilities", None, 3)
        for extra, power in (((), 3), ((grant,), 2), ((loss, grant), 3)):
            state = CharacteristicState("Body", controller="A", card_types={"Creature"}, power=2, toughness=2)
            evaluate_continuous_effects(state, (bonus, red, *extra))
            self.assertEqual((state.colors, state.power), ({"R"}, power))

    def test_word_roles_and_grant_order(self):
        text = "Red Herald targets a red creature named Red Knight. A sacred creature."
        for stamp in (1, 3):
            state = CharacteristicState("Red Herald", controller="A", text=text, executable_text=text)
            change = effect("change", "3", "replace_text", {"from": "red", "to": "blue"}, 2)
            grant = effect("grant", "6", "add_rules_text", "Target red creature.", stamp)
            evaluate_continuous_effects(state, (grant, change))
            self.assertEqual(state.executable_text, text.replace("a red", "a blue"))
            self.assertEqual(state.text, state.executable_text + "\nTarget red creature.")

    def test_token_creation_and_type_line(self):
        text = "Create a 1/1 Elf creature token. Create a 2/2 Elf creature token named Elf King."
        state = CharacteristicState("Elf Token", controller="A", card_types={"Creature"}, subtypes={"Elf"},
                                    text=text, executable_text=text)
        change = effect("change", "3", "replace_text", {"from": "Elf", "to": "Orc"})
        evaluate_continuous_effects(state, (change,), context={"token": True})
        self.assertEqual(state.subtypes, {"Orc"})
        self.assertEqual(state.name, "Elf Token")
        self.assertEqual(state.text, text.replace("Elf creature", "Orc creature"))
        self.assertEqual(state.text, state.executable_text)
