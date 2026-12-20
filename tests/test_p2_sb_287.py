"""Unit tests for P2 Stage B batch p2-sb-287 (bundle p2-b6-47).

Covers:
1. Sokenzan Smelter (dd645241-2992-4c4e-a6a8-c2215d2340ae)
2. Blessed Defiance (04e3d36f-5dec-422c-a371-15e135fdface)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_19_runtime import (
    BLESSED_DEFIANCE_CAPABILITY,
    BLESSED_DEFIANCE_OP,
    BLESSED_DEFIANCE_STATS_KEY,
    P2_B6_47_INTENT_TYPES,
    SOKENZAN_SMELTER_CAPABILITY,
    SOKENZAN_SMELTER_OP,
    BlessedDefianceDiesTriggerIntent,
    bind_p2_b6_47_effect,
)
from tests.common import resolve_pinned_card_db

SMELTER_OID = "dd645241-2992-4c4e-a6a8-c2215d2340ae"
DEFIANCE_OID = "04e3d36f-5dec-422c-a371-15e135fdface"

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_47.json"


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("stack", [])
        p.mana_pool = {}
    return GameState(
        game_id="test-p2-sb-287",
        config=GameConfig(seed=42),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={s: f"deck-{s}" for s in seats},
        commander_oracle_ids={s: [] for s in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Human",
    power: str | None = None,
    toughness: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict[str, object] = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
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
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb287(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_and_registrations_p2_sb_287(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_card = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Sokenzan Smelter", by_card)
        self.assertIn("Blessed Defiance", by_card)

        smelter_rec = self.db.by_oracle_id(SMELTER_OID)
        defiance_rec = self.db.by_oracle_id(DEFIANCE_OID)
        self.assertIsNotNone(smelter_rec)
        self.assertIsNotNone(defiance_rec)
        self.assertEqual(
            by_card["Sokenzan Smelter"]["nodes"][0]["match"]["exact_material"],
            smelter_rec.oracle_text,
        )
        self.assertEqual(
            by_card["Blessed Defiance"]["nodes"][0]["match"]["exact_material"],
            defiance_rec.oracle_text,
        )

        for op in (SOKENZAN_SMELTER_OP, BLESSED_DEFIANCE_OP):
            self.assertIn(op, self.registry.operations)
            handler = self.registry.handler_for_operation(op)
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)

        for intent_cls in P2_B6_47_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_sokenzan_smelter_pay_and_sacrifice_creates_construct_p2_sb_287(self) -> None:
        state = _make_state()
        state.players["p1"].mana_pool = {"C": 1, "R": 1}
        smelter = _add_card(
            state,
            object_id="1",
            ref="obj:smelter",
            oracle_id=SMELTER_OID,
            printed_name="Sokenzan Smelter",
            owner="p1",
            type_line="Creature — Goblin Artificer",
            power="2",
            toughness="2",
        )
        art = _add_card(
            state,
            object_id="2",
            ref="obj:artifact-p1",
            oracle_id=SMELTER_OID,
            printed_name="Test Artifact",
            owner="p1",
            type_line="Artifact",
        )
        _add_card(
            state,
            object_id="3",
            ref="obj:artifact-p2",
            oracle_id=SMELTER_OID,
            printed_name="Opponent Artifact",
            owner="p2",
            type_line="Artifact",
        )
        host = SimpleNamespace(state=state, card_db=self.db)
        item = StackItem(
            ref="stk:smelter-1",
            stack_id="1",
            label="Sokenzan Smelter trigger",
            kind="trigger",
            controller="p1",
            source_object_id=smelter.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b6_47_effect(host, item, {"op": SOKENZAN_SMELTER_OP})
        handler = self.registry.handler_for_operation(SOKENZAN_SMELTER_OP)
        self.assertEqual(handler.capability, SOKENZAN_SMELTER_CAPABILITY)

        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (art.ref,))
        self.assertEqual(prep.request.choice.minimum, 0)

        comp = handler.complete(host, item, bound, prep.request, {"artifact_ref": art.ref})
        for intent in comp.intents:
            execute_creation_intent(host, intent)

        # Paid {1} using colorless mana first, sacrificed artifact, created 3/1 red Construct token with haste
        self.assertEqual(state.players["p1"].mana_pool, {"C": 0, "R": 1})
        self.assertEqual(art.zone, "graveyard")
        tokens = [c for c in state.cards.values() if c.is_token and c.controller == "p1"]
        self.assertEqual(len(tokens), 1)
        tok = tokens[0]
        self.assertEqual(tok.printed_name, "Construct")
        self.assertEqual(tok.zone, "battlefield")
        self.assertEqual(tok.annotations.get("type_line"), "Token Artifact Creature — Construct")
        self.assertEqual(tok.annotations.get("colors"), ["R"])
        self.assertEqual(tok.annotations.get("power"), "3")
        self.assertEqual(tok.annotations.get("toughness"), "1")
        self.assertIn("haste", tok.annotations.get("keywords", []))

    def test_sokenzan_smelter_decline_and_no_mana_p2_sb_287(self) -> None:
        state = _make_state()
        smelter = _add_card(
            state,
            object_id="1",
            ref="obj:smelter",
            oracle_id=SMELTER_OID,
            printed_name="Sokenzan Smelter",
            owner="p1",
            type_line="Creature — Goblin Artificer",
            power="2",
            toughness="2",
        )
        art = _add_card(
            state,
            object_id="2",
            ref="obj:artifact-p1",
            oracle_id=SMELTER_OID,
            printed_name="Test Artifact",
            owner="p1",
            type_line="Artifact",
        )
        host = SimpleNamespace(state=state, card_db=self.db)
        item = StackItem(
            ref="stk:smelter-2",
            stack_id="2",
            label="Sokenzan Smelter trigger",
            kind="trigger",
            controller="p1",
            source_object_id=smelter.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b6_47_effect(host, item, {"op": SOKENZAN_SMELTER_OP})
        handler = self.registry.handler_for_operation(SOKENZAN_SMELTER_OP)

        # Without mana, auto-continues
        prep_no_mana = handler.prepare(host, item, bound)
        self.assertIsNone(prep_no_mana.request)
        self.assertIsNotNone(prep_no_mana.auto_continue)

        # With mana, declining leaves artifact intact and spends no mana
        state.players["p1"].mana_pool = {"R": 1}
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(host, item, bound, prep.request, {"artifact_ref": "decline"})
        for intent in comp.intents:
            execute_creation_intent(host, intent)
        self.assertEqual(state.players["p1"].mana_pool, {"R": 1})
        self.assertEqual(art.zone, "battlefield")
        self.assertFalse(any(c.is_token for c in state.cards.values()))

    def test_blessed_defiance_pump_lifelink_and_delayed_dies_spirit_p2_sb_287(self) -> None:
        state = _make_state()
        creature = _add_card(
            state,
            object_id="1",
            ref="obj:bear",
            oracle_id=SMELTER_OID,
            printed_name="Test Creature",
            owner="p1",
            type_line="Creature — Human",
            power="2",
            toughness="2",
        )
        opp_creature = _add_card(
            state,
            object_id="2",
            ref="obj:opp-bear",
            oracle_id=SMELTER_OID,
            printed_name="Opponent Creature",
            owner="p2",
            type_line="Creature — Goblin",
            power="2",
            toughness="2",
        )
        host = SimpleNamespace(state=state, card_db=self.db)
        item = StackItem(
            ref="stk:defiance-1",
            stack_id="1",
            label="Blessed Defiance",
            kind="instant",
            controller="p1",
            source_object_id="99",
            context={"effects": []},
        )
        bound = bind_p2_b6_47_effect(host, item, {"op": BLESSED_DEFIANCE_OP})
        handler = self.registry.handler_for_operation(BLESSED_DEFIANCE_OP)
        self.assertEqual(handler.capability, BLESSED_DEFIANCE_CAPABILITY)

        prep = handler.prepare(host, item, bound)
        self.assertEqual(prep.request.choice.legal_refs, (creature.ref,))

        # Cannot target opponent's creature
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, bound, prep.request, {"target_ref": opp_creature.ref})

        comp = handler.complete(host, item, bound, prep.request, {"target_ref": creature.ref})
        for intent in comp.intents:
            execute_creation_intent(host, intent)

        self.assertEqual(creature.annotations.get("power_delta"), 2)
        self.assertIn("lifelink", creature.annotations.get("keywords", []))
        riders = state.players["p1"].stats.get(BLESSED_DEFIANCE_STATS_KEY, [])
        self.assertEqual(len(riders), 1)
        self.assertFalse(riders[0]["triggered"])

        # Dying on a different turn does not create a token
        execute_creation_intent(
            host,
            BlessedDefianceDiesTriggerIntent(
                controller="p1",
                source_ref=item.ref,
                died_object_id=creature.object_id,
                died_ref=creature.ref,
                turn_sequence=state.turn_sequence + 1,
            ),
        )
        self.assertFalse(any(c.is_token for c in state.cards.values()))

        # Dying this turn creates a 1/1 white Spirit token with flying and consumes the rider
        execute_creation_intent(
            host,
            BlessedDefianceDiesTriggerIntent(
                controller="p1",
                source_ref=item.ref,
                died_object_id=creature.object_id,
                died_ref=creature.ref,
                turn_sequence=state.turn_sequence,
            ),
        )
        tokens = [c for c in state.cards.values() if c.is_token and c.controller == "p1"]
        self.assertEqual(len(tokens), 1)
        spirit = tokens[0]
        self.assertEqual(spirit.printed_name, "Spirit")
        self.assertEqual(spirit.annotations.get("type_line"), "Token Creature — Spirit")
        self.assertEqual(spirit.annotations.get("colors"), ["W"])
        self.assertEqual(spirit.annotations.get("power"), "1")
        self.assertEqual(spirit.annotations.get("toughness"), "1")
        self.assertIn("flying", spirit.annotations.get("keywords", []))
        self.assertTrue(riders[0]["triggered"])

        # Re-firing on the same turn does not create a duplicate token
        execute_creation_intent(
            host,
            BlessedDefianceDiesTriggerIntent(
                controller="p1",
                source_ref=item.ref,
                died_object_id=creature.object_id,
                died_ref=creature.ref,
                turn_sequence=state.turn_sequence,
            ),
        )
        self.assertEqual(len([c for c in state.cards.values() if c.is_token]), 1)


if __name__ == "__main__":
    unittest.main()
