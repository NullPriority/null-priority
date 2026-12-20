"""Unit tests for P2 Stage B batch ``p2-sb-304`` (``p2-b7-04``):
- Light Up the Night
- Searing Blood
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
from quorune.semantic_runtime.p2_tokens_counters_15_runtime import (
    FLASHBACK_EXILE_ANNOTATION,
    LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY,
    LIGHT_UP_THE_NIGHT_DAMAGE_HANDLER_ID,
    LIGHT_UP_THE_NIGHT_DAMAGE_OP,
    LIGHT_UP_THE_NIGHT_DAMAGE_STATS_KEY,
    LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY,
    LIGHT_UP_THE_NIGHT_FLASHBACK_HANDLER_ID,
    LIGHT_UP_THE_NIGHT_FLASHBACK_OP,
    LIGHT_UP_THE_NIGHT_FLASHBACK_STATS_KEY,
    PLAYER_TARGET_PREFIX,
    SEARING_BLOOD_CAPABILITY,
    SEARING_BLOOD_DELAYED_STATS_KEY,
    SEARING_BLOOD_HANDLER_ID,
    SEARING_BLOOD_OP,
    SEARING_BLOOD_STATS_KEY,
    LightUpTheNightDamageIntent,
    LightUpTheNightFlashbackIntent,
    SearingBloodDelayedTriggerIntent,
    SearingBloodIntent,
    resolve_searing_blood_death_triggers,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)
from tests.common import resolve_pinned_card_db

LIGHT_UP_OID = "4669926b-93f9-4d80-aee3-492fbf8e0a0a"
SEARING_BLOOD_OID = "902b82fd-bb18-4833-b427-af8c9751f870"
BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
CHANDRA_OID = "12cc800c-c7be-4811-8207-fd01a99cc892"
JACE_OID = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"
SOL_RING_OID = "6ad8011d-3471-4369-9d68-b264cc027487"

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_04.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_host(
    seats: tuple[str, ...] = ("p1", "p2"),
    turn_sequence: int = 3,
) -> _FakeSink:
    db_path = resolve_pinned_card_db()
    card_db = CardDatabase(db_path)
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for pstate in players.values():
        pstate.life = 40
        pstate.zones.setdefault("stack", [])
    config = GameConfig()
    state = GameState(
        game_id="test-p2-sb-304",
        config=config,
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = seats[0]
    return _FakeSink(state, card_db)


def _add_card(
    host: _FakeSink,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if counters:
        card.counters = dict(counters)
    host.state.cards[object_id] = card
    host.state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    effect: dict,
    extra_context: dict | None = None,
) -> StackItem:
    ctx = {"effects": [effect]}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb304(unittest.TestCase):
    def test_wire_spec_registry_and_binding_p2_sb_304(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {"Light Up the Night", "Searing Blood"})

        host = _make_host()
        lutn_rec = host.card_db.by_oracle_id(LIGHT_UP_OID)
        sb_rec = host.card_db.by_oracle_id(SEARING_BLOOD_OID)
        self.assertIsNotNone(lutn_rec)
        self.assertIsNotNone(sb_rec)

        registry = default_semantic_choice_registry()
        for hid, op, cap in (
            (
                LIGHT_UP_THE_NIGHT_DAMAGE_HANDLER_ID,
                LIGHT_UP_THE_NIGHT_DAMAGE_OP,
                LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY,
            ),
            (
                LIGHT_UP_THE_NIGHT_FLASHBACK_HANDLER_ID,
                LIGHT_UP_THE_NIGHT_FLASHBACK_OP,
                LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY,
            ),
            (
                SEARING_BLOOD_HANDLER_ID,
                SEARING_BLOOD_OP,
                SEARING_BLOOD_CAPABILITY,
            ),
        ):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.handler_id, hid)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.rule_references)
            self.assertTrue(handler.capability_dependencies)

        item = _make_stack_item(
            ref="stk-lutn-1",
            stack_id="1",
            label="Light Up the Night",
            controller="p1",
            source_object_id="101",
            effect={"op": LIGHT_UP_THE_NIGHT_DAMAGE_OP, "player": "$controller"},
            extra_context={"x_value": 4},
        )
        bound_item, bound = _bind_original_occurrence_result(
            host,
            item,
            {"op": LIGHT_UP_THE_NIGHT_DAMAGE_OP, "player": "$controller"},
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "stk-lutn-1")
        self.assertEqual(bound["x_value"], 4)

    def test_light_up_the_night_damage_player_p2_sb_304(self) -> None:
        host = _make_host()
        _add_card(host, "10", "sol-1", SOL_RING_OID, "Sol Ring", "battlefield", "p2")
        handler = default_semantic_choice_registry().handler_for_operation(LIGHT_UP_THE_NIGHT_DAMAGE_OP)
        effect = {"op": LIGHT_UP_THE_NIGHT_DAMAGE_OP, "x_value": 5}
        item = _make_stack_item("stk-1", "1", "Light Up the Night", "p1", "1", effect)
        prep = handler.prepare(host, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIn(f"{PLAYER_TARGET_PREFIX}p2", prep.request.choice.legal_values)
        self.assertNotIn("sol-1", prep.request.choice.legal_values)

        comp = handler.complete(host, item, effect, prep.request, "p2")
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["resolved"])
        self.assertEqual(details["damage_dealt"], 5)
        self.assertFalse(details["bonus_damage_applied"])
        self.assertEqual(host.state.players["p2"].life, 35)
        self.assertEqual(
            len(host.state.players["p1"].stats[LIGHT_UP_THE_NIGHT_DAMAGE_STATS_KEY]), 1
        )

    def test_light_up_the_night_damage_creature_plus_one_p2_sb_304(self) -> None:
        host = _make_host()
        bears = _add_card(host, "20", "bears-1", BEARS_OID, "Grizzly Bears", "battlefield", "p2")
        handler = default_semantic_choice_registry().handler_for_operation(LIGHT_UP_THE_NIGHT_DAMAGE_OP)
        effect = {"op": LIGHT_UP_THE_NIGHT_DAMAGE_OP, "x_value": 2}
        item = _make_stack_item("stk-2", "2", "Light Up the Night", "p1", "2", effect)
        prep = handler.prepare(host, item, effect)
        self.assertIn("bears-1", prep.request.choice.legal_values)

        comp = handler.complete(host, item, effect, prep.request, {"target_ref": "bears-1"})
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertEqual(details["target_kind"], "creature")
        self.assertTrue(details["bonus_damage_applied"])
        self.assertEqual(details["damage_dealt"], 3)
        self.assertEqual(bears.marked_damage, 3)

    def test_light_up_the_night_damage_planeswalker_and_x_zero_p2_sb_304(self) -> None:
        host = _make_host()
        pw = _add_card(
            host,
            "30",
            "chandra-1",
            CHANDRA_OID,
            "Chandra, Torch of Defiance",
            "battlefield",
            "p2",
            counters={"loyalty": 4},
        )
        _, pw_details = execute_creation_intent(
            host,
            LightUpTheNightDamageIntent(
                controller="p1",
                source_ref="stk-3",
                target_ref="chandra-1",
                x_value=2,
            ),
        )
        self.assertTrue(pw_details["resolved"])
        self.assertEqual(pw_details["target_kind"], "planeswalker")
        self.assertEqual(pw_details["damage_dealt"], 3)
        self.assertEqual(pw.counters["loyalty"], 1)

        _, zero_player = execute_creation_intent(
            host,
            LightUpTheNightDamageIntent(
                controller="p1",
                source_ref="stk-4",
                target_ref=f"{PLAYER_TARGET_PREFIX}p2",
                x_value=0,
            ),
        )
        self.assertEqual(zero_player["damage_dealt"], 0)
        self.assertEqual(host.state.players["p2"].life, 40)

        bears = _add_card(host, "31", "bears-z", BEARS_OID, "Grizzly Bears", "battlefield", "p2")
        _, zero_creature = execute_creation_intent(
            host,
            LightUpTheNightDamageIntent(
                controller="p1",
                source_ref="stk-5",
                target_ref="bears-z",
                x_value=0,
            ),
        )
        self.assertEqual(zero_creature["damage_dealt"], 1)
        self.assertEqual(bears.marked_damage, 1)

    def test_light_up_the_night_flashback_loyalty_and_mana_p2_sb_304(self) -> None:
        host = _make_host()
        lutn = _add_card(
            host, "40", "lutn-gy", LIGHT_UP_OID, "Light Up the Night", "graveyard", "p1"
        )
        chandra = _add_card(
            host,
            "41",
            "chandra-p1",
            CHANDRA_OID,
            "Chandra, Torch of Defiance",
            "battlefield",
            "p1",
            counters={"loyalty": 3},
        )
        jace = _add_card(
            host,
            "42",
            "jace-p1",
            JACE_OID,
            "Jace Beleren",
            "battlefield",
            "p1",
            counters={"loyalty": 2},
        )
        host.state.players["p1"].mana_pool = {"R": 1, "C": 3}

        handler = default_semantic_choice_registry().handler_for_operation(LIGHT_UP_THE_NIGHT_FLASHBACK_OP)
        effect = {
            "op": LIGHT_UP_THE_NIGHT_FLASHBACK_OP,
            "source_ref": "lutn-gy",
            "enforce_mana": True,
        }
        item = _make_stack_item("lutn-gy", "40", "Light Up the Night", "p1", "40", effect)
        prep = handler.prepare(host, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (1, 2, 3, 4, 5))

        comp = handler.complete(
            host,
            item,
            effect,
            prep.request,
            {"x_value": 4, "removals": {"chandra-p1": 2, "jace-p1": 2}},
        )
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertTrue(details["mana_paid"])
        self.assertTrue(details["exile_on_leave_stack"])
        self.assertEqual(chandra.counters["loyalty"], 1)
        self.assertEqual(jace.counters["loyalty"], 0)
        self.assertEqual(host.state.players["p1"].mana_pool["R"], 0)
        self.assertEqual(host.state.players["p1"].mana_pool["C"], 0)
        self.assertTrue(lutn.annotations[FLASHBACK_EXILE_ANNOTATION])
        self.assertEqual(
            len(host.state.players["p1"].stats[LIGHT_UP_THE_NIGHT_FLASHBACK_STATS_KEY]),
            1,
        )

    def test_light_up_the_night_flashback_guards_p2_sb_304(self) -> None:
        host = _make_host()
        _add_card(
            host, "50", "lutn-gy-2", LIGHT_UP_OID, "Light Up the Night", "graveyard", "p1"
        )
        handler = default_semantic_choice_registry().handler_for_operation(LIGHT_UP_THE_NIGHT_FLASHBACK_OP)
        effect = {"op": LIGHT_UP_THE_NIGHT_FLASHBACK_OP, "source_ref": "lutn-gy-2"}
        item = _make_stack_item("lutn-gy-2", "50", "Light Up the Night", "p1", "50", effect)
        prep = handler.prepare(host, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        _, zero_res = execute_creation_intent(
            host,
            LightUpTheNightFlashbackIntent(
                controller="p1",
                source_ref="lutn-gy-2",
                x_value=0,
                removals=(),
            ),
        )
        self.assertFalse(zero_res["resolved"])
        self.assertEqual(zero_res["reason"], "x_cannot_be_zero_on_flashback")

    def test_searing_blood_damage_and_delayed_trigger_same_turn_p2_sb_304(self) -> None:
        host = _make_host(turn_sequence=5)
        bears = _add_card(host, "60", "bears-sb", BEARS_OID, "Grizzly Bears", "battlefield", "p2")
        handler = default_semantic_choice_registry().handler_for_operation(SEARING_BLOOD_OP)
        effect = {"op": SEARING_BLOOD_OP}
        item = _make_stack_item("stk-sb-1", "60", "Searing Blood", "p1", "60", effect)
        prep = handler.prepare(host, item, effect)
        self.assertEqual(prep.request.choice.legal_refs, ("bears-sb",))

        comp = handler.complete(host, item, effect, prep.request, "bears-sb")
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertEqual(details["damage_dealt"], 2)
        self.assertTrue(details["delayed_trigger_registered"])
        self.assertEqual(bears.marked_damage, 2)
        self.assertEqual(len(host.state.players["p1"].stats[SEARING_BLOOD_STATS_KEY]), 1)
        self.assertEqual(
            len(host.state.players["p1"].stats[SEARING_BLOOD_DELAYED_STATS_KEY]), 1
        )

        # Simulate the creature dying during the same turn (turn_sequence=5).
        _, trig_details = execute_creation_intent(
            host,
            SearingBloodDelayedTriggerIntent(
                caster="p1",
                source_ref="stk-sb-1",
                target_ref="bears-sb",
                died_controller="p2",
                turn_sequence=5,
            ),
        )
        self.assertEqual(trig_details["fired_count"], 1)
        self.assertEqual(host.state.players["p2"].life, 37)

        # Should not fire a second time.
        second = resolve_searing_blood_death_triggers(
            host, died_ref="bears-sb", died_controller="p2", turn_sequence=5
        )
        self.assertEqual(second, [])
        self.assertEqual(host.state.players["p2"].life, 37)

    def test_searing_blood_delayed_trigger_expires_next_turn_p2_sb_304(self) -> None:
        host = _make_host(turn_sequence=2)
        _add_card(host, "70", "bears-exp", BEARS_OID, "Grizzly Bears", "battlefield", "p2")
        execute_creation_intent(
            host,
            SearingBloodIntent(
                controller="p1",
                source_ref="stk-sb-exp",
                target_ref="bears-exp",
            ),
        )
        fired = resolve_searing_blood_death_triggers(
            host, died_ref="bears-exp", died_controller="p2", turn_sequence=3
        )
        self.assertEqual(fired, [])
        self.assertEqual(host.state.players["p2"].life, 40)

    def test_searing_blood_auto_continue_and_illegal_target_p2_sb_304(self) -> None:
        host = _make_host()
        handler = default_semantic_choice_registry().handler_for_operation(SEARING_BLOOD_OP)
        effect = {"op": SEARING_BLOOD_OP}
        item = _make_stack_item("stk-sb-none", "80", "Searing Blood", "p1", "80", effect)
        prep = handler.prepare(host, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        _, fizzle = execute_creation_intent(
            host,
            SearingBloodIntent(
                controller="p1",
                source_ref="stk-sb-fizzle",
                target_ref="gone-creature",
            ),
        )
        self.assertFalse(fizzle["resolved"])
        self.assertEqual(fizzle["reason"], "target_no_longer_legal")

        _add_card(host, "81", "bears-ok", BEARS_OID, "Grizzly Bears", "battlefield", "p2")
        lutn_handler = default_semantic_choice_registry().handler_for_operation(LIGHT_UP_THE_NIGHT_DAMAGE_OP)
        lutn_prep = lutn_handler.prepare(host, item, {"op": LIGHT_UP_THE_NIGHT_DAMAGE_OP, "x_value": 1})
        with self.assertRaises(SemanticChoiceError):
            lutn_handler.complete(
                host,
                item,
                {"op": LIGHT_UP_THE_NIGHT_DAMAGE_OP, "x_value": 1},
                lutn_prep.request,
                "not-a-legal-target",
            )


if __name__ == "__main__":
    unittest.main()
