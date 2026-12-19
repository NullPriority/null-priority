from types import SimpleNamespace
from unittest import TestCase

from quorune.attachments import (
    attach_objects, attach_to_player, attachment_target_ref, attached_object_identity,
)
from quorune.aura.runtime import aura_resolution_move_kwargs
from quorune.copied_token_aura_entry import CopiedAuraTokenSelection
from quorune.enchant_spec import SimpleEnchantSpec, enchant_spec_to_dict
from quorune.model import CardInstance
from quorune.rules.attachment_actions import artifact_attachment_is_legal
from quorune.token_creation import TokenCreationError, _preflight_aura_token_specs


class AttachmentRepair(TestCase):
    def setUp(self):
        self.source = CardInstance("s", "S", "s", "Tool", "A", "A", "battlefield")
        self.target = CardInstance("t", "T", "t", "Host", "B", "B", "battlefield")
        self.cards = {"s": self.source, "t": self.target}

    def test_non_aura_references(self):
        player = SimpleNamespace(attachments=[], in_game=True)
        players = {"C": player}
        attach_objects(self.cards, self.source, self.target, source_timestamp=4)
        self.assertEqual(attached_object_identity(self.cards, self.source).object_id, "t")
        self.assertEqual(self.target.controller, "B")
        self.assertEqual(self.source.controller, "A")
        self.target.zone = "graveyard"
        self.assertIsNone(attached_object_identity(self.cards, self.source))
        self.assertEqual(attachment_target_ref(self.cards, players, self.source), "T")
        attach_to_player(self.cards, players, self.source, "C", source_timestamp=5)
        self.assertEqual(self.target.attachments, [])
        self.assertEqual(attachment_target_ref(self.cards, players, self.source), "C")
        player.in_game = False
        self.assertIsNone(attachment_target_ref(self.cards, players, self.source))

    def test_stack_single_ref(self):
        context = {"aura_spell": True, "aura_enchant_spec": enchant_spec_to_dict(SimpleEnchantSpec("creature"))}
        for targets, expected in [(["T"], "T"), (["T", "S"], None), ([None], None), ([1], None)]:
            result = aura_resolution_move_kwargs(SimpleNamespace(context=context, targets=targets))
            self.assertEqual(result["aura_target_ref"], expected)
            self.assertTrue(result["resolving_as_aura_spell"])

    def test_duplicate_slot(self):
        choice = CopiedAuraTokenSelection((0, 0), "A", None)
        self.assertEqual(_preflight_aura_token_specs(None, "A", [], copied_aura_selections=[]), ())
        with self.assertRaisesRegex(TokenCreationError, "Duplicate"):
            _preflight_aura_token_specs(None, "A", [], copied_aura_selections=[choice, choice])

    def test_dual_artifact_restrictions(self):
        for kind, recipient in [("equipment", "creature"), ("fortification", "land")]:
            for extra in [set(), {"battle"}, {"creature"}]:
                host = SimpleNamespace(
                    state=SimpleNamespace(cards=self.cards),
                    _effective_card_data=lambda card: {"type_line": card.ref},
                    _type_parts=lambda line: ({"artifact"} | extra, {kind, "aura"}, set())
                    if line == "S" else ({recipient}, set(), set()),
                    _compiled_enchant_spec=lambda card: None,
                )
                self.assertFalse(artifact_attachment_is_legal(
                    host, self.source, self.target, kind=kind, recipient_type=recipient,
                ))
                self.assertIsNone(self.source.attached_to)
                self.assertEqual(self.target.attachments, [])
