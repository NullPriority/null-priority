import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.extra_combat_model import MODIFIED_ATTACK_EXTRA_COMBAT_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AkkiBattleSquadTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "akki-battle-squad.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "akki-battle-squad-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Akki Battle Squad", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_akki_untaps_all_controlled_modified_creatures_once_this_turn(self):
        for modified in (False, True):
            with self.subTest(modified=modified):
                game = self.session(50810722 + modified)
                akki = self.add(game.engine, "Akki Battle Squad")
                attacker = self.add(game.engine, "Grizzly Bears", ref="akki-attacker")
                reserve = self.add(game.engine, "Grizzly Bears", ref="akki-modified-reserve")
                plain = self.add(game.engine, "Grizzly Bears", ref="akki-plain-reserve")
                foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="akki-foreign-modified")
                attacker.acquired_control_turn_count = -1
                if modified:
                    attacker.counters["+1/+1"] = 1
                reserve.counters["+1/+1"] = 1
                foreign.counters["+1/+1"] = 1
                for card in (reserve, plain, foreign):
                    card.tapped = True
                self.assert_closed(game, akki)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(attacker, "B")])
                self.assertEqual(int(modified), self.trigger_count(game, akki))
                if not modified:
                    self.assertTrue(game.state.cards[reserve.object_id].tapped)
                    continue
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual((False, False, True, True), tuple(
                    game.state.cards[c.object_id].tapped for c in (attacker, reserve, plain, foreign)
                ))
                self.assertEqual(1, game.state.extra_combat_phases)
                turn = game.state.turn_sequence
                self.attack(game, [(game.state.cards[attacker.object_id], "B")])
                self.assertEqual(turn, game.state.turn_sequence)
                self.assertEqual(2, game.state.turn_history.combat_phases_begun)
                self.assertEqual(0, self.trigger_count(game, akki))
                self.replay(game, load=True)

    def test_akki_requires_the_exact_limited_attack_combat_capability(self):
        source = self.db.by_oracle_id("5bd81d2f-46a1-4536-92e7-28c7e1892735")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(source, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != MODIFIED_ATTACK_EXTRA_COMBAT_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(source, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_akki_removing_the_modified_creature_untap_is_detected(self):
        test = type(self)("test_akki_untaps_all_controlled_modified_creatures_once_this_turn")
        with patch("quorune.semantic_runtime.extra_combat.resolve_public_tap_state_set"):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
