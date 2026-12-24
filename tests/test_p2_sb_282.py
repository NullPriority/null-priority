"""Stage B tests for P2 Batch 6 ``p2-sb-282`` (``p2-b6-42``):
Hexgold Slash & Chandra's Pyreling.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_choices.combat_triggers_12_choices import (
    ChandrasPyrelingChoiceHandler,
    HexgoldSlashChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_hexgold_chandra_runtime import (
    CHANDRAS_PYRELING_CAPABILITY,
    CHANDRAS_PYRELING_OP,
    ChandrasPyrelingIntent,
    HEXGOLD_SLASH_BASE_DAMAGE,
    HEXGOLD_SLASH_CAPABILITY,
    HEXGOLD_SLASH_OP,
    HEXGOLD_SLASH_TOXIC_DAMAGE,
    HexgoldSlashIntent,
    bind_p2_b6_42_effect,
    creature_has_toxic,
    noncombat_damage_triggers_pyreling,
    pyreling_eot_state,
)
from tests.common import resolve_pinned_card_db

HEXGOLD_SLASH_ORACLE_ID = "573a3afb-3a2a-41b7-ac1a-9685b90bffa3"
CHANDRAS_PYRELING_ORACLE_ID = "5291deb9-0b89-42c2-bde6-26f88931c3f4"
REPO_ROOT = Path(__file__).resolve().parent.parent


class _MiniHost:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

        next_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=f"{code}-{next_id}",
                revision=next_id,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 1) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_282",
        config=GameConfig(seed=282),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    *,
    zone: str = "battlefield",
    controller: str = "p1",
    owner: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner or controller,
        controller=controller,
    )


def _make_stack_item(
    ref: str,
    controller: str,
    source_object_id: str,
    op: str,
    *,
    context: dict | None = None,
) -> StackItem:
    ctx = {"effects": [{"op": op, "player": controller}]}
    if context:
        ctx.update(context)
    return StackItem(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=op,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context=ctx,
    )


class TestP2Sb282(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_fragment_p2_sb_282(self) -> None:
        spec_path = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_42.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        slash_rec = self.db.by_oracle_id(HEXGOLD_SLASH_ORACLE_ID)
        pyreling_rec = self.db.by_oracle_id(CHANDRAS_PYRELING_ORACLE_ID)
        self.assertIsNotNone(slash_rec)
        self.assertIsNotNone(pyreling_rec)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(
            by_name["Hexgold Slash"]["nodes"][0]["match"]["exact_material"],
            slash_rec.oracle_text,
        )
        self.assertEqual(
            by_name["Chandra's Pyreling"]["nodes"][0]["match"]["exact_material"],
            "Whenever a source you control deals noncombat damage to an opponent, "
            "this creature gets +1/+0 and gains double strike until end of turn.",
        )

        frag_path = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_282.json"
        if frag_path.exists():
            frag = json.loads(frag_path.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-282")
            frag_oids = {c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(
                frag_oids,
                {HEXGOLD_SLASH_ORACLE_ID, CHANDRAS_PYRELING_ORACLE_ID},
            )

    def test_registry_operations_and_schemas_p2_sb_282(self) -> None:
        registry = default_semantic_choice_registry()
        for op, cap in (
            (HEXGOLD_SLASH_OP, HEXGOLD_SLASH_CAPABILITY),
            (CHANDRAS_PYRELING_OP, CHANDRAS_PYRELING_CAPABILITY),
        ):
            self.assertIn(op, registry.operations)
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.operation, op)
            self.assertEqual(handler.capability, cap)
            self.assertEqual(handler.schema_version, 1)
            self.assertIn(cap, handler.capability_dependencies)

    def test_hexgold_slash_deals_2_to_non_toxic_p2_sb_282(self) -> None:
        state = _make_state()
        target = _make_card(
            "obj_pyreling",
            "ref_pyreling",
            CHANDRAS_PYRELING_ORACLE_ID,
            "Chandra's Pyreling",
            controller="p2",
        )
        state.cards[target.object_id] = target
        host = _MiniHost(state, self.db)

        self.assertFalse(creature_has_toxic(host, target))
        item = _make_stack_item("ref_slash", "p1", "obj_slash", HEXGOLD_SLASH_OP)
        handler = HexgoldSlashChoiceHandler()
        prep = handler.prepare(host, item, {"op": HEXGOLD_SLASH_OP, "player": "p1"})
        self.assertIsNone(prep.auto_continue)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.field_name, "target")
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 1)

        completion = handler.complete(
            host,
            item,
            {"op": HEXGOLD_SLASH_OP, "player": "p1"},
            {"target": "ref_pyreling"},
        )
        self.assertEqual(len(completion.intents), 1)
        _actor, details = execute_creation_intent(host, completion.intents[0])
        self.assertTrue(details["resolved"])
        self.assertFalse(details["had_toxic"])
        self.assertEqual(details["damage_dealt"], HEXGOLD_SLASH_BASE_DAMAGE)
        self.assertEqual(target.marked_damage, 2)

    def test_hexgold_slash_deals_4_to_toxic_creature_p2_sb_282(self) -> None:
        state = _make_state()
        target = _make_card(
            "obj_toxic",
            "ref_toxic",
            CHANDRAS_PYRELING_ORACLE_ID,
            "Toxic Creature",
            controller="p2",
            annotations={"keywords": ["toxic 1"], "types": ["creature"]},
        )
        state.cards[target.object_id] = target
        host = _MiniHost(state, self.db)

        self.assertTrue(creature_has_toxic(host, target))
        intent = HexgoldSlashIntent(
            controller="p1",
            source_object_id="obj_slash",
            source_ref="ref_slash",
            target_ref="ref_toxic",
            stack_ref="ref_slash",
        )
        _actor, details = execute_creation_intent(host, intent)
        self.assertTrue(details["resolved"])
        self.assertTrue(details["had_toxic"])
        self.assertEqual(details["damage_dealt"], HEXGOLD_SLASH_TOXIC_DAMAGE)
        self.assertEqual(target.marked_damage, 4)

    def test_hexgold_slash_no_creatures_and_illegal_target_p2_sb_282(self) -> None:
        state = _make_state()
        host = _MiniHost(state, self.db)
        handler = HexgoldSlashChoiceHandler()
        item = _make_stack_item("ref_slash", "p1", "obj_slash", HEXGOLD_SLASH_OP)

        prep = handler.prepare(host, item, {"op": HEXGOLD_SLASH_OP, "player": "p1"})
        self.assertIsNotNone(prep.auto_continue)
        self.assertIsNone(prep.request)

        # Missing target fizzles cleanly
        intent = HexgoldSlashIntent(
            controller="p1",
            source_object_id="obj_slash",
            source_ref="ref_slash",
            target_ref="nonexistent",
        )
        _actor, details = execute_creation_intent(host, intent)
        self.assertFalse(details["resolved"])
        self.assertEqual(details["damage_dealt"], 0)

        # Reject illegal target when legal creatures exist
        other = _make_card(
            "obj_other",
            "ref_other",
            CHANDRAS_PYRELING_ORACLE_ID,
            "Chandra's Pyreling",
            controller="p2",
        )
        state.cards[other.object_id] = other
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                host,
                item,
                {"op": HEXGOLD_SLASH_OP, "player": "p1"},
                {"target": "not_legal"},
            )

    def test_pyreling_trigger_predicate_p2_sb_282(self) -> None:
        self.assertTrue(
            noncombat_damage_triggers_pyreling(
                "p1",
                source_controller="p1",
                damaged_player="p2",
                amount=1,
                is_combat=False,
            )
        )
        self.assertFalse(
            noncombat_damage_triggers_pyreling(
                "p1",
                source_controller="p1",
                damaged_player="p2",
                amount=2,
                is_combat=True,
            )
        )
        self.assertFalse(
            noncombat_damage_triggers_pyreling(
                "p1",
                source_controller="p1",
                damaged_player="p1",
                amount=2,
                is_combat=False,
            )
        )
        self.assertFalse(
            noncombat_damage_triggers_pyreling(
                "p1",
                source_controller="p2",
                damaged_player="p2",
                amount=2,
                is_combat=False,
            )
        )
        self.assertFalse(
            noncombat_damage_triggers_pyreling(
                "p1",
                source_controller="p1",
                damaged_player="p2",
                amount=0,
                is_combat=False,
            )
        )

    def test_pyreling_stacks_pump_and_double_strike_p2_sb_282(self) -> None:
        state = _make_state(turn_sequence=3)
        pyreling = _make_card(
            "obj_pyr_1",
            "ref_pyr_1",
            CHANDRAS_PYRELING_ORACLE_ID,
            "Chandra's Pyreling",
            controller="p1",
        )
        state.cards[pyreling.object_id] = pyreling
        host = _MiniHost(state, self.db)
        handler = ChandrasPyrelingChoiceHandler()

        item = _make_stack_item(
            "ref_trig_1",
            "p1",
            "obj_pyr_1",
            CHANDRAS_PYRELING_OP,
            context={
                "source_object_id": "obj_pyr_1",
                "source_ref": "ref_pyr_1",
                "damage_source_ref": "ref_bolt",
                "damaged_player": "p2",
                "damage_amount": 3,
                "is_combat": False,
            },
        )
        bound = bind_p2_b6_42_effect(
            host, item, {"op": CHANDRAS_PYRELING_OP, "player": "p1"}
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.auto_continue)
        comp1 = handler.complete(host, item, bound, {"apply": True})
        execute_creation_intent(host, comp1.intents[0])

        # Second trigger in same turn stacks +1/+0; double strike stays once
        comp2 = handler.complete(host, item, bound, {"apply": True})
        execute_creation_intent(host, comp2.intents[0])

        eot = pyreling_eot_state(host, "p1", "obj_pyr_1", "ref_pyr_1")
        self.assertEqual(eot["power_bonus"], 2)
        self.assertEqual(eot["toughness_bonus"], 0)
        self.assertTrue(eot["double_strike"])
        self.assertEqual(eot["trigger_count"], 2)
        self.assertEqual(pyreling.annotations["power_bonus"], 2)
        self.assertEqual(pyreling.annotations["keywords"].count("double strike"), 1)

        # Next turn resets EOT view
        state.turn_sequence = 4
        eot_next = pyreling_eot_state(host, "p1", "obj_pyr_1", "ref_pyr_1")
        self.assertEqual(eot_next["power_bonus"], 0)
        self.assertFalse(eot_next["double_strike"])

    def test_pyreling_cr_400_7_and_left_battlefield_p2_sb_282(self) -> None:
        state = _make_state(turn_sequence=2)
        old_pyr = _make_card(
            "obj_pyr_old",
            "ref_pyr_old",
            CHANDRAS_PYRELING_ORACLE_ID,
            "Chandra's Pyreling",
            zone="graveyard",
            controller="p1",
        )
        new_pyr = _make_card(
            "obj_pyr_new",
            "ref_pyr_new",
            CHANDRAS_PYRELING_ORACLE_ID,
            "Chandra's Pyreling",
            zone="battlefield",
            controller="p1",
        )
        state.cards[old_pyr.object_id] = old_pyr
        state.cards[new_pyr.object_id] = new_pyr
        host = _MiniHost(state, self.db)

        intent = ChandrasPyrelingIntent(
            controller="p1",
            source_object_id="obj_pyr_old",
            source_ref="ref_pyr_old",
            damage_amount=2,
            damaged_player="p2",
        )
        _actor, details = execute_creation_intent(host, intent)
        self.assertFalse(details["applied"])
        self.assertEqual(
            pyreling_eot_state(host, "p1", "obj_pyr_new", "ref_pyr_new")["power_bonus"],
            0,
        )


if __name__ == "__main__":
    unittest.main()
