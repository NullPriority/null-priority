"""Unit tests for P2 Stage B batch ``p2-sb-322`` (``p2-b7-22``).

Covers:
1. Wildwood Tracker (attacks/blocks intervening-if non-Human creature pump)
2. Exhume (APNAP sequential graveyard creature choice & simultaneous reanimation)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_19_runtime import (
    EXHUME_CAPABILITY,
    EXHUME_EVENT,
    EXHUME_OP,
    EXHUME_STATS_KEY,
    WILDWOOD_TRACKER_CAPABILITY,
    WILDWOOD_TRACKER_EVENT,
    WILDWOOD_TRACKER_OP,
    WILDWOOD_TRACKER_STATS_KEY,
    ExhumeIntent,
    WildwoodTrackerPumpIntent,
    controls_another_non_human_creature,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

WILDWOOD_TRACKER_OID = "4ca31946-72ef-4c45-a7bb-494a99dc2982"
EXHUME_OID = "fbe61f74-1b3c-4e12-8758-7029872c9ff1"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_22.json"
)


class _FakeSink:
    def __init__(
        self,
        state: GameState,
        card_db: CardDatabase | None = None,
    ) -> None:
        self.state = state
        self.card_db = card_db
        self.logs: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))


def _make_state(
    *,
    turn_order: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in turn_order
    }
    state = GameState(
        game_id="test-p2-sb-322",
        config=GameConfig(),
        players=players,
        turn_order=list(turn_order),
        cards={},
        deck_names={seat: "test" for seat in turn_order},
        commander_oracle_ids={seat: [] for seat in turn_order},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    return state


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
) -> CardInstance:
    ctrl = owner if controller is None else controller
    annotations: dict = {}
    if type_line:
        annotations["type_line"] = type_line
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(
        zone, []
    ).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    op: str,
    controller: str,
    source_object_id: str,
    label: str,
    kind: str,
    context: dict | None = None,
) -> StackItem:
    return _build_effect_stack_item(
        ref=ref, stack_id="1", label=label, kind=kind, controller=controller,
        source_object_id=source_object_id, op=op,
        effect_fields={"p2_b7_22_version": 1, "player": "$controller"}, extra_context=context,
    )


class TestP2Sb322(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = resolve_pinned_card_db()
        cls.card_db = CardDatabase(cls.db_path)

    def test_wire_spec_matches_db_p2_sb_322(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertTrue(handler["require_all_specs_matched"])

        wt_rec = self.card_db.by_oracle_id(WILDWOOD_TRACKER_OID)
        ex_rec = self.card_db.by_oracle_id(EXHUME_OID)
        self.assertIsNotNone(wt_rec)
        self.assertIsNotNone(ex_rec)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            by_name["Wildwood Tracker"]["nodes"][0]["match"]["exact_material"],
            wt_rec.oracle_text,
        )
        self.assertEqual(
            by_name["Exhume"]["nodes"][0]["match"]["exact_material"],
            ex_rec.oracle_text,
        )

    def test_registry_and_stack_binding_p2_sb_322(self) -> None:
        registry = default_semantic_choice_registry()
        wt_handler = registry.handler_for_operation(WILDWOOD_TRACKER_OP)
        ex_handler = registry.handler_for_operation(EXHUME_OP)
        self.assertEqual(wt_handler.capability, WILDWOOD_TRACKER_CAPABILITY)
        self.assertEqual(ex_handler.capability, EXHUME_CAPABILITY)
        self.assertEqual(wt_handler.schema_version, 1)
        self.assertEqual(ex_handler.schema_version, 1)
        self.assertTrue(wt_handler.rule_references)
        self.assertTrue(ex_handler.rule_references)

        state = _make_state()
        host = SimpleNamespace(state=state, card_db=self.card_db)

        wt_item = _make_stack_item(
            ref="stk-wt",
            op=WILDWOOD_TRACKER_OP,
            controller="p1",
            source_object_id="obj-wt",
            label="Wildwood Tracker",
            kind="trigger",
            context={"condition_met": True},
        )
        _, wt_bound = _bind_original_occurrence_result(
            host, wt_item, wt_item.context["effects"][0]
        )
        self.assertEqual(wt_bound["controller"], "p1")
        self.assertEqual(wt_bound["source_ref"], "obj-wt")
        self.assertTrue(wt_bound["condition_met"])

        ex_item = _make_stack_item(
            ref="stk-ex",
            op=EXHUME_OP,
            controller="p1",
            source_object_id="obj-ex",
            label="Exhume",
            kind="spell",
        )
        _, ex_bound = _bind_original_occurrence_result(
            host, ex_item, ex_item.context["effects"][0]
        )
        self.assertEqual(ex_bound["controller"], "p1")
        self.assertEqual(ex_bound["source_ref"], "obj-ex")

    def test_wildwood_tracker_pumps_with_other_non_human_p2_sb_322(self) -> None:
        state = _make_state()
        wt = _add_card(
            state,
            object_id="1",
            ref="ref-wt",
            oracle_id=WILDWOOD_TRACKER_OID,
            printed_name="Wildwood Tracker",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="2",
            ref="ref-elf",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Llanowar Bear",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
        )
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(
            WILDWOOD_TRACKER_OP
        )
        item = _make_stack_item(
            ref="stk-wt-1",
            op=WILDWOOD_TRACKER_OP,
            controller="p1",
            source_object_id="ref-wt",
            label="Wildwood Tracker",
            kind="trigger",
        )
        prep = handler.prepare(
            sink,
            item,
            {"op": WILDWOOD_TRACKER_OP, "controller": "p1", "source_ref": "ref-wt"},
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, WildwoodTrackerPumpIntent)
        self.assertTrue(intent.condition_met)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["pumped"])
        self.assertEqual(details["power_delta"], 1)
        self.assertEqual(details["toughness_delta"], 1)
        self.assertEqual(len(wt.annotations["temp_pt_mods"]), 1)
        self.assertEqual(state.players["p1"].stats[WILDWOOD_TRACKER_STATS_KEY][0]["pumped"], True)
        self.assertEqual(sink.logs[-1][1], WILDWOOD_TRACKER_EVENT)

    def test_wildwood_tracker_does_not_count_self_human_or_opponent_p2_sb_322(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="1",
            ref="ref-wt",
            oracle_id=WILDWOOD_TRACKER_OID,
            printed_name="Wildwood Tracker",
            zone="battlefield",
            owner="p1",
        )
        # Human creature controlled by p1 should NOT satisfy non-Human.
        _add_card(
            state,
            object_id="2",
            ref="ref-human",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Village Guard",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Human Soldier",
        )
        # Non-Human creature controlled by opponent p2 should NOT satisfy.
        _add_card(
            state,
            object_id="3",
            ref="ref-opp-beast",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Runeclaw Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        sink = _FakeSink(state, self.card_db)
        self.assertFalse(controls_another_non_human_creature(sink, "p1", "ref-wt"))

        handler = default_semantic_choice_registry().handler_for_operation(
            WILDWOOD_TRACKER_OP
        )
        item = _make_stack_item(
            ref="stk-wt-2",
            op=WILDWOOD_TRACKER_OP,
            controller="p1",
            source_object_id="ref-wt",
            label="Wildwood Tracker",
            kind="trigger",
        )
        prep = handler.prepare(
            sink,
            item,
            {"op": WILDWOOD_TRACKER_OP, "controller": "p1", "source_ref": "ref-wt"},
        )
        self.assertIsNone(prep.request)
        self.assertFalse(prep.preparation_intents[0].condition_met)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(details["pumped"])
        self.assertEqual(details["reason"], "intervening_if_not_met")

    def test_wildwood_tracker_rechecks_intervening_if_on_resolution_p2_sb_322(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="1",
            ref="ref-wt",
            oracle_id=WILDWOOD_TRACKER_OID,
            printed_name="Wildwood Tracker",
            zone="battlefield",
            owner="p1",
        )
        sink = _FakeSink(state, self.card_db)
        # Pretend condition was True when triggered, but the other non-Human left before resolution.
        intent = WildwoodTrackerPumpIntent(
            controller="p1",
            source_ref="ref-wt",
            condition_met=True,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["pumped"])
        self.assertEqual(details["reason"], "intervening_if_not_met_on_resolution")

    def test_exhume_apnap_choice_and_simultaneous_reanimate_p2_sb_322(self) -> None:
        state = _make_state(turn_order=("p1", "p2"), active_player="p2")
        # p1 graveyard: one creature and one non-creature sorcery
        p1_cr = _add_card(
            state,
            object_id="10",
            ref="ref-p1-cr",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Bear",
        )
        p1_sorc = _add_card(
            state,
            object_id="11",
            ref="ref-p1-sorc",
            oracle_id=EXHUME_OID,
            printed_name="Exhume",
            zone="graveyard",
            owner="p1",
        )
        # p2 graveyard: two creatures
        p2_cr1 = _add_card(
            state,
            object_id="20",
            ref="ref-p2-cr1",
            oracle_id="00000000-0000-0000-0000-000000000020",
            printed_name="Hill Giant",
            zone="graveyard",
            owner="p2",
            type_line="Creature — Giant",
        )
        p2_cr2 = _add_card(
            state,
            object_id="21",
            ref="ref-p2-cr2",
            oracle_id="00000000-0000-0000-0000-000000000021",
            printed_name="Moss Viper",
            zone="graveyard",
            owner="p2",
            type_line="Creature — Snake",
        )

        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(EXHUME_OP)
        item = _make_stack_item(
            ref="stk-ex-1",
            op=EXHUME_OP,
            controller="p1",
            source_object_id="ref-ex",
            label="Exhume",
            kind="spell",
        )

        # Active player p2 chooses first (APNAP).
        prep1 = handler.prepare(
            sink,
            item,
            {"op": EXHUME_OP, "controller": "p1", "source_ref": "ref-ex"},
        )
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.public_context["chooser"], "p2")
        self.assertEqual(prep1.request.choice.legal_refs, ("ref-p2-cr1", "ref-p2-cr2"))

        # Illegal choice rejected.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                prep1.continuation_effect,
                prep1.request,
                {"creature_card_ref": "ref-p1-cr"},
            )

        comp1 = handler.complete(
            sink,
            item,
            prep1.continuation_effect,
            prep1.request,
            {"creature_card_ref": "ref-p2-cr2"},
        )
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Next seat p1 chooses second; non-creature sorcery is excluded from legal_refs.
        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["chooser"], "p1")
        self.assertEqual(prep2.request.choice.legal_refs, ("ref-p1-cr",))

        comp2 = handler.complete(
            sink,
            item,
            prep2.continuation_effect,
            prep2.request,
            {"creature_card_ref": "ref-p1-cr"},
        )
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, ExhumeIntent)
        self.assertEqual(
            intent.selections,
            (("p2", "ref-p2-cr2"), ("p1", "ref-p1-cr")),
        )

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["moved_count"], 2)
        self.assertEqual(p1_cr.zone, "battlefield")
        self.assertEqual(p1_cr.controller, "p1")
        self.assertEqual(p2_cr2.zone, "battlefield")
        self.assertEqual(p2_cr2.controller, "p2")
        self.assertEqual(p2_cr1.zone, "graveyard")
        self.assertEqual(p1_sorc.zone, "graveyard")
        self.assertEqual(sink.logs[-1][1], EXHUME_EVENT)
        self.assertEqual(state.players["p1"].stats[EXHUME_STATS_KEY][0]["moved_count"], 2)

    def test_exhume_auto_continues_when_no_creatures_in_graveyards_p2_sb_322(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="11",
            ref="ref-p1-sorc",
            oracle_id=EXHUME_OID,
            printed_name="Exhume",
            zone="graveyard",
            owner="p1",
        )
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(EXHUME_OP)
        item = _make_stack_item(
            ref="stk-ex-2",
            op=EXHUME_OP,
            controller="p1",
            source_object_id="ref-ex",
            label="Exhume",
            kind="spell",
        )
        prep = handler.prepare(
            sink,
            item,
            {"op": EXHUME_OP, "controller": "p1", "source_ref": "ref-ex"},
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(details["moved_count"], 0)
        self.assertEqual(details["reason"], "no_creature_cards_in_graveyards")


if __name__ == "__main__":
    unittest.main()
