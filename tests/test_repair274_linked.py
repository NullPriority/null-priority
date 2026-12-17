import unittest
from types import SimpleNamespace as NS

from quorune.model import CardInstance, StackItem
from quorune.errors import GameRuleError
from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.linked_ability_exile_state import (
    record_linked_ability_exile, current_linked_ability_exile, public_linked_exile_refs,
)
from quorune.rules.linked_loyalty_emblem_play import (
    EMBLEM_FIELD, EXILE_FIELD, LinkedLoyaltyExileReceipt, emblem_source_fields,
    current_linked_emblem_play_source,
)
from quorune.paid_entry_copy_model import PAID_ENTRY_COPY_FIELD as PAID
from quorune.rules.noted_mana import NOTED_MANA_ANNOTATION, current_noted_mana_type
from quorune.zone_object_state import mark_resolving_cast_facts, reset_card_after_zone_change


class Links(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("id", "ref", "oracle", "Fixture", "A", "A", "exile")
        self.source = Identity("writer", "writer:1")
        self.state = NS(cards={"id": self.card})
        self.host = NS(state=self.state)

    def test_repair274_linked_Links_pair(self):
        arrival = ExiledObjectIdentity("id", "ref", self.card.logical_object_id)
        record_linked_ability_exile(self.host, source=self.source, ability_pair="self", objects=(arrival,))
        for pair, result in (("self", (arrival,)), ("sibling", ())):
            self.assertEqual(result, current_linked_ability_exile(
                self.host, source=self.source, ability_pair=pair))
        self.state.cards = {"other": self.card}
        self.assertEqual([], list(public_linked_exile_refs(self.source, self.state.cards, lambda _: True)))
        with self.assertRaises(GameRuleError):
            current_linked_ability_exile(self.host, source=self.source, ability_pair="self")

    def test_repair274_linked_Links_emblem(self):
        emblem = CardInstance("e", "er", "oracle", "Emblem", "A", "A", "command", object_kind="emblem")
        emblem.annotations[EMBLEM_FIELD] = emblem_source_fields(self.source, "A")
        self.state.cards["e"] = emblem
        command = ["e"]
        self.state.players = {"A": NS(in_game=True, zones={"command": command})}
        self.card.annotations[EXILE_FIELD] = LinkedLoyaltyExileReceipt(
            self.source, Identity("id", self.card.logical_object_id)).to_dict()
        self.assertEqual(self.source, current_linked_emblem_play_source(self.state, "A", self.card))
        command.append("e")
        self.assertIsNone(current_linked_emblem_play_source(self.state, "A", self.card))
        command.pop()
        emblem.annotations[EMBLEM_FIELD] = emblem_source_fields(Identity("writer", "writer:2"), "A")
        self.assertIsNone(current_linked_emblem_play_source(self.state, "A", self.card))

    def test_note(self):
        self.card.zone = "battlefield"
        self.card.annotations[NOTED_MANA_ANNOTATION] = {
            "logical_object_id": self.card.logical_object_id, "mana_type": "G"}
        self.assertEqual("G", current_noted_mana_type(self.card))
        self.card.zone = "stack"
        reset_card_after_zone_change(self.card, destination="battlefield", stack_to_battlefield=True)
        self.assertNotIn(NOTED_MANA_ANNOTATION, self.card.annotations)

    def test_repair274_linked_Links_payment(self):
        self.card.zone = "stack"
        fact = dict(schema_version=1, keyword="squad", instance_id="first", count=2)
        item = StackItem("s", "r", "spell", "A", "Fixture", card_object_id="other",
                         x_value=7, context={PAID: fact})
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(self.card, item)
        self.assertFalse(self.card.annotations)
        item.card_object_id = "id"
        mark_resolving_cast_facts(self.card, item)
        mark_resolving_cast_facts(self.card, item)
        item.context[PAID] = dict(fact, count=7)
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(self.card, item)
        self.assertEqual(fact, self.card.annotations[PAID])
