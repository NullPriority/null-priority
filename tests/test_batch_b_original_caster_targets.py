"""Original cast-caster exclusion and committed-value tests for functional-01."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OriginalCasterTargetWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "cast-seat.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": ["U"], "color_identity": ["U"]}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000902120", "name": "The Observatory Judge",
             "type_line": "Creature — Sphinx", "mana_cost": "{2}{U}", "cmc": 3, "power": "1", "toughness": "5",
             "oracle_text": "Whenever a player casts their first spell each turn, choose another target player. The Observatory Judge deals damage equal to that spell's mana value to the chosen player."},
            {"oracle_id": "00000000-0000-4000-8000-000000903120", "name": "Count the Comets",
             "type_line": "Instant", "mana_cost": "{X}{U}", "cmc": 1,
             "oracle_text": "Draw X cards."},
            {"oracle_id": "00000000-0000-4000-8000-000000904120", "name": "Outpost Note",
             "type_line": "Instant", "mana_cost": "{U}", "cmc": 1, "oracle_text": "Draw a card."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "cast-seat.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original Observatory", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _first(self, seed, actor):
        game = self.session(seed)
        source = self.add(game.engine, "The Observatory Judge")
        first = self.add(game.engine, "Count the Comets", seat=actor, zone="hand")
        second = self.add(game.engine, "Outpost Note", seat=actor, zone="hand")
        for card in (source, first, second):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, actor=actor, active=actor, mana={"C": 2, "U": 2})
        request = {"action_id": f"cast:{first.ref}", "x": 2, "pay": "auto"}
        result = game.act("pilot:" + actor, request)
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        return game, source, second

    def test_trigger_owner_can_target_itself_when_the_other_player_was_original_caster(self):
        game, _, second = self._first(902120, "B")
        life = game.state.players["A"].life
        current = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": ["B"]}).ok)
        self.assertEqual(current, authoritative_state_hash(game.state))
        self.target(game, "A", ["A"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["A"].life)
        self.priority(game, "B")
        result = game.act("pilot:B", {"action_id": f"cast:{second.ref}", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_same_controller_first_cast_excludes_its_controller_but_can_hit_other_player(self):
        game, _, _ = self._first(903120, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": ["A"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", ["C"])
        life = game.state.players["C"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["C"].life)

    def test_deleting_the_exclusion_changes_the_original_forged_target_result(self):
        import quorune.rules.event_player_targets as rules
        original = rules.bound_event_player_controller_schema

        def omit(schema, context):
            bound = original(schema, context)
            if bound and "excluded_player_seat" in bound:
                return {key: value for key, value in bound.items() if key != "excluded_player_seat"}
            return bound

        game, source, _ = self._first(904120, "B")
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        effect, = program.effects
        malformed = (
            replace(program, target_schema={**program.target_schema, "excluded_player_seat": "$controller"}),
            replace(program, event_condition={"field": "caster_spell_number", "op": "eq", "value": 2}),
            replace(program, effects=({**effect, "amount": 2},)),
        )
        for variant in malformed:
            outcome = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(outcome["strict"], outcome)
        # Recreating the target choice with the mutant must expose the caster.
        with patch.object(rules, "bound_event_player_controller_schema", side_effect=omit):
            reopened, _, _ = self._first(905120, "B")
            self.assertTrue(reopened.act("pilot:A", {"action_id": "choose", "targets": ["B"]}).ok)
