"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A sa-57."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_57 import (
    CAPABILITY_KIANNE_EVEN_NONCREATURE_FLASH,
    CAPABILITY_KIANNE_ODD_CREATURE_FLASH,
    CAPABILITY_POLLUTED_CISTERN_MILL_LOSS,
    CAPABILITY_RENDMAW_GOADED_BIRDS,
    CAPABILITY_SADISTIC_SHELL_GAME,
    CAPABILITY_SHRIEKWOOD_DEVOURER,
    CAPABILITY_STAR_ATHLETE_ATTACK,
    DIM_OUBLIETTE_FACE_NAME,
    KIANNE_EVEN_DEPS,
    KIANNE_NAME,
    KIANNE_ODD_DEPS,
    P2SA57Error,
    POLLUTED_CISTERN_DEPS,
    POLLUTED_CISTERN_FACE_NAME,
    POLLUTED_CISTERN_FULL_NAME,
    RENDMAW_DEPS,
    RENDMAW_NAME,
    SADISTIC_SHELL_GAME_DEPS,
    SADISTIC_SHELL_GAME_NAME,
    SHRIEKWOOD_DEVOURER_DEPS,
    SHRIEKWOOD_DEVOURER_NAME,
    STAR_ATHLETE_DEPS,
    STAR_ATHLETE_NAME,
    blitz_copy_inherits_blitz,
    can_cast_with_flash_from_kianne,
    extract_card_types,
    goad_attack_targets,
    has_two_or_more_card_types,
    is_even_power,
    resolve_polluted_cistern_trigger,
    resolve_rendmaw_trigger,
    resolve_sadistic_shell_game,
    resolve_shriekwood_devourer_trigger,
    resolve_star_athlete_trigger,
    room_unlocked_characteristics,
    should_rendmaw_trigger,
    turn_order_starting_with_next_opponent,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_57_capabilities.json"
)
PROFILE = "commander_review"

ORACLE_IDS = {
    KIANNE_NAME: "7fc9e800-da66-4dda-a56d-79daec9e943e",
    POLLUTED_CISTERN_FULL_NAME: "cfcf34ba-b412-447f-b200-d841371c0a1c",
    RENDMAW_NAME: "2207fb3f-45a1-401b-99e9-f75723495c3f",
    SADISTIC_SHELL_GAME_NAME: "88c3fc46-f2f5-440c-80a6-fed5b42cd340",
    SHRIEKWOOD_DEVOURER_NAME: "56314980-5f18-4b93-a9a0-6002ee8a880c",
    STAR_ATHLETE_NAME: "fb03befb-b4e4-4ae9-908d-a16d5b03b054",
}


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c
        for c in (caps if isinstance(caps, list) else caps.values())
        if c.get("status") == "trusted"
    )
    existing_ids = (
        {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    )
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir) -> set[str]:
    return {
        blocker
        for residual in ir.material_residuals
        for blocker in residual.blockers
    }


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    conn = sqlite3.connect(PINNED_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


class P2WireSA57CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = _registry_with_fragment_caps(base)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_57_all_cards_exact_with_caps(self) -> None:
        single_face_expected = [
            (
                KIANNE_NAME,
                3,
                {0: KIANNE_EVEN_DEPS, 1: KIANNE_ODD_DEPS},
                ((2, "fixed-counter-controller-card-draw-trigger-v1"),),
            ),
            (
                RENDMAW_NAME,
                2,
                {1: RENDMAW_DEPS},
                ((0, "printed-keyword-list-v1"),),
            ),
            (
                SADISTIC_SHELL_GAME_NAME,
                1,
                {0: SADISTIC_SHELL_GAME_DEPS},
                (),
            ),
            (
                SHRIEKWOOD_DEVOURER_NAME,
                2,
                {1: SHRIEKWOOD_DEVOURER_DEPS},
                ((0, "printed-keyword-list-v1"),),
            ),
            (
                STAR_ATHLETE_NAME,
                3,
                {1: STAR_ATHLETE_DEPS},
                (
                    (0, "printed-keyword-list-v1"),
                    (2, "fixed-blitz-cast-lifecycle-v1"),
                ),
            ),
        ]
        for name, node_count, wired_map, preserved in single_face_expected:
            rec = self.db.lookup(name, fuzzy=False)
            self.assertIsNotNone(rec, name)
            ir = compile_oracle_card(
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            self.assertEqual("exact", ir.status, f"{name}: {ir.material_residuals!r}")
            self.assertEqual((), ir.material_residuals, name)
            face = ir.faces[0]
            self.assertTrue(face.exact, name)
            self.assertEqual(node_count, len(face.nodes), name)
            for idx, deps in wired_map.items():
                nd = face.nodes[idx]
                self.assertTrue(nd.exact, f"{name}[{idx}]")
                self.assertFalse(nd.lowerable, f"{name}[{idx}]")
                self.assertEqual(tuple(sorted(deps)), nd.capability_dependencies, f"{name}[{idx}]")
                self.assertEqual(PROFILE, nd.capability_profile)
                self.assertTrue(nd.capability_closure)
            for idx, tpl in preserved:
                nd = face.nodes[idx]
                self.assertTrue(nd.exact, f"{name}[{idx}]")
                self.assertTrue(nd.lowerable, f"{name}[{idx}]")
                self.assertEqual(tpl, nd.template_id, f"{name}[{idx}]")

            programs = generated_programs(
                self.db,
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            for prog in programs:
                self.assertEqual(ORACLE_IDS[name], prog.oracle_id)
                self.assertTrue(prog.key)

        # Dual-face Room: Polluted Cistern // Dim Oubliette
        room_rec = self.db.lookup(POLLUTED_CISTERN_FULL_NAME, fuzzy=False)
        self.assertIsNotNone(room_rec)
        room_ir = compile_oracle_card(
            room_rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", room_ir.status, repr(room_ir.material_residuals))
        self.assertEqual((), room_ir.material_residuals)
        self.assertEqual(2, len(room_ir.faces))
        front, back = room_ir.faces
        self.assertEqual(POLLUTED_CISTERN_FACE_NAME, front.face_name)
        self.assertTrue(front.exact)
        self.assertFalse(front.nodes[0].lowerable)
        self.assertEqual(tuple(sorted(POLLUTED_CISTERN_DEPS)), front.nodes[0].capability_dependencies)
        self.assertEqual(DIM_OUBLIETTE_FACE_NAME, back.face_name)
        self.assertTrue(back.exact)
        self.assertTrue(back.nodes[0].lowerable)
        self.assertEqual(
            "fixed-typed-effect-public-room-door-trigger-v1",
            back.nodes[0].template_id,
        )

        # Verify preserved exact generated program keys
        kianne_keys = {
            p.key
            for p in generated_programs(
                self.db,
                self.db.lookup(KIANNE_NAME, fuzzy=False),
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
        }
        self.assertIn(f"{ORACLE_IDS[KIANNE_NAME]}:trigger:front:n3", kianne_keys)

        room_keys = {
            p.key
            for p in generated_programs(
                self.db,
                room_rec,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
        }
        self.assertIn(
            f"{ORACLE_IDS[POLLUTED_CISTERN_FULL_NAME]}:trigger:Dim Oubliette:n1",
            room_keys,
        )

        rendmaw_keys = {
            p.key
            for p in generated_programs(
                self.db,
                self.db.lookup(RENDMAW_NAME, fuzzy=False),
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
        }
        self.assertIn(f"{ORACLE_IDS[RENDMAW_NAME]}:static:front:n1", rendmaw_keys)

        shriek_keys = {
            p.key
            for p in generated_programs(
                self.db,
                self.db.lookup(SHRIEKWOOD_DEVOURER_NAME, fuzzy=False),
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
        }
        self.assertIn(f"{ORACLE_IDS[SHRIEKWOOD_DEVOURER_NAME]}:static:front:n1", shriek_keys)

        star_keys = {
            p.key
            for p in generated_programs(
                self.db,
                self.db.lookup(STAR_ATHLETE_NAME, fuzzy=False),
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
        }
        self.assertIn(f"{ORACLE_IDS[STAR_ATHLETE_NAME]}:static:front:n1", star_keys)
        self.assertIn(f"{ORACLE_IDS[STAR_ATHLETE_NAME]}:static:front:n3", star_keys)

    def test_p2_wire_sa_57_fail_closed_without_caps_or_none(self) -> None:
        cases = [
            (KIANNE_NAME, CAPABILITY_KIANNE_EVEN_NONCREATURE_FLASH),
            (KIANNE_NAME, CAPABILITY_KIANNE_ODD_CREATURE_FLASH),
            (POLLUTED_CISTERN_FULL_NAME, CAPABILITY_POLLUTED_CISTERN_MILL_LOSS),
            (RENDMAW_NAME, CAPABILITY_RENDMAW_GOADED_BIRDS),
            (SADISTIC_SHELL_GAME_NAME, CAPABILITY_SADISTIC_SHELL_GAME),
            (SHRIEKWOOD_DEVOURER_NAME, CAPABILITY_SHRIEKWOOD_DEVOURER),
            (STAR_ATHLETE_NAME, CAPABILITY_STAR_ATHLETE_ATTACK),
        ]
        for name, cap_id in cases:
            rec = self.db.lookup(name, fuzzy=False)
            stripped = _registry_without(self.base_registry, cap_id)
            ir_missing = compile_oracle_card(
                rec,
                capability_registry=stripped,
                capability_profile=PROFILE,
            )
            self.assertNotEqual("exact", ir_missing.status, f"{name} missing {cap_id}")
            self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_missing))

            ir_none = compile_oracle_card(
                rec,
                capability_registry=None,
                capability_profile=PROFILE,
            )
            self.assertNotEqual("exact", ir_none.status, f"{name} registry=None")
            self.assertIn(f"capability:{cap_id}", _all_blockers(ir_none))


class P2WireSA57RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_57_ruling_kianne_even_odd_flash(self) -> None:
        self.assertEqual(0, len(_fetch_rulings(ORACLE_IDS[KIANNE_NAME])))
        self.assertTrue(is_even_power(0))
        self.assertTrue(is_even_power(2))
        self.assertFalse(is_even_power(3))
        self.assertTrue(can_cast_with_flash_from_kianne(kianne_power=2, is_creature_spell=False))
        self.assertFalse(can_cast_with_flash_from_kianne(kianne_power=2, is_creature_spell=True))
        self.assertTrue(can_cast_with_flash_from_kianne(kianne_power=3, is_creature_spell=True))
        self.assertFalse(can_cast_with_flash_from_kianne(kianne_power=3, is_creature_spell=False))

    def test_p2_wire_sa_57_ruling_polluted_cistern_room_and_card_types(self) -> None:
        self.assertEqual(16, len(_fetch_rulings(ORACLE_IDS[POLLUTED_CISTERN_FULL_NAME])))
        res = resolve_polluted_cistern_trigger(
            [
                {"type_line": "Legendary Artifact Creature — Scarecrow"},
                {"type_line": "Basic Snow Land — Forest"},
                {"type_line": "Enchantment — Room"},
            ]
        )
        self.assertTrue(res.triggered)
        self.assertEqual(
            ("artifact", "creature", "enchantment", "land"),
            res.distinct_card_types,
        )
        self.assertEqual(4, res.life_loss_per_opponent)

        doors = {
            "Polluted Cistern": {"mana_value": 2, "abilities": ("mill_loss",)},
            "Dim Oubliette": {"mana_value": 5, "abilities": ("unlock_mill_reanimate",)},
        }
        locked = room_unlocked_characteristics(doors, ())
        self.assertEqual((), locked["names"])
        self.assertEqual(0, locked["mana_value"])
        self.assertEqual((), locked["abilities"])
        both = room_unlocked_characteristics(doors, ("Polluted Cistern", "Dim Oubliette"))
        self.assertEqual(7, both["mana_value"])
        self.assertEqual(2, len(both["abilities"]))

    def test_p2_wire_sa_57_ruling_rendmaw_multitype_and_goad(self) -> None:
        self.assertEqual(6, len(_fetch_rulings(ORACLE_IDS[RENDMAW_NAME])))
        self.assertEqual(
            frozenset({"artifact", "creature"}),
            extract_card_types("Legendary Artifact Creature — Scarecrow"),
        )
        self.assertFalse(has_two_or_more_card_types("Legendary Creature — Horror"))
        self.assertTrue(has_two_or_more_card_types("Artifact Land"))
        self.assertTrue(
            should_rendmaw_trigger(is_rendmaw_etb=True, is_controller_play=False)
        )
        self.assertFalse(
            should_rendmaw_trigger(
                is_rendmaw_etb=False,
                is_controller_play=True,
                played_type_line="Enchantment — Room",
            )
        )
        res = resolve_rendmaw_trigger(
            players=("p1", "p2", "p3"),
            goading_controller="p1",
            is_controller_play=True,
            played_type_line="Artifact Creature — Golem",
        )
        self.assertTrue(res.triggered)
        self.assertEqual(3, len(res.tokens_by_player))
        self.assertTrue(all(t.tapped and t.goaded_for_rest_of_game for t in res.tokens_by_player))

        # Goad rulings: losing abilities keeps goad; multiple goaders maximize requirements.
        self.assertEqual(
            ("p3",),
            goad_attack_targets(
                controller="p2",
                opponents=("p1", "p3"),
                goaded_by=("p1",),
                can_attack=True,
                has_abilities=False,
            ),
        )
        self.assertEqual(
            ("p1", "p3"),
            goad_attack_targets(
                controller="p2",
                opponents=("p1", "p3"),
                goaded_by=("p1", "p3"),
                can_attack=True,
            ),
        )
        self.assertEqual(
            (),
            goad_attack_targets(
                controller="p2",
                opponents=("p1", "p3"),
                goaded_by=("p1",),
                can_attack=False,
            ),
        )

    def test_p2_wire_sa_57_ruling_sadistic_shell_game_turn_order(self) -> None:
        self.assertEqual(1, len(_fetch_rulings(ORACLE_IDS[SADISTIC_SHELL_GAME_NAME])))
        self.assertEqual(
            ("p2", "p3", "p1"),
            turn_order_starting_with_next_opponent(("p1", "p2", "p3"), "p1"),
        )
        battlefield = [
            {"ref": "c1", "controller": "p1", "type_line": "Creature — Zombie"},
            {"ref": "c2", "controller": "p2", "type_line": "Creature — Bear"},
            {"ref": "c3", "controller": "p3", "type_line": "Creature — Angel", "indestructible": True},
        ]
        res = resolve_sadistic_shell_game(
            players=("p1", "p2", "p3"),
            caster="p1",
            battlefield=battlefield,
            choices={"p2": "c3", "p3": "c2", "p1": "c2"},
        )
        self.assertEqual(("p2", "p3", "p1"), res.choice_order)
        self.assertEqual(("c2",), res.destroyed_refs)
        with self.assertRaises(P2SA57Error):
            resolve_sadistic_shell_game(
                players=("p1", "p2"),
                caster="p1",
                battlefield=battlefield,
                choices={"p2": "c1"},
            )

    def test_p2_wire_sa_57_ruling_shriekwood_devourer_resolution_x(self) -> None:
        self.assertEqual(2, len(_fetch_rulings(ORACLE_IDS[SHRIEKWOOD_DEVOURER_NAME])))
        res = resolve_shriekwood_devourer_trigger(
            declared_attackers=[
                {"power": 7, "was_declared_attacker": True, "still_on_battlefield": False},
                {"power": 4, "was_declared_attacker": True, "still_on_battlefield": True},
                {"power": 10, "was_declared_attacker": False, "still_on_battlefield": True},
            ],
            selected_land_refs=("l1", "l2", "l3", "l4"),
            land_type_lines={
                "l1": "Basic Land — Forest",
                "l2": "Basic Land — Forest",
                "l3": "Artifact Land — Tree of Tales",
                "l4": "Land",
            },
        )
        self.assertTrue(res.triggered)
        self.assertEqual(4, res.greatest_power_x)
        self.assertEqual(4, len(res.untapped_land_refs))
        with self.assertRaises(P2SA57Error):
            resolve_shriekwood_devourer_trigger(
                declared_attackers=[
                    {"power": 2, "was_declared_attacker": True, "still_on_battlefield": True}
                ],
                selected_land_refs=("l1", "l2", "l3"),
                land_type_lines={"l1": "Land", "l2": "Land", "l3": "Land"},
            )

    def test_p2_wire_sa_57_ruling_star_athlete_and_blitz(self) -> None:
        self.assertEqual(6, len(_fetch_rulings(ORACLE_IDS[STAR_ATHLETE_NAME])))
        self.assertFalse(blitz_copy_inherits_blitz())
        fizzled = resolve_star_athlete_trigger(
            target_ref="perm-1",
            target_type_line="Artifact — Sol Ring",
            target_controller="p2",
            target_is_legal=False,
            controller_sacrifices=False,
        )
        self.assertFalse(fizzled.resolved)
        self.assertIsNone(fizzled.sacrificed_ref)
        self.assertEqual(0, fizzled.damage_amount)
        sac = resolve_star_athlete_trigger(
            target_ref="perm-1",
            target_type_line="Artifact — Sol Ring",
            target_controller="p2",
            controller_sacrifices=True,
        )
        self.assertEqual("perm-1", sac.sacrificed_ref)
        self.assertEqual(0, sac.damage_amount)
        dmg = resolve_star_athlete_trigger(
            target_ref="perm-1",
            target_type_line="Artifact — Sol Ring",
            target_controller="p2",
            controller_sacrifices=False,
        )
        self.assertEqual("p2", dmg.damage_target_player)
        self.assertEqual(5, dmg.damage_amount)
        with self.assertRaises(P2SA57Error):
            resolve_star_athlete_trigger(
                target_ref="land-1",
                target_type_line="Basic Land — Mountain",
                target_controller="p2",
            )


if __name__ == "__main__":
    unittest.main()
