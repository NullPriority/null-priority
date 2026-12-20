"""Unit tests for P2 Stage B batch ``p2-sb-180`` (``p2-b4-60``).

Cards covered:
1. Ray of Command (``adf41d29-403d-4936-9689-3148d103e700``)
2. Ruhan of the Fomori (``82d109ea-3421-46eb-9bbf-f7f28b548ea6``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.static_control_ray_ruhan_choices import (
    RayOfCommandChoiceHandler,
    RuhanOfTheFomoriChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_04_runtime import (
    RAY_OF_COMMAND_EVENT,
    RAY_OF_COMMAND_OP,
    RAY_OF_COMMAND_ORACLE_ID,
    RAY_OF_COMMAND_STATS_KEY,
    RAY_OF_COMMAND_TAP_EVENT,
    RUHAN_EVENT,
    RUHAN_OP,
    RUHAN_ORACLE_ID,
    RUHAN_STATS_KEY,
    RayOfCommandIntent,
    RuhanOfTheFomoriIntent,
    bind_p2_b4_60_effect,
    clear_ruhan_attack_requirement,
    evaluate_ruhan_attack_requirement,
    expire_ray_of_command_at_cleanup,
    handle_ray_of_command_control_loss,
    legal_ray_of_command_targets,
)


def _make_engine(seed: int = 180) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        name="Test Deck",
        entries=(
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 99, "mainboard"),
        ),
        commanders=("Isamaru, Hound of Konda",),
    )
    return CommanderEngine.create(
        db,
        {
            "p1": deck,
            "p2": deck,
            "p3": deck,
        },
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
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
        tapped=tapped,
    )
    engine.state.cards[object_id] = card
    zone_list = engine.state.players[owner].zones.get(zone)
    if isinstance(zone_list, list) and object_id not in zone_list:
        zone_list.append(object_id)
    return card


def _ctx(engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
    return SimpleNamespace(state=engine.state, actor=actor, card_db=engine.card_db)


class TestP2Sb180(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_180(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_60.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)

        db = CardDatabase(resolve_pinned_card_db())
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = db.lookup(handler["card_name"])
            self.assertIsNotNone(rec)
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text.strip(),
            )

        registry = default_semantic_choice_registry()
        self.assertIn(RAY_OF_COMMAND_OP, registry.operations)
        self.assertIn(RUHAN_OP, registry.operations)
        ray_handler = registry.handler_for_operation(RAY_OF_COMMAND_OP)
        ruhan_handler = registry.handler_for_operation(RUHAN_OP)
        self.assertIsInstance(ray_handler, RayOfCommandChoiceHandler)
        self.assertIsInstance(ruhan_handler, RuhanOfTheFomoriChoiceHandler)
        self.assertEqual(ray_handler.face_names, frozenset({"Ray of Command"}))
        self.assertEqual(ruhan_handler.face_names, frozenset({"Ruhan of the Fomori"}))
        self.assertIn(RayOfCommandIntent, CREATION_INTENT_TYPES)
        self.assertIn(RuhanOfTheFomoriIntent, CREATION_INTENT_TYPES)

        ray_item = StackItem(
            ref="stk_ray_1",
            stack_id="101",
            label="Ray of Command",
            kind="spell",
            controller="p1",
            source_object_id="9001",
            context={"effects": [{"op": RAY_OF_COMMAND_OP, "p2_b4_60_version": 1}], "target_ref": "obj_opp_1"},
        )
        bound_ray = bind_p2_b4_60_effect(
            _ctx(_make_engine()),
            ray_item,
            {"op": RAY_OF_COMMAND_OP, "p2_b4_60_version": 1},
        )
        self.assertIsNotNone(bound_ray)
        self.assertEqual(bound_ray["_actor"], "p1")
        self.assertEqual(bound_ray["target_ref"], "obj_opp_1")

        ruhan_item = StackItem(
            ref="stk_ruhan_1",
            stack_id="102",
            label="Ruhan of the Fomori",
            kind="trigger",
            controller="p1",
            card_object_id=None,
            source_object_id="9002",
            context={"effects": [{"op": RUHAN_OP, "p2_b4_60_version": 1}], "chosen_opponent": "p2"},
        )
        bound_ruhan = bind_p2_b4_60_effect(
            _ctx(_make_engine()),
            ruhan_item,
            {"op": RUHAN_OP, "p2_b4_60_version": 1},
        )
        self.assertIsNotNone(bound_ruhan)
        self.assertEqual(bound_ruhan["chosen_opponent"], "p2")

    def test_ray_of_command_untap_steal_haste_and_cleanup_tap_p2_sb_180(self) -> None:
        engine = _make_engine(seed=180)
        isamaru_oid = engine.card_db.lookup("Isamaru, Hound of Konda").oracle_id
        ray_card = _add_card(
            engine,
            object_id="obj_ray_1",
            ref="ref_ray_1",
            oracle_id=RAY_OF_COMMAND_ORACLE_ID,
            printed_name="Ray of Command",
            zone="stack",
            owner="p1",
        )
        target = _add_card(
            engine,
            object_id="obj_opp_tapped",
            ref="ref_opp_tapped",
            oracle_id=isamaru_oid,
            printed_name="Isamaru, Hound of Konda",
            zone="battlefield",
            owner="p2",
            tapped=True,
        )

        handler = RayOfCommandChoiceHandler()
        effect = {
            "op": RAY_OF_COMMAND_OP,
            "p2_b4_60_version": 1,
            "_actor": "p1",
            "_source_ref": ray_card.ref,
        }
        prep = handler.prepare(effect, _ctx(engine, "p1"))
        self.assertIsNotNone(prep.request)
        self.assertIn(target.ref, prep.request.choice.legal_refs)

        comp = handler.complete(effect, {"target_ref": target.ref}, _ctx(engine, "p1"))
        self.assertEqual(len(comp.intents), 1)
        code, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(code, RAY_OF_COMMAND_EVENT)
        self.assertTrue(details["resolved"])
        self.assertTrue(details["was_tapped"])
        self.assertFalse(target.tapped)
        self.assertEqual(target.controller, "p1")
        self.assertIn("haste", target.annotations.get("temporary_keywords", []))

        riders = engine.state.players["p1"].stats[RAY_OF_COMMAND_STATS_KEY]
        self.assertEqual(len(riders), 1)
        self.assertTrue(riders[0]["active"])

        cleanup_results = expire_ray_of_command_at_cleanup(engine)
        self.assertEqual(len(cleanup_results), 1)
        self.assertTrue(cleanup_results[0]["tapped"])
        self.assertEqual(target.controller, "p2")
        self.assertTrue(target.tapped)
        self.assertNotIn("haste", target.annotations.get("temporary_keywords", []))
        self.assertFalse(riders[0]["active"])
        self.assertTrue(riders[0]["delayed_trigger_fired"])
        self.assertEqual(riders[0]["ended_reason"], "cleanup")
        self.assertTrue(any(ev.code == RAY_OF_COMMAND_TAP_EVENT for ev in engine.state.events))

    def test_ray_of_command_untapped_target_and_targetability_p2_sb_180(self) -> None:
        engine = _make_engine(seed=181)
        isamaru_oid = engine.card_db.lookup("Isamaru, Hound of Konda").oracle_id
        own_creature = _add_card(
            engine,
            object_id="obj_own_1",
            ref="ref_own_1",
            oracle_id=isamaru_oid,
            printed_name="Isamaru, Hound of Konda",
            zone="battlefield",
            owner="p1",
            tapped=False,
        )
        opp_untapped = _add_card(
            engine,
            object_id="obj_opp_untapped",
            ref="ref_opp_untapped",
            oracle_id=isamaru_oid,
            printed_name="Isamaru, Hound of Konda",
            zone="battlefield",
            owner="p2",
            tapped=False,
        )
        opp_hexproof = _add_card(
            engine,
            object_id="obj_opp_hex",
            ref="ref_opp_hex",
            oracle_id=isamaru_oid,
            printed_name="Isamaru, Hound of Konda",
            zone="battlefield",
            owner="p2",
            annotations={"hexproof": True},
        )
        opp_shroud = _add_card(
            engine,
            object_id="obj_opp_shroud",
            ref="ref_opp_shroud",
            oracle_id=isamaru_oid,
            printed_name="Isamaru, Hound of Konda",
            zone="battlefield",
            owner="p3",
            annotations={"shroud": True},
        )
        opp_prot_blue = _add_card(
            engine,
            object_id="obj_opp_prot",
            ref="ref_opp_prot",
            oracle_id=isamaru_oid,
            printed_name="Isamaru, Hound of Konda",
            zone="battlefield",
            owner="p3",
            annotations={"protection": ["blue"]},
        )

        legal = legal_ray_of_command_targets(_ctx(engine, "p1"), "p1")
        self.assertIn(opp_untapped.ref, legal)
        self.assertNotIn(own_creature.ref, legal)
        self.assertNotIn(opp_hexproof.ref, legal)
        self.assertNotIn(opp_shroud.ref, legal)
        self.assertNotIn(opp_prot_blue.ref, legal)

        handler = RayOfCommandChoiceHandler()
        effect = {"op": RAY_OF_COMMAND_OP, "p2_b4_60_version": 1, "_actor": "p1", "_source_ref": "ref_ray"}
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"target_ref": opp_hexproof.ref}, _ctx(engine, "p1"))

    def test_ray_of_command_early_control_loss_and_fizzle_p2_sb_180(self) -> None:
        engine = _make_engine(seed=182)
        isamaru_oid = engine.card_db.lookup("Isamaru, Hound of Konda").oracle_id
        target = _add_card(
            engine,
            object_id="obj_opp_steal",
            ref="ref_opp_steal",
            oracle_id=isamaru_oid,
            printed_name="Isamaru, Hound of Konda",
            zone="battlefield",
            owner="p2",
            tapped=True,
        )
        execute_creation_intent(
            engine,
            RayOfCommandIntent(
                actor="p1",
                source_ref="ref_ray_2",
                target_ref=target.ref,
                turn_sequence=1,
            ),
        )
        self.assertEqual(target.controller, "p1")
        self.assertFalse(target.tapped)

        loss_results = handle_ray_of_command_control_loss(engine, target.ref, "p3")
        self.assertEqual(len(loss_results), 1)
        self.assertEqual(target.controller, "p3")
        self.assertTrue(target.tapped)
        self.assertEqual(loss_results[0]["ended_reason"], "control_changed")

        cleanup_after = expire_ray_of_command_at_cleanup(engine)
        self.assertEqual(cleanup_after, [])

        # Fizzle when target has already left the battlefield.
        target.zone = "graveyard"
        code, fizzle = execute_creation_intent(
            engine,
            RayOfCommandIntent(
                actor="p1",
                source_ref="ref_ray_3",
                target_ref=target.ref,
                turn_sequence=1,
            ),
        )
        self.assertEqual(code, RAY_OF_COMMAND_EVENT)
        self.assertFalse(fizzle["resolved"])
        self.assertEqual(fizzle["reason"], "not_on_battlefield")

    def test_ruhan_random_opponent_and_attack_requirement_p2_sb_180(self) -> None:
        engine = _make_engine(seed=180)
        ruhan = _add_card(
            engine,
            object_id="obj_ruhan_1",
            ref="ref_ruhan_1",
            oracle_id=RUHAN_ORACLE_ID,
            printed_name="Ruhan of the Fomori",
            zone="battlefield",
            owner="p1",
        )

        handler = RuhanOfTheFomoriChoiceHandler()
        effect = {
            "op": RUHAN_OP,
            "p2_b4_60_version": 1,
            "_actor": "p1",
            "_source_ref": ruhan.ref,
        }
        prep = handler.prepare(effect, _ctx(engine, "p1"))
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)

        code, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(code, RUHAN_EVENT)
        first_chosen = details["chosen_opponent"]
        self.assertIn(first_chosen, ("p2", "p3"))
        self.assertTrue(details["must_attack_player_only"])
        self.assertEqual(details["combat_index"], 1)

        # Evaluate normal forced attack.
        req = evaluate_ruhan_attack_requirement(engine, ruhan.ref)
        self.assertTrue(req["must_attack_chosen_player"])
        self.assertTrue(req["must_attack_player_only"])
        self.assertFalse(req["can_choose_other_or_skip"])
        self.assertEqual(req["forced_opponent"], first_chosen)

        # Tapped waives requirement.
        ruhan.tapped = True
        self.assertEqual(evaluate_ruhan_attack_requirement(engine, ruhan.ref)["reason"], "tapped")
        ruhan.tapped = False

        # Attack cost waives requirement (not forced to pay cost).
        self.assertEqual(
            evaluate_ruhan_attack_requirement(engine, ruhan.ref, has_attack_cost=True)["reason"],
            "attack_cost_not_forced",
        )

        # Can't attack waives requirement.
        self.assertEqual(
            evaluate_ruhan_attack_requirement(engine, ruhan.ref, cant_attack=True)["reason"],
            "cant_attack",
        )

        # Summoning sick waives requirement unless Ruhan has haste.
        ruhan.annotations["summoning_sick"] = True
        self.assertEqual(
            evaluate_ruhan_attack_requirement(engine, ruhan.ref)["reason"],
            "summoning_sick",
        )
        ruhan.annotations["temporary_keywords"] = ["haste"]
        self.assertTrue(
            evaluate_ruhan_attack_requirement(engine, ruhan.ref)["must_attack_chosen_player"]
        )
        ruhan.annotations.pop("summoning_sick", None)
        ruhan.annotations.pop("temporary_keywords", None)

        # Second combat phase supersedes the first rider.
        second_opp = "p3" if first_chosen == "p2" else "p2"
        _, details2 = execute_creation_intent(
            engine,
            RuhanOfTheFomoriIntent(
                actor="p1",
                source_ref=ruhan.ref,
                chosen_opponent=second_opp,
                turn_sequence=engine.state.turn_sequence,
            ),
        )
        self.assertEqual(details2["combat_index"], 2)
        self.assertEqual(details2["chosen_opponent"], second_opp)
        riders = engine.state.players["p1"].stats[RUHAN_STATS_KEY]
        self.assertEqual(len(riders), 2)
        self.assertFalse(riders[0]["active"])
        self.assertEqual(riders[0]["ended_reason"], "superseded_by_new_combat")
        self.assertTrue(riders[1]["active"])
        self.assertEqual(
            evaluate_ruhan_attack_requirement(engine, ruhan.ref)["forced_opponent"],
            second_opp,
        )

        # End of combat clears the active requirement.
        self.assertEqual(clear_ruhan_attack_requirement(engine, ruhan.ref), 1)
        self.assertEqual(
            evaluate_ruhan_attack_requirement(engine, ruhan.ref)["reason"],
            "no_active_requirement",
        )


if __name__ == "__main__":
    unittest.main()
