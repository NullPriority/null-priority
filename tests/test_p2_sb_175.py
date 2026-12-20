"""Tests for P2 Stage B batch p2-sb-175 (bundle p2-b4-55):
- Sudden Demise (b34b5b3f-7f17-4292-814e-634408a5d7a5)
- Tempt with Immortality (06e1c0fa-767c-4204-972f-d98f770d85f3)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.damage_removal_03_choices import (
    SuddenDemiseChoiceHandler,
    TemptWithImmortalityChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_sudden_tempt_runtime import (
    COLOR_CHOICES,
    SUDDEN_DEMISE_OP,
    SUDDEN_DEMISE_ORACLE_ID,
    SUDDEN_DEMISE_RESOLVED_EVENT,
    SUDDEN_DEMISE_STATS_KEY,
    TEMPT_WITH_IMMORTALITY_OP,
    TEMPT_WITH_IMMORTALITY_OPPONENTS_RESOLVED_EVENT,
    TEMPT_WITH_IMMORTALITY_ORACLE_ID,
    TEMPT_WITH_IMMORTALITY_REANIMATED_EVENT,
    TEMPT_WITH_IMMORTALITY_STATS_KEY,
    P2_B4_55_INTENT_TYPES,
    P2_B4_55_OPS,
    SuddenDemiseIntent,
    TemptWithImmortalityFinalizeOpponentsIntent,
    TemptWithImmortalityReanimateIntent,
    bind_p2_b4_55_effect,
)


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    *,
    oracle_id: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "Creature — Bear",
    colors: tuple[str, ...] = (),
    marked_damage: int = 0,
    annotations: dict | None = None,
) -> CardInstance:
    anns = {"type_line": type_line, "colors": list(colors)}
    if annotations:
        anns.update(annotations)
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations=anns,
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )


def _make_state_and_sink(cards: list[CardInstance], turn_order: tuple[str, ...] = ("p1", "p2", "p3")):
    players: dict[str, PlayerState] = {}
    for seat in turn_order:
        p = PlayerState(seat=seat, name=seat, in_game=True)
        players[seat] = p
    cards_map: dict[str, CardInstance] = {}
    for card in cards:
        cards_map[card.object_id] = card
        owner_p = players.get(card.owner)
        if owner_p is not None and card.zone in owner_p.zones:
            owner_p.zones[card.zone].append(card.object_id)

    state = SimpleNamespace(
        cards=cards_map,
        players=players,
        turn_order=list(turn_order),
        turn_sequence=3,
        events=[],
        annotations=[],
    )

    class _Sink:
        def __init__(self, st):
            self.state = st
            self.actor = turn_order[0]

        def _log(self, actor, code, summary, details):
            self.state.events.append(
                {
                    "actor": actor,
                    "code": code,
                    "summary": summary,
                    "details": dict(details),
                }
            )

    return state, _Sink(state)


class TestP2Sb175(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_175(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_55.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])

        db = CardDatabase(resolve_pinned_card_db())
        sd_rec = db.lookup("Sudden Demise")
        tw_rec = db.lookup("Tempt with Immortality")
        self.assertEqual(sd_rec.oracle_id, SUDDEN_DEMISE_ORACLE_ID)
        self.assertEqual(tw_rec.oracle_id, TEMPT_WITH_IMMORTALITY_ORACLE_ID)
        self.assertEqual(
            data["handlers"][0]["nodes"][0]["match"]["exact_material"],
            sd_rec.oracle_text,
        )
        self.assertEqual(
            data["handlers"][1]["nodes"][0]["match"]["exact_material"],
            tw_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        for op in P2_B4_55_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B4_55_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_sudden_demise_interactive_and_multicolor_p2_sb_175(self) -> None:
        sd = _make_card(
            "1",
            "sd_ref",
            "Sudden Demise",
            oracle_id=SUDDEN_DEMISE_ORACLE_ID,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
            colors=("R",),
        )
        green_bear = _make_card(
            "2",
            "g_bear",
            "Green Bear",
            oracle_id="00000000-0000-0000-0000-000000000001",
            zone="battlefield",
            owner="p2",
            colors=("G",),
        )
        gw_knight = _make_card(
            "3",
            "gw_knight",
            "Green-White Knight",
            oracle_id="00000000-0000-0000-0000-000000000002",
            zone="battlefield",
            owner="p2",
            colors=("G", "W"),
        )
        blue_bird = _make_card(
            "4",
            "u_bird",
            "Blue Bird",
            oracle_id="00000000-0000-0000-0000-000000000003",
            zone="battlefield",
            owner="p3",
            colors=("U",),
        )
        colorless_golem = _make_card(
            "5",
            "n_golem",
            "Colorless Golem",
            oracle_id="00000000-0000-0000-0000-000000000004",
            zone="battlefield",
            owner="p3",
            type_line="Artifact Creature — Golem",
            colors=(),
        )
        prot_green = _make_card(
            "6",
            "prot_g",
            "Protected Elf",
            oracle_id="00000000-0000-0000-0000-000000000005",
            zone="battlefield",
            owner="p2",
            colors=("G",),
            annotations={"protection_from": ["green"]},
        )

        state, sink = _make_state_and_sink(
            [sd, green_bear, gw_knight, blue_bird, colorless_golem, prot_green]
        )
        item = StackItem(
            ref="stk_sd",
            stack_id="10",
            label="Sudden Demise",
            kind="spell",
            controller="p1",
            source_object_id="1",
            context={"x_value": 4, "effects": [{"op": SUDDEN_DEMISE_OP, "p2_b4_55_version": 1, "player": "$controller"}]},
        )
        bound = bind_p2_b4_55_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["x_value"], 4)

        handler = SuddenDemiseChoiceHandler()
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "chosen_color")
        self.assertEqual(tuple(prep.request.choice.legal_values), COLOR_CHOICES)

        comp = handler.complete(prep.continuation_effect, {"chosen_color": "Green"}, sink)
        self.assertEqual(len(comp.intents), 1)
        result = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(green_bear.marked_damage, 4)
        self.assertEqual(gw_knight.marked_damage, 4)
        self.assertEqual(blue_bird.marked_damage, 0)
        self.assertEqual(colorless_golem.marked_damage, 0)
        self.assertEqual(prot_green.marked_damage, 0)
        self.assertIn("prot_g", result["prevented_refs"])
        self.assertEqual(len(state.players["p1"].stats[SUDDEN_DEMISE_STATS_KEY]), 1)
        self.assertEqual(state.events[-1]["code"], SUDDEN_DEMISE_RESOLVED_EVENT)

    def test_sudden_demise_presupplied_and_zero_x_p2_sb_175(self) -> None:
        red_gob = _make_card(
            "10",
            "r_gob",
            "Red Goblin",
            oracle_id="00000000-0000-0000-0000-000000000010",
            zone="battlefield",
            owner="p2",
            colors=("R",),
        )
        state, sink = _make_state_and_sink([red_gob], turn_order=("p1", "p2"))
        handler = SuddenDemiseChoiceHandler()
        prep = handler.prepare(
            {
                "op": SUDDEN_DEMISE_OP,
                "p2_b4_55_version": 1,
                "player": "p1",
                "_source_object_id": "99",
                "_source_ref": "sd_ref",
                "x_value": 0,
                "chosen_color": "R",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        res = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(res["chosen_color"], "red")
        self.assertEqual(red_gob.marked_damage, 0)
        self.assertEqual(res["damaged_refs"], [])

    def test_tempt_with_immortality_interactive_apnap_simultaneous_p2_sb_175(self) -> None:
        tw = _make_card(
            "20",
            "tw_ref",
            "Tempt with Immortality",
            oracle_id=TEMPT_WITH_IMMORTALITY_ORACLE_ID,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
            colors=("B",),
        )
        p1_c1 = _make_card("21", "p1_gy_1", "P1 Angel", oracle_id="00000000-0000-0000-0000-000000000021", zone="graveyard", owner="p1", colors=("W",))
        p1_c2 = _make_card("22", "p1_gy_2", "P1 Demon", oracle_id="00000000-0000-0000-0000-000000000022", zone="graveyard", owner="p1", colors=("B",))
        p1_c3 = _make_card("23", "p1_gy_3", "P1 Zombie", oracle_id="00000000-0000-0000-0000-000000000023", zone="graveyard", owner="p1", colors=("B",))
        p2_c1 = _make_card("24", "p2_gy_1", "P2 Elf", oracle_id="00000000-0000-0000-0000-000000000024", zone="graveyard", owner="p2", colors=("G",))
        p3_c1 = _make_card("25", "p3_gy_1", "P3 Sphinx", oracle_id="00000000-0000-0000-0000-000000000025", zone="graveyard", owner="p3", colors=("U",))

        state, sink = _make_state_and_sink(
            [tw, p1_c1, p1_c2, p1_c3, p2_c1, p3_c1],
            turn_order=("p1", "p2", "p3"),
        )
        handler = TemptWithImmortalityChoiceHandler()

        # Phase 1: controller first return
        prep1 = handler.prepare(
            {
                "op": TEMPT_WITH_IMMORTALITY_OP,
                "p2_b4_55_version": 1,
                "player": "p1",
                "_source_object_id": "20",
                "_source_ref": "tw_ref",
            },
            sink,
        )
        self.assertEqual(prep1.request.public_context["phase"], "controller_first")
        self.assertEqual(prep1.request.public_context["deciding_player"], "p1")
        comp1 = handler.complete(prep1.continuation_effect, {"chosen_ref": "p1_gy_1"}, sink)
        execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(p1_c1.zone, "battlefield")
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Phase 2a: opponent p2 decides first (sees no prior decisions)
        prep2 = handler.prepare(comp1.prepend_effects[0], sink)
        self.assertEqual(prep2.request.public_context["phase"], "opponent_offer")
        self.assertEqual(prep2.request.public_context["deciding_player"], "p2")
        self.assertEqual(prep2.request.public_context["prior_decisions"], ())
        comp2 = handler.complete(prep2.continuation_effect, {"chosen_ref": "p2_gy_1"}, sink)
        # p2's creature does NOT enter yet!
        self.assertEqual(p2_c1.zone, "graveyard")
        self.assertEqual(len(comp2.intents), 0)

        # Phase 2b: opponent p3 decides second (sees p2's acceptance!)
        prep3 = handler.prepare(comp2.prepend_effects[0], sink)
        self.assertEqual(prep3.request.public_context["deciding_player"], "p3")
        prior = prep3.request.public_context["prior_decisions"]
        self.assertEqual(len(prior), 1)
        self.assertEqual(prior[0]["player"], "p2")
        self.assertTrue(prior[0]["accepted"])
        comp3 = handler.complete(prep3.continuation_effect, {"chosen_ref": "p3_gy_1"}, sink)
        self.assertEqual(len(comp3.intents), 1)
        self.assertIsInstance(comp3.intents[0], TemptWithImmortalityFinalizeOpponentsIntent)
        fin = execute_creation_intent(sink, comp3.intents[0])
        self.assertEqual(fin["accepted_count"], 2)
        self.assertEqual(p2_c1.zone, "battlefield")
        self.assertEqual(p3_c1.zone, "battlefield")
        self.assertEqual(state.events[-1]["code"], TEMPT_WITH_IMMORTALITY_OPPONENTS_RESOLVED_EVENT)

        # Phase 3: controller gets 2 bonus returns
        prep4 = handler.prepare(comp3.prepend_effects[0], sink)
        self.assertEqual(prep4.request.public_context["phase"], "controller_bonus")
        self.assertEqual(prep4.request.public_context["bonus_remaining"], 2)
        comp4 = handler.complete(prep4.continuation_effect, {"chosen_ref": "p1_gy_2"}, sink)
        execute_creation_intent(sink, comp4.intents[0])
        self.assertEqual(p1_c2.zone, "battlefield")

        prep5 = handler.prepare(comp4.prepend_effects[0], sink)
        self.assertEqual(prep5.request.public_context["bonus_remaining"], 1)
        comp5 = handler.complete(prep5.continuation_effect, {"chosen_ref": "p1_gy_3"}, sink)
        execute_creation_intent(sink, comp5.intents[0])
        self.assertEqual(p1_c3.zone, "battlefield")
        self.assertEqual(comp5.prepend_effects, ())
        self.assertTrue(
            any(e["code"] == TEMPT_WITH_IMMORTALITY_REANIMATED_EVENT for e in state.events)
        )
        self.assertGreaterEqual(len(state.players["p1"].stats[TEMPT_WITH_IMMORTALITY_STATS_KEY]), 4)

    def test_tempt_with_immortality_presupplied_and_validation_p2_sb_175(self) -> None:
        p1_c1 = _make_card("31", "p1_a", "P1 A", oracle_id="00000000-0000-0000-0000-000000000031", zone="graveyard", owner="p1")
        p1_c2 = _make_card("32", "p1_b", "P1 B", oracle_id="00000000-0000-0000-0000-000000000032", zone="graveyard", owner="p1")
        p2_c1 = _make_card("33", "p2_a", "P2 A", oracle_id="00000000-0000-0000-0000-000000000033", zone="graveyard", owner="p2")
        state, sink = _make_state_and_sink([p1_c1, p1_c2, p2_c1], turn_order=("p1", "p2", "p3"))

        handler = TemptWithImmortalityChoiceHandler()
        prep = handler.prepare(
            {
                "op": TEMPT_WITH_IMMORTALITY_OP,
                "p2_b4_55_version": 1,
                "player": "p1",
                "_source_object_id": "30",
                "_source_ref": "tw_ref",
                "controller_first_ref": "p1_a",
                "opponent_choices": {"p2": "p2_a", "p3": None},
                "controller_bonus_refs": ["p1_b"],
            },
            sink,
        )
        self.assertIsNone(prep.request)
        for intent in prep.preparation_intents:
            execute_creation_intent(sink, intent)
        self.assertEqual(p1_c1.zone, "battlefield")
        self.assertEqual(p2_c1.zone, "battlefield")
        self.assertEqual(p1_c2.zone, "battlefield")

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": TEMPT_WITH_IMMORTALITY_OP,
                    "p2_b4_55_version": 1,
                    "player": "p1",
                    "_source_object_id": "30",
                    "_source_ref": "tw_ref",
                    "controller_first_ref": "nonexistent_ref",
                },
                sink,
            )


if __name__ == "__main__":
    unittest.main()
