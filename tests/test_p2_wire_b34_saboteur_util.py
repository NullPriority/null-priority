"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_b34_saboteur_util.py``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b34_saboteur_util handlers to p2_wire_specs/sb_2.json.
DEEKAH_CAPABILITY = 'trigger.magecraft.deekah_fractal_token_mv_counters'
DEEKAH_NAME = 'Deekah, Fractal Theorist'
DEEKAH_TEMPLATE_ID = 'deekah-magecraft-fractal-token-mv-counters-v1'
FANDANIEL_CAPABILITY = 'trigger.end_step.fandaniel_nontoken_sacrifice_or_life_loss'
FANDANIEL_NAME = 'Fandaniel, Telophoroi Ascian'
FANDANIEL_TEMPLATE_ID = 'fandaniel-end-step-nontoken-sac-or-life-loss-v1'
GUILTFEEDER_CAPABILITY = 'trigger.unblocked.guiltfeeder_graveyard_life_loss'
GUILTFEEDER_NAME = 'Guiltfeeder'
GUILTFEEDER_TEMPLATE_ID = 'guiltfeeder-unblocked-graveyard-life-loss-v1'
HEIDEGGER_CAPABILITY = 'trigger.end_step.heidegger_soldier_tokens_opponent_creatures'
HEIDEGGER_NAME = 'Heidegger, Shinra Executive'
HEIDEGGER_TEMPLATE_ID = 'heidegger-end-step-soldier-tokens-opponents-v1'
HUNTERS_PROWESS_CAPABILITY = 'spell.pump.hunters_prowess_trample_combat_draw'
HUNTERS_PROWESS_NAME = "Hunter's Prowess"
HUNTERS_PROWESS_TEMPLATE_ID = 'hunters-prowess-pump-trample-combat-draw-v1'
P2_B34_SABOTEUR_UTIL_CAPABILITIES = {'Deekah, Fractal Theorist': 'trigger.magecraft.deekah_fractal_token_mv_counters', 'Fandaniel, Telophoroi Ascian': 'trigger.end_step.fandaniel_nontoken_sacrifice_or_life_loss', 'Guiltfeeder': 'trigger.unblocked.guiltfeeder_graveyard_life_loss', 'Heidegger, Shinra Executive': 'trigger.end_step.heidegger_soldier_tokens_opponent_creatures', "Hunter's Prowess": 'spell.pump.hunters_prowess_trample_combat_draw'}
P2_B34_SABOTEUR_UTIL_ORACLE_IDS = {'Deekah, Fractal Theorist': '6b071146-2f83-4fda-a55a-46fcb74e6f28', 'Fandaniel, Telophoroi Ascian': '3909ff79-2103-407c-a812-a5a5a996fce2', 'Guiltfeeder': '0285bd20-f49e-48f7-8c8c-960f9fbe4d34', 'Heidegger, Shinra Executive': '215024ba-811e-4011-bbc8-8dd14a34f973', "Hunter's Prowess": 'e1a776d2-fb3a-4215-a14e-4b6e9bda95df'}
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_b34_saboteur_util import (
    can_block_fear,
    deekah_magecraft_batch,
    deekah_magecraft_triggers,
    expire_hunters_prowess_at_cleanup,
    fandaniel_surveil_triggers,
    guiltfeeder_triggers_unblocked,
    hunters_prowess_combat_damage_draw,
    resolve_deekah_magecraft,
    resolve_fandaniel_end_step,
    resolve_fandaniel_surveil,
    resolve_guiltfeeder_trigger,
    resolve_heidegger_combat_trigger,
    resolve_heidegger_end_step,
    resolve_hunters_prowess,
    state_replay_hash,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_B34_SABOTEUR_UTIL_CAPABILITIES.values())))
_CAP_DEPS: dict[str, list[str]] = {
    DEEKAH_CAPABILITY: ["trigger.event.normalized_spell_cast", "trigger.placement.apnap"],
    FANDANIEL_CAPABILITY: ["choice.affected_player.fixed_sacrifice", "trigger.placement.apnap"],
    GUILTFEEDER_CAPABILITY: ["combat.block.fear", "trigger.placement.apnap"],
    HEIDEGGER_CAPABILITY: ["trigger.placement.apnap"],
    HUNTERS_PROWESS_CAPABILITY: [
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "target.revalidate_resolution",
        "zone.draw.library_to_hand",
    ],
}


def _cap_entry(cap_id: str) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["509.1h", "603.2", "608.2b", "702.19", "707.10"],
        "dependencies": list(_CAP_DEPS.get(cap_id, [])),
        "implementation_components": ["quorune.rules.p2_b34_saboteur_util"],
        "applicability": {
            "summary": f"Bounded contract for {cap_id}.",
            "inputs": ["card state"],
            "outputs": ["updated state"],
            "exclusions": ["unsupported variants"],
        },
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "positive_tests": ["test_p2_wire_b34_saboteur_util_all_cards_compile_exact"],
        "negative_tests": ["test_p2_wire_b34_saboteur_util_fail_closed_missing_capability"],
        "interaction_tests": ["test_p2_wire_b34_saboteur_util_preserved_exact_nodes"],
        "multiplayer_tests": ["test_p2_wire_b34_saboteur_util_fandaniel_and_heidegger_rulings"],
        "privacy_tests": ["test_p2_wire_b34_saboteur_util_all_cards_compile_exact"],
        "replay_tests": ["test_p2_wire_b34_saboteur_util_replay_determinism"],
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Fail-closed capability gate verified by negative tests.",
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Missing capabilities emit capability:missing blockers.",
        "blockers": [],
    }


def _build_registry(*, include_caps: tuple[str, ...] = _ALL_CAPS) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    keep = set(include_caps)
    existing = [c for c in raw["capabilities"] if c["id"] not in set(_ALL_CAPS)]
    added = [_cap_entry(cid) for cid in _ALL_CAPS if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return _build_registry(include_caps=tuple(c for c in _ALL_CAPS if c != cap_id))


class TestP2WireB34SaboteurUtilCompiler(unittest.TestCase):
    """Compiler discovery, exact compilation, program generation, and fail-closed tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_b34_saboteur_util_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        wired_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_b34_saboteur_util":
                wired_faces.update(handler.face_names)
        self.assertEqual(
            wired_faces,
            {DEEKAH_NAME, FANDANIEL_NAME, GUILTFEEDER_NAME, HEIDEGGER_NAME, HUNTERS_PROWESS_NAME},
        )

    def test_p2_wire_b34_saboteur_util_all_cards_compile_exact(self) -> None:
        expected_templates = {
            DEEKAH_NAME: DEEKAH_TEMPLATE_ID,
            FANDANIEL_NAME: FANDANIEL_TEMPLATE_ID,
            GUILTFEEDER_NAME: GUILTFEEDER_TEMPLATE_ID,
            HEIDEGGER_NAME: HEIDEGGER_TEMPLATE_ID,
            HUNTERS_PROWESS_NAME: HUNTERS_PROWESS_TEMPLATE_ID,
        }
        for name, oid in P2_B34_SABOTEUR_UTIL_ORACLE_IDS.items():
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, (), msg=name)
            matched_nodes = [
                node
                for face in ir.faces
                for node in face.nodes
                if node.template_id == expected_templates[name]
            ]
            self.assertEqual(len(matched_nodes), 1, msg=name)
            node = matched_nodes[0]
            self.assertFalse(node.lowerable, msg=name)
            self.assertTrue(node.exact, msg=name)
            self.assertEqual(
                node.capability_dependencies,
                (P2_B34_SABOTEUR_UTIL_CAPABILITIES[name],),
                msg=name,
            )
            programs = generated_programs(
                self.catalog,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            for prog in programs:
                self.assertEqual(prog.oracle_id, oid)
                self.assertIsInstance(prog.key, str)
                self.assertIsInstance(prog.label, str)
                self.assertIsInstance(prog.active_zone, str)
                self.assertIsInstance(prog.event, str)

    def test_p2_wire_b34_saboteur_util_preserved_exact_nodes(self) -> None:
        expected_preserved = {
            DEEKAH_NAME: "temporary-target-creature-token-unblockable-eot-v2",
            FANDANIEL_NAME: "fixed-typed-effect-controller-spell-cast-trigger-v1",
            GUILTFEEDER_NAME: "printed-keyword-list-v1",
            HEIDEGGER_NAME: "fixed-typed-effect-step-trigger-v1",
        }
        for name, expected_template in expected_preserved.items():
            record = self.catalog.by_oracle_id(P2_B34_SABOTEUR_UTIL_ORACLE_IDS[name])
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            templates = {node.template_id for face in ir.faces for node in face.nodes}
            self.assertIn(expected_template, templates, msg=name)

    def test_p2_wire_b34_saboteur_util_fail_closed_missing_capability(self) -> None:
        for name, cap_id in P2_B34_SABOTEUR_UTIL_CAPABILITIES.items():
            record = self.catalog.by_oracle_id(P2_B34_SABOTEUR_UTIL_ORACLE_IDS[name])
            ir_missing = compile_oracle_card(
                record,
                capability_registry=_registry_without_cap(cap_id),
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_missing.status, "exact", msg=name)
            missing_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", missing_blockers, msg=name)

            ir_none = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_none.status, "exact", msg=name)
            none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", none_blockers, msg=name)

    def test_p2_wire_b34_saboteur_util_deekah_and_guiltfeeder_rulings(self) -> None:
        # Magecraft: copy off stack does not trigger; copy on stack and cast do.
        self.assertFalse(
            deekah_magecraft_triggers(
                {"controller": "p1", "event_kind": "copy_spell", "zone": "exile", "type_line": "Instant"},
                "p1",
            )
        )
        self.assertTrue(
            deekah_magecraft_triggers(
                {"controller": "p1", "event_kind": "copy_spell", "zone": "stack", "type_line": "Sorcery"},
                "p1",
            )
        )
        res = resolve_deekah_magecraft(
            "deekah#1",
            "p1",
            {"controller": "p1", "event_kind": "cast_spell", "zone": "stack", "type_line": "Instant", "mana_value": 4},
        )
        self.assertTrue(res["triggered"])
        self.assertEqual(res["plus_one_counters"], 4)
        self.assertEqual(len(deekah_magecraft_batch("deekah#1", "p1", [
            {"controller": "p1", "event_kind": "copy_spell", "zone": "stack", "type_line": "Instant", "mana_value": 2},
            {"controller": "p1", "event_kind": "copy_spell", "zone": "stack", "type_line": "Instant", "mana_value": 2},
        ])), 2)

        # Guiltfeeder fear & unblocked trigger
        self.assertFalse(can_block_fear({"type_line": "Creature — Bear", "colors": ["G"]}))
        self.assertTrue(can_block_fear({"type_line": "Artifact Creature — Construct", "colors": []}))
        self.assertTrue(can_block_fear({"type_line": "Creature — Zombie", "colors": ["B"]}))
        self.assertTrue(guiltfeeder_triggers_unblocked(is_attacking=True, blockers_declared_count=0))
        self.assertFalse(guiltfeeder_triggers_unblocked(is_attacking=True, blockers_declared_count=1))
        self.assertEqual(
            resolve_guiltfeeder_trigger("gf#1", "p2", [{}, {}, {}])["life_loss"],
            3,
        )

    def test_p2_wire_b34_saboteur_util_fandaniel_and_heidegger_rulings(self) -> None:
        # Fandaniel surveil resolves even if spell countered
        self.assertTrue(
            fandaniel_surveil_triggers(
                {"controller": "p1", "event_kind": "cast_spell", "type_line": "Instant"}, "p1"
            )
        )
        self.assertFalse(
            fandaniel_surveil_triggers(
                {"controller": "p1", "event_kind": "copy_spell", "type_line": "Instant"}, "p1"
            )
        )
        surveil = resolve_fandaniel_surveil("f#1", "p1", {"id": "c1"}, destination="graveyard", spell_countered=True)
        self.assertTrue(surveil["resolves_even_if_countered"])
        self.assertEqual(surveil["destination"], "graveyard")

        end_res = resolve_fandaniel_end_step(
            "f#1",
            ("p1", "p2", "p3"),
            "p1",
            "p1",
            {
                "p2": ({"id": "nt1", "type_line": "Creature — Elf", "is_token": False},),
                "p3": ({"id": "tk1", "type_line": "Token Creature — Goblin", "is_token": True},),
            },
            {"p2": "nt1", "p3": "tk1"},
            [{"type_line": "Instant"}, {"type_line": "Sorcery"}, {"type_line": "Creature"}],
        )
        self.assertEqual(end_res["sacrificed_ids"], ("nt1",))
        self.assertTrue(end_res["simultaneous_sacrifice"])
        self.assertEqual(end_res["life_loss_by_seat"], {"p2": 0, "p3": 4})

        # Heidegger locked X at resolution + end step token count
        combat = resolve_heidegger_combat_trigger(
            "h#1",
            "p1",
            {"id": "s1", "controller": "p1", "type_line": "Creature — Human Soldier"},
            [
                {"id": "s1", "controller": "p1", "type_line": "Creature — Human Soldier"},
                {"id": "s2", "controller": "p1", "type_line": "Token Creature — Soldier"},
            ],
        )
        self.assertTrue(combat["locked_at_resolution"])
        self.assertEqual(combat["power_bonus"], 2)
        end_h = resolve_heidegger_end_step("h#1", "p1", ("p2", "p3"), {"p1": 2, "p2": 3, "p3": 2})
        self.assertEqual(end_h["quantity"], 1)

    def test_p2_wire_b34_saboteur_util_replay_determinism(self) -> None:
        grant = resolve_hunters_prowess("hp#1", {"id": "c1", "type_line": "Creature — Beast"}, "p1")
        self.assertIsNotNone(grant)
        assert grant is not None
        self.assertEqual(
            hunters_prowess_combat_damage_draw(
                grant,
                {"source_id": "c1", "is_combat_damage": True, "recipient_type": "player", "amount": 5},
            ),
            5,
        )
        expired = expire_hunters_prowess_at_cleanup(grant)
        self.assertEqual(
            hunters_prowess_combat_damage_draw(
                expired,
                {"source_id": "c1", "is_combat_damage": True, "recipient_type": "player", "amount": 5},
            ),
            0,
        )
        payload = {"grant": {"target": grant.target_id, "power": grant.power_bonus, "trample": grant.grants_trample}}
        self.assertEqual(state_replay_hash(payload), state_replay_hash(payload))


if __name__ == "__main__":
    unittest.main()
