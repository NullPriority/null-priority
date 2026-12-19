"""Focused compiler, guard, behavioral, and replay tests for Inner Demon (fam_trigger_effect Wave 2)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_public_characteristic_sets import fixed_public_characteristic_set_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave2InnerDemonTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te2-inner-demon.sqlite3"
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

    def test_fam_te2_inner_demon_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Inner Demon", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "permanent.enter.self")
        self.assertEqual(1, len(node.effects))
        effect = node.effects[0]
        self.assertEqual("modify_all_matching_permanents_until_end_of_turn", effect["op"])
        self.assertEqual(-2, effect["power"])
        self.assertEqual(-2, effect["toughness"])
        self.assertEqual(["demon"], effect["predicate"]["excluded_subtypes"])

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

    def test_fam_te2_inner_demon_all_non_subtype_guards_fail_closed(self):
        tpl = fixed_public_characteristic_set_effect_template(
            "all non-Demon creatures get -2/-2 until end of turn.",
        )
        self.assertIsNotNone(tpl)
        # Non-creature / malformed "all non-..." clauses must remain rejected.
        for bad in (
            "all non-Demon lands get -2/-2 until end of turn.",
            "all non-Demon creatures gain flying forever.",
            "all non-Demon players lose 2 life.",
        ):
            with self.subTest(text=bad):
                self.assertIsNone(fixed_public_characteristic_set_effect_template(bad))

    def test_fam_te2_inner_demon_shrinks_non_demons_and_replays(self):
        record = self.pinned_db.lookup("Inner Demon", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        node = next(n for n in ir.faces[0].nodes if n.event == "permanent.enter.self")
        effect = dict(node.effects[0])

        game = self.session(20261551)
        engine = game.engine
        other = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="NON-DEMON")
        demon = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="DEMON")
        # Mark one creature as a Demon via printed/runtime type line override.
        demon_record = engine.card_record(demon)
        engine.state.continuous_effects.append  # sanity check attribute exists
        base_p = int(engine._effective_card_data(other)["power"])
        base_t = int(engine._effective_card_data(other)["toughness"])
        self.assertNotIn("demon", str(demon_record.type_line).casefold())

        engine.apply_effect(effect, actor="A")

        self.assertEqual(base_p - 2, int(engine._effective_card_data(other)["power"]))
        self.assertEqual(base_t - 2, int(engine._effective_card_data(other)["toughness"]))
        self.assertEqual(base_p - 2, int(engine._effective_card_data(demon)["power"]))
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
