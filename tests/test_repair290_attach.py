import unittest

from quorune.attachment_information import pin_attachment_information_departures
from quorune.attachment_references import (
    ATTACHMENT_INFORMATION_VERSION, AttachmentReferenceKind, AttachmentReferenceSpec,
    capture_source_attachment_snapshot,
)
from quorune.model import StackItem
from quorune.semantic_runtime.values import resolve_semantic_value
from tests import test_closure273_added_aura_effects as fixtures


class AttachmentRoutes(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.AttachmentResolutionTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        fixture.setUp()
        self.game = fixture.engine
        self.token = fixture.token
        self.move = fixture.move

    def test_semantic_host(self):
        gear = self.token("Glove", "Artifact — Equipment")
        body = self.token("Bear", "Creature — Bear", "C")
        self.move(gear, body.ref, "equipment")
        state = self.game.state
        spec = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "creature", 2)
        snapshot = capture_source_attachment_snapshot(state.cards, gear, spec.relation)
        item = StackItem("test", "S1", "activated_ability", "A", "Read",
                         source_object_id=gear.object_id, context={
                             "source_logical_object_id": gear.logical_object_id,
                             "source_attachment_snapshot": snapshot.to_dict(),
                             ATTACHMENT_INFORMATION_VERSION: 1,
                         })
        state.stack.append(item)
        self.assertEqual(body.ref, resolve_semantic_value(self.game, spec.to_dict(), item))
        state.players["D"].attachments.append(gear.object_id)
        self.assertIsNone(resolve_semantic_value(self.game, spec.to_dict(), item))
        pin_attachment_information_departures(self.game, (gear,))
        self.assertIsNone(item.context["source_attachment_snapshot"]["attached_object"])
        state.players["D"].attachments.remove(gear.object_id)
        pin_attachment_information_departures(self.game, (gear,))
        self.assertEqual(snapshot.to_dict(), item.context["source_attachment_snapshot"])

    def test_combined_land(self):
        gear = self.token("Tower", "Artifact — Fortification Equipment")
        grove = self.token("Grove", "Land Creature — Forest Dryad", "B")
        self.move(gear, grove.ref, "fortification")
        self.game._stabilize()
        self.assertEqual(grove.object_id, gear.attached_to)
        stamp = gear.zone_timestamp
        for kind, line in (("equipment", "Creature — Bear"), ("fortification", "Land")):
            self.move(gear, self.token("Other", line).ref, kind)
            self.assertEqual((grove.object_id, stamp), (gear.attached_to, gear.zone_timestamp))
        grove.annotations["copy_overrides"] = {"type_line": "Creature — Dryad"}
        self.game._stabilize()
        self.assertIsNone(self.game.state.cards[gear.object_id].attached_to)


class FaceRoutes(unittest.TestCase):
    def test_repair290_attach_FaceRoutes_flip(self):
        from tests import test_aura_targeting_entry as aura_cases
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        case = aura_cases.AuraTargetingEntryEngineTests()
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        session, aura, target, records = case.fixture()
        engine = session.engine
        engine.move_card(aura.object_id, "battlefield", controller="A", log=False)
        with records:
            self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(aura))
            effect = dict(op="turn_face_up", schema_version=3, card=aura.ref,
                          aura_attachment_ref=target.ref)
            for actor, choice in (("B", target.ref), ("A", aura.ref)):
                with self.assertRaises(GameRuleError):
                    engine.apply_effect(dict(effect, aura_attachment_ref=choice), actor=actor)
                self.assertTrue(engine.state.cards[aura.object_id].face_down)
                self.assertNotIn(aura.object_id, engine.state.cards[target.object_id].attachments)
            engine.apply_effect(effect, actor="A")
            self.assertEqual(target.object_id, engine.state.cards[aura.object_id].attached_to)
            self.assertEqual(1, engine.state.cards[target.object_id].attachments.count(aura.object_id))
