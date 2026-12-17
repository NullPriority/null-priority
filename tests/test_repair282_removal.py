from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict
from quorune.attachments import attachment_target_ref, player_attachment_target_id
from quorune.aura.runtime import AuraRuleError, SimpleEnchantSpec, legal_aura_target_refs
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.destruction_replacement_options import DestructionReplacementSubject, destruction_replacement_options
from quorune.model import CardInstance, PlayerState
from quorune.regeneration import RegenerationSource
from quorune.target_protection import (
    TargetProtectionError, TargetProtectionSnapshot, TargetProtectionVerdict, target_protection_verdict,
)
from quorune.umbra_armor import current_umbra_armor_protections, UmbraArmorSpec


class RemovalTests(unittest.TestCase):
    def setUp(self):
        self.a = CardInstance("a", "A", "id1", "First", "p", "p", "battlefield")
        self.b = CardInstance("b", "B", "id2", "Second", "q", "q", "battlefield")
        self.state = SimpleNamespace(cards={"a": self.a, "b": self.b}, players={})
        self.source = {"type_line": "Enchantment — Aura"}
        self.target = {"type_line": "Creature"}
        self.host = SimpleNamespace(
            state=self.state, _effective_card_data=lambda card: self.source if card is self.a else self.target,
            _target_candidate_rows=lambda *_: [{"card": c, "ref": c.ref} for c in (self.a, self.b)],
            _target_row_matches=lambda *args, **kwargs: True,
        )

    def legal(self, **kwargs):
        return legal_aura_target_refs(self.host, self.a, SimpleEnchantSpec("creature"),
                                      controller="p", as_target=False, **kwargs)

    def test_unique(self):
        self.assertEqual(("B",), self.legal())
        self.state.players["B"] = PlayerState("B", "Seat")
        with self.assertRaises(AuraRuleError):
            self.legal()
        self.assertIsNone(self.a.attached_to)

    def test_repair282_removal_RemovalTests_projection(self):
        spec = ProtectionSpec(ProtectionQualityKind.CARD_TYPE, "enchantment")
        self.target.update(keywords=["Protection"], ability_fragments=[ability_fragment_to_dict(spec)])
        self.source["type_line"] = "Artifact"
        self.assertEqual((), self.legal(prospective_type_line="Enchantment — Aura"))
        self.target.clear()
        self.assertEqual(("B",), self.legal(prospective_type_line="Enchantment — Aura"))
        self.assertEqual("Artifact", self.source["type_line"])

    def test_repair282_removal_RemovalTests_retention(self):
        spec = ProtectionSpec(ProtectionQualityKind.CARD_TYPE, "enchantment", 3,
                              exempt_aura_incarnation=self.a.logical_object_id)
        self.target.update(keywords=["Protection"], ability_fragments=[ability_fragment_to_dict(spec)])
        self.a.attached_to = "b"
        self.assertEqual((), self.legal())
        self.b.attachments.append("a")
        self.assertEqual(("B",), self.legal())
        self.target["ability_fragments"].append(ability_fragment_to_dict(
            ProtectionSpec(ProtectionQualityKind.CARD_TYPE, "enchantment")))
        self.assertEqual((), self.legal())

    def test_seat(self):
        self.a.attached_to = player_attachment_target_id("q")
        player = PlayerState("q", "Seat")
        player.attachments.append("a")
        def read():
            return attachment_target_ref(self.state.cards, {"q": player}, self.a)
        self.assertEqual("q", read())
        player.seat = "r"
        self.assertIsNone(read())

    def test_armor(self):
        self.a.attached_to = "b"
        self.b.attachments.append("a")
        self.source["ability_fragments"] = [ability_fragment_to_dict(UmbraArmorSpec())]
        self.assertEqual(1, len(current_umbra_armor_protections(self.host)))
        self.state.cards["alias"] = self.a
        self.assertEqual(1, len(current_umbra_armor_protections(self.host)))
        del self.state.cards["a"]
        self.assertEqual((), current_umbra_armor_protections(self.host))

    def test_repair282_removal_RemovalTests_grants(self):
        target = ContinuousObjectIdentity("b", "b@1")
        grant = RegenerationSource(ContinuousObjectIdentity("a", "a@1"), target)
        other = RegenerationSource(ContinuousObjectIdentity("c", "c@1"), target)
        def options(*providers, prohibited=False):
            subject = DestructionReplacementSubject("b", "B", "b@1", "q", "q",
                shield_counters=1, regeneration_shields=1, regeneration_sources=providers)
            return tuple(effect.effect_id for effect in destruction_replacement_options(
                (subject,), (), batch_id="batch", apnap_order=("p", "q"), cause="effect",
                regeneration_prohibited=prohibited).effects)
        self.assertEqual(options(grant, other), options(other, grant))
        self.assertEqual(4, len(options(grant, other)))
        for ids in (options(grant, prohibited=True), options(grant, replace(other, prohibits=True))):
            self.assertEqual(1, len(ids))
            self.assertTrue(ids[0].endswith(":shield"))
        with self.assertRaises(ValueError):
            options(grant, RegenerationSource(ContinuousObjectIdentity("a", "a@2"), target, True))

    def test_repair282_removal_RemovalTests_bypass(self):
        state = TargetProtectionSnapshot("p", "q", target_keywords=frozenset({"hexproof from red"}),
                                         hexproof_bypass_controllers=frozenset({"p"}))
        self.assertEqual(TargetProtectionVerdict.ALLOWED, target_protection_verdict(state))
        self.assertEqual(TargetProtectionVerdict.HEXPROOF,
                         target_protection_verdict(replace(state, acting_controller="r")))
        with self.assertRaises(TargetProtectionError):
            replace(state, protected_controller="p ")
