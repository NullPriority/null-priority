from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import copy
import json
from pathlib import Path
import tempfile
import unittest

from common import reset_rules_fixture_session_with_empty_stack
from common import ROOT, keep_all, make_session, load_fixture_decks
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.fixed_target_effect_sequences import (
    FixedSourceCharacteristicsTemplate,
    fixed_source_characteristics_effect_template,
)
from quorune.continuous_effects import (
    CharacteristicState, ContinuousEffect, ContinuousEffectError,
    ContinuousOperation, Layer, evaluate_continuous_effects,
)
from quorune.resolution_characteristic_model import (
    FixedResolutionCharacteristicsSpec, fixed_resolution_characteristic_instruction,
)
from quorune.continuous_effect_state import (
    expire_end_of_turn_continuous_effects,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, CombatState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.semantic_runtime.mana_abilities import FixedActivatedManaAbilityHandler
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck
from engine_advance_support import keep_all_and_reset_priority, start_precombat_main
from session_fixture_support import teardown_prepared_rules_cls


FIXTURE = ROOT / "tests" / "fixtures" / "fixed-source-characteristic-effects.json"
SOURCE_CAPABILITY = (
    "continuous.resolution.fixed_source_characteristics_until_end_of_turn"
)
TARGET_CAPABILITY = "continuous.resolution.fixed_characteristics_until_end_of_turn"


def record(
    oracle_text: str,
    *,
    type_line: str = "Creature — Test",
) -> CardRecord:
    creature = "Creature" in type_line
    return minimal_card_record(
        oracle_id="19000000-0000-4000-8000-000000000199",
        name="Fixed Source Characteristic Fixture",
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="2" if creature else None,
        toughness="2" if creature else None,
        colors=("R",) if creature else (),
        color_identity=("R",),
    )


class FixedSourceCharacteristicCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()

    def compile(self, text: str, *, type_line: str = "Creature — Test"):
        return compile_oracle_card(
            record(text, type_line=type_line),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_plant_settings(self):
        from quorune.resolution_characteristic_model import commander_plant_settings
        form = commander_plant_settings()
        self.assertEqual(("Reach",), form.keywords)
        self.assertEqual(("Plant",), form.creature_subtypes)
        self.assertTrue(form.retain_types)

    def test_land_exile_payment_shape(self):
        from quorune.compiler.activated_zone_change_costs import _zone_change_descriptor
        from quorune.additional_cost_vocabulary import EXILE_ONE_FROM_GRAVEYARD_COST
        from quorune.object_predicate import ObjectQuerySpec

        cost = _zone_change_descriptor("Exile a land card from your graveyard")
        self.assertEqual(EXILE_ONE_FROM_GRAVEYARD_COST, cost["operation"])
        self.assertEqual(ObjectQuerySpec(zones=("graveyard",), owner="$actor",
                                         known_to_actor=True, types_all=("land",)),
                         ObjectQuerySpec.from_dict(cost["predicate"]))
        for invalid in ("Exile a land card from a graveyard",
                        "Exile a land card from your hand",
                        "Exile an land card from your graveyard"):
            self.assertIsNone(_zone_change_descriptor(invalid))

    def test_hostile_desert(self):
        compiled = self.compile(
            "{T}: Add {C}.\n{2}, Exile a land card from your graveyard: This land becomes a 3/4 Elemental creature until end of turn. It's still a land.",
            type_line="Land — Desert",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_restless_spire(self):
        compiled = self.compile(
            "This land enters tapped.\n{T}: Add {U} or {R}.\n{U}{R}: Until end of turn, this land becomes a 2/1 blue and red Elemental creature with \"During your turn, this creature has first strike.\" It's still a land.\nWhenever this land attacks, scry 1.",
            type_line="Land",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_shore_leave_planet(self):
        compiled = self.compile(
            "This land enters tapped.\n{T}: Add {U}.\n{4}{U}: This land becomes a copy of target creature you control until end of turn, except it isn't legendary and it's a Robot artifact in addition to its other types.",
            type_line="Land — Planet",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_svogthos(self):
        compiled = self.compile(
            "{T}: Add {C}.\n{3}{B}{G}: Until end of turn, this land becomes a black and green Plant Zombie creature with \"This creature's power and toughness are each equal to the number of creature cards in your graveyard.\" It's still a land.",
            type_line="Land",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_wandering_fumarole(self):
        compiled = self.compile(
            "This land enters tapped.\n{T}: Add {U} or {R}.\n{2}{U}{R}: Until end of turn, this land becomes a 1/4 blue and red Elemental creature with \"{0}: Switch this creature's power and toughness until end of turn.\" It's still a land.",
            type_line="Land",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_cactus_preserve(self):
        compiled = self.compile(
            "This land enters tapped.\n{T}: Add one mana of any type that a land you control could produce.\n{3}: Until end of turn, this land becomes an X/X green Plant creature with reach, where X is the greatest mana value among your commanders. It's still a land.",
            type_line="Land — Desert",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_lair_of_the_hydra(self):
        compiled = self.compile(
            "If you control two or more other lands, this land enters tapped.\n{T}: Add {G}.\n{X}{G}: Until end of turn, this land becomes an X/X green Hydra creature. It's still a land. X can't be 0.",
            type_line="Land",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_lavaclaw_reaches(self):
        compiled = self.compile(
            "This land enters tapped.\n{T}: Add {B} or {R}.\n{1}{B}{R}: Until end of turn, this land becomes a 2/2 black and red Elemental creature with \"{X}: This creature gets +X/+0 until end of turn.\" It's still a land.",
            type_line="Land",
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())

    def test_fixed_animation_and_base_setting_share_context_and_target_owners(self):
        cases = (
            ("{1}: This land becomes a 2/1 blue Faerie creature with flying until end of turn. It's still a land.","Land — Forest",True,False),
            ("Target land you control becomes a 3/3 Elemental creature until end of turn. It's still a land.","Instant",True,False),
            ("Until end of turn, target creature loses all abilities and becomes a blue Frog with base power and toughness 1/1.","Instant",False,True),
            ("Target creature has base power and toughness 4/4 until end of turn.","Instant",False,False),
            ("Whenever you cast a creature spell, this enchantment becomes a 4/4 Illusion creature with flying in addition to its other types until end of turn.","Enchantment",True,False),
            ("Creatures your opponents control have base power and toughness 0/1 until end of turn.","Instant",False,False),
            ("Until end of turn, target artifact or creature becomes a Dinosaur artifact creature with base power and toughness 4/3 in addition to its other types.","Instant",True,False),
        )
        for text,type_line,retains,removes in cases:
            with self.subTest(text=text):
                compiled=self.compile(text,type_line=type_line)
                self.assertEqual('exact',compiled.status,compiled.to_dict())
                node=compiled.faces[0].nodes[0]
                spec,_=fixed_resolution_characteristic_instruction(node.effects[0])
                self.assertEqual(retains,spec.retain_types)
                self.assertEqual(removes,spec.remove_all_abilities)
                self.assertIn(SOURCE_CAPABILITY,node.capability_dependencies)
                self.assertEqual(text,compiled.faces[0].oracle_text[node.span.start:node.span.end])

    def test_single_source_keyword_keeps_basic_landwalk_dependency_and_exclusions(self):
        from quorune.rules.capabilities import CapabilityRegistry
        text = "Whenever you cast a green spell, this creature gains forestwalk until end of turn."
        compiled = self.compile(text)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertIn("combat.block.landwalk.basic_type", compiled.faces[0].nodes[0].capability_dependencies)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == "combat.block.landwalk.basic_type").update(
            status="blocked", blockers=["basic landwalk consumer unavailable"])
        blocked = compile_oracle_card(record(text), capability_registry=CapabilityRegistry(raw), capability_profile="commander_review")
        self.assertNotEqual("exact", blocked.status)
        self.assertTrue(blocked.material_residuals)
        for keyword in ("snow nonbasic landwalk", "legendary desertwalk", "landwalk of the chosen type"):
            with self.subTest(keyword=keyword):
                compiled = self.compile("Whenever you cast a green spell, this creature gains " + keyword + " until end of turn.")
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(compiled.material_residuals)

    def test_all_type_land_animation_uses_pinned_vocabulary(self):
        from quorune.creature_subtypes import CREATURE_SUBTYPES

        text = "{1}: This land becomes a 2/2 creature with all creature types until end of turn. It's still a land."
        compiled = self.compile(text, type_line="Land")
        self.assertEqual("exact", compiled.status, compiled.to_dict())
        node = compiled.faces[0].nodes[0]
        spec, _ = fixed_resolution_characteristic_instruction(node.effects[0])
        self.assertTrue(spec.retain_types)
        self.assertEqual(spec.creature_subtypes, tuple(t.title() for t in sorted(CREATURE_SUBTYPES)))
        self.assertTrue(self.compile(
            text.removesuffix(" It's still a land."), type_line="Land",
        ).material_residuals)

    def test_all_type_animation_rejects_partial_list(self):
        text = "{1}: This land becomes a 2/2 creature with all creature types except Elf until end of turn. It's still a land."
        self.assertNotEqual("exact", self.compile(text, type_line="Land").status)

    def test_fixed_animation_near_misses_remain_material(self):
        cases=(
            "Target land becomes an X/X creature until end of turn. It's still a land.",
            "Target land becomes a 2/2 creature until your next turn. It's still a land.",
            "Target creature becomes a copy of another creature until end of turn.",
            "Target land becomes a 2/2 creature with bands with other green creatures until end of turn. It's still a land.",
            "Target land becomes a 2/2 creature until end of turn. It can't be blocked until the end of your next turn.",
            "Target creature has base power and toughness 2/2 until end of turn, then draw the chosen number of cards.",
            "Target creature becomes a blue Robot with base power and toughness 2/2 in addition to its other colors and types until end of turn.",
            "Target land becomes a 2/2 mystery creature until end of turn. It's still a land.",
        )
        for text in cases:
            with self.subTest(text=text):
                compiled=self.compile(text,type_line='Instant')
                self.assertNotEqual('exact',compiled.status)
                self.assertTrue(compiled.material_residuals)

    def test_fixed_land_animation_and_unblockable_rider_share_bound_target(self):
        from quorune.next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY, NEXT_TURN_EFFECT_FIELD

        for deadline, next_turn in (("this turn", False), ("until your next turn", True)):
            with self.subTest(deadline=deadline):
                text = f"Target land becomes a 2/2 creature until end of turn. It can't be blocked {deadline}."
                ir = self.compile(text, type_line="Instant")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(["$target.0", "$target.0"], [effect["card"] for effect in node.effects])
                self.assertEqual("apply_source_characteristics_until_end_of_turn", node.effects[0]["op"])
                self.assertEqual("unblockable", node.effects[1]["restriction"])
                self.assertEqual(["land"], node.target_schema["types_any"])
                self.assertIn("continuous.resolution.declaration_rules_until_end_of_turn", node.capability_dependencies)
                self.assertNotIn(NEXT_TURN_EFFECT_FIELD, node.effects[0])
                self.assertEqual(next_turn, node.effects[1].get(NEXT_TURN_EFFECT_FIELD, False))
                self.assertEqual(next_turn, NEXT_TURN_EFFECT_CAPABILITY in node.capability_dependencies)

    def test_base_setting_draw_composition_is_a_positive_integration_witness(self):
        text = "Target creature has base power and toughness 2/2 until end of turn, then draw a card."
        compiled = self.compile(text, type_line="Instant")
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node = compiled.faces[0].nodes[0]
        self.assertEqual(2, len(node.effects))
        spec, _ = fixed_resolution_characteristic_instruction(node.effects[0])
        self.assertEqual((2, 2), (spec.base_power, spec.base_toughness))
        self.assertEqual("draw", node.effects[1]["op"])
        self.assertIn(SOURCE_CAPABILITY, node.capability_dependencies)
        self.assertEqual(text, compiled.faces[0].oracle_text[node.span.start:node.span.end])

    def test_fixed_animation_versioned_schema_rejects_nonboolean_and_open_fields(self):
        compiled=self.compile('Target land becomes a 2/2 creature until end of turn. It\'s still a land.',type_line='Instant')
        effect=compiled.faces[0].nodes[0].effects[0]
        known=copy.deepcopy(effect);known['characteristics']['keywords']=['Banding']
        self.assertIsNotNone(fixed_resolution_characteristic_instruction(known))
        for field,value in (('retain_types',1),('retain_creature_subtypes','true'),('remove_all_abilities',None),('base_power',True),('keywords',['Unrepresented keyword']),('schema_version',True)):
            with self.subTest(field=field):
                mutated=copy.deepcopy(effect);mutated['characteristics'][field]=value
                with self.assertRaises(ValueError):fixed_resolution_characteristic_instruction(mutated)
                self.assertNotIn(SOURCE_CAPABILITY,capability_dependencies_for_node(effects=(mutated,),target_schema=compiled.faces[0].nodes[0].target_schema,mechanic_ids=compiled.faces[0].nodes[0].mechanics))
        mutated=copy.deepcopy(effect);mutated['extra']='open'
        with self.assertRaises(ValueError):fixed_resolution_characteristic_instruction(mutated)

    def test_animation_carrier_mana_node_declares_registered_dependency_contract(self):
        # An ordinary mana sibling must bind before an animated land can be
        # claimed fully closed. This does not alter mana spending permissions.
        compiled=self.compile('{T}: Add {U}.',type_line='Land')
        self.assertEqual('exact',compiled.status,compiled.to_dict())
        node=compiled.faces[0].nodes[0]
        self.assertLessEqual(set(FixedActivatedManaAbilityHandler().capability_dependencies),set(node.capability_dependencies))
        for text in ('{T}: Add {G}.','{T}: Add {G}. Spend this mana only to cast a creature spell.'):
            ir=self.compile(text,type_line='Land')
            self.assertEqual('exact',ir.status,ir.to_dict())
            self.assertLessEqual(set(FixedActivatedManaAbilityHandler().capability_dependencies),set(ir.faces[0].nodes[0].capability_dependencies))

    def test_fixed_animation_does_not_promote_unbound_sibling(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry
        generic=record("{1}: This land becomes a 2/1 creature until end of turn. It's still a land.\nWhenever a creature is remembered by the moon, draw a card.",type_line='Land')
        program=compile_best_available_card_program(self, generic,semantic_registry=SemanticRegistry(),capability_registry=self.capabilities,capability_profile='commander_review')
        self.assertFalse(bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')['strict_capability_ready'])

    def test_animation_and_mana_with_unrepresented_prevention_fail_closed(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry
        prevention='Prevent all damage that would be dealt to this permanent by red spells.'
        for source in ("{1}: This land becomes a 2/1 creature until end of turn. It's still a land.",'{T}: Add {G}. Spend this mana only to cast a creature spell.'):
            with self.subTest(source=source):
                generic=record(source+'\n'+prevention,type_line='Land')
                ir=compile_oracle_card(generic,capability_registry=self.capabilities,capability_profile='commander_review')
                self.assertTrue(ir.faces[0].nodes[0].exact)
                self.assertNotEqual('exact',ir.status)
                self.assertTrue(ir.material_residuals)
                program=compile_best_available_card_program(self,generic,semantic_registry=SemanticRegistry(),capability_registry=self.capabilities,capability_profile='commander_review')
                binding=bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')
                self.assertFalse(binding['strict_capability_ready'],binding)
                self.assertFalse(binding['compatible_ready'],binding)

    def test_fixed_animation_generated_probe_requires_real_capability_closure(self):
        from scripts.work_selection_cohort_measurements import _bound_effect_program_measurement
        generic=record('Target creature has base power and toughness 4/4 until end of turn.',type_line='Instant')
        ir=self.compile(generic.oracle_text,type_line='Instant')
        ability={'face_id':'front','ability_id':ir.faces[0].nodes[0].node_id,'status':'unresolved','residuals':[{}]}
        frontier={'cards':[{'oracle_id':generic.oracle_id,'oracle_ir_status':'unresolved','abilities':[ability]}]}
        measurement=_bound_effect_program_measurement(frontier=frontier,bundle_id='bundle:fixed-resolution-animation',probe_id='fixed-resolution-animation-existing-owner-v1',cards_by_oracle_id={generic.oracle_id:generic},coverage={'minimum_complete_card_gain':50,'minimum_exact_ability_gain':100,'minimum_material_residual_reduction':100},cohort_fingerprint='0'*64,database=self)
        self.assertEqual(1,measurement['complete_card_gain'])
        self.assertEqual(1,measurement['exact_ability_gain'])
        self.assertFalse(measurement['grants_gameplay_trust'])
        self.assertEqual('retired_below_harvest_floor',measurement['decision'])

    @staticmethod
    def rulings(_record):return ()

    def test_fixed_animation_layer_operations_preserve_rule_distinctions(self):
        # Independently authored CR 205.1b / 613.4b expectations: retained
        # types do not erase Forest, while creature-type replacement erases Elf.
        def evaluate(spec):
            state=CharacteristicState('Generic',card_types={'Land','Creature'},subtypes={'Forest','Elf'},supertypes={'Legendary'},colors={'G'},abilities=['Flying'],power=7,toughness=8)
            effects=[ContinuousEffect(effect_id=f'fixed:{index}',source_id='source',layer=layer,sublayer=sublayer,timestamp=1,operations=operations)
                     for index,(layer,sublayer,operations) in enumerate(spec.layer_operations())]
            effects.append(ContinuousEffect(effect_id='counter-control',source_id='counter',layer=Layer.POWER_TOUGHNESS,sublayer='7c',timestamp=2,operations=(ContinuousOperation('modify_power_toughness',(1,1)),)))
            return evaluate_continuous_effects(state,effects).characteristics
        retained=evaluate(FixedResolutionCharacteristicsSpec(card_types=('Creature',),creature_subtypes=('Faerie',),retain_types=True,retain_creature_subtypes=True,base_power=2,base_toughness=1))
        self.assertEqual({'Land','Creature'},set(retained['card_types']))
        self.assertEqual({'Forest','Elf','Faerie'},set(retained['subtypes']))
        self.assertEqual((3,2),(retained['power'],retained['toughness']))
        artifact=evaluate(FixedResolutionCharacteristicsSpec(card_types=('Artifact','Creature'),creature_subtypes=('Faerie',),retain_types=True,base_power=2,base_toughness=1))
        self.assertEqual({'Land','Creature','Artifact'},set(artifact['card_types']))
        self.assertEqual({'Forest','Faerie'},set(artifact['subtypes']))
        replaced=evaluate(FixedResolutionCharacteristicsSpec(card_types=('Creature',),creature_subtypes=('Frog',),colors=('U',),remove_all_abilities=True,base_power=1,base_toughness=1))
        self.assertEqual({'Creature'},set(replaced['card_types']))
        self.assertEqual({'Frog'},set(replaced['subtypes']))
        self.assertEqual({'Legendary'},set(replaced['supertypes']))
        self.assertEqual({'U'},set(replaced['colors']))
        self.assertEqual([],replaced['abilities'])
        # The type component continues even though that same effect removes
        # the source's ability in layer 6 (CR 613.6), while later keyword
        # additions still use normal layer-6 timestamp ordering.
        spec=FixedResolutionCharacteristicsSpec(card_types=('Creature',),creature_subtypes=('Frog',),remove_all_abilities=True,keywords=('Haste',),base_power=0,base_toughness=1)
        state=CharacteristicState('Same effect',card_types={'Creature'},abilities=['Flying'],power=4,toughness=4)
        layers=[ContinuousEffect(effect_id=f'shared:{i}',source_id='source',layer=l,sublayer=s,timestamp=1,operations=o)for i,(l,s,o)in enumerate(spec.layer_operations())]
        layers.append(ContinuousEffect(effect_id='later-grant',source_id='other',layer=Layer.ABILITY,sublayer='6',timestamp=2,operations=(ContinuousOperation('add_ability','Vigilance'),)))
        actual=evaluate_continuous_effects(state,layers).characteristics
        self.assertEqual({'Haste','Vigilance'},set(actual['abilities']))
        self.assertEqual({'Frog'},set(actual['subtypes']))
        self.assertEqual((0,1),(actual['power'],actual['toughness']))
        for retained in (False,True):
            for base_power in (0,1,7):
                for counter_delta in (-1,0,2):
                    value=FixedResolutionCharacteristicsSpec(card_types=('Creature',),creature_subtypes=('Frog',),retain_types=retained,retain_creature_subtypes=retained,base_power=base_power,base_toughness=1)
                    self.assertEqual(base_power,value.base_power)
                    self.assertEqual('add_types'if retained else 'set_types',value.layer_operations()[0][2][0].op)
                    state=CharacteristicState('Property',power=9,toughness=9,card_types={'Creature'})
                    layers=[ContinuousEffect(effect_id=str(i),source_id='source',layer=l,sublayer=s,timestamp=1,operations=o)for i,(l,s,o)in enumerate(value.layer_operations())]
                    layers.append(ContinuousEffect(effect_id='delta',source_id='counter',layer=Layer.POWER_TOUGHNESS,sublayer='7c',timestamp=2,operations=(ContinuousOperation('modify_power_toughness',(counter_delta,counter_delta)),)))
                    actual=evaluate_continuous_effects(state,layers).characteristics
                    self.assertEqual(base_power+counter_delta,actual['power'])

    def test_chosen_creature_type_replaces_only_its_subtype_family(self):
        operation = ContinuousOperation("set_creature_subtype", "wizard")
        effect = ContinuousEffect(
            effect_id="chosen-type", source_id="source", layer=Layer.TYPE, sublayer="4",
            timestamp=1, operations=(operation,),
        )
        self.assertEqual(effect, ContinuousEffect.from_dict(effect.to_dict()))
        for extra_type, expected in (
            ("Creature", {"Food", "Wizard"}), ("Kindred", {"Food", "Wizard"}), (None, {"Food"}),
        ):
            with self.subTest(extra_type=extra_type):
                types = {"Artifact", extra_type} if extra_type else {"Artifact"}
                subtypes = {"Food", "Golem"} if extra_type else {"Food"}
                state = CharacteristicState("Subject", card_types=types, subtypes=subtypes)
                result = evaluate_continuous_effects(state, [effect]).characteristics
                self.assertEqual(types, set(result["card_types"]))
                self.assertEqual(expected, set(result["subtypes"]))
        with self.assertRaises(ContinuousEffectError):
            ContinuousOperation("set_creature_subtype", "forest")

    def test_fixed_animation_type_retention_mutant_is_killed(self):
        from unittest.mock import patch
        original=FixedResolutionCharacteristicsSpec.layer_operations
        def mutate(spec):
            return original(FixedResolutionCharacteristicsSpec(
                card_types=(('Creature',) if spec.card_types else None),creature_subtypes=spec.creature_subtypes,
                colors=spec.colors,remove_all_abilities=spec.remove_all_abilities,
                keywords=spec.keywords,base_power=spec.base_power,base_toughness=spec.base_toughness))
        with patch.object(FixedResolutionCharacteristicsSpec,'layer_operations',mutate):
            with self.assertRaises(AssertionError):self.test_fixed_animation_layer_operations_preserve_rule_distinctions()

    def test_compiled_animation_absent_and_explicit_subtypes_have_distinct_results(self):
        # CR 205.1a/b expectations are independent of the generated descriptor:
        # no creature-subtype instruction preserves Elf, but losing Land
        # removes Forest. An explicit Frog replaces only creature subtypes.
        cases = (
            ("Target creature becomes a 3/3 blue creature until end of turn.",
             None, {"Creature"}, {"Elf"}),
            ("Target creature becomes a 3/3 blue Frog creature until end of turn.",
             ("Frog",), {"Creature"}, {"Frog"}),
            ("Target creature becomes a 3/3 blue creature in addition to its other types until end of turn.",
             None, {"Land", "Creature"}, {"Forest", "Elf"}),
            ("Target land becomes a 3/3 blue Frog creature until end of turn. It's still a land.",
             ("Frog",), {"Land", "Creature"}, {"Forest", "Elf", "Frog"}),
            ("Target creature has base power and toughness 3/3 until end of turn.",
             None, {"Land", "Creature"}, {"Forest", "Elf"}),
            ("Target creature becomes a 3/3 blue artifact creature until end of turn.",
             None, {"Artifact", "Land", "Creature"}, {"Forest", "Elf"}),
            ("Target creature becomes a 3/3 blue Frog artifact creature until end of turn.",
             ("Frog",), {"Artifact", "Land", "Creature"}, {"Forest", "Frog"}),
        )
        for text, expected_instruction, expected_types, expected_subtypes in cases:
            with self.subTest(text=text):
                compiled = self.compile(text, type_line="Instant")
                self.assertEqual("exact", compiled.status, compiled.to_dict())
                spec, _ = fixed_resolution_characteristic_instruction(
                    compiled.faces[0].nodes[0].effects[0]
                )
                self.assertEqual(expected_instruction, spec.creature_subtypes)
                initial = CharacteristicState(
                    "Generic dual-type Elf", card_types={"Land", "Creature"},
                    subtypes={"Forest", "Elf"}, supertypes={"Legendary"},
                    abilities=["Vigilance"], power=2, toughness=4,
                )
                layers = [
                    ContinuousEffect(
                        effect_id=f"subtype-contrast:{index}", source_id="source",
                        layer=layer, sublayer=sublayer, timestamp=1,
                        operations=operations,
                    )
                    for index, (layer, sublayer, operations)
                    in enumerate(spec.layer_operations())
                ]
                for lower_case in (False, True):
                    case_initial = copy.deepcopy(initial)
                    if lower_case:
                        case_initial.card_types = {value.casefold() for value in case_initial.card_types}
                        case_initial.subtypes = {value.casefold() for value in case_initial.subtypes}
                    current = evaluate_continuous_effects(case_initial, layers).characteristics
                    self.assertEqual({value.casefold() for value in expected_types},
                                     {value.casefold() for value in current["card_types"]})
                    self.assertEqual({value.casefold() for value in expected_subtypes},
                                     {value.casefold() for value in current["subtypes"]})
                    self.assertEqual({"Legendary"}, set(current["supertypes"]))
                    self.assertEqual(["Vigilance"], current["abilities"])
                    self.assertEqual((3, 3), (current["power"], current["toughness"]))

    def test_unspecified_animation_removes_lost_noncreature_subtypes_only(self):
        spec = FixedResolutionCharacteristicsSpec(card_types=("Creature",), base_power=3, base_toughness=3)
        for old_type, old_subtype in (
            ("Land", "Forest"), ("Artifact", "Equipment"),
            ("Enchantment", "Shrine"), ("Planeswalker", "Jace"),
            ("Battle", "Siege"), ("Kindred", "Elf"),
        ):
            with self.subTest(old_type=old_type):
                initial = CharacteristicState(
                    "Generic typed Elf", card_types={"Creature", old_type},
                    subtypes={"Elf", old_subtype}, power=2, toughness=4,
                )
                effects = [
                    ContinuousEffect(effect_id=str(index), source_id="source", layer=layer,
                                     sublayer=sublayer, timestamp=1, operations=operations)
                    for index, (layer, sublayer, operations) in enumerate(spec.layer_operations())
                ]
                actual = evaluate_continuous_effects(initial, effects).characteristics
                self.assertEqual({"Creature"}, set(actual["card_types"]))
                self.assertEqual({"Elf"}, set(actual["subtypes"]))
        with self.assertRaisesRegex(ValueError, "closed creature card-type set"):
            FixedResolutionCharacteristicsSpec(card_types=("Creature", "Land"))

    def test_unspecified_subtype_clear_mutant_is_killed(self):
        from unittest.mock import patch

        original = FixedResolutionCharacteristicsSpec.layer_operations

        def mutate(spec):
            layers = original(spec)
            if spec.card_types is None or spec.retain_types or spec.creature_subtypes is not None:
                return layers
            return tuple(
                (layer, sublayer, operations + (ContinuousOperation("set_types", (), field="subtypes"),))
                if layer == Layer.TYPE else (layer, sublayer, operations)
                for layer, sublayer, operations in layers
            )

        # Call a direct expectation, not a subTest whose failure is swallowed.
        with patch.object(FixedResolutionCharacteristicsSpec, "layer_operations", mutate):
            spec = FixedResolutionCharacteristicsSpec(card_types=("Creature",))
            effects = [
                ContinuousEffect(effect_id=str(index), source_id="source", layer=layer,
                                 sublayer=sublayer, timestamp=1, operations=operations)
                for index, (layer, sublayer, operations) in enumerate(spec.layer_operations())
            ]
            actual = evaluate_continuous_effects(
                CharacteristicState("Generic", card_types={"Creature"}, subtypes={"Elf"}), effects
            ).characteristics
            with self.assertRaises(AssertionError):
                self.assertEqual({"Elf"}, set(actual["subtypes"]))

    def test_type_subtraction_matches_canonical_query_case(self):
        # Live type_parts yields lower-case words; typed operations use title
        # case. Both name the same rules subtype, including typographic quotes.
        for subtypes in ({"elf", "forest", "urza’s"}, {"Elf", "Forest", "Urza's"}):
            state = CharacteristicState("Generic", card_types={"Creature"}, subtypes=subtypes)
            effect = ContinuousEffect(
                effect_id="remove-land-type", source_id="source", layer=Layer.TYPE,
                sublayer="4", timestamp=1,
                operations=(ContinuousOperation("remove_types", ("Forest", "Urza's"), field="subtypes"),),
            )
            actual = evaluate_continuous_effects(state, (effect,)).characteristics
            self.assertEqual({"elf"}, {value.casefold() for value in actual["subtypes"]})

    def test_source_characteristics_compile_across_shared_contexts(self):
        cases = (
            (
                "{1}: This creature gets +2/+0 and gains first strike until end of turn.",
                "Creature — Warrior",
                "activated_ability",
                {"combat.damage.participation.strike_steps"},
            ),
            (
                "Whenever you cast a noncreature spell, this creature gains vigilance and lifelink until end of turn.",
                "Creature — Soldier",
                "triggered_ability",
                {"combat.attack.vigilance", "damage.result.lifelink"},
            ),
            (
                "{1}: This creature becomes colorless until end of turn.",
                "Creature — Kavu",
                "activated_ability",
                set(),
            ),
            (
                "{2}: This artifact becomes a 2/2 white and blue Bird artifact creature with flying until end of turn.",
                "Artifact",
                "activated_ability",
                {"combat.block.flying"},
            ),
            (
                "{3}: This artifact becomes a Shapeshifter artifact creature with base power and toughness 5/5 until end of turn.",
                "Artifact",
                "activated_ability",
                set(),
            ),
            (
                "{3}: This artifact becomes a 4/4 artifact creature until end of turn.",
                "Artifact — Clue",
                "activated_ability",
                set(),
            ),
            (
                "Target creature gains shadow until end of turn.",
                "Instant",
                "spell_ability",
                {"combat.block.shadow", "target.revalidate_resolution"},
            ),
        )
        for text, type_line, kind, additional in cases:
            with self.subTest(text=text):
                compiled = self.compile(text, type_line=type_line)
                self.assertEqual("exact", compiled.status, compiled.to_dict())
                node = compiled.faces[0].nodes[0]
                self.assertEqual(kind, node.kind)
                self.assertTrue(node.exact)
                expected_capability = (
                    TARGET_CAPABILITY
                    if text.startswith("Target creature")
                    else SOURCE_CAPABILITY
                )
                self.assertIn(
                    expected_capability,
                    node.capability_dependencies,
                )
                self.assertLessEqual(
                    additional,
                    set(node.capability_dependencies),
                )
                self.assertEqual(
                    text,
                    compiled.faces[0].oracle_text[
                        node.span.start : node.span.end
                    ],
                )

    def test_source_characteristic_grammar_keeps_open_forms_residual(self):
        promoted = self.compile("{2}: This artifact becomes a 2/2 Bird artifact creature until end of turn and can't be blocked this turn.",
                                type_line="Artifact")
        self.assertEqual("exact", promoted.status, promoted.material_residuals)
        self.assertEqual(["apply_source_characteristics_until_end_of_turn", "grant_declaration_restriction_until_end_of_turn"],
                         [effect["op"] for effect in promoted.faces[0].nodes[0].effects])
        self.assertEqual("unblockable", promoted.faces[0].nodes[0].effects[1]["restriction"])
        cases = (
            (
                "{1}: This creature gets +X/+X and gains trample until end of turn.",
                "Creature — Test",
            ),
            (
                "{1}: This creature gains your choice of flying or protection from a color of your choice until end of turn.",
                "Creature — Test",
            ),
            (
                "{1}: This creature gains bands with other green creatures until end of turn.",
                "Creature — Test",
            ),
            (
                "{2}: This land becomes a 2/2 creature until your next turn. It's still a land.",
                "Land",
            ),
            (
                "{2}: This artifact becomes a copy of target creature until end of turn.",
                "Artifact",
            ),
            (
                "{2}: This artifact becomes a 2/2 Bird artifact creature until end of turn.",
                "Creature — Test",
            ),
        )
        for text, type_line in cases:
            with self.subTest(text=text):
                compiled = self.compile(text, type_line=type_line)
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(compiled.material_residuals)

    def test_source_characteristic_shape_is_closed_and_capability_bound(self):
        with self.assertRaisesRegex(ValueError, "cannot be empty"):
            FixedSourceCharacteristicsTemplate(source_kind="creature")
        zero = FixedSourceCharacteristicsTemplate(source_kind="creature", power=0, toughness=0)
        self.assertEqual((0, 0), (zero.effects[0]["power"], zero.effects[0]["toughness"]))
        self.assertIn(
            SOURCE_CAPABILITY,
            capability_dependencies_for_node(
                effects=zero.effects, target_schema=None, mechanic_ids=zero.mechanics,
            ),
        )
        for invalid in (None, False, "0", {"kind": "dynamic"}):
            with self.subTest(invalid_zero=invalid):
                self.assertNotIn(
                    SOURCE_CAPABILITY,
                    capability_dependencies_for_node(
                        effects=({**zero.effects[0], "power": invalid},),
                        target_schema=None, mechanic_ids=zero.mechanics,
                    ),
                )
        template = fixed_source_characteristics_effect_template(
            "This artifact becomes a 2/2 blue Bird artifact creature with flying until end of turn.",
            source_is_permanent=True,
            source_card_types=("artifact",),
        )
        self.assertIsNotNone(template)
        assert template is not None
        self.assertEqual(
            (SOURCE_CAPABILITY,),
            tuple(
                capability
                for capability in capability_dependencies_for_node(
                    effects=template.effects,
                    target_schema=None,
                    mechanic_ids=template.mechanics,
                )
                    if capability == SOURCE_CAPABILITY
            ),
        )
        effect = template.effects[0]
        mutations = (
            {**effect, "card": "$source"},
            {**effect, "set_card_types": ["Artifact", "Artifact"]},
            {**effect, "set_colors": ["U", "W"]},
            {**effect, "base_toughness": None},
            {**effect, "power": {"kind": "dynamic"}},
            {**effect, "keywords": ["Flying", "Flying"]},
            {**effect, "unknown": True},
        )
        for mutated in mutations:
            with self.subTest(mutated=mutated):
                self.assertNotIn(
                    SOURCE_CAPABILITY,
                    capability_dependencies_for_node(
                        effects=(mutated,),
                        target_schema=None,
                        mechanic_ids=template.mechanics,
                    ),
                )
        self.assertEqual(
            (),
            tuple(
                ContinuousOperation(
                    "set_types",
                    [],
                    field="subtypes",
                ).value
            ),
        )
        with self.assertRaises(ContinuousEffectError):
            ContinuousOperation("set_types", [], field="card_types")


class AnimationSubtypeActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "animation-subtypes.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/animation-subtype-cards.json"], path
        )
        cls.db = CardDatabase(path)
        cls.deck = DeckDefinition(
            "Generic subtype review deck",
            [DeckEntry("Generic Subtype Review Commander", 1, "commander"),
             DeckEntry("Generic Subtype Review Island", 15)],
            ["Generic Subtype Review Commander"],
        )

    tearDownClass = native_database_teardown()

    def session(self, seed):
        from quorune.model import GameConfig

        session = CommanderSession.create(
            self.db, {seat: copy.deepcopy(self.deck) for seat in "ABCD"},
            first_player="A", seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        engine = keep_all_and_reset_priority(session, keep_all_fn=keep_all, clear_passes=True)
        register_generated_programs(
            self.db, engine.semantics, tuple(self.db.iter_cards()),
            trust_level="trusted", capability_registry=load_default_capability_registry(),
            capability_profile="commander_review", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return session

    def add(self, engine, name, ref, *, zone="battlefield", seat="A"):
        row = self.db.lookup(name)
        card = CardInstance(
            object_id=f"animation-subtype:{ref}", ref=ref, oracle_id=row.oracle_id,
            printed_name=row.name, owner=seat, controller=seat, zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list("ABCD") if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def cast(self, session, spell, *, target=None):
        engine = session.engine
        programs = engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in programs))
        start_precombat_main(engine)
        engine.state.players["A"].mana_pool["U"] = 1
        engine._grant_priority("A")
        engine.pump()
        action = next(
            row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row["id"] == f"cast:{spell.ref}"
        )
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        if target is not None:
            self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        command = {"action_id": action["id"], "pay": "auto"}
        if target is not None:
            command["targets"] = [target.ref]
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))

    def resolve(self, session):
        for _ in range(8):
            if not session.engine.state.stack:
                return
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Generic animation did not resolve")

    def assert_replay(self, session):
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "animation-subtype-record"
            session.save(path)
            self.assertEqual(
                expected, authoritative_state_hash(CommanderSession.load(self.db, path).state)
            )
            result = replay_record(path, self.db, verify=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual(expected, result["final_state_hash"])

    def assert_elf_query(self, engine, card):
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.object_query import object_matches_query, object_query_result

        effective = engine._effective_card_data(card)
        row = object_query_result(
            card, effective, type_parts=engine._type_parts(effective["type_line"]),
            known_to_actor=True, attached_to_ref=None,
        )
        self.assertTrue(object_matches_query(
            row, ObjectQuerySpec(zones=("battlefield",), subtypes_all=("elf",))
        ))
        return row

    def test_trusted_unspecified_animation_preserves_elf_query_counters_and_replay(self):
        session = self.session(240457001)
        engine = session.engine
        target = self.add(engine, "Generic Subtype Review Elf", "ELF-TARGET")
        target.counters["+1/+1"] = 1
        spell = self.add(
            engine, "Generic Unspecified Creature Animation", "ANIMATION-SPELL", zone="hand"
        )
        self.cast(session, spell, target=target)
        self.resolve(session)
        current = engine._effective_card_data(target)
        self.assertEqual({"creature"}, engine._type_parts(current["type_line"])[0])
        self.assertEqual({"elf"}, engine._type_parts(current["type_line"])[1])
        self.assertEqual(("3", "3"), (current["power"], current["toughness"]))
        self.assertEqual(["U"], current["colors"])
        self.assertIn("Vigilance", current["keywords"])
        row = self.assert_elf_query(engine, target)
        self.assertEqual((4, 4), (row.effective_power, row.effective_toughness))
        self.assertEqual({"+1/+1": 1}, target.counters)
        self.assertEqual("graveyard", spell.zone)
        for viewer in "ABCD":
            public = json.dumps(StateProjector(self.db, engine.state)._snapshot(f"pilot:{viewer}"))
            self.assertIn(target.ref, public)
            self.assertNotIn("continuous_effects", public)
            for seat in "ABCD":
                if seat != viewer:
                    for object_id in engine.state.players[seat].zones["hand"]:
                        self.assertNotIn(engine.state.cards[object_id].ref, public)
        self.assert_replay(session)
        expire_end_of_turn_continuous_effects(engine.state)
        restored = engine._effective_card_data(target)
        self.assertEqual(("2", "4"), (restored["power"], restored["toughness"]))
        self.assertEqual({"elf"}, engine._type_parts(restored["type_line"])[1])
        row = self.assert_elf_query(engine, target)
        self.assertEqual((3, 5), (row.effective_power, row.effective_toughness))

    def test_trusted_unspecified_set_locks_membership_control_and_incarnations(self):
        session = self.session(240457002)
        engine = session.engine
        first = self.add(engine, "Generic Subtype Review Land Elf", "SET-FIRST")
        second = self.add(engine, "Generic Subtype Review Elf", "SET-SECOND")
        outsider = self.add(engine, "Generic Subtype Review Elf", "SET-OUTSIDER", seat="B")
        late = self.add(engine, "Generic Subtype Review Elf", "SET-LATE", zone="hand")
        spell = self.add(engine, "Generic Unspecified Creature Set", "SET-SPELL", zone="hand")
        self.cast(session, spell)
        self.resolve(session)
        self.assert_elf_query(engine, first)
        self.assertEqual({"creature"}, engine._type_parts(engine._effective_card_data(first)["type_line"])[0])
        self.assertEqual({"elf"}, engine._type_parts(engine._effective_card_data(first)["type_line"])[1])
        self.assertEqual("2", engine._effective_card_data(outsider)["power"])
        self.assert_replay(session)
        # These post-replay owner diagnostics are not recorded commands.
        engine.change_control(first.object_id, "D", reason="locked animation control contrast")
        self.assertEqual("3", engine._effective_card_data(first)["power"])
        self.assert_elf_query(engine, first)
        engine.move_card(late.object_id, "battlefield", reason="late entry contrast")
        self.assertEqual("2", engine._effective_card_data(late)["power"])
        old_identity = second.logical_object_id
        engine.move_card(second.object_id, "hand", reason="locked animation departure")
        engine.move_card(second.object_id, "battlefield", reason="locked animation reentry")
        self.assertNotEqual(old_identity, second.logical_object_id)
        self.assertEqual("2", engine._effective_card_data(second)["power"])
        expire_end_of_turn_continuous_effects(engine.state)
        restored = engine._effective_card_data(first)
        self.assertEqual({"land", "creature"}, engine._type_parts(restored["type_line"])[0])
        self.assertEqual({"forest", "elf"}, engine._type_parts(restored["type_line"])[1])
        self.assertEqual("D", first.controller)

    def test_trusted_unspecified_animation_rejects_stale_reentered_target(self):
        session = self.session(240457003)
        engine = session.engine
        target = self.add(engine, "Generic Subtype Review Elf", "STALE-ELF")
        spell = self.add(engine, "Generic Unspecified Creature Animation", "STALE-SPELL", zone="hand")
        self.cast(session, spell, target=target)
        old_identity = target.logical_object_id
        engine.move_card(target.object_id, "hand", reason="old target departure")
        engine.move_card(target.object_id, "battlefield", reason="new target incarnation")
        self.assertNotEqual(old_identity, target.logical_object_id)
        self.resolve(session)
        self.assertEqual("2", engine._effective_card_data(target)["power"])
        self.assert_elf_query(engine, target)
        self.assertFalse([
            effect for effect in engine.state.continuous_effects
            if any(identity.object_id == target.object_id for identity in effect.locked_objects)
        ])


class FixedSourceCharacteristicRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "source-characteristics.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT
                / "tests"
                / "fixtures"
                / "query-power-toughness-definition-cards.json",
                FIXTURE,
                ROOT / "tests" / "fixtures" / "precons-wave5-cards.json",
                ROOT / "tests" / "fixtures" / "source-reference-closure-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls) -> None:
        teardown_prepared_rules_cls(cls, rules_attr="prepared_rules_by_players", cleanup_temporary=True)

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        return reset_rules_fixture_session_with_empty_stack(session)

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        seat: str = "A",
        zone: str = "battlefield",
        register: bool = True,
        trusted: bool = False,
    ) -> CardInstance:
        engine = session.engine
        record_value = self.db.lookup(name)
        card = CardInstance(
            object_id=f"source-characteristic:{ref}",
            ref=ref,
            oracle_id=record_value.oracle_id,
            printed_name=record_value.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=(list(engine.seats) if zone != "hand" else [seat]),
            revealed_to=(list(engine.seats) if zone != "hand" else []),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        if register:
            register_generated_programs(
                self.db,
                engine.semantics,
                (record_value,),
                trust_level="trusted" if trusted else "provisional",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
            )
        return card

    def assert_replay(self, session) -> None:
        expected=authoritative_state_hash(session.engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'fixed-animation-replay'
            session.save(path)
            loaded=CommanderSession.load(self.db,path)
            self.assertEqual(expected,authoritative_state_hash(loaded.engine.state))
            replay=replay_record(path,self.db,verify=True)
        self.assertTrue(replay['ok'],replay)
        self.assertEqual(expected,replay['final_state_hash'])

    def test_pinned_named_attack_chooses_legal_target_without_same_name_dispatch(self):
        session = self.session(26520151, players=4)
        engine = session.engine
        source = self.add_card(session, name="War Machine, James Rhodes", ref="NAMED-ATTACK", trusted=True)
        other = self.add_card(session, name="War Machine, James Rhodes", ref="SAME-NAME-IDLE", seat="C", trusted=True)
        target = self.add_card(session, name="Source Growth Fixture", ref="NAMED-TARGET", seat="B", trusted=True)
        source.temporary_keywords.append("Haste")
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        declared = scenario.accepted_action(self, session.act, "pilot:A", {"a": "attack", "atk": {source.ref: "B"}})
        matching = [item for item in engine.state.stack if item.source_object_id in {source.object_id, other.object_id}]
        self.assertEqual(1, len(matching))
        self.assertEqual(source.object_id, matching[0].source_object_id)
        self.assertEqual(source.logical_object_id, matching[0].context["source_logical_object_id"])
        self.assertEqual("semantic.target", engine.state.pending_decision.kind)
        context = session.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertIn(target.ref, str(context["target_schema"]))
        before = authoritative_state_hash(engine.state)
        denied = session.act("pilot:B", {"a": "choose", "targets": [target.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        invalid = session.act("pilot:A", {"a": "choose", "targets": ["UNKNOWN-NAMED-TARGET"]})
        self.assertFalse(invalid.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        target = engine.state.cards[target.object_id]
        other = engine.state.cards[other.object_id]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "named-trigger-pending"
            session.save(path)
            loaded = CommanderSession.load(self.db, path)
            self.assertEqual(before, authoritative_state_hash(loaded.engine.state))
        chosen = scenario.accepted_action(self, session.act, "pilot:A", {"a": "choose", "targets": [target.ref]})
        self.resolve_stack(session)
        self.assertTrue(target.tapped)
        self.assertFalse(other.tapped)
        self.assert_replay(session)

    def test_mutavault_animation_replays_and_expires(self):
        session = self.session(26520983, players=4)
        engine = session.engine
        land = self.add_card(session, name="Mutavault", ref="ALL-TYPES", trusted=True)
        engine.state.players["A"].mana_pool["C"] = 1
        self.prepare_main(session)
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        animation, = (
            ability for ability in engine._activated_abilities(land) if not ability.mana_ability
        )
        offer = next(row for row in actions if row["id"] == f"activate:{land.ref}:{animation.ability_id}")
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act("pilot:B", {"action_id": offer["id"]}).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        self.assertTrue(engine.state.stack)
        self.resolve_stack(session)
        current = engine.state.cards[land.object_id]
        self.assertFalse(current.tapped)
        self.assertEqual((2, 2), tuple(engine._numeric_stat(current.object_id, key)
                                       for key in ("power", "toughness")))
        line = engine._effective_card_data(current)["type_line"].casefold()
        for word in ("creature", "land", "elf", "zombie", "sliver"):
            self.assertIn(word, line.split())
        self.assert_replay(session)
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual("land", engine._effective_card_data(current)["type_line"].casefold())

    def test_pinned_named_activation_tracks_incarnation_control_and_replays(self):
        session = self.session(26520152, players=4)
        engine = session.engine
        source = self.add_card(session, name="Akroma, Angel of Fury", ref="NAMED-PUMP", trusted=True)
        other = self.add_card(session, name="Akroma, Angel of Fury", ref="SAME-NAME-PUMP", seat="B", trusted=True)
        engine.state.players["A"].mana_pool["R"] = 1
        self.prepare_main(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        offer = self.activation_offer(session, source)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        self.resolve_stack(session)
        self.assertEqual(7, engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(6, engine._numeric_stat(other.object_id, "power"))
        self.assert_replay(session)

        # A control change preserves this object; leaving and returning does not.
        expire_end_of_turn_continuous_effects(engine.state)
        engine.state.players["A"].mana_pool["R"] = 1
        self.prepare_main(session)
        result = session.act("pilot:A", {"action_id": self.activation_offer(session, source)["id"]})
        self.assertTrue(result.ok, result.summary)
        engine.change_control(source.object_id, "B", reason="named source control witness")
        self.resolve_stack(session)
        self.assertEqual(7, engine._numeric_stat(source.object_id, "power"))
        expire_end_of_turn_continuous_effects(engine.state)
        engine.change_control(source.object_id, "A", reason="named source reset")
        engine.state.players["A"].mana_pool["R"] = 1
        self.prepare_main(session)
        result = session.act("pilot:A", {"action_id": self.activation_offer(session, source)["id"]})
        self.assertTrue(result.ok, result.summary)
        old_identity = source.logical_object_id
        engine.move_card(source.object_id, "graveyard", log=False)
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        self.assertNotEqual(old_identity, source.logical_object_id)
        self.resolve_stack(session)
        self.assertEqual(6, engine._numeric_stat(source.object_id, "power"))

    def test_pinned_background_pairing_and_named_attack_reanimation_share_authority(self):
        from quorune.commander_pairing import CommanderPairingKind, validate_commander_pair
        session = self.session(26520153, players=4)
        engine = session.engine
        source = self.add_card(session, name="Erinis, Gloom Stalker", ref="PAIRED-REANIMATOR", trusted=True)
        declarations = validate_commander_pair(
            self.db, engine.semantics, (self.db.lookup(source.printed_name), self.db.lookup("Flaming Fist")),
        )
        self.assertEqual(CommanderPairingKind.CHOOSE_A_BACKGROUND, declarations[0].kind)
        # The Background is a legal setup designation. Its independent body
        # remains unsupported and is not registered or placed into gameplay.
        land = self.add_card(session, name="Forest", ref="PAIRED-LAND", zone="graveyard", register=False)
        creature = self.add_card(session, name="Source Growth Fixture", ref="WRONG-REANIMATION-TYPE", zone="graveyard", trusted=True)
        source.temporary_keywords.append("Haste")
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = scenario.accepted_action(self, session.act, "pilot:A", {"a": "attack", "atk": {source.ref: "B"}})
        self.assertEqual("semantic.target", engine.state.pending_decision.kind)
        schema = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertIn(land.ref, schema["legal_refs"])
        self.assertNotIn(creature.ref, schema["legal_refs"])
        result = scenario.accepted_action(self, session.act, "pilot:A", {"a": "choose", "targets": [land.ref]})
        self.resolve_stack(session)
        self.assertEqual("battlefield", land.zone)
        self.assertEqual("A", land.controller)
        self.assertEqual("graveyard", creature.zone)
        self.assert_replay(session)

    def test_trusted_land_animation_offer_payment_multilayer_result_and_replay(self):
        session=self.session(237020001,players=4);engine=session.engine
        source=self.add_card(session,name='Fixed Land Animation Fixture',ref='LAND-RESULT',trusted=True)
        programs=engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in programs))
        engine.state.players['A'].mana_pool['C']=1
        self.prepare_main(session)
        offer=self.activation_offer(session,source)
        for seat in ('B','C','D'):
            self.assertIsNone(session.packet(f'pilot:{seat}',full=True)['decision'])
        engine.state.players['A'].mana_pool['C']=0
        source.tapped=True
        for seat in engine.seats:
            for object_id in engine.state.players[seat].zones['battlefield']:
                engine.state.cards[object_id].tapped=True
        before=authoritative_state_hash(engine.state)
        declined=session.act('pilot:A',{'action_id':offer['id'],'pay':'auto'})
        self.assertFalse(declined.ok)
        self.assertEqual(before,authoritative_state_hash(engine.state))
        engine.state.players['A'].mana_pool['C']=1
        source.tapped=False
        self.prepare_main(session);offer=self.activation_offer(session,source)
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        result = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':offer['id'],'pay':'auto'})
        self.assertEqual(0,sum(engine.state.players['A'].mana_pool.values()))
        self.resolve_stack(session)
        current=engine._effective_card_data(source)
        types,subtypes,supertypes=engine._type_parts(current['type_line'])
        self.assertEqual({'land','creature'},types)
        self.assertEqual({'forest','faerie'},subtypes)
        self.assertIn('legendary',supertypes)
        self.assertEqual(['U'],current['colors'])
        self.assertEqual(('2','1'),(current['power'],current['toughness']))
        self.assertIn('Flying',current['keywords'])
        self.assertEqual(1,len({e.timestamp for e in engine.state.continuous_effects if e.source_id==source.object_id}))
        for viewer in engine.seats:
            snapshot=StateProjector(self.db,engine.state)._snapshot(f'pilot:{viewer}')
            serialized=json.dumps(snapshot)
            self.assertNotIn('continuous_effects',serialized)
            for seat in engine.seats:
                if seat==viewer:continue
                for object_id in engine.state.players[seat].zones['hand']:
                    self.assertNotIn(engine.state.cards[object_id].ref,serialized)
        self.assert_replay(session)
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual({'land'},engine._type_parts(engine._effective_card_data(source)['type_line'])[0])

    def test_trusted_frog_cast_revalidates_target_and_replays_full_result(self):
        session=self.session(237020002,players=4);engine=session.engine
        spell=self.add_card(session,name='Fixed Frog Result Fixture',ref='FROG-SPELL',zone='hand',trusted=True)
        target=self.add_card(session,name='Source Keywords Fixture',ref='FROG-TARGET',seat='B',trusted=True)
        target.temporary_keywords=['Flying']
        engine.state.players['A'].mana_pool['U']=1
        self.prepare_main(session);engine.pump()
        decision=session.packet('pilot:A',full=True)['decision']
        action=next(a for a in decision['ctx']['legal']['actions'] if a['id']==f'cast:{spell.ref}')
        self.assertIn(target.ref,action['target_schema']['legal_refs'])
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        result=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(result.ok,result.summary)
        self.resolve_stack(session)
        current=engine._effective_card_data(target)
        self.assertEqual({'frog'},engine._type_parts(current['type_line'])[1])
        self.assertEqual(('1','1'),(current['power'],current['toughness']))
        self.assertEqual(['U'],current['colors'])
        self.assertNotIn('Flying',current['keywords'])
        self.assertEqual((),engine._activated_abilities(target))
        self.assertEqual('graveyard',spell.zone)
        self.assert_replay(session)

    def test_fixed_animation_source_incarnation_and_malformed_rollback(self):
        session=self.session(237020003);engine=session.engine
        source=self.add_card(session,name='Fixed Land Animation Fixture',ref='STALE-ANIMATION',trusted=True)
        engine.state.players['A'].mana_pool['C']=1
        self.prepare_main(session);offer=self.activation_offer(session,source)
        result = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':offer['id'],'pay':'auto'})
        old=source.logical_object_id
        engine.move_card(source.object_id,'hand',reason='bounded departure')
        engine.move_card(source.object_id,'battlefield',reason='bounded reentry')
        self.assertNotEqual(old,source.logical_object_id)
        self.resolve_stack(session)
        self.assertEqual({'land'},engine._type_parts(engine._effective_card_data(source)['type_line'])[0])
        self.assertFalse([effect for effect in engine.state.continuous_effects if effect.source_id==source.object_id])
        node=self.compile_runtime_fixture('Fixed Land Animation Fixture').faces[0].nodes[-1]
        effect=copy.deepcopy(node.effects[0]);effect['card']=source.ref
        effect['characteristics']['retain_types']=1
        before=authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):engine.apply_effect(effect,actor='A')
        self.assertEqual(before,authoritative_state_hash(engine.state))

    def compile_runtime_fixture(self,name):
        return compile_oracle_card(self.db.lookup(name),capability_registry=self.capabilities,capability_profile='commander_review')

    def test_fixed_animation_group_locks_controller_and_incarnation_membership(self):
        session=self.session(237020004,players=4);engine=session.engine
        first=self.add_card(session,name='Fixed Land Animation Fixture',ref='SET-LAND-A',trusted=True)
        second=self.add_card(session,name='Forest',ref='SET-LAND-B',seat='B',register=False)
        late=self.add_card(session,name='Forest',ref='SET-LAND-LATE',seat='C',zone='hand',register=False)
        node=self.compile_runtime_fixture('Fixed Land Set Fixture').faces[0].nodes[0]
        effect=engine._semantic_value(dict(node.effects[0]),self.stack_context(engine,'A'))
        engine.apply_effect(effect,actor='A')
        self.assertIn('creature',engine._type_parts(engine._effective_card_data(first)['type_line'])[0])
        self.assertIn('creature',engine._type_parts(engine._effective_card_data(second)['type_line'])[0])
        engine.move_card(late.object_id,'battlefield',reason='later entrant')
        self.assertNotIn('creature',engine._type_parts(engine._effective_card_data(late)['type_line'])[0])
        engine.change_control(second.object_id,'D',reason='control change')
        self.assertIn('creature',engine._type_parts(engine._effective_card_data(second)['type_line'])[0])
        engine.move_card(second.object_id,'hand',reason='leave set')
        engine.move_card(second.object_id,'battlefield',reason='new incarnation')
        self.assertNotIn('creature',engine._type_parts(engine._effective_card_data(second)['type_line'])[0])
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertNotIn('creature',engine._type_parts(engine._effective_card_data(first)['type_line'])[0])

    def test_historical_v1_characteristic_instruction_keeps_its_execution_path(self):
        # Genuine historical payload generated by the unchanged v1 leaf owner,
        # compared to that archived operation's exact layer result. This is a
        # descriptor-execution witness, not a claim that old records replay
        # across incompatible runtime fingerprints.
        session=self.session(237020006);engine=session.engine
        source=self.add_card(session,name='Artifact Animation Fixture',ref='V1-RESULT')
        descriptor=fixed_source_characteristics_effect_template(
            'This artifact becomes a 2/2 white and blue Bird artifact creature with flying until end of turn.',
            source_is_permanent=True,source_card_types=('artifact',)).effects[0]
        self.assertNotIn('schema_version',descriptor)
        effect=copy.deepcopy(descriptor);effect['card']=source.ref
        engine.apply_effect(effect,actor='A')
        current=engine._effective_card_data(source)
        self.assertEqual({'artifact','creature'},engine._type_parts(current['type_line'])[0])
        self.assertEqual({'bird','clue'},engine._type_parts(current['type_line'])[1])
        self.assertEqual(('2','2'),(current['power'],current['toughness']))
        self.assertEqual(['W','U'],current['colors'])

    def test_actual_v236_animation_record_fails_closed_before_reinterpretation(self):
        path=ROOT/'tests/fixtures/records/fixed-animation-v236-467d7008'
        provenance=json.loads((path/'provenance.json').read_text(encoding='utf-8'))
        self.assertEqual('oracle-ir-v236',provenance['compiler_version'])
        self.assertEqual('explicit_runtime_trust_incompatibility',provenance['current_runtime_disposition'])
        programs=json.loads((path/'semantics.json').read_text(encoding='utf-8'))['programs'].values()
        animation=next(p for p in programs if p['oracle_id']=='19000000-0000-4000-8000-000000000101')
        self.assertEqual('apply_source_characteristics_until_end_of_turn',animation['effects'][0]['op'])
        self.assertNotIn('schema_version',animation['effects'][0])
        self.assertEqual(5,len((path/'commands.jsonl').read_text(encoding='utf-8').splitlines()))
        with self.assertRaisesRegex(ValueError,'Runtime trust provenance mismatch in record manifest'):
            replay_record(path,self.db,verify=True)

    def test_fixed_animation_dependency_blocking_and_current_target_revalidation(self):
        # Exact-source capability failure is distinct from a legal target
        # becoming illegal after the cast has committed.
        blocked=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        row=next(value for value in blocked['capabilities'] if value['id']==SOURCE_CAPABILITY)
        row['status']='blocked';row['blockers']=['bounded dependency witness']
        from quorune.rules.capabilities import CapabilityRegistry
        registry=CapabilityRegistry(blocked)
        ir=compile_oracle_card(record('Target creature has base power and toughness 4/4 until end of turn.',type_line='Instant'),capability_registry=registry,capability_profile='commander_review')
        self.assertNotEqual('exact',ir.status)
        session=self.session(237020005);engine=session.engine
        spell=self.add_card(session,name='Fixed Frog Result Fixture',ref='REVALIDATE-SPELL',zone='hand',trusted=True)
        target=self.add_card(session,name='Source Growth Fixture',ref='REVALIDATE-TARGET',seat='B',trusted=True)
        engine.state.players['A'].mana_pool['U']=1
        self.prepare_main(session)
        action_id=f'cast:{spell.ref}'
        result=session.act('pilot:A',{'action_id':action_id,'targets':[target.ref],'pay':'auto'})
        self.assertTrue(result.ok,result.summary)
        engine.move_card(target.object_id,'hand',reason='target departure')
        self.resolve_stack(session)
        self.assertEqual('graveyard',spell.zone)
        self.assertFalse([effect for effect in engine.state.continuous_effects if any(identity.object_id==target.object_id for identity in effect.locked_objects)])

    @staticmethod
    def stack_context(engine,controller):
        from quorune.model import StackItem
        return StackItem(stack_id='fixed-set-context',ref='FIXED-SET-CONTEXT',kind='ability',controller=controller,label='Generic fixed set',targets=[])

    @staticmethod
    def prepare_main(session) -> None:
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        start_precombat_main(engine)
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine._issue_priority("A")

    @staticmethod
    def activation_offer(session, source: CardInstance) -> dict:
        engine = session.engine
        ability = engine._activated_abilities(source)[0]
        engine.pump()
        decision = session.packet("pilot:A", full=True)["decision"]
        return next(
            action
            for action in decision["ctx"]["legal"]["actions"]
            if action["id"] == f"activate:{source.ref}:{ability.ability_id}"
        )

    @staticmethod
    def resolve_stack(session) -> None:
        for _ in range(12):
            if not session.engine.state.stack:
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {"a": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Characteristic activation did not resolve")

    def activate(self, session, source: CardInstance) -> None:
        offer = self.activation_offer(session, source)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        self.resolve_stack(session)

    def test_artifact_animation_uses_one_multilayer_timestamp_and_replays(self):
        session = self.session(70261101, players=4)
        engine = session.engine
        source = self.add_card(
            session,
            name="Artifact Animation Fixture",
            ref="ANIMATE",
        )
        attacker = self.add_card(
            session,
            name="Goblin Engineer",
            ref="ANIMATE-FLYER",
            seat="B",
            register=False,
        )
        attacker.temporary_keywords = ["Flying"]
        engine.state.players["A"].mana_pool["C"] = 2
        self.prepare_main(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.activate(session, source)

        effective = engine._effective_card_data(source)
        card_types, subtypes, _supertypes = engine._type_parts(
            effective["type_line"]
        )
        self.assertEqual({"artifact", "creature"}, card_types)
        self.assertEqual({"bird", "clue"}, subtypes)
        self.assertEqual(["W", "U"], effective["colors"])
        self.assertEqual("2", effective["power"])
        self.assertEqual("2", effective["toughness"])
        self.assertIn("Flying", effective["keywords"])
        attacker.attacking = "A"
        engine.state.combat = CombatState(
            attackers_declared=True,
            attackers={attacker.object_id: "A"},
            defending_players=["A"],
        )
        self.assertTrue(engine._can_block(attacker, source)[0])
        attacker.attacking = None
        engine.state.combat = CombatState()
        components = [
            effect
            for effect in engine.state.continuous_effects
            if effect.source_id == source.object_id
        ]
        self.assertEqual(
            {Layer.TYPE, Layer.COLOR, Layer.ABILITY, Layer.POWER_TOUGHNESS},
            {effect.layer for effect in components},
        )
        self.assertEqual(1, len({effect.timestamp for effect in components}))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            packet = StateProjector(self.db, engine.state)._snapshot(principal)
            self.assertNotIn("continuous_effects", json.dumps(packet))

        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "source-animation-replay"
            session.save(game_dir)
            loaded = CommanderSession.load(self.db, game_dir)
            self.assertEqual(
                expected_hash,
                authoritative_state_hash(loaded.engine.state),
            )
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_source_effects_follow_incarnation_control_and_cleanup_boundaries(self):
        session = self.session(70261102)
        engine = session.engine
        growth = self.add_card(
            session,
            name="Source Growth Fixture",
            ref="GROWTH",
        )
        engine.state.players["A"].mana_pool["C"] = 1
        self.prepare_main(session)
        offer = self.activation_offer(session, growth)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        engine.change_control(
            growth.object_id,
            "B",
            reason="source characteristic control witness",
        )
        self.resolve_stack(session)
        self.assertEqual(3, engine._numeric_stat(growth.object_id, "power"))
        self.assertIn(
            "first strike",
            engine._combat_keywords(growth),
        )
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertEqual(1, engine._numeric_stat(growth.object_id, "power"))

        engine.change_control(growth.object_id, "A", reason="reset witness")
        engine.state.players["A"].mana_pool["C"] = 1
        self.prepare_main(session)
        offer = self.activation_offer(session, growth)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        engine.move_card(growth.object_id, "graveyard", log=False)
        engine.move_card(
            growth.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.resolve_stack(session)
        self.assertEqual(1, engine._numeric_stat(growth.object_id, "power"))
        self.assertNotIn("first strike", engine._combat_keywords(growth))

    def test_animation_updates_dynamic_counts_and_detaches_equipment(self):
        session = self.session(70261103)
        engine = session.engine
        source = self.add_card(
            session,
            name="Equipment Animation Fixture",
            ref="ANIMATE-EQUIPMENT",
        )
        recipient = self.add_card(
            session,
            name="Goblin Engineer",
            ref="ANIMATE-RECIPIENT",
            register=False,
        )
        queen = self.add_card(
            session,
            name="Queen Allenal of Ruadach",
            ref="ANIMATE-COUNT",
        )
        engine.state.players["A"].mana_pool["C"] = 4
        self.prepare_main(session)
        equipped = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"activate:{source.ref}:ab2",
                "targets": [recipient.ref],
            },
        )
        self.resolve_stack(session)
        self.assertEqual(recipient.object_id, source.attached_to)
        self.assertEqual(2, engine._numeric_stat(queen.object_id, "power"))
        engine.state.players["A"].mana_pool["C"] = 3
        self.prepare_main(session)
        self.activate(session, source)

        self.assertIsNone(source.attached_to)
        self.assertNotIn(source.object_id, recipient.attachments)
        self.assertEqual(3, engine._numeric_stat(queen.object_id, "power"))
        self.assertEqual(1, engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(5, engine._numeric_stat(source.object_id, "toughness"))

    def test_malformed_source_characteristics_roll_back_atomically(self):
        session = self.session(70261104)
        engine = session.engine
        source = self.add_card(
            session,
            name="Source Keywords Fixture",
            ref="SOURCE-ROLLBACK",
        )
        effect = copy.deepcopy(
            fixed_source_characteristics_effect_template(
                "This creature gains vigilance and lifelink until end of turn.",
                source_is_permanent=True,
                source_card_types=("creature",),
            ).effects[0]
        )
        effect["card"] = source.ref
        effect["keywords"] = ["Vigilance", "Vigilance"]
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            engine.apply_effect(effect, actor="A")
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_explicit_zero_source_modifier_preserves_state(self):
        session = self.session(70261109)
        engine = session.engine
        source = self.add_card(session, name="Source Growth Fixture", ref="SOURCE-ZERO")
        template = FixedSourceCharacteristicsTemplate(source_kind="creature", power=0, toughness=0)
        effect = {**template.effects[0], "card": source.ref}
        before = authoritative_state_hash(engine.state)
        self.assertEqual(source.ref, engine.apply_effect(effect, actor="A"))
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_targeted_shadow_uses_shared_keyword_and_block_legality(self):
        session = self.session(70261105, players=4)
        engine = session.engine
        spell = self.add_card(
            session,
            name="Target Shadow Fixture",
            ref="TARGET-SHADOW",
            zone="hand",
        )
        target = self.add_card(
            session,
            name="Goblin Engineer",
            ref="TARGET-SHADOW-BLOCKER",
            register=False,
        )
        attacker = self.add_card(
            session,
            name="Goblin Engineer",
            ref="TARGET-SHADOW-ATTACKER",
            seat="B",
            register=False,
        )
        attacker.temporary_keywords = ["Shadow"]
        attacker.attacking = "A"
        engine.state.combat = CombatState(
            attackers_declared=True,
            attackers={attacker.object_id: "A"},
            defending_players=["A"],
        )
        self.assertFalse(engine._can_block(attacker, target)[0])
        attacker.attacking = None
        engine.state.combat = CombatState()

        engine.state.players["A"].mana_pool["U"] = 1
        self.prepare_main(session)
        engine.permissions.invalidate_current()
        engine._cast(
            "A",
            {"card": spell.ref, "targets": [target.ref], "pay": "auto"},
        )
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("graveyard", spell.zone)
        self.assertIn("shadow", engine._combat_keywords(target))
        attacker.attacking = "A"
        engine.state.combat = CombatState(
            attackers_declared=True,
            attackers={attacker.object_id: "A"},
            defending_players=["A"],
        )
        self.assertTrue(engine._can_block(attacker, target)[0])


class TemporarySourceKeywordRuntimeTests(unittest.TestCase):
    # CR 702.14c and 611.2a: granted Forestwalk changes blocking only when
    # the defending player controls a Forest; the Basic supertype is irrelevant.
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "temporary-source-keywords.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/temporary-source-keyword-cards.json"], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Temporary source keywords", land_count=99)

    tearDownClass = native_database_teardown()

    import test_bound_effect_programs as _witnesses
    session = _witnesses.BoundEffectProgramRuntimeTests.session
    add = _witnesses.BoundEffectProgramRuntimeTests.add
    checkpoint = _witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = _witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = _witnesses.BoundEffectProgramRuntimeTests.replay

    def test_original_duo_temporary_forestwalk_changes_real_block_offers_and_commands(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        for forest_seat in ("A", "B"):
            with self.subTest(forest_controller=forest_seat):
                session = self.session(335010 + (forest_seat == "B"))
                engine = session.engine
                source = self.add(engine, "Tattermunge Duo")
                ordinary = self.add(engine, "Generic Bound Body", ref="ordinary-attacker")
                blocker = self.add(engine, "Generic Bound Body", seat="B")
                self.add(engine, "Generic Source Keyword Nonbasic Forest", seat=forest_seat)
                spell = self.add(engine, "Generic Source Keyword Green Flash", zone="hand")
                program = compile_best_available_card_program(self.db, self.db.lookup(source.printed_name),
                    semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile="commander_review")
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                engine.permissions.invalidate_current()
                session.state.pending_decision = None
                session.state.active_player = "A"
                session.state.started = True
                session.state.phase = "combat"
                session.state.step = "declare_attackers"
                session.state.phase_index = 5
                session.state.combat = CombatState()
                session.state.players["A"].mana_pool.update({"G": 1})
                source.acquired_control_turn_count = -1
                ordinary.acquired_control_turn_count = -1
                engine._issue_attackers()
                self.checkpoint(session)
                attack = session.act("pilot:A", {"a": "attack", "atk": {source.ref: "B", ordinary.ref: "B"}})
                self.assertTrue(attack.ok, attack.summary)
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(action for action in actions if action.get("card") == spell.ref)
                cast = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(cast.ok, cast.summary)
                self.resolve(session)
                self.assertIn("Forestwalk", engine._effective_card_data(session.state.cards[source.object_id])["keywords"])
                self.assertEqual(0, session.state.players["A"].mana_pool.get("G", 0))
                for _ in range(12):
                    if session.state.pending_decision.kind == "combat.blockers":
                        break
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    passed = session.act(session.pending_principals()[0], {"action_id": "pass"})
                    self.assertTrue(passed.ok, passed.summary)
                self.assertEqual("combat.blockers", session.state.pending_decision.kind)
                for seat in "ACD":
                    self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
                legal = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"][blocker.ref]
                self.assertEqual(forest_seat != "B", source.ref in legal)
                self.assertIn(ordinary.ref, legal)
                session = self.replay(session, load=True)
                before = authoritative_state_hash(session.state)
                wrong = session.act("pilot:C", {"a": "block", "blk": {blocker.ref: source.ref}})
                self.assertFalse(wrong.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                if forest_seat == "B":
                    rejected = session.act("pilot:B", {"a": "block", "blk": {blocker.ref: source.ref}})
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    blocks = {}
                else:
                    blocks = {blocker.ref: source.ref}
                accepted = scenario.accepted_action(self, session.act, "pilot:B", {"a": "block", "blk": blocks})
                self.replay(session, load=True)


class ChosenCreatureTypeNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename="temporary-creature-types.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "temporary-source-keyword-cards.json",
        ),
        deck_name="Temporary creature type",
        land_count=24,
    )

    def activate_type(self, session, source, targets=()):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(action for action in actions if action["id"].startswith(f"activate:{source.ref}:"))
        result = session.act("pilot:A", {"action_id": offer["id"], "targets": list(targets), "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("priority", session.state.pending_decision.kind)
        self.assertEqual(list(targets), session.state.stack[-1].targets)

    def type_options(self, session):
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(["pilot:A"], session.pending_principals())
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
        return next(action for action in actions if action["id"] == "choose")["choice_schema"]["legal_values"]

    def choose_type(self, session, value):
        result = session.act("pilot:A", {"action_id": "choose", "creature_type": value})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))

    @staticmethod
    def subtypes(session, card):
        return session.engine._effective_type_parts(session.state.cards[card.object_id])[1]

    def test_mistform_wall_choice_expires_and_cannot_follow_source_reentry(self):
        session = self.session(611821001)
        source = self.add(session.engine, "Mistform Wall")
        hand = session.state.players["A"].zones["hand"]
        session.engine.move_card(hand[0], "library")
        blink = self.add(session.engine, "Cloudshift", zone="hand")
        printed = self.subtypes(session, source)
        self.assertIn("defender", session.engine._combat_keywords(source))
        scenario.prepare_checkpoint(self, session, source, mana={"C": 2, "W": 1})
        self.activate_type(session, source)
        reentry = self.replay(session, load=True)

        options = self.type_options(session)
        self.assertIn("Wall", options)
        self.assertIn("Time Lord", options)
        before = authoritative_state_hash(session.state)
        for actor, value in (("B", "Wizard"), ("A", "Forest")):
            self.assertFalse(session.act(f"pilot:{actor}", {"action_id": "choose", "creature_type": value}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.choose_type(session, "Wizard")
        current = session.state.cards[source.object_id]
        self.assertEqual({"wizard"}, self.subtypes(session, source))
        self.assertNotIn("defender", session.engine._combat_keywords(current))
        self.assertNotIn("chosen_creature_type", current.annotations)
        turn = session.state.turn_sequence
        self.until(session, lambda game: game.state.turn_sequence != turn)
        self.assertEqual(printed, self.subtypes(session, source))
        self.assertIn("defender", session.engine._combat_keywords(session.state.cards[source.object_id]))
        self.replay(session, load=True)

        original = reentry.state.cards[source.object_id].logical_object_id
        self.cast(reentry, "A", blink, [source.ref])
        self.resolve_top(reentry)
        self.assertNotEqual(original, reentry.state.cards[source.object_id].logical_object_id)
        self.assertIsNone(self.resolve(reentry))
        self.assertEqual(printed, self.subtypes(reentry, source))
        self.replay(reentry, load=True)

    def test_unnatural_selection_keeps_declared_target_and_excludes_wall(self):
        session = self.session(611821002)
        source = self.add(session.engine, "Unnatural Selection")
        target = self.add(session.engine, "Generic Bound Body", seat="B")
        blink = self.add(session.engine, "Cloudshift", seat="B", zone="hand")
        self.add(session.engine, "Generic Bound Plains", seat="B", ref="blink-payment")
        printed = self.subtypes(session, target)
        scenario.prepare_checkpoint(self, session, source, mana={"C": 1})
        self.activate_type(session, source, [target.ref])
        reentry = self.replay(session, load=True)

        options = self.type_options(session)
        self.assertNotIn("Wall", options)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "creature_type": "wall"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose_type(session, "Wizard")
        self.assertEqual({"wizard"}, self.subtypes(session, target))
        self.replay(session, load=True)

        self.cast(reentry, "B", blink, [target.ref])
        self.resolve_top(reentry)
        self.assertIsNone(self.resolve(reentry))
        self.assertEqual(printed, self.subtypes(reentry, target))
        self.replay(reentry, load=True)

    def test_mistform_mask_uses_attachment_last_known_information_after_departure(self):
        session = self.session(611821003)
        aura = self.add(session.engine, "Mistform Mask", zone="hand")
        target = self.add(session.engine, "Universal Automaton", seat="B")
        destroy = self.add(session.engine, "Disenchant", zone="hand")
        scenario.prepare_checkpoint(self, session, aura, mana={"C": 4, "W": 1, "U": 1})
        self.cast(session, "A", aura, [target.ref])
        self.assertIsNone(self.resolve(session))
        self.assertGreater(len(self.subtypes(session, target)), 300)
        self.activate_type(session, session.state.cards[aura.object_id])
        self.cast(session, "A", destroy, [session.state.cards[aura.object_id].ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[aura.object_id].zone)
        self.assertIn("Time Lord", self.type_options(session))
        self.choose_type(session, "Time Lord")
        current = session.state.cards[target.object_id]
        types, subtypes, _ = session.engine._effective_type_parts(current)
        self.assertEqual({"artifact", "creature"}, types)
        self.assertEqual({"time lord"}, subtypes)
        self.replay(session, load=True)

    def test_standardize_and_wakecaster_lock_current_group(self):
        for activated in (False, True):
            with self.subTest(activated=activated):
                session = self.session(611821004 + activated)
                source = self.add(session.engine, "Mistform Wakecaster" if activated else "Standardize",
                                  zone="battlefield" if activated else "hand")
                source.acquired_control_turn_count = -1
                own = self.add(session.engine, "Generic Bound Body", ref="own-creature")
                foreign = self.add(session.engine, "Generic Bound Body", seat="B", ref="foreign-creature")
                later = self.add(session.engine, "Phyrexian Walker", zone="hand")
                foreign_printed = self.subtypes(session, foreign)
                scenario.prepare_checkpoint(self, session, source, mana={"C": 2, "U": 2})
                if activated:
                    ability, = (ability for ability in session.engine._activated_abilities(source) if ability.tap_source)
                    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer = next(action for action in actions
                                 if action["id"] == f"activate:{source.ref}:{ability.ability_id}")
                    accepted = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertTrue(session.state.cards[source.object_id].tapped)
                else:
                    self.cast(session, "A", source)
                self.assertEqual([], session.state.stack[-1].targets)
                self.assertEqual(activated, "Wall" in self.type_options(session))
                self.choose_type(session, "Dragon")
                self.assertEqual({"dragon"}, self.subtypes(session, own))
                self.assertEqual(foreign_printed if activated else {"dragon"}, self.subtypes(session, foreign))
                self.cast(session, "A", later)
                self.assertIsNone(self.resolve(session))
                self.assertNotIn("dragon", self.subtypes(session, later))
                self.assertEqual({"dragon"}, self.subtypes(session, own))
                self.replay(session, load=True)

    def test_trickery_charm_modal_target_and_resolution_type_are_separate(self):
        session = self.session(611821006)
        spell = self.add(session.engine, "Trickery Charm", zone="hand")
        target = self.add(session.engine, "Generic Bound Body", seat="B")
        scenario.prepare_checkpoint(self, session, spell, mana={"U": 1})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered = next(action for action in actions if action["id"] == f"cast:{spell.ref}")
        cast = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": offered["id"], "modes": ["mode_2"], "targets": [target.ref], "pay": "auto",
        })
        self.assertEqual("priority", session.state.pending_decision.kind)
        self.assertIn("Wall", self.type_options(session))
        self.choose_type(session, "Wizard")
        self.assertEqual({"wizard"}, self.subtypes(session, target))
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()



class FixedBaseSubtypeNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        supplement = {"schema_version": 1, "cards": [], "rulings": []}
        for file, name in ((FIXTURE, "Turn to Frog"),
                           (ROOT / "tests/fixtures/source-attack-alone-cards.json", "Vedalken Orrery")):
            data = json.loads(file.read_text(encoding="utf-8"))
            card, = (row for row in data["cards"] if row["name"] == name)
            supplement["cards"].append(card)
            supplement["rulings"].extend(row for row in data["rulings"] if row["oracle_id"] == card["oracle_id"])
        supplement_path = directory / "base-subtype-support.json"
        supplement_path.write_text(json.dumps(supplement), encoding="utf-8")
        database = directory / "base-subtype.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/chosen-creature-type-temporary-modifiers-cards.json",
            supplement_path,
        ], database)
        attach_fixture_db_deck(
            cls,
            database,
            'Fixed subtype base',
            commander='Isamaru, Hound of Konda',
        )

    def _activate_shepherd(self, session, source):
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertEqual("activated_ability", session.state.stack[-1].kind)
        self.assertFalse(session.state.stack[-1].targets)

    def _check_permanent(self, session, permanent, *, stats, subtypes):
        engine = session.engine
        current = session.state.cards[permanent.object_id]
        self.assertEqual(("battlefield", stats), (current.zone,
            tuple(engine._numeric_stat(current.object_id, key) for key in ("power", "toughness"))))
        self.assertEqual(set(subtypes), set(engine._effective_type_parts(current)[1]))

    def test_shepherd_samples_each_resolution_and_expires_fixed_base_and_added_subtype(self):
        session = self.session(849061)
        engine = session.engine
        source = self.add(engine, "Allosaurus Shepherd")
        first = self.add(engine, "Elvish Mystic", ref="SHEPHERD-FIRST")
        early = self.add(engine, "Llanowar Elves", ref="SHEPHERD-EARLY", zone="hand")
        late = self.add(engine, "Elvish Mystic", ref="SHEPHERD-LATE", zone="hand")
        opponent_elf = self.add(engine, "Llanowar Elves", ref="SHEPHERD-OTHER", seat="B")
        other_type = self.add(engine, "Grizzly Bears")
        later_layers = self.add(engine, "Turn to Frog", zone="hand")
        self.add(engine, "Vedalken Orrery")
        first.counters["+1/+1"] = 1
        scenario.prepare_checkpoint(self, session, source, mana={"C": 9, "G": 6, "U": 1})

        self._activate_shepherd(session, source)
        self.cast(session, "A", early)
        self.resolve_top(session)
        self._check_permanent(session, early, stats=(1, 1), subtypes={"elf", "druid"})
        self.resolve_top(session)
        self._check_permanent(session, source, stats=(5, 5), subtypes={"dinosaur", "elf", "shaman"})
        self._check_permanent(session, first, stats=(6, 6), subtypes={"dinosaur", "elf", "druid"})
        self._check_permanent(session, early, stats=(5, 5), subtypes={"dinosaur", "elf", "druid"})
        self._check_permanent(session, opponent_elf, stats=(1, 1), subtypes={"elf", "druid"})
        self._check_permanent(session, other_type, stats=(2, 2), subtypes={"bear"})
        spectator_data = json.dumps(session.packet("pilot:B", full=True))
        self.assertNotIn(late.ref, spectator_data)
        session = self.replay(session, load=True)

        self.cast(session, "A", late)
        self.resolve_top(session)
        self._check_permanent(session, late, stats=(1, 1), subtypes={"elf", "druid"})
        self._activate_shepherd(session, source)
        self.resolve_top(session)
        self._check_permanent(session, late, stats=(5, 5), subtypes={"dinosaur", "elf", "druid"})

        self.cast(session, "A", later_layers, [first.ref])
        self.resolve_top(session)
        self._check_permanent(session, first, stats=(2, 2), subtypes={"frog"})
        self._check_permanent(session, late, stats=(5, 5), subtypes={"dinosaur", "elf", "druid"})

        turn = session.state.turn_sequence
        self.until(session, lambda game: game.state.turn_sequence > turn)
        self._check_permanent(session, first, stats=(2, 2), subtypes={"elf", "druid"})
        self._check_permanent(session, early, stats=(1, 1), subtypes={"elf", "druid"})
        self._check_permanent(session, late, stats=(1, 1), subtypes={"elf", "druid"})
        self.replay(session, load=True)

    def test_shepherd_preserves_own_and_controlled_green_spell_counter_rules(self):
        session = self.session(849062)
        engine = session.engine
        source = self.add(engine, "Allosaurus Shepherd", zone="hand")
        green = self.add(engine, "Llanowar Elves", zone="hand")
        blue = self.add(engine, "Turn to Frog", zone="hand")
        counters = [self.add(engine, "Counterspell", ref=f"SHEPHERD-COUNTER-{index}",
                             seat="B", zone="hand") for index in range(3)]
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 1, "G": 2, "U": 1})
        session.state.players["B"].mana_pool["U"] = 6
        self.checkpoint(session)

        for spell, response, surviving in zip((source, green, blue), counters, (True, True, False), strict=True):
            self.cast(session, "A", spell, [source.ref] if spell is blue else ())
            item = session.state.stack[-1]
            self.cast(session, "B", response, [item.ref])
            self.resolve_top(session)
            self.assertEqual("stack" if surviving else "graveyard", session.state.cards[spell.object_id].zone)
            if surviving:
                self.resolve_top(session)
                self.assertEqual("battlefield", session.state.cards[spell.object_id].zone)
        self.replay(session, load=True)

    def test_shepherd_requires_closed_base_and_subtype_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.resolution_characteristic_model import FIXED_SUBTYPE_BASE_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry

        original = self.db.lookup("Allosaurus Shepherd")
        ir = compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        node, = (node for node in ir.faces[0].nodes if node.kind == "activated_ability")
        self.assertIn(FIXED_SUBTYPE_BASE_CAPABILITY, node.capability_dependencies)
        self.assertIsNone(node.target_schema)
        effect, = node.effects
        spec, query = fixed_resolution_characteristic_instruction(effect)
        self.assertEqual(("Dinosaur", (5, 5), ("elf",)), (spec.subtype, spec.base_power_toughness, query.subtypes_all))
        layer, stats = spec.layer_operations()
        self.assertEqual((Layer.TYPE, "4", (ContinuousOperation("add_types", ("Dinosaur",), field="subtypes"),)), layer)
        self.assertEqual((Layer.POWER_TOUGHNESS, "7b"), stats[:2])

        for changes in (
            {"predicate": {**effect["predicate"], "controller": "$target.0"}},
            {"predicate": {**effect["predicate"], "types_all": []}},
            {"characteristics": {**effect["characteristics"], "base_power_toughness": [True, 5]}},
            {"characteristics": {**effect["characteristics"], "keywords": ["First Strike"]}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                fixed_resolution_characteristic_instruction({**effect, **changes})
        for text in (
            original.oracle_text.replace("each Elf creature you control", "each Elf creature"),
            original.oracle_text.replace("in addition to its other creature types", "and loses its other creature types"),
            original.oracle_text.replace("Until end of turn", "Until your next turn"),
        ):
            with self.subTest(text=text):
                mutated = compile_oracle_card(replace(original, oracle_text=text), capability_registry=self.registry,
                                              capability_profile="commander_review")
                self.assertNotEqual("exact", mutated.status)
        session = self.session(849063)
        source = self.add(session.engine, "Allosaurus Shepherd")
        self.assert_closed(session, source)
        program, = (p for p in session.engine.semantics.programs_for_oracle(original.oracle_id) if p.event == "activate")
        deps = tuple(dep for dep in program.capability_dependencies if dep != FIXED_SUBTYPE_BASE_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"], bound)
        self.assertIn("capability:undeclared_runtime_dependency:" + FIXED_SUBTYPE_BASE_CAPABILITY, bound["blockers"])

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for dependency in (FIXED_SUBTYPE_BASE_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
                           "continuous.resolution.fixed_source_characteristics_until_end_of_turn"):
            with self.subTest(dependency=dependency):
                blocked = copy.deepcopy(raw)
                row = next(item for item in blocked["capabilities"] if item["id"] == dependency)
                row.update(status="blocked", blockers=["Required fixed subtype or base owner withdrawn"])
                candidate = compile_oracle_card(original, capability_registry=CapabilityRegistry(blocked),
                                                capability_profile="commander_review")
                self.assertNotEqual("exact", candidate.status)


class IndefiniteAnimationNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='indefinite-source-animation.sqlite3',
        sources=('bound-effect-program-cards.json', 'fixed-source-characteristic-effects.json'),
        deck_name='Indefinite animation',
        land_count=24,
    )

    def test_indefinite_source_animation_requires_duration_and_protection_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.resolution_characteristic_model import (
            INDEFINITE_SOURCE_ANIMATION_CAPABILITY, INDEFINITE_SOURCE_ANIMATION_VERSION,
        )

        session = self.session(849001)
        source = self.add(session.engine, "Opal Guardian")
        self.assert_closed(session, source)
        program, = (p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "spell.cast")
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry,
            profile="commander_review")["strict"])
        effect, = program.effects
        self.assertEqual(("$source.zone_object", INDEFINITE_SOURCE_ANIMATION_VERSION),
            (effect["card"], effect["schema_version"]))
        self.assertEqual("R", effect["characteristics"]["protection_color"])
        for capability in (INDEFINITE_SOURCE_ANIMATION_CAPABILITY, "protection.typed.debt"):
            dependencies = tuple(value for value in program.capability_dependencies if value != capability)
            self.assertIn(capability, program.capability_dependencies)
            withdrawn = replace(program, capability_dependencies=dependencies,
                capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
            result = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, result["blockers"])
        for changed in ({"card": "$target.0"}, {"schema_version": 17.0}, {"duration": "until_end_of_turn"},
                        {"characteristics": {**effect["characteristics"], "protection_color": "event_colors"}}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                fixed_resolution_characteristic_instruction({**effect, **changed})
        dynamic = record(
            "When an opponent casts a creature spell, if this permanent is an enchantment, "
            "it becomes a 4/4 Giant creature with protection from each of that spell's colors.",
            type_line="Enchantment",
        )
        self.assertNotEqual("exact", compile_oracle_card(dynamic, capability_registry=self.registry).status)

    def test_opal_guardian_animates_after_countered_opponent_spell_and_protects(self):
        session = self.session(849002)
        engine = session.engine
        source = self.add(engine, "Opal Guardian")
        own = self.add(engine, "Ornithopter", zone="hand")
        first_bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand", ref="animation-wrong-type")
        protected_bolt = self.add(engine, "Lightning Bolt", seat="C", zone="hand", ref="animation-protection")
        creature = self.add(engine, "Ambush Viper", seat="B", zone="hand")
        counter = self.add(engine, "Counterspell", zone="hand")
        private = self.add(engine, "Faerie Invaders", seat="D", zone="hand", ref="animation-private")
        self.assert_closed(session, source)
        self.prepare(session, mana={"U": 2})
        session.state.players["B"].mana_pool.update({"G": 2, "R": 1})
        session.state.players["C"].mana_pool["R"] = 1
        self.checkpoint(session)
        self.cast(session, "A", own)
        self.assertEqual(0, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        self.cast(session, "B", first_bolt, ["A"])
        self.assertEqual(0, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        self.cast(session, "B", creature)
        self.assertEqual(1, self.trigger_count(session, source))
        creature_spell = next(item for item in session.state.stack if item.kind == "spell")
        self.cast(session, "A", counter, [creature_spell.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[creature.object_id].zone)
        self.assertEqual(({"creature"}, {"gargoyle"}),
            engine._effective_type_parts(session.state.cards[source.object_id])[:2])
        self.assertEqual((3, 4), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))
        self.priority(session, "C")
        actions = session.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"] == "cast:" + protected_bolt.ref)
        self.assertNotIn(source.ref, offer["target_schema"]["legal_refs"])
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:C", {"action_id": offer["id"], "targets": [source.ref], "pay": "auto"})
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertNotIn(private.ref, json.dumps(session.packet("pilot:A", full=True)))
        self.replay(session, load=True)

    def test_indefinite_animation_rechecks_enchantment_survives_cleanup_and_ends_on_reentry(self):
        from quorune.continuous_effects import ContinuousEffectDuration

        session = self.session(849003)
        engine = session.engine
        source = self.add(engine, "Opal Champion")
        viper = self.add(engine, "Ambush Viper", seat="B", zone="hand")
        faerie = self.add(engine, "Faerie Invaders", seat="B", zone="hand")
        blink = self.add(engine, "Cloudshift", zone="hand")
        self.add(engine, "Generic Bound Plains")
        self.assert_closed(session, source)
        self.prepare(session)
        session.state.players["B"].mana_pool.update({"C": 5, "G": 1, "U": 1})
        filler = session.state.players["A"].zones["hand"][0]
        engine.move_card(filler, "library", log=False)
        self.checkpoint(session)
        self.cast(session, "B", viper)
        self.cast(session, "B", faerie)
        self.assertEqual(2, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        old_id = source.logical_object_id
        layers = [effect for effect in session.state.continuous_effects if effect.source_id == source.object_id]
        self.assertEqual(3, len(layers))
        self.assertEqual(1, len({effect.timestamp for effect in layers}))
        self.assertEqual({ContinuousEffectDuration.ZONE_OBJECT}, {effect.duration for effect in layers},
            "Animation must belong to the battlefield incarnation")
        initial_turn = session.state.turn_sequence
        self.until(session, lambda s: s.state.turn_sequence > initial_turn
            and s.state.pending_decision is not None and s.state.pending_decision.kind == "priority")
        self.assertEqual({"creature"}, engine._effective_type_parts(session.state.cards[source.object_id])[0])
        self.cast(session, "A", blink, [source.ref])
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[source.object_id]
        self.assertNotEqual(old_id, returned.logical_object_id)
        self.assertEqual({"enchantment"}, engine._effective_type_parts(returned)[0])
        self.replay(session, load=True)

    def test_cast_trigger_returns_only_the_original_source_to_its_owner(self):
        cases = (("loss", "Turn to Frog"), ("reentry", "Flicker of Fate"), ("ownership", "Ambush Viper"))
        for seed, (mode, response) in enumerate(cases, 849005):
            with self.subTest(mode=mode):
                session = self.session(seed)
                engine = session.engine
                source = self.add(engine, "Jackalope Herd", seat="B" if mode == "ownership" else "A")
                own = self.add(engine, "Ornithopter", zone="hand")
                interrupt = self.add(engine, response, seat="B", zone="hand")
                for card in (source, interrupt):
                    self.assert_closed(session, card)
                if mode == "ownership":
                    engine.change_control(source.object_id, "A", reason="Prepared controller-owner distinction")
                    self.assertEqual(("B", "A"), (source.owner, source.controller))
                self.prepare(session)
                session.state.players["B"].mana_pool.update({"C": 2, "U": 1, "W": 1, "G": 1})
                self.checkpoint(session)
                if mode != "reentry":
                    self.cast(session, "B", interrupt, [source.ref] if mode == "loss" else [])
                    self.assertEqual(0, self.trigger_count(session, source))
                    self.assertIsNone(self.resolve(session))
                if mode == "loss":
                    self.assertTrue(any(operation.op == "remove_all_abilities"
                        for effect in session.state.continuous_effects for operation in effect.operations))

                self.cast(session, "A", own)
                self.assertEqual(0 if mode == "loss" else 1, self.trigger_count(session, source))
                if mode == "reentry":
                    original = source.logical_object_id
                    self.cast(session, "B", interrupt, [source.ref])
                    self.resolve_top(session)
                    self.assertNotEqual(original, session.state.cards[source.object_id].logical_object_id)
                    self.assertEqual(1, self.trigger_count(session, source))
                elif mode == "ownership":
                    self.assertEqual("A", session.state.stack[-1].controller)
                    self.resolve_top(session)
                    self.assertEqual(["spell"], [item.kind for item in session.state.stack])
                    self.assertIn(source.object_id, session.state.players["B"].zones["hand"])
                    self.assertNotIn(source.object_id, session.state.players["A"].zones["hand"])

                self.assertIsNone(self.resolve(session))
                self.assertEqual("hand" if mode == "ownership" else "battlefield",
                    session.state.cards[source.object_id].zone)
                self.assertEqual("battlefield", session.state.cards[own.object_id].zone)
                self.replay(session, load=True)

    def test_enchantment_form_and_cast_keyword_require_independent_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.resolution_characteristic_model import (
            INDEFINITE_ENCHANTMENT_FORM_CAPABILITY, INDEFINITE_ENCHANTMENT_FORM_VERSION,
        )
        from quorune.rules.spell_cast_events import (
            SPELL_CAST_KEYWORD_CAPABILITY, SpellCastEventError, spell_cast_keyword_condition_dependencies,
        )

        session = self.session(850001)
        acrolith = self.add(session.engine, "Opal Acrolith")
        spider = self.add(session.engine, "Hidden Spider")
        for source in (acrolith, spider):
            self.assert_closed(session, source)
        form, = (p for p in session.engine.semantics.programs_for_oracle(acrolith.oracle_id)
                 if any(e.get("schema_version") == INDEFINITE_ENCHANTMENT_FORM_VERSION for e in p.effects))
        cast, = session.engine.semantics.programs_for_oracle(spider.oracle_id)
        for program, capability in (
            (form, INDEFINITE_ENCHANTMENT_FORM_CAPABILITY),
            (cast, SPELL_CAST_KEYWORD_CAPABILITY),
            (cast, "trigger.event.normalized_spell_cast"),
        ):
            self.assertIn(capability, program.capability_dependencies)
            dependencies = tuple(cap for cap in program.capability_dependencies if cap != capability)
            closure = self.registry.closure(dependencies, profile="commander_review").to_dict() if dependencies else None
            withdrawn = replace(program, capability_dependencies=dependencies, capability_closure=closure)
            binding = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, binding["blockers"])
        effect, = form.effects
        for changed in ({"card": "$target.0"}, {"characteristics": {"card_type": "Artifact"}},
                        {"schema_version": 18.0}, {"duration": "until_end_of_turn"}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                fixed_resolution_characteristic_instruction({**effect, **changed})
        with self.assertRaises(SpellCastEventError):
            spell_cast_keyword_condition_dependencies({"field": "keywords", "op": "contains_any", "value": ["reach"]})

    def test_opal_acrolith_reverts_through_zero_cost_and_animates_again(self):
        from quorune.continuous_effects import ContinuousEffectDuration

        session = self.session(850002)
        engine = session.engine
        source = self.add(engine, "Opal Acrolith")
        viper = self.add(engine, "Ambush Viper", seat="B", zone="hand")
        faerie = self.add(engine, "Faerie Invaders", seat="B", zone="hand")
        source.counters["+1/+1"] = 1
        self.assert_closed(session, source)
        self.prepare(session)
        session.state.players["B"].mana_pool.update({"C": 5, "G": 1, "U": 1})
        self.checkpoint(session)
        identity = source.logical_object_id

        self.cast(session, "B", viper)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(({"creature"}, {"soldier"}), engine._effective_type_parts(source)[:2])
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[source.object_id]
        self.assertEqual(({"enchantment"}, set()), engine._effective_type_parts(current)[:2])
        self.assertEqual(1, current.counters["+1/+1"])
        layers = [effect for effect in session.state.continuous_effects if effect.source_id == source.object_id]
        newest = max(layers, key=lambda effect: effect.timestamp)
        self.assertEqual(Layer.TYPE, newest.layer)
        self.assertEqual(ContinuousEffectDuration.ZONE_OBJECT, newest.duration,
                         "Enchantment form belongs to the original incarnation")

        self.cast(session, "B", faerie)
        self.assertEqual(1, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(({"creature"}, {"soldier"}),
                         engine._effective_type_parts(session.state.cards[source.object_id])[:2])
        self.assertEqual((3, 5), (engine._numeric_stat(source.object_id, "power"),
                                  engine._numeric_stat(source.object_id, "toughness")))
        self.assertEqual(identity, session.state.cards[source.object_id].logical_object_id)
        self.replay(session, load=True)

    def test_hidden_stag_reverts_on_controller_land_play_and_reanimates_on_opponent_play(self):
        session = self.session(850003)
        engine = session.engine
        source = self.add(engine, "Hidden Stag", seat="B")
        lands = {seat: self.add(engine, "Forest", seat=seat, zone="hand", ref=f"stag-land-{seat}")
                 for seat in "ABC"}
        self.assert_closed(session, source)
        self.prepare(session)
        filler = session.state.players["B"].zones["hand"][0]
        engine.move_card(filler, "library", log=False)
        self.checkpoint(session)
        identity = source.logical_object_id

        for seat, types in (("A", {"creature"}), ("B", {"enchantment"}), ("C", {"creature"})):
            with self.subTest(seat=seat):
                self.until(session, lambda s: s.state.active_player == seat and s.state.phase == "precombat_main"
                    and s.state.pending_decision is not None and s.state.pending_decision.kind == "priority")
                self.priority(session, seat)
                packet = session.packet(f"pilot:{seat}", full=True)
                offer = next(row for row in packet["decision"]["ctx"]["legal"]["actions"]
                             if row["id"].startswith("play-land:") and row.get("card") == lands[seat].ref)
                command = {"action_id": offer["id"]}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:D", command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = scenario.accepted_action(self, session.act, f"pilot:{seat}", command)
                self.assertEqual(1, self.trigger_count(session, source))
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[source.object_id]
                self.assertEqual(types, engine._effective_type_parts(current)[0])
                self.assertEqual(identity, current.logical_object_id)
        self.replay(session, load=True)

    def test_hidden_spider_reads_actual_flying_and_preserves_face_down_privacy(self):
        session = self.session(850004)
        engine = session.engine
        source = self.add(engine, "Hidden Spider", seat="B")
        printed = self.add(engine, "Sootfeather Flock", zone="hand")
        own = self.add(engine, "Faerie Invaders", seat="B", zone="hand", ref="spider-own-flier")
        rival = self.add(engine, "Faerie Invaders", zone="hand", ref="spider-opposing-flier")
        for card in (source, printed):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 8, "U": 1})
        session.state.players["B"].mana_pool.update({"C": 4, "U": 1})
        self.checkpoint(session)

        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"] == "cast-morph:" + printed.ref)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertEqual(0, self.trigger_count(session, source), "Face-down flying must stay absent from cast facts")
        self.assertNotIn("Sootfeather Flock", json.dumps(session.packet("pilot:C", full=True)))
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[printed.object_id].face_down)

        self.cast(session, "B", own)
        self.assertEqual(0, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        self.cast(session, "A", rival)
        self.assertEqual(1, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[source.object_id]
        self.assertEqual(({"creature"}, {"spider"}), engine._effective_type_parts(current)[:2])
        self.assertIn("reach", [keyword.casefold() for keyword in engine._effective_card_data(current)["keywords"]])
        self.assertEqual((3, 5), (engine._numeric_stat(current.object_id, "power"),
                                  engine._numeric_stat(current.object_id, "toughness")))
        self.replay(session, load=True)

    def test_enchantment_form_temporary_duration_mutant_is_killed(self):
        from unittest.mock import patch
        from quorune import continuous_effect_state as owner
        from quorune.continuous_effects import ContinuousEffectDuration
        from quorune.resolution_characteristic_model import INDEFINITE_ENCHANTMENT_FORM_VERSION

        original = owner._characteristic_effect_timing

        def temporary(host, effect, *, actor, source):
            if effect.get("schema_version") == INDEFINITE_ENCHANTMENT_FORM_VERSION:
                return ContinuousEffectDuration.UNTIL_END_OF_TURN, None, None
            return original(host, effect, actor=actor, source=source)

        with patch.object(owner, "_characteristic_effect_timing", side_effect=temporary):
            with self.assertRaisesRegex(AssertionError, "Enchantment form belongs to the original incarnation"):
                self.test_opal_acrolith_reverts_through_zero_cost_and_animates_again()

    def test_cast_keyword_omission_mutant_is_killed_by_face_down_cast(self):
        from unittest.mock import patch
        from quorune.compiler.spell_cast_predicates import FixedSpellCastCharacteristicKind, FixedSpellCastCharacteristicTerm

        original = FixedSpellCastCharacteristicTerm.event_condition.fget

        def omit_keyword(term):
            if term.kind is FixedSpellCastCharacteristicKind.KEYWORD:
                return {"field": "types", "op": "contains_any", "value": ["creature"]}
            return original(term)

        with patch.object(FixedSpellCastCharacteristicTerm, "event_condition", property(omit_keyword)):
            with self.assertRaisesRegex(AssertionError, "Face-down flying must stay absent from cast facts"):
                self.test_hidden_spider_reads_actual_flying_and_preserves_face_down_privacy()

    def test_temporary_duration_mutant_is_killed_by_native_animation(self):
        from unittest.mock import patch
        from quorune import continuous_effect_state as owner
        from quorune.continuous_effects import ContinuousEffectDuration
        from quorune.resolution_characteristic_model import INDEFINITE_SOURCE_ANIMATION_VERSION

        original = owner._characteristic_effect_timing

        def temporary(host, effect, *, actor, source):
            if effect.get("schema_version") == INDEFINITE_SOURCE_ANIMATION_VERSION:
                return ContinuousEffectDuration.UNTIL_END_OF_TURN, None, None
            return original(host, effect, actor=actor, source=source)

        with patch.object(owner, "_characteristic_effect_timing", side_effect=temporary):
            with self.assertRaisesRegex(AssertionError, "Animation must belong to the battlefield incarnation"):
                self.test_indefinite_animation_rechecks_enchantment_survives_cleanup_and_ends_on_reentry()


class ControlledArtifactSetAnimationTests(InheritedNativeFixture, unittest.TestCase):
    name = "Cyberdrive Awakener"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        support = {
            FIXTURE.name: {cls.name},
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains", "Grizzly Bears", "Unsummon"},
            "distinct-sacrifice-cards.json": {"Darksteel Citadel"},
            "temporary-controlled-artifact-copy-cards.json": {"Bonesplitter"},
            "seize-the-spotlight-cards.json": {"Sol Ring", "Vedalken Orrery"},
            "public-self-replacement-cards.json": {"Memnite"},
            "linked-fading-exile-cards.json": {"Flicker of Fate"},
            "grave-betrayal-native-cards.json": {"Karn's Touch"},
        }
        pieces = []
        for filename, names in support.items():
            data = json.loads((fixtures / filename).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names
            data["rulings"] = []
            piece = folder / filename
            piece.write_text(json.dumps(data), encoding="utf-8")
            pieces.append(piece)
        database = folder / "controlled-artifact-set-animation.sqlite3"
        build_fixture_database(pieces, database)
        attach_fixture_db_deck(cls, database, 'Artifact set animation')

    def types(self, game, card):
        return game.engine._effective_type_parts(game.state.cards[card.object_id])[:2]

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness"))

    def flying(self, game, card):
        return "flying" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def cast_awakener(self, game, source):
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", "A", source.object_id, []),
                         (trigger.kind, trigger.controller, trigger.source_object_id, trigger.targets))
        return trigger

    def test_actual_cyberdrive_samples_current_artifacts_and_replays_retention_and_expiry(self):
        game = self.session(61120401)
        engine = game.engine
        for object_id in list(game.state.players["A"].zones["hand"])[4:]:
            engine.move_card(object_id, "library", position="bottom", log=False)
        source = self.add(engine, self.name, zone="hand")
        land = self.add(engine, "Darksteel Citadel", ref="retained-artifact-land")
        land.counters["+1/+1"] = 1
        foreign = self.add(engine, "Darksteel Citadel", seat="B", ref="excluded-artifact-land")
        creature = self.add(engine, "Memnite")
        nonartifact = self.add(engine, "Grizzly Bears")
        ring = self.add(engine, "Sol Ring")
        flash = self.add(engine, "Vedalken Orrery")
        early = self.add(engine, "Bonesplitter", zone="hand", ref="early-equipment")
        late = self.add(engine, "Bonesplitter", zone="hand", ref="late-equipment")
        animate = self.add(engine, "Karn's Touch", seat="B", zone="hand")
        flicker = self.add(engine, "Flicker of Fate", seat="B", zone="hand")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        for card in (source, flash, early, animate, flicker, bounce):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool.update({"U": 4, "W": 1, "C": 1})
        scenario.prepare_checkpoint(self, game, mana={"C": 12, "U": 1})
        trigger = self.cast_awakener(game, source)
        self.assertTrue(self.flying(game, source))
        self.assertTrue(self.flying(game, creature))
        self.assertFalse(self.flying(game, nonartifact))
        self.cast_for(game, "B", animate, [ring.ref])
        self.resolve_top(game)
        self.assertEqual((1, 1), self.stats(game, ring))
        self.cast_for(game, "A", early)
        self.resolve_top(game)
        self.assertEqual(({"artifact"}, {"equipment"}), self.types(game, early))
        self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        self.resolve_top(game)

        self.assertEqual(({"artifact", "land", "creature"}, set()), self.types(game, land))
        self.assertEqual((5, 5), self.stats(game, land))
        self.assertEqual(({"artifact", "creature"}, {"equipment"}), self.types(game, early))
        self.assertEqual((4, 4), self.stats(game, early))
        self.assertEqual((4, 4), self.stats(game, flash))
        self.assertEqual((1, 1), self.stats(game, ring))
        self.assertEqual((1, 1), self.stats(game, creature))
        self.assertEqual({"artifact", "land"}, self.types(game, foreign)[0])
        self.assertTrue(all(self.flying(game, card) for card in (land, early, flash, ring, creature)))
        self.assertTrue(game.engine._activated_abilities(game.state.cards[land.object_id]))
        journal = [effect for effect in game.state.continuous_effects if effect.source_id == source.object_id]
        self.assertEqual({(Layer.TYPE, "4"), (Layer.POWER_TOUGHNESS, "7b")},
                         {(effect.layer, effect.sublayer) for effect in journal})
        self.assertEqual(1, len({effect.timestamp for effect in journal}))
        expected = {land.object_id, early.object_id, flash.object_id}
        self.assertTrue(all({identity.object_id for identity in effect.locked_objects} == expected for effect in journal))

        game = self.replay(game, load=True)
        self.cast_for(game, "A", late)
        self.resolve_top(game)
        self.assertEqual({"artifact"}, self.types(game, late)[0])
        old = game.state.cards[early.object_id].logical_object_id
        self.cast_for(game, "B", flicker, [early.ref])
        self.resolve_top(game)
        self.assertNotEqual(old, game.state.cards[early.object_id].logical_object_id)
        self.assertEqual(({"artifact"}, {"equipment"}), self.types(game, early))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertFalse(self.flying(game, land))
        self.assertFalse(self.flying(game, creature))
        self.assertEqual((5, 5), self.stats(game, land))
        self.until(game, lambda current: current.state.active_player == "B")
        self.assertEqual({"artifact", "land"}, self.types(game, land)[0])
        self.assertEqual({"artifact"}, self.types(game, flash)[0])
        self.assertEqual(1, game.state.cards[land.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_actual_cyberdrive_resolves_its_pending_animation_after_departure(self):
        game = self.session(61120402)
        source = self.add(game.engine, self.name, zone="hand")
        land = self.add(game.engine, "Darksteel Citadel")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "U": 1})
        self.cast_awakener(game, source)
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 4), self.stats(game, land))
        self.assertFalse(self.flying(game, land))
        self.replay(game, load=True)

    def test_controlled_artifact_set_requires_its_exact_subject_and_retaining_form(self):
        from test_qualified_zone_event_queries import query_record

        body = "each noncreature artifact you control becomes a 4/4 artifact creature until end of turn."
        text = "When this creature enters, " + body
        ir = compile_oracle_card(query_record(text), capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(("permanent.enter.self", None), (node.event, node.target_schema))
        spec, query = fixed_resolution_characteristic_instruction(node.effects[0])
        self.assertEqual(("$controller", ("artifact",), ("creature",)), (query.controller, query.types_all, query.excluded_types))
        self.assertEqual((True, 4, 4), (spec.retain_types, spec.base_power, spec.base_toughness))
        type_ops = [operation.op for layer, _, operations in spec.layer_operations() if layer is Layer.TYPE
                    for operation in operations]
        self.assertEqual(["add_types"], type_ops)
        already_supported = compile_oracle_card(query_record(text.replace("noncreature artifact", "artifact")),
                                                capability_registry=self.registry)
        self.assertEqual("exact", already_supported.status, already_supported.material_residuals)
        _, existing_query = fixed_resolution_characteristic_instruction(already_supported.faces[0].nodes[0].effects[0])
        self.assertEqual((), existing_query.excluded_types)
        for changed in (
            text.replace("you control", "an opponent controls"),
            text.replace("noncreature artifact you control", "artifact spell in your graveyard"),
            text.replace("4/4", "X/X"),
            text.replace("until end of turn", "for as long as you control this creature"),
        ):
            result = compile_oracle_card(query_record(changed), capability_registry=self.registry)
            self.assertTrue(result.material_residuals, changed)


class ResplendentAngelNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from os import environ
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / "tests/fixtures"
        chosen = Path(environ.get("QUORUNE_RESPLENDENT_ANGEL_FIXTURE", fixtures / "resplendent-angel-cards.json"))
        path = Path(cls.temporary.name) / "printed-resplendent-angel.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", chosen], path)
        native_fixture.finish_native_database(cls, path, deck_name='Resplendent Angel', land='Generic Bound Plains')

    def world(self, seed, *, seat="A", zone="hand"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Resplendent Angel", seat=seat, zone=zone)
        private = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="resplendent-private-d")
        self.assertEqual("2ac93092-1a57-4cf7-8f03-1dca86d5c476", source.oracle_id)
        self.assert_closed(game, source)
        return game, source, private

    def gains(self, game, seat):
        return [event.amount for event in game.state.turn_history.events
                if event.kind == "player_gained_life" and event.target == seat]

    def cast_resolve(self, game, seat, spell, targets=()):
        self.cast_for(game, seat, spell, targets)
        self.resolve_top(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def end_step(self, game, seat):
        self.until(game, lambda s: s.state.active_player == seat and s.state.phase == "ending" and s.state.step == "end_step")

    def token(self, game, owner="A", *, granted=()):
        token, = [card for card in game.state.cards.values()
                  if card.is_token and card.zone == "battlefield" and card.owner == owner
                  and "angel" in game.engine._effective_type_parts(card)[1]]
        data = game.engine._effective_card_data(token)
        self.assertEqual("Angel Token", data["name"])
        self.assertEqual((owner, owner, False), (token.owner, token.controller, token.tapped))
        self.assertEqual(["W"], data["colors"])
        self.assertEqual((4, 4), self.stats(game, token))
        self.assertEqual({"flying", "vigilance", *granted}, set(game.engine._combat_keywords(token)))
        self.assertIn("creature", game.engine._effective_type_parts(token)[0])
        return token

    def triggers(self, game, source):
        return [item for item in game.state.stack if item.kind == "triggered_ability"
                and item.source_object_id == source.object_id and item.context.get("event") == "step.begin"]

    def private(self, game, private):
        import json

        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.assertIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))

    def reject(self, game, seat, command):
        from quorune.projection import StateProjector
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        old = {actor: StateProjector(self.db, game.state)._snapshot("pilot:" + actor) for actor in "ABCD"}
        result = scenario.rejected_action_without_message(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for actor, projected in old.items():
            self.assertEqual(projected, StateProjector(self.db, game.state)._snapshot("pilot:" + actor))

    def activate(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        option, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        self.assertEqual({"GENERIC": 3, "W": 3}, option["cost_summary"]["m"])
        command = {"action_id": option["id"], "pay": "auto"}
        self.reject(game, "D", command)
        self.reject(game, "A", {**command, "pay": "manual", "payment": {"C": 4, "W": 2}})
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertFalse(game.state.stack[-1].targets)

    def test_actual_resplendent_activation_lifelink_damage_and_cleanup(self):
        game, source, private = self.world(11909001)
        self.add(game.engine, "Fervor")
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "W": 5})
        self.cast_resolve(game, "A", source)
        self.assertEqual((3, 3), self.stats(game, source))
        self.assertEqual({"flying"}, set(game.engine._combat_keywords(self.current(game, source))) - {"haste"})
        self.activate(game, source)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((5, 5), self.stats(game, source))
        self.assertIn("lifelink", game.engine._combat_keywords(self.current(game, source)))
        self.attack(game, [(source, "C")])
        self.end_step(game, "A")
        self.assertEqual([5], self.gains(game, "A"))
        self.assertEqual((45, 35), (game.state.players["A"].life, game.state.players["C"].life))
        self.assertEqual(1, len(self.triggers(game, source)))
        self.assertIsNone(self.resolve(game))
        self.token(game, granted=("haste",))
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertEqual((3, 3), self.stats(game, source))
        self.assertNotIn("lifelink", game.engine._combat_keywords(self.current(game, source)))
        self.private(game, private)
        self.replay(game, load=True)

    def test_actual_resplendent_activation_loses_blinked_incarnation(self):
        game, source, private = self.world(11909002)
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "W": 6})
        self.cast_resolve(game, "A", source)
        original = self.current(game, source).logical_object_id
        self.activate(game, source)
        self.cast_resolve(game, "A", blink, [source.ref])
        self.assertNotEqual(original, self.current(game, source).logical_object_id)
        self.resolve_top(game)
        self.assertEqual((3, 3), self.stats(game, source))
        self.assertNotIn("lifelink", game.engine._combat_keywords(self.current(game, source)))
        self.private(game, private)
        self.replay(game, load=True)

    def test_actual_resplendent_counts_prior_gains_despite_net_loss_and_departure(self):
        game, source, private = self.world(11909003)
        gains = [self.add(game.engine, "Revitalize", zone="hand", ref=f"resplendent-prior-gain-{i}") for i in range(2)]
        bolts = [self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref=f"resplendent-loss-{i}") for i in range(3)]
        for i in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"resplendent-red-{i}")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 6, "W": 7})
        for spell in gains:
            self.cast_resolve(game, "A", spell)
        for spell in bolts:
            self.cast_resolve(game, "B", spell, ["A"])
        self.assertEqual([3, 3], self.gains(game, "A"))
        self.assertEqual(37, game.state.players["A"].life)
        self.cast_resolve(game, "A", source)
        self.end_step(game, "A")
        trigger, = self.triggers(game, source)
        self.assertEqual(("A", []), (trigger.controller, trigger.targets))
        game = self.replay(game, load=True)
        self.cast_resolve(game, "B", bounce, [source.ref])
        self.assertEqual("hand", self.current(game, source).zone)
        self.assertIsNone(self.resolve(game))
        self.token(game)
        self.private(game, private)
        self.replay(game, load=True)

    def test_actual_resplendent_gains_are_individual_turn_scoped_and_scheduled_for_each_player(self):
        game, source, private = self.world(11909004, zone="battlefield")
        early = self.add(game.engine, "Revitalize", zone="hand", ref="resplendent-before-end")
        late = self.add(game.engine, "Revitalize", zone="hand", ref="resplendent-after-end")
        next_turn = [self.add(game.engine, "Revitalize", zone="hand", ref=f"resplendent-other-turn-{i}") for i in range(2)]
        rival = [self.add(game.engine, "Revitalize", seat="B", zone="hand", ref=f"resplendent-foreign-gain-{i}") for i in range(2)]
        for seat, count in (("A", 8), ("B", 4)):
            for i in range(count):
                self.add(game.engine, "Plains", seat=seat, ref=f"resplendent-{seat}-plains-{i}")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
        self.cast_resolve(game, "A", early)
        for spell in rival:
            self.cast_resolve(game, "B", spell)
        self.assertEqual(([3], [3, 3]), (self.gains(game, "A"), self.gains(game, "B")))
        self.end_step(game, "A")
        self.assertFalse(self.triggers(game, source))
        self.cast_resolve(game, "A", late)
        self.assertEqual([3, 3], self.gains(game, "A"))
        self.assertFalse(self.triggers(game, source))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.until(game, lambda s: s.state.active_player == "B" or
                   (s.state.pending_decision is not None and s.state.pending_decision.kind == "cleanup.discard"))
        if game.state.active_player == "A":
            context = game.packet("pilot:A", full=True)["decision"]["ctx"]
            reserve = {card.ref for card in next_turn}
            refs = [row["id"] for row in context["hand"] if row["id"] not in reserve][:context["count"]]
            command = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "discard", "cards": refs})
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.assertEqual([], self.gains(game, "A"))
        for spell in next_turn:
            self.cast_resolve(game, "A", spell)
        self.end_step(game, "B")
        trigger, = self.triggers(game, source)
        self.assertEqual(("A", "B"), (trigger.controller, trigger.context["player"]))
        self.assertIsNone(self.resolve(game))
        self.token(game)
        self.private(game, private)
        self.replay(game, load=True)

    def test_actual_resplendent_excludes_prohibited_life_gain(self):
        game, source, private = self.world(11909005, zone="battlefield")
        opponent = self.add(game.engine, "Erebos, God of the Dead", seat="C")
        self.assert_closed(game, opponent)
        gains = [self.add(game.engine, "Revitalize", zone="hand", ref=f"resplendent-prevented-gain-{i}") for i in range(2)]
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "W": 2})
        for spell in gains:
            self.cast_resolve(game, "A", spell)
        self.assertEqual([], self.gains(game, "A"))
        self.assertEqual(40, game.state.players["A"].life)
        self.end_step(game, "A")
        self.assertFalse(self.triggers(game, source))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.private(game, private)
        self.replay(game, load=True)

    def test_resplendent_duration_prefix_preserves_exact_source_and_closed_keywords(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.oracle_ir import compile_oracle_card

        row = self.db.lookup("Resplendent Angel")
        def compiled(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        result = compiled(row)
        self.assertEqual("exact", result.status, result.material_residuals)
        active, = [node for node in result.faces[0].nodes if node.event == "activate"]
        effect, = active.effects
        self.assertEqual(("$source.zone_object", 2, 2, ["Lifelink"]),
                         (effect["card"], effect["power"], effect["toughness"], effect["keywords"]))
        for phrase, altered in (("this creature gets", "target creature gets"),
                                ("Until end of turn", "Until your next turn"),
                                ("gains lifelink", "gains banding and lifelink"),
                                ("gains lifelink.", "gains lifelink. Draw a card.")):
            with self.subTest(altered=altered):
                invalid = replace(row, oracle_text=row.oracle_text.replace(phrase, altered))
                changed = compiled(invalid)
                self.assertFalse(any(node.exact and node.effects == active.effects for node in changed.faces[0].nodes))
        from quorune.compiler import fixed_target_effect_sequences as owner

        original = owner.re.fullmatch
        def without_prefix(pattern, string, *args, **kwargs):
            if isinstance(pattern, str) and pattern.startswith("Until end of turn, (?P<result>"):
                return None
            return original(pattern, string, *args, **kwargs)

        with patch.object(owner.re, "fullmatch", side_effect=without_prefix):
            self.assertNotEqual("exact", compiled(row).status)

    def test_hand_of_the_praetors_infect_cast_trigger_and_replay(self):
        from dataclasses import replace
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticRegistry

        fixture_cards = [
            {
                "oracle_id": "f595c7f6-783f-4825-9c1a-e7f8edd380fd",
                "name": "Hand of the Praetors",
                "mana_cost": "{3}{B}", "cmc": 4.0,
                "type_line": "Creature — Phyrexian Zombie",
                "oracle_text": (
                    "Infect (This creature deals damage to creatures in the form of -1/-1 counters and to players in the form of poison counters.)\n"
                    "Other creatures you control with infect get +1/+1.\n"
                    "Whenever you cast a creature spell with infect, target player gets a poison counter."
                ),
                "power": "3", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["B"], "color_identity": ["B"], "keywords": ["Infect"],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2010-10-01",
            },
            {
                "oracle_id": "047e761e-7bbe-403b-86d7-cb9fb0b20b21",
                "name": "Plague Stinger",
                "mana_cost": "{1}{B}", "cmc": 2.0,
                "type_line": "Creature — Phyrexian Insect Horror",
                "oracle_text": "Flying\nInfect (This creature deals damage to creatures in the form of -1/-1 counters and to players in the form of poison counters.)",
                "power": "1", "toughness": "1", "loyalty": None, "defense": None,
                "colors": ["B"], "color_identity": ["B"], "keywords": ["Flying", "Infect"],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2023-02-10",
            },
            {
                "oracle_id": "fixture:hotp-vanilla-bear",
                "name": "Test Noninfect Bear",
                "mana_cost": "{1}{G}", "cmc": 2.0,
                "type_line": "Creature — Bear",
                "oracle_text": "",
                "power": "2", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["G"], "color_identity": ["G"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2024-01-01",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "hotp.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Hand of the Praetors witness", "cards": fixture_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "hotp.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
            db = CardDatabase(db_path)
            try:
                rec = db.lookup("Hand of the Praetors", fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(rec, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(db, rec, semantic_registry=SemanticRegistry(), **options)
                bound = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound)
                self.assertEqual("capability_closed", bound["trust_basis"])
                # Negative: non-closed cast keyword fails closed, and infect on non-creature fails closed.
                for bad_text in (
                    rec.oracle_text.replace("with infect,", "with banding,"),
                    rec.oracle_text.replace("a creature spell with infect", "a noncreature spell with infect"),
                ):
                    with self.subTest(bad_text=bad_text):
                        self.assertNotEqual("exact", compile_oracle_card(replace(rec, oracle_text=bad_text), **options).status)

                saved = (self.db, self.deck)
                try:
                    self.db = db
                    self.deck = DeckDefinition("HotP witness", [
                        DeckEntry("Generic Bound Commander", 1, "commander"),
                        DeckEntry("Generic Bound Plains", 30),
                    ], ["Generic Bound Commander"])
                    game = self.session(94828091)
                    source = self.add(game.engine, "Hand of the Praetors", seat="A", ref="hotp-a")
                    stinger = self.add(game.engine, "Plague Stinger", seat="A", zone="hand", ref="stinger-a")
                    bear = self.add(game.engine, "Test Noninfect Bear", seat="A", zone="hand", ref="bear-a")
                    scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "B": 1, "G": 1})
                    # Non-infect creature does not trigger.
                    cast_bear = game.act("pilot:A", {"action_id": f"cast:{bear.ref}", "pay": "auto"})
                    self.assertTrue(cast_bear.ok, cast_bear.summary)
                    self.assertEqual([], self.triggers(game, source))
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(0, game.state.players["B"].poison)
                    # Infect creature triggers and puts a poison counter on target player B.
                    cast_stinger = game.act("pilot:A", {"action_id": f"cast:{stinger.ref}", "pay": "auto"})
                    self.assertTrue(cast_stinger.ok, cast_stinger.summary)
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    game = self.replay(game, load=True)
                    choose = game.act("pilot:A", {"action_id": "choose", "targets": ["B"]})
                    self.assertTrue(choose.ok, choose.summary)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(1, game.state.players["B"].poison)
                    self.replay(game, load=True)
                finally:
                    self.db, self.deck = saved
            finally:
                db.close()

    def test_guru_pathik_shrine_spell_cast_trigger_and_replay(self):
        from dataclasses import replace
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticRegistry

        fixture_cards = [
            {
                "oracle_id": "4dcd7b78-ce5a-43eb-a16d-3b9ea411795d",
                "name": "Guru Pathik",
                "mana_cost": "{2}{G/U}{G/U}", "cmc": 4.0,
                "type_line": "Legendary Creature — Human Monk Ally",
                "oracle_text": (
                    "When Guru Pathik enters, look at the top five cards of your library. "
                    "You may reveal a Lesson, Saga, or Shrine card from among them and put it into your hand. "
                    "Put the rest on the bottom of your library in a random order.\n"
                    "Whenever you cast a Lesson, Saga, or Shrine spell, put a +1/+1 counter on another target creature you control."
                ),
                "power": "2", "toughness": "4", "loyalty": None, "defense": None,
                "colors": ["G", "U"], "color_identity": ["G", "U"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2025-11-21",
            },
            {
                "oracle_id": "fixture:test-shrine-spell",
                "name": "Test Shrine Spell",
                "mana_cost": "{W}", "cmc": 1.0,
                "type_line": "Enchantment — Shrine",
                "oracle_text": "",
                "power": None, "toughness": None, "loyalty": None, "defense": None,
                "colors": ["W"], "color_identity": ["W"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2024-01-01",
            },
            {
                "oracle_id": "fixture:test-nonshrine-ench",
                "name": "Test Plain Enchantment",
                "mana_cost": "{W}", "cmc": 1.0,
                "type_line": "Enchantment",
                "oracle_text": "",
                "power": None, "toughness": None, "loyalty": None, "defense": None,
                "colors": ["W"], "color_identity": ["W"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2024-01-01",
            },
            {
                "oracle_id": "fixture:guru-ally",
                "name": "Test Guru Ally",
                "mana_cost": "{G}", "cmc": 1.0,
                "type_line": "Creature — Bear",
                "oracle_text": "",
                "power": "2", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["G"], "color_identity": ["G"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2024-01-01",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "guru_pathik.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Guru Pathik witness", "cards": fixture_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "guru_pathik.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
            db = CardDatabase(db_path)
            try:
                rec = db.lookup("Guru Pathik", fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(rec, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(db, rec, semantic_registry=SemanticRegistry(), **options)
                bound = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound)
                self.assertEqual("capability_closed", bound["trust_basis"])
                # Negative: non-closed subtype in spell-cast trigger fails closed.
                bad = replace(rec, oracle_text=rec.oracle_text.replace("or Shrine spell", "or FoobarShrine spell"))
                self.assertNotEqual("exact", compile_oracle_card(bad, **options).status)

                saved = (self.db, self.deck)
                try:
                    self.db = db
                    self.deck = DeckDefinition("Guru witness", [
                        DeckEntry("Generic Bound Commander", 1, "commander"),
                        DeckEntry("Generic Bound Plains", 30),
                    ], ["Generic Bound Commander"])
                    game = self.session(94828102)
                    source = self.add(game.engine, "Guru Pathik", seat="A", ref="guru-a")
                    ally = self.add(game.engine, "Test Guru Ally", seat="A", ref="ally-a")
                    shrine = self.add(game.engine, "Test Shrine Spell", seat="A", zone="hand", ref="shrine-a")
                    plain_ench = self.add(game.engine, "Test Plain Enchantment", seat="A", zone="hand", ref="plain-ench-a")
                    scenario.prepare_checkpoint(self, game, source, mana={"W": 2})
                    # Non-Shrine enchantment does not trigger Guru Pathik.
                    cast_plain = game.act("pilot:A", {"action_id": f"cast:{plain_ench.ref}", "pay": "auto"})
                    self.assertTrue(cast_plain.ok, cast_plain.summary)
                    self.assertEqual([], self.triggers(game, source))
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(0, game.state.cards[ally.object_id].counters.get("+1/+1", 0))
                    # Shrine spell triggers Guru Pathik and excludes Guru Pathik itself.
                    cast_shrine = game.act("pilot:A", {"action_id": f"cast:{shrine.ref}", "pay": "auto"})
                    self.assertTrue(cast_shrine.ok, cast_shrine.summary)
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
                    self.assertIn(ally.ref, legal)
                    self.assertNotIn(source.ref, legal)
                    game = self.replay(game, load=True)
                    choose = game.act("pilot:A", {"action_id": "choose", "targets": [ally.ref]})
                    self.assertTrue(choose.ok, choose.summary)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(1, game.state.cards[ally.object_id].counters.get("+1/+1", 0))
                    self.replay(game, load=True)
                finally:
                    self.db, self.deck = saved
            finally:
                db.close()


class TemporaryCreatureFormTests(InheritedNativeFixture, unittest.TestCase):
    """Set creature subtypes in layer 4, grant keywords in 6, then set base stats in 7b."""

    _check_permanent = FixedBaseSubtypeNativeTests._check_permanent
    dragon = "Bogardan Dragonheart"
    leader = "Werewolf Pack Leader"

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import _card_payload

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        dragon = "3f0dc347-adac-428b-8f04-858799e91243"
        leader = "086a911f-9ed4-4260-ae46-58c9333b95f5"
        common = {"layout": "normal", "loyalty": None, "defense": None, "faces": [], "produced_mana": []}
        legalities = {
            "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
            "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
            "timeless": "legal", "tlr": "legal", "vintage": "legal",
        }
        cards = [
            {
                **common, "oracle_id": dragon, "name": cls.dragon, "type_line": "Creature — Human Shaman",
                "mana_cost": "{2}{R}", "cmc": 3.0, "power": "2", "toughness": "2", "released_at": "2021-08-26",
                "colors": ["R"], "color_identity": ["R"], "keywords": [],
                "legalities": {**legalities, "pauper": "legal", "paupercommander": "legal",
                               "penny": "not_legal", "pioneer": "not_legal"},
                "oracle_text": (
                    "Sacrifice another creature: Until end of turn, this creature becomes a Dragon with base power "
                    "and toughness 4/4, flying, and haste."
                ),
            },
            {
                **common, "oracle_id": leader, "name": cls.leader, "type_line": "Creature — Human Werewolf",
                "mana_cost": "{G}{G}", "cmc": 2.0, "power": "3", "toughness": "3", "released_at": "2021-07-23",
                "colors": ["G"], "color_identity": ["G"], "keywords": ["Pack tactics"],
                "legalities": {**legalities, "pauper": "not_legal", "paupercommander": "not_legal",
                               "penny": "legal", "pioneer": "legal"},
                "oracle_text": (
                    "Pack tactics — Whenever this creature attacks, if you attacked with creatures with total power "
                    "6 or greater this combat, draw a card.\n"
                    "{3}{G}: Until end of turn, this creature has base power and toughness 5/3, gains trample, "
                    "and is a Werewolf."
                ),
            },
        ]
        rulings = [
            {
                "oracle_id": dragon, "published_at": "2019-06-14", "source": "wotc",
                "comment": (
                    "Bogardan Dragonheart doesn’t lose any abilities when it becomes a Dragon."
                ),
            },
            {
                "oracle_id": dragon, "published_at": "2019-06-14", "source": "wotc",
                "comment": (
                    "Bogardan Dragonheart’s ability overwrites all previous effects that set its creature types, "
                    "power, and/or toughness to specific values. Other effects that set these characteristics to "
                    "specific values that start to apply after the ability resolves will overwrite that part of "
                    "this effect."
                ),
            },
            {
                "oracle_id": dragon, "published_at": "2019-06-14", "source": "wotc",
                "comment": (
                    "Effects that modify Bogardan Dragonheart’s power or toughness (such as the effects of Force "
                    "of Virtue or Giant Growth) will apply no matter when they started to take effect. The same "
                    "is true for counters that change its power or toughness (such as +1/+1 counters)."
                ),
            },
            {
                "oracle_id": leader, "published_at": "2021-07-23", "source": "wotc",
                "comment": (
                    "The last ability will overwrite any previous effects that set Werewolf Pack Leader's power "
                    "and toughness to specific numbers. Effects that otherwise modify its power and toughness "
                    "will still apply no matter when they took effect. The same is true for +1/+1 counters. For "
                    "example, if you cast a spell that gives Werewolf Pack Leader +1/+1, after that resolves it "
                    "is a 4/4 creature. If you then activate its last ability, it will be a 6/4 creature."
                ),
            },
        ]
        payload = {
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }
        path = root / "creature-forms.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        activation = next(c["oracle_text"] for c in cards if c["oracle_id"] == leader).splitlines()[-1]
        cls.next_turn_form = record(
            activation.replace("Until end of turn", "Until your next turn"), type_line="Creature — Human",
        )
        duration = root / "creature-form-duration.json"
        duration.write_text(json.dumps({
            "schema_version": 1, "source": "Constructed next-turn duration control",
            "cards": [_card_payload(cls.next_turn_form)], "rulings": [],
        }), encoding="utf-8")
        witnesses = [
            write_fixture_card_subset(fixtures, root, filename, names)
            for filename, names in (
                ("fixed-source-characteristic-effects.json", ["Cloudshift", "Ornithopter", "Turn to Frog"]),
                ("recipient-control-cards.json", ["Mountain", "Island", "Giant Growth", "Fugitive Wizard"]),
                ("activation-public-state-cards.json", ["Swamp"]),
                ("controller-sacrifice-cards.json", ["Generic Sacrifice Type Change"]),
                ("ability-word-event-trigger-cards.json", ["Ability Word Target Spell Fixture"]),
            )
        ]
        database = root / "creature-forms.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", path, duration, *witnesses], database)
        native_fixture.finish_bound_native_database(cls, database, deck_name="Temporary creature forms")

    def test_versioned_source_effect_is_untargeted_and_preserves_noncreature_types(self):
        from quorune.attack_batch_model import DECLARED_ATTACK_POWER_CAPABILITY, declared_attack_power_condition

        for name, subtype, keywords, stats in (
            (self.dragon, "Dragon", ("Flying", "Haste"), (4, 4)),
            (self.leader, "Werewolf", ("Trample",), (5, 3)),
        ):
            with self.subTest(source=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = self.assert_shared_capability_required(card.oracle_id, SOURCE_CAPABILITY)
                self.assertEqual((), ir.material_residuals)
                self.assertEqual(card.oracle_text.splitlines(), [
                    card.oracle_text[n.span.start:n.span.end] for n in ir.faces[0].nodes
                ])
                ability, = (n for n in ir.faces[0].nodes if n.kind == "activated_ability")
                self.assertEqual("fixed-resolution-characteristics-v2", ability.template_id)
                self.assertIsNone(ability.target_schema)
                effect, = ability.effects
                spec, selection = fixed_resolution_characteristic_instruction(effect)
                self.assertEqual("$source.zone_object", selection)
                self.assertEqual(FixedResolutionCharacteristicsSpec(
                    card_types=("Creature",), retain_types=True, creature_subtypes=(subtype,),
                    base_power=stats[0], base_toughness=stats[1], keywords=keywords,
                ), spec)
                if subtype == "Dragon":
                    self.assertIn("activation.selected_zone_change.fixed", ability.capability_dependencies)
                else:
                    trigger, = (n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
                    self.assertIn(DECLARED_ATTACK_POWER_CAPABILITY, trigger.capability_dependencies)
                    self.assertEqual(declared_attack_power_condition(6), trigger.event_condition)
                    self.assertEqual(({"op": "draw", "player": "$controller", "count": 1, "private": True},),
                                     trigger.effects)

    def test_unknown_subtype_keyword_duration_or_extra_instruction_stay_residual(self):
        for name, old, new in (
            (self.dragon, "a Dragon", "a Nonexistenttype"),
            (self.dragon, "flying, and haste", "flying, and ward {2}"),
            (self.leader, "Until end of turn", "Until the end of your next turn"),
            (self.leader, "Until end of turn", "Until its controller's next turn"),
            (self.leader, "is a Werewolf.", "is a Werewolf. Then draw the chosen number of cards."),
        ):
            with self.subTest(change=new):
                line = self.db.lookup(name, fuzzy=False).oracle_text.splitlines()[-1]
                changed = record(line.replace(old, new))
                ir = compile_oracle_card(changed, capability_registry=self.registry)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_next_turn_form_survives_cleanup_and_expires_at_controller_turn_start(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture
        from quorune.continuous_effects import ContinuousEffectDuration
        from quorune.next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY, NEXT_TURN_EFFECT_FIELD

        # Only the duration composition may accept this text. The end-of-turn leaf must decline it.
        self.assertIsNone(fixed_source_characteristics_effect_template(
            self.next_turn_form.oracle_text.split(": ", 1)[1],
            source_is_permanent=True, source_card_types=("creature",), source_name=self.next_turn_form.name,
        ))
        ir = self.assert_shared_capability_required(self.next_turn_form.oracle_id, NEXT_TURN_EFFECT_CAPABILITY)
        self.assertEqual((), ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("fixed-resolution-characteristics-v2-next-turn", node.template_id)
        effect, = node.effects
        self.assertIs(effect[NEXT_TURN_EFFECT_FIELD], True)
        printed = compile_oracle_card(self.db.lookup(self.leader), capability_registry=self.registry,
                                      capability_profile="commander_review")
        self.assertEqual("exact", printed.status, printed.material_residuals)
        original, = (n for n in printed.faces[0].nodes if n.kind == "activated_ability")
        self.assertNotIn(NEXT_TURN_EFFECT_CAPABILITY, original.capability_dependencies)
        self.assertNotIn(NEXT_TURN_EFFECT_FIELD, original.effects[0])
        self.assertEqual({**original.effects[0], NEXT_TURN_EFFECT_FIELD: True}, effect)

        game = self.session(6134120)
        source = self.add(game.engine, self.next_turn_form.name)
        for i in range(4):
            self.add(game.engine, "Forest", ref=f"duration-land-{i}")
        scenario.prepare_checkpoint(self, game, source)
        self._activate(game, source)
        self.assertIsNone(self.resolve(game))
        layers = [e for e in game.state.continuous_effects if e.source_id == source.object_id]
        self.assertCountEqual([Layer.TYPE, Layer.ABILITY, Layer.POWER_TOUGHNESS], [e.layer for e in layers])
        for layer in layers:
            self.assertEqual(ContinuousEffectDuration.UNTIL_NEXT_TURN, layer.duration)
            self.assertEqual("A", layer.expires_on_next_turn_of)
        game = self.replay(game, load=True)
        for active in "BCD":
            OptionalResultFollowupFixture.finish_turn(self, game)
            self.assertEqual(active, game.state.active_player)
            self._check_permanent(game, source, stats=(5, 3), subtypes={"werewolf"})
            self.assertIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual("A", game.state.active_player)
        self._check_permanent(game, source, stats=(2, 2), subtypes={"human"})
        self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.assertFalse(any(e.source_id == source.object_id for e in game.state.continuous_effects))
        self.replay(game, load=True)

    def _activate(self, game, source, *, sacrifice=None, invalid=()):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject

        self.priority(game, "A")
        current = game.state.cards[source.object_id]
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{current.ref}:"))
        command = {"action_id": offer["id"], "pay": "auto"}
        if sacrifice is not None:
            choice, = offer["cost_summary"]["choose_cost"]
            self.assertIn(sacrifice.ref, choice["legal_refs"])
            for wrong in (current, *invalid):
                self.assertNotIn(wrong.ref, choice["legal_refs"])
                reject(self, game, "pilot:A", {**command, "cost_cards": [wrong.ref]})
            command["cost_cards"] = [sacrifice.ref]
        else:
            self.assertEqual({"GENERIC": 3, "G": 1}, offer["cost_summary"]["m"])
            reject(self, game, "pilot:A", {**command, "pay": "manual", "payment": {"G": 3}})
        reject(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        self.assertFalse(game.state.stack[-1].targets)
        if sacrifice is not None:
            self.assertEqual("graveyard", game.state.cards[sacrifice.object_id].zone)

    def test_sacrifice_changes_only_the_source_and_grants_an_immediate_flying_attack(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject

        game = self.session(6134101)
        source = self.add(game.engine, self.dragon, zone="hand")
        food = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Generic Bound Body")
        ground = self.add(game.engine, "Grizzly Bears", seat="B", ref="defender")
        self.add(game.engine, "Ornithopter", seat="B")
        lands = [self.add(game.engine, "Mountain", ref=f"land-{i}") for i in range(3)]
        scenario.prepare_checkpoint(self, game, source)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self._activate(game, source, sacrifice=food, invalid=(ground, lands[0]))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._check_permanent(game, source, stats=(4, 4), subtypes={"dragon"})
        self._check_permanent(game, other, stats=(2, 6), subtypes={"human"})
        current = game.state.cards[source.object_id]
        self.assertEqual({"flying", "haste"}, game.engine._combat_keywords(current))
        self.assertEqual(1, len(game.engine._activated_abilities(current)))
        self.attack(game, [(current, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        reject(self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: current.ref}})
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(36, game.state.players["B"].life)
        self.until(game, lambda s: s.state.active_player == "B")
        self._check_permanent(game, source, stats=(2, 2), subtypes={"human", "shaman"})
        self.assertFalse(game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.replay(game, load=True)

    def test_subtype_and_base_setters_follow_timestamps_while_modifiers_and_counters_survive(self):
        game = self.session(6134102)
        source = self.add(game.engine, self.dragon)
        source.counters["+1/+1"] = 1
        food = self.add(game.engine, "Grizzly Bears")
        earlier, growth, later = [self.add(game.engine, name, zone="hand")
                                   for name in ("Generic Sacrifice Type Change", "Giant Growth", "Turn to Frog")]
        self.add(game.engine, "Forest")
        for i in range(3):
            self.add(game.engine, "Island", ref=f"blue-{i}")
        scenario.prepare_checkpoint(self, game, source, earlier, growth, later)
        for spell in (earlier, growth):
            self.cast(game, "A", spell, [source.ref])
            self.assertIsNone(self.resolve(game))
        self._check_permanent(game, source, stats=(5, 5), subtypes={"homunculus"})
        self._activate(game, source, sacrifice=food)
        self.assertIsNone(self.resolve(game))
        self._check_permanent(game, source, stats=(8, 8), subtypes={"dragon"})
        self.assertEqual(["U"], game.engine._effective_card_data(game.state.cards[source.object_id])["colors"])
        self.cast(game, "A", later, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._check_permanent(game, source, stats=(5, 5), subtypes={"frog"})
        self.assertFalse(game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.until(game, lambda s: s.state.active_player == "B")
        self._check_permanent(game, source, stats=(3, 3), subtypes={"human", "shaman"})
        self.assertEqual({"+1/+1": 1}, game.state.cards[source.object_id].counters)
        self.replay(game, load=True)

    def test_pack_tactics_uses_the_declared_total_even_after_an_attacker_leaves(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject

        for qualifying in (False, True):
            with self.subTest(total=5 + qualifying):
                game = self.session(6134103 + qualifying)
                source = self.add(game.engine, self.leader)
                source.acquired_control_turn_count = -1
                ally = self.add(game.engine, "Fugitive Wizard")
                ally.acquired_control_turn_count = -1
                blocker = self.add(game.engine, "Grizzly Bears", seat="B")
                removal = self.add(game.engine, "Murder", seat="B", zone="hand")
                for index in range(3):
                    self.add(game.engine, "Swamp", seat="B", ref=f"removal-land-{index}")
                lands = [self.add(game.engine, "Forest", ref=f"pack-land-{i}") for i in range(3)]
                scenario.prepare_checkpoint(self, game, source)
                land = game.state.cards[game.state.players["A"].zones["hand"][0]]
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
                self._activate(game, source)
                self.assertTrue(all(game.state.cards[c.object_id].tapped for c in (*lands, land)))
                self.assertIsNone(self.resolve(game))
                self._check_permanent(game, source, stats=(5, 3), subtypes={"werewolf"})
                self.assertIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
                top = game.state.players["A"].zones["library"][-1]
                hand = list(game.state.players["A"].zones["hand"])
                attackers = [(source, "B"), (ally, "C")] if qualifying else [(source, "B")]
                self.attack(game, attackers)
                self.assertEqual(int(qualifying), self.trigger_count(game, source))
                if qualifying:
                    self.cast(game, "B", removal, [ally.ref])
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[ally.object_id].zone)
                self.assertEqual(hand + ([top] if qualifying else []), game.state.players["A"].zones["hand"])
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(game.state.cards[top].ref, json.dumps(game.packet(viewer, full=True)))
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                scenario.accepted_action(self, game.act, "pilot:B",
                                         {"action_id": "block", "blocks": {blocker.ref: source.ref}})
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.damage")
                for lethal in (1, 2):
                    command = {"action_id": "assign_damage", "assignments": [
                        {"source": source.ref, "target": blocker.ref, "amount": lethal},
                        {"source": source.ref, "target": "B", "amount": 5 - lethal},
                    ]}
                    if lethal == 1:
                        reject(self, game, "pilot:A", command)
                    else:
                        scenario.accepted_action(self, game.act, "pilot:A", command)
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertEqual(37, game.state.players["B"].life)
                self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
                self.until(game, lambda s: s.state.active_player == "B")
                self._check_permanent(game, source, stats=(3, 3), subtypes={"human", "werewolf"})
                self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.replay(game, load=True)

    def test_existing_plus_one_modifier_remains_above_the_new_werewolf_base(self):
        game = self.session(6134105)
        source = self.add(game.engine, self.leader)
        pump = self.add(game.engine, "Ability Word Target Spell Fixture", zone="hand")
        self.add(game.engine, "Generic Bound Plains")
        for i in range(4):
            self.add(game.engine, "Forest", ref=f"forest-{i}")
        scenario.prepare_checkpoint(self, game, source, pump)
        self.cast(game, "A", pump, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._check_permanent(game, source, stats=(4, 4), subtypes={"human", "werewolf"})
        self._activate(game, source)
        self.assertIsNone(self.resolve(game))
        self._check_permanent(game, source, stats=(6, 4), subtypes={"werewolf"})
        self.replay(game, load=True)

    def test_paid_ability_cannot_change_a_returned_source(self):
        for index, (name, stats, subtypes) in enumerate((
            (self.dragon, (2, 2), {"human", "shaman"}),
            (self.leader, (3, 3), {"human", "werewolf"}),
        )):
            with self.subTest(name=name):
                game = self.session(6134110 + index)
                source = self.add(game.engine, name)
                blink = self.add(game.engine, "Cloudshift", zone="hand")
                food = self.add(game.engine, "Grizzly Bears") if name == self.dragon else None
                self.add(game.engine, "Forest")
                for i in range(4):
                    self.add(game.engine, "Generic Bound Plains", ref=f"blink-land-{i}")
                scenario.prepare_checkpoint(self, game, source)
                original = source.logical_object_id
                self._activate(game, source, sacrifice=food)
                self.cast(game, "A", blink, [source.ref])
                self.resolve_top(game)
                self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self._check_permanent(game, source, stats=stats, subtypes=subtypes)
                self.assertFalse({"flying", "haste", "trample"} & game.engine._combat_keywords(
                    game.state.cards[source.object_id]))
                self.replay(game, load=True)
