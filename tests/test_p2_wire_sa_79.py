"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-79``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_79 import (
    CAP_EDE_LONESOME_EYEBOT,
    CAP_ENDURANCE_BOBBLEHEAD,
    CAP_EXPERT_LEVEL_SAFE,
    CAP_GARY_CLONE,
    CAP_GLOWING_ONE,
    CAP_GUNNER_CONSCRIPT,
    ede_my_love_should_trigger,
    resolve_ede_my_love_trigger,
    resolve_ede_sacrifice_draw,
    resolve_endurance_bobblehead_activation,
    resolve_expert_level_safe_activation,
    resolve_expert_level_safe_etb,
    resolve_gary_clone_attack_triggers,
    resolve_glowing_one_combat_damage,
    resolve_glowing_one_mill_triggers,
    resolve_gunner_conscript_dies_enchanted,
    resolve_gunner_conscript_dies_equipped,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_79_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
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
        entry["dependencies"] = [dep for dep in entry.get("dependencies", ()) if dep not in removed]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2WireSa79Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.promoted_reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, registry: CapabilityRegistry):
        card = self.db.lookup(name)
        self.assertIsNotNone(card, f"missing card {name}")
        return compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)

    def _assert_fail_closed_and_exact(
        self,
        name: str,
        cap_id: str,
        *,
        exact_indices: tuple[int, ...],
        wired_indices: tuple[int, ...],
    ) -> None:
        card = self.db.lookup(name)
        ir_exact = compile_oracle_card(card, capability_registry=self.promoted_reg, capability_profile=PROFILE)
        self.assertEqual(len(ir_exact.faces), 1)
        face = ir_exact.faces[0]
        self.assertEqual(face.residuals, ())
        for idx in exact_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertTrue(face.nodes[idx].lowerable)
        for idx in wired_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertFalse(face.nodes[idx].lowerable)
            self.assertIn(cap_id, face.nodes[idx].capability_dependencies)
        self.assertIsInstance(
            generated_programs(
                self.db,
                card,
                capability_registry=self.promoted_reg,
                capability_profile=PROFILE,
            ),
            list,
        )

        reg_missing = _registry_without(self.base_reg, cap_id)
        ir_missing = self._compile(name, reg_missing)
        self.assertTrue(ir_missing.faces[0].residuals)
        blockers = {b for r in ir_missing.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{cap_id}", blockers)
        for idx in wired_indices:
            self.assertFalse(ir_missing.faces[0].nodes[idx].exact)
            self.assertFalse(ir_missing.faces[0].nodes[idx].lowerable)

        ir_none = compile_oracle_card(
            self.db.lookup(name),
            capability_registry=None,
            capability_profile=PROFILE,
        )
        none_blockers = {b for r in ir_none.faces[0].residuals for b in r.blockers}
        self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_79_ede_lonesome_eyebot_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "ED-E, Lonesome Eyebot",
            CAP_EDE_LONESOME_EYEBOT,
            exact_indices=(0,),
            wired_indices=(1, 2),
        )

    def test_p2_wire_sa_79_ede_lonesome_eyebot_rulings(self) -> None:
        self.assertFalse(ede_my_love_should_trigger(attacking_creature_count=2, quest_counters=2))
        self.assertTrue(ede_my_love_should_trigger(attacking_creature_count=3, quest_counters=2))
        # Intervening-if fails on resolution when attackers dropped to <= counters
        fizzled = resolve_ede_my_love_trigger(attacking_creature_count=1, quest_counters=2)
        self.assertFalse(fizzled["resolved"])
        self.assertEqual(fizzled["quest_counters_after"], 2)
        ok = resolve_ede_my_love_trigger(attacking_creature_count=3, quest_counters=2)
        self.assertTrue(ok["resolved"])
        self.assertEqual(ok["quest_counters_after"], 3)
        draw_res = resolve_ede_sacrifice_draw(
            quest_counters=2,
            library=[{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}],
        )
        self.assertEqual(draw_res["requested_draws"], 3)
        self.assertEqual(len(draw_res["drawn_cards"]), 3)
        self.assertEqual(len(draw_res["remaining_library"]), 1)

    def test_p2_wire_sa_79_endurance_bobblehead_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Endurance Bobblehead",
            CAP_ENDURANCE_BOBBLEHEAD,
            exact_indices=(0,),
            wired_indices=(1,),
        )

    def test_p2_wire_sa_79_endurance_bobblehead_rulings(self) -> None:
        creatures = [
            {"id": "c1", "controller": "p1", "types": ("creature",)},
            {"id": "c2", "controller": "p1", "types": ("creature",)},
            {"id": "opp", "controller": "p2", "types": ("creature",)},
        ]
        res = resolve_endurance_bobblehead_activation(
            controller="p1",
            bobbleheads_on_activation=2,
            target_ids=["c1", "c2"],
            creatures=creatures,
        )
        self.assertEqual(res["x_locked_at_activation"], 2)
        self.assertEqual(res["affected_ids"], ("c1", "c2"))
        self.assertTrue(all("indestructible" in m["granted_keywords"] for m in res["modifications"]))
        with self.assertRaises(ValueError):
            resolve_endurance_bobblehead_activation(
                controller="p1",
                bobbleheads_on_activation=1,
                target_ids=["c1", "c2"],
                creatures=creatures,
            )
        with self.assertRaises(ValueError):
            resolve_endurance_bobblehead_activation(
                controller="p1",
                bobbleheads_on_activation=2,
                target_ids=["c1"],
                creatures=creatures,
                is_main_phase_empty_stack=False,
            )

    def test_p2_wire_sa_79_expert_level_safe_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Expert-Level Safe",
            CAP_EXPERT_LEVEL_SAFE,
            exact_indices=(),
            wired_indices=(0, 1),
        )

    def test_p2_wire_sa_79_expert_level_safe_rulings(self) -> None:
        lib = [{"id": "c1", "owner": "p1"}, {"id": "c2", "owner": "p1"}, {"id": "c3", "owner": "p1"}]
        etb = resolve_expert_level_safe_etb(source_instance_id="safe-1", library=lib)
        self.assertEqual(etb["newly_exiled_count"], 2)
        self.assertTrue(all(c["face_down"] and c["hidden_from_all"] for c in etb["linked_exiled"]))
        miss = resolve_expert_level_safe_activation(
            source_instance_id="safe-1",
            controller_choice=1,
            opponent_choice=3,
            library=etb["remaining_library"],
            exiled_by_instance={"safe-1": etb["linked_exiled"]},
        )
        self.assertFalse(miss["matched"])
        self.assertFalse(miss["sacrificed"])
        self.assertEqual(len(miss["linked_exiled"]), 3)
        hit = resolve_expert_level_safe_activation(
            source_instance_id="safe-1",
            controller_choice=2,
            opponent_choice=2,
            library=miss["remaining_library"],
            exiled_by_instance={"safe-1": miss["linked_exiled"]},
        )
        self.assertTrue(hit["matched"])
        self.assertTrue(hit["sacrificed"])
        self.assertEqual(hit["returned_to_owners_hands"]["p1"], ("c1", "c2", "c3"))
        with self.assertRaises(ValueError):
            resolve_expert_level_safe_activation(
                source_instance_id="safe-1",
                controller_choice=4,
                opponent_choice=2,
                library=(),
                exiled_by_instance={},
            )

    def test_p2_wire_sa_79_gary_clone_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Gary Clone",
            CAP_GARY_CLONE,
            exact_indices=(0, 1),
            wired_indices=(2,),
        )

    def test_p2_wire_sa_79_gary_clone_rulings(self) -> None:
        perms = [
            {"id": "g1", "name": "Gary Clone", "controller": "p1", "types": ("creature",)},
            {"id": "g2", "name": "Gary Clone", "controller": "p1", "types": ("creature",)},
            {"id": "g3", "name": "Gary Clone", "controller": "p2", "types": ("creature",)},
            {"id": "b1", "name": "Grizzly Bears", "controller": "p1", "types": ("creature",)},
        ]
        res = resolve_gary_clone_attack_triggers(
            controller="p1",
            attacking_gary_clone_count=3,
            permanents=perms,
        )
        self.assertEqual(res["trigger_count"], 3)
        self.assertEqual(res["power_bonus_each"], 3)
        self.assertEqual(res["boosted_ids"], ("g1", "g2"))

    def test_p2_wire_sa_79_glowing_one_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Glowing One",
            CAP_GLOWING_ONE,
            exact_indices=(0,),
            wired_indices=(1, 2),
        )

    def test_p2_wire_sa_79_glowing_one_rulings(self) -> None:
        rad = resolve_glowing_one_combat_damage(
            damaged_player="p2",
            rad_counters_by_player={"p2": 1},
        )
        self.assertEqual(rad["rad_counters_by_player"]["p2"], 5)
        mill = resolve_glowing_one_mill_triggers(
            milled_cards=[
                {"id": "m1", "types": ("creature",)},
                {"id": "m2", "types": ("land",)},
                {"id": "m3", "types": ("instant",)},
                {"id": "m4", "types": ("artifact", "land")},
            ],
            controller_life=40,
        )
        self.assertEqual(mill["trigger_count"], 2)
        self.assertEqual(mill["controller_life_after"], 42)

    def test_p2_wire_sa_79_gunner_conscript_exact_and_fail_closed(self) -> None:
        self._assert_fail_closed_and_exact(
            "Gunner Conscript",
            CAP_GUNNER_CONSCRIPT,
            exact_indices=(0, 1),
            wired_indices=(2, 3),
        )

    def test_p2_wire_sa_79_gunner_conscript_rulings(self) -> None:
        no_ench = resolve_gunner_conscript_dies_enchanted(was_enchanted=False)
        self.assertFalse(no_ench["resolved"])
        ench = resolve_gunner_conscript_dies_enchanted(was_enchanted=True)
        self.assertTrue(ench["resolved"])
        self.assertEqual(ench["tokens_created"][0]["name"], "Junk")
        self.assertIn("Junk", ench["tokens_created"][0]["subtypes"])
        eq = resolve_gunner_conscript_dies_equipped(was_equipped=True)
        self.assertTrue(eq["resolved"])
        self.assertEqual(eq["tokens_created"][0]["name"], "Junk")


if __name__ == "__main__":
    unittest.main()
