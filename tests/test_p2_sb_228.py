"""Stage B unit tests for P2 Batch 5 ``p2-sb-228`` (``p2-b5-48``).

Covers:
1. Earth Rumble (``f04a7763-5fba-42e5-a45a-b3dc2daba902``)
2. Jet, Rebel Leader (``b9ca8ead-c267-4170-a6c8-04498330c82b``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem, TurnHistory
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_combat_triggers_06_choices import (
    EarthRumbleChoiceHandler,
    JetRebelLeaderChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_combat_triggers_06_runtime import (
    EARTH_RUMBLE_NAME,
    EARTH_RUMBLE_OP,
    EARTH_RUMBLE_ORACLE_ID,
    EARTHBEND_RETURN_KEY,
    JET_REBEL_LEADER_NAME,
    JET_REBEL_LEADER_OP,
    JET_REBEL_LEADER_ORACLE_ID,
    P2_B5_48_OPS,
    EarthRumbleIntent,
    JetRebelLeaderIntent,
    bind_p2_b5_48_effect,
    legal_controlled_land_refs,
    legal_jet_creature_refs,
    process_earthbend_return,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_48.json"


class _FakeSink:
    """Lightweight engine-shaped sink for Stage B unit tests."""

    def __init__(self, seats: tuple[str, ...] = ("p1", "p2")) -> None:
        players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
        for p in players.values():
            p.life = 40
            p.zones = {
                "library": [],
                "hand": [],
                "battlefield": [],
                "graveyard": [],
                "exile": [],
                "command": [],
            }
        self.state = GameState(
            game_id="test-p2-sb-228",
            config=GameConfig(seed=42),
            players=players,
            cards={},
            deck_names={seat: f"{seat}-deck" for seat in seats},
            commander_oracle_ids={seat: [] for seat in seats},
            turn_order=list(seats),
            active_player=seats[0],
            current_turn=None,
            last_normal_turn_player=None,
            turn_sequence=1,
            stack=[],
            events=[],
            annotations=[],
            turn_history=TurnHistory(schema_version=1),
        )
        self.actor = seats[0]
        self.card_db = None

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        rev = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=f"ev_{rev}",
                revision=rev,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase="main",
                step="main_1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def add_card(
        self,
        *,
        object_id: str,
        ref: str,
        name: str,
        type_line: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        oracle_id: str = "",
        power: str | None = None,
        toughness: str | None = None,
        mana_cost: str = "",
        mana_value: int | None = None,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id or f"oracle-{ref}",
            printed_name=name,
            marked_damage=0,
            annotations={
                "type_line": type_line,
                "power": power,
                "toughness": toughness,
                "mana_cost": mana_cost,
                "mana_value": mana_value,
            },
            zone=zone,
            owner=owner,
            controller=controller or owner,
        )
        self.state.cards[object_id] = card
        zone_owner = owner if zone != "battlefield" else (controller or owner)
        self.state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
        return card

    def _effective_card_data(self, card: CardInstance) -> dict[str, Any]:
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", ""),
            "power": ann.get("power"),
            "toughness": ann.get("toughness"),
            "mana_cost": ann.get("mana_cost", ""),
            "mana_value": ann.get("mana_value"),
            "keywords": list(ann.get("keywords", ())),
            "colors": list(ann.get("colors", ())),
        }


class TestP2Sb228(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_228(self) -> None:
        data = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handlers = data["handlers"]
        self.assertEqual(len(handlers), 2)
        names = {h["card_name"] for h in handlers}
        self.assertEqual(names, {EARTH_RUMBLE_NAME, JET_REBEL_LEADER_NAME})
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            for node in h["nodes"]:
                self.assertNotIn("(", node["match"]["exact_material"])
                self.assertNotIn(")", node["match"]["exact_material"])
                self.assertTrue(node["lowerable"])

        registry = default_semantic_choice_registry()
        for op in P2_B5_48_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_earth_rumble_earthbend_and_reflexive_fight_p2_sb_228(self) -> None:
        sink = _FakeSink()
        land = sink.add_card(
            object_id="1",
            ref="land_forest",
            name="Forest",
            type_line="Basic Land — Forest",
            zone="battlefield",
            owner="p1",
        )
        opp_creature = sink.add_card(
            object_id="2",
            ref="opp_bear",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
            power="2",
            toughness="2",
            mana_value=2,
        )
        spell = sink.add_card(
            object_id="3",
            ref="spell_er",
            name=EARTH_RUMBLE_NAME,
            type_line="Sorcery",
            zone="stack",
            owner="p1",
            oracle_id=EARTH_RUMBLE_ORACLE_ID,
            mana_cost="{3}{G}",
            mana_value=4,
        )

        self.assertEqual(legal_controlled_land_refs(sink, "p1"), ("land_forest",))
        item = StackItem(
            ref="st_1",
            stack_id="1",
            label=EARTH_RUMBLE_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": [{"op": EARTH_RUMBLE_OP, "p2_b5_48_version": 1}]},
        )
        bound = bind_p2_b5_48_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        assert bound is not None

        handler = EarthRumbleChoiceHandler()
        prep = handler.prepare(bound, sink)
        self.assertIsNone(prep.auto_continue)
        self.assertIsNotNone(prep.request)
        self.assertIsNotNone(prep.continuation_effect)

        # Newly earthbent land itself can be chosen as fighter_ref.
        comp = handler.complete(
            prep.continuation_effect,
            {
                "target_land_ref": "land_forest",
                "fighter_ref": "land_forest",
                "opponent_creature_ref": "opp_bear",
            },
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        result = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(result["earthbent"])
        self.assertEqual(result["counters_added"], 2)
        self.assertTrue(result["fought"])
        self.assertEqual(result["fighter_damage_dealt"], 2)
        self.assertEqual(result["opponent_damage_dealt"], 2)

        self.assertTrue(land.annotations.get("earthbent"))
        self.assertEqual(land.annotations.get("base_power"), 0)
        self.assertEqual(land.annotations.get("base_toughness"), 0)
        self.assertIn("creature", land.annotations.get("added_types", []))
        self.assertIn("land", land.annotations.get("added_types", []))
        self.assertIn("haste", land.annotations.get("granted_keywords", []))
        self.assertEqual(land.counters.get("+1/+1"), 2)
        self.assertEqual(land.marked_damage, 2)
        self.assertEqual(opp_creature.marked_damage, 2)

        # CR 400.7 rider registered on PlayerState.stats.
        riders = sink.state.players["p1"].stats.get(EARTHBEND_RETURN_KEY, [])
        self.assertEqual(len(riders), 1)
        self.assertTrue(riders[0]["active"])

        # Simulate earthbent land dying -> graveyard -> delayed return tapped.
        sink.state.players["p1"].zones["battlefield"].remove(land.object_id)
        sink.state.players["p1"].zones["graveyard"].append(land.object_id)
        land.zone = "graveyard"
        ret = process_earthbend_return(sink, land.object_id, from_zone="graveyard")
        self.assertIsNotNone(ret)
        assert ret is not None
        self.assertTrue(ret["returned_tapped"])
        self.assertEqual(land.zone, "battlefield")
        self.assertTrue(land.tapped)
        self.assertNotIn("earthbent", land.annotations)
        self.assertFalse(riders[0]["active"])

        # Second call does NOT re-trigger (CR 400.7).
        ret2 = process_earthbend_return(sink, land.object_id, from_zone="exile")
        self.assertIsNone(ret2)

    def test_earth_rumble_optional_no_fight_and_auto_continue_p2_sb_228(self) -> None:
        sink = _FakeSink()
        handler = EarthRumbleChoiceHandler()

        # No lands -> auto-continue.
        prep_empty = handler.prepare(
            {"op": EARTH_RUMBLE_OP, "p2_b5_48_version": 1, "_actor": "p1", "_source_ref": "er_1"},
            sink,
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(prep_empty.auto_continue.reason, "no_legal_land_to_earthbend")

        # Add land + opponent creature, decline fighting ("up to one").
        land = sink.add_card(
            object_id="10",
            ref="land_mtn",
            name="Mountain",
            type_line="Basic Land — Mountain",
            zone="battlefield",
            owner="p1",
        )
        opp = sink.add_card(
            object_id="11",
            ref="opp_ogre",
            name="Hill Giant",
            type_line="Creature — Giant",
            zone="battlefield",
            owner="p2",
            power="3",
            toughness="3",
        )
        intent = EarthRumbleIntent(
            source_ref="er_2",
            controller="p1",
            target_land_ref="land_mtn",
            fighter_ref="",
            opponent_creature_ref="opp_ogre",
        )
        res = execute_creation_intent(sink, intent)
        self.assertTrue(res["earthbent"])
        self.assertFalse(res["fought"])
        self.assertEqual(land.marked_damage, 0)
        self.assertEqual(opp.marked_damage, 0)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                {"op": EARTH_RUMBLE_OP, "p2_b5_48_version": 1, "_actor": "p1", "_source_ref": "er_2"},
                {"target_land_ref": "nonexistent"},
                sink,
            )

        # Exile return also works.
        sink.state.players["p1"].zones["battlefield"].remove(land.object_id)
        sink.state.players["p1"].zones["exile"].append(land.object_id)
        land.zone = "exile"
        ret = process_earthbend_return(sink, land.ref, from_zone="exile")
        self.assertIsNotNone(ret)
        self.assertEqual(land.zone, "battlefield")
        self.assertTrue(land.tapped)

    def test_jet_rebel_leader_put_attacking_and_bottom_rest_p2_sb_228(self) -> None:
        sink = _FakeSink()
        jet = sink.add_card(
            object_id="20",
            ref="jet_card",
            name=JET_REBEL_LEADER_NAME,
            type_line="Legendary Creature — Human Rebel Ally",
            zone="battlefield",
            owner="p1",
            oracle_id=JET_REBEL_LEADER_ORACLE_ID,
            power="3",
            toughness="4",
            mana_cost="{3}{W}",
            mana_value=4,
        )
        # Top 5 cards (index 0..4) + 1 card below them (index 5).
        c_big = sink.add_card(
            object_id="21",
            ref="big_angel",
            name="Serra Angel",
            type_line="Creature — Angel",
            zone="library",
            owner="p1",
            power="4",
            toughness="4",
            mana_value=5,
        )
        c_land = sink.add_card(
            object_id="22",
            ref="lib_plains",
            name="Plains",
            type_line="Basic Land — Plains",
            zone="library",
            owner="p1",
            mana_value=0,
        )
        c_small = sink.add_card(
            object_id="23",
            ref="rebel_scout",
            name="Defiant Vanguard",
            type_line="Creature — Human Rebel",
            zone="library",
            owner="p1",
            power="2",
            toughness="2",
            mana_value=3,
        )
        c_sorc = sink.add_card(
            object_id="24",
            ref="lib_wrath",
            name="Wrath of God",
            type_line="Sorcery",
            zone="library",
            owner="p1",
            mana_value=4,
        )
        c_one = sink.add_card(
            object_id="25",
            ref="rebel_one",
            name="Savannah Lions",
            type_line="Creature — Cat",
            zone="library",
            owner="p1",
            power="2",
            toughness="1",
            mana_value=1,
        )
        c_sixth = sink.add_card(
            object_id="26",
            ref="sixth_card",
            name="Island",
            type_line="Basic Land — Island",
            zone="library",
            owner="p1",
            mana_value=0,
        )

        self.assertEqual(legal_jet_creature_refs(sink, "p1"), ("rebel_scout", "rebel_one"))

        item = StackItem(
            ref="st_jet",
            stack_id="2",
            label=JET_REBEL_LEADER_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id=jet.object_id,
            context={"effects": [{"op": JET_REBEL_LEADER_OP, "p2_b5_48_version": 1}]},
        )
        bound = bind_p2_b5_48_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        assert bound is not None

        handler = JetRebelLeaderChoiceHandler()
        prep = handler.prepare(bound, sink)
        self.assertIsNone(prep.auto_continue)
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            prep.request.choice.legal_values,
            ("", "rebel_scout", "rebel_one"),
        )

        # Reject MV > 3 creature.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"chosen_ref": "big_angel"}, sink)

        # Choose valid MV 3 creature.
        comp = handler.complete(prep.continuation_effect, {"chosen_ref": "rebel_scout"}, sink)
        self.assertEqual(len(comp.intents), 1)
        res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(res["put_onto_battlefield_ref"], "rebel_scout")
        self.assertTrue(res["tapped_and_attacking"])
        self.assertEqual(res["defending_player"], "p2")
        self.assertEqual(c_small.zone, "battlefield")
        self.assertTrue(c_small.tapped)
        self.assertTrue(c_small.annotations.get("entered_attacking"))
        self.assertEqual(c_small.annotations.get("attacking_player"), "p2")

        # The 6th card is now on top of library, and the remaining 4 are on the bottom.
        lib = sink.state.players["p1"].zones["library"]
        self.assertEqual(lib[0], c_sixth.object_id)
        self.assertEqual(
            set(lib[1:]),
            {c_big.object_id, c_land.object_id, c_sorc.object_id, c_one.object_id},
        )
        self.assertNotIn(c_small.object_id, lib)

    def test_jet_rebel_leader_decline_and_empty_p2_sb_228(self) -> None:
        sink = _FakeSink()
        handler = JetRebelLeaderChoiceHandler()

        prep_empty = handler.prepare(
            {"op": JET_REBEL_LEADER_OP, "p2_b5_48_version": 1, "_actor": "p1", "_source_ref": "jet_e"},
            sink,
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(prep_empty.auto_continue.reason, "empty_library")

        c1 = sink.add_card(
            object_id="30",
            ref="card_a",
            name="Plains",
            type_line="Basic Land — Plains",
            zone="library",
            owner="p1",
            mana_value=0,
        )
        c2 = sink.add_card(
            object_id="31",
            ref="card_b",
            name="Serra Angel",
            type_line="Creature — Angel",
            zone="library",
            owner="p1",
            mana_value=5,
        )
        prep_none = handler.prepare(
            {"op": JET_REBEL_LEADER_OP, "p2_b5_48_version": 1, "_actor": "p1", "_source_ref": "jet_n"},
            sink,
        )
        self.assertIsNone(prep_none.request)
        self.assertIsNotNone(prep_none.auto_continue)
        self.assertEqual(prep_none.auto_continue.reason, "no_eligible_creature_mv_le_3")

        res = execute_creation_intent(
            sink,
            JetRebelLeaderIntent(source_ref="jet_n", controller="p1", chosen_ref=""),
        )
        self.assertEqual(res["put_onto_battlefield_ref"], "")
        self.assertFalse(res["tapped_and_attacking"])
        self.assertEqual(set(sink.state.players["p1"].zones["library"]), {c1.object_id, c2.object_id})


if __name__ == "__main__":
    unittest.main()
