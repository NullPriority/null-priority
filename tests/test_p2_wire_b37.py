"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_b37.py``."""

from __future__ import annotations
from capability_registry_support import build_cap_entry
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b37 handlers to p2_wire_specs/sb_2.json.
MAGMA_OPUS_CAPABILITY = 'spell.mixed.magma_opus_damage_tap_elemental_draw'
MAGMA_OPUS_NAME = 'Magma Opus'
MAGMA_OPUS_TEMPLATE_ID = 'magma-opus-divided-damage-tap-token-draw-v1'
MANAFORM_HELLKITE_CAPABILITY = 'trigger.spell_cast.manaform_hellkite_mana_spent_dragon_illusion'
MANAFORM_HELLKITE_NAME = 'Manaform Hellkite'
MANAFORM_HELLKITE_TEMPLATE_ID = 'manaform-hellkite-noncreature-illusion-token-v1'
MANA_CHARGED_DRAGON_CAPABILITY = 'trigger.join_forces.mana_charged_dragon_attack_block_pump'
MANA_CHARGED_DRAGON_NAME = 'Mana-Charged Dragon'
MANA_CHARGED_DRAGON_TEMPLATE_ID = 'mana-charged-dragon-join-forces-pump-v1'
MANIFOLD_INSIGHTS_CAPABILITY = 'spell.library_reveal.manifold_insights_opponent_nonland_pick'
MANIFOLD_INSIGHTS_NAME = 'Manifold Insights'
MANIFOLD_INSIGHTS_TEMPLATE_ID = 'manifold-insights-opponent-nonland-pick-v1'
MARSHLAND_BLOODCASTER_CAPABILITY = 'activation.alt_cost.marshland_bloodcaster_next_spell_life'
MARSHLAND_BLOODCASTER_NAME = 'Marshland Bloodcaster'
MARSHLAND_BLOODCASTER_TEMPLATE_ID = 'marshland-bloodcaster-next-spell-life-v1'
MARVO_CLASH_TEMPLATE_ID = 'fixed-typed-effect-source-attacks-trigger-v1'
MARVO_DEEP_OPERATIVE_CAPABILITY = 'trigger.attack.marvo_clash_and_win_free_cast'
MARVO_DEEP_OPERATIVE_NAME = 'Marvo, Deep Operative'
MARVO_WIN_CLASH_TEMPLATE_ID = 'fixed-typed-effect-controller-wins-clash-trigger-v1'
MELEK_IZZET_PARAGON_NAME = 'Melek, Izzet Paragon'
P2_B37_CAPABILITIES = {'Magma Opus': 'spell.mixed.magma_opus_damage_tap_elemental_draw', 'Mana-Charged Dragon': 'trigger.join_forces.mana_charged_dragon_attack_block_pump', 'Manaform Hellkite': 'trigger.spell_cast.manaform_hellkite_mana_spent_dragon_illusion', 'Manifold Insights': 'spell.library_reveal.manifold_insights_opponent_nonland_pick', 'Marshland Bloodcaster': 'activation.alt_cost.marshland_bloodcaster_next_spell_life', 'Marvo, Deep Operative': 'trigger.attack.marvo_clash_and_win_free_cast'}
P2_B37_ORACLE_IDS = {'Magma Opus': '985f9dd7-e693-48ff-9dd6-a1a3cbaa236b', 'Mana-Charged Dragon': '87354a7b-01be-419e-b383-4c28e12a2f2b', 'Manaform Hellkite': 'f426aa1a-e1dc-4563-b450-2e23d6bd980b', 'Manifold Insights': '9c793037-6ba8-400a-b24d-6032141e8dae', 'Marshland Bloodcaster': '5ecf35b1-0bfd-4c60-a791-5a3b918dd630', 'Marvo, Deep Operative': '317ab0b3-1163-4893-a881-4c397feb213d', 'Melek, Izzet Paragon': '095d9719-0db6-43de-8e4f-a0035a4c65ed'}
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_b37 import (
    activate_magma_opus_treasure,
    activate_marshland_bloodcaster,
    apply_marshland_bloodcaster_on_cast,
    can_cast_from_top_with_melek,
    melek_public_top_card,
    resolve_clash,
    resolve_magma_opus,
    resolve_mana_charged_dragon_trigger,
    resolve_manaform_end_step_exile,
    resolve_manaform_hellkite_trigger,
    resolve_manifold_insights,
    resolve_marvo_win_clash_trigger,
    resolve_melek_copy_trigger,
    validate_magma_opus_targets,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_B37_CAPABILITIES.values())))
_CAP_RULES: dict[str, list[str]] = {
    MAGMA_OPUS_CAPABILITY: ["601.2d", "608.2b"],
    MANA_CHARGED_DRAGON_CAPABILITY: ["101.4", "207.2c"],
    MANAFORM_HELLKITE_CAPABILITY: ["601.2h", "603.7"],
    MANIFOLD_INSIGHTS_CAPABILITY: ["101.4", "701.16"],
    MARSHLAND_BLOODCASTER_CAPABILITY: ["107.3b", "118.9"],
    MARVO_DEEP_OPERATIVE_CAPABILITY: ["118.9", "701.30"],
}


def _cap_entry(cap_id: str) -> dict[str, Any]:
    return build_cap_entry(
        cap_id=cap_id,
        official_rules=list(_CAP_RULES.get(cap_id, [])),
        dependencies=[],
        implementation_components=["quorune.rules.p2_b37"],
        summary=f"Bounded contract for {cap_id}.",
        inputs=["card state"],
        positive_tests=["test_p2_wire_b37_all_cards_compile_exact"],
        negative_tests=["test_p2_wire_b37_fail_closed_missing_capability"],
        interaction_tests=["test_p2_wire_b37_preserved_exact_nodes"],
        multiplayer_tests=["test_p2_wire_b37_manifold_insights_and_dragon_rulings"],
        privacy_tests=["test_p2_wire_b37_melek_rulings"],
        replay_tests=["test_p2_wire_b37_marvo_and_manaform_rulings"],
        dependency_fail_closed_rationale="Missing capabilities emit capability:missing blockers.",
        supported_profiles=list(_PROFILES),
        required_evidence=[ "positive", "negative", "interaction", "multiplayer", "privacy", "replay", ],
    )


def _build_registry(*, include_caps: tuple[str, ...] = _ALL_CAPS) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    keep = set(include_caps)
    dropped = set(_ALL_CAPS) - keep
    if dropped:
        changed = True
        while changed:
            changed = False
            for row in raw["capabilities"]:
                cid = row["id"]
                if cid not in dropped and dropped.intersection(row.get("dependencies", ())):
                    dropped.add(cid)
                    changed = True
    existing = [c for c in raw["capabilities"] if c["id"] not in set(_ALL_CAPS) and c["id"] not in dropped]
    added = [_cap_entry(cid) for cid in _ALL_CAPS if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return _build_registry(include_caps=tuple(c for c in _ALL_CAPS if c != cap_id))


class TestP2WireB37Compiler(unittest.TestCase):
    """Compiler discovery, exact compilation, program generation, and fail-closed tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_b37_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        wired_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_b37":
                wired_faces.update(handler.face_names)
        expected_faces = {
            MAGMA_OPUS_NAME,
            MANA_CHARGED_DRAGON_NAME,
            MANAFORM_HELLKITE_NAME,
            MANIFOLD_INSIGHTS_NAME,
            MARSHLAND_BLOODCASTER_NAME,
        }
        self.assertFalse(any(MARVO_DEEP_OPERATIVE_NAME in handler.face_names for handler in handlers))
        self.assertEqual(wired_faces, expected_faces)

    def test_p2_wire_b37_all_cards_compile_exact(self) -> None:
        expected_templates = {
            MAGMA_OPUS_NAME: {MAGMA_OPUS_TEMPLATE_ID},
            MANA_CHARGED_DRAGON_NAME: {MANA_CHARGED_DRAGON_TEMPLATE_ID},
            MANAFORM_HELLKITE_NAME: {MANAFORM_HELLKITE_TEMPLATE_ID},
            MANIFOLD_INSIGHTS_NAME: {MANIFOLD_INSIGHTS_TEMPLATE_ID},
            MARSHLAND_BLOODCASTER_NAME: {MARSHLAND_BLOODCASTER_TEMPLATE_ID},
            MARVO_DEEP_OPERATIVE_NAME: {MARVO_CLASH_TEMPLATE_ID, MARVO_WIN_CLASH_TEMPLATE_ID},
        }
        for name, oid in P2_B37_ORACLE_IDS.items():
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, (), msg=name)
            for face in ir.faces:
                self.assertTrue(face.exact, msg=name)
                self.assertEqual(face.residuals, (), msg=name)
            if name == MARVO_DEEP_OPERATIVE_NAME:
                from quorune.rules.clash import (
                    CLASH_ATTACK_CONDITION, CLASH_WIN_CONDITION, clash_win_instructions, defender_clash_effect,
                )

                attack, win = ir.faces[0].nodes
                for node, event, template, condition, effects in (
                    (attack, "creature.attacks", MARVO_CLASH_TEMPLATE_ID, CLASH_ATTACK_CONDITION,
                     (defender_clash_effect(),)),
                    (win, "clash.won", MARVO_WIN_CLASH_TEMPLATE_ID, CLASH_WIN_CONDITION,
                     clash_win_instructions()),
                ):
                    self.assertTrue(node.exact and node.lowerable)
                    self.assertEqual(("triggered_ability", "battlefield", event, template),
                                     (node.kind, node.active_zone, node.event, node.template_id))
                    self.assertEqual(condition, node.event_condition)
                    self.assertEqual(effects, node.effects)
                    self.assertIsNone(node.target_schema)
                    self.assertIn(P2_B37_CAPABILITIES[name], node.capability_dependencies)
                    self.assertIn(MARVO_DEEP_OPERATIVE_CAPABILITY, node.capability_dependencies)
                    self.assertIn("cr-701-30-clash", node.mechanics)
                self.assertIn("casting.resolution.fixed_bounded_hand", win.capability_dependencies)
            elif name in expected_templates:
                templates = {
                    node.template_id
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id in expected_templates[name]
                }
                self.assertEqual(templates, expected_templates[name], msg=name)
                for face in ir.faces:
                    for node in face.nodes:
                        if node.template_id in expected_templates[name]:
                            self.assertFalse(node.lowerable, msg=f"{name}: {node.template_id}")
                            self.assertTrue(node.exact, msg=f"{name}: {node.template_id}")
                            self.assertEqual(
                                node.capability_dependencies,
                                (P2_B37_CAPABILITIES[name],),
                                msg=name,
                            )
            programs = generated_programs(
                self.catalog,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            if name == MARVO_DEEP_OPERATIVE_NAME:
                from quorune.rules.clash import clash_runtime_dependencies

                self.assertEqual([prog.event for prog in programs], ["creature.attacks", "clash.won"])
                for prog in programs:
                    self.assertTrue(clash_runtime_dependencies(prog))
            for prog in programs:
                self.assertEqual(prog.oracle_id, oid)
                self.assertIsInstance(prog.key, str)
                self.assertIsInstance(prog.label, str)
                self.assertIsInstance(prog.active_zone, str)
                self.assertIsInstance(prog.event, str)

    def test_p2_wire_b37_preserved_exact_nodes(self) -> None:
        mo_ir = compile_oracle_card(
            self.catalog.by_oracle_id(P2_B37_ORACLE_IDS[MAGMA_OPUS_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        mo_discard = mo_ir.faces[0].nodes[1]
        self.assertEqual(mo_discard.template_id, "create-fixed-treasure-token-v1")
        self.assertTrue(mo_discard.exact)
        self.assertTrue(mo_discard.lowerable)

        for name in (MANA_CHARGED_DRAGON_NAME, MANAFORM_HELLKITE_NAME, MARSHLAND_BLOODCASTER_NAME):
            ir = compile_oracle_card(
                self.catalog.by_oracle_id(P2_B37_ORACLE_IDS[name]),
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            kw_node = ir.faces[0].nodes[0]
            self.assertEqual(kw_node.template_id, "printed-keyword-list-v1", msg=name)
            self.assertTrue(kw_node.exact, msg=name)
            self.assertTrue(kw_node.lowerable, msg=name)

        melek_ir = compile_oracle_card(
            self.catalog.by_oracle_id(P2_B37_ORACLE_IDS[MELEK_IZZET_PARAGON_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            [n.template_id for n in melek_ir.faces[0].nodes],
            [
                "reveal-own-library-top-v1",
                "cast-library-top-public-query-v1",
                "fixed-typed-effect-spell-cast-trigger-v1",
            ],
        )
        self.assertTrue(all(n.exact and n.lowerable for n in melek_ir.faces[0].nodes))

    def test_p2_wire_b37_fail_closed_none_registry(self) -> None:
        for name, cap_id in P2_B37_CAPABILITIES.items():
            record = self.catalog.by_oracle_id(P2_B37_ORACLE_IDS[name])
            ir = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {
                b
                for face in ir.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertTrue(
                f"capability:missing:{cap_id}" in blockers or f"capability:{cap_id}" in blockers,
                msg=f"{name}: {blockers}",
            )

    def test_p2_wire_b37_fail_closed_missing_capability(self) -> None:
        for name, cap_id in P2_B37_CAPABILITIES.items():
            reg_missing = _registry_without_cap(cap_id)
            record = self.catalog.by_oracle_id(P2_B37_ORACLE_IDS[name])
            ir = compile_oracle_card(
                record,
                capability_registry=reg_missing,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {
                b
                for face in ir.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers, msg=f"{name}: {blockers}")


class TestP2WireB37Rulings(unittest.TestCase):
    """Official Scryfall rulings behavioral verification for all 7 cards."""

    def test_p2_wire_b37_magma_opus_rulings(self) -> None:
        ok, err = validate_magma_opus_targets({"c1": 2, "c2": 2}, ("c1", "l1"))
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertFalse(validate_magma_opus_targets({"c1": 2, "c2": 1}, ("c1", "l1"))[0])
        self.assertFalse(validate_magma_opus_targets({"c1": 4}, ("c1", "c1"))[0])

        fizzled = resolve_magma_opus("mo-1", "p1", {"c1": 4}, ("l1", "l2"), (), ())
        self.assertTrue(fizzled["fizzled"])
        self.assertEqual(fizzled["tokens_created"], [])
        self.assertEqual(fizzled["cards_drawn"], 0)

        partial = resolve_magma_opus("mo-2", "p1", {"c1": 2, "c2": 2}, ("c1", "l2"), ("c1",), ("c1", "l2"))
        self.assertFalse(partial["fizzled"])
        self.assertEqual(partial["damage_dealt"], {"c1": 2})
        self.assertEqual(partial["tapped_permanents"], ["c1", "l2"])
        self.assertEqual(partial["cards_drawn"], 2)

        treasure = activate_magma_opus_treasure("mo-3", "p1", "hand", ("U", "R"))
        self.assertEqual(treasure["tokens_created"][0]["name"], "Treasure")
        with self.assertRaises(ValueError):
            activate_magma_opus_treasure("mo-4", "p1", "graveyard", ("U", "R"))

    def test_p2_wire_b37_manifold_insights_and_dragon_rulings(self) -> None:
        dragon = resolve_mana_charged_dragon_trigger(
            "mcd-1",
            "p2",
            ("p1", "p2", "p3"),
            "attack",
            {"p2": 2, "p3": 1, "p1": 3},
        )
        self.assertTrue(dragon["triggered"])
        self.assertEqual([e["seat"] for e in dragon["payments_in_order"]], ["p2", "p3", "p1"])
        self.assertEqual(dragon["power_bonus"], 6)
        self.assertEqual(dragon["resulting_power"], 11)

        lib = [{"id": f"n{i}", "type_line": "Instant"} for i in range(4)] + [
            {"id": f"l{i}", "type_line": "Basic Land — Island"} for i in range(8)
        ]
        mi = resolve_manifold_insights(
            "mi-1",
            "p1",
            ("p1", "p2", "p3"),
            lib,
            {"p2": "n0", "p3": "n2"},
            rng_seed=42,
        )
        self.assertEqual(mi["opponent_order"], ["p2", "p3"])
        self.assertEqual(mi["revealed_count"], 10)
        self.assertEqual(mi["to_hand_ids"], ["n0", "n2"])

        shortage_lib = [{"id": "n0", "type_line": "Sorcery"}] + [
            {"id": f"l{i}", "type_line": "Land"} for i in range(10)
        ]
        short = resolve_manifold_insights("mi-2", "p1", ("p1", "p2", "p3"), shortage_lib, {}, rng_seed=7)
        self.assertEqual(short["to_hand_ids"], ["n0"])

    def test_p2_wire_b37_marshland_bloodcaster_rulings(self) -> None:
        eff = activate_marshland_bloodcaster("mb-1", "p1", turn_number=3)
        declined, res_d = apply_marshland_bloodcaster_on_cast(
            eff, "p1", 4, 20, use_life_payment=False, turn_number=3
        )
        self.assertFalse(declined.active)
        self.assertTrue(res_d["consumed"])

        eff2 = activate_marshland_bloodcaster("mb-2", "p1", turn_number=3)
        consumed, res_x = apply_marshland_bloodcaster_on_cast(
            eff2, "p1", 5, 20, use_life_payment=True, has_x_in_cost=True, turn_number=3
        )
        self.assertFalse(consumed.active)
        self.assertTrue(res_x["forced_x_zero"])
        self.assertEqual(res_x["remaining_life"], 15)

        with self.assertRaises(ValueError):
            apply_marshland_bloodcaster_on_cast(
                eff2, "p1", 3, 20, use_life_payment=True, using_other_alternative_cost=True, turn_number=3
            )

    def test_p2_wire_b37_marvo_and_manaform_rulings(self) -> None:
        free_tok = resolve_manaform_hellkite_trigger(
            "mh-1", "p1", "p1", {"type_line": "Sorcery"}, actual_mana_spent=0, current_turn=2
        )
        self.assertTrue(free_tok["triggered"])
        self.assertEqual(free_tok["token"]["characteristics"]["power"], "0")
        self.assertTrue(free_tok["token"]["dies_to_zero_toughness_sba"])
        exiled = resolve_manaform_end_step_exile(
            free_tok["delayed_trigger"], (free_tok["token"]["token_id"],), "end_step"
        )
        self.assertEqual(exiled["exiled_token_id"], free_tok["token"]["token_id"])

        clash = resolve_clash(
            "p1",
            "p2",
            [{"id": "a", "mana_value": 6}, {"id": "a2", "mana_value": 1}],
            [{"id": "b", "mana_value": 3}],
            attacker_placement="bottom",
            defender_placement="top",
        )
        self.assertEqual(clash["winner"], "p1")
        self.assertEqual(clash["attacker_library_ids"], ["a2", "a"])

        marvo = resolve_marvo_win_clash_trigger(
            "mv-1",
            "p1",
            clash["winner"],
            [{"id": "s8", "name": "Big Spell", "type_line": "Sorcery", "mana_value": 8}],
            cast_card_id="s8",
        )
        self.assertEqual(marvo["cards_drawn"], 1)
        self.assertEqual(marvo["free_cast"]["card_id"], "s8")

    def test_p2_wire_b37_melek_rulings(self) -> None:
        top = melek_public_top_card([{"id": "c1", "name": "Lightning Bolt", "type_line": "Instant"}])
        self.assertEqual(top["id"], "c1")
        self.assertEqual(
            can_cast_from_top_with_melek(
                {"type_line": "Sorcery"},
                is_controller_turn=False,
                phase="main_1",
                stack_empty=True,
                has_priority=True,
            ),
            (False, "sorcery_requires_own_turn"),
        )
        self.assertEqual(
            can_cast_from_top_with_melek(
                {"type_line": "Instant"},
                is_controller_turn=True,
                phase="main_1",
                stack_empty=True,
                has_priority=True,
                action="cycle",
            ),
            (False, "not_in_hand_cannot_perform_action"),
        )
        from_hand = resolve_melek_copy_trigger(
            "mk-1", "p1", {"name": "Opt", "type_line": "Instant"}, cast_from_zone="hand"
        )
        self.assertFalse(from_hand["triggered"])
        from_lib = resolve_melek_copy_trigger(
            "mk-2",
            "p1",
            {"name": "Bolt", "type_line": "Instant"},
            cast_from_zone="library",
            original_targets=("p2",),
            new_targets=("p3",),
            legal_target_set=("p2", "p3"),
            x_value=2,
            modes=("mode1",),
            additional_costs_snapshot={"sac_power": 3},
        )
        self.assertTrue(from_lib["triggered"])
        self.assertFalse(from_lib["copy_is_cast"])
        self.assertEqual(from_lib["targets"], ["p3"])
        self.assertEqual(from_lib["x_value"], 2)


if __name__ == "__main__":
    unittest.main()
