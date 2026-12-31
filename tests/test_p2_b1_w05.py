"""Tests for bundle ``p2-b1-11`` (worker ``p2-w05``)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.p2_b1_w05 import (
    FAMILY_CARDS,
    FAMILY_ID,
    apply_hot_pursuit_etb,
    build_admiral_brass_reanimation_spec,
    build_shaun_synth_token,
    cloak_face_down_profile,
    count_duskana_draw,
    count_nonbasic_lands_controlled,
    hot_pursuit_combat_condition_met,
    is_base_2_2_creature,
    is_valid_admiral_brass_target,
    is_valid_shaun_copy_target,
    resolve_duskana_attack_pump,
    resolve_motherlode_attack_payment,
    resolve_motherlode_etb_energy,
    select_face_down_creatures_controlled,
    select_hot_pursuit_theft_targets,
    select_synth_tokens_to_exile,
    should_enter_with_flying_counter,
    state_replay_hash,
)
from tempfile import TemporaryDirectory
from tests.session_fixture_support import open_recovery_db

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional01-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None


def _open_recovery_db() -> CardDatabase:
    return open_recovery_db(fixture_path=_RECOVERY_FIXTURE_PATH, db_name="functional01-recovery.sqlite3")

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b1_w05.json"
CAP_FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_b1_w05.json"


class P2B1W05SpecAndCatalogTests(unittest.TestCase):
    def test_family_metadata_and_spec_loader(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b1-11")
        self.assertEqual(len(FAMILY_CARDS), 6)
        handlers = [
            h
            for h in load_p2_wire_spec_handlers()
            if h.face_names & set(FAMILY_CARDS)
        ]
        self.assertEqual(len(handlers), 6)
        found_names = {name for h in handlers for name in h.face_names}
        self.assertEqual(found_names, set(FAMILY_CARDS))

        promoted = {
            "Shaun, Father of Synths",
            "The Motherlode, Excavator",
            "Admiral Brass, Unsinkable",
        }
        raw = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            for node in handler["nodes"]:
                if handler["card_name"] in promoted:
                    self.assertTrue(node["lowerable"], f"{handler['card_name']} Stage B node must be lowerable=true")
                else:
                    self.assertFalse(node["lowerable"], f"{handler['card_name']} must stay lowerable=false")

    def test_cap_fragment_is_honestly_specified(self) -> None:
        if not CAP_FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {CAP_FRAGMENT_PATH}")
        frag = json.loads(CAP_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["fragment_id"], "p2_b1_w05")
        self.assertEqual(frag["bundle"], "p2-b1-11")
        caps = frag["capabilities"]
        self.assertGreaterEqual(len(caps), 6)
        cap_ids = {c["id"] for c in caps}
        for cap in caps:
            self.assertEqual(cap["status"], "specified")
            self.assertTrue(cap["blockers"])
        # Ensure every p2_b1_w05-specific cap ID referenced in the spec is declared.
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        known_prefixes = (
            "trigger.event.",
            "trigger.placement.",
            "keyword_action.",
            "combat.goad.",
            "counter.characteristic.",
            "counter.rule.",
            "token.creation.",
            "cost.energy.",
            "zone.reanimate.",
        )
        for handler in spec["handlers"]:
            for node in handler["nodes"]:
                for dep in node["capability_deps"]:
                    if not dep.startswith(known_prefixes):
                        self.assertIn(dep, cap_ids)

    def test_pinned_catalog_compiles_stage_a_draft_honestly(self) -> None:
        db = _open_recovery_db()
        reg = load_default_capability_registry()
        expected_templates = {
            "Shaun, Father of Synths": [
                "p2-b1-w05-shaun-attack-copy-synth-v1",
                "p2-b1-w05-shaun-ltb-exile-synths-v1",
            ],
            "The Motherlode, Excavator": [
                "p2-b1-w05-motherlode-etb-energy-v1",
                "p2-b1-w05-motherlode-attack-reflexive-v1",
            ],
            "Duskana, the Rage Mother": [
                "p2-b1-w05-duskana-etb-draw-v1",
                "p2-b1-w05-duskana-attack-pump-v1",
            ],
            "Hot Pursuit": [
                "p2-b1-w05-hot-pursuit-etb-suspect-goad-v1",
                "p2-b1-w05-hot-pursuit-combat-steal-v1",
            ],
            "Veiled Ascension": [
                "p2-b1-w05-veiled-ascension-etb-flying-v1",
                "p2-b1-w05-veiled-ascension-static-enter-flying-v1",
                "fixed-typed-effect-step-trigger-v1",
            ],
            "Admiral Brass, Unsinkable": [
                "mill-fixed-controller-v1",
                "p2-b1-w05-admiral-brass-reanimate-pirate-v1",
            ],
        }
        for name in FAMILY_CARDS:
            card = db.lookup(name)
            ir = compile_oracle_card(card, capability_registry=reg, capability_profile="commander_review")
            nodes = ir.faces[0].nodes
            with self.subTest(card=name):
                if name == "Veiled Ascension":
                    from wire_assertion_support import assert_blocked_wire_boundary

                    self.assertFalse(any(node.exact for node in nodes))
                    self.assertEqual([n.template_id for n in nodes[:2]], [None, None])
                    wire = assert_blocked_wire_boundary(
                        self, ir, 2, "fixed-typed-effect-step-trigger-v1", "mechanic:cloak",
                        registry=reg, profile="commander_review",
                    )
                    nodes = wire.nodes
                self.assertEqual([n.template_id for n in nodes], expected_templates[name])
                if name in {"Admiral Brass, Unsinkable", "Shaun, Father of Synths", "The Motherlode, Excavator"}:
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    self.assertFalse(ir.material_residuals)
                    for node in nodes:
                        self.assertTrue(node.exact, msg=(name, node.residual_ids))
                        self.assertTrue(node.lowerable)
                else:
                    for node in nodes:
                        self.assertFalse(node.exact)
                        self.assertFalse(node.lowerable)


class P2B1W05RulesHelperTests(unittest.TestCase):
    def test_shaun_copy_and_ltb_exile_rules(self) -> None:
        self.assertFalse(
            is_valid_shaun_copy_target(
                {"object_id": "shaun", "controller": "p1", "attacking": True, "type_line": "Legendary Creature — Human Scientist"},
                controller="p1",
                shaun_id="shaun",
            )
        )
        source = {
            "object_id": "leg-1",
            "controller": "p1",
            "attacking": True,
            "name": "Urza, Lord High Artificer",
            "mana_cost": "{2}{U}{U}",
            "type_line": "Legendary Creature — Human Artificer",
            "power": 1,
            "toughness": 4,
            "counters": {"+1/+1": 3},
        }
        self.assertTrue(is_valid_shaun_copy_target(source, controller="p1", shaun_id="shaun"))
        token = build_shaun_synth_token(source, controller="p1", attacking_target="p3")
        self.assertTrue(token["tapped"])
        self.assertTrue(token["attacking"])
        self.assertFalse(token["declared_attacker"])
        self.assertEqual(token["attacking_target"], "p3")
        self.assertEqual(token["x_value"], 0)
        self.assertNotIn("legendary", token["primary_types"])
        self.assertIn("artifact", token["primary_types"])
        self.assertIn("creature", token["primary_types"])
        self.assertIn("synth", token["subtypes"])

        # LTB exiles ALL Synth tokens you control, not just Shaun-created ones.
        exiled = select_synth_tokens_to_exile(
            [
                {"object_id": "s1", "controller": "p1", "is_token": True, "type_line": "Artifact Creature — Synth"},
                {"object_id": "s2", "controller": "p1", "is_token": False, "type_line": "Artifact Creature — Synth"},
                {"object_id": "s3", "controller": "p2", "is_token": True, "type_line": "Artifact Creature — Synth"},
            ],
            controller="p1",
        )
        self.assertEqual(exiled, ("s1",))

    def test_motherlode_etb_and_reflexive_attack(self) -> None:
        board = [
            {"object_id": "l1", "controller": "p2", "type_line": "Basic Land — Island"},
            {"object_id": "l2", "controller": "p2", "type_line": "Land"},
            {"object_id": "l3", "controller": "p2", "type_line": "Land — Mountain Forest"},
        ]
        self.assertEqual(count_nonbasic_lands_controlled(board, controller="p2"), 2)
        self.assertEqual(resolve_motherlode_etb_energy(board, controller="p1", target_opponent="p2"), 2)
        with self.assertRaises(ValueError):
            resolve_motherlode_etb_energy(board, controller="p1", target_opponent="p1")

        # Fizzled target: energy stays paid, creatures can still block.
        fizzled = resolve_motherlode_attack_payment(
            available_energy=6,
            pay_energy=True,
            target_land={"object_id": "l2", "controller": "p2", "type_line": "Land", "legal_target": False},
            defending_player="p2",
        )
        self.assertEqual(fizzled["energy_paid"], 4)
        self.assertTrue(fizzled["reflexive_triggered"])
        self.assertFalse(fizzled["resolved"])
        self.assertFalse(fizzled["non_flying_cant_block"])

        # Legal target: single payment of 4, land destroyed, non-flyers cannot block.
        ok = resolve_motherlode_attack_payment(
            available_energy=8,
            pay_energy=True,
            target_land={"object_id": "l2", "controller": "p2", "type_line": "Land"},
            defending_player="p2",
        )
        self.assertEqual(ok["energy_paid"], 4)
        self.assertEqual(ok["remaining_energy"], 4)
        self.assertTrue(ok["resolved"])
        self.assertEqual(ok["destroyed_land_id"], "l2")
        self.assertTrue(ok["non_flying_cant_block"])

    def test_duskana_base_pt_rules(self) -> None:
        bear = {"controller": "p1", "type_line": "Creature — Bear", "base_power": 2, "base_toughness": 2, "power": 5, "toughness": 5, "attacking": True}
        zero_zero = {"controller": "p1", "type_line": "Creature — Construct", "base_power": 0, "base_toughness": 0, "power": 2, "toughness": 2}
        self.assertTrue(is_base_2_2_creature(bear))
        self.assertFalse(is_base_2_2_creature(zero_zero))
        self.assertEqual(count_duskana_draw([bear, zero_zero], controller="p1"), 1)
        self.assertEqual(
            resolve_duskana_attack_pump(bear, controller="p1"),
            {"triggered": True, "power_bonus": 3, "toughness_bonus": 3, "duration": "until_end_of_turn"},
        )

    def test_hot_pursuit_etb_and_combat_theft(self) -> None:
        opp_c = {"object_id": "c1", "controller": "p2", "type_line": "Creature — Elf"}
        left_res = apply_hot_pursuit_etb(opp_c, controller="p1", source_on_battlefield=False)
        self.assertTrue(left_res["suspected"])
        self.assertFalse(left_res["goaded_by_controller"])

        self.assertFalse(hot_pursuit_combat_condition_met(1))
        self.assertTrue(hot_pursuit_combat_condition_met(2))
        stolen = select_hot_pursuit_theft_targets(
            [
                {"object_id": "a", "type_line": "Creature", "goaded": True, "suspected": False},
                {"object_id": "b", "type_line": "Creature", "goaded": False, "suspected": True},
                {"object_id": "c", "type_line": "Creature", "goaded": False, "suspected": False},
            ],
            players_lost=2,
            seats=("p1", "p2", "p3", "p4"),
            active_seat="p1",
        )
        self.assertEqual(stolen, ("a", "b"))

    def test_veiled_ascension_and_admiral_brass(self) -> None:
        fd = {"object_id": "fd1", "controller": "p1", "type_line": "Creature", "face_down": True}
        self.assertEqual(select_face_down_creatures_controlled([fd], controller="p1"), ("fd1",))
        self.assertTrue(should_enter_with_flying_counter(fd, controller="p1"))
        cloak = cloak_face_down_profile()
        self.assertEqual((cloak["power"], cloak["toughness"], cloak["mana_value"]), (2, 2, 0))
        self.assertIn("ward {2}", cloak["keywords"])

        pirate = {"object_id": "pir1", "zone": "graveyard", "owner": "p1", "type_line": "Creature — Human Pirate"}
        self.assertTrue(is_valid_admiral_brass_target(pirate, controller="p1"))
        spec = build_admiral_brass_reanimation_spec(pirate, controller="p1")
        self.assertEqual(spec["counters"], {"finality": 1})
        self.assertFalse(spec["finality_is_keyword_counter"])
        self.assertEqual((spec["base_power"], spec["base_toughness"]), (4, 4))
        self.assertEqual(state_replay_hash(spec), state_replay_hash(dict(spec)))


if __name__ == "__main__":
    unittest.main()
