"""Original paid-mana versus mana-value counter and delayed-Wizard witnesses."""
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_cases
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.counter_paid_wizard import CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class PaidWizardCounterWitnesses(InheritedNativeFixture, unittest.TestCase):
    playing = untap_cases.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "paid-wizard-counter.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000904116", "name": "Lattice Inscription",
             "type_line": "Kindred Enchantment — Wizard"},
            {"oracle_id": "00000000-0000-4000-8000-000000905116", "name": "Lattice Scholar",
             "type_line": "Creature — Human Wizard", "power": "1", "toughness": "3"},
            {"oracle_id": "00000000-0000-4000-8000-000000906116", "name": "Lattice Formula",
             "type_line": "Instant", "mana_cost": "{3}", "cmc": 3, "oracle_text": "Draw a card."},
            {"oracle_id": "00000000-0000-4000-8000-000000907116", "name": "Lattice Discount",
             "type_line": "Enchantment", "oracle_text": "Instant and sorcery spells you cast cost {1} less to cast."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "paid-wizard-counter.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/stack-mana-value-counter-followups-cards.json",
                                ROOT / "tests/fixtures/mana-sculpt-original-card.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paid mana not mana value", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_reduced_spell_schedules_actual_paid_mana_then_replays(self):
        game = self.playing(904116)
        counter = self.add(game.engine, "Mana Sculpt", zone="hand")
        wizard = self.add(game.engine, "Lattice Inscription")
        reducer = self.add(game.engine, "Lattice Discount", seat="B")
        threat = self.add(game.engine, "Lattice Formula", seat="B", zone="hand")
        private = self.add(game.engine, "Lattice Formula", seat="D", zone="hand", ref="sculpt-private")
        for card in (counter, wizard, reducer, threat):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool["C"] = 2
        self.checkpoint(game)
        self.cast_for(game, "B", threat)
        stack_target = game.state.stack[-1]
        self.assertEqual(2, stack_target.mana_spent_counts.total_for(game.state.cards[threat.object_id]))
        self.cast_for(game, "A", counter, [stack_target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[threat.object_id].zone)
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.active_player == "A"
                   and current.state.phase == "postcombat_main" and bool(current.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].mana_pool.get("C", 0))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_failed_counter_still_schedules_if_wizard_exists_at_that_attempt(self):
        game = self.playing(905116)
        counter = self.add(game.engine, "Mana Sculpt", zone="hand")
        wizard = self.add(game.engine, "Lattice Scholar")
        threat = self.add(game.engine, "Volcanic Fallout", seat="B", zone="hand")
        for card in (counter, wizard, threat):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool["R"] = 3
        self.checkpoint(game)
        self.cast_for(game, "B", threat)
        self.cast_for(game, "A", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.active_player == "A"
                   and current.state.phase == "postcombat_main" and bool(current.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.players["A"].mana_pool.get("C", 0))
        self.replay(game, load=True)

    def test_counter_without_wizard_has_no_delayed_result(self):
        game = self.playing(906116)
        counter = self.add(game.engine, "Mana Sculpt", zone="hand")
        threat = self.add(game.engine, "Lattice Formula", seat="B", zone="hand")
        self.assert_closed(game, counter)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool["C"] = 3
        self.checkpoint(game)
        self.cast_for(game, "B", threat)
        self.cast_for(game, "A", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[threat.object_id].zone)
        self.assertFalse(any(trigger.active for trigger in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_mana_sculpt_countering_an_uncast_copy_schedules_zero(self):
        game = self.playing(906117)
        sculpt = self.add(game.engine, "Mana Sculpt", zone="hand")
        wizard = self.add(game.engine, "Lattice Scholar")
        original = self.add(game.engine, "Blue Sun's Zenith", seat="B", zone="hand")
        copier = self.add(game.engine, "Twincast", seat="C", zone="hand")
        for card in (sculpt, wizard, original, copier):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool["U"] = 4
        game.state.players["C"].mana_pool["U"] = 2
        self.checkpoint(game)

        self.priority(game, "B")
        cast = game.act("pilot:B", {"action_id": f"cast:{original.ref}", "x": 1, "targets": ["B"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        first = game.state.stack[-1]
        self.assertEqual(4, first.mana_spent_counts.total_for(game.state.cards[original.object_id]))
        self.cast_for(game, "C", copier, [first.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
        chosen = game.act("pilot:C", {"action_id": "choose", "targets": ["C"]})
        self.assertTrue(chosen.ok, chosen.summary)
        copied = game.state.stack[-1]
        self.assertEqual("spell_copy", copied.kind)

        self.cast_for(game, "A", sculpt, [copied.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.active_player == "A"
                   and current.state.phase == "postcombat_main" and bool(current.state.stack))
        self.assertEqual("triggered_ability", game.state.stack[-1].kind)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.replay(game, load=True)

    def test_illegal_original_target_prevents_the_whole_followup(self):
        game = self.playing(908116)
        counter = self.add(game.engine, "Mana Sculpt", zone="hand")
        other_counter = self.add(game.engine, "Mana Sculpt", seat="C", zone="hand", ref="OTHER-COUNTER")
        wizard = self.add(game.engine, "Lattice Scholar")
        threat = self.add(game.engine, "Lattice Formula", seat="B", zone="hand")
        for card in (counter, other_counter, wizard, threat):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool["C"] = 3
        game.state.players["C"].mana_pool.update({"C": 1, "U": 2})
        self.checkpoint(game)
        self.cast_for(game, "B", threat)
        target = game.state.stack[-1].ref
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:D", {"action_id": f"cast:{counter.ref}", "targets": [target], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", counter, [target])
        self.cast_for(game, "C", other_counter, [target])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[threat.object_id].zone)
        self.assertFalse(any(trigger.active for trigger in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_wrong_target_or_missing_paid_receipt_owner_is_rejected(self):
        game = self.playing(907116)
        counter = self.add(game.engine, "Mana Sculpt", zone="hand")
        self.assert_closed(game, counter)
        program = next(p for p in game.engine.semantics.programs_for_oracle(counter.oracle_id) if p.event == "resolve")
        effect, = program.effects
        for changed in ({**effect, "schema_version": True}, {**effect, "stack": "$controller"}, {**effect, "extra": 1}):
            variant = replace(program, effects=(changed,))
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)
        deps = [value for value in program.capability_dependencies if value != CAPABILITY]
        self.assertLess(len(deps), len(program.capability_dependencies))
        variant = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"], binding)

    def test_mana_sculpt_original_requires_the_native_paid_mana_compiler(self):
        card = self.db.by_oracle_id("35e2f82e-7ca3-4a92-9134-b7999eef5337")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **options).status)
        with patch("quorune.rules.counter_paid_wizard.paid_wizard_counter_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
