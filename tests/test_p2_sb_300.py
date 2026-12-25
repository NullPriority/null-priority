"""Unit tests for P2 Stage B batch ``p2-sb-300`` (``p2-b6-60``):
- Scrap Welder (``4ebce651-ef95-4a96-b720-a23757d641c8``)
- Soul Transfer (``1e46c709-5278-44f3-9f0e-f71bd9558339``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.reanimate_graveyard_scrap_soul_runtime import (
    P2_B6_60_OPS,
    SCRAP_WELDER_CAPABILITY,
    SCRAP_WELDER_EVENT,
    SCRAP_WELDER_OP,
    SCRAP_WELDER_STATS_KEY,
    SCRAP_WELDER_TARGET_OP,
    SOUL_TRANSFER_CAPABILITY,
    SOUL_TRANSFER_EVENT,
    SOUL_TRANSFER_EXILE_TARGET_OP,
    SOUL_TRANSFER_MODE_BOTH,
    SOUL_TRANSFER_MODE_EXILE,
    SOUL_TRANSFER_MODE_RETURN,
    SOUL_TRANSFER_OP,
    SOUL_TRANSFER_RETURN_TARGET_OP,
    SOUL_TRANSFER_STATS_KEY,
    ScrapWelderSacrificeAndReturnIntent,
    SoulTransferIntent,
    bind_p2_b6_60_effect,
    controls_artifact_and_enchantment,
    has_scrap_welder_haste,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

SCRAP_WELDER_OID = "4ebce651-ef95-4a96-b720-a23757d641c8"
SOUL_TRANSFER_OID = "1e46c709-5278-44f3-9f0e-f71bd9558339"
GILDED_LOTUS_OID = "9a02a9a7-39d9-4763-85d3-747a0540b60b"
MIND_STONE_OID = "c97361b5-af16-4a7b-af85-a429dbaf4ad2"
SOL_RING_OID = "6ad8011d-3471-4369-9d68-b264cc027487"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
JACE_BELEREN_OID = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"
SOLITARY_CONFINEMENT_OID = "d41ab41d-07c8-4f6d-be5e-7aec9f5f6365"
WHIP_OF_EREBOS_OID = "53987a39-c18c-4c13-b1ea-fd1b2a369f9e"


def _load_db() -> CardDatabase:
    return CardDatabase(resolve_pinned_card_db())


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._event_counter = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_counter += 1
        self.state.events.append(
            Event(
                event_id=self._event_counter,
                revision=self._event_counter,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 1) -> GameState:
    players = {}
    for seat in ("P1", "P2"):
        p = PlayerState(seat=seat, name=seat, in_game=True)
        for z in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
            p.zones.setdefault(z, [])
        players[seat] = p
    state = GameState(
        game_id="test_p2_sb_300",
        config=GameConfig(seed=300),
        players=players,
        turn_order=["P1", "P2"],
        cards={},
        deck_names={"P1": "D1", "P2": "D2"},
        commander_oracle_ids={"P1": [], "P2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state


def _add_card(
    state: GameState,
    db: CardDatabase,
    *,
    object_id: str,
    oracle_id: str,
    zone: str,
    owner: str,
    controller: str | None = None,
) -> CardInstance:
    rec = db.by_oracle_id(oracle_id)
    assert rec is not None, f"Missing oracle_id in DB: {oracle_id}"
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=f"obj:{object_id}",
        oracle_id=oracle_id,
        printed_name=rec.name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    target_seat = ctrl if zone == "battlefield" else owner
    state.players[target_seat].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return make_effect_stack_item(
        ref=f"stack:{stack_id}",
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
        effect_fields={"controller": controller},
    )


class TestP2Sb300(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _load_db()
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_registration_p2_sb_300(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_60.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        names = [h["card_name"] for h in spec["handlers"]]
        self.assertEqual(names, ["Scrap Welder", "Soul Transfer"])

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.db.lookup(handler["card_name"])
            self.assertIsNotNone(rec)
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], rec.oracle_text)

        for op in P2_B6_60_OPS:
            self.assertIn(op, self.registry.operations)
            ch = self.registry.handler_for_operation(op)
            self.assertIsNotNone(ch)
            self.assertEqual(ch.schema_version, 1)
            self.assertTrue(ch.capability_dependencies)
            self.assertTrue(ch.rule_references)

        self.assertIn(ScrapWelderSacrificeAndReturnIntent, CREATION_INTENT_TYPES)
        self.assertIn(SoulTransferIntent, CREATION_INTENT_TYPES)

    def test_scrap_welder_sacrifice_and_return_with_haste_p2_sb_300(self) -> None:
        state = _make_state(turn_sequence=4)
        sink = _FakeSink(state, self.db)
        welder = _add_card(
            state, self.db, object_id="sw1", oracle_id=SCRAP_WELDER_OID, zone="battlefield", owner="P1"
        )
        lotus = _add_card(
            state, self.db, object_id="gl1", oracle_id=GILDED_LOTUS_OID, zone="battlefield", owner="P1"
        )
        sol = _add_card(
            state, self.db, object_id="sr1", oracle_id=SOL_RING_OID, zone="graveyard", owner="P1"
        )
        item = _make_stack_item(
            stack_id="1",
            label="Scrap Welder ability",
            kind="activated_ability",
            controller="P1",
            source_object_id=welder.object_id,
            op=SCRAP_WELDER_OP,
        )
        bound = bind_p2_b6_60_effect(sink, item, {"op": SCRAP_WELDER_OP})
        self.assertIsNotNone(bound)

        handler = self.registry.handler_for_operation(SCRAP_WELDER_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.auto_continue)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, (lotus.ref,))

        comp = handler.complete(sink, item, bound, {"sacrifice_ref": lotus.ref})
        self.assertEqual(len(comp.prepend_effects), 1)
        tgt_effect = dict(comp.prepend_effects[0])
        self.assertEqual(tgt_effect["op"], SCRAP_WELDER_TARGET_OP)
        self.assertEqual(tgt_effect["sacrificed_mana_value"], 5)

        tgt_handler = self.registry.handler_for_operation(SCRAP_WELDER_TARGET_OP)
        tgt_prep = tgt_handler.prepare(sink, item, tgt_effect)
        self.assertIsInstance(tgt_prep.request.choice, ObjectChoice)
        self.assertEqual(tgt_prep.request.choice.legal_refs, (sol.ref,))

        tgt_comp = tgt_handler.complete(sink, item, tgt_effect, {"target_ref": sol.ref})
        self.assertEqual(len(tgt_comp.intents), 1)
        actor, rec = execute_creation_intent(sink, tgt_comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertEqual(lotus.zone, "graveyard")
        self.assertEqual(sol.zone, "battlefield")
        self.assertEqual(sol.controller, "P1")
        self.assertTrue(has_scrap_welder_haste(state, sol))
        self.assertEqual(rec["sacrificed_mana_value"], 5)
        self.assertEqual(rec["returned_mana_value"], 1)
        self.assertTrue(rec["haste_until_eot"])
        self.assertEqual(len(state.players["P1"].stats[SCRAP_WELDER_STATS_KEY]), 1)
        self.assertTrue(any(e.code == SCRAP_WELDER_EVENT for e in state.events))

        # Haste expires on the next turn
        state.turn_sequence = 5
        self.assertFalse(has_scrap_welder_haste(state, sol))

    def test_scrap_welder_rejects_equal_or_higher_mv_target_p2_sb_300(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state, self.db)
        welder = _add_card(
            state, self.db, object_id="sw2", oracle_id=SCRAP_WELDER_OID, zone="battlefield", owner="P1"
        )
        mind_bf = _add_card(
            state, self.db, object_id="ms_bf", oracle_id=MIND_STONE_OID, zone="battlefield", owner="P1"
        )
        mind_gy = _add_card(
            state, self.db, object_id="ms_gy", oracle_id=MIND_STONE_OID, zone="graveyard", owner="P1"
        )
        item = _make_stack_item(
            stack_id="2",
            label="Scrap Welder ability",
            kind="activated_ability",
            controller="P1",
            source_object_id=welder.object_id,
            op=SCRAP_WELDER_OP,
        )
        bound = bind_p2_b6_60_effect(sink, item, {"op": SCRAP_WELDER_OP})
        handler = self.registry.handler_for_operation(SCRAP_WELDER_OP)
        prep = handler.prepare(sink, item, bound)
        # MV 2 sacrifice cannot reanimate MV 2 graveyard artifact -> auto-continue
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertIsNone(prep.request)

        # Direct target handler rejects MV >= X
        tgt_handler = self.registry.handler_for_operation(SCRAP_WELDER_TARGET_OP)
        with self.assertRaises(SemanticChoiceError):
            tgt_handler.complete(
                sink,
                item,
                {
                    **bound,
                    "op": SCRAP_WELDER_TARGET_OP,
                    "sacrifice_object_id": mind_bf.object_id,
                    "sacrifice_ref": mind_bf.ref,
                    "sacrificed_mana_value": 2,
                },
                {"target_ref": mind_gy.ref},
            )

    def test_soul_transfer_single_mode_without_both_types_p2_sb_300(self) -> None:
        state = _make_state(turn_sequence=3)
        sink = _FakeSink(state, self.db)
        st = _add_card(
            state, self.db, object_id="st1", oracle_id=SOUL_TRANSFER_OID, zone="stack", owner="P1"
        )
        _add_card(
            state, self.db, object_id="sr2", oracle_id=SOL_RING_OID, zone="battlefield", owner="P1"
        )
        bear = _add_card(
            state, self.db, object_id="gb1", oracle_id=GRIZZLY_BEARS_OID, zone="battlefield", owner="P2"
        )
        jace_gy = _add_card(
            state, self.db, object_id="jb1", oracle_id=JACE_BELEREN_OID, zone="graveyard", owner="P1"
        )
        self.assertFalse(controls_artifact_and_enchantment(sink, "P1"))

        item = _make_stack_item(
            stack_id="3",
            label="Soul Transfer",
            kind="spell",
            controller="P1",
            source_object_id=st.object_id,
            op=SOUL_TRANSFER_OP,
        )
        bound = bind_p2_b6_60_effect(sink, item, {"op": SOUL_TRANSFER_OP})
        handler = self.registry.handler_for_operation(SOUL_TRANSFER_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(
            prep.request.choice.legal_values,
            (SOUL_TRANSFER_MODE_EXILE, SOUL_TRANSFER_MODE_RETURN),
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound, {"mode": SOUL_TRANSFER_MODE_BOTH})

        comp = handler.complete(sink, item, bound, {"mode": SOUL_TRANSFER_MODE_RETURN})
        self.assertEqual(comp.prepend_effects[0]["op"], SOUL_TRANSFER_RETURN_TARGET_OP)
        ret_handler = self.registry.handler_for_operation(SOUL_TRANSFER_RETURN_TARGET_OP)
        ret_comp = ret_handler.complete(
            sink, item, dict(comp.prepend_effects[0]), {"return_target_ref": jace_gy.ref}
        )
        execute_creation_intent(sink, ret_comp.intents[0])
        self.assertEqual(jace_gy.zone, "hand")
        self.assertEqual(bear.zone, "battlefield")
        self.assertTrue(any(e.code == SOUL_TRANSFER_EVENT for e in state.events))

    def test_soul_transfer_both_modes_with_artifact_and_enchantment_p2_sb_300(self) -> None:
        state = _make_state(turn_sequence=4)
        sink = _FakeSink(state, self.db)
        st = _add_card(
            state, self.db, object_id="st2", oracle_id=SOUL_TRANSFER_OID, zone="stack", owner="P1"
        )
        # Single Enchantment Artifact satisfies both conditions
        _add_card(
            state, self.db, object_id="whip1", oracle_id=WHIP_OF_EREBOS_OID, zone="battlefield", owner="P1"
        )
        jace_bf = _add_card(
            state, self.db, object_id="jb_bf", oracle_id=JACE_BELEREN_OID, zone="battlefield", owner="P2"
        )
        elf_gy = _add_card(
            state, self.db, object_id="el_gy", oracle_id=LLANOWAR_ELVES_OID, zone="graveyard", owner="P1"
        )
        self.assertTrue(controls_artifact_and_enchantment(sink, "P1"))

        item = _make_stack_item(
            stack_id="4",
            label="Soul Transfer",
            kind="spell",
            controller="P1",
            source_object_id=st.object_id,
            op=SOUL_TRANSFER_OP,
        )
        bound = bind_p2_b6_60_effect(sink, item, {"op": SOUL_TRANSFER_OP})
        handler = self.registry.handler_for_operation(SOUL_TRANSFER_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertEqual(
            prep.request.choice.legal_values,
            (SOUL_TRANSFER_MODE_EXILE, SOUL_TRANSFER_MODE_RETURN, SOUL_TRANSFER_MODE_BOTH),
        )

        # Chain: mode -> exile target -> return target -> execute
        c1 = handler.complete(sink, item, bound, {"mode": SOUL_TRANSFER_MODE_BOTH})
        ex_effect = dict(c1.prepend_effects[0])
        self.assertEqual(ex_effect["op"], SOUL_TRANSFER_EXILE_TARGET_OP)

        ex_handler = self.registry.handler_for_operation(SOUL_TRANSFER_EXILE_TARGET_OP)
        c2 = ex_handler.complete(sink, item, ex_effect, {"exile_target_ref": jace_bf.ref})
        ret_effect = dict(c2.prepend_effects[0])
        self.assertEqual(ret_effect["op"], SOUL_TRANSFER_RETURN_TARGET_OP)

        ret_handler = self.registry.handler_for_operation(SOUL_TRANSFER_RETURN_TARGET_OP)
        c3 = ret_handler.complete(sink, item, ret_effect, {"return_target_ref": elf_gy.ref})
        self.assertEqual(len(c3.intents), 1)
        execute_creation_intent(sink, c3.intents[0])

        self.assertEqual(jace_bf.zone, "exile")
        self.assertEqual(elf_gy.zone, "hand")
        records = state.players["P1"].stats[SOUL_TRANSFER_STATS_KEY]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["modes"], [SOUL_TRANSFER_MODE_EXILE, SOUL_TRANSFER_MODE_RETURN])
        self.assertTrue(records[0]["unlocked_both"])


if __name__ == "__main__":
    unittest.main()
