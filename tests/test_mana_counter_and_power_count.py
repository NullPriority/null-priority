"""CR 605.3b, 122.6. Immediate mana with source counters or a live count."""

from dataclasses import replace
from unittest.mock import patch
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.fixed_mana_results import FIXED_MANA_PRESSURE_COUNTER_CAPABILITY as PRESSURE
from quorune.oracle_ir import compile_oracle_card
from test_controller_creature_keyword_absence import register_card
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ManaCounterAndPowerCountTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "restricted.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/mana-counter-and-power-count-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Restricted", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def activate(self, game, source, bundle):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [a for a in actions if a["id"].startswith(f"activate:{source.ref}:") and a.get("mana_ability")]
        command = {"action_id": action["id"], "mana_output": bundle}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)

    def test_pressure_mana_uses_source_replacement_and_replays(self):
        game = self.session(605312)
        barrel = self.add(game.engine, "Exploding Barrel")
        self.add(game.engine, "Doubling Season")
        private = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand")
        self.assert_closed(game, barrel)
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.activate(game, barrel, {"U": 1})
        self.assertEqual({"pressure": 2}, game.state.cards[barrel.object_id].counters)
        self.assertEqual(1, game.state.players["A"].mana_pool["U"])
        for principal in ("pilot:A", "pilot:B", "spectator"):
            self.assertNotIn(private.ref, str(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_pressure_mana_requires_its_exact_output_and_capability(self):
        card = self.db.lookup("Exploding Barrel", fuzzy=False)
        args = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if PRESSURE in p.capability_dependencies)
        deps = tuple(cap for cap in program.capability_dependencies if cap != PRESSURE)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            changed, capability_registry=self.registry, profile="commander_review")["strict"])
        for old, new in (("one mana of any color", "{U}"), ("a pressure counter", "two pressure counters")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new, 1))
            self.assertNotEqual("exact", compile_oracle_card(changed, **args).status)
        with patch("quorune.fixed_mana_abilities.native.native_mana_counter_result_parts", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **args).status)

    def test_power_count_includes_source_and_ignores_opponents_and_small_creatures(self):
        game = self.session(605313)
        source = self.add(game.engine, "Leafkin Avenger")
        source.acquired_control_turn_count = -1
        self.add(game.engine, "Colossal Dreadmaw")
        self.add(game.engine, "Colossal Dreadmaw", seat="B", ref="opposing-large")
        self.add(game.engine, "Grizzly Bears")
        self.assert_closed(game, source)
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.activate(game, source, {"G": 2})
        self.assertEqual(2, game.state.players["A"].mana_pool["G"])
        self.replay(game, load=True)
        from quorune.native_rules import native

        for changed in ("creature with power 4 or greater opponents control",
                        "creature with power 04 or greater you control",
                        "creature with power 4 or greater you control this turn"):
            self.assertIsNone(native.native_mana_power_count(changed))
