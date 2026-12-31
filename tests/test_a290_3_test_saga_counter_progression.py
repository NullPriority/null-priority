from __future__ import annotations
from pathlib import Path
import tempfile
import unittest
from common import ROOT, make_rules_fixture_session, load_fixture_decks
from scripts.build_test_database import build_fixture_database
from quorune.carddb import CardDatabase, CardRecord
from quorune.model import CardInstance
from quorune.compiler.program_generation import register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.saga_progression import SagaProgressionError, capture_saga_lore_turn_action, commit_saga_lore_turn_action, dispatch_saga_chapters
from session_fixture_support import teardown_prepared_rules_cls


class SagaCounterProgressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "saga-counters.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT
                / "tests"
                / "fixtures"
                / "counter-replacement-cards.json",
                ROOT
                / "tests"
                / "fixtures"
                / "read-ahead-saga-cards.json",
                ROOT
                / "tests"
                / "fixtures"
                / "ordinary-saga-chapter-programs.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.capabilities = load_default_capability_registry()
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls, rules_attr="prepared_rules_by_players", cleanup_temporary=True)

    def session(self, seed: int, *, players: int = 2):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=seed, players=players,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )

    def add_saga(
        self,
        engine,
        *,
        seat: str,
        ref: str,
        zone: str = "exile",
        oracle_id: str | None = None,
    ) -> CardInstance:
        base = self.db.lookup("Island")
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=oracle_id or base.oracle_id,
            printed_name=ref,
            owner=seat,
            controller=seat,
            zone=zone,
            annotations={
                "copy_overrides": {
                    "name": ref,
                    "type_line": "Enchantment — Saga",
                    "oracle_text": "",
                }
            },
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def register_ordinary_saga_chapters(self, engine) -> CardRecord:
        record = self.db.lookup("Ordinary Saga Chapter Fixture", fuzzy=False)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return record

    def test_chapter_dispatch_rejects_invalid_or_decreasing_lore(self):
        from quorune.saga_progression import dispatch_saga_entry_chapters

        engine = self.session(7143032, players=4).engine
        record = self.register_ordinary_saga_chapters(engine)
        saga = self.add_saga(
            engine, seat="A", ref="invalid-lore", zone="battlefield",
            oracle_id=record.oracle_id,
        )
        for value in (True, "2", 2.5, -1):
            with self.subTest(value=value):
                saga.counters["lore"] = value
                batch = []
                with self.assertRaises(SagaProgressionError):
                    dispatch_saga_chapters(engine, saga, previous_lore=0, trigger_batch=batch)
                with self.assertRaises(SagaProgressionError):
                    dispatch_saga_entry_chapters(
                        engine, saga, read_ahead_chapter=2, trigger_batch=batch,
                    )
                self.assertEqual(batch, [])
        saga.counters["lore"] = 1
        with self.assertRaises(SagaProgressionError):
            dispatch_saga_chapters(engine, saga, previous_lore=2, trigger_batch=batch)
        self.assertEqual(batch, [])

    def test_changed_lore_rejects_entire_turn_action(self):
        engine = self.session(7143032, players=4).engine
        record = self.register_ordinary_saga_chapters(engine)
        for ref in ("first-saga", "second-saga"):
            saga = self.add_saga(
                engine, seat="A", ref=ref, zone="battlefield", oracle_id=record.oracle_id,
            )
            saga.counters["lore"] = 1
        action = capture_saga_lore_turn_action(engine, "A")
        self.assertIn(saga.object_id, {subject.object_id for subject in action.subjects})
        saga.counters["lore"] = 2
        before = authoritative_state_hash(engine.state)
        batch = []
        with self.assertRaisesRegex(SagaProgressionError, "snapshot changed before commit"):
            commit_saga_lore_turn_action(engine, action, trigger_batch=batch)
        self.assertEqual(batch, [])
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_shared_chapter_crossings_are_independent(self):
        # 107.15a-b. II and III share an effect and a source span.
        for previous, current, expected in ((1, 3, [2, 3]), (2, 3, [3]), (3, 3, []), (1, 1000, [2, 3])):
            engine = self.session(7143032, players=4).engine
            record = self.register_ordinary_saga_chapters(engine)
            saga = self.add_saga(
                engine, seat="B", ref="shared-saga", zone="battlefield",
                oracle_id=record.oracle_id,
            )
            saga.counters["lore"] = current
            batch = []
            dispatch_saga_chapters(engine, saga, previous_lore=previous, trigger_batch=batch)
            self.assertEqual(
                [f"saga.chapter.{n}" for n in expected],
                [item.context["event"] for item in batch],
            )
