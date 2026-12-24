import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from quorune.ability_fragments import ability_fragment_to_dict
from quorune.attachments import attach_objects, current_protection_attachment
from quorune.characteristic_evaluation import type_parts
from quorune.model import CardInstance
from quorune.protection import ProtectionVerdict
from quorune.rules.attachment_actions import artifact_attachment_is_legal
from quorune.target_protection import (
    TargetProtectionError, TargetProtectionSnapshot, TargetProtectionVerdict, target_protection_verdict,
)
from quorune.umbra_armor import current_umbra_armor_protections
from quorune.umbra_armor_model import UmbraArmorSpec


class Attachments(unittest.TestCase):
    def setUp(self):
        self.cards = {key: CardInstance(key, key, key, "Example", seat, seat, "battlefield")
                      for key, seat in (("source", "B"), ("target", "D"))}
        self.source, self.target = self.cards.values()
        self.data = {}
        self.host = SimpleNamespace(state=SimpleNamespace(cards=self.cards), _type_parts=type_parts,
                                    _effective_card_data=lambda card: self.data.get(card.object_id, {}))

    @patch("quorune.target_protection_engine_adapter.protection_verdict_for_ref",
           return_value=ProtectionVerdict.ALLOWED)
    def test_artifact_roles(self, verdict):
        self.data["source"] = {"type_line": "Artifact — Equipment Fortification"}
        for line, valid in (("Land Creature", True), ("Land", False), ("Creature", False)):
            self.data["target"] = {"type_line": line}
            for kind, role in (("equipment", "creature"), ("fortification", "land")):
                self.assertEqual(valid, artifact_attachment_is_legal(
                    self.host, self.source, self.target, kind=kind, recipient_type=role))
        self.assertIsNone(self.source.attached_to)

    def test_reverse_edge(self):
        attach_objects(self.cards, self.source, self.target, source_timestamp=8)
        self.data["source"] = dict(type_line="Enchantment — Aura",
                                   ability_fragments=[ability_fragment_to_dict(UmbraArmorSpec())])
        self.assertEqual(1, len(current_umbra_armor_protections(self.host)))
        self.assertIsNotNone(current_protection_attachment(self.cards, self.source, self.target))
        self.assertIsNone(current_protection_attachment(self.cards, self.source, replace(self.target)))
        self.target.attachments.clear()
        self.assertEqual((), current_umbra_armor_protections(self.host))

    def test_bypass(self):
        facts = TargetProtectionSnapshot("A", "D", target_keywords=frozenset({"hexproof from red"}),
                                         hexproof_bypass_controllers=frozenset({"A"}))
        self.assertEqual(TargetProtectionVerdict.ALLOWED, target_protection_verdict(facts))
        for seat in ("B", "C"):
            self.assertEqual(TargetProtectionVerdict.HEXPROOF,
                             target_protection_verdict(replace(facts, acting_controller=seat)))
        with self.assertRaises(TargetProtectionError):
            replace(facts, target_keywords=frozenset({"hexproof from unknown"}))
