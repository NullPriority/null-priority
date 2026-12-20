"""Focused unit tests for P2 Stage B batch ``p2-sb-320`` (``p2-b7-20``).

Cards:
- Serpent of Yawning Depths (d31c6043-e005-4efe-9aa7-d82cb122eebe)
- Agonizing Remorse (1267dfda-eb1a-4963-9fe3-fa619d924d7a)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_bounce_exile_01_runtime import (
    AGONIZING_REMORSE_CAPABILITY,
    AGONIZING_REMORSE_EVENT,
    AGONIZING_REMORSE_OP,
    AGONIZING_REMORSE_STATS_KEY,
    SERPENT_CAPABILITY,
    SERPENT_EVENT,
    SERPENT_OP,
    SERPENT_STATS_KEY,
    AgonizingRemorseIntent,
    SerpentOfYawningDepthsStaticIntent,
    agonizing_remorse_candidates,
    bind_p2_b7_20_effect,
    can_block_under_serpent_of_yawning_depths,
    filter_legal_blockers_for_serpent,
    serpent_of_yawning_depths_applies,
)
from tests.common import resolve_pinned_card_db

SERPENT_OID = "d31c6043-e005-4efe-9aa7-d82cb122eebe"
REMORSE_OID = "1267dfda-eb1a-4963-9fe3-fa619d924d7a"
BEAR_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
SWAMP_OID = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"
BOLT_OID = "4457ed35-7c10-48c8-9776-456485fdf070"
OCTOPUS_OID = "c181d2a4-5959-4409-9bd3-ecedf8ec9516"
KRAKEN_OID = "08e6c786-d553-4c23-9137-cfad84146739"
LEVIATHAN_OID = "131a7475-0b9e-46eb-9ade-fef1b9820184"

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_20.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    return GameState(
        game_id="test-p2-sb-320",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(object_id)
    else:
        state.players[owner].zones[zone] = [object_id]
    return card


def _make_stack_item(
    *,
    ref: str,
    controller: str,
    op: str,
    label: str,
    context_extra: dict | None = None,
) -> StackItem:
    ctx = {"effects": [{"op": op}]}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=ref,
        stack_id="1",
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=None,
        context=ctx,
    )


class TestP2Sb320(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_oracle_text_p2_sb_320(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            set(by_name.keys()),
            {"Serpent of Yawning Depths", "Agonizing Remorse"},
        )
        for oid, name in (
            (SERPENT_OID, "Serpent of Yawning Depths"),
            (REMORSE_OID, "Agonizing Remorse"),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            exact = handler["nodes"][0]["match"]["exact_material"]
            self.assertEqual(exact, rec.oracle_text)

    def test_registry_handlers_and_metadata_p2_sb_320(self) -> None:
        reg = default_semantic_choice_registry()
        serpent_handler = reg.handler_for_operation(SERPENT_OP)
        remorse_handler = reg.handler_for_operation(AGONIZING_REMORSE_OP)
        self.assertIsNotNone(serpent_handler)
        self.assertIsNotNone(remorse_handler)
        for handler, expected_op, expected_cap in (
            (serpent_handler, SERPENT_OP, SERPENT_CAPABILITY),
            (remorse_handler, AGONIZING_REMORSE_OP, AGONIZING_REMORSE_CAPABILITY),
        ):
            self.assertEqual(handler.operation, expected_op)
            self.assertEqual(handler.capability, expected_cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_serpent_restricts_sea_monster_blockers_p2_sb_320(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        serpent = _add_card(
            state,
            object_id="1",
            ref="serpent-1",
            oracle_id=SERPENT_OID,
            printed_name="Serpent of Yawning Depths",
            zone="battlefield",
            owner="p1",
        )
        kraken = _add_card(
            state,
            object_id="2",
            ref="kraken-1",
            oracle_id=KRAKEN_OID,
            printed_name="Kraken Hatchling",
            zone="battlefield",
            owner="p1",
        )
        p1_bear = _add_card(
            state,
            object_id="3",
            ref="bear-p1",
            oracle_id=BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        opp_bear = _add_card(
            state,
            object_id="4",
            ref="bear-p2",
            oracle_id=BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        opp_octopus = _add_card(
            state,
            object_id="5",
            ref="octopus-p2",
            oracle_id=OCTOPUS_OID,
            printed_name="Giant Octopus",
            zone="battlefield",
            owner="p2",
        )
        opp_leviathan = _add_card(
            state,
            object_id="6",
            ref="leviathan-p2",
            oracle_id=LEVIATHAN_OID,
            printed_name="Stormtide Leviathan",
            zone="battlefield",
            owner="p2",
        )
        opp_added = _add_card(
            state,
            object_id="7",
            ref="changeling-p2",
            oracle_id=BEAR_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            annotations={"added_subtypes": ["serpent"]},
        )

        # Restriction applies to p1's Serpent and Kraken, not p1's Bear or p2's Octopus.
        self.assertTrue(serpent_of_yawning_depths_applies(sink, serpent))
        self.assertTrue(serpent_of_yawning_depths_applies(sink, kraken))
        self.assertFalse(serpent_of_yawning_depths_applies(sink, p1_bear))
        self.assertFalse(serpent_of_yawning_depths_applies(sink, opp_octopus))

        # Blockers against p1's Kraken: only sea monsters (and added-subtype serpent) may block.
        self.assertFalse(can_block_under_serpent_of_yawning_depths(sink, kraken, opp_bear))
        self.assertTrue(can_block_under_serpent_of_yawning_depths(sink, kraken, opp_octopus))
        self.assertTrue(can_block_under_serpent_of_yawning_depths(sink, kraken, opp_leviathan))
        self.assertTrue(can_block_under_serpent_of_yawning_depths(sink, kraken, opp_added))

        filtered = filter_legal_blockers_for_serpent(
            sink,
            kraken,
            (opp_bear, opp_octopus, opp_leviathan, opp_added),
        )
        self.assertEqual(
            [c.ref for c in filtered],
            ["octopus-p2", "leviathan-p2", "changeling-p2"],
        )

        # Non-sea-monster attacker (Grizzly Bears) can still be blocked by Grizzly Bears.
        self.assertTrue(can_block_under_serpent_of_yawning_depths(sink, p1_bear, opp_bear))

        # Inactive when Serpent is in graveyard.
        serpent.zone = "graveyard"
        self.assertFalse(serpent_of_yawning_depths_applies(sink, kraken))
        self.assertTrue(can_block_under_serpent_of_yawning_depths(sink, kraken, opp_bear))

    def test_serpent_handler_and_intent_execution_p2_sb_320(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="serpent-1",
            oracle_id=SERPENT_OID,
            printed_name="Serpent of Yawning Depths",
            zone="battlefield",
            owner="p1",
        )
        item = _make_stack_item(
            ref="stack-serpent",
            controller="p1",
            op=SERPENT_OP,
            label="Serpent of Yawning Depths",
        )
        bound = bind_p2_b7_20_effect(sink, item, {"op": SERPENT_OP})
        self.assertIsNotNone(bound)
        handler = default_semantic_choice_registry().handler_for_operation(SERPENT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, SerpentOfYawningDepthsStaticIntent)
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["active"])
        self.assertEqual(len(state.players["p1"].stats[SERPENT_STATS_KEY]), 1)
        self.assertEqual(sink.logs[-1][1], SERPENT_EVENT)

    def test_agonizing_remorse_choose_nonland_from_hand_p2_sb_320(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        state.players["p1"].life = 20
        state.players["p2"].life = 20

        _add_card(
            state,
            object_id="10",
            ref="opp-hand-bolt",
            oracle_id=BOLT_OID,
            printed_name="Lightning Bolt",
            zone="hand",
            owner="p2",
        )
        _add_card(
            state,
            object_id="11",
            ref="opp-hand-island",
            oracle_id=ISLAND_OID,
            printed_name="Island",
            zone="hand",
            owner="p2",
        )
        _add_card(
            state,
            object_id="12",
            ref="opp-gy-swamp",
            oracle_id=SWAMP_OID,
            printed_name="Swamp",
            zone="graveyard",
            owner="p2",
        )

        revealed, hand_nonland, gy, legal = agonizing_remorse_candidates(sink, "p2")
        self.assertEqual(revealed, ("opp-hand-bolt", "opp-hand-island"))
        self.assertEqual(hand_nonland, ("opp-hand-bolt",))
        self.assertEqual(gy, ("opp-gy-swamp",))
        self.assertEqual(legal, ("opp-hand-bolt", "opp-gy-swamp"))

        item = _make_stack_item(
            ref="stack-remorse-1",
            controller="p1",
            op=AGONIZING_REMORSE_OP,
            label="Agonizing Remorse",
        )
        bound = bind_p2_b7_20_effect(sink, item, {"op": AGONIZING_REMORSE_OP})
        self.assertEqual(bound["target_opponent"], "p2")

        handler = default_semantic_choice_registry().handler_for_operation(
            AGONIZING_REMORSE_OP
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            prep.request.choice.legal_refs,
            ("opp-hand-bolt", "opp-gy-swamp"),
        )
        self.assertEqual(
            prep.request.public_context["revealed_hand_refs"],
            ("opp-hand-bolt", "opp-hand-island"),
        )

        # Illegal choice (land in hand) is rejected.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                prep.continuation_effect,
                prep.request,
                {"chosen_ref": "opp-hand-island"},
            )

        completion = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"chosen_ref": "opp-hand-bolt"},
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, AgonizingRemorseIntent)
        self.assertEqual(intent.chosen_zone, "hand")

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["exiled_ref"], "opp-hand-bolt")
        self.assertEqual(details["exiled_from_zone"], "hand")
        self.assertEqual(state.cards["10"].zone, "exile")
        self.assertNotIn("10", state.players["p2"].zones["hand"])
        self.assertIn("10", state.players["p2"].zones["exile"])
        self.assertEqual(state.players["p1"].life, 19)
        self.assertEqual(state.players["p2"].life, 20)
        self.assertEqual(len(state.players["p1"].stats[AGONIZING_REMORSE_STATS_KEY]), 1)
        self.assertEqual(sink.logs[-1][1], AGONIZING_REMORSE_EVENT)

    def test_agonizing_remorse_choose_land_from_graveyard_p2_sb_320(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        state.players["p1"].life = 20
        _add_card(
            state,
            object_id="20",
            ref="opp-hand-island",
            oracle_id=ISLAND_OID,
            printed_name="Island",
            zone="hand",
            owner="p2",
        )
        _add_card(
            state,
            object_id="21",
            ref="opp-gy-swamp",
            oracle_id=SWAMP_OID,
            printed_name="Swamp",
            zone="graveyard",
            owner="p2",
        )
        item = _make_stack_item(
            ref="stack-remorse-2",
            controller="p1",
            op=AGONIZING_REMORSE_OP,
            label="Agonizing Remorse",
            context_extra={"target_opponent": "p2"},
        )
        bound = bind_p2_b7_20_effect(sink, item, {"op": AGONIZING_REMORSE_OP})
        handler = default_semantic_choice_registry().handler_for_operation(
            AGONIZING_REMORSE_OP
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("opp-gy-swamp",))
        completion = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            "opp-gy-swamp",
        )
        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(details["exiled_ref"], "opp-gy-swamp")
        self.assertEqual(details["exiled_from_zone"], "graveyard")
        self.assertEqual(state.cards["21"].zone, "exile")
        self.assertEqual(state.players["p1"].life, 19)

    def test_agonizing_remorse_no_legal_card_still_loses_life_p2_sb_320(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        state.players["p1"].life = 20
        _add_card(
            state,
            object_id="30",
            ref="opp-only-island",
            oracle_id=ISLAND_OID,
            printed_name="Island",
            zone="hand",
            owner="p2",
        )
        item = _make_stack_item(
            ref="stack-remorse-3",
            controller="p1",
            op=AGONIZING_REMORSE_OP,
            label="Agonizing Remorse",
            context_extra={"target_opponent": "p2"},
        )
        bound = bind_p2_b7_20_effect(sink, item, {"op": AGONIZING_REMORSE_OP})
        handler = default_semantic_choice_registry().handler_for_operation(
            AGONIZING_REMORSE_OP
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertIsNone(details["exiled_ref"])
        self.assertEqual(details["reason"], "no_legal_card")
        self.assertEqual(details["life_lost"], 1)
        self.assertEqual(state.players["p1"].life, 19)
        self.assertEqual(state.cards["30"].zone, "hand")


if __name__ == "__main__":
    unittest.main()
