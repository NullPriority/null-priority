"""Attachment restrictions across entry, movement and stabilization."""
import unittest
from unittest.mock import patch

import test_aura_targeting_entry as entry
import test_priced_equip as prices
from quorune.aura.runtime import AuraEntryChoiceRequired, AuraEntryOutcome, prepare_aura_entry
from quorune.attachment_references import (
    AttachmentReferenceKind, AttachmentReferenceSpec,
    capture_source_attachment_snapshot, resolve_source_attachment,
)


class AttachmentRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = entry.AuraTargetingEntryEngineTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.cards = fixture()

    def test_entry_intersection(self):
        session, aura, target, records = self.cards.fixture()
        engine = session.engine
        engine.move_card(aura.object_id, "exile", log=False)
        with records:
            spec = engine._compiled_enchant_spec(aura)
            def plan(ref):
                return prepare_aura_entry(engine, aura, controller="A", spec=spec,
                                          target_ref=ref, resolving_as_spell=False)
            self.assertEqual(plan(target.ref).outcome, AuraEntryOutcome.ENTER_ATTACHED)
            with self.assertRaises(AuraEntryChoiceRequired):
                plan(None)
            self.assertEqual(plan("").outcome, AuraEntryOutcome.REMAIN_IN_ZONE)
            original = engine._effective_card_data
            def data(card, **options):
                if card is aura:
                    return dict(original(card, **options), type_line="Artifact Enchantment — Aura Fortification")
                if card is target:
                    return dict(original(card, **options), type_line="Creature — Human")
                return original(card, **options)
            with patch.object(engine, "_effective_card_data", side_effect=data):
                self.assertEqual(plan(target.ref).outcome, AuraEntryOutcome.REMAIN_IN_ZONE)
            self.assertEqual(aura.zone, "exile")
            self.assertNotIn(aura.object_id, target.attachments)

    def test_player_entry(self):
        session, aura, _, records = self.cards.fixture(restriction="player")
        engine = session.engine
        with records:
            spec = engine._compiled_enchant_spec(aura)
            def plan():
                return prepare_aura_entry(engine, aura, controller="A", spec=spec,
                                          target_ref="B", resolving_as_spell=False)
            self.assertEqual(plan().outcome, AuraEntryOutcome.ENTER_ATTACHED)
            original = engine._effective_card_data
            for line in ("Artifact Enchantment — Aura Equipment", "Battle Enchantment — Aura",
                         "Enchantment Creature — Aura"):
                def data(card, **options):
                    return dict(original(card, **options), type_line=line) if card is aura else original(card, **options)
                with patch.object(engine, "_effective_card_data", side_effect=data):
                    self.assertEqual(plan().outcome, AuraEntryOutcome.REMAIN_IN_ZONE, line)

    def test_dual_retention(self):
        engine = self.cards.make_session().engine
        def token(seat, name, line):
            ref, = engine.create_token(seat, name=name, characteristics={
                "type_line": line, "power": "2", "toughness": "2"})
            return engine._resolve_object("A", ref)
        gear = token("A", "Bridge", "Token Artifact — Equipment Fortification")
        body = token("B", "Grove", "Token Land Creature — Forest Dryad")
        engine.apply_effect({"op": "attach", "source": gear.ref, "target": body.ref}, actor="A")
        self.assertEqual(gear.attached_to, body.object_id)
        cards = engine.state.cards
        relation = AttachmentReferenceKind.ENCHANTED
        snap = capture_source_attachment_snapshot(cards, gear, relation).to_dict()
        def resolve():
            return resolve_source_attachment(cards, snap, AttachmentReferenceSpec(relation, "creature"),
                source_object_id=gear.object_id, source_logical_object_id=gear.logical_object_id)
        self.assertIs(resolve(), body)
        self.assertTrue(engine._attachment_is_legal(gear, subtypes={"equipment", "fortification"}))
        original = engine._effective_card_data
        def data(card, **options):
            return dict(original(card, **options), type_line="Creature — Dryad") if card is body else original(card, **options)
        with patch.object(engine, "_effective_card_data", side_effect=data):
            self.assertFalse(engine._attachment_is_legal(gear, subtypes={"equipment", "fortification"}))
            engine._stabilize()
        self.assertIsNone(gear.attached_to)
        self.assertNotIn(gear.object_id, body.attachments)
        self.assertIsNone(resolve())


class EquipRules(unittest.TestCase):
    def test_control_at_resolution(self):
        fixture = prices.PricedEquipNativeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        runtime = fixture()
        previous = []
        def before(s, source, body):
            previous.append(runtime.add(s.engine, "Grizzly Bears", seat="B", ref="previous-bears"))
            s.engine.apply_effect({"op": "attach", "source": source.ref,
                                   "target": previous[0].ref}, actor="A")
        s, source, body, _ = runtime.scene("Transmogrant's Crown", before=before)
        ability, _ = runtime.equip_offer(s, source)
        runtime.equip(s, source, body, option=ability.mana_cost_options[0])
        s.engine.change_control(body.object_id, "B", reason="response")
        runtime.resolve(s)
        live = s.state.cards[source.object_id]
        self.assertEqual(live.controller, "A")
        self.assertEqual(live.attached_to, previous[0].object_id)
        self.assertIn(live.object_id, s.state.cards[previous[0].object_id].attachments)
        self.assertNotIn(live.object_id, s.state.cards[body.object_id].attachments)
