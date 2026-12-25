"""Unit tests for Briarbridge Patrol and Burn from Within runtime and choice handlers."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry
from quorune.semantic_choices.clue_end_step_and_exile_burn import (
    BriarbridgeEndStepChoiceHandler,
    BriarbridgeInvestigateChoiceHandler,
    BurnFromWithinChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.clue_end_step_and_exile_burn import (
    BRIARBRIDGE_END_STEP_CAPABILITY,
    BRIARBRIDGE_INVESTIGATE_CAPABILITY,
    BRIARBRIDGE_PATROL_ORACLE_ID,
    BURN_FROM_WITHIN_CAPABILITY,
    BURN_FROM_WITHIN_ORACLE_ID,
    EXILE_ON_DEATH_ANNOTATION_KEY,
    INDESTRUCTIBLE_LOST_ANNOTATION_KEY,
    BriarbridgeEndStepPutCreatureIntent,
    BriarbridgeInvestigateIntent,
    BurnFromWithinIntent,
    bind_clue_end_step_and_exile_burn_effect,
    clues_sacrificed_this_turn,
    execute_clue_end_step_and_exile_burn_intent,
    has_lost_indestructible_this_turn,
    is_clue_artifact,
    record_clue_sacrifice,
    resolve_death_destination,
    should_exile_on_death_this_turn,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_stack_item

FRAGMENT_PATH = (
    Path(__file__).resolve().parents[1]
    / "local"
    / "cap-fragments"
    / "clue_end_step_and_exile_burn.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase=str(getattr(self.state, "phase", "main1") or "main1"),
                step=str(getattr(self.state, "step", "main1") or "main1"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 7,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-clue-cheating-burn",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = 1
    state.phase = "combat"
    state.step = "combat_damage"
    return state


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
    type_line: str = "",
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    if type_line and "type_line" not in ann:
        ann["type_line"] = type_line
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(ref: str, controller: str, context: dict | None = None) -> StackItem:
    return make_stack_item(
        stack_id=f"stack-{ref}",
        ref=ref,
        controller=controller,
        label=ref,
        source_object_id=ref,
        context=dict(context or {}),
    )


def _cloned_registry_with_fragment() -> CapabilityRegistry:
    rules_dir = Path(__file__).resolve().parents[1] / "quorune" / "rules"
    manifest = json.loads((rules_dir / "capability-registry.json").read_text(encoding="utf-8"))
    all_caps: list[dict] = []
    existing_ids: set[str] = set()
    for shard in manifest["shards"]:
        sdata = json.loads((rules_dir / shard["path"]).read_text(encoding="utf-8"))
        for entry in sdata["capabilities"]:
            cid = entry["id"]
            if cid not in existing_ids:
                existing_ids.add(cid)
                all_caps.append(entry)
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    for entry in frag["capabilities"]:
        cid = entry["id"]
        if cid not in existing_ids:
            existing_ids.add(cid)
            all_caps.append(entry)
    doc = {
        "schema_version": manifest["schema_version"],
        "registry_version": manifest["registry_version"],
        "effective_date": manifest["effective_date"],
        "source_sha256": manifest["source_sha256"],
        "profiles": manifest["profiles"],
        "aggregates": manifest.get("aggregates", []),
        "capabilities": all_caps,
    }
    return CapabilityRegistry(doc)


class TestClueEndStepAndExileBurn(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_oracle_compilation_wires_both_cards_exact(self) -> None:
        if not FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {FRAGMENT_PATH}")
        reg = _cloned_registry_with_fragment()
        expected = {
            BRIARBRIDGE_PATROL_ORACLE_ID: {
                "front:n1": (
                    "briarbridge-patrol-damage-investigate-v1",
                    (BRIARBRIDGE_INVESTIGATE_CAPABILITY,),
                ),
                "front:n2": (
                    "briarbridge-patrol-end-step-clue-cheating-v1",
                    (BRIARBRIDGE_END_STEP_CAPABILITY,),
                ),
            },
            BURN_FROM_WITHIN_ORACLE_ID: {
                "front:n1": (
                    "burn-from-within-exile-burn-v1",
                    (BURN_FROM_WITHIN_CAPABILITY,),
                ),
            },
        }
        for oid, node_map in expected.items():
            record = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(record)
            ir = compile_oracle_card(record, capability_registry=reg)
            for face in ir.faces:
                res_by_id = {r.residual_id: r for r in face.residuals}
                for node in face.nodes:
                    self.assertIn(node.node_id, node_map)
                    tpl_id, cap_deps = node_map[node.node_id]
                    self.assertEqual(node.template_id, tpl_id)
                    self.assertEqual(node.capability_dependencies, cap_deps)
                    if not node.exact:
                        for rid in node.residual_ids:
                            self.assertEqual(
                                res_by_id[rid].blockers,
                                ("capability:evidence_index:unverified",),
                            )

    def test_briarbridge_damage_single_creature_investigates(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        patrol = _add_card(
            state,
            object_id="patrol-1",
            ref="ref-patrol",
            oracle_id=BRIARBRIDGE_PATROL_ORACLE_ID,
            printed_name="Briarbridge Patrol",
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Human Warrior",
        )
        item = _make_stack_item(
            patrol.ref,
            "p1",
            context={"damaged_creature_refs": ["ref-blocker-1"], "batch_key": "b1"},
        )
        bound = bind_clue_end_step_and_exile_burn_effect(
            sink, item, {"op": "briarbridge_patrol_damage_investigate"}
        )
        self.assertIsNotNone(bound)
        prep = BriarbridgeInvestigateChoiceHandler().prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_clue_end_step_and_exile_burn_intent(
            sink, prep.preparation_intents[0]
        )
        self.assertTrue(details["triggered"])
        self.assertEqual(len(details["created_clue_refs"]), 1)
        clue = next(c for c in state.cards.values() if c.ref == details["created_clue_refs"][0])
        self.assertTrue(is_clue_artifact(sink, clue))

    def test_briarbridge_damage_multiple_creatures_triggers_once_per_batch(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="patrol-1",
            ref="ref-patrol",
            oracle_id=BRIARBRIDGE_PATROL_ORACLE_ID,
            printed_name="Briarbridge Patrol",
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Human Warrior",
        )
        first = BriarbridgeInvestigateIntent(
            controller="p1",
            source_ref="ref-patrol",
            damaged_creature_refs=("ref-c1", "ref-c2"),
            batch_key="combat-dmg-1",
            is_combat_damage=True,
        )
        second = BriarbridgeInvestigateIntent(
            controller="p1",
            source_ref="ref-patrol",
            damaged_creature_refs=("ref-c2",),
            batch_key="combat-dmg-1",
            is_combat_damage=True,
        )
        _, d1 = execute_clue_end_step_and_exile_burn_intent(sink, first)
        _, d2 = execute_clue_end_step_and_exile_burn_intent(sink, second)
        self.assertTrue(d1["triggered"])
        self.assertEqual(len(d1["created_clue_refs"]), 1)
        self.assertFalse(d2["triggered"])
        self.assertEqual(d2["reason"], "already_triggered_this_batch")

    def test_briarbridge_damage_no_creatures_does_not_trigger(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        intent = BriarbridgeInvestigateIntent(
            controller="p1",
            source_ref="ref-patrol",
            damaged_creature_refs=(),
            batch_key="combat-dmg-empty",
        )
        _, details = execute_clue_end_step_and_exile_burn_intent(sink, intent)
        self.assertFalse(details["triggered"])
        self.assertEqual(details["reason"], "no_creatures_damaged")

    def test_briarbridge_end_step_fewer_than_three_clues_does_not_trigger(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        record_clue_sacrifice(sink, "p1", object_id="clue-1")
        record_clue_sacrifice(sink, "p1", object_id="clue-2")
        self.assertEqual(clues_sacrificed_this_turn(sink, "p1"), 2)
        item = _make_stack_item("ref-patrol", "p1")
        prep = BriarbridgeEndStepChoiceHandler().prepare(
            sink, item, {"op": "briarbridge_patrol_end_step_put_creature", "controller": "p1"}
        )
        self.assertIsNone(prep.request)
        _, details = execute_clue_end_step_and_exile_burn_intent(
            sink, prep.preparation_intents[0]
        )
        self.assertEqual(details["reason"], "intervening_if_not_met")

    def test_briarbridge_end_step_deduplicates_same_clue_object_id(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        self.assertTrue(record_clue_sacrifice(sink, "p1", object_id="clue-1"))
        self.assertFalse(record_clue_sacrifice(sink, "p1", object_id="clue-1"))
        self.assertTrue(record_clue_sacrifice(sink, "p1", object_id="clue-2"))
        self.assertEqual(clues_sacrificed_this_turn(sink, "p1"), 2)

    def test_briarbridge_end_step_three_clues_puts_creature_on_battlefield(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        record_clue_sacrifice(sink, "p1", object_id="clue-1", reason="own_ability")
        record_clue_sacrifice(sink, "p1", object_id="clue-2", reason="krark_clan", is_token=True)
        record_clue_sacrifice(sink, "p1", object_id="clue-3", reason="other_cost", is_token=False)
        giant = _add_card(
            state,
            object_id="giant-1",
            ref="ref-giant",
            oracle_id="fake-giant",
            printed_name="Big Creature",
            zone="hand",
            owner="p1",
            type_line="Creature \u2014 Giant",
        )
        item = _make_stack_item("ref-patrol", "p1")
        handler = BriarbridgeEndStepChoiceHandler()
        prep = handler.prepare(
            sink, item, {"op": "briarbridge_patrol_end_step_put_creature", "controller": "p1"}
        )
        self.assertIsNotNone(prep.request)
        self.assertIn(giant.ref, prep.request.choice.legal_refs)
        completion = handler.complete(sink, prep.continuation_effect, {"selected_card_ref": giant.ref})
        _, details = execute_clue_end_step_and_exile_burn_intent(sink, completion.intents[0])
        self.assertEqual(details["reason"], "put_creature_onto_battlefield")
        self.assertEqual(giant.zone, "battlefield")

    def test_briarbridge_end_step_decline_leaves_creature_in_hand(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        for i in range(3):
            record_clue_sacrifice(sink, "p1", object_id=f"clue-{i}")
        giant = _add_card(
            state,
            object_id="giant-1",
            ref="ref-giant",
            oracle_id="fake-giant",
            printed_name="Big Creature",
            zone="hand",
            owner="p1",
            type_line="Creature \u2014 Giant",
        )
        item = _make_stack_item("ref-patrol", "p1")
        handler = BriarbridgeEndStepChoiceHandler()
        prep = handler.prepare(
            sink, item, {"op": "briarbridge_patrol_end_step_put_creature", "controller": "p1"}
        )
        completion = handler.complete(sink, prep.continuation_effect, {"selected_card_ref": []})
        _, details = execute_clue_end_step_and_exile_burn_intent(sink, completion.intents[0])
        self.assertEqual(details["reason"], "declined")
        self.assertEqual(giant.zone, "hand")

    def test_briarbridge_end_step_counts_nontoken_and_any_reason_sacrifices(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        # Non-token Clue sacrificed before Briarbridge Patrol enters counts toward threshold.
        record_clue_sacrifice(sink, "p1", object_id="wrench-1", is_token=False, reason="sacrifice_cost")
        record_clue_sacrifice(sink, "p1", object_id="clue-tok-1", is_token=True, reason="clue_ability")
        record_clue_sacrifice(sink, "p1", object_id="clue-tok-2", is_token=True, reason="edict")
        self.assertEqual(clues_sacrificed_this_turn(sink, "p1"), 3)
        # Turn 2 resets count
        state.turn_sequence = 2
        self.assertEqual(clues_sacrificed_this_turn(sink, "p1"), 0)

    def test_burn_from_within_creature_loses_indestructible_and_exiles_on_death(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        target = _add_card(
            state,
            object_id="god-1",
            ref="ref-god",
            oracle_id="fake-god",
            printed_name="Indestructible Creature",
            zone="battlefield",
            owner="p2",
            type_line="Creature \u2014 God",
            annotations={"keywords": ["Indestructible"]},
        )
        intent = BurnFromWithinIntent(
            controller="p1",
            source_ref="ref-burn",
            target_kind="creature",
            target_ref=target.ref,
            amount=5,
        )
        _, details = execute_clue_end_step_and_exile_burn_intent(sink, intent)
        self.assertEqual(details["actual_damage"], 5)
        self.assertTrue(details["lost_indestructible"])
        self.assertTrue(details["exile_on_death"])
        self.assertEqual(target.marked_damage, 5)
        self.assertTrue(has_lost_indestructible_this_turn(sink, target.ref))
        self.assertTrue(should_exile_on_death_this_turn(sink, target.ref))
        self.assertEqual(resolve_death_destination(sink, target.ref), "exile")

    def test_burn_from_within_zero_damage_or_prevented_sets_no_riders(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        target = _add_card(
            state,
            object_id="god-1",
            ref="ref-god",
            oracle_id="fake-god",
            printed_name="Indestructible Creature",
            zone="battlefield",
            owner="p2",
            type_line="Creature \u2014 God",
        )
        for amount, prevented in ((0, 0), (4, 4)):
            intent = BurnFromWithinIntent(
                controller="p1",
                source_ref="ref-burn",
                target_kind="creature",
                target_ref=target.ref,
                amount=amount,
                prevented_amount=prevented,
            )
            _, details = execute_clue_end_step_and_exile_burn_intent(sink, intent)
            self.assertEqual(details["actual_damage"], 0)
            self.assertFalse(details["lost_indestructible"])
            self.assertFalse(details["exile_on_death"])
            self.assertNotIn(INDESTRUCTIBLE_LOST_ANNOTATION_KEY, target.annotations)
            self.assertNotIn(EXILE_ON_DEATH_ANNOTATION_KEY, target.annotations)
            self.assertEqual(resolve_death_destination(sink, target.ref), "graveyard")

    def test_burn_from_within_non_indestructible_creature_still_exiles_on_death(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        target = _add_card(
            state,
            object_id="bear-1",
            ref="ref-bear",
            oracle_id="fake-bear",
            printed_name="Plain Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature \u2014 Bear",
        )
        intent = BurnFromWithinIntent(
            controller="p1",
            source_ref="ref-burn",
            target_kind="creature",
            target_ref=target.ref,
            amount=1,
        )
        execute_clue_end_step_and_exile_burn_intent(sink, intent)
        self.assertEqual(resolve_death_destination(sink, target.ref), "exile")

    def test_burn_from_within_exile_applies_on_any_death_this_turn(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        target = _add_card(
            state,
            object_id="bear-1",
            ref="ref-bear",
            oracle_id="fake-bear",
            printed_name="Plain Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature \u2014 Bear",
        )
        execute_clue_end_step_and_exile_burn_intent(
            sink,
            BurnFromWithinIntent(
                controller="p1",
                source_ref="ref-burn",
                target_kind="creature",
                target_ref=target.ref,
                amount=1,
            ),
        )
        # Same turn: exiled even if killed by a later effect
        self.assertEqual(resolve_death_destination(sink, target.ref), "exile")
        # Next turn: rider expires
        state.turn_sequence = 2
        self.assertEqual(resolve_death_destination(sink, target.ref), "graveyard")
        self.assertFalse(has_lost_indestructible_this_turn(sink, target.ref))

    def test_burn_from_within_player_target_deals_damage(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        state.players["p2"].life = 40
        item = _make_stack_item("ref-burn", "p1")
        handler = BurnFromWithinChoiceHandler()
        prep = handler.prepare(
            sink,
            item,
            {"op": "burn_from_within", "controller": "p1", "amount": 6},
        )
        self.assertIsNotNone(prep.request)
        self.assertIn("player:p2", prep.request.choice.legal_refs)
        completion = handler.complete(
            sink, prep.continuation_effect, {"target_ref": "player:p2"}
        )
        _, details = execute_clue_end_step_and_exile_burn_intent(sink, completion.intents[0])
        self.assertEqual(details["reason"], "dealt_damage_to_player")
        self.assertEqual(state.players["p2"].life, 34)

    def test_burn_from_within_rejects_illegal_target(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item("ref-burn", "p1")
        handler = BurnFromWithinChoiceHandler()
        prep = handler.prepare(
            sink,
            item,
            {"op": "burn_from_within", "controller": "p1", "amount": 3},
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, prep.continuation_effect, {"target_ref": "bogus-ref"})

    def test_capability_fragment_ids_present(self) -> None:
        if not FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {FRAGMENT_PATH}")
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        ids = {entry["id"] for entry in frag["capabilities"]}
        self.assertEqual(
            ids,
            {
                BRIARBRIDGE_INVESTIGATE_CAPABILITY,
                BRIARBRIDGE_END_STEP_CAPABILITY,
                BURN_FROM_WITHIN_CAPABILITY,
            },
        )


if __name__ == "__main__":
    unittest.main()
