"""Focused compiler, guard, behavioral, and replay tests for Ryan Sinclair (P1, fam_trigger_effect Wave 11)."""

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
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.discover_cleanup import execute_discover_cleanup
from quorune.discover_model import (
    DISCOVER_FINISH_OPERATION, DiscoverCleanupIntent, ExileCastProgress,
    SOURCE_POWER_NONLAND_SCAN_PROGRESS_VERSION, SOURCE_POWER_NONLAND_SCAN_VERSION,
    source_power_nonland_scan_effect, validate_nonland_scan_effect,
)
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.discover_capability_shapes import validate_source_power_nonland_attack_program
from quorune.rules.library_selection import LibrarySelectionObjectIdentity
from quorune.semantic_choices.discover_cast import _decline
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave11RyanSinclairTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te11-ryan-sinclair.sqlite3"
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

    def _combined_db(self, orig_db):
        self_pinned = self.pinned_db

        class _CombinedDb:
            def __getattr__(self, name):
                return getattr(self_pinned, name)

            def lookup(self, name, *args, **kwargs):
                try:
                    return self_pinned.lookup(name, *args, **kwargs)
                except KeyError:
                    return orig_db.lookup(name, *args, **kwargs)

            def by_oracle_id(self, oracle_id):
                try:
                    return self_pinned.by_oracle_id(oracle_id)
                except KeyError:
                    return orig_db.by_oracle_id(oracle_id)

        return _CombinedDb()

    def test_fam_te11_ryan_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Ryan Sinclair", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "creature.attacks")
        self.assertEqual(SOURCE_POWER_NONLAND_SCAN_VERSION, node.effects[0]["schema_version"])
        self.assertEqual((source_power_nonland_scan_effect(),), node.effects)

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

    def test_fam_te11_ryan_progress_and_guards_fail_closed(self):
        # Roundtrip schema v12 with both positive and negative source power.
        for power in (-1, 0, 2, 5):
            prog = ExileCastProgress(None, (), None, nonland_cast_limit=power, bottom_random=True)
            data = prog.to_dict()
            self.assertEqual(SOURCE_POWER_NONLAND_SCAN_PROGRESS_VERSION, data["schema_version"])
            self.assertEqual(DISCOVER_FINISH_OPERATION, prog.finish_operation)
            restored = ExileCastProgress.from_dict(data)
            self.assertEqual(prog, restored)
        # bottom_random without limit fails closed.
        with self.assertRaises(ValueError):
            ExileCastProgress(None, (), None, nonland_cast_limit=None, bottom_random=True)
        # Extra field on effect fails closed.
        with self.assertRaises(ValueError):
            validate_nonland_scan_effect({**source_power_nonland_scan_effect(), "extra": True})
        # Wrong trigger event fails closed.
        with self.assertRaises(ValueError):
            validate_source_power_nonland_attack_program(SimpleNamespace(
                event="permanent.enter.self", active_zone="battlefield",
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                handlers=(), target_schema=None, cost_schema=None, trigger_limit=None,
                effects=(source_power_nonland_scan_effect(),),
            ))

    def test_fam_te11_ryan_decline_puts_all_exiled_bottom_random_with_replay(self):
        record = self.pinned_db.lookup("Ryan Sinclair", fuzzy=False)
        game = self.session(20262101)
        engine = game.engine
        orig_db = engine.card_db
        orig_test_db = self.db
        combined = self._combined_db(orig_db)
        engine.card_db = combined
        self.db = combined
        try:
            register_generated_programs(
                self.pinned_db, engine.semantics, (record,),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            ryan = self.add(engine, "Ryan Sinclair", seat="A", zone="battlefield", ref="RYAN")
            land1 = self.add(engine, "Plains", seat="A", zone="exile", ref="EX-LAND1")
            land2 = self.add(engine, "Plains", seat="A", zone="exile", ref="EX-LAND2")
            bear = self.add(engine, "Grizzly Bears", seat="A", zone="exile", ref="EX-BEAR")
            top_marker = self.add(engine, "Mountain", seat="A", zone="library", ref="TOP-KEEP")
            # Ensure canonical @1+ incarnation numbers for discover_zone_counter.
            for card in (land1, land2, bear):
                card.zone_change_counter = 1

            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == "creature.attacks"
            )
            item = StackItem(
                stack_id="stack-ryan", ref="STACK-RYAN", kind="triggered_ability", controller="A",
                label="Ryan Sinclair", source_object_id=ryan.object_id, semantic_key=prog.key,
                context={"event": "creature.attacks", "currently_resolving": True, "card": ryan.ref},
            )
            engine.state.stack.append(item)

            exiled = tuple(
                LibrarySelectionObjectIdentity(c.object_id, c.logical_object_id, c.ref)
                for c in (land1, land2, bear)
            )
            progress = ExileCastProgress(
                None, exiled, bear.ref, nonland_cast_limit=2, bottom_random=True,
            )
            intents, finish = _decline("A", progress)
            self.assertEqual((), intents)
            self.assertEqual(1, len(finish))
            finish_progress = ExileCastProgress.from_dict(finish[0]["progress"])
            self.assertIsNone(finish_progress.candidate_ref)
            self.assertEqual(3, len(finish_progress.cleanup_cards))

            # Negative power check while cards are still exiled: cast options list is empty.
            neg_prog = ExileCastProgress(None, exiled, bear.ref, nonland_cast_limit=-1, bottom_random=True)
            from quorune.discover_casting import discover_cast_options
            self.assertEqual((), discover_cast_options(
                engine, item=item, actor="A", effect={"progress": neg_prog.to_dict()},
            ))
            # Positive power check (Ryan is 2/2, Grizzly Bears MV=2): cast option IS offered!
            self.assertTrue(len(discover_cast_options(
                engine, item=item, actor="A", effect={"progress": progress.to_dict()},
            )) >= 1)

            before_events = len(engine.state.events)
            res = execute_discover_cleanup(
                engine, DiscoverCleanupIntent("A", item.ref, finish_progress),
            )
            self.assertIsNone(res)
            # All 3 declined cards moved from exile to the bottom of A's library; top card stays on top.
            for card in (land1, land2, bear):
                self.assertEqual("library", card.zone)
            lib = engine.state.players["A"].zones["library"]
            self.assertEqual(top_marker.object_id, lib[-1])
            self.assertEqual(
                {land1.object_id, land2.object_id, bear.object_id},
                set(lib[:3]),
            )
            # Must NOT emit a fake player.discovered event.
            self.assertFalse(any(
                ev.code == "library.discover" for ev in engine.state.events[before_events:]
            ))
            engine.state.stack.remove(item)

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db
            self.db = orig_test_db


if __name__ == "__main__":
    unittest.main()
