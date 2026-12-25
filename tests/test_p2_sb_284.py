"""Stage B tests for P2 Batch 6 ``p2-sb-284`` (``p2-b6-44``):
1. Talon of Pain
2. Coalborn Entity
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_talon_coalborn_runtime import (
    COALBORN_CAPABILITY,
    COALBORN_OP,
    TALON_ACTIVATE_CAPABILITY,
    TALON_ACTIVATE_OP,
    TALON_COUNTER_KIND,
    TALON_TARGET_OP,
    TALON_TRIGGER_CAPABILITY,
    TALON_TRIGGER_OP,
    CoalbornEntityDamageIntent,
    TalonOfPainDamageIntent,
    TalonOfPainTriggerIntent,
    can_activate_coalborn_entity,
    can_activate_talon_of_pain,
    legal_coalborn_entity_targets,
    legal_talon_any_targets,
    pay_coalborn_entity_cost,
    pay_talon_of_pain_cost,
    talon_of_pain_charge_counters,
    talon_of_pain_trigger_applies,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_44.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_284.json"

TALON_OID = "0e4d2fbc-1b34-4501-9022-8ea800cb2d24"
COALBORN_OID = "49f1dd11-aa10-442d-aaca-dd94d1ca108a"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)


def _make_state(card_db: CardDatabase) -> tuple[_FakeSink, GameState]:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.life = 40
    p2.life = 40
    p1.mana_pool = {"R": 0, "C": 0, "W": 0, "U": 0, "B": 0, "G": 0}
    p2.mana_pool = {"R": 0, "C": 0, "W": 0, "U": 0, "B": 0, "G": 0}
    state = GameState(
        game_id="test-p2-sb-284",
        config=GameConfig(seed=284),
        players={"p1": p1, "p2": p2},
        turn_order=("p1", "p2"),
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = "p1"
    state.phase = "main1"
    state.step = "main1"
    state.turn_sequence = 1
    return _FakeSink(state, card_db), state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    controller: str,
    owner: str | None = None,
    zone: str = "battlefield",
    type_line: str = "",
    is_token: bool = False,
    tapped: bool = False,
    counters: dict[str, int] | None = None,
    marked_damage: int = 0,
) -> CardInstance:
    ann: dict = {}
    if type_line:
        ann["type_line"] = type_line
    if is_token:
        ann["is_token"] = True
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        annotations=ann,
        zone=zone,
        owner=owner or controller,
        controller=controller,
    )
    card.tapped = tapped
    card.is_token = is_token
    card.counters = dict(counters or {})
    state.cards[object_id] = card
    pstate = state.players[controller if zone == "battlefield" else (owner or controller)]
    pstate.zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=ref,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
        effect_fields={"player": "$controller"},
    )


class TestP2Sb284(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_284(self) -> None:
        talon_rec = self.card_db.by_oracle_id(TALON_OID)
        coalborn_rec = self.card_db.by_oracle_id(COALBORN_OID)
        self.assertIsNotNone(talon_rec)
        self.assertIsNotNone(coalborn_rec)

        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.card_db.lookup(handler["card_name"])
            for node in handler["nodes"]:
                self.assertIn(node["match"]["exact_material"], rec.oracle_text)

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual({c["oracle_id"] for c in frag["cards"]}, {TALON_OID, COALBORN_OID})

        registry = default_semantic_choice_registry()
        for op in (TALON_TRIGGER_OP, TALON_ACTIVATE_OP, TALON_TARGET_OP, COALBORN_OP):
            self.assertIn(op, registry.operations)
            handler = registry.handler_for_operation(op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability)
            self.assertTrue(handler.capability_dependencies)

    def test_talon_trigger_adds_charge_counter_and_excludes_self_p2_sb_284(self) -> None:
        sink, state = _make_state(self.card_db)
        talon = _add_card(
            state,
            object_id="1",
            ref="talon-1",
            oracle_id=TALON_OID,
            printed_name="Talon of Pain",
            controller="p1",
            type_line="Artifact",
        )
        coalborn = _add_card(
            state,
            object_id="2",
            ref="coal-1",
            oracle_id=COALBORN_OID,
            printed_name="Coalborn Entity",
            controller="p1",
            type_line="Creature — Elemental",
        )
        opp_source = _add_card(
            state,
            object_id="3",
            ref="opp-1",
            oracle_id=COALBORN_OID,
            printed_name="Coalborn Entity",
            controller="p2",
            type_line="Creature — Elemental",
        )

        self.assertTrue(talon_of_pain_trigger_applies(sink, talon, "p1", coalborn.ref, "p2", 1))
        self.assertFalse(talon_of_pain_trigger_applies(sink, talon, "p1", talon.ref, "p2", 2))
        self.assertFalse(talon_of_pain_trigger_applies(sink, talon, "p1", opp_source.ref, "p2", 1))
        self.assertFalse(talon_of_pain_trigger_applies(sink, talon, "p1", coalborn.ref, "p1", 1))
        self.assertFalse(talon_of_pain_trigger_applies(sink, talon, "p1", coalborn.ref, "p2", 0))

        registry = default_semantic_choice_registry()
        trig_handler = registry.handler_for_operation(TALON_TRIGGER_OP)
        item = _make_stack_item(
            ref="stk-trig",
            label="Talon of Pain trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=talon.object_id,
            op=TALON_TRIGGER_OP,
        )
        eff = {
            "op": TALON_TRIGGER_OP,
            "controller": "p1",
            "source_ref": talon.ref,
            "damage_source_ref": coalborn.ref,
            "recipient_seat": "p2",
            "damage_amount": 1,
        }
        prep = trig_handler.prepare(sink, item, eff)
        self.assertIsNone(prep.request)
        comp = trig_handler.complete(sink, item, prep.continuation_effect, None, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], TalonOfPainTriggerIntent)
        self.assertEqual(comp.intents[0].capability, TALON_TRIGGER_CAPABILITY)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(talon_of_pain_charge_counters(talon), 1)

        # Self-damage intent does not add a counter
        self_intent = TalonOfPainTriggerIntent(
            controller="p1",
            source_ref=talon.ref,
            damage_source_ref=talon.ref,
            recipient_seat="p2",
            damage_amount=1,
        )
        execute_creation_intent(sink, self_intent)
        self.assertEqual(talon_of_pain_charge_counters(talon), 1)

        # Leaving the battlefield fizzles trigger cleanly
        talon.zone = "graveyard"
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(talon_of_pain_charge_counters(talon), 1)

    def test_talon_activated_x_cost_and_damage_p2_sb_284(self) -> None:
        sink, state = _make_state(self.card_db)
        talon = _add_card(
            state,
            object_id="1",
            ref="talon-1",
            oracle_id=TALON_OID,
            printed_name="Talon of Pain",
            controller="p1",
            type_line="Artifact",
            counters={TALON_COUNTER_KIND: 3},
        )
        pw = _add_card(
            state,
            object_id="4",
            ref="pw-1",
            oracle_id=COALBORN_OID,
            printed_name="Test Planeswalker",
            controller="p2",
            type_line="Legendary Planeswalker — Test",
            counters={"loyalty": 4},
        )
        state.players["p1"].mana_pool["C"] = 2

        self.assertTrue(can_activate_talon_of_pain(sink, talon, "p1", 2))
        self.assertFalse(can_activate_talon_of_pain(sink, talon, "p1", 3))  # only 2 mana

        registry = default_semantic_choice_registry()
        x_handler = registry.handler_for_operation(TALON_ACTIVATE_OP)
        t_handler = registry.handler_for_operation(TALON_TARGET_OP)
        item = _make_stack_item(
            ref="stk-talon",
            label="Talon of Pain",
            kind="activated_ability",
            controller="p1",
            source_object_id=talon.object_id,
            op=TALON_ACTIVATE_OP,
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": TALON_ACTIVATE_OP})
        prep_x = x_handler.prepare(sink, item, bound)
        self.assertEqual(prep_x.request.choice.legal_values, ("0", "1", "2"))

        comp_x = x_handler.complete(sink, item, prep_x.continuation_effect, prep_x.request, "2")
        self.assertEqual(len(comp_x.prepend_effects), 1)

        spent = pay_talon_of_pain_cost(sink, talon, "p1", 2)
        self.assertEqual(spent, {"C": 2})
        self.assertTrue(talon.tapped)
        self.assertEqual(talon_of_pain_charge_counters(talon), 1)
        self.assertFalse(can_activate_talon_of_pain(sink, talon, "p1", 0))  # now tapped

        targets = legal_talon_any_targets(sink)
        self.assertIn("player:p1", targets)
        self.assertIn("player:p2", targets)
        self.assertIn(pw.ref, targets)
        self.assertNotIn(talon.ref, targets)

        prep_t = t_handler.prepare(sink, item, comp_x.prepend_effects[0])
        comp_t = t_handler.complete(sink, item, prep_t.continuation_effect, prep_t.request, pw.ref)
        self.assertIsInstance(comp_t.intents[0], TalonOfPainDamageIntent)
        self.assertEqual(comp_t.intents[0].capability, TALON_ACTIVATE_CAPABILITY)
        execute_creation_intent(sink, comp_t.intents[0])
        self.assertEqual(pw.counters["loyalty"], 2)

        # Zero damage deals 0
        execute_creation_intent(
            sink,
            TalonOfPainDamageIntent(
                controller="p1",
                source_ref=talon.ref,
                x_value=0,
                target_kind="player",
                target_id="p2",
            ),
        )
        self.assertEqual(state.players["p2"].life, 40)

    def test_coalborn_entity_targeting_and_no_tap_cost_p2_sb_284(self) -> None:
        sink, state = _make_state(self.card_db)
        coalborn = _add_card(
            state,
            object_id="10",
            ref="coal-1",
            oracle_id=COALBORN_OID,
            printed_name="Coalborn Entity",
            controller="p1",
            type_line="Creature — Elemental",
            tapped=True,
        )
        token_creature = _add_card(
            state,
            object_id="11",
            ref="tok-1",
            oracle_id=COALBORN_OID,
            printed_name="Goblin",
            controller="p2",
            type_line="Creature — Goblin",
            is_token=True,
        )
        nontoken_creature = _add_card(
            state,
            object_id="12",
            ref="ntok-1",
            oracle_id=COALBORN_OID,
            printed_name="Grizzly Bears",
            controller="p2",
            type_line="Creature — Bear",
            is_token=False,
        )
        treasure_token = _add_card(
            state,
            object_id="13",
            ref="treas-1",
            oracle_id=TALON_OID,
            printed_name="Treasure",
            controller="p2",
            type_line="Artifact — Treasure",
            is_token=True,
        )
        planeswalker = _add_card(
            state,
            object_id="14",
            ref="pw-2",
            oracle_id=TALON_OID,
            printed_name="Jace",
            controller="p2",
            type_line="Legendary Planeswalker — Jace",
            counters={"loyalty": 3},
        )

        # Even though tapped, Coalborn Entity can activate if {2}{R} is in pool
        state.players["p1"].mana_pool = {"R": 1, "C": 4, "W": 0, "U": 0, "B": 0, "G": 0}
        self.assertTrue(can_activate_coalborn_entity(sink, coalborn, "p1"))
        pay_coalborn_entity_cost(sink, coalborn, "p1")
        self.assertEqual(state.players["p1"].mana_pool["R"], 0)
        self.assertEqual(state.players["p1"].mana_pool["C"], 2)
        self.assertFalse(can_activate_coalborn_entity(sink, coalborn, "p1"))  # missing R

        legal = legal_coalborn_entity_targets(sink)
        self.assertIn("player:p1", legal)
        self.assertIn("player:p2", legal)
        self.assertIn(token_creature.ref, legal)
        self.assertIn(planeswalker.ref, legal)
        self.assertNotIn(nontoken_creature.ref, legal)
        self.assertNotIn(treasure_token.ref, legal)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(COALBORN_OP)
        item = _make_stack_item(
            ref="stk-coal",
            label="Coalborn Entity",
            kind="activated_ability",
            controller="p1",
            source_object_id=coalborn.object_id,
            op=COALBORN_OP,
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": COALBORN_OP})
        prep = handler.prepare(sink, item, bound)

        # Illegal target rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, nontoken_creature.ref)

        # Legal creature token target
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, token_creature.ref)
        self.assertIsInstance(comp.intents[0], CoalbornEntityDamageIntent)
        self.assertEqual(comp.intents[0].capability, COALBORN_CAPABILITY)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(token_creature.marked_damage, 1)

        # Legal planeswalker target
        execute_creation_intent(
            sink,
            CoalbornEntityDamageIntent(
                controller="p1",
                source_ref=coalborn.ref,
                target_kind="permanent",
                target_id=planeswalker.ref,
            ),
        )
        self.assertEqual(planeswalker.counters["loyalty"], 2)

        # Token ceases to be a token -> fizzles on resolution
        token_creature.is_token = False
        token_creature.annotations.pop("is_token", None)
        execute_creation_intent(
            sink,
            CoalbornEntityDamageIntent(
                controller="p1",
                source_ref=coalborn.ref,
                target_kind="permanent",
                target_id=token_creature.ref,
            ),
        )
        self.assertEqual(token_creature.marked_damage, 1)

    def test_coalborn_triggers_talon_synergy_p2_sb_284(self) -> None:
        sink, state = _make_state(self.card_db)
        talon = _add_card(
            state,
            object_id="20",
            ref="talon-syn",
            oracle_id=TALON_OID,
            printed_name="Talon of Pain",
            controller="p1",
            type_line="Artifact",
        )
        coalborn = _add_card(
            state,
            object_id="21",
            ref="coal-syn",
            oracle_id=COALBORN_OID,
            printed_name="Coalborn Entity",
            controller="p1",
            type_line="Creature — Elemental",
        )
        state.players["p1"].mana_pool = {"R": 1, "C": 2, "W": 0, "U": 0, "B": 0, "G": 0}
        pay_coalborn_entity_cost(sink, coalborn, "p1")
        execute_creation_intent(
            sink,
            CoalbornEntityDamageIntent(
                controller="p1",
                source_ref=coalborn.ref,
                target_kind="player",
                target_id="p2",
            ),
        )
        self.assertEqual(state.players["p2"].life, 39)
        self.assertTrue(talon_of_pain_trigger_applies(sink, talon, "p1", coalborn.ref, "p2", 1))
        execute_creation_intent(
            sink,
            TalonOfPainTriggerIntent(
                controller="p1",
                source_ref=talon.ref,
                damage_source_ref=coalborn.ref,
                recipient_seat="p2",
                damage_amount=1,
            ),
        )
        self.assertEqual(talon_of_pain_charge_counters(talon), 1)
        state.players["p1"].mana_pool["C"] = 1
        pay_talon_of_pain_cost(sink, talon, "p1", 1)
        execute_creation_intent(
            sink,
            TalonOfPainDamageIntent(
                controller="p1",
                source_ref=talon.ref,
                x_value=1,
                target_kind="player",
                target_id="p2",
            ),
        )
        self.assertEqual(state.players["p2"].life, 38)
        self.assertFalse(talon_of_pain_trigger_applies(sink, talon, "p1", talon.ref, "p2", 1))


if __name__ == "__main__":
    unittest.main()
