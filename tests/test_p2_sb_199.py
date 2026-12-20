"""Unit tests for P2 Stage B batch ``p2-sb-199`` (``p2-b5-19``):
Atlantis Attacks & Aunt May.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.model import CardInstance, Event, PlayerState, StackItem
from quorune.rules.activation_costs import FixedTapCostCandidate
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices.defaults import build_default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b5_19_runtime import (
    ATLANTIS_ATTACKS_OP,
    ATLANTIS_ATTACKS_ORACLE_ID,
    ATLANTIS_ATTACKS_TEAMWORK_OP,
    ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD,
    AUNT_MAY_OP,
    AUNT_MAY_ORACLE_ID,
    MODE_BOUNCE,
    MODE_TOKEN,
    AtlantisAttacksIntent,
    AtlantisAttacksTeamworkIntent,
    AuntMayEtbIntent,
    P2_B5_19_INTENT_TYPES,
    P2_B5_19_OPS,
    bind_p2_b5_19_effect,
    should_trigger_aunt_may,
    validate_atlantis_attacks_teamwork,
)


class _DummyState:
    def __init__(self) -> None:
        self.players: dict[str, PlayerState] = {
            "seat_a": PlayerState(seat="seat_a", name="seat_a", in_game=True),
            "seat_b": PlayerState(seat="seat_b", name="seat_b", in_game=True),
        }
        self.players["seat_a"].life = 40
        self.players["seat_b"].life = 40
        self.turn_order: list[str] = ["seat_a", "seat_b"]
        self.active_player: str = "seat_a"
        self.turn_sequence: int = 1
        self.revision: int = 1
        self.phase: str = "main"
        self.step: str = "main"
        self.cards: dict[str, CardInstance] = {}
        self.events: list[Event] = []
        self.annotations: list[dict] = []


class _DummyHost:
    def __init__(self) -> None:
        self.state = _DummyState()
        self.card_db = None

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = self.state.cards[object_id]
        ann = getattr(card, "annotations", {}) or {}
        if isinstance(ann, dict) and stat in ann:
            return int(ann[stat])
        return int(getattr(card, stat, 0) or 0)

    def _effective_card_data(self, card: CardInstance) -> dict:
        ann = getattr(card, "annotations", {}) or {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", "") if isinstance(ann, dict) else "",
            "power": str(ann.get("power", 0)) if isinstance(ann, dict) else "0",
            "toughness": str(ann.get("toughness", 0)) if isinstance(ann, dict) else "0",
        }

    def _type_parts(self, type_line: str):
        from quorune.characteristic_evaluation import type_parts

        return type_parts(type_line)

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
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


def _add_card(
    host: _DummyHost,
    *,
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "Creature — Human",
    power: int = 2,
    toughness: int = 2,
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={
            "type_line": type_line,
            "power": power,
            "toughness": toughness,
            "is_creature": "creature" in type_line.lower(),
            "is_land": "land" in type_line.lower(),
        },
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    host.state.cards[object_id] = card
    host.state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(
        zone, []
    ).append(object_id)
    return card


class TestP2Sb199(unittest.TestCase):
    def test_registry_and_wire_spec_p2_sb_199(self) -> None:
        registry = build_default_semantic_choice_registry()
        for op in P2_B5_19_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_type in P2_B5_19_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_19.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        names = {h["card_name"] for h in data["handlers"]}
        self.assertEqual(names, {"Atlantis Attacks", "Aunt May"})
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

    def test_atlantis_attacks_teamwork_validation_and_tap_p2_sb_199(self) -> None:
        host = _DummyHost()
        spell = _add_card(
            host,
            object_id="obj_spell_1",
            ref="card:spell:1",
            name="Atlantis Attacks",
            oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
            zone="stack",
            owner="seat_a",
            type_line="Sorcery",
        )
        c1 = _add_card(
            host,
            object_id="obj_cre_1",
            ref="card:cre:1",
            name="Merfolk One",
            oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
            zone="battlefield",
            owner="seat_a",
            type_line="Creature — Merfolk",
            power=2,
            toughness=2,
        )
        c2 = _add_card(
            host,
            object_id="obj_cre_2",
            ref="card:cre:2",
            name="Merfolk Two",
            oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
            zone="battlefield",
            owner="seat_a",
            type_line="Creature — Merfolk",
            power=3,
            toughness=2,
        )
        id1 = FixedTapCostCandidate(c1.object_id, c1.ref, c1.logical_object_id)
        id2 = FixedTapCostCandidate(c2.object_id, c2.ref, c2.logical_object_id)

        # Insufficient power (2 < 4) must fail TeamworkDeclaration check.
        with self.assertRaises(ValueError):
            validate_atlantis_attacks_teamwork(
                host, "seat_a", spell, declared=True, identities=(id1,)
            )

        decl, selected = validate_atlantis_attacks_teamwork(
            host, "seat_a", spell, declared=True, identities=(id1, id2)
        )
        self.assertIsInstance(decl, TeamworkDeclaration)
        self.assertTrue(decl.declared)
        self.assertEqual(decl.threshold, ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD)
        self.assertEqual(len(selected), 2)

        intent = AtlantisAttacksTeamworkIntent(
            actor="seat_a",
            source_ref=spell.ref,
            source_object_id=spell.object_id,
            declared=True,
            identities=(
                (id1.object_id, id1.object_ref, id1.logical_object_id),
                (id2.object_id, id2.object_ref, id2.logical_object_id),
            ),
            threshold=4,
            turn_sequence=1,
        )
        _, details = execute_creation_intent(host, intent)
        self.assertTrue(details["declared"])
        self.assertTrue(c1.tapped)
        self.assertTrue(c2.tapped)

    def test_atlantis_attacks_modal_single_and_teamwork_both_p2_sb_199(self) -> None:
        host = _DummyHost()
        spell = _add_card(
            host,
            object_id="obj_spell_2",
            ref="card:spell:2",
            name="Atlantis Attacks",
            oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
            zone="stack",
            owner="seat_a",
            type_line="Sorcery",
        )
        perm1 = _add_card(
            host,
            object_id="obj_perm_1",
            ref="card:perm:1",
            name="Sol Ring",
            oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
            zone="battlefield",
            owner="seat_b",
            type_line="Artifact",
            power=0,
            toughness=0,
        )
        perm2 = _add_card(
            host,
            object_id="obj_perm_2",
            ref="card:perm:2",
            name="Bear",
            oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
            zone="battlefield",
            owner="seat_b",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        land = _add_card(
            host,
            object_id="obj_land_1",
            ref="card:land:1",
            name="Island",
            oracle_id=ATLANTIS_ATTACKS_ORACLE_ID,
            zone="battlefield",
            owner="seat_b",
            type_line="Basic Land — Island",
            power=0,
            toughness=0,
        )

        # Without teamwork: choosing both modes via handler must fail.
        registry = build_default_semantic_choice_registry()
        handler = registry.handler_for_operation(ATLANTIS_ATTACKS_OP)
        self.assertIsNotNone(handler)
        item = StackItem(
            ref="stack:atlantis:1",
            stack_id="1",
            label="Atlantis Attacks",
            kind="spell",
            controller="seat_a",
            source_object_id=spell.object_id,
            context={"effects": [{"op": ATLANTIS_ATTACKS_OP, "p2_b5_19_version": 1}]},
        )
        bound = bind_p2_b5_19_effect(host, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(bound, {"modes": [MODE_TOKEN, MODE_BOUNCE]}, host)

        # Lands cannot be bounced.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                bound,
                {"modes": [MODE_BOUNCE], "bounce_target_refs": [land.ref]},
                host,
            )

        # With teamwork: both modes execute in printed order (token + bounce 2 nonlands).
        intent = AtlantisAttacksIntent(
            actor="seat_a",
            source_ref=spell.ref,
            used_teamwork=True,
            modes=(MODE_TOKEN, MODE_BOUNCE),
            token_target_player="seat_a",
            bounce_target_refs=(perm1.ref, perm2.ref),
            turn_sequence=1,
        )
        _, details = execute_creation_intent(host, intent)
        self.assertTrue(details["used_teamwork"])
        self.assertEqual(details["modes"], [MODE_TOKEN, MODE_BOUNCE])
        tok_info = details["created_token"]
        self.assertIsNotNone(tok_info)
        self.assertEqual(tok_info["name"], "Leviathan")
        self.assertEqual(tok_info["power"], 6)
        self.assertEqual(tok_info["toughness"], 5)
        self.assertEqual(tok_info["colors"], ["U"])
        self.assertIn("hexproof", tok_info["keywords"])
        self.assertEqual(perm1.zone, "hand")
        self.assertEqual(perm2.zone, "hand")
        self.assertEqual(land.zone, "battlefield")

    def test_aunt_may_etb_life_and_spider_counter_p2_sb_199(self) -> None:
        host = _DummyHost()
        aunt_may = _add_card(
            host,
            object_id="obj_aunt_may",
            ref="card:aunt_may:1",
            name="Aunt May",
            oracle_id=AUNT_MAY_ORACLE_ID,
            zone="battlefield",
            owner="seat_a",
            type_line="Legendary Creature — Human Citizen",
            power=0,
            toughness=2,
        )
        human = _add_card(
            host,
            object_id="obj_human_1",
            ref="card:human:1",
            name="Citizen",
            oracle_id=AUNT_MAY_ORACLE_ID,
            zone="battlefield",
            owner="seat_a",
            type_line="Creature — Human",
            power=1,
            toughness=1,
        )
        spider = _add_card(
            host,
            object_id="obj_spider_1",
            ref="card:spider:1",
            name="Spider-Hero",
            oracle_id=AUNT_MAY_ORACLE_ID,
            zone="battlefield",
            owner="seat_a",
            type_line="Creature — Spider Hero",
            power=2,
            toughness=2,
        )
        opp_spider = _add_card(
            host,
            object_id="obj_opp_spider",
            ref="card:spider:opp",
            name="Opponent Spider",
            oracle_id=AUNT_MAY_ORACLE_ID,
            zone="battlefield",
            owner="seat_b",
            type_line="Creature — Spider",
            power=1,
            toughness=3,
        )

        # Does not trigger for self or opponent's creature.
        self.assertFalse(should_trigger_aunt_may(host, aunt_may, aunt_may))
        self.assertFalse(should_trigger_aunt_may(host, aunt_may, opp_spider))
        self.assertTrue(should_trigger_aunt_may(host, aunt_may, human))
        self.assertTrue(should_trigger_aunt_may(host, aunt_may, spider))

        # Non-Spider: gain 1 life, no +1/+1 counter.
        _, d_human = execute_creation_intent(
            host,
            AuntMayEtbIntent(
                actor="seat_a",
                source_ref=aunt_may.ref,
                entering_ref=human.ref,
                entering_object_id=human.object_id,
                turn_sequence=1,
            ),
        )
        self.assertEqual(d_human["life_gained"], 1)
        self.assertFalse(d_human["is_spider"])
        self.assertFalse(d_human["counter_added"])
        self.assertEqual(host.state.players["seat_a"].life, 41)
        self.assertEqual(getattr(human, "counters", {}).get("+1/+1", 0), 0)

        # Spider: gain 1 life AND +1/+1 counter on it.
        _, d_spider = execute_creation_intent(
            host,
            AuntMayEtbIntent(
                actor="seat_a",
                source_ref=aunt_may.ref,
                entering_ref=spider.ref,
                entering_object_id=spider.object_id,
                turn_sequence=1,
            ),
        )
        self.assertEqual(d_spider["life_gained"], 1)
        self.assertTrue(d_spider["is_spider"])
        self.assertTrue(d_spider["counter_added"])
        self.assertEqual(host.state.players["seat_a"].life, 42)
        self.assertEqual(spider.counters.get("+1/+1", 0), 1)

        # Verify handler registration op roundtrip.
        self.assertEqual(
            build_default_semantic_choice_registry().handler_for_operation(AUNT_MAY_OP).operation,
            AUNT_MAY_OP,
        )


if __name__ == "__main__":
    unittest.main()
