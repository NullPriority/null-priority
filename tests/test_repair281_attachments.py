from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import test_repair279_attachment as prior
import test_attached_static_characteristics as static
from quorune.attachments import (
    AttachmentRelationError, attach_objects, attach_to_player, validate_departure_attachments,
)
from quorune.aura import runtime
from quorune.aura.decisions import _prior_attachment_pins
from quorune.effect_runtime.linked_zone_movement import commit_resolved_zone_movement
from quorune.enchant_spec import SimpleEnchantSpec
from quorune.errors import GameRuleError
from quorune.protection import ProtectionVerdict
from quorune.rules.attachment_actions import artifact_attachment_is_legal
from quorune.rules.trigger_condition_values import _source_attachment_condition_actual


class AttachmentTests(TestCase):
    setUp = prior.AttachmentTests.setUp

    def test_effect_choice_presence(self):
        self.source.zone = "exile"
        self.lines["s"] = "Enchantment — Aura"

        def move(_key, destination, **kwargs):
            return runtime.prepare_aura_entry(
                self.host, self.source, spec=SimpleEnchantSpec("permanent"), controller="A",
                target_ref=kwargs["aura_target_ref"], resolving_as_spell=False,
            ).outcome.value

        self.host.move_card = move

        def apply(effect):
            return commit_resolved_zone_movement(
                self.host, self.source, effect, destination="battlefield", reason="test", transition_kind=None,
            )

        with patch.object(runtime, "_protection_allows_attachment", return_value=True):
            with self.assertRaises(runtime.AuraEntryChoiceRequired):
                apply({})
            self.assertEqual("remain_in_zone", apply({"_aura_target_ref": None}))
            self.assertEqual("enter_attached", apply({"_aura_target_ref": "T1"}))
            with self.assertRaises(GameRuleError):
                apply({"_aura_target_ref": 1})
            self.source.zone = "stack"
            self.assertEqual("move_to_graveyard", apply({"_aura_target_ref": None}))

    def test_batch_incarnations(self):
        choices = {"_aura_target_refs": {"s": "T1"}}
        pins = _prior_attachment_pins(self.host, choices)
        self.assertEqual(pins, _prior_attachment_pins(self.host, choices))
        self.target.zone_change_counter += 1
        self.assertNotEqual(pins, _prior_attachment_pins(self.host, choices))
        self.target.zone_change_counter -= 1
        self.source.zone_change_counter += 1
        self.assertNotEqual(pins, _prior_attachment_pins(self.host, choices))
        with self.assertRaises(runtime.AuraRuleError):
            _prior_attachment_pins(self.host, {"_aura_target_refs": {"s": None}})

    def test_projected_source(self):
        self.source.face_down = True
        self.lines["s"] = "Creature"

        def plan(line):
            return runtime.prepare_aura_entry(
                self.host, self.source, spec=SimpleEnchantSpec("permanent"), controller="A",
                target_ref="T1", resolving_as_spell=False, prospective_type_line=line,
            )
        with patch.object(runtime, "_protection_allows_attachment", return_value=True):
            legal = plan("Enchantment — Aura")
            self.assertEqual("enter_attached", legal.outcome.value)
            for prefix in ("Battle", "Creature"):
                self.assertEqual("remain_in_zone", plan(prefix + " Enchantment — Aura").outcome.value)
            self.source.zone_change_counter += 1
            with self.assertRaisesRegex(runtime.AuraRuleError, "identity"):
                runtime.commit_aura_entry_attachment(self.host, self.source, legal)
        with patch.object(runtime, "_protection_allows_attachment", return_value=False):
            self.assertEqual("remain_in_zone", plan("Enchantment — Aura").outcome.value)
        self.assertIsNone(self.source.attached_to)
        self.assertTrue(self.source.face_down)

    def test_repair281_attachments_AttachmentTests_artifact_roles(self):
        def legal(kind, recipient):
            return artifact_attachment_is_legal(
                self.host, self.source, self.target, kind=kind, recipient_type=recipient,
            )
        with patch("quorune.target_protection_engine_adapter.protection_verdict_for_ref",
                   return_value=ProtectionVerdict.ALLOWED):
            self.lines["s"] = "Artifact Creature — Equipment"
            self.assertFalse(legal("equipment", "creature"))
            self.host._activated_abilities = lambda _: [NS(reconfigure=True)]
            self.assertTrue(legal("equipment", "creature"))
            self.lines["s"] = "Artifact — Fortification"
            self.assertFalse(legal("fortification", "land"))
            self.lines["t"] = "Land Creature"
            self.assertTrue(legal("fortification", "land"))
            for prefix in ("Creature", "Battle"):
                self.lines["s"] = prefix + " Artifact — Fortification"
                self.assertFalse(legal("fortification", "land"))

    def test_non_aura_trigger_and_departure(self):
        def read(field):
            return _source_attachment_condition_actual(self.host, field, {}, self.source)
        attach_objects(self.cards, self.source, self.target, source_timestamp=4)
        self.assertEqual("T1", read("source_attachment_target_ref"))
        self.assertEqual((self.source,), validate_departure_attachments(self.cards, self.target))
        self.target.attachments.clear()
        self.assertIsNone(read("source_attachment_target_ref"))
        with self.assertRaises(AttachmentRelationError):
            validate_departure_attachments(self.cards, self.source)
        self.assertEqual("t", self.source.attached_to)
        self.target.attachments.append("s")
        players = self.host.state.players
        players["B"] = NS(in_game=True, attachments=[])
        attach_to_player(self.cards, players, self.source, "B", source_timestamp=5)
        self.assertIsNone(read("source_attachment_target_ref"))
        self.assertEqual("B", read("source_attached_player"))
        players["B"].in_game = False
        self.assertIsNone(read("source_attached_player"))


class ControlTests(TestCase):
    @classmethod
    def setUpClass(cls):
        static.AttachedStaticEngineTests.setUpClass()
        cls.addClassCleanup(static.AttachedStaticEngineTests.tearDownClass)

    def test_equip_control_window(self):
        fixture = static.AttachedStaticEngineTests()
        engine = fixture.session(6131181).engine
        gear, old, new = [fixture.find(engine, "A", name) for name in (
            "Lightning Greaves", "Mishra, Eminent One", "Goblin Engineer",
        )]
        fixture.put_on_battlefield(engine, gear, old, new)
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"

        def activate(target):
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = "A"
            engine._activate("A", {"source": gear.ref, "ability": "ab2", "targets": [target.ref]})

        activate(old)
        fixture.resolve_top(engine)
        self.assertEqual(old.object_id, gear.attached_to)
        engine.change_control(old.object_id, "B", reason="after resolution")
        self.assertEqual("A", gear.controller)
        self.assertEqual(old.object_id, gear.attached_to)
        activate(new)
        engine.change_control(new.object_id, "B", reason="before resolution")
        fixture.resolve_top(engine)
        self.assertEqual(old.object_id, gear.attached_to)
        self.assertNotIn(gear.object_id, new.attachments)


class GrantedTests(TestCase):
    @classmethod
    def setUpClass(cls):
        static.AttachedQuotedAbilityRuntimeTests.setUpClass()
        cls.addClassCleanup(static.AttachedQuotedAbilityRuntimeTests.tearDownClass)

    def test_independent_activation(self):
        fixture = static.AttachedQuotedAbilityRuntimeTests()
        engine = fixture.session(6131182).engine
        gear = fixture.add_fixture(engine, name="Attached Grant Mill Equipment Fixture", ref="gear")
        body = fixture.creature(engine, ref="borrower", seat="B")
        other = fixture.creature(engine, ref="other")
        attach_objects(engine.state.cards, gear, body, source_timestamp=engine._next_zone_timestamp())
        for seat in ("A", "B"):
            engine.state.players[seat].mana_pool["C"] = 3

        def activate(actor, card, key, target):
            ability = next(a for a in engine._activated_abilities(card) if a.builtin_semantic_key == key)
            engine.state.priority_player = actor
            engine._activate(actor, {"source": card.ref, "ability": ability.ability_id, "targets": [target]})

        mill = "fixture-attached-grant-mill-equipment:ability:granted:front:n1"
        with self.assertRaises(GameRuleError):
            activate("A", body, mill, "A")
        with self.assertRaises(GameRuleError):
            activate("B", gear, "builtin:equip", body.ref)
        self.assertFalse(body.tapped)
        self.assertFalse(engine.state.stack)
        activate("B", body, mill, "A")
        fixture.resolve_top(engine)
        self.assertTrue(body.tapped)
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        activate("A", gear, "builtin:equip", other.ref)
        fixture.resolve_top(engine)
        self.assertEqual(other.object_id, gear.attached_to)
        self.assertFalse(any(a.builtin_semantic_key == mill for a in engine._activated_abilities(body)))
