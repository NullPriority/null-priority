"""Focused tests for P2 Stage B batch ``p2-sb-268`` (``p2-b6-28``).

Covers:
1. ``Glorfindel, Dauntless Rescuer`` (``93842030-2017-4233-a7ac-7112361c019f``)
2. ``Gorbag of Minas Morgul`` (``e77e97d7-58ff-4454-ba49-66182e550f12``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.modal_spells_glorfindel_gorbag_runtime import (
    GLORFINDEL_CAPABILITY,
    GLORFINDEL_MODE_CANT_BE_BLOCKED_BY_MORE_THAN_ONE,
    GLORFINDEL_MODE_MUST_BE_BLOCKED,
    GLORFINDEL_NAME,
    GLORFINDEL_OP,
    GLORFINDEL_ORACLE_ID,
    GORBAG_CAPABILITY,
    GORBAG_MODE_DRAW,
    GORBAG_MODE_OP,
    GORBAG_MODE_TREASURE,
    GORBAG_NAME,
    GORBAG_OP,
    GORBAG_OPTION_DECLINE,
    GORBAG_OPTION_SACRIFICE,
    GORBAG_ORACLE_ID,
    GlorfindelDauntlessRescuerIntent,
    GorbagOfMinasMorgulIntent,
    bind_p2_b6_28_effect,
    glorfindel_cant_be_blocked_by_more_than_one,
    glorfindel_must_be_blocked,
    glorfindel_pt_bonus,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_28.json"
FRAGMENT_PATH = REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_268.json"

GOBLIN_ORACLE_ID = "00000000-0000-4000-8000-000000000101"
ELF_ORACLE_ID = "00000000-0000-4000-8000-000000000102"
FILLER_ORACLE_ID = "00000000-0000-4000-8000-000000000103"


def _make_player(seat: str) -> PlayerState:
    p = PlayerState(seat=seat, name=seat, in_game=True)
    p.zones = {
        "library": [],
        "hand": [],
        "battlefield": [],
        "graveyard": [],
        "exile": [],
        "command": [],
        "stack": [],
    }
    p.stats = {}
    return p


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=f"ev-{self._event_seq}",
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player="p1",
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_env(turn_sequence: int = 3) -> _FakeSink:
    db = CardDatabase(resolve_pinned_card_db())
    p1 = _make_player("p1")
    p2 = _make_player("p2")
    state = GameState(
        game_id="test-p2-sb-268",
        config=GameConfig(seed=268),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return _FakeSink(state, db)


def _add_card(
    sink: _FakeSink,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str = "p1",
    controller: str = "p1",
    type_line: str = "",
) -> CardInstance:
    annotations = {"type_line": type_line} if type_line else {}
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    sink.state.cards[object_id] = card
    sink.state.players[controller if zone == "battlefield" else owner].zones[zone].append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    controller: str,
    source_object_id: str,
    effects: list[dict],
    context_extra: dict | None = None,
) -> StackItem:
    return _build_effect_stack_item(
        ref=ref, stack_id=stack_id, label=ref, kind="triggered_ability",
        controller=controller, source_object_id=source_object_id,
        card_object_id=None, effects=effects, extra_context=context_extra,
    )


class TestP2SB268(unittest.TestCase):
    def test_wire_spec_matches_db_and_registry_p2_sb_268(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        db = CardDatabase(resolve_pinned_card_db())
        g_rec = db.by_oracle_id(GLORFINDEL_ORACLE_ID)
        b_rec = db.by_oracle_id(GORBAG_ORACLE_ID)
        self.assertIsNotNone(g_rec)
        self.assertIsNotNone(b_rec)
        self.assertEqual(g_rec.name, GLORFINDEL_NAME)
        self.assertEqual(b_rec.name, GORBAG_NAME)

        # Glorfindel has no reminder text; exact_material matches DB verbatim.
        g_node = spec["handlers"][0]["nodes"][0]
        self.assertEqual(g_node["match"]["exact_material"], g_rec.oracle_text)
        self.assertIn(GLORFINDEL_CAPABILITY, g_node["capability_deps"])

        # Gorbag has reminder text stripped cleanly.
        b_node = spec["handlers"][1]["nodes"][0]
        expected_gorbag = (
            "Whenever a Goblin or Orc you control deals combat damage to a player, "
            "you may sacrifice it. When you do, choose one \u2014\n"
            "\u2022 Draw a card.\n"
            "\u2022 Create a Treasure token."
        )
        self.assertEqual(b_node["match"]["exact_material"], expected_gorbag)
        self.assertTrue(b_rec.oracle_text.startswith(expected_gorbag))
        self.assertIn(GORBAG_CAPABILITY, b_node["capability_deps"])

        registry = default_semantic_choice_registry()
        for op in (GLORFINDEL_OP, GORBAG_OP, GORBAG_MODE_OP):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        self.assertIn(GlorfindelDauntlessRescuerIntent, CREATION_INTENT_TYPES)
        self.assertIn(GorbagOfMinasMorgulIntent, CREATION_INTENT_TYPES)

    def test_glorfindel_must_be_blocked_and_pump_p2_sb_268(self) -> None:
        sink = _make_env(turn_sequence=4)
        glorfindel = _add_card(
            sink,
            object_id="obj-g",
            ref="perm:g",
            oracle_id=GLORFINDEL_ORACLE_ID,
            printed_name=GLORFINDEL_NAME,
            zone="battlefield",
        )
        raw_effect = {"op": GLORFINDEL_OP, "player": "$controller"}
        item = _make_stack_item(
            stack_id="stk-1",
            ref="stack:1",
            controller="p1",
            source_object_id="obj-g",
            effects=[raw_effect],
        )
        bound = bind_p2_b6_28_effect(sink, item, raw_effect)
        self.assertIsNotNone(bound)

        handler = default_semantic_choice_registry().handler_for_operation(GLORFINDEL_OP)
        prep = handler.prepare(sink, item, bound, instruction_pointer=0)
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            prep.request.choice.legal_values,
            (GLORFINDEL_MODE_MUST_BE_BLOCKED, GLORFINDEL_MODE_CANT_BE_BLOCKED_BY_MORE_THAN_ONE),
        )

        comp = handler.complete(sink, item, prep.continuation_effect, GLORFINDEL_MODE_MUST_BE_BLOCKED)
        self.assertEqual(len(comp.intents), 1)
        actor, refs = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(refs, ("perm:g",))

        self.assertEqual(glorfindel_pt_bonus(sink, glorfindel), (1, 1))
        self.assertTrue(glorfindel_must_be_blocked(sink, glorfindel))
        self.assertFalse(glorfindel_cant_be_blocked_by_more_than_one(sink, glorfindel))

        # Advancing the turn expires until-end-of-turn bonuses and flags.
        sink.state.turn_sequence = 5
        self.assertEqual(glorfindel_pt_bonus(sink, glorfindel), (0, 0))
        self.assertFalse(glorfindel_must_be_blocked(sink, glorfindel))

    def test_glorfindel_cant_be_blocked_by_more_than_one_stacks_pump_p2_sb_268(self) -> None:
        sink = _make_env(turn_sequence=2)
        glorfindel = _add_card(
            sink,
            object_id="obj-g",
            ref="perm:g",
            oracle_id=GLORFINDEL_ORACLE_ID,
            printed_name=GLORFINDEL_NAME,
            zone="battlefield",
        )
        handler = default_semantic_choice_registry().handler_for_operation(GLORFINDEL_OP)
        for idx, mode in enumerate(
            (GLORFINDEL_MODE_MUST_BE_BLOCKED, GLORFINDEL_MODE_CANT_BE_BLOCKED_BY_MORE_THAN_ONE),
            start=1,
        ):
            item = _make_stack_item(
                stack_id=f"stk-{idx}",
                ref=f"stack:{idx}",
                controller="p1",
                source_object_id="obj-g",
                effects=[{"op": GLORFINDEL_OP}],
            )
            bound = bind_p2_b6_28_effect(sink, item, {"op": GLORFINDEL_OP})
            prep = handler.prepare(sink, item, bound, instruction_pointer=0)
            comp = handler.complete(sink, item, prep.continuation_effect, {"mode": mode})
            execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(glorfindel_pt_bonus(sink, glorfindel), (2, 2))
        self.assertTrue(glorfindel_must_be_blocked(sink, glorfindel))
        self.assertTrue(glorfindel_cant_be_blocked_by_more_than_one(sink, glorfindel))

    def test_glorfindel_invalid_mode_and_left_battlefield_p2_sb_268(self) -> None:
        sink = _make_env(turn_sequence=1)
        _add_card(
            sink,
            object_id="obj-g",
            ref="perm:g",
            oracle_id=GLORFINDEL_ORACLE_ID,
            printed_name=GLORFINDEL_NAME,
            zone="graveyard",
        )
        handler = default_semantic_choice_registry().handler_for_operation(GLORFINDEL_OP)
        item = _make_stack_item(
            stack_id="stk-1",
            ref="stack:1",
            controller="p1",
            source_object_id="obj-g",
            effects=[{"op": GLORFINDEL_OP}],
        )
        bound = bind_p2_b6_28_effect(sink, item, {"op": GLORFINDEL_OP})
        prep = handler.prepare(sink, item, bound, instruction_pointer=0)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, "bogus")

        comp = handler.complete(sink, item, prep.continuation_effect, GLORFINDEL_MODE_MUST_BE_BLOCKED)
        actor, refs = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(refs, ())
        self.assertFalse(sink.state.events[-1].details["applied"])

    def test_gorbag_sacrifice_draw_p2_sb_268(self) -> None:
        sink = _make_env(turn_sequence=3)
        _add_card(
            sink,
            object_id="obj-gorbag",
            ref="perm:gorbag",
            oracle_id=GORBAG_ORACLE_ID,
            printed_name=GORBAG_NAME,
            zone="battlefield",
        )
        goblin = _add_card(
            sink,
            object_id="obj-goblin",
            ref="perm:goblin",
            oracle_id=GOBLIN_ORACLE_ID,
            printed_name="Moria Goblin",
            zone="battlefield",
            type_line="Creature \u2014 Goblin Warrior",
        )
        drawn = _add_card(
            sink,
            object_id="obj-lib-1",
            ref="lib:1",
            oracle_id=FILLER_ORACLE_ID,
            printed_name="Drawn Card",
            zone="library",
        )
        item = _make_stack_item(
            stack_id="stk-g1",
            ref="stack:g1",
            controller="p1",
            source_object_id="obj-gorbag",
            effects=[{"op": GORBAG_OP}],
            context_extra={"subject_ref": "perm:goblin"},
        )
        bound = bind_p2_b6_28_effect(sink, item, {"op": GORBAG_OP})
        registry = default_semantic_choice_registry()
        sac_handler = registry.handler_for_operation(GORBAG_OP)
        mode_handler = registry.handler_for_operation(GORBAG_MODE_OP)

        prep = sac_handler.prepare(sink, item, bound, instruction_pointer=0)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (GORBAG_OPTION_SACRIFICE, GORBAG_OPTION_DECLINE))

        comp = sac_handler.complete(sink, item, prep.continuation_effect, GORBAG_OPTION_SACRIFICE)
        self.assertEqual(len(comp.intents), 0)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], GORBAG_MODE_OP)

        mode_prep = mode_handler.prepare(sink, item, comp.prepend_effects[0], instruction_pointer=0)
        self.assertEqual(mode_prep.request.choice.legal_values, (GORBAG_MODE_DRAW, GORBAG_MODE_TREASURE))
        mode_comp = mode_handler.complete(sink, item, mode_prep.continuation_effect, GORBAG_MODE_DRAW)
        actor, refs = execute_creation_intent(sink, mode_comp.intents[0])

        self.assertEqual(actor, "p1")
        self.assertEqual(refs, ("lib:1",))
        self.assertEqual(goblin.zone, "graveyard")
        self.assertEqual(drawn.zone, "hand")
        self.assertIn("obj-goblin", sink.state.players["p1"].zones["graveyard"])
        self.assertIn("obj-lib-1", sink.state.players["p1"].zones["hand"])

    def test_gorbag_sacrifice_treasure_p2_sb_268(self) -> None:
        sink = _make_env(turn_sequence=3)
        gorbag = _add_card(
            sink,
            object_id="obj-gorbag",
            ref="perm:gorbag",
            oracle_id=GORBAG_ORACLE_ID,
            printed_name=GORBAG_NAME,
            zone="battlefield",
        )
        item = _make_stack_item(
            stack_id="stk-g2",
            ref="stack:g2",
            controller="p1",
            source_object_id="obj-gorbag",
            effects=[{"op": GORBAG_OP}],
            context_extra={"attacker_ref": "perm:gorbag"},
        )
        bound = bind_p2_b6_28_effect(sink, item, {"op": GORBAG_OP})
        registry = default_semantic_choice_registry()
        sac_handler = registry.handler_for_operation(GORBAG_OP)
        mode_handler = registry.handler_for_operation(GORBAG_MODE_OP)

        prep = sac_handler.prepare(sink, item, bound, instruction_pointer=0)
        comp = sac_handler.complete(sink, item, prep.continuation_effect, GORBAG_OPTION_SACRIFICE)
        mode_prep = mode_handler.prepare(sink, item, comp.prepend_effects[0], instruction_pointer=0)
        mode_comp = mode_handler.complete(sink, item, mode_prep.continuation_effect, GORBAG_MODE_TREASURE)
        actor, refs = execute_creation_intent(sink, mode_comp.intents[0])

        self.assertEqual(actor, "p1")
        self.assertEqual(len(refs), 1)
        self.assertEqual(gorbag.zone, "graveyard")
        treasure = next(c for c in sink.state.cards.values() if c.ref == refs[0])
        self.assertTrue(treasure.is_token)
        self.assertEqual(treasure.printed_name, "Treasure")
        self.assertEqual(treasure.zone, "battlefield")
        self.assertEqual(treasure.controller, "p1")

    def test_gorbag_decline_and_non_goblin_orc_autocontinue_p2_sb_268(self) -> None:
        sink = _make_env(turn_sequence=3)
        _add_card(
            sink,
            object_id="obj-gorbag",
            ref="perm:gorbag",
            oracle_id=GORBAG_ORACLE_ID,
            printed_name=GORBAG_NAME,
            zone="battlefield",
        )
        goblin = _add_card(
            sink,
            object_id="obj-goblin",
            ref="perm:goblin",
            oracle_id=GOBLIN_ORACLE_ID,
            printed_name="Moria Goblin",
            zone="battlefield",
            type_line="Creature \u2014 Goblin",
        )
        elf = _add_card(
            sink,
            object_id="obj-elf",
            ref="perm:elf",
            oracle_id=ELF_ORACLE_ID,
            printed_name="Lothlorien Elf",
            zone="battlefield",
            type_line="Creature \u2014 Elf",
        )
        sac_handler = default_semantic_choice_registry().handler_for_operation(GORBAG_OP)

        # Declining leaves Goblin on battlefield and creates no reward.
        item_dec = _make_stack_item(
            stack_id="stk-d",
            ref="stack:d",
            controller="p1",
            source_object_id="obj-gorbag",
            effects=[{"op": GORBAG_OP}],
            context_extra={"subject_ref": "perm:goblin"},
        )
        bound_dec = bind_p2_b6_28_effect(sink, item_dec, {"op": GORBAG_OP})
        prep_dec = sac_handler.prepare(sink, item_dec, bound_dec, instruction_pointer=0)
        comp_dec = sac_handler.complete(sink, item_dec, prep_dec.continuation_effect, GORBAG_OPTION_DECLINE)
        actor, refs = execute_creation_intent(sink, comp_dec.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(refs, ())
        self.assertEqual(goblin.zone, "battlefield")

        # Non-Goblin / non-Orc auto-continues without prompting.
        item_elf = _make_stack_item(
            stack_id="stk-e",
            ref="stack:e",
            controller="p1",
            source_object_id="obj-gorbag",
            effects=[{"op": GORBAG_OP}],
            context_extra={"subject_ref": "perm:elf"},
        )
        bound_elf = bind_p2_b6_28_effect(sink, item_elf, {"op": GORBAG_OP})
        prep_elf = sac_handler.prepare(sink, item_elf, bound_elf, instruction_pointer=0)
        self.assertIsNone(prep_elf.request)
        self.assertIsNotNone(prep_elf.auto_continue)
        self.assertEqual(elf.zone, "battlefield")

    def test_gorbag_fragment_schema_p2_sb_268(self) -> None:
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["schema_version"], 1)
        self.assertEqual(frag["batch_id"], "p2-sb-268")
        self.assertEqual(frag["wire_spec"], "quorune/compiler/p2_wire_specs/p2_b6_28.json")
        self.assertNotIn("test_modules", frag)
        self.assertEqual(len(frag["cards"]), 2)
        oracle_ids = {c["oracle_id"] for c in frag["cards"]}
        self.assertEqual(oracle_ids, {GLORFINDEL_ORACLE_ID, GORBAG_ORACLE_ID})


if __name__ == "__main__":
    unittest.main()
