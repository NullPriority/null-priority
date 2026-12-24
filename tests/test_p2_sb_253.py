"""Unit tests for P2 Stage B batch p2-sb-253 (bundle p2-b6-13):
- Blood on the Snow (45f386ba-ad62-4c0e-b6ad-ae02ca8f2bec)
- Burn Down the House (0ec54683-a65c-461d-862e-585b6499d6a5)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.tokens_counters_blood_burn_runtime import (
    BDTH_MODE_DAMAGE,
    BDTH_MODE_TOKENS,
    BLOOD_ON_THE_SNOW_OP,
    BLOOD_ON_THE_SNOW_ORACLE_ID,
    BLOOD_ON_THE_SNOW_RETURN_OP,
    BOTS_MODE_CREATURES,
    BOTS_MODE_PLANESWALKERS,
    BURN_DOWN_THE_HOUSE_OP,
    BURN_DOWN_THE_HOUSE_ORACLE_ID,
    DEVIL_TOKEN_COUNT,
    DEVIL_TOKEN_DIES_OP,
    BloodOnTheSnowDestroyIntent,
    BloodOnTheSnowReturnIntent,
    BurnDownTheHouseIntent,
    DevilTokenDiesIntent,
    bind_p2_b6_13_effect,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_13.json"


class _MockSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=actor,
            phase="main",
            step="main1",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in seats
    }
    for player in players.values():
        player.zones.setdefault("battlefield", [])
        player.zones.setdefault("graveyard", [])
        player.zones.setdefault("hand", [])
        player.zones.setdefault("library", [])
        player.zones.setdefault("exile", [])
        player.zones.setdefault("stack", [])
    return GameState(
        game_id="test_p2_sb_253",
        config=GameConfig(seed=253),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    printed_name: str,
    oracle_id: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str,
    mana_value: int = 0,
    power: int | None = None,
    toughness: int | None = None,
    indestructible: bool = False,
    loyalty: int | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict[str, Any] = {
        "type_line": type_line,
        "mana_value": mana_value,
    }
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    if indestructible:
        ann["indestructible"] = True
        ann["keywords"] = ["indestructible"]
    card = CardInstance(
        object_id=object_id,
        ref=f"obj:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if loyalty is not None:
        card.counters["loyalty"] = loyalty
    state.cards[object_id] = card
    zseat = ctrl if zone == "battlefield" else owner
    state.players[zseat].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    context_extra: dict[str, Any] | None = None,
) -> StackItem:
    ctx: dict[str, Any] = {"effects": [{"op": op, "p2_b6_13_version": 1, "player": "$controller"}]}
    if context_extra:
        ctx.update(context_extra)
    return StackItem(
        ref=f"stk:{stack_id}",
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb253(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registrations_p2_sb_253(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in (
            BLOOD_ON_THE_SNOW_OP,
            BLOOD_ON_THE_SNOW_RETURN_OP,
            BURN_DOWN_THE_HOUSE_OP,
            DEVIL_TOKEN_DIES_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in (
            BloodOnTheSnowDestroyIntent,
            BloodOnTheSnowReturnIntent,
            BurnDownTheHouseIntent,
            DevilTokenDiesIntent,
        ):
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_wire_spec_exact_material_matches_db_p2_sb_253(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        bots_rec = self.card_db.by_oracle_id(BLOOD_ON_THE_SNOW_ORACLE_ID)
        bdth_rec = self.card_db.by_oracle_id(BURN_DOWN_THE_HOUSE_ORACLE_ID)

        bots_spec = next(h for h in spec["handlers"] if h["card_name"] == "Blood on the Snow")
        bdth_spec = next(h for h in spec["handlers"] if h["card_name"] == "Burn Down the House")

        bots_expected = bots_rec.oracle_text.replace(" ({S} is mana from a snow source.)", "").strip()
        self.assertEqual(bots_spec["nodes"][0]["match"]["exact_material"], bots_expected)
        self.assertEqual(bdth_spec["nodes"][0]["match"]["exact_material"], bdth_rec.oracle_text)

    def test_blood_on_the_snow_destroy_creatures_and_reanimate_p2_sb_253(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.card_db)
        c1 = _add_card(
            state,
            object_id="c1",
            printed_name="Grizzly Bears",
            oracle_id=BLOOD_ON_THE_SNOW_ORACLE_ID,
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
            mana_value=2,
            power=2,
            toughness=2,
        )
        c2 = _add_card(
            state,
            object_id="c2",
            printed_name="Darksteel Myr",
            oracle_id=BLOOD_ON_THE_SNOW_ORACLE_ID,
            zone="battlefield",
            owner="p2",
            type_line="Artifact Creature — Myr",
            mana_value=3,
            power=0,
            toughness=1,
            indestructible=True,
        )
        pw1 = _add_card(
            state,
            object_id="pw1",
            printed_name="Test Walker",
            oracle_id=BLOOD_ON_THE_SNOW_ORACLE_ID,
            zone="battlefield",
            owner="p2",
            type_line="Legendary Planeswalker — Test",
            mana_value=4,
            loyalty=4,
        )
        big_gy = _add_card(
            state,
            object_id="big_gy",
            printed_name="Big Dragon",
            oracle_id=BLOOD_ON_THE_SNOW_ORACLE_ID,
            zone="graveyard",
            owner="p1",
            type_line="Creature — Dragon",
            mana_value=6,
            power=5,
            toughness=5,
        )
        item = _make_stack_item(
            stack_id="1",
            label="Blood on the Snow",
            controller="p1",
            source_object_id="bots",
            op=BLOOD_ON_THE_SNOW_OP,
            context_extra={"snow_mana_spent": 4},
        )
        bound = bind_p2_b6_13_effect(sink, item, {"op": BLOOD_ON_THE_SNOW_OP, "controller": "p1"})
        self.assertEqual(bound["snow_mana_spent"], 4)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BLOOD_ON_THE_SNOW_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, bound, prep.request, {"mode": BOTS_MODE_CREATURES})
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(len(comp.prepend_effects), 1)

        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(c1.zone, "graveyard")
        self.assertEqual(c2.zone, "battlefield")  # indestructible survives
        self.assertEqual(pw1.zone, "battlefield")  # planeswalker untouched

        ret_handler = registry.handler_for_operation(BLOOD_ON_THE_SNOW_RETURN_OP)
        ret_effect = dict(comp.prepend_effects[0])
        ret_prep = ret_handler.prepare(sink, item, ret_effect)
        self.assertIsNotNone(ret_prep.request)
        self.assertIn(c1.ref, ret_prep.request.choice.legal_refs)
        self.assertNotIn(big_gy.ref, ret_prep.request.choice.legal_refs)

        ret_comp = ret_handler.complete(sink, item, ret_effect, ret_prep.request, {"card_ref": c1.ref})
        execute_creation_intent(sink, ret_comp.intents[0])
        self.assertEqual(c1.zone, "battlefield")
        self.assertEqual(c1.controller, "p1")

    def test_blood_on_the_snow_destroy_planeswalkers_mode_p2_sb_253(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.card_db)
        c1 = _add_card(
            state,
            object_id="c1",
            printed_name="Bear",
            oracle_id=BLOOD_ON_THE_SNOW_ORACLE_ID,
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
            mana_value=2,
        )
        pw1 = _add_card(
            state,
            object_id="pw1",
            printed_name="Walker",
            oracle_id=BLOOD_ON_THE_SNOW_ORACLE_ID,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Planeswalker — Walker",
            mana_value=3,
            loyalty=3,
        )
        item = _make_stack_item(
            stack_id="2",
            label="Blood on the Snow",
            controller="p1",
            source_object_id="bots",
            op=BLOOD_ON_THE_SNOW_OP,
            context_extra={"snow_mana_spent": 0},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BLOOD_ON_THE_SNOW_OP)
        bound = bind_p2_b6_13_effect(sink, item, {"op": BLOOD_ON_THE_SNOW_OP, "controller": "p1"})
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, bound, prep.request, {"mode": BOTS_MODE_PLANESWALKERS})
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(c1.zone, "battlefield")
        self.assertEqual(pw1.zone, "graveyard")

        ret_handler = registry.handler_for_operation(BLOOD_ON_THE_SNOW_RETURN_OP)
        ret_prep = ret_handler.prepare(sink, item, dict(comp.prepend_effects[0]))
        self.assertIsNone(ret_prep.request)
        self.assertIsNotNone(ret_prep.auto_continue)

    def test_blood_on_the_snow_rejects_illegal_mode_p2_sb_253(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="3",
            label="Blood on the Snow",
            controller="p1",
            source_object_id="bots",
            op=BLOOD_ON_THE_SNOW_OP,
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BLOOD_ON_THE_SNOW_OP)
        prep = handler.prepare(sink, item, {"op": BLOOD_ON_THE_SNOW_OP, "controller": "p1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, {"op": BLOOD_ON_THE_SNOW_OP, "controller": "p1"}, prep.request, {"mode": "invalid"})

    def test_burn_down_the_house_damage_mode_p2_sb_253(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.card_db)
        c1 = _add_card(
            state,
            object_id="c1",
            printed_name="Hill Giant",
            oracle_id=BURN_DOWN_THE_HOUSE_ORACLE_ID,
            zone="battlefield",
            owner="p2",
            type_line="Creature — Giant",
            mana_value=4,
            power=3,
            toughness=3,
        )
        pw1 = _add_card(
            state,
            object_id="pw1",
            printed_name="Test Planeswalker",
            oracle_id=BURN_DOWN_THE_HOUSE_ORACLE_ID,
            zone="battlefield",
            owner="p2",
            type_line="Legendary Planeswalker — Test",
            mana_value=4,
            loyalty=6,
        )
        item = _make_stack_item(
            stack_id="4",
            label="Burn Down the House",
            controller="p1",
            source_object_id="bdth",
            op=BURN_DOWN_THE_HOUSE_OP,
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BURN_DOWN_THE_HOUSE_OP)
        bound = bind_p2_b6_13_effect(sink, item, {"op": BURN_DOWN_THE_HOUSE_OP, "controller": "p1"})
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, bound, prep.request, {"mode": BDTH_MODE_DAMAGE})
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(c1.marked_damage, 5)
        self.assertEqual(pw1.counters["loyalty"], 1)

    def test_burn_down_the_house_devil_tokens_and_dies_trigger_p2_sb_253(self) -> None:
        state = _make_state()
        sink = _MockSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="5",
            label="Burn Down the House",
            controller="p1",
            source_object_id="bdth",
            op=BURN_DOWN_THE_HOUSE_OP,
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BURN_DOWN_THE_HOUSE_OP)
        bound = bind_p2_b6_13_effect(sink, item, {"op": BURN_DOWN_THE_HOUSE_OP, "controller": "p1"})
        prep = handler.prepare(sink, item, bound)
        comp = handler.complete(sink, item, bound, prep.request, {"mode": BDTH_MODE_TOKENS})
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(len(details["created_refs"]), DEVIL_TOKEN_COUNT)
        tokens = [c for c in state.cards.values() if c.is_token and c.printed_name == "Devil"]
        self.assertEqual(len(tokens), DEVIL_TOKEN_COUNT)
        for tok in tokens:
            self.assertEqual(tok.annotations["power"], 1)
            self.assertEqual(tok.annotations["toughness"], 1)
            self.assertEqual(tok.annotations["colors"], ["R"])
            self.assertTrue(tok.annotations["haste"])
            self.assertEqual(tok.annotations["dies_trigger_op"], DEVIL_TOKEN_DIES_OP)

        # Exercise Devil dies trigger hitting opponent player
        p2_before = state.players["p2"].life
        dies_handler = registry.handler_for_operation(DEVIL_TOKEN_DIES_OP)
        dies_item = _make_stack_item(
            stack_id="6",
            label="Devil Dies",
            controller="p1",
            source_object_id=tokens[0].object_id,
            op=DEVIL_TOKEN_DIES_OP,
        )
        dies_effect = {"op": DEVIL_TOKEN_DIES_OP, "controller": "p1", "source_ref": tokens[0].ref}
        dies_prep = dies_handler.prepare(sink, dies_item, dies_effect)
        self.assertIn("player:p2", dies_prep.request.choice.legal_values)
        dies_comp = dies_handler.complete(sink, dies_item, dies_effect, dies_prep.request, {"target": "player:p2"})
        execute_creation_intent(sink, dies_comp.intents[0])
        self.assertEqual(state.players["p2"].life, p2_before - 1)


if __name__ == "__main__":
    unittest.main()
