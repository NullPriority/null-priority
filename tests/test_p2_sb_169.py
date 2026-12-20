"""Unit tests for Stage B batch p2-sb-169 (p2-b4-49):
- Capricious Efreet (9abd2286-23e9-49cd-be53-39423890f35c)
- Cruel Ultimatum (01294ac9-1a06-4ee8-b3b1-db1f07c9d94e)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from tests.common import resolve_pinned_card_db
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.damage_removal_14_choices import (
    CapriciousEfreetUpkeepChoiceHandler,
    CruelUltimatumChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_capricious_cruel_runtime import (
    CAPRICIOUS_EFREET_EVENT,
    CAPRICIOUS_EFREET_NOOP_EVENT,
    CAPRICIOUS_EFREET_OP,
    CAPRICIOUS_EFREET_ORACLE_ID,
    CRUEL_ULTIMATUM_EVENT,
    CRUEL_ULTIMATUM_NOOP_EVENT,
    CRUEL_ULTIMATUM_OP,
    CRUEL_ULTIMATUM_ORACLE_ID,
    CapriciousEfreetUpkeepIntent,
    CruelUltimatumIntent,
    bind_p2_b4_49_effect,
    legal_opponent_nonland_targets,
    legal_opponents,
    legal_own_nonland_targets,
)


def _build_deck(name: str, commander: str, fillers: list[str]) -> DeckDefinition:
    entries = [DeckEntry(commander, 1, "commander")]
    counts: dict[str, int] = {}
    for card_name in fillers:
        counts[card_name] = counts.get(card_name, 0) + 1
    for card_name, qty in counts.items():
        entries.append(DeckEntry(card_name, qty, "mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


def _make_engine(seed: int = 49) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    d1 = _build_deck("P1", "Capricious Efreet", ["Mountain"] * 99)
    d2 = _build_deck("P2", "Cruel Ultimatum", ["Swamp"] * 99)
    return CommanderEngine.create(
        db,
        {"p1": d1, "p2": d2},
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _place_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    engine.state.cards[object_id] = card
    zone_list = engine.state.players[owner].zones.setdefault(zone, [])
    if object_id not in zone_list:
        zone_list.append(object_id)
    return card


class TestP2Sb169WireAndRegistration(unittest.TestCase):
    def test_wire_spec_and_defaults_p2_sb_169(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_49.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in data["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b4-49-capricious-efreet", "p2-b4-49-cruel-ultimatum"},
        )
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        ops = set(registry.operations)
        self.assertIn(CAPRICIOUS_EFREET_OP, ops)
        self.assertIn(CRUEL_ULTIMATUM_OP, ops)
        self.assertIn(CapriciousEfreetUpkeepIntent, CREATION_INTENT_TYPES)
        self.assertIn(CruelUltimatumIntent, CREATION_INTENT_TYPES)

    def test_stack_effect_binding_p2_sb_169(self) -> None:
        host = SimpleNamespace(
            state=SimpleNamespace(
                cards={
                    "src1": CardInstance(
                        object_id="src1",
                        ref="ref_src1",
                        oracle_id=CAPRICIOUS_EFREET_ORACLE_ID,
                        printed_name="Capricious Efreet",
                        marked_damage=0,
                        annotations={},
                        zone="battlefield",
                        owner="p1",
                        controller="p1",
                    )
                }
            )
        )
        item = StackItem(
            stack_id="1",
            ref="stack_1",
            kind="trigger",
            label="Capricious Efreet upkeep trigger",
            controller="p1",
            card_object_id=None,
            source_object_id="src1",
            context={"effects": [], "own_target_ref": "ref_src1", "random_index": 0},
        )
        bound = bind_p2_b4_49_effect(
            host,
            item,
            {"op": CAPRICIOUS_EFREET_OP, "p2_b4_49_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ref_src1")
        self.assertEqual(bound["own_target_ref"], "ref_src1")
        self.assertEqual(bound["random_index"], 0)


class TestCapriciousEfreetP2Sb169(unittest.TestCase):
    def test_targeting_and_random_destroy_p2_sb_169(self) -> None:
        engine = _make_engine(seed=49)
        efreet = _place_card(
            engine,
            object_id="efreet_1",
            ref="ref_efreet",
            oracle_id=CAPRICIOUS_EFREET_ORACLE_ID,
            name="Capricious Efreet",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Efreet"},
        )
        _place_card(
            engine,
            object_id="land_1",
            ref="ref_land",
            oracle_id=CAPRICIOUS_EFREET_ORACLE_ID,
            name="Mountain",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Basic Land — Mountain"},
        )
        _place_card(
            engine,
            object_id="own_shroud",
            ref="ref_own_shroud",
            oracle_id=CAPRICIOUS_EFREET_ORACLE_ID,
            name="Shroud Relic",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Artifact", "keywords": ["shroud"]},
        )
        opp_a = _place_card(
            engine,
            object_id="opp_a",
            ref="ref_opp_a",
            oracle_id=CAPRICIOUS_EFREET_ORACLE_ID,
            name="Opp Artifact",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact"},
        )
        _place_card(
            engine,
            object_id="opp_hex",
            ref="ref_opp_hex",
            oracle_id=CAPRICIOUS_EFREET_ORACLE_ID,
            name="Hex Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature", "keywords": ["hexproof"]},
        )

        self.assertEqual(legal_own_nonland_targets(engine, "p1"), ("ref_efreet",))
        self.assertEqual(legal_opponent_nonland_targets(engine, "p1"), ("ref_opp_a",))

        handler = CapriciousEfreetUpkeepChoiceHandler()
        prep = handler.prepare(
            {
                "op": CAPRICIOUS_EFREET_OP,
                "p2_b4_49_version": 1,
                "_actor": "p1",
                "_source_ref": efreet.ref,
            },
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_efreet",))

        comp = handler.complete(
            prep.continuation_effect,
            {"own_target_ref": "ref_efreet", "opponent_target_refs": ["ref_opp_a"]},
            engine,
        )
        self.assertEqual(len(comp.intents), 1)
        intent = CapriciousEfreetUpkeepIntent(
            actor="p1",
            source_ref=efreet.ref,
            own_target_ref=efreet.ref,
            opponent_target_refs=(opp_a.ref,),
            turn_sequence=1,
            random_index=1,  # sorted: ("ref_efreet", "ref_opp_a") -> index 1 is opp_a
        )
        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["destroyed"])
        self.assertEqual(details["chosen_ref"], "ref_opp_a")
        self.assertEqual(opp_a.zone, "graveyard")
        self.assertEqual(efreet.zone, "battlefield")
        self.assertTrue(
            any(e.code == CAPRICIOUS_EFREET_EVENT for e in engine.state.events)
        )

    def test_indestructible_survives_p2_sb_169(self) -> None:
        engine = _make_engine(seed=49)
        target = _place_card(
            engine,
            object_id="ind_1",
            ref="ref_ind",
            oracle_id=CAPRICIOUS_EFREET_ORACLE_ID,
            name="Darksteel Relic",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Artifact", "keywords": ["indestructible"]},
        )
        intent = CapriciousEfreetUpkeepIntent(
            actor="p1",
            source_ref=target.ref,
            own_target_ref=target.ref,
            opponent_target_refs=(),
            turn_sequence=1,
        )
        _, details = execute_creation_intent(engine, intent)
        self.assertFalse(details["destroyed"])
        self.assertTrue(details["indestructible"])
        self.assertEqual(target.zone, "battlefield")
        self.assertTrue(
            any(e.code == CAPRICIOUS_EFREET_NOOP_EVENT for e in engine.state.events)
        )


class TestCruelUltimatumP2Sb169(unittest.TestCase):
    def test_full_six_step_sequence_p2_sb_169(self) -> None:
        engine = _make_engine(seed=49)
        engine.state.players["p1"].life = 20
        engine.state.players["p2"].life = 20

        # Clear default starting zones for controlled test setup.
        for pid in ("p1", "p2"):
            for z in ("hand", "library", "graveyard", "battlefield"):
                engine.state.players[pid].zones[z] = []
        engine.state.cards.clear()

        # Opponent creature (indestructible — sacrifice must still remove it).
        opp_cr = _place_card(
            engine,
            object_id="opp_cr",
            ref="ref_opp_cr",
            oracle_id=CRUEL_ULTIMATUM_ORACLE_ID,
            name="Opp Indestructible",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature", "keywords": ["indestructible"]},
        )
        # Opponent hand: 4 cards
        opp_hand = [
            _place_card(
                engine,
                object_id=f"oh_{i}",
                ref=f"ref_oh_{i}",
                oracle_id=CRUEL_ULTIMATUM_ORACLE_ID,
                name=f"Opp Card {i}",
                zone="hand",
                owner="p2",
            )
            for i in range(4)
        ]
        # Controller graveyard creature
        p1_gy = _place_card(
            engine,
            object_id="p1_gy",
            ref="ref_p1_gy",
            oracle_id=CRUEL_ULTIMATUM_ORACLE_ID,
            name="Fallen Creature",
            zone="graveyard",
            owner="p1",
            annotations={"type_line": "Creature — Zombie"},
        )
        # Controller library: 3 cards
        p1_lib = [
            _place_card(
                engine,
                object_id=f"lib_{i}",
                ref=f"ref_lib_{i}",
                oracle_id=CRUEL_ULTIMATUM_ORACLE_ID,
                name=f"Lib Card {i}",
                zone="library",
                owner="p1",
            )
            for i in range(3)
        ]

        self.assertEqual(legal_opponents(engine, "p1"), ("p2",))
        handler = CruelUltimatumChoiceHandler()
        prep = handler.prepare(
            {
                "op": CRUEL_ULTIMATUM_OP,
                "p2_b4_49_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_cruel",
            },
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, ("p2",))

        comp = handler.complete(
            prep.continuation_effect,
            {
                "target_opponent": "p2",
                "sacrifice_ref": "ref_opp_cr",
                "discard_refs": ["ref_oh_0", "ref_oh_2", "ref_oh_3"],
                "return_ref": "ref_p1_gy",
            },
            engine,
        )
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["resolved"])
        self.assertEqual(details["sacrificed_ref"], "ref_opp_cr")
        self.assertEqual(opp_cr.zone, "graveyard")
        self.assertEqual(
            details["discarded_refs"], ["ref_oh_0", "ref_oh_2", "ref_oh_3"]
        )
        self.assertEqual(opp_hand[1].zone, "hand")
        self.assertEqual(engine.state.players["p2"].life, 15)
        self.assertEqual(details["returned_creature_ref"], "ref_p1_gy")
        self.assertEqual(p1_gy.zone, "hand")
        self.assertEqual(details["drawn_count"], 3)
        for card in p1_lib:
            self.assertEqual(card.zone, "hand")
        self.assertEqual(engine.state.players["p1"].life, 25)
        self.assertTrue(
            any(e.code == CRUEL_ULTIMATUM_EVENT for e in engine.state.events)
        )

    def test_fizzles_without_legal_opponent_p2_sb_169(self) -> None:
        engine = _make_engine(seed=49)
        intent = CruelUltimatumIntent(
            actor="p1",
            source_ref="ref_cruel",
            target_opponent="p1",
            turn_sequence=1,
        )
        _, details = execute_creation_intent(engine, intent)
        self.assertFalse(details["resolved"])
        self.assertTrue(
            any(e.code == CRUEL_ULTIMATUM_NOOP_EVENT for e in engine.state.events)
        )


if __name__ == "__main__":
    unittest.main()
