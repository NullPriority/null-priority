"""Stage B tests for P2 Batch 6 ``p2-sb-262`` (``p2-b6-22``):
- Thunder Salvo (``d3ce7c83-986f-410a-ae00-6c1c1f918a2b``)
- Auditore Ambush (``72075231-e3b3-46cc-b994-2d95b24cf904``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_thunder_auditore_runtime import (
    AUDITORE_AMBUSH_BOUNCE_OP,
    AUDITORE_AMBUSH_NAME,
    AUDITORE_AMBUSH_OP,
    AUDITORE_AMBUSH_ORACLE_ID,
    AUDITORE_AMBUSH_PLAYER_OP,
    AUDITORE_AMBUSH_SEARCH_OP,
    AUDITORE_AMBUSH_ZONES_OP,
    AUDITORE_MODE_BOTH,
    AUDITORE_MODE_BOUNCE,
    AUDITORE_MODE_SEARCH,
    AUDITORE_OPTION_DECLINE,
    AUDITORE_ZONE_BOTH,
    AUDITORE_ZONE_GRAVEYARD,
    AUDITORE_ZONE_LIBRARY,
    EZIO_BLADE_OF_VENGEANCE_NAME,
    THUNDER_SALVO_NAME,
    THUNDER_SALVO_OP,
    THUNDER_SALVO_ORACLE_ID,
    AuditoreAmbushBounceIntent,
    AuditoreAmbushSearchIntent,
    ThunderSalvoIntent,
    bind_p2_b6_22_effect,
    compute_thunder_salvo_damage,
)
from tests.common import resolve_pinned_card_db

EZIO_ORACLE_ID = "2127a245-d664-45cb-8ed1-0024de1a10df"
BEARS_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
GIANT_ORACLE_ID = "342199e0-15b6-4824-83da-25caef2592b3"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        eid = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=eid,
                revision=self.state.revision,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.turn_order[0],
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seed: int = 262) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-262",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=("p1", "p2"),
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=3,
    )


def _add_card(
    state: GameState,
    oid: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
) -> CardInstance:
    ctrl = controller or owner
    ann = {"type_line": type_line} if type_line else {}
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[oid] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, []).append(oid)
    return card


def _add_cast_event(
    state: GameState,
    actor: str,
    turn_sequence: int,
    ref: str,
    object_id: str,
) -> None:
    eid = len(state.events) + 1
    state.events.append(
        Event(
            event_id=eid,
            revision=state.revision,
            turn_sequence=turn_sequence,
            active_player=actor,
            phase="main1",
            step="main",
            actor=actor,
            code="stack.cast",
            summary=f"{actor} cast {ref}",
            details={"ref": ref, "object_id": object_id},
        )
    )


class TestP2Sb262WireAndRegistry(unittest.TestCase):
    def test_wire_spec_matches_db_p2_sb_262(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b6_22.json")
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        by_name = {h["card_name"]: h for h in data["handlers"]}
        self.assertIn(THUNDER_SALVO_NAME, by_name)
        self.assertIn(AUDITORE_AMBUSH_NAME, by_name)
        db = CardDatabase(resolve_pinned_card_db())
        for name, oid in (
            (THUNDER_SALVO_NAME, THUNDER_SALVO_ORACLE_ID),
            (AUDITORE_AMBUSH_NAME, AUDITORE_AMBUSH_ORACLE_ID),
        ):
            rec = db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            node = handler["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)

    def test_registry_and_binding_p2_sb_262(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            THUNDER_SALVO_OP,
            AUDITORE_AMBUSH_OP,
            AUDITORE_AMBUSH_BOUNCE_OP,
            AUDITORE_AMBUSH_PLAYER_OP,
            AUDITORE_AMBUSH_ZONES_OP,
            AUDITORE_AMBUSH_SEARCH_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        state = _make_state()
        db = CardDatabase(resolve_pinned_card_db())
        sink = _FakeSink(state, db)
        item = StackItem(
            ref="stk-1",
            stack_id="1",
            label=THUNDER_SALVO_NAME,
            kind="spell",
            controller="p1",
            source_object_id="100",
            context={"effects": [{"op": THUNDER_SALVO_OP}]},
        )
        bound = bind_p2_b6_22_effect(sink, item, {"op": THUNDER_SALVO_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "stk-1")
        self.assertEqual(bound["source_object_id"], "100")


class TestThunderSalvoP2Sb262(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.registry = default_semantic_choice_registry()

    def test_thunder_salvo_base_damage_two_p2_sb_262(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        salvo = _add_card(
            state, "10", "salvo-1", THUNDER_SALVO_ORACLE_ID, THUNDER_SALVO_NAME, "stack", "p1"
        )
        giant = _add_card(
            state, "20", "giant-1", GIANT_ORACLE_ID, "Hill Giant", "battlefield", "p2",
            type_line="Creature — Giant",
        )
        _add_cast_event(state, "p1", state.turn_sequence, salvo.ref, salvo.object_id)
        item = StackItem(
            ref="salvo-1", stack_id="10", label=THUNDER_SALVO_NAME, kind="spell",
            controller="p1", source_object_id="10", context={"effects": [{"op": THUNDER_SALVO_OP}]},
        )
        handler = self.registry.handler_for_operation(THUNDER_SALVO_OP)
        prep = handler.prepare(sink, item, {"op": THUNDER_SALVO_OP, "controller": "p1", "source_ref": "salvo-1", "source_object_id": "10"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["damage"], 2)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"target_creature_ref": "giant-1"})
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], ThunderSalvoIntent)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(giant.marked_damage, 2)

    def test_thunder_salvo_counts_only_other_own_spells_this_turn_p2_sb_262(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        salvo = _add_card(
            state, "10", "salvo-1", THUNDER_SALVO_ORACLE_ID, THUNDER_SALVO_NAME, "stack", "p1"
        )
        bears = _add_card(
            state, "21", "bears-1", BEARS_ORACLE_ID, "Grizzly Bears", "battlefield", "p2",
            type_line="Creature — Bear",
        )
        # Other spells by p1 this turn (2)
        _add_cast_event(state, "p1", state.turn_sequence, "opt-1", "11")
        _add_cast_event(state, "p1", state.turn_sequence, "bolt-1", "12")
        # Thunder Salvo itself (excluded)
        _add_cast_event(state, "p1", state.turn_sequence, salvo.ref, salvo.object_id)
        # Opponent spell this turn (excluded)
        _add_cast_event(state, "p2", state.turn_sequence, "opp-1", "13")
        # p1 spell from a previous turn (excluded)
        _add_cast_event(state, "p1", state.turn_sequence - 1, "old-1", "14")
        dmg = compute_thunder_salvo_damage(sink, "p1", source_ref="salvo-1", source_object_id="10")
        self.assertEqual(dmg, 4)
        execute_creation_intent(
            sink,
            ThunderSalvoIntent(
                controller="p1",
                source_ref="salvo-1",
                target_creature_ref=bears.ref,
                damage=dmg,
            ),
        )
        self.assertEqual(bears.marked_damage, 4)

    def test_thunder_salvo_rejects_illegal_target_and_fizzles_p2_sb_262(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state, "20", "bears-1", BEARS_ORACLE_ID, "Grizzly Bears", "battlefield", "p2",
            type_line="Creature — Bear",
        )
        item = StackItem(
            ref="salvo-1", stack_id="10", label=THUNDER_SALVO_NAME, kind="spell",
            controller="p1", source_object_id="10", context={"effects": [{"op": THUNDER_SALVO_OP}]},
        )
        handler = self.registry.handler_for_operation(THUNDER_SALVO_OP)
        prep = handler.prepare(sink, item, {"op": THUNDER_SALVO_OP, "controller": "p1", "source_ref": "salvo-1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"target_creature_ref": "missing"})
        _, details = execute_creation_intent(
            sink,
            ThunderSalvoIntent(
                controller="p1", source_ref="salvo-1", target_creature_ref="missing", damage=2
            ),
        )
        self.assertTrue(details["fizzled"])


class TestAuditoreAmbushP2Sb262(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.registry = default_semantic_choice_registry()

    def test_auditore_ambush_bounce_returns_to_owners_hand_p2_sb_262(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        # p2 owns the creature, p1 controls it -> must return to p2's hand
        bears = _add_card(
            state, "20", "bears-1", BEARS_ORACLE_ID, "Grizzly Bears", "battlefield",
            owner="p2", controller="p1", type_line="Creature — Bear",
        )
        bears.marked_damage = 1
        item = StackItem(
            ref="aa-1", stack_id="1", label=AUDITORE_AMBUSH_NAME, kind="spell",
            controller="p1", source_object_id="1", context={"effects": [{"op": AUDITORE_AMBUSH_OP}]},
        )
        mode_h = self.registry.handler_for_operation(AUDITORE_AMBUSH_OP)
        mode_prep = mode_h.prepare(sink, item, {"op": AUDITORE_AMBUSH_OP, "controller": "p1", "source_ref": "aa-1"})
        mode_comp = mode_h.complete(sink, item, mode_prep.continuation_effect, mode_prep.request, {"mode": AUDITORE_MODE_BOUNCE})
        self.assertEqual([e["op"] for e in mode_comp.prepend_effects], [AUDITORE_AMBUSH_BOUNCE_OP])

        bounce_h = self.registry.handler_for_operation(AUDITORE_AMBUSH_BOUNCE_OP)
        b_prep = bounce_h.prepare(sink, item, mode_comp.prepend_effects[0])
        b_comp = bounce_h.complete(sink, item, b_prep.continuation_effect, b_prep.request, {"target_creature_ref": bears.ref})
        self.assertIsInstance(b_comp.intents[0], AuditoreAmbushBounceIntent)
        _, details = execute_creation_intent(sink, b_comp.intents[0])
        self.assertTrue(details["returned"])
        self.assertEqual(bears.zone, "hand")
        self.assertEqual(bears.controller, "p2")
        self.assertIn(bears.object_id, state.players["p2"].zones["hand"])
        self.assertNotIn(bears.object_id, state.players["p1"].zones["battlefield"])
        self.assertEqual(bears.marked_damage, 0)

    def test_auditore_ambush_search_library_finds_ezio_and_shuffles_p2_sb_262(self) -> None:
        state = _make_state(seed=777)
        sink = _FakeSink(state, self.db)
        ezio = _add_card(
            state, "30", "ezio-1", EZIO_ORACLE_ID, EZIO_BLADE_OF_VENGEANCE_NAME, "library", "p1",
            type_line="Legendary Creature — Human Assassin",
        )
        for idx in range(5):
            _add_card(
                state, str(40 + idx), f"filler-{idx}", BEARS_ORACLE_ID, "Grizzly Bears",
                "library", "p1", type_line="Creature — Bear",
            )
        item = StackItem(
            ref="aa-2", stack_id="2", label=AUDITORE_AMBUSH_NAME, kind="spell",
            controller="p1", source_object_id="2", context={"effects": [{"op": AUDITORE_AMBUSH_OP}]},
        )
        search_h = self.registry.handler_for_operation(AUDITORE_AMBUSH_SEARCH_OP)
        s_prep = search_h.prepare(
            sink, item,
            {"op": AUDITORE_AMBUSH_SEARCH_OP, "controller": "p1", "source_ref": "aa-2", "target_player": "p1", "search_zones": AUDITORE_ZONE_LIBRARY},
        )
        self.assertIn(ezio.ref, s_prep.request.choice.legal_values)
        self.assertIn(AUDITORE_OPTION_DECLINE, s_prep.request.choice.legal_values)
        s_comp = search_h.complete(sink, item, s_prep.continuation_effect, s_prep.request, {"selected_card_ref": ezio.ref})
        self.assertIsInstance(s_comp.intents[0], AuditoreAmbushSearchIntent)
        _, details = execute_creation_intent(sink, s_comp.intents[0])
        self.assertTrue(details["found"])
        self.assertTrue(details["revealed"])
        self.assertTrue(details["shuffled"])
        self.assertEqual(ezio.zone, "hand")
        self.assertIn(ezio.object_id, state.players["p1"].zones["hand"])

    def test_auditore_ambush_search_graveyard_does_not_shuffle_p2_sb_262(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        ezio = _add_card(
            state, "31", "ezio-gy", EZIO_ORACLE_ID, EZIO_BLADE_OF_VENGEANCE_NAME, "graveyard", "p2",
            type_line="Legendary Creature — Human Assassin",
        )
        _, details = execute_creation_intent(
            sink,
            AuditoreAmbushSearchIntent(
                controller="p1",
                source_ref="aa-3",
                target_player="p2",
                search_zones=AUDITORE_ZONE_GRAVEYARD,
                selected_card_ref=ezio.ref,
            ),
        )
        self.assertTrue(details["found"])
        self.assertTrue(details["revealed"])
        self.assertFalse(details["shuffled"])
        self.assertEqual(ezio.zone, "hand")
        self.assertIn(ezio.object_id, state.players["p2"].zones["hand"])

    def test_auditore_ambush_both_modes_order_and_chain_p2_sb_262(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state, "20", "giant-1", GIANT_ORACLE_ID, "Hill Giant", "battlefield", "p2",
            type_line="Creature — Giant",
        )
        item = StackItem(
            ref="aa-4", stack_id="4", label=AUDITORE_AMBUSH_NAME, kind="spell",
            controller="p1", source_object_id="4", context={"effects": [{"op": AUDITORE_AMBUSH_OP}]},
        )
        mode_h = self.registry.handler_for_operation(AUDITORE_AMBUSH_OP)
        mode_prep = mode_h.prepare(sink, item, {"op": AUDITORE_AMBUSH_OP, "controller": "p1", "source_ref": "aa-4"})
        mode_comp = mode_h.complete(sink, item, mode_prep.continuation_effect, mode_prep.request, {"mode": AUDITORE_MODE_BOTH})
        self.assertEqual(
            [e["op"] for e in mode_comp.prepend_effects],
            [AUDITORE_AMBUSH_BOUNCE_OP, AUDITORE_AMBUSH_PLAYER_OP],
        )
        player_h = self.registry.handler_for_operation(AUDITORE_AMBUSH_PLAYER_OP)
        p_prep = player_h.prepare(sink, item, mode_comp.prepend_effects[1])
        p_comp = player_h.complete(sink, item, p_prep.continuation_effect, p_prep.request, {"target_player": "p1"})
        self.assertEqual(p_comp.prepend_effects[0]["op"], AUDITORE_AMBUSH_ZONES_OP)

        zones_h = self.registry.handler_for_operation(AUDITORE_AMBUSH_ZONES_OP)
        z_prep = zones_h.prepare(sink, item, p_comp.prepend_effects[0])
        z_comp = zones_h.complete(sink, item, z_prep.continuation_effect, z_prep.request, {"search_zones": AUDITORE_ZONE_BOTH})
        self.assertEqual(z_comp.prepend_effects[0]["op"], AUDITORE_AMBUSH_SEARCH_OP)
        self.assertEqual(z_comp.prepend_effects[0]["search_zones"], AUDITORE_ZONE_BOTH)

        # Decline to find still shuffles when library was searched
        _, details = execute_creation_intent(
            sink,
            AuditoreAmbushSearchIntent(
                controller="p1",
                source_ref="aa-4",
                target_player="p1",
                search_zones=AUDITORE_ZONE_BOTH,
                selected_card_ref="",
            ),
        )
        self.assertFalse(details["found"])
        self.assertTrue(details["shuffled"])


if __name__ == "__main__":
    unittest.main()
