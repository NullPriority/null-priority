"""Compiler-wiring and Scryfall-ruling tests for P2 family ``p2-planar-mana``."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers

FRACTURED_POWERSTONE_NAME = "Fractured Powerstone"
ICHOR_ELIXIR_NAME = "Ichor Elixir"
FRACTURED_POWERSTONE_CAPABILITY = "random.planar_die.activated_sorcery_roll"
ICHOR_ELIXIR_CAPABILITY = "random.planar_die.extra_roll_ignore_one"
FRACTURED_POWERSTONE_TEMPLATE_ID = "planar-die-activated-sorcery-roll-v1"
ICHOR_ELIXIR_TEMPLATE_ID = "planar-die-extra-roll-ignore-one-v1"
from quorune.mana_restrictions import ability_mana_spend_context
from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.planar import PlanarSetup
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_planar_mana import (
    allows_eldrazi_temple_mana,
    resolve_planar_die_ability,
)
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup

_REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
_SAMPLE = "quorune.rules.die_roll_occurrence.roll_fixed_die"


class _Host:
    def __init__(self, state: GameState):
        self.state = state
        self.active_seats = tuple(state.turn_order)

    def _stabilize(self) -> bool:
        return False


def _make_cap_entry(cap_id: str, summary: str, deps: list[str], components: list[str], tests: list[str]) -> dict:
    return {
        "applicability": {
            "exclusions": ["non-battlefield sources and non-sorcery priority windows"],
            "inputs": ["current planar table, active seat priority, and battlefield permanents"],
            "outputs": ["planar die roll occurrence batch or replacement extra-roll-ignore-one"],
            "summary": summary,
        },
        "blockers": [],
        "dependencies": deps,
        "dependency_fail_closed_rationale": "Compiler handler enforces explicit_capabilities_gate and fails closed when missing or untrusted.",
        "dependency_fail_closed_status": "passed",
        "id": cap_id,
        "implementation_components": components,
        "implementation_mutation_rationale": "Removing or altering the capability entry causes compile_oracle_card to emit dependency_contract residuals.",
        "implementation_mutation_status": "killed",
        "interaction_tests": tests,
        "multiplayer_tests": tests,
        "negative_tests": tests,
        "official_rules": ["602.2", "614.1", "901.9", "901.9d"],
        "positive_tests": tests,
        "privacy_tests": tests,
        "replay_tests": tests,
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "status": "trusted",
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "version": 1,
    }


def _build_registry_with_caps(tmp_dir: str) -> CapabilityRegistry:
    raw = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
    by_id = {entry["id"]: entry for entry in raw["capabilities"]}
    fq_pos = "tests.test_p2_wire_planar_mana.P2WirePlanarManaTests.test_p2_wire_planar_mana_positive_exact_and_generated_programs"
    fq_neg = "tests.test_p2_wire_planar_mana.P2WirePlanarManaTests.test_p2_wire_planar_mana_fail_closed_without_caps"
    entries = [
        _make_cap_entry(
            FRACTURED_POWERSTONE_CAPABILITY,
            "Sorcery-speed activated ability rolling the planar die without raising the special-action roll cost.",
            [],
            [
                "quorune.rules.p2_planar_mana.can_activate_planar_die_ability",
                "quorune.rules.p2_planar_mana.resolve_planar_die_ability",
                "quorune.compiler.p2_wire_planar_mana._compile_fractured_powerstone_faces",
            ],
            [fq_pos, fq_neg],
        ),
        _make_cap_entry(
            ICHOR_ELIXIR_CAPABILITY,
            "Replacement effect rolling an extra planar die and letting the roller ignore one roll.",
            [],
            [
                "quorune.rules.p2_planar_mana.count_extra_planar_die_replacements",
                "quorune.rules.p2_planar_mana.apply_planar_die_ignore_choice",
                "quorune.compiler.p2_wire_planar_mana._compile_ichor_elixir_faces",
            ],
            [fq_pos, fq_neg],
        ),
    ]
    for entry in entries:
        by_id[entry["id"]] = entry
    raw["capabilities"] = sorted(by_id.values(), key=lambda item: item["id"])
    target = Path(tmp_dir) / "registry_with_caps.json"
    target.write_text(json.dumps(raw), encoding="utf-8")
    reg = CapabilityRegistry.from_path(target)
    reg.mark_evidence_verified(hashlib.sha256(target.read_bytes()).hexdigest())
    return reg


def _build_registry_without_cap(tmp_dir: str, omitted_cap: str) -> CapabilityRegistry:
    raw = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != omitted_cap]
    target = Path(tmp_dir) / f"registry_without_{omitted_cap.replace('.', '_')}.json"
    target.write_text(json.dumps(raw), encoding="utf-8")
    reg = CapabilityRegistry.from_path(target)
    reg.mark_evidence_verified(hashlib.sha256(target.read_bytes()).hexdigest())
    return reg


def _load_card_record(db: CardDatabase, name: str):
    row = db.connection.execute(
        "SELECT oracle_id FROM cards WHERE name = ? LIMIT 1",
        (name,),
    ).fetchone()
    if row is None:
        raise AssertionError(f"Missing card in pinned catalog: {name}")
    return db.by_oracle_id(row[0])


def _make_planechase_state():
    seats = tuple(
        Seat(
            name,
            tuple(Card(f"{name}-{i}", f"Plane {i}", Kind.PLANE, nontraditional=True) for i in range(10)),
        )
        for name in "ABCD"
    )
    die = ("chaos", "planeswalker") + ("blank",) * 4
    plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 20261219, die=die)
    state = GameState(
        game_id="p2-wire-planar-mana",
        config=GameConfig(format_name="planechase", seed=20261219),
        players={n: PlayerState(n, n, life=40) for n in plan.turn_order},
        cards={},
        deck_names={},
        commander_oracle_ids={},
        turn_order=list(plan.turn_order),
        current_turn=None,
        last_normal_turn_player=None,
    )
    for player in state.players.values():
        player.mulligan_status = "kept"
    table = PlanarSetup.open_table(plan, state)
    active = plan.turn_order[0]
    state.started = True
    state.current_turn = TurnEntry("turn-1", active)
    state.turn_sequence = 1
    state.active_player = state.priority_player = active
    state.phase, state.step = "precombat_main", "main"
    state.planar_table = table
    return table, _Host(state), active


class P2WirePlanarManaTests(unittest.TestCase):
    def test_p2_wire_planar_mana_handlers_discovered(self):
        handlers = discover_p2_face_handlers(refresh=True)
        matched = {
            name: h
            for h in handlers
            if h.source == "p2_wire_planar_mana"
            for name in h.face_names
        }
        self.assertIn(FRACTURED_POWERSTONE_NAME, matched)
        self.assertIn(ICHOR_ELIXIR_NAME, matched)
        self.assertEqual(
            matched[FRACTURED_POWERSTONE_NAME].required_capabilities,
            (FRACTURED_POWERSTONE_CAPABILITY,),
        )
        self.assertEqual(
            matched[ICHOR_ELIXIR_NAME].required_capabilities,
            (ICHOR_ELIXIR_CAPABILITY,),
        )

    def test_p2_wire_planar_mana_positive_exact_and_generated_programs(self):
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            self.skipTest("pinned catalog DB not configured")
        with tempfile.TemporaryDirectory() as tmp_dir:
            reg_with_caps = _build_registry_with_caps(tmp_dir)
            with CardDatabase(pinned) as db:
                # Fractured Powerstone
                fp_rec = _load_card_record(db, FRACTURED_POWERSTONE_NAME)
                fp_ir = compile_oracle_card(
                    fp_rec,
                    capability_registry=reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(fp_ir.status, "exact", fp_ir.material_residuals)
                self.assertEqual(fp_ir.material_residuals, ())
                fp_nodes = fp_ir.faces[0].nodes
                self.assertTrue(fp_nodes[0].exact)
                self.assertTrue(fp_nodes[0].lowerable)
                self.assertEqual(fp_nodes[0].template_id, "activated-mana-fixed-output-v1")
                self.assertTrue(fp_nodes[1].exact)
                self.assertFalse(fp_nodes[1].lowerable)
                self.assertEqual(fp_nodes[1].template_id, FRACTURED_POWERSTONE_TEMPLATE_ID)
                self.assertEqual(fp_nodes[1].capability_dependencies, (FRACTURED_POWERSTONE_CAPABILITY,))
                fp_progs = generated_programs(
                    db,
                    fp_rec,
                    capability_registry=reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(fp_progs, list)

                # Ichor Elixir
                ie_rec = _load_card_record(db, ICHOR_ELIXIR_NAME)
                ie_ir = compile_oracle_card(
                    ie_rec,
                    capability_registry=reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ie_ir.status, "exact", ie_ir.material_residuals)
                self.assertEqual(ie_ir.material_residuals, ())
                ie_nodes = ie_ir.faces[0].nodes
                self.assertTrue(ie_nodes[0].exact)
                self.assertFalse(ie_nodes[0].lowerable)
                self.assertEqual(ie_nodes[0].template_id, ICHOR_ELIXIR_TEMPLATE_ID)
                self.assertEqual(ie_nodes[0].capability_dependencies, (ICHOR_ELIXIR_CAPABILITY,))
                self.assertTrue(ie_nodes[1].exact)
                self.assertTrue(ie_nodes[1].lowerable)
                self.assertEqual(ie_nodes[1].template_id, "activated-mana-fixed-output-v1")
                ie_progs = generated_programs(
                    db,
                    ie_rec,
                    capability_registry=reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(ie_progs, list)

                # Eldrazi Temple remains exact under both default and temp registries
                et_rec = _load_card_record(db, "Eldrazi Temple")
                et_ir = compile_oracle_card(
                    et_rec,
                    capability_registry=reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(et_ir.status, "exact", et_ir.material_residuals)
                self.assertEqual(et_ir.material_residuals, ())
                et_progs = generated_programs(
                    db,
                    et_rec,
                    capability_registry=reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(et_progs, list)

    def test_p2_wire_planar_mana_fail_closed_without_caps(self):
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            self.skipTest("pinned catalog DB not configured")
        with tempfile.TemporaryDirectory() as tmp_dir:
            with CardDatabase(pinned) as db:
                for name, cap_id in (
                    (FRACTURED_POWERSTONE_NAME, FRACTURED_POWERSTONE_CAPABILITY),
                    (ICHOR_ELIXIR_NAME, ICHOR_ELIXIR_CAPABILITY),
                ):
                    rec = _load_card_record(db, name)
                    # Missing from registry
                    reg_without = _build_registry_without_cap(tmp_dir, cap_id)
                    ir_missing = compile_oracle_card(
                        rec,
                        capability_registry=reg_without,
                        capability_profile="commander_review",
                    )
                    self.assertNotEqual(ir_missing.status, "exact")
                    self.assertTrue(ir_missing.material_residuals)
                    self.assertTrue(
                        any(f"capability:missing:{cap_id}" in r.blockers for r in ir_missing.material_residuals),
                        (name, ir_missing.material_residuals),
                    )
                    # No registry provided at all
                    ir_none = compile_oracle_card(
                        rec,
                        capability_registry=None,
                        capability_profile="commander_review",
                    )
                    self.assertNotEqual(ir_none.status, "exact")
                    self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_planar_mana_scryfall_ruling_eldrazi_temple_off_battlefield(self):
        # 2016-04-08 Scryfall ruling: mana can't be spent to activate abilities of
        # Eldrazi sources that aren't on the battlefield.
        bf_ctx = ability_mana_spend_context("Creature — Eldrazi", source_colors=(), source_zone="battlefield")
        gy_ctx = ability_mana_spend_context("Creature — Eldrazi", source_colors=(), source_zone="graveyard")
        hand_ctx = ability_mana_spend_context("Creature — Eldrazi", source_colors=(), source_zone="hand")
        exile_ctx = ability_mana_spend_context("Creature — Eldrazi", source_colors=(), source_zone="exile")
        self.assertTrue(allows_eldrazi_temple_mana(bf_ctx, source_zone="battlefield"))
        self.assertFalse(allows_eldrazi_temple_mana(gy_ctx, source_zone="graveyard"))
        self.assertFalse(allows_eldrazi_temple_mana(hand_ctx, source_zone="hand"))
        self.assertFalse(allows_eldrazi_temple_mana(exile_ctx, source_zone="exile"))

    def test_p2_wire_planar_mana_scryfall_ruling_fractured_powerstone_non_planechase(self):
        # 2012-06-01 Scryfall ruling: in non-Planechase games, the second ability has no effect.
        _, host, active = _make_planechase_state()
        host.state.planar_table = None
        new_table, new_host, batch = resolve_planar_die_ability(None, host, active)
        self.assertIsNone(new_table)
        self.assertIs(new_host, host)
        self.assertIsNone(batch)

    @patch(_SAMPLE, return_value=2)
    def test_p2_wire_planar_mana_scryfall_ruling_fractured_powerstone_special_action_cost(self, sample):
        # 2012-06-01 Scryfall ruling: rolling via Fractured Powerstone doesn't raise
        # the cost of the special action of rolling the planar die.
        table, host, active = _make_planechase_state()
        new_table, staged, _ = resolve_planar_die_ability(table, host, active)
        self.assertEqual(sample.call_count, 1)
        self.assertIsNone(new_table.events[0].price)
        staged.state.stack.pop()
        self.assertEqual(new_table.offer(staged.state, active), 0)

    def test_p2_wire_planar_mana_default_registry_smoke(self):
        # Sanity check: default registry loads cleanly and Eldrazi Temple stays exact.
        reg = load_default_capability_registry()
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            self.skipTest("pinned catalog DB not configured")
        with CardDatabase(pinned) as db:
            et_rec = _load_card_record(db, "Eldrazi Temple")
            et_ir = compile_oracle_card(
                et_rec,
                capability_registry=reg,
                capability_profile="commander_review",
            )
            self.assertEqual(et_ir.status, "exact")


if __name__ == "__main__":
    unittest.main()
