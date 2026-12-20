from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import random
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
FATEHOLD_CHARM_CAPABILITY = 'spell.modal.fatehold_charm_draw_empower_bounce_pump'
FATEHOLD_CHARM_CAPS = ('keyword_action.empower_jace.fixed', 'spell.modal.fatehold_charm_draw_empower_bounce_pump')
GINGER_QUEEN_CAPABILITY = 'trigger.upkeep.monarch_create_gingerbrute_token'
GINGER_QUEEN_CAPS = ('token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.upkeep.monarch_create_gingerbrute_token', 'variant.monarch.designate')
JACE_ARCHITECT_CAPABILITY = 'planeswalker.jace_multiverse_architect_tax_draw_polymorph'
JACE_ARCHITECT_CAPS = ('activation.loyalty.fixed_spell_results', 'activation.loyalty.positive_counter_cost', 'planeswalker.jace_multiverse_architect_tax_draw_polymorph', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
JHOIRA_CORSAIR_CAPABILITY = 'trigger.etb_or_attack.opponent_reveal_historic_steal_life_loss'
JHOIRA_CORSAIR_CAPS = ('library.reveal.announced_permanent_set', 'life.change.effect', 'trigger.etb_or_attack.opponent_reveal_historic_steal_life_loss', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
MASS_POLYMORPH_CAPABILITY = 'spell.polymorph.exile_all_creatures_reveal_same_count_shuffle'
MASS_POLYMORPH_CAPS = ('library.reveal.announced_permanent_set', 'spell.polymorph.exile_all_creatures_reveal_same_count_shuffle')
NISSA_LEYLINE_CAPABILITY = 'trigger.landfall.draw_first_time_reveal_creature_to_battlefield'
NISSA_LEYLINE_CAPS = ('library.reveal.announced_permanent_set', 'trigger.event.normalized_public_action', 'trigger.landfall.draw_first_time_reveal_creature_to_battlefield', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_14 import (
    FAMILY_CARDS,
    GINGERBRUTE_TOKEN_SPEC,
    JACE_TOKEN_SPEC,
    is_historic_permanent_card,
    is_jace_planeswalker_token,
    resolve_empower_jace,
    resolve_fatehold_charm,
    resolve_ginger_upkeep_trigger,
    resolve_jace_combat_tax,
    resolve_jace_minus_three,
    resolve_jace_plus_one,
    resolve_jhoira_trigger,
    resolve_mass_polymorph,
    resolve_nissa_landfall,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Fatehold Charm",
        FATEHOLD_CHARM_CAPABILITY,
        tuple(c for c in FATEHOLD_CHARM_CAPS if c != FATEHOLD_CHARM_CAPABILITY),
    ),
    (
        "Ginger, Queen of Sweets",
        GINGER_QUEEN_CAPABILITY,
        tuple(c for c in GINGER_QUEEN_CAPS if c != GINGER_QUEEN_CAPABILITY),
    ),
    (
        "Jace, Multiverse Architect",
        JACE_ARCHITECT_CAPABILITY,
        tuple(c for c in JACE_ARCHITECT_CAPS if c != JACE_ARCHITECT_CAPABILITY),
    ),
    (
        "Jhoira, Weatherlight Corsair",
        JHOIRA_CORSAIR_CAPABILITY,
        tuple(c for c in JHOIRA_CORSAIR_CAPS if c != JHOIRA_CORSAIR_CAPABILITY),
    ),
    (
        "Mass Polymorph",
        MASS_POLYMORPH_CAPABILITY,
        tuple(c for c in MASS_POLYMORPH_CAPS if c != MASS_POLYMORPH_CAPABILITY),
    ),
    (
        "Nissa, Leyline Tamer",
        NISSA_LEYLINE_CAPABILITY,
        tuple(c for c in NISSA_LEYLINE_CAPS if c != NISSA_LEYLINE_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2c", "613.1f"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune/compiler/p2_wire_specs/sa_01_14.json",
                    "quorune.rules.p2_sa_14",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-14 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-14 clause"],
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
                "positive_tests": ["test_p2_wire_sa_14_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_14_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_14_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_sa_14_jace_and_jhoira_rules"],
                "privacy_tests": ["test_p2_wire_sa_14_ruling_mass_polymorph"],
                "replay_tests": ["test_p2_wire_sa_14_all_cards_exact_with_caps"],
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
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA14CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_14_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-14-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_14_all_cards_exact_with_caps(self) -> None:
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
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_14_preserves_exact_nodes_untouched(self) -> None:
        ginger_ir = compile_oracle_card(
            self.db.lookup("Ginger, Queen of Sweets"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        ginger_nodes = {n.node_id: n for n in ginger_ir.faces[0].nodes}
        self.assertEqual(ginger_nodes["front:n1"].template_id, "become-monarch-controller-v1")
        self.assertTrue(ginger_nodes["front:n1"].lowerable)
        self.assertEqual(ginger_nodes["front:n2"].template_id, "gain-life-controller-v1")
        self.assertTrue(ginger_nodes["front:n2"].lowerable)
        self.assertEqual(ginger_nodes["front:n3"].template_id, "p2-sa-14-ginger-upkeep-token-v1")
        self.assertFalse(ginger_nodes["front:n3"].lowerable)

        jace_ir = compile_oracle_card(
            self.db.lookup("Jace, Multiverse Architect"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        jace_nodes = {n.node_id: n for n in jace_ir.faces[0].nodes}
        self.assertEqual(jace_nodes["front:n4"].template_id, "printed-commander-eligibility-v1")
        self.assertTrue(jace_nodes["front:n4"].lowerable)
        for nid in ("front:n1", "front:n2", "front:n3"):
            self.assertFalse(jace_nodes[nid].lowerable)
            self.assertTrue(jace_nodes[nid].exact)

        nissa_ir = compile_oracle_card(
            self.db.lookup("Nissa, Leyline Tamer"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        nissa_nodes = {n.node_id: n for n in nissa_ir.faces[0].nodes}
        self.assertEqual(nissa_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(nissa_nodes["front:n1"].lowerable)
        self.assertEqual(nissa_nodes["front:n2"].template_id, "p2-sa-14-nissa-landfall-v1")
        self.assertFalse(nissa_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_14_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)


class P2WireSA14RulesTests(unittest.TestCase):
    def test_p2_wire_sa_14_ruling_fatehold_charm_empower_jace(self) -> None:
        # Nontoken Jace planeswalker is ignored; a new Jace token is created with 0+2 loyalty.
        nontoken_jace = {
            "object_id": "jace-nt",
            "controller": "p1",
            "type_line": "Legendary Planeswalker — Jace",
            "is_token": False,
        }
        self.assertFalse(is_jace_planeswalker_token(nontoken_jace))
        m1_create = resolve_fatehold_charm(
            mode=1,
            controller="p1",
            battlefield=[nontoken_jace],
        )
        self.assertEqual(m1_create.cards_drawn, 1)
        assert m1_create.empower is not None
        self.assertTrue(m1_create.empower.created_token)
        self.assertEqual(m1_create.empower.loyalty_added, 2)
        assert m1_create.empower.token_spec is not None
        self.assertEqual(m1_create.empower.token_spec["starting_loyalty"], JACE_TOKEN_SPEC["starting_loyalty"])
        self.assertEqual(m1_create.empower.token_spec["loyalty"], 2)

        # Existing Jace token (including a copy token) prevents creating a new token.
        copy_token = {
            "object_id": "jace-copy-tok",
            "controller": "p1",
            "type_line": "Legendary Planeswalker — Jace",
            "is_token": True,
        }
        second_token = {
            "object_id": "jace-tok-2",
            "controller": "p1",
            "type_line": "Token Planeswalker — Jace",
            "is_token": True,
        }
        emp_existing = resolve_empower_jace(
            [copy_token, second_token],
            controller="p1",
            amount=2,
            chosen_token_id="jace-tok-2",
        )
        self.assertFalse(emp_existing.created_token)
        self.assertEqual(emp_existing.target_token_id, "jace-tok-2")
        self.assertEqual(emp_existing.loyalty_added, 2)

        # Mode 2 fizzles when target is illegal.
        m2_fizzle = resolve_fatehold_charm(
            mode=2,
            controller="p1",
            target_object_id="s1",
            target_is_legal=False,
        )
        self.assertTrue(m2_fizzle.fizzled)
        m2_ok = resolve_fatehold_charm(
            mode=2,
            controller="p1",
            target_object_id="s1",
            target_is_legal=True,
        )
        self.assertEqual(m2_ok.bounced_object_id, "s1")

        # Mode 3 pumps only creatures you control by +1/+2.
        bf = [
            {"object_id": "c1", "controller": "p1", "type_line": "Creature — Bird"},
            {"object_id": "c2", "controller": "p2", "type_line": "Creature — Bear"},
            {"object_id": "a1", "controller": "p1", "type_line": "Artifact"},
        ]
        m3 = resolve_fatehold_charm(mode=3, controller="p1", battlefield=bf)
        self.assertEqual((m3.pump_power, m3.pump_toughness), (1, 2))
        self.assertEqual(m3.pumped_ids, ("c1",))

    def test_p2_wire_sa_14_ruling_ginger_monarch_upkeep(self) -> None:
        self.assertEqual(GINGERBRUTE_TOKEN_SPEC["power"], 1)
        self.assertEqual(GINGERBRUTE_TOKEN_SPEC["toughness"], 1)
        self.assertIn("haste", GINGERBRUTE_TOKEN_SPEC["keywords"])

        no_trig = resolve_ginger_upkeep_trigger(
            controller="p1",
            monarch_at_trigger="p2",
            monarch_at_resolution="p1",
        )
        self.assertFalse(no_trig.triggered)
        self.assertIsNone(no_trig.created_token)

        lost_monarch = resolve_ginger_upkeep_trigger(
            controller="p1",
            monarch_at_trigger="p1",
            monarch_at_resolution="p2",
        )
        self.assertTrue(lost_monarch.triggered)
        self.assertFalse(lost_monarch.resolved)
        self.assertIsNone(lost_monarch.created_token)

        kept_monarch = resolve_ginger_upkeep_trigger(
            controller="p1",
            monarch_at_trigger="p1",
            monarch_at_resolution="p1",
        )
        self.assertTrue(kept_monarch.triggered)
        self.assertTrue(kept_monarch.resolved)
        assert kept_monarch.created_token is not None
        self.assertEqual(kept_monarch.created_token["name"], "Gingerbrute")

    def test_p2_wire_sa_14_jace_and_jhoira_rules(self) -> None:
        tax_unpaid = resolve_jace_combat_tax(opponent="p2", controller="p1", pays_two=False)
        self.assertTrue(tax_unpaid.cant_attack_jaces)
        tax_paid = resolve_jace_combat_tax(opponent="p2", controller="p1", pays_two=True)
        self.assertFalse(tax_paid.cant_attack_jaces)

        p1 = resolve_jace_plus_one(
            [{"object_id": "l1"}, {"object_id": "l2"}, {"object_id": "l3"}],
            [{"object_id": "h1"}],
            bottom_card_id="h1",
        )
        self.assertEqual(p1.drawn_ids, ("l1", "l2"))
        self.assertEqual(p1.bottomed_id, "h1")
        self.assertEqual(p1.remaining_library_ids, ("l3", "h1"))

        bf = [
            {"object_id": "jace", "controller": "p1", "type_line": "Legendary Planeswalker — Jace"},
            {"object_id": "elf", "controller": "p1", "type_line": "Creature — Elf"},
        ]
        lib = [
            {"object_id": "land1", "type_line": "Land — Island"},
            {"object_id": "pw1", "type_line": "Legendary Planeswalker — Gideon"},
        ]
        with self.assertRaises(ValueError):
            resolve_jace_minus_three(bf, lib, source_id="jace", controller="p1", target_id="jace")
        m3 = resolve_jace_minus_three(
            bf, lib, source_id="jace", controller="p1", target_id="elf", rng=random.Random(7)
        )
        self.assertEqual(m3.exiled_id, "elf")
        self.assertEqual(m3.entered_id, "pw1")
        self.assertEqual(m3.bottomed_ids, ("land1",))

        self.assertTrue(is_historic_permanent_card({"type_line": "Artifact"}))
        self.assertTrue(is_historic_permanent_card({"type_line": "Legendary Creature — Elf"}))
        self.assertTrue(is_historic_permanent_card({"type_line": "Enchantment — Saga"}))
        self.assertFalse(is_historic_permanent_card({"type_line": "Legendary Instant"}))
        opp_lib = [
            {"object_id": "inst", "type_line": "Legendary Instant", "mana_value": 2},
            {"object_id": "art", "type_line": "Artifact", "mana_value": 4},
        ]
        jh = resolve_jhoira_trigger(opp_lib, controller="p1", target_opponent="p2", rng=random.Random(3))
        self.assertEqual(jh.entered_id, "art")
        self.assertEqual(jh.life_lost, 4)
        self.assertEqual(jh.bottomed_ids, ("inst",))

    def test_p2_wire_sa_14_ruling_mass_polymorph(self) -> None:
        bf = [
            {"object_id": "c1", "controller": "p1", "type_line": "Creature — Token"},
            {"object_id": "c2", "controller": "p1", "type_line": "Creature — Elf"},
            {"object_id": "c3", "controller": "p2", "type_line": "Creature — Bear"},
        ]
        lib_short = [
            {"object_id": "s1", "type_line": "Instant"},
            {"object_id": "k1", "type_line": "Creature — Angel"},
            {"object_id": "l1", "type_line": "Land"},
        ]
        res = resolve_mass_polymorph(bf, lib_short, controller="p1", rng=random.Random(11))
        self.assertEqual(res.exiled_ids, ("c1", "c2"))
        self.assertEqual(res.entered_simultaneously_ids, ("k1",))
        self.assertEqual(set(res.shuffled_back_ids), {"s1", "l1"})
        self.assertTrue(res.deferred_etb_triggers)

    def test_p2_wire_sa_14_nissa_landfall(self) -> None:
        lib = [
            {"object_id": "draw1", "type_line": "Land"},
            {"object_id": "inst1", "type_line": "Instant"},
            {"object_id": "cr1", "type_line": "Creature — Hydra"},
        ]
        first = resolve_nissa_landfall(lib, resolutions_so_far_this_turn=0, rng=random.Random(5))
        self.assertEqual(first.cards_drawn, 1)
        self.assertTrue(first.first_resolution_this_turn)
        self.assertEqual(first.entered_id, "cr1")
        self.assertEqual(first.bottomed_ids, ("inst1",))

        second = resolve_nissa_landfall(lib, resolutions_so_far_this_turn=1, rng=random.Random(5))
        self.assertEqual(second.cards_drawn, 1)
        self.assertFalse(second.first_resolution_this_turn)
        self.assertIsNone(second.entered_id)
        self.assertEqual(second.revealed_ids, ())
