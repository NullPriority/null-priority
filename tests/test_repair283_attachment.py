import unittest

import test_aura_targeting_entry as entry
from quorune.attachments import (
    AttachmentRelationError, attach_to_player, attachment_target_ref,
)
from quorune.aura.runtime import AuraRuleError
from quorune.effect_runtime.controlled_attachment_batch import _eligible_attachments


class AttachmentIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = entry.AuraTargetingEntryEngineTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.cards = fixture()

    def test_reciprocal(self):
        for subtype, line in (("equipment", "Creature"), ("fortification", "Land")):
            engine = self.cards.make_session().engine
            def token(name, types):
                ref, = engine.create_token("A", name=name, characteristics={
                    "type_line": "Token " + types, "power": "2", "toughness": "2"})
                return engine._resolve_object("A", ref)
            source = token("Bridge", "Artifact — " + subtype.title())
            target = token("Grove", line)
            engine.apply_effect({"op": "attach", "source": source.ref, "target": target.ref}, actor="A")
            def legal():
                return engine._attachment_is_legal(source, subtypes={subtype})
            self.assertTrue(legal())
            target.attachments.remove(source.object_id)
            self.assertFalse(legal())
            self.assertEqual(source.attached_to, target.object_id)

    def test_repair283_attachment_AttachmentIdentity_player(self):
        session, aura, _, records = self.cards.fixture(restriction="player")
        engine = session.engine
        with records:
            aura.zone = "battlefield"
            cards, players = engine.state.cards, engine.state.players
            attach_to_player(cards, players, aura, "B", source_timestamp=123)
            self.assertEqual(attachment_target_ref(cards, players, aura), "B")
            swapped = dict(players, A=players["B"], B=players["A"])
            self.assertIsNone(attachment_target_ref(cards, swapped, aura))
            with self.assertRaises(AttachmentRelationError):
                attach_to_player(cards, swapped, aura, "A", source_timestamp=456)
            self.assertEqual(attachment_target_ref(cards, players, aura), "B")
            self.assertEqual(aura.zone_timestamp, 123)

    def test_repair283_attachment_AttachmentIdentity_batch(self):
        session, aura, target, records = self.cards.fixture()
        with records:
            engine = session.engine
            self.assertIs(_eligible_attachments(engine, "A", target.ref)[0], target)
            aura.ref = target.ref
            with self.assertRaises(AuraRuleError):
                _eligible_attachments(engine, "A", target.ref)
