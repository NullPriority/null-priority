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
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.noncombat_damage_impulse import CAPABILITY
from scripts.build_test_database import build_fixture_database


class VirtueOfCourageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "virtue-of-courage.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "virtue-of-courage-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Virtue of Courage", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_virtue_exiles_the_exact_committed_noncombat_amount_on_acceptance(self):
        for mode in ("accept", "decline", "foreign", "combat"):
            with self.subTest(mode=mode):
                game = self.session(12042701)
                virtue = self.add(game.engine, "Virtue of Courage // Embereth Blaze")
                caster = "B" if mode == "foreign" else "A"
                shock = self.add(game.engine, "Shock", seat=caster, zone="hand")
                if caster == "B":
                    self.add(game.engine, "Mountain", seat="B", ref="virtue-foreign-mana")
                creature = self.add(game.engine, "Grizzly Bears", ref="virtue-combat-creature")
                creature.acquired_control_turn_count = -1
                self.assert_closed(game, virtue)
                self.prepare(game, mana={"R": 1, "C": 1, "G": 1})
                third = self.add(game.engine, "Grizzly Bears", zone="library", ref="virtue-third")
                second = self.add(game.engine, "Grizzly Bears", zone="library", ref="virtue-second")
                first = self.add(game.engine, "Grizzly Bears", zone="library", ref="virtue-first")
                self.checkpoint(game)
                if mode == "combat":
                    self.attack(game, [(creature, "C")])
                    self.until(game, lambda s: s.state.players["C"].life == 38)
                else:
                    self.cast_for(game, caster, shock, ["C"], reserve={"C": 1, "G": 1} if caster == "A" else None)
                    self.resolve_top(game)
                eligible = mode in {"accept", "decline"}
                self.assertEqual(int(eligible), self.trigger_count(game, virtue))
                if eligible:
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    self.assertNotIn(first.ref, json.dumps(game.packet("pilot:B", full=True)))
                    game = self.replay(game, load=True)
                    command = {"action_id": "choose", "choice": "apply" if mode == "accept" else "decline"}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                expected = "exile" if mode == "accept" else "library"
                self.assertEqual((expected, expected, "library"),
                                 tuple(game.state.cards[c.object_id].zone for c in (first, second, third)))
                if mode == "accept":
                    card = game.state.cards[first.object_id]
                    self.cast_for(game, "A", card)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
                self.replay(game, load=True)

    def test_virtue_requires_the_original_damage_and_impulse_capability(self):
        record = self.db.by_oracle_id("af6438b9-3fde-45c9-af69-dff686c1e0de")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] != CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_virtue_native_condition_match_mutation_is_detected(self):
        test = type(self)("test_virtue_requires_the_original_damage_and_impulse_capability")
        with patch("_quorune_rules_native.matches_noncombat_opponent_damage_impulse", return_value=False):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
