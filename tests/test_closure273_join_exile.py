import unittest
from quorune.carddb import CardRecord
from quorune.linked_exile_activation_model import (
    LINKED_ACTIVATION_BINDING, descriptor_binding, self_descriptor_binding,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


class PrintedLinks(unittest.TestCase):
    trigger = ("Whenever this creature enters or attacks, exile up to one target card "
               "from a graveyard and create a Food token.")
    food = "Foods you control have all activated abilities of all creature cards exiled with this creature."
    local = "This creature has all activated abilities of all creature cards exiled with it."

    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, *lines, layout="normal"):
        faces = () if layout == "normal" else tuple(
            dict(name=name, type_line="Creature", oracle_text=text, mana_cost="", power="3", toughness="4")
            for name, text in zip(("Keeper", "Watcher"), lines)
        )
        record = CardRecord(
            oracle_id="5f1ecdfb-d5dc-49d2-a763-3138118f2362", name="Keeper",
            mana_cost="{3}{B}", mana_value=4, type_line="Creature",
            oracle_text="" if faces else "\n".join(lines), power="3", toughness="4", loyalty=None, defense=None,
            colors=("B",), color_identity=("B",), keywords=(), produced_mana=(), layout=layout,
            released_at="2024-08-02", legalities={}, faces=faces, raw={},
        )
        card = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        return tuple(node for face in card.faces for node in face.nodes)

    def test_fanout(self):
        lines = (self.trigger, self.food, self.food, self.local, self.local)
        writer, first, second, own, other = self.compile(*lines)
        binding = writer.effects[0][LINKED_ACTIVATION_BINDING]
        for reader in (first, second):
            self.assertEqual(binding, descriptor_binding(reader.handlers[0]))
        for reader in (own, other):
            self.assertEqual(binding, self_descriptor_binding(reader.handlers[0]))
        self.assertEqual(binding, self.compile(*lines)[0].effects[0][LINKED_ACTIVATION_BINDING])
        self.assertNotEqual(binding, self.compile(*lines[:-1])[0].effects[0][LINKED_ACTIVATION_BINDING])
        for node in self.compile(self.trigger, *lines):
            self.assertFalse(any(LINKED_ACTIVATION_BINDING in effect for effect in node.effects))

    def test_nested(self):
        inner = f'This creature has "{self.local}"'
        writer, food, reader = self.compile(self.trigger, self.food, inner)
        pair = writer.effects[0][LINKED_ACTIVATION_BINDING]
        self.assertEqual(pair, self_descriptor_binding(reader.handlers[0]))
        self.assertEqual(pair, descriptor_binding(food.handlers[0]))
        self.assertNotEqual(pair, self.compile(self.trigger, self.food, self.local)[0].effects[0][LINKED_ACTIVATION_BINDING])
        foreign = f'Another creature has "{self.local}"'
        writer, food, sibling = self.compile(self.trigger, self.food, foreign)
        self.assertEqual(writer.effects[0][LINKED_ACTIVATION_BINDING], descriptor_binding(food.handlers[0]))
        self.assertFalse(sibling.exact)

    def test_faces(self):
        front, back = self.compile(self.trigger, self.food, layout="transform")
        self.assertEqual(front.effects[0][LINKED_ACTIVATION_BINDING], descriptor_binding(back.handlers[0]))
        front, back = self.compile(self.trigger, self.food, layout="modal_dfc")
        self.assertNotIn(LINKED_ACTIVATION_BINDING, front.effects[0])
        self.assertFalse(back.exact)
