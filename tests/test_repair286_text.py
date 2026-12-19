import unittest

from quorune.abilities import parse_activated_abilities
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousOperation, Layer, VisibleTextSubjects,
    evaluate_continuous_effects,
)
from tests.test_repair284_layer import Identity, ObjectQuerySpec, edit, transfer


class Text(unittest.TestCase):
    def test_animation(self):
        for kinds, expected in ((["Artifact", "Creature"], {"Forest", "Golem"}),
                                (["Creature"], {"Golem"})):
            state = CharacteristicState("Maker", card_types={"Land", "Creature"},
                                        subtypes={"Forest", "Elf"})
            effect = ContinuousEffect("animate", "source", Layer.TYPE, "4", 1, (
                ContinuousOperation("set_types", kinds),
                ContinuousOperation("set_types", ["Golem"], field="subtypes"),
            ))
            evaluate_continuous_effects(state, [effect])
            self.assertEqual(state.subtypes, expected)
            self.assertEqual("Land" in state.card_types, "Artifact" in kinds)

    def test_repair286_text_Text_names(self):
        line = "Create a Goblin creature token named Bob, Goblin King."
        ability, = parse_activated_abilities(card_name="Maker", oracle_text="{T}: Add {G}.")
        state = CharacteristicState("Maker", text=line, executable_text=line, subtypes={"Goblin"},
                                    activated_abilities=[ability])
        evaluate_continuous_effects(state, [edit("kind", 1, "Goblin", "Elf")], context={"token": True})
        self.assertEqual(state.executable_text, line.replace("Goblin", "Elf", 1))
        self.assertEqual(state.subtypes, {"Elf"})
        self.assertEqual(state.activated_abilities, [ability])

    def test_repair286_text_Text_donor(self):
        a, b = Identity("a", "a1"), Identity("b", "b1")
        donor = CharacteristicState("Donor", text="red", executable_text="red")
        for mode in ("exchange_boxes", "full_text"):
            for token in (True, False):
                state = CharacteristicState("Recipient")
                subjects = VisibleTextSubjects({a: state, b: donor}, {b: {"token": token}})
                paint = edit("paint", 1, "red", "blue", applies=ObjectQuerySpec(token=True))
                evaluate_continuous_effects(state, [transfer("last", 2, a, b, mode), paint],
                                            context=dict(a.to_dict(), token=not token,
                                                         text_subject_reader=lambda *_: subjects))
                self.assertEqual(state.text, "blue" if token else "red")
                self.assertEqual(donor.text, "red")
