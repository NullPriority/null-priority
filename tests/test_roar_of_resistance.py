"""Tests for Roar of Resistance (ONC) semantic runtime, choice handler,
declarative wire spec, and cap fragment.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY,
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.roar_of_resistance import (
    ROAR_OF_RESISTANCE_CHOICE_HANDLERS,
    RoarOfResistanceChoiceHandler,
    register_roar_of_resistance_choices,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.roar_of_resistance import (
    ROAR_OF_RESISTANCE_CAPABILITY,
    ROAR_OF_RESISTANCE_EVENT,
    ROAR_OF_RESISTANCE_MANA_COST,
    ROAR_OF_RESISTANCE_NAME,
    ROAR_OF_RESISTANCE_OP,
    ROAR_OF_RESISTANCE_STATS_KEY,
    ROAR_OF_RESISTANCE_TEMPLATE_ID,
    RoarOfResistanceIntent,
    bind_roar_of_resistance_effect,
    can_pay_roar_of_resistance_cost,
    execute_roar_of_resistance_intent,
    qualifies_for_roar_of_resistance_pump,
    roar_of_resistance_power_bonus_for_turn,
    roar_of_resistance_pump_target_refs,
    roar_of_resistance_should_trigger,
)
from tests.common import resolve_pinned_card_db

ROAR_OF_RESISTANCE_ORACLE_ID = "a0753b28-e693-4f5b-a4e4-846e933058d3"

_ROOT = Path(__file__).resolve().parent.parent
_WIRE_SPEC_PATH = (
    _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "roar_of_resistance.json"
)
_FRAGMENT_PATH = _ROOT / "tests" / "fixtures" / "cap-fragments" / "roar_of_resistance.json"


class _FakeHost:
    def __init__(
        self,
        state: GameState,
        active_seats: tuple[str, ...] | None = None,
    ) -> None:
        self.state = state
        self.active_seats = (
            active_seats if active_seats is not None else tuple(state.turn_order)
        )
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
    life: int = 40,
    turn_sequence: int = 1,
    phase: str = "combat",
    step: str = "declare_attackers",
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=life)
        for seat in seats
    }
    state = GameState(
        game_id="test-roar-of-resistance",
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
    state.turn_sequence = turn_sequence
    state.phase = phase
    state.step = step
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
    phased_out: bool = False,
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
        owner=owner,
        controller=ctrl,
        zone=zone,
        phased_out=phased_out,
        annotations=ann,
    )
    state.cards[ref] = card
    return card


def _make_stack_item(
    item_id: str,
    *,
    controller: str,
    ref: str = "roar_src",
    context: dict[str, Any] | None = None,
) -> StackItem:
    return StackItem(
        stack_id=item_id,
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=ROAR_OF_RESISTANCE_NAME,
        card_object_id=ref,
        source_object_id=ref,
        targets=(),
        context=dict(context or {}),
        mana_spent_counts=None,
    )


def _registry_with_fragment() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing = {c["id"] for c in raw["capabilities"]}
    for entry in frag["capabilities"]:
        if entry["id"] not in existing:
            promoted = {
                "applicability": {
                    "summary": (
                        "Triggered ability on any player declaring one or more "
                        "attackers: optional {1}{R} payment on resolution gives "
                        "creatures attacking opponents and/or planeswalkers they "
                        "control +2/+0 until end of turn."
                    ),
                    "inputs": [
                        "declare-attackers event, controller mana pool, attacking creatures and their defenders"
                    ],
                    "outputs": [
                        "optional {1}{R} spent, +2/+0 until end of turn applied to qualifying attacking creatures"
                    ],
                    "exclusions": [
                        "creatures attacking the controller, creatures attacking planeswalkers the controller controls, non-attacking creatures"
                    ],
                },
                "blockers": list(entry.get("blockers") or []),
                "dependencies": list(entry.get("dependencies") or []),
                "dependency_fail_closed_rationale": (
                    "Rejects invalid pay_cost submissions, paying without {1}{R}, "
                    "and excludes creatures attacking the controller, own planeswalkers, "
                    "ambiguous defenders, phased-out, or off-battlefield creatures."
                ),
                "dependency_fail_closed_status": "passed",
                "id": entry["id"],
                "implementation_components": list(
                    entry.get("implementation_components") or []
                ),
                "implementation_mutation_rationale": (
                    "Verified by tests.test_roar_of_resistance."
                ),
                "implementation_mutation_status": "killed",
                "interaction_tests": [
                    "test_roar_of_resistance_compile_oracle_card_exact_under_fragment_cap"
                ],
                "multiplayer_tests": [
                    "test_pay_pumps_only_creatures_attacking_opponents_and_their_planeswalkers"
                ],
                "negative_tests": [
                    "test_excludes_creatures_attacking_controller_or_own_planeswalker"
                ],
                "official_rules": list(entry.get("official_rules") or []),
                "positive_tests": [
                    "test_trigger_fires_for_any_player_attacking_and_once_per_step"
                ],
                "privacy_tests": [
                    "test_decline_and_insufficient_mana_spend_nothing_and_pump_nothing"
                ],
                "replay_tests": [
                    "test_stacking_eot_expiry_and_deterministic_hash"
                ],
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "status": "trusted",
                "supported_profiles": list(
                    entry.get("supported_profiles")
                    or ["traditional", "commander_duel", "commander_review"]
                ),
                "version": int(entry.get("version", 1)),
            }
            raw["capabilities"].append(promoted)
            existing.add(promoted["id"])
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _registry_without_fragment() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    raw["capabilities"] = [
        c for c in raw["capabilities"] if c["id"] != ROAR_OF_RESISTANCE_CAPABILITY
    ]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


class RoarOfResistanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = SemanticChoiceRegistry(())
        register_roar_of_resistance_choices(self.registry)

    def test_roar_of_resistance_handlers_registered_and_wire_spec_valid(self) -> None:
        self.assertEqual(len(ROAR_OF_RESISTANCE_CHOICE_HANDLERS), 1)
        self.assertIsInstance(
            self.registry.handler_for_operation(ROAR_OF_RESISTANCE_OP),
            RoarOfResistanceChoiceHandler,
        )
        data = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 1)
        handler_spec = data["handlers"][0]
        self.assertEqual(handler_spec["card_name"], ROAR_OF_RESISTANCE_NAME)
        self.assertTrue(handler_spec["require_siblings_exact"])
        self.assertEqual(handler_spec["expected_node_count"], 2)
        node_spec = handler_spec["nodes"][0]
        self.assertEqual(node_spec["node_index"], 1)
        self.assertEqual(node_spec["template_id"], ROAR_OF_RESISTANCE_TEMPLATE_ID)
        self.assertEqual(node_spec["capability_deps"], [ROAR_OF_RESISTANCE_CAPABILITY])

    def test_roar_of_resistance_compile_oracle_card_exact_under_fragment_cap(self) -> None:
        db_path = resolve_pinned_card_db()
        if not db_path.exists():
            self.skipTest(f"Pinned card DB not available at {db_path}")
        db = CardDatabase(db_path)
        rec = db.lookup(ROAR_OF_RESISTANCE_NAME)
        self.assertEqual(rec.oracle_id, ROAR_OF_RESISTANCE_ORACLE_ID)

        # Under fragment cap: both nodes exact (static token-haste sibling preserved).
        ir_exact = compile_oracle_card(
            rec, capability_registry=_registry_with_fragment()
        )
        self.assertEqual(len(ir_exact.faces), 1)
        face = ir_exact.faces[0]
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(face.nodes[0].exact)
        self.assertEqual(
            face.nodes[0].template_id, "continuous-fixed-query-keyword-grant-v2"
        )
        self.assertTrue(face.nodes[1].exact)
        self.assertEqual(face.nodes[1].template_id, ROAR_OF_RESISTANCE_TEMPLATE_ID)
        self.assertTrue(face.exact)
        self.assertEqual(face.residuals, ())

        # Without fragment cap: fails closed.
        ir_missing = compile_oracle_card(
            rec, capability_registry=_registry_without_fragment()
        )
        face_missing = ir_missing.faces[0]
        self.assertTrue(face_missing.nodes[0].exact)
        self.assertFalse(face_missing.nodes[1].exact)
        self.assertFalse(face_missing.exact)
        self.assertTrue(face_missing.residuals)

    def test_trigger_fires_for_any_player_attacking_and_once_per_step(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        roar = _add_card(
            state, "roar", name=ROAR_OF_RESISTANCE_NAME, type_line="Enchantment", owner="p1"
        )
        _add_card(
            state, "p1_tok", name="Rebel Token", type_line="Creature — Rebel", owner="p1"
        )
        _add_card(
            state, "p2_atk", name="Raider", type_line="Creature — Human", owner="p2"
        )
        # Triggers when controller attacks or when opponent attacks.
        self.assertTrue(roar_of_resistance_should_trigger(host, roar, ("p1_tok",)))
        self.assertTrue(roar_of_resistance_should_trigger(host, roar, ("p2_atk",)))
        self.assertTrue(
            roar_of_resistance_should_trigger(host, roar, ("p1_tok", "p2_atk"))
        )
        # Does not trigger with zero attackers.
        self.assertFalse(roar_of_resistance_should_trigger(host, roar, ()))
        self.assertFalse(roar_of_resistance_should_trigger(host, roar, ("",)))
        # Does not trigger if not on battlefield or phased out.
        roar.zone = "graveyard"
        self.assertFalse(roar_of_resistance_should_trigger(host, roar, ("p1_tok",)))
        roar.zone = "battlefield"
        roar.phased_out = True
        self.assertFalse(roar_of_resistance_should_trigger(host, roar, ("p1_tok",)))

    def test_pay_pumps_only_creatures_attacking_opponents_and_their_planeswalkers(
        self,
    ) -> None:
        state = _make_state(seats=("p1", "p2", "p3"), turn_sequence=3)
        host = _FakeHost(state)
        state.players["p1"].mana_pool = {"R": 1, "C": 1, "W": 2}
        _add_card(
            state, "roar", name=ROAR_OF_RESISTANCE_NAME, type_line="Enchantment", owner="p1"
        )
        _add_card(
            state, "pw_p2", name="Jace", type_line="Legendary Planeswalker — Jace", owner="p2"
        )
        _add_card(
            state, "pw_p3", name="Chandra", type_line="Legendary Planeswalker — Chandra", owner="p3"
        )
        c_p1_at_p2 = _add_card(
            state,
            "card_p1_at_p2",
            name="Rebel",
            type_line="Creature — Rebel",
            owner="p1",
            annotations={"attacking": True, "attacking_player": "p2"},
        )
        c_p1_at_pw2 = _add_card(
            state,
            "card_p1_at_pw2",
            name="Soldier",
            type_line="Creature — Soldier",
            owner="p1",
            annotations={"attacking": True, "attacking_planeswalker": "pw_p2"},
        )
        c_p2_at_p3 = _add_card(
            state,
            "card_p2_at_p3",
            name="Goblin",
            type_line="Creature — Goblin",
            owner="p2",
            annotations={"attacking": True, "attacking_player": "p3"},
        )
        c_p2_at_pw3 = _add_card(
            state,
            "card_p2_at_pw3",
            name="Knight",
            type_line="Creature — Knight",
            owner="p2",
            annotations={"attacking": True, "attacking_planeswalker": "pw_p3"},
        )
        c_idle = _add_card(
            state,
            "c_idle",
            name="Idle Bear",
            type_line="Creature — Bear",
            owner="p1",
        )

        self.assertTrue(can_pay_roar_of_resistance_cost(host, "p1"))
        self.assertEqual(
            roar_of_resistance_pump_target_refs(host, "p1"),
            ("card_p1_at_p2", "card_p1_at_pw2", "card_p2_at_p3", "card_p2_at_pw3"),
        )

        handler = RoarOfResistanceChoiceHandler()
        item = _make_stack_item("trig-1", controller="p1", ref="roar")
        bound = bind_roar_of_resistance_effect(host, item, {"op": ROAR_OF_RESISTANCE_OP})
        self.assertIsNotNone(bound)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["mana_cost"], ROAR_OF_RESISTANCE_MANA_COST)

        comp = handler.complete(host, item, prep.continuation_effect, {"pay_cost": "pay"})
        actor, details = execute_roar_of_resistance_intent(host, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["paid"])
        self.assertEqual(details["mana_spent"], {"C": 1, "R": 1})
        self.assertEqual(state.players["p1"].mana_pool, {"R": 0, "C": 0, "W": 2})

        for c in (c_p1_at_p2, c_p1_at_pw2, c_p2_at_p3, c_p2_at_pw3):
            self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c, 3), 2)
        self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c_idle, 3), 0)
        self.assertEqual(host.events[-1]["code"], ROAR_OF_RESISTANCE_EVENT)
        self.assertEqual(len(state.players["p1"].stats[ROAR_OF_RESISTANCE_STATS_KEY]), 1)

    def test_excludes_creatures_attacking_controller_or_own_planeswalker(self) -> None:
        state = _make_state(seats=("p1", "p2", "p3"), turn_sequence=2)
        host = _FakeHost(state)
        state.players["p1"].mana_pool = {"R": 2}
        _add_card(
            state, "pw_p1", name="Elspeth", type_line="Legendary Planeswalker — Elspeth", owner="p1"
        )
        c_at_p1 = _add_card(
            state,
            "c_at_p1",
            name="Enemy A",
            type_line="Creature — Orc",
            owner="p2",
            annotations={"attacking": True, "attacking_player": "p1"},
        )
        c_at_pw1 = _add_card(
            state,
            "c_at_pw1",
            name="Enemy B",
            type_line="Creature — Orc",
            owner="p2",
            annotations={"attacking": True, "attacking_planeswalker": "pw_p1"},
        )
        c_no_def = _add_card(
            state,
            "c_no_def",
            name="Ambiguous",
            type_line="Creature — Orc",
            owner="p2",
            annotations={"attacking": True},
        )
        c_at_p3 = _add_card(
            state,
            "c_at_p3",
            name="Enemy C",
            type_line="Creature — Orc",
            owner="p2",
            annotations={"attacking": True, "attacking_player": "p3"},
        )
        c_phased = _add_card(
            state,
            "c_phased",
            name="Phased",
            type_line="Creature — Spirit",
            owner="p2",
            phased_out=True,
            annotations={"attacking": True, "attacking_player": "p3"},
        )
        c_gy = _add_card(
            state,
            "c_gy",
            name="Dead",
            type_line="Creature — Zombie",
            owner="p2",
            zone="graveyard",
            annotations={"attacking": True, "attacking_player": "p3"},
        )

        self.assertFalse(qualifies_for_roar_of_resistance_pump(host, "p1", c_at_p1))
        self.assertFalse(qualifies_for_roar_of_resistance_pump(host, "p1", c_at_pw1))
        self.assertFalse(qualifies_for_roar_of_resistance_pump(host, "p1", c_no_def))
        self.assertFalse(qualifies_for_roar_of_resistance_pump(host, "p1", c_phased))
        self.assertFalse(qualifies_for_roar_of_resistance_pump(host, "p1", c_gy))
        self.assertTrue(qualifies_for_roar_of_resistance_pump(host, "p1", c_at_p3))

        intent = RoarOfResistanceIntent(
            controller="p1", source_ref="roar", pay=True, turn_sequence=2
        )
        execute_roar_of_resistance_intent(host, intent)
        self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c_at_p1, 2), 0)
        self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c_at_pw1, 2), 0)
        self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c_no_def, 2), 0)
        self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c_at_p3, 2), 2)

    def test_decline_and_insufficient_mana_spend_nothing_and_pump_nothing(self) -> None:
        state = _make_state(seats=("p1", "p2"), turn_sequence=1)
        host = _FakeHost(state)
        state.players["p1"].mana_pool = {"R": 1, "G": 1}
        c = _add_card(
            state,
            "c_atk",
            name="Elf",
            type_line="Creature — Elf",
            owner="p1",
            annotations={"attacking": True, "attacking_player": "p2"},
        )
        handler = RoarOfResistanceChoiceHandler()
        item = _make_stack_item("trig-d", controller="p1")
        prep = handler.prepare(host, item, {"op": ROAR_OF_RESISTANCE_OP, "controller": "p1"})
        comp = handler.complete(host, item, prep.continuation_effect, {"pay_cost": "decline"})
        _actor, details = execute_roar_of_resistance_intent(host, comp.intents[0])
        self.assertFalse(details["paid"])
        self.assertEqual(state.players["p1"].mana_pool, {"R": 1, "G": 1})
        self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c, 1), 0)

        # Invalid choice fails closed.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep.continuation_effect, {"pay_cost": "maybe"})

        # Insufficient mana auto-continues with pay=False.
        state.players["p1"].mana_pool = {"R": 1}
        self.assertFalse(can_pay_roar_of_resistance_cost(host, "p1"))
        prep_low = handler.prepare(host, item, {"op": ROAR_OF_RESISTANCE_OP, "controller": "p1"})
        self.assertIsNone(prep_low.request)
        self.assertIsNotNone(prep_low.auto_continue)
        self.assertFalse(prep_low.preparation_intents[0].pay)
        execute_roar_of_resistance_intent(host, prep_low.preparation_intents[0])
        self.assertEqual(state.players["p1"].mana_pool, {"R": 1})
        self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c, 1), 0)

        # Forced pay without mana fails closed in both choice and runtime.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, {"controller": "p1"}, {"pay_cost": "pay"})
        with self.assertRaises(SemanticNodeError):
            execute_roar_of_resistance_intent(
                host,
                RoarOfResistanceIntent(controller="p1", source_ref="roar", pay=True),
            )
        with self.assertRaises(TypeError):
            execute_roar_of_resistance_intent(host, object())

    def test_stacking_eot_expiry_and_deterministic_hash(self) -> None:
        def _run_once() -> str:
            state = _make_state(seats=("p1", "p2"), turn_sequence=4)
            host = _FakeHost(state)
            state.players["p1"].mana_pool = {"R": 4}
            c = _add_card(
                state,
                "atk",
                name="Token",
                type_line="Creature — Soldier",
                owner="p1",
                annotations={"attacking": True, "attacking_player": "p2"},
            )
            intent = RoarOfResistanceIntent(
                controller="p1", source_ref="roar", pay=True, turn_sequence=4
            )
            execute_roar_of_resistance_intent(host, intent)
            execute_roar_of_resistance_intent(host, intent)
            self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c, 4), 4)
            self.assertEqual(roar_of_resistance_power_bonus_for_turn(host, c, 5), 0)
            self.assertEqual(state.players["p1"].mana_pool, {"R": 0})
            return authoritative_state_hash(state)

        self.assertEqual(_run_once(), _run_once())


if __name__ == "__main__":
    unittest.main()
