"""Stage B unit tests for P2 Batch 5 ``p2-sb-203`` (``p2-b5-23``).

Covers:
1. Restorative Technique (``f7b2606c-42b8-46d6-bcaa-8d4506b348eb``)
2. Terrific Team-Up (``431c5b04-7387-4724-adfa-d1eb7874e79e``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.model import CardInstance, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_b5_23_choices import (
    RestorativeTechniqueChoiceHandler,
    TerrificTeamUpChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b5_23_runtime import (
    RESTORATIVE_NAME,
    RESTORATIVE_OP,
    RESTORATIVE_ORACLE_ID,
    TEAM_UP_COST_OP,
    TEAM_UP_NAME,
    TEAM_UP_OP,
    TEAM_UP_ORACLE_ID,
    RestorativeTechniqueIntent,
    TerrificTeamUpIntent,
    bind_p2_b5_23_effect,
    cleanup_terrific_team_up_eot,
    compute_terrific_team_up_cast_cost,
    legal_restorative_basic_lands_in_library,
    legal_restorative_creature_targets,
    legal_restorative_player_targets,
    legal_team_up_attacker_targets,
    legal_team_up_defender_targets,
)


def _make_state(
    *,
    players: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    turn_sequence: int = 1,
) -> SimpleNamespace:
    p_map: dict[str, PlayerState] = {}
    for seat in players:
        pstate = PlayerState(seat=seat, name=seat, in_game=True)
        pstate.life = 40
        pstate.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        pstate.stats = {}
        p_map[seat] = pstate
    return SimpleNamespace(
        players=p_map,
        turn_order=list(players),
        active_player=active_player,
        turn_sequence=turn_sequence,
        phase="main",
        step="main",
        revision=1,
        cards={},
        stack=[],
        events=[],
        annotations=[],
    )


def _add_card(
    state: SimpleNamespace,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    mana_value: float = 0.0,
    power: str | int | None = None,
    toughness: str | int | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = dict(annotations or {})
    if type_line:
        ann.setdefault("type_line", type_line)
    if mana_value:
        ann.setdefault("mana_value", mana_value)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    if type_line:
        card.type_line = type_line
    if power is not None:
        card.power = power
    if toughness is not None:
        card.toughness = toughness
    state.cards[object_id] = card
    zone_list = state.players[owner].zones.setdefault(zone, [])
    if object_id not in zone_list:
        zone_list.append(object_id)
    return card


def _make_sink(state: SimpleNamespace, card_db: CardDatabase | None = None) -> SimpleNamespace:
    return SimpleNamespace(state=state, card_db=card_db)


class TestP2Sb203(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_203(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_23.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handlers = {h["card_name"]: h for h in data["handlers"]}
        self.assertIn(RESTORATIVE_NAME, handlers)
        self.assertIn(TEAM_UP_NAME, handlers)

        for rec_name, expected_oid in (
            (RESTORATIVE_NAME, RESTORATIVE_ORACLE_ID),
            (TEAM_UP_NAME, TEAM_UP_ORACLE_ID),
        ):
            rec = self.db.lookup(rec_name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, expected_oid)

        for h in data["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        registry = default_semantic_choice_registry()
        self.assertIn(RESTORATIVE_OP, registry.operations)
        self.assertIn(TEAM_UP_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(RESTORATIVE_OP),
            RestorativeTechniqueChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(TEAM_UP_OP),
            TerrificTeamUpChoiceHandler,
        )
        self.assertIn(RestorativeTechniqueIntent, CREATION_INTENT_TYPES)
        self.assertIn(TerrificTeamUpIntent, CREATION_INTENT_TYPES)

    def test_bind_effect_p2_sb_203(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="obj_spell",
            ref="ref_spell",
            oracle_id=RESTORATIVE_ORACLE_ID,
            printed_name=RESTORATIVE_NAME,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
        )
        item = StackItem(
            ref="ref_spell",
            stack_id="1",
            label=RESTORATIVE_NAME,
            kind="spell",
            controller="p1",
            source_object_id="obj_spell",
            context={"effects": [], "target_player": "p2"},
        )
        bound = bind_p2_b5_23_effect(
            _make_sink(state, self.db),
            item,
            {"op": RESTORATIVE_OP, "p2_b5_23_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ref_spell")
        self.assertEqual(bound["target_player"], "p2")

        team_item = StackItem(
            ref="ref_team",
            stack_id="2",
            label=TEAM_UP_NAME,
            kind="spell",
            controller="p1",
            source_object_id="obj_team",
            context={
                "effects": [],
                "attacker_refs": ["ref_a1"],
                "defender_ref": "ref_d1",
            },
        )
        bound_team = bind_p2_b5_23_effect(
            _make_sink(state, self.db),
            team_item,
            {"op": TEAM_UP_OP, "p2_b5_23_version": 1},
        )
        self.assertIsNotNone(bound_team)
        self.assertEqual(bound_team["attacker_refs"], ("ref_a1",))
        self.assertEqual(bound_team["defender_ref"], "ref_d1")

        bound_cost = bind_p2_b5_23_effect(
            _make_sink(state, self.db),
            team_item,
            {"op": TEAM_UP_COST_OP, "p2_b5_23_version": 1},
        )
        self.assertIsNotNone(bound_cost)
        self.assertEqual(bound_cost["_actor"], "p1")

    def test_restorative_technique_full_resolution_p2_sb_203(self) -> None:
        state = _make_state()
        sink = _make_sink(state, self.db)
        _add_card(
            state,
            object_id="rt_1",
            ref="ref_rt",
            oracle_id=RESTORATIVE_ORACLE_ID,
            printed_name=RESTORATIVE_NAME,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
        )
        _add_card(
            state,
            object_id="land_1",
            ref="ref_forest",
            oracle_id="b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
            printed_name="Forest",
            zone="library",
            owner="p1",
            type_line="Basic Land — Forest",
        )
        _add_card(
            state,
            object_id="land_2",
            ref="ref_shock",
            oracle_id="nonbasic-test",
            printed_name="Stomping Ground",
            zone="library",
            owner="p1",
            type_line="Land — Mountain Forest",
        )
        creature = _add_card(
            state,
            object_id="cr_1",
            ref="ref_bear",
            oracle_id="bear-test",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        self.assertEqual(
            legal_restorative_basic_lands_in_library(sink, "p1"),
            ("ref_forest",),
        )
        self.assertEqual(
            legal_restorative_creature_targets(sink, "p1"),
            ("ref_bear",),
        )
        self.assertEqual(
            legal_restorative_player_targets(sink, "p1"),
            ("p1", "p2"),
        )

        handler = RestorativeTechniqueChoiceHandler()
        prep1 = handler.prepare(
            {
                "op": RESTORATIVE_OP,
                "p2_b5_23_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_rt",
            },
            sink,
        )
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.field_name, "target_player")

        prep2 = handler.prepare(
            {
                **dict(prep1.continuation_effect),
                "target_player": "p1",
            },
            sink,
        )
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.field_name, "target_creature_ref")

        prep3 = handler.prepare(
            {
                **dict(prep2.continuation_effect),
                "target_creature_ref": "ref_bear",
            },
            sink,
        )
        self.assertIsNotNone(prep3.request)
        self.assertEqual(prep3.request.choice.field_name, "chosen_land_ref")

        comp = handler.complete(
            dict(prep3.continuation_effect),
            {"chosen_land_ref": "ref_forest"},
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(code, "p2.b5_23.restorative_technique.resolved")
        self.assertTrue(details["resolved"])
        self.assertEqual(state.players["p1"].life, 42)
        self.assertEqual(state.cards["land_1"].zone, "battlefield")
        self.assertTrue(state.cards["land_1"].tapped)
        self.assertEqual(creature.counters.get("+1/+1"), 1)
        self.assertTrue(details["shuffled"])

    def test_restorative_technique_fail_to_find_and_protection_p2_sb_203(self) -> None:
        state = _make_state()
        state.players["p2"].stats["hexproof"] = True
        sink = _make_sink(state, self.db)
        _add_card(
            state,
            object_id="land_1",
            ref="ref_forest",
            oracle_id="b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
            printed_name="Forest",
            zone="library",
            owner="p1",
            type_line="Basic Land — Forest",
        )
        _add_card(
            state,
            object_id="cr_prot",
            ref="ref_prot",
            oracle_id="prot-test",
            printed_name="Shroud Elf",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Elf",
            annotations={"keywords": ["shroud"]},
        )
        self.assertEqual(legal_restorative_player_targets(sink, "p1"), ("p1",))
        self.assertEqual(legal_restorative_creature_targets(sink, "p1"), ())

        intent = RestorativeTechniqueIntent(
            actor="p1",
            source_ref="ref_rt",
            target_player="p1",
            target_creature_ref="",
            chosen_land_ref="",
            fail_to_find=True,
            turn_sequence=1,
        )
        _code, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["resolved"])
        self.assertEqual(state.players["p1"].life, 42)
        self.assertEqual(state.cards["land_1"].zone, "library")
        self.assertTrue(details["fail_to_find"])
        self.assertTrue(details["shuffled"])

    def test_terrific_team_up_cost_reduction_p2_sb_203(self) -> None:
        state = _make_state()
        sink = _make_sink(state, self.db)
        base = compute_terrific_team_up_cast_cost(sink, "p1")
        self.assertEqual(base["generic_reduction"], 0)
        self.assertEqual(base["effective_cost"], "{3}{G}")
        self.assertEqual(base["mana_value"], 4)

        _add_card(
            state,
            object_id="small",
            ref="ref_small",
            oracle_id="small-test",
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Giant",
            mana_value=3.0,
        )
        still_base = compute_terrific_team_up_cast_cost(sink, "p1")
        self.assertEqual(still_base["generic_reduction"], 0)
        self.assertEqual(still_base["effective_cost"], "{3}{G}")

        _add_card(
            state,
            object_id="big",
            ref="ref_big",
            oracle_id="big-test",
            printed_name="Colossal Dreadmaw",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Dinosaur",
            mana_value=6.0,
        )
        reduced = compute_terrific_team_up_cast_cost(sink, "p1")
        self.assertEqual(reduced["generic_reduction"], 2)
        self.assertEqual(reduced["effective_cost"], "{1}{G}")
        self.assertEqual(reduced["mana_value"], 4)
        self.assertEqual(reduced["qualifying_refs"], ("ref_big",))

    def test_terrific_team_up_two_attackers_pump_bite_and_eot_p2_sb_203(self) -> None:
        state = _make_state()
        sink = _make_sink(state, self.db)
        a1 = _add_card(
            state,
            object_id="a1",
            ref="ref_a1",
            oracle_id="a1-test",
            printed_name="Bear One",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        a2 = _add_card(
            state,
            object_id="a2",
            ref="ref_a2",
            oracle_id="a2-test",
            printed_name="Wolf Two",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Wolf",
            power=3,
            toughness=2,
        )
        d1 = _add_card(
            state,
            object_id="d1",
            ref="ref_d1",
            oracle_id="d1-test",
            printed_name="Huge Wurm",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Wurm",
            power=7,
            toughness=7,
        )
        _add_card(
            state,
            object_id="d_hex",
            ref="ref_d_hex",
            oracle_id="dh-test",
            printed_name="Hexproof Turtle",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Turtle",
            annotations={"keywords": ["hexproof"]},
        )

        self.assertEqual(
            legal_team_up_attacker_targets(sink, "p1"),
            ("ref_a1", "ref_a2"),
        )
        self.assertEqual(
            legal_team_up_defender_targets(sink, "p1"),
            ("ref_d1",),
        )

        handler = TerrificTeamUpChoiceHandler()
        prep1 = handler.prepare(
            {
                "op": TEAM_UP_OP,
                "p2_b5_23_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_team",
            },
            sink,
        )
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.field_name, "attacker_refs")

        prep2 = handler.prepare(
            {
                **dict(prep1.continuation_effect),
                "attacker_refs": ("ref_a1", "ref_a2"),
            },
            sink,
        )
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.field_name, "defender_ref")

        comp = handler.complete(
            dict(prep2.continuation_effect),
            {"defender_ref": "ref_d1"},
            sink,
        )
        code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(code, "p2.b5_23.terrific_team_up.resolved")
        self.assertTrue(details["resolved"])
        # 2+1 = 3 and 3+1 = 4 -> total 7 damage
        self.assertEqual(d1.marked_damage, 7)
        self.assertEqual(details["total_damage"], 7)
        self.assertEqual(a1.annotations.get("power_mod"), 1)
        self.assertEqual(a2.annotations.get("power_mod"), 1)

        removed = cleanup_terrific_team_up_eot(sink, turn_sequence=1)
        self.assertEqual(removed, 2)
        self.assertEqual(a1.annotations.get("power_mod"), 0)
        self.assertEqual(a2.annotations.get("power_mod"), 0)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                dict(prep2.continuation_effect),
                {"defender_ref": "ref_d_hex"},
                sink,
            )


if __name__ == "__main__":
    unittest.main()
