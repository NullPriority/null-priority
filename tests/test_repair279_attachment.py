"""Regression checks for current hosts, entry recipients and simultaneous moves."""
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quorune.attachments import attach_objects, attachment_target_ref, detach_object
from quorune.aura import runtime
from quorune.characteristic_evaluation import type_parts
from quorune.effect_runtime import controlled_attachment_batch as batch
from quorune.enchant_spec import SimpleEnchantSpec
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.protection import ProtectionVerdict
from quorune.rules.controlled_attachment_batch import attachment_set_choice
from quorune.rules.name_stickers import NAME_STICKER_SHEETS, PLACEMENTS, NameSticker, NameStickerPlacement
from quorune.token_creation import _commit_equipment_token_attachment, _planned_aura_identity


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.source = CardInstance("s", "S1", "oracle", "Source", "A", "A", "battlefield")
        self.target = CardInstance("t", "T1", "other", "Body", "B", "B", "battlefield")
        self.cards = {"s": self.source, "t": self.target}
        self.lines = {"s": "Artifact — Equipment", "t": "Creature"}
        self.host = NS(state=NS(cards=self.cards, players={}, timestamp_sequence=8),
                       active_seats=("A", "B"), _type_parts=type_parts,
                       _effective_card_data=lambda card: {"type_line": self.lines[card.object_id]},
                       _activated_abilities=lambda card: (), _next_zone_timestamp=lambda: 8,
                       _log=lambda *args, **kwargs: None,
                       _target_candidate_rows=lambda *_: [{"card": self.target, "ref": "T1"}],
                       _target_row_matches=lambda *args, **kwargs: True)

    def test_current_reference(self):
        attach_objects(self.cards, self.source, self.target, source_timestamp=3)
        read = lambda card: attachment_target_ref(self.cards, {}, card)
        self.assertEqual(read(self.source), "T1")
        from copy import copy
        self.assertIsNone(read(copy(self.source)))
        self.target.phased_out = True
        self.assertIsNone(read(self.source))
        self.target.phased_out = False
        detach_object(self.cards, self.source)
        self.assertIsNone(read(self.source))

    def test_recipients(self):
        with patch("quorune.target_protection_engine_adapter.protection_verdict_for_ref",
                   return_value=ProtectionVerdict.ALLOWED):
            self.source.is_token = True
            identity = ("t", self.target.logical_object_id)
            apply = lambda key: _commit_equipment_token_attachment(self.host, self.source, key)
            apply(("missing", "gone"))
            apply(("t", "old"))
            self.lines["t"] = "Land"
            apply(identity)
            self.assertIsNone(self.source.attached_to)
            self.lines["t"] = "Creature"
            self.lines["s"] = "Artifact — Equipment Fortification"
            apply(identity)
            self.assertIsNone(self.source.attached_to)
            self.lines["t"] = "Land Creature"
            apply(identity)
            self.assertEqual(self.source.attached_to, "t")
            self.assertEqual(self.target.attachments, ["s"])
            self.assertEqual((self.source.controller, self.target.controller), ("A", "B"))

    def test_batch_pin(self):
        item = NS(controller="A", kind="triggered_ability", targets=["T1"], semantic_key="program",
                  context={"currently_resolving": True, "target_snapshots": {"T1": {
                      "object_id": "t", "zone_change_counter": 0, "category": "permanent"}}})
        self.host.semantics = {"program": NS(effects=[attachment_set_choice()])}
        self.host.semantic_program_is_current_trusted = lambda _: True
        with patch.object(batch, "controlled_attachment_set_runtime_dependencies", return_value=(batch.CAPABILITY,)):
            self.assertEqual(batch._retained_target(self.host, item, "A", expected_version=batch.VERSION), "T1")
            with self.assertRaisesRegex(GameRuleError, "version"):
                batch._retained_target(self.host, item, "A", expected_version=batch.SELF_VERSION)
            original = _planned_aura_identity(self.host, "T1")
            self.target.zone_change_counter += 1
            self.assertNotEqual(_planned_aura_identity(self.host, "T1"), original)
            with self.assertRaises(GameRuleError):
                batch._retained_target(self.host, item, "A")

    def test_repair279_attachment_AttachmentTests_entry(self):
        self.source.zone = "graveyard"
        self.lines["s"] = "Enchantment — Aura"
        def plan(line, ref="T1"):
            return runtime.prepare_aura_entry(self.host, self.source, spec=SimpleEnchantSpec("permanent"),
                                              controller="A", target_ref=ref, resolving_as_spell=False,
                                              prospective_type_line=line).outcome.value
        with patch.object(runtime, "_protection_allows_attachment", return_value=True):
            self.assertEqual(plan(self.lines["s"]), "enter_attached")
            for line in ("Enchantment Creature — Aura", "Battle Enchantment — Aura",
                         "Artifact Enchantment — Aura Fortification"):
                self.assertEqual(plan(line), "remain_in_zone")
            self.assertEqual(plan(self.lines["s"], "gone"), "remain_in_zone")
            self.source.zone = "stack"
            self.assertEqual(plan(self.lines["s"], "gone"), "move_to_graveyard")

    def test_no_implicit_face_up_authority(self):
        from quorune.effect_runtime.face_up import apply_targeted_face_up
        from quorune.face_up_effect_model import face_up_instruction
        self.source.face_down = True
        with self.assertRaises(GameRuleError):
            apply_targeted_face_up(self.host, dict(face_up_instruction("S1"), aura_target_ref="T1"),
                                   actor="A", operation="turn_face_up", reason="untrusted")
        self.assertTrue(self.source.face_down)
        self.assertIsNone(self.source.attached_to)

    def test_sticker_timestamp(self):
        sticker = NameSticker(next(iter(NAME_STICKER_SHEETS)), 0)
        self.source.annotations[PLACEMENTS] = [NameStickerPlacement(sticker, 0, 2).to_dict()]
        for _ in range(2):
            batch.commit_legal_object_attachment(self.host, "A", self.source, self.target, "equipment", "move")
            self.assertEqual(self.source.zone_timestamp, 8)
            self.assertEqual(self.source.annotations[PLACEMENTS][0]["timestamp"], 9)
            self.assertEqual(self.host.state.timestamp_sequence, 9)


from inherited_composition_fixture import InheritedNativeFixture
import test_priced_equip as priced


class CrownTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(priced.PricedEquipNativeTests.setUpClass.__func__)
    scene = priced.PricedEquipNativeTests.scene
    equip_offer = priced.PricedEquipNativeTests.equip_offer
    equip = priced.PricedEquipNativeTests.equip
    reject = priced.PricedEquipNativeTests.reject
    finish = priced.PricedEquipNativeTests.finish

    def test_control_timing(self):
        for before_resolution in (False, True):
            with self.subTest(before_resolution=before_resolution):
                session, source, body, _ = self.scene("Transmogrant's Crown", mana={"C": 2, "B": 1})
                ability, _ = self.equip_offer(session, source)
                option = next(o for o in ability.mana_cost_options if o.requirements["B"])
                self.equip(session, source, body, option=option)
                if before_resolution:
                    session.engine.change_control(body.object_id, "B", reason="Borrow before resolution")
                self.resolve(session)
                if not before_resolution:
                    session.engine.change_control(body.object_id, "B", reason="Borrow after equip")
                current = session.state.cards[source.object_id]
                bearer = session.state.cards[body.object_id]
                self.assertEqual((current.controller, bearer.controller), ("A", "B"))
                self.assertEqual(current.attached_to, None if before_resolution else body.object_id)
                self.assertEqual(bearer.attachments.count(current.object_id), int(not before_resolution))
