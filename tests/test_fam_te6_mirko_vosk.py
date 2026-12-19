"""Focused compiler, guard, behavioral, and replay tests for Mirko Vosk, Mind Drinker (P1, fam_trigger_effect Wave 6)."""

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
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import opponent_land_prefix as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave6MirkoVoskTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te6-mirko-vosk.sqlite3"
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

    def test_fam_te6_mirko_vosk_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Mirko Vosk, Mind Drinker", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "damage.dealt.self")
        self.assertEqual((rules.target_effect(4),), node.effects)
        self.assertEqual(rules.TARGET_TEMPLATE, node.template_id)
        self.assertIn(rules.CAPABILITY, node.capability_dependencies)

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

    def test_fam_te6_mirko_vosk_dependencies_fail_closed(self):
        good = SimpleNamespace(
            event="damage.dealt.self",
            active_zone="battlefield",
            provenance={"template_id": rules.TARGET_TEMPLATE},
            effects=(rules.target_effect(4),),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            requires_arbiter=False,
            event_condition=rules.target_condition(),
            capability_dependencies=rules.TARGET_DEPENDENCIES,
        )
        self.assertEqual(rules.TARGET_DEPENDENCIES, rules.opponent_land_prefix_dependencies(good))
        # land_count < 1 must fail closed.
        with self.assertRaises(ValueError):
            rules.opponent_land_prefix_dependencies(SimpleNamespace(
                **{**good.__dict__, "effects": (rules.target_effect(0),)},
            ))
        # Wrong event must fail closed.
        with self.assertRaises(ValueError):
            rules.opponent_land_prefix_dependencies(SimpleNamespace(
                **{**good.__dict__, "event": "spell.cast"},
            ))
        # Extra field on effect must fail closed.
        with self.assertRaises(ValueError):
            rules.opponent_land_prefix_dependencies(SimpleNamespace(
                **{**good.__dict__, "effects": ({**rules.target_effect(4), "extra": True},)},
            ))

    def test_fam_te6_mirko_vosk_binds_exact_four_land_prefix_and_replays(self):
        record = self.pinned_db.lookup("Mirko Vosk, Mind Drinker", fuzzy=False)
        game = self.session(20261621)
        engine = game.engine
        orig_db = engine.card_db
        orig_test_db = self.db
        engine.card_db = self.pinned_db
        self.db = self.pinned_db
        try:
            register_generated_programs(
                self.pinned_db, engine.semantics, (record,),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            # Clear B's library cleanly and push exact bottom-to-top sequence using pinned_db cards:
            # deep: DEEP_LAND, DEEP_BODY | top-to-bottom: B1, L1, L2, B2, L3, L4
            old_lib = list(engine.state.players["B"].zones["library"])
            engine.state.players["B"].zones["library"].clear()
            for oid in old_lib:
                engine.state.cards.pop(oid, None)
            deep_land = self.add(engine, "Plains", seat="B", zone="library", ref="DEEP-L")
            deep_body = self.add(engine, "Grizzly Bears", seat="B", zone="library", ref="DEEP-B")
            l4 = self.add(engine, "Plains", seat="B", zone="library", ref="L4")
            l3 = self.add(engine, "Plains", seat="B", zone="library", ref="L3")
            b2 = self.add(engine, "Grizzly Bears", seat="B", zone="library", ref="B2")
            l2 = self.add(engine, "Plains", seat="B", zone="library", ref="L2")
            l1 = self.add(engine, "Plains", seat="B", zone="library", ref="L1")
            b1 = self.add(engine, "Grizzly Bears", seat="B", zone="library", ref="B1")

            src = self.add(engine, "Mirko Vosk, Mind Drinker", seat="A", zone="battlefield", ref="MIRKO")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == "damage.dealt.self"
            )
            item = StackItem(
                stack_id="stack-mirko", ref="STACK-MIRKO", kind="triggered_ability", controller="A",
                label="Mirko Vosk", source_object_id=src.object_id, semantic_key=prog.key,
                context={
                    "event": "damage.dealt.self", "currently_resolving": True,
                    "target": "B", "target_kind": "player", "combat": True,
                },
            )
            engine.state.stack.append(item)
            bound = rules.bind_opponent_land_prefix(engine, item, dict(prog.effects[0]))
            expected_refs = [b1.ref, l1.ref, l2.ref, b2.ref, l3.ref, l4.ref]
            self.assertEqual(1, len(bound[rules.PREFIXES]))
            self.assertEqual("B", bound[rules.PREFIXES][0]["owner"])
            self.assertEqual(expected_refs, [row["ref"] for row in bound[rules.PREFIXES][0]["rows"]])
            # Deep cards beyond 4th land must NOT be included.
            self.assertNotIn(deep_body.ref, [row["ref"] for row in bound[rules.PREFIXES][0]["rows"]])
            self.assertNotIn(deep_land.ref, [row["ref"] for row in bound[rules.PREFIXES][0]["rows"]])
            # Tampered prefix must fail closed.
            tampered = {**bound, rules.PREFIXES: [{"owner": "B", "rows": bound[rules.PREFIXES][0]["rows"][:-1]}]}
            with self.assertRaises(ValueError):
                rules.bind_opponent_land_prefix(engine, item, tampered)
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
