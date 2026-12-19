from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import (
    discover_p2_face_handlers,
    reset_p2_face_registry_cache,
)
# Constants migrated from retired quorune.compiler.p2_wire_b28_reanim_gy to p2_wire_specs/sb_1.json.
CAP_CAULDRON_OF_SOULS = "activation.grant_persist.any_number_target_creatures_eot"
CAP_DIABOLIC_SERVITUDE = "enchantment.linked_reanimate_dies_exile_bounce_ltb_exile"
CAP_DREDGE_THE_MIRE = "spell.reanimate.apnap_opponent_graveyard_choice_simultaneous"
CAP_EPOCHRASITE = "permanent.nonhand_entry_counters_and_death_suspend"
CAP_GENERAL_LEO_CRISTOPHE = "trigger.etb.reanimate_mv_le_3_then_counters_per_creature"
CAP_GRAVE_SIFTER = "trigger.etb.each_player_creature_type_return_from_graveyard"
CAP_HAVENGUL_LICH = "activation.graveyard_cast_creature_this_turn_delayed_copy_activated"
FACE_CAULDRON_OF_SOULS = "Cauldron of Souls"
FACE_DIABOLIC_SERVITUDE = "Diabolic Servitude"
FACE_DREDGE_THE_MIRE = "Dredge the Mire"
FACE_EPOCHRASITE = "Epochrasite"
FACE_GENERAL_LEO_CRISTOPHE = "General Leo Cristophe"
FACE_GRAVE_SIFTER = "Grave Sifter"
FACE_HAVENGUL_LICH = "Havengul Lich"
P2_FACE_HANDLERS = tuple(h for h in discover_p2_face_handlers() if h.source == "p2_wire_b28_reanim_gy")
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
from quorune.rules.p2_b28_reanim_gy import (
    card_mana_value,
    cast_via_havengul_lich,
    activate_havengul_lich,
    count_persist_triggers_on_death,
    detach_diabolic_servitude_link_on_zone_change,
    dredge_the_mire_choice_order,
    epochrasite_entry_plus_one_counters,
    order_persist_triggers_apnap,
    resolve_diabolic_servitude_etb,
    resolve_dredge_the_mire,
    resolve_epochrasite_suspend_cast_trigger,
    resolve_epochrasite_upkeep_trigger,
    resolve_general_leo_etb,
    resolve_grave_sifter_etb,
    resolve_havengul_lich_delayed_trigger,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)
PROFILE = "commander_review"

TARGET_SPECS: tuple[tuple[str, str, int], ...] = (
    # (face_name, capability_id, expected_generated_program_count)
    (FACE_CAULDRON_OF_SOULS, CAP_CAULDRON_OF_SOULS, 1),
    (FACE_DIABOLIC_SERVITUDE, CAP_DIABOLIC_SERVITUDE, 1),
    (FACE_DREDGE_THE_MIRE, CAP_DREDGE_THE_MIRE, 0),
    (FACE_EPOCHRASITE, CAP_EPOCHRASITE, 0),
    (FACE_GENERAL_LEO_CRISTOPHE, CAP_GENERAL_LEO_CRISTOPHE, 0),
    (FACE_GRAVE_SIFTER, CAP_GRAVE_SIFTER, 0),
    (FACE_HAVENGUL_LICH, CAP_HAVENGUL_LICH, 1),
)

_CAP_DEPS: dict[str, tuple[str, ...]] = {
    CAP_CAULDRON_OF_SOULS: ("counter.producer.persist", "trigger.placement.apnap"),
    CAP_DIABOLIC_SERVITUDE: (
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
        "zone.reanimate.fixed_target",
    ),
    CAP_DREDGE_THE_MIRE: ("trigger.placement.apnap", "zone.reanimate.each_graveyard_choice"),
    CAP_EPOCHRASITE: (
        "casting.lifecycle.fixed_zone_cast",
        "counter.placement.quantity_replacement",
        "stack.exile.resolving_spell_suspend",
        "trigger.event.normalized_zone_change",
    ),
    CAP_GENERAL_LEO_CRISTOPHE: (
        "target.revalidate_resolution",
        "trigger.event.normalized_zone_change",
        "zone.reanimate.fixed_target",
    ),
    CAP_GRAVE_SIFTER: (
        "choice.creature_type.own_graveyard_creature_return",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
    ),
    CAP_HAVENGUL_LICH: (
        "casting.permission.resolved_one_owned_graveyard_creature",
        "casting.permission.source_once_per_turn",
    ),
}

_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments"
    r"\P2_wire_b28_reanim_gy_capabilities.json"
)


def _registry_entry(cap_id: str, deps: tuple[str, ...]) -> dict:
    return {
        "applicability": {
            "exclusions": ["Cards not matched by exact P2 face handler"],
            "inputs": ["Verified oracle face IR and active capability registry"],
            "outputs": ["Capability-gated exact OracleNode with lowerable=False"],
            "summary": f"Wire P2 capability {cap_id} under strict fail-closed gating.",
        },
        "blockers": [],
        "dependencies": list(deps),
        "dependency_fail_closed_rationale": "Handler declares required_capabilities and fails closed when missing or untrusted.",
        "dependency_fail_closed_status": "passed",
        "id": cap_id,
        "implementation_components": ["quorune.compiler.p2_wire_b28_reanim_gy"],
        "implementation_mutation_rationale": "Removing the capability from the registry flips exact back to residual.",
        "implementation_mutation_status": "killed",
        "interaction_tests": ["test_p2_wire_b28_reanim_gy_diabolic_n0_and_angel_untouched"],
        "multiplayer_tests": ["test_p2_wire_b28_reanim_gy_dredge_and_grave_sifter_rulings"],
        "negative_tests": ["test_p2_wire_b28_reanim_gy_all_seven_cards_fail_closed_without_cap"],
        "official_rules": ["608.2b"],
        "positive_tests": ["test_p2_wire_b28_reanim_gy_all_seven_cards_compile_exact_with_caps"],
        "privacy_tests": ["test_p2_wire_b28_reanim_gy_dredge_and_grave_sifter_rulings"],
        "replay_tests": ["test_p2_wire_b28_reanim_gy_all_seven_cards_compile_exact_with_caps"],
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


def _load_temp_registry(
    tmp_dir: Path,
    *,
    filename: str,
    add_caps: tuple[str, ...] = (),
    remove_caps: tuple[str, ...] = (),
) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    remove_set = set(remove_caps)
    caps = [entry for entry in raw["capabilities"] if entry["id"] not in remove_set]
    existing_ids = {entry["id"] for entry in caps}
    for cap_id in add_caps:
        if cap_id in existing_ids:
            for entry in caps:
                if entry["id"] == cap_id:
                    entry["status"] = "trusted"
                    entry["blockers"] = []
        else:
            caps.append(_registry_entry(cap_id, _CAP_DEPS[cap_id]))
            existing_ids.add(cap_id)
    raw["capabilities"] = caps
    out = tmp_dir / filename
    out.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    reg = CapabilityRegistry.from_path(out)
    reg.mark_evidence_verified(reg.fingerprint)
    return reg


class P2WireB28ReanimGyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not Path(PINNED_DB).exists():
            raise unittest.SkipTest(f"Pinned DB not present: {PINNED_DB}")
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls._tmp = tempfile.TemporaryDirectory()
        cls._tmp_dir = Path(cls._tmp.name)
        cls.reg_with_caps = _load_temp_registry(
            cls._tmp_dir,
            filename="reg_with_caps.json",
            add_caps=tuple(_CAP_DEPS),
        )
        cls.reg_without_cap: dict[str, CapabilityRegistry] = {
            cap_id: _load_temp_registry(
                cls._tmp_dir,
                filename=f"reg_without_{idx}.json",
                remove_caps=(cap_id,),
            )
            for idx, cap_id in enumerate(_CAP_DEPS)
        }
        reset_p2_face_registry_cache()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_p2_wire_b28_reanim_gy_handlers_discovered_and_unique(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        discovered_faces = {name for h in handlers for name in h.face_names}
        expected_faces = {face_name for face_name, _, _ in TARGET_SPECS}
        self.assertTrue(expected_faces.issubset(discovered_faces))
        self.assertNotIn("Angel of Sanctions", discovered_faces)
        self.assertEqual(len(P2_FACE_HANDLERS), len(TARGET_SPECS))
        for handler in P2_FACE_HANDLERS:
            self.assertEqual(1, len(handler.required_capabilities))

    def test_p2_wire_b28_reanim_gy_all_seven_cards_compile_exact_with_caps(self) -> None:
        for face_name, cap_id, expected_programs in TARGET_SPECS:
            with self.subTest(card=face_name):
                rec = self.pinned_db.lookup(face_name)
                self.assertIsNotNone(rec)
                ir = compile_oracle_card(
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual("exact", ir.status)
                self.assertEqual((), ir.material_residuals)
                programs = generated_programs(
                    self.pinned_db,
                    rec,
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual(expected_programs, len(programs))
                for prog in programs:
                    self.assertEqual(rec.oracle_id, prog.oracle_id)
                    self.assertTrue(prog.key)

                wired = next(f for f in ir.faces if f.face_name == face_name)
                self.assertTrue(wired.exact)
                self.assertEqual((), wired.residuals)
                for node in wired.nodes:
                    if cap_id in node.capability_dependencies:
                        self.assertFalse(node.lowerable)
                        self.assertEqual(
                            tuple(sorted(node.capability_dependencies)),
                            node.capability_dependencies,
                        )
                        self.assertEqual(PROFILE, node.capability_profile)
                        self.assertIsNotNone(node.capability_fingerprint)

    def test_p2_wire_b28_reanim_gy_diabolic_n0_and_angel_untouched(self) -> None:
        angel_rec = self.pinned_db.lookup("Angel of Sanctions")
        self.assertIsNotNone(angel_rec)
        angel_ir = compile_oracle_card(
            angel_rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", angel_ir.status)
        self.assertEqual((), angel_ir.material_residuals)
        self.assertTrue(all(n.lowerable for n in angel_ir.faces[0].nodes))

        ds_rec = self.pinned_db.lookup(FACE_DIABOLIC_SERVITUDE)
        self.assertIsNotNone(ds_rec)
        ds_ir = compile_oracle_card(
            ds_rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        n0 = ds_ir.faces[0].nodes[0]
        self.assertTrue(n0.exact)
        self.assertTrue(n0.lowerable)
        self.assertEqual("reanimate-target-you-graveyard-permanent-v1", n0.template_id)

    def test_p2_wire_b28_reanim_gy_all_seven_cards_fail_closed_without_cap(self) -> None:
        for face_name, cap_id, _ in TARGET_SPECS:
            for label, reg in (
                ("missing_cap", self.reg_without_cap[cap_id]),
                ("no_registry", None),
            ):
                with self.subTest(card=face_name, mode=label):
                    rec = self.pinned_db.lookup(face_name)
                    self.assertIsNotNone(rec)
                    ir = compile_oracle_card(
                        rec,
                        capability_registry=reg,
                        capability_profile=PROFILE,
                    )
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)
                    wired = next(f for f in ir.faces if f.face_name == face_name)
                    self.assertFalse(wired.exact)
                    blockers = {b for r in wired.residuals for b in r.blockers}
                    self.assertTrue(
                        any(cap_id in b for b in blockers),
                        f"Expected blocker mentioning {cap_id!r}, got {blockers!r}",
                    )

    def test_p2_wire_b28_reanim_gy_cauldron_and_diabolic_rulings(self) -> None:
        # Cauldron of Souls (2013-06-07): LKI +1/+1 & -1/-1 blocks persist; APNAP ordering.
        self.assertEqual(0, count_persist_triggers_on_death({"counters": {"+1/+1": 1, "-1/-1": 1}}, persist_instances=1))
        self.assertEqual(2, count_persist_triggers_on_death({"counters": {"+1/+1": 1}}, persist_instances=2))
        ordered = order_persist_triggers_apnap(
            [{"controller": "A", "id": "a"}, {"controller": "B", "id": "b"}],
            seats=("A", "B"),
            active_seat="A",
        )
        self.assertEqual("B", ordered["resolution_order"][0]["controller"])

        # Diabolic Servitude (2004-10-04): bounced/exiled creature loses track.
        res = resolve_diabolic_servitude_etb(
            {"object_id": "ds1", "zone": "battlefield", "zone_change_counter": 1, "owner": "A"},
            {"object_id": "c1", "zone": "graveyard", "zone_change_counter": 2, "owner": "A", "type_line": "Creature"},
            controller_seat="A",
        )
        self.assertTrue(res["returned"])
        lost = detach_diabolic_servitude_link_on_zone_change(
            res["link"],
            object_id="c1",
            zcc=3,
            from_zone="battlefield",
            to_zone="hand",
        )
        self.assertTrue(lost["lost_track"])
        self.assertFalse(lost["link"]["active"])

    def test_p2_wire_b28_reanim_gy_dredge_and_grave_sifter_rulings(self) -> None:
        # Dredge the Mire (2020-04-17): sequential APNAP opponent choices, simultaneous entry.
        order = dredge_the_mire_choice_order(("A", "B", "C"), caster_seat="A", active_seat="A")
        self.assertEqual(("B", "C"), order)
        dredge = resolve_dredge_the_mire(
            "sp1",
            seats=("A", "B", "C"),
            caster_seat="A",
            active_seat="A",
            graveyards={
                "B": [{"object_id": "b1", "type_line": "Creature"}],
                "C": [{"object_id": "c1", "type_line": "Creature"}],
            },
            chooser=lambda opp, cands, prior: cands[0]["object_id"] if cands else None,
        )
        self.assertTrue(dredge["enters_simultaneously"])
        self.assertEqual(2, len(dredge["simultaneous_entries"]))

        # Grave Sifter (2014-11-07): independent per-player creature type choice.
        gs = resolve_grave_sifter_etb(
            ("A", "B"),
            active_seat="A",
            graveyards={
                "A": [{"object_id": "a_elf", "type_line": "Creature — Elf"}],
                "B": [{"object_id": "b_elf", "type_line": "Creature — Elf"}, {"object_id": "b_gob", "type_line": "Creature — Goblin"}],
            },
            chooser=lambda seat, gy: ("Elf", ("a_elf",)) if seat == "A" else ("Goblin", ("b_gob",)),
        )
        self.assertEqual({"A": ("a_elf",), "B": ("b_gob",)}, gs["returned_to_hand"])

    def test_p2_wire_b28_reanim_gy_epochrasite_leo_and_lich_rulings(self) -> None:
        # Epochrasite (2007-05-01 & 2024-02-02)
        self.assertEqual(0, epochrasite_entry_plus_one_counters(cast_origin="hand"))
        self.assertEqual(3, epochrasite_entry_plus_one_counters(cast_origin="exile"))
        self.assertEqual(3, epochrasite_entry_plus_one_counters(cast_origin=None))
        countered_upkeep = resolve_epochrasite_upkeep_trigger(
            {"zone": "exile", "has_suspend": True, "time_counters": 1},
            countered=True,
        )
        self.assertEqual(0, countered_upkeep["removed"])
        cast_res = resolve_epochrasite_suspend_cast_trigger(
            {"owner": "A"},
            controller_at_entry="A",
        )
        self.assertTrue(cast_res["has_haste"])
        self.assertEqual(3, cast_res["entry_plus_one_counters"])

        # General Leo Cristophe (2025-06-06): X=0 in GY; fizzle cancels counters.
        self.assertEqual(2, card_mana_value({"mana_cost": "{X}{1}{W}"}))
        fizzled = resolve_general_leo_etb(
            {"zone": "battlefield"},
            {"object_id": "x1", "zone": "graveyard", "owner": "A", "type_line": "Creature", "mana_cost": "{W}"},
            controller_seat="A",
            controlled_creatures_before=3,
            target_still_legal=False,
        )
        self.assertTrue(fizzled["fizzled"])
        self.assertEqual(0, fizzled["counters_added"])

        # Havengul Lich (2011-01-22, 2013-04-15, 2019-10-04)
        lich = {"object_id": "l1", "zone": "battlefield", "controller": "A", "zone_change_counter": 1}
        gy_cre = {"object_id": "g1", "zone": "graveyard", "owner": "B", "zone_change_counter": 2, "type_line": "Creature", "oracle_text": "{T}: Draw a card."}
        act = activate_havengul_lich(lich, gy_cre, actor_seat="A", current_turn=1)
        self.assertTrue(act["activated"])
        cast = cast_via_havengul_lich(
            act["permission"],
            gy_cre,
            actor_seat="A",
            current_turn=1,
            is_own_main_phase=True,
            stack_empty=True,
            has_priority=True,
        )
        self.assertTrue(cast["cast"])
        self.assertTrue(cast["delayed_trigger"]["resolves_before_spell"])
        delayed = resolve_havengul_lich_delayed_trigger(cast["delayed_trigger"], lich, current_turn=1)
        self.assertEqual(("{T}: Draw a card.",), delayed["granted_abilities"])

    def test_p2_wire_b28_reanim_gy_capability_fragment_schema_valid(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"Fragment not present: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual("ready-to-wire", data["status"])
        self.assertEqual(7, len(data["cards"]))
        cap_ids = {c["id"] for c in data["capabilities"]}
        self.assertEqual(set(_CAP_DEPS), cap_ids)
        for cap in data["capabilities"]:
            self.assertEqual("ready-to-wire", cap["status"])
            self.assertEqual([], cap["blockers"])
            self.assertTrue(cap["tests"])
            for dep in cap["dependencies"]:
                self.assertIsNotNone(self.reg_with_caps.capability(dep))


if __name__ == "__main__":
    unittest.main()
