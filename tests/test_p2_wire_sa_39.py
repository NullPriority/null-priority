"""Unit and wiring tests for Stage A ``sa-39``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_sa_39 import (
    HEROES_CAPABILITY,
    HEROES_DEPENDENCIES,
    HEROES_NAME,
    HEROES_ORACLE_ID,
    IRMA_CAPABILITY,
    IRMA_DEPENDENCIES,
    IRMA_NAME,
    IRMA_ORACLE_ID,
    LEONARDO_CAPABILITY,
    LEONARDO_DEPENDENCIES,
    LEONARDO_NAME,
    LEONARDO_ORACLE_ID,
    MOLE_MODULE_CAPABILITY,
    MOLE_MODULE_DEPENDENCIES,
    MOLE_MODULE_NAME,
    MOLE_MODULE_ORACLE_ID,
    build_irma_copy_snapshot,
    heroes_effect_spec,
    heroes_event_condition,
    heroes_runtime_dependencies,
    irma_effect_spec,
    irma_event_condition,
    irma_runtime_dependencies,
    leonardo_effect_spec,
    leonardo_event_condition,
    leonardo_runtime_dependencies,
    mole_module_effect_spec,
    mole_module_event_condition,
    mole_module_runtime_dependencies,
    qualifying_heroes_damage_batches,
    resolve_leonardo_token_trigger,
    resolve_mole_module_trigger,
)
from quorune.semantics import SemanticProgram
from common import resolve_pinned_card_db

CATALOG_PATH = resolve_pinned_card_db()
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_39_capabilities.json")


def _registry_with_sa39_caps(*, exclude: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing = {c["id"] for c in raw["capabilities"]}
    for cap in fragment["capabilities"]:
        if cap["id"] == exclude or cap["id"] in existing:
            continue
        entry = {
            "id": cap["id"],
            "version": cap["version"],
            "status": "implemented",
            "applicability": {
                "summary": f"Stage A sa-39 bounded capability for {cap['id']}.",
                "inputs": ["normalized game event and active source incarnation"],
                "outputs": ["bounded deterministic trigger resolution"],
                "exclusions": ["unmatched event shapes or stale source incarnations"],
            },
            "official_rules": cap["official_rules"],
            "supported_profiles": cap["supported_profiles"],
            "dependencies": cap["dependencies"],
            "implementation_components": cap["implementation_components"],
            "required_evidence": ["positive", "negative"],
            "positive_tests": cap["tests"],
            "negative_tests": [
                "tests.test_p2_wire_sa_39.TestP2WireSa39.test_p2_wire_sa_39_compile_with_caps_without_cap_and_none"
            ],
            "interaction_tests": [],
            "multiplayer_tests": [],
            "privacy_tests": [],
            "replay_tests": [],
            "dependency_fail_closed_status": "not_run",
            "dependency_fail_closed_rationale": "Stage A sa-39 unit test registration.",
            "implementation_mutation_status": "not_run",
            "implementation_mutation_rationale": "Stage A sa-39 unit test registration.",
            "blockers": cap["blockers"],
        }
        raw["capabilities"].append(entry)
    return CapabilityRegistry(raw)


def _base_registry_without(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != cap_id]
    return CapabilityRegistry(raw)


class TestP2WireSa39(unittest.TestCase):
    def test_p2_wire_sa_39_handlers_registered_for_residual_cards_only(self) -> None:
        handlers = tuple(h for h in discover_p2_face_handlers() if h.source == "p2_wire_sa_39")
        names = {name for handler in handlers for name in handler.face_names}
        self.assertEqual(names, {HEROES_NAME, IRMA_NAME, LEONARDO_NAME, MOLE_MODULE_NAME})
        self.assertNotIn("Krang, the All-Powerful", names)
        self.assertNotIn("Raphael, the Muscle", names)

    def test_p2_wire_sa_39_generated_programs_and_runtime_deps(self) -> None:
        cases = (
            (
                HEROES_ORACLE_ID,
                "damage.dealt.batch",
                heroes_event_condition(),
                heroes_effect_spec(),
                None,
                heroes_runtime_dependencies,
                HEROES_DEPENDENCIES,
            ),
            (
                IRMA_ORACLE_ID,
                "step.begin",
                irma_event_condition(),
                irma_effect_spec(),
                {"kind": "creature", "optional": True},
                irma_runtime_dependencies,
                IRMA_DEPENDENCIES,
            ),
            (
                LEONARDO_ORACLE_ID,
                "permanent.enter",
                leonardo_event_condition(),
                leonardo_effect_spec(),
                None,
                leonardo_runtime_dependencies,
                LEONARDO_DEPENDENCIES,
            ),
            (
                MOLE_MODULE_ORACLE_ID,
                "damage.dealt.self",
                mole_module_event_condition(),
                mole_module_effect_spec(),
                None,
                mole_module_runtime_dependencies,
                MOLE_MODULE_DEPENDENCIES,
            ),
        )
        for oid, event, cond, eff, target_schema, walker, expected in cases:
            prog = SimpleNamespace(
                key=f"sa39:{oid}",
                label=f"sa39 {oid}",
                oracle_id=oid,
                active_zone="battlefield",
                event=event,
                event_condition=cond,
                effects=[eff],
                handlers=[],
                target_schema=target_schema,
                cost_schema=None,
            )
            self.assertEqual(walker(prog), expected)
            with self.assertRaises(ValueError):
                SemanticProgram(
                    key=f"sa39:{oid}",
                    label=f"sa39 {oid}",
                    oracle_id=oid,
                    ability_id=f"sa39:{oid}",
                    active_zone="battlefield",
                    event=event,
                    event_condition=cond,
                    effects=[eff],
                    target_schema=target_schema,
                )

    def test_p2_wire_sa_39_compile_with_caps_without_cap_and_none(self) -> None:
        db = CardDatabase(CATALOG_PATH)
        reg_with_caps = _registry_with_sa39_caps()
        cases = (
            (HEROES_NAME, 1, HEROES_CAPABILITY),
            (IRMA_NAME, 0, IRMA_CAPABILITY),
            (LEONARDO_NAME, 0, LEONARDO_CAPABILITY),
            (MOLE_MODULE_NAME, 1, MOLE_MODULE_CAPABILITY),
        )
        try:
            for name, node_idx, cap_id in cases:
                rec = db.lookup(name)
                ir_ok = compile_oracle_card(
                    rec,
                    capability_registry=reg_with_caps,
                    capability_profile="commander_duel",
                )
                node_ok = ir_ok.faces[0].nodes[node_idx]
                self.assertFalse(node_ok.lowerable)
                self.assertIn(cap_id, node_ok.capability_dependencies)

                reg_missing = _base_registry_without(cap_id)
                ir_missing = compile_oracle_card(
                    rec,
                    capability_registry=reg_missing,
                    capability_profile="commander_duel",
                )
                face_missing = ir_missing.faces[0]
                self.assertFalse(face_missing.exact)
                blockers_missing = {b for r in face_missing.residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    rec,
                    capability_registry=None,
                    capability_profile="commander_duel",
                )
                face_none = ir_none.faces[0]
                self.assertFalse(face_none.exact)
                blockers_none = {b for r in face_none.residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers_none)
        finally:
            db.close()

    def test_p2_wire_sa_39_heroes_ruling_per_player_batching(self) -> None:
        events = [
            {
                "is_combat": True,
                "target_kind": "player",
                "amount": 3,
                "source_controller": "p1",
                "type_line": "Creature — Mutant Ninja Turtle",
                "recipient_id": "p2",
                "source_ref": "obj:leo",
            },
            {
                "is_combat": True,
                "target_kind": "player",
                "amount": 2,
                "source_controller": "p1",
                "type_line": "Creature — Ninja",
                "recipient_id": "p2",
                "source_ref": "obj:don",
            },
            {
                "is_combat": True,
                "target_kind": "player",
                "amount": 4,
                "source_controller": "p1",
                "type_line": "Creature — Mutant",
                "recipient_id": "p3",
                "source_ref": "obj:raph",
            },
            {
                "is_combat": True,
                "target_kind": "player",
                "amount": 5,
                "source_controller": "p1",
                "type_line": "Creature — Human",
                "recipient_id": "p3",
                "source_ref": "obj:april",
            },
            {
                "is_combat": False,
                "target_kind": "player",
                "amount": 1,
                "source_controller": "p1",
                "type_line": "Creature — Turtle",
                "recipient_id": "p2",
                "source_ref": "obj:mike",
            },
        ]
        batches = qualifying_heroes_damage_batches(events, controller="p1")
        self.assertEqual(
            batches,
            (
                {"recipient_id": "p2", "creature_refs": ("obj:don", "obj:leo"), "draw": 1},
                {"recipient_id": "p3", "creature_refs": ("obj:raph",), "draw": 1},
            ),
        )

    def test_p2_wire_sa_39_irma_rulings(self) -> None:
        # No target chosen -> still places +1/+1 counter.
        no_target = build_irma_copy_snapshot("obj:irma", None, target_chosen=False, target_is_legal=False)
        self.assertFalse(no_target.fizzled)
        self.assertFalse(no_target.became_copy)
        self.assertTrue(no_target.placed_counter)

        # Illegal target -> entire ability fizzles (no copy, no counter).
        illegal = build_irma_copy_snapshot(
            "obj:irma",
            {"name": "Hydra", "mana_cost": "{X}{G}{G}"},
            target_chosen=True,
            target_is_legal=False,
        )
        self.assertTrue(illegal.fizzled)
        self.assertFalse(illegal.became_copy)
        self.assertFalse(illegal.placed_counter)

        # Legal target that is itself a copy -> copies underlying values, strips non-copiable, X=0, no ETB.
        copied = build_irma_copy_snapshot(
            "obj:irma",
            {
                "name": "Clone",
                "tapped": True,
                "counters": {"+1/+1": 3},
                "attachments": ["obj:sword"],
                "copiable_values": {
                    "name": "Hydra Broodmaster",
                    "mana_cost": "{X}{X}{G}",
                    "type_line": "Creature — Hydra",
                },
            },
            target_chosen=True,
            target_is_legal=True,
        )
        self.assertFalse(copied.fizzled)
        self.assertTrue(copied.became_copy)
        self.assertTrue(copied.placed_counter)
        self.assertFalse(copied.triggers_etb)
        assert copied.copiable_values is not None
        self.assertEqual(copied.copiable_values["name"], IRMA_NAME)
        self.assertEqual(copied.copiable_values["mana_cost"], "{0}{0}{G}")
        self.assertEqual(copied.copiable_values["mana_value"], 1)
        self.assertNotIn("tapped", copied.copiable_values)
        self.assertNotIn("counters", copied.copiable_values)
        self.assertNotIn("attachments", copied.copiable_values)

    def test_p2_wire_sa_39_leonardo_once_per_turn_optional(self) -> None:
        declined = resolve_leonardo_token_trigger(
            is_token=True,
            event_controller="p1",
            source_controller="p1",
            accepted=False,
            used_this_turn=False,
            controlled_creature_refs=("c1", "c2"),
        )
        self.assertEqual(declined["counters_placed"], ())
        self.assertFalse(declined["used_this_turn"])

        accepted = resolve_leonardo_token_trigger(
            is_token=True,
            event_controller="p1",
            source_controller="p1",
            accepted=True,
            used_this_turn=False,
            controlled_creature_refs=("c2", "c1"),
        )
        self.assertEqual(accepted["counters_placed"], ("c1", "c2"))
        self.assertTrue(accepted["used_this_turn"])

        second = resolve_leonardo_token_trigger(
            is_token=True,
            event_controller="p1",
            source_controller="p1",
            accepted=True,
            used_this_turn=True,
            controlled_creature_refs=("c1", "c2"),
        )
        self.assertEqual(second["counters_placed"], ())
        self.assertTrue(second["used_this_turn"])

    def test_p2_wire_sa_39_mole_module_mill_and_permanent_choice(self) -> None:
        milled = [
            {"ref": "m1", "type_line": "Instant"},
            {"ref": "m2", "type_line": "Artifact Creature — Construct"},
            {"ref": "m3", "type_line": "Sorcery"},
            {"ref": "m4", "type_line": "Land"},
            {"ref": "m5", "type_line": "Enchantment"},
        ]
        result = resolve_mole_module_trigger(milled, chosen_card_ref="m2")
        self.assertEqual(result["milled_refs"], ("m1", "m2", "m3", "m4"))
        self.assertEqual(result["eligible_permanent_refs"], ("m2", "m4"))
        self.assertEqual(result["put_onto_battlefield"], "m2")

        with self.assertRaises(ValueError):
            resolve_mole_module_trigger(milled, chosen_card_ref="m1")
