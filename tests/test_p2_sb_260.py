"""Unit tests for P2 Stage B batch ``p2-sb-260`` (bundle ``p2-b6-20``).

Covers:
1. ``No Witnesses`` (``0639bd82-084f-47d5-b158-05dfc29efa40``)
2. ``Projektor Inspector`` (``58b27a79-ba63-45d4-84ee-423ce0d91f6b``)
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_witnesses_projektor_runtime import (
    NO_WITNESSES_NAME,
    NO_WITNESSES_OP,
    NO_WITNESSES_ORACLE_ID,
    P2_B6_20_INTENT_TYPES,
    P2_B6_20_OPS,
    PROJEKTOR_INSPECTOR_DISCARD_OP,
    PROJEKTOR_INSPECTOR_NAME,
    PROJEKTOR_INSPECTOR_OP,
    PROJEKTOR_INSPECTOR_ORACLE_ID,
    bind_p2_b6_20_effect,
    build_projektor_inspector_trigger_item,
    does_projektor_inspector_trigger,
)
from tests.common import resolve_pinned_card_db

_REPO_ROOT = Path(__file__).resolve().parent.parent
_WIRE_SPEC_PATH = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_20.json"
_FRAGMENT_PATH = _REPO_ROOT / "local" / "cap-fragments" / "p2_sb_260.json"

_DETECTIVE_OID = "020963ef-24c0-48cc-8776-bc257df684bc"
_DETECTIVE_NAME = "April O'Neil, Human Element"
_BEAR_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_BEAR_NAME = "Grizzly Bears"
_INDESTRUCTIBLE_OID = "f90fe86c-5cca-483b-93c2-6e856fa01c88"
_INDESTRUCTIBLE_NAME = "Darksteel Myr"
_PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
_PLAINS_NAME = "Plains"
_ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
_ISLAND_NAME = "Island"


class _FakeSink:
    """Minimal state host implementing the sink surface used by p2_b6_20."""

    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._next_token_id = 1

    def _log(
        self, actor: str, code: str, summary: str, details: dict[str, Any]
    ) -> None:
        event = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.turn_order[0],
            phase="main",
            step="main_1",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(event)

    def _remove_from_zones(self, object_id: str) -> None:
        for pstate in self.state.players.values():
            for zlist in pstate.zones.values():
                if isinstance(zlist, list) and object_id in zlist:
                    zlist.remove(object_id)

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        tapped: bool | None = None,
    ) -> None:
        card = self.state.cards[object_id]
        self._remove_from_zones(object_id)
        target_owner = controller or card.owner
        zlist = self.state.players[target_owner].zones.setdefault(destination, [])
        zlist.append(object_id)
        card.zone = destination
        if controller is not None:
            card.controller = controller
        if tapped is not None:
            card.tapped = tapped

    def move_cards_simultaneously(
        self,
        changes: list[tuple[str, str]],
        *,
        reason: str = "",
        destination_controllers: dict[str, str] | None = None,
    ) -> None:
        del reason
        for oid, dest in changes:
            dest_ctrl = (
                destination_controllers.get(oid) if destination_controllers else None
            )
            self.move_card(oid, dest, controller=dest_ctrl)

    def create_token(
        self,
        controller: str,
        *,
        name: str,
        quantity: int = 1,
        characteristics: dict[str, Any] | None = None,
        reason: str = "",
    ) -> list[str]:
        del reason
        created: list[str] = []
        for _ in range(quantity):
            oid = f"tok-{self._next_token_id}"
            self._next_token_id += 1
            ann: dict[str, Any] = {}
            if characteristics:
                ann.update(characteristics)
            tok = CardInstance(
                object_id=oid,
                ref=f"ref:{oid}",
                oracle_id="",
                printed_name=name,
                marked_damage=0,
                annotations=ann,
                zone="battlefield",
                owner=controller,
                controller=controller,
                is_token=True,
            )
            self.state.cards[oid] = tok
            self.state.players[controller].zones.setdefault("battlefield", []).append(
                oid
            )
            created.append(oid)
        return created

    def draw_cards(self, actor: str, count: int) -> list[str]:
        pstate = self.state.players[actor]
        lib = pstate.zones.setdefault("library", [])
        hand = pstate.zones.setdefault("hand", [])
        drawn: list[str] = []
        for _ in range(count):
            if not lib:
                break
            oid = lib.pop()
            hand.append(oid)
            card = self.state.cards[oid]
            card.zone = "hand"
            card.controller = actor
            drawn.append(oid)
        return drawn


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for pstate in players.values():
        for z in ("library", "hand", "battlefield", "graveyard", "exile", "stack"):
            pstate.zones.setdefault(z, [])
    return GameState(
        game_id="test-p2-sb-260",
        config=GameConfig(seed=260),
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
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


def _strip_reminder_text(text: str) -> str:
    stripped = re.sub(r"\s*\([^)]*\)", "", text)
    return re.sub(r"\s+", " ", stripped).strip()


class TestP2Sb260(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_registry_and_fragment_p2_sb_260(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B6_20_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B6_20_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            set(by_name.keys()), {NO_WITNESSES_NAME, PROJEKTOR_INSPECTOR_NAME}
        )
        for name, oid in (
            (NO_WITNESSES_NAME, NO_WITNESSES_ORACLE_ID),
            (PROJEKTOR_INSPECTOR_NAME, PROJEKTOR_INSPECTOR_ORACLE_ID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            expected_material = _strip_reminder_text(rec.oracle_text)
            node = by_name[name]["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], expected_material)
            self.assertTrue(node["lowerable"])

        if _FRAGMENT_PATH.exists():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-260")
            frag_oids = {c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(
                frag_oids, {NO_WITNESSES_ORACLE_ID, PROJEKTOR_INSPECTOR_ORACLE_ID}
            )

        state = _make_state(("p1", "p2"))
        nw = _add_card(
            state,
            object_id="nw-1",
            oracle_id=NO_WITNESSES_ORACLE_ID,
            printed_name=NO_WITNESSES_NAME,
            zone="stack",
            owner="p1",
        )
        item = StackItem(
            ref="stack:nw-1",
            stack_id="nw-1",
            label=NO_WITNESSES_NAME,
            kind="spell",
            controller="p1",
            source_object_id=nw.object_id,
            context={
                "effects": [
                    {
                        "op": NO_WITNESSES_OP,
                        "p2_b6_20_version": 1,
                        "player": "$controller",
                    }
                ]
            },
        )
        sink = _FakeSink(state, self.card_db)
        bound = bind_p2_b6_20_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["source_ref"], nw.ref)

    def test_no_witnesses_single_leader_and_indestructible_p2_sb_260(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        sink = _FakeSink(state, self.card_db)

        nw = _add_card(
            state,
            object_id="nw-1",
            oracle_id=NO_WITNESSES_ORACLE_ID,
            printed_name=NO_WITNESSES_NAME,
            zone="stack",
            owner="p1",
        )
        # p1: 1 creature + 1 land
        c_p1 = _add_card(
            state,
            object_id="c-p1-1",
            oracle_id=_BEAR_OID,
            printed_name=_BEAR_NAME,
            zone="battlefield",
            owner="p1",
        )
        land_p1 = _add_card(
            state,
            object_id="l-p1-1",
            oracle_id=_PLAINS_OID,
            printed_name=_PLAINS_NAME,
            zone="battlefield",
            owner="p1",
        )
        # p2: 2 creatures (leader), one of which is indestructible
        c_p2_a = _add_card(
            state,
            object_id="c-p2-1",
            oracle_id=_BEAR_OID,
            printed_name=_BEAR_NAME,
            zone="battlefield",
            owner="p2",
        )
        c_p2_ind = _add_card(
            state,
            object_id="c-p2-2",
            oracle_id=_INDESTRUCTIBLE_OID,
            printed_name=_INDESTRUCTIBLE_NAME,
            zone="battlefield",
            owner="p2",
        )
        # p3: 0 creatures

        handler = default_semantic_choice_registry().handler_for_operation(
            NO_WITNESSES_OP
        )
        effect = {
            "op": NO_WITNESSES_OP,
            "p2_b6_20_version": 1,
            "player": "p1",
            "source_ref": nw.ref,
        }
        prep = handler.prepare(sink, "p1", effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, "p1", prep.continuation_effect, None)
        _, details = execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(details["max_creature_count"], 2)
        self.assertEqual(details["investigating_players"], ["p2"])
        self.assertEqual(len(details["clue_tokens_created"]["p2"]), 1)
        clue_oid = details["clue_tokens_created"]["p2"][0]
        clue = state.cards[clue_oid]
        self.assertEqual(clue.printed_name, "Clue")
        self.assertTrue(clue.is_token)
        self.assertEqual(clue.controller, "p2")
        self.assertEqual(clue.zone, "battlefield")

        # Non-indestructible creatures destroyed; indestructible and land survive.
        self.assertEqual(c_p1.zone, "graveyard")
        self.assertEqual(c_p2_a.zone, "graveyard")
        self.assertEqual(c_p2_ind.zone, "battlefield")
        self.assertEqual(land_p1.zone, "battlefield")
        self.assertEqual(details["indestructible_refs"], [c_p2_ind.ref])

    def test_no_witnesses_tie_investigates_in_apnap_order_p2_sb_260(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        sink = _FakeSink(state, self.card_db)

        nw = _add_card(
            state,
            object_id="nw-tie",
            oracle_id=NO_WITNESSES_ORACLE_ID,
            printed_name=NO_WITNESSES_NAME,
            zone="stack",
            owner="p1",
        )
        # p1 and p3 tied at 2 creatures; p2 has 1 creature.
        for oid, owner in (
            ("p1-a", "p1"),
            ("p1-b", "p1"),
            ("p2-a", "p2"),
            ("p3-a", "p3"),
            ("p3-b", "p3"),
        ):
            _add_card(
                state,
                object_id=oid,
                oracle_id=_BEAR_OID,
                printed_name=_BEAR_NAME,
                zone="battlefield",
                owner=owner,
            )

        handler = default_semantic_choice_registry().handler_for_operation(
            NO_WITNESSES_OP
        )
        effect = {
            "op": NO_WITNESSES_OP,
            "p2_b6_20_version": 1,
            "player": "p1",
            "source_ref": nw.ref,
        }
        comp = handler.complete(sink, "p1", effect, None)
        _, details = execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(details["max_creature_count"], 2)
        self.assertEqual(details["investigating_players"], ["p1", "p3"])
        self.assertEqual(set(details["clue_tokens_created"].keys()), {"p1", "p3"})
        for oid in ("p1-a", "p1-b", "p2-a", "p3-a", "p3-b"):
            self.assertEqual(state.cards[oid].zone, "graveyard")

    def test_no_witnesses_zero_creatures_all_investigate_p2_sb_260(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        nw = _add_card(
            state,
            object_id="nw-zero",
            oracle_id=NO_WITNESSES_ORACLE_ID,
            printed_name=NO_WITNESSES_NAME,
            zone="stack",
            owner="p1",
        )
        handler = default_semantic_choice_registry().handler_for_operation(
            NO_WITNESSES_OP
        )
        effect = {
            "op": NO_WITNESSES_OP,
            "p2_b6_20_version": 1,
            "player": "p1",
            "source_ref": nw.ref,
        }
        comp = handler.complete(sink, "p1", effect, None)
        _, details = execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(details["max_creature_count"], 0)
        self.assertEqual(details["investigating_players"], ["p1", "p2"])
        self.assertEqual(len(details["clue_tokens_created"]["p1"]), 1)
        self.assertEqual(len(details["clue_tokens_created"]["p2"]), 1)
        self.assertEqual(details["destroyed_refs"], [])

    def test_projektor_inspector_trigger_matching_p2_sb_260(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        insp = _add_card(
            state,
            object_id="insp-1",
            oracle_id=PROJEKTOR_INSPECTOR_ORACLE_ID,
            printed_name=PROJEKTOR_INSPECTOR_NAME,
            zone="battlefield",
            owner="p1",
        )
        other_det = _add_card(
            state,
            object_id="det-p1",
            oracle_id=_DETECTIVE_OID,
            printed_name=_DETECTIVE_NAME,
            zone="battlefield",
            owner="p1",
        )
        opp_det = _add_card(
            state,
            object_id="det-p2",
            oracle_id=_DETECTIVE_OID,
            printed_name=_DETECTIVE_NAME,
            zone="battlefield",
            owner="p2",
        )
        bear_p1 = _add_card(
            state,
            object_id="bear-p1",
            oracle_id=_BEAR_OID,
            printed_name=_BEAR_NAME,
            zone="battlefield",
            owner="p1",
        )

        def _ev(code: str, **details: Any) -> Event:
            return Event(
                event_id=1,
                revision=1,
                turn_sequence=1,
                active_player="p1",
                phase="main",
                step="main_1",
                actor="p1",
                code=code,
                summary=code,
                details=details,
            )

        self.assertTrue(
            does_projektor_inspector_trigger(
                sink, insp, _ev("card.entered_battlefield", object_id=insp.object_id)
            )
        )
        self.assertTrue(
            does_projektor_inspector_trigger(
                sink,
                insp,
                _ev("card.entered_battlefield", object_id=other_det.object_id),
            )
        )
        self.assertTrue(
            does_projektor_inspector_trigger(
                sink, insp, _ev(TURN_FACE_UP_EVENT, object_id=other_det.object_id)
            )
        )
        self.assertFalse(
            does_projektor_inspector_trigger(
                sink, insp, _ev("card.entered_battlefield", object_id=bear_p1.object_id)
            )
        )
        self.assertFalse(
            does_projektor_inspector_trigger(
                sink, insp, _ev("card.entered_battlefield", object_id=opp_det.object_id)
            )
        )
        self.assertFalse(
            does_projektor_inspector_trigger(
                sink, insp, _ev(TURN_FACE_UP_EVENT, object_id=opp_det.object_id)
            )
        )

        item = build_projektor_inspector_trigger_item(
            insp,
            trigger_event=TURN_FACE_UP_EVENT,
            trigger_subject_ref=other_det.ref,
            stack_id="pi-1",
        )
        self.assertIsNone(item.card_object_id)
        self.assertEqual(item.kind, "triggered_ability")
        bound = bind_p2_b6_20_effect(sink, item, item.context["effects"][0])
        self.assertEqual(bound["op"], PROJEKTOR_INSPECTOR_OP)
        self.assertEqual(bound["trigger_subject_ref"], other_det.ref)

    def test_projektor_inspector_decline_p2_sb_260(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        insp = _add_card(
            state,
            object_id="insp-1",
            oracle_id=PROJEKTOR_INSPECTOR_ORACLE_ID,
            printed_name=PROJEKTOR_INSPECTOR_NAME,
            zone="battlefield",
            owner="p1",
        )
        lib_card = _add_card(
            state,
            object_id="lib-1",
            oracle_id=_ISLAND_OID,
            printed_name=_ISLAND_NAME,
            zone="library",
            owner="p1",
        )
        hand_card = _add_card(
            state,
            object_id="hand-1",
            oracle_id=_PLAINS_OID,
            printed_name=_PLAINS_NAME,
            zone="hand",
            owner="p1",
        )

        handler = default_semantic_choice_registry().handler_for_operation(
            PROJEKTOR_INSPECTOR_OP
        )
        effect = {
            "op": PROJEKTOR_INSPECTOR_OP,
            "p2_b6_20_version": 1,
            "player": "p1",
            "source_ref": insp.ref,
            "trigger_event": "card.entered_battlefield",
            "trigger_subject_ref": insp.ref,
        }
        prep = handler.prepare(sink, "p1", effect)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, "p1", prep.continuation_effect, "no")
        self.assertEqual(comp.prepend_effects, ())
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["declined"])
        self.assertFalse(details["drew_card"])
        self.assertEqual(lib_card.zone, "library")
        self.assertEqual(hand_card.zone, "hand")

    def test_projektor_inspector_draw_then_discard_drawn_card_p2_sb_260(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        insp = _add_card(
            state,
            object_id="insp-1",
            oracle_id=PROJEKTOR_INSPECTOR_ORACLE_ID,
            printed_name=PROJEKTOR_INSPECTOR_NAME,
            zone="battlefield",
            owner="p1",
        )
        lib_card = _add_card(
            state,
            object_id="lib-1",
            oracle_id=_ISLAND_OID,
            printed_name=_ISLAND_NAME,
            zone="library",
            owner="p1",
        )
        hand_card = _add_card(
            state,
            object_id="hand-1",
            oracle_id=_PLAINS_OID,
            printed_name=_PLAINS_NAME,
            zone="hand",
            owner="p1",
        )

        registry = default_semantic_choice_registry()
        draw_handler = registry.handler_for_operation(PROJEKTOR_INSPECTOR_OP)
        discard_handler = registry.handler_for_operation(PROJEKTOR_INSPECTOR_DISCARD_OP)

        effect = {
            "op": PROJEKTOR_INSPECTOR_OP,
            "p2_b6_20_version": 1,
            "player": "p1",
            "source_ref": insp.ref,
            "trigger_event": TURN_FACE_UP_EVENT,
            "trigger_subject_ref": insp.ref,
        }
        prep = draw_handler.prepare(sink, "p1", effect)
        comp = draw_handler.complete(sink, "p1", prep.continuation_effect, "yes")
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(
            comp.prepend_effects[0]["op"], PROJEKTOR_INSPECTOR_DISCARD_OP
        )

        _, draw_details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(draw_details["drew_card"])
        self.assertEqual(lib_card.zone, "hand")

        # Player can now choose the newly drawn card to discard.
        d_prep = discard_handler.prepare(sink, "p1", comp.prepend_effects[0])
        self.assertIsNotNone(d_prep.request)
        self.assertIn(lib_card.ref, d_prep.request.choice.legal_refs)
        self.assertIn(hand_card.ref, d_prep.request.choice.legal_refs)

        d_comp = discard_handler.complete(
            sink, "p1", d_prep.continuation_effect, lib_card.ref
        )
        _, discard_details = execute_creation_intent(sink, d_comp.intents[0])
        self.assertTrue(discard_details["discarded"])
        self.assertEqual(lib_card.zone, "graveyard")
        self.assertEqual(hand_card.zone, "hand")

    def test_projektor_inspector_empty_library_skips_discard_p2_sb_260(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)

        insp = _add_card(
            state,
            object_id="insp-1",
            oracle_id=PROJEKTOR_INSPECTOR_ORACLE_ID,
            printed_name=PROJEKTOR_INSPECTOR_NAME,
            zone="battlefield",
            owner="p1",
        )
        hand_card = _add_card(
            state,
            object_id="hand-1",
            oracle_id=_PLAINS_OID,
            printed_name=_PLAINS_NAME,
            zone="hand",
            owner="p1",
        )

        registry = default_semantic_choice_registry()
        draw_handler = registry.handler_for_operation(PROJEKTOR_INSPECTOR_OP)
        discard_handler = registry.handler_for_operation(PROJEKTOR_INSPECTOR_DISCARD_OP)

        effect = {
            "op": PROJEKTOR_INSPECTOR_OP,
            "p2_b6_20_version": 1,
            "player": "p1",
            "source_ref": insp.ref,
            "trigger_event": "card.entered_battlefield",
            "trigger_subject_ref": insp.ref,
        }
        prep = draw_handler.prepare(sink, "p1", effect)
        comp = draw_handler.complete(sink, "p1", prep.continuation_effect, "yes")
        _, draw_details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(draw_details["drew_card"])

        d_prep = discard_handler.prepare(sink, "p1", comp.prepend_effects[0])
        self.assertIsNone(d_prep.request)
        self.assertIsNotNone(d_prep.auto_continue)
        self.assertEqual(d_prep.auto_continue.reason, "projektor_inspector_did_not_draw")
        self.assertEqual(hand_card.zone, "hand")


if __name__ == "__main__":
    unittest.main()
