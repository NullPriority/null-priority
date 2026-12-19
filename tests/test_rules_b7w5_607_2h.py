"""Focused compiler + runtime tests (Worker B7-w5) for CR 607.2h paragraph provenance.

Covers:
- `quorune.oracle_ir.linked_static_paragraph_id` fail-closed validation.
- `linked_static_paragraphs` / `linked_static_paragraph_for_nodes` over `OracleCardIR`.
- `generated_programs` and `register_generated_programs` emitting
  `provenance["linked_static_paragraph"]` on generated triggered abilities sharing
  a paragraph with a static ability (e.g. CR 702.154 Enlist), without tagging
  separate-paragraph triggers or breaking `permanent.exerted` while `tap_state.py`
  does not supply `authorizing_paragraph`.
- Live `engine._dispatch_semantic_event` positive/negative/fail-closed scoping
  against `B2-w2`'s hardened `quorune/trigger_discovery.py` guard using a real
  `Argivian Cavalier` fixture database and zero mocks.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, make_session
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import (
    attach_linked_static_paragraph_provenance,
    compile_oracle_card,
    generated_programs,
    linked_static_paragraph_for_nodes,
    linked_static_paragraph_id,
    linked_static_paragraphs,
    register_generated_programs,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram, SemanticRegistry
from scripts.build_test_database import build_fixture_database


class RulesB7w5CR6072hTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        db_path = Path(cls.tmp.name) / "b7w5_607_2h.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/enlist-cards.json",
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B7w5Enlist",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Argivian Cavalier", 1),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.tmp.cleanup()

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.deck,
            self.deck,
            players=2,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"
        engine.state.stack.clear()
        return session, engine

    def test_linked_static_paragraph_id_validation(self) -> None:
        self.assertEqual("front:p1", linked_static_paragraph_id("front", 1))
        self.assertEqual("back:p3", linked_static_paragraph_id("back", 3))
        for bad_face, bad_line in (
            ("", 1),
            ("   ", 1),
            (" front", 1),
            ("front ", 1),
            (123, 1),
            ("front", 0),
            ("front", -1),
            ("front", True),
            ("front", "1"),
        ):
            with self.subTest(face=bad_face, line=bad_line):
                self.assertIsNone(linked_static_paragraph_id(bad_face, bad_line))

    def test_enlist_emits_linked_static_paragraph_only_for_same_paragraph_trigger(self) -> None:
        record = self.db.lookup("Argivian Cavalier")
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual({("front", 1): "front:p1"}, linked_static_paragraphs(ir))
        self.assertEqual(
            {"front:n1:enlist-trigger": "front:p1"},
            linked_static_paragraph_for_nodes(ir),
        )

        programs = generated_programs(
            self.db,
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        enlist_trigger = next(p for p in programs if p.event == "combat.enlist.reflexive")
        etb_trigger = next(p for p in programs if p.event == "permanent.enter.self")
        enlist_static = next(p for p in programs if p.event == "characteristics.evaluate")

        self.assertEqual("front:p1", enlist_trigger.provenance.get("linked_static_paragraph"))
        self.assertNotIn("linked_static_paragraph", etb_trigger.provenance)
        self.assertNotIn("linked_static_paragraph", enlist_static.provenance)

        # Registering via oracle_ir preserves the provenance on the registry entry.
        sem_registry = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem_registry,
            [record],
            capability_registry=self.registry,
            capability_profile="commander_review",
            compiled_oracle_irs={record.oracle_id: (record, ir)},
        )
        registered = sem_registry.programs_for_oracle(record.oracle_id)
        reg_enlist_trigger = next(p for p in registered if p.event == "combat.enlist.reflexive")
        reg_etb_trigger = next(p for p in registered if p.event == "permanent.enter.self")
        self.assertEqual("front:p1", reg_enlist_trigger.provenance.get("linked_static_paragraph"))
        self.assertNotIn("linked_static_paragraph", reg_etb_trigger.provenance)

    def test_live_dispatch_scopes_compiled_607_2h_trigger_and_fails_closed(self) -> None:
        session, engine = self._make_engine(6072851)
        record = self.db.lookup("Argivian Cavalier")
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.oracle_id == record.oracle_id
        )
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)

        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        register_generated_programs(
            self.db,
            engine.semantics,
            [record],
            capability_registry=self.registry,
            capability_profile="commander_review",
            promote_exact_trigger_programs=True,
            compiled_oracle_irs={record.oracle_id: (record, ir)},
        )
        registered = engine.semantics.programs_for_oracle(record.oracle_id)
        enlist_trigger = next(p for p in registered if p.event == "combat.enlist.reflexive")
        etb_trigger = next(p for p in registered if p.event == "permanent.enter.self")
        self.assertEqual("front:p1", enlist_trigger.provenance.get("linked_static_paragraph"))
        self.assertTrue(engine.semantic_program_is_current_trusted(enlist_trigger))
        self.assertNotIn("linked_static_paragraph", etb_trigger.provenance)
        before_hash = authoritative_state_hash(engine.state)

        # Negative: missing, mismatched, empty, whitespace, or non-string authorizing_paragraph
        # all fail closed with zero state mutation.
        for bad_ctx in (
            {},
            {"authorizing_paragraph": "front:p2"},
            {"authorizing_paragraph": ""},
            {"authorizing_paragraph": "   "},
            {"authorizing_paragraph": 1},
        ):
            with self.subTest(context=bad_ctx):
                self.assertEqual(
                    [],
                    engine._dispatch_semantic_event(
                        "combat.enlist.reflexive",
                        bad_ctx,
                        sources=[source],
                    ),
                )
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

        # Positive: exact paragraph provenance fires only the linked trigger.
        refs = engine._dispatch_semantic_event(
            "combat.enlist.reflexive",
            {"authorizing_paragraph": "front:p1"},
            sources=[source],
        )
        self.assertEqual(1, len(refs))

        # Separate-paragraph ETB trigger carries no linked_static_paragraph and still fires
        # without requiring authorizing_paragraph.
        etb_refs = engine._dispatch_semantic_event(
            "permanent.enter",
            {"card": source.ref, "controller": "A"},
            sources=[source],
        )
        self.assertEqual(1, len(etb_refs))
        self.assertTrue(engine.state.pending_trigger_batches or engine.state.stack)
        _ = session

    def test_reviewed_programs_are_never_mutated_by_paragraph_attacher(self) -> None:
        record = self.db.lookup("Argivian Cavalier")
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        reviewed = SemanticProgram(
            key=f"{record.oracle_id}:trigger:front:n1",
            label="Reviewed trigger",
            oracle_id=record.oracle_id,
            ability_id="trigger:front:n1",
            active_zone="battlefield",
            event="combat.enlist.reflexive",
            effects=[],
            provenance={
                "authored_by": "human-review",
                "face_id": "front",
                "source_span": {"start": 0, "end": 6, "line": 1},
            },
        )
        result = attach_linked_static_paragraph_provenance(ir, [reviewed])
        self.assertNotIn("linked_static_paragraph", result[0].provenance)

    def test_exert_nodes_report_paragraph_id_without_breaking_tap_state_event(self) -> None:
        base = self.db.lookup("Argivian Cavalier")
        exert_record = replace(
            base,
            oracle_id="fixture:b7w5-exert",
            name="B7w5 Exert Warrior",
            type_line="Creature — Human Warrior",
            oracle_text=(
                "You may exert this creature as it attacks. "
                "When you do, it gets +1/+2 until end of turn."
            ),
            keywords=(),
            faces=(),
        )
        ir = compile_oracle_card(
            exert_record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual({("front", 1): "front:p1"}, linked_static_paragraphs(ir))
        self.assertEqual(
            {"front:n1:exert-result": "front:p1"},
            linked_static_paragraph_for_nodes(ir),
        )
        programs = generated_programs(
            self.db,
            exert_record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        exert_trigger = next(p for p in programs if p.event == "permanent.exerted")
        # Kept unset until `quorune/tap_state.py` emits `authorizing_paragraph`.
        self.assertNotIn("linked_static_paragraph", exert_trigger.provenance)


if __name__ == "__main__":
    unittest.main()
