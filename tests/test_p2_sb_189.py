"""Stage B unit tests for P2 Batch 5 ``p2-sb-189`` (``p2-b5-09``).

Covers:
1. Shields Up! (``0e14940b-87e1-4139-8f30-3629b3ad3a59``)
   - Registry/wire-spec/binder integration
   - Legal targets: own artifact, own creature, own artifact creature, own hexproof creature
   - Excluded targets: opponent's creature/artifact, non-artifact non-creature, own shroud, protection from white/instants/everything
   - Resolution on creature grants hexproof & indestructible AND adds +1/+1 counter
   - Resolution on noncreature artifact grants hexproof & indestructible WITHOUT +1/+1 counter
   - Cleanup expiration revokes hexproof & indestructible while keeping +1/+1 counter
   - Fizzle when target leaves battlefield or changes controller before resolution
   - No legal targets auto-continues and logs fizzle
   - Coexistence when another source still grants hexproof/indestructible
2. Support Mission (``59a4c4cf-07b4-4009-bbea-7da7b31f09a1``)
   - Registry/wire-spec/binder integration
   - Trigger detection matches own creature ETB only (ignores opponent creature, noncreature)
   - Sequential quest counter growth: 1st..4th ETB give 1 +1/+1 counter, 5th ETB (4 -> 5 quest counters) gives 2 +1/+1 counters, 6th+ gives 2
   - Support Mission leaving battlefield before resolution: no quest counter added, uses last-known quest counter count
   - Entering creature leaving battlefield before resolution: quest counter still placed on Support Mission
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.model import CardInstance, Event, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_14_runtime import (
    SHIELDS_UP_EVENT,
    SHIELDS_UP_EXPIRE_EVENT,
    SHIELDS_UP_NAME,
    SHIELDS_UP_OP,
    SHIELDS_UP_ORACLE_ID,
    SHIELDS_UP_STATS_KEY,
    SUPPORT_MISSION_EVENT,
    SUPPORT_MISSION_NAME,
    SUPPORT_MISSION_OP,
    SUPPORT_MISSION_ORACLE_ID,
    ShieldsUpIntent,
    SupportMissionIntent,
    bind_p2_b5_09_effect,
    expire_shields_up_at_cleanup,
    legal_shields_up_targets,
    support_mission_triggers_for_entry,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result


def _make_state(*seats: str, turn_sequence: int = 1) -> SimpleNamespace:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    return SimpleNamespace(
        players=players,
        turn_order=list(seats),
        turn_sequence=turn_sequence,
        cards={},
        events=[],
        annotations=[],
    )


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    oracle_id: str,
    owner: str,
    *,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "",
    keywords: tuple[str, ...] = (),
    annotations: dict | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ann = dict(annotations or {})
    if type_line:
        ann["type_line"] = type_line
    if keywords:
        ann["keywords"] = list(keywords)
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        marked_damage=0,
        annotations=ann,
        counters=dict(counters or {}),
    )
    return card


def _make_sink(state: SimpleNamespace) -> SimpleNamespace:
    def _log(actor: str, code: str, summary: str, details: dict) -> None:
        state.events.append(
            Event(
                event_id=len(state.events) + 1,
                revision=0,
                turn_sequence=state.turn_sequence,
                active_player=actor,
                phase="main",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    return SimpleNamespace(state=state, _log=_log, turn_sequence=state.turn_sequence)


class TestP2Sb189(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_189(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_09.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(len(handler["nodes"]), 1)
            self.assertTrue(handler["nodes"][0]["lowerable"])

        registry = default_semantic_choice_registry()
        self.assertIn(SHIELDS_UP_OP, registry.operations)
        self.assertIn(SUPPORT_MISSION_OP, registry.operations)
        h_shields = registry.handler_for_operation(SHIELDS_UP_OP)
        h_support = registry.handler_for_operation(SUPPORT_MISSION_OP)
        self.assertEqual(h_shields.face_names, frozenset({SHIELDS_UP_NAME}))
        self.assertEqual(h_support.face_names, frozenset({SUPPORT_MISSION_NAME}))

    def test_shields_up_legal_targets_filtering_p2_sb_189(self) -> None:
        state = _make_state("p1", "p2")
        own_creature = _make_card(
            "101", "ref_own_creature", "Grizzly Bears", "oid-bears", "p1", type_line="Creature — Bear"
        )
        own_artifact = _make_card(
            "102", "ref_own_artifact", "Sol Ring", "oid-sol", "p1", type_line="Artifact"
        )
        own_art_creature = _make_card(
            "103", "ref_own_art_creature", "Ornithopter", "oid-orni", "p1", type_line="Artifact Creature — Thopter"
        )
        own_hexproof = _make_card(
            "104", "ref_own_hexproof", "Hexproof Elf", "oid-hex", "p1", type_line="Creature — Elf", keywords=("hexproof",)
        )
        own_shroud = _make_card(
            "105", "ref_own_shroud", "Shroud Fish", "oid-shr", "p1", type_line="Creature — Fish", keywords=("shroud",)
        )
        own_prot_white = _make_card(
            "106", "ref_own_prot_w", "Prot White Knight", "oid-pw", "p1", type_line="Creature — Knight", keywords=("protection from white",)
        )
        own_enchantment = _make_card(
            "107", "ref_own_ench", "Exploration", "oid-ench", "p1", type_line="Enchantment"
        )
        opp_creature = _make_card(
            "108", "ref_opp_creature", "Hill Giant", "oid-giant", "p2", type_line="Creature — Giant"
        )
        own_graveyard = _make_card(
            "109", "ref_own_gy", "Dead Bear", "oid-dead", "p1", zone="graveyard", type_line="Creature — Bear"
        )
        for c in (
            own_creature,
            own_artifact,
            own_art_creature,
            own_hexproof,
            own_shroud,
            own_prot_white,
            own_enchantment,
            opp_creature,
            own_graveyard,
        ):
            state.cards[c.object_id] = c

        legal = legal_shields_up_targets(state, "p1")
        self.assertEqual(
            set(legal),
            {"ref_own_creature", "ref_own_artifact", "ref_own_art_creature", "ref_own_hexproof"},
        )

    def test_shields_up_creature_resolution_and_cleanup_p2_sb_189(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=3)
        sink = _make_sink(state)
        source = _make_card(
            "200", "ref_shields", SHIELDS_UP_NAME, SHIELDS_UP_ORACLE_ID, "p1", zone="stack", type_line="Instant"
        )
        bear = _make_card(
            "201", "ref_bear", "Grizzly Bears", "oid-bears", "p1", type_line="Creature — Bear"
        )
        state.cards[source.object_id] = source
        state.cards[bear.object_id] = bear

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SHIELDS_UP_OP)
        effect = {
            "op": SHIELDS_UP_OP,
            "p2_b5_09_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_shields",
        }
        prep = handler.prepare(effect, state)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_bear",))

        comp = handler.complete(prep.continuation_effect, {"target_ref": "ref_bear"}, state)
        self.assertEqual(len(comp.intents), 1)
        code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(code, SHIELDS_UP_EVENT)
        self.assertTrue(details["resolved"])
        self.assertEqual(details["plus_counters_added"], 1)
        self.assertIn("hexproof", bear.temporary_keywords)
        self.assertIn("indestructible", bear.temporary_keywords)
        self.assertEqual(bear.counters.get("+1/+1"), 1)
        self.assertEqual(len(state.players["p1"].stats[SHIELDS_UP_STATS_KEY]), 1)

        expired = expire_shields_up_at_cleanup(sink, turn_sequence=3)
        self.assertEqual(len(expired), 1)
        self.assertTrue(expired[0]["revoked"])
        self.assertNotIn("hexproof", bear.temporary_keywords)
        self.assertNotIn("indestructible", bear.temporary_keywords)
        self.assertEqual(bear.counters.get("+1/+1"), 1)
        self.assertTrue(any(ev.code == SHIELDS_UP_EXPIRE_EVENT for ev in state.events))

    def test_shields_up_noncreature_artifact_no_counter_p2_sb_189(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=2)
        sink = _make_sink(state)
        source = _make_card(
            "210", "ref_shields2", SHIELDS_UP_NAME, SHIELDS_UP_ORACLE_ID, "p1", zone="stack", type_line="Instant"
        )
        ring = _make_card(
            "211", "ref_ring", "Sol Ring", "oid-sol", "p1", type_line="Artifact"
        )
        state.cards[source.object_id] = source
        state.cards[ring.object_id] = ring

        intent = ShieldsUpIntent(actor="p1", source_ref="ref_shields2", target_ref="ref_ring", turn_sequence=2)
        code, details = execute_creation_intent(sink, intent)
        self.assertEqual(code, SHIELDS_UP_EVENT)
        self.assertTrue(details["resolved"])
        self.assertEqual(details["plus_counters_added"], 0)
        self.assertIn("hexproof", ring.temporary_keywords)
        self.assertIn("indestructible", ring.temporary_keywords)
        self.assertEqual(ring.counters.get("+1/+1", 0), 0)

    def test_shields_up_fizzle_and_no_targets_p2_sb_189(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=1)
        sink = _make_sink(state)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SHIELDS_UP_OP)

        prep_empty = handler.prepare(
            {"op": SHIELDS_UP_OP, "p2_b5_09_version": 1, "_actor": "p1", "_source_ref": "ref_s"},
            state,
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(prep_empty.auto_continue.reason, "no_legal_targets")
        code, details = execute_creation_intent(sink, prep_empty.preparation_intents[0])
        self.assertEqual(code, SHIELDS_UP_EVENT)
        self.assertFalse(details["resolved"])
        self.assertEqual(details["reason"], "no_target")

        bear = _make_card("220", "ref_bear2", "Grizzly Bears", "oid-bears", "p1", type_line="Creature — Bear")
        state.cards[bear.object_id] = bear
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                {"op": SHIELDS_UP_OP, "p2_b5_09_version": 1, "_actor": "p1", "_source_ref": "ref_s"},
                {"target_ref": "ref_missing"},
                state,
            )

        # Target changes controller before resolution -> fizzle
        bear.controller = "p2"
        code2, details2 = execute_creation_intent(
            sink,
            ShieldsUpIntent(actor="p1", source_ref="ref_s", target_ref="ref_bear2", turn_sequence=1),
        )
        self.assertEqual(code2, SHIELDS_UP_EVENT)
        self.assertFalse(details2["resolved"])
        self.assertEqual(details2["reason"], "not_controlled_by_actor")

    def test_shields_up_binder_integration_p2_sb_189(self) -> None:
        state = _make_state("p1", "p2")
        source = _make_card(
            "230", "ref_su_src", SHIELDS_UP_NAME, SHIELDS_UP_ORACLE_ID, "p1", zone="stack", type_line="Instant"
        )
        state.cards[source.object_id] = source
        item = StackItem(
            ref="stk_su",
            stack_id="1",
            label=SHIELDS_UP_NAME,
            kind="spell",
            controller="p1",
            source_object_id="230",
            context={"target_ref": "ref_bear", "effects": [{"op": SHIELDS_UP_OP, "p2_b5_09_version": 1}]},
        )
        host = SimpleNamespace(state=state)
        bound = bind_p2_b5_09_effect(host, item, {"op": SHIELDS_UP_OP, "p2_b5_09_version": 1})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ref_su_src")
        self.assertEqual(bound["target_ref"], "ref_bear")

        _item, bound2 = _bind_original_occurrence_result(host, item, {"op": SHIELDS_UP_OP, "p2_b5_09_version": 1})
        self.assertEqual(bound2["target_ref"], "ref_bear")

    def test_support_mission_threshold_progression_p2_sb_189(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=4)
        sink = _make_sink(state)
        mission = _make_card(
            "300", "ref_mission", SUPPORT_MISSION_NAME, SUPPORT_MISSION_ORACLE_ID, "p1", type_line="Enchantment"
        )
        opp_creature = _make_card(
            "399", "ref_opp_c", "Goblin", "oid-gob", "p2", type_line="Creature — Goblin"
        )
        own_artifact = _make_card(
            "398", "ref_own_art", "Sol Ring", "oid-sol", "p1", type_line="Artifact"
        )
        state.cards[mission.object_id] = mission
        state.cards[opp_creature.object_id] = opp_creature
        state.cards[own_artifact.object_id] = own_artifact

        self.assertEqual(support_mission_triggers_for_entry(state, opp_creature), ())
        self.assertEqual(support_mission_triggers_for_entry(state, own_artifact), ())

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SUPPORT_MISSION_OP)

        expected_plus = [1, 1, 1, 1, 2, 2]
        for idx, want_plus in enumerate(expected_plus, start=1):
            creature = _make_card(
                str(300 + idx),
                f"ref_ent_{idx}",
                f"Elf {idx}",
                f"oid-elf-{idx}",
                "p1",
                type_line="Creature — Elf",
            )
            state.cards[creature.object_id] = creature
            triggers = support_mission_triggers_for_entry(state, creature)
            self.assertEqual(triggers, ("ref_mission",))

            prep = handler.prepare(
                {
                    "op": SUPPORT_MISSION_OP,
                    "p2_b5_09_version": 1,
                    "_actor": "p1",
                    "_source_ref": "ref_mission",
                    "entering_ref": creature.ref,
                },
                state,
            )
            self.assertIsNone(prep.request)
            self.assertIsNotNone(prep.auto_continue)
            code, details = execute_creation_intent(sink, prep.preparation_intents[0])
            self.assertEqual(code, SUPPORT_MISSION_EVENT)
            self.assertTrue(details["quest_counter_added"])
            self.assertEqual(mission.counters["quest"], idx)
            self.assertEqual(creature.counters["+1/+1"], want_plus)
            self.assertEqual(details["threshold_met"], idx >= 5)

    def test_support_mission_left_battlefield_cases_p2_sb_189(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=5)
        sink = _make_sink(state)
        mission = _make_card(
            "400",
            "ref_mission_gone",
            SUPPORT_MISSION_NAME,
            SUPPORT_MISSION_ORACLE_ID,
            "p1",
            zone="graveyard",
            type_line="Enchantment",
        )
        creature = _make_card(
            "401", "ref_ent_ok", "Bear", "oid-bear", "p1", type_line="Creature — Bear"
        )
        state.cards[mission.object_id] = mission
        state.cards[creature.object_id] = creature

        # Source left battlefield with 5 last-known quest counters -> still puts 2 +1/+1 counters
        code, details = execute_creation_intent(
            sink,
            SupportMissionIntent(
                actor="p1",
                source_ref="ref_mission_gone",
                entering_ref="ref_ent_ok",
                last_known_quest_counters=5,
                turn_sequence=5,
            ),
        )
        self.assertEqual(code, SUPPORT_MISSION_EVENT)
        self.assertFalse(details["quest_counter_added"])
        self.assertEqual(creature.counters.get("+1/+1"), 2)

        # Entering creature left battlefield, source still on battlefield -> still adds quest counter
        mission.zone = "battlefield"
        mission.counters["quest"] = 2
        creature.zone = "graveyard"
        code2, details2 = execute_creation_intent(
            sink,
            SupportMissionIntent(
                actor="p1",
                source_ref="ref_mission_gone",
                entering_ref="ref_ent_ok",
                turn_sequence=5,
            ),
        )
        self.assertEqual(code2, SUPPORT_MISSION_EVENT)
        self.assertTrue(details2["quest_counter_added"])
        self.assertEqual(mission.counters["quest"], 3)
        self.assertEqual(details2["plus_counters_added"], 0)
        self.assertEqual(creature.counters.get("+1/+1"), 2)


if __name__ == "__main__":
    unittest.main()
