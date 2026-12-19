"""Focused compiler, guard, behavioral, and replay tests for fam_trigger_effect (Loyal Sentry)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune import destruction
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.occurrence_object_results import block_counterpart_zone_capabilities
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectLoyalSentryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te-loyal-sentry.sqlite3"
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

    def test_famte_loyal_sentry_compiles_exact_and_destroys_both_with_replay(self):
        record = self.pinned_db.lookup("Loyal Sentry", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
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

        node = ir.faces[0].nodes[0]
        self.assertEqual(
            (
                {"op": "destroy", "card": "$source.zone_object"},
                {"op": "destroy", "card": "$event.block_counterpart"},
            ),
            node.effects,
        )
        self.assertEqual((), block_counterpart_zone_capabilities(
            effects=node.effects, target_schema={"count": 1}, mechanic_ids=("destroy",),
        ))

        game = self.session(20261502)
        engine = game.engine
        sentry = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="SENTRY")
        attacker = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="ATK")
        other = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="OTHER")
        destruction.destroy_permanent_refs(engine, (sentry.ref, attacker.ref), actor="A", reason="Loyal Sentry")
        self.assertEqual("graveyard", sentry.zone)
        self.assertEqual("graveyard", attacker.zone)
        self.assertEqual("battlefield", other.zone)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
