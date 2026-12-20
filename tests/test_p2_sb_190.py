"""Stage B unit tests for P2 Batch 5 ``p2-sb-190`` (``p2-b5-10``).

Covers:
1. Tactical Officer (``1397e7d5-4aa4-4c8d-8957-845579b775f7``)
2. Battle-Scarred Goblin (``3e765710-e567-4af0-b5f5-7c182649b757``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, Event, GameConfig, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from tests.common import resolve_pinned_card_db
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_b5_10_runtime import (
    BATTLE_SCARRED_GOBLIN_EVENT,
    BATTLE_SCARRED_GOBLIN_OP,
    BATTLE_SCARRED_GOBLIN_ORACLE_ID,
    TACTICAL_OFFICER_EVENT,
    TACTICAL_OFFICER_OP,
    TACTICAL_OFFICER_ORACLE_ID,
    BattleScarredGoblinIntent,
    TacticalOfficerIntent,
    bind_p2_b5_10_effect,
    should_trigger_tactical_officer,
    total_controlled_creature_power,
)


class _DummySink:
    def __init__(self, state: SimpleNamespace, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=self.state.turn_sequence,
            )
        )


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    *,
    owner: str = "P1",
    controller: str = "P1",
    zone: str = "battlefield",
    tapped: bool = False,
    marked_damage: int = 0,
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
    type_line: str = "Creature",
    power: str | None = None,
    toughness: str | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    card.tapped = tapped
    if counters is not None:
        card.counters = dict(counters)
    # Attach lightweight fallback metadata when using synthetic blockers.
    if type_line:
        setattr(card, "type_line", type_line)
    if power is not None:
        setattr(card, "power", power)
    if toughness is not None:
        setattr(card, "toughness", toughness)
    return card


def _make_state(
    cards: dict[str, CardInstance],
    *,
    turn_sequence: int = 1,
    combat: SimpleNamespace | None = None,
) -> SimpleNamespace:
    players = {
        "P1": PlayerState(seat="P1", name="P1", in_game=True),
        "P2": PlayerState(seat="P2", name="P2", in_game=True),
    }
    players["P1"].life = 40
    players["P2"].life = 40
    return SimpleNamespace(
        cards=cards,
        players=players,
        events=[],
        annotations=[],
        turn_order=["P1", "P2"],
        turn_sequence=turn_sequence,
        combat=combat,
    )


class TestP2SB190(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_compilation_p2_sb_190(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_10.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        to_rec = self.db.lookup("Tactical Officer")
        self.assertEqual(to_rec.oracle_id, TACTICAL_OFFICER_ORACLE_ID)
        to_ir = compile_oracle_card(to_rec)
        self.assertEqual(len(to_ir.faces), 1)
        to_node = to_ir.faces[0].nodes[0]
        self.assertTrue(to_node.lowerable)
        self.assertEqual(to_node.event, "player.attacks")
        self.assertEqual(to_node.effects[0]["op"], TACTICAL_OFFICER_OP)

        bsg_rec = self.db.lookup("Battle-Scarred Goblin")
        self.assertEqual(bsg_rec.oracle_id, BATTLE_SCARRED_GOBLIN_ORACLE_ID)
        bsg_ir = compile_oracle_card(bsg_rec)
        self.assertEqual(len(bsg_ir.faces), 1)
        bsg_node = bsg_ir.faces[0].nodes[0]
        self.assertTrue(bsg_node.lowerable)
        self.assertEqual(bsg_node.event, "creature.becomes_blocked")
        self.assertEqual(bsg_node.effects[0]["op"], BATTLE_SCARRED_GOBLIN_OP)

    def test_choice_registry_contains_ops_p2_sb_190(self) -> None:
        self.assertIn(TACTICAL_OFFICER_OP, self.registry.operations)
        self.assertIn(BATTLE_SCARRED_GOBLIN_OP, self.registry.operations)
        to_handler = self.registry.handler_for_operation(TACTICAL_OFFICER_OP)
        bsg_handler = self.registry.handler_for_operation(BATTLE_SCARRED_GOBLIN_OP)
        self.assertIn("Tactical Officer", to_handler.face_names)
        self.assertIn("Battle-Scarred Goblin", bsg_handler.face_names)

    def test_engine_smoke_creation_p2_sb_190(self) -> None:
        decks = {
            "P1": DeckDefinition(
                name="P1 Deck",
                entries=[
                    DeckEntry("Tactical Officer", 1, "commander"),
                    DeckEntry("Battle-Scarred Goblin", 1, "mainboard"),
                    DeckEntry("Plains", 4, "mainboard"),
                    DeckEntry("Mountain", 4, "mainboard"),
                ],
                commanders=["Tactical Officer"],
            ),
            "P2": DeckDefinition(
                name="P2 Deck",
                entries=[
                    DeckEntry("Grizzly Bears", 1, "commander"),
                    DeckEntry("Forest", 8, "mainboard"),
                ],
                commanders=["Grizzly Bears"],
            ),
        }
        engine = CommanderEngine.create(
            self.db,
            decks,
            first_player="P1",
            config=GameConfig(seed=190),
        )
        self.assertIsNotNone(engine.card_db)

    def test_tactical_officer_power_threshold_and_trigger_p2_sb_190(self) -> None:
        officer = _make_card(
            "1",
            "obj_officer",
            TACTICAL_OFFICER_ORACLE_ID,
            "Tactical Officer",
            tapped=True,
            power="2",
            toughness="1",
        )
        ally = _make_card(
            "2",
            "obj_ally",
            "00000000-0000-0000-0000-000000000002",
            "Hill Giant",
            type_line="Creature — Giant",
            power="5",
            toughness="3",
        )
        state = _make_state({"1": officer, "2": ally})
        sink = _DummySink(state, self.db)

        # Total power is 2 + 5 = 7 (< 8) -> should not trigger.
        self.assertEqual(total_controlled_creature_power(sink, "P1"), 7)
        self.assertFalse(should_trigger_tactical_officer(sink, officer.ref, "P1"))

        # Add a +1/+1 counter to ally -> total power becomes 8 -> triggers!
        ally.counters = {"+1/+1": 1}
        self.assertEqual(total_controlled_creature_power(sink, "P1"), 8)
        self.assertTrue(should_trigger_tactical_officer(sink, officer.ref, "P1"))

        # Snapshot power at trigger time, then REMOVE ally before resolution!
        # Per ruling (2026-10-07), Tactical Officer STILL gets +1/+1 counter and untaps.
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label="Tactical Officer trigger",
            kind="trigger",
            controller="P1",
            source_object_id="1",
            card_object_id=None,
            context={"effects": [], "total_power_at_trigger": 8},
        )
        bound = bind_p2_b5_10_effect(
            sink,
            item,
            {"op": TACTICAL_OFFICER_OP, "p2_b5_10_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        ally.zone = "graveyard"
        self.assertEqual(total_controlled_creature_power(sink, "P1"), 2)

        handler = self.registry.handler_for_operation(TACTICAL_OFFICER_OP)
        prep = handler.prepare(bound, SimpleNamespace(actor="P1", state=state, card_db=self.db))
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        event_code, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(event_code, TACTICAL_OFFICER_EVENT)
        self.assertTrue(details["counter_added"])
        self.assertTrue(details["untapped"])
        self.assertEqual(officer.counters.get("+1/+1"), 1)
        self.assertFalse(officer.tapped)

    def test_tactical_officer_left_battlefield_and_untapped_p2_sb_190(self) -> None:
        officer = _make_card(
            "1",
            "obj_officer",
            TACTICAL_OFFICER_ORACLE_ID,
            "Tactical Officer",
            tapped=False,
            power="2",
            toughness="1",
        )
        state = _make_state({"1": officer})
        sink = _DummySink(state, self.db)

        # Already untapped -> still gains +1/+1 counter.
        code, details = execute_creation_intent(
            sink,
            TacticalOfficerIntent(
                actor="P1",
                source_ref=officer.ref,
                power_at_trigger=8,
                condition_met_at_trigger=True,
            ),
        )
        self.assertEqual(code, TACTICAL_OFFICER_EVENT)
        self.assertTrue(details["counter_added"])
        self.assertFalse(details["untapped"])
        self.assertEqual(officer.counters.get("+1/+1"), 1)

        # Condition not met at trigger -> no-op.
        code, details = execute_creation_intent(
            sink,
            TacticalOfficerIntent(
                actor="P1",
                source_ref=officer.ref,
                power_at_trigger=7,
                condition_met_at_trigger=False,
            ),
        )
        self.assertEqual(code, TACTICAL_OFFICER_EVENT)
        self.assertTrue(details["resolved_no_op"])
        self.assertEqual(officer.counters.get("+1/+1"), 1)

        # Left battlefield (CR 400.7) -> no-op.
        officer.zone = "graveyard"
        code, details = execute_creation_intent(
            sink,
            TacticalOfficerIntent(
                actor="P1",
                source_ref=officer.ref,
                power_at_trigger=9,
                condition_met_at_trigger=True,
            ),
        )
        self.assertEqual(code, TACTICAL_OFFICER_EVENT)
        self.assertTrue(details["resolved_no_op"])
        self.assertEqual(details["reason"], "left_battlefield")

    def test_battle_scarred_goblin_multiple_blockers_and_remains_blocked_p2_sb_190(self) -> None:
        goblin = _make_card(
            "1",
            "obj_goblin",
            BATTLE_SCARRED_GOBLIN_ORACLE_ID,
            "Battle-Scarred Goblin",
            power="2",
            toughness="2",
        )
        b1 = _make_card(
            "2",
            "obj_b1",
            "00000000-0000-0000-0000-000000000011",
            "Soldier Token A",
            owner="P2",
            controller="P2",
            type_line="Creature — Soldier",
            power="1",
            toughness="1",
        )
        b2 = _make_card(
            "3",
            "obj_b2",
            "00000000-0000-0000-0000-000000000012",
            "Soldier Token B",
            owner="P2",
            controller="P2",
            type_line="Creature — Soldier",
            power="1",
            toughness="1",
        )
        b3 = _make_card(
            "4",
            "obj_b3",
            "00000000-0000-0000-0000-000000000013",
            "Protected Knight",
            owner="P2",
            controller="P2",
            type_line="Creature — Knight",
            power="2",
            toughness="2",
            annotations={"granted_keywords": ["protection from red"]},
        )
        combat = SimpleNamespace(blockers={"1": ["2", "3", "4", "2"]})
        state = _make_state(
            {"1": goblin, "2": b1, "3": b2, "4": b3},
            combat=combat,
        )
        sink = _DummySink(state, self.db)

        item = StackItem(
            ref="stk_bsg",
            stack_id="2",
            label="Battle-Scarred Goblin trigger",
            kind="trigger",
            controller="P1",
            source_object_id="1",
            card_object_id=None,
            context={"effects": []},
        )
        bound = bind_p2_b5_10_effect(
            sink,
            item,
            {"op": BATTLE_SCARRED_GOBLIN_OP, "p2_b5_10_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        # Deduplicated across 3 blockers even though "2" appeared twice.
        self.assertEqual(bound["blocker_refs"], ["obj_b1", "obj_b2", "obj_b3"])

        handler = self.registry.handler_for_operation(BATTLE_SCARRED_GOBLIN_OP)
        prep = handler.prepare(bound, SimpleNamespace(actor="P1", state=state, card_db=self.db))
        self.assertIsNone(prep.request)
        event_code, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(event_code, BATTLE_SCARRED_GOBLIN_EVENT)
        self.assertEqual(b1.marked_damage, 1)
        self.assertEqual(b2.marked_damage, 1)
        self.assertEqual(b3.marked_damage, 0)
        self.assertEqual(details["prevented"], ["obj_b3"])
        self.assertEqual(details["total_damage_dealt"], 2)
        self.assertTrue(details["remains_blocked"])
        self.assertTrue(all(d["lethal"] for d in details["damaged"]))

    def test_battle_scarred_goblin_keywords_and_missing_source_p2_sb_190(self) -> None:
        goblin = _make_card(
            "1",
            "obj_goblin",
            BATTLE_SCARRED_GOBLIN_ORACLE_ID,
            "Battle-Scarred Goblin",
            power="2",
            toughness="2",
            annotations={"granted_keywords": ["deathtouch", "lifelink", "wither"]},
        )
        blocker = _make_card(
            "2",
            "obj_b1",
            "00000000-0000-0000-0000-000000000021",
            "Hill Giant",
            owner="P2",
            controller="P2",
            type_line="Creature — Giant",
            power="3",
            toughness="3",
        )
        gone = _make_card(
            "3",
            "obj_gone",
            "00000000-0000-0000-0000-000000000022",
            "Fled Blocker",
            owner="P2",
            controller="P2",
            zone="graveyard",
            type_line="Creature — Bear",
            power="2",
            toughness="2",
        )
        state = _make_state({"1": goblin, "2": blocker, "3": gone})
        sink = _DummySink(state, self.db)

        code, details = execute_creation_intent(
            sink,
            BattleScarredGoblinIntent(
                actor="P1",
                source_ref=goblin.ref,
                blocker_refs=(blocker.ref, gone.ref),
            ),
        )
        self.assertEqual(code, BATTLE_SCARRED_GOBLIN_EVENT)
        self.assertEqual(blocker.counters.get("-1/-1"), 1)
        self.assertEqual(blocker.marked_damage, 0)
        self.assertEqual(state.players["P1"].life, 41)
        self.assertTrue(details["damaged"][0]["lethal"])
        self.assertEqual(details["skipped"], [{"ref": gone.ref, "reason": "not_on_battlefield"}])

        # Source left battlefield after trigger fired -> still deals 1 damage.
        goblin.zone = "graveyard"
        b2 = _make_card(
            "4",
            "obj_b2",
            "00000000-0000-0000-0000-000000000023",
            "Elvish Mystic",
            owner="P2",
            controller="P2",
            type_line="Creature — Elf Druid",
            power="1",
            toughness="1",
        )
        state.cards["4"] = b2
        code, details = execute_creation_intent(
            sink,
            BattleScarredGoblinIntent(
                actor="P1",
                source_ref=goblin.ref,
                blocker_refs=(b2.ref,),
            ),
        )
        self.assertEqual(code, BATTLE_SCARRED_GOBLIN_EVENT)
        self.assertEqual(b2.marked_damage, 1)


if __name__ == "__main__":
    unittest.main()
