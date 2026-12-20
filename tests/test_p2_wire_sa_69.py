"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-69``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_69 import (
    CAP_AMULET_EXILE_PLAY,
    CAP_NULLIFIER_PROCESS,
    CAP_REDEEMER_SCIONS,
    CAP_TWINS_ATTACK,
    CAP_TWINS_BLOODTHIRST,
    CAP_ULALEK_COPY,
    CAP_WONDERSCAPE_BOUNCE_LOOT,
    ELDRAZI_SCION_ABILITY_TEXT,
    apply_twins_of_discord_bloodthirst_layer,
    can_play_unstable_amulet_exiled_card,
    count_vile_redeemer_deaths,
    effective_creature_mana_value,
    land_has_nonbasic_land_type,
    resolve_twins_of_discord_attack_trigger,
    resolve_ulalek_copy_stack,
    resolve_ulamogs_nullifier_etb,
    resolve_unstable_amulet_activation,
    resolve_vile_redeemer_cast_trigger,
    resolve_wonderscape_sage_activation,
    ulalek_should_trigger,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_69_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted")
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
    else:
        raw["capabilities"] = [entry for entry in caps if entry["id"] not in removed]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2WireSa69Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, reg: CapabilityRegistry | None = None):
        card = self.db.lookup(name)
        return compile_oracle_card(
            card,
            capability_registry=self.reg if reg is None else reg,
            capability_profile=PROFILE,
        )

    def test_p2_wire_sa_69_twins_exact_and_fail_closed(self) -> None:
        ir = self._compile("Twins of Discord")
        face = ir.faces[0]
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(face.nodes), 2)
        self.assertTrue(all(n.exact and not n.lowerable for n in face.nodes))
        self.assertEqual(face.residuals, ())
        self.assertEqual(
            generated_programs(
                self.db,
                self.db.lookup("Twins of Discord"),
                capability_registry=self.reg,
                capability_profile=PROFILE,
            ),
            [],
        )

        missing_reg = _registry_without(self.reg, CAP_TWINS_ATTACK)
        blocked_ir = self._compile("Twins of Discord", missing_reg)
        self.assertIn(
            f"capability:missing:{CAP_TWINS_ATTACK}",
            blocked_ir.faces[0].residuals[0].blockers,
        )

        none_ir = compile_oracle_card(
            self.db.lookup("Twins of Discord"),
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertIn(
            f"capability:{CAP_TWINS_ATTACK}",
            none_ir.faces[0].residuals[0].blockers,
        )
        self.assertIn(
            f"capability:{CAP_TWINS_BLOODTHIRST}",
            none_ir.faces[0].residuals[1].blockers,
        )

    def test_p2_wire_sa_69_twins_rulings(self) -> None:
        self.assertEqual(effective_creature_mana_value(5, is_token_noncopy=True), 0)
        self.assertEqual(effective_creature_mana_value(5, is_face_down=True), 0)
        self.assertEqual(effective_creature_mana_value(2, has_x_in_cost=True), 2)
        res = resolve_twins_of_discord_attack_trigger(
            "even",
            [
                {"object_id": "tok", "mana_value": 0, "is_token_noncopy": True},
                {"object_id": "fd", "mana_value": 3, "is_face_down": True},
                {"object_id": "three", "mana_value": 3},
            ],
        )
        self.assertEqual(res["cant_block_ids"], ("tok", "fd"))

        bt = apply_twins_of_discord_bloodthirst_layer(
            "twins",
            "p1",
            {"object_id": "eldrazi", "controller": "p1", "colors": (), "is_creature": True},
            opponent_dealt_damage_this_turn=True,
            existing_bloodthirst=1,
        )
        self.assertEqual(bt["total_bloodthirst"], 3)
        self.assertEqual(bt["plus_one_counters_on_entry"], 3)
        self_bt = apply_twins_of_discord_bloodthirst_layer(
            "twins",
            "p1",
            {"object_id": "twins", "controller": "p1", "colors": (), "is_creature": True},
            opponent_dealt_damage_this_turn=True,
        )
        self.assertEqual(self_bt["granted_bloodthirst"], 0)

    def test_p2_wire_sa_69_ulalek_exact_and_fail_closed(self) -> None:
        ir = self._compile("Ulalek, Fused Atrocity")
        face = ir.faces[0]
        self.assertEqual(ir.status, "exact")
        self.assertEqual(face.nodes[0].template_id, "devoid-colorless-characteristic-definition-v1")
        self.assertTrue(face.nodes[0].lowerable)
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertEqual(face.residuals, ())

        blocked = self._compile("Ulalek, Fused Atrocity", _registry_without(self.reg, CAP_ULALEK_COPY))
        self.assertIn(
            f"capability:missing:{CAP_ULALEK_COPY}",
            blocked.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_69_ulalek_rulings(self) -> None:
        self.assertFalse(ulalek_should_trigger(False, {"object_id": "s1", "controller": "p1", "subtypes": ("Eldrazi",)}, "p1", "ulalek"))
        self.assertFalse(ulalek_should_trigger(True, {"object_id": "ulalek", "controller": "p1", "subtypes": ("Eldrazi",)}, "p1", "ulalek"))
        self.assertTrue(ulalek_should_trigger(True, {"object_id": "s1", "controller": "p1", "subtypes": ("Eldrazi",)}, "p1", "ulalek"))
        copied = resolve_ulalek_copy_stack(
            "p1",
            [
                {"object_id": "spell1", "controller": "p1", "kind": "spell"},
                {"object_id": "ulalek_trig", "controller": "p1", "kind": "triggered_ability"},
                {"object_id": "mana_ab", "controller": "p1", "kind": "activated_ability", "is_mana_ability": True},
                {"object_id": "other_ab", "controller": "p1", "kind": "activated_ability"},
                {"object_id": "opp_spell", "controller": "p2", "kind": "spell"},
            ],
            ulalek_trigger_id="ulalek_trig",
            pay_cc=True,
        )
        self.assertEqual([c["copy_of"] for c in copied["spell_copies"]], ["spell1"])
        self.assertFalse(copied["spell_copies"][0]["was_cast"])
        self.assertFalse(copied["spell_copies"][0]["token_counts_as_created"])
        self.assertEqual([c["copy_of"] for c in copied["ability_copies"]], ["other_ab"])

    def test_p2_wire_sa_69_nullifier_exact_and_fail_closed(self) -> None:
        ir = self._compile("Ulamog's Nullifier")
        face = ir.faces[0]
        self.assertEqual(ir.status, "exact")
        self.assertEqual(face.nodes[0].template_id, "devoid-colorless-characteristic-definition-v1")
        self.assertEqual(face.nodes[1].template_id, "printed-flash-cast-permission-v1")
        self.assertEqual(face.nodes[2].template_id, "printed-keyword-list-v1")
        self.assertTrue(face.nodes[3].exact)
        self.assertFalse(face.nodes[3].lowerable)

        blocked = self._compile("Ulamog's Nullifier", _registry_without(self.reg, CAP_NULLIFIER_PROCESS))
        self.assertIn(
            f"capability:missing:{CAP_NULLIFIER_PROCESS}",
            blocked.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_69_nullifier_rulings(self) -> None:
        res = resolve_ulamogs_nullifier_etb(
            "p1",
            [
                {"object_id": "e1", "owner": "p2", "zone": "exile"},
                {"object_id": "e2", "owner": "p3", "zone": "exile"},
            ],
            target_spell_id="sp1",
            accept_cost=True,
            graveyard_to_exile_replacement=True,
        )
        self.assertEqual(res["processed_ids"], ("e1", "e2"))
        self.assertEqual(res["countered_spell_id"], "sp1")
        self.assertTrue(res["stayed_in_exile_as_new_object"])

    def test_p2_wire_sa_69_amulet_exact_and_fail_closed(self) -> None:
        ir = self._compile("Unstable Amulet")
        face = ir.faces[0]
        self.assertEqual(ir.status, "exact")
        self.assertEqual(face.nodes[0].template_id, "place-fixed-player-counter-controller-v1")
        self.assertEqual(face.nodes[1].template_id, "fixed-typed-effect-spell-cast-trigger-v1")
        self.assertTrue(face.nodes[2].exact)
        self.assertFalse(face.nodes[2].lowerable)

        blocked = self._compile("Unstable Amulet", _registry_without(self.reg, CAP_AMULET_EXILE_PLAY))
        self.assertIn(
            f"capability:missing:{CAP_AMULET_EXILE_PLAY}",
            blocked.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_69_amulet_rulings(self) -> None:
        res = resolve_unstable_amulet_activation(
            "p1",
            3,
            "c_new",
            previous_exiled_card_id="c_old",
        )
        self.assertEqual(res["energy_remaining"], 1)
        self.assertEqual(res["revoked_play_card_id"], "c_old")
        self.assertTrue(res["persists_after_source_leaves"])
        self.assertTrue(can_play_unstable_amulet_exiled_card("c_new", "c_new", is_still_exiled=True))
        self.assertFalse(can_play_unstable_amulet_exiled_card("c_old", "c_new", is_still_exiled=True))

    def test_p2_wire_sa_69_redeemer_exact_and_fail_closed(self) -> None:
        ir = self._compile("Vile Redeemer")
        face = ir.faces[0]
        self.assertEqual(ir.status, "exact")
        self.assertEqual(face.nodes[0].template_id, "devoid-colorless-characteristic-definition-v1")
        self.assertEqual(face.nodes[1].template_id, "printed-flash-cast-permission-v1")
        self.assertTrue(face.nodes[2].exact)
        self.assertFalse(face.nodes[2].lowerable)

        blocked = self._compile("Vile Redeemer", _registry_without(self.reg, CAP_REDEEMER_SCIONS))
        self.assertIn(
            f"capability:missing:{CAP_REDEEMER_SCIONS}",
            blocked.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_69_redeemer_rulings(self) -> None:
        events = [
            {"controller_at_death": "p1", "is_creature": True, "is_token": False, "went_to_graveyard": True},
            {"controller_at_death": "p1", "is_creature": True, "is_token": True, "went_to_graveyard": True},
            {"controller_at_death": "p1", "is_creature": True, "is_token": False, "went_to_graveyard": False},
        ]
        self.assertEqual(count_vile_redeemer_deaths("p1", events), 1)
        res = resolve_vile_redeemer_cast_trigger("p1", events, pay_c=True)
        self.assertEqual(len(res["tokens"]), 1)
        self.assertEqual(res["tokens"][0].activated_ability_text, ELDRAZI_SCION_ABILITY_TEXT)

    def test_p2_wire_sa_69_wonderscape_exact_and_fail_closed(self) -> None:
        ir = self._compile("Wonderscape Sage")
        face = ir.faces[0]
        self.assertEqual(ir.status, "exact")
        self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(face.nodes[1].exact)
        self.assertFalse(face.nodes[1].lowerable)

        blocked = self._compile("Wonderscape Sage", _registry_without(self.reg, CAP_WONDERSCAPE_BOUNCE_LOOT))
        self.assertIn(
            f"capability:missing:{CAP_WONDERSCAPE_BOUNCE_LOOT}",
            blocked.faces[0].residuals[0].blockers,
        )

    def test_p2_wire_sa_69_wonderscape_rulings(self) -> None:
        self.assertFalse(land_has_nonbasic_land_type(("Forest",)))
        self.assertTrue(land_has_nonbasic_land_type(("Forest", "Cave")))
        basic_res = resolve_wonderscape_sage_activation(
            "p1",
            {"object_id": "l1", "controller": "p1", "last_known_land_subtypes": ("Island",)},
        )
        self.assertEqual(basic_res["discard_count"], 1)
        nonbasic_res = resolve_wonderscape_sage_activation(
            "p1",
            {"object_id": "l2", "controller": "p1", "last_known_land_subtypes": ("Urza's", "Cave")},
        )
        self.assertEqual(nonbasic_res["discard_count"], 0)


if __name__ == "__main__":
    unittest.main()
