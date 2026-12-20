"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_x_sinks.py``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest
from typing import Any

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.rules.p2_x_sinks import (
    AVENGE_CAPABILITY as _AVENGE_CAP,
    GETH_CAPABILITY as _GETH_CAP,
    HEROES_PODIUM_CAPABILITY as _HEROES_PODIUM_CAP,
    HYDRA_BROODMASTER_CAPABILITY as _HYDRA_CAP,
    KILLER_SERVICE_CAPABILITY as _KILLER_CAP,
    URIANGER_AUGURELT_CAPABILITY as _URIANGER_CAP,
)

GETH_NAME = "Geth, Lord of the Vault"
HEROES_PODIUM_NAME = "Heroes' Podium"
HYDRA_BROODMASTER_NAME = "Hydra Broodmaster"
KILLER_SERVICE_NAME = "Killer Service"
URIANGER_AUGURELT_NAME = "Urianger Augurelt"
AVENGE_NAME = "Avenge"

GETH_TEMPLATE_ID = "geth-reanimate-and-mill-v1"
HEROES_PODIUM_STATIC_TEMPLATE_ID = "heroes-podium-legendary-anthem-v1"
HEROES_PODIUM_ACTIVATE_TEMPLATE_ID = "heroes-podium-look-reveal-legend-v1"
HYDRA_BROODMASTER_ACTIVATE_TEMPLATE_ID = "hydra-broodmaster-monstrosity-x-v1"
HYDRA_BROODMASTER_TRIGGER_TEMPLATE_ID = "hydra-broodmaster-monstrous-tokens-v1"
KILLER_SERVICE_END_STEP_TEMPLATE_ID = "killer-service-end-step-sacrifice-rhino-v1"
URIANGER_DRAW_ARCANUM_TEMPLATE_ID = "urianger-draw-arcanum-exile-face-down-v1"
URIANGER_PLAY_ARCANUM_TEMPLATE_ID = "urianger-play-arcanum-discount-v1"
AVENGE_DISCOUNT_TEMPLATE_ID = "avenge-attacked-last-turn-discount-v1"

GETH_DEPENDENCIES: tuple[str, ...] = (_GETH_CAP, "activation.mana_cost.announced_x")
HEROES_PODIUM_DEPENDENCIES: tuple[str, ...] = (
    _HEROES_PODIUM_CAP,
    "activation.mana_cost.announced_x",
    "continuous.power_toughness.fixed_anthem",
)
HYDRA_BROODMASTER_DEPENDENCIES: tuple[str, ...] = (
    _HYDRA_CAP,
    "keyword_action.monstrosity.fixed",
)
KILLER_SERVICE_DEPENDENCIES: tuple[str, ...] = (_KILLER_CAP,)
URIANGER_AUGURELT_DEPENDENCIES: tuple[str, ...] = (_URIANGER_CAP, "life.change.effect")
AVENGE_DEPENDENCIES: tuple[str, ...] = (_AVENGE_CAP, "life.change.effect")
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_x_sinks import (
    ALL_CAPABILITIES,
    AVENGE_CAPABILITY,
    GETH_CAPABILITY,
    HEROES_PODIUM_CAPABILITY,
    HYDRA_BROODMASTER_CAPABILITY,
    KILLER_SERVICE_CAPABILITY,
    URIANGER_AUGURELT_CAPABILITY,
    avenge_effective_cost,
    card_mana_value_in_non_stack_zone,
    execute_geth_ability,
    execute_heroes_podium_look,
    geth_activation_cost,
    heroes_podium_bonus,
    hydra_broodmaster_activation_cost,
    resolve_avenge,
    resolve_hydra_broodmaster_monstrosity,
    resolve_killer_service_end_step,
    resolve_killer_service_etb,
    resolve_urianger_draw_arcanum,
    resolve_urianger_exile_play_trigger,
    resolve_urianger_play_arcanum,
    urianger_cast_cost_from_arcanum,
    validate_geth_target,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]

_CARD_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (GETH_NAME, GETH_CAPABILITY, GETH_DEPENDENCIES),
    (HEROES_PODIUM_NAME, HEROES_PODIUM_CAPABILITY, HEROES_PODIUM_DEPENDENCIES),
    (HYDRA_BROODMASTER_NAME, HYDRA_BROODMASTER_CAPABILITY, HYDRA_BROODMASTER_DEPENDENCIES),
    (KILLER_SERVICE_NAME, KILLER_SERVICE_CAPABILITY, KILLER_SERVICE_DEPENDENCIES),
    (URIANGER_AUGURELT_NAME, URIANGER_AUGURELT_CAPABILITY, URIANGER_AUGURELT_DEPENDENCIES),
    (AVENGE_NAME, AVENGE_CAPABILITY, AVENGE_DEPENDENCIES),
)

_TRUSTED_DEPS: dict[str, tuple[str, ...]] = {
    GETH_CAPABILITY: ("activation.mana_cost.announced_x",),
    HEROES_PODIUM_CAPABILITY: (
        "activation.mana_cost.announced_x",
        "continuous.power_toughness.fixed_anthem",
    ),
    HYDRA_BROODMASTER_CAPABILITY: ("keyword_action.monstrosity.fixed",),
    KILLER_SERVICE_CAPABILITY: (),
    URIANGER_AUGURELT_CAPABILITY: ("life.change.effect",),
    AVENGE_CAPABILITY: ("life.change.effect",),
}


def _cap_entry(cap_id: str) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["202.3e", "601.2f", "602.1", "603.2", "607.2a", "701.31"],
        "dependencies": list(_TRUSTED_DEPS.get(cap_id, ())),
        "implementation_components": ["quorune.rules.p2_x_sinks"],
        "applicability": {
            "summary": f"Bounded contract for {cap_id}.",
            "inputs": ["card state"],
            "outputs": ["updated state"],
            "exclusions": ["unsupported variants"],
        },
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "positive_tests": ["test_p2_wire_x_sinks_all_cards_compile_exact"],
        "negative_tests": ["test_p2_wire_x_sinks_fail_closed_missing_capability"],
        "interaction_tests": ["test_p2_wire_x_sinks_all_cards_compile_exact"],
        "multiplayer_tests": ["test_p2_wire_x_sinks_killer_service_rulings"],
        "privacy_tests": ["test_p2_wire_x_sinks_urianger_rulings"],
        "replay_tests": ["test_p2_wire_x_sinks_heroes_podium_rulings"],
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Fail-closed capability gate verified by negative tests.",
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Missing capabilities emit capability:missing blockers.",
        "blockers": [],
    }


def _build_registry(*, include_caps: tuple[str, ...] = ALL_CAPABILITIES) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    keep = set(include_caps)
    existing = [c for c in raw["capabilities"] if c["id"] not in set(ALL_CAPABILITIES)]
    added = [_cap_entry(cid) for cid in ALL_CAPABILITIES if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return _build_registry(include_caps=tuple(c for c in ALL_CAPABILITIES if c != cap_id))


class TestP2WireXSinksCompiler(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    def test_p2_wire_x_sinks_handlers_auto_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_x_sinks", sources)
        covered = {
            name
            for h in handlers
            if h.source == "p2_wire_x_sinks"
            for name in h.face_names
        }
        expected = {spec[0] for spec in _CARD_SPECS}
        self.assertEqual(covered, expected)

    def test_p2_wire_x_sinks_all_cards_compile_exact(self) -> None:
        expected_templates = {
            GETH_NAME: ("printed-keyword-list-v1", GETH_TEMPLATE_ID),
            HEROES_PODIUM_NAME: (HEROES_PODIUM_STATIC_TEMPLATE_ID, HEROES_PODIUM_ACTIVATE_TEMPLATE_ID),
            HYDRA_BROODMASTER_NAME: (
                HYDRA_BROODMASTER_ACTIVATE_TEMPLATE_ID,
                HYDRA_BROODMASTER_TRIGGER_TEMPLATE_ID,
            ),
            KILLER_SERVICE_NAME: ("public-query-token-amount-v1", KILLER_SERVICE_END_STEP_TEMPLATE_ID),
            URIANGER_AUGURELT_NAME: (
                "fixed-land-play-or-cast-trigger-v1",
                URIANGER_DRAW_ARCANUM_TEMPLATE_ID,
                URIANGER_PLAY_ARCANUM_TEMPLATE_ID,
            ),
            AVENGE_NAME: (AVENGE_DISCOUNT_TEMPLATE_ID, "destroy-fixed-set-result-v1"),
        }
        for name, _cap, _deps in _CARD_SPECS:
            with self.subTest(card=name):
                card = self.db.lookup(name)
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                templates = tuple(node.template_id for node in ir.faces[0].nodes)
                self.assertEqual(templates, expected_templates[name])
                programs = generated_programs(
                    self.db,
                    card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertEqual(prog.oracle_id, card.oracle_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)

    def test_p2_wire_x_sinks_preserves_already_exact_nodes(self) -> None:
        checks = (
            (GETH_NAME, 0, "printed-keyword-list-v1"),
            (KILLER_SERVICE_NAME, 0, "public-query-token-amount-v1"),
            (URIANGER_AUGURELT_NAME, 0, "fixed-land-play-or-cast-trigger-v1"),
            (AVENGE_NAME, 1, "destroy-fixed-set-result-v1"),
        )
        for name, node_idx, expected_tpl in checks:
            with self.subTest(card=name, node_idx=node_idx):
                card = self.db.lookup(name)
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                node = ir.faces[0].nodes[node_idx]
                self.assertTrue(node.exact)
                self.assertTrue(node.lowerable)
                self.assertEqual(node.template_id, expected_tpl)

    def test_p2_wire_x_sinks_fail_closed_none_registry(self) -> None:
        for name, cap, _deps in _CARD_SPECS:
            with self.subTest(card=name):
                card = self.db.lookup(name)
                ir = compile_oracle_card(
                    card,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertTrue(
                    f"capability:{cap}" in blockers or f"capability:missing:{cap}" in blockers,
                    f"{name}: expected blocker for {cap}, got {blockers}",
                )

    def test_p2_wire_x_sinks_fail_closed_missing_capability(self) -> None:
        for name, cap, _deps in _CARD_SPECS:
            with self.subTest(card=name, missing=cap):
                reg_missing = _registry_without_cap(cap)
                card = self.db.lookup(name)
                ir = compile_oracle_card(
                    card,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap}", blockers)


class TestP2WireXSinksRulings(unittest.TestCase):
    def test_p2_wire_x_sinks_geth_rulings(self) -> None:
        # Ruling 2020-08-07: {X} in graveyard mana cost counts as 0.
        x_card = {
            "ref": "c1",
            "owner": "p2",
            "zone": "graveyard",
            "types": ("creature",),
            "mana_cost": {"X": 1, "B": 1},
        }
        self.assertEqual(card_mana_value_in_non_stack_zone(x_card), 1)
        self.assertEqual(geth_activation_cost(1)["GENERIC"], 1)
        self.assertEqual(geth_activation_cost(1)["B"], 1)

        # Ruling 2020-08-07: exact MV == X, cannot overpay.
        validate_geth_target(
            activator="p1",
            x_value=1,
            target_card=x_card,
            active_opponents=("p2",),
        )
        with self.assertRaises(GameRuleError):
            validate_geth_target(
                activator="p1",
                x_value=2,
                target_card=x_card,
                active_opponents=("p2",),
            )
        res = execute_geth_ability(
            activator="p1",
            x_value=1,
            target_card=x_card,
            active_opponents=("p2",),
            opponent_library=("lib1", "lib2"),
        )
        self.assertFalse(res["fizzled"])
        self.assertTrue(res["tapped"])
        self.assertEqual(res["milled_cards"], ("lib1",))

        # Opponent left game -> fizzles.
        fizzled = execute_geth_ability(
            activator="p1",
            x_value=1,
            target_card=x_card,
            active_opponents=(),
            opponent_library=("lib1",),
        )
        self.assertTrue(fizzled["fizzled"])

    def test_p2_wire_x_sinks_heroes_podium_rulings(self) -> None:
        # Ruling 2014-02-01: counts only legendary creatures; both duplicates get +1/+1 before legend rule.
        bf = [
            {"ref": "podium", "controller": "p1", "supertypes": ("legendary",), "types": ("artifact",)},
            {"ref": "brimaz1", "controller": "p1", "supertypes": ("legendary",), "types": ("creature",)},
            {"ref": "brimaz2", "controller": "p1", "supertypes": ("legendary",), "types": ("creature",)},
        ]
        self.assertEqual(heroes_podium_bonus(controller="p1", battlefield=bf), {"brimaz1": 1, "brimaz2": 1})
        # If animated into a creature, Podium counts itself and gets the bonus too.
        bf_anim = [
            {"ref": "podium", "controller": "p1", "supertypes": ("legendary",), "types": ("artifact", "creature")},
            {"ref": "brimaz1", "controller": "p1", "supertypes": ("legendary",), "types": ("creature",)},
        ]
        self.assertEqual(heroes_podium_bonus(controller="p1", battlefield=bf_anim), {"podium": 1, "brimaz1": 1})

        lib = [
            {"ref": "a", "supertypes": (), "types": ("instant",)},
            {"ref": "b", "supertypes": ("legendary",), "types": ("creature",)},
            {"ref": "c", "supertypes": (), "types": ("land",)},
        ]
        out = execute_heroes_podium_look(x_value=2, library=lib, chosen_ref="b", seed="s1")
        self.assertEqual(out["revealed_to_hand"], "b")
        self.assertEqual(out["new_library"], ("c", "a"))

    def test_p2_wire_x_sinks_hydra_broodmaster_rulings(self) -> None:
        # Cost is {X}{X}{G}.
        self.assertEqual(hydra_broodmaster_activation_cost(3), {"W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 6})
        # Ruling 2014-04-26: off battlefield -> no trigger.
        off_bf = resolve_hydra_broodmaster_monstrosity(
            x_value=3, on_battlefield=False, already_monstrous=False, controller="p1"
        )
        self.assertFalse(off_bf["triggered"])
        self.assertEqual(off_bf["tokens_created"], ())
        # Ruling 2014-04-26: already monstrous -> nothing happens.
        again = resolve_hydra_broodmaster_monstrosity(
            x_value=3, on_battlefield=True, already_monstrous=True, controller="p1"
        )
        self.assertFalse(again["became_monstrous"])
        self.assertEqual(again["tokens_created"], ())
        # Announced X determines tokens even with counter doubling.
        doubled = resolve_hydra_broodmaster_monstrosity(
            x_value=2, on_battlefield=True, already_monstrous=False, controller="p1", counter_multiplier=2
        )
        self.assertEqual(doubled["counters_added"], 4)
        self.assertEqual(len(doubled["tokens_created"]), 2)
        self.assertEqual(doubled["tokens_created"][0]["power"], 2)

    def test_p2_wire_x_sinks_killer_service_rulings(self) -> None:
        etb = resolve_killer_service_etb(controller="p1", active_opponents=("p2", "p3", "p4"))
        self.assertEqual(etb["opponent_count"], 3)
        self.assertEqual(len(etb["tokens_created"]), 3)
        # Ruling 2022-04-29: may sacrifice ANY token, not just Food.
        treasure = {"ref": "t1", "controller": "p1", "is_token": True, "subtypes": ("Treasure",)}
        out = resolve_killer_service_end_step(
            controller="p1", pay=True, available_mana=2, sacrifice_token=treasure
        )
        self.assertTrue(out["paid"])
        self.assertEqual(out["token_created"]["name"], "Rhino Warrior")
        self.assertEqual(out["token_created"]["power"], 4)

    def test_p2_wire_x_sinks_urianger_rulings(self) -> None:
        draw = resolve_urianger_draw_arcanum(
            source_incarnation="u1", controller="p1", library=("land1", "spell1"), exile_card=True
        )
        self.assertTrue(draw["face_down"])
        self.assertEqual(draw["visible_to"], ("p1",))
        perm = resolve_urianger_play_arcanum(
            source_incarnation="u1", controller="p1", turn_number=3, linked_exile=draw["linked_exile"]
        )
        # Ruling 2025-06-06: exiled land requires an available land play remaining this turn.
        with self.assertRaises(GameRuleError):
            urianger_cast_cost_from_arcanum(
                {}, card_ref="land1", permission=perm, current_turn=3, is_land=True, land_plays_remaining=0
            )
        land_ok = urianger_cast_cost_from_arcanum(
            {}, card_ref="land1", permission=perm, current_turn=3, is_land=True, land_plays_remaining=1
        )
        self.assertTrue(land_ok["allowed"])
        # Ruling 2025-06-06: generic-only {2} discount.
        draw2 = resolve_urianger_draw_arcanum(
            source_incarnation="u1",
            controller="p1",
            library=("spell1",),
            exile_card=True,
            existing_linked_exile=draw["linked_exile"],
        )
        perm2 = resolve_urianger_play_arcanum(
            source_incarnation="u1", controller="p1", turn_number=3, linked_exile=draw2["linked_exile"]
        )
        spell_cost = urianger_cast_cost_from_arcanum(
            {"W": 1, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1},
            card_ref="spell1",
            permission=perm2,
            current_turn=3,
        )
        self.assertEqual(spell_cost["effective_cost"]["GENERIC"], 0)
        self.assertEqual(spell_cost["effective_cost"]["W"], 1)
        self.assertEqual(spell_cost["effective_cost"]["U"], 1)
        trig = resolve_urianger_exile_play_trigger(
            controller="p1", origin_zone="exile", action="cast_spell"
        )
        self.assertEqual(trig["life_gained"], 2)

    def test_p2_wire_x_sinks_avenge_cost_and_resolution(self) -> None:
        self.assertEqual(
            avenge_effective_cost(caster="p1", attacked_you_on_last_turn={"p2": False})["GENERIC"], 4
        )
        self.assertEqual(
            avenge_effective_cost(caster="p1", attacked_you_on_last_turn={"p2": True})["GENERIC"], 2
        )
        out = resolve_avenge(
            controller="p1",
            battlefield=[
                {"ref": "c1", "types": ("creature",)},
                {"ref": "c2", "types": ("creature",), "indestructible": True},
                {"ref": "c3", "types": ("creature",), "regeneration_shield": True},
                {"ref": "c4", "types": ("creature",)},
            ],
        )
        self.assertEqual(out["destroyed_refs"], ("c1", "c4"))
        self.assertEqual(out["life_gained"], 2)
