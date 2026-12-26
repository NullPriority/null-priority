"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-69``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.controller_top_exile_activation import (
    LATEST_EXILE_CAPABILITY, LATEST_EXILE_REQUIRED, LATEST_EXILE_TEMPLATE, latest_exile_effect,
)
from quorune.rules.p2_sa_69 import (
    CAP_NULLIFIER_PROCESS,
    CAP_REDEEMER_SCIONS,
    CAP_TWINS_ATTACK,
    CAP_TWINS_BLOODTHIRST,
    CAP_ULALEK_COPY,
    CAP_WONDERSCAPE_BOUNCE_LOOT,
    ELDRAZI_SCION_ABILITY_TEXT,
    apply_twins_of_discord_bloodthirst_layer,
    count_vile_redeemer_deaths,
    effective_creature_mana_value,
    land_has_nonbasic_land_type,
    resolve_twins_of_discord_attack_trigger,
    resolve_ulalek_copy_stack,
    resolve_ulamogs_nullifier_etb,
    resolve_vile_redeemer_cast_trigger,
    resolve_wonderscape_sage_activation,
    ulalek_should_trigger,
)
from common import resolve_pinned_card_db
from capability_registry_support import registry_with_fragment_caps_from_path

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_69_capabilities.json")
PROFILE = "commander_review"


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = read_capability_registry_document(Path("quorune/rules/capability-registry.json"))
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
        cls.reg = registry_with_fragment_caps_from_path(cls.base_reg, read_capability_registry_document(Path("quorune/rules/capability-registry.json")), FRAGMENT_PATH)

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
        ir = self._compile("Unstable Amulet", self.base_reg)
        face = ir.faces[0]
        self.assertEqual(ir.status, "exact")
        self.assertEqual(face.nodes[0].template_id, "place-fixed-player-counter-controller-v1")
        self.assertEqual(face.nodes[1].template_id, "fixed-typed-effect-spell-cast-trigger-v1")
        activation = face.nodes[2]
        self.assertTrue(activation.exact and activation.lowerable)
        self.assertEqual((LATEST_EXILE_TEMPLATE, "activate", "battlefield"),
                         (activation.template_id, activation.event, activation.active_zone))
        self.assertEqual((latest_exile_effect(),), activation.effects)
        self.assertEqual(2, activation.cost["energy_payment"])
        self.assertTrue(activation.cost["tap_source"])
        self.assertLessEqual(set(LATEST_EXILE_REQUIRED), set(activation.capability_dependencies))
        blocked = self._compile("Unstable Amulet", _registry_without(self.base_reg, LATEST_EXILE_CAPABILITY))
        self.assertTrue(all(n.exact for n in blocked.faces[0].nodes[:2]))
        self.assertFalse(blocked.faces[0].nodes[2].exact)
        self.assertIn(f"capability:missing:{LATEST_EXILE_CAPABILITY}",
                      {b for residual in blocked.material_residuals for b in residual.blockers})

    def test_p2_wire_sa_69_amulet_rulings(self) -> None:
        from quorune.compiler.p2_face_registry import discover_p2_face_handlers
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup("Unstable Amulet", fuzzy=False)
        self.assertFalse(any(card.name in handler.face_names for handler in discover_p2_face_handlers(refresh=True)))
        self.assertEqual(3, len(self.db.rulings(card)))
        report, registry = register_card(self.db, self.base_reg, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = {p.ability_id: p for p in registry.programs_for_oracle(card.oracle_id)}
        self.assertEqual({"trigger:front:n1", "trigger:front:n2", "ability:ab3"}, set(programs))
        self.assertIn({"field": "from", "op": "ne", "value": "hand"},
                      programs["trigger:front:n2"].event_condition["all"])
        self.assertEqual([latest_exile_effect()], list(programs["ability:ab3"].effects))
        self.assertNotIn("without_mana_cost", programs["ability:ab3"].effects[0])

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
