from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.damage_removal_purphoros_steer_choices import (
    PurphorosInterventionChoiceHandler,
    PurphorosInterventionTargetChoiceHandler,
    SteerClearChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_07_runtime import (
    P2_B6_21_INTENT_TYPES,
    PURPHOROS_END_STEP_SAC_EVENT,
    PURPHOROS_END_STEP_SAC_STATS_KEY,
    PURPHOROS_EVENT,
    PURPHOROS_MODE_DAMAGE,
    PURPHOROS_MODE_TOKEN,
    PURPHOROS_OP,
    PURPHOROS_ORACLE_ID,
    PURPHOROS_TARGET_OP,
    STEER_CLEAR_EVENT,
    STEER_CLEAR_MOUNT_SNAPSHOT_KEY,
    STEER_CLEAR_OP,
    STEER_CLEAR_ORACLE_ID,
    PurphorosInterventionDamageIntent,
    PurphorosInterventionTokenIntent,
    SteerClearDamageIntent,
    legal_purphoros_modes,
    legal_steer_clear_targets,
    resolve_purphoros_delayed_end_step_sacrifices,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

BEAR_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"  # Grizzly Bears
JACE_ORACLE_ID = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"  # Jace Beleren
MOUNT_ORACLE_ID = "165bdc68-1da0-47db-a069-978fc4c04b3f"  # Caustic Bronco (Snake Horse Mount)


def _make_harness(card_db: CardDatabase):
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for player in players.values():
        player.zones.setdefault("battlefield", [])
        player.zones.setdefault("graveyard", [])
        player.zones.setdefault("hand", [])
        player.zones.setdefault("stack", [])

    state = GameState(
        game_id="test_p2_sb_261",
        config=GameConfig(seed=42),
        players=players,
        turn_order=("p1", "p2"),
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = 1
    state.active_player = "p1"
    state.phase = "main1"
    state.step = "main"

    class _Host:
        def __init__(self, st, db):
            self.state = st
            self.card_db = db
            self.logs = []

        def _log(self, actor, code, summary, details):
            self.logs.append((actor, code, summary, dict(details)))

    return _Host(state, card_db)


def _add_card(
    host,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    annotations: dict | None = None,
    counters: dict | None = None,
):
    ctrl = controller or owner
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
    if counters is not None:
        card.counters = dict(counters)
    host.state.cards[object_id] = card
    host.state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2SB261(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_registrations_and_wire_spec_p2_sb_261(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIn(PURPHOROS_OP, registry.operations)
        self.assertIn(PURPHOROS_TARGET_OP, registry.operations)
        self.assertIn(STEER_CLEAR_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(PURPHOROS_OP),
            PurphorosInterventionChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(PURPHOROS_TARGET_OP),
            PurphorosInterventionTargetChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(STEER_CLEAR_OP),
            SteerClearChoiceHandler,
        )
        for cls in P2_B6_21_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)

        spec_path = Path(__file__).resolve().parents[1] / "quorune/compiler/p2_wire_specs/p2_b6_21.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.card_db.lookup(handler["card_name"])
            self.assertIsNotNone(rec)
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text,
            )

    def test_purphoros_token_mode_and_end_step_sacrifice_p2_sb_261(self) -> None:
        host = _make_harness(self.card_db)
        item = StackItem(
            ref="stack:purphoros:1",
            stack_id="1",
            label="Purphoros's Intervention",
            kind="spell",
            controller="p1",
            source_object_id="card_purphoros",
            context={"effects": [{"op": PURPHOROS_OP, "player": "$controller"}], "x_value": 4},
        )
        _, bound = _bind_original_occurrence_result(host, item, {"op": PURPHOROS_OP, "player": "$controller"})
        self.assertEqual(bound["x_value"], 4)

        handler = PurphorosInterventionChoiceHandler()
        prep = handler.prepare(host, item, bound)
        self.assertEqual(prep.request.choice.legal_values, (PURPHOROS_MODE_TOKEN,))

        completion = handler.complete(host, item, bound, {"mode": PURPHOROS_MODE_TOKEN})
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, PurphorosInterventionTokenIntent)

        _, result = execute_creation_intent(host, intent)
        self.assertEqual(result["mode"], PURPHOROS_MODE_TOKEN)
        self.assertEqual(result["power"], 4)
        self.assertEqual(result["toughness"], 1)
        self.assertEqual(result["keywords"], ("trample", "haste"))

        token = host.state.cards[result["token_object_id"]]
        self.assertTrue(token.is_token)
        self.assertEqual(token.zone, "battlefield")
        self.assertEqual(token.annotations["power"], 4)
        self.assertEqual(token.annotations["toughness"], 1)
        self.assertEqual(token.annotations["keywords"], ["trample", "haste"])
        self.assertEqual(len(host.state.players["p1"].stats[PURPHOROS_END_STEP_SAC_STATS_KEY]), 1)
        self.assertTrue(any(code == PURPHOROS_EVENT for _, code, _, _ in host.logs))

        sacrificed = resolve_purphoros_delayed_end_step_sacrifices(host, turn_sequence=1)
        self.assertEqual(sacrificed, (token.ref,))
        self.assertEqual(token.zone, "graveyard")
        self.assertNotIn(PURPHOROS_END_STEP_SAC_STATS_KEY, host.state.players["p1"].stats)
        self.assertTrue(any(code == PURPHOROS_END_STEP_SAC_EVENT for _, code, _, _ in host.logs))

    def test_purphoros_damage_mode_creature_and_planeswalker_p2_sb_261(self) -> None:
        host = _make_harness(self.card_db)
        bear = _add_card(
            host,
            object_id="bear_1",
            ref="card:bear:1",
            oracle_id=BEAR_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
        )
        jace = _add_card(
            host,
            object_id="jace_1",
            ref="card:jace:1",
            oracle_id=JACE_ORACLE_ID,
            printed_name="Jace Beleren",
            owner="p2",
            counters={"loyalty": 5},
        )
        item = StackItem(
            ref="stack:purphoros:2",
            stack_id="2",
            label="Purphoros's Intervention",
            kind="spell",
            controller="p1",
            source_object_id="card_purphoros",
            context={"effects": [{"op": PURPHOROS_OP}], "x_value": 3},
        )

        self.assertEqual(legal_purphoros_modes(host), (PURPHOROS_MODE_TOKEN, PURPHOROS_MODE_DAMAGE))

        mode_handler = PurphorosInterventionChoiceHandler()
        _, bound = _bind_original_occurrence_result(host, item, {"op": PURPHOROS_OP, "player": "$controller"})
        mode_comp = mode_handler.complete(host, item, bound, {"mode": PURPHOROS_MODE_DAMAGE})
        self.assertEqual(len(mode_comp.prepend_effects), 1)
        target_effect = mode_comp.prepend_effects[0]
        self.assertEqual(target_effect["op"], PURPHOROS_TARGET_OP)

        target_handler = PurphorosInterventionTargetChoiceHandler()
        prep_target = target_handler.prepare(host, item, target_effect)
        self.assertCountEqual(prep_target.request.choice.legal_refs, (bear.ref, jace.ref))

        comp_bear = target_handler.complete(host, item, target_effect, {"target_ref": bear.ref})
        self.assertIsInstance(comp_bear.intents[0], PurphorosInterventionDamageIntent)
        _, res_bear = execute_creation_intent(host, comp_bear.intents[0])
        self.assertEqual(res_bear["damage"], 6)
        self.assertEqual(bear.marked_damage, 6)

        comp_jace = target_handler.complete(host, item, target_effect, {"target_ref": jace.ref})
        _, res_jace = execute_creation_intent(host, comp_jace.intents[0])
        self.assertEqual(res_jace["damage"], 6)
        self.assertEqual(jace.counters["loyalty"], 0)

    def test_steer_clear_base_2_damage_and_target_legality_p2_sb_261(self) -> None:
        host = _make_harness(self.card_db)
        attacker = _add_card(
            host,
            object_id="bear_att",
            ref="card:bear:att",
            oracle_id=BEAR_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
        )
        blocker = _add_card(
            host,
            object_id="bear_blk",
            ref="card:bear:blk",
            oracle_id=BEAR_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
        )
        idle = _add_card(
            host,
            object_id="bear_idle",
            ref="card:bear:idle",
            oracle_id=BEAR_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
        )
        host.state.combat = SimpleNamespace(
            attackers={attacker.object_id: "p1"},
            blockers={attacker.object_id: [blocker.object_id]},
        )

        self.assertCountEqual(legal_steer_clear_targets(host), (attacker.ref, blocker.ref))

        item = StackItem(
            ref="stack:steer:1",
            stack_id="3",
            label="Steer Clear",
            kind="spell",
            controller="p1",
            source_object_id="card_steer",
            context={"effects": [{"op": STEER_CLEAR_OP}]},
        )
        _, bound = _bind_original_occurrence_result(host, item, {"op": STEER_CLEAR_OP, "player": "$controller"})
        self.assertFalse(bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])

        handler = SteerClearChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, bound, {"target_ref": idle.ref})

        comp = handler.complete(host, item, bound, {"target_ref": attacker.ref})
        self.assertIsInstance(comp.intents[0], SteerClearDamageIntent)
        _, result = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(result["damage"], 2)
        self.assertFalse(result["controlled_mount_as_cast"])
        self.assertEqual(attacker.marked_damage, 2)
        self.assertTrue(any(code == STEER_CLEAR_EVENT for _, code, _, _ in host.logs))

    def test_steer_clear_mount_cast_time_snapshot_deals_4_even_if_mount_leaves_p2_sb_261(self) -> None:
        host = _make_harness(self.card_db)
        mount = _add_card(
            host,
            object_id="mount_1",
            ref="card:mount:1",
            oracle_id=MOUNT_ORACLE_ID,
            printed_name="Caustic Bronco",
            owner="p1",
        )
        blocker = _add_card(
            host,
            object_id="bear_blk2",
            ref="card:bear:blk2",
            oracle_id=BEAR_ORACLE_ID,
            printed_name="Grizzly Bears",
            owner="p2",
        )
        host.state.combat = SimpleNamespace(
            attackers={},
            blockers={"some_attacker": [blocker.object_id]},
        )

        item = StackItem(
            ref="stack:steer:2",
            stack_id="4",
            label="Steer Clear",
            kind="spell",
            controller="p1",
            source_object_id="card_steer_2",
            context={"effects": [{"op": STEER_CLEAR_OP}]},
        )
        _, bound = _bind_original_occurrence_result(host, item, {"op": STEER_CLEAR_OP, "player": "$controller"})
        self.assertTrue(bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])

        # Mount leaves the battlefield before resolution; cast-time snapshot stays True (CR 608.2h).
        mount.zone = "graveyard"
        host.state.players["p1"].zones["battlefield"].remove(mount.object_id)
        host.state.players["p1"].zones["graveyard"].append(mount.object_id)

        handler = SteerClearChoiceHandler()
        comp = handler.complete(host, item, bound, {"target_ref": blocker.ref})
        _, result = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(result["damage"], 4)
        self.assertTrue(result["controlled_mount_as_cast"])
        self.assertEqual(blocker.marked_damage, 4)


if __name__ == "__main__":
    unittest.main()
