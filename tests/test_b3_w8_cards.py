"""Focused compiler, guard, behavioral, and replay tests for Batch 3 Wave 8 (Curzon Dax, Bound by Blood)."""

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
from quorune.hand_entry_move import private_hand_entry_characteristics
from quorune.hand_entry_queries import decode_hand_entry_queries, hand_entry_matches
from quorune.object_predicate import ObjectQueryError, ObjectQuerySpec
from quorune.object_query import object_query_result
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave8Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w8.sqlite3"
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

    def test_curzon_dax_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Curzon Dax, Bound by Blood", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        self.assertEqual(2, len(ir.faces[0].nodes))
        die_node = ir.faces[0].nodes[1]
        self.assertEqual("creature.dies.self", die_node.event)
        effect, = die_node.effects
        self.assertEqual("put_card_from_hand", effect["op"])
        self.assertEqual(False, effect["tapped"])
        self.assertEqual(["hand"], list(effect["query"]["zones"]))
        self.assertEqual(["creature"], list(effect["query"]["types_all"]))
        self.assertEqual(False, effect["query"]["token"])
        self.assertEqual(3, effect["query"]["mana_value_max"])
        self.assertIn("zone.move.fixed_private_hand_choice", die_node.capability_dependencies)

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

    def test_curzon_dax_hand_mana_value_guards_fail_closed(self):
        valid = ObjectQuerySpec(zones=("hand",), types_all=("creature",), mana_value_max=3, token=False)
        self.assertEqual((valid,), decode_hand_entry_queries(valid.canonical_dict()))

        for bad_kwargs in (
            dict(zones=("battlefield",), types_all=("creature",), mana_value_max=3, token=False),
            dict(zones=("hand",), types_all=("creature",), mana_value_max=21, token=False),
            dict(zones=("hand",), types_all=("creature",), mana_value_max=-1, token=False),
            dict(zones=("hand",), types_all=("creature",), mana_value_max=3, token=None),
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ObjectQueryError):
                    ObjectQuerySpec(**bad_kwargs)

        for closed_reject in (
            ObjectQuerySpec(zones=("hand",), types_all=("creature",), subtypes_all=("human",), mana_value_max=3, token=False),
            ObjectQuerySpec(zones=("hand",), types_all=("artifact",), mana_value_max=3, token=False),
            ObjectQuerySpec(zones=("hand",), types_all=("creature",), colors_any=("W",), mana_value_max=3, token=False),
            ObjectQuerySpec(zones=("graveyard",), types_all=("creature",), mana_value_max=3, token=False),
        ):
            with self.subTest(closed_reject=closed_reject):
                with self.assertRaises(ValueError):
                    decode_hand_entry_queries(closed_reject.canonical_dict())

    def test_curzon_dax_hand_mana_value_matching_and_replay(self):
        game = self.session(7409951)
        engine = game.engine
        bear = self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="H-BEAR")
        plains = self.add(engine, "Generic Bound Plains", seat="A", zone="hand", ref="H-PLAINS")
        cmdr = self.add(engine, "Generic Bound Commander", seat="A", zone="hand", ref="H-CMDR")

        q3 = (ObjectQuerySpec(zones=("hand",), types_all=("creature",), mana_value_max=3, token=False),)
        q1 = (ObjectQuerySpec(zones=("hand",), types_all=("creature",), mana_value_max=1, token=False),)

        def row_for(card):
            effective = private_hand_entry_characteristics(engine, card)
            return object_query_result(
                card, effective,
                type_parts=engine._type_parts(str(effective.get("type_line") or "")),
                known_to_actor=True, attached_to_ref=None,
            )

        bear_row = row_for(bear)
        plains_row = row_for(plains)
        cmdr_row = row_for(cmdr)

        self.assertTrue(hand_entry_matches(bear_row, q3))
        self.assertFalse(hand_entry_matches(bear_row, q1))
        self.assertFalse(hand_entry_matches(plains_row, q3))
        expected_cmdr = (cmdr_row.mana_value <= 3) and ("creature" in cmdr_row.types)
        self.assertEqual(expected_cmdr, hand_entry_matches(cmdr_row, q3))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
