"""Stage B unit tests for P2 Batch 4 ``p2-sb-146`` (``p2-b4-26``).

Covers:
1. Channeled Force (``e12ed186-01c1-4da5-b90f-cfbb77c4e8d0``)
2. Crystalline Resonance (``93255c68-2ed1-499b-82c6-672823451ce9``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.model import CardInstance, Event, PlayerState, StackItem
from quorune.semantic_choices.defaults import _selection_and_replacement_handlers
from quorune.semantic_choices.damage_removal_07_choices import (
    ChanneledForceAdditionalCostChoiceHandler,
    ChanneledForceResolveChoiceHandler,
    CrystallineResonanceCycleCopyChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_channeled_crystalline_runtime import (
    CHANNELED_FORCE_COST_OP,
    CHANNELED_FORCE_NAME,
    CHANNELED_FORCE_ORACLE_ID,
    CHANNELED_FORCE_RESOLVE_OP,
    CHANNELED_FORCE_STATS_KEY,
    CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY,
    CRYSTALLINE_RESONANCE_NAME,
    CRYSTALLINE_RESONANCE_OP,
    CRYSTALLINE_RESONANCE_ORACLE_ID,
    CRYSTALLINE_RESONANCE_RETAINED_ABILITY,
    P2_B4_26_INTENT_TYPES,
    P2_B4_26_OPS,
    bind_p2_b4_26_effect,
    current_crystalline_resonance_copy_state,
    expire_crystalline_resonance_copies_for_turn,
    recorded_channeled_force_x,
    should_trigger_crystalline_resonance,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_26.json"


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    *,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    mana_cost: str = "",
    oracle_text: str = "",
    power: str | None = None,
    toughness: str | None = None,
    loyalty: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ann: dict[str, object] = {}
    if type_line:
        ann["type_line"] = type_line
    if mana_cost:
        ann["mana_cost"] = mana_cost
    if oracle_text:
        ann["oracle_text"] = oracle_text
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    if loyalty is not None:
        ann["loyalty"] = loyalty
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    if counters is not None:
        card.counters = dict(counters)
    return card


class _MiniHost:
    def __init__(self, turn_sequence: int = 1) -> None:
        self.players: dict[str, PlayerState] = {
            "p1": PlayerState(seat="p1", name="Player 1", life=40, in_game=True),
            "p2": PlayerState(seat="p2", name="Player 2", life=40, in_game=True),
        }
        self.cards: dict[str, CardInstance] = {}
        self.events: list[Event] = []
        self.annotations: list[dict[str, object]] = []
        self.turn_sequence = turn_sequence
        self.state = self

    def add_card(self, card: CardInstance) -> CardInstance:
        self.cards[card.object_id] = card
        owner_state = self.players[card.owner]
        owner_state.zones.setdefault(card.zone, []).append(card.object_id)
        return card

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, object],
    ) -> None:
        self.events.append(
            Event(
                event_id=len(self.events) + 1,
                revision=len(self.events) + 1,
                turn_sequence=self.turn_sequence,
                active_player=actor,
                phase="main",
                step="main_1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def _effective_card_data(self, card: CardInstance) -> dict[str, object]:
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", ""),
            "mana_cost": ann.get("mana_cost", ""),
            "oracle_text": ann.get("oracle_text", ""),
            "power": ann.get("power"),
            "toughness": ann.get("toughness"),
            "loyalty": ann.get("loyalty"),
        }


class P2Batch426Tests(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_146(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(CHANNELED_FORCE_NAME, by_name)
        self.assertIn(CRYSTALLINE_RESONANCE_NAME, by_name)
        self.assertEqual(by_name[CHANNELED_FORCE_NAME]["expected_node_count"], 2)
        self.assertEqual(by_name[CRYSTALLINE_RESONANCE_NAME]["expected_node_count"], 1)

        handlers = _selection_and_replacement_handlers()
        handler_ops = {getattr(h, "operation", None) for h in handlers}
        for op in P2_B4_26_OPS:
            self.assertIn(op, handler_ops)
        for intent_cls in P2_B4_26_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        item = StackItem(
            ref="stack_item_1",
            stack_id="1",
            label=CHANNELED_FORCE_NAME,
            kind="spell",
            controller="p1",
            source_object_id="cf_obj_1",
            context={"effects": [], "x_value": 2, "target_player": "p2"},
        )
        bound = bind_p2_b4_26_effect(
            _MiniHost(),
            item,
            {
                "op": CHANNELED_FORCE_RESOLVE_OP,
                "p2_b4_26_version": 1,
                "player": "$controller",
            },
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "cf_obj_1")
        self.assertEqual(bound["x_value"], 2)
        self.assertEqual(bound["target_player"], "p2")

    def test_channeled_force_discard_x_and_draw_damage_creature_p2_sb_146(self) -> None:
        host = _MiniHost(turn_sequence=3)
        spell = host.add_card(
            _make_card(
                "obj_cf",
                "ref_cf",
                CHANNELED_FORCE_ORACLE_ID,
                CHANNELED_FORCE_NAME,
                zone="stack",
                owner="p1",
                type_line="Instant",
                mana_cost="{2}{U}{R}",
            )
        )
        h1 = host.add_card(
            _make_card("obj_h1", "ref_h1", "00000000-0000-0000-0000-000000000001", "Island", zone="hand", owner="p1", type_line="Basic Land — Island")
        )
        h2 = host.add_card(
            _make_card("obj_h2", "ref_h2", "00000000-0000-0000-0000-000000000002", "Mountain", zone="hand", owner="p1", type_line="Basic Land — Mountain")
        )
        h3 = host.add_card(
            _make_card("obj_h3", "ref_h3", "00000000-0000-0000-0000-000000000003", "Keep Card", zone="hand", owner="p1", type_line="Instant")
        )
        host.add_card(
            _make_card("obj_l1", "ref_l1", "00000000-0000-0000-0000-000000000004", "Draw A", zone="library", owner="p2")
        )
        host.add_card(
            _make_card("obj_l2", "ref_l2", "00000000-0000-0000-0000-000000000005", "Draw B", zone="library", owner="p2")
        )
        bear = host.add_card(
            _make_card(
                "obj_bear",
                "ref_bear",
                "00000000-0000-0000-0000-000000000006",
                "Grizzly Bears",
                zone="battlefield",
                owner="p2",
                type_line="Creature — Bear",
                power="2",
                toughness="2",
            )
        )

        cost_handler = ChanneledForceAdditionalCostChoiceHandler()
        ctx = SimpleNamespace(state=host, actor="p1")
        cost_prep = cost_handler.prepare(
            {
                "op": CHANNELED_FORCE_COST_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": spell.ref,
            },
            ctx,
        )
        self.assertIsNotNone(cost_prep.request)
        cost_done = cost_handler.complete(
            cost_prep.continuation_effect,
            {"discard_refs": [h1.ref, h2.ref]},
            ctx,
        )
        for intent in cost_done.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(h1.zone, "graveyard")
        self.assertEqual(h2.zone, "graveyard")
        self.assertEqual(h3.zone, "hand")
        self.assertEqual(
            recorded_channeled_force_x(host, actor="p1", source_ref=spell.ref),
            2,
        )
        self.assertIn(CHANNELED_FORCE_STATS_KEY, host.players["p1"].stats)

        res_handler = ChanneledForceResolveChoiceHandler()
        res_prep = res_handler.prepare(
            {
                "op": CHANNELED_FORCE_RESOLVE_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": spell.ref,
                "target_player": "p2",
            },
            ctx,
        )
        self.assertIsNotNone(res_prep.request)
        self.assertEqual(res_prep.request.choice.minimum, 0)
        self.assertEqual(res_prep.request.choice.maximum, 1)
        res_done = res_handler.complete(
            res_prep.continuation_effect,
            {"damage_target_ref": bear.ref},
            ctx,
        )
        for intent in res_done.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(len(host.players["p2"].zones["hand"]), 2)
        self.assertEqual(len(host.players["p2"].zones["library"]), 0)
        self.assertEqual(bear.marked_damage, 2)

    def test_channeled_force_damage_planeswalker_and_optional_skip_p2_sb_146(self) -> None:
        host = _MiniHost(turn_sequence=4)
        host.add_card(
            _make_card("obj_d1", "ref_d1", "00000000-0000-0000-0000-000000000010", "Card 1", zone="library", owner="p1")
        )
        host.add_card(
            _make_card("obj_d2", "ref_d2", "00000000-0000-0000-0000-000000000011", "Card 2", zone="library", owner="p1")
        )
        pw = host.add_card(
            _make_card(
                "obj_pw",
                "ref_pw",
                "00000000-0000-0000-0000-000000000012",
                "Jace",
                zone="battlefield",
                owner="p2",
                type_line="Legendary Planeswalker — Jace",
                loyalty="4",
                counters={"loyalty": 4},
            )
        )
        handler = ChanneledForceResolveChoiceHandler()
        ctx = SimpleNamespace(state=host, actor="p1")
        prep = handler.prepare(
            {
                "op": CHANNELED_FORCE_RESOLVE_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_cf_pw",
                "x_value": 2,
                "target_player": "p1",
                "damage_target_ref": pw.ref,
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        for intent in prep.preparation_intents:
            execute_creation_intent(host, intent)
        self.assertEqual(pw.counters["loyalty"], 2)
        self.assertEqual(len(host.players["p1"].zones["hand"]), 2)

    def test_channeled_force_x_zero_and_missing_target_p2_sb_146(self) -> None:
        host = _MiniHost(turn_sequence=5)
        cost_handler = ChanneledForceAdditionalCostChoiceHandler()
        ctx = SimpleNamespace(state=host, actor="p1")
        prep_zero = cost_handler.prepare(
            {
                "op": CHANNELED_FORCE_COST_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_cf_zero",
                "x_value": 0,
            },
            ctx,
        )
        self.assertIsNone(prep_zero.request)
        for intent in prep_zero.preparation_intents:
            execute_creation_intent(host, intent)
        self.assertEqual(
            recorded_channeled_force_x(host, actor="p1", source_ref="ref_cf_zero"),
            0,
        )

        # Draw still resolves when optional damage target has left battlefield.
        host.add_card(
            _make_card("obj_draw_only", "ref_draw_only", "00000000-0000-0000-0000-000000000015", "Solo Draw", zone="library", owner="p1")
        )
        gone = host.add_card(
            _make_card(
                "obj_gone",
                "ref_gone",
                "00000000-0000-0000-0000-000000000016",
                "Gone Creature",
                zone="graveyard",
                owner="p2",
                type_line="Creature — Elf",
            )
        )
        res_handler = ChanneledForceResolveChoiceHandler()
        prep_res = res_handler.prepare(
            {
                "op": CHANNELED_FORCE_RESOLVE_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_cf_gone",
                "x_value": 1,
                "target_player": "p1",
                "damage_target_ref": gone.ref,
            },
            ctx,
        )
        for intent in prep_res.preparation_intents:
            execute_creation_intent(host, intent)
        self.assertEqual(len(host.players["p1"].zones["hand"]), 1)
        self.assertEqual(gone.marked_damage, 0)

    def test_crystalline_resonance_cycle_copy_retains_ability_and_expires_p2_sb_146(self) -> None:
        host = _MiniHost(turn_sequence=2)
        cr = host.add_card(
            _make_card(
                "obj_cr",
                "ref_cr",
                CRYSTALLINE_RESONANCE_ORACLE_ID,
                CRYSTALLINE_RESONANCE_NAME,
                zone="battlefield",
                owner="p1",
                type_line="Enchantment",
                mana_cost="{2}{U}",
                oracle_text=CRYSTALLINE_RESONANCE_RETAINED_ABILITY,
            )
        )
        target = host.add_card(
            _make_card(
                "obj_serra",
                "ref_serra",
                "00000000-0000-0000-0000-000000000020",
                "Serra Angel",
                zone="battlefield",
                owner="p2",
                type_line="Creature — Angel",
                mana_cost="{3}{W}{W}",
                oracle_text="Flying, vigilance",
                power="4",
                toughness="4",
            )
        )

        self.assertTrue(should_trigger_crystalline_resonance(host, cr, cycling_player="p1"))
        self.assertFalse(should_trigger_crystalline_resonance(host, cr, cycling_player="p2"))

        handler = CrystallineResonanceCycleCopyChoiceHandler()
        ctx = SimpleNamespace(state=host, actor="p1")
        prep = handler.prepare(
            {
                "op": CRYSTALLINE_RESONANCE_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": cr.ref,
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        self.assertIn(target.ref, prep.request.choice.legal_refs)
        self.assertNotIn(cr.ref, prep.request.choice.legal_refs)

        done = handler.complete(
            prep.continuation_effect,
            {"target_ref": target.ref},
            ctx,
        )
        for intent in done.intents:
            execute_creation_intent(host, intent)

        copy_state = current_crystalline_resonance_copy_state(host, cr.ref)
        self.assertIsNotNone(copy_state)
        self.assertEqual(copy_state["copied_name"], "Serra Angel")
        self.assertEqual(copy_state["copied_type_line"], "Creature — Angel")
        self.assertIn(CRYSTALLINE_RESONANCE_RETAINED_ABILITY, copy_state["copied_oracle_text"])
        self.assertIn(CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY, cr.annotations)

        # Opponent's turn does NOT expire the copy effect.
        expired_p2 = expire_crystalline_resonance_copies_for_turn(host, "p2", turn_sequence=3)
        self.assertEqual(expired_p2, [])
        self.assertIsNotNone(current_crystalline_resonance_copy_state(host, cr.ref))

        # Controller's next turn DOES expire the copy effect and restores original type_line.
        expired_p1 = expire_crystalline_resonance_copies_for_turn(host, "p1", turn_sequence=4)
        self.assertEqual(len(expired_p1), 1)
        self.assertIsNone(current_crystalline_resonance_copy_state(host, cr.ref))
        self.assertNotIn(CRYSTALLINE_RESONANCE_COPY_OVERLAY_KEY, cr.annotations)
        self.assertEqual(cr.annotations["type_line"], "Enchantment")

    def test_crystalline_resonance_decline_and_left_battlefield_p2_sb_146(self) -> None:
        host = _MiniHost(turn_sequence=2)
        cr = host.add_card(
            _make_card(
                "obj_cr2",
                "ref_cr2",
                CRYSTALLINE_RESONANCE_ORACLE_ID,
                CRYSTALLINE_RESONANCE_NAME,
                zone="battlefield",
                owner="p1",
                type_line="Enchantment",
                mana_cost="{2}{U}",
                oracle_text=CRYSTALLINE_RESONANCE_RETAINED_ABILITY,
            )
        )
        other = host.add_card(
            _make_card(
                "obj_other",
                "ref_other",
                "00000000-0000-0000-0000-000000000030",
                "Sol Ring",
                zone="battlefield",
                owner="p1",
                type_line="Artifact",
            )
        )
        handler = CrystallineResonanceCycleCopyChoiceHandler()
        ctx = SimpleNamespace(state=host, actor="p1")
        prep = handler.prepare(
            {
                "op": CRYSTALLINE_RESONANCE_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": cr.ref,
            },
            ctx,
        )
        done = handler.complete(prep.continuation_effect, {"decline": True}, ctx)
        for intent in done.intents:
            execute_creation_intent(host, intent)
        self.assertIsNone(current_crystalline_resonance_copy_state(host, cr.ref))

        # Source leaves battlefield before copy resolution -> no-op.
        cr.zone = "graveyard"
        prep_gone = handler.prepare(
            {
                "op": CRYSTALLINE_RESONANCE_OP,
                "p2_b4_26_version": 1,
                "_actor": "p1",
                "_source_ref": cr.ref,
                "target_ref": other.ref,
            },
            ctx,
        )
        for intent in prep_gone.preparation_intents:
            execute_creation_intent(host, intent)
        self.assertIsNone(current_crystalline_resonance_copy_state(host, cr.ref))


if __name__ == "__main__":
    unittest.main()
