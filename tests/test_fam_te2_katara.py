"""Focused compiler, guard, behavioral, and replay tests for Katara, Bending Prodigy (fam_trigger_effect Wave 2)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.trigger_result_templates import bound_trigger_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave2KataraTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te2-katara.sqlite3"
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

    def test_fam_te2_katara_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Katara, Bending Prodigy", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "step.begin")
        self.assertEqual(1, len(node.effects))
        effect = node.effects[0]
        self.assertEqual("place_counters", effect["op"])
        self.assertEqual("$source.zone_object", effect["card"])
        self.assertEqual("+1/+1", effect["counter"])
        self.assertEqual(1, effect["amount"])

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

    def test_fam_te2_katara_source_pronoun_requires_step_begin(self):
        # Non-step event must NOT bind pronoun "it" to $source.zone_object via _source_state_cond.
        non_step = fixed_counter_trigger_binding(
            "Whenever another creature enters, if this creature is tapped, put a +1/+1 counter on it.",
            card_name="Test Watcher",
        )
        if non_step is not None:
            result, _current = bound_trigger_effect_template(
                non_step,
                "put a +1/+1 counter on it.",
                card_name="Test Watcher",
                effect_template=lambda text, **_k: (
                    ("stub", ({"op": "place_counters", "card": "$source", "counter": "+1/+1", "amount": 1},), None, ("cr-122-counters",))
                    if "this creature" in text else (None, (), None, ())
                ),
                source_counter_variants=(),
            )
            # Entering-creature pronoun must bind to the event object, never to $source.zone_object.
            self.assertNotEqual("stub", result[0])
            self.assertEqual("fixed-entry-event-object-counter-v1", result[0])
            self.assertNotEqual("$source.zone_object", result[1][0]["card"])

    def test_fam_te2_katara_places_counter_and_replays(self):
        record = self.pinned_db.lookup("Katara, Bending Prodigy", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        node = next(n for n in ir.faces[0].nodes if n.event == "step.begin")
        effect = dict(node.effects[0])

        game = self.session(20261561)
        engine = game.engine
        katara = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="KATARA")
        before = katara.counters.get("+1/+1", 0)
        engine.apply_effect({**effect, "card": katara.ref, "source": katara.ref}, actor="A")
        self.assertEqual(before + 1, katara.counters.get("+1/+1", 0))
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
