"""Stage B unit tests for P2 batch ``p2-sb-176`` (bundle ``p2-b4-56``).

Cards covered:
1. Tempt with Reflections (``76c142ef-0f07-4215-8d11-d25f7114c70d``)
2. Widespread Panic (``853a3c2b-3d37-453a-8a77-4d90bd3a1cb7``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.tokens_counters_08_choices import (
    TemptWithReflectionsChoiceHandler,
    WidespreadPanicChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_tempt_widespread_runtime import (
    TEMPT_WITH_REFLECTIONS_FIZZLED_EVENT,
    TEMPT_WITH_REFLECTIONS_OP,
    TEMPT_WITH_REFLECTIONS_ORACLE_ID,
    TEMPT_WITH_REFLECTIONS_RESOLVED_EVENT,
    TEMPT_WITH_REFLECTIONS_STATS_KEY,
    WIDESPREAD_PANIC_OP,
    WIDESPREAD_PANIC_ORACLE_ID,
    WIDESPREAD_PANIC_RESOLVED_EVENT,
    WIDESPREAD_PANIC_SKIPPED_EVENT,
    WIDESPREAD_PANIC_STATS_KEY,
    TemptWithReflectionsIntent,
    WidespreadPanicIntent,
    bind_p2_b4_56_effect,
    legal_cards_for_widespread_panic,
    legal_targets_for_tempt_with_reflections,
    ordered_opponents_for_tempt_with_reflections,
    widespread_panic_should_trigger,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_56.json"


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    annotations: dict | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3", "p4"),
    active_player: str = "p1",
    cards: dict[str, CardInstance] | None = None,
    turn_sequence: int = 1,
) -> SimpleNamespace:
    players = {
        seat: SimpleNamespace(
            seat=seat,
            in_game=True,
            zones={"battlefield": [], "hand": [], "library": [], "graveyard": []},
            stats={},
        )
        for seat in seats
    }
    card_map = dict(cards or {})
    for card in card_map.values():
        owner_p = players.get(card.owner)
        if owner_p is not None and card.zone in owner_p.zones:
            owner_p.zones[card.zone].append(card.object_id)
    return SimpleNamespace(
        players=players,
        turn_order=list(seats),
        active_player=active_player,
        cards=card_map,
        events=[],
        annotations=[],
        turn_sequence=turn_sequence,
    )


class _Host:
    def __init__(self, state: SimpleNamespace, actor: str = "p1") -> None:
        self.state = state
        self.actor = actor
        self.card_db = None


class TestP2Sb176(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_176(self) -> None:
        data = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handlers = data["handlers"]
        self.assertEqual(len(handlers), 2)
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
        names = {h["card_name"] for h in handlers}
        self.assertEqual(names, {"Tempt with Reflections", "Widespread Panic"})

        registry = default_semantic_choice_registry()
        self.assertIn(TEMPT_WITH_REFLECTIONS_OP, registry.operations)
        self.assertIn(WIDESPREAD_PANIC_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(TEMPT_WITH_REFLECTIONS_OP),
            TemptWithReflectionsChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(WIDESPREAD_PANIC_OP),
            WidespreadPanicChoiceHandler,
        )

    def test_tempt_with_reflections_zero_opponents_accept_p2_sb_176(self) -> None:
        bear = _make_card(
            "obj-1",
            "ref-bear",
            "Grizzly Bears",
            TEMPT_WITH_REFLECTIONS_ORACLE_ID,
            owner="p1",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2", "colors": ["G"]},
        )
        state = _make_state(cards={"obj-1": bear})
        host = _Host(state, actor="p1")

        self.assertEqual(legal_targets_for_tempt_with_reflections(host, "p1"), ("ref-bear",))
        self.assertEqual(legal_targets_for_tempt_with_reflections(host, "p2"), ())

        handler = TemptWithReflectionsChoiceHandler()
        effect = {
            "op": TEMPT_WITH_REFLECTIONS_OP,
            "p2_b4_56_version": 1,
            "player": "p1",
            "_source_object_id": "obj-src",
            "_source_ref": "ref-src",
            "target_object_id": "obj-1",
            "target_ref": "ref-bear",
            "opponent_decisions": {"p2": False, "p3": False, "p4": False},
        }
        prep = handler.prepare(effect, host)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)

        res = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(len(res["controller_token_ids"]), 1)
        self.assertEqual(res["opponent_token_ids"], {})
        tok_id = res["controller_token_ids"][0]
        tok = state.cards[tok_id]
        self.assertTrue(tok.annotations["is_token"])
        self.assertEqual(tok.printed_name, "Grizzly Bears")
        self.assertEqual(tok.controller, "p1")
        self.assertEqual(tok.annotations["power"], "2")
        self.assertEqual(tok.annotations["toughness"], "2")
        self.assertEqual(state.events[-1].code, TEMPT_WITH_REFLECTIONS_RESOLVED_EVENT)
        self.assertEqual(len(state.players["p1"].stats[TEMPT_WITH_REFLECTIONS_STATS_KEY]), 1)

    def test_tempt_with_reflections_sequential_apnap_p2_sb_176(self) -> None:
        angel = _make_card(
            "obj-angel",
            "ref-angel",
            "Serra Angel",
            TEMPT_WITH_REFLECTIONS_ORACLE_ID,
            owner="p1",
            annotations={"type_line": "Creature — Angel", "power": "4", "toughness": "4", "colors": ["W"]},
        )
        state = _make_state(seats=("p1", "p2", "p3", "p4"), active_player="p1", cards={"obj-angel": angel})
        host = _Host(state, actor="p1")

        opps = ordered_opponents_for_tempt_with_reflections(host, "p1")
        self.assertEqual(opps, ("p2", "p3", "p4"))

        handler = TemptWithReflectionsChoiceHandler()
        effect = {
            "op": TEMPT_WITH_REFLECTIONS_OP,
            "p2_b4_56_version": 1,
            "player": "p1",
            "_source_object_id": "obj-src",
            "_source_ref": "ref-src",
            "target_object_id": "obj-angel",
            "target_ref": "ref-angel",
        }

        # p2 accepts
        p1 = handler.prepare(effect, host)
        self.assertIsNotNone(p1.request)
        self.assertEqual(p1.request.public_context["deciding_player"], "p2")
        c1 = handler.complete(p1.continuation_effect, {"accept": "yes"}, host)
        self.assertEqual(len(c1.prepend_effects), 1)
        self.assertEqual(c1.intents, ())

        # p3 declines
        p2 = handler.prepare(c1.prepend_effects[0], host)
        self.assertEqual(p2.request.public_context["deciding_player"], "p3")
        c2 = handler.complete(p2.continuation_effect, {"accept": "no"}, host)
        self.assertEqual(len(c2.prepend_effects), 1)

        # p4 accepts
        p3 = handler.prepare(c2.prepend_effects[0], host)
        self.assertEqual(p3.request.public_context["deciding_player"], "p4")
        c3 = handler.complete(p3.continuation_effect, "yes", host)
        self.assertEqual(c3.prepend_effects, ())
        self.assertEqual(len(c3.intents), 1)

        res = execute_creation_intent(host, c3.intents[0])
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["accepted_opponents"], ("p2", "p4"))
        self.assertEqual(len(res["controller_token_ids"]), 3)  # 1 initial + 2 bonus
        self.assertEqual(set(res["opponent_token_ids"].keys()), {"p2", "p4"})
        for opp in ("p2", "p4"):
            tok = state.cards[res["opponent_token_ids"][opp]]
            self.assertEqual(tok.controller, opp)
            self.assertEqual(tok.owner, opp)
            self.assertTrue(tok.annotations["is_token"])

    def test_tempt_with_reflections_fizzles_on_illegal_target_p2_sb_176(self) -> None:
        bear = _make_card(
            "obj-1",
            "ref-bear",
            "Grizzly Bears",
            TEMPT_WITH_REFLECTIONS_ORACLE_ID,
            owner="p1",
            zone="graveyard",
            annotations={"type_line": "Creature — Bear"},
        )
        state = _make_state(cards={"obj-1": bear})
        host = _Host(state, actor="p1")
        intent = TemptWithReflectionsIntent(
            controller="p1",
            source_ref="ref-src",
            source_object_id="obj-src",
            target_ref="ref-bear",
            target_object_id="obj-1",
            accepted_opponents=("p2",),
            turn_sequence=1,
        )
        res = execute_creation_intent(host, intent)
        self.assertEqual(res["status"], "fizzled")
        self.assertEqual(res["controller_token_ids"], ())
        self.assertEqual(res["opponent_token_ids"], {})
        self.assertEqual(state.events[-1].code, TEMPT_WITH_REFLECTIONS_FIZZLED_EVENT)

    def test_tempt_with_reflections_bind_effect_p2_sb_176(self) -> None:
        host = _Host(_make_state(), actor="p1")
        item = StackItem(
            ref="stack-1",
            stack_id="1",
            label="Tempt with Reflections",
            kind="spell",
            controller="p1",
            source_object_id="src-1",
            context={"effects": [], "target_ref": "ref-bear", "target_object_id": "obj-1"},
        )
        bound = bind_p2_b4_56_effect(
            host,
            item,
            {"op": TEMPT_WITH_REFLECTIONS_OP, "p2_b4_56_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["target_ref"], "ref-bear")
        self.assertEqual(bound["target_object_id"], "obj-1")

    def test_widespread_panic_trigger_predicate_p2_sb_176(self) -> None:
        host = _Host(_make_state(), actor="p1")
        self.assertTrue(widespread_panic_should_trigger(host, "p1", "p1", cause_kind="spell"))
        self.assertTrue(widespread_panic_should_trigger(host, "p2", "p2", cause_kind="activated_ability"))
        self.assertFalse(widespread_panic_should_trigger(host, "p1", "p2", cause_kind="spell"))
        self.assertFalse(widespread_panic_should_trigger(host, "p1", "p1", cause_kind="game_rule"))

    def test_widespread_panic_moves_card_to_top_and_hides_info_p2_sb_176(self) -> None:
        secret_card = _make_card(
            "h-1",
            "ref-h1",
            "Secret Combo Piece",
            WIDESPREAD_PANIC_ORACLE_ID,
            owner="p2",
            zone="hand",
        )
        other_hand = _make_card(
            "h-2",
            "ref-h2",
            "Mountain",
            WIDESPREAD_PANIC_ORACLE_ID,
            owner="p2",
            zone="hand",
        )
        lib_bottom = _make_card(
            "l-1",
            "ref-l1",
            "Swamp",
            WIDESPREAD_PANIC_ORACLE_ID,
            owner="p2",
            zone="library",
        )
        # Widespread Panic already left the battlefield (CR 400.7 independence)
        enchantment = _make_card(
            "wp-1",
            "ref-wp",
            "Widespread Panic",
            WIDESPREAD_PANIC_ORACLE_ID,
            owner="p1",
            zone="graveyard",
        )
        state = _make_state(
            cards={
                "h-1": secret_card,
                "h-2": other_hand,
                "l-1": lib_bottom,
                "wp-1": enchantment,
            }
        )
        host = _Host(state, actor="p1")

        self.assertEqual(legal_cards_for_widespread_panic(host, "p2"), ("ref-h1", "ref-h2"))

        handler = WidespreadPanicChoiceHandler()
        effect = {
            "op": WIDESPREAD_PANIC_OP,
            "p2_b4_56_version": 1,
            "player": "p1",
            "_source_object_id": "wp-1",
            "_source_ref": "ref-wp",
            "shuffling_player": "p2",
        }
        prep = handler.prepare(effect, host)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["shuffling_player"], "p2")

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"chosen_ref": "ref-l1"}, host)

        comp = handler.complete(prep.continuation_effect, {"chosen_ref": "ref-h1"}, host)
        self.assertEqual(len(comp.intents), 1)
        res = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(res["status"], "resolved")
        self.assertTrue(res["moved"])
        self.assertEqual(secret_card.zone, "library")
        # Top of library in Quorune is index -1
        self.assertEqual(state.players["p2"].zones["library"], ["l-1", "h-1"])
        self.assertEqual(state.players["p2"].zones["hand"], ["h-2"])
        ev = state.events[-1]
        self.assertEqual(ev.code, WIDESPREAD_PANIC_RESOLVED_EVENT)
        # Hidden information check: card identity must NOT leak in event payload
        self.assertNotIn("Secret Combo Piece", str(ev.details))
        self.assertNotIn("ref-h1", str(ev.details))
        self.assertEqual(len(state.players["p2"].stats[WIDESPREAD_PANIC_STATS_KEY]), 1)

    def test_widespread_panic_empty_hand_skips_p2_sb_176(self) -> None:
        state = _make_state()
        host = _Host(state, actor="p1")
        handler = WidespreadPanicChoiceHandler()
        effect = {
            "op": WIDESPREAD_PANIC_OP,
            "p2_b4_56_version": 1,
            "player": "p1",
            "_source_object_id": "wp-1",
            "_source_ref": "ref-wp",
            "shuffling_player": "p2",
        }
        prep = handler.prepare(effect, host)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        res = execute_creation_intent(host, prep.preparation_intents[0])
        self.assertEqual(res["status"], "skipped")
        self.assertEqual(res["reason"], "empty_hand")
        self.assertEqual(state.events[-1].code, WIDESPREAD_PANIC_SKIPPED_EVENT)

    def test_widespread_panic_bind_effect_p2_sb_176(self) -> None:
        host = _Host(_make_state(), actor="p1")
        item = StackItem(
            ref="stack-2",
            stack_id="2",
            label="Widespread Panic",
            kind="trigger",
            controller="p1",
            card_object_id=None,
            source_object_id="wp-1",
            context={"effects": [], "shuffling_player": "p2"},
        )
        bound = bind_p2_b4_56_effect(
            host,
            item,
            {"op": WIDESPREAD_PANIC_OP, "p2_b4_56_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["shuffling_player"], "p2")


if __name__ == "__main__":
    unittest.main()
