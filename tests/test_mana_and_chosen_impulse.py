from __future__ import annotations

import unittest
from pathlib import Path

from common import load_assets, make_session
from quorune.carddb import CardDatabase
from quorune.compiler.discover_templates import _fixed_top_exile_template
from quorune.model import GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.discover_capability_shapes import discover_node_capabilities


PINNED_DB = Path(r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3")


class ManaAndChosenImpulseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB) if PINNED_DB.exists() else None

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.db is not None:
            cls.db.close()

    def test_mana_and_chosen_impulse_positive_and_negative_bounds(self):
        compiled = _fixed_top_exile_template(
            "Add {R}{R}{R}. Exile the top three cards of your library. Choose one. You may play that card this turn.",
            source_name="Chandra, Flameshaper",
            event="activate",
        )
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual("fixed-mana-and-chosen-top-impulse-v1", template_id)
        self.assertIsNone(schema)
        self.assertEqual(
            (
                {"op": "mana", "player": "$controller", "color": "R", "amount": 3, "source": "$source"},
                {
                    "op": "exile_fixed_library_tops_and_cast",
                    "schema_version": 2,
                    "player": "$controller",
                    "scope": "controller_chosen_impulse",
                    "count": 3,
                    "duration": "until_end_of_turn",
                },
            ),
            effects,
        )
        self.assertEqual(
            (
                "mana.production.fixed_resolution",
                "zone.exile.fixed_top_resolving_cast",
                "zone.impulse_access.chosen_top_exile",
                "zone.impulse_access.fixed",
            ),
            discover_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics),
        )
        # Negative bounds: out-of-range count, bad color, extra target schema, non-mana prefix.
        self.assertEqual(
            (),
            discover_node_capabilities(
                effects=({**effects[0], "amount": 0}, effects[1]),
                target_schema=None,
                mechanic_ids=mechanics,
            ),
        )
        self.assertEqual(
            (),
            discover_node_capabilities(
                effects=({**effects[0], "color": "X"}, effects[1]),
                target_schema=None,
                mechanic_ids=mechanics,
            ),
        )
        self.assertEqual(
            (),
            discover_node_capabilities(
                effects=effects,
                target_schema={"count": 1},
                mechanic_ids=mechanics,
            ),
        )
        self.assertIsNone(
            _fixed_top_exile_template(
                "Draw a card. Exile the top three cards of your library. Choose one. You may play that card this turn.",
                source_name="Test",
                event="activate",
            )
        )
        self.assertIsNone(
            _fixed_top_exile_template(
                "Add {R}{R}{R}. Exile the top eleven cards of your library. Choose one. You may play that card this turn.",
                source_name="Test",
                event="activate",
            )
        )

    def test_chandra_flameshaper_compiles_exact_and_replays_mana_pool_state(self):
        if self.db is None:
            self.skipTest("Pinned candidate287 DB unavailable")
        record = self.db.lookup("Chandra, Flameshaper", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual([], list(ir.material_residuals))
        plus_two = ir.faces[0].nodes[0]
        self.assertEqual("fixed-mana-and-chosen-top-impulse-v1", plus_two.template_id)
        self.assertTrue(plus_two.exact)
        self.assertIn("activation.loyalty.positive_counter_cost", plus_two.capability_dependencies)
        self.assertIn("mana.production.fixed_resolution", plus_two.capability_dependencies)
        self.assertIn("zone.impulse_access.chosen_top_exile", plus_two.capability_dependencies)

        # Verify existing mana-effect execution + exact state replay round-trip.
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, seed=715003, players=4)
        engine = session.engine
        chandra = engine.create_token(
            "A",
            name="Chandra Fixture",
            characteristics={"type_line": "Legendary Planeswalker — Chandra", "loyalty": "6"},
        )
        chandra_card = next(c for c in engine.state.cards.values() if c.ref == chandra[0])
        from quorune.effect_runtime.state_and_permissions import _apply_mana

        _apply_mana(
            engine,
            {**plus_two.effects[0], "player": "A", "source": chandra_card.ref},
            actor="A",
            operation="mana",
            reason="Chandra, Flameshaper",
        )
        self.assertEqual(3, engine.state.players["A"].mana_pool.get("R", 0))
        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored))
