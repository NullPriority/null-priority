"""Focused compiler, guard, behavioral, and replay tests for fam_trigger_effect (Loyal Sentry)."""

from __future__ import annotations

import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import setup_bound_effect_program_cls
from quorune import destruction
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.occurrence_object_results import block_counterpart_zone_capabilities
from quorune.semantics import SemanticRegistry
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


class FamTriggerEffectLoyalSentryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_effect_program_cls(cls, "fam-te-loyal-sentry.sqlite3", PINNED_DB)

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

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
