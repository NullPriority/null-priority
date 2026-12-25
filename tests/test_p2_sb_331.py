"""Tests for P2 Stage B batch ``p2-sb-331`` (bundle ``p2-b7-31``).

Cards:
1. Pack Mastiff (``f62d4437-bac6-49c8-9aeb-07de78551df7``)
2. Wakeroot Elemental (``edc6db57-3519-4649-9c4a-5cf264cce26f``)
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_15_runtime import (
    PACK_MASTIFF_CAPABILITY,
    PACK_MASTIFF_EVENT,
    PACK_MASTIFF_NAME,
    PACK_MASTIFF_OP,
    PACK_MASTIFF_STATS_KEY,
    WAKEROOT_ELEMENTAL_CAPABILITY,
    WAKEROOT_ELEMENTAL_EVENT,
    WAKEROOT_ELEMENTAL_NAME,
    WAKEROOT_ELEMENTAL_OP,
    WAKEROOT_ELEMENTAL_STATS_KEY,
    bind_p2_b7_31_effect,
    pack_mastiff_power_bonus_this_turn,
    wakeroot_elemental_animation_active,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

PACK_MASTIFF_OID = "f62d4437-bac6-49c8-9aeb-07de78551df7"
WAKEROOT_ELEMENTAL_OID = "edc6db57-3519-4649-9c4a-5cf264cce26f"
FOREST_OID = "b34bb2dc-c1af-4627-b0b0-6a9c64b0a2c5"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_31.json"
)


def _strip_reminder_text(text: str) -> str:
    stripped = re.sub(r"\s*\([^)]*\)", "", text)
    return re.sub(r"[ \t]+", " ", stripped).strip()


class _FakeHost:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or actor,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 3) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-331",
        config=GameConfig(),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
        active_player="p1",
        turn_sequence=turn_sequence,
        phase="main1",
        step="main1",
    )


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
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    context_extra: dict | None = None,
) -> StackItem:
    return _build_effect_stack_item(
        ref=ref, stack_id=stack_id, label=label, kind="activated_ability",
        controller=controller, source_object_id=source_object_id,
        op=op, effect_fields={"player": "$controller"}, extra_context=context_extra,
    )


class TestP2Sb331(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def _forest_oid(self) -> str:
        rec = self.db.lookup("Forest")
        self.assertIsNotNone(rec)
        return rec.oracle_id

    def _grizzly_bears_oid(self) -> str:
        rec = self.db.lookup("Grizzly Bears")
        self.assertIsNotNone(rec)
        return rec.oracle_id

    def test_wire_spec_matches_db_and_registry_p2_sb_331(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        expected = {
            PACK_MASTIFF_NAME: (PACK_MASTIFF_OID, PACK_MASTIFF_OP, PACK_MASTIFF_CAPABILITY),
            WAKEROOT_ELEMENTAL_NAME: (
                WAKEROOT_ELEMENTAL_OID,
                WAKEROOT_ELEMENTAL_OP,
                WAKEROOT_ELEMENTAL_CAPABILITY,
            ),
        }
        seen: set[str] = set()
        for handler_spec in spec["handlers"]:
            self.assertNotIn("oracle_id", handler_spec)
            self.assertNotIn("oracle_text_hash", handler_spec)
            name = handler_spec["card_name"]
            seen.add(name)
            oid, op, cap = expected[name]
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.name, name)

            node = handler_spec["nodes"][0]
            self.assertEqual(
                node["match"]["exact_material"],
                _strip_reminder_text(rec.oracle_text),
            )
            self.assertEqual(node["kind"], "activated_ability")
            self.assertEqual(node["active_zone"], "battlefield")
            self.assertTrue(node["lowerable"])
            self.assertEqual(node["effects"][0]["op"], op)
            self.assertIn(cap, node["capability_deps"])

            handler = self.registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.rule_references)
            self.assertTrue(handler.capability_dependencies)

        self.assertEqual(seen, set(expected.keys()))

    def test_pack_mastiff_pumps_only_controlled_named_creatures_and_stacks_p2_sb_331(
        self,
    ) -> None:
        state = _make_state(turn_sequence=4)
        host = _FakeHost(state, self.db)

        m1 = _add_card(
            state,
            object_id="1",
            ref="obj:m1",
            oracle_id=PACK_MASTIFF_OID,
            printed_name="Pack Mastiff",
            zone="battlefield",
            owner="p1",
        )
        m2 = _add_card(
            state,
            object_id="2",
            ref="obj:m2",
            oracle_id=PACK_MASTIFF_OID,
            printed_name="Pack Mastiff",
            zone="battlefield",
            owner="p1",
        )
        clone = _add_card(
            state,
            object_id="3",
            ref="obj:clone",
            oracle_id=self._grizzly_bears_oid(),
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            annotations={"name_override": "Pack Mastiff"},
        )
        other_creature = _add_card(
            state,
            object_id="4",
            ref="obj:bear",
            oracle_id=self._grizzly_bears_oid(),
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        opp_mastiff = _add_card(
            state,
            object_id="5",
            ref="obj:opp_m",
            oracle_id=PACK_MASTIFF_OID,
            printed_name="Pack Mastiff",
            zone="battlefield",
            owner="p2",
        )
        graveyard_mastiff = _add_card(
            state,
            object_id="6",
            ref="obj:gy_m",
            oracle_id=PACK_MASTIFF_OID,
            printed_name="Pack Mastiff",
            zone="graveyard",
            owner="p1",
        )

        item = _make_stack_item(
            ref="stack:pm-1",
            stack_id="101",
            label="Pack Mastiff activated ability",
            controller="p1",
            source_object_id=m1.object_id,
            op=PACK_MASTIFF_OP,
        )
        bound = bind_p2_b7_31_effect(host, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        handler = self.registry.handler_for_operation(PACK_MASTIFF_OP)

        # Activate twice in the same turn; effects stack (+2/+0).
        for _ in range(2):
            prep = handler.prepare(host, item, bound)
            self.assertIsNone(prep.request)
            self.assertIsNotNone(prep.auto_continue)
            self.assertFalse(prep.continuation_effect)
            self.assertEqual(len(prep.preparation_intents), 1)
            execute_creation_intent(host, prep.preparation_intents[0])

        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, m1.ref), 2)
        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, m2.ref), 2)
        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, clone.ref), 2)
        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, other_creature.ref), 0)
        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, opp_mastiff.ref), 0)
        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, graveyard_mastiff.ref), 0)

        # Next turn: until-end-of-turn bonus expires.
        state.turn_sequence = 5
        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, m1.ref), 0)
        self.assertEqual(pack_mastiff_power_bonus_this_turn(host, m2.ref), 0)

        # Stats and events recorded.
        stats = state.players["p1"].stats[PACK_MASTIFF_STATS_KEY]
        self.assertEqual(len(stats), 2)
        self.assertEqual(stats[0]["affected_count"], 3)
        self.assertTrue(any(ev.code == PACK_MASTIFF_EVENT for ev in state.events))

    def test_wakeroot_elemental_untaps_and_animates_land_permanently_p2_sb_331(
        self,
    ) -> None:
        state = _make_state(turn_sequence=2)
        host = _FakeHost(state, self.db)

        wakeroot = _add_card(
            state,
            object_id="10",
            ref="obj:wakeroot",
            oracle_id=WAKEROOT_ELEMENTAL_OID,
            printed_name="Wakeroot Elemental",
            zone="battlefield",
            owner="p1",
        )
        forest = _add_card(
            state,
            object_id="11",
            ref="obj:forest1",
            oracle_id=self._forest_oid(),
            printed_name="Forest",
            zone="battlefield",
            owner="p1",
            tapped=True,
        )

        item = _make_stack_item(
            ref="stack:we-1",
            stack_id="201",
            label="Wakeroot Elemental activated ability",
            controller="p1",
            source_object_id=wakeroot.object_id,
            op=WAKEROOT_ELEMENTAL_OP,
            context_extra={"target_ref": forest.ref},
        )
        bound = bind_p2_b7_31_effect(host, item, item.context["effects"][0])
        self.assertEqual(bound["target_ref"], forest.ref)
        handler = self.registry.handler_for_operation(WAKEROOT_ELEMENTAL_OP)

        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)
        execute_creation_intent(host, prep.preparation_intents[0])

        self.assertFalse(forest.tapped)
        self.assertIn("land", forest.annotations["added_types"])
        self.assertIn("creature", forest.annotations["added_types"])
        self.assertIn("elemental", forest.annotations["added_subtypes"])
        self.assertIn("haste", forest.annotations["granted_keywords"])
        self.assertEqual(forest.annotations["base_power"], 5)
        self.assertEqual(forest.annotations["base_toughness"], 5)

        rider = wakeroot_elemental_animation_active(host, forest.ref)
        self.assertIsNotNone(rider)
        self.assertFalse(rider["until_end_of_turn"])
        self.assertTrue(rider["still_a_land"])

        # Persists across turns (does NOT wear off at end of turn).
        state.turn_sequence = 9
        self.assertIsNotNone(wakeroot_elemental_animation_active(host, forest.ref))

        # Stops applying once the land leaves the battlefield (CR 400.7).
        forest.zone = "graveyard"
        self.assertIsNone(wakeroot_elemental_animation_active(host, forest.ref))

        stats = state.players["p1"].stats[WAKEROOT_ELEMENTAL_STATS_KEY]
        self.assertEqual(len(stats), 1)
        self.assertTrue(stats[0]["applied"])
        self.assertTrue(stats[0]["untapped"])
        self.assertTrue(any(ev.code == WAKEROOT_ELEMENTAL_EVENT for ev in state.events))

    def test_wakeroot_elemental_rejects_opponent_land_and_nonland_p2_sb_331(
        self,
    ) -> None:
        state = _make_state(turn_sequence=2)
        host = _FakeHost(state, self.db)

        wakeroot = _add_card(
            state,
            object_id="20",
            ref="obj:wakeroot",
            oracle_id=WAKEROOT_ELEMENTAL_OID,
            printed_name="Wakeroot Elemental",
            zone="battlefield",
            owner="p1",
        )
        opp_forest = _add_card(
            state,
            object_id="21",
            ref="obj:opp_forest",
            oracle_id=self._forest_oid(),
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
            tapped=True,
        )
        bear = _add_card(
            state,
            object_id="22",
            ref="obj:bear",
            oracle_id=self._grizzly_bears_oid(),
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            tapped=True,
        )

        handler = self.registry.handler_for_operation(WAKEROOT_ELEMENTAL_OP)
        for bad_card in (opp_forest, bear):
            item = _make_stack_item(
                ref=f"stack:bad-{bad_card.object_id}",
                stack_id=f"30{bad_card.object_id}",
                label="Wakeroot Elemental activated ability",
                controller="p1",
                source_object_id=wakeroot.object_id,
                op=WAKEROOT_ELEMENTAL_OP,
                context_extra={"target_ref": bad_card.ref},
            )
            bound = bind_p2_b7_31_effect(host, item, item.context["effects"][0])
            prep = handler.prepare(host, item, bound)
            self.assertIsNone(prep.request)
            self.assertEqual(
                prep.auto_continue.reason,
                "wakeroot_elemental_illegal_or_missing_target",
            )
            execute_creation_intent(host, prep.preparation_intents[0])
            self.assertTrue(bad_card.tapped)
            self.assertIsNone(wakeroot_elemental_animation_active(host, bad_card.ref))

    def test_wakeroot_elemental_interactive_object_choice_p2_sb_331(self) -> None:
        state = _make_state(turn_sequence=2)
        host = _FakeHost(state, self.db)

        wakeroot = _add_card(
            state,
            object_id="30",
            ref="obj:wakeroot",
            oracle_id=WAKEROOT_ELEMENTAL_OID,
            printed_name="Wakeroot Elemental",
            zone="battlefield",
            owner="p1",
        )
        p1_forest = _add_card(
            state,
            object_id="31",
            ref="obj:p1_forest",
            oracle_id=self._forest_oid(),
            printed_name="Forest",
            zone="battlefield",
            owner="p1",
            tapped=True,
        )
        opp_forest = _add_card(
            state,
            object_id="32",
            ref="obj:opp_forest",
            oracle_id=self._forest_oid(),
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
            tapped=True,
        )

        item = _make_stack_item(
            ref="stack:we-choice",
            stack_id="401",
            label="Wakeroot Elemental activated ability",
            controller="p1",
            source_object_id=wakeroot.object_id,
            op=WAKEROOT_ELEMENTAL_OP,
        )
        bound = bind_p2_b7_31_effect(host, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(WAKEROOT_ELEMENTAL_OP)

        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, (p1_forest.ref,))
        self.assertNotIn(opp_forest.ref, prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host, item, prep.continuation_effect, prep.request, opp_forest.ref
            )

        completion = handler.complete(
            host,
            item,
            prep.continuation_effect,
            prep.request,
            {"target_ref": p1_forest.ref},
        )
        self.assertEqual(len(completion.intents), 1)
        execute_creation_intent(host, completion.intents[0])
        self.assertFalse(p1_forest.tapped)
        self.assertIsNotNone(wakeroot_elemental_animation_active(host, p1_forest.ref))


if __name__ == "__main__":
    unittest.main()
