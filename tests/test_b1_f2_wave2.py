"""Focused compiler, guard, behavioral, and replay tests for F2 Wave 2."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.hideaway_model import hideaway_damage_effect
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.scheduled_player_shapes import (
    UPKEEP_HAND_COUNT_MILL_FIELD,
    _upkeep_hand_count_mill_capabilities,
    bind_upkeep_hand_count_mill,
    upkeep_hand_count_mill_effect,
)
from quorune.semantic_choices.hideaway_play import (
    HideawayPlayChoiceHandler,
    hideaway_offer_instruction,
)
from quorune.semantics import SemanticRegistry
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class F2Wave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "f2-wave2.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("F2 Wave 2", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_hideaway_handler_continuation_fields_include_opponent_damage(self):
        self.assertIn(
            "minimum_opponent_damage_this_turn",
            HideawayPlayChoiceHandler().continuation_fields,
        )
        effect = hideaway_damage_effect("A")
        self.assertEqual(effect, hideaway_offer_instruction(effect, actor="A"))

    def test_dreamborn_muse_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Dreamborn Muse", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((upkeep_hand_count_mill_effect(),), node.effects)
        self.assertIn("zone.mill.opponent_hand_count", node.capability_dependencies)
        self.assertIn("trigger.event.scheduled_player_result", node.capability_dependencies)

        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_dreamborn_muse_guards_reject_malformed_effects_and_contexts(self):
        effect = upkeep_hand_count_mill_effect()
        self.assertTrue(_upkeep_hand_count_mill_capabilities((effect,)))
        for bad in (
            {**effect, UPKEEP_HAND_COUNT_MILL_FIELD: True},
            {**effect, "player": "$controller"},
            {**effect, "count": {"kind": "other", "schema_version": 1}},
            {**effect, "extra": 1},
        ):
            with self.subTest(bad=bad):
                self.assertEqual((), _upkeep_hand_count_mill_capabilities((bad,)))

        players = {
            "A": SimpleNamespace(in_game=True, zones={"hand": ["c1", "c2", "c3"]}),
            "B": SimpleNamespace(in_game=True, zones={"hand": []}),
            "C": SimpleNamespace(in_game=False, zones={"hand": ["c4"]}),
        }
        host = SimpleNamespace(state=SimpleNamespace(players=players))
        self.assertEqual(
            {"op": "mill", "player": "A", "count": 3},
            bind_upkeep_hand_count_mill(
                host,
                SimpleNamespace(kind="triggered_ability", context={"event": "step.begin", "step": "upkeep", "player": "A"}),
                effect,
            ),
        )
        self.assertIsNone(
            bind_upkeep_hand_count_mill(
                host,
                SimpleNamespace(kind="triggered_ability", context={"event": "step.begin", "step": "upkeep", "player": "B"}),
                effect,
            ),
        )
        self.assertIsNone(
            bind_upkeep_hand_count_mill(
                host,
                SimpleNamespace(kind="triggered_ability", context={"event": "step.begin", "step": "upkeep", "player": "C"}),
                effect,
            ),
        )
        for bad_item in (
            SimpleNamespace(kind="spell", context={"event": "step.begin", "step": "upkeep", "player": "A"}),
            SimpleNamespace(kind="triggered_ability", context={"event": "step.begin", "step": "end_step", "player": "A"}),
            SimpleNamespace(kind="triggered_ability", context={"event": "step.begin", "step": "upkeep", "player": "Z"}),
        ):
            with self.subTest(bad_item=bad_item):
                with self.assertRaises(ValueError):
                    bind_upkeep_hand_count_mill(host, bad_item, effect)

    def test_dreamborn_muse_runtime_mills_active_player_hand_and_replays(self):
        game = self.session(7029911)
        engine = game.engine
        from quorune.milling import MillRequest, mill_cards

        self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="MUSE-SRC")
        target_player = game.state.players["B"]
        before_hand = len(target_player.zones["hand"])
        before_lib = len(target_player.zones["library"])
        before_gy = len(target_player.zones["graveyard"])
        bound = bind_upkeep_hand_count_mill(
            engine,
            SimpleNamespace(kind="triggered_ability", context={"event": "step.begin", "step": "upkeep", "player": "B"}),
            upkeep_hand_count_mill_effect(),
        )
        self.assertEqual({"op": "mill", "player": "B", "count": before_hand}, bound)
        result = mill_cards(engine, MillRequest(actor="A", player="B", count=bound["count"], reason="Dreamborn Muse"))
        self.assertEqual(before_hand, len(result.refs))
        self.assertEqual(before_lib - before_hand, len(target_player.zones["library"]))
        self.assertEqual(before_gy + before_hand, len(target_player.zones["graveyard"]))
        # Seat A's library is unaffected.
        self.assertGreater(len(game.state.players["A"].zones["library"]), 0)
        # Ensure session state hash round-trips cleanly through replay checkpoint.
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(self.replay(game, load=True).state))
