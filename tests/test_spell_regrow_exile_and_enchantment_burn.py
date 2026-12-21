"""Tests for Pull from the Deep and Starfall semantic runtime, choice handlers,
and wire specs.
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
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.spell_regrow_exile_and_enchantment_burn import (
    PullFromTheDeepChoiceHandler,
    SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS,
    StarfallChoiceHandler,
    register_spell_regrow_exile_and_enchantment_burn_choices,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.spell_regrow_exile_and_enchantment_burn import (
    PULL_FROM_THE_DEEP_CAPABILITY,
    PULL_FROM_THE_DEEP_EVENT,
    PULL_FROM_THE_DEEP_NAME,
    PULL_FROM_THE_DEEP_OP,
    PULL_FROM_THE_DEEP_ORACLE_ID,
    PULL_FROM_THE_DEEP_TEMPLATE_ID,
    PullFromTheDeepIntent,
    STARFALL_CAPABILITY,
    STARFALL_DAMAGE_AMOUNT,
    STARFALL_EVENT,
    STARFALL_NAME,
    STARFALL_OP,
    STARFALL_ORACLE_ID,
    STARFALL_TEMPLATE_ID,
    StarfallIntent,
    bind_spell_regrow_exile_and_enchantment_burn_effect,
    execute_spell_regrow_exile_and_enchantment_burn_intent,
    legal_pull_from_the_deep_targets,
    legal_starfall_targets,
)
import atexit
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional08-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None


def _open_card_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional08-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    db = CardDatabase(_RECOVERY_DB_PATH)
    atexit.register(db.close)
    return db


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
    life: int = 40,
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True, life=life)
        for seat in seats
    }
    state = GameState(
        game_id="test-spell-regrow-enchant-burn",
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
    name: str,
    *,
    owner: str = "p1",
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Human",
    phased_out: bool = False,
) -> CardInstance:
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=f"oid-{ref}",
        printed_name=name,
        marked_damage=0,
        owner=owner,
        controller=ctrl,
        zone=zone,
        tapped=False,
        phased_out=phased_out,
        annotations={"type_line": type_line},
    )
    state.cards[ref] = card
    if hasattr(state, "oracle_cache") and isinstance(state.oracle_cache, dict):
        state.oracle_cache[ref] = {"name": name, "type_line": type_line}
    player = state.players[owner]
    if zone == "graveyard" and hasattr(player, "graveyard") and isinstance(player.graveyard, list):
        player.graveyard.append(ref)
    elif zone == "hand" and hasattr(player, "hand") and isinstance(player.hand, list):
        player.hand.append(ref)
    elif zone == "library" and hasattr(player, "library") and isinstance(player.library, list):
        player.library.append(ref)
    elif zone == "exile" and hasattr(player, "exile") and isinstance(player.exile, list):
        player.exile.append(ref)
    elif zone == "battlefield" and hasattr(state.players[ctrl], "battlefield") and isinstance(state.players[ctrl].battlefield, list):
        state.players[ctrl].battlefield.append(ref)
    return card


def _make_stack_item(
    ref: str,
    name: str,
    controller: str,
) -> StackItem:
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


class TestSpellRegrowExileAndEnchantmentBurn(unittest.TestCase):
    def test_pull_from_the_deep_returns_instant_and_sorcery_and_exiles_self(self) -> None:
        state = _make_state()
        _add_card(state, "pftd", PULL_FROM_THE_DEEP_NAME, owner="p1", zone="stack", type_line="Sorcery")
        _add_card(state, "inst1", "Counterspell", owner="p1", zone="graveyard", type_line="Instant")
        _add_card(state, "sorc1", "Divination", owner="p1", zone="graveyard", type_line="Sorcery")
        host = _FakeHost(state)
        handler = PullFromTheDeepChoiceHandler()
        registry = SemanticChoiceRegistry(())
        registry.register(handler)
        item = _make_stack_item("pftd", PULL_FROM_THE_DEEP_NAME, "p1")

        prep = handler.prepare(host, item, {"op": PULL_FROM_THE_DEEP_OP, "controller": "p1", "source_ref": "pftd"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.zones, ("graveyard",))
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertEqual(set(prep.request.choice.legal_refs), {"inst1", "sorc1"})

        comp = handler.complete(host, prep.request, prep.continuation_effect, {"selected_refs": ["inst1", "sorc1"]})
        self.assertEqual(len(comp.intents), 1)
        result = execute_spell_regrow_exile_and_enchantment_burn_intent(host, comp.intents[0])

        self.assertFalse(result["fizzled"])
        self.assertTrue(result["exiled_self"])
        self.assertEqual(set(result["returned_refs"]), {"inst1", "sorc1"})
        self.assertIn("inst1", state.players["p1"].zones["hand"])
        self.assertIn("sorc1", state.players["p1"].zones["hand"])
        self.assertNotIn("inst1", state.players["p1"].zones["graveyard"])
        self.assertNotIn("sorc1", state.players["p1"].zones["graveyard"])
        self.assertIn("pftd", state.players["p1"].zones["exile"])
        self.assertEqual(state.cards["pftd"].zone, "exile")
        self.assertEqual(host.events[-1]["code"], PULL_FROM_THE_DEEP_EVENT)

    def test_pull_from_the_deep_zero_targets_still_exiles_self(self) -> None:
        state = _make_state()
        _add_card(state, "pftd", PULL_FROM_THE_DEEP_NAME, owner="p1", zone="stack", type_line="Sorcery")
        host = _FakeHost(state)
        handler = PullFromTheDeepChoiceHandler()
        item = _make_stack_item("pftd", PULL_FROM_THE_DEEP_NAME, "p1")

        prep = handler.prepare(host, item, {"op": PULL_FROM_THE_DEEP_OP, "controller": "p1", "source_ref": "pftd"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        result = execute_spell_regrow_exile_and_enchantment_burn_intent(host, prep.preparation_intents[0])

        self.assertFalse(result["fizzled"])
        self.assertTrue(result["exiled_self"])
        self.assertEqual(result["returned_refs"], ())
        self.assertIn("pftd", state.players["p1"].zones["exile"])

    def test_pull_from_the_deep_rejects_two_instants_and_opponent_graveyard(self) -> None:
        state = _make_state()
        _add_card(state, "pftd", PULL_FROM_THE_DEEP_NAME, owner="p1", zone="stack", type_line="Sorcery")
        _add_card(state, "inst1", "Opt", owner="p1", zone="graveyard", type_line="Instant")
        _add_card(state, "inst2", "Brainstorm", owner="p1", zone="graveyard", type_line="Instant")
        _add_card(state, "opp_sorc", "Ponder", owner="p2", zone="graveyard", type_line="Sorcery")
        host = _FakeHost(state)
        handler = PullFromTheDeepChoiceHandler()
        item = _make_stack_item("pftd", PULL_FROM_THE_DEEP_NAME, "p1")

        instants, sorceries = legal_pull_from_the_deep_targets(host, "p1")
        self.assertEqual(instants, ("inst1", "inst2"))
        self.assertEqual(sorceries, ())

        prep = handler.prepare(host, item, {"op": PULL_FROM_THE_DEEP_OP, "controller": "p1", "source_ref": "pftd"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertNotIn("opp_sorc", prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep.request, prep.continuation_effect, {"selected_refs": ["inst1", "inst2"]})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, prep.request, prep.continuation_effect, {"selected_refs": ["opp_sorc"]})

    def test_pull_from_the_deep_fizzles_without_exiling_when_all_targets_illegal(self) -> None:
        state = _make_state()
        _add_card(state, "pftd", PULL_FROM_THE_DEEP_NAME, owner="p1", zone="stack", type_line="Sorcery")
        _add_card(state, "inst1", "Opt", owner="p1", zone="exile", type_line="Instant")
        host = _FakeHost(state)
        intent = PullFromTheDeepIntent(controller="p1", source_ref="pftd", instant_ref="inst1", sorcery_ref="")

        result = execute_spell_regrow_exile_and_enchantment_burn_intent(host, intent)
        self.assertTrue(result["fizzled"])
        self.assertFalse(result["exiled_self"])
        self.assertNotIn("pftd", state.players["p1"].zones["exile"])
        self.assertEqual(result["returned_refs"], ())

    def test_pull_from_the_deep_partial_resolution_when_one_target_leaves_graveyard(self) -> None:
        state = _make_state()
        _add_card(state, "pftd", PULL_FROM_THE_DEEP_NAME, owner="p1", zone="stack", type_line="Sorcery")
        _add_card(state, "inst1", "Opt", owner="p1", zone="exile", type_line="Instant")
        _add_card(state, "sorc1", "Divination", owner="p1", zone="graveyard", type_line="Sorcery")
        host = _FakeHost(state)
        intent = PullFromTheDeepIntent(controller="p1", source_ref="pftd", instant_ref="inst1", sorcery_ref="sorc1")

        result = execute_spell_regrow_exile_and_enchantment_burn_intent(host, intent)
        self.assertFalse(result["fizzled"])
        self.assertTrue(result["exiled_self"])
        self.assertEqual(result["returned_refs"], ("sorc1",))
        self.assertIn("sorc1", state.players["p1"].zones["hand"])
        self.assertIn("pftd", state.players["p1"].zones["exile"])

    def test_pull_from_the_deep_rejects_duplicate_target_on_execute(self) -> None:
        state = _make_state()
        host = _FakeHost(state)
        intent = PullFromTheDeepIntent(controller="p1", source_ref="pftd", instant_ref="same", sorcery_ref="same")
        with self.assertRaises(SemanticNodeError):
            execute_spell_regrow_exile_and_enchantment_burn_intent(host, intent)

    def test_starfall_deals_3_to_nonenchantment_creature_only(self) -> None:
        state = _make_state()
        _add_card(state, "sf", STARFALL_NAME, owner="p1", zone="stack", type_line="Instant")
        _add_card(state, "c1", "Hill Giant", owner="p2", zone="battlefield", type_line="Creature — Giant")
        host = _FakeHost(state)
        handler = StarfallChoiceHandler()
        item = _make_stack_item("sf", STARFALL_NAME, "p1")

        prep = handler.prepare(host, item, {"op": STARFALL_OP, "controller": "p1", "source_ref": "sf"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("c1",))
        comp = handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "c1"})
        result = execute_spell_regrow_exile_and_enchantment_burn_intent(host, comp.intents[0])

        self.assertFalse(result["fizzled"])
        self.assertFalse(result["is_enchantment"])
        self.assertEqual(result["creature_damage"], STARFALL_DAMAGE_AMOUNT)
        self.assertEqual(result["controller_damage"], 0)
        self.assertEqual(state.cards["c1"].marked_damage, 3)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(host.events[-1]["code"], STARFALL_EVENT)

    def test_starfall_deals_3_to_enchantment_creature_and_its_controller(self) -> None:
        state = _make_state()
        _add_card(state, "sf", STARFALL_NAME, owner="p1", zone="stack", type_line="Instant")
        _add_card(
            state,
            "ec1",
            "Nyx-Fleece Ram",
            owner="p2",
            controller="p3",
            zone="battlefield",
            type_line="Enchantment Creature — Sheep",
        )
        host = _FakeHost(state)
        intent = bind_spell_regrow_exile_and_enchantment_burn_effect(
            host,
            _make_stack_item("sf", STARFALL_NAME, "p1"),
            {"op": STARFALL_OP, "controller": "p1", "source_ref": "sf", "target_ref": "ec1"},
        )
        self.assertIsInstance(intent, StarfallIntent)
        result = execute_spell_regrow_exile_and_enchantment_burn_intent(host, intent)

        self.assertFalse(result["fizzled"])
        self.assertTrue(result["is_enchantment"])
        self.assertEqual(result["creature_damage"], 3)
        self.assertEqual(result["controller_damage"], 3)
        self.assertEqual(result["target_controller"], "p3")
        self.assertEqual(state.cards["ec1"].marked_damage, 3)
        self.assertEqual(state.players["p3"].life, 37)
        self.assertEqual(state.players["p2"].life, 40)

    def test_starfall_fizzles_when_target_phased_out_or_missing(self) -> None:
        state = _make_state()
        _add_card(
            state,
            "ec1",
            "Courser of Kruphix",
            owner="p2",
            zone="battlefield",
            type_line="Enchantment Creature — Centaur",
            phased_out=True,
        )
        host = _FakeHost(state)
        self.assertEqual(legal_starfall_targets(host, "p1"), ())

        result = execute_spell_regrow_exile_and_enchantment_burn_intent(
            host, StarfallIntent(controller="p1", source_ref="sf", target_ref="ec1")
        )
        self.assertTrue(result["fizzled"])
        self.assertEqual(result["creature_damage"], 0)
        self.assertEqual(result["controller_damage"], 0)
        self.assertEqual(state.cards["ec1"].marked_damage, 0)
        self.assertEqual(state.players["p2"].life, 40)

    def test_starfall_replay_hash_deterministic_and_wire_specs_compile(self) -> None:
        def run_once() -> str:
            state = _make_state()
            _add_card(state, "pftd", PULL_FROM_THE_DEEP_NAME, owner="p1", zone="stack", type_line="Sorcery")
            _add_card(state, "inst1", "Opt", owner="p1", zone="graveyard", type_line="Instant")
            _add_card(
                state,
                "ec1",
                "Eidolon of Blossoms",
                owner="p2",
                zone="battlefield",
                type_line="Enchantment Creature — Spirit",
            )
            host = _FakeHost(state)
            execute_spell_regrow_exile_and_enchantment_burn_intent(
                host, PullFromTheDeepIntent(controller="p1", source_ref="pftd", instant_ref="inst1")
            )
            execute_spell_regrow_exile_and_enchantment_burn_intent(
                host, StarfallIntent(controller="p1", source_ref="sf", target_ref="ec1")
            )
            return authoritative_state_hash(state)

        self.assertEqual(run_once(), run_once())

        handlers = load_p2_wire_spec_handlers()
        handler_names: set[str] = set()
        for h in handlers:
            handler_names.update(getattr(h, "face_names", ()))
        self.assertIn(PULL_FROM_THE_DEEP_NAME, handler_names)
        self.assertIn(STARFALL_NAME, handler_names)

        choice_reg = SemanticChoiceRegistry(())
        register_spell_regrow_exile_and_enchantment_burn_choices(choice_reg)
        self.assertEqual(len(SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_CHOICE_HANDLERS), 2)
        self.assertIsNotNone(choice_reg.handler_for_operation(PULL_FROM_THE_DEEP_OP))
        self.assertIsNotNone(choice_reg.handler_for_operation(STARFALL_OP))

        cap_reg = CapabilityRegistry(read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY))
        db = _open_card_db()
        pftd_rec = db.lookup(PULL_FROM_THE_DEEP_NAME)
        sf_rec = db.lookup(STARFALL_NAME)
        self.assertEqual(pftd_rec.oracle_id, PULL_FROM_THE_DEEP_ORACLE_ID)
        self.assertEqual(sf_rec.oracle_id, STARFALL_ORACLE_ID)

        pftd_ir = compile_oracle_card(pftd_rec, capability_registry=cap_reg)
        self.assertEqual(pftd_ir.faces[0].nodes[0].template_id, PULL_FROM_THE_DEEP_TEMPLATE_ID)
        self.assertIn(PULL_FROM_THE_DEEP_CAPABILITY, pftd_ir.faces[0].nodes[0].capability_dependencies)

        sf_ir = compile_oracle_card(sf_rec, capability_registry=cap_reg)
        self.assertEqual(sf_ir.faces[0].nodes[0].template_id, STARFALL_TEMPLATE_ID)
        self.assertIn(STARFALL_CAPABILITY, sf_ir.faces[0].nodes[0].capability_dependencies)


if __name__ == "__main__":
    unittest.main()
