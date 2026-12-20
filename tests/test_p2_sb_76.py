"""Unit tests for P2 Stage B batch ``p2-sb-76`` (``p2-b3-16``):
- ``Plea for Power`` (``8b886623-5c96-48dd-a3d2-fd5865c58ff5``)
- ``Sail into the West`` (``0a8956d0-bd37-4305-8443-4df043796f6e``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, StackItem
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.draw_library_01_choices import (
    P2_B3_16_CHOICE_HANDLERS,
    PleaForPowerWillOfTheCouncilChoiceHandler,
    SailIntoTheWestWillOfTheCouncilChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.draw_library_plea_sail_runtime import (
    P2_B3_16_INTENT_TYPES,
    P2_B3_16_OPS,
    P2_B3_16_ORACLE_IDS,
    PLEA_FOR_POWER_NAME,
    PLEA_FOR_POWER_OP,
    PLEA_FOR_POWER_ORACLE_ID,
    PleaForPowerDrawIntent,
    PleaForPowerExtraTurnIntent,
    SAIL_INTO_THE_WEST_NAME,
    SAIL_INTO_THE_WEST_OP,
    SAIL_INTO_THE_WEST_ORACLE_ID,
    SailEmbarkChoiceIntent,
    SailExileSelfIntent,
    SailReturnGraveyardIntent,
    apnap_order,
    bind_p2_b3_16_effect,
    plea_outcome,
    sail_outcome,
)


# ---------------------------------------------------------------------------
# Lightweight fake query / sink matching real engine model objects
# ---------------------------------------------------------------------------

class _FakePlayer:
    def __init__(self, seat: str) -> None:
        self.seat = seat
        self.lost = False
        self.zones: dict[str, list[str]] = {
            "library": [],
            "hand": [],
            "graveyard": [],
            "exile": [],
            "battlefield": [],
        }


class _FakeState:
    def __init__(self, seats: tuple[str, ...]) -> None:
        self.turn_order = list(seats)
        self.players = {seat: _FakePlayer(seat) for seat in seats}
        self.cards: dict[str, CardInstance] = {}
        self.stack: list[StackItem] = []
        self.events: list[Event] = []


class _FakeSink:
    def __init__(self, seats: tuple[str, ...] = ("A", "B", "C", "D")) -> None:
        self.state = _FakeState(seats)
        self.extra_turns: list[tuple[str, str | None]] = []
        self.draws: list[tuple[str, int, str]] = []
        self._seq = 0

    def _new_card(
        self,
        seat: str,
        zone: str,
        name: str,
        oracle_id: str,
        *,
        ref: str | None = None,
    ) -> CardInstance:
        self._seq += 1
        oid = f"obj:{self._seq}"
        card = CardInstance(
            object_id=oid,
            ref=ref or f"c:{self._seq}",
            oracle_id=oracle_id,
            printed_name=name,
            owner=seat,
            controller=seat,
            zone=zone,
        )
        self.state.cards[oid] = card
        if zone in self.state.players[seat].zones:
            self.state.players[seat].zones[zone].append(oid)
        return card

    def seed_library(self, seat: str, count: int) -> None:
        for i in range(count):
            self._new_card(
                seat,
                "library",
                f"Island {seat}-{i}",
                "b2c6aa39-8d2a-45e0-a5a6-8a2b3f1a0000",
            )

    def schedule_extra_turn(self, seat: str, *, source: str | None = None) -> None:
        self.extra_turns.append((seat, source))

    def draw(self, seat: str, count: int, *, reason: str = "") -> list[str]:
        self.draws.append((seat, count, reason))
        pstate = self.state.players[seat]
        moved: list[str] = []
        for _ in range(count):
            if not pstate.zones["library"]:
                break
            oid = pstate.zones["library"].pop(0)
            card = self.state.cards[oid]
            card.zone = "hand"
            pstate.zones["hand"].append(oid)
            known = list(getattr(card, "known_to", ()))
            if seat not in known:
                known.append(seat)
            card.known_to = known
            moved.append(oid)
        return moved

    def move_card(self, object_id: str, destination: str, *, reason: str = "") -> None:
        del reason
        card = self.state.cards[object_id]
        old_zone = card.zone
        owner_zones = self.state.players[card.owner].zones
        if old_zone in owner_zones and object_id in owner_zones[old_zone]:
            owner_zones[old_zone].remove(object_id)
        card.zone = destination
        if destination in owner_zones and object_id not in owner_zones[destination]:
            owner_zones[destination].append(object_id)

    def _log(
        self,
        actor: str,
        kind: str,
        message: str,
        details: dict | None = None,
        *,
        importance: int = 1,
        changed_players: list[str] | None = None,
    ) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=len(self.state.events) + 1,
                turn_sequence=1,
                active_player=actor,
                phase="main1",
                step="main1",
                actor=actor,
                code=kind,
                summary=message,
                details=details or {},
                visibility="public",
                importance=importance,
                changed_objects=[],
                changed_players=list(changed_players or []),
            )
        )


class _FakeQuery:
    def __init__(self, sink: _FakeSink, seats: tuple[str, ...]) -> None:
        self._sink = sink
        self.active_seats = seats

    def objects(self, *, zones: tuple[str, ...] = (), owner: str | None = None):
        out = []
        for card in self._sink.state.cards.values():
            if zones and card.zone not in zones:
                continue
            if owner is not None and card.owner != owner:
                continue
            out.append(
                SimpleNamespace(
                    ref=card.ref,
                    object_id=card.object_id,
                    logical_object_id=getattr(card, "logical_object_id", card.object_id),
                    owner=card.owner,
                    controller=card.controller,
                    zone=card.zone,
                    token=bool(getattr(card, "is_token", False)),
                )
            )
        return out


def _drive_choice(handler, sink: _FakeSink, initial_effect: dict, stack_ref: str, controller: str, responder):
    """Run a sequential semantic choice handler through prepare/complete/execute."""
    query = _FakeQuery(sink, tuple(sink.state.turn_order))
    queue: list[dict] = [initial_effect]
    steps: list[dict] = []
    while queue:
        effect = queue.pop(0)
        actor = effect.get("player", controller)
        ctx = SimpleNamespace(
            actor=actor,
            stack_controller=controller,
            stack_ref=stack_ref,
            query=query,
        )
        prep = handler.prepare(effect, ctx)
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)
        if prep.request is None:
            assert prep.auto_continue is not None
            steps.append({"actor": actor, "auto_continue": True, "effect": dict(effect)})
            if prep.auto_continue.prepend_effects:
                queue = [dict(e) for e in prep.auto_continue.prepend_effects] + queue
            continue
        response = responder(actor, prep.request, dict(prep.continuation_effect))
        steps.append({"actor": actor, "auto_continue": False, "effect": dict(prep.continuation_effect), "response": response})
        cont = SimpleNamespace(effect=prep.continuation_effect, stack_ref=stack_ref)
        comp = handler.complete(cont, response, query)
        for intent in comp.intents:
            execute_creation_intent(sink, intent)
        if comp.prepend_effects:
            queue = [dict(e) for e in comp.prepend_effects] + queue
    return steps


# ---------------------------------------------------------------------------
# 1. Wire spec, registry, and cap-fragment checks
# ---------------------------------------------------------------------------

class P2Sb76WireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_76(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        all_faces = {n.casefold() for h in handlers for n in h.face_names}
        self.assertIn("plea for power", all_faces)
        self.assertIn("sail into the west", all_faces)

        registry = default_semantic_choice_registry()
        for op in P2_B3_16_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertTrue(getattr(handler, "requires_round_responder", False))

        for intent_type in P2_B3_16_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

        self.assertEqual(len(P2_B3_16_CHOICE_HANDLERS), 2)
        self.assertEqual(P2_B3_16_ORACLE_IDS[PLEA_FOR_POWER_NAME], PLEA_FOR_POWER_ORACLE_ID)
        self.assertEqual(P2_B3_16_ORACLE_IDS[SAIL_INTO_THE_WEST_NAME], SAIL_INTO_THE_WEST_ORACLE_ID)

        frag_path = Path(__file__).resolve().parents[1] / "local" / "cap-fragments" / "p2_sb_76.json"
        if frag_path.exists():
            frag = json.loads(frag_path.read_text(encoding="utf-8"))
            self.assertEqual(frag["bundle"], "p2-sb-76")
            self.assertNotIn("test_modules", frag)
            for cap in frag["capabilities"]:
                self.assertNotIn("test_modules", cap)


# ---------------------------------------------------------------------------
# 2. Plea for Power tests
# ---------------------------------------------------------------------------

class P2Sb76PleaForPowerTests(unittest.TestCase):
    def test_plea_for_power_time_wins_extra_turn_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B", "C", "D"))
        sink.seed_library("A", 5)
        item = StackItem(stack_id="stk:1", ref="s:1", kind="spell", controller="A", card_object_id=None, label=PLEA_FOR_POWER_NAME)
        bound = bind_p2_b3_16_effect(None, item, {"op": PLEA_FOR_POWER_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None
        votes = {"A": "time", "B": "time", "C": "time", "D": "knowledge"}
        handler = PleaForPowerWillOfTheCouncilChoiceHandler()
        steps = _drive_choice(handler, sink, bound, "s:1", "A", lambda actor, req, eff: {"vote": votes[actor]})

        self.assertEqual([s["actor"] for s in steps], ["A", "B", "C", "D"])
        self.assertEqual(sink.extra_turns, [("A", PLEA_FOR_POWER_NAME)])
        self.assertEqual(sink.draws, [])
        self.assertEqual(plea_outcome([("A", "time"), ("B", "time"), ("C", "knowledge")]), "time")

    def test_plea_for_power_knowledge_wins_draws_three_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B", "C"))
        sink.seed_library("A", 5)
        item = StackItem(stack_id="stk:2", ref="s:2", kind="spell", controller="A", card_object_id=None, label=PLEA_FOR_POWER_NAME)
        bound = bind_p2_b3_16_effect(None, item, {"op": PLEA_FOR_POWER_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None
        votes = {"A": "time", "B": "knowledge", "C": "knowledge"}
        handler = PleaForPowerWillOfTheCouncilChoiceHandler()
        _drive_choice(handler, sink, bound, "s:2", "A", lambda actor, req, eff: {"vote": votes[actor]})

        self.assertEqual(sink.extra_turns, [])
        self.assertEqual(len(sink.state.players["A"].zones["hand"]), 3)
        self.assertEqual(len(sink.state.players["A"].zones["library"]), 2)

    def test_plea_for_power_tie_draws_three_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B", "C", "D"))
        sink.seed_library("A", 4)
        item = StackItem(stack_id="stk:3", ref="s:3", kind="spell", controller="A", card_object_id=None, label=PLEA_FOR_POWER_NAME)
        bound = bind_p2_b3_16_effect(None, item, {"op": PLEA_FOR_POWER_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None
        votes = {"A": "time", "B": "time", "C": "knowledge", "D": "knowledge"}
        handler = PleaForPowerWillOfTheCouncilChoiceHandler()
        _drive_choice(handler, sink, bound, "s:3", "A", lambda actor, req, eff: {"vote": votes[actor]})

        self.assertEqual(sink.extra_turns, [])
        self.assertEqual(len(sink.state.players["A"].zones["hand"]), 3)
        self.assertEqual(plea_outcome([("A", "time"), ("B", "knowledge")]), "knowledge")

    def test_plea_for_power_apnap_order_starts_with_controller_p2_sb_76(self) -> None:
        self.assertEqual(apnap_order(("A", "B", "C", "D"), "C"), ("C", "D", "A", "B"))
        sink = _FakeSink(("A", "B", "C", "D"))
        sink.seed_library("C", 3)
        item = StackItem(stack_id="stk:4", ref="s:4", kind="spell", controller="C", card_object_id=None, label=PLEA_FOR_POWER_NAME)
        bound = bind_p2_b3_16_effect(None, item, {"op": PLEA_FOR_POWER_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None
        handler = PleaForPowerWillOfTheCouncilChoiceHandler()
        steps = _drive_choice(handler, sink, bound, "s:4", "C", lambda actor, req, eff: {"vote": "knowledge"})

        self.assertEqual([s["actor"] for s in steps], ["C", "D", "A", "B"])
        for step in steps:
            self.assertEqual(step["effect"]["player"], step["actor"])
        self.assertEqual(len(sink.state.players["C"].zones["hand"]), 3)

    def test_plea_for_power_rejects_invalid_vote_and_wrong_actor_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B"))
        query = _FakeQuery(sink, ("A", "B"))
        handler = PleaForPowerWillOfTheCouncilChoiceHandler()
        effect = {
            "op": PLEA_FOR_POWER_OP,
            "p2_b3_16_version": 1,
            "controller": "A",
            "player": "A",
            "stack_ref": "s:5",
        }
        wrong_ctx = SimpleNamespace(actor="B", stack_controller="A", stack_ref="s:5", query=query)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(effect, wrong_ctx)

        ok_ctx = SimpleNamespace(actor="A", stack_controller="A", stack_ref="s:5", query=query)
        prep = handler.prepare(effect, ok_ctx)
        cont = SimpleNamespace(effect=prep.continuation_effect, stack_ref="s:5")
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"vote": "return"}, query)


# ---------------------------------------------------------------------------
# 3. Sail into the West tests
# ---------------------------------------------------------------------------

class P2Sb76SailIntoTheWestTests(unittest.TestCase):
    def test_sail_return_wins_returns_cards_and_exiles_self_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B", "C"))
        spell = sink._new_card("A", "stack", SAIL_INTO_THE_WEST_NAME, SAIL_INTO_THE_WEST_ORACLE_ID)
        a_g1 = sink._new_card("A", "graveyard", "Forest A1", "11111111-1111-1111-1111-111111111111")
        a_g2 = sink._new_card("A", "graveyard", "Island A2", "22222222-2222-2222-2222-222222222222")
        a_g3 = sink._new_card("A", "graveyard", "Opt A3", "33333333-3333-3333-3333-333333333333")
        b_g1 = sink._new_card("B", "graveyard", "Swamp B1", "44444444-4444-4444-4444-444444444444")
        # C has empty graveyard -> should auto-continue

        item = StackItem(
            stack_id="stk:10",
            ref="s:10",
            kind="spell",
            controller="A",
            card_object_id=spell.object_id,
            label=SAIL_INTO_THE_WEST_NAME,
        )
        sink.state.stack.append(item)
        bound = bind_p2_b3_16_effect(None, item, {"op": SAIL_INTO_THE_WEST_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None

        def responder(actor, req, eff):
            if eff["_stage"] == "vote":
                return {"vote": "return" if actor in ("A", "B") else "embark"}
            if eff["_stage"] == "return_choose":
                if actor == "A":
                    return {"cards": [a_g1.ref, a_g2.ref]}
                if actor == "B":
                    return {"cards": [b_g1.ref]}
            raise AssertionError(f"Unexpected stage {eff['_stage']!r} for {actor}")

        handler = SailIntoTheWestWillOfTheCouncilChoiceHandler()
        steps = _drive_choice(handler, sink, bound, "s:10", "A", responder)

        self.assertEqual(a_g1.zone, "hand")
        self.assertEqual(a_g2.zone, "hand")
        self.assertEqual(a_g3.zone, "graveyard")
        self.assertEqual(b_g1.zone, "hand")
        self.assertEqual(spell.zone, "exile")
        self.assertTrue(any(s["actor"] == "C" and s["auto_continue"] for s in steps))

    def test_sail_return_empty_graveyard_auto_continues_and_exiles_self_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B"))
        spell = sink._new_card("A", "stack", SAIL_INTO_THE_WEST_NAME, SAIL_INTO_THE_WEST_ORACLE_ID)
        item = StackItem(
            stack_id="stk:11",
            ref="s:11",
            kind="spell",
            controller="A",
            card_object_id=spell.object_id,
            label=SAIL_INTO_THE_WEST_NAME,
        )
        sink.state.stack.append(item)
        bound = bind_p2_b3_16_effect(None, item, {"op": SAIL_INTO_THE_WEST_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None
        handler = SailIntoTheWestWillOfTheCouncilChoiceHandler()
        _drive_choice(handler, sink, bound, "s:11", "A", lambda actor, req, eff: {"vote": "return"})

        self.assertEqual(spell.zone, "exile")

    def test_sail_embark_wins_optional_wheel_and_no_exile_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B", "C"))
        spell = sink._new_card("A", "stack", SAIL_INTO_THE_WEST_NAME, SAIL_INTO_THE_WEST_ORACLE_ID)
        sink.seed_library("A", 10)
        sink.seed_library("B", 10)
        sink.seed_library("C", 10)
        sink._new_card("A", "hand", "Old A1", "aaaa1111-1111-1111-1111-111111111111")
        sink._new_card("A", "hand", "Old A2", "aaaa2222-2222-2222-2222-222222222222")
        sink._new_card("B", "hand", "Keep B1", "bbbb1111-1111-1111-1111-111111111111")
        # C starts with an empty hand and chooses discard_and_draw -> draws 7!

        item = StackItem(
            stack_id="stk:12",
            ref="s:12",
            kind="spell",
            controller="A",
            card_object_id=spell.object_id,
            label=SAIL_INTO_THE_WEST_NAME,
        )
        sink.state.stack.append(item)
        bound = bind_p2_b3_16_effect(None, item, {"op": SAIL_INTO_THE_WEST_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None

        def responder(actor, req, eff):
            if eff["_stage"] == "vote":
                return {"vote": "embark" if actor in ("B", "C") else "return"}
            if eff["_stage"] == "embark_choose":
                return {"choice": "decline" if actor == "B" else "discard_and_draw"}
            raise AssertionError(f"Unexpected stage {eff['_stage']!r}")

        handler = SailIntoTheWestWillOfTheCouncilChoiceHandler()
        _drive_choice(handler, sink, bound, "s:12", "A", responder)

        self.assertEqual(len(sink.state.players["A"].zones["hand"]), 7)
        self.assertEqual(len(sink.state.players["A"].zones["graveyard"]), 2)
        self.assertEqual(len(sink.state.players["B"].zones["hand"]), 1)
        self.assertEqual(len(sink.state.players["B"].zones["graveyard"]), 0)
        self.assertEqual(len(sink.state.players["C"].zones["hand"]), 7)
        # Spell is NOT exiled on embark branch
        self.assertEqual(spell.zone, "stack")

    def test_sail_tie_chooses_embark_branch_p2_sb_76(self) -> None:
        self.assertEqual(sail_outcome([("A", "return"), ("B", "embark")]), "embark")
        sink = _FakeSink(("A", "B"))
        spell = sink._new_card("A", "stack", SAIL_INTO_THE_WEST_NAME, SAIL_INTO_THE_WEST_ORACLE_ID)
        sink.seed_library("A", 7)
        sink.seed_library("B", 7)
        item = StackItem(
            stack_id="stk:13",
            ref="s:13",
            kind="spell",
            controller="A",
            card_object_id=spell.object_id,
            label=SAIL_INTO_THE_WEST_NAME,
        )
        sink.state.stack.append(item)
        bound = bind_p2_b3_16_effect(None, item, {"op": SAIL_INTO_THE_WEST_OP, "p2_b3_16_version": 1, "controller": "$controller"})
        assert bound is not None

        def responder(actor, req, eff):
            if eff["_stage"] == "vote":
                return {"vote": "return" if actor == "A" else "embark"}
            return {"choice": "discard_and_draw"}

        handler = SailIntoTheWestWillOfTheCouncilChoiceHandler()
        _drive_choice(handler, sink, bound, "s:13", "A", responder)

        self.assertEqual(len(sink.state.players["A"].zones["hand"]), 7)
        self.assertEqual(len(sink.state.players["B"].zones["hand"]), 7)
        self.assertEqual(spell.zone, "stack")

    def test_sail_return_rejects_more_than_two_or_foreign_card_p2_sb_76(self) -> None:
        sink = _FakeSink(("A", "B"))
        a1 = sink._new_card("A", "graveyard", "A1", "11111111-1111-1111-1111-111111111111")
        a2 = sink._new_card("A", "graveyard", "A2", "22222222-2222-2222-2222-222222222222")
        a3 = sink._new_card("A", "graveyard", "A3", "33333333-3333-3333-3333-333333333333")
        b1 = sink._new_card("B", "graveyard", "B1", "44444444-4444-4444-4444-444444444444")
        query = _FakeQuery(sink, ("A", "B"))
        handler = SailIntoTheWestWillOfTheCouncilChoiceHandler()
        effect = {
            "op": SAIL_INTO_THE_WEST_OP,
            "p2_b3_16_version": 1,
            "controller": "A",
            "player": "A",
            "stack_ref": "s:14",
            "source_object_id": "",
            "_stage": "return_choose",
            "_order": ("A", "B"),
            "_ballots": (("A", "return"), ("B", "return")),
            "_index": 0,
        }
        ctx = SimpleNamespace(actor="A", stack_controller="A", stack_ref="s:14", query=query)
        prep = handler.prepare(effect, ctx)
        cont = SimpleNamespace(effect=prep.continuation_effect, stack_ref="s:14")

        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"cards": [a1.ref, a2.ref, a3.ref]}, query)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"cards": [b1.ref]}, query)


if __name__ == "__main__":
    unittest.main()
