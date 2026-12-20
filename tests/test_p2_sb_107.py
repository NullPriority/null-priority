"""Stage B tests for P2 Batch 3 ``p2-sb-107`` (``p2-b3-47``).

Covers:
1. Jailbreak (``169cf74a-07bf-4841-83f3-904df8a0a39b``)
2. Kamiz, Obscura Oculus (``49da6a78-f3b2-4691-975c-efbb644311f3``)
"""

from __future__ import annotations

import os
import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ObjectChoice
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_04_runtime import (
    JAILBREAK_NAME,
    JAILBREAK_OP,
    JAILBREAK_OPPONENT_RETURNED_EVENT,
    JAILBREAK_ORACLE_ID,
    JAILBREAK_REFLEXIVE_OP,
    JAILBREAK_SELF_RETURNED_EVENT,
    KAMIZ_ATTACK_OP,
    KAMIZ_CONNIVE_DISCARD_OP,
    KAMIZ_CONNIVE_EVENT,
    KAMIZ_DOUBLE_STRIKE_EVENT,
    KAMIZ_DOUBLE_STRIKE_OP,
    KAMIZ_NAME,
    KAMIZ_ORACLE_ID,
    KAMIZ_UNBLOCKABLE_EVENT,
    P2_B3_47_INTENT_TYPES,
    bind_p2_b3_47_effect,
)

DEFAULT_CARD_DB = (
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _card_db_path() -> str:
    return os.environ.get("MTG_CARD_DB") or DEFAULT_CARD_DB


@dataclass
class _StubCard:
    object_id: str
    ref: str
    oracle_id: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    type_line: str = ""
    mana_cost: str = ""
    mana_value: int = 0
    power: int | None = None
    toughness: int | None = None
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)
    attacking: bool = False


class _StubPlayer:
    def __init__(self, player_id: str) -> None:
        self.player_id = player_id
        self.zones: dict[str, list[str]] = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
        }


class _StubState:
    def __init__(self, players: tuple[str, ...]) -> None:
        self.players: dict[str, _StubPlayer] = {pid: _StubPlayer(pid) for pid in players}
        self.cards: dict[str, _StubCard] = {}
        self.annotations: list[dict[str, Any]] = []
        self.turn_sequence: int = 1
        self.priority_player: str = players[0]

    def add_card(self, card: _StubCard) -> _StubCard:
        self.cards[card.object_id] = card
        owner_zone = self.players[card.owner].zones.setdefault(card.zone, [])
        if card.zone == "battlefield":
            bf = self.players[card.controller].zones.setdefault("battlefield", [])
            bf.append(card.object_id)
        else:
            owner_zone.append(card.object_id)
        return card


class _StubQuery:
    def __init__(self, state: _StubState, db: CardDatabase | None = None) -> None:
        self.state = state
        self.db = db

    def objects(self, *, zone: str | None = None, owner: str | None = None, **kwargs: Any):
        del kwargs
        results = []
        for card in self.state.cards.values():
            if zone is not None and card.zone != zone:
                continue
            if owner is not None and card.owner != owner:
                continue
            results.append(card)
        return results


class _StubSink:
    def __init__(self, state: _StubState, db: CardDatabase | None = None) -> None:
        self.state = state
        self.db = db
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append((actor, code, summary, dict(details)))

    def move_card(self, object_id: str, to_zone: str, *, controller: str | None = None) -> None:
        card = self.state.cards[object_id]
        for player in self.state.players.values():
            for zlist in player.zones.values():
                if object_id in zlist:
                    zlist.remove(object_id)
        dest_pid = controller if (to_zone == "battlefield" and controller) else card.owner
        self.state.players[dest_pid].zones.setdefault(to_zone, []).append(object_id)
        card.zone = to_zone
        if controller is not None:
            card.controller = controller
        elif to_zone != "battlefield":
            card.controller = card.owner

    def draw_cards(self, actor: str, count: int, *, reason: str = "") -> list[str]:
        del reason
        drawn: list[str] = []
        lib = self.state.players[actor].zones["library"]
        for _ in range(count):
            if not lib:
                break
            oid = lib.pop()
            self.move_card(oid, "hand", controller=actor)
            drawn.append(self.state.cards[oid].ref)
        return drawn


def _make_card_from_db(
    db: CardDatabase,
    name: str,
    *,
    object_id: str,
    ref: str,
    owner: str,
    zone: str,
    controller: str | None = None,
    attacking: bool = False,
) -> _StubCard:
    rec = db.lookup(name)
    assert rec is not None, f"Card {name!r} not found in DB"
    power_val: int | None = None
    tough_val: int | None = None
    if getattr(rec, "power", None) not in (None, ""):
        try:
            power_val = int(rec.power)
        except (TypeError, ValueError):
            power_val = 0
    if getattr(rec, "toughness", None) not in (None, ""):
        try:
            tough_val = int(rec.toughness)
        except (TypeError, ValueError):
            tough_val = 0
    mv_val = int(getattr(rec, "mana_value", 0) or 0)
    return _StubCard(
        object_id=object_id,
        ref=ref,
        oracle_id=str(rec.oracle_id),
        printed_name=str(rec.name),
        owner=owner,
        controller=controller or owner,
        zone=zone,
        type_line=str(rec.type_line or ""),
        mana_cost=str(rec.mana_cost or ""),
        mana_value=mv_val,
        power=power_val,
        toughness=tough_val,
        attacking=attacking,
    )


class TestP2Sb107Registration(unittest.TestCase):
    def test_p2_sb_107_wire_specs_and_registry(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        face_names = {name for h in handlers for name in h.face_names}
        self.assertIn(JAILBREAK_NAME, face_names)
        self.assertIn(KAMIZ_NAME, face_names)

        registry = default_semantic_choice_registry()
        for op in (
            JAILBREAK_OP,
            JAILBREAK_REFLEXIVE_OP,
            KAMIZ_ATTACK_OP,
            KAMIZ_CONNIVE_DISCARD_OP,
            KAMIZ_DOUBLE_STRIKE_OP,
        ):
            self.assertIsNotNone(registry.handler_for_operation(op), f"Missing handler for {op}")

        for intent_cls in P2_B3_47_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_p2_sb_107_stack_binder(self) -> None:
        item = SimpleNamespace(controller="p1", source_ref="src-1", ref="stk-1")
        bound = bind_p2_b3_47_effect(
            None,
            item,
            {"op": JAILBREAK_OP, "p2_b3_47_version": 1},
        )
        assert bound is not None
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "src-1")


class TestP2Sb107Jailbreak(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(_card_db_path())
        self.registry = default_semantic_choice_registry()

    def test_p2_sb_107_jailbreak_returns_opponent_and_reflexive_controller_permanent(self) -> None:
        jb_rec = self.db.lookup(JAILBREAK_NAME)
        self.assertEqual(str(jb_rec.oracle_id), JAILBREAK_ORACLE_ID)

        state = _StubState(("p1", "p2"))
        # Opponent graveyard: Sol Ring (MV 1, Artifact) + Lightning Bolt (MV 1, Instant - illegal)
        # Wait: use a higher-MV creature so controller can pick equal/lesser MV
        opp_perm = state.add_card(
            _make_card_from_db(
                self.db,
                "Kamiz, Obscura Oculus",
                object_id="oid-opp-kamiz",
                ref="ref-opp-kamiz",
                owner="p2",
                zone="graveyard",
            )
        )
        opp_instant = state.add_card(
            _make_card_from_db(
                self.db,
                "Lightning Bolt",
                object_id="oid-opp-bolt",
                ref="ref-opp-bolt",
                owner="p2",
                zone="graveyard",
            )
        )
        # Controller graveyard: Sol Ring (MV 1, legal), Plains (MV 0, legal), Hullbreaker Horror (MV 7, illegal)
        self_legal = state.add_card(
            _make_card_from_db(
                self.db,
                "Sol Ring",
                object_id="oid-self-sol",
                ref="ref-self-sol",
                owner="p1",
                zone="graveyard",
            )
        )
        self_too_high = state.add_card(
            _make_card_from_db(
                self.db,
                "Hullbreaker Horror",
                object_id="oid-self-hull",
                ref="ref-self-hull",
                owner="p1",
                zone="graveyard",
            )
        )

        query = _StubQuery(state, self.db)
        sink = _StubSink(state, self.db)

        h1 = self.registry.handler_for_operation(JAILBREAK_OP)
        prep1 = h1.prepare(
            {"op": JAILBREAK_OP, "p2_b3_47_version": 1, "_actor": "p1", "_source_ref": "jb-1"},
            SimpleNamespace(actor="p1", query=query),
        )
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        self.assertEqual(prep1.request.choice.legal_refs, (opp_perm.ref,))
        self.assertNotIn(opp_instant.ref, prep1.request.choice.legal_refs)

        comp1 = h1.complete(
            SimpleNamespace(effect=prep1.continuation_effect),
            {"target_ref": opp_perm.ref},
            query,
        )
        self.assertEqual(len(comp1.intents), 1)
        self.assertEqual(len(comp1.prepend_effects), 1)

        actor, res1 = execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(res1["returned"])
        self.assertEqual(opp_perm.zone, "battlefield")
        self.assertEqual(opp_perm.controller, "p2")
        self.assertTrue(any(e[1] == JAILBREAK_OPPONENT_RETURNED_EVENT for e in sink.events))

        h2 = self.registry.handler_for_operation(JAILBREAK_REFLEXIVE_OP)
        prep2 = h2.prepare(dict(comp1.prepend_effects[0]), SimpleNamespace(actor="p1", query=query))
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.minimum, 0)
        self.assertEqual(prep2.request.choice.maximum, 1)
        self.assertEqual(prep2.request.choice.legal_refs, (self_legal.ref,))
        self.assertNotIn(self_too_high.ref, prep2.request.choice.legal_refs)

        comp2 = h2.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"target_ref": self_legal.ref},
            query,
        )
        actor2, res2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor2, "p1")
        self.assertTrue(res2["returned"])
        self.assertEqual(self_legal.zone, "battlefield")
        self.assertEqual(self_legal.controller, "p1")
        self.assertTrue(any(e[1] == JAILBREAK_SELF_RETURNED_EVENT for e in sink.events))

    def test_p2_sb_107_jailbreak_reflexive_optional_decline_and_empty_auto_continue(self) -> None:
        state = _StubState(("p1", "p2"))
        query = _StubQuery(state, self.db)
        h1 = self.registry.handler_for_operation(JAILBREAK_OP)
        prep_empty = h1.prepare(
            {"op": JAILBREAK_OP, "p2_b3_47_version": 1, "_actor": "p1", "_source_ref": "jb-2"},
            SimpleNamespace(actor="p1", query=query),
        )
        self.assertIsInstance(prep_empty.request.choice, AutoContinue)

        opp_perm = state.add_card(
            _make_card_from_db(
                self.db,
                "Sol Ring",
                object_id="oid-opp-sol",
                ref="ref-opp-sol",
                owner="p2",
                zone="battlefield",
                controller="p2",
            )
        )
        self_land = state.add_card(
            _make_card_from_db(
                self.db,
                "Plains",
                object_id="oid-self-plains",
                ref="ref-self-plains",
                owner="p1",
                zone="graveyard",
            )
        )
        h2 = self.registry.handler_for_operation(JAILBREAK_REFLEXIVE_OP)
        prep2 = h2.prepare(
            {
                "op": JAILBREAK_REFLEXIVE_OP,
                "p2_b3_47_version": 1,
                "_actor": "p1",
                "_source_ref": "jb-2",
                "_entered_ref": opp_perm.ref,
            },
            SimpleNamespace(actor="p1", query=query),
        )
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        comp2 = h2.complete(SimpleNamespace(effect=prep2.continuation_effect), {"target_ref": []}, query)
        self.assertEqual(comp2.intents, ())
        self.assertEqual(self_land.zone, "graveyard")


class TestP2Sb107Kamiz(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(_card_db_path())
        self.registry = default_semantic_choice_registry()

    def test_p2_sb_107_kamiz_nonland_connive_enables_equal_base_power_double_strike(self) -> None:
        kamiz_rec = self.db.lookup(KAMIZ_NAME)
        self.assertEqual(str(kamiz_rec.oracle_id), KAMIZ_ORACLE_ID)

        state = _StubState(("p1", "p2"))
        # Both attacking creatures start at power 2 (Kamiz 2/4 and Grizzly Bears 2/2)
        kamiz = state.add_card(
            _make_card_from_db(
                self.db,
                KAMIZ_NAME,
                object_id="oid-kamiz",
                ref="ref-kamiz",
                owner="p1",
                zone="battlefield",
                attacking=True,
            )
        )
        bears = state.add_card(
            _make_card_from_db(
                self.db,
                "Grizzly Bears",
                object_id="oid-bears",
                ref="ref-bears",
                owner="p1",
                zone="battlefield",
                attacking=True,
            )
        )
        nonland_draw = state.add_card(
            _make_card_from_db(
                self.db,
                "Sol Ring",
                object_id="oid-lib-sol",
                ref="ref-lib-sol",
                owner="p1",
                zone="library",
            )
        )

        query = _StubQuery(state, self.db)
        sink = _StubSink(state, self.db)

        # Step 1: pick Kamiz as attacking target
        h1 = self.registry.handler_for_operation(KAMIZ_ATTACK_OP)
        prep1 = h1.prepare(
            {
                "op": KAMIZ_ATTACK_OP,
                "p2_b3_47_version": 1,
                "_actor": "p1",
                "_source_ref": kamiz.ref,
            },
            SimpleNamespace(actor="p1", query=query),
        )
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        self.assertEqual(prep1.request.choice.legal_refs, (bears.ref, kamiz.ref))

        comp1 = h1.complete(
            SimpleNamespace(effect=prep1.continuation_effect),
            {"target_ref": kamiz.ref},
            query,
        )
        self.assertEqual(len(comp1.prepend_effects), 2)
        _, res1 = execute_creation_intent(sink, comp1.intents[0])
        self.assertTrue(res1["cant_be_blocked"])
        self.assertTrue(kamiz.annotations.get("cant_be_blocked"))
        self.assertEqual(nonland_draw.zone, "hand")
        self.assertTrue(any(e[1] == KAMIZ_UNBLOCKABLE_EVENT for e in sink.events))

        # Step 2: discard nonland Sol Ring privately -> +1/+1 counter on Kamiz (now power 3)
        h2 = self.registry.handler_for_operation(KAMIZ_CONNIVE_DISCARD_OP)
        prep2 = h2.prepare(dict(comp1.prepend_effects[0]), SimpleNamespace(actor="p1", query=query))
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.visibility, "actor_private")
        self.assertEqual(prep2.request.choice.legal_refs, (nonland_draw.ref,))

        comp2 = h2.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"discard_ref": nonland_draw.ref},
            query,
        )
        _, res2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertTrue(res2["is_nonland"])
        self.assertTrue(res2["counter_added"])
        self.assertEqual(nonland_draw.zone, "graveyard")
        self.assertEqual(kamiz.counters.get("+1/+1"), 1)
        self.assertTrue(any(e[1] == KAMIZ_CONNIVE_EVENT for e in sink.events))

        # Step 3: Bears (power 2) now has strictly lesser power than Kamiz (power 3)
        h3 = self.registry.handler_for_operation(KAMIZ_DOUBLE_STRIKE_OP)
        prep3 = h3.prepare(dict(comp1.prepend_effects[1]), SimpleNamespace(actor="p1", query=query))
        self.assertIsInstance(prep3.request.choice, ObjectChoice)
        self.assertEqual(prep3.request.choice.legal_refs, (bears.ref,))

        comp3 = h3.complete(
            SimpleNamespace(effect=prep3.continuation_effect),
            {"second_target_ref": bears.ref},
            query,
        )
        _, res3 = execute_creation_intent(sink, comp3.intents[0])
        self.assertTrue(res3["granted"])
        self.assertIn("double strike", bears.annotations.get("granted_keywords", ()))
        self.assertTrue(any(e[1] == KAMIZ_DOUBLE_STRIKE_EVENT for e in sink.events))

    def test_p2_sb_107_kamiz_land_discard_no_counter_and_no_lesser_power(self) -> None:
        state = _StubState(("p1", "p2"))
        kamiz = state.add_card(
            _make_card_from_db(
                self.db,
                KAMIZ_NAME,
                object_id="oid-kamiz-2",
                ref="ref-kamiz-2",
                owner="p1",
                zone="battlefield",
                attacking=True,
            )
        )
        bears = state.add_card(
            _make_card_from_db(
                self.db,
                "Grizzly Bears",
                object_id="oid-bears-2",
                ref="ref-bears-2",
                owner="p1",
                zone="battlefield",
                attacking=True,
            )
        )
        plains = state.add_card(
            _make_card_from_db(
                self.db,
                "Plains",
                object_id="oid-hand-plains",
                ref="ref-hand-plains",
                owner="p1",
                zone="hand",
            )
        )

        query = _StubQuery(state, self.db)
        sink = _StubSink(state, self.db)

        h2 = self.registry.handler_for_operation(KAMIZ_CONNIVE_DISCARD_OP)
        prep2 = h2.prepare(
            {
                "op": KAMIZ_CONNIVE_DISCARD_OP,
                "p2_b3_47_version": 1,
                "_actor": "p1",
                "_source_ref": kamiz.ref,
                "_connive_target_ref": kamiz.ref,
            },
            SimpleNamespace(actor="p1", query=query),
        )
        comp2 = h2.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"discard_ref": plains.ref},
            query,
        )
        _, res2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertFalse(res2["is_nonland"])
        self.assertFalse(res2["counter_added"])
        self.assertEqual(kamiz.counters.get("+1/+1", 0), 0)

        # Bears (2) is NOT strictly less than Kamiz (2) -> AutoContinue
        h3 = self.registry.handler_for_operation(KAMIZ_DOUBLE_STRIKE_OP)
        prep3 = h3.prepare(
            {
                "op": KAMIZ_DOUBLE_STRIKE_OP,
                "p2_b3_47_version": 1,
                "_actor": "p1",
                "_source_ref": kamiz.ref,
                "_connive_target_ref": kamiz.ref,
            },
            SimpleNamespace(actor="p1", query=query),
        )
        self.assertIsInstance(prep3.request.choice, AutoContinue)
        self.assertNotIn("double strike", bears.annotations.get("granted_keywords", ()))


if __name__ == "__main__":
    unittest.main()
