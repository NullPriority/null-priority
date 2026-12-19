"""Focused compiler, guard, behavioral, and replay tests for Batch 3 Wave 10 (Commence the Endgame)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_runtime.values import resolve_public_query_amount
from quorune.record import authoritative_state_hash
from quorune.rules.amass_capability_shapes import fixed_amass_node_capabilities
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave10Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w10.sqlite3"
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

    def test_commence_the_endgame_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Commence the Endgame", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        self.assertEqual(2, len(ir.faces[0].nodes))
        self.assertEqual("intrinsic-spell-counter-prohibition-v1", ir.faces[0].nodes[0].template_id)

        resolve_node = ir.faces[0].nodes[1]
        self.assertEqual("resolve", resolve_node.event)
        self.assertEqual("closed-effect-program-v1", resolve_node.template_id)
        draw_eff, amass_eff = resolve_node.effects
        self.assertEqual("draw", draw_eff["op"])
        self.assertEqual(2, draw_eff["count"])
        self.assertEqual("amass", amass_eff["op"])
        self.assertEqual("Zombie", amass_eff["subtype"])
        self.assertEqual("public_query_effect_amount", amass_eff["amount"]["kind"])
        self.assertEqual("controller_zone", amass_eff["amount"]["quantity"]["scope"])
        self.assertEqual(["hand"], list(amass_eff["amount"]["quantity"]["query"]["zones"]))

        for cap in (
            "keyword_action.amass.fixed",
            "quantity_expression.declared_effect_amount",
            "quantity_expression.public_query_effect_amount",
            "resolution.effect_program.closed_components",
            "zone.draw.library_to_hand",
        ):
            self.assertIn(cap, resolve_node.capability_dependencies)

        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_commence_the_endgame_amass_guards_fail_closed(self):
        mechs = ("amass", "cr-111-tokens", "cr-122-counters")
        self.assertEqual(
            ("keyword_action.amass.fixed",),
            fixed_amass_node_capabilities(
                effects=({"op": "amass", "subtype": "Zombie", "amount": 2},),
                target_schema=None, mechanic_ids=mechs,
            ),
        )
        for bad_effect in (
            {"op": "amass", "subtype": "Zombie", "amount": 0},
            {"op": "amass", "subtype": "Zombie", "amount": -1},
            {"op": "amass", "subtype": "NotASubtype", "amount": 2},
            {"op": "amass", "subtype": "Zombie", "amount": 2, "extra": 1},
        ):
            with self.subTest(bad_effect=bad_effect):
                self.assertEqual(
                    (),
                    fixed_amass_node_capabilities(effects=(bad_effect,), target_schema=None, mechanic_ids=mechs),
                )

    def test_commence_the_endgame_hand_count_updates_after_draw_and_replays(self):
        record = self.pinned_db.lookup("Commence the Endgame", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        _, amass_eff = ir.faces[0].nodes[1].effects
        amount_spec = amass_eff["amount"]

        game = self.session(7409961)
        engine = game.engine
        player = engine.state.players["A"]
        for oid in list(player.zones["hand"]):
            engine.state.cards.pop(oid, None)
        player.zones["hand"].clear()
        self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="H1")
        from quorune.semantic_runtime.stack_effect_binding import _is_zero_declared_result

        item_before = StackItem(
            stack_id="s1", ref="S1", kind="spell", controller="A", label="Commence the Endgame",
        )
        # Before draw 2 (fresh binding): hand size = 1.
        self.assertEqual(1, resolve_public_query_amount(engine, amount_spec, item_before))

        # After draw 2 runs first (fresh binding on real resolution): hand size = 3,
        # and repeated reads of the same binding_id stay stably cached at 3.
        self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="H2")
        self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="H3")
        item_after = StackItem(
            stack_id="s2", ref="S2", kind="spell", controller="A", label="Commence the Endgame",
        )
        self.assertEqual(3, resolve_public_query_amount(engine, amount_spec, item_after))
        self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="H4")
        self.assertEqual(3, resolve_public_query_amount(engine, amount_spec, item_after))

        # If draws were replaced down to 0 cards in hand, amass 0 is skipped (CR 701.47a).
        self.assertTrue(_is_zero_declared_result(
            engine,
            {"op": "amass", "subtype": "Zombie", "amount": 0},
            amass_eff,
            item_after,
        ))

        # Replay determinism check.
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
