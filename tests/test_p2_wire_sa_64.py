"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-64``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_64 import (
    CAP_DARK_DEPTHS_REMOVE_COUNTER,
    CAP_DARK_DEPTHS_STATE_TRIGGER,
    CAP_DESERT_WARFARE_RETURN,
    CAP_DESERT_WARFARE_TOKENS,
    CAP_DISA_LHURGOYF_RETURN,
    CAP_DISA_TARMOGOYF_TOKEN,
    CAP_FILIGREE_RACER_JUMP_START,
    CAP_MAGMARCH_COPY_SPELL,
    dark_depths_should_state_trigger,
    desert_warfare_watches_event,
    disa_should_return_lhurgoyf,
    jump_start_cast_requirements,
    magmarch_can_trigger,
    resolve_dark_depths_remove_ice_counter,
    resolve_dark_depths_state_trigger,
    resolve_desert_warfare_combat_tokens,
    resolve_desert_warfare_delayed_return,
    resolve_disa_combat_damage_tokens,
    resolve_filigree_racer_attack_jump_start,
    resolve_magmarch_spell_copy,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_64_capabilities.json"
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
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir) -> set[str]:
    return {
        blocker
        for face in ir.faces
        for residual in face.residuals
        for blocker in residual.blockers
    }


class P2WireSa64Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps(cls.base_reg)

    def _assert_exact_and_fail_closed(
        self,
        card_name: str,
        cap_ids: tuple[str, ...],
        *,
        expected_node_count: int,
        preserved_templates: dict[int, str] | None = None,
    ) -> None:
        card = self.db.lookup(card_name)

        ir = compile_oracle_card(card, capability_registry=self.reg_with_caps, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact", f"{card_name} expected exact, got {ir.status} ({ir.material_residuals})")
        self.assertEqual(len(ir.material_residuals), 0)
        face = ir.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), expected_node_count)
        if preserved_templates:
            for idx, tpl in preserved_templates.items():
                self.assertEqual(face.nodes[idx].template_id, tpl)
                self.assertTrue(face.nodes[idx].exact)
                self.assertTrue(face.nodes[idx].lowerable)

        progs = generated_programs(
            self.db,
            card,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertIsInstance(progs, list)

        for cap_id in cap_ids:
            stripped = _registry_without(self.reg_with_caps, cap_id)
            bad_ir = compile_oracle_card(card, capability_registry=stripped, capability_profile=PROFILE)
            self.assertNotEqual(bad_ir.status, "exact")
            self.assertIn(f"capability:missing:{cap_id}", _all_blockers(bad_ir))

        none_ir = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertNotEqual(none_ir.status, "exact")
        blockers = _all_blockers(none_ir)
        for cap_id in cap_ids:
            self.assertIn(f"capability:{cap_id}", blockers)

    def test_p2_wire_sa_64_corrupted_crossroads_remains_exact(self) -> None:
        card = self.db.lookup("Corrupted Crossroads")
        ir = compile_oracle_card(card, capability_registry=self.base_reg, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(ir.faces[0].nodes), 2)
        self.assertEqual(ir.faces[0].nodes[0].template_id, "activated-mana-fixed-output-v1")
        self.assertEqual(ir.faces[0].nodes[1].template_id, "activated-mana-restricted-fixed-output-v1")

    def test_p2_wire_sa_64_dark_depths_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Dark Depths",
            (CAP_DARK_DEPTHS_REMOVE_COUNTER, CAP_DARK_DEPTHS_STATE_TRIGGER),
            expected_node_count=3,
            preserved_templates={0: "fixed-self-entry-counter-v1"},
        )

    def test_p2_wire_sa_64_dark_depths_rulings(self) -> None:
        self.assertEqual(resolve_dark_depths_remove_ice_counter(10), 9)
        self.assertEqual(resolve_dark_depths_remove_ice_counter(0), 0)
        # State trigger: fires at 0 counters only when not already on the stack.
        self.assertTrue(
            dark_depths_should_state_trigger(on_battlefield=True, ice_counters=0, ability_on_stack=False)
        )
        self.assertFalse(
            dark_depths_should_state_trigger(on_battlefield=True, ice_counters=0, ability_on_stack=True)
        )
        self.assertFalse(
            dark_depths_should_state_trigger(on_battlefield=True, ice_counters=1, ability_on_stack=False)
        )
        # If it leaves the battlefield before resolution, Marit Lage is not created.
        self.assertIsNone(resolve_dark_depths_state_trigger(controller="p1", on_battlefield=False))
        token = resolve_dark_depths_state_trigger(controller="p1", on_battlefield=True)
        self.assertIsNotNone(token)
        assert token is not None
        self.assertEqual((token.name, token.power, token.toughness), ("Marit Lage", 20, 20))
        self.assertEqual(token.supertypes, ("legendary",))
        self.assertEqual(token.keywords, ("flying", "indestructible"))

    def test_p2_wire_sa_64_desert_warfare_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Desert Warfare",
            (CAP_DESERT_WARFARE_RETURN, CAP_DESERT_WARFARE_TOKENS),
            expected_node_count=2,
        )

    def test_p2_wire_sa_64_desert_warfare_rulings(self) -> None:
        # Must already be on the battlefield when Desert enters graveyard.
        self.assertFalse(
            desert_warfare_watches_event(
                warfare_on_battlefield=False,
                controller="p1",
                event_player="p1",
                is_desert=True,
                is_card=True,
                from_zone="battlefield",
                to_zone="graveyard",
                was_sacrificed=True,
            )
        )
        self.assertTrue(
            desert_warfare_watches_event(
                warfare_on_battlefield=True,
                controller="p1",
                event_player="p1",
                is_desert=True,
                is_card=True,
                from_zone="library",
                to_zone="graveyard",
                was_sacrificed=False,
            )
        )
        # Desert leaves graveyard before delayed trigger resolves -> does not return.
        self.assertIsNone(
            resolve_desert_warfare_delayed_return(
                card_id="d1", current_zone="exile", owner="p1", controller="p1"
            )
        )
        self.assertEqual(
            resolve_desert_warfare_delayed_return(
                card_id="d1", current_zone="graveyard", owner="p1", controller="p1"
            ),
            {"card_id": "d1", "from_zone": "graveyard", "to_zone": "battlefield", "controller": "p1"},
        )
        # Intervening-if: < 5 Deserts creates nothing; >= 5 creates that many with haste.
        self.assertEqual(
            resolve_desert_warfare_combat_tokens(controller="p1", is_your_turn=True, desert_count=4), ()
        )
        tokens = resolve_desert_warfare_combat_tokens(controller="p1", is_your_turn=True, desert_count=6)
        self.assertEqual(len(tokens), 6)
        self.assertEqual(tokens[0].colors, ("R", "G", "W"))
        self.assertIn("haste", tokens[0].keywords)

    def test_p2_wire_sa_64_disa_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Disa the Restless",
            (CAP_DISA_LHURGOYF_RETURN, CAP_DISA_TARMOGOYF_TOKEN),
            expected_node_count=2,
        )

    def test_p2_wire_sa_64_disa_rulings(self) -> None:
        self.assertTrue(
            disa_should_return_lhurgoyf(
                controller="p1",
                graveyard_owner="p1",
                subtypes=("Lhurgoyf",),
                is_permanent_card=True,
                from_zone="library",
            )
        )
        self.assertFalse(
            disa_should_return_lhurgoyf(
                controller="p1",
                graveyard_owner="p1",
                subtypes=("Lhurgoyf",),
                is_permanent_card=True,
                from_zone="battlefield",
            )
        )
        # One Tarmogoyf token per distinct player damaged; stats equal card types / +1.
        tokens = resolve_disa_combat_damage_tokens(
            controller="p1",
            damaged_players=("p2", "p2", "p3"),
            graveyard_card_types=("Creature", "Instant", "Land", "creature"),
        )
        self.assertEqual(len(tokens), 2)
        self.assertEqual((tokens[0].power, tokens[0].toughness), (3, 4))
        self.assertEqual(tokens[0].name, "Tarmogoyf")

    def test_p2_wire_sa_64_magmarch_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Exterminator Magmarch",
            (CAP_MAGMARCH_COPY_SPELL,),
            expected_node_count=2,
            preserved_templates={1: "regenerate-this-creature-v1"},
        )

    def test_p2_wire_sa_64_magmarch_rulings(self) -> None:
        # Multi-target same permanent triggers; no other opponent target prevents trigger.
        same_target = {"object_id": "c2", "controller": "p2", "types": ("creature",)}
        other_target = {"object_id": "c3", "controller": "p3", "types": ("creature",)}
        self.assertTrue(
            magmarch_can_trigger(
                controller="p1",
                spell_types=("instant",),
                targets=(same_target, same_target),
                other_opponents_legal_targets=(other_target,),
            )
        )
        self.assertFalse(
            magmarch_can_trigger(
                controller="p1",
                spell_types=("instant",),
                targets=(same_target,),
                other_opponents_legal_targets=(),
            )
        )
        # Copy preserves X, modes, and paid additional costs; not cast; no new cost payment.
        copy = resolve_magmarch_spell_copy(
            controller="p1",
            original_spell={
                "name": "Blaze",
                "x_value": 4,
                "modes": ("damage",),
                "additional_costs_paid": ("kicker",),
            },
            original_target_controller="p2",
            other_opponents_legal_targets=(other_target,),
        )
        self.assertIsNotNone(copy)
        assert copy is not None
        self.assertFalse(copy["is_cast"])
        self.assertFalse(copy["can_pay_additional_costs"])
        self.assertEqual(copy["x_value"], 4)
        self.assertEqual(copy["modes"], ("damage",))
        self.assertEqual(copy["additional_costs_paid"], ("kicker",))
        self.assertEqual(copy["target_id"], "c3")
        # If no legal target remains at resolution, does nothing.
        self.assertIsNone(
            resolve_magmarch_spell_copy(
                controller="p1",
                original_spell={"name": "Blaze"},
                original_target_controller="p2",
                other_opponents_legal_targets=(),
            )
        )

    def test_p2_wire_sa_64_filigree_racer_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Filigree Racer",
            (CAP_FILIGREE_RACER_JUMP_START,),
            expected_node_count=3,
            preserved_templates={
                0: "fixed-counter-source-vehicle-entry-trigger-v1",
                2: "ordinary-crew-activation-v1",
            },
        )

    def test_p2_wire_sa_64_filigree_racer_rulings(self) -> None:
        res = resolve_filigree_racer_attack_jump_start(
            energy_available=4,
            pay_energy=True,
            target_card_id="s1",
            target_types=("sorcery",),
            target_zone="graveyard",
            target_owner="p1",
            controller="p1",
        )
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res["energy_paid"], 2)
        self.assertEqual(res["remaining_energy"], 2)
        self.assertEqual(res["granted_keyword"], "jump-start")
        # Declining payment or insufficient energy does nothing.
        self.assertIsNone(
            resolve_filigree_racer_attack_jump_start(
                energy_available=1,
                pay_energy=True,
                target_card_id="s1",
                target_types=("instant",),
                target_zone="graveyard",
                target_owner="p1",
                controller="p1",
            )
        )
        reqs = jump_start_cast_requirements(card_types=("sorcery",), has_alternative_cost=True)
        self.assertTrue(reqs["requires_discard_as_additional_cost"])
        self.assertTrue(reqs["allows_alternative_cost"])
        self.assertEqual(reqs["timing"], "sorcery")
        self.assertTrue(reqs["exile_on_leave_stack"])
