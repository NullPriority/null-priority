"""Focused Stage B unit tests for P2 Batch 6 ``p2-sb-259`` (``p2-b6-19``).

Cards verified:
- Kaervek, the Punisher (``fa9a6083-75ab-41ae-b607-39d21d9a3d3a``)
- Laughing Jasper Flint (``bd7c5a8b-cf62-41e1-a664-b16e3e5d142b``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.mana_casting_kaervek_laughing_choices import (
    KaervekCastCopyChoiceHandler,
    KaervekThePunisherChoiceHandler,
    LaughingJasperFlintChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.mana_casting_kaervek_laughing_runtime import (
    JASPER_UPKEEP_CAPABILITY,
    JASPER_EVENT,
    JASPER_NAME,
    JASPER_OP,
    JASPER_ORACLE_ID,
    JASPER_STATIC_CAPABILITY,
    KAERVEK_CAPABILITY,
    KAERVEK_CAST_COPY_OP,
    KAERVEK_DECISION_CAST,
    KAERVEK_DECISION_DECLINE,
    KAERVEK_EVENT,
    KAERVEK_LIFE_LOSS,
    KAERVEK_NAME,
    KAERVEK_OP,
    KAERVEK_ORACLE_ID,
    KaervekThePunisherIntent,
    LaughingJasperFlintIntent,
    count_controlled_outlaws,
    effective_subtypes_for_jasper,
    is_crime,
    jasper_any_type_mana_allowed,
    jasper_exiled_card_castable,
    legal_graveyard_black_cards,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

_WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b6_19.json"
)


class _DummySink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db
        self._event_counter = 0

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self._event_counter += 1
        self.state.events.append(
            Event(
                event_id=self._event_counter,
                revision=self._event_counter,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.turn_order[0],
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players: dict[str, PlayerState] = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        ps.zones.setdefault("library", [])
        ps.zones.setdefault("hand", [])
        ps.zones.setdefault("battlefield", [])
        ps.zones.setdefault("graveyard", [])
        ps.zones.setdefault("exile", [])
        ps.zones.setdefault("stack", [])
        players[seat] = ps
    state = GameState(
        game_id="test_p2_sb_259",
        config=GameConfig(seed=259),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = 3
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=f"obj:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb259(unittest.TestCase):
    def test_wire_spec_and_registry_wiring_p2_sb_259(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(handler_names, {KAERVEK_NAME, JASPER_NAME})

        db = CardDatabase(resolve_pinned_card_db())
        kaervek_rec = db.by_oracle_id(KAERVEK_ORACLE_ID)
        jasper_rec = db.by_oracle_id(JASPER_ORACLE_ID)
        self.assertEqual(kaervek_rec.name, KAERVEK_NAME)
        self.assertEqual(jasper_rec.name, JASPER_NAME)

        # Every node exact_material must appear verbatim in DB oracle_text.
        for handler in spec["handlers"]:
            rec = db.lookup(handler["card_name"])
            for node in handler["nodes"]:
                self.assertIn(node["match"]["exact_material"], rec.oracle_text)

        registry = default_semantic_choice_registry()
        self.assertIn(KAERVEK_OP, registry.operations)
        self.assertIn(KAERVEK_CAST_COPY_OP, registry.operations)
        self.assertIn(JASPER_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(KAERVEK_OP), KaervekThePunisherChoiceHandler
        )
        self.assertIsInstance(
            registry.handler_for_operation(KAERVEK_CAST_COPY_OP), KaervekCastCopyChoiceHandler
        )
        self.assertIsInstance(
            registry.handler_for_operation(JASPER_OP), LaughingJasperFlintChoiceHandler
        )
        self.assertIn(KaervekThePunisherIntent, CREATION_INTENT_TYPES)
        self.assertIn(LaughingJasperFlintIntent, CREATION_INTENT_TYPES)

    def test_kaervek_crime_and_black_graveyard_filter_p2_sb_259(self) -> None:
        state = _make_state()
        sink = _DummySink(state)
        opp_perm = _add_card(
            state,
            object_id="10",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Opp Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Goblin"},
        )
        opp_gy = _add_card(
            state,
            object_id="11",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Opp GY Card",
            zone="graveyard",
            owner="p2",
        )
        self.assertTrue(is_crime(sink, "p1", target_seat="p2"))
        self.assertFalse(is_crime(sink, "p1", target_seat="p1"))
        self.assertTrue(is_crime(sink, "p1", target_ref=opp_perm.ref))
        self.assertTrue(is_crime(sink, "p1", target_ref=opp_gy.ref))

        black_card = _add_card(
            state,
            object_id="12",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Dark Ritual",
            zone="graveyard",
            owner="p1",
            annotations={"type_line": "Instant", "colors": ["B"]},
        )
        _add_card(
            state,
            object_id="13",
            oracle_id="bd7c5a8b-cf62-41e1-a664-b16e3e5d142b",
            printed_name="Red Shock",
            zone="graveyard",
            owner="p1",
            annotations={"type_line": "Instant", "colors": ["R"]},
        )
        legal = legal_graveyard_black_cards(sink, "p1")
        self.assertEqual(legal, (black_card.ref,))

    def test_kaervek_choice_flow_and_cast_permanent_copy_p2_sb_259(self) -> None:
        state = _make_state()
        sink = _DummySink(state)
        state.players["p1"].life = 40
        target_card = _add_card(
            state,
            object_id="20",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Black Creature",
            zone="graveyard",
            owner="p1",
            annotations={"type_line": "Creature — Zombie", "colors": ["B"]},
        )
        item = StackItem(
            ref="stack:kaervek_trig",
            stack_id="kaervek_trig",
            label="Kaervek trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id="1",
            card_object_id=None,
            context={"effects": []},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": KAERVEK_OP, "controller": "p1"}
        )
        h1 = KaervekThePunisherChoiceHandler()
        prep1 = h1.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        comp1 = h1.complete(sink, item, bound, prep1.request, target_card.ref)
        self.assertEqual(len(comp1.prepend_effects), 1)
        follow_eff = dict(comp1.prepend_effects[0])

        h2 = KaervekCastCopyChoiceHandler()
        prep2 = h2.prepare(sink, item, follow_eff)
        self.assertIsNotNone(prep2.request)
        comp2 = h2.complete(sink, item, follow_eff, prep2.request, KAERVEK_DECISION_CAST)
        self.assertEqual(len(comp2.intents), 1)

        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["exiled"])
        self.assertTrue(details["copied"])
        self.assertTrue(details["cast_copy"])
        self.assertTrue(details["becomes_token"])
        self.assertEqual(details["life_lost"], KAERVEK_LIFE_LOSS)
        self.assertEqual(target_card.zone, "exile")
        self.assertEqual(state.players["p1"].life, 38)
        self.assertEqual(len(state.stack), 1)
        self.assertTrue(state.stack[0].context["becomes_token"])
        self.assertEqual(state.events[-1].code, KAERVEK_EVENT)

    def test_kaervek_decline_cast_keeps_life_and_exiles_p2_sb_259(self) -> None:
        state = _make_state()
        sink = _DummySink(state)
        state.players["p1"].life = 40
        target_card = _add_card(
            state,
            object_id="21",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Black Sorcery",
            zone="graveyard",
            owner="p1",
            annotations={"type_line": "Sorcery", "colors": ["B"]},
        )
        intent = KaervekThePunisherIntent(
            controller="p1",
            source_ref="stack:k_decline",
            target_card_ref=target_card.ref,
            cast_copy=False,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["exiled"])
        self.assertTrue(details["copied"])
        self.assertFalse(details["cast_copy"])
        self.assertEqual(details["life_lost"], 0)
        self.assertEqual(state.players["p1"].life, 40)
        self.assertEqual(target_card.zone, "exile")
        self.assertEqual(len(state.stack), 0)

        h2 = KaervekCastCopyChoiceHandler()
        item = StackItem(
            ref="stack:k_decline",
            stack_id="k_decline",
            label="Kaervek cast",
            kind="triggered_ability",
            controller="p1",
            source_object_id="1",
            card_object_id=None,
            context={"effects": []},
        )
        eff = {
            "op": KAERVEK_CAST_COPY_OP,
            "controller": "p1",
            "target_card_ref": target_card.ref,
        }
        prep = h2.prepare(sink, item, eff)
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, eff, prep.request, "invalid_option")
        self.assertEqual(KAERVEK_DECISION_DECLINE, "decline")

    def test_jasper_stolen_creatures_are_mercenaries_and_outlaws_p2_sb_259(self) -> None:
        state = _make_state()
        sink = _DummySink(state)
        _add_card(
            state,
            object_id="30",
            oracle_id=JASPER_ORACLE_ID,
            printed_name=JASPER_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Legendary Creature — Lizard Rogue"},
        )
        stolen = _add_card(
            state,
            object_id="31",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Stolen Bear",
            zone="battlefield",
            owner="p2",
            controller="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        own_bear = _add_card(
            state,
            object_id="32",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Own Bear",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        self.assertIn("mercenary", effective_subtypes_for_jasper(sink, stolen, "p1"))
        self.assertIn("bear", effective_subtypes_for_jasper(sink, stolen, "p1"))
        self.assertNotIn("mercenary", effective_subtypes_for_jasper(sink, own_bear, "p1"))
        # Jasper (Rogue) + stolen Bear (Mercenary) = 2 outlaws.
        self.assertEqual(count_controlled_outlaws(sink, "p1"), 2)
        self.assertTrue(JASPER_STATIC_CAPABILITY.startswith("static."))
        self.assertTrue(JASPER_UPKEEP_CAPABILITY.startswith("trigger."))

    def test_jasper_upkeep_exile_and_any_type_mana_permission_p2_sb_259(self) -> None:
        state = _make_state(("p1", "p2", "p3"))
        sink = _DummySink(state)
        _add_card(
            state,
            object_id="40",
            oracle_id=JASPER_ORACLE_ID,
            printed_name=JASPER_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Legendary Creature — Lizard Rogue"},
        )
        _add_card(
            state,
            object_id="41",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Stolen Elf",
            zone="battlefield",
            owner="p2",
            controller="p1",
            annotations={"type_line": "Creature — Elf"},
        )
        lib_a = _add_card(
            state,
            object_id="50",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Opp Spell A",
            zone="library",
            owner="p2",
            annotations={"type_line": "Instant"},
        )
        lib_b = _add_card(
            state,
            object_id="51",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Opp Spell B",
            zone="library",
            owner="p2",
            annotations={"type_line": "Creature — Goblin"},
        )
        lib_c = _add_card(
            state,
            object_id="52",
            oracle_id="fa9a6083-75ab-41ae-b607-39d21d9a3d3a",
            printed_name="Opp Spell C",
            zone="library",
            owner="p2",
            annotations={"type_line": "Sorcery"},
        )

        item = StackItem(
            ref="stack:jasper_upkeep",
            stack_id="jasper_upkeep",
            label="Jasper upkeep",
            kind="triggered_ability",
            controller="p1",
            source_object_id="40",
            card_object_id=None,
            context={"effects": []},
        )
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": JASPER_OP, "controller": "p1"}
        )
        self.assertEqual(bound["outlaw_count"], 2)

        handler = LaughingJasperFlintChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, bound, prep.request, "p2")
        self.assertEqual(len(comp.intents), 1)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["exiled_count"], 2)
        self.assertEqual(lib_a.zone, "exile")
        self.assertEqual(lib_b.zone, "exile")
        self.assertEqual(lib_c.zone, "library")
        self.assertTrue(jasper_exiled_card_castable(sink, "p1", lib_a.ref, turn_sequence=3))
        self.assertTrue(jasper_any_type_mana_allowed(sink, "p1", lib_b.ref, turn_sequence=3))
        self.assertFalse(jasper_exiled_card_castable(sink, "p1", lib_a.ref, turn_sequence=4))
        self.assertEqual(state.events[-1].code, JASPER_EVENT)


if __name__ == "__main__":
    unittest.main()
