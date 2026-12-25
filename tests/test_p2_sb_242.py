"""Stage B tests for P2 Batch 6 ``p2-sb-242`` (``p2-b6-02``):
- Recruitment Officer (97dfc025-afc2-42d8-a20a-f29d60754a2e)
- Bleed Dry (6c3faf4f-83c1-4098-98b8-bae15d59b0de)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.bounce_exile_03_runtime import (
    BLEED_DRY_DELTA,
    BLEED_DRY_OP,
    BLEED_DRY_ORACLE_ID,
    BLEED_DRY_PUMP_ANNOTATION,
    BLEED_DRY_STATS_KEY,
    P2_B6_02_INTENT_TYPES,
    RECRUITMENT_OFFICER_OP,
    RECRUITMENT_OFFICER_ORACLE_ID,
    RECRUITMENT_OPTION_DECLINE,
    apply_bleed_dry_death_replacement,
    bind_p2_b6_02_effect,
    should_exile_instead_of_dying,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_02.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_242.json"


class _DummyHost:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=0,
                turn_sequence=self.state.turn_sequence,
                active_player="p1",
                phase="main",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(*, seed: int = 42, turn_sequence: int = 1) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test-p2-sb-242",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str = "p1",
    controller: str | None = None,
    type_line: str = "",
    mana_value: float | None = None,
) -> CardInstance:
    ann: dict = {}
    if type_line:
        ann["type_line"] = type_line
    if mana_value is not None:
        ann["mana_value"] = mana_value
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
    state.cards[object_id] = card
    state.players[card.controller if zone == "battlefield" else owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(ref: str, controller: str, op: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=op,
        controller=controller,
        source_object_id=ref,
        op=op,
        effect_fields={"controller": controller},
    )


class TestP2SB242(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_fragment_p2_sb_242(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        expected = {
            "Recruitment Officer": RECRUITMENT_OFFICER_ORACLE_ID,
            "Bleed Dry": BLEED_DRY_ORACLE_ID,
        }
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            name = handler["card_name"]
            rec = self.card_db.lookup(name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, expected[name])
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], rec.oracle_text)

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["schema_version"], 1)
            self.assertEqual(frag["batch_id"], "p2-sb-242")
            self.assertNotIn("test_modules", frag)
            self.assertEqual(
                {c["name"]: c["oracle_id"] for c in frag["cards"]},
                expected,
            )

    def test_registry_and_stack_binding_p2_sb_242(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIn(RECRUITMENT_OFFICER_OP, registry.operations)
        self.assertIn(BLEED_DRY_OP, registry.operations)
        for cls in P2_B6_02_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)

        state = _make_state()
        host = _DummyHost(state, self.card_db)
        item = _make_stack_item("obj_ro", "p1", RECRUITMENT_OFFICER_OP)
        bound = bind_p2_b6_02_effect(host, item, {"op": RECRUITMENT_OFFICER_OP})
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "obj_ro")

    def test_recruitment_officer_reveal_eligible_p2_sb_242(self) -> None:
        state = _make_state(seed=101, turn_sequence=2)
        host = _DummyHost(state, self.card_db)
        _add_card(
            state,
            object_id="ro_src",
            ref="ro_src",
            oracle_id=RECRUITMENT_OFFICER_ORACLE_ID,
            printed_name="Recruitment Officer",
            zone="battlefield",
            type_line="Creature — Human Soldier",
            mana_value=1.0,
        )
        # Top 4: eligible creature (MV 1), ineligible creature (MV 4), instant, land
        _add_card(
            state,
            object_id="lib_1",
            ref="lib_1",
            oracle_id=RECRUITMENT_OFFICER_ORACLE_ID,
            printed_name="Recruitment Officer",
            zone="library",
            type_line="Creature — Human Soldier",
            mana_value=1.0,
        )
        _add_card(
            state,
            object_id="lib_2",
            ref="lib_2",
            oracle_id=BLEED_DRY_ORACLE_ID,
            printed_name="Big Creature",
            zone="library",
            type_line="Creature — Beast",
            mana_value=4.0,
        )
        _add_card(
            state,
            object_id="lib_3",
            ref="lib_3",
            oracle_id=BLEED_DRY_ORACLE_ID,
            printed_name="Bleed Dry",
            zone="library",
            type_line="Instant",
            mana_value=4.0,
        )
        _add_card(
            state,
            object_id="lib_4",
            ref="lib_4",
            oracle_id=BLEED_DRY_ORACLE_ID,
            printed_name="Plains",
            zone="library",
            type_line="Basic Land — Plains",
            mana_value=0.0,
        )
        # 5th card stays on top after top 4 are moved
        _add_card(
            state,
            object_id="lib_5",
            ref="lib_5",
            oracle_id=BLEED_DRY_ORACLE_ID,
            printed_name="Stay On Top",
            zone="library",
            type_line="Instant",
            mana_value=2.0,
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RECRUITMENT_OFFICER_OP)
        item = _make_stack_item("ro_src", "p1", RECRUITMENT_OFFICER_OP)
        effect = {"op": RECRUITMENT_OFFICER_OP, "controller": "p1", "source_ref": "ro_src"}

        prep = handler.prepare(host, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, (RECRUITMENT_OPTION_DECLINE, "lib_1"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, effect, prep.request, "lib_2")

        comp = handler.complete(host, item, effect, prep.request, "lib_1")
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["put_into_hand"])
        self.assertEqual(details["revealed_ref"], "lib_1")
        self.assertEqual(details["bottomed_count"], 3)
        self.assertIn("lib_1", state.players["p1"].zones["hand"])
        self.assertEqual(state.cards["lib_1"].zone, "hand")
        self.assertEqual(state.players["p1"].zones["library"][0], "lib_5")
        self.assertEqual(set(state.players["p1"].zones["library"][1:]), {"lib_2", "lib_3", "lib_4"})

    def test_recruitment_officer_decline_and_empty_p2_sb_242(self) -> None:
        state_empty = _make_state(seed=7)
        host_empty = _DummyHost(state_empty, self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RECRUITMENT_OFFICER_OP)
        item = _make_stack_item("ro_src", "p1", RECRUITMENT_OFFICER_OP)
        effect = {"op": RECRUITMENT_OFFICER_OP, "controller": "p1", "source_ref": "ro_src"}
        prep_empty = handler.prepare(host_empty, item, effect)
        self.assertIsNone(prep_empty.request)
        self.assertIsInstance(prep_empty.auto_continue, AutoContinue)

        # Deterministic bottom ordering when declining
        orders = []
        for _ in range(2):
            st = _make_state(seed=99, turn_sequence=3)
            hst = _DummyHost(st, self.card_db)
            for idx in range(1, 5):
                _add_card(
                    st,
                    object_id=f"c{idx}",
                    ref=f"c{idx}",
                    oracle_id=RECRUITMENT_OFFICER_ORACLE_ID,
                    printed_name="Recruitment Officer",
                    zone="library",
                    type_line="Creature — Human Soldier",
                    mana_value=1.0,
                )
            _add_card(
                st,
                object_id="top5",
                ref="top5",
                oracle_id=BLEED_DRY_ORACLE_ID,
                printed_name="Stay",
                zone="library",
                type_line="Instant",
                mana_value=2.0,
            )
            prep = handler.prepare(hst, item, effect)
            comp = handler.complete(hst, item, effect, prep.request, RECRUITMENT_OPTION_DECLINE)
            _, details = execute_creation_intent(hst, comp.intents[0])
            self.assertFalse(details["put_into_hand"])
            self.assertEqual(details["bottomed_count"], 4)
            orders.append(list(st.players["p1"].zones["library"]))
        self.assertEqual(orders[0], orders[1])
        self.assertEqual(orders[0][0], "top5")

    def test_bleed_dry_pump_and_exile_replacement_p2_sb_242(self) -> None:
        state = _make_state(seed=55, turn_sequence=4)
        host = _DummyHost(state, self.card_db)
        victim = _add_card(
            state,
            object_id="vic_1",
            ref="vic_1",
            oracle_id=RECRUITMENT_OFFICER_ORACLE_ID,
            printed_name="Recruitment Officer",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Human Soldier",
            mana_value=1.0,
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BLEED_DRY_OP)
        item = _make_stack_item("bd_src", "p1", BLEED_DRY_OP)
        effect = {"op": BLEED_DRY_OP, "controller": "p1", "source_ref": "bd_src"}

        prep = handler.prepare(host, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        self.assertEqual(prep.request.choice.legal_refs, ("vic_1",))

        comp = handler.complete(host, item, effect, prep.request, "vic_1")
        actor, details = execute_creation_intent(host, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["applied"])
        self.assertEqual(details["power_delta"], BLEED_DRY_DELTA)
        self.assertEqual(details["toughness_delta"], BLEED_DRY_DELTA)

        pump_entries = victim.annotations[BLEED_DRY_PUMP_ANNOTATION]
        self.assertEqual(len(pump_entries), 1)
        self.assertEqual(pump_entries[0]["power_delta"], -13)
        self.assertEqual(pump_entries[0]["toughness_delta"], -13)
        self.assertEqual(pump_entries[0]["expires"], "end_of_turn")

        # CR 400.7 rider stored on PlayerState.stats
        self.assertTrue(state.players["p1"].stats.get(BLEED_DRY_STATS_KEY))
        self.assertIsNotNone(should_exile_instead_of_dying(host, victim))

        # Expires on next turn
        state.turn_sequence = 5
        self.assertIsNone(should_exile_instead_of_dying(host, victim))
        state.turn_sequence = 4

        # Death replacement exiles and consumes rider
        self.assertTrue(apply_bleed_dry_death_replacement(host, victim))
        self.assertEqual(victim.zone, "exile")
        self.assertIn("vic_1", state.players["p2"].zones["exile"])
        self.assertIsNone(should_exile_instead_of_dying(host, victim))

    def test_bleed_dry_illegal_and_fizzle_p2_sb_242(self) -> None:
        state = _make_state(seed=12, turn_sequence=1)
        host = _DummyHost(state, self.card_db)
        _add_card(
            state,
            object_id="land_1",
            ref="land_1",
            oracle_id=BLEED_DRY_ORACLE_ID,
            printed_name="Swamp",
            zone="battlefield",
            type_line="Basic Land — Swamp",
            mana_value=0.0,
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BLEED_DRY_OP)
        item = _make_stack_item("bd_src", "p1", BLEED_DRY_OP)
        effect = {"op": BLEED_DRY_OP, "controller": "p1", "source_ref": "bd_src"}

        prep_none = handler.prepare(host, item, effect)
        self.assertIsNone(prep_none.request)
        self.assertIsInstance(prep_none.auto_continue, AutoContinue)

        victim = _add_card(
            state,
            object_id="vic_2",
            ref="vic_2",
            oracle_id=RECRUITMENT_OFFICER_ORACLE_ID,
            printed_name="Recruitment Officer",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Human Soldier",
            mana_value=1.0,
        )
        prep = handler.prepare(host, item, effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, effect, prep.request, "land_1")

        comp = handler.complete(host, item, effect, prep.request, "vic_2")
        # Simulate target leaving battlefield before resolution
        victim.zone = "graveyard"
        _, details = execute_creation_intent(host, comp.intents[0])
        self.assertFalse(details["applied"])
        self.assertTrue(details["fizzled"])


if __name__ == "__main__":
    unittest.main()
