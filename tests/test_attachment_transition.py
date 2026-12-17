import copy
import unittest

import test_fixed_attachment_actions as fixed
from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict
from quorune.attachments import (
    AttachmentRelationError, attach_objects, attach_to_player, clear_object_attachment_relations,
    detach_object, player_attachment_target_id,
)
from quorune.model import PlayerState
from test_attached_static_characteristics import card


class AttachmentTransitionTests(unittest.TestCase):
    def test_player_to_object_refresh_and_exit_are_reciprocal(self):
        aura, host, other = map(card, ("aura", "host", "other"))
        cards = {entry.object_id: entry for entry in (aura, host, other)}
        players = {seat: PlayerState(seat, seat) for seat in "ABCD"}
        first = attach_to_player(cards, players, aura, "C", source_timestamp=5)
        self.assertTrue(first.changed)
        self.assertEqual(player_attachment_target_id("C"), first.target_id)
        repeated = attach_to_player(cards, players, aura, "C", source_timestamp=6)
        self.assertFalse(repeated.changed)
        self.assertEqual((5, ["aura"]), (aura.zone_timestamp, players["C"].attachments))
        players["D"].in_game = False
        with self.assertRaises(AttachmentRelationError):
            attach_to_player(cards, players, aura, "D", source_timestamp=7)
        self.assertEqual((5, ["aura"]), (aura.zone_timestamp, players["C"].attachments))
        moved = attach_objects(cards, aura, host, source_timestamp=8, players=players)
        self.assertEqual(first.target_id, moved.previous_target_id)
        self.assertEqual((8, [], ["aura"]), (aura.zone_timestamp, players["C"].attachments, host.attachments))
        self.assertEqual((), clear_object_attachment_relations(cards, other, players=players))
        self.assertEqual("host", aura.attached_to)
        transition, = clear_object_attachment_relations(cards, host, players=players)
        self.assertEqual(("host", None, True), (transition.previous_target_id, transition.target_id, transition.changed))
        self.assertEqual((), clear_object_attachment_relations(cards, host, players=players))
        self.assertFalse(detach_object(cards, aura, players=players).changed)
        attach_to_player(cards, players, aura, "A", source_timestamp=9)
        departed, = clear_object_attachment_relations(cards, aura, players=players)
        self.assertEqual(player_attachment_target_id("A"), departed.previous_target_id)
        self.assertEqual([], players["A"].attachments)

    def test_an_absent_host_only_ends_bestow_upon_return(self):
        host, aura = map(card, ("host", "aura"))
        cards = {entry.object_id: entry for entry in (host, aura)}
        attach_objects(cards, aura, host, source_timestamp=4)
        aura.annotations["bestowed"] = True
        aura.phased_out = True
        clear_object_attachment_relations(cards, host)
        self.assertIsNone(aura.attached_to)
        self.assertTrue(aura.annotations["bestowed"])
        aura.phased_out = False
        self.assertFalse(detach_object(cards, aura).changed)
        self.assertNotIn("bestowed", aura.annotations)
        self.assertEqual(4, aura.zone_timestamp)

    def test_malformed_later_link_preserves_all_earlier_links(self):
        host, aura, equipment = map(card, ("host", "aura", "equipment"))
        cards = {entry.object_id: entry for entry in (host, aura, equipment)}
        attach_objects(cards, aura, host, source_timestamp=2)
        aura.annotations["bestowed"] = True
        attach_objects(cards, equipment, host, source_timestamp=3)
        host.attachments.append(equipment.object_id)
        before = copy.deepcopy(cards)
        with self.assertRaises(AttachmentRelationError):
            clear_object_attachment_relations(cards, host)
        self.assertEqual(before, cards)


class AttachmentEffectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixed.FixedAttachmentActionRuntimeTests.setUpClass()
        cls.addClassCleanup(fixed.FixedAttachmentActionRuntimeTests.tearDownClass)

    def test_aura_and_nonattachment_rejection_preserve_previous_relation(self):
        fixture = fixed.FixedAttachmentActionRuntimeTests()
        game = fixture.session(7013091, players=4)
        engine = game.engine
        aura = fixture.add_card(engine, seat="A", name="Exclusive Moving Aura Fixture",
                                ref="blue-aura", zone="battlefield")
        first, protected = [
            engine._resolve_object("A", engine.create_token(
                seat, name="Creature " + seat, characteristics={
                    "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
                })[0])
            for seat in ("B", "C")
        ]
        protected.annotations["copy_overrides"] = {
            "keywords": ["Protection"],
            "ability_fragments": [ability_fragment_to_dict(ProtectionSpec(ProtectionQualityKind.COLOR, "U"))],
        }
        engine.apply_effect({"op": "attach", "source": aura.ref, "target": first.ref,
                             "attachment_kind": "aura"}, actor="A")
        self.assertEqual(first.object_id, aura.attached_to)
        stamp = aura.zone_timestamp
        engine.apply_effect({"op": "attach", "source": aura.ref, "target": protected.ref,
                             "attachment_kind": "aura"}, actor="A")
        engine.apply_effect({"op": "attach", "source": first.ref, "target": protected.ref}, actor="B")
        self.assertEqual((first.object_id, stamp), (aura.attached_to, aura.zone_timestamp))
        self.assertIsNone(first.attached_to)
        self.assertEqual([aura.object_id], first.attachments)
        self.assertEqual([], protected.attachments)

    def test_equipment_timestamp_and_fortification_recipient(self):
        game = fixed.FixedAttachmentActionRuntimeTests().session(7013092, players=4)
        engine = game.engine

        def token(name, line):
            ref, = engine.create_token("A", name=name, characteristics={
                "type_line": line, "power": "2", "toughness": "2",
            })
            return engine._resolve_object("A", ref)

        def move(source, target):
            engine.apply_effect({"op": "attach", "source": source.ref, "target": target.ref}, actor="A")

        first = token("First", "Token Creature — Bear")
        second = token("Second", "Token Creature — Bear")
        equipment = token("Gear", "Token Artifact — Equipment")
        move(equipment, first)
        stamp = equipment.zone_timestamp
        move(equipment, first)
        self.assertEqual(stamp, equipment.zone_timestamp)
        move(equipment, second)
        self.assertGreater(equipment.zone_timestamp, stamp)
        self.assertEqual([], first.attachments)
        self.assertEqual([equipment.object_id], second.attachments)
        fort = token("Fort", "Token Artifact — Fortification")
        land = token("Home", "Token Land")
        move(fort, land)
        self.assertEqual(land.object_id, fort.attached_to)
        stamp = fort.zone_timestamp
        move(fort, first)
        self.assertEqual((land.object_id, stamp), (fort.attached_to, fort.zone_timestamp))
