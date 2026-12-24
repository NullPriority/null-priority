import unittest

from quorune.ability_fragments import parse_protection_line
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousEffectOrigin
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousObjectIdentity as Identity,
    ContinuousOperation, Layer, OracleNameIndex, evaluate_continuous_effects,
)


def edit(old, new, **kwargs):
    op = ContinuousOperation("replace_text", {"from": old, "to": new})
    return ContinuousEffect("edit", "source", Layer.TEXT, "3", 1, (op,), **kwargs)


class TextConsumers(unittest.TestCase):
    def test_repair282_text_TextConsumers_protection(self):
        printed = "Protection from red"
        red = parse_protection_line(printed)[0]
        blue = parse_protection_line("Protection from blue")[0]
        state = CharacteristicState("Maker", text=printed + "\n" + printed, executable_text=printed,
                                    ability_fragments=[red, red])
        evaluate_continuous_effects(state, [edit("red", "blue")])
        self.assertCountEqual(state.ability_fragments, [red, blue])
        self.assertEqual(state.text.splitlines(), ["Protection from blue", printed])
        blank = CharacteristicState("Maker", text=printed, executable_text=printed)
        evaluate_continuous_effects(blank, [edit("red", "blue")])
        self.assertFalse(blank.ability_fragments)

    def test_creation(self):
        line = 'Create a Goblin creature token named "The Goblin of Fire".'
        state = CharacteristicState("Maker", text=line, executable_text=line, subtypes={"Goblin"})
        evaluate_continuous_effects(state, [edit("Goblin", "Elf")], context={"token": True})
        self.assertEqual(state.executable_text, line.replace("Goblin creature", "Elf creature"))
        self.assertEqual(state.subtypes, {"Elf"})

    def test_repair282_text_TextConsumers_transfer(self):
        left, right = Identity("a", "a1"), Identity("b", "b1")
        donor = CharacteristicState("Right", text="Goblin spells", executable_text="Goblin spells")
        for mode in ("exchange_boxes", "full_text"):
            op = ContinuousOperation("transfer_text", dict(mode=mode, recipient=left.to_dict(),
                                                            donor=right.to_dict()))
            transfer = ContinuousEffect("move", "source", Layer.TEXT, "3", 2, (op,))
            for target, expected in ((right, "Elf spells"), (Identity("b", "b0"), "Goblin spells")):
                change = edit("Goblin", "Elf", locked_objects=(target,),
                              origin=ContinuousEffectOrigin.RESOLUTION,
                              duration=ContinuousEffectDuration.UNTIL_END_OF_TURN)
                state = CharacteristicState("Left")
                context = dict(left.to_dict(), text_subject_reader=lambda *_: {left: state, right: donor})
                evaluate_continuous_effects(state, [transfer, change], context=context)
                self.assertEqual(state.text, expected)
                self.assertEqual(state.name, "Right" if mode == "full_text" else "Left")
                self.assertEqual(donor.text, "Goblin spells")

    def test_repair282_text_TextConsumers_index(self):
        for field in (" id", "id\nother"):
            with self.assertRaises(ValueError):
                OracleNameIndex([("id", "Maker", "Creature"), (field, "Other", "Creature")])
        self.assertEqual(OracleNameIndex([("id", "Maker", "Creature")]).names, ("Maker",))
