"""Tests for Bioshift and Coerced Confession semantic runtime, choice handlers,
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
from quorune.semantic_choices.plus_counter_transfer_and_mill_creature_draw import (
    BioshiftChoiceHandler,
    CoercedConfessionChoiceHandler,
    PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS,
    register_plus_counter_transfer_and_mill_creature_draw_choices,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.plus_counter_transfer_and_mill_creature_draw import (
    BIOSHIFT_CAPABILITY,
    BIOSHIFT_COUNTER_PLACED_EVENT,
    BIOSHIFT_COUNTER_REMOVED_EVENT,
    BIOSHIFT_EVENT,
    BIOSHIFT_NAME,
    BIOSHIFT_OP,
    BIOSHIFT_ORACLE_ID,
    BIOSHIFT_TEMPLATE_ID,
    BioshiftIntent,
    COERCED_CONFESSION_CAPABILITY,
    COERCED_CONFESSION_EVENT,
    COERCED_CONFESSION_MILL_COUNT,
    COERCED_CONFESSION_NAME,
    COERCED_CONFESSION_OP,
    COERCED_CONFESSION_ORACLE_ID,
    COERCED_CONFESSION_TEMPLATE_ID,
    CoercedConfessionIntent,
    PLUS_ONE_COUNTER_KEY,
    bind_plus_counter_transfer_and_mill_creature_draw_effect,
    execute_plus_counter_transfer_and_mill_creature_draw_intent,
    legal_bioshift_target_pairs,
    legal_coerced_confession_targets,
    plus_one_counter_count,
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
        game_id="test-plus-counter-transfer-mill-draw",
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
    counters: dict[str, int] | None = None,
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
        counters=dict(counters or {}),
        annotations={"type_line": type_line},
    )
    state.cards[ref] = card
    if hasattr(state, "oracle_cache") and isinstance(state.oracle_cache, dict):
        state.oracle_cache[ref] = {"name": name, "type_line": type_line}
    seat_for_zone = ctrl if zone == "battlefield" else owner
    if seat_for_zone in state.players:
        zones = state.players[seat_for_zone].zones
        if zone in zones and isinstance(zones[zone], list):
            zones[zone].append(ref)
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


class TestPlusCounterTransferAndMillCreatureDraw(unittest.TestCase):
    def test_bioshift_moves_chosen_plus_one_counters_and_emits_remove_and_place(self) -> None:
        state = _make_state()
        _add_card(state, "bio", BIOSHIFT_NAME, owner="p1", zone="stack", type_line="Instant")
        src = _add_card(
            state,
            "src",
            "Experiment One",
            owner="p1",
            zone="battlefield",
            counters={PLUS_ONE_COUNTER_KEY: 3},
        )
        dst = _add_card(
            state,
            "dst",
            "Grizzly Bears",
            owner="p1",
            zone="battlefield",
            counters={PLUS_ONE_COUNTER_KEY: 1},
        )
        host = _FakeHost(state)
        handler = BioshiftChoiceHandler()
        registry = SemanticChoiceRegistry(())
        registry.register(handler)
        item = _make_stack_item("bio", BIOSHIFT_NAME, "p1")

        prep_pair = handler.prepare(
            host,
            item,
            {"op": BIOSHIFT_OP, "controller": "p1", "source_ref": "bio"},
        )
        self.assertIsNotNone(prep_pair.request)
        self.assertIn("src->dst", prep_pair.request.choice.legal_values)

        comp_pair = handler.complete(
            host,
            prep_pair.request,
            prep_pair.continuation_effect,
            {"target_pair": "src->dst"},
        )
        self.assertEqual(len(comp_pair.prepend_effects), 1)

        prep_count = handler.prepare(host, item, comp_pair.prepend_effects[0])
        self.assertIsNotNone(prep_count.request)
        self.assertEqual(prep_count.request.choice.legal_values, (0, 1, 2, 3))

        comp_count = handler.complete(
            host,
            prep_count.request,
            prep_count.continuation_effect,
            {"count": 2},
        )
        self.assertEqual(len(comp_count.intents), 1)
        result = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host, comp_count.intents[0]
        )

        self.assertFalse(result["fizzled"])
        self.assertEqual(result["moved_count"], 2)
        self.assertEqual(result["removed_from"], "src")
        self.assertEqual(result["placed_on"], "dst")
        self.assertEqual(plus_one_counter_count(src), 1)
        self.assertEqual(plus_one_counter_count(dst), 3)
        event_codes = [ev["code"] for ev in host.events]
        self.assertIn(BIOSHIFT_COUNTER_REMOVED_EVENT, event_codes)
        self.assertIn(BIOSHIFT_COUNTER_PLACED_EVENT, event_codes)
        self.assertEqual(event_codes[-1], BIOSHIFT_EVENT)

    def test_bioshift_allows_moving_zero_counters_and_clears_depleted_key(self) -> None:
        state = _make_state()
        _add_card(state, "bio", BIOSHIFT_NAME, owner="p1", zone="stack", type_line="Instant")
        src = _add_card(
            state,
            "src",
            "Experiment One",
            owner="p1",
            zone="battlefield",
            counters={PLUS_ONE_COUNTER_KEY: 2},
        )
        dst = _add_card(state, "dst", "Grizzly Bears", owner="p1", zone="battlefield")
        host = _FakeHost(state)

        res_zero = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host,
            BioshiftIntent(controller="p1", source_ref="bio", from_ref="src", to_ref="dst", count=0),
        )
        self.assertFalse(res_zero["fizzled"])
        self.assertEqual(res_zero["moved_count"], 0)
        self.assertEqual(plus_one_counter_count(src), 2)
        self.assertEqual(plus_one_counter_count(dst), 0)

        res_all = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host,
            BioshiftIntent(controller="p1", source_ref="bio", from_ref="src", to_ref="dst", count=2),
        )
        self.assertFalse(res_all["fizzled"])
        self.assertEqual(res_all["moved_count"], 2)
        self.assertNotIn(PLUS_ONE_COUNTER_KEY, src.counters)
        self.assertEqual(plus_one_counter_count(dst), 2)

    def test_bioshift_fizzles_when_controllers_diverge_before_resolution(self) -> None:
        state = _make_state()
        _add_card(state, "bio", BIOSHIFT_NAME, owner="p1", zone="stack", type_line="Instant")
        src = _add_card(
            state,
            "src",
            "Experiment One",
            owner="p1",
            controller="p1",
            zone="battlefield",
            counters={PLUS_ONE_COUNTER_KEY: 2},
        )
        dst = _add_card(
            state,
            "dst",
            "Grizzly Bears",
            owner="p1",
            controller="p1",
            zone="battlefield",
        )
        host = _FakeHost(state)
        pairs = legal_bioshift_target_pairs(host, "p1")
        self.assertIn(("src", "dst"), pairs)

        # Simulate control change before resolution (Bioshift ruling 2013-01-24).
        dst.controller = "p2"
        result = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host,
            BioshiftIntent(controller="p1", source_ref="bio", from_ref="src", to_ref="dst", count=2),
        )
        self.assertTrue(result["fizzled"])
        self.assertEqual(result["reason"], "different_controllers")
        self.assertEqual(result["moved_count"], 0)
        self.assertEqual(plus_one_counter_count(src), 2)
        self.assertEqual(plus_one_counter_count(dst), 0)

    def test_bioshift_rejects_same_creature_different_controllers_and_negative_count(self) -> None:
        state = _make_state()
        _add_card(state, "bio", BIOSHIFT_NAME, owner="p1", zone="stack", type_line="Instant")
        _add_card(
            state,
            "p1c",
            "Experiment One",
            owner="p1",
            controller="p1",
            zone="battlefield",
            counters={PLUS_ONE_COUNTER_KEY: 2},
        )
        _add_card(
            state,
            "p2c",
            "Hill Giant",
            owner="p2",
            controller="p2",
            zone="battlefield",
        )
        host = _FakeHost(state)
        handler = BioshiftChoiceHandler()
        item = _make_stack_item("bio", BIOSHIFT_NAME, "p1")

        self.assertEqual(legal_bioshift_target_pairs(host, "p1"), ())
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": BIOSHIFT_OP,
                    "controller": "p1",
                    "source_ref": "bio",
                    "from_ref": "p1c",
                    "to_ref": "p2c",
                },
            )
        with self.assertRaises(SemanticNodeError):
            execute_plus_counter_transfer_and_mill_creature_draw_intent(
                host,
                BioshiftIntent(
                    controller="p1",
                    source_ref="bio",
                    from_ref="p1c",
                    to_ref="p2c",
                    count=-1,
                ),
            )

    def test_bioshift_rejects_phased_out_and_missing_targets(self) -> None:
        state = _make_state()
        _add_card(state, "bio", BIOSHIFT_NAME, owner="p1", zone="stack", type_line="Instant")
        src = _add_card(
            state,
            "src",
            "Experiment One",
            owner="p1",
            zone="battlefield",
            counters={PLUS_ONE_COUNTER_KEY: 2},
        )
        dst = _add_card(
            state,
            "dst",
            "Grizzly Bears",
            owner="p1",
            zone="battlefield",
            phased_out=True,
        )
        host = _FakeHost(state)
        result = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host,
            BioshiftIntent(controller="p1", source_ref="bio", from_ref="src", to_ref="dst", count=1),
        )
        self.assertTrue(result["fizzled"])
        self.assertEqual(result["reason"], "illegal_destination_creature")
        self.assertEqual(plus_one_counter_count(src), 2)
        self.assertEqual(plus_one_counter_count(dst), 0)

    def test_coerced_confession_mills_four_and_draws_for_each_creature_milled(self) -> None:
        state = _make_state()
        _add_card(
            state,
            "cc",
            COERCED_CONFESSION_NAME,
            owner="p1",
            zone="stack",
            type_line="Sorcery",
        )
        # p2 library (end is top of library in Quorune)
        _add_card(state, "opp_bottom", "Island", owner="p2", zone="library", type_line="Basic Land — Island")
        _add_card(state, "opp_m4", "Bear", owner="p2", zone="library", type_line="Creature — Bear")
        _add_card(state, "opp_m3", "Cancel", owner="p2", zone="library", type_line="Instant")
        _add_card(state, "opp_m2", "Angel", owner="p2", zone="library", type_line="Creature — Angel")
        _add_card(state, "opp_m1", "Swamp", owner="p2", zone="library", type_line="Basic Land — Swamp")
        # p1 library to draw from
        _add_card(state, "ctl_d3", "Forest", owner="p1", zone="library", type_line="Basic Land — Forest")
        _add_card(state, "ctl_d2", "Opt", owner="p1", zone="library", type_line="Instant")
        _add_card(state, "ctl_d1", "Sol Ring", owner="p1", zone="library", type_line="Artifact")

        host = _FakeHost(state)
        handler = CoercedConfessionChoiceHandler()
        item = _make_stack_item("cc", COERCED_CONFESSION_NAME, "p1")

        prep = handler.prepare(
            host,
            item,
            {"op": COERCED_CONFESSION_OP, "controller": "p1", "source_ref": "cc"},
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, ("p1", "p2", "p3"))

        comp = handler.complete(
            host,
            prep.request,
            prep.continuation_effect,
            {"target_player": "p2"},
        )
        result = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host, comp.intents[0]
        )

        self.assertFalse(result["fizzled"])
        self.assertEqual(result["milled_refs"], ("opp_m1", "opp_m2", "opp_m3", "opp_m4"))
        self.assertEqual(result["creature_refs_milled"], ("opp_m2", "opp_m4"))
        self.assertEqual(result["creature_cards_milled"], 2)
        self.assertEqual(result["cards_drawn"], 2)
        self.assertEqual(result["drawn_refs"], ("ctl_d1", "ctl_d2"))
        self.assertEqual(state.players["p2"].zones["library"], ["opp_bottom"])
        self.assertEqual(state.players["p1"].zones["hand"], ["ctl_d1", "ctl_d2"])
        self.assertEqual(host.events[-1]["code"], COERCED_CONFESSION_EVENT)

    def test_coerced_confession_handles_short_library_and_zero_creatures(self) -> None:
        state = _make_state()
        _add_card(
            state,
            "cc",
            COERCED_CONFESSION_NAME,
            owner="p1",
            zone="stack",
            type_line="Sorcery",
        )
        _add_card(state, "opp_l2", "Island", owner="p2", zone="library", type_line="Basic Land — Island")
        _add_card(state, "opp_l1", "Swamp", owner="p2", zone="library", type_line="Basic Land — Swamp")
        _add_card(state, "ctl_d1", "Sol Ring", owner="p1", zone="library", type_line="Artifact")

        host = _FakeHost(state)
        result = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host,
            CoercedConfessionIntent(controller="p1", source_ref="cc", target_player="p2"),
        )
        self.assertFalse(result["fizzled"])
        self.assertEqual(len(result["milled_refs"]), 2)
        self.assertLess(len(result["milled_refs"]), COERCED_CONFESSION_MILL_COUNT)
        self.assertEqual(result["creature_cards_milled"], 0)
        self.assertEqual(result["cards_drawn"], 0)
        self.assertEqual(state.players["p1"].zones["hand"], [])

    def test_coerced_confession_fizzles_on_illegal_or_missing_target_player(self) -> None:
        state = _make_state()
        _add_card(
            state,
            "cc",
            COERCED_CONFESSION_NAME,
            owner="p1",
            zone="stack",
            type_line="Sorcery",
        )
        host = _FakeHost(state)
        handler = CoercedConfessionChoiceHandler()
        item = _make_stack_item("cc", COERCED_CONFESSION_NAME, "p1")

        self.assertEqual(legal_coerced_confession_targets(host), ("p1", "p2", "p3"))
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                host,
                item,
                {
                    "op": COERCED_CONFESSION_OP,
                    "controller": "p1",
                    "source_ref": "cc",
                    "target_player": "p9",
                },
            )
        result = execute_plus_counter_transfer_and_mill_creature_draw_intent(
            host,
            CoercedConfessionIntent(controller="p1", source_ref="cc", target_player="p9"),
        )
        self.assertTrue(result["fizzled"])
        self.assertEqual(result["cards_drawn"], 0)

    def test_replay_hash_deterministic_and_wire_specs_compile(self) -> None:
        registry = SemanticChoiceRegistry(())
        register_plus_counter_transfer_and_mill_creature_draw_choices(registry)
        self.assertEqual(len(PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS), 2)

        wire_handlers = load_p2_wire_spec_handlers()
        by_card = {fn: h for h in wire_handlers for fn in (getattr(h, "face_names", ()) or ())}
        self.assertIn(BIOSHIFT_NAME, by_card)
        self.assertIn(COERCED_CONFESSION_NAME, by_card)

        db = _open_card_db()
        cap_reg = CapabilityRegistry(
            read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        )
        for name, oid, template_id, cap_id in (
            (BIOSHIFT_NAME, BIOSHIFT_ORACLE_ID, BIOSHIFT_TEMPLATE_ID, BIOSHIFT_CAPABILITY),
            (
                COERCED_CONFESSION_NAME,
                COERCED_CONFESSION_ORACLE_ID,
                COERCED_CONFESSION_TEMPLATE_ID,
                COERCED_CONFESSION_CAPABILITY,
            ),
        ):
            rec = db.lookup(name)
            self.assertEqual(rec.oracle_id, oid)
            ir = compile_oracle_card(rec, capability_registry=cap_reg)
            self.assertGreaterEqual(len(ir.faces[0].nodes), 1)
            node = ir.faces[0].nodes[0]
            self.assertEqual(node.template_id, template_id)
            self.assertIn(cap_id, node.capability_dependencies)

        # Replay determinism check for bind + execute
        hashes: list[str] = []
        for _ in range(2):
            state = _make_state()
            _add_card(state, "bio", BIOSHIFT_NAME, owner="p1", zone="stack", type_line="Instant")
            _add_card(
                state,
                "src",
                "Experiment One",
                owner="p1",
                zone="battlefield",
                counters={PLUS_ONE_COUNTER_KEY: 2},
            )
            _add_card(state, "dst", "Grizzly Bears", owner="p1", zone="battlefield")
            host = _FakeHost(state)
            item = _make_stack_item("bio", BIOSHIFT_NAME, "p1")
            intent = bind_plus_counter_transfer_and_mill_creature_draw_effect(
                host,
                item,
                {"op": BIOSHIFT_OP, "from_ref": "src", "to_ref": "dst", "count": 1},
            )
            execute_plus_counter_transfer_and_mill_creature_draw_intent(host, intent)
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
