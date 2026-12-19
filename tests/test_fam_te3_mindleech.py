"""Focused compiler, guard, privacy, and regression tests for Mindleech Mass (P1, fam_trigger_effect Wave 3)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.bounded_hand_cast_model import (
    BOUNDED_HAND_CAST_MECHANIC,
    SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION,
    damaged_player_hand_cast_effect,
)
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.bounded_hand_cast import damaged_player_hand_cast_runtime_dependencies
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave3MindleechTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te3-mindleech.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_fam_te3_mindleech_and_oni_compile_exact_and_bind_strictly(self):
        for name in ("Mindleech Mass", "Silent-Blade Oni"):
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                self.assertEqual((), ir.material_residuals, name)
                program = compile_best_available_card_program(
                    self.pinned_db, record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
                self.assertEqual([], program.trust_closure.get("blockers"), name)
                bound = bind_card_program_runtime(
                    program, capability_registry=self.registry, profile="commander_review",
                )
                self.assertEqual([], bound.get("blockers"), name)

        # Confirm Mindleech Mass wraps the inspected cast inside offer_optional_effect
        # so declining skips inspecting the opponent's hand entirely.
        mm = self.pinned_db.lookup("Mindleech Mass", fuzzy=False)
        ir = compile_oracle_card(mm, capability_registry=self.registry, capability_profile="commander_review")
        node = next(n for n in ir.faces[0].nodes if n.event == "damage.dealt.self")
        self.assertEqual(1, len(node.effects))
        wrapper = node.effects[0]
        self.assertEqual("offer_optional_effect", wrapper["op"])
        self.assertEqual("$controller", wrapper["player"])
        self.assertEqual([damaged_player_hand_cast_effect()], wrapper["effects"])
        self.assertIn("effect.choice.optional_fixed", node.capability_dependencies)

    def test_fam_te3_mindleech_runtime_dependencies_fail_closed(self):
        inner = damaged_player_hand_cast_effect()
        base = dict(
            handlers=(),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            coverage=(BOUNDED_HAND_CAST_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE),
            event="damage.dealt.self",
            active_zone="battlefield",
            event_condition=SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION,
        )
        # Valid optional wrapper includes optional_fixed capability.
        deps = damaged_player_hand_cast_runtime_dependencies(SimpleNamespace(
            effects=({"op": "offer_optional_effect", "player": "$controller", "effects": (inner,)},),
            **base,
        ))
        self.assertIn("effect.choice.optional_fixed", deps)
        # Extra field on wrapper must fail closed.
        with self.assertRaises(ValueError):
            damaged_player_hand_cast_runtime_dependencies(SimpleNamespace(
                effects=({"op": "offer_optional_effect", "player": "$controller", "effects": (inner,), "extra": 1},),
                **base,
            ))
        # Extra sibling effect alongside wrapper must fail closed.
        with self.assertRaises(ValueError):
            damaged_player_hand_cast_runtime_dependencies(SimpleNamespace(
                effects=(
                    {"op": "offer_optional_effect", "player": "$controller", "effects": (inner,)},
                    {"op": "draw", "player": "$controller", "count": 1, "private": True},
                ),
                **base,
            ))
        # Wrong player on wrapper must fail closed.
        with self.assertRaises(ValueError):
            damaged_player_hand_cast_runtime_dependencies(SimpleNamespace(
                effects=({"op": "offer_optional_effect", "player": "$target.0", "effects": (inner,)},),
                **base,
            ))

    def test_fam_te3_mindleech_decline_preserves_hidden_hand_and_replays(self):
        from quorune.rules.bounded_hand_cast import damaged_player_hand_inspection_owner

        game = self.session(20261581)
        engine = game.engine
        secret = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="OPP-SECRET")
        before_hand = list(engine.state.players["B"].zones["hand"])
        before_hash = authoritative_state_hash(engine.state)
        self.assertIn(secret.object_id, before_hand)
        # Optional outer wrapper must NOT expose damaged player's hand before acceptance.
        wrapper = {"op": "offer_optional_effect", "player": "$controller", "effects": [damaged_player_hand_cast_effect()]}
        self.assertIsNone(damaged_player_hand_inspection_owner(engine, item=None, actor="A", effect=wrapper))
        self.checkpoint(game)
        self.assertEqual(before_hash, authoritative_state_hash(self.replay(game, load=True).state))
        self.assertEqual(before_hand, list(engine.state.players["B"].zones["hand"]))


if __name__ == "__main__":
    unittest.main()
