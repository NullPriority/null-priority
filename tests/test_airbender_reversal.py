"""The original choose-one spell preserves two separate creature target roles."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.airbend import MODAL_CONTROLLED_CREATURE_CAPABILITY, current_airbend_cast_permission
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AirbenderReversalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "airbender-reversal.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "airbender-reversal-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Airbender's Reversal", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def cast_mode(self, session, seat, spell, mode, target, wrong_target):
        self.priority(session, seat)
        command = {"action_id": "cast:" + spell.ref, "modes": [mode], "targets": [target.ref], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        wrong = session.act("pilot:" + seat, {**command, "targets": [wrong_target.ref]})
        self.assertFalse(wrong.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def test_reversal_airbends_only_the_selected_controlled_creature_and_its_owner_recasts(self):
        session = self.session(70165031)
        spell = self.add(session.engine, "Airbender's Reversal", zone="hand")
        borrow = self.add(session.engine, "Act of Treason", zone="hand")
        creature = self.add(session.engine, "Grizzly Bears", seat="B", ref="reversal-owned-by-b")
        wrong = self.add(session.engine, "Grizzly Bears", seat="C", ref="reversal-wrong-controller")
        for i in range(2):
            self.add(session.engine, "Generic Bound Plains", seat="B", ref=f"reversal-exile-payment-{i}")
        self.assert_closed(session, spell)
        self.prepare(session, mana={"C": 3, "R": 1, "W": 1})
        self.checkpoint(session)
        self.cast_for(session, "A", borrow, [creature.ref], reserve={"C": 1, "W": 1})
        self.resolve_top(session)
        self.assertEqual("A", session.state.cards[creature.object_id].controller)
        self.cast_mode(session, "A", spell, "mode_2", creature, wrong)
        session = self.replay(session, load=True)
        self.resolve_top(session)
        exiled = session.state.cards[creature.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertEqual("battlefield", session.state.cards[wrong.object_id].zone)
        self.assertIsNone(current_airbend_cast_permission(exiled, "A"))
        permission = current_airbend_cast_permission(exiled, "B")
        self.assertIsNotNone(permission)
        self.assertEqual(exiled.logical_object_id, permission.logical_object_id)
        self.until(session, lambda game: (game.state.active_player, game.state.phase) == ("B", "precombat_main")
                   and game.state.pending_decision is not None and game.state.pending_decision.kind == "priority")
        self.priority(session, "B")
        result = session.act("pilot:B", {"action_id": "cast:" + exiled.ref, "cost_option": "airbend", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(session)
        self.assertEqual("battlefield", session.state.cards[creature.object_id].zone)
        self.replay(session, load=True)

    def test_reversal_destroy_mode_requires_a_live_attacking_creature(self):
        session = self.session(70165032)
        spell = self.add(session.engine, "Airbender's Reversal", seat="B", zone="hand")
        creature = self.add(session.engine, "Grizzly Bears", ref="reversal-attacker")
        creature.acquired_control_turn_count = -1
        wrong = self.add(session.engine, "Grizzly Bears", ref="reversal-reserve")
        for i in range(2):
            self.add(session.engine, "Generic Bound Plains", seat="B", ref=f"reversal-cast-payment-{i}")
        self.assert_closed(session, spell)
        self.prepare(session)
        self.checkpoint(session)
        self.attack(session, [(creature, "B")])
        self.cast_mode(session, "B", spell, "mode_1", creature, wrong)
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[creature.object_id].zone)
        self.assertIsNone(current_airbend_cast_permission(session.state.cards[creature.object_id], "A"))
        self.assertEqual("battlefield", session.state.cards[wrong.object_id].zone)
        self.replay(session, load=True)

    def test_reversal_requires_the_modal_airbend_capability(self):
        original = self.db.by_oracle_id("64e3791b-de99-4eed-af49-cbec218c28aa")
        options = {"capability_profile": "commander_review"}
        ir = compile_oracle_card(original, capability_registry=self.registry, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != MODAL_CONTROLLED_CREATURE_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(original, capability_registry=withheld, **options)
        self.assertNotEqual("exact", result.status)

    def test_reversal_missing_exile_permission_is_detected(self):
        test = type(self)("test_reversal_airbends_only_the_selected_controlled_creature_and_its_owner_recasts")
        with patch("quorune.zone_object_state.mark_airbend_exile_permission", return_value=None):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
