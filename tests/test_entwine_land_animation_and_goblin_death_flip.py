"""Tests for Rude Awakening and Skirk Drill Sergeant semantic runtime, choice
handlers, and wire specs.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    read_capability_registry_document,
)
from quorune.semantic_choices.entwine_land_animation_and_goblin_death_flip import (
    ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS,
    RudeAwakeningChoiceHandler,
    SkirkDrillSergeantChoiceHandler,
    register_entwine_land_animation_and_goblin_death_flip_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.entwine_land_animation_and_goblin_death_flip import (
    RUDE_AWAKENING_ANIMATION_KEY,
    RUDE_AWAKENING_CAPABILITY,
    RUDE_AWAKENING_EVENT,
    RUDE_AWAKENING_NAME,
    RUDE_AWAKENING_OP,
    RUDE_AWAKENING_ORACLE_ID,
    RudeAwakeningIntent,
    SKIRK_DRILL_SERGEANT_CAPABILITY,
    SKIRK_DRILL_SERGEANT_EVENT,
    SKIRK_DRILL_SERGEANT_NAME,
    SKIRK_DRILL_SERGEANT_OP,
    SKIRK_DRILL_SERGEANT_ORACLE_ID,
    SkirkDrillSergeantIntent,
    animated_land_characteristics,
    bind_entwine_land_animation_and_goblin_death_flip_effect,
    can_animated_land_attack_or_tap,
    execute_entwine_land_animation_and_goblin_death_flip_intent,
    goblin_death_triggers_drill_sergeant,
    is_goblin_permanent_card,
    is_land_animated_by_rude_awakening,
)
from tests.common import resolve_pinned_card_db


class _FakeHost:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.active_seats = tuple(state.turn_order)
        self.events: list[dict[str, Any]] = []

    def _log(
        self,
        actor: str,
        code: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details or {}),
            }
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    turn_number: int = 2,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=40)
        for seat in seats
    }
    state = GameState(
        game_id="test-entwine-lands-goblin-death",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.turn_sequence = turn_number
    return state


def _add_card(
    state: GameState,
    ref: str,
    *,
    name: str,
    type_line: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    tapped: bool = False,
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    ann.setdefault("type_line", type_line)
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=f"oid-{ref}",
        printed_name=name,
        marked_damage=0,
        owner=owner,
        controller=ctrl,
        zone=zone,
        tapped=tapped,
        annotations=ann,
    )
    state.cards[ref] = card
    pstate = state.players[owner]
    if zone == "library" and hasattr(pstate, "library") and isinstance(pstate.library, list):
        pstate.library.append(ref)
    elif zone == "graveyard" and hasattr(pstate, "graveyard") and isinstance(pstate.graveyard, list):
        pstate.graveyard.append(ref)
    elif zone == "battlefield" and hasattr(state.players[ctrl], "battlefield") and isinstance(state.players[ctrl].battlefield, list):
        state.players[ctrl].battlefield.append(ref)
    return card


def _stack_item(ref: str, name: str, controller: str, context: dict[str, Any] | None = None) -> StackItem:
    return StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind="spell",
        controller=controller,
        label=name,
        card_object_id=ref,
        source_object_id=ref,
        targets=(),
        context=dict(context or {}),
        mana_spent_counts=None,
    )


class EntwineLandAnimationAndGoblinDeathFlipTests(unittest.TestCase):
    def test_wire_specs_and_choice_registry_registration(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        by_face = {face: h for h in handlers for face in h.face_names}
        self.assertIn(RUDE_AWAKENING_NAME, by_face)
        self.assertIn(SKIRK_DRILL_SERGEANT_NAME, by_face)
        self.assertIn(RUDE_AWAKENING_CAPABILITY, by_face[RUDE_AWAKENING_NAME].required_capabilities)
        self.assertIn(SKIRK_DRILL_SERGEANT_CAPABILITY, by_face[SKIRK_DRILL_SERGEANT_NAME].required_capabilities)

        registry = SemanticChoiceRegistry(())
        register_entwine_land_animation_and_goblin_death_flip_choices(registry)
        self.assertEqual(len(ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_CHOICE_HANDLERS), 2)
        self.assertIsInstance(
            registry.handler_for_operation(RUDE_AWAKENING_OP),
            RudeAwakeningChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(SKIRK_DRILL_SERGEANT_OP),
            SkirkDrillSergeantChoiceHandler,
        )

    def test_compile_oracle_cards_match_pinned_db_for_both_cards(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        reg = CapabilityRegistry(read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY))

        rude_rec = db.lookup(RUDE_AWAKENING_NAME)
        self.assertEqual(rude_rec.oracle_id, RUDE_AWAKENING_ORACLE_ID)
        rude_ir = compile_oracle_card(rude_rec, capability_registry=reg)
        rude_nodes = rude_ir.faces[0].nodes
        self.assertEqual(len(rude_nodes), 4)
        self.assertIn(RUDE_AWAKENING_CAPABILITY, rude_nodes[0].capability_dependencies)

        skirk_rec = db.lookup(SKIRK_DRILL_SERGEANT_NAME)
        self.assertEqual(skirk_rec.oracle_id, SKIRK_DRILL_SERGEANT_ORACLE_ID)
        skirk_ir = compile_oracle_card(skirk_rec, capability_registry=reg)
        skirk_nodes = skirk_ir.faces[0].nodes
        self.assertEqual(len(skirk_nodes), 1)
        self.assertIn(SKIRK_DRILL_SERGEANT_CAPABILITY, skirk_nodes[0].capability_dependencies)

    def test_rude_awakening_untap_mode_untaps_only_controller_lands(self) -> None:
        state = _make_state(turn_number=2)
        host = _FakeHost(state)
        l1 = _add_card(state, "l1", name="Forest", type_line="Basic Land — Forest", owner="p1", tapped=True)
        l2 = _add_card(state, "l2", name="Mountain", type_line="Basic Land — Mountain", owner="p1", tapped=True)
        opp_l = _add_card(state, "l3", name="Island", type_line="Basic Land — Island", owner="p2", tapped=True)
        creat = _add_card(state, "c1", name="Grizzly Bears", type_line="Creature — Bear", owner="p1", tapped=True)

        handler = RudeAwakeningChoiceHandler()
        item = _stack_item("ra1", RUDE_AWAKENING_NAME, "p1")
        prep = handler.prepare(host, item, {"op": RUDE_AWAKENING_OP, "controller": "p1", "source_ref": "ra1"})
        self.assertIsNotNone(prep.request)
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"mode": "untap"})
        rec = execute_entwine_land_animation_and_goblin_death_flip_intent(host, comp.intents[0])

        self.assertFalse(l1.tapped)
        self.assertFalse(l2.tapped)
        self.assertTrue(opp_l.tapped)
        self.assertTrue(creat.tapped)
        self.assertFalse(is_land_animated_by_rude_awakening(host, l1))
        self.assertEqual(set(rec["untapped_refs"]), {"l1", "l2"})
        self.assertEqual(host.events[-1]["code"], RUDE_AWAKENING_EVENT)

    def test_rude_awakening_animate_mode_locks_in_set_and_respects_summoning_sickness(self) -> None:
        state = _make_state(turn_number=3)
        host = _FakeHost(state)
        old_land = _add_card(
            state,
            "old1",
            name="Forest",
            type_line="Basic Land — Forest",
            owner="p1",
            tapped=True,
            annotations={"entered_turn": 1},
        )
        new_land = _add_card(
            state,
            "new1",
            name="Forest",
            type_line="Basic Land — Forest",
            owner="p1",
            annotations={"entered_turn": 3},
        )

        rec = execute_entwine_land_animation_and_goblin_death_flip_intent(
            host,
            RudeAwakeningIntent(controller="p1", source_ref="ra1", mode="animate", entwined=False),
        )
        self.assertTrue(old_land.tapped)  # animate alone does not untap
        self.assertEqual(set(rec["animated_refs"]), {"old1", "new1"})

        chars = animated_land_characteristics(host, old_land)
        self.assertIsNotNone(chars)
        self.assertEqual(chars["power"], 2)
        self.assertEqual(chars["toughness"], 2)
        self.assertIn("creature", chars["types"])
        self.assertIn("land", chars["types"])

        # Ruling 2008-08-01 (CR 302.6): summoning sickness applies to newly controlled lands.
        self.assertTrue(can_animated_land_attack_or_tap(host, old_land))
        self.assertFalse(can_animated_land_attack_or_tap(host, new_land))

        # Ruling 2013-06-07 (CR 611.2c): lands entering after resolution are NOT animated.
        late_land = _add_card(state, "late1", name="Stomping Ground", type_line="Land — Mountain Forest", owner="p1")
        self.assertFalse(is_land_animated_by_rude_awakening(host, late_land))
        self.assertNotIn(RUDE_AWAKENING_ANIMATION_KEY, late_land.annotations)

        # Cleanup at end of turn: turn_sequence=4 no longer considers old_land animated.
        self.assertFalse(is_land_animated_by_rude_awakening(host, old_land, turn_sequence=4))

    def test_rude_awakening_entwined_chooses_both_and_rejects_both_without_entwine(self) -> None:
        state = _make_state(turn_number=2)
        host = _FakeHost(state)
        land = _add_card(state, "l1", name="Forest", type_line="Basic Land — Forest", owner="p1", tapped=True)

        handler = RudeAwakeningChoiceHandler()
        item = _stack_item("ra2", RUDE_AWAKENING_NAME, "p1", context={"entwined": True})
        bound = bind_entwine_land_animation_and_goblin_death_flip_effect(
            host, item, {"op": RUDE_AWAKENING_OP}
        )
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        rec = execute_entwine_land_animation_and_goblin_death_flip_intent(host, prep.preparation_intents[0])
        self.assertFalse(land.tapped)
        self.assertTrue(is_land_animated_by_rude_awakening(host, land))
        self.assertEqual(rec["mode"], "both")

        # Cannot choose both without paying entwine.
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(host, item, {"op": RUDE_AWAKENING_OP, "controller": "p1", "mode": "both", "entwined": False})
        with self.assertRaises(SemanticNodeError):
            execute_entwine_land_animation_and_goblin_death_flip_intent(
                host, RudeAwakeningIntent(controller="p1", source_ref="ra2", mode="both", entwined=False)
            )

    def test_skirk_drill_sergeant_trigger_filter_self_and_other_goblins_only(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        _add_card(state, "sds", name=SKIRK_DRILL_SERGEANT_NAME, type_line="Creature — Goblin", owner="p1")
        _add_card(state, "gob", name="Goblin Piker", type_line="Creature — Goblin Warrior", owner="p2")
        _add_card(state, "elf", name="Llanowar Elves", type_line="Creature — Elf Druid", owner="p1")

        self.assertTrue(goblin_death_triggers_drill_sergeant(host, source_ref="sds", dying_ref="sds"))
        self.assertTrue(goblin_death_triggers_drill_sergeant(host, source_ref="sds", dying_ref="gob"))
        self.assertFalse(goblin_death_triggers_drill_sergeant(host, source_ref="sds", dying_ref="elf"))
        self.assertTrue(
            goblin_death_triggers_drill_sergeant(
                host,
                source_ref="sds",
                dying_ref="gone",
                dying_snapshot={"type_line": "Creature — Goblin Shaman"},
            )
        )

    def test_skirk_drill_sergeant_goblin_permanent_to_battlefield_and_kindred_instant_to_graveyard(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        state.players["p1"].mana_pool = {"R": 2, "C": 4}
        top_gob = _add_card(state, "top_gob", name="Siege-Gang Commander", type_line="Creature — Goblin", owner="p1", zone="library")
        top_tar = _add_card(state, "top_tar", name="Tarfire", type_line="Kindred Instant — Goblin", owner="p1", zone="library")

        self.assertTrue(is_goblin_permanent_card(host, top_gob))
        self.assertFalse(is_goblin_permanent_card(host, top_tar))

        handler = SkirkDrillSergeantChoiceHandler()
        item = _stack_item("trig1", SKIRK_DRILL_SERGEANT_NAME, "p1")
        prep = handler.prepare(host, item, {"op": SKIRK_DRILL_SERGEANT_OP, "controller": "p1", "source_ref": "sds"})
        self.assertIsNotNone(prep.request)
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"pay_cost": "yes"})
        rec1 = execute_entwine_land_animation_and_goblin_death_flip_intent(host, comp.intents[0])
        self.assertEqual(top_gob.zone, "battlefield")
        self.assertEqual(rec1["destination"], "battlefield")
        self.assertEqual(host.events[-1]["code"], SKIRK_DRILL_SERGEANT_EVENT)

        # Next top card is Tarfire (Kindred Instant — Goblin): NOT a permanent card -> graveyard!
        rec2 = execute_entwine_land_animation_and_goblin_death_flip_intent(
            host, SkirkDrillSergeantIntent(controller="p1", source_ref="sds", pay_cost=True)
        )
        self.assertEqual(top_tar.zone, "graveyard")
        self.assertEqual(rec2["destination"], "graveyard")
        self.assertFalse(rec2["is_goblin_permanent"])
        # Paid {2}{R} twice out of {R:2, C:4} -> {R:0, C:0}.
        self.assertEqual(state.players["p1"].mana_pool.get("R", 0), 0)
        self.assertEqual(state.players["p1"].mana_pool.get("C", 0), 0)

    def test_skirk_drill_sergeant_decline_keeps_top_card_hidden_and_hash_deterministic(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        state.players["p1"].mana_pool = {"R": 1, "C": 2}
        hidden_top = _add_card(state, "hid1", name="Krenko, Mob Boss", type_line="Legendary Creature — Goblin Warrior", owner="p1", zone="library")
        before_hash = authoritative_state_hash(state)

        handler = SkirkDrillSergeantChoiceHandler()
        item = _stack_item("trig2", SKIRK_DRILL_SERGEANT_NAME, "p1")
        prep = handler.prepare(host, item, {"op": SKIRK_DRILL_SERGEANT_OP, "controller": "p1", "source_ref": "sds"})
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"pay_cost": "no"})
        rec = execute_entwine_land_animation_and_goblin_death_flip_intent(host, comp.intents[0])

        self.assertEqual(hidden_top.zone, "library")
        self.assertEqual(rec["destination"], "library_untouched")
        self.assertEqual(rec["revealed_ref"], "")
        self.assertEqual(state.players["p1"].mana_pool.get("R", 0), 1)
        self.assertNotEqual(authoritative_state_hash(state), before_hash)  # stats recorded deterministically

    def test_skirk_drill_sergeant_empty_library_and_insufficient_mana_fail_closed(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        state.players["p1"].mana_pool = {"R": 0, "C": 2}

        handler = SkirkDrillSergeantChoiceHandler()
        item = _stack_item("trig3", SKIRK_DRILL_SERGEANT_NAME, "p1")
        prep = handler.prepare(host, item, {"op": SKIRK_DRILL_SERGEANT_OP, "controller": "p1", "source_ref": "sds"})
        self.assertIsNone(prep.request)
        self.assertFalse(prep.preparation_intents[0].pay_cost)

        with self.assertRaises(SemanticNodeError):
            execute_entwine_land_animation_and_goblin_death_flip_intent(
                host, SkirkDrillSergeantIntent(controller="p1", source_ref="sds", pay_cost=True)
            )

        state.players["p1"].mana_pool = {"R": 1, "C": 2}
        rec = execute_entwine_land_animation_and_goblin_death_flip_intent(
            host, SkirkDrillSergeantIntent(controller="p1", source_ref="sds", pay_cost=True)
        )
        self.assertEqual(rec["destination"], "empty_library")

    def test_capability_fragment_has_exact_required_fields(self) -> None:
        frag_path = Path("local/cap-fragments/entwine_land_animation_and_goblin_death_flip.json")
        if not frag_path.exists():
            self.skipTest("capability fragment not present")
        doc = json.loads(frag_path.read_text(encoding="utf-8"))
        caps = doc.get("capabilities", [])
        self.assertEqual(len(caps), 2)
        for cap in caps:
            self.assertEqual(len(cap), 20)
            self.assertEqual(cap["status"], "trusted")


if __name__ == "__main__":
    unittest.main()
