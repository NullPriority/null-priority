"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 3 (Chain Assassination)."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import assert_b10_compiles_exact_strict, setup_bound_effect_program_cls
from quorune.record import authoritative_state_hash
from quorune.rules.destroy_other_died_draw import (
    DestroyOtherDiedDraw,
    destroy_other_died_draw_dependencies,
    destroy_other_died_draw_program_dependencies,
)
from quorune.semantic_runtime.executor import _destroy_permanent_with_result
from quorune.semantic_runtime.intents import DestroyPermanentIntent
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


class Batch10Wave3Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_effect_program_cls(cls, "b10-w3.sqlite3", PINNED_DB)

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def test_chain_assassination_compiles_exact_and_binds_strictly(self):
        assert_b10_compiles_exact_strict(self, self.pinned_db.lookup("Chain Assassination", fuzzy=False))

    def test_destroy_other_died_draw_guards_fail_closed(self):
        followup = DestroyOtherDiedDraw()
        self.assertEqual(followup, DestroyOtherDiedDraw.from_dict(followup.to_dict()))
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
        self.assertEqual(
            ("permanent.destroy.result_quantity", "permanent.destroy.effect",
             "zone.draw.library_to_hand", "target.revalidate_resolution"),
            destroy_other_died_draw_dependencies(followup.effect(), schema),
        )
        self.assertEqual((), followup.committed_result(other_creature_died=False).effects)
        self.assertEqual(
            ({"op": "draw", "player": "$controller", "count": 1, "private": True},),
            followup.committed_result(other_creature_died=True).effects,
        )
        with self.assertRaises(ValueError):
            DestroyOtherDiedDraw(schema_version=2)
        with self.assertRaises(ValueError):
            DestroyOtherDiedDraw.from_dict({**followup.to_dict(), "extra": 1})
        with self.assertRaises(ValueError):
            followup.committed_result(other_creature_died=1)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            destroy_other_died_draw_dependencies(followup.effect(), {**schema, "exclude_source_incarnation": True})
        with self.assertRaises(ValueError):
            destroy_other_died_draw_program_dependencies(SimpleNamespace(
                effects=(followup.effect(),), handlers=(), cost_schema=None, event_condition=None,
                event="permanent.enter.self", active_zone="battlefield", ability_id="trigger:front:n1",
                target_schema=schema,
            ))

    def test_chain_assassination_prior_death_semantics_and_replay(self):
        game = self.session(20261021)
        engine = game.engine
        followup = DestroyOtherDiedDraw()
        target1 = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="TGT1")
        target2 = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="TGT2")
        target2.counters["indestructible"] = 1

        # 1) No prior creature death this turn: destroying TGT1 must NOT draw a card
        res1 = _destroy_permanent_with_result(
            engine, DestroyPermanentIntent(actor="A", object_ref="TGT1", reason="chain-1", followup=followup),
        )
        self.assertEqual("graveyard", engine.state.cards[target1.object_id].zone)
        self.assertEqual((), res1.effects)

        # 2) TGT1's real committed death is now recorded in turn_history.
        #    Even when TGT2 is indestructible and not destroyed, TGT1's prior death triggers draw.
        res2 = _destroy_permanent_with_result(
            engine, DestroyPermanentIntent(actor="A", object_ref="TGT2", reason="chain-2", followup=followup),
        )
        self.assertEqual("battlefield", engine.state.cards[target2.object_id].zone)
        self.assertEqual(
            ({"op": "draw", "player": "$controller", "count": 1, "private": True},),
            res2.effects,
        )
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
