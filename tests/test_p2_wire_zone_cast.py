"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for p2-zone-cast."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.rules.p2_zone_cast import P2_ZONE_CAST_CAPABILITIES

CAPABILITY_FLAMERUSH_COPY_ATTACK = "trigger.attack.copy_attacking_creature_exile_eoc"
CAPABILITY_PHTHISIS_DESTROY_PT_LOSS = (
    "spell.destroy.target_creature_controller_loses_power_plus_toughness"
)
CAPABILITY_TRANSPOSE_LOOT_WIZARD = (
    "spell.loot_lose_life.hand_cast_wizard_noncreature_ping_token"
)
CAPABILITY_METEOR_DAMAGE_EXILE_DESTROY = (
    "spell.damage.each_creature_exile_cast_destroy_opponent_artifact_or_land"
)

FLAMERUSH_RIDER_DEPS = (
    CAPABILITY_FLAMERUSH_COPY_ATTACK,
    *P2_ZONE_CAST_CAPABILITIES,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
PHTHISIS_DEPS = (
    CAPABILITY_PHTHISIS_DESTROY_PT_LOSS,
    *P2_ZONE_CAST_CAPABILITIES,
)
TRANSPOSE_DEPS = (
    CAPABILITY_TRANSPOSE_LOOT_WIZARD,
    *P2_ZONE_CAST_CAPABILITIES,
)
ULTIMATE_MAGIC_METEOR_DEPS = (
    CAPABILITY_METEOR_DAMAGE_EXILE_DESTROY,
    *P2_ZONE_CAST_CAPABILITIES,
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_zone_cast import (
    FLAMERUSH_RIDER_NAME,
    FLAMERUSH_TOKEN_CLEANUP,
    P2ZoneCastError,
    PHTHISIS_NAME,
    TRANSPOSE_NAME,
    ULTIMATE_MAGIC_METEOR_NAME,
    compute_phthisis_life_loss,
    flamerush_tokens_to_exile_at_end_of_combat,
    get_zone_cast_entry,
    plan_flamerush_attack_copy,
    resolve_phthisis,
    resolve_transpose,
    resolve_ultimate_magic_meteor,
    transpose_wizard_trigger_damage,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_zone_cast_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return json.loads(
        Path("quorune/rules/capability-registry.json").read_text(encoding="utf-8")
    )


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


class P2WireZoneCastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = _registry_with_fragment_caps(base)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _assert_card_exact_and_fail_closed(
        self,
        *,
        name: str,
        cap_id: str,
        deps: tuple[str, ...],
        expected_oracle_id: str,
        expected_lifecycle_key: str,
        allow_extra_catalog_ability_program: bool = False,
    ) -> None:
        rec = self.db.lookup(name, fuzzy=False)
        self.assertIsNotNone(rec, name)

        ir = compile_oracle_card(
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, f"{name} residuals={ir.material_residuals!r}")
        self.assertEqual((), ir.material_residuals)
        self.assertTrue(ir.faces[0].exact)
        self.assertEqual(2, len(ir.faces[0].nodes))

        # Node 0 is the newly wired card-specific ability.
        node0 = ir.faces[0].nodes[0]
        self.assertTrue(node0.exact)
        self.assertFalse(node0.lowerable)
        self.assertEqual(tuple(sorted(deps)), node0.capability_dependencies)
        self.assertEqual(PROFILE, node0.capability_profile)
        self.assertTrue(node0.capability_closure)

        # Node 1 is the untouched already-exact fixed-public-cast-lifecycle-v1 node.
        node1 = ir.faces[0].nodes[1]
        self.assertTrue(node1.exact)
        self.assertTrue(node1.lowerable)
        self.assertEqual("fixed-public-cast-lifecycle-v1", node1.template_id)

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        by_key = {prog.key: prog for prog in programs}
        self.assertIn(expected_lifecycle_key, by_key)
        prog = by_key[expected_lifecycle_key]
        self.assertEqual(expected_oracle_id, prog.oracle_id)
        self.assertTrue(prog.label)
        if allow_extra_catalog_ability_program:
            # Known locked-file follow-up: quorune/abilities.py still emits a phantom
            # activated-ability catalog entry by splitting on ':' in 'Ultimate Magic: Meteor'.
            extra = set(by_key) - {expected_lifecycle_key}
            self.assertEqual(
                {f"{expected_oracle_id}:catalog:front:ability:ab1"},
                extra,
            )
        else:
            self.assertEqual(1, len(programs))

        # Fail closed when capability is withdrawn.
        reg_without = _registry_without(self.base_registry, cap_id)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=reg_without,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_stripped))

        # Fail closed when no registry is supplied.
        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_zone_cast_flamerush_rider_exact_and_fail_closed(self) -> None:
        entry = get_zone_cast_entry(FLAMERUSH_RIDER_NAME)
        self._assert_card_exact_and_fail_closed(
            name=FLAMERUSH_RIDER_NAME,
            cap_id=CAPABILITY_FLAMERUSH_COPY_ATTACK,
            deps=FLAMERUSH_RIDER_DEPS,
            expected_oracle_id=entry.oracle_id,
            expected_lifecycle_key=f"{entry.oracle_id}:static:front:n2",
        )

    def test_p2_wire_zone_cast_phthisis_exact_and_fail_closed(self) -> None:
        entry = get_zone_cast_entry(PHTHISIS_NAME)
        self._assert_card_exact_and_fail_closed(
            name=PHTHISIS_NAME,
            cap_id=CAPABILITY_PHTHISIS_DESTROY_PT_LOSS,
            deps=PHTHISIS_DEPS,
            expected_oracle_id=entry.oracle_id,
            expected_lifecycle_key=f"{entry.oracle_id}:static:front:n2",
        )

    def test_p2_wire_zone_cast_transpose_exact_and_fail_closed(self) -> None:
        entry = get_zone_cast_entry(TRANSPOSE_NAME)
        self._assert_card_exact_and_fail_closed(
            name=TRANSPOSE_NAME,
            cap_id=CAPABILITY_TRANSPOSE_LOOT_WIZARD,
            deps=TRANSPOSE_DEPS,
            expected_oracle_id=entry.oracle_id,
            expected_lifecycle_key=f"{entry.oracle_id}:static:front:n2",
        )

    def test_p2_wire_zone_cast_ultimate_magic_meteor_exact_and_fail_closed(self) -> None:
        entry = get_zone_cast_entry(ULTIMATE_MAGIC_METEOR_NAME)
        self._assert_card_exact_and_fail_closed(
            name=ULTIMATE_MAGIC_METEOR_NAME,
            cap_id=CAPABILITY_METEOR_DAMAGE_EXILE_DESTROY,
            deps=ULTIMATE_MAGIC_METEOR_DEPS,
            expected_oracle_id=entry.oracle_id,
            expected_lifecycle_key=f"{entry.oracle_id}:static:front:n2",
            allow_extra_catalog_ability_program=True,
        )

    def test_p2_wire_zone_cast_flamerush_rider_rulings(self) -> None:
        entry = get_zone_cast_entry(FLAMERUSH_RIDER_NAME)
        rulings = _fetch_rulings(entry.oracle_id)
        self.assertEqual(12, len(rulings))

        spec = plan_flamerush_attack_copy(
            source_ref="fr1",
            source_logical_object_id="fr1@1",
            target_ref="bear1",
            target_logical_object_id="bear1@1",
            target_zone="battlefield",
            target_is_attacking=True,
            copiable_name="Grizzly Bears",
            copiable_type_line="Creature — Bear",
            copiable_colors=("G",),
            copiable_power="2",
            copiable_toughness="2",
            copiable_oracle_text="",
            defending_target="opp2",
            legal_defending_targets=("opp1", "opp2"),
        )
        self.assertTrue(spec.enters_as_creature)
        self.assertTrue(spec.tapped)
        self.assertTrue(spec.attacking)
        self.assertFalse(spec.triggers_attack_declared)
        self.assertFalse(spec.copied_dash_effects)
        self.assertEqual(FLAMERUSH_TOKEN_CLEANUP, spec.cleanup)
        self.assertEqual("opp2", spec.defending_target)

        # Animated noncreature copy is not a creature as it enters -> not attacking.
        noncreature = plan_flamerush_attack_copy(
            source_ref="fr1",
            source_logical_object_id="fr1@1",
            target_ref="land1",
            target_logical_object_id="land1@1",
            target_zone="battlefield",
            target_is_attacking=True,
            copiable_name="Mutavault",
            copiable_type_line="Land",
            copiable_colors=(),
            copiable_power=None,
            copiable_toughness=None,
            copiable_oracle_text="",
        )
        self.assertFalse(noncreature.enters_as_creature)
        self.assertFalse(noncreature.attacking)
        self.assertIsNone(noncreature.defending_target)

        # End-of-combat exile covers multiplied batch tokens, skips later copies.
        exiled = flamerush_tokens_to_exile_at_end_of_combat(
            ("tok1", "tok2", "gone"),
            battlefield_object_ids=("tok1", "tok2", "ext_copy"),
            external_copy_ids=("ext_copy",),
        )
        self.assertEqual(("tok1", "tok2"), exiled)

    def test_p2_wire_zone_cast_phthisis_rulings(self) -> None:
        entry = get_zone_cast_entry(PHTHISIS_NAME)
        rulings = _fetch_rulings(entry.oracle_id)
        self.assertEqual(15, len(rulings))

        self.assertEqual(2, compute_phthisis_life_loss(-1, 3))
        self.assertEqual(0, compute_phthisis_life_loss(-4, 3))

        fizzled = resolve_phthisis(
            target_ref="c1",
            target_legal=False,
            target_controller="B",
            power=5,
            toughness=5,
        )
        self.assertTrue(fizzled.fizzled)
        self.assertFalse(fizzled.destroyed)
        self.assertEqual(0, fizzled.life_loss)

        indestructible = resolve_phthisis(
            target_ref="c2",
            target_legal=True,
            target_controller="B",
            power=4,
            toughness=4,
            indestructible=True,
        )
        self.assertFalse(indestructible.fizzled)
        self.assertFalse(indestructible.destroyed)
        self.assertEqual(8, indestructible.life_loss)

    def test_p2_wire_zone_cast_transpose_rulings(self) -> None:
        entry = get_zone_cast_entry(TRANSPOSE_NAME)
        rulings = _fetch_rulings(entry.oracle_id)
        self.assertEqual(3, len(rulings))

        from_hand = resolve_transpose(controller="A", cast_origin="hand")
        self.assertTrue(from_hand.creates_wizard_token)
        self.assertTrue(from_hand.rebound_eligible)
        self.assertEqual("exile", from_hand.destination_after_resolution)

        from_exile = resolve_transpose(controller="A", cast_origin="exile")
        self.assertFalse(from_exile.creates_wizard_token)
        self.assertFalse(from_exile.rebound_eligible)
        self.assertEqual("graveyard", from_exile.destination_after_resolution)

        countered = resolve_transpose(controller="A", cast_origin="hand", countered=True)
        self.assertFalse(countered.creates_wizard_token)
        self.assertFalse(countered.rebound_eligible)
        self.assertEqual(0, countered.draw_count)
        self.assertEqual("graveyard", countered.destination_after_resolution)

        dmg = transpose_wizard_trigger_damage(
            token_controller="A",
            caster="A",
            spell_type_line="Instant",
            seats_in_order=("A", "B", "C", "D"),
            in_game_seats=("A", "B", "D"),
        )
        self.assertEqual((("B", 1), ("D", 1)), dmg)
        self.assertEqual(
            (),
            transpose_wizard_trigger_damage(
                token_controller="A",
                caster="A",
                spell_type_line="Creature — Goblin",
                seats_in_order=("A", "B"),
                in_game_seats=("A", "B"),
            ),
        )

    def test_p2_wire_zone_cast_ultimate_magic_meteor_rulings(self) -> None:
        entry = get_zone_cast_entry(ULTIMATE_MAGIC_METEOR_NAME)
        rulings = _fetch_rulings(entry.oracle_id)
        self.assertEqual(3, len(rulings))

        hand_cast = resolve_ultimate_magic_meteor(
            controller="A",
            cast_origin="hand",
            opponents_in_order=("B", "C"),
            in_game_seats=("A", "B", "C"),
            permanents=(),
        )
        self.assertEqual(7, hand_cast.damage_to_each_creature)
        self.assertFalse(hand_cast.exile_bonus_active)
        self.assertEqual((), hand_cast.chosen_destroy_targets)

        exile_cast = resolve_ultimate_magic_meteor(
            controller="A",
            cast_origin="exile",
            opponents_in_order=("B", "C"),
            in_game_seats=("A", "B", "C"),
            permanents=(
                {"ref": "b_land", "controller": "B", "type_line": "Basic Land — Forest"},
                {"ref": "c_bear", "controller": "C", "type_line": "Creature — Bear"},
            ),
            choices_by_opponent={"B": "b_land"},
        )
        self.assertTrue(exile_cast.exile_bonus_active)
        self.assertEqual((("B", "b_land"),), exile_cast.chosen_destroy_targets)

        with self.assertRaises(P2ZoneCastError):
            resolve_ultimate_magic_meteor(
                controller="A",
                cast_origin="hand",
                opponents_in_order=("B",),
                in_game_seats=("A", "B"),
                permanents=({"ref": "b_land", "controller": "B", "type_line": "Land"},),
                choices_by_opponent={"B": "b_land"},
            )


if __name__ == "__main__":
    unittest.main()
