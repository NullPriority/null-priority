"""Tests for Morgue Burst and Restore the Peace semantic runtime, choice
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
from quorune.semantic_choices.graveyard_regrow_power_burn_and_combat_mass_bounce import (
    GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS,
    MorgueBurstChoiceHandler,
    RestoreThePeaceChoiceHandler,
    register_graveyard_regrow_power_burn_and_combat_mass_bounce_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.graveyard_regrow_power_burn_and_combat_mass_bounce import (
    MORGUE_BURST_CAPABILITY,
    MORGUE_BURST_EVENT,
    MORGUE_BURST_NAME,
    MORGUE_BURST_OP,
    MORGUE_BURST_ORACLE_ID,
    MORGUE_BURST_TEMPLATE_ID,
    MorgueBurstIntent,
    RESTORE_THE_PEACE_CAPABILITY,
    RESTORE_THE_PEACE_EVENT,
    RESTORE_THE_PEACE_NAME,
    RESTORE_THE_PEACE_OP,
    RESTORE_THE_PEACE_ORACLE_ID,
    RESTORE_THE_PEACE_TEMPLATE_ID,
    RestoreThePeaceIntent,
    bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect,
    execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent,
    last_known_graveyard_power,
    legal_morgue_burst_creature_targets,
    legal_morgue_burst_damage_targets,
    qualifying_restore_the_peace_creatures,
)
from tests.common import resolve_pinned_card_db

_PINNED_CANDIDATE_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _open_card_db() -> CardDatabase:
    path = resolve_pinned_card_db()
    if path.exists():
        return CardDatabase(path)
    return CardDatabase(_PINNED_CANDIDATE_DB)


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

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        ann = getattr(card, "annotations", None) or {}
        tl = ann.get("type_line") or getattr(card, "type_line", "")
        out: dict[str, Any] = {"type_line": tl}
        if "power" in ann:
            out["power"] = ann["power"]
        elif getattr(card, "power", None) is not None:
            out["power"] = getattr(card, "power")
        return out


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    *,
    starting_life: int = 20,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=starting_life)
        for seat in seats
    }
    state = GameState(
        game_id="test-regrow-burn-combat-bounce",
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
    state.turn_sequence = 2
    return state


def _add_card(
    state: GameState,
    ref: str,
    *,
    name: str,
    owner: str,
    controller: str | None = None,
    zone: str,
    type_line: str,
    power: int | str | None = None,
    oracle_id: str = "",
    dealt_damage_this_turn: bool = False,
    phased_out: bool = False,
    marked_damage: int = 0,
    loyalty: int = 0,
    defense: int = 0,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict[str, Any] = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if dealt_damage_this_turn:
        ann["dealt_damage_this_turn"] = True
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=oracle_id or f"oid-{ref}",
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        tapped=False,
        phased_out=phased_out,
        marked_damage=marked_damage,
        annotations=ann,
    )
    if loyalty:
        setattr(card, "loyalty", loyalty)
    if defense:
        setattr(card, "defense", defense)
    state.cards[ref] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(ref)
    return card


def _stack_item(ref: str, controller: str, name: str) -> StackItem:
    return StackItem(
        stack_id=f"stack-{ref}",
        ref=ref,
        kind="spell",
        controller=controller,
        label=name,
        card_object_id=ref,
        source_object_id=ref,
        targets=(),
        context={},
        mana_spent_counts=None,
    )


class GraveyardRegrowPowerBurnAndCombatMassBounceTests(unittest.TestCase):
    def test_wire_spec_loads_and_matches_oracle_ir(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        handler_names: set[str] = set()
        for h in handlers:
            handler_names.update(getattr(h, "face_names", ()))
        self.assertIn(MORGUE_BURST_NAME, handler_names)
        self.assertIn(RESTORE_THE_PEACE_NAME, handler_names)

        reg = CapabilityRegistry(read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY))
        db = _open_card_db()
        mb_rec = db.lookup(MORGUE_BURST_NAME)
        self.assertEqual(mb_rec.oracle_id, MORGUE_BURST_ORACLE_ID)
        mb_ir = compile_oracle_card(mb_rec, capability_registry=reg)
        self.assertEqual(len(mb_ir.faces[0].nodes), 1)
        self.assertEqual(mb_ir.faces[0].nodes[0].template_id, MORGUE_BURST_TEMPLATE_ID)
        self.assertIn(MORGUE_BURST_CAPABILITY, mb_ir.faces[0].nodes[0].capability_dependencies)

        rtp_rec = db.lookup(RESTORE_THE_PEACE_NAME)
        self.assertEqual(rtp_rec.oracle_id, RESTORE_THE_PEACE_ORACLE_ID)
        rtp_ir = compile_oracle_card(rtp_rec, capability_registry=reg)
        self.assertEqual(len(rtp_ir.faces[0].nodes), 1)
        self.assertEqual(rtp_ir.faces[0].nodes[0].template_id, RESTORE_THE_PEACE_TEMPLATE_ID)
        self.assertIn(RESTORE_THE_PEACE_CAPABILITY, rtp_ir.faces[0].nodes[0].capability_dependencies)

    def test_choice_registry_registers_handlers(self) -> None:
        reg = SemanticChoiceRegistry(())
        register_graveyard_regrow_power_burn_and_combat_mass_bounce_choices(reg)
        self.assertEqual(len(GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS), 2)
        self.assertIsNotNone(reg.handler_for_operation(MORGUE_BURST_OP))
        self.assertIsNotNone(reg.handler_for_operation(RESTORE_THE_PEACE_OP))

    def test_morgue_burst_returns_creature_and_deals_last_known_power_damage_to_player(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        creature = _add_card(
            state,
            "gy_brute",
            name="Rubblebelt Brute",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Ogre",
            power=5,
        )
        # Non-creature card in graveyard must not be selectable.
        _add_card(
            state,
            "gy_sorcery",
            name="Divination",
            owner="p1",
            zone="graveyard",
            type_line="Sorcery",
        )
        self.assertEqual(legal_morgue_burst_creature_targets(host, "p1"), ("gy_brute",))
        self.assertIn("p2", legal_morgue_burst_damage_targets(host, "p1"))
        self.assertEqual(last_known_graveyard_power(host, creature), 5)

        item = _stack_item("mb_1", "p1", MORGUE_BURST_NAME)
        handler = MorgueBurstChoiceHandler()
        prep1 = handler.prepare(host, item, {"op": MORGUE_BURST_OP, "controller": "p1", "source_ref": "mb_1"})
        self.assertIsNotNone(prep1.request)
        comp1 = handler.complete(host, item, prep1.continuation_effect, {"creature_ref": "gy_brute"})
        self.assertEqual(len(comp1.prepend_effects), 1)
        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        comp2 = handler.complete(host, item, prep2.continuation_effect, {"damage_target_ref": "p2"})
        self.assertEqual(len(comp2.intents), 1)

        record = execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent(host, comp2.intents[0])
        self.assertFalse(record["fizzled"])
        self.assertTrue(record["returned"])
        self.assertEqual(record["last_known_power"], 5)
        self.assertEqual(record["damage_dealt"], 5)
        self.assertEqual(record["damage_target_kind"], "player")
        self.assertEqual(creature.zone, "hand")
        self.assertIn("gy_brute", state.players["p1"].zones["hand"])
        self.assertNotIn("gy_brute", state.players["p1"].zones["graveyard"])
        self.assertEqual(state.players["p2"].life, 15)
        self.assertEqual(host.events[-1]["code"], MORGUE_BURST_EVENT)

    def test_morgue_burst_illegal_creature_target_returns_nothing_and_deals_zero_damage(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        creature = _add_card(
            state,
            "gy_exiled",
            name="Exiled Creature",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Zombie",
            power=6,
        )
        # Simulate exile in response before resolution (Ruling 75266).
        state.players["p1"].zones["graveyard"].remove("gy_exiled")
        state.players["p1"].zones["exile"].append("gy_exiled")
        creature.zone = "exile"

        intent = MorgueBurstIntent(
            controller="p1",
            source_ref="mb_2",
            creature_ref="gy_exiled",
            damage_target_ref="p2",
        )
        record = execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent(host, intent)
        self.assertTrue(record["fizzled"])
        self.assertFalse(record["returned"])
        self.assertEqual(record["damage_dealt"], 0)
        self.assertEqual(creature.zone, "exile")
        self.assertEqual(state.players["p2"].life, 20)

    def test_morgue_burst_negative_power_clamps_to_zero_and_creature_target_damage(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        _add_card(
            state,
            "gy_neg",
            name="Weakling",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Horror",
            power=-2,
        )
        target = _add_card(
            state,
            "bf_target",
            name="Hill Giant",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Giant",
            power=3,
        )
        rec_neg = execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent(
            host,
            MorgueBurstIntent(
                controller="p1",
                source_ref="mb_3",
                creature_ref="gy_neg",
                damage_target_ref="bf_target",
            ),
        )
        self.assertTrue(rec_neg["returned"])
        self.assertEqual(rec_neg["last_known_power"], 0)
        self.assertEqual(rec_neg["damage_dealt"], 0)
        self.assertEqual(target.marked_damage, 0)

    def test_morgue_burst_rejects_illegal_damage_target_in_choices(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        _add_card(
            state,
            "gy_c",
            name="Bear",
            owner="p1",
            zone="graveyard",
            type_line="Creature — Bear",
            power=2,
        )
        handler = MorgueBurstChoiceHandler()
        item = _stack_item("mb_4", "p1", MORGUE_BURST_NAME)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": MORGUE_BURST_OP,
                    "controller": "p1",
                    "source_ref": "mb_4",
                    "creature_ref": "gy_c",
                    "damage_target_ref": "missing_ref",
                },
            )

    def test_restore_the_peace_bounces_only_battlefield_damage_dealers_to_owners_hand(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        # p2 owns bf_stolen, p1 controls it, it dealt damage this turn -> returns to p2's hand!
        stolen = _add_card(
            state,
            "bf_stolen",
            name="Stolen Raider",
            owner="p2",
            controller="p1",
            zone="battlefield",
            type_line="Creature — Human",
            dealt_damage_this_turn=True,
            marked_damage=2,
        )
        peaceful = _add_card(
            state,
            "bf_peaceful",
            name="Wall",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Wall",
            dealt_damage_this_turn=False,
        )
        # Dealt damage earlier this turn but died (Ruling 55194) -> stays in graveyard.
        dead = _add_card(
            state,
            "gy_dead",
            name="Fallen Striker",
            owner="p2",
            zone="graveyard",
            type_line="Creature — Soldier",
            dealt_damage_this_turn=True,
        )
        # Phased out -> not returned.
        phased = _add_card(
            state,
            "bf_phased",
            name="Phased Attacker",
            owner="p3",
            zone="battlefield",
            type_line="Creature — Spirit",
            dealt_damage_this_turn=True,
            phased_out=True,
        )
        state.players["p3"].life = 14

        self.assertEqual(
            [c.ref for c in qualifying_restore_the_peace_creatures(host)],
            ["bf_stolen"],
        )

        handler = RestoreThePeaceChoiceHandler()
        item = _stack_item("rtp_1", "p1", RESTORE_THE_PEACE_NAME)
        prep = handler.prepare(host, item, {"op": RESTORE_THE_PEACE_OP, "controller": "p1", "source_ref": "rtp_1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        record = execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(record["returned_refs"], ("bf_stolen",))
        self.assertEqual(record["returned_by_owner"], {"p2": ("bf_stolen",)})
        self.assertEqual(stolen.zone, "hand")
        self.assertEqual(stolen.controller, "p2")
        self.assertIn("bf_stolen", state.players["p2"].zones["hand"])
        self.assertEqual(peaceful.zone, "battlefield")
        self.assertEqual(dead.zone, "graveyard")
        self.assertEqual(phased.zone, "battlefield")
        # Ruling 55195: damage already dealt is untouched.
        self.assertEqual(state.players["p3"].life, 14)
        self.assertEqual(host.events[-1]["code"], RESTORE_THE_PEACE_EVENT)

    def test_bind_and_state_hash_determinism(self) -> None:
        state_a = _make_state()
        host_a = _FakeHost(state_a)
        _add_card(state_a, "bf_a", name="A", owner="p2", zone="battlefield", type_line="Creature", dealt_damage_this_turn=True)
        item = _stack_item("rtp_det", "p1", RESTORE_THE_PEACE_NAME)
        intent_a = bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect(
            host_a, item, {"op": RESTORE_THE_PEACE_OP, "controller": "p1", "source_ref": "rtp_det"}
        )
        self.assertIsInstance(intent_a, RestoreThePeaceIntent)
        execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent(host_a, intent_a)

        state_b = _make_state()
        host_b = _FakeHost(state_b)
        _add_card(state_b, "bf_a", name="A", owner="p2", zone="battlefield", type_line="Creature", dealt_damage_this_turn=True)
        intent_b = bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect(
            host_b, item, {"op": RESTORE_THE_PEACE_OP, "controller": "p1", "source_ref": "rtp_det"}
        )
        execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent(host_b, intent_b)

        self.assertEqual(authoritative_state_hash(state_a), authoritative_state_hash(state_b))

        with self.assertRaises(SemanticNodeError):
            bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect(
                host_a, item, {"op": "unknown_op"}
            )


if __name__ == "__main__":
    unittest.main()
