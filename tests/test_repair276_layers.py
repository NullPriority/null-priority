import unittest
from types import SimpleNamespace

from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousObjectIdentity as Identity,
    ContinuousOperation, Layer, OracleNameIndex, evaluate_continuous_effects,
)
from quorune.model import CardInstance


def change(op, value):
    return ContinuousEffect("edit", "source", Layer.TEXT, "3", 1,
                            (ContinuousOperation.from_dict(ContinuousOperation(op, value).to_dict()),))


class Layers(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("a", "A", "oa", "Maker", "P", "P", "battlefield")
        self.base = dict(name="Maker", type_line="Creature — Goblin", oracle_text="Goblin")

    def test_render(self):
        for old, new, kind in (("Goblin", "Elf", "Creature"), ("Island", "Forest", "Land")):
            base = dict(self.base, type_line=f"{kind} — {old}", oracle_text=f"{old} named {old}")
            op = change("replace_text", {"from": old, "to": new})
            result = evaluate_card_characteristics(self.card, base, runtime_effects=[op])
            self.assertEqual(result["type_line"], f"{kind} — {new}")
            self.assertEqual(result["executable_oracle_text"], f"{new} named {old}")
            self.assertEqual(base["oracle_text"], f"{old} named {old}")

    def test_grants(self):
        state = CharacteristicState("Maker", text="Create a Goblin creature token.\nGranted Goblin\nGoblin",
                                    executable_text="Create a Goblin creature token.\nGoblin")
        evaluate_continuous_effects(state, [change("replace_text", {"from": "Goblin", "to": "Elf"})])
        self.assertEqual(state.text, "Create a Elf creature token.\nGranted Goblin\nElf")
        self.assertEqual(state.executable_text, "Create a Elf creature token.\nElf")

    def test_index(self):
        index = OracleNameIndex([("1", "Absent", "Creature"), ("2", "Hero", "Legendary Creature")])
        op = change("add_oracle_names", index.digest)
        result = evaluate_card_characteristics(self.card, self.base, runtime_effects=[op],
                                                oracle_name_index=index)
        self.assertEqual(result["additional_rules_names"], ["Absent"])
        with self.assertRaises(ValueError):
            evaluate_card_characteristics(self.card, self.base, runtime_effects=[op])

    def test_repair276_layers_Layers_transfer(self):
        other = CardInstance("b", "B", "ob", "Second", "P", "P", "battlefield")
        donor = dict(name="Second", oracle_text="Other", type_line="Creature — Elf", power="4")
        reads = []

        def read(card, **kwargs):
            self.assertEqual(kwargs["maximum_layer"], Layer.CONTROL)
            reads.append(card.object_id)
            return self.base if card is self.card else donor

        host = SimpleNamespace(state=SimpleNamespace(cards={"a": self.card, "b": other}),
                               _effective_card_evaluation=read,
                               _attachment_public_state=lambda *a, **kw: (False, False, False))

        def project(card, mode):
            op = change("transfer_text", dict(mode=mode, recipient=Identity("a", "a@0").to_dict(),
                                               donor=Identity("b", "b@0").to_dict()))
            return evaluate_card_characteristics(
                card, self.base if card is self.card else donor, runtime_effects=[op],
                text_subject_reader=lambda *args: CharacteristicEvaluationHostMixin._visible_text_subjects(
                    host, *args),
            )

        self.assertEqual(project(self.card, "exchange_boxes")["oracle_text"], "Other")
        self.assertEqual(project(other, "exchange_boxes")["oracle_text"], "Goblin")
        other.zone = "graveyard"
        result = project(self.card, "full_text")
        self.assertEqual((result["name"], result["type_line"], result["power"]),
                         ("Second", "Creature — Elf", "4"))
        reads.clear()
        other.zone = "hand"
        self.assertEqual(project(self.card, "full_text")["name"], "Maker")
        other.zone = "battlefield"
        other.zone_change_counter += 1
        self.assertEqual(project(self.card, "exchange_boxes")["oracle_text"], "Goblin")
        self.assertEqual(reads, [])
