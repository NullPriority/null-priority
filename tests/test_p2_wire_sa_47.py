"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-47``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_47 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
BETOR_NAME = "Betor, Ancestor's Voice"
COLFENORS_URN_NAME = "Colfenor's Urn"
DIVINER_OF_MIST_NAME = 'Diviner of Mist'
ESHKI_NAME = "Eshki, Temur's Roar"
EXPEL_INTERLOPERS_NAME = 'Expel the Interlopers'
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_47 import (
    BETOR_CAPABILITY,
    BETOR_DEPS,
    COLFENORS_URN_CAPABILITY,
    COLFENORS_URN_DEPS,
    ColfenorsUrnState,
    DIVINER_OF_MIST_CAPABILITY,
    DIVINER_OF_MIST_DEPS,
    ESHKI_CAPABILITY,
    ESHKI_DEPS,
    EXPEL_INTERLOPERS_CAPABILITY,
    EXPEL_INTERLOPERS_DEPS,
    apply_diviner_cast_graveyard_replacement,
    handle_colfenors_urn_death_trigger,
    resolve_betor_end_step,
    resolve_colfenors_urn_end_step,
    resolve_diviner_of_mist_attack,
    resolve_eshki_cast_creature,
    resolve_expel_the_interlopers,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_47_capabilities.json")
PROFILE = "commander_review"
CANOPY_GARGANTUA_NAME = "Canopy Gargantuan"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path(__file__).resolve().parents[1] / "quorune/rules/capability-registry.json")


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


class P2WireSa47CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        base = load_default_capability_registry()
        cls.base_registry = base
        cls.reg_with_caps = _registry_with_fragment_caps(base)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_47_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source.startswith("p2_wire_specs.sa_43_56:sa-47-")]
        claimed = {name for h in handlers for name in h.face_names}
        self.assertEqual(
            {
                BETOR_NAME,
                COLFENORS_URN_NAME,
                DIVINER_OF_MIST_NAME,
                ESHKI_NAME,
                EXPEL_INTERLOPERS_NAME,
            },
            claimed,
        )
        self.assertNotIn(CANOPY_GARGANTUA_NAME, claimed)

    def _assert_card_exact_and_fail_closed(
        self,
        *,
        name: str,
        cap_id: str,
        deps: tuple[str, ...],
        expected_node_count: int,
        kept_exact_indices: tuple[tuple[int, str], ...],
        wired_indices: tuple[int, ...],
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
        self.assertEqual(expected_node_count, len(ir.faces[0].nodes))

        for idx, template_id in kept_exact_indices:
            self.assertTrue(ir.faces[0].nodes[idx].exact)
            self.assertEqual(template_id, ir.faces[0].nodes[idx].template_id)

        for idx in wired_indices:
            node = ir.faces[0].nodes[idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(tuple(sorted(deps)), node.capability_dependencies)
            self.assertEqual((cap_id,), node.mechanics)

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertTrue(all(p.oracle_id == rec.oracle_id and p.key for p in programs))

        reg_without = _registry_without(self.base_registry, cap_id)
        ir_missing = compile_oracle_card(
            rec,
            capability_registry=reg_without,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_missing.status)
        self.assertIn(f"capability:missing:{cap_id}", _all_blockers(ir_missing))

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertIn(f"capability:{cap_id}", _all_blockers(ir_none))

    def test_p2_wire_sa_47_all_cards_exact_with_caps(self) -> None:
        canopy = self.db.lookup(CANOPY_GARGANTUA_NAME, fuzzy=False)
        self.assertIsNotNone(canopy)
        canopy_ir = compile_oracle_card(
            canopy,
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", canopy_ir.status)
        self.assertEqual((), canopy_ir.material_residuals)
        self.assertEqual(2, len(canopy_ir.faces[0].nodes))
        self.assertEqual("printed-keyword-list-v1", canopy_ir.faces[0].nodes[0].template_id)
        self.assertEqual("fixed-typed-effect-step-trigger-v1", canopy_ir.faces[0].nodes[1].template_id)

        cases = (
            (BETOR_NAME, BETOR_CAPABILITY, BETOR_DEPS, 2, ((0, "printed-keyword-list-v1"),), (1,)),
            (COLFENORS_URN_NAME, COLFENORS_URN_CAPABILITY, COLFENORS_URN_DEPS, 2, (), (0, 1)),
            (DIVINER_OF_MIST_NAME, DIVINER_OF_MIST_CAPABILITY, DIVINER_OF_MIST_DEPS, 2, ((0, "printed-keyword-list-v1"),), (1,)),
            (ESHKI_NAME, ESHKI_CAPABILITY, ESHKI_DEPS, 1, (), (0,)),
            (EXPEL_INTERLOPERS_NAME, EXPEL_INTERLOPERS_CAPABILITY, EXPEL_INTERLOPERS_DEPS, 1, (), (0,)),
        )
        for name, cap_id, deps, count, kept, wired in cases:
            with self.subTest(card=name):
                self._assert_card_exact_and_fail_closed(
                    name=name,
                    cap_id=cap_id,
                    deps=deps,
                    expected_node_count=count,
                    kept_exact_indices=kept,
                    wired_indices=wired,
                )

    def test_p2_wire_sa_47_fail_closed_missing_cap_and_none_registry(self) -> None:
        rec = self.db.lookup(COLFENORS_URN_NAME, fuzzy=False)
        self.assertIsNotNone(rec)
        reg_missing = _registry_without(self.base_registry, COLFENORS_URN_CAPABILITY)
        ir_missing = compile_oracle_card(
            rec,
            capability_registry=reg_missing,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_missing.status)
        self.assertIn(f"capability:missing:{COLFENORS_URN_CAPABILITY}", _all_blockers(ir_missing))

        ir_none = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_none.status)
        self.assertIn(f"capability:{COLFENORS_URN_CAPABILITY}", _all_blockers(ir_none))


class P2WireSa47RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_47_betor_end_step_counters_and_reanimate(self) -> None:
        res = resolve_betor_end_step(
            life_gained_this_turn=4,
            life_lost_this_turn=3,
            target_creature_id="ally-1",
            target_creature_is_other=True,
            target_creature_controlled=True,
            graveyard_target={"card_id": "gy-1", "types": ["Creature"], "mana_value": 3},
        )
        self.assertEqual("ally-1", res.counter_target_id)
        self.assertEqual(4, res.plus_one_counters_added)
        self.assertEqual("gy-1", res.reanimated_card_id)
        with self.assertRaises(ValueError):
            resolve_betor_end_step(
                life_gained_this_turn=2,
                life_lost_this_turn=0,
                target_creature_id="betor",
                target_creature_is_other=False,
            )
        with self.assertRaises(ValueError):
            resolve_betor_end_step(
                life_gained_this_turn=0,
                life_lost_this_turn=2,
                graveyard_target={"card_id": "gy-big", "types": ["Creature"], "mana_value": 3},
            )

    def test_p2_wire_sa_47_colfenors_urn_rulings(self) -> None:
        rulings = _fetch_rulings("920c4df3-9517-44cd-8304-28b1ef69d60e")
        self.assertEqual(
            {
                ("2007-10-01", "wotc", "The first ability triggers when a token creature with toughness 4 or greater is put into your graveyard. However, that token will cease to exist before Colfenor’s Plans can exile it."),
                ("2007-10-01", "wotc", "The second ability forces you to sacrifice Colfenor’s Urn. If the ability triggers and the Urn isn’t sacrificed (because it left the battlefield or changed controllers, for example), the exiled cards won’t be returned to the battlefield."),
                ("2007-10-01", "wotc", "The second ability checks how many creatures have been exiled with Colfenor’s Urn over the course of the entire game."),
            },
            {(r["published_at"], r["source"], r["comment"]) for r in rulings},
        )

        state = ColfenorsUrnState(source_controller="p1")
        # Ruling 46183: token with toughness >= 4 triggers but ceases to exist before exile.
        tok = handle_colfenors_urn_death_trigger(
            state,
            card_id="tok-1",
            graveyard_owner="p1",
            toughness=4,
            is_token=True,
        )
        self.assertTrue(tok.triggered)
        self.assertFalse(tok.exiled)
        self.assertTrue(tok.token_ceased_to_exist)
        self.assertEqual((), tok.state.exiled_card_ids)

        # Ruling 46185: cumulative count across game reaches 3.
        for cid in ("c1", "c2", "c3"):
            step = handle_colfenors_urn_death_trigger(
                state,
                card_id=cid,
                graveyard_owner="p1",
                toughness=5,
                is_token=False,
            )
            self.assertTrue(step.exiled)
            state = step.state
        self.assertEqual(("c1", "c2", "c3"), state.exiled_card_ids)

        # Ruling 46184: if Urn is not sacrificed (e.g. changed controller), cards stay exiled.
        blocked = resolve_colfenors_urn_end_step(state, trigger_controller="p2", sacrifice_succeeded=True)
        self.assertTrue(blocked.triggered)
        self.assertFalse(blocked.sacrificed)
        self.assertEqual((), blocked.returned_card_ids)

        returned = resolve_colfenors_urn_end_step(state, trigger_controller="p1", sacrifice_succeeded=True)
        self.assertTrue(returned.triggered)
        self.assertTrue(returned.sacrificed)
        self.assertEqual(("c1", "c2", "c3"), returned.returned_card_ids)

    def test_p2_wire_sa_47_diviner_of_mist_mill_cast_and_exile_rider(self) -> None:
        lib = [
            {"card_id": "m1", "types": ["Instant"], "mana_value": 4},
            {"card_id": "m2", "types": ["Land"], "mana_value": 0},
            {"card_id": "m3", "types": ["Creature"], "mana_value": 2},
            {"card_id": "m4", "types": ["Sorcery"], "mana_value": 5},
            {"card_id": "top5", "types": ["Island"], "mana_value": 0},
        ]
        res = resolve_diviner_of_mist_attack(lib, [], chosen_card_id="m1")
        self.assertEqual(("m1", "m2", "m3", "m4"), res.milled_card_ids)
        self.assertEqual(("top5",), res.remaining_library_ids)
        self.assertEqual("m1", res.cast_card_id)
        self.assertTrue(res.cast_without_paying)
        self.assertTrue(res.exile_if_put_into_graveyard)
        self.assertEqual(
            "exile",
            apply_diviner_cast_graveyard_replacement(
                exile_if_put_into_graveyard=True,
                destination_zone="graveyard",
            ),
        )
        self.assertEqual(
            "hand",
            apply_diviner_cast_graveyard_replacement(
                exile_if_put_into_graveyard=True,
                destination_zone="hand",
            ),
        )
        with self.assertRaises(ValueError):
            resolve_diviner_of_mist_attack(lib, [], chosen_card_id="m4")

    def test_p2_wire_sa_47_eshki_thresholds(self) -> None:
        r2 = resolve_eshki_cast_creature(eshki_power=2, spell_power=2, opponent_ids=("p2", "p3"))
        self.assertEqual(3, r2.new_eshki_power)
        self.assertEqual(0, r2.cards_drawn)
        self.assertEqual({}, r2.damage_per_opponent)

        r4 = resolve_eshki_cast_creature(eshki_power=3, spell_power=4, opponent_ids=("p2", "p3"))
        self.assertEqual(4, r4.new_eshki_power)
        self.assertEqual(1, r4.cards_drawn)
        self.assertEqual({}, r4.damage_per_opponent)

        r6 = resolve_eshki_cast_creature(eshki_power=4, spell_power=6, opponent_ids=("p2", "p3"))
        self.assertEqual(5, r6.new_eshki_power)
        self.assertEqual(1, r6.cards_drawn)
        self.assertEqual({"p2": 5, "p3": 5}, r6.damage_per_opponent)

    def test_p2_wire_sa_47_expel_the_interlopers_bounds_ruling(self) -> None:
        rulings = _fetch_rulings("744b7e93-c893-4770-a3bb-6a45b7f8e4f7")
        self.assertEqual(
            [("2023-09-01", "wotc", "The numbers you may choose include 0 and 10.")],
            [(r["published_at"], r["source"], r["comment"]) for r in rulings],
        )
        creatures = [
            {"card_id": "neg", "power": -1},
            {"card_id": "zero", "power": 0},
            {"card_id": "ten", "power": 10},
            {"card_id": "eleven", "power": 11},
        ]
        # Ruling 36697: 0 and 10 are both inclusive choices.
        self.assertEqual(("zero", "ten", "eleven"), resolve_expel_the_interlopers(creatures, chosen_number=0))
        self.assertEqual(("ten", "eleven"), resolve_expel_the_interlopers(creatures, chosen_number=10))
        with self.assertRaises(ValueError):
            resolve_expel_the_interlopers(creatures, chosen_number=-1)
        with self.assertRaises(ValueError):
            resolve_expel_the_interlopers(creatures, chosen_number=11)


if __name__ == "__main__":
    unittest.main()
