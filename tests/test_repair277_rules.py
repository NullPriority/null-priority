import unittest

from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousObjectIdentity as Identity,
    ContinuousOperation, Layer, OracleNameIndex, evaluate_continuous_effects,
)
from quorune.model import CardInstance


def edit(op, payload):
    return ContinuousEffect("word", "source", Layer.TEXT, "3", 1,
                            (ContinuousOperation(op, payload),))


class Rules(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("a", "A", "oa", "Maker", "P", "P", "battlefield")
        self.base = dict(name="Maker", type_line="Creature — Goblin", power="3",
                         toughness="2", color_indicator=["R"], oracle_text="Goblin")

    def test_repair277_rules_Rules_transfer(self):
        a, b = Identity("a", "a@0"), Identity("b", "b@0")
        subjects = {a: CharacteristicState("Maker", text="Goblin"),
                    b: CharacteristicState("Other", text="New", executable_text="New",
                                           card_types={"artifact"}, color_indicator=("G",))}
        for mode in ("exchange_boxes", "full_text"):
            op = edit("transfer_text", dict(mode=mode, recipient=a.to_dict(), donor=b.to_dict()))
            view = evaluate_card_characteristics(
                self.card, self.base, runtime_effects=[op], maximum_layer=Layer.TEXT,
                text_subject_reader=lambda *_: subjects)
            self.assertEqual(view["oracle_text"], "New")
            pair = view.get("power"), view.get("toughness")
            if mode == "full_text":
                self.assertEqual(pair, (None, None))
                self.assertEqual(view["color_indicator"], ["G"])
            else:
                self.assertEqual(pair, ("3", "2"))
                self.assertEqual(view["color_indicator"], ["R"])
        self.assertEqual(self.base["color_indicator"], ["R"])
        self.assertEqual(subjects[a].text, "Goblin")

    def test_repair277_rules_Rules_names(self):
        index = OracleNameIndex([("one", "Absent", "Creature"), ("two", "Hero", "Legendary Creature")])
        state = CharacteristicState("Maker", additional_rules_names=("Prior",))
        op = edit("add_oracle_names", index.digest)
        evaluate_continuous_effects(state, [op], context={"oracle_name_index": index})
        self.assertEqual(state.additional_rules_names, ("Absent", "Prior"))
        evaluate_continuous_effects(state, [edit("set_name", "Only")])
        self.assertEqual(state.additional_rules_names, ())

    def test_display(self):
        op = edit("replace_text", {"from": "Goblin", "to": "Elf"})
        view = evaluate_card_characteristics(self.card, dict(self.base, executable_oracle_text=""),
                                             runtime_effects=[op])
        self.assertEqual(view["oracle_text"], "Goblin")
        self.assertEqual(view["type_line"], "Creature — Elf")

    def test_repair277_rules_Rules_roles(self):
        text = "Create King of the Goblin, a Goblin creature token named Goblin\nGoblin spells"
        state = CharacteristicState("Maker", text=text, executable_text=text)
        evaluate_continuous_effects(state, [edit("replace_text", {"from": "Goblin", "to": "Elf"})])
        self.assertEqual(state.executable_text,
                         "Create King of the Goblin, a Elf creature token named Goblin\nElf spells")
