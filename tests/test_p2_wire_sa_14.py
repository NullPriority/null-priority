from __future__ import annotations

import json
from pathlib import Path
import random
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap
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
from quorune.rules.exile_count_reveal import IMMEDIATE_DEPS as MASS_POLYMORPH_CAPS, IMMEDIATE_TEMPLATE
NISSA_LEYLINE_CAPABILITY = 'trigger.landfall.draw_first_time_reveal_creature_to_battlefield'
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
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
from p2_wire_compiler_assertions import (
    assert_wire_card_exact,
    assert_wire_card_missing_capability,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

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
)


class P2WireSA14CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_14_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-14-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS) - {
            "Mass Polymorph", "Nissa, Leyline Tamer", "Fatehold Charm", "Ginger, Queen of Sweets",
        })
        self.assertFalse(any("Ginger, Queen of Sweets" in handler.face_names for handler in handlers))
        self.assertFalse(any("Fatehold Charm" in handler.face_names for handler in handlers))
        self.assertNotIn("Mass Polymorph", claimed)
        self.assertNotIn("Nissa, Leyline Tamer", claimed)

    def test_p2_wire_sa_14_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_p2_wire_sa_14_preserves_exact_nodes_untouched(self) -> None:
        record = self.db.lookup("Mass Polymorph", fuzzy=False)
        options = dict(capability_registry=self.reg_with_caps, capability_profile="commander_review")
        ir = compile_oracle_card(record, **options)
        node, = ir.faces[0].nodes
        self.assertEqual((node.template_id, node.lowerable, node.exact), (IMMEDIATE_TEMPLATE, True, True))
        self.assertEqual(tuple(sorted(MASS_POLYMORPH_CAPS)), node.capability_dependencies)
        program, = generated_programs(self.db, record, **options)
        self.assertEqual((record.oracle_id, "spell:front"), (program.oracle_id, program.ability_id))
        self.assertEqual(IMMEDIATE_TEMPLATE, program.provenance["template_id"])

        from quorune.ability_fragments import ability_fragment_from_dict
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.token_creation_reflexive import empower_jace_instruction

        charm = self.db.lookup("Fatehold Charm", fuzzy=False)
        spell, surveil, draw = compile_oracle_card(charm, **options).faces[0].nodes
        self.assertTrue(all(node.exact and node.lowerable for node in (spell, surveil, draw)))
        self.assertEqual(("spell_ability", "stack", "resolve", ()),
                         (spell.kind, spell.active_zone, spell.event, spell.effects))
        self.assertRegex(spell.template_id, r"^fixed-nonrepeating-modal-[0-9a-f]{16}-v1$")
        self.assertTrue(set(FATEHOLD_CHARM_CAPS).issubset(spell.capability_dependencies))
        schema = spell.target_schema
        self.assertEqual((1, 1, 1), (schema["mode_count"], schema["min_modes"], schema["max_modes"]))
        self.assertEqual(("mode_1", "mode_2", "mode_3"), tuple(schema["modes"]))
        private_draw = {"op": "draw", "count": 1, "player": "$controller", "private": True}
        first, action = schema["modes"]["mode_1"]["effects"]
        self.assertEqual(private_draw, first)
        instruction = empower_jace_instruction(action)
        self.assertEqual(2, instruction.amount)
        fragments = thaw_value(instruction.token["ability_fragments"])
        self.assertEqual([-1, -3], [ability_fragment_from_dict(row).loyalty_delta for row in fragments])
        for child in (surveil, draw):
            self.assertEqual(("granted_activated_ability", "battlefield", "activate", 2),
                             (child.kind, child.active_zone, child.event, child.span.line))
        self.assertEqual(({"op": "surveil", "count": 1, "player": "$controller"},), surveil.effects)
        self.assertEqual((private_draw,), draw.effects)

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
        upkeep = ginger_nodes["front:n3"]
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.monarch_capability_shapes import (
            CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES, controller_monarch_upkeep_condition,
        )

        self.assertEqual("fixed-controller-monarch-upkeep-oracle-token-v1", upkeep.template_id)
        self.assertEqual(controller_monarch_upkeep_condition(), upkeep.event_condition)
        self.assertTrue(set(CONTROLLER_MONARCH_UPKEEP_DEPENDENCIES) <= set(upkeep.capability_dependencies))
        self.assertTrue({"intervening_condition", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(upkeep.runtime_coverage))
        self.assertTrue(upkeep.lowerable and upkeep.exact)
        self.assertEqual(upkeep.event, "step.begin")
        self.assertTrue(set(GINGER_QUEEN_CAPS) <= set(upkeep.capability_dependencies))
        self.assertEqual(len(upkeep.effects), 1)
        effect, = upkeep.effects
        self.assertEqual(effect["op"], "create_token")
        self.assertEqual(effect["name"], "Gingerbrute")
        self.assertEqual(effect["quantity"], 1)
        self.assertEqual(effect["controller"], "$controller")
        self.assertEqual(dict(effect["characteristics"]), {
            "oracle_token_reference_v1": "10b8d4c7-7553-4d76-b643-d98b80701e13",
        })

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
        from quorune.ability_resolution_ordinal import validate_first_ability_reveal

        landfall = nissa_nodes["front:n2"]
        self.assertEqual(landfall.template_id, "fixed-typed-effect-controlled-land-entry-trigger-v1")
        self.assertTrue(landfall.lowerable and landfall.exact)
        self.assertIn(NISSA_LEYLINE_CAPABILITY, landfall.capability_dependencies)
        draw, first = landfall.effects
        self.assertEqual("draw", draw["op"])
        child, = validate_first_ability_reveal(first)
        self.assertEqual("battlefield", child["selected_destination"])
        programs = generated_programs(self.db, self.db.lookup("Nissa, Leyline Tamer"),
                                      capability_registry=self.reg_with_caps, capability_profile="commander_review")
        self.assertCountEqual(["static:front:n1", "trigger:front:n2"], [program.ability_id for program in programs])

    def test_p2_wire_sa_14_fail_closed_without_caps_or_none(self) -> None:
        record = self.db.lookup("Nissa, Leyline Tamer")
        missing = registry_without_cap(_DEFAULT_REGISTRY_PATH, NISSA_LEYLINE_CAPABILITY)
        for registry, blocker in ((missing, "capability:missing:" + NISSA_LEYLINE_CAPABILITY),
                                  (None, "mechanic:fixed-typed-event-effect-trigger")):
            with self.subTest(card=record.name, missing=blocker):
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(next(node for node in ir.faces[0].nodes if node.node_id == "front:n2").exact)
                self.assertIn(blocker, {b for residual in ir.material_residuals for b in residual.blockers})

        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                assert_wire_card_missing_capability(
                    self, record, cap_id,
                    lambda: compile_oracle_card, lambda: (lambda missing_cap: registry_without_cap(_DEFAULT_REGISTRY_PATH, missing_cap)),
                )


    def test_controller_monarch_loads_printed_abilities_without_a_deck_copy(self):
        from common import register_current_fixture_programs
        from quorune.card_programs.validation import canonical_program_fingerprint, program_source_is_current
        from quorune.semantics import SemanticRegistry

        parent = self.db.lookup("Ginger, Queen of Sweets")
        child_id = "10b8d4c7-7553-4d76-b643-d98b80701e13"
        catalog = SemanticRegistry(include_builtin_packs=False)
        self.assertFalse(catalog.programs_for_oracle(child_id))
        register_current_fixture_programs(self.db, catalog, (parent,), capability_registry=self.reg_with_caps)
        children = catalog.programs_for_oracle(child_id)
        self.assertEqual(3, len(children))
        self.assertEqual({("continuous", "static:front:n1"), ("activate", "ability:ab2"),
                          ("activate", "ability:ab3")}, {(p.event, p.ability_id) for p in children})
        for child in children:
            self.assertEqual("trusted", child.trust_level)
            self.assertTrue(program_source_is_current(self.db, child))
            self.assertIsNotNone(canonical_program_fingerprint(catalog, child))
        trigger, = [p for p in catalog.programs_for_oracle(parent.oracle_id) if p.event == "step.begin"]
        self.assertIn("intervening_condition", trigger.coverage)
        self.assertIn(GINGER_QUEEN_CAPABILITY, trigger.capability_dependencies)
        self.assertEqual("trusted", trigger.trust_level)
        self.assertEqual("battlefield", trigger.active_zone)

    def test_controller_monarch_ambiguous_or_stale_child_denies_parent_registration(self):
        from dataclasses import replace
        from unittest.mock import patch
        from common import register_current_fixture_programs
        from quorune.fixed_token_production import FixedTokenProductionError
        from quorune.semantics import SemanticRegistry

        parent = self.db.lookup("Ginger, Queen of Sweets")
        card = self.db.lookup("Gingerbrute")
        other = replace(card, oracle_id=parent.oracle_id)
        for alternatives in ([card, other], [other], []):
            catalog = SemanticRegistry(include_builtin_packs=False)
            with patch.object(self.db, "search_card_names", return_value=alternatives):
                with self.assertRaises(FixedTokenProductionError):
                    register_current_fixture_programs(self.db, catalog, (parent,), capability_registry=self.reg_with_caps)
            self.assertFalse(catalog.programs_for_oracle(parent.oracle_id))

    def test_controller_monarch_catalog_consensus_cannot_replace_printed_source(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.validation import oracle_reference_token_record
        from quorune.fixed_token_production import FixedTokenProductionError

        child = self.db.lookup("Gingerbrute")
        self.assertEqual(child, oracle_reference_token_record(self.db))
        for change in ({"oracle_text": "Haste"}, {"power": "2"}, {"keywords": ()},
                       {"loyalty": "2"}, {"defense": "3"}, {"produced_mana": ("U",)},
                       {"oracle_id": self.db.lookup("Ginger, Queen of Sweets").oracle_id}):
            other = replace(child, **change)
            with (self.subTest(change=change),
                  patch.object(self.db, "by_oracle_id", return_value=other),
                  patch.object(self.db, "lookup", return_value=other),
                  patch.object(self.db, "search_card_names", return_value=[other])):
                with self.assertRaises(FixedTokenProductionError):
                    oracle_reference_token_record(self.db)

        rulings = list(self.db.rulings(child))
        rulings[0] = replace(rulings[0], oracle_id=self.db.lookup("Ginger, Queen of Sweets").oracle_id)
        with patch.object(self.db, "rulings", return_value=rulings):
            with self.assertRaises(FixedTokenProductionError):
                oracle_reference_token_record(self.db)

    def test_controller_monarch_source_contract_rejects_profile_and_name_drift(self):
        from dataclasses import asdict
        import json
        from unittest.mock import patch
        from quorune.compiler.fixed_token_production_templates import oracle_reference_token_template
        from quorune.fixed_token_production import (
            FixedTokenProductionError, PRINTED_TOKEN_REFERENCE, _printed_token_reference,
            oracle_reference_token_effect,
        )

        contract = asdict(PRINTED_TOKEN_REFERENCE)
        for delta in ({"power": "2"}, {"name": "Food"}, {"oracle_id": self.db.lookup("Ginger, Queen of Sweets").oracle_id},
                      {"battlefield_activations": ["ability:ab2"]}, {"source_rulings_hash": "0" * 64}):
            payload = json.dumps({**contract, **delta}).encode()
            with self.subTest(delta=delta), patch("pathlib.Path.read_bytes", return_value=payload):
                with self.assertRaises(FixedTokenProductionError):
                    _printed_token_reference()

        clause = "Create a Gingerbrute token."
        effect = oracle_reference_token_effect()
        self.assertEqual(effect, oracle_reference_token_template(clause).effect)
        with patch("quorune.fixed_token_production.oracle_reference_token_effect", return_value={**effect, "name": "Food"}):
            self.assertIsNone(oracle_reference_token_template(clause))

    def test_controller_monarch_activations_must_belong_to_the_bound_source(self):
        from types import SimpleNamespace
        from quorune.fixed_token_production import FixedTokenProductionError, require_oracle_token_activations

        source = self.db.lookup("Gingerbrute").oracle_id
        rows = [SimpleNamespace(oracle_id=source, event=event, active_zone="battlefield", ability_id=key)
                for event, key in (("activate", "ability:ab2"), ("activate", "ability:ab3"),
                                   ("continuous", "static:front:n1"))]
        require_oracle_token_activations(rows, lambda _: True)
        rows[0].oracle_id = self.db.lookup("Ginger, Queen of Sweets").oracle_id
        with self.assertRaises(FixedTokenProductionError):
            require_oracle_token_activations(rows, lambda _: True)

    def test_controller_monarch_material_and_oracle_reference_are_closed(self):
        from dataclasses import replace
        from quorune.fixed_token_production import oracle_reference_token_effect
        from quorune.rules.token_creation_capability_shapes import token_definition_payload_dependencies

        parent = self.db.lookup("Ginger, Queen of Sweets")
        for old, new in (("Food Golem", "Food Wizard"), ("{2}, {T}, Sacrifice Ginger", "{1}, {T}, Sacrifice Ginger"),
                         ("You gain 6 life.", "You gain 3 life.")):
            self.assertIn(old, parent.oracle_text)
            source = replace(parent, oracle_text=parent.oracle_text.replace(old, new))
            ir = compile_oracle_card(source, capability_registry=self.reg_with_caps, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)
            self.assertTrue(ir.material_residuals)
        effect = oracle_reference_token_effect()
        self.assertIn(GINGER_QUEEN_CAPABILITY, token_definition_payload_dependencies(effect))
        for delta in ({"name": "Food"}, {"quantity": True}, {"controller": "A"}, {"tapped": True},
                      {"characteristics": {**effect["characteristics"], "power": "6"}},
                      {"characteristics": {"oracle_token_reference_v1": parent.oracle_id}}):
            with self.assertRaises(ValueError):
                token_definition_payload_dependencies({**effect, **delta})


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
