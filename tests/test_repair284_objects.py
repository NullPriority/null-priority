import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.attachments import attachment_target_ref, player_attachment_target_id
from quorune.aura import runtime
from quorune.model import CardInstance
from quorune.rules.influence import influence_at_turn_start


class Objects(unittest.TestCase):
    def setUp(self):
        self.source, self.near, self.far = (
            CardInstance(k, k, k, k, seat, seat, "battlefield")
            for k, seat in (("source", "A"), ("near", "B"), ("far", "C"))
        )
        self.cards = {x.object_id: x for x in (self.source, self.near, self.far)}
        self.players = {s: NS(seat=s, in_game=True, attachments=[]) for s in "ABCD"}

    def test_unique_host(self):
        def read():
            return attachment_target_ref(self.cards, self.players, self.source)
        self.source.attached_to = "near"
        self.near.attachments.append("source")
        self.assertEqual(read(), "near")
        self.far.attachments.append("source")
        self.assertIsNone(read())
        self.far.attachments.clear()
        self.players["B"].attachments.append("source")
        self.assertIsNone(read())
        self.source.attached_to = player_attachment_target_id("B")
        self.assertIsNone(read())
        self.near.attachments.clear()
        self.assertEqual(read(), "B")
        self.players["C"].attachments.append("source")
        self.assertIsNone(read())

    def test_entry_range(self):
        self.source.zone = "hand"
        state = NS(cards=self.cards, players=self.players,
                   influence_snapshot=influence_at_turn_start(tuple("ABCD"), 1))
        host = NS(state=state)
        refs = ("C", "near", "B", "far")
        def offered():
            with patch.object(runtime, "legal_aura_target_refs", return_value=refs):
                with self.assertRaises(runtime.AuraEntryChoiceRequired) as caught:
                    runtime.prepare_aura_entry(
                        host, self.source, spec=runtime.SimpleEnchantSpec("creature"),
                        controller="A", target_ref=None, resolving_as_spell=False,
                    )
                return caught.exception.plan.legal_target_refs
        self.assertEqual(offered(), ("near", "B"))
        self.assertEqual(offered(), ("near", "B"))
        self.far.battle_protector = "D"
        self.assertEqual(offered(), ("near", "B", "far"))
        state.influence_snapshot = None
        self.assertEqual(offered(), refs)
        self.assertIsNone(self.source.attached_to)
