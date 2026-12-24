"""Stage B unit tests for P2 Batch 5 ``p2-sb-235`` (``p2-b5-55``).

Cards tested:
1. Lo and Li, Twin Tutors (``ad643992-eb9f-4a4a-9b74-a5aee2337f30``)
2. Pipsqueak, Rebel Strongarm (``08a5445b-e9e6-44c3-9bc4-aff1b91c18a7``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_lo_pipsqueak_runtime import (
    LO_AND_LI_LIFELINK_STATIC_OP,
    LO_AND_LI_NAME,
    LO_AND_LI_ORACLE_ID,
    LO_AND_LI_REVEAL_EVENT,
    LO_AND_LI_SEARCH_EVENT,
    LO_AND_LI_SEARCH_OP,
    LO_AND_LI_SHUFFLE_EVENT,
    LO_AND_LI_STATIC_EVENT,
    PIPSQUEAK_EVENT,
    PIPSQUEAK_NAME,
    PIPSQUEAK_OP,
    PIPSQUEAK_ORACLE_ID,
    LoAndLiLifelinkStaticIntent,
    LoAndLiSearchIntent,
    PipsqueakAttackRestrictionIntent,
    bind_p2_b5_55_effect,
    card_is_lesson_or_noble,
    effective_granted_keywords_p2_b5_55,
    is_lesson_spell,
    is_noble_creature,
    legal_lesson_or_noble_in_library,
    lo_and_li_grants_lifelink_to_permanent,
    lo_and_li_grants_lifelink_to_stack_item,
    pipsqueak_can_attack_alone,
    pipsqueak_restriction_applies,
    validate_attack_declaration_for_pipsqueak,
)
from tests.common import resolve_pinned_card_db

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SPEC_PATH = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_55.json"


def _make_state(seats: tuple[str, ...] = ("p1", "p2"), *, seed: int = 235) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    return GameState(
        game_id="test-p2-sb-235",
        config=GameConfig(seed=seed),
        turn_order=list(seats),
        players=players,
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
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = dict(annotations or {})
    if type_line:
        ann["type_line"] = type_line
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
        counters=dict(counters or {}),
    )
    state.cards[card.object_id] = card
    pstate = state.players.get(owner if zone in ("library", "hand", "graveyard") else ctrl)
    if pstate is not None:
        pstate.zones.setdefault(zone, []).append(card.object_id)
    return card


def _make_host(state: GameState, card_db: CardDatabase | None = None) -> SimpleNamespace:
    return SimpleNamespace(state=state, card_db=card_db, actor="p1")


class P2Sb235Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_wiring_p2_sb_235(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {LO_AND_LI_NAME, PIPSQUEAK_NAME})
        for handler in spec["handlers"]:
            for node in handler["nodes"]:
                self.assertNotIn("oracle_id", node)
                self.assertNotIn("oracle_text_hash", node)
                self.assertTrue(node["lowerable"])

        rec_ll = self.card_db.lookup(LO_AND_LI_NAME)
        self.assertEqual(rec_ll.oracle_id, LO_AND_LI_ORACLE_ID)
        rec_pq = self.card_db.lookup(PIPSQUEAK_NAME)
        self.assertEqual(rec_pq.oracle_id, PIPSQUEAK_ORACLE_ID)

        registry = default_semantic_choice_registry()
        self.assertIn(LO_AND_LI_SEARCH_OP, registry.operations)
        self.assertIn(LO_AND_LI_LIFELINK_STATIC_OP, registry.operations)
        self.assertIn(PIPSQUEAK_OP, registry.operations)

    def test_lo_and_li_etb_search_finds_lesson_or_noble_p2_sb_235(self) -> None:
        state = _make_state()
        ll = _add_card(
            state,
            object_id="1",
            ref="obj_ll",
            oracle_id=LO_AND_LI_ORACLE_ID,
            printed_name=LO_AND_LI_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature \u2014 Human Advisor",
        )
        lesson = _add_card(
            state,
            object_id="2",
            ref="obj_lesson",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Test Lesson",
            zone="library",
            owner="p1",
            type_line="Sorcery \u2014 Lesson",
        )
        noble = _add_card(
            state,
            object_id="3",
            ref="obj_noble",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Test Noble",
            zone="library",
            owner="p1",
            type_line="Creature \u2014 Human Noble",
        )
        other = _add_card(
            state,
            object_id="4",
            ref="obj_other",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Test Bear",
            zone="library",
            owner="p1",
            type_line="Creature \u2014 Bear",
        )
        host = _make_host(state, self.card_db)

        self.assertTrue(card_is_lesson_or_noble(host, lesson))
        self.assertTrue(card_is_lesson_or_noble(host, noble))
        self.assertFalse(card_is_lesson_or_noble(host, other))
        legal = legal_lesson_or_noble_in_library(host, "p1")
        self.assertEqual(legal, ("obj_lesson", "obj_noble"))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LO_AND_LI_SEARCH_OP)
        effect = {
            "op": LO_AND_LI_SEARCH_OP,
            "p2_b5_55_version": 1,
            "_actor": "p1",
            "_source_ref": ll.ref,
            "player": "p1",
        }
        prep = handler.prepare(effect, host)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.zones, ("library",))
        self.assertEqual(prep.request.choice.legal_refs, ("obj_lesson", "obj_noble"))

        completion = handler.complete(prep.continuation_effect, {"card_ref": "obj_lesson"}, host)
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, LoAndLiSearchIntent)

        actor, details = execute_creation_intent(host, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["found_ref"], "obj_lesson")
        self.assertTrue(details["revealed"])
        self.assertTrue(details["moved_to_hand"])
        self.assertTrue(details["shuffled"])
        self.assertEqual(lesson.zone, "hand")
        self.assertIn(lesson.object_id, state.players["p1"].zones["hand"])
        codes = [e.code for e in state.events]
        self.assertIn(LO_AND_LI_REVEAL_EVENT, codes)
        self.assertIn(LO_AND_LI_SHUFFLE_EVENT, codes)
        self.assertIn(LO_AND_LI_SEARCH_EVENT, codes)

    def test_lo_and_li_etb_fail_to_find_and_illegal_choice_p2_sb_235(self) -> None:
        state = _make_state()
        ll = _add_card(
            state,
            object_id="10",
            ref="obj_ll_2",
            oracle_id=LO_AND_LI_ORACLE_ID,
            printed_name=LO_AND_LI_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature \u2014 Human Advisor",
        )
        _add_card(
            state,
            object_id="11",
            ref="obj_noble_2",
            oracle_id="00000000-0000-0000-0000-000000000011",
            printed_name="Royal Guard",
            zone="library",
            owner="p1",
            type_line="Creature \u2014 Human Noble",
        )
        _add_card(
            state,
            object_id="12",
            ref="obj_non_match",
            oracle_id="00000000-0000-0000-0000-000000000012",
            printed_name="Vanilla Elf",
            zone="library",
            owner="p1",
            type_line="Creature \u2014 Elf",
        )
        host = _make_host(state, self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LO_AND_LI_SEARCH_OP)
        effect = {
            "op": LO_AND_LI_SEARCH_OP,
            "p2_b5_55_version": 1,
            "_actor": "p1",
            "_source_ref": ll.ref,
            "player": "p1",
        }
        prep = handler.prepare(effect, host)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"card_ref": "obj_non_match"}, host)

        # CR 701.19b: player may fail to find, still shuffles library.
        completion = handler.complete(prep.continuation_effect, {"card_ref": None}, host)
        actor, details = execute_creation_intent(host, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertIsNone(details["found_ref"])
        self.assertFalse(details["revealed"])
        self.assertTrue(details["shuffled"])

    def test_lo_and_li_lifelink_static_noble_and_lesson_p2_sb_235(self) -> None:
        state = _make_state()
        ll = _add_card(
            state,
            object_id="20",
            ref="obj_ll_static",
            oracle_id=LO_AND_LI_ORACLE_ID,
            printed_name=LO_AND_LI_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature \u2014 Human Advisor",
        )
        noble_p1 = _add_card(
            state,
            object_id="21",
            ref="obj_noble_p1",
            oracle_id="00000000-0000-0000-0000-000000000021",
            printed_name="Friendly Noble",
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Vampire Noble",
        )
        noble_p2 = _add_card(
            state,
            object_id="22",
            ref="obj_noble_p2",
            oracle_id="00000000-0000-0000-0000-000000000022",
            printed_name="Opponent Noble",
            zone="battlefield",
            owner="p2",
            type_line="Creature \u2014 Vampire Noble",
        )
        lesson_card_p1 = _add_card(
            state,
            object_id="23",
            ref="obj_lesson_card_p1",
            oracle_id="00000000-0000-0000-0000-000000000023",
            printed_name="Blaze Lesson",
            zone="stack",
            owner="p1",
            type_line="Sorcery \u2014 Lesson",
        )
        lesson_card_p2 = _add_card(
            state,
            object_id="24",
            ref="obj_lesson_card_p2",
            oracle_id="00000000-0000-0000-0000-000000000024",
            printed_name="Enemy Lesson",
            zone="stack",
            owner="p2",
            type_line="Sorcery \u2014 Lesson",
        )
        spell_p1 = StackItem(
            ref="stk_lesson_p1",
            stack_id="101",
            label="Blaze Lesson",
            kind="spell",
            controller="p1",
            source_object_id=lesson_card_p1.object_id,
            card_object_id=lesson_card_p1.object_id,
            context={"effects": []},
        )
        spell_p2 = StackItem(
            ref="stk_lesson_p2",
            stack_id="102",
            label="Enemy Lesson",
            kind="spell",
            controller="p2",
            source_object_id=lesson_card_p2.object_id,
            card_object_id=lesson_card_p2.object_id,
            context={"effects": []},
        )
        state.stack.extend([spell_p1, spell_p2])
        host = _make_host(state, self.card_db)

        self.assertTrue(is_noble_creature(host, noble_p1, seat="p1"))
        self.assertTrue(lo_and_li_grants_lifelink_to_permanent(host, noble_p1))
        self.assertEqual(effective_granted_keywords_p2_b5_55(host, noble_p1), frozenset({"lifelink"}))
        # Lo and Li themselves are Human Advisor, not Noble.
        self.assertFalse(lo_and_li_grants_lifelink_to_permanent(host, ll))
        # Opponent's Noble does not get lifelink.
        self.assertFalse(lo_and_li_grants_lifelink_to_permanent(host, noble_p2))

        # Friendly Lesson spell gets lifelink; opponent's Lesson spell does not.
        self.assertTrue(is_lesson_spell(host, spell_p1, seat="p1"))
        self.assertTrue(lo_and_li_grants_lifelink_to_stack_item(host, spell_p1))
        self.assertEqual(effective_granted_keywords_p2_b5_55(host, spell_p1), frozenset({"lifelink"}))
        self.assertFalse(lo_and_li_grants_lifelink_to_stack_item(host, spell_p2))

        bound = bind_p2_b5_55_effect(
            host,
            StackItem(
                ref="stk_static",
                stack_id="103",
                label=LO_AND_LI_NAME,
                kind="ability",
                controller="p1",
                source_object_id=ll.object_id,
                card_object_id=None,
                context={"effects": []},
            ),
            {"op": LO_AND_LI_LIFELINK_STATIC_OP, "p2_b5_55_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        actor, details = execute_creation_intent(
            host,
            LoAndLiLifelinkStaticIntent(actor="p1", source_ref=ll.ref, turn_sequence=1),
        )
        self.assertEqual(actor, "p1")
        self.assertEqual(details["noble_creatures"], ["obj_noble_p1"])
        self.assertEqual(details["lesson_spells"], ["stk_lesson_p1"])
        self.assertIn(LO_AND_LI_STATIC_EVENT, [e.code for e in state.events])

    def test_pipsqueak_cant_attack_alone_without_plus_one_counter_p2_sb_235(self) -> None:
        state = _make_state()
        pq = _add_card(
            state,
            object_id="30",
            ref="obj_pq",
            oracle_id=PIPSQUEAK_ORACLE_ID,
            printed_name=PIPSQUEAK_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature \u2014 Human Rebel Ally",
            counters={},
        )
        ally = _add_card(
            state,
            object_id="31",
            ref="obj_ally",
            oracle_id="00000000-0000-0000-0000-000000000031",
            printed_name="Rebel Ally",
            zone="battlefield",
            owner="p1",
            type_line="Creature \u2014 Human Rebel Ally",
        )
        host = _make_host(state, self.card_db)

        # Without a +1/+1 counter, Pipsqueak cannot attack alone.
        self.assertTrue(pipsqueak_restriction_applies(host, pq))
        self.assertFalse(pipsqueak_can_attack_alone(host, pq))
        ok_solo, reason_solo = validate_attack_declaration_for_pipsqueak(
            host, (pq.object_id,), controller="p1"
        )
        self.assertFalse(ok_solo)
        self.assertIsNotNone(reason_solo)

        # Attacking with another creature is legal.
        ok_pair, reason_pair = validate_attack_declaration_for_pipsqueak(
            host, (pq.object_id, ally.object_id), controller="p1"
        )
        self.assertTrue(ok_pair)
        self.assertIsNone(reason_pair)

        # Another counter type (e.g. shield) does NOT lift the restriction.
        pq.counters = {"shield": 1}
        self.assertFalse(pipsqueak_can_attack_alone(host, pq))

        # Adding a +1/+1 counter allows Pipsqueak to attack alone.
        pq.counters = {"+1/+1": 1}
        self.assertFalse(pipsqueak_restriction_applies(host, pq))
        self.assertTrue(pipsqueak_can_attack_alone(host, pq))
        ok_boosted, reason_boosted = validate_attack_declaration_for_pipsqueak(
            host, (pq.object_id,), controller="p1"
        )
        self.assertTrue(ok_boosted)
        self.assertIsNone(reason_boosted)

        actor, details = execute_creation_intent(
            host,
            PipsqueakAttackRestrictionIntent(
                actor="p1",
                source_ref=pq.ref,
                turn_sequence=1,
                attacker_ids=(pq.object_id,),
            ),
        )
        self.assertEqual(actor, "p1")
        self.assertTrue(details["allowed"])
        self.assertTrue(details["can_attack_alone"])
        self.assertEqual(details["plus_one_counters"], 1)
        self.assertIn(PIPSQUEAK_EVENT, [e.code for e in state.events])


if __name__ == "__main__":
    unittest.main()
