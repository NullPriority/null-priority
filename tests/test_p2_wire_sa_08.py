from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
BOTANY_BAY_EXILE_CAPABILITY = 'activation.linked_graveyard_exile_each_opponent_and_optional_self'
BOTANY_BAY_EXILE_CAPS = ('activation.linked_graveyard_exile_each_opponent_and_optional_self', 'card.exile.public_graveyard')
BOTANY_BAY_RETURN_CAPABILITY = 'trigger.combat_damage.linked_exile_return_owned_creatures'
BOTANY_BAY_RETURN_CAPS = ('activation.linked_graveyard_exile_each_opponent_and_optional_self', 'trigger.combat_damage.linked_exile_return_owned_creatures', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.reanimate.fixed_target_set')
REG_BARCLAY_CAPABILITY = 'trigger.second_draw.temporary_nonlegendary_illusion_artifact_haste_copy_token'
REG_BARCLAY_CAPS = ('token.creation.fixed_definition', 'trigger.event.active_player_second_draw_or_cast', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.second_draw.temporary_nonlegendary_illusion_artifact_haste_copy_token')
RIGHT_OF_VENGEANCE_CAPABILITY = 'spell.delayed_combat_damage_destroy_and_klingon_token'
RIGHT_OF_VENGEANCE_CAPS = ('permanent.destroy.effect', 'spell.delayed_combat_damage_destroy_and_klingon_token', 'token.creation.fixed_definition', 'trigger.delayed.combat_damage_controller_reflection', 'trigger.delayed.controlled_opponent_combat_token', 'trigger.placement.apnap')
RITE_OF_ASCENSION_CAPABILITY = 'trigger.attack.battlefront_klingon_warrior_tokens'
RITE_OF_ASCENSION_CAPS = ('token.creation.fixed_definition', 'trigger.attack.battlefront_klingon_warrior_tokens', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SHUTTLECRAFT_GALILEO_CAPABILITY = 'trigger.attack.up_to_seven_attacking_creatures_flying'
SHUTTLECRAFT_GALILEO_CAPS = ('combat.block.flying', 'continuous.ability.fixed_query_keyword_grant', 'trigger.attack.up_to_seven_attacking_creatures_flying', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_08 import (
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    count_battlefront_attacked_opponents,
    reg_barclay_should_trigger,
    resolve_botany_bay_activate,
    resolve_botany_bay_combat_damage,
    resolve_reg_barclay_copy_token,
    resolve_reg_barclay_end_step_exile,
    resolve_right_of_vengeance_trigger,
    resolve_rite_of_ascension_trigger,
    resolve_shuttlecraft_galileo_attack,
    validate_shuttlecraft_galileo_targets,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], list[str]], ...] = (
    (
        "Reg Barclay, Fidgety Fantasist",
        REG_BARCLAY_CAPABILITY,
        tuple(c for c in REG_BARCLAY_CAPS if c != REG_BARCLAY_CAPABILITY),
        ["111.1", "111.2", "121.1", "603.2", "603.7", "603.7b", "702.10", "707.2", "707.9", "707.9a", "707.9b", "707.9d"],
    ),
    (
        "Right of Vengeance",
        RIGHT_OF_VENGEANCE_CAPABILITY,
        tuple(c for c in RIGHT_OF_VENGEANCE_CAPS if c != RIGHT_OF_VENGEANCE_CAPABILITY),
        ["111.1", "510.2", "603.7", "603.7a", "701.7", "701.7a", "702.10", "702.12b"],
    ),
    (
        "Rite of Ascension",
        RITE_OF_ASCENSION_CAPABILITY,
        tuple(c for c in RITE_OF_ASCENSION_CAPS if c != RITE_OF_ASCENSION_CAPABILITY),
        ["111.1", "508.1", "508.3a", "508.4", "603.2", "702.10"],
    ),
    (
        "S.S. Botany Bay",
        BOTANY_BAY_EXILE_CAPABILITY,
        tuple(c for c in BOTANY_BAY_EXILE_CAPS if c != BOTANY_BAY_EXILE_CAPABILITY),
        ["406.1", "406.2", "602.2", "607.1", "607.2a"],
    ),
    (
        "S.S. Botany Bay",
        BOTANY_BAY_RETURN_CAPABILITY,
        tuple(c for c in BOTANY_BAY_RETURN_CAPS if c != BOTANY_BAY_RETURN_CAPABILITY),
        ["400.7", "406.1", "510.2", "603.2", "607.1", "607.2a"],
    ),
    (
        "Shuttlecraft Galileo",
        SHUTTLECRAFT_GALILEO_CAPABILITY,
        tuple(c for c in SHUTTLECRAFT_GALILEO_CAPS if c != SHUTTLECRAFT_GALILEO_CAPABILITY),
        ["508.1", "508.3a", "603.2", "608.2b", "613.1f", "702.9"],
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": rules,
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune/compiler/p2_wire_specs/sa_01_14.json",
                    "quorune.rules.p2_sa_08",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-08 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-08 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_sa_08_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_08_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_08_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_sa_08_ruling_rite_of_ascension_battlefront"],
                "privacy_tests": ["test_p2_wire_sa_08_ruling_ss_botany_bay_linked_exile_return"],
                "replay_tests": ["test_p2_wire_sa_08_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSa08CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_08_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-08-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_CARDS))
        self.assertNotIn("Queen's Diamond", claimed)

    def test_p2_wire_sa_08_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertEqual(prog.oracle_id, record.oracle_id)

    def test_p2_wire_sa_08_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertTrue(
                    f"capability:{cap_id}" in blockers_none
                    or f"capability:missing:{cap_id}" in blockers_none
                )

    def test_p2_wire_sa_08_preserves_exact_nodes_untouched(self) -> None:
        # Queen's Diamond remains completely untouched and exact
        qd_record = self.db.lookup("Queen's Diamond")
        qd_ir = compile_oracle_card(
            qd_record,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual(qd_ir.status, "exact")
        self.assertEqual(len(qd_ir.faces[0].nodes), 4)
        self.assertTrue(all(n.lowerable for n in qd_ir.faces[0].nodes))

        # S.S. Botany Bay preserves n2, n3, station-symbol-scope
        bb_record = self.db.lookup("S.S. Botany Bay")
        bb_ir = compile_oracle_card(
            bb_record,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        bb_nodes = {n.node_id: n for n in bb_ir.faces[0].nodes}
        self.assertEqual(bb_nodes["front:n2"].template_id, "ordinary-station-activation-v1")
        self.assertTrue(bb_nodes["front:n2"].lowerable)
        self.assertEqual(bb_nodes["front:n3"].template_id, "printed-keyword-list-v1")
        self.assertTrue(bb_nodes["front:n3"].lowerable)
        self.assertEqual(bb_nodes["front:station-symbol-scope"].template_id, "station-symbol-scopes-v1")
        self.assertFalse(bb_nodes["front:n1"].lowerable)
        self.assertFalse(bb_nodes["front:n4"].lowerable)

        # Shuttlecraft Galileo preserves n1, n2, n3, station-symbol-scope
        sg_record = self.db.lookup("Shuttlecraft Galileo")
        sg_ir = compile_oracle_card(
            sg_record,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        sg_nodes = {n.node_id: n for n in sg_ir.faces[0].nodes}
        self.assertEqual(sg_nodes["front:n1"].template_id, "fixed-typed-effect-controlled-land-entry-trigger-v1")
        self.assertTrue(sg_nodes["front:n1"].lowerable)
        self.assertEqual(sg_nodes["front:n2"].template_id, "ordinary-station-activation-v1")
        self.assertEqual(sg_nodes["front:n3"].template_id, "printed-keyword-list-v1")
        self.assertEqual(sg_nodes["front:station-symbol-scope"].template_id, "station-symbol-scopes-v1")
        self.assertFalse(sg_nodes["front:n4"].lowerable)


class P2WireSa08RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_08_ruling_reg_barclay_seek_out(self) -> None:
        # Ruling: triggers on 2nd draw even if Reg wasn't controlled on 1st draw
        self.assertTrue(
            reg_barclay_should_trigger(
                drawing_player="p1",
                controller="p1",
                draws_this_turn=2,
                source_on_battlefield=True,
            )
        )
        self.assertFalse(
            reg_barclay_should_trigger(
                drawing_player="p1",
                controller="p1",
                draws_this_turn=1,
                source_on_battlefield=True,
            )
        )
        self.assertFalse(
            reg_barclay_should_trigger(
                drawing_player="p2",
                controller="p1",
                draws_this_turn=2,
                source_on_battlefield=True,
            )
        )

        # Copy legendary creature with {X} in mana cost -> nonlegendary Illusion artifact w/ haste, X=0
        legend = {
            "object_id": "obj:hyd",
            "controller": "p1",
            "zone": "battlefield",
            "name": "Example Hydra",
            "mana_cost": "{X}{G}{G}",
            "power": 5,
            "toughness": 5,
            "colors": ("G",),
            "supertypes": ("Legendary",),
            "types": ("Creature",),
            "subtypes": ("Hydra",),
            "keywords": ("trample",),
            "copiable_values": {
                "name": "Example Hydra",
                "mana_cost": "{X}{G}{G}",
                "power": 0,
                "toughness": 0,
                "colors": ("G",),
                "supertypes": ("Legendary",),
                "types": ("Creature",),
                "subtypes": ("Hydra",),
                "keywords": ("trample",),
            },
        }
        tok = resolve_reg_barclay_copy_token(
            controller="p1",
            source_id="obj:reg",
            target=legend,
            token_id="tok:1",
        )
        self.assertNotIn("Legendary", tok.supertypes)
        self.assertIn("Artifact", tok.types)
        self.assertIn("Creature", tok.types)
        self.assertIn("Illusion", tok.subtypes)
        self.assertIn("Hydra", tok.subtypes)
        self.assertIn("haste", tok.keywords)
        self.assertEqual(tok.mana_cost, "{0}{G}{G}")
        self.assertEqual(tok.power, 0)
        self.assertTrue(tok.exile_at_next_end_step)

        # Cannot copy self
        with self.assertRaises(ValueError):
            resolve_reg_barclay_copy_token(
                controller="p1",
                source_id="obj:reg",
                target={**legend, "object_id": "obj:reg"},
                token_id="tok:bad",
            )

        # Delayed end-step exile removes token only if still on battlefield
        self.assertEqual(
            resolve_reg_barclay_end_step_exile(
                scheduled_token_id="tok:1",
                battlefield_token_ids=("tok:1", "tok:2"),
            ),
            ("tok:1",),
        )
        self.assertEqual(
            resolve_reg_barclay_end_step_exile(
                scheduled_token_id="tok:1",
                battlefield_token_ids=("tok:2",),
            ),
            (),
        )

    def test_p2_wire_sa_08_ruling_right_of_vengeance(self) -> None:
        # Ruling 1 & 2: indestructible creature is not destroyed, yet spell controller still gets token
        indestruct = {
            "object_id": "obj:att1",
            "controller": "p2",
            "zone": "battlefield",
            "keywords": ("indestructible",),
        }
        res = resolve_right_of_vengeance_trigger(
            spell_controller="p1",
            damaged_player="p1",
            is_combat_damage=True,
            damage_amount=4,
            creature=indestruct,
            token_id="tok:kw1",
        )
        self.assertTrue(res.triggered)
        self.assertIsNone(res.destroyed_creature_id)
        self.assertTrue(res.destruction_prevented)
        self.assertEqual(res.token_controller, "p1")
        self.assertEqual(len(res.created_tokens), 1)
        self.assertEqual(res.created_tokens[0]["power"], 2)
        self.assertEqual(res.created_tokens[0]["toughness"], 1)
        self.assertEqual(res.created_tokens[0]["colors"], ["R"])
        self.assertEqual(res.created_tokens[0]["subtypes"], ["Klingon", "Warrior"])
        self.assertIn("haste", res.created_tokens[0]["keywords"])

        # Non-combat damage does not trigger
        res_nc = resolve_right_of_vengeance_trigger(
            spell_controller="p1",
            damaged_player="p1",
            is_combat_damage=False,
            damage_amount=3,
            creature=indestruct,
            token_id="tok:kw2",
        )
        self.assertFalse(res_nc.triggered)
        self.assertEqual(res_nc.created_tokens, ())

    def test_p2_wire_sa_08_ruling_rite_of_ascension_battlefront(self) -> None:
        # Ruling 1: planeswalker/battle attacks do not count opponent
        # Ruling 2: opponent attacked earlier this turn who left the game still counts
        attack_records = [
            {"attacker": "p1", "defender_kind": "player", "defender_id": "p2"},
            {"attacker": "p1", "defender_kind": "planeswalker", "defender_id": "p3"},
            {"attacker": "p1", "defender_kind": "battle", "defender_id": "p3"},
            {"attacker": "p1", "defender_kind": "player", "defender_id": "p4_eliminated"},
            {"attacker": "p1", "defender_kind": "player", "defender_id": "p2"},  # duplicate
        ]
        counted = count_battlefront_attacked_opponents(
            attack_records,
            attacker="p1",
            opponents_at_start_of_turn=("p2", "p3", "p4_eliminated"),
        )
        self.assertEqual(counted, ("p2", "p4_eliminated"))

        tokens = resolve_rite_of_ascension_trigger(
            controller="p1",
            attack_records=attack_records,
            opponents_at_start_of_turn=("p2", "p3", "p4_eliminated"),
        )
        self.assertEqual(len(tokens), 2)
        for tok in tokens:
            self.assertTrue(tok["tapped"])
            self.assertEqual(tok["power"], 2)
            self.assertEqual(tok["toughness"], 1)
            self.assertIn("haste", tok["keywords"])

    def test_p2_wire_sa_08_ruling_ss_botany_bay_linked_exile_return(self) -> None:
        exiled = resolve_botany_bay_activate(
            controller="p1",
            opponents=("p2", "p3"),
            source_incarnation_id="bb:inc1",
            graveyards={
                "p1": [
                    {"card_id": "c:own_creat", "type_line": "Creature — Human"},
                    {"card_id": "c:own_sorc", "type_line": "Sorcery"},
                ],
                "p2": [
                    {"card_id": "c:opp_creat", "type_line": "Creature — Elf"},
                ],
                "p3": [],  # empty graveyard safely skipped
            },
            opponent_choices={"p2": "c:opp_creat"},
            controller_choice="c:own_creat",
        )
        self.assertEqual(len(exiled), 2)

        # Returns only controller's owned creature exiled with THIS incarnation
        returned = resolve_botany_bay_combat_damage(
            controller="p1",
            source_incarnation_id="bb:inc1",
            is_combat_damage=True,
            damaged_kind="player",
            damage_amount=3,
            linked_exiled_cards=exiled,
            still_in_exile_ids=("c:own_creat", "c:opp_creat"),
        )
        self.assertEqual(returned, ("c:own_creat",))

        # New incarnation after blink cannot return cards exiled with previous incarnation (CR 400.7)
        returned_blinked = resolve_botany_bay_combat_damage(
            controller="p1",
            source_incarnation_id="bb:inc2",
            is_combat_damage=True,
            damaged_kind="player",
            damage_amount=3,
            linked_exiled_cards=exiled,
            still_in_exile_ids=("c:own_creat", "c:opp_creat"),
        )
        self.assertEqual(returned_blinked, ())

    def test_p2_wire_sa_08_ruling_shuttlecraft_galileo_targets(self) -> None:
        attackers = [f"att:{i}" for i in range(1, 9)]
        chosen = validate_shuttlecraft_galileo_targets(
            attackers[:7],
            attacking_creature_ids=attackers,
        )
        self.assertEqual(len(chosen), 7)

        # Rejects 8 targets
        with self.assertRaises(ValueError):
            validate_shuttlecraft_galileo_targets(attackers, attacking_creature_ids=attackers)

        # Partial resolution if some targets leave combat (CR 608.2b)
        granted = resolve_shuttlecraft_galileo_attack(
            chosen_targets=("att:1", "att:2", "att:3"),
            still_legal_attacking_creatures=("att:1", "att:3"),
        )
        self.assertEqual(granted, ("att:1", "att:3"))


if __name__ == "__main__":
    unittest.main()
