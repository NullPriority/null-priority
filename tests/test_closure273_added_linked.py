import unittest
from types import SimpleNamespace as NS

from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    current_exile_groups, linked_exile_snapshot, record_linked_ability_exile,
)
from quorune.linked_exile_return import owner_front_return_entries, resolve_linked_exile_return
from quorune.linked_exile_return_model import ExiledObjectIdentity, LinkedExileReturnSpec
from quorune.model import CardInstance


class LinkedTests(unittest.TestCase):
    def setUp(self):
        self.cards = {k: CardInstance(k, k.upper(), "model-" + k, k, seat, seat, "exile")
                      for k, seat in (("b", "B"), ("a", "C"), ("c", "D"))}
        self.host = NS(state=NS(cards=self.cards), active_seats=("A", "B", "C", "D"))
        self.source = ContinuousObjectIdentity("source", "source:0")
        self.ids = {k: ExiledObjectIdentity(k, c.ref, c.logical_object_id) for k, c in self.cards.items()}
        record_linked_ability_exile(self.host, source=self.source, ability_pair="pair",
                                    objects=(self.ids["b"], self.ids["a"]))

    def snapshot(self, source=None):
        return linked_exile_snapshot(self.host, source=source or self.source, ability_pair="pair")

    def test_multiple_answers(self):
        group = self.snapshot()
        self.assertEqual(6, group.variable(lambda row: {"A": 2, "B": 4}[row.ref]))
        self.assertEqual(("A", "B"), group.each(lambda row: row.ref))
        self.assertEqual(self.ids["b"], group.choose(self.ids["b"], controller="C", actor="C"))
        for key, actor in (("c", "C"), ("a", "B")):
            with self.assertRaises(GameRuleError):
                group.choose(self.ids[key], controller="C", actor=actor)
        self.cards["a"].zone_change_counter += 2
        self.assertEqual((self.ids["b"],), self.snapshot().objects)
        self.assertEqual(4, self.snapshot().variable(lambda row: 4))

    def test_separate_groups(self):
        other = ContinuousObjectIdentity("other", "other:0")
        record_linked_ability_exile(self.host, source=other, ability_pair="pair", objects=(self.ids["c"],))
        self.assertEqual((self.ids["c"],), self.snapshot(other).objects)
        self.assertEqual((self.ids["a"], self.ids["b"]), self.snapshot().objects)
        self.assertEqual((self.ids["a"],), current_exile_groups(self.host)[self.ids["a"]])
        self.cards["a"].zone = "hand"
        self.assertNotIn(self.ids["a"], current_exile_groups(self.host))
        self.assertEqual((self.ids["c"],), self.snapshot(other).objects)

    def test_front(self):
        card = self.cards["a"]
        card.active_face = "Back"
        self.host.card_record = lambda _: NS(layout="transform", faces=[
            {"name": name, "type_line": "Creature"} for name in ("Front", "Back")])
        self.assertEqual(((card,), {"a": "Front"}), owner_front_return_entries(self.host, (card,)))
        self.assertEqual("Back", card.active_face)

    def test_stack_boundary(self):
        card = self.cards["a"]
        card.zone = "battlefield"
        original = card.logical_object_id
        card.zone_change_counter += 2
        for kind in ("activated_ability", "spell"):
            item = NS(ref="stack", source_object_id="a", kind=kind, controller="A",
                      context={"source_logical_object_id": original})
            self.host.state.stack = [item]
            runtime = dict(stack_ref="stack", object_id="a", logical_object_id=card.logical_object_id)
            effect = dict(op="linked_exile_return", phase="exile", binding_id="blink:test",
                          spec=LinkedExileReturnSpec(timing="source_departure", schema_version=2).to_dict(),
                          cards=["B"], _runtime_source=runtime)
            def resolve():
                return resolve_linked_exile_return(self.host, effect, actor="A", operation=effect["op"], reason="test")

            with self.assertRaises(GameRuleError):
                resolve()
            self.assertNotIn("linked_exile_returns", item.context)
            runtime["logical_object_id"] = original
            self.assertEqual([], resolve())
            self.assertEqual([], item.context["linked_exile_returns"]["blink:test"]["objects"])
