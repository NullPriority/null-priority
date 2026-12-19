from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from common import load_assets, make_session
from quorune.carddb import CardDatabase
from quorune.compiler.temporary_declaration_templates import (
    GroupTemporaryStatAndDeclarationTemplate,
    temporary_declaration_restriction_effect_template,
)
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.declaration_rule_effects import ResolutionDeclarationRuleEffect
from quorune.effect_runtime.declaration_effects import _apply_grant_declaration_restriction_until_end_of_turn
from quorune.effect_runtime.objects_stack_and_tokens import _apply_modify_stats_until_end_of_turn
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.node_capability_shapes import fixed_target_characteristics_node_capabilities


PINNED_DB = Path(r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3")


class GroupTemporaryStatAndDeclarationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB) if PINNED_DB.exists() else None

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.db is not None:
            cls.db.close()

    def test_template_positive_and_negative_bounds(self):
        template = temporary_declaration_restriction_effect_template(
            "Up to two target creatures each get +1/+0 until end of turn and can't be blocked this turn.",
            card_name="Aquatic Ingress",
            allow_source=False,
        )
        self.assertIsInstance(template, GroupTemporaryStatAndDeclarationTemplate)
        template_id, effects, schema, mechanics = template.compiled()
        self.assertEqual("temporary-group-stats-and-unblockable-eot-v1", template_id)
        self.assertEqual(
            (
                {"op": "modify_stats_until_end_of_turn", "cards": "$targets", "power": 1, "toughness": 0},
                {"op": "grant_declaration_restriction_until_end_of_turn", "cards": "$targets", "restriction": "unblockable"},
            ),
            effects,
        )
        self.assertEqual(
            {"zones": ["battlefield"], "categories": ["permanent"], "count": 2, "types_any": ["creature"], "up_to": 2},
            schema,
        )
        caps = fixed_target_characteristics_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        )
        self.assertEqual(
            (
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "combat.declaration.typed_components",
                "continuous.resolution.declaration_rules_until_end_of_turn",
                "target.revalidate_resolution",
            ),
            caps,
        )

        # Negative cases: +0/+0, noncreature, out-of-range count, unknown restriction.
        for bad in (
            "Up to two target creatures each get +0/+0 until end of turn and can't be blocked this turn.",
            "Up to two target artifacts each get +1/+0 until end of turn and can't be blocked this turn.",
            "Up to seven target creatures each get +1/+0 until end of turn and can't be blocked this turn.",
            "Up to two target creatures each get +1/+0 until end of turn and can't be countered this turn.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(
                    temporary_declaration_restriction_effect_template(bad, card_name="Test", allow_source=False)
                )

    def test_sea_hag_aquatic_ingress_compiles_exact(self):
        if self.db is None:
            self.skipTest("Pinned candidate287 DB unavailable")
        record = self.db.lookup("Sea Hag // Aquatic Ingress", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual([], list(ir.material_residuals))
        adventure_node, = ir.faces[1].nodes
        self.assertEqual("temporary-group-stats-and-unblockable-eot-v1", adventure_node.template_id)
        self.assertTrue(adventure_node.exact)
        self.assertIn("casting.lifecycle.adventure", adventure_node.capability_dependencies)

    def test_runtime_multi_target_buff_and_unblockable_0_1_2_and_cleanup(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, seed=715001, players=4)
        engine = session.engine
        c1 = engine.create_token("A", name="Bear One", characteristics={"type_line": "Creature — Bear", "power": "2", "toughness": "2"})
        c2 = engine.create_token("A", name="Bear Two", characteristics={"type_line": "Creature — Bear", "power": "3", "toughness": "3"})
        c1_card = next(c for c in engine.state.cards.values() if c.ref == c1[0])
        c2_card = next(c for c in engine.state.cards.values() if c.ref == c2[0])

        # 0 targets: legal no-op, no state drift.
        before = authoritative_state_hash(engine.state)
        self.assertEqual(
            [],
            _apply_modify_stats_until_end_of_turn(
                engine,
                {"op": "modify_stats_until_end_of_turn", "cards": [], "power": 1, "toughness": 0},
                actor="A",
                operation="modify_stats_until_end_of_turn",
                reason="Aquatic Ingress",
            ),
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Malformed target groups fail closed before mutation.
        for bad_cards in ([c1_card.ref, c1_card.ref], "not-a-list", [""]):
            with self.subTest(bad_cards=bad_cards), self.assertRaises(GameRuleError):
                _apply_modify_stats_until_end_of_turn(
                    engine,
                    {"op": "modify_stats_until_end_of_turn", "cards": bad_cards, "power": 1, "toughness": 0},
                    actor="A",
                    operation="modify_stats_until_end_of_turn",
                    reason="Aquatic Ingress",
                )
        with self.assertRaises(GameRuleError):
            _apply_modify_stats_until_end_of_turn(
                engine,
                {"op": "modify_stats_until_end_of_turn", "card": c1_card.ref, "cards": [c1_card.ref], "power": 1, "toughness": 0},
                actor="A",
                operation="modify_stats_until_end_of_turn",
                reason="Aquatic Ingress",
            )

        # 2 targets: both get +1/+0 and become unblockable until end of turn.
        refs = [c1_card.ref, c2_card.ref]
        applied = _apply_modify_stats_until_end_of_turn(
            engine,
            {"op": "modify_stats_until_end_of_turn", "cards": refs, "power": 1, "toughness": 0},
            actor="A",
            operation="modify_stats_until_end_of_turn",
            reason="Aquatic Ingress",
        )
        self.assertEqual(refs, applied)
        _apply_grant_declaration_restriction_until_end_of_turn(
            engine,
            {"op": "grant_declaration_restriction_until_end_of_turn", "cards": refs, "restriction": "unblockable"},
            actor="A",
            operation="grant_declaration_restriction_until_end_of_turn",
            reason="Aquatic Ingress",
        )
        self.assertEqual(3, engine._numeric_stat(c1_card.object_id, "power"))
        self.assertEqual(2, engine._numeric_stat(c1_card.object_id, "toughness"))
        self.assertEqual(4, engine._numeric_stat(c2_card.object_id, "power"))
        self.assertEqual(3, engine._numeric_stat(c2_card.object_id, "toughness"))
        self.assertTrue(
            any(isinstance(effect, ResolutionDeclarationRuleEffect) for effect in engine.state.continuous_effects)
        )

        # Replay round-trip preserves both buff and unblockable rule.
        from quorune.model import GameState
        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored))

        # Privacy check across opponents: hidden library cards never leak in packets.
        for seat in ("B", "C", "D"):
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(engine.state.players["A"].zones["library"][-1], packet)

        # Cleanup expires temporary P/T and declaration-rule effects back to base stats.
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(2, engine._numeric_stat(c1_card.object_id, "power"))
        self.assertEqual(3, engine._numeric_stat(c2_card.object_id, "power"))
        self.assertFalse(
            any(isinstance(effect, ResolutionDeclarationRuleEffect) for effect in engine.state.continuous_effects)
        )
