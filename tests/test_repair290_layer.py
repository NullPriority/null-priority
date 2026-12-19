import unittest
from types import SimpleNamespace
from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from quorune.continuous_effects import CharacteristicState, ContinuousObjectIdentity, evaluate_continuous_effects
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from tests.test_object_domains import card
from tests.test_repair284_layer import edit, transfer


class Reads(unittest.TestCase):
    def test_repair290_layer_Reads_transfer(self):
        host = CharacteristicEvaluationHostMixin()
        left, right = (card(k, "battlefield") for k in "ab")
        a, b = (ContinuousObjectIdentity(c.object_id, c.logical_object_id) for c in (left, right))
        host.state = SimpleNamespace(cards={"a": left, "b": right})
        host._effective_card_evaluation = lambda obj, **kw: dict(
            name=obj.object_id, type_line="Creature", oracle_text="red" if obj is right else "green",
        )
        query = ObjectQuerySpec(types_all=("creature",), state_predicate=PermanentStatePredicateSpec(modified=True))
        change = edit("paint", 1, "red", "blue", applies=query)
        for mode in ("exchange_boxes", "full_text"):
            move = transfer("move", 2, a, b, mode)
            for count, hidden, expected in ((1, False, "blue"), (0, False, "red"),
                                            (1, True, "green"), (1, False, "blue")):
                right.face_down = hidden
                right.counters = {"+1/+1": count} if count else {}
                state = CharacteristicState("Left", text="green", executable_text="green")
                evaluate_continuous_effects(state, [move, change], context=dict(
                    a.to_dict(), text_subject_reader=host._visible_text_subjects,
                ))
                self.assertEqual((state.text, state.executable_text), (expected, expected))

    def test_repair290_layer_Reads_title(self):
        line = "Create a Goblin creature token named King’s Goblin, the Red."
        state = CharacteristicState("Maker", text=line, executable_text=line, subtypes={"Goblin"})
        state.text += "\nGoblin spells"
        evaluate_continuous_effects(state, [edit("kind", 1, "Goblin", "Elf")], context={"token": True})
        self.assertEqual(state.executable_text, line.replace("Goblin creature", "Elf creature"))
        self.assertEqual(state.text, state.executable_text + "\nGoblin spells")
        self.assertEqual(state.subtypes, {"Elf"})

    def test_repair290_layer_Reads_color(self):
        from unittest.mock import patch
        from quorune.continuous_effects import ContinuousEffect, ContinuousOperation, Layer

        host = CharacteristicEvaluationHostMixin()
        obj = card("a", "command")
        host.state = SimpleNamespace(active_player="A", _draft_colors=(object(),))
        host.card_db = object()
        base = dict(name="Maker", type_line="Creature", colors=[], power=2, toughness=2)
        paint = ContinuousEffect("red", "source", Layer.COLOR, "5", 1,
                                 (ContinuousOperation("set_colors", ["R"]),))
        read = host._apply_layered_characteristic_annotations
        with patch("quorune.designated_construction.registered_color", return_value="W"):
            self.assertEqual(read(obj, base, maximum_layer=Layer.TYPE)["colors"], [])
            self.assertEqual(read(obj, base)["colors"], ["W"])
            self.assertEqual(read(obj, base, runtime_effects=[paint])["colors"], ["R"])
            self.assertEqual(read(obj, base)["colors"], ["W"])
            self.assertEqual(base["colors"], [])
