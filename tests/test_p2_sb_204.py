"""Stage B unit tests for P2 Batch 5 ``p2-sb-204`` (``p2-b5-24``).

Cards covered:
1. Thwip! (``f7d11254-b48a-4016-a035-c0d6642fdfae``)
2. Timeline Inquiry (``74a478c8-7498-43a6-ae0b-3964c5815b3d``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.model import CardInstance, Event, PlayerState, StackItem
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.combat_triggers_11_runtime import (
    P2_B5_24_INTENT_TYPES,
    P2_B5_24_OPS,
    TEAMWORK_THRESHOLD,
    THWIP_BUFF_ANNOTATION,
    THWIP_NAME,
    THWIP_OP,
    THWIP_ORACLE_ID,
    TIMELINE_INQUIRY_DISCARD_OP,
    TIMELINE_INQUIRY_NAME,
    TIMELINE_INQUIRY_OP,
    TIMELINE_INQUIRY_ORACLE_ID,
    ThwipIntent,
    TimelineInquiryDiscardIntent,
    TimelineInquiryIntent,
    bind_p2_b5_24_effect,
    build_teamwork_declaration,
    clear_thwip_eot_buffs,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_24.json"
FRAGMENT_PATH = REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_204.json"


def _make_card(
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    power: int | None = None,
    toughness: int | None = None,
    keywords: list[str] | None = None,
) -> CardInstance:
    ann: dict[str, object] = {}
    if type_line:
        ann["type_line"] = type_line
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    if keywords is not None:
        ann["keywords"] = list(keywords)
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller if controller is not None else owner,
    )


def _make_host(cards: list[CardInstance], *, active_player: str = "P1", turn_sequence: int = 1):
    p1 = PlayerState(seat="P1", name="P1", in_game=True)
    p2 = PlayerState(seat="P2", name="P2", in_game=True)
    players = {"P1": p1, "P2": p2}
    cards_by_id: dict[str, CardInstance] = {}
    for card in cards:
        cards_by_id[card.object_id] = card
        owner_state = players.get(card.controller if card.zone == "battlefield" else card.owner)
        if owner_state is not None:
            owner_state.zones.setdefault(card.zone, []).append(card.object_id)

    state = SimpleNamespace(
        players=players,
        cards=cards_by_id,
        events=[],
        annotations=[],
        turn_order=["P1", "P2"],
        active_player=active_player,
        active_seat=active_player,
        turn_sequence=turn_sequence,
        turn_number=turn_sequence,
        phase="main1",
        step="main1",
        revision=1,
        turn_history=SimpleNamespace(schema_version=1, turn_sequence=turn_sequence),
    )

    def _log(actor: str, code: str, summary: str, details: dict) -> None:
        state.events.append(
            Event(
                event_id=len(state.events) + 1,
                revision=state.revision,
                turn_sequence=state.turn_sequence,
                active_player=state.active_player,
                phase=state.phase,
                step=state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    return SimpleNamespace(state=state, _log=_log, card_db=None)


class TestP2SB204(unittest.TestCase):
    def test_wire_spec_and_fragment_schema_p2_sb_204(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        names = {h["card_name"] for h in handlers}
        self.assertEqual(names, {THWIP_NAME, TIMELINE_INQUIRY_NAME})
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["schema_version"], 1)
        self.assertEqual(fragment["batch_id"], "p2-sb-204")
        self.assertNotIn("test_modules", fragment)
        card_map = {c["name"]: c["oracle_id"] for c in fragment["cards"]}
        self.assertEqual(card_map[THWIP_NAME], THWIP_ORACLE_ID)
        self.assertEqual(card_map[TIMELINE_INQUIRY_NAME], TIMELINE_INQUIRY_ORACLE_ID)

    def test_db_oracle_ids_match_p2_sb_204(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        thwip = db.lookup(THWIP_NAME)
        ti = db.lookup(TIMELINE_INQUIRY_NAME)
        self.assertIsNotNone(thwip)
        self.assertIsNotNone(ti)
        self.assertEqual(thwip.oracle_id, THWIP_ORACLE_ID)
        self.assertEqual(ti.oracle_id, TIMELINE_INQUIRY_ORACLE_ID)

    def test_registry_and_creation_execution_registration_p2_sb_204(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_24_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_24_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_thwip_spider_gains_life_and_flying_then_clears_eot_p2_sb_204(self) -> None:
        spell = _make_card(
            object_id="obj-thwip-1",
            ref="ref-thwip-1",
            oracle_id=THWIP_ORACLE_ID,
            printed_name=THWIP_NAME,
            zone="stack",
            owner="P1",
            type_line="Instant",
        )
        spider = _make_card(
            object_id="obj-spider-1",
            ref="ref-spider-1",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Giant Spider",
            zone="battlefield",
            owner="P1",
            type_line="Creature — Spider",
            power=2,
            toughness=4,
            keywords=["reach"],
        )
        host = _make_host([spell, spider], turn_sequence=3)
        start_life = host.state.players["P1"].life

        item = StackItem(
            ref="stk-thwip-1",
            stack_id="1",
            label=THWIP_NAME,
            kind="spell",
            controller="P1",
            source_object_id=spell.object_id,
            context={"effects": [{"op": THWIP_OP, "p2_b5_24_version": 1}]},
        )
        bound = bind_p2_b5_24_effect(host, item, item.context["effects"][0])
        self.assertIsNotNone(bound)

        handler = default_semantic_choice_registry().handler_for_operation(THWIP_OP)
        prep = handler.prepare(bound, host)
        self.assertIsNotNone(prep.request)
        completion = handler.complete(prep.continuation_effect, host, {"target_ref": spider.ref})
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], ThwipIntent)

        actor, details = execute_creation_intent(host, completion.intents[0])
        self.assertEqual(actor, "P1")
        self.assertTrue(details["resolved"])
        self.assertTrue(details["is_spider"])
        self.assertEqual(details["life_gained"], 2)
        self.assertEqual(host.state.players["P1"].life, start_life + 2)
        self.assertEqual(spider.annotations["power_mod"], 2)
        self.assertEqual(spider.annotations["toughness_mod"], 2)
        self.assertIn("flying", spider.annotations["keywords"])
        self.assertIn(THWIP_BUFF_ANNOTATION, spider.annotations)

        cleared = clear_thwip_eot_buffs(host.state, 3)
        self.assertEqual(cleared, 1)
        self.assertEqual(spider.annotations["power_mod"], 0)
        self.assertEqual(spider.annotations["toughness_mod"], 0)
        self.assertNotIn("flying", spider.annotations["keywords"])
        self.assertIn("reach", spider.annotations["keywords"])

    def test_thwip_non_spider_no_life_gain_p2_sb_204(self) -> None:
        spell = _make_card(
            object_id="obj-thwip-2",
            ref="ref-thwip-2",
            oracle_id=THWIP_ORACLE_ID,
            printed_name=THWIP_NAME,
            zone="stack",
            owner="P1",
            type_line="Instant",
        )
        bear = _make_card(
            object_id="obj-bear-1",
            ref="ref-bear-1",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="P1",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        host = _make_host([spell, bear], turn_sequence=2)
        start_life = host.state.players["P1"].life

        intent = ThwipIntent(
            actor="P1",
            source_ref=spell.ref,
            target_ref=bear.ref,
            turn_sequence=2,
        )
        _, details = execute_creation_intent(host, intent)
        self.assertTrue(details["resolved"])
        self.assertFalse(details["is_spider"])
        self.assertEqual(details["life_gained"], 0)
        self.assertEqual(host.state.players["P1"].life, start_life)
        self.assertEqual(bear.annotations["power_mod"], 2)
        self.assertEqual(bear.annotations["toughness_mod"], 2)
        self.assertIn("flying", bear.annotations["keywords"])

    def test_thwip_no_creatures_auto_continues_p2_sb_204(self) -> None:
        spell = _make_card(
            object_id="obj-thwip-3",
            ref="ref-thwip-3",
            oracle_id=THWIP_ORACLE_ID,
            printed_name=THWIP_NAME,
            zone="stack",
            owner="P1",
            type_line="Instant",
        )
        host = _make_host([spell])
        handler = default_semantic_choice_registry().handler_for_operation(THWIP_OP)
        prep = handler.prepare(
            {"op": THWIP_OP, "p2_b5_24_version": 1, "_actor": "P1", "_source_ref": spell.ref},
            host,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_timeline_inquiry_with_teamwork_draws_three_skips_discard_p2_sb_204(self) -> None:
        spell = _make_card(
            object_id="obj-ti-1",
            ref="ref-ti-1",
            oracle_id=TIMELINE_INQUIRY_ORACLE_ID,
            printed_name=TIMELINE_INQUIRY_NAME,
            zone="stack",
            owner="P1",
            type_line="Instant",
        )
        ally = _make_card(
            object_id="obj-ally-1",
            ref="ref-ally-1",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Spider-Man",
            zone="battlefield",
            owner="P1",
            type_line="Creature — Spider Hero",
            power=2,
            toughness=3,
        )
        lib_cards = [
            _make_card(
                object_id=f"obj-lib-{i}",
                ref=f"ref-lib-{i}",
                oracle_id=f"00000000-0000-0000-0000-00000000001{i}",
                printed_name=f"Island {i}",
                zone="library",
                owner="P1",
                type_line="Basic Land — Island",
            )
            for i in range(4)
        ]
        host = _make_host([spell, ally, *lib_cards], turn_sequence=4)

        decl = build_teamwork_declaration(host, "P1", (ally.ref,), threshold=TEAMWORK_THRESHOLD)
        self.assertIsInstance(decl, TeamworkDeclaration)
        self.assertTrue(decl.declared)
        self.assertEqual(decl.threshold, 2)

        handler = default_semantic_choice_registry().handler_for_operation(TIMELINE_INQUIRY_OP)
        effect = {
            "op": TIMELINE_INQUIRY_OP,
            "p2_b5_24_version": 1,
            "_actor": "P1",
            "_source_ref": spell.ref,
            "used_teamwork": True,
            "teamwork_refs": (ally.ref,),
        }
        prep = handler.prepare(effect, host)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        completion = handler.complete(effect, host)
        self.assertEqual(len(completion.intents), 1)
        self.assertEqual(len(completion.prepend_effects), 0)
        self.assertIsInstance(completion.intents[0], TimelineInquiryIntent)

        _, details = execute_creation_intent(host, completion.intents[0])
        self.assertEqual(details["drawn_count"], 3)
        self.assertTrue(details["used_teamwork"])
        self.assertFalse(details["requires_discard"])
        self.assertTrue(ally.tapped)
        self.assertEqual(len(host.state.players["P1"].zones["hand"]), 3)
        self.assertEqual(len(host.state.players["P1"].zones["library"]), 1)

    def test_timeline_inquiry_without_teamwork_draws_three_and_discards_one_p2_sb_204(self) -> None:
        spell = _make_card(
            object_id="obj-ti-2",
            ref="ref-ti-2",
            oracle_id=TIMELINE_INQUIRY_ORACLE_ID,
            printed_name=TIMELINE_INQUIRY_NAME,
            zone="stack",
            owner="P1",
            type_line="Instant",
        )
        lib_cards = [
            _make_card(
                object_id=f"obj-lib2-{i}",
                ref=f"ref-lib2-{i}",
                oracle_id=f"00000000-0000-0000-0000-00000000002{i}",
                printed_name=f"Card {i}",
                zone="library",
                owner="P1",
                type_line="Instant",
            )
            for i in range(3)
        ]
        host = _make_host([spell, *lib_cards], turn_sequence=5)
        registry = default_semantic_choice_registry()
        draw_handler = registry.handler_for_operation(TIMELINE_INQUIRY_OP)
        effect = {
            "op": TIMELINE_INQUIRY_OP,
            "p2_b5_24_version": 1,
            "_actor": "P1",
            "_source_ref": spell.ref,
            "used_teamwork": False,
        }
        completion = draw_handler.complete(effect, host)
        self.assertEqual(len(completion.prepend_effects), 1)
        self.assertEqual(completion.prepend_effects[0]["op"], TIMELINE_INQUIRY_DISCARD_OP)

        _, draw_details = execute_creation_intent(host, completion.intents[0])
        self.assertEqual(draw_details["drawn_count"], 3)
        self.assertTrue(draw_details["requires_discard"])
        self.assertEqual(len(host.state.players["P1"].zones["hand"]), 3)

        discard_handler = registry.handler_for_operation(TIMELINE_INQUIRY_DISCARD_OP)
        d_prep = discard_handler.prepare(completion.prepend_effects[0], host)
        self.assertIsNotNone(d_prep.request)
        chosen_ref = lib_cards[0].ref
        d_completion = discard_handler.complete(
            d_prep.continuation_effect, host, {"discard_ref": chosen_ref}
        )
        self.assertEqual(len(d_completion.intents), 1)
        self.assertIsInstance(d_completion.intents[0], TimelineInquiryDiscardIntent)

        _, d_details = execute_creation_intent(host, d_completion.intents[0])
        self.assertTrue(d_details["discarded"])
        self.assertEqual(len(host.state.players["P1"].zones["hand"]), 2)
        self.assertEqual(len(host.state.players["P1"].zones["graveyard"]), 1)

    def test_timeline_inquiry_rejects_insufficient_teamwork_power_p2_sb_204(self) -> None:
        spell = _make_card(
            object_id="obj-ti-3",
            ref="ref-ti-3",
            oracle_id=TIMELINE_INQUIRY_ORACLE_ID,
            printed_name=TIMELINE_INQUIRY_NAME,
            zone="stack",
            owner="P1",
            type_line="Instant",
        )
        tiny = _make_card(
            object_id="obj-tiny-1",
            ref="ref-tiny-1",
            oracle_id="00000000-0000-0000-0000-000000000009",
            printed_name="Tiny Creature",
            zone="battlefield",
            owner="P1",
            type_line="Creature — Insect",
            power=1,
            toughness=1,
        )
        host = _make_host([spell, tiny])
        intent = TimelineInquiryIntent(
            actor="P1",
            source_ref=spell.ref,
            used_teamwork=True,
            teamwork_refs=(tiny.ref,),
        )
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(host, intent)
        self.assertFalse(tiny.tapped)

    def test_thwip_rejects_bad_version_p2_sb_204(self) -> None:
        host = _make_host([])
        handler = default_semantic_choice_registry().handler_for_operation(THWIP_OP)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare({"op": THWIP_OP, "p2_b5_24_version": 99}, host)


if __name__ == "__main__":
    unittest.main()
