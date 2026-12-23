"""Compiler-wiring and Scryfall-ruling tests for ``quorune.compiler.p2_wire_b24_spell_util``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import random
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b24_spell_util to p2_wire_specs/sb_1.json.
from types import SimpleNamespace as _SimpleNamespace

FRESH_MEAT_NAME = "Fresh Meat"
ILLUSIONISTS_GAMBIT_NAME = "Illusionist's Gambit"
UNEXPECTEDLY_ABSENT_NAME = "Unexpectedly Absent"
AETHERSPOUTS_NAME = "Aetherspouts"
ANIMISTS_AWAKENING_NAME = "Animist's Awakening"
APEX_OF_POWER_NAME = "Apex of Power"
AVACYNS_JUDGMENT_NAME = "Avacyn's Judgment"
BATHE_IN_LIGHT_NAME = "Bathe in Light"
BENEVOLENT_OFFERING_NAME = "Benevolent Offering"
FRESH_MEAT_CAPABILITY = "spell.token.graveyard_creatures_died_this_turn"
ILLUSIONISTS_GAMBIT_CAPABILITY = "spell.combat.gambit_extra_combat_forced_redirect"
UNEXPECTEDLY_ABSENT_CAPABILITY = "spell.library.tuck_nonland_beneath_top_x"
AETHERSPOUTS_CAPABILITY = "spell.library.attackers_owner_top_or_bottom"
ANIMISTS_AWAKENING_CAPABILITY = "spell.library.reveal_x_lands_spell_mastery_untap"
APEX_OF_POWER_CAPABILITY = "spell.exile.impulse_seven_hand_ten_mana"
AVACYNS_JUDGMENT_CAPABILITY = "spell.damage.madness_x_divided_damage"
BATHE_IN_LIGHT_CAPABILITY = "spell.protection.radiance_shared_color_eot"
BENEVOLENT_OFFERING_CAPABILITY = "spell.token_life.offering_dual_opponent_choice"
_SB1_B24_HANDLERS = {
    h["face_name"]: h
    for h in json.loads(
        (Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sb_1.json").read_text(encoding="utf-8")
    )["handlers"]
    if h.get("source") == "p2_wire_b24_spell_util"
}
CARD_SPECS_BY_NAME = {
    name: _SimpleNamespace(
        face_name=name,
        capability_id=h["nodes"][0]["capability_deps"][0],
        required_capabilities=h["nodes"][0]["capability_deps"],
        nodes=tuple(
            _SimpleNamespace(template_id=n["template_id"])
            for n in h["nodes"]
        ),
    )
    for name, h in _SB1_B24_HANDLERS.items()
}
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.p2_b24_spell_util import (
    FAMILY_CARDS,
    aetherspouts_public_view,
    can_cast_illusionists_gambit,
    can_gambit_creature_attack,
    cast_from_apex_window,
    gambit_attack_required,
    madness_discard_to_exile,
    resolve_aetherspouts,
    resolve_animists_awakening,
    resolve_apex_of_power,
    resolve_avacyns_judgment,
    resolve_bathe_in_light,
    resolve_benevolent_offering,
    resolve_fresh_meat,
    resolve_illusionists_gambit,
    resolve_unexpectedly_absent,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
PROFILE = "commander_review"

_ALL_CAPS = (
    FRESH_MEAT_CAPABILITY,
    ILLUSIONISTS_GAMBIT_CAPABILITY,
    UNEXPECTEDLY_ABSENT_CAPABILITY,
    AETHERSPOUTS_CAPABILITY,
    ANIMISTS_AWAKENING_CAPABILITY,
    APEX_OF_POWER_CAPABILITY,
    AVACYNS_JUDGMENT_CAPABILITY,
    BATHE_IN_LIGHT_CAPABILITY,
    BENEVOLENT_OFFERING_CAPABILITY,
)


def _overlay_entry(cap_id: str) -> dict[str, object]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": [PROFILE],
        "dependencies": [],
        "official_rules": ["608.2"],
        "implementation_components": ["quorune.rules.p2_b24_spell_util"],
        "required_evidence": ["positive", "negative", "replay"],
        "positive_tests": ["test_p2_wire_b24_spell_util_all_cards_exact_with_caps"],
        "negative_tests": ["test_p2_wire_b24_spell_util_fail_closed_without_cap_or_none"],
        "interaction_tests": [],
        "multiplayer_tests": [],
        "privacy_tests": [],
        "replay_tests": ["test_p2_wire_b24_spell_util_generated_programs_safe"],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Test overlay registry.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Test overlay registry.",
        "applicability": {
            "summary": f"Overlay entry for {cap_id}.",
            "inputs": ["card"],
            "outputs": ["ir"],
            "exclusions": [],
        },
        "blockers": [],
    }


def _make_registry(tmpdir: Path, *, exclude: str | None = None) -> CapabilityRegistry:
    base = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
    by_id = {entry["id"]: entry for entry in base["capabilities"]}
    for cap_id in _ALL_CAPS:
        if cap_id == exclude:
            continue
        entry = _overlay_entry(cap_id)
        if cap_id in by_id:
            by_id[cap_id] = entry
        else:
            base["capabilities"].append(entry)
            by_id[cap_id] = entry
    if exclude is not None:
        base["capabilities"] = [c for c in base["capabilities"] if c["id"] != exclude]
    tag = "all" if exclude is None else exclude.replace(".", "_")
    registry = CapabilityRegistry(base)
    default_fp = load_default_capability_registry().evidence_fingerprint
    if default_fp is not None:
        registry.mark_evidence_verified(default_fp)
    return registry


class P2WireB24SpellUtilTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._tmp_path = Path(cls._tmpdir.name)
        cls.db = CardDatabase(PINNED_DB)
        cls.reg_with_caps = _make_registry(cls._tmp_path)

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def test_p2_wire_b24_spell_util_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source == "p2_wire_b24_spell_util" for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b24_spell_util_all_cards_exact_with_caps(self) -> None:
        for name in FAMILY_CARDS:
            spec = CARD_SPECS_BY_NAME[name]
            record = self.db.lookup(name)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            self.assertEqual(ir.status, "exact", f"{name} should compile exact")
            self.assertEqual(ir.material_residuals, (), f"{name} should have no material residuals")
            face = ir.faces[0]
            self.assertTrue(face.exact)
            self.assertEqual(len(face.nodes), len(spec.nodes))
            for node, node_spec in zip(face.nodes, spec.nodes):
                self.assertTrue(node.exact)
                self.assertFalse(node.lowerable)
                self.assertEqual(node.template_id, node_spec.template_id)
                self.assertEqual(node.capability_dependencies, tuple(sorted(spec.required_capabilities)))
                self.assertEqual(node.residual_ids, ())

    def test_p2_wire_b24_spell_util_fail_closed_without_cap_or_none(self) -> None:
        for name in FAMILY_CARDS:
            spec = CARD_SPECS_BY_NAME[name]
            record = self.db.lookup(name)
            reg_without = _make_registry(self._tmp_path, exclude=spec.capability_id)
            ir_missing = compile_oracle_card(
                record,
                capability_registry=reg_without,
                capability_profile=PROFILE,
            )
            self.assertNotEqual(ir_missing.status, "exact", f"{name} must fail closed without {spec.capability_id}")
            self.assertTrue(ir_missing.material_residuals)
            ir_none = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile=PROFILE,
            )
            self.assertNotEqual(ir_none.status, "exact", f"{name} must fail closed with registry=None")
            self.assertTrue(ir_none.material_residuals)

    def test_p2_wire_b24_spell_util_generated_programs_safe(self) -> None:
        for name in FAMILY_CARDS:
            record = self.db.lookup(name)
            programs = generated_programs(
                self.db,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile=PROFILE,
            )
            self.assertIsInstance(programs, list)
            for prog in programs:
                self.assertEqual(prog.oracle_id, record.oracle_id)
                self.assertTrue(prog.key)

    def test_p2_wire_b24_spell_util_fresh_meat_and_gambit_rulings(self) -> None:
        res = resolve_fresh_meat(
            "fm1",
            "A",
            [
                {"is_creature": True, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "A"},
                {"is_creature": True, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "A", "token": True},
                {"is_creature": True, "from_zone": "hand", "to_zone": "graveyard", "owner": "A"},
                {"is_creature": False, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "A"},
                {"is_creature": True, "from_zone": "battlefield", "to_zone": "graveyard", "owner": "B"},
            ],
        )
        self.assertEqual(res["quantity"], 2)
        self.assertEqual(can_cast_illusionists_gambit(step="declare_blockers", active_seat="B", caster_seat="A"), (True, None))
        self.assertFalse(can_cast_illusionists_gambit(step="declare_attackers", active_seat="B", caster_seat="A")[0])
        updated, directive = resolve_illusionists_gambit(
            "ig1",
            [
                {"id": "c1", "attacking": True, "tapped": True},
                {"id": "c2", "attacking": False, "tapped": False},
            ],
            "A",
        )
        self.assertFalse(updated[0]["attacking"])
        self.assertFalse(updated[0]["tapped"])
        self.assertFalse(can_gambit_creature_attack(directive, "c1", defender_seat="A"))
        self.assertTrue(can_gambit_creature_attack(directive, "c2", defender_seat="A"))
        self.assertFalse(gambit_attack_required(directive, "c1", has_attack_cost=True))
        self.assertFalse(gambit_attack_required(directive, "c1", has_summoning_sickness=True))
        self.assertTrue(gambit_attack_required(directive, "c1", has_summoning_sickness=True, has_haste=True))

    def test_p2_wire_b24_spell_util_library_and_exile_rulings(self) -> None:
        libs = {"B": [{"id": "l0"}, {"id": "l1"}]}
        perm = {"id": "p1", "owner": "B", "controller": "B", "is_land": False}
        libs_zero, idx_zero, status_zero = resolve_unexpectedly_absent(perm, libs, x_value=0, caster_seat="A")
        self.assertEqual((idx_zero, status_zero), (0, "tucked"))
        self.assertEqual(libs_zero["B"][0]["id"], "p1")
        libs_deep, idx_deep, _ = resolve_unexpectedly_absent(perm, libs, x_value=9, caster_seat="A")
        self.assertEqual(idx_deep, 2)
        self.assertEqual(libs_deep["B"][-1]["id"], "p1")

        out_libs, spouts_res = resolve_aetherspouts(
            "as1",
            ("A", "B"),
            "B",
            [
                {"id": "a1", "owner": "B", "attacking": True},
                {"id": "a2", "owner": "B", "attacking": True},
            ],
            {"A": (), "B": ({"id": "mid"},)},
            lambda owner, owned: [("a2", "top"), ("a1", "top")],
        )
        self.assertEqual([c["id"] for c in out_libs["B"]], ["a2", "a1", "mid"])
        view_a = aetherspouts_public_view(spouts_res, "A")
        self.assertNotIn("order_index", view_a["entries"][0])
        view_b = aetherspouts_public_view(spouts_res, "B")
        self.assertEqual(view_b["entries"][0]["order_index"], 0)

        aa = resolve_animists_awakening(
            "aa1",
            [
                {"id": "land1", "types": ["Land"]},
                {"id": "spell1", "types": ["Instant"]},
            ],
            [
                {"id": "self", "types": ["Sorcery"]},
                {"id": "g1", "types": ["Instant"]},
            ],
            x_value=5,
            stack_card_id="self",
            rng=random.Random(1),
        )
        self.assertFalse(aa.spell_mastery)
        self.assertTrue(aa.lands_entered[0]["tapped"])
        self.assertFalse(aa.is_shuffle_event)

        rem, win = resolve_apex_of_power(
            "ap1",
            "A",
            [{"id": f"c{i}"} for i in range(8)],
            cast_from_hand=False,
        )
        self.assertEqual((len(rem), len(win.exiled_cards), win.mana_added, win.mana_color), (1, 7, 0, None))
        self.assertFalse(cast_from_apex_window(win, "c0", is_land=True)[1])
        win2, ok, _ = cast_from_apex_window(win, "c0", timing_ok=True)
        self.assertTrue(ok)
        self.assertFalse(cast_from_apex_window(win2, "c0", timing_ok=True)[1])

    def test_p2_wire_b24_spell_util_damage_radiance_offering_rulings(self) -> None:
        dmg = resolve_avacyns_judgment(
            "aj1",
            ("t1", "t2"),
            {"t1": 2, "t2": 1},
            madness_paid=True,
            x_value=3,
            legal_target_ids=("t1",),
        )
        self.assertEqual(dmg["damage_dealt"], {"t1": 2})
        self.assertTrue(madness_discard_to_exile("aj1", "A", cast_via_madness=True)["ignores_card_type_timing"])

        creatures, status, affected = resolve_bathe_in_light(
            "bl1",
            "c1",
            {
                "c1": {"colors": []},
                "c2": {"colors": []},
                "c3": {"colors": ["W"]},
            },
            "R",
            legal_target_ids=("c1", "c2", "c3"),
        )
        self.assertEqual(status, "resolved")
        self.assertEqual(affected, ("c1",))
        self.assertEqual(creatures["c1"]["granted_abilities_eot"], ["protection_from_R"])

        offer = resolve_benevolent_offering(
            "bo1",
            "A",
            ("A", "B", "C"),
            {"A": 1, "B": 0, "C": 2},
            token_opponent="B",
            life_opponent="B",
        )
        self.assertEqual(offer["targeted_players"], ())
        self.assertEqual(offer["life_gained"], {"A": 8, "B": 6})


if __name__ == "__main__":
    unittest.main()
