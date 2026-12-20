"""Unit tests for P2 Stage B batch ``p2-sb-205`` (``p2-b5-25``).

Cards covered:
1. Vision of Love (``70c96b50-ac2b-493d-bd15-fc66eb767111``)
2. Widow's Bite (``39f2a632-30d2-4b35-9e7f-fef27713a4f7``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnHistory,
)
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_05_runtime import (
    P2_B5_25_INTENT_TYPES,
    P2_B5_25_OPS,
    VISION_OF_LOVE_DISCARD_OP,
    VISION_OF_LOVE_NAME,
    VISION_OF_LOVE_OP,
    VISION_OF_LOVE_ORACLE_ID,
    VISION_OF_LOVE_SACRIFICE_OP,
    VISION_OPTION_DECLINE,
    VISION_OPTION_DISCARD_CARD,
    VISION_OPTION_SACRIFICE_ARTIFACT,
    WIDOWS_BITE_DEATHTOUCH_ANNOTATION,
    WIDOWS_BITE_DEATHTOUCH_OP,
    WIDOWS_BITE_KEYWORD_OP,
    WIDOWS_BITE_MINUS_TWO_ANNOTATION,
    WIDOWS_BITE_MINUS_TWO_OP,
    WIDOWS_BITE_NAME,
    WIDOWS_BITE_OP,
    WIDOWS_BITE_ORACLE_ID,
    WIDOWS_BITE_STATS_KEY,
    WIDOWS_BITE_THRESHOLD,
    WIDOWS_MODE_DEATHTOUCH,
    WIDOWS_MODE_MINUS_TWO,
    VisionOfLoveDiscardCardIntent,
    VisionOfLoveSacrificeArtifactIntent,
    WidowsBiteDeathtouchIntent,
    WidowsBiteMinusTwoIntent,
    bind_p2_b5_25_effect,
    build_teamwork_declaration,
    validate_teamwork_payment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_25.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=0,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2"), *, turn_seq: int = 1) -> GameState:
    players = {}
    for seat in seats:
        p = PlayerState(seat=seat, name=seat, in_game=True)
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        players[seat] = p
    return GameState(
        game_id="test-p2-sb-205",
        config=GameConfig(seed=1),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
        turn_sequence=turn_seq,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    effects: list[dict],
    extra_context: dict | None = None,
) -> StackItem:
    ctx: dict = {"effects": effects}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb205(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_205(self) -> None:
        data = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        names = [h["card_name"] for h in data["handlers"]]
        self.assertEqual(names, [VISION_OF_LOVE_NAME, WIDOWS_BITE_NAME])
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in P2_B5_25_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_25_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_oracle_ids_match_db_p2_sb_205(self) -> None:
        vol = self.db.lookup(VISION_OF_LOVE_NAME)
        wb = self.db.lookup(WIDOWS_BITE_NAME)
        self.assertEqual(vol.oracle_id, VISION_OF_LOVE_ORACLE_ID)
        self.assertEqual(wb.oracle_id, WIDOWS_BITE_ORACLE_ID)

    def test_vision_of_love_decline_p2_sb_205(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="100",
            ref="vol_ref",
            oracle_id=VISION_OF_LOVE_ORACLE_ID,
            name=VISION_OF_LOVE_NAME,
            zone="stack",
            owner="p1",
        )
        _add_card(
            state,
            object_id="101",
            ref="sol_ring_ref",
            oracle_id=self.db.lookup("Sol Ring").oracle_id,
            name="Sol Ring",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="102",
            ref="lib_1",
            oracle_id=self.db.lookup("Mountain").oracle_id,
            name="Mountain",
            zone="library",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="1",
            ref="stack_vol",
            label=VISION_OF_LOVE_NAME,
            controller="p1",
            source_object_id=src.object_id,
            effects=[{"op": VISION_OF_LOVE_OP, "p2_b5_25_version": 1}],
        )
        bound = bind_p2_b5_25_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        handler = default_semantic_choice_registry().handler_for_operation(VISION_OF_LOVE_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertIn(VISION_OPTION_DECLINE, prep.request.choice.legal_values)
        self.assertIn(VISION_OPTION_SACRIFICE_ARTIFACT, prep.request.choice.legal_values)
        comp = handler.complete(bound, {"option": VISION_OPTION_DECLINE}, sink)
        self.assertEqual(comp.intents, ())
        self.assertEqual(comp.prepend_effects, ())
        self.assertEqual(len(state.players["p1"].zones["library"]), 1)

    def test_vision_of_love_sacrifice_artifact_draws_two_p2_sb_205(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="200",
            ref="vol_ref",
            oracle_id=VISION_OF_LOVE_ORACLE_ID,
            name=VISION_OF_LOVE_NAME,
            zone="stack",
            owner="p1",
        )
        art = _add_card(
            state,
            object_id="201",
            ref="sol_ring_ref",
            oracle_id=self.db.lookup("Sol Ring").oracle_id,
            name="Sol Ring",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="202",
            ref="lib_1",
            oracle_id=self.db.lookup("Mountain").oracle_id,
            name="Mountain",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="203",
            ref="lib_2",
            oracle_id=self.db.lookup("Mountain").oracle_id,
            name="Mountain",
            zone="library",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="1",
            ref="stack_vol",
            label=VISION_OF_LOVE_NAME,
            controller="p1",
            source_object_id=src.object_id,
            effects=[{"op": VISION_OF_LOVE_OP, "p2_b5_25_version": 1}],
        )
        bound = bind_p2_b5_25_effect(sink, item, item.context["effects"][0])
        registry = default_semantic_choice_registry()
        h_main = registry.handler_for_operation(VISION_OF_LOVE_OP)
        comp = h_main.complete(bound, {"option": VISION_OPTION_SACRIFICE_ARTIFACT}, sink)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], VISION_OF_LOVE_SACRIFICE_OP)

        h_sac = registry.handler_for_operation(VISION_OF_LOVE_SACRIFICE_OP)
        sac_prep = h_sac.prepare(comp.prepend_effects[0], sink)
        self.assertIsNotNone(sac_prep.request)
        self.assertEqual(sac_prep.request.choice.legal_refs, (art.ref,))
        sac_comp = h_sac.complete(comp.prepend_effects[0], {"artifact_ref": art.ref}, sink)
        self.assertEqual(len(sac_comp.intents), 1)
        self.assertIsInstance(sac_comp.intents[0], VisionOfLoveSacrificeArtifactIntent)

        _actor, details = execute_creation_intent(sink, sac_comp.intents[0])
        self.assertTrue(details["paid"])
        self.assertEqual(art.zone, "graveyard")
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(len(state.players["p1"].zones["library"]), 0)

    def test_vision_of_love_discard_card_draws_two_p2_sb_205(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="300",
            ref="vol_ref",
            oracle_id=VISION_OF_LOVE_ORACLE_ID,
            name=VISION_OF_LOVE_NAME,
            zone="stack",
            owner="p1",
        )
        hand_card = _add_card(
            state,
            object_id="301",
            ref="hand_mtn",
            oracle_id=self.db.lookup("Mountain").oracle_id,
            name="Mountain",
            zone="hand",
            owner="p1",
        )
        _add_card(
            state,
            object_id="302",
            ref="lib_1",
            oracle_id=self.db.lookup("Mountain").oracle_id,
            name="Mountain",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="303",
            ref="lib_2",
            oracle_id=self.db.lookup("Mountain").oracle_id,
            name="Mountain",
            zone="library",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="1",
            ref="stack_vol",
            label=VISION_OF_LOVE_NAME,
            controller="p1",
            source_object_id=src.object_id,
            effects=[{"op": VISION_OF_LOVE_OP, "p2_b5_25_version": 1}],
        )
        bound = bind_p2_b5_25_effect(sink, item, item.context["effects"][0])
        registry = default_semantic_choice_registry()
        h_main = registry.handler_for_operation(VISION_OF_LOVE_OP)
        comp = h_main.complete(bound, {"option": VISION_OPTION_DISCARD_CARD}, sink)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], VISION_OF_LOVE_DISCARD_OP)

        h_dis = registry.handler_for_operation(VISION_OF_LOVE_DISCARD_OP)
        dis_comp = h_dis.complete(comp.prepend_effects[0], {"card_ref": hand_card.ref}, sink)
        self.assertEqual(len(dis_comp.intents), 1)
        self.assertIsInstance(dis_comp.intents[0], VisionOfLoveDiscardCardIntent)

        _actor, details = execute_creation_intent(sink, dis_comp.intents[0])
        self.assertTrue(details["paid"])
        self.assertEqual(hand_card.zone, "graveyard")
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(len(state.players["p1"].zones["library"]), 0)

    def test_vision_of_love_auto_continue_when_empty_p2_sb_205(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="350",
            ref="vol_ref",
            oracle_id=VISION_OF_LOVE_ORACLE_ID,
            name=VISION_OF_LOVE_NAME,
            zone="stack",
            owner="p1",
        )
        item = _make_stack_item(
            stack_id="1",
            ref="stack_vol",
            label=VISION_OF_LOVE_NAME,
            controller="p1",
            source_object_id=src.object_id,
            effects=[{"op": VISION_OF_LOVE_OP, "p2_b5_25_version": 1}],
        )
        bound = bind_p2_b5_25_effect(sink, item, item.context["effects"][0])
        h_main = default_semantic_choice_registry().handler_for_operation(VISION_OF_LOVE_OP)
        prep = h_main.prepare(bound, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_widows_bite_single_mode_no_teamwork_p2_sb_205(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="400",
            ref="wb_ref",
            oracle_id=WIDOWS_BITE_ORACLE_ID,
            name=WIDOWS_BITE_NAME,
            zone="stack",
            owner="p1",
        )
        target = _add_card(
            state,
            object_id="401",
            ref="bears_ref",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        item = _make_stack_item(
            stack_id="1",
            ref="stack_wb",
            label=WIDOWS_BITE_NAME,
            controller="p1",
            source_object_id=src.object_id,
            effects=[{"op": WIDOWS_BITE_OP, "p2_b5_25_version": 1, "threshold": WIDOWS_BITE_THRESHOLD}],
        )
        bound = bind_p2_b5_25_effect(sink, item, item.context["effects"][0])
        registry = default_semantic_choice_registry()
        h_kw = registry.handler_for_operation(WIDOWS_BITE_KEYWORD_OP)
        kw_prep = h_kw.prepare({"op": WIDOWS_BITE_KEYWORD_OP, "p2_b5_25_version": 1}, sink)
        self.assertIsNotNone(kw_prep.auto_continue)

        h_modal = registry.handler_for_operation(WIDOWS_BITE_OP)
        prep = h_modal.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (WIDOWS_MODE_DEATHTOUCH, WIDOWS_MODE_MINUS_TWO))

        comp = h_modal.complete(bound, {"mode": WIDOWS_MODE_MINUS_TWO}, sink)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], WIDOWS_BITE_MINUS_TWO_OP)

        h_m2 = registry.handler_for_operation(WIDOWS_BITE_MINUS_TWO_OP)
        m2_comp = h_m2.complete(comp.prepend_effects[0], {"target_ref": target.ref}, sink)
        self.assertEqual(len(m2_comp.intents), 1)
        self.assertIsInstance(m2_comp.intents[0], WidowsBiteMinusTwoIntent)

        _actor, details = execute_creation_intent(sink, m2_comp.intents[0])
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["power_delta"], -2)
        self.assertEqual(details["toughness_delta"], -2)
        self.assertEqual(details["kind"], WIDOWS_BITE_MINUS_TWO_ANNOTATION)
        self.assertEqual(len(state.players["p1"].stats[WIDOWS_BITE_STATS_KEY]), 1)

    def test_widows_bite_teamwork_choose_both_p2_sb_205(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        src = _add_card(
            state,
            object_id="500",
            ref="wb_ref",
            oracle_id=WIDOWS_BITE_ORACLE_ID,
            name=WIDOWS_BITE_NAME,
            zone="stack",
            owner="p1",
        )
        helper_a = _add_card(
            state,
            object_id="501",
            ref="bears_a",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        helper_b = _add_card(
            state,
            object_id="502",
            ref="bears_b",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        enemy = _add_card(
            state,
            object_id="503",
            ref="enemy_ref",
            oracle_id=self.db.lookup("Grizzly Bears").oracle_id,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        decl = build_teamwork_declaration(sink, "p1", WIDOWS_BITE_THRESHOLD, (helper_a.ref, helper_b.ref))
        self.assertIsInstance(decl, TeamworkDeclaration)
        self.assertTrue(decl.declared)
        validated = validate_teamwork_payment(sink, "p1", src, decl)
        self.assertEqual(len(validated), 2)

        item = _make_stack_item(
            stack_id="1",
            ref="stack_wb",
            label=WIDOWS_BITE_NAME,
            controller="p1",
            source_object_id=src.object_id,
            effects=[{"op": WIDOWS_BITE_OP, "p2_b5_25_version": 1, "threshold": WIDOWS_BITE_THRESHOLD}],
            extra_context={"teamwork_declaration": decl, "teamwork_already_paid": False},
        )
        bound = bind_p2_b5_25_effect(sink, item, item.context["effects"][0])
        self.assertTrue(bound["used_teamwork"])

        registry = default_semantic_choice_registry()
        h_modal = registry.handler_for_operation(WIDOWS_BITE_OP)
        prep = h_modal.prepare(bound, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 2)
        dt_eff, m2_eff = prep.auto_continue.prepend_effects
        self.assertEqual(dt_eff["op"], WIDOWS_BITE_DEATHTOUCH_OP)
        self.assertEqual(m2_eff["op"], WIDOWS_BITE_MINUS_TWO_OP)
        self.assertFalse(dt_eff["teamwork_already_paid"])
        self.assertTrue(m2_eff["teamwork_already_paid"])

        h_dt = registry.handler_for_operation(WIDOWS_BITE_DEATHTOUCH_OP)
        dt_comp = h_dt.complete(dt_eff, {"target_ref": helper_a.ref}, sink)
        self.assertIsInstance(dt_comp.intents[0], WidowsBiteDeathtouchIntent)
        _a1, d1 = execute_creation_intent(sink, dt_comp.intents[0])
        self.assertEqual(d1["kind"], WIDOWS_BITE_DEATHTOUCH_ANNOTATION)
        self.assertIn("deathtouch", d1["granted_keywords"])
        self.assertTrue(helper_a.tapped)
        self.assertTrue(helper_b.tapped)

        h_m2 = registry.handler_for_operation(WIDOWS_BITE_MINUS_TWO_OP)
        m2_comp = h_m2.complete(m2_eff, {"target_ref": enemy.ref}, sink)
        self.assertIsInstance(m2_comp.intents[0], WidowsBiteMinusTwoIntent)
        _a2, d2 = execute_creation_intent(sink, m2_comp.intents[0])
        self.assertEqual(d2["kind"], WIDOWS_BITE_MINUS_TWO_ANNOTATION)
        self.assertEqual(d2["power_delta"], -2)
        self.assertEqual(len(state.players["p1"].stats[WIDOWS_BITE_STATS_KEY]), 2)

    def test_invalid_mode_raises_p2_sb_205(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        h_modal = default_semantic_choice_registry().handler_for_operation(WIDOWS_BITE_OP)
        with self.assertRaises(SemanticChoiceError):
            h_modal.complete(
                {"op": WIDOWS_BITE_OP, "p2_b5_25_version": 1, "_actor": "p1", "_source_ref": "wb"},
                {"mode": "bogus"},
                sink,
            )


if __name__ == "__main__":
    unittest.main()
