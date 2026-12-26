from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from pathlib import Path
from quorune.carddb import CardDatabase
import tempfile
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session, NODE_CHOICE_VALIDATION_TIMEOUT_SECONDS
from common import minimal_card_record
from quorune.carddb import CardRecord
from quorune.compiler.optional_payment_templates import (
    FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,
    FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
    OPTIONAL_MANA_PAYMENT_OPERATION,
)
from quorune.model import StackItem
from quorune.fixed_effect_payment import (
    MANDATORY_DISCARD_PAYMENT_CAPABILITY, MANDATORY_DISCARD_PAYMENT_VERSION, FixedEffectPaymentSpec,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.object_query import ObjectQueryResult
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.semantic_choices import (
    SemanticChoiceContext,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.payments import PAYMENT_CHOICE_HANDLERS
from quorune.semantics import SemanticProgram
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck
from engine_advance_support import keep_all_and_reset_priority, start_precombat_main


def payment_record(
    text: str,
    *,
    name: str = "Fixed Payment Witness",
    type_line: str = "Creature — Fixture",
) -> CardRecord:
    return minimal_card_record(
        oracle_id="fixture:fixed-optional-mana-payment",
        name=name,
        mana_cost="{1}{G}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        colors=("G",),
        color_identity=("G",),
    )


def payment_handler():
    return next(
        handler
        for handler in PAYMENT_CHOICE_HANDLERS
        if handler.operation == OPTIONAL_MANA_PAYMENT_OPERATION
    )


def payment_query(*, payable: bool = True) -> SnapshotSemanticChoiceQuery:
    requirements = {
        "GENERIC": 0,
        "W": 0,
        "U": 0,
        "B": 0,
        "R": 0,
        "G": 1,
        "C": 0,
    }
    key = SnapshotSemanticChoiceQuery._cost_key("A", requirements)
    return SnapshotSemanticChoiceQuery(
        seat_order=("A", "B", "C", "D"),
        active_order=("A", "B", "C", "D"),
        affordable_costs=frozenset({key} if payable else ()),
    )


def payment_context(*, query=None) -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor="A",
        stack_ref="S-fixed-payment",
        stack_controller="A",
        stack_label="Fixed payment witness",
        source_ref="source-fixed-payment",
        card_ref=None,
        semantic_program_id="test:fixed-payment",
        semantic_program_version=1,
        query=query or payment_query(),
    )


def payment_continuation(effect) -> SemanticChoiceContinuation:
    return SemanticChoiceContinuation(
        handler_id="choice.payment.optional-fixed-effect.v1",
        handler_version=1,
        stack_ref="S-fixed-payment",
        effect=effect,
        remaining=(),
        destination=None,
        note="Fixed payment witness",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="test:fixed-payment",
            semantic_program_version=1,
            stack_object="S-fixed-payment",
            instruction_pointer=0,
            controller="A",
        ),
    )


class FixedOptionalManaPaymentCompilerTests(unittest.TestCase):
    def test_mandatory_discard_requires_its_own_runtime_dependency(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import generated_programs

        registry = load_default_capability_registry()
        text = "Discard a card. If you do, draw two cards."
        record = payment_record(text, type_line="Sorcery")
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual((0, len(text)), (node.span.start, node.span.end))
        self.assertEqual(MANDATORY_DISCARD_PAYMENT_VERSION, node.effects[0]["payment"]["schema_version"])
        self.assertIn(MANDATORY_DISCARD_PAYMENT_CAPABILITY, node.capability_dependencies)
        class NoRulings:
            def rulings(self, record):
                return ()

        program, = generated_programs(
            NoRulings(), record, capability_registry=registry, capability_profile="commander_review",
        )
        deps = tuple(cap for cap in program.capability_dependencies if cap != MANDATORY_DISCARD_PAYMENT_CAPABILITY)
        stripped = replace(program, capability_dependencies=deps,
                           capability_closure=registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(stripped, capability_registry=registry, profile="commander_review")
        self.assertIn(
            f"capability:undeclared_runtime_dependency:{MANDATORY_DISCARD_PAYMENT_CAPABILITY}", binding["blockers"],
        )
        for text in (
            "Discard two cards. If you do, draw a card.",
            "Discard a creature card. If you do, draw a card.",
            "Discard a card at random. If you do, draw a card.",
            "Discard a card. When you do, draw a card.",
            "Discard a card. If you do, draw a card for each card discarded this way.",
            "Discard a card. If you do, draw a card. You gain 1 life.",
        ):
            with self.subTest(text=text):
                record = payment_record(text, type_line="Sorcery")
                self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=registry).status)

    def test_fixed_payment_target_copy_retains_typed_origin_and_closure(self):
        text="Whenever this creature becomes untapped, you may pay {1}{R}. If you do, create a token that's a copy of another target creature, except it's an enchantment in addition to its other types. It gains haste. Exile it at the beginning of the next end step."
        ir=compile_oracle_card(payment_record(text),capability_registry=load_default_capability_registry(),
                               capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0]
        self.assertEqual('target',node.effects[0]['effects'][0]['copy_spec']['origin'])
        self.assertIn('effect.choice.optional_fixed_mana_payment',node.capability_dependencies)
        self.assertIn('token.creation.fixed_copy',node.capability_dependencies)
    # CR 201.5, 400.7 and 608.2c: the paid result refers to the original
    # triggering source or sealed entering object, not a later same-name/ref
    # object. Payment is offered at resolution. "When you do" creates a
    # distinct reflexive trigger and remains outside this payment wrapper.
    def test_fixed_payment_preserves_bound_source_result_incarnation(self):
        text = "Whenever this creature attacks, you may pay {W}. If you do, it gains flying until end of turn."
        ir = self.compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        wrapper = ir.faces[0].nodes[0].effects[0]
        self.assertEqual(OPTIONAL_MANA_PAYMENT_OPERATION, wrapper["op"])
        self.assertEqual("$controller", wrapper["player"])
        self.assertEqual(1, wrapper["cost"]["W"])
        self.assertEqual("$source.zone_object", wrapper["effects"][0]["card"])

    def test_fixed_payment_can_wrap_sealed_entering_object_copy_recipe(self):
        text = "Whenever another nontoken artifact you control enters, you may pay {2}. If you do, create a token that's a copy of that artifact."
        ir = self.compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        wrapper = ir.faces[0].nodes[0].effects[0]
        self.assertEqual(OPTIONAL_MANA_PAYMENT_OPERATION, wrapper["op"])
        self.assertEqual(2, wrapper["cost"]["GENERIC"])
        self.assertIsNone(ir.faces[0].nodes[0].target_schema)

    def test_paid_counter_result_is_not_a_free_optional_counter_choice(self):
        # CR 118.12 and 122.1: a paid counter result is conditional on paying
        # its mana price; choosing to place a counter alone does not pay it.
        cases = (
            ("Whenever you gain life, you may pay {W}. If you do, put a +1/+1 counter on target creature.", "$target.0"),
            ("Whenever another artifact you control enters, you may pay {1}. If you do, put a +1/+1 counter on this creature.", "$source.zone_object"),
        )
        for text, recipient in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                wrapper = ir.faces[0].nodes[0].effects[0]
                self.assertEqual(OPTIONAL_MANA_PAYMENT_OPERATION, wrapper["op"])
                self.assertEqual("$controller", wrapper["player"])
                self.assertEqual(recipient, wrapper["effects"][0]["card"])
                self.assertEqual("place_counters", wrapper["effects"][0]["op"])

    def test_paid_counter_carrier_omission_mutant_is_killed(self):
        text = "Whenever you gain life, you may pay {W}. If you do, put a +1/+1 counter on target creature."
        self.assertEqual("exact", self.compile(text).status)
        with mock.patch("quorune.compiler.fixed_counter_trigger_nodes.fixed_counter_event_trigger_node", return_value=None):
            mutant = self.compile(text)
        self.assertNotEqual("exact", mutant.status)
        self.assertTrue(mutant.material_residuals)

    def test_bound_payment_nested_variable_and_reflexive_forms_remain_residual(self):
        paid = self.compile(
            "Whenever this creature attacks, you may pay {W}. When you do, it gains flying until end of turn."
        )
        self.assertEqual("exact", paid.status, paid.material_residuals)
        node, = paid.faces[0].nodes
        effect, = node.effects
        self.assertEqual(4, effect["schema_version"])
        self.assertEqual("reflexive_trigger_program", effect["reflexive_program"]["kind"])
        self.assertEqual("$source.zone_object", effect["reflexive_program"]["effects"][0]["card"])
        bodies = (
            "you may pay {X}. If you do, it gains flying until end of turn.",
            "you may pay {0}. If you do, it gains flying until end of turn.",
            "you may pay {W}. When you do, it gains flying until your next turn.",
            "you may pay {W}. If you do, you may pay {W}. If you do, it gains flying until end of turn.",
            "you may pay {W}. If you do, it gains an unknown ability until end of turn.",
        )
        for body in bodies:
            with self.subTest(body=body):
                ir = self.compile("Whenever this creature attacks, " + body)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_bound_payment_compiler_omission_mutant_is_killed(self):
        text = "Whenever another nontoken artifact you control enters, you may pay {2}. If you do, create a token that's a copy of that artifact."
        self.assertEqual("exact", self.compile(text).status)
        with mock.patch("quorune.compiler.optional_payment_templates.binding_aware_optional_mana_payment_template", return_value=None):
            mutant = self.compile(text)
        self.assertNotEqual("exact", mutant.status)
        self.assertTrue(mutant.material_residuals)

    def test_fixed_payment_interaction_evidence_obeys_current_pair_contract(self):
        import json
        from common import ROOT
        from quorune.reusable_pieces.interactions import validate_interaction_evidence
        value=json.loads((ROOT/'platform/reusable-piece-interaction-evidence.json').read_text(encoding='utf-8'))
        selected=[row for row in value['declarations']if row['test_id']in {
            'test_payment_replacement_choice_resumes_once_after_save_load_and_replays',
            'test_trusted_etb_sacrifice_uses_locked_trigger_controller_and_replays',
            'test_fixed_payment_with_unrepresented_prevention_fails_closed',
        }]
        self.assertEqual(3,len(selected))
        validate_interaction_evidence({'schema_version':2,'declarations':selected})

    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()

    def compile(self, text: str, *, name: str = "Fixed Payment Witness"):
        return compile_oracle_card(
            payment_record(text, name=name),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_fixed_payment_composes_across_normalized_trigger_families(self):
        fixtures = (
            (
                "Whenever you cast a creature spell, you may pay {G}. If you "
                "do, draw a card.",
                "draw",
            ),
            (
                "At the beginning of your upkeep, you may pay {2}. If you do, "
                "gain 2 life.",
                "life",
            ),
            (
                "When this creature enters, you may pay {1}. If you do, create "
                "a Treasure token.",
                "create_token",
            ),
            (
                "Whenever this creature attacks, you may pay {R}. If you do, "
                "target creature can't block this turn.",
                "grant_declaration_restriction_until_end_of_turn",
            ),
            (
                "Whenever this creature deals combat damage to a player, you "
                "may pay {U}. If you do, scry 1.",
                "scry",
            ),
            (
                "When this artifact is put into a graveyard from the "
                "battlefield, you may pay {1}{B}. If you do, return target card "
                "from your graveyard to your hand.",
                "return_graveyard_card_to_owner_hand",
            ),
        )
        for text, nested_operation in fixtures:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual("triggered_ability", node.kind)
                wrapper = node.effects[0]
                self.assertEqual(OPTIONAL_MANA_PAYMENT_OPERATION, wrapper["op"])
                self.assertEqual("$controller", wrapper["player"])
                self.assertEqual(nested_operation, wrapper["effects"][0]["op"])
                self.assertTrue(any(wrapper["cost"].values()))
                self.assertIn(
                    FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,
                    node.capability_dependencies,
                )
                self.assertIn(
                    FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
                    node.mechanics,
                )

    def test_lifecrafters_bestiary_is_an_exact_real_card_witness(self):
        ir = self.compile(
            "At the beginning of your upkeep, scry 1.\n"
            "Whenever you cast a creature spell, you may pay {G}. If you do, "
            "draw a card.",
            name="Lifecrafter's Bestiary",
        )

        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(2, len(ir.faces[0].nodes))
        wrapper = ir.faces[0].nodes[1].effects[0]
        self.assertEqual(OPTIONAL_MANA_PAYMENT_OPERATION, wrapper["op"])
        self.assertEqual(1, wrapper["cost"]["G"])

    def test_source_damage_payment_rejects_other_players_variable_costs_and_riders(self):
        from _quorune_rules_native import FixedPaymentShapes

        text = "At the beginning of your upkeep, this creature deals 3 damage to you unless you pay {2}."
        for old, new in (("your upkeep", "each upkeep"), ("you pay", "an opponent pays"),
                         ("to you", "to target opponent"), ("{2}", "{X}"), ("{2}.", "{2}. Draw a card.")):
            with self.subTest(new=new):
                ir = compile_oracle_card(payment_record(text.replace(old, new)),
                                         capability_registry=self.capabilities, capability_profile="commander_review")
                self.assertTrue(ir.material_residuals)
        damage = {"op": "damage", "source": "$source", "target": "$controller", "amount": 3}
        self.assertTrue(FixedPaymentShapes.decline_branch_is_closed("mana", (), (damage,)))
        for edit in ({"amount": True}, {"amount": 0}, {"target": "$target.0"}, {"source": "$context.source"},
                     {"extra": True}):
            self.assertFalse(FixedPaymentShapes.decline_branch_is_closed("mana", (), ({**damage, **edit},)))

    def test_fixed_resolution_payments_share_cost_result_and_carrier_owners(self):
        cases=(
            ('You may discard a card. If you do, draw two cards.','Instant','discard'),
            ('{1}: You may sacrifice a land. If you do, draw a card.','Artifact','sacrifice'),
            ('Whenever you cast a creature spell, you may pay 2 life. If you do, draw a card.','Creature — Fixture','life'),
            ('At the beginning of your upkeep, you may pay {2}. If you do, draw a card and you lose 2 life.','Enchantment','mana'),
        )
        for text,type_line,kind in cases:
            with self.subTest(text=text):
                ir=compile_oracle_card(payment_record(text,type_line=type_line),capability_registry=self.capabilities,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.to_dict())
                node=ir.faces[0].nodes[0]
                self.assertEqual(2,node.effects[0]['schema_version'])
                self.assertEqual(kind,node.effects[0]['payment']['kind'])
                self.assertIn(FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,node.capability_dependencies)
                self.assertEqual(text,ir.faces[0].oracle_text[node.span.start:node.span.end])

    def test_fixed_resolution_payment_rejects_partial_nested_and_linked_grammar(self):
        promoted = compile_oracle_card(payment_record(
            'You may discard a card. When you do, draw a card.', type_line='Instant'),
            capability_registry=self.capabilities, capability_profile='commander_review')
        self.assertEqual('exact', promoted.status, promoted.material_residuals)
        self.assertIn('trigger.reflexive.fixed_action_result', promoted.faces[0].nodes[0].capability_dependencies)
        cases=(
            'You may discard a card at random. If you do, draw a card.',
            'You may discard any number of cards. If you do, draw a card.',
            'You may pay {X}. If you do, draw a card.',
            'You may sacrifice a creature or discard a card. If you do, draw a card.',
            'You may discard a card. When you do, draw cards equal to its mana value.',
            'You may discard a card. If you do, draw cards equal to its mana value.',
            'You may discard a card. If you do, you may pay {1}. If you do, draw a card.',
        )
        for text in cases:
            with self.subTest(text=text):
                ir=compile_oracle_card(payment_record(text,type_line='Instant'),capability_registry=self.capabilities,capability_profile='commander_review')
                self.assertNotEqual('exact',ir.status)
                self.assertTrue(ir.material_residuals)

    def test_fixed_payment_shape_and_dependency_mutants_fail_closed(self):
        from copy import deepcopy
        from quorune.rules.capabilities import CapabilityRegistry
        import json
        from common import ROOT
        text='You may discard a card. If you do, tap target creature.'
        ir=compile_oracle_card(payment_record(text,type_line='Instant'),capability_registry=self.capabilities,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.to_dict())
        node=ir.faces[0].nodes[0]
        self.assertIn(FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,capability_dependencies_for_node(effects=node.effects,target_schema=node.target_schema,mechanic_ids=node.mechanics))
        for path,value in ((('schema_version',),True),(('payment','amount'),True),(('payment','predicate','owner'),'$opponent'),(('effects',0,'unexpected'),True)):
            wrapper=deepcopy(dict(node.effects[0]));cursor=wrapper
            for key in path[:-1]:cursor=cursor[key]
            cursor[path[-1]]=value
            self.assertNotIn(FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,capability_dependencies_for_node(effects=(wrapper,),target_schema=node.target_schema,mechanic_ids=node.mechanics))
        self.assertNotIn(FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,capability_dependencies_for_node(effects=node.effects,target_schema=None,mechanic_ids=node.mechanics))
        data=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        capability=next(row for row in data['capabilities']if row['id']=='choice.affected_player.fixed_discard')
        capability['status']='blocked';capability['blockers']=['Constructed cost dependency diagnostic']
        blocked=compile_oracle_card(payment_record(text,type_line='Instant'),capability_registry=CapabilityRegistry(data),capability_profile='commander_review')
        self.assertNotEqual('exact',blocked.status);self.assertTrue(blocked.material_residuals)

    def test_fixed_payment_with_unrepresented_prevention_fails_closed(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry
        generic=payment_record('{1}: You may discard a card. If you do, draw two cards.\nPrevent all damage that would be dealt to this permanent by red spells.',type_line='Artifact')
        ir=compile_oracle_card(generic,capability_registry=self.capabilities,capability_profile='commander_review')
        self.assertTrue(ir.faces[0].nodes[0].exact);self.assertNotEqual('exact',ir.status);self.assertTrue(ir.material_residuals)
        class Rulings:
            def rulings(self,card):return ()
        program=compile_best_available_card_program(Rulings(),generic,semantic_registry=SemanticRegistry(),capability_registry=self.capabilities,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')
        self.assertFalse(binding['strict_capability_ready'],binding)
        self.assertFalse(binding['compatible_ready'],binding)

    def test_nonfixed_nested_and_nonexact_forms_remain_residual(self):
        promoted = self.compile('Whenever you cast a creature spell, you may pay {G}. When you do, draw a card.')
        self.assertEqual('exact', promoted.status, promoted.material_residuals)
        self.assertIn('trigger.reflexive.fixed_action_result', promoted.faces[0].nodes[0].capability_dependencies)
        hybrid = self.compile('Whenever you cast a creature spell, you may pay {G/U}. If you do, draw a card.')
        self.assertEqual('exact', hybrid.status, hybrid.material_residuals)
        self.assertIn('effect.choice.optional_hybrid_mana_payment', hybrid.faces[0].nodes[0].capability_dependencies)
        fixtures = (
            "Whenever you cast a creature spell, you may pay {X}. If you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {G/U}. When you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {G/P}. If you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {S}. If you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {0}. If you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay X life. If you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {G}. When you do not, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {G}. If you do, "
            "you may draw a card.",
            "Whenever you cast a creature spell, you may pay {G}. If you do, "
            "draw a card, then discard that card.",
        )
        for text in fixtures:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_variable_payment_remains_residual_in_spell_and_activated_contexts(self):
        fixtures = (
            (
                "You may pay {X}. If you do, draw a card.",
                "Instant",
            ),
            (
                "{T}: You may pay {X}. If you do, draw a card.",
                "Artifact",
            ),
        )
        for text, type_line in fixtures:
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    payment_record(text, type_line=type_line),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_compiler_shape_and_handler_mutants_fail_closed(self):
        text = (
            "Whenever you cast a creature spell, you may pay {G}. If you do, "
            "draw a card."
        )
        ir = self.compile(text)
        node = ir.faces[0].nodes[0]
        wrapper = dict(node.effects[0])
        nested = dict(wrapper["effects"][0])
        mutants = (
            ({**wrapper, "player": "$source.controller"}, node.target_schema),
            ({**wrapper, "unexpected": True}, node.target_schema),
            ({**wrapper, "cost": {"G": 1}}, node.target_schema),
            ({**wrapper, "cost": {**wrapper["cost"], "G": -1}}, node.target_schema),
            ({**wrapper, "cost": {key: 0 for key in wrapper["cost"]}}, node.target_schema),
            ({**wrapper, "effects": []}, node.target_schema),
            ({**wrapper, "effects": [{"op": "unknown"}]}, node.target_schema),
            (
                {
                    **wrapper,
                    "effects": [
                        {
                            "op": OPTIONAL_MANA_PAYMENT_OPERATION,
                            "player": "$controller",
                            "cost": wrapper["cost"],
                            "effects": [nested],
                        }
                    ],
                },
                node.target_schema,
            ),
        )
        for effect, schema in mutants:
            with self.subTest(effect=effect):
                self.assertNotIn(
                    FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,
                    capability_dependencies_for_node(
                        effects=(effect,),
                        target_schema=schema,
                        mechanic_ids=node.mechanics,
                    ),
                )
        self.assertNotIn(
            FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,
            capability_dependencies_for_node(
                effects=node.effects,
                target_schema=node.target_schema,
                mechanic_ids=tuple(
                    mechanic
                    for mechanic in node.mechanics
                    if mechanic != FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC
                ),
            ),
        )
        with mock.patch(
            "quorune.compiler.optional_payment_templates.fixed_optional_mana_payment_template", return_value=None,
        ), mock.patch(
            "quorune.compiler.effect_template_composition.fixed_optional_mana_payment_template", return_value=None,
        ), mock.patch(
            "quorune.compiler.effect_template_composition.fixed_effect_payment_template", return_value=None,
        ), mock.patch(
            "quorune.compiler.effect_template_composition.fixed_effect_payment_with_mandatory_prefix", return_value=None,
        ), mock.patch(
            "quorune.compiler.fixed_effect_payment_templates.fixed_effect_payment_template", return_value=None,
        ):
            mutant = self.compile(text)
        self.assertNotEqual("exact", mutant.status)


class FixedOptionalManaPaymentChoiceTests(unittest.TestCase):
    def test_mandatory_discard_schema_rejects_qualified_costs_and_optional_carriers(self):
        spec = FixedEffectPaymentSpec(
            "discard", schema_version=MANDATORY_DISCARD_PAYMENT_VERSION,
            predicate=ObjectQuerySpec(zones=("hand",), owner="A", known_to_actor=True),
        )
        self.assertEqual(spec, FixedEffectPaymentSpec.from_dict(spec.to_dict(), allow_mandatory=True))
        with self.assertRaisesRegex(ValueError, "outside this payment"):
            FixedEffectPaymentSpec.from_dict(spec.to_dict())
        for fields in (
            {"amount": 2},
            {"schema_version": float(MANDATORY_DISCARD_PAYMENT_VERSION)},
            {"kind": "sacrifice"},
            {"predicate": ObjectQuerySpec(zones=("hand",), owner="A", known_to_actor=True,
                                          types_all=("creature",)).to_dict()},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                FixedEffectPaymentSpec.from_dict({**spec.to_dict(), **fields}, allow_mandatory=True)

    def test_mandatory_discard_choice_cannot_be_declined(self):
        owned = ObjectQueryResult(
            object_id="owned", ref="OWNED", printed_name="Private card",
            owner="A", controller="A", zone="hand", logical_object_id="owned:1",
        )
        query = SnapshotSemanticChoiceQuery(seat_order=("A", "B"), active_order=("A", "B"), object_rows=(owned,))
        payment = FixedEffectPaymentSpec(
            "discard", schema_version=MANDATORY_DISCARD_PAYMENT_VERSION,
            predicate=ObjectQuerySpec(zones=("hand",), owner="A", known_to_actor=True),
        )
        effect = {
            "op": OPTIONAL_MANA_PAYMENT_OPERATION, "schema_version": 2, "player": "A",
            "payment": payment.to_dict(), "effects": [{"op": "draw", "player": "A", "count": 1, "private": True}],
        }
        handler = payment_handler()
        prepared = handler.prepare(effect, payment_context(query=query))
        choice = prepared.request.choice
        self.assertEqual((1, 1, False, ("OWNED",)),
                         (choice.minimum, choice.maximum, choice.optional, choice.legal_refs))
        continuation = payment_continuation(prepared.continuation_effect)
        with self.assertRaisesRegex(SemanticChoiceError, "complete selected cost"):
            handler.complete(continuation, {"cards": []}, query)
        completed = handler.complete(continuation, {"cards": ["OWNED"]}, query)
        self.assertEqual(("OWNED",), completed.intents[0].object_refs)
        self.assertEqual(1, completed.prepend_effects[0]["count"])
        empty = handler.prepare(effect, payment_context())
        self.assertIsNone(empty.request)
        self.assertEqual((), empty.auto_continue.prepend_effects)

    def test_mandatory_discard_decline_mutant_is_killed(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.replacement.immutable import FrozenMap, thaw_value
        from quorune.semantic_choices import fixed_effect_payment as owner

        native = owner.FixedPaymentChoice

        def allow_decline(continuation, response, query):
            effect = thaw_value(continuation.effect)
            effect["payment"]["schema_version"] = 2
            return native.complete(replace(continuation, effect=FrozenMap(effect)), response, query)

        mutated = SimpleNamespace(prepare=native.prepare, complete=allow_decline)
        with mock.patch.object(owner, "FixedPaymentChoice", mutated):
            with self.assertRaisesRegex(AssertionError, "SemanticChoiceError not raised"):
                self.test_mandatory_discard_choice_cannot_be_declined()

    def test_two_card_payment_publication_mutant_is_killed(self):
        from quorune.semantic_choices.model import ObjectChoice
        original=ObjectChoice.choice_schema
        def omit_cardinality(choice):
            return {key:value for key,value in original(choice).items()if key!='allowed_cardinalities'}
        payment=FixedEffectPaymentSpec('discard',amount=2,predicate=ObjectQuerySpec(zones=('hand',),owner='A',known_to_actor=True))
        rows=tuple(ObjectQueryResult(object_id=ref,ref=ref,printed_name='Generic card',owner='A',controller='A',zone='hand',logical_object_id=ref+':1')for ref in ('FIRST','SECOND'))
        query=SnapshotSemanticChoiceQuery(seat_order=('A','B'),active_order=('A','B'),object_rows=rows)
        effect={'op':OPTIONAL_MANA_PAYMENT_OPERATION,'schema_version':2,'player':'A','payment':payment.to_dict(),'effects':[{'op':'draw','player':'A','count':1,'private':True}]}
        with mock.patch.object(ObjectChoice,'choice_schema',omit_cardinality):
            prepared=payment_handler().prepare(effect,payment_context(query=query))
            with self.assertRaises(KeyError):
                self.assertEqual([0,2],prepared.request.choice.choice_schema()['allowed_cardinalities'])

    def test_v2_sacrifice_uses_current_controller_and_closed_characteristics(self):
        from dataclasses import replace
        row = ObjectQueryResult(
            object_id='land', ref='LAND', printed_name='Generic land', owner='B',
            controller='A', zone='battlefield', types=('land',), logical_object_id='land:1',
        )
        other = replace(row, object_id='other', ref='OTHER', owner='A', controller='B')
        effect = {
            'op': OPTIONAL_MANA_PAYMENT_OPERATION, 'schema_version': 2, 'player': 'A',
            'payment': FixedEffectPaymentSpec('sacrifice', predicate=ObjectQuerySpec(
                zones=('battlefield',), controller='A', types_all=('land',),
            )).to_dict(),
            'effects': [{'op': 'draw', 'player': 'A', 'count': 1, 'private': True}],
        }
        query = SnapshotSemanticChoiceQuery(seat_order=('A', 'B'), active_order=('A', 'B'), object_rows=(row, other))
        prepared = payment_handler().prepare(effect, payment_context(query=query))
        self.assertEqual(('LAND',), prepared.request.choice.legal_refs)
        self.assertEqual('public', prepared.request.choice.visibility)
        completion = payment_handler().complete(payment_continuation(prepared.continuation_effect), {'cards': ['LAND']}, query)
        self.assertEqual('sacrifice', completion.intents[0].transition_kind.value)
        self.assertTrue(completion.intents[0].controlled_only)
        self.assertFalse(completion.intents[0].owned_only)
        for changed in (replace(row, controller='B'), replace(row, types=('creature',)), replace(row, logical_object_id='land:2')):
            stale = SnapshotSemanticChoiceQuery(seat_order=query.seats, active_order=query.active_seats, object_rows=(changed, other))
            with self.assertRaisesRegex(SemanticChoiceError, 'stale'):
                payment_handler().complete(payment_continuation(prepared.continuation_effect), {'cards': ['LAND']}, stale)

    def test_v2_malformed_object_choices_fail_before_intent_creation(self):
        row = ObjectQueryResult(object_id='card', ref='CARD', printed_name='Generic card', owner='A', controller='A', zone='hand', logical_object_id='card:1')
        query = SnapshotSemanticChoiceQuery(seat_order=('A', 'B'), active_order=('A', 'B'), object_rows=(row,))
        effect = {
            'op': OPTIONAL_MANA_PAYMENT_OPERATION, 'schema_version': 2, 'player': 'A',
            'payment': FixedEffectPaymentSpec('discard', predicate=ObjectQuerySpec(zones=('hand',), owner='A', known_to_actor=True)).to_dict(),
            'effects': [{'op': 'draw', 'player': 'A', 'count': 1, 'private': True}],
        }
        prepared = payment_handler().prepare(effect, payment_context(query=query))
        for response in ({'cards': [{}]}, {'cards': [True]}, {'cards': 'CARD'}, {'cards': ['CARD'], 'pay': 1}, {'cards': ['CARD'], 'unexpected': True}):
            with self.subTest(response=response), self.assertRaises(SemanticChoiceError):
                payment_handler().complete(payment_continuation(prepared.continuation_effect), response, query)

    def test_v2_payment_candidates_are_independent_of_checkpoint_object_order(self):
        rows = tuple(
            ObjectQueryResult(
                object_id=ref, ref=ref, printed_name='Generic payment card',
                owner='A', controller='A', zone='hand', logical_object_id=ref + ':1',
            )
            for ref in ('A02', 'A01')
        )
        payment = FixedEffectPaymentSpec(
            'discard', predicate=ObjectQuerySpec(zones=('hand',), owner='A', known_to_actor=True),
        )
        effect = {
            'op': OPTIONAL_MANA_PAYMENT_OPERATION, 'schema_version': 2, 'player': 'A',
            'payment': payment.to_dict(),
            'effects': [{'op': 'draw', 'player': 'A', 'count': 1, 'private': True}],
        }
        preparations = []
        for ordered_rows in (rows, tuple(reversed(rows))):
            query = SnapshotSemanticChoiceQuery(
                seat_order=('A', 'B'), active_order=('A', 'B'), object_rows=ordered_rows,
            )
            preparations.append(payment_handler().prepare(effect, payment_context(query=query)))
        self.assertEqual(preparations[0].continuation_effect, preparations[1].continuation_effect)
        self.assertEqual(preparations[0].request, preparations[1].request)
        self.assertEqual(('A01', 'A02'), preparations[0].request.choice.legal_refs)

    def test_v2_payment_cost_before_consequence_mutant_is_killed(self):
        from quorune.semantic_choices import fixed_effect_payment as owner
        original=owner.complete_fixed_effect_payment
        def omit_cost(continuation,response,query):
            value=original(continuation,response,query)
            from quorune.semantic_choices.model import SemanticChoiceCompletion
            return SemanticChoiceCompletion(prepend_effects=value.prepend_effects)
        with mock.patch.object(owner,'complete_fixed_effect_payment',omit_cost):
            with self.assertRaises((AssertionError,IndexError)):
                self.test_v2_zone_payment_choice_is_private_complete_and_identity_pinned()

    def test_v2_zone_payment_choice_is_private_complete_and_identity_pinned(self):
        row=ObjectQueryResult(object_id='owned',ref='OWNED',printed_name='Generic owned card',owner='A',controller='A',zone='hand',logical_object_id='owned:1')
        other=ObjectQueryResult(object_id='other',ref='OTHER',printed_name='Generic opposing card',owner='B',controller='B',zone='hand',logical_object_id='other:1')
        query=SnapshotSemanticChoiceQuery(seat_order=('A','B','C','D'),active_order=('A','B','C','D'),object_rows=(row,other))
        payment=FixedEffectPaymentSpec('discard',predicate=ObjectQuerySpec(zones=('hand',),owner='A',known_to_actor=True))
        effect={'op':OPTIONAL_MANA_PAYMENT_OPERATION,'schema_version':2,'player':'A','payment':payment.to_dict(),
                'effects':[{'op':'draw','player':'A','count':2,'private':True}]}
        handler=payment_handler();prepared=handler.prepare(effect,payment_context(query=query))
        self.assertEqual(('OWNED',),prepared.request.choice.legal_refs)
        self.assertEqual('actor_private',prepared.request.choice.visibility)
        completion=handler.complete(payment_continuation(prepared.continuation_effect),{'cards':['OWNED']},query)
        self.assertEqual('MoveObjectsSimultaneouslyIntent',type(completion.intents[0]).__name__)
        self.assertEqual('discard',completion.intents[0].transition_kind.value)
        self.assertEqual(2,completion.prepend_effects[0]['count'])
        decline=handler.complete(payment_continuation(prepared.continuation_effect),{'cards':[]},query)
        self.assertFalse(decline.intents);self.assertFalse(decline.prepend_effects)
        from dataclasses import replace
        stale=SnapshotSemanticChoiceQuery(seat_order=query.seats,active_order=query.active_seats,object_rows=(replace(row,logical_object_id='owned:2'),other))
        with self.assertRaisesRegex(SemanticChoiceError,'stale'):
            handler.complete(payment_continuation(prepared.continuation_effect),{'cards':['OWNED']},stale)
        with self.assertRaisesRegex(SemanticChoiceError,'stale'):
            handler.complete(payment_continuation(prepared.continuation_effect),{'cards':['OTHER']},query)
        two=FixedEffectPaymentSpec('discard',amount=2,predicate=payment.predicate)
        insufficient=handler.prepare({**effect,'payment':two.to_dict()},payment_context(query=query))
        self.assertEqual(0,insufficient.request.choice.maximum)
        with self.assertRaisesRegex(SemanticChoiceError,'malformed'):
            handler.complete(payment_continuation(insufficient.continuation_effect),{'cards':['OWNED']},query)

    def test_v2_life_payment_and_malformed_inputs_fail_before_mutation(self):
        query=SnapshotSemanticChoiceQuery(seat_order=('A','B'),active_order=('A','B'),life_by_seat={'A':2,'B':40})
        effect={'op':OPTIONAL_MANA_PAYMENT_OPERATION,'schema_version':2,'player':'A','payment':FixedEffectPaymentSpec('life',amount=2).to_dict(),
                'effects':[{'op':'draw','player':'A','count':1,'private':True}]}
        handler=payment_handler();prepared=handler.prepare(effect,payment_context(query=query))
        completion=handler.complete(payment_continuation(prepared.continuation_effect),{'pay':True},query)
        self.assertEqual('PayLifeIntent',type(completion.intents[0]).__name__)
        low=SnapshotSemanticChoiceQuery(seat_order=('A','B'),active_order=('A','B'),life_by_seat={'A':1,'B':40})
        self.assertEqual((False,),handler.prepare(effect,payment_context(query=low)).request.choice.legal_values)
        with self.assertRaisesRegex(SemanticChoiceError,'no longer payable'):
            handler.complete(payment_continuation(prepared.continuation_effect),{'pay':True},low)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(payment_continuation(prepared.continuation_effect),{'pay':1},query)

    def setUp(self) -> None:
        self.handler = payment_handler()
        self.effect = {
            "op": OPTIONAL_MANA_PAYMENT_OPERATION,
            "player": "A",
            "cost": {
                "GENERIC": 0,
                "W": 0,
                "U": 0,
                "B": 0,
                "R": 0,
                "G": 1,
                "C": 0,
            },
            "effects": [
                {
                    "op": "draw",
                    "player": "A",
                    "count": 1,
                    "private": True,
                }
            ],
        }

    def test_pay_decline_unpayable_and_stale_affordability_are_atomic(self):
        prepared = self.handler.prepare(self.effect, payment_context())
        self.assertEqual((True, False), prepared.request.choice.legal_values)
        self.assertTrue(prepared.request.public_context["payable"])

        paid = self.handler.complete(
            payment_continuation(prepared.continuation_effect),
            {"pay": True},
            payment_query(),
        )
        declined = self.handler.complete(
            payment_continuation(prepared.continuation_effect),
            {"pay": False},
            payment_query(),
        )
        self.assertEqual("PayManaCostIntent", type(paid.intents[0]).__name__)
        self.assertEqual("draw", paid.prepend_effects[0]["op"])
        self.assertFalse(declined.intents)
        self.assertFalse(declined.prepend_effects)

        unpayable = self.handler.prepare(
            self.effect,
            payment_context(query=payment_query(payable=False)),
        )
        self.assertEqual((False,), unpayable.request.choice.legal_values)
        with self.assertRaisesRegex(SemanticChoiceError, "no longer payable"):
            self.handler.complete(
                payment_continuation(prepared.continuation_effect),
                {"pay": True},
                payment_query(payable=False),
            )

    def test_runtime_wrapper_rejects_wrong_actor_extra_fields_and_nesting(self):
        with self.assertRaisesRegex(SemanticChoiceError, "active controller"):
            self.handler.prepare(
                {**self.effect, "player": "B"},
                payment_context(),
            )
        with self.assertRaisesRegex(SemanticChoiceError, "Malformed"):
            self.handler.prepare(
                {**self.effect, "unexpected": True},
                payment_context(),
            )
        with self.assertRaisesRegex(SemanticChoiceError, "cannot nest"):
            self.handler.prepare(
                {**self.effect, "effects": [self.effect]},
                payment_context(),
            )


class FixedOptionalManaPaymentIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_real_card_payment_is_private_commits_before_draw_and_replays(self):
        ir = compile_oracle_card(
            payment_record(
                "Whenever you cast a creature spell, you may pay {G}. If you "
                "do, draw a card.",
                name="Lifecrafter's Bestiary",
                type_line="Artifact",
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effects = ir.faces[0].nodes[0].effects

        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=14101,
            auto_pass_empty=False,
        )
        engine = keep_all_and_reset_priority(session, keep_all_fn=keep_all)
        engine.state.players["B"].mana_pool["G"] = 1
        program = SemanticProgram(
            key="test:lifecrafters-bestiary-payment",
            label="Lifecrafter's Bestiary payment",
            effects=list(effects),
            trust_level="provisional",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id="lifecrafters-bestiary-payment",
            ref="S-lifecrafters-bestiary-payment",
            kind="triggered_ability",
            controller="B",
            label=program.label,
            semantic_key=program.key,
            visibility=["A", "B", "C", "D"],
        )
        engine.state.stack.append(item)
        hand_before = len(engine.state.players["B"].zones["hand"])

        engine._begin_resolve_item(
            item,
            program.effects,
            None,
            note="Lifecrafter's Bestiary payment",
        )

        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        self.assertEqual(1, engine.state.players["B"].mana_pool["G"])
        self.assertEqual(hand_before, len(engine.state.players["B"].zones["hand"]))
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:B"))
        for seat in ("A", "C", "D"):
            with self.subTest(seat=seat):
                self.assertIsNone(projector._decision(f"pilot:{seat}"))
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = scenario.accepted_action(self, session.act,
            "pilot:B",
            {
                "action_id": "choose",
                "pay": True,
                "reason": "Pay for Lifecrafter's Bestiary.",
            },
        )
        self.assertEqual(0, engine.state.players["B"].mana_pool["G"])
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["B"].zones["hand"]),
        )
        replay = assert_saved_fixture_replay(self, session, "lifecrafters-bestiary-payment")


class FixedResolutionPaymentActionTests(unittest.TestCase):
    def test_two_card_payment_published_form_and_command_cardinalities_agree(self):
        import json
        import shutil
        import subprocess
        from common import ROOT
        from quorune.record import authoritative_state_hash
        session = self.session(2381181210)
        engine = session.engine
        spell = self.add(engine, 'Generic Payment Prefix Spell', zone='hand', ref='TWO-CARD-PAYMENT')
        first = self.add(engine, 'Generic Payment Plains', zone='hand', ref='TWO-CARD-FIRST')
        second = self.add(engine, 'Generic Payment Plains', zone='hand', ref='TWO-CARD-SECOND')
        third = self.add(engine, 'Generic Payment Plains', zone='hand', ref='TWO-CARD-EXCESS')
        action = self.ready(session, spell, {'W': 1})
        session.initial_checkpoint=checkpoint_envelope(engine.state)
        session.commands.clear();session.decisions.clear()
        cast = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.resolve(session)
        packet = session.packet('pilot:A', full=True)
        choice = next(row for row in packet['decision']['legal_actions'] if row['id'] == 'choose')
        form = choice['form']
        self.assertEqual([0,2],choice['choice_schema']['allowed_cardinalities'])
        for seat in ('B','C','D'):
            self.assertIsNone(session.packet(f'pilot:{seat}',full=True)['decision'])
        node = shutil.which('node')
        self.assertIsNotNone(node, 'The client/form witness requires the repository Node runtime')
        validator = "import {validateChoices} from './web/src/choices.ts'; let data=''; for await (const chunk of process.stdin) data+=chunk; const {form,values}=JSON.parse(data); process.stdout.write(JSON.stringify(validateChoices(form,values)));"
        client_results = {}
        for refs in ([], [first.ref], [first.ref, second.ref], [first.ref, second.ref, third.ref]):
            client = subprocess.run(
                [node, '--experimental-strip-types', '--input-type=module', '-e', validator],
                cwd=ROOT, input=json.dumps({'form': form, 'values': {'cards': refs}}),
                text=True, encoding='utf-8', stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=NODE_CHOICE_VALIDATION_TIMEOUT_SECONDS,
            )
            self.assertEqual(0, client.returncode, client.stderr)
            client_results[len(refs)] = json.loads(client.stdout)
        self.assertFalse(client_results[0])
        self.assertFalse(client_results[2])
        self.assertTrue(client_results[3])
        before = authoritative_state_hash(engine.state)
        rejected = session.act('pilot:A', {'action_id': 'choose', 'cards': [first.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        excess=session.act('pilot:A',{'action_id':'choose','cards':[first.ref,second.ref,third.ref]})
        self.assertFalse(excess.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        # This assertion distinguishes the publication defect from underpayment
        # acceptance: authoritative completion already rejects one card.
        self.assertTrue(client_results[1], 'The published form must reject incomplete two-card payment')
        from quorune.session import CommanderSession
        with tempfile.TemporaryDirectory()as directory:
            path=Path(directory)/'pending-two-card-payment';session.save(path)
            session=CommanderSession.load(self.db,path)
        engine=session.engine
        self.assertEqual([0,2],session.packet('pilot:A',full=True)['decision']['legal_actions'][0]['form']['fields'][0]['allowed_cardinalities'])
        hand_before=len(engine.state.players['A'].zones['hand'])
        with mock.patch.object(engine,'_move_cards_simultaneously',wraps=engine._move_cards_simultaneously)as movement:
            paid=session.act('pilot:A',{'action_id':'choose','cards':[first.ref,second.ref]})
        self.assertTrue(paid.ok,paid.summary)
        self.assertTrue(any({object_id for object_id,_destination in call.args[0]}=={first.object_id,second.object_id}for call in movement.call_args_list))
        self.assertEqual('graveyard',engine.state.cards[first.object_id].zone)
        self.assertEqual('graveyard',engine.state.cards[second.object_id].zone)
        self.assertEqual(hand_before+1,len(engine.state.players['A'].zones['hand']))
        self.replay(session)

    def test_two_card_payment_decline_insufficient_stale_and_replaced_branches(self):
        from quorune.record import authoritative_state_hash
        from quorune.session import CommanderSession
        for branch in ('insufficient','decline','stale','replacement'):
            with self.subTest(branch=branch):
                session=self.session(2381181220+len(branch));engine=session.engine
                spell=self.add(engine,'Generic Payment Prefix Spell',zone='hand',ref='BRANCH-PAYMENT')
                keep=1 if branch=='insufficient'else 2
                for object_id in tuple(engine.state.players['A'].zones['hand']):
                    engine.move_card(object_id,'library',reason='Constructed minimal hand')
                cards=[self.add(engine,'Generic Payment Plains',zone='hand',ref=f'BRANCH-CARD-{index}')for index in range(keep)]
                # Minimal hand setup moved the added spell too; restore it through
                # the canonical zone owner rather than editing its zone field.
                engine.move_card(spell.object_id,'hand',reason='Constructed payment spell')
                if branch=='replacement':
                    self.add(engine,'Generic Payment Destination Replacement',seat='B',ref='BRANCH-REPLACEMENT-ONE')
                    self.add(engine,'Generic Payment Competing Replacement',seat='C',ref='BRANCH-REPLACEMENT-TWO')
                action=self.ready(session,spell,{'W':1})
                session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
                self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok);self.resolve(session)
                projected=session.packet('pilot:A',full=True)['decision']['legal_actions'][0]
                expected=[0]if branch=='insufficient'else[0,2]
                self.assertEqual(expected,projected['choice_schema']['allowed_cardinalities'])
                if branch=='stale':
                    engine.move_card(cards[0].object_id,'graveyard',reason='Constructed departure')
                    engine.move_card(cards[0].object_id,'hand',reason='Constructed new incarnation')
                    session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
                    before=authoritative_state_hash(engine.state)
                    bad=session.act('pilot:A',{'action_id':'choose','cards':[card.ref for card in cards]})
                    self.assertFalse(bad.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
                hand_before=len(engine.state.players['A'].zones['hand'])
                if branch!='replacement':
                    declined = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','cards':[]})
                    self.assertEqual(hand_before,len(engine.state.players['A'].zones['hand']))
                else:
                    chosen=session.act('pilot:A',{'action_id':'choose','cards':[card.ref for card in cards]})
                    self.assertTrue(chosen.ok,chosen.summary)
                    self.assertIn('replacement',engine.state.pending_decision.kind)
                    self.assertTrue(all(engine.state.cards[card.object_id].zone=='hand'for card in cards))
                    with tempfile.TemporaryDirectory()as directory:
                        path=Path(directory)/'two-card-replacement';session.save(path);session=CommanderSession.load(self.db,path)
                    engine=session.engine
                    for _ in range(8):
                        if not engine.state.pending_decision or 'replacement'not in engine.state.pending_decision.kind:break
                        decision=session.packet('pilot:A',full=True)['decision']
                        result=session.act('pilot:A',{'action_id':'choose','replacement':decision['ctx']['options'][0]['id']})
                        self.assertTrue(result.ok,result.summary)
                    self.assertTrue(all(engine.state.cards[card.object_id].zone=='exile'for card in cards))
                    self.assertEqual(hand_before+1,len(engine.state.players['A'].zones['hand']))
                    self.assertEqual(2,sum(sum(engine.state.cards[card.object_id].counters.values())for card in cards))
                self.replay(session)

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name)/'fixed-payment.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/fixed-resolution-payment-cards.json'],path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(
            cls,
            path,
            'Generic payment deck',
            commander='Generic Payment Commander',
            land='Generic Payment Plains',
            db=cls.db,
        )

    tearDownClass = native_database_teardown()

    def session(self,seed):
        from copy import deepcopy
        from quorune.model import GameConfig
        from quorune.session import CommanderSession
        from quorune.oracle_ir import register_generated_programs
        session=CommanderSession.create(self.db,{seat:deepcopy(self.deck)for seat in 'ABCD'},first_player='A',seed=seed,config=GameConfig(seed=seed,auto_pass_empty_priority=False))
        keep_all(session);engine=session.engine
        engine.permissions.invalidate_current();engine.state.pending_decision=None;engine.state.priority_player=None;engine.state.priority_passes=[]
        register_generated_programs(self.db,engine.semantics,tuple(self.db.iter_cards()),trust_level='trusted',capability_registry=self.registry,capability_profile='commander_review',
            promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        return session

    def add(self,engine,name,*,zone='battlefield',seat='A',ref):
        from quorune.model import CardInstance
        row=self.db.lookup(name)
        card=CardInstance(object_id='payment:'+ref,ref=ref,oracle_id=row.oracle_id,printed_name=row.name,owner=seat,controller=seat,zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),known_to=list(engine.seats)if zone!='hand'else[seat],revealed_to=list(engine.seats)if zone!='hand'else[])
        engine.state.cards[card.object_id]=card;engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def ready(self,session,source,mana):
        engine=session.engine;engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.active_player='A';engine.state.started=True;engine.state.phase='precombat_main';engine.state.step='main'
        engine.state.players['A'].mana_pool.update(mana);engine._grant_priority('A');engine.pump()
        programs=engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(programs);self.assertTrue(all(engine.semantic_program_is_current_trusted(p)for p in programs))
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        return next(a for a in actions if a['id']==f'cast:{source.ref}'or a['id'].startswith(f'activate:{source.ref}:'))

    def resolve(self,session):
        for _ in range(16):
            if session.state.pending_decision and session.state.pending_decision.kind!='priority':return
            if not session.state.stack:return
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        self.fail('Fixed payment stack did not resolve')

    def replay(self,session):
        from quorune.record import authoritative_state_hash
        expected=authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory()as directory:
            path=Path(directory)/'fixed-payment-record';session.save(path)
            from quorune.session import CommanderSession
            self.assertEqual(expected,authoritative_state_hash(CommanderSession.load(self.db,path).state))
            result=replay_record(path,self.db,verify=True)
        self.assertTrue(result['ok'],result);self.assertEqual(expected,result['final_state_hash'])

    def test_trusted_discard_spell_uses_real_cast_private_payment_and_pre_action_replay(self):
        from quorune.record import authoritative_state_hash
        session=self.session(2381181201);engine=session.engine
        spell=self.add(engine,'Generic Discard Payment Spell',zone='hand',ref='PAYMENT-SPELL')
        payment=self.add(engine,'Generic Payment Plains',zone='hand',ref='PAYMENT-OWNED')
        opponent=self.add(engine,'Generic Payment Plains',zone='hand',seat='B',ref='PAYMENT-OPPONENT')
        action=self.ready(session,spell,{'W':1})
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        cast=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(cast.ok,cast.summary);self.resolve(session)
        self.assertEqual('semantic.choice',engine.state.pending_decision.kind)
        decision=session.packet('pilot:A',full=True)['decision']
        self.assertIn(payment.ref,decision['ctx']['legal_actions'][0]['choice_schema']['legal_refs'])
        self.assertNotIn(opponent.ref,str(decision['ctx']))
        for seat in ('B','C','D'):self.assertIsNone(session.packet(f'pilot:{seat}',full=True)['decision'])
        before=authoritative_state_hash(engine.state)
        bad=session.act('pilot:A',{'action_id':'choose','cards':[opponent.ref]})
        self.assertFalse(bad.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        hand_before=len(engine.state.players['A'].zones['hand'])
        paid = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','cards':[payment.ref]})
        self.assertEqual('graveyard',engine.state.cards[payment.object_id].zone)
        self.assertEqual(hand_before+1,len(engine.state.players['A'].zones['hand']))
        self.assertEqual('graveyard',engine.state.cards[spell.object_id].zone)
        self.replay(session)

    def test_actual_v237_payment_record_is_explicitly_incompatible(self):
        import json
        from common import ROOT
        path=ROOT/'tests/fixtures/records/fixed-payment-v237-2756dd2b'
        provenance=json.loads((path/'provenance.json').read_text(encoding='utf-8'))
        self.assertEqual('oracle-ir-v237',provenance['compiler_version'])
        self.assertEqual('explicit_runtime_trust_incompatibility',provenance['current_runtime_disposition'])
        programs=json.loads((path/'semantics.json').read_text(encoding='utf-8'))['programs'].values()
        historical=next(p for p in programs if p['oracle_id']=='00000000-0000-4000-8000-000000000810')
        self.assertEqual(OPTIONAL_MANA_PAYMENT_OPERATION,historical['effects'][0]['op'])
        self.assertNotIn('schema_version',historical['effects'][0])
        self.assertEqual(5,len((path/'commands.jsonl').read_text(encoding='utf-8').splitlines()))
        with self.assertRaisesRegex(ValueError,'Runtime trust provenance mismatch in record manifest'):
            replay_record(path,self.db,verify=True)

    def test_payment_replacement_choice_resumes_once_after_save_load_and_replays(self):
        from quorune.session import CommanderSession
        session=self.session(2381181202);engine=session.engine
        spell=self.add(engine,'Generic Discard Payment Spell',zone='hand',ref='REPLACED-SPELL')
        payment=self.add(engine,'Generic Payment Plains',zone='hand',ref='REPLACED-PAYMENT')
        self.add(engine,'Generic Payment Destination Replacement',seat='B',ref='PAYMENT-EXILE-ONE')
        self.add(engine,'Generic Payment Competing Replacement',seat='C',ref='PAYMENT-EXILE-TWO')
        action=self.ready(session,spell,{'W':1})
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok);self.resolve(session)
        before=len(engine.state.players['A'].zones['hand'])
        paid = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','cards':[payment.ref]})
        self.assertIn('replacement',engine.state.pending_decision.kind)
        self.assertEqual('hand',payment.zone)
        with tempfile.TemporaryDirectory()as directory:
            path=Path(directory)/'pending-payment';session.save(path);session=CommanderSession.load(self.db,path)
        engine=session.engine
        for _ in range(4):
            if engine.state.pending_decision is None or 'replacement'not in engine.state.pending_decision.kind:break
            decision=session.packet('pilot:A',full=True)['decision']
            choice=session.act('pilot:A',{'action_id':'choose','replacement':decision['ctx']['options'][0]['id']})
            self.assertTrue(choice.ok,choice.summary)
        card=engine.state.cards[payment.object_id]
        self.assertEqual('exile',card.zone)
        self.assertEqual(1,sum(card.counters.values()))
        self.assertEqual(before+1,len(engine.state.players['A'].zones['hand']))
        # The resolving spell itself can encounter the same destination owner.
        for _ in range(4):
            if not engine.state.pending_decision or 'replacement'not in engine.state.pending_decision.kind:break
            decision=session.packet('pilot:A',full=True)['decision']
            result=session.act('pilot:A',{'action_id':'choose','replacement':decision['ctx']['options'][0]['id']})
            self.assertTrue(result.ok,result.summary)
        self.replay(session)

    def test_trusted_life_activation_and_declined_prefix_preserve_cost_scope(self):
        session=self.session(2381181203);engine=session.engine
        source=self.add(engine,'Generic Life Payment Source',ref='LIFE-PAYMENT-SOURCE')
        action=self.ready(session,source,{'C':1})
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        hand_before=len(engine.state.players['A'].zones['hand']);life_before=engine.state.players['A'].life
        activated=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(activated.ok,activated.summary);self.resolve(session)
        self.assertEqual(life_before,engine.state.players['A'].life)
        paid = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','pay':True})
        self.assertEqual(life_before-2,engine.state.players['A'].life)
        self.assertEqual(hand_before+1,len(engine.state.players['A'].zones['hand']))
        self.replay(session)
        spell=self.add(engine,'Generic Payment Prefix Spell',zone='hand',ref='PREFIX-PAYMENT-SPELL')
        action=self.ready(session,spell,{'W':1});life_before=engine.state.players['A'].life
        hand_before=len(engine.state.players['A'].zones['hand'])
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok);self.resolve(session)
        self.assertEqual(life_before+2,engine.state.players['A'].life)
        declined = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','cards':[]})
        self.assertEqual(hand_before-1,len(engine.state.players['A'].zones['hand']))
        self.assertEqual('graveyard',spell.zone)

    def test_trusted_etb_sacrifice_uses_locked_trigger_controller_and_replays(self):
        from quorune.record import authoritative_state_hash
        session=self.session(2381181204);engine=session.engine
        source=self.add(engine,'Generic Sacrifice Payment Source',zone='hand',ref='SACRIFICE-SOURCE')
        payment=self.add(engine,'Generic Payment Plains',ref='SACRIFICE-LAND')
        payment.owner='B'
        opponent=self.add(engine,'Generic Payment Plains',seat='B',ref='OPPOSING-LAND')
        action=self.ready(session,source,{'W':1})
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok);self.resolve(session)
        self.assertEqual('semantic.choice',engine.state.pending_decision.kind)
        legal=session.packet('pilot:A',full=True)['decision']['ctx']['legal_actions'][0]['choice_schema']['legal_refs']
        self.assertIn(payment.ref,legal);self.assertNotIn(opponent.ref,legal)
        before=authoritative_state_hash(engine.state)
        rejected=session.act('pilot:A',{'action_id':'choose','cards':[opponent.ref]})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
        before_hand=len(engine.state.players['A'].zones['hand'])
        result = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':'choose','cards':[payment.ref]})
        self.assertEqual('graveyard',engine.state.cards[payment.object_id].zone)
        self.assertIn(payment.object_id,engine.state.players['B'].zones['graveyard'])
        self.assertEqual('battlefield',engine.state.cards[opponent.object_id].zone)
        self.assertEqual(before_hand+1,len(engine.state.players['A'].zones['hand']))
        self.replay(session)

    def test_trusted_conditional_target_is_selected_before_payment_and_revalidated(self):
        from quorune.record import authoritative_state_hash
        for leaves in (False,True):
            with self.subTest(leaves=leaves):
                session=self.session(2381181205+leaves);engine=session.engine
                spell=self.add(engine,'Generic Targeted Payment Spell',zone='hand',ref='TARGETED-PAYMENT')
                payment=self.add(engine,'Generic Payment Plains',zone='hand',ref='TARGETED-PAYMENT-CARD')
                target=self.add(engine,'Generic Life Payment Source',seat='B',ref='PAYMENT-TARGET')
                noncreature=self.add(engine,'Generic Payment Plains',seat='B',ref='NOT-CREATURE')
                action=self.ready(session,spell,{'W':1})
                self.assertIn(target.ref,action['target_schema']['legal_refs'])
                self.assertNotIn(noncreature.ref,action['target_schema']['legal_refs'])
                before=authoritative_state_hash(engine.state)
                invalid=session.act('pilot:A',{'action_id':action['id'],'targets':[noncreature.ref],'pay':'auto'})
                self.assertFalse(invalid.ok);self.assertEqual(before,authoritative_state_hash(engine.state))
                engine=session.engine
                session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
                cast=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
                self.assertTrue(cast.ok,cast.summary)
                if leaves:
                    engine.move_card(target.object_id,'hand',reason='Constructed pre-resolution target departure')
                    # The departure is a separate fixture transition; replay the
                    # remaining canonical priority commands from its checkpoint.
                    session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
                self.resolve(session)
                if leaves:
                    self.assertNotEqual('semantic.choice',engine.state.pending_decision.kind if engine.state.pending_decision else None)
                    self.assertEqual('hand',engine.state.cards[payment.object_id].zone)
                else:
                    self.assertEqual('semantic.choice',engine.state.pending_decision.kind)
                    result=session.act('pilot:A',{'action_id':'choose','cards':[payment.ref]})
                    self.assertTrue(result.ok,result.summary)
                    self.assertTrue(engine.state.cards[target.object_id].tapped)
                    self.assertEqual('graveyard',engine.state.cards[payment.object_id].zone)
                self.replay(session)


class BoundEventPaymentRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "bound-event-payments.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/binding-aware-event-payments.json"], path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Bound payment', land_count=99, db=cls.db)

    tearDownClass = native_database_teardown()

    import test_bound_effect_programs as _witnesses
    session = _witnesses.BoundEffectProgramRuntimeTests.session
    add = _witnesses.BoundEffectProgramRuntimeTests.add
    checkpoint = _witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = _witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = _witnesses.BoundEffectProgramRuntimeTests.replay

    def assert_whole_admission(self, session, name):
        try:
            from capability_registry_support import assert_whole_admission as _assert_whole_admission
        except ImportError:
            from tests.capability_registry_support import assert_whole_admission as _assert_whole_admission
        _assert_whole_admission(self, session, self.db.lookup(name))

    def ready(self, session, source, mana):
        self.assert_whole_admission(session, source.printed_name)
        engine = session.engine
        engine.permissions.invalidate_current()
        session.state.pending_decision = None
        start_precombat_main(engine)
        session.state.players["A"].mana_pool.update(mana)
        engine._grant_priority("A")
        engine.pump()
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(action for action in actions if action.get("card") == source.ref)

    def begin_attack(self, session, source, mana):
        from quorune.model import CombatState
        engine = session.engine
        engine.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.active_player = "A"
        session.state.started = True
        session.state.phase = "combat"
        session.state.step = "declare_attackers"
        session.state.phase_index = 5
        session.state.combat = CombatState()
        session.state.players["A"].mana_pool.update(mana)
        source.acquired_control_turn_count = -1
        engine._issue_attackers()
        self.checkpoint(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"a": "attack", "atk": {source.ref: "B"}})

    def cast_response(self, session, source, **choices):
        for _ in range(8):
            self.assertEqual("priority", session.state.pending_decision.kind)
            if session.pending_principals() == ["pilot:A"]:
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(action for action in actions if action.get("card") == source.ref)
                result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto", **choices})
                self.assertTrue(result.ok, result.summary)
                return
            self.assertTrue(session.act(session.pending_principals()[0], {"action_id": "pass"}).ok)
        self.fail("Response did not reach the controlling player's priority")

    def pass_until_zone(self, session, source, zone):
        for _ in range(16):
            if session.state.cards[source.object_id].zone == zone:
                return
            self.assertEqual("priority", session.state.pending_decision.kind)
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Accepted spell did not reach the expected zone")

    def test_source_damage_unless_paid_on_upkeep_and_attack(self):
        from quorune.engine import TURN_STEPS
        from quorune.record import authoritative_state_hash

        cases = (("Force of Nature", "G", 4, 8), ("Minion of Tevesh Szat", "B", 2, 2),
                 ("Hasran Ogress", "C", 2, 3))
        for index, (name, color, price, amount) in enumerate(cases):
            for pay in (True, False):
                with self.subTest(name=name, pay=pay):
                    session = self.session(332100 + index * 2 + pay)
                    source = self.add(session.engine, name)
                    self.assert_whole_admission(session, name)
                    source.owner = "B"
                    state = session.state
                    state.config.semantic_policy = "trusted_only"
                    if name == "Hasran Ogress":
                        self.begin_attack(session, source, {color: price})
                    else:
                        state.started = True
                        state.active_player = "A"
                        state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
                        session.engine._enter_step()
                        state.players["A"].mana_pool.update({color: price})
                        session.engine.pump()
                        self.checkpoint(session)
                    self.assertEqual([source.object_id], [item.source_object_id for item in state.stack])
                    self.assertEqual("semantic.choice", self.resolve(session).kind)
                    self.assertEqual(["pilot:A"], session.pending_principals())
                    self.assertEqual(40, state.players["A"].life)
                    session = self.replay(session, load=True)
                    before = authoritative_state_hash(session.state)
                    action = {"action_id": "choose", "pay": pay}
                    self.assertFalse(session.act("pilot:B", action).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    result = scenario.accepted_action(self, session.act, "pilot:A", action)
                    self.assertIsNone(self.resolve(session))
                    players = session.state.players
                    self.assertEqual(0 if pay else price, players["A"].mana_pool.get(color, 0))
                    self.assertEqual(40 if pay else 40 - amount, players["A"].life)
                    self.assertEqual([40, 40, 40], [players[seat].life for seat in "BCD"])
                    self.replay(session)

    def test_unaffordable_source_damage_survives_departure(self):
        from quorune.record import authoritative_state_hash

        session = self.session(332108)
        source = self.add(session.engine, "Hasran Ogress")
        bounce = self.add(session.engine, "Unsummon", zone="hand")
        self.begin_attack(session, source, {"U": 1})
        self.cast_response(session, bounce, targets=[source.ref])
        self.pass_until_zone(session, source, "hand")
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "pay": True}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(37, session.state.players["A"].life)
        self.assertEqual("hand", session.state.cards[source.object_id].zone)
        self.replay(session)

    def test_paid_attack_result_does_not_affect_reentered_source(self):
        session = self.session(332030)
        engine = session.engine
        source = self.add(engine, "Generic Flash Attack Payment")
        bounce = self.add(engine, "Unsummon", zone="hand")
        self.assert_whole_admission(session, source.printed_name)
        self.assert_whole_admission(session, bounce.printed_name)
        original_incarnation = source.logical_object_id
        self.begin_attack(session, source, {"W": 3, "U": 1})
        self.cast_response(session, bounce, targets=[source.ref])
        self.pass_until_zone(session, source, "hand")
        self.cast_response(session, source)
        self.pass_until_zone(session, source, "battlefield")
        self.assertNotEqual(original_incarnation, session.state.cards[source.object_id].logical_object_id)
        self.resolve(session)
        self.assertEqual(["A"], session.state.pending_decision.actors)
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.resolve(session)
        current = session.state.cards[source.object_id]
        self.assertNotIn("Flying", session.engine._effective_card_data(current)["keywords"])
        self.assertEqual(0, session.state.players["A"].mana_pool.get("W", 0))
        self.replay(session, load=True)

    def test_original_mirrorworks_copies_departed_entering_object_information(self):
        session = self.session(332031)
        engine = session.engine
        self.add(engine, "Mirrorworks")
        source = self.add(engine, "Generic Entering Artifact Body", zone="hand")
        bounce = self.add(engine, "Unsummon", zone="hand")
        original = engine._effective_card_data(source)
        action = self.ready(session, source, {"C": 4, "U": 1})
        self.checkpoint(session)
        self.assertTrue(session.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
        self.pass_until_zone(session, source, "battlefield")
        self.cast_response(session, bounce, targets=[source.ref])
        self.pass_until_zone(session, source, "hand")
        self.resolve(session)
        self.assertEqual(["A"], session.state.pending_decision.actors)
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.resolve(session)
        tokens = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.object_kind == "token"]
        self.assertEqual(1, len(tokens))
        copy = session.engine._effective_card_data(tokens[0])
        for field in ("name", "type_line", "power", "toughness", "mana_cost", "colors"):
            self.assertEqual(original[field], copy[field], field)
        self.assertEqual("hand", session.state.cards[source.object_id].zone)
        self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
        self.replay(session, load=True)

    def test_original_cricket_payment_is_private_affordable_and_replays(self):
        from quorune.record import authoritative_state_hash
        for pay in (True, False):
            with self.subTest(pay=pay):
                session = self.session(332010 + int(pay))
                source = self.add(session.engine, "Order of the Golden Cricket")
                self.assert_whole_admission(session, source.printed_name)
                self.begin_attack(session, source, {"W": 1})
                self.resolve(session)
                self.assertEqual(["A"], session.state.pending_decision.actors)
                for seat in "BCD":
                    self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
                session = self.replay(session, load=True)
                before = authoritative_state_hash(session.state)
                denied = session.act("pilot:B", {"action_id": "choose", "pay": True})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": pay})
                self.resolve(session)
                current = session.state.cards[source.object_id]
                keywords = session.engine._effective_card_data(current)["keywords"]
                self.assertEqual(pay, "Flying" in keywords)
                self.assertEqual(0 if pay else 1, session.state.players["A"].mana_pool.get("W", 0))
                self.replay(session, load=True)

    def test_original_cricket_unaffordable_payment_rejects_without_result(self):
        from quorune.record import authoritative_state_hash
        session = self.session(3320110)
        source = self.add(session.engine, "Order of the Golden Cricket")
        self.begin_attack(session, source, {})
        self.resolve(session)
        session = self.replay(session, load=True)
        for pay in (True, "yes"):
            with self.subTest(pay=pay):
                before = authoritative_state_hash(session.state)
                rejected = session.act("pilot:A", {"action_id": "choose", "pay": pay})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
        declined = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.resolve(session)
        self.assertNotIn("Flying", session.engine._effective_card_data(session.state.cards[source.object_id])["keywords"])
        self.replay(session, load=True)

    def test_original_steward_selects_target_before_paid_counter_result_and_replays(self):
        from quorune.record import authoritative_state_hash
        for pay in (True, False):
            with self.subTest(pay=pay):
                session = self.session(333020 + int(pay))
                engine = session.engine
                self.add(engine, "Serene Steward")
                target = self.add(engine, "Generic Entering Artifact Body", seat="B")
                spell = self.add(engine, "Generic Payment Life Gain", zone="hand")
                self.assert_whole_admission(session, "Serene Steward")
                life_before = session.state.players["A"].life
                action = self.ready(session, spell, {"G": 1, "W": 1})
                self.checkpoint(session)
                self.assertTrue(session.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
                self.assertEqual("semantic.target", self.resolve(session).kind)
                self.assertEqual(life_before + 1, session.state.players["A"].life)
                self.assertEqual(1, session.state.players["A"].mana_pool.get("W", 0))
                before = authoritative_state_hash(session.state)
                denied = session.act("pilot:B", {"action_id": "choose", "targets": [target.ref]})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                selected = session.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
                self.assertTrue(selected.ok, selected.summary)
                self.resolve(session)
                self.assertEqual(0, session.state.cards[target.object_id].counters.get("+1/+1", 0))
                for seat in "BCD":
                    self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
                session = self.replay(session, load=True)
                paid = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": pay})
                self.resolve(session)
                self.assertEqual(int(pay), session.state.cards[target.object_id].counters.get("+1/+1", 0))
                self.assertEqual(0 if pay else 1, session.state.players["A"].mana_pool.get("W", 0))
                self.replay(session, load=True)

    def test_original_pangolin_payment_places_one_source_counter_and_replays(self):
        session = self.session(333030)
        engine = session.engine
        source = self.add(engine, "Oreplate Pangolin")
        entering = self.add(engine, "Generic Entering Artifact Body", zone="hand")
        self.assert_whole_admission(session, source.printed_name)
        action = self.ready(session, entering, {"C": 3})
        self.checkpoint(session)
        self.assertTrue(session.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
        self.resolve(session)
        self.assertEqual(0, session.state.cards[source.object_id].counters.get("+1/+1", 0))
        session = self.replay(session, load=True)
        paid = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.resolve(session)
        self.assertEqual(1, session.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
        self.replay(session, load=True)

    def test_original_mirrorworks_paid_entry_creates_exact_copy_and_replays(self):
        session = self.session(332020)
        engine = session.engine
        self.add(engine, "Mirrorworks")
        source = self.add(engine, "Generic Entering Artifact Body", zone="hand")
        self.assert_whole_admission(session, "Mirrorworks")
        self.assert_whole_admission(session, source.printed_name)
        action = self.ready(session, source, {"C": 4})
        self.checkpoint(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.resolve(session)
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        self.assertEqual(["A"], session.state.pending_decision.actors)
        for seat in "BCD":
            self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.resolve(session)
        tokens = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.object_kind == "token"]
        self.assertEqual(1, len(tokens))
        copy = session.engine._effective_card_data(tokens[0])
        original = session.engine._effective_card_data(session.state.cards[source.object_id])
        for field in ("name", "type_line", "power", "toughness", "mana_cost", "colors"):
            self.assertEqual(original[field], copy[field], field)
        self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
        self.replay(session, load=True)


class PaidCombatDamageSweepTests(InheritedNativeFixture, unittest.TestCase):
    """A printed source, an actual damage step and one paid, untargeted batch."""

    import test_defending_creature_damage as _combat

    end_blocks = _combat.CombatPlayerCreatureDamageTests.end_blocks
    trigger = _combat.CombatPlayerCreatureDamageTests.trigger
    damage_set = _combat.CombatPlayerCreatureDamageTests.damage_set
    tearDownClass = native_database_teardown(temporary_attribute=None)
    name = "Oros, the Avenger"
    ability = "damage.batch.nonwhite_creatures"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Damage", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _position(self, seed, lands=("Plains", "Mountain", "Swamp")):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.name, ref="dragon")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        mana = [self.add(game.engine, name, ref=f"land-{n}") for n, name in enumerate(lands)]
        return game, source, mana

    def _hit(self, game, source):
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B")])
        self.end_blocks(game)
        self.assertEqual(34, game.state.players["B"].life)
        return self.trigger(game, source, 6)

    def _choice(self, game):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(["A"], list(pending.actors))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])

    def _answer(self, game, pay):
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": pay})
        self.assertIsNone(self.resolve(game))

    def _deny(self, game, seat, command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _debits(self, game):
        return [e for e in game.state.events if e.code == "effect.optional_mana.paid"]

    def test_oros_flying_and_dealt_damage(self):
        game, source, _ = self._position(7102401)
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        flyer = self.add(game.engine, "Shivan Dragon", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(source.ref, legal.get(ground.ref, ()))
        self.assertIn(source.ref, legal[flyer.ref])
        self._deny(game, "B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {flyer.ref: source.ref},
        })
        self.end_blocks(game)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game)
        game, source, _ = self._position(7102402)
        self._hit(game, source)
        self._choice(game)
        self._answer(game, False)
        self.replay(game)

    def test_oros_event_boundaries_and_two_steps(self):
        game, source, _ = self._position(7102403)
        fog = self.add(game.engine, "Fog", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        scenario.prepare_checkpoint(self, game, fog)
        self.attack(game, [(source, "B")])
        self.cast_for(game, "B", fog)
        self.resolve_top(game)
        self.end_blocks(game)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game)

        game, source, _ = self._position(7102404)
        source.temporary_keywords.append("Double strike")
        other = self.add(game.engine, "Shivan Dragon")
        other.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B"), (other, "C")])
        for life, pay in ((34, False), (28, True)):
            self.until(game, lambda g: self.trigger_count(g, source) == 1)
            self.assertEqual(life, game.state.players["B"].life)
            self.trigger(game, source, 6)
            self._choice(game)
            self._answer(game, pay)
        self.assertEqual(35, game.state.players["C"].life)
        self.assertEqual(1, len(self._debits(game)))
        self.assertEqual({other.ref: 3}, self.damage_set(game, source, source.logical_object_id, 3))
        self.replay(game, load=True)

    def test_oros_payment_resolution_and_controller(self):
        game, source, lands = self._position(7102405, ("Plains", "Plains", "Plains"))
        victim = self.add(game.engine, "Giant Spider", seat="C")
        theft = self.add(game.engine, "Word of Seizing", seat="D", zone="hand")
        for n in range(5):
            self.add(game.engine, "Mountain", seat="D", ref=f"theft-{n}")
        self._hit(game, source)
        self.cast_for(game, "D", theft, [source.ref])
        self.resolve_top(game)
        self.assertEqual("D", game.state.cards[source.object_id].controller)
        self._choice(game)
        self.assertFalse(any(game.state.cards[c.object_id].tapped for c in lands))
        self._deny(game, "D", {"action_id": "choose", "pay": True})
        self._answer(game, True)
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
        debit, = self._debits(game)
        self.assertEqual((2, 1), (debit.details["cost"]["GENERIC"], debit.details["cost"]["W"]))
        self.assertEqual(3, game.state.cards[victim.object_id].marked_damage)
        self.replay(game, load=True)

    def test_oros_decline_wrong_color_and_stale(self):
        for n, lands in enumerate((("Mountain",) * 3, ("Plains", "Mountain"), ("Plains",) * 3)):
            with self.subTest(lands=lands):
                game, source, mana = self._position(7102410 + n, lands)
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                self._hit(game, source)
                self._choice(game)
                if n < 2:
                    self._deny(game, "A", {"action_id": "choose", "pay": True})
                self._deny(game, "A", {"action_id": "choose", "pay": "yes"})
                self._answer(game, False)
                self._deny(game, "A", {"action_id": "choose", "pay": True})
                self.assertFalse(any(game.state.cards[c.object_id].tapped for c in mana))
                self.assertFalse(self._debits(game))
                self.assertFalse(any(e.code == "effect.damage.fixed_set" for e in game.state.events))
                self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
                self.replay(game)

    def test_oros_nonwhite_live_membership(self):
        game, source, _ = self._position(7102413)
        ours = self.add(game.engine, "Giant Spider")
        colorless = self.add(game.engine, "Ornithopter", seat="B")
        protected = self.add(game.engine, "Invisible Stalker", seat="C")
        white = self.add(game.engine, "Watchwolf", seat="D")
        artifact = self.add(game.engine, "Sol Ring", seat="C")
        hidden = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        entering = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="new-bear")
        self.add(game.engine, "Vedalken Orrery", seat="C")
        for n in range(2):
            self.add(game.engine, "Forest", seat="C", ref=f"forest-{n}")
        self._hit(game, source)
        self.cast_for(game, "C", entering)
        self.resolve_top(game)
        self._choice(game)
        self._answer(game, True)
        self.assertEqual({c.ref: 3 for c in (ours, colorless, protected, entering)},
                         self.damage_set(game, source, source.logical_object_id, 3))
        self.assertEqual(3, game.state.cards[ours.object_id].marked_damage)
        for c in (colorless, protected, entering):
            self.assertEqual("graveyard", game.state.cards[c.object_id].zone)
        for c in (white, artifact, source):
            self.assertEqual(("battlefield", 0), (game.state.cards[c.object_id].zone,
                                                  game.state.cards[c.object_id].marked_damage))
        self.assertEqual("hand", game.state.cards[hidden.object_id].zone)
        self.assertNotIn(hidden.ref, str(game.packet("pilot:D", full=True)))
        self.replay(game, load=True)

    def test_oros_empty_set_and_source_color(self):
        for change in (False, True):
            with self.subTest(change=change):
                game, source, _ = self._position(7102414 + change)
                spell = self.add(game.engine, "Crimson Wisps", seat="C", zone="hand")
                self.add(game.engine, "Mountain", seat="C")
                self._hit(game, source)
                if change:
                    self.cast_for(game, "C", spell, [source.ref])
                    self.resolve_top(game)
                self._choice(game)
                self._answer(game, True)
                self.assertEqual(1, len(self._debits(game)))
                self.assertEqual(3 if change else 0, game.state.cards[source.object_id].marked_damage)
                if change:
                    self.assertEqual({source.ref: 3}, self.damage_set(game, source, source.logical_object_id, 3))
                else:
                    self.assertFalse(any(e.details["recipient_count"] for e in game.state.events
                                         if e.code == "effect.damage.fixed_set"))
                self.replay(game)

    def test_oros_batch_and_replacements(self):
        game, source, _ = self._position(7102416)
        source.temporary_keywords.append("Lifelink")
        one = self.add(game.engine, "Grizzly Bears", seat="B")
        two = self.add(game.engine, "Memnite", seat="C")
        survivor = self.add(game.engine, "Giant Spider", seat="D")
        self._hit(game, source)
        self.assertEqual(46, game.state.players["A"].life)
        self._choice(game)
        self._answer(game, True)
        self.assertEqual({one.ref: 3, two.ref: 3, survivor.ref: 3},
                         self.damage_set(game, source, source.logical_object_id, 3))
        self.assertEqual(["graveyard", "graveyard", "battlefield"],
                         [game.state.cards[c.object_id].zone for c in (one, two, survivor)])
        self.assertEqual(3, game.state.cards[survivor.object_id].marked_damage)
        self.assertEqual([55, 34, 40, 40], [game.state.players[s].life for s in "ABCD"])
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_oros_lki_and_source_change(self):
        game, source, _ = self._position(7102417)
        incarnation = source.logical_object_id
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self.add(game.engine, "Plains", ref="blink-white")
        self._hit(game, source)
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(incarnation, game.state.cards[source.object_id].logical_object_id)
        self._choice(game)
        self._answer(game, True)
        self.assertEqual({bear.ref: 3}, self.damage_set(game, source, incarnation, 3))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game)

    def test_oros_resume_replay_and_denial(self):
        game, source, _ = self._position(7102418, ("Plains",) * 3)
        covered = self.add(game.engine, "Giant Spider", seat="B")
        full = self.add(game.engine, "Shivan Dragon", seat="D")
        prevent = self.add(game.engine, "Mending Hands", seat="B", zone="hand")
        furnace = self.add(game.engine, "Furnace of Rath", zone="hand")
        self.add(game.engine, "Vedalken Orrery")
        self.add(game.engine, "Plains", seat="B", ref="shield-land")
        for n in range(4):
            self.add(game.engine, "Mountain", ref=f"furnace-{n}")
        self._hit(game, source)
        self.cast_for(game, "A", furnace)
        self.resolve_top(game)
        self.cast_for(game, "B", prevent, [covered.ref])
        self.resolve_top(game)
        self._choice(game)
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "pay": True}
        self._deny(game, "B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, list(pending.actors)))
        self.assertEqual([0, 0], [game.state.cards[c.object_id].marked_damage for c in (covered, full)])
        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        first = next(option["id"] for option in options if ":" + furnace.ref + ":" not in option["id"])
        choice = {"action_id": "choose", "choices": {"replacement": first}}
        self._deny(game, "A", choice)
        scenario.accepted_action(self, game.act, "pilot:B", choice)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self._debits(game)))
        self.assertEqual(("battlefield", 0), (game.state.cards[covered.object_id].zone,
                                              game.state.cards[covered.object_id].marked_damage))
        self.assertEqual("graveyard", game.state.cards[full.object_id].zone)
        batch, = [e for e in game.state.events if e.code == "effect.damage.fixed_set"]
        self.assertEqual(2, batch.details["recipient_count"])
        self.assertEqual(6, next(hit["amount"] for hit in batch.details["damage_events"]
                                 if hit["target"] == full.ref))
        self._deny(game, "A", command)
        self.replay(game, load=True)

    def test_oros_descriptor_mutations(self):
        from copy import deepcopy
        from quorune.compiler import damage_templates
        from quorune.fixed_damage_set_model import FixedDamageSetError, FixedDamageSetSpec
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.damage_capability_shapes import fixed_damage_node_capabilities

        record = self.db.lookup(self.name)
        ir = self.assert_requires_capability(record.oracle_id, self.ability)
        flying, node = ir.faces[0].nodes
        self.assertTrue(flying.lowerable and node.lowerable)
        self.assertEqual(record.oracle_text.splitlines()[1],
                         ir.faces[0].oracle_text[node.span.start:node.span.end])
        self.assertIsNone(node.target_schema)
        wrapper, = node.effects
        self.assertEqual((OPTIONAL_MANA_PAYMENT_OPERATION, "$controller"), (wrapper["op"], wrapper["player"]))
        self.assertEqual({"GENERIC": 2, "W": 1}, {k: v for k, v in wrapper["cost"].items() if v})
        child, = thaw_value(wrapper["effects"])
        self.assertEqual(("damage_fixed_set", "$source", 3), (child["op"], child["source"], child["amount"]))
        self.assertEqual(["W"], list(child["groups"][0]["query"]["colors_none"]))
        self.assertTrue({self.ability, "damage.batch.fixed_set", "target.permanent.characteristic_predicate",
                         "state_query.permanent.negative_color", FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY}
                        <= set(node.capability_closure))
        for dependency in ("damage.batch.fixed_set", "state_query.permanent.negative_color",
                           FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY, "trigger.event.normalized_public_action"):
            with self.subTest(withdrawn=dependency):
                self.assert_shared_capability_required(record.oracle_id, dependency)

        def caps(effect, target=None):
            return fixed_damage_node_capabilities(effects=(effect,), target_schema=target,
                                                  mechanic_ids=node.mechanics)

        self.assertIn(self.ability, caps(child))
        self.assertFalse(caps(dict(child, amount=4)))
        self.assertFalse(caps(dict(child, source="$target.0")))
        self.assertFalse(caps(child, {"count": 1, "zones": ["player"]}))
        for field, value in (("colors_none", ["B"]), ("colors_none", ["W", "U"]),
                             ("token", True), ("tapped", False), ("types_all", ["artifact"])):
            with self.subTest(field=field, value=value):
                changed = deepcopy(child)
                changed["groups"][0]["query"][field] = value
                self.assertFalse(caps(changed))
        for field, value in (("controller_relation", "opponents"), ("exclude_source", True)):
            changed = deepcopy(child)
            changed["groups"][0][field] = value
            self.assertFalse(caps(changed))
        groups = [*child["groups"], {"kind": "players", "relation": "all"}]
        with self.assertRaises(FixedDamageSetError):
            FixedDamageSetSpec.from_dict({"groups": groups})
        self.assertFalse(caps(dict(child, groups=groups)))

        def compile_source():
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        with mock.patch.object(damage_templates, "_fixed_damage_instruction_template", return_value=None):
            self.assertNotEqual("exact", compile_source().status)
        restored = compile_source()
        self.assertEqual("exact", restored.status, restored.material_residuals)
        self.assertEqual(node.effects, restored.faces[0].nodes[1].effects)


if __name__ == "__main__":
    unittest.main()


from dataclasses import replace

from quorune.util import mana_cost_to_vector
from common import assert_saved_fixture_replay


class ControlledSubtypeDeathPaymentTests(unittest.TestCase):
    def test_whole_card_and_foreign_source(self):
        text = (
            "Whenever Miara or another Elf you control dies, you may pay {1} and 1 life. "
            "If you do, draw a card.\nPartner (You can have two commanders if both have partner.)"
        )
        card = replace(
            payment_record(text, name="Miara, Thorn of the Glade", type_line="Legendary Creature — Elf Scout"),
            mana_cost="{1}{B}", colors=("B",), color_identity=("B",), keywords=("Partner",),
            power="1", toughness="2",
        )
        registry = load_default_capability_registry()

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual("mana_life", ir.faces[0].nodes[0].effects[0]["payment"]["kind"])
        opponent = compile_card(replace(card, oracle_text=text.replace("you control", "an opponent controls")))
        self.assertEqual("exact", opponent.status, opponent.material_residuals)
        for result, relation in ((ir, "eq"), (opponent, "ne")):
            node = result.faces[0].nodes[0].to_dict()
            self.assertEqual("creature.dies", node["event"])
            self.assertEqual({"any": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["elf"]},
                    {"field": "controller", "op": relation, "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]},
            ]}, node["event_condition"])
            self.assertIn("trigger.event.qualified_zone_change", node["capability_dependencies"])
        for bad in (text.replace("Miara", "Someone"), text.replace("1 life", "2 life"),
                    text.replace("{1}", "{2}")):
            changed = compile_card(replace(card, oracle_text=bad))
            self.assertNotEqual("exact", changed.status, (bad, changed.faces[0].nodes[0].to_dict()))

    def test_both_resources_checked_on_offer_and_completion(self):
        requirements, _ = mana_cost_to_vector("{1}")
        cost = FixedEffectPaymentSpec("mana_life", schema_version=21, requirements=requirements)
        self.assertEqual(cost, FixedEffectPaymentSpec.from_dict(cost.to_dict()))
        with self.assertRaises(ValueError):
            replace(cost, requirements=mana_cost_to_vector("{W}")[0])
        effect = {
            "op": "offer_optional_mana_payment", "schema_version": 2, "player": "A",
            "payment": cost.to_dict(), "effects": [{"op": "draw", "player": "A", "count": 1, "private": True}],
        }
        key = SnapshotSemanticChoiceQuery._cost_key("A", requirements)

        def query(life, mana):
            return SnapshotSemanticChoiceQuery(
                seat_order=("A", "B", "C"), active_order=("A", "B", "C"),
                life_by_seat={"A": life, "B": 40, "C": 40},
                affordable_costs=frozenset({key} if mana else ()),
            )

        handler = payment_handler()
        ready = query(1, True)
        prepared = handler.prepare(effect, payment_context(query=ready))
        frame = payment_continuation(prepared.continuation_effect)
        paid = handler.complete(frame, {"pay": True}, ready)
        self.assertEqual(["PayManaCostIntent", "PayLifeIntent"], [type(i).__name__ for i in paid.intents])
        self.assertEqual(1, paid.intents[1].amount)
        self.assertEqual([1], [e["count"] for e in paid.prepend_effects])
        declined = handler.complete(frame, {"pay": False}, ready)
        self.assertFalse(declined.intents or declined.prepend_effects)
        for stale in (query(0, True), query(40, False)):
            self.assertEqual((False,), handler.prepare(effect, payment_context(query=stale)).request.choice.legal_values)
            with self.assertRaises(SemanticChoiceError):
                handler.complete(frame, {"pay": True}, stale)
