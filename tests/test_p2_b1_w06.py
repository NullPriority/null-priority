"""Tests for P2 Batch 1 Worker ``p2-w06`` (bundle ``p2-b1-12``)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import atexit
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional02-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None
_RECOVERY_DB_CACHE: CardDatabase | None = None


def _open_recovery_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH, _RECOVERY_DB_CACHE
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional02-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    if _RECOVERY_DB_CACHE is None:
        _RECOVERY_DB_CACHE = CardDatabase(_RECOVERY_DB_PATH)
        atexit.register(_RECOVERY_DB_CACHE.close)
    return _RECOVERY_DB_CACHE
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
from quorune.rules.p2_b1_w06 import (
    BRIMAZ_BLOCK_TEMPLATE_ID,
    BRIMAZ_NAME,
    BRIMAZ_ORACLE_ID,
    MARCUS_NAME,
    MARCUS_ORACLE_ID,
    MARCUS_TEMPLATE_ID,
    MIRKO_NAME,
    MIRKO_ORACLE_ID,
    MIRKO_TEMPLATE_ID,
    NELLY_ATTACK_TEMPLATE_ID,
    NELLY_DAMAGE_TEMPLATE_ID,
    NELLY_NAME,
    NELLY_ORACLE_ID,
    P2_B1_W06_CAPABILITIES,
    P2_B1_W06_ORACLE_IDS,
    YAO_GUAI_NAME,
    YAO_GUAI_ORACLE_ID,
    YAO_GUAI_TEMPLATE_ID,
    apply_finality_counter_replacement,
    permanent_mana_value,
    resolve_brimaz_block_trigger,
    resolve_marcus_combat_damage_trigger,
    resolve_mirko_end_step,
    resolve_nelly_attack_trigger,
    resolve_nelly_opponent_combat_damage_trigger,
    resolve_yao_guai_etb,
    validate_mirko_end_step_target,
    validate_yao_guai_targets,
)

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_CAP_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_b1_w06.json"


def _load_default_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    return CapabilityRegistry(raw)


class P2B1W06CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _open_recovery_db()
        cls.registry = _load_default_registry()
        cls.handlers = discover_p2_face_handlers()

    def test_spec_registered_without_collisions(self) -> None:
        registered_names: set[str] = set()
        for handler in self.handlers:
            registered_names.update(handler.face_names)
        for card_name in P2_B1_W06_ORACLE_IDS:
            self.assertIn(card_name, registered_names)

    def test_cap_fragment_declares_all_caps_as_specified(self) -> None:
        if not _CAP_FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_CAP_FRAGMENT_PATH}")
        doc = json.loads(_CAP_FRAGMENT_PATH.read_text(encoding="utf-8"))
        entries = {entry["id"]: entry for entry in doc["capabilities"]}
        self.assertEqual(set(entries), set(P2_B1_W06_CAPABILITIES))
        for cap_id, entry in entries.items():
            self.assertEqual(entry["status"], "specified", msg=cap_id)
            self.assertTrue(entry["blockers"], msg=cap_id)

    def test_marcus_compiles_fail_closed_draft(self) -> None:
        ir = compile_oracle_card(
            self.db.by_oracle_id(MARCUS_ORACLE_ID),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.faces[0].face_name, MARCUS_NAME)
        node = ir.faces[0].nodes[1]
        self.assertEqual(node.template_id, MARCUS_TEMPLATE_ID)
        self.assertFalse(node.lowerable)
        self.assertFalse(node.exact)
        self.assertTrue(node.residual_ids)

    def test_yao_guai_compiles_fail_closed_draft(self) -> None:
        ir = compile_oracle_card(
            self.db.by_oracle_id(YAO_GUAI_ORACLE_ID),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.faces[0].face_name, YAO_GUAI_NAME)
        # Existing dynamic self-entry counter node preserved.
        self.assertEqual(ir.faces[0].nodes[1].template_id, "dynamic-self-entry-counter-v1")
        node = ir.faces[0].nodes[2]
        self.assertEqual(node.template_id, YAO_GUAI_TEMPLATE_ID)
        self.assertTrue(node.lowerable)
        self.assertFalse(node.exact)
        self.assertTrue(node.residual_ids)

    def test_mirko_compiles_fail_closed_draft(self) -> None:
        ir = compile_oracle_card(
            self.db.by_oracle_id(MIRKO_ORACLE_ID),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.faces[0].face_name, MIRKO_NAME)
        # Existing surveil trigger preserved.
        self.assertEqual(ir.faces[0].nodes[1].template_id, "fixed-library-action-trigger-v1")
        node = ir.faces[0].nodes[2]
        self.assertEqual(node.template_id, MIRKO_TEMPLATE_ID)
        self.assertTrue(node.lowerable)
        self.assertFalse(node.exact)
        self.assertTrue(node.residual_ids)

    def test_nelly_borca_compiles_fail_closed_draft(self) -> None:
        ir = compile_oracle_card(
            self.db.by_oracle_id(NELLY_ORACLE_ID),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.faces[0].face_name, NELLY_NAME)
        n1, n2 = ir.faces[0].nodes[1], ir.faces[0].nodes[2]
        self.assertEqual(n1.template_id, NELLY_ATTACK_TEMPLATE_ID)
        self.assertEqual(n2.template_id, NELLY_DAMAGE_TEMPLATE_ID)
        for node in (n1, n2):
            self.assertFalse(node.lowerable)
            self.assertFalse(node.exact)
            self.assertTrue(node.residual_ids)

    def test_brimaz_preserves_attack_trigger_and_drafts_block_trigger(self) -> None:
        ir = compile_oracle_card(
            self.db.by_oracle_id(BRIMAZ_ORACLE_ID),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.faces[0].face_name, BRIMAZ_NAME)
        attack_node = ir.faces[0].nodes[1]
        self.assertEqual(attack_node.template_id, "fixed-typed-effect-source-attacks-trigger-v1")
        self.assertTrue(attack_node.lowerable)
        block_node = ir.faces[0].nodes[2]
        self.assertEqual(block_node.template_id, BRIMAZ_BLOCK_TEMPLATE_ID)
        self.assertTrue(block_node.lowerable)
        self.assertFalse(block_node.exact)
        self.assertTrue(block_node.residual_ids)


class P2B1W06Tests(unittest.TestCase):
    def test_marcus_draws_with_counter_else_adds_counter(self) -> None:
        draw = resolve_marcus_combat_damage_trigger(
            controller="p1",
            creature_ref="obj-1",
            creature_on_battlefield=False,
            counter_count=2,
        )
        self.assertEqual(draw["action"], "draw")
        self.assertEqual(draw["draw_count"], 1)
        self.assertEqual(draw["counters_added"], 0)

        add = resolve_marcus_combat_damage_trigger(
            controller="p1",
            creature_ref="obj-2",
            creature_on_battlefield=True,
            counter_count=0,
        )
        self.assertEqual(add["action"], "put_counter")
        self.assertEqual(add["counter"], "+1/+1")
        self.assertEqual(add["counters_added"], 1)

    def test_marcus_left_battlefield_without_counter_is_noop(self) -> None:
        noop = resolve_marcus_combat_damage_trigger(
            controller="p1",
            creature_ref="obj-3",
            creature_on_battlefield=False,
            counter_count=0,
        )
        self.assertEqual(noop["action"], "noop_left_battlefield")
        self.assertEqual(noop["draw_count"], 0)
        self.assertEqual(noop["counters_added"], 0)

    def test_yao_guai_total_mv_and_rulings(self) -> None:
        # Ruling 2024-03-08: {X} in mana cost counts as 0; tokens without mana cost have MV 0.
        self.assertEqual(permanent_mana_value({"mana_cost": "{X}{G}{G}"}), 2)
        self.assertEqual(permanent_mana_value({"type_line": "Token Artifact — Treasure"}), 0)
        targets = [
            {"object_id": "t1", "type_line": "Artifact", "mana_cost": "{1}"},
            {"object_id": "t2", "type_line": "Enchantment", "mana_cost": "{X}{W}"},
            {"object_id": "t3", "type_line": "Token Artifact — Food"},
            {"object_id": "t4", "type_line": "Artifact", "mana_cost": "{0}", "indestructible": True},
        ]
        res = resolve_yao_guai_etb(targets, cast_x=2)
        self.assertEqual(res["total_mana_value"], 2)
        self.assertEqual(res["destroyed_ids"], ("t1", "t2", "t3"))

    def test_yao_guai_rejects_over_budget_and_wrong_types(self) -> None:
        ok, total, err = validate_yao_guai_targets(
            [{"object_id": "c1", "type_line": "Creature — Bear", "mana_cost": "{G}"}],
            cast_x=2,
        )
        self.assertFalse(ok)
        self.assertIn("not an artifact or enchantment", err or "")
        ok2, total2, err2 = validate_yao_guai_targets(
            [
                {"object_id": "a1", "type_line": "Artifact", "mana_cost": "{2}"},
                {"object_id": "a2", "type_line": "Enchantment", "mana_cost": "{2}"},
            ],
            cast_x=3,
        )
        self.assertFalse(ok2)
        self.assertEqual(total2, 4)
        self.assertIn("exceeds", err2 or "")

    def test_mirko_end_step_and_finality_rulings(self) -> None:
        candidate = {
            "object_id": "g1",
            "owner": "p1",
            "zone": "graveyard",
            "type_line": "Creature — Zombie",
            "power": 2,
        }
        res = resolve_mirko_end_step(
            controller="p1", mirko_power=3, candidate=candidate, accepted=True
        )
        self.assertEqual(res["action"], "return_to_battlefield")
        self.assertEqual(res["counter"], "finality")

        # Finality counter replacement rulings (2024-02-02)
        self.assertEqual(
            apply_finality_counter_replacement(
                from_zone="battlefield", to_zone="graveyard", finality_counters=2, has_abilities=False
            ),
            "exile",
        )
        self.assertEqual(
            apply_finality_counter_replacement(
                from_zone="battlefield", to_zone="hand", finality_counters=1
            ),
            "hand",
        )

    def test_mirko_rejects_equal_or_greater_power(self) -> None:
        ok, err = validate_mirko_end_step_target(
            {"object_id": "g2", "owner": "p1", "zone": "graveyard", "type_line": "Creature", "power": 3},
            controller="p1",
            mirko_power=3,
        )
        self.assertFalse(ok)
        self.assertIn("strictly less", err or "")

    def test_nelly_attack_suspects_and_goads_all(self) -> None:
        creatures = [
            {"object_id": "c1", "suspected": True, "goaded_by": []},
            {"object_id": "c2", "suspected": False, "goaded_by": []},
        ]
        # Ruling 2024-02-02: can target an already-suspected creature; no-op on designation.
        res1 = resolve_nelly_attack_trigger(controller="p1", target_id="c1", creatures=creatures)
        self.assertTrue(res1["was_already_suspected"])
        self.assertEqual(res1["goaded_ids"], ("c1",))
        self.assertFalse(creatures[1]["suspected"])

        res2 = resolve_nelly_attack_trigger(controller="p1", target_id="c2", creatures=creatures)
        self.assertFalse(res2["was_already_suspected"])
        self.assertEqual(res2["goaded_ids"], ("c1", "c2"))

    def test_nelly_opponent_combat_damage_batch_draw(self) -> None:
        hit = resolve_nelly_opponent_combat_damage_trigger(
            nelly_controller="p1",
            attacking_controller="p2",
            damaged_players=["p3", "p4"],
        )
        self.assertTrue(hit["triggered"])
        self.assertEqual(hit["draws"], {"p1": 1, "p2": 1})
        self.assertEqual(hit["damaged_opponent_count"], 2)

        self_hit = resolve_nelly_opponent_combat_damage_trigger(
            nelly_controller="p1",
            attacking_controller="p2",
            damaged_players=["p1"],
        )
        self.assertFalse(self_hit["triggered"])

    def test_brimaz_block_trigger_multiple_attackers(self) -> None:
        res = resolve_brimaz_block_trigger(controller="p1", blocked_attacker_ids=["a1", "a2"])
        self.assertEqual(res["trigger_count"], 2)
        self.assertEqual(res["tokens"][0]["blocking_attacker_id"], "a1")
        self.assertEqual(res["tokens"][1]["blocking_attacker_id"], "a2")
        for tok in res["tokens"]:
            self.assertEqual(tok["name"], "Cat Soldier Token")
            self.assertEqual(tok["colors"], ["W"])
            self.assertEqual(tok["power"], "1")
            self.assertEqual(tok["toughness"], "1")
            self.assertEqual(tok["keywords"], ["Vigilance"])
            self.assertFalse(tok["fires_blocks_trigger"])


if __name__ == "__main__":
    unittest.main()
