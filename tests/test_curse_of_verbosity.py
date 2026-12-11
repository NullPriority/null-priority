"""The Aura observes direct attacks and checks current attackers on resolution."""

from dataclasses import replace
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_to_player
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.attack_batches import ATTACHED_PLAYER_ATTACK_DRAW_CAPABILITY
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CurseOfVerbosityTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "curse-of-verbosity.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "curse-of-verbosity-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Verbosity", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def case(self, mode):
        session = self.session(694360)
        curse_owner = "A" if mode == "own_attack" else "C"
        aura = self.add(session.engine, "Curse of Verbosity", seat=curse_owner)
        attach_to_player(session.state.cards, session.state.players, aura, "B",
                         source_timestamp=aura.zone_timestamp)
        attacker = self.add(session.engine, "Grizzly Bears", ref="verbosity-attacker")
        other = self.add(session.engine, "Grizzly Bears", ref="verbosity-other-attacker")
        for creature in (attacker, other):
            creature.acquired_control_turn_count = -1
        second_recipient = "B"
        if mode == "removed":
            second_recipient = "D"
            away = self.add(session.engine, "Unsummon", seat="B", zone="hand")
            self.add(session.engine, "Island", seat="B", ref="verbosity-unsummon-land")
        if mode == "walker":
            walker = self.add(session.engine, "Jace Beleren", seat="B")
            walker.counters["loyalty"] = 3
            second_recipient = walker.ref
        self.assert_closed(session, aura)
        self.prepare(session)
        self.checkpoint(session)
        self.attack(session, [(attacker, "D" if mode == "walker" else "B"), (other, second_recipient)])
        self.assertEqual(0 if mode == "walker" else 1, self.trigger_count(session, aura))
        if mode == "walker":
            return
        if mode == "removed":
            self.cast_for(session, "B", away, [attacker.ref])
            self.resolve_top(session)
            self.assertEqual("hand", session.state.cards[attacker.object_id].zone)
        session = self.replay(session, load=True)

        def counts():
            return {seat: len(session.state.players[seat].zones["hand"]) for seat in "ABCD"}

        before = counts()
        self.resolve_top(session)
        after = counts()
        expected = {seat: 0 for seat in "ABCD"}
        expected[curse_owner] = 1
        if mode == "both_attackers_live":
            expected["A"] = 1
        self.assertEqual(expected, {seat: after[seat] - before[seat] for seat in "ABCD"})
        self.replay(session, load=True)

    def test_verbosity_draws_once_then_checks_current_attacker_and_replays(self):
        for mode in ("both_attackers_live", "own_attack", "removed", "walker"):
            with self.subTest(mode=mode):
                self.case(mode)

    def test_verbosity_requires_its_own_source_and_result_dependency(self):
        record = self.db.by_oracle_id("c6f76fa7-095e-4bfe-a38c-5c4531880880")
        options = {"capability_profile": "commander_review"}
        main = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", main.status, main.material_residuals)
        altered = replace(record, oracle_text=record.oracle_text.replace("does the same", "draws two cards"))
        changed = compile_oracle_card(altered, capability_registry=self.registry, **options)
        self.assertNotEqual("exact", changed.status)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != ATTACHED_PLAYER_ATTACK_DRAW_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_verbosity_current_attacker_mutant_is_killed(self):
        test = type(self)("test_verbosity_draws_once_then_checks_current_attacker_and_replays")
        with patch("quorune.rules.casting.public_conditions.current_creature_attacking_controller", return_value=False):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
