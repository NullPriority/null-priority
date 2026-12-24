"""Tests for Reckless Cohort and Chandra's Fury."""

from __future__ import annotations

import hashlib
import json
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.ally_forced_attack_and_player_board_ping import (
    ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_CHOICE_HANDLERS,
    ChandrasFuryTargetChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.ally_forced_attack_and_player_board_ping import (
    ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_INTENT_TYPES,
    ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS,
    CHANDRAS_FURY_CAPABILITY,
    CHANDRAS_FURY_OP,
    CHANDRAS_FURY_ORACLE_ID,
    CHANDRAS_FURY_STATS_KEY,
    RECKLESS_COHORT_CAPABILITY,
    RECKLESS_COHORT_OP,
    RECKLESS_COHORT_ORACLE_ID,
    RECKLESS_COHORT_STATS_KEY,
    AllyForcedAttackIntent,
    ChandrasFuryIntent,
    bind_ally_forced_attack_and_player_board_ping_effect,
    controller_controls_another_ally,
    evaluate_reckless_cohort_attack_requirement,
    execute_ally_forced_attack_and_player_board_ping_intent,
)
from quorune.model import StackItem
import atexit
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional02-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None


def _open_recovery_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional02-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    db = CardDatabase(_RECOVERY_DB_PATH)
    atexit.register(db.close)
    return db

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    in_game: bool = True
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubCard:
    ref: str
    name: str
    type_line: str
    controller: str
    owner: str = ""
    zone: str = "battlefield"
    tapped: bool = False
    summoning_sick: bool = False
    damage: int = 0
    damage_marked: int = 0
    loyalty: int | None = None
    keywords: tuple[str, ...] = ()
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.owner:
            self.owner = self.controller


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state


def _make_base_state() -> _StubState:
    return _StubState(
        players={
            "p1": _StubPlayer(seat="p1", life=40),
            "p2": _StubPlayer(seat="p2", life=40),
            "p3": _StubPlayer(seat="p3", life=40),
        },
        cards={
            "cohort": _StubCard(
                ref="cohort",
                name="Reckless Cohort",
                type_line="Creature — Human Warrior Ally",
                controller="p1",
            ),
        },
    )


class WireSpecAndRegistryTests(unittest.TestCase):
    def test_wire_spec_handlers_load_and_match_ops(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        face_names = {name for h in handlers for name in h.face_names}
        self.assertIn("Reckless Cohort", face_names)
        self.assertIn("Chandra's Fury", face_names)
        self.assertIn(RECKLESS_COHORT_OP, ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS)
        self.assertIn(CHANDRAS_FURY_OP, ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS)
        self.assertEqual(len(ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_INTENT_TYPES), 2)

    def test_cap_fragment_has_exact_fields_and_new_ids(self) -> None:
        frag_path = ROOT / "local" / "cap-fragments" / "ally_forced_attack_and_player_board_ping.json"
        if not frag_path.exists():
            self.skipTest(f"gitignored local fragment absent: {frag_path}")
        frag = json.loads(frag_path.read_text(encoding="utf-8"))
        shard0 = json.loads(
            (ROOT / "quorune" / "rules" / "capability-registry-shards" / "shard-00.json").read_text(
                encoding="utf-8"
            )
        )
        expected_keys = set(shard0["capabilities"][0].keys())
        seen_ids = set()
        for entry in frag["capabilities"]:
            self.assertEqual(set(entry.keys()), expected_keys)
            seen_ids.add(entry["id"])
        self.assertEqual(seen_ids, {RECKLESS_COHORT_CAPABILITY, CHANDRAS_FURY_CAPABILITY})

    def test_optional_pinned_card_db_lookup(self) -> None:
        db = _open_recovery_db()
        cohort = db.by_oracle_id(RECKLESS_COHORT_ORACLE_ID)
        fury = db.by_oracle_id(CHANDRAS_FURY_ORACLE_ID)
        self.assertEqual(cohort.name, "Reckless Cohort")
        self.assertEqual(fury.name, "Chandra's Fury")


class AllyForcedAttackTests(unittest.TestCase):
    def test_must_attack_without_another_ally_and_optional_with_another_ally(self) -> None:
        state = _make_base_state()
        host = _StubHost(state)
        self.assertFalse(controller_controls_another_ally(host, "p1", "cohort"))
        res_alone = evaluate_reckless_cohort_attack_requirement(host, source_ref="cohort", controller="p1")
        self.assertTrue(res_alone["can_attack"])
        self.assertTrue(res_alone["must_attack"])
        self.assertEqual(res_alone["reason"], "no_other_ally")

        state.cards["ally2"] = _StubCard(
            ref="ally2",
            name="Kor Bladewhirl",
            type_line="Creature — Kor Soldier Ally",
            controller="p1",
        )
        self.assertTrue(controller_controls_another_ally(host, "p1", "cohort"))
        res_with_ally = evaluate_reckless_cohort_attack_requirement(
            host, source_ref="cohort", controller="p1"
        )
        self.assertTrue(res_with_ally["can_attack"])
        self.assertFalse(res_with_ally["must_attack"])
        self.assertEqual(res_with_ally["reason"], "controls_another_ally")

    def test_opponent_ally_does_not_satisfy_control_condition(self) -> None:
        state = _make_base_state()
        state.cards["opp_ally"] = _StubCard(
            ref="opp_ally",
            name="Enemy Ally",
            type_line="Creature — Elf Ally",
            controller="p2",
        )
        host = _StubHost(state)
        self.assertFalse(controller_controls_another_ally(host, "p1", "cohort"))
        res = evaluate_reckless_cohort_attack_requirement(host, source_ref="cohort", controller="p1")
        self.assertTrue(res["must_attack"])

    def test_tapped_and_cant_attack_do_not_force_attack(self) -> None:
        state = _make_base_state()
        state.cards["cohort"].tapped = True
        host = _StubHost(state)
        res_tapped = evaluate_reckless_cohort_attack_requirement(host, source_ref="cohort", controller="p1")
        self.assertFalse(res_tapped["must_attack"])
        self.assertEqual(res_tapped["reason"], "tapped")

        state.cards["cohort"].tapped = False
        res_cant = evaluate_reckless_cohort_attack_requirement(
            host, source_ref="cohort", controller="p1", cant_attack=True
        )
        self.assertFalse(res_cant["must_attack"])
        self.assertEqual(res_cant["reason"], "cant_attack")

    def test_summoning_sick_with_and_without_haste_and_unpaid_cost(self) -> None:
        state = _make_base_state()
        state.cards["cohort"].summoning_sick = True
        host = _StubHost(state)
        res_sick = evaluate_reckless_cohort_attack_requirement(host, source_ref="cohort", controller="p1")
        self.assertFalse(res_sick["must_attack"])
        self.assertEqual(res_sick["reason"], "summoning_sick")

        state.cards["cohort"].keywords = ("haste",)
        res_haste = evaluate_reckless_cohort_attack_requirement(host, source_ref="cohort", controller="p1")
        self.assertTrue(res_haste["must_attack"])

        res_cost = evaluate_reckless_cohort_attack_requirement(
            host,
            source_ref="cohort",
            controller="p1",
            attack_cost_required=True,
            willing_to_pay_cost=False,
        )
        self.assertFalse(res_cost["must_attack"])
        self.assertEqual(res_cost["reason"], "attack_cost_unpaid")

    def test_forced_attack_intent_state_hash_determinism(self) -> None:
        def _run() -> str:
            state = _make_base_state()
            host = _StubHost(state)
            intent = AllyForcedAttackIntent(controller="p1", source_ref="cohort")
            out = execute_ally_forced_attack_and_player_board_ping_intent(host, intent)
            self.assertTrue(out["must_attack"])
            self.assertEqual(len(state.stats[RECKLESS_COHORT_STATS_KEY]), 1)
            return hashlib.sha256(json.dumps(state.players, sort_keys=True, default=lambda o: getattr(o, "__dict__", str(o))).encode()).hexdigest()

        self.assertEqual(_run(), _run())


class ChandrasFuryTests(unittest.TestCase):
    def test_player_target_deals_four_and_pings_controllers_creatures(self) -> None:
        state = _make_base_state()
        state.cards["p2_bear"] = _StubCard(
            ref="p2_bear", name="Bear", type_line="Creature — Bear", controller="p2"
        )
        state.cards["p3_elf"] = _StubCard(
            ref="p3_elf", name="Elf", type_line="Creature — Elf", controller="p3"
        )
        host = _StubHost(state)
        item = StackItem(
            stack_id=1,
            ref="fury_1",
            kind="spell",
            controller="p1",
            label="Chandra's Fury",
            card_object_id="fury_1",
            source_object_id="fury_1",
            semantic_key=CHANDRAS_FURY_OP,
            targets=("p2",),
            modes=(),
            x_value=None,
            chosen_face=None,
            notes=(),
            default_destination="graveyard",
            visibility="public",
            context={},
            mana_colors_spent=("R",),
            referred_object_ids=(),
            mana_spent_counts=None,
            y_value=None,
        )
        intents = bind_ally_forced_attack_and_player_board_ping_effect(
            host, item, {"op": CHANDRAS_FURY_OP}
        )
        assert intents is not None and len(intents) == 1
        out = execute_ally_forced_attack_and_player_board_ping_intent(host, intents[0])
        self.assertTrue(out["resolved"])
        self.assertEqual(state.players["p2"].life, 36)
        self.assertEqual(state.players["p3"].life, 40)
        self.assertEqual(state.cards["p2_bear"].damage, 1)
        self.assertEqual(state.cards["p3_elf"].damage, 0)
        self.assertEqual(len(state.stats[CHANDRAS_FURY_STATS_KEY]), 1)

    def test_player_target_damages_hexproof_and_shroud_creatures(self) -> None:
        state = _make_base_state()
        state.cards["p2_hex"] = _StubCard(
            ref="p2_hex",
            name="Hexproof Cat",
            type_line="Creature — Cat",
            controller="p2",
            keywords=("hexproof",),
        )
        state.cards["p2_shroud"] = _StubCard(
            ref="p2_shroud",
            name="Shroud Troll",
            type_line="Creature — Troll",
            controller="p2",
            keywords=("shroud",),
        )
        host = _StubHost(state)
        intent = ChandrasFuryIntent(
            controller="p1",
            source_ref="fury_1",
            target_kind="player",
            target_ref="p2",
        )
        out = execute_ally_forced_attack_and_player_board_ping_intent(host, intent)
        self.assertTrue(out["resolved"])
        self.assertEqual(state.cards["p2_hex"].damage, 1)
        self.assertEqual(state.cards["p2_shroud"].damage, 1)

    def test_planeswalker_target_reduces_loyalty_and_pings_only_its_controller(self) -> None:
        state = _make_base_state()
        state.cards["pw"] = _StubCard(
            ref="pw",
            name="Jace",
            type_line="Legendary Planeswalker — Jace",
            controller="p2",
            loyalty=3,
            counters={"loyalty": 3},
        )
        state.cards["p2_c"] = _StubCard(
            ref="p2_c", name="Sprite", type_line="Creature — Faerie", controller="p2"
        )
        state.cards["p3_c"] = _StubCard(
            ref="p3_c", name="Ogre", type_line="Creature — Ogre", controller="p3"
        )
        host = _StubHost(state)
        intent = ChandrasFuryIntent(
            controller="p1",
            source_ref="fury_1",
            target_kind="planeswalker",
            target_ref="pw",
        )
        out = execute_ally_forced_attack_and_player_board_ping_intent(host, intent)
        self.assertTrue(out["resolved"])
        self.assertEqual(state.cards["pw"].counters["loyalty"], 0)
        self.assertEqual(state.players["p2"].life, 40)
        self.assertEqual(state.cards["p2_c"].damage, 1)
        self.assertEqual(state.cards["p3_c"].damage, 0)

    def test_illegal_target_fizzles_without_damaging_creatures(self) -> None:
        state = _make_base_state()
        state.players["p2"].in_game = False
        state.cards["p2_c"] = _StubCard(
            ref="p2_c", name="Bear", type_line="Creature — Bear", controller="p2"
        )
        host = _StubHost(state)
        out = execute_ally_forced_attack_and_player_board_ping_intent(
            host,
            ChandrasFuryIntent(
                controller="p1",
                source_ref="fury_1",
                target_kind="player",
                target_ref="p2",
            ),
        )
        self.assertFalse(out["resolved"])
        self.assertTrue(out["fizzled"])
        self.assertEqual(state.cards["p2_c"].damage, 0)

    def test_choice_handler_prepare_complete_and_registration(self) -> None:
        handler = ChandrasFuryTargetChoiceHandler()
        registry = SemanticChoiceRegistry(())
        registry.register(handler)
        self.assertTrue(any(isinstance(h, ChandrasFuryTargetChoiceHandler) for h in ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_CHOICE_HANDLERS))

        state = _make_base_state()
        state.cards["pw"] = _StubCard(
            ref="pw",
            name="Chandra",
            type_line="Legendary Planeswalker — Chandra",
            controller="p2",
            loyalty=5,
            counters={"loyalty": 5},
        )
        host = _StubHost(state)
        prep = handler.prepare(host, {"controller": "p1", "source_ref": "fury_1"})
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        comp = handler.complete(prep.request, {"target_ref": "pw"})
        self.assertEqual(comp.prepend_effects, ({"target_ref": "pw"},))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.request, {"target_ref": "nonexistent"})

    def test_chandras_fury_state_hash_determinism(self) -> None:
        def _run() -> str:
            state = _make_base_state()
            state.cards["p2_c"] = _StubCard(
                ref="p2_c", name="Goblin", type_line="Creature — Goblin", controller="p2"
            )
            host = _StubHost(state)
            execute_ally_forced_attack_and_player_board_ping_intent(
                host,
                ChandrasFuryIntent(
                    controller="p1",
                    source_ref="fury_1",
                    target_kind="player",
                    target_ref="p2",
                ),
            )
            return hashlib.sha256(json.dumps(state.players, sort_keys=True, default=lambda o: getattr(o, "__dict__", str(o))).encode()).hexdigest()

        self.assertEqual(_run(), _run())


if __name__ == "__main__":
    unittest.main()
