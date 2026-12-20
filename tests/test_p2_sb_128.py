"""Stage B tests for P2 Batch 4 ``p2-sb-128`` (``p2-b4-08``):

1. Dark Salvation (``f5c2b700-da52-4436-b234-e32ba7759e17``)
2. Empty the Laboratory (``84f3736f-5b2a-40f9-8c3b-c18f8c637c22``)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any
import unittest
from unittest.mock import patch

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_damage_removal_13_choices import (
    DarkSalvationChoiceHandler,
    EmptyTheLaboratoryChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_01_runtime import (
    DARK_SALVATION_CAPABILITY,
    DARK_SALVATION_EVENT,
    DARK_SALVATION_NAME,
    DARK_SALVATION_OP,
    EMPTY_THE_LABORATORY_CAPABILITY,
    EMPTY_THE_LABORATORY_EVENT,
    EMPTY_THE_LABORATORY_NAME,
    EMPTY_THE_LABORATORY_OP,
    DarkSalvationIntent,
    EmptyTheLaboratoryIntent,
    P2_B4_08_INTENT_TYPES,
    P2_B4_08_OPS,
    bind_p2_b4_08_effect,
)


# ---------------------------------------------------------------------------
# Lightweight fake state/sink for deterministic unit verification
# ---------------------------------------------------------------------------

@dataclass
class _FakeCard:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    type_line: str
    power: int | None = None
    toughness: int | None = None
    marked_damage: int = 0
    phased_out: bool = False
    is_token: bool = False
    tapped: bool = False
    colors: list[str] = field(default_factory=list)
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)
    logical_object_id: str = ""

    def __post_init__(self) -> None:
        if not self.logical_object_id:
            self.logical_object_id = self.object_id


@dataclass
class _FakePlayer:
    seat: str
    life: int = 40
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeEvent:
    actor: str
    code: str
    summary: str
    details: dict[str, Any]
    turn_sequence: int = 1


@dataclass
class _FakeState:
    players: dict[str, _FakePlayer]
    cards: dict[str, _FakeCard]
    turn_order: list[str]
    rng_seed: int = 42
    turn_sequence: int = 1
    continuous_effects: list[Any] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    events: list[_FakeEvent] = field(default_factory=list)
    next_timestamp: int = 1
    timestamp_sequence: int = 0
    next_object_seq: int = 100


class _FakeSink:
    def __init__(self, state: _FakeState) -> None:
        self.state = state
        self.logs: list[_FakeEvent] = state.events
        self._ce_seq = 0

    def _next_ref(self, prefix: str) -> str:
        self._ce_seq += 1
        return f"{prefix}:{self._ce_seq}"

    def _next_zone_timestamp(self) -> int:
        self.state.timestamp_sequence += 1
        return self.state.timestamp_sequence

    def display_name(self, object_id: str) -> str:
        c = self.state.cards.get(object_id)
        return c.printed_name if c is not None else object_id

    def _effective_card_data(self, card: _FakeCard) -> dict[str, Any]:
        return {
            "name": card.printed_name,
            "type_line": card.type_line,
            "power": str(card.power) if card.power is not None else None,
            "toughness": str(card.toughness) if card.toughness is not None else None,
            "colors": list(card.colors),
        }

    def allocate_timestamp(self) -> int:
        ts = self.state.next_timestamp
        self.state.next_timestamp += 1
        return ts

    def register_continuous_effect(self, effect: Any) -> Any:
        self.state.continuous_effects.append(effect)
        return effect

    def create_token(
        self,
        controller: str,
        name: str,
        *,
        tapped: bool = False,
        characteristics: dict[str, Any] | None = None,
        reason: str = "",
    ) -> _FakeCard:
        self.state.next_object_seq += 1
        oid = f"tok_{self.state.next_object_seq}"
        ch = characteristics or {}
        card = _FakeCard(
            object_id=oid,
            ref=f"ref:{oid}",
            printed_name=str(ch.get("name", name)),
            owner=controller,
            controller=controller,
            zone="battlefield",
            type_line=str(ch.get("type_line", "Token Creature")),
            power=ch.get("power"),
            toughness=ch.get("toughness"),
            is_token=True,
            tapped=tapped,
            colors=list(ch.get("colors", [])),
            annotations={"type_line": str(ch.get("type_line", "Token Creature"))},
        )
        self.state.cards[oid] = card
        self.state.players[controller].zones["battlefield"].append(oid)
        return card

    def move_card(
        self,
        object_id: str,
        to_zone: str,
        *,
        controller: str | None = None,
        reason: str = "",
    ) -> _FakeCard:
        card = self.state.cards[object_id]
        old_ctrl = card.controller
        old_zone = card.zone
        if old_ctrl in self.state.players and old_zone in self.state.players[old_ctrl].zones:
            z = self.state.players[old_ctrl].zones[old_zone]
            if object_id in z:
                z.remove(object_id)
        if old_zone == "library" and card.owner in self.state.players:
            lz = self.state.players[card.owner].zones["library"]
            if object_id in lz:
                lz.remove(object_id)
        dest_ctrl = controller if controller is not None else card.owner
        card.zone = to_zone
        card.controller = dest_ctrl
        self.state.players[dest_ctrl].zones.setdefault(to_zone, []).append(object_id)
        return card

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        self.state.events.append(
            _FakeEvent(
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=self.state.turn_sequence,
            )
        )


@dataclass
class _FakeContext:
    actor: str
    default_reason: str = "test"


@dataclass
class _FakeStackItem:
    ref: str
    controller: str
    card_ref: str
    x_value: int | None = None
    context: dict[str, Any] = field(default_factory=dict)


def _make_base_state() -> _FakeState:
    return _FakeState(
        players={"p1": _FakePlayer("p1"), "p2": _FakePlayer("p2")},
        cards={},
        turn_order=["p1", "p2"],
    )


def _add_card(
    state: _FakeState,
    object_id: str,
    name: str,
    owner: str,
    zone: str,
    type_line: str,
    *,
    controller: str | None = None,
    power: int | None = None,
    toughness: int | None = None,
) -> _FakeCard:
    ctrl = controller or owner
    card = _FakeCard(
        object_id=object_id,
        ref=f"ref:{object_id}",
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        type_line=type_line,
        power=power,
        toughness=toughness,
        annotations={"type_line": type_line},
    )
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones[zone].append(object_id)
    return card


class TestP2Sb128(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Wire spec & registration checks
    # ------------------------------------------------------------------

    def test_wire_spec_and_registration_p2_sb_128(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b4_08.json")
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        handlers_json = raw["handlers"]
        self.assertEqual(len(handlers_json), 2)
        for h in handlers_json:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        loaded = load_p2_wire_spec_handlers()
        by_name = {
            name: h
            for h in loaded
            for name in h.face_names
            if name in {DARK_SALVATION_NAME, EMPTY_THE_LABORATORY_NAME}
        }
        self.assertIn(DARK_SALVATION_NAME, by_name)
        self.assertIn(EMPTY_THE_LABORATORY_NAME, by_name)

        registry = default_semantic_choice_registry()
        self.assertEqual(
            registry.handler_for_operation(DARK_SALVATION_OP).capability_dependencies,
            (DARK_SALVATION_CAPABILITY,),
        )
        self.assertEqual(
            registry.handler_for_operation(EMPTY_THE_LABORATORY_OP).capability_dependencies,
            (EMPTY_THE_LABORATORY_CAPABILITY,),
        )

        for intent_cls in P2_B4_08_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertIn(DARK_SALVATION_OP, P2_B4_08_OPS)
        self.assertIn(EMPTY_THE_LABORATORY_OP, P2_B4_08_OPS)

    # ------------------------------------------------------------------
    # 2. Dark Salvation tests
    # ------------------------------------------------------------------

    def test_dark_salvation_choice_flow_and_binding_p2_sb_128(self) -> None:
        state = _make_base_state()
        _add_card(state, "c1", "Grizzly Bears", "p2", "battlefield", "Creature — Bear", power=2, toughness=2)
        item = _FakeStackItem(ref="stack:ds1", controller="p1", card_ref="ref:ds", x_value=2)
        bound = bind_p2_b4_08_effect(None, item, {"op": DARK_SALVATION_OP, "p2_b4_08_version": 1})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_x_value"], 2)

        handler = DarkSalvationChoiceHandler()
        ctx = _FakeContext(actor="p1")

        prep1 = handler.prepare(ctx, bound, state)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.field_name, "target_player")

        with self.assertRaises(SemanticChoiceError):
            handler.complete(ctx, prep1.continuation_effect, {"target_player": "p9"}, state)

        comp1 = handler.complete(ctx, prep1.continuation_effect, {"target_player": "p1"}, state)
        next_eff = dict(comp1.prepend_effects[0])
        prep2 = handler.prepare(ctx, next_eff, state)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.field_name, "target_creature")
        self.assertEqual(prep2.request.choice.minimum, 0)
        self.assertEqual(prep2.request.choice.maximum, 1)

        comp2 = handler.complete(ctx, prep2.continuation_effect, {"target_creature": ("ref:c1",)}, state)
        final_eff = dict(comp2.prepend_effects[0])
        prep3 = handler.prepare(ctx, final_eff, state)
        self.assertIsNone(prep3.request)
        intent = handler.build_intent(ctx, final_eff, state)
        self.assertIsInstance(intent, DarkSalvationIntent)
        self.assertEqual(intent.target_player, "p1")
        self.assertEqual(intent.target_creature_ref, "ref:c1")
        self.assertEqual(intent.x_value, 2)

    def test_dark_salvation_auto_skips_when_no_creatures_p2_sb_128(self) -> None:
        state = _make_base_state()
        handler = DarkSalvationChoiceHandler()
        ctx = _FakeContext(actor="p1")
        eff = {
            "op": DARK_SALVATION_OP,
            "p2_b4_08_version": 1,
            "_actor": "p1",
            "_source_ref": "ref:ds",
            "_stack_ref": "stack:ds2",
            "_x_value": 1,
            "_target_player": "p2",
        }
        prep = handler.prepare(ctx, eff, state)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertTrue(prep.auto_continue.prepend_effects[0]["_target_creature_chosen"])
        self.assertEqual(prep.auto_continue.prepend_effects[0]["_target_creature_ref"], "")

    def test_dark_salvation_creates_zombies_and_debuffs_total_count_p2_sb_128(self) -> None:
        state = _make_base_state()
        sink = _FakeSink(state)
        _add_card(state, "z0", "Walking Corpse", "p1", "battlefield", "Creature — Zombie", power=2, toughness=2)
        target = _add_card(state, "bear", "Hill Giant", "p2", "battlefield", "Creature — Giant", power=3, toughness=3)

        def _fake_create_tokens(s, controller, *, name, quantity, tapped=False, characteristics=None, reason=""):
            return tuple(
                s.create_token(controller, name, tapped=tapped, characteristics=characteristics, reason=reason).ref
                for _ in range(quantity)
            )

        with patch("quorune.token_creation.create_tokens", side_effect=_fake_create_tokens):
            intent = DarkSalvationIntent(
                actor="p1",
                stack_ref="stack:ds3",
                source_ref="ref:ds",
                target_player="p1",
                target_creature_ref=target.ref,
                x_value=2,
            )
            actor, details = execute_creation_intent(sink, intent)

        self.assertEqual(actor, "p1")
        self.assertEqual(details["outcome"], "applied")
        self.assertEqual(len(details["created_token_refs"]), 2)
        self.assertEqual(details["zombie_count"], 3)
        self.assertEqual(details["power_delta"], -3)
        self.assertEqual(details["toughness_delta"], -3)
        self.assertEqual(len(state.continuous_effects), 1)
        self.assertEqual(state.events[-1].code, DARK_SALVATION_EVENT)

    # ------------------------------------------------------------------
    # 3. Empty the Laboratory tests
    # ------------------------------------------------------------------

    def test_empty_the_laboratory_choice_modes_p2_sb_128(self) -> None:
        state = _make_base_state()
        _add_card(state, "z1", "Zombie A", "p1", "battlefield", "Creature — Zombie", power=2, toughness=2)
        _add_card(state, "z2", "Zombie B", "p1", "battlefield", "Creature — Zombie", power=2, toughness=2)
        _add_card(state, "z3", "Zombie C", "p1", "battlefield", "Creature — Zombie", power=2, toughness=2)

        handler = EmptyTheLaboratoryChoiceHandler()
        ctx = _FakeContext(actor="p1")

        # X = 0 -> auto-continue with empty sacrifice list
        eff0 = {
            "op": EMPTY_THE_LABORATORY_OP,
            "p2_b4_08_version": 1,
            "_actor": "p1",
            "_source_ref": "ref:el",
            "_stack_ref": "stack:el0",
            "_x_value": 0,
        }
        prep0 = handler.prepare(ctx, eff0, state)
        self.assertIsNone(prep0.request)
        self.assertEqual(prep0.auto_continue.prepend_effects[0]["_sacrifice_refs"], ())

        # X = 5 >= 3 zombies -> auto-continue sacrificing all 3
        eff5 = dict(eff0, _x_value=5, _stack_ref="stack:el5")
        prep5 = handler.prepare(ctx, eff5, state)
        self.assertIsNone(prep5.request)
        self.assertEqual(len(prep5.auto_continue.prepend_effects[0]["_sacrifice_refs"]), 3)

        # X = 2 < 3 zombies -> prompts ObjectChoice with min=2, max=2
        eff2 = dict(eff0, _x_value=2, _stack_ref="stack:el2")
        prep2 = handler.prepare(ctx, eff2, state)
        self.assertIsNotNone(prep2.request)
        choice = prep2.request.choice
        self.assertEqual(choice.minimum, 2)
        self.assertEqual(choice.maximum, 2)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(ctx, prep2.continuation_effect, {"sacrifice_zombies": ("ref:z1",)}, state)

        comp = handler.complete(
            ctx,
            prep2.continuation_effect,
            {"sacrifice_zombies": ("ref:z1", "ref:z3")},
            state,
        )
        intent = handler.build_intent(ctx, dict(comp.prepend_effects[0]), state)
        self.assertIsInstance(intent, EmptyTheLaboratoryIntent)
        self.assertEqual(intent.sacrifice_refs, ("ref:z1", "ref:z3"))

    def test_empty_the_laboratory_reveals_puts_and_bottoms_p2_sb_128(self) -> None:
        state = _make_base_state()
        sink = _FakeSink(state)

        z1 = _add_card(state, "z1", "Zombie 1", "p1", "battlefield", "Creature — Zombie", power=2, toughness=2)
        z2 = _add_card(state, "z2", "Zombie 2", "p1", "battlefield", "Creature — Zombie", power=2, toughness=2)

        # Library order: index 0 is bottom, index -1 is top.
        # Top -> bottom: miss1 (Land), hit1 (Zombie), miss2 (Human), miss3 (Instant), hit2 (Zombie), deep (Zombie)
        deep = _add_card(state, "deep", "Deep Zombie", "p1", "library", "Creature — Zombie", power=2, toughness=2)
        hit2 = _add_card(state, "hit2", "Hit Zombie 2", "p1", "library", "Creature — Zombie", power=3, toughness=3)
        miss3 = _add_card(state, "miss3", "Counterspell", "p1", "library", "Instant")
        miss2 = _add_card(state, "miss2", "Townsfolk", "p1", "library", "Creature — Human", power=1, toughness=1)
        hit1 = _add_card(state, "hit1", "Hit Zombie 1", "p1", "library", "Creature — Zombie", power=2, toughness=2)
        miss1 = _add_card(state, "miss1", "Swamp", "p1", "library", "Basic Land — Swamp")

        self.assertEqual(
            state.players["p1"].zones["library"],
            [
                deep.object_id,
                hit2.object_id,
                miss3.object_id,
                miss2.object_id,
                hit1.object_id,
                miss1.object_id,
            ],
        )

        intent = EmptyTheLaboratoryIntent(
            actor="p1",
            stack_ref="stack:el_exec",
            source_ref="ref:el",
            sacrifice_refs=(z1.ref, z2.ref),
            x_value=2,
        )
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["outcome"], "applied")
        self.assertEqual(details["sacrificed_count"], 2)
        self.assertEqual(set(details["put_onto_battlefield_refs"]), {hit1.ref, hit2.ref})
        self.assertEqual(set(details["bottomed_refs"]), {miss1.ref, miss2.ref, miss3.ref})

        # Both sacrificed zombies are in graveyard.
        self.assertEqual(z1.zone, "graveyard")
        self.assertEqual(z2.zone, "graveyard")
        # Both hit zombie creatures are on battlefield.
        self.assertEqual(hit1.zone, "battlefield")
        self.assertEqual(hit2.zone, "battlefield")
        # Deep zombie remains on top of library; misses are on the bottom.
        lib = state.players["p1"].zones["library"]
        self.assertEqual(lib[-1], deep.object_id)
        self.assertEqual(set(lib[:3]), {miss1.object_id, miss2.object_id, miss3.object_id})
        self.assertEqual(state.events[-1].code, EMPTY_THE_LABORATORY_EVENT)


if __name__ == "__main__":
    unittest.main()
