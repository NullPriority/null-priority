"""Unit tests for P2 Stage B batch ``p2-sb-302`` (``p2-b7-02``):
1. Venom Connoisseur
2. Burn the Accursed
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_damage_removal_10_runtime import (
    BURN_CAPABILITY,
    BURN_EVENT,
    BURN_EXILE_ANNOTATION,
    BURN_OP,
    BURN_RIDER_STATS_KEY,
    BURN_STATS_KEY,
    VENOM_CAPABILITY,
    VENOM_DEATHTOUCH_ANNOTATION,
    VENOM_EVENT,
    VENOM_OP,
    VENOM_STATS_KEY,
    BurnTheAccursedIntent,
    VenomConnoisseurIntent,
    legal_burn_the_accursed_targets,
    maybe_exile_instead_of_die_p2_b7_02,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

VENOM_CONNOISSEUR_OID = "03ebc100-68ac-4d53-adc2-d537212f7d31"
BURN_THE_ACCURSED_OID = "b5aae42b-3fde-4f10-b85e-882c528badef"

SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_02.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.moved: list[tuple[str, str]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def move_card(self, object_id: str, zone: str) -> None:
        card = self.state.cards.get(object_id)
        if card is None:
            return
        old_zone = card.zone
        owner_zones = self.state.players[card.owner].zones
        if old_zone in owner_zones and object_id in owner_zones[old_zone]:
            owner_zones[old_zone].remove(object_id)
        card.zone = zone
        owner_zones.setdefault(zone, []).append(object_id)
        self.moved.append((object_id, zone))


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    lives: dict[str, int] | None = None,
    active_player: str = "p1",
    turn_sequence: int = 1,
) -> GameState:
    players = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        ps.zones.setdefault("battlefield", [])
        ps.zones.setdefault("hand", [])
        ps.zones.setdefault("graveyard", [])
        ps.zones.setdefault("exile", [])
        ps.zones.setdefault("library", [])
        ps.zones.setdefault("stack", [])
        if lives and seat in lives:
            ps.life = lives[seat]
        players[seat] = ps
    state = GameState(
        game_id="test-p2-sb-302",
        config=GameConfig(seed=302),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = turn_sequence
    return state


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
        object_id=str(object_id),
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
    state.cards[str(object_id)] = card
    state.players[owner].zones.setdefault(zone, []).append(str(object_id))
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    effect: dict,
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context={"effects": [effect]},
    )


class TestP2SB302(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.venom_rec = cls.db.by_oracle_id(VENOM_CONNOISSEUR_OID)
        cls.burn_rec = cls.db.by_oracle_id(BURN_THE_ACCURSED_OID)
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_matches_db_and_registry_p2_sb_302(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), {"Venom Connoisseur", "Burn the Accursed"})

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertTrue(handler["require_all_specs_matched"])

        self.assertEqual(
            by_name["Venom Connoisseur"]["nodes"][0]["match"]["exact_material"],
            self.venom_rec.oracle_text,
        )
        self.assertEqual(
            by_name["Venom Connoisseur"]["nodes"][0]["event"],
            "creature.enter",
        )
        self.assertEqual(
            by_name["Burn the Accursed"]["nodes"][0]["match"]["exact_material"],
            self.burn_rec.oracle_text,
        )

        venom_handler = self.registry.handler_for_operation(VENOM_OP)
        burn_handler = self.registry.handler_for_operation(BURN_OP)
        for h, cap in ((venom_handler, VENOM_CAPABILITY), (burn_handler, BURN_CAPABILITY)):
            self.assertEqual(h.schema_version, 1)
            self.assertEqual(h.capability, cap)
            self.assertIn(cap, h.capability_dependencies)
            self.assertTrue(h.rule_references)

    def test_stack_effect_binding_p2_sb_302(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)

        venom_item = _make_stack_item(
            ref="stk-venom-1",
            stack_id="1",
            label="Venom Connoisseur trigger",
            kind="trigger",
            controller="p1",
            source_object_id="obj-venom",
            effect={"op": VENOM_OP, "p2_b7_02_version": 1, "player": "$controller"},
        )
        bound_item, bound_eff = _bind_original_occurrence_result(
            sink, venom_item, venom_item.context["effects"][0]
        )
        self.assertIs(bound_item, venom_item)
        self.assertEqual(bound_eff["controller"], "p1")
        self.assertEqual(bound_eff["source_ref"], "obj-venom")

        burn_item = _make_stack_item(
            ref="stk-burn-1",
            stack_id="2",
            label="Burn the Accursed",
            kind="spell",
            controller="p1",
            source_object_id="obj-burn",
            effect={"op": BURN_OP, "p2_b7_02_version": 1, "player": "$controller"},
        )
        bound_item2, bound_eff2 = _bind_original_occurrence_result(
            sink, burn_item, burn_item.context["effects"][0]
        )
        self.assertIs(bound_item2, burn_item)
        self.assertEqual(bound_eff2["controller"], "p1")
        self.assertEqual(bound_eff2["source_ref"], "obj-burn")

    def test_venom_connoisseur_first_second_third_and_reset_p2_sb_302(self) -> None:
        state = _make_state(turn_sequence=1)
        sink = _FakeSink(state, self.db)

        venom = _add_card(
            state,
            object_id="obj-venom",
            ref="ref-venom",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Venom Connoisseur",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Human Druid"},
        )
        ally = _add_card(
            state,
            object_id="obj-ally",
            ref="ref-ally",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Ally Creature",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Elf"},
        )
        opp = _add_card(
            state,
            object_id="obj-opp",
            ref="ref-opp",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Opponent Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Goblin"},
        )

        handler = self.registry.handler_for_operation(VENOM_OP)
        item = _make_stack_item(
            ref="stk-venom",
            stack_id="10",
            label="Venom Connoisseur trigger",
            kind="trigger",
            controller="p1",
            source_object_id="ref-venom",
            effect={"op": VENOM_OP, "controller": "p1", "source_ref": "ref-venom"},
        )
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], VenomConnoisseurIntent)

        # 1st resolution: only Venom Connoisseur gains deathtouch EOT
        _, d1 = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(d1["resolve_count"], 1)
        self.assertFalse(d1["team_deathtouch_granted"])
        self.assertEqual(d1["granted_refs"], ["ref-venom"])
        self.assertIn("deathtouch", venom.annotations.get("granted_keywords_eot", []))
        self.assertNotIn("deathtouch", ally.annotations.get("granted_keywords_eot", []))
        self.assertNotIn("deathtouch", opp.annotations.get("granted_keywords_eot", []))

        # 2nd resolution: ALL creatures you control gain deathtouch EOT (not opponent)
        _, d2 = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(d2["resolve_count"], 2)
        self.assertTrue(d2["team_deathtouch_granted"])
        self.assertEqual(set(d2["granted_refs"]), {"ref-venom", "ref-ally"})
        self.assertIn("deathtouch", ally.annotations.get("granted_keywords_eot", []))
        self.assertNotIn("deathtouch", opp.annotations.get("granted_keywords_eot", []))
        self.assertEqual(ally.annotations[VENOM_DEATHTOUCH_ANNOTATION]["expires_turn_sequence"], 1)

        # 3rd resolution: only Venom Connoisseur (team flag False)
        _, d3 = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(d3["resolve_count"], 3)
        self.assertFalse(d3["team_deathtouch_granted"])

        # Next turn: count resets to 1
        state.turn_sequence = 2
        _, d4 = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(d4["resolve_count"], 1)
        self.assertFalse(d4["team_deathtouch_granted"])

        self.assertEqual(len(state.players["p1"].stats[VENOM_STATS_KEY]), 4)
        self.assertTrue(any(ev.code == VENOM_EVENT for ev in state.events))

    def test_venom_connoisseur_source_left_before_second_p2_sb_302(self) -> None:
        state = _make_state(turn_sequence=1)
        sink = _FakeSink(state, self.db)

        venom = _add_card(
            state,
            object_id="obj-venom",
            ref="ref-venom",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Venom Connoisseur",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Human Druid"},
        )
        ally = _add_card(
            state,
            object_id="obj-ally",
            ref="ref-ally",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Ally Creature",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Elf"},
        )
        intent = VenomConnoisseurIntent(controller="p1", source_ref="ref-venom")
        execute_creation_intent(sink, intent)

        # Move Venom Connoisseur to graveyard before 2nd resolution
        venom.zone = "graveyard"
        _, d2 = execute_creation_intent(sink, intent)
        self.assertEqual(d2["resolve_count"], 2)
        self.assertTrue(d2["team_deathtouch_granted"])
        self.assertEqual(d2["granted_refs"], ["ref-ally"])
        self.assertIn("deathtouch", ally.annotations.get("granted_keywords_eot", []))

    def test_burn_the_accursed_damage_and_exile_rider_p2_sb_302(self) -> None:
        state = _make_state(lives={"p1": 20, "p2": 20}, turn_sequence=3)
        sink = _FakeSink(state, self.db)

        opp_creature = _add_card(
            state,
            object_id="obj-opp-c",
            ref="ref-opp-c",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Target Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Beast"},
        )
        _add_card(
            state,
            object_id="obj-land",
            ref="ref-land",
            oracle_id=BURN_THE_ACCURSED_OID,
            printed_name="Mountain",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Basic Land — Mountain"},
        )
        _add_card(
            state,
            object_id="obj-gy",
            ref="ref-gy",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Dead Creature",
            zone="graveyard",
            owner="p2",
            annotations={"type_line": "Creature — Zombie"},
        )

        self.assertEqual(legal_burn_the_accursed_targets(sink), ("ref-opp-c",))

        handler = self.registry.handler_for_operation(BURN_OP)
        effect = {"op": BURN_OP, "controller": "p1", "source_ref": "ref-burn"}
        item = _make_stack_item(
            ref="stk-burn",
            stack_id="20",
            label="Burn the Accursed",
            kind="spell",
            controller="p1",
            source_object_id="ref-burn",
            effect=effect,
        )
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "target_ref")
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        self.assertEqual(prep.request.choice.legal_refs, ("ref-opp-c",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, "ref-land")

        comp = handler.complete(sink, item, effect, prep.request, "ref-opp-c")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], BurnTheAccursedIntent)

        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertEqual(details["creature_damage_dealt"], 5)
        self.assertEqual(details["controller_damage_dealt"], 2)
        self.assertEqual(details["target_controller"], "p2")
        self.assertTrue(details["exile_rider_installed"])
        self.assertEqual(opp_creature.marked_damage, 5)
        self.assertEqual(state.players["p2"].life, 18)
        self.assertEqual(state.players["p1"].life, 20)
        self.assertEqual(opp_creature.annotations[BURN_EXILE_ANNOTATION]["replacement"], "exile_instead_of_die")
        self.assertEqual(len(state.players["p1"].stats[BURN_RIDER_STATS_KEY]), 1)
        self.assertEqual(len(state.players["p1"].stats[BURN_STATS_KEY]), 1)
        self.assertTrue(any(ev.code == BURN_EVENT for ev in state.events))

        # Would die this turn -> exiled instead, rider consumed
        self.assertTrue(maybe_exile_instead_of_die_p2_b7_02(sink, opp_creature))
        self.assertEqual(opp_creature.zone, "exile")
        self.assertEqual(sink.moved, [("obj-opp-c", "exile")])
        self.assertFalse(maybe_exile_instead_of_die_p2_b7_02(sink, opp_creature))

    def test_burn_the_accursed_no_targets_and_fizzle_p2_sb_302(self) -> None:
        state = _make_state(lives={"p1": 20, "p2": 20}, turn_sequence=1)
        sink = _FakeSink(state, self.db)
        handler = self.registry.handler_for_operation(BURN_OP)
        effect = {"op": BURN_OP, "controller": "p1", "source_ref": "ref-burn"}
        item = _make_stack_item(
            ref="stk-burn",
            stack_id="21",
            label="Burn the Accursed",
            kind="spell",
            controller="p1",
            source_object_id="ref-burn",
            effect=effect,
        )
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)

        # Target disappeared before resolution -> fizzle
        intent = BurnTheAccursedIntent(
            controller="p1",
            source_ref="ref-burn",
            target_ref="ref-missing",
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["resolved"])
        self.assertEqual(details["reason"], "target_no_longer_legal")
        self.assertEqual(state.players["p2"].life, 20)

    def test_burn_the_accursed_rider_expires_next_turn_p2_sb_302(self) -> None:
        state = _make_state(lives={"p1": 20, "p2": 20}, turn_sequence=1)
        sink = _FakeSink(state, self.db)
        opp_creature = _add_card(
            state,
            object_id="obj-opp-big",
            ref="ref-opp-big",
            oracle_id=VENOM_CONNOISSEUR_OID,
            printed_name="Big Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Giant"},
        )
        intent = BurnTheAccursedIntent(
            controller="p1",
            source_ref="ref-burn",
            target_ref="ref-opp-big",
        )
        execute_creation_intent(sink, intent)
        state.turn_sequence = 2
        self.assertFalse(maybe_exile_instead_of_die_p2_b7_02(sink, opp_creature))
        self.assertEqual(opp_creature.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
