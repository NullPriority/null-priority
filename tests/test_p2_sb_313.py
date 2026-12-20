"""Unit tests for P2 Stage B batch ``p2-sb-313`` (``p2-b7-13``):
1. Lorehold Command
2. Meteor Swarm
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.modal_spells_lorehold_meteor_runtime import (
    LOREHOLD_COMMAND_CAPABILITY,
    LOREHOLD_COMMAND_EVENT,
    LOREHOLD_COMMAND_OP,
    LOREHOLD_COMMAND_STATS_KEY,
    LOREHOLD_MODE_CREATE_SPIRIT,
    LOREHOLD_MODE_DAMAGE_AND_LIFE,
    LOREHOLD_MODE_PUMP_TEAM,
    LOREHOLD_MODE_SACRIFICE_DRAW,
    LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
    METEOR_SWARM_CAPABILITY,
    METEOR_SWARM_EVENT,
    METEOR_SWARM_OP,
    METEOR_SWARM_STATS_KEY,
    LoreholdCommandIntent,
    MeteorSwarmIntent,
    normalize_lorehold_modes,
    validate_meteor_swarm_division,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

LOREHOLD_COMMAND_OID = "107becb1-f8a3-4777-b39f-a0456c2d580e"
METEOR_SWARM_OID = "3e7bd846-7295-4590-a419-c97cd2526bc1"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_13.json"
)
FRAGMENT_PATH = (
    Path(__file__).resolve().parents[1]
    / "local"
    / "cap-fragments"
    / "p2_sb_313.json"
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
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 17,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-p2-sb-313",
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
    annotations: dict | None = None,
    counters: dict | None = None,
    is_token: bool = False,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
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
        is_token=is_token,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(object_id)
    else:
        state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    context_extra: dict | None = None,
) -> StackItem:
    ctx: dict = {"effects": [{"op": op}]}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb313(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db_path = resolve_pinned_card_db()
        cls.card_db = CardDatabase(db_path)

    def test_wire_spec_and_registry_p2_sb_313(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        for name, oid in (
            ("Lorehold Command", LOREHOLD_COMMAND_OID),
            ("Meteor Swarm", METEOR_SWARM_OID),
        ):
            self.assertIn(name, by_name)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text,
            )

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-313")

        registry = default_semantic_choice_registry()
        for op, cap in (
            (LOREHOLD_COMMAND_OP, LOREHOLD_COMMAND_CAPABILITY),
            (METEOR_SWARM_OP, METEOR_SWARM_CAPABILITY),
        ):
            h = registry.handler_for_operation(op)
            self.assertIsNotNone(h)
            self.assertEqual(h.capability, cap)
            self.assertEqual(h.schema_version, 1)
            self.assertTrue(h.capability_dependencies)
            self.assertTrue(h.rule_references)

    def test_stack_effect_binding_p2_sb_313(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        item_lc = _make_stack_item(
            ref="stk:lc",
            stack_id="1",
            label="Lorehold Command",
            controller="p1",
            source_object_id="obj_lc",
            op=LOREHOLD_COMMAND_OP,
            context_extra={
                "modes": [LOREHOLD_MODE_PUMP_TEAM, LOREHOLD_MODE_CREATE_SPIRIT],
                "damage_target_ref": "p2",
                "life_target_seat": "p1",
            },
        )
        _, bound_lc = _bind_original_occurrence_result(
            sink, item_lc, {"op": LOREHOLD_COMMAND_OP}
        )
        self.assertEqual(bound_lc["controller"], "p1")
        self.assertEqual(
            bound_lc["modes"],
            [LOREHOLD_MODE_PUMP_TEAM, LOREHOLD_MODE_CREATE_SPIRIT],
        )

        item_ms = _make_stack_item(
            ref="stk:ms",
            stack_id="2",
            label="Meteor Swarm",
            controller="p1",
            source_object_id="obj_ms",
            op=METEOR_SWARM_OP,
            context_extra={"x_value": 2, "damage_division": {"ref:a": 5, "ref:b": 3}},
        )
        _, bound_ms = _bind_original_occurrence_result(
            sink, item_ms, {"op": METEOR_SWARM_OP}
        )
        self.assertEqual(bound_ms["x_value"], 2)
        self.assertEqual(bound_ms["damage_division"], {"ref:a": 5, "ref:b": 3})

    def test_lorehold_command_token_then_pump_printed_order_p2_sb_313(self) -> None:
        state = _make_state()
        existing = _add_card(
            state,
            object_id="c_bear",
            ref="ref:bear",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Bear", "power": 2, "toughness": 2},
        )
        opp_creature = _add_card(
            state,
            object_id="c_opp",
            ref="ref:opp",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Giant", "power": 3, "toughness": 3},
        )
        sink = _FakeSink(state, self.card_db)

        # Pass modes reversed; runtime must execute in printed order (create token first, then pump).
        intent = LoreholdCommandIntent(
            controller="p1",
            source_ref="stk:lc",
            modes=(LOREHOLD_MODE_PUMP_TEAM, LOREHOLD_MODE_CREATE_SPIRIT),
        )
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(
            details["modes"],
            [LOREHOLD_MODE_CREATE_SPIRIT, LOREHOLD_MODE_PUMP_TEAM],
        )
        token_ref = details["created_token_ref"]
        self.assertIsNotNone(token_ref)
        self.assertIn(token_ref, details["pumped_creature_refs"])
        self.assertIn(existing.ref, details["pumped_creature_refs"])
        self.assertNotIn(opp_creature.ref, details["pumped_creature_refs"])

        token_card = next(c for c in state.cards.values() if c.ref == token_ref)
        self.assertTrue(token_card.is_token)
        self.assertEqual(token_card.annotations["colors"], ["R", "W"])
        self.assertEqual(token_card.annotations["power"], 4)
        self.assertEqual(token_card.annotations["toughness"], 2)
        self.assertIn("indestructible", token_card.annotations["added_keywords"])
        self.assertIn("haste", token_card.annotations["added_keywords"])
        self.assertEqual(existing.annotations["power"], 3)
        self.assertEqual(opp_creature.annotations["power"], 3)
        self.assertEqual(len(state.players["p1"].stats[LOREHOLD_COMMAND_STATS_KEY]), 1)
        self.assertEqual(state.events[-1].code, LOREHOLD_COMMAND_EVENT)

    def test_lorehold_command_damage_life_and_sac_draw_p2_sb_313(self) -> None:
        state = _make_state()
        state.players["p1"].life = 20
        state.players["p2"].life = 20
        perm = _add_card(
            state,
            object_id="c_perm",
            ref="ref:perm",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Relic",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Artifact"},
        )
        for idx in range(3):
            _add_card(
                state,
                object_id=f"lib_{idx}",
                ref=f"ref:lib_{idx}",
                oracle_id=LOREHOLD_COMMAND_OID,
                printed_name=f"Card {idx}",
                zone="library",
                owner="p1",
            )
        sink = _FakeSink(state, self.card_db)

        intent = LoreholdCommandIntent(
            controller="p1",
            source_ref="stk:lc2",
            modes=(LOREHOLD_MODE_DAMAGE_AND_LIFE, LOREHOLD_MODE_SACRIFICE_DRAW),
            damage_target_ref="p2",
            life_target_seat="p1",
            sacrifice_ref=perm.ref,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(state.players["p2"].life, 17)
        self.assertEqual(state.players["p1"].life, 23)
        self.assertEqual(details["sacrificed_ref"], perm.ref)
        self.assertEqual(perm.zone, "graveyard")
        self.assertEqual(details["cards_drawn"], 2)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(len(state.players["p1"].zones["library"]), 1)

        # Same player targeted for both damage and life; no permanents left to sacrifice still draws remaining card.
        intent2 = LoreholdCommandIntent(
            controller="p1",
            source_ref="stk:lc3",
            modes=(LOREHOLD_MODE_DAMAGE_AND_LIFE, LOREHOLD_MODE_SACRIFICE_DRAW),
            damage_target_ref="p1",
            life_target_seat="p1",
            sacrifice_ref="",
        )
        _, details2 = execute_creation_intent(sink, intent2)
        self.assertEqual(state.players["p1"].life, 23)
        self.assertIsNone(details2["sacrificed_ref"])
        self.assertEqual(details2["cards_drawn"], 1)

    def test_lorehold_command_choice_handler_validation_p2_sb_313(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(
            LOREHOLD_COMMAND_OP
        )
        item = _make_stack_item(
            ref="stk:lc_ch",
            stack_id="3",
            label="Lorehold Command",
            controller="p1",
            source_object_id="obj_lc_ch",
            op=LOREHOLD_COMMAND_OP,
        )

        prep = handler.prepare(sink, item, {"controller": "p1", "source_ref": "stk:lc_ch"})
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                dict(prep.continuation_effect),
                prep.request,
                {"modes": [LOREHOLD_MODE_CREATE_SPIRIT, LOREHOLD_MODE_CREATE_SPIRIT]},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                dict(prep.continuation_effect),
                prep.request,
                {"modes": [LOREHOLD_MODE_CREATE_SPIRIT]},
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                dict(prep.continuation_effect),
                prep.request,
                {"modes": [LOREHOLD_MODE_DAMAGE_AND_LIFE, LOREHOLD_MODE_CREATE_SPIRIT]},
            )

        comp = handler.complete(
            sink,
            item,
            dict(prep.continuation_effect),
            prep.request,
            {
                "mode_pair": f"{LOREHOLD_MODE_CREATE_SPIRIT},{LOREHOLD_MODE_PUMP_TEAM}",
            },
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], LoreholdCommandIntent)

        with self.assertRaises(SemanticNodeError):
            normalize_lorehold_modes(["bad_mode", LOREHOLD_MODE_CREATE_SPIRIT])

    def test_meteor_swarm_division_and_illegal_target_p2_sb_313(self) -> None:
        state = _make_state()
        c1 = _add_card(
            state,
            object_id="c1",
            ref="ref:c1",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Creature One",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Goblin"},
        )
        c2 = _add_card(
            state,
            object_id="c2",
            ref="ref:c2",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Creature Two",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Orc"},
        )
        pw = _add_card(
            state,
            object_id="pw1",
            ref="ref:pw1",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Chandra",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Legendary Planeswalker — Chandra", "loyalty": 5},
        )
        sink = _FakeSink(state, self.card_db)

        # Simulate c2 leaving the battlefield before resolution (CR 608.2b: no redistribution).
        c2.zone = "graveyard"
        state.players["p2"].zones["battlefield"].remove("c2")
        state.players["p2"].zones["graveyard"].append("c2")

        intent = MeteorSwarmIntent(
            controller="p1",
            source_ref="stk:ms1",
            x_value=3,
            damage_division=((c1.ref, 3), (c2.ref, 2), (pw.ref, 3)),
        )
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(c1.marked_damage, 3)
        self.assertEqual(c2.marked_damage, 0)
        self.assertEqual(pw.annotations["loyalty"], 2)
        self.assertEqual(details["skipped_illegal_refs"], [c2.ref])
        self.assertEqual(details["total_damage_dealt"], 6)
        self.assertEqual(len(state.players["p1"].stats[METEOR_SWARM_STATS_KEY]), 1)
        self.assertEqual(state.events[-1].code, METEOR_SWARM_EVENT)

        # X = 0 deals 0 damage.
        _, details_zero = execute_creation_intent(
            sink,
            MeteorSwarmIntent(
                controller="p1",
                source_ref="stk:ms0",
                x_value=0,
                damage_division=(),
            ),
        )
        self.assertEqual(details_zero["total_damage_dealt"], 0)

    def test_meteor_swarm_choice_handler_and_validation_p2_sb_313(self) -> None:
        state = _make_state()
        c1 = _add_card(
            state,
            object_id="mc1",
            ref="ref:mc1",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Target A",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Elf"},
        )
        c2 = _add_card(
            state,
            object_id="mc2",
            ref="ref:mc2",
            oracle_id=LOREHOLD_SPIRIT_TOKEN_ORACLE_ID,
            printed_name="Target B",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Elf"},
        )
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(
            METEOR_SWARM_OP
        )
        item = _make_stack_item(
            ref="stk:ms_ch",
            stack_id="4",
            label="Meteor Swarm",
            controller="p1",
            source_object_id="obj_ms_ch",
            op=METEOR_SWARM_OP,
        )

        # X = 0 auto-continues.
        prep0 = handler.prepare(
            sink, item, {"controller": "p1", "source_ref": "stk:ms_ch", "x_value": 0}
        )
        self.assertIsNone(prep0.request)
        self.assertIsNotNone(prep0.auto_continue)

        # X = 2 returns ObjectChoice.
        prep2 = handler.prepare(
            sink, item, {"controller": "p1", "source_ref": "stk:ms_ch", "x_value": 2}
        )
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.minimum, 2)
        self.assertEqual(prep2.request.choice.maximum, 2)

        comp = handler.complete(
            sink,
            item,
            dict(prep2.continuation_effect),
            prep2.request,
            {"damage_division": {c1.ref: 5, c2.ref: 3}},
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], MeteorSwarmIntent)
        self.assertEqual(comp.intents[0].damage_division, ((c1.ref, 5), (c2.ref, 3)))

        # X = 1 shortcut with bare ref.
        prep1 = handler.prepare(
            sink, item, {"controller": "p1", "source_ref": "stk:ms_ch", "x_value": 1}
        )
        comp1 = handler.complete(
            sink, item, dict(prep1.continuation_effect), prep1.request, c1.ref
        )
        self.assertEqual(comp1.intents[0].damage_division, ((c1.ref, 8),))

        # Validation failures.
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                sink, item, {"controller": "p1", "source_ref": "stk:ms_ch", "x_value": 9}
            )
        with self.assertRaises(SemanticNodeError):
            validate_meteor_swarm_division(2, {c1.ref: 8, c2.ref: 0})
        with self.assertRaises(SemanticNodeError):
            validate_meteor_swarm_division(2, {c1.ref: 4, c2.ref: 3})
        with self.assertRaises(SemanticNodeError):
            validate_meteor_swarm_division(2, [(c1.ref, 4), (c1.ref, 4)])


if __name__ == "__main__":
    unittest.main()
