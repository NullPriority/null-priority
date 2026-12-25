from __future__ import annotations

import json
import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.compiler.explore_templates import (
    ExploreExplorerEntry,
    SimultaneousExploreCoordinator,
)
from quorune.counter_placement import CounterPlacementError, CounterPlacementRequest
from quorune.goad_instruction import validate_fixed_goad
from quorune.mana_restrictions import mana_restriction_allows
from quorune.object_query import ObjectQueryResult
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.context import (
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.library_and_hand import ExploreChoiceHandler
from quorune.semantic_runtime.explore import ExploreSubject, prepare_batch_explore
from tests.engine_card_fixture_support import make_object_query_row


def _row(
    ref: str,
    *,
    zone: str,
    logical: str,
    controller: str = "A",
    types: tuple[str, ...] = (),
    phased_out: bool = False,
) -> ObjectQueryResult:
    return make_object_query_row(
        ref,
        logical_object_id=logical,
        owner=controller,
        controller=controller,
        zone=zone,
        types=types,
        phased_out=phased_out,
    )


def _snapshot_ctx(
    actor: str,
    apnap_order: tuple[str, ...],
    object_rows: tuple[ObjectQueryResult, ...],
    libraries: dict[str, tuple[str, ...]],
) -> SemanticChoiceContext:
    query = SnapshotSemanticChoiceQuery(
        explore_action_version=1,
        seat_order=apnap_order,
        active_order=apnap_order,
        apnap_order=apnap_order,
        object_rows=object_rows,
        libraries_by_seat=FrozenMap(libraries),
    )
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S1",
        stack_controller=actor,
        stack_label="rw120-122 explore fixture",
        source_ref="SRC",
        card_ref=None,
        semantic_program_id="fixture:rw120_122",
        semantic_program_version=1,
        query=query,
        source_logical_object_id="SRC@1",
    )


class RulesRw120To122Tests(unittest.TestCase):
    def test_rw120_122_701_44d_coordinator_rejects_aliased_identities_and_malformed_snapshots(self) -> None:
        a1 = ExploreExplorerEntry("obj-a", "log-a", "A-1", "A")
        b1 = ExploreExplorerEntry("obj-b", "log-b", "B-1", "B")

        # Duplicate physical object_id under an alias ref must be rejected.
        dup_obj = ExploreExplorerEntry("obj-a", "log-other", "A-alias", "A")
        with self.assertRaises(ValueError):
            SimultaneousExploreCoordinator(apnap_order=("A", "B"), remaining=(a1, dup_obj))

        # Duplicate logical_object_id across remaining and completed must be rejected.
        dup_log = ExploreExplorerEntry("obj-other", "log-a", "A-alias-2", "A")
        with self.assertRaises(ValueError):
            SimultaneousExploreCoordinator(
                apnap_order=("A", "B"),
                remaining=(dup_log,),
                completed=(a1,),
            )

        # Malformed snapshot containers (e.g. string "AB" instead of list/tuple) must fail closed.
        valid = SimultaneousExploreCoordinator(apnap_order=("A", "B"), remaining=(a1, b1))
        encoded = json.loads(json.dumps(valid.to_dict()))
        self.assertEqual(valid, SimultaneousExploreCoordinator.from_dict(encoded))
        for field_name, bad_value in (
            ("apnap_order", "AB"),
            ("remaining", "x"),
            ("completed", {}),
        ):
            bad = {**encoded, field_name: bad_value}
            with self.subTest(field=field_name), self.assertRaises(ValueError):
                SimultaneousExploreCoordinator.from_dict(bad)

    def test_rw120_122_701_44d_prepare_batch_explore_refreshes_last_observed_types_and_controllers(self) -> None:
        # Initially both A-1 (animated land) and B-1 (creature) are on the battlefield.
        a_subj = ExploreSubject("object:A-1", "A-1@1", "A-1", "A", ("land",))
        b_subj = ExploreSubject("object:B-1", "B-1@1", "B-1", "B", ("creature",))
        a_live_animated = _row("A-1", zone="battlefield", logical="A-1@1", controller="A", types=("creature", "land"))
        b_live = _row("B-1", zone="battlefield", logical="B-1@1", controller="B", types=("creature",))
        land_top = _row("TOP-L", zone="library", logical="TOP-L@1", controller="B", types=("land",))

        # Step 1: B explores first (APNAP is B, A). While B explores, A-1 is currently a creature land.
        ctx1 = _snapshot_ctx("B", ("B", "A"), (a_live_animated, b_live, land_top), {"B": ("TOP-L",), "A": ()})
        prep1, remaining = prepare_batch_explore(ctx1, (a_subj, b_subj), ["B-1"])
        self.assertEqual("land_revealed", prep1.preparation_intents[-1].result)
        self.assertEqual((("creature", "land"),), (remaining[0].types,))
        self.assertEqual("A", remaining[0].controller)

        # Step 2: A-1 departs before its own explore step. Its LKI completion must retain last-observed types.
        ctx2 = _snapshot_ctx("A", ("B", "A"), (b_live,), {"B": (), "A": ()})
        prep2, remaining2 = prepare_batch_explore(ctx2, remaining, ["A-1"])
        self.assertEqual((), remaining2)
        completed = prep2.preparation_intents[-1]
        self.assertEqual("empty_library", completed.result)
        self.assertEqual(("creature", "land"), completed.explorer_types)

    def test_rw120_122_701_44d_prepare_batch_explore_pending_choice_uses_observed_types_after_departure(self) -> None:
        # Subject started as ("land",), became ("creature", "land") before its reveal,
        # and then left the battlefield while waiting for the graveyard/top choice.
        subj = ExploreSubject("object:E-1", "E-1@1", "E-1", "A", ("land",))
        live_animated = _row("E-1", zone="battlefield", logical="E-1@1", controller="A", types=("creature", "land"))
        nonland_top = _row("SPELL", zone="library", logical="SPELL@1", controller="A", types=("instant",))

        ctx_prepare = _snapshot_ctx("A", ("A", "B"), (live_animated, nonland_top), {"A": ("SPELL",), "B": ()})
        prep, remaining = prepare_batch_explore(ctx_prepare, (subj,), ["E-1"])
        self.assertEqual((), remaining)
        self.assertIsNotNone(prep.request)

        # Departure before completion: completion falls back to the bound types recorded at prepare time.
        ctx_after_departure = _snapshot_ctx("A", ("A", "B"), (nonland_top,), {"A": ("SPELL",), "B": ()})
        completion = ExploreChoiceHandler().complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"choice": "top"},
            ctx_after_departure.query,
        )
        self.assertEqual(("creature", "land"), completion.intents[-1].explorer_types)

    def test_rw120_122_106_6_mana_restriction_model_and_fail_closed_boundaries(self) -> None:
        self.assertTrue(
            mana_restriction_allows("artifact_spell_or_ability", "mana-spend-v1;kind=spell;types=artifact;subtypes=;supertypes=")
        )
        self.assertFalse(
            mana_restriction_allows("artifact_spell_or_ability", "mana-spend-v1;kind=spell;types=creature;subtypes=;supertypes=")
        )
        self.assertFalse(mana_restriction_allows("unrecognized_future_restriction", "mana-spend-v1;kind=spell;types=artifact;subtypes=;supertypes="))

    def test_rw120_122_701_15_fixed_goad_validation_rejects_open_or_malformed_effects(self) -> None:
        with self.assertRaises(ValueError):
            validate_fixed_goad({"op": "goad", "schema_version": 1, "card": "$target.0"})
        with self.assertRaises(ValueError):
            validate_fixed_goad({"op": "goad", "schema_version": 2, "card": ""})
        with self.assertRaises(ValueError):
            validate_fixed_goad({"op": "goad", "schema_version": 2, "card": "$target.0", "extra": True})

    def test_rw120_122_122_6_counter_placement_request_requires_placing_player_and_nonnegative_amount(self) -> None:
        req = CounterPlacementRequest(
            subject_kind="permanent",
            subject_id="obj-1",
            counter_name="+1/+1",
            amount=1,
            placing_player="A",
        )
        self.assertEqual("A", req.placing_player)
        with self.assertRaises(CounterPlacementError):
            CounterPlacementRequest("permanent", "obj-1", "+1/+1", 1, "")
        with self.assertRaises(CounterPlacementError):
            CounterPlacementRequest("permanent", "obj-1", "+1/+1", -1, "A")


if __name__ == "__main__":
    unittest.main()
