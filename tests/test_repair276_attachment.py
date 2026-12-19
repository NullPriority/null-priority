import copy
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_attached_static_characteristics import card
from quorune.attachments import (
    AttachmentRelationError, attach_objects, attach_to_player, current_attached_player_seat,
)
from quorune.attachment_references import (
    AttachmentReferenceKind, AttachmentReferenceSpec, capture_source_attachment_snapshot,
    resolve_source_attachment,
)
from quorune.aura.runtime import (
    AuraEntryChoiceRequired, AuraEntryOutcome, SimpleEnchantSpec, prepare_aura_entry,
)
from quorune.effect_runtime.controlled_attachment_batch import commit_object_attachment_moves
from quorune.effect_runtime.zones_and_attachments import _attachment_target_is_legal
from quorune.model import PlayerState
from quorune.protection import ProtectionVerdict
from quorune.characteristic_evaluation import type_parts


class AttachmentRepairTests(unittest.TestCase):
    def setUp(self):
        self.source, self.other, self.old, self.new = map(card, ("source", "other", "old", "new"))
        self.cards = {c.object_id: c for c in (self.source, self.other, self.old, self.new)}
        self.players = {s: PlayerState(s, s) for s in "ABCD"}
        self.host = SimpleNamespace(state=SimpleNamespace(cards=self.cards, players=self.players))

    def test_conflicting_hosts_block_whole_batch(self):
        for source in (self.source, self.other):
            attach_objects(self.cards, source, self.old, source_timestamp=3)
        self.players["C"].attachments.append(self.other.object_id)
        before = copy.deepcopy((self.cards, self.players))
        with self.assertRaises(AttachmentRelationError):
            commit_object_attachment_moves(self.host, "A", self.new,
                ((self.source, "equipment"), (self.other, "aura")), "test")
        self.assertEqual(before, (self.cards, self.players))
        self.players["C"].attachments.clear()
        attach_objects(self.cards, self.other, self.new, source_timestamp=4, players=self.players)
        self.assertEqual(["source"], self.old.attachments)
        self.assertEqual(["other"], self.new.attachments)

    def test_wording_follows_live_relation(self):
        attach_objects(self.cards, self.source, self.old, source_timestamp=2)
        for relation in (AttachmentReferenceKind.EQUIPPED, AttachmentReferenceKind.ENCHANTED):
            spec = AttachmentReferenceSpec(relation, "creature")
            snapshot = capture_source_attachment_snapshot(self.cards, self.source, relation)
            def resolve():
                return resolve_source_attachment(self.cards, snapshot.to_dict(), spec,
                    source_object_id=self.source.object_id,
                    source_logical_object_id=self.source.logical_object_id)
            self.assertIs(resolve(), self.old)
            self.old.phased_out = True
            self.assertIsNone(resolve())
            self.old.phased_out = False
            stale = copy.deepcopy(self.source)
            from quorune.attachments import attached_object_identity
            self.assertIsNone(attached_object_identity(self.cards, stale))
        attach_to_player(self.cards, self.players, self.source, "D", source_timestamp=4)
        self.assertEqual("D", current_attached_player_seat(self.source, self.players))
        self.players["D"].in_game = False
        self.assertIsNone(current_attached_player_seat(self.source, self.players))

    def test_artifact_recipient_and_control(self):
        self.host._type_parts = type_parts
        lines = {}
        self.host._effective_card_data = lambda c: {"type_line": lines[c.ref]}
        self.new.controller = "B"
        for kind, recipient, invalid in (("equipment", "Creature", "Land"),
                                         ("fortification", "Land", "Creature")):
            def allowed():
                return _attachment_target_is_legal(self.host, self.source, self.new, attachment_kind=kind)
            lines["source"] = "Artifact \u2014 " + kind.title()
            lines["new"] = recipient
            with patch("quorune.target_protection_engine_adapter.protection_verdict_for_ref",
                       return_value=ProtectionVerdict.ALLOWED):
                self.assertTrue(allowed())
                attach_objects(self.cards, self.source, self.new, source_timestamp=3)
                self.new.controller = "C"
                self.assertTrue(allowed())
                self.assertEqual(("A", "new"), (self.source.controller, self.source.attached_to))
                lines["new"] = invalid
                self.assertFalse(allowed())
                lines["new"] = recipient
                self.source.phased_out = True
                self.assertFalse(allowed())
                self.source.phased_out = False

    def test_explicit_missing_host_never_reprompts(self):
        def plan(ref):
            return prepare_aura_entry(self.host, self.source, spec=SimpleEnchantSpec("creature"),
                controller="A", target_ref=ref, resolving_as_spell=False)
        with patch("quorune.aura.runtime.legal_aura_target_refs", return_value=("old", "new")):
            self.source.zone = "graveyard"
            with self.assertRaises(AuraEntryChoiceRequired):
                plan(None)
            self.assertEqual(AuraEntryOutcome.REMAIN_IN_ZONE, plan("missing").outcome)
            self.assertEqual(AuraEntryOutcome.ENTER_ATTACHED, plan("new").outcome)
            self.source.zone = "stack"
            self.assertEqual(AuraEntryOutcome.MOVE_TO_GRAVEYARD, plan("missing").outcome)
