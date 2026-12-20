"""Stage B unit tests for P2 Batch 7 ``p2-sb-312`` (``p2-b7-12``).

Cards covered:
1. Graven Lore (``0d9df234-520c-40aa-a37d-070181cf695c``)
2. Karfell Harbinger (``0507a9d2-cbad-4a7b-b888-fbd5ac1ed02f``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_graven_karfell_runtime import (
    GRAVEN_LORE_CAPABILITY,
    GRAVEN_LORE_EVENT,
    GRAVEN_LORE_OP,
    GRAVEN_LORE_STATS_KEY,
    KARFELL_HARBINGER_ALLOWED_USES,
    KARFELL_HARBINGER_CAPABILITY,
    KARFELL_HARBINGER_EVENT,
    KARFELL_HARBINGER_MANA_KEY,
    KARFELL_HARBINGER_OP,
    KARFELL_HARBINGER_RESTRICTION,
    KARFELL_HARBINGER_STATS_KEY,
    GravenLoreResolveIntent,
    KarfellHarbingerManaIntent,
    can_spend_karfell_harbinger_mana,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

GRAVEN_LORE_OID = "0d9df234-520c-40aa-a37d-070181cf695c"
KARFELL_HARBINGER_OID = "0507a9d2-cbad-4a7b-b888-fbd5ac1ed02f"

_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_12.json"
)


class _DummyHost:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(turn_sequence: int = 3) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        p.zones.setdefault("library", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("exile", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-312",
        config=GameConfig(),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _add_card(
    state: GameState,
    oid: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str = "p1",
    controller: str = "p1",
    entered_turn: int = 1,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=oid,
        ref=f"ref-{oid}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    card.entered_battlefield_turn_sequence = entered_turn
    state.cards[oid] = card
    state.players[owner].zones.setdefault(zone, []).append(oid)
    return card


class TestP2Sb312(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_registration_p2_sb_312(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = [h["handler_id"] for h in spec["handlers"]]
        self.assertEqual(
            handler_ids,
            ["p2-b7-12-graven-lore", "p2-b7-12-karfell-harbinger"],
        )
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        gl_handler = registry.handler_for_operation(GRAVEN_LORE_OP)
        kh_handler = registry.handler_for_operation(KARFELL_HARBINGER_OP)
        self.assertEqual(gl_handler.capability, GRAVEN_LORE_CAPABILITY)
        self.assertEqual(kh_handler.capability, KARFELL_HARBINGER_CAPABILITY)
        self.assertEqual(gl_handler.schema_version, 1)
        self.assertEqual(kh_handler.schema_version, 1)
        self.assertTrue(gl_handler.rule_references)
        self.assertTrue(kh_handler.rule_references)

        gl_db = self.card_db.by_oracle_id(GRAVEN_LORE_OID)
        kh_db = self.card_db.by_oracle_id(KARFELL_HARBINGER_OID)
        self.assertEqual(gl_db.name, "Graven Lore")
        self.assertEqual(kh_db.name, "Karfell Harbinger")

    def test_graven_lore_scry_and_draw_three_p2_sb_312(self) -> None:
        state = _make_state(turn_sequence=4)
        host = _DummyHost(state, self.card_db)

        # Library bottom -> top: card1, card2, card3, card4, card5
        for idx in range(1, 6):
            _add_card(
                state,
                f"lib-{idx}",
                GRAVEN_LORE_OID,
                f"Card {idx}",
                "library",
            )
        gl_card = _add_card(
            state,
            "gl-1",
            GRAVEN_LORE_OID,
            "Graven Lore",
            "stack",
        )
        item = StackItem(
            ref="stack-gl-1",
            stack_id="1",
            label="Graven Lore",
            kind="spell",
            controller="p1",
            source_object_id=gl_card.object_id,
            context={"effects": [{"op": GRAVEN_LORE_OP}], "snow_mana_spent": 3},
        )
        _item, bound = _bind_original_occurrence_result(
            host,
            item,
            {"op": GRAVEN_LORE_OP, "player": "$controller"},
        )
        self.assertEqual(bound["snow_mana_spent"], 3)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(GRAVEN_LORE_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)
        self.assertEqual(
            prep.request.choice.legal_refs,
            ("ref-lib-5", "ref-lib-4", "ref-lib-3"),
        )

        # Put ref-lib-5 and ref-lib-3 on bottom, keep ref-lib-4 on top
        comp = handler.complete(
            host,
            item,
            prep.continuation_effect,
            prep.request,
            {"bottom_refs": ["ref-lib-5", "ref-lib-3"]},
        )
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, GravenLoreResolveIntent)
        self.assertEqual(intent.top_refs, ("ref-lib-4",))
        self.assertEqual(intent.bottom_refs, ("ref-lib-5", "ref-lib-3"))

        actor, details = execute_creation_intent(host, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["scry_count"], 3)
        self.assertEqual(details["drawn_count"], 3)
        # Drawn order from top: lib-4, then lib-2, then lib-1
        self.assertEqual(details["drawn_refs"], ["ref-lib-4", "ref-lib-2", "ref-lib-1"])
        # Remaining library bottom -> top: lib-3, lib-5
        self.assertEqual(state.players["p1"].zones["library"], ["lib-3", "lib-5"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 3)
        self.assertTrue(state.players["p1"].stats[GRAVEN_LORE_STATS_KEY])
        self.assertTrue(any(code == GRAVEN_LORE_EVENT for _, code, _, _ in host.logs))

    def test_graven_lore_zero_snow_mana_auto_continues_p2_sb_312(self) -> None:
        state = _make_state(turn_sequence=4)
        host = _DummyHost(state, self.card_db)

        for idx in range(1, 5):
            _add_card(state, f"lib-{idx}", GRAVEN_LORE_OID, f"Card {idx}", "library")
        gl_card = _add_card(state, "gl-0", GRAVEN_LORE_OID, "Graven Lore", "stack")
        item = StackItem(
            ref="stack-gl-0",
            stack_id="2",
            label="Graven Lore",
            kind="spell",
            controller="p1",
            source_object_id=gl_card.object_id,
            context={"effects": [{"op": GRAVEN_LORE_OP}]},
        )
        _item, bound = _bind_original_occurrence_result(
            host,
            item,
            {"op": GRAVEN_LORE_OP, "player": "$controller"},
        )
        self.assertEqual(bound["snow_mana_spent"], 0)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(GRAVEN_LORE_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "no_cards_to_scry")

        comp = handler.complete(host, item, prep.continuation_effect, None, None)
        actor, details = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["scry_count"], 0)
        self.assertEqual(details["drawn_count"], 3)
        self.assertEqual(state.players["p1"].zones["library"], ["lib-1"])

    def test_karfell_harbinger_tap_add_restricted_u_p2_sb_312(self) -> None:
        state = _make_state(turn_sequence=5)
        host = _DummyHost(state, self.card_db)

        kh = _add_card(
            state,
            "kh-1",
            KARFELL_HARBINGER_OID,
            "Karfell Harbinger",
            "battlefield",
            entered_turn=2,
        )
        item = StackItem(
            ref="ability-kh-1",
            stack_id="3",
            label="Karfell Harbinger",
            kind="activated_ability",
            controller="p1",
            source_object_id=kh.object_id,
            context={"effects": [{"op": KARFELL_HARBINGER_OP}]},
        )
        _item, bound = _bind_original_occurrence_result(
            host,
            item,
            {"op": KARFELL_HARBINGER_OP, "player": "$controller"},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(KARFELL_HARBINGER_OP)
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(host, item, prep.continuation_effect, None, None)
        intent = comp.intents[0]
        self.assertIsInstance(intent, KarfellHarbingerManaIntent)

        actor, details = execute_creation_intent(host, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(kh.tapped)
        self.assertEqual(state.players["p1"].mana_pool.get("U"), 1)
        self.assertEqual(details["restriction"], KARFELL_HARBINGER_RESTRICTION)
        self.assertEqual(
            details["allowed_uses"],
            list(KARFELL_HARBINGER_ALLOWED_USES),
        )
        self.assertEqual(len(state.players["p1"].stats[KARFELL_HARBINGER_MANA_KEY]), 1)
        self.assertEqual(len(state.players["p1"].stats[KARFELL_HARBINGER_STATS_KEY]), 1)
        self.assertTrue(any(code == KARFELL_HARBINGER_EVENT for _, code, _, _ in host.logs))

        # Cannot tap again while tapped
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(host, intent)

    def test_karfell_harbinger_summoning_sickness_and_restriction_p2_sb_312(self) -> None:
        state = _make_state(turn_sequence=5)
        host = _DummyHost(state, self.card_db)

        kh = _add_card(
            state,
            "kh-sick",
            KARFELL_HARBINGER_OID,
            "Karfell Harbinger",
            "battlefield",
            entered_turn=5,
        )
        intent = KarfellHarbingerManaIntent(
            controller="p1",
            source_ref=kh.ref,
            source_object_id=kh.object_id,
        )
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(host, intent)

        # Restriction checks (CR 106.6)
        self.assertTrue(can_spend_karfell_harbinger_mana("foretell"))
        self.assertTrue(can_spend_karfell_harbinger_mana("cast", "Snow Instant"))
        self.assertTrue(can_spend_karfell_harbinger_mana("cast", "Sorcery"))
        self.assertFalse(can_spend_karfell_harbinger_mana("cast", "Creature — Zombie Wizard"))
        self.assertFalse(can_spend_karfell_harbinger_mana("activate_ability"))


if __name__ == "__main__":
    unittest.main()
