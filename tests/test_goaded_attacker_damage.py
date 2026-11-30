"""Goaded attack damage uses the declaring creature and its live controller."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_damage_source_model import EVENT_DAMAGE_SOURCE_CONTEXT
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_damage_sources import GOADED_ATTACK_DAMAGE_CAPABILITY, GOADED_ATTACK_FIELD
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

NAME = "Vengeful Ancestor"
PROFILE = "commander_review"


class GoadedAttackerDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "goaded-attacker.sqlite3"
        build_fixture_database(ROOT / "tests/fixtures/goaded-attacker-damage-cards.json", db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Declared goad test", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_goaded_attacker_damage_requires_its_exact_condition_and_event_dealer(self):
        card = self.db.lookup(NAME, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        result, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        trigger, = [row for row in semantics.programs_for_oracle(card.oracle_id)
                    if GOADED_ATTACK_DAMAGE_CAPABILITY in row.capability_dependencies]
        self.assertEqual(("creature.attacks", "battlefield"), (trigger.event, trigger.active_zone))
        self.assertEqual(GOADED_ATTACK_FIELD, trigger.event_condition["field"])
        self.assertIsNone(trigger.target_schema)
        effect, = trigger.effects
        for alteration in (
            replace(trigger, event_condition=None),
            replace(trigger, effects=({**effect, "source": "$source"},)),
            replace(trigger, effects=({**effect, "target": "$controller"},)),
        ):
            binding = bind_semantic_program_runtime(alteration, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(binding["strict"], binding)

    def test_disabling_goaded_attack_lowering_restores_material_oracle(self):
        card = self.db.lookup(NAME, fuzzy=False)
        with patch("quorune.compiler.fixed_public_event_trigger_bindings._public_attack_spec", return_value=None):
            report = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertTrue(any("goaded creature attacks" in row.text.casefold() for row in report.material_residuals))

    def test_actual_goaded_damage_uses_live_and_departure_controller_with_exact_replay(self):
        for departed in (False, True):
            with self.subTest(departed=departed):
                game = self.session(196001 + departed)
                watcher = self.add(game.engine, NAME)
                bearer = self.add(game.engine, "Grizzly Bears", seat="B", ref="goaded-bear")
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="ordinary-bear")
                change = self.add(game.engine, "Word of Seizing", seat="C", zone="hand")
                response = self.add(game.engine, "Lightning Bolt", seat="D", zone="hand")
                for count in range(5):
                    self.add(game.engine, "Mountain", seat="C", ref=f"seizing-mana-{count}")
                self.add(game.engine, "Mountain", seat="D", ref="bolt-mana")
                game.state.config.semantic_policy = "trusted_only"
                self.assert_closed(game, watcher)
                self.assert_closed(game, change)
                for attacker in (bearer, other):
                    attacker.acquired_control_turn_count = -1
                game.engine.apply_effect({"op": "goad", "card": bearer.ref}, actor="D")
                self.prepare(game, actor="B", active="B", mana={"C": 0})
                self.checkpoint(game)
                self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
                attack = game.act("pilot:B", {"action_id": "attack", "attackers": {bearer.ref: "A", other.ref: "A"}})
                self.assertTrue(attack.ok, attack.summary)
                trigger, = [item for item in game.state.stack if item.source_object_id == watcher.object_id]
                snapshot = trigger.context[EVENT_DAMAGE_SOURCE_CONTEXT]["source_snapshot"]
                self.assertEqual((bearer.logical_object_id, "B"), (snapshot["logical_object_id"], snapshot["controller"]))
                game = self.replay(game, load=True)
                self.cast_for(game, "C", change, [bearer.ref])
                self.resolve_top(game)
                self.assertEqual("C", game.state.cards[bearer.object_id].controller)
                if departed:
                    self.cast_for(game, "D", response, [bearer.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[bearer.object_id].zone)
                    pending = next(item for item in game.state.stack if item.ref == trigger.ref)
                    self.assertEqual("C", pending.context[EVENT_DAMAGE_SOURCE_CONTEXT]["source_snapshot"]["controller"])
                previous = {seat: player.life for seat, player in game.state.players.items()}
                game = self.replay(game, load=True)
                self.resolve_top(game)
                expected = {**previous, "C": previous["C"] - 1}
                self.assertEqual(expected, {seat: player.life for seat, player in game.state.players.items()})
                self.replay(game, load=True)
