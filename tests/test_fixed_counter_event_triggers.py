from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
import json
import re
from pathlib import Path
import tempfile
from typing import Mapping
import unittest
from unittest.mock import patch

from common import ROOT
from common import minimal_card_record
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.carddb import CardDatabase, CardRecord
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.rules.event_subscriptions import (
    EventSubscriptionError,
    FixedEventSubscription,
    FixedEventSubscriptionSet,
    fixed_event_subscription_condition,
)
from quorune.compiler.fixed_counter_trigger_nodes import (
    FIXED_COUNTER_EVENT_TRIGGER_MECHANIC,
    FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS,
    FIXED_SPELL_CAST_CHARACTERISTIC_MECHANIC,
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS,
    OPTIONAL_COUNTER_PLACEMENT_OPERATION,
    OPTIONAL_FIXED_COUNTER_EVENT_TRIGGER_MECHANIC,
    FixedCounterTriggerBinding,
    FixedCounterTriggerEvent,
    FixedCounterZoneController,
    FixedCounterZoneSubject,
    FixedSpellCastController,
    FixedSpellCastCharacteristicKind,
    FixedSpellCastCharacteristicQuery,
    FixedSpellCastCharacteristicTerm,
    FixedSpellCastQuality,
    FixedSpellCastSubject,
    fixed_counter_trigger_binding,
)
from quorune.compiler.target_effect_corpus_assurance import (
    TargetEffectCorpusCollector,
)
from quorune.model import CardInstance, CombatState, GameConfig, GameState
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.player_result_events import (
    CardDrawEvent,
    LifeGainEvent,
    PlayerResultEventError,
)
from quorune.record import (
    authoritative_state_hash,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.entry_return_capability_shapes import (
    fixed_entry_return_node_capabilities,
)
from quorune.semantic_choices.context import (
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.optional_counter_placement import (
    OptionalCounterPlacementHandler,
)
from quorune.tap_state import dispatch_tapped_cost_group, set_permanent_tapped, tap_declared_attackers
from quorune.rules.tap_state_event_capability_shapes import tap_state_event_player_node_capabilities
from types import SimpleNamespace
from scripts.build_test_database import build_fixture_database
from fixture_db_support import build_fixture_card_database, attach_fixture_db_deck
from native_database_fixture import native_database_teardown
from tests.engine_card_fixture_support import bind_witness_methods


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
TEMPLATE_IDS = set(FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS)
OPTIONAL_TEMPLATE_IDS = {
    template_id.removesuffix("-v1") + "-optional-v1"
    for template_id in TEMPLATE_IDS
}
ALL_TEMPLATE_IDS = TEMPLATE_IDS | OPTIONAL_TEMPLATE_IDS
FIXED_TYPED_EVENT_TEMPLATE_IDS = set(
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS
)


def focused_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "fixed-counter-event-triggers.sqlite3", ('scryfall-exact-lists.json', 'counter-replacement-cards.json', 'damage-result-cards.json', 'fixed-counter-event-trigger-cards.json', 'fixed-typed-event-trigger-cards.json', 'typecycling-cards.json', 'kicker-rules-cards.json'))


class FixedCounterEventTriggerCompilerTests(unittest.TestCase):
    def test_public_second_draw_scopes_bind_the_committed_event_and_graveyard_owner(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.program_generation import register_generated_programs
        from quorune.semantics import SemanticRegistry
        from test_bound_effect_programs import record

        cap = "trigger.event.normalized_card_draw"
        cases = (
            ("Whenever an opponent draws their second card each turn, draw a card.",
             "battlefield", {"field": "player", "op": "ne", "value": "$source.controller"}),
            ("Whenever a player draws their second card each turn, draw a card.",
             "battlefield", {"field": "draw_ordinal", "op": "eq", "value": 2}),
            ("Whenever an opponent draws their second card each turn, you may return this card from your graveyard to your hand.",
             "graveyard", {"field": "player", "op": "ne", "value": "$source.owner"}),
        )
        registry = self.capabilities
        database = SimpleNamespace(rulings=lambda _record: ())
        options = dict(capability_registry=registry, capability_profile="commander_review")
        for text, zone, condition in cases:
            with self.subTest(scope=condition):
                card = record(text, "Creature — Human Rogue")
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual((0, len(text)), (node.span.start, node.span.end))
                self.assertEqual(("card.second_draw", zone, condition), (node.event, node.active_zone, node.event_condition))
                self.assertIn(cap, node.capability_dependencies)

                semantics = SemanticRegistry()
                register_generated_programs(database, semantics, [card], **options, promote_exact_trigger_programs=True)
                program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "card.second_draw")
                self.assertEqual("trusted", program.trust_level)
                deps = tuple(value for value in program.capability_dependencies if value != cap)
                withdrawn = replace(program, coverage=[], capability_dependencies=deps,
                    capability_closure=registry.closure(deps, profile="commander_review").to_dict())
                bound = bind_semantic_program_runtime(withdrawn, capability_registry=registry, profile="commander_review")
                self.assertFalse(bound["strict"])
                self.assertIn(f"capability:undeclared_runtime_dependency:{cap}", bound["blockers"])

        own = compile_oracle_card(record("Whenever you draw your second card each turn, draw a card.", "Creature — Human"),
                                  **options)
        self.assertEqual("exact", own.status, own.material_residuals)
        self.assertEqual({"field": "player", "op": "eq", "value": "$source.controller"},
                         own.faces[0].nodes[0].event_condition)
        unsupported = record(cases[0][0].replace("second", "third"), "Creature — Human")
        self.assertNotEqual("exact", compile_oracle_card(unsupported, **options).status)

    def test_anywhere_graveyard_subscription_withdrawal_omission_and_open_grammar_fail_closed(self):
        from test_bound_effect_programs import record
        from quorune.rules.capabilities import CapabilityRegistry
        text = 'Whenever a land card is put into your graveyard from anywhere, you gain 1 life.'
        card = record(text, 'Creature — Satyr Druid')
        raw = read_capability_registry_document(REGISTRY_PATH)
        cap = next(r for r in raw['capabilities'] if r['id'] == 'trigger.event.normalized_anywhere_graveyard')
        cap.update(status='blocked', blockers=['withdrawn graveyard destination producer'])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified('0' * 64)
        self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=withdrawn,
            capability_profile='commander_review').status)
        with patch('quorune.compiler.fixed_public_event_trigger_bindings._anywhere_graveyard_spec', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=self.capabilities,
                capability_profile='commander_review').status)
        for text in (
            'Whenever one or more land cards are put into your graveyard from anywhere, you gain 2 life.',
            'Whenever a card with the chosen name is put into your graveyard from anywhere, draw a card.',
            'Whenever a card is put into the chosen player\'s graveyard from anywhere, draw a card.',
            'Whenever a token is put into your graveyard from anywhere, draw a card.',
        ):
            with self.subTest(unrepresented=text):
                self.assertNotEqual('exact', self.compile(text, type_line='Enchantment').status)

    def test_anywhere_graveyard_public_subscription_requires_destination_event(self):
        for text, predicate in (
            ('Whenever a land card is put into your graveyard from anywhere, you gain 1 life.',
             {'field': 'owner', 'op': 'eq', 'value': '$source.controller'}),
            ("Whenever a black card is put into an opponent's graveyard from anywhere, draw a card.",
             {'field': 'owner', 'op': 'ne', 'value': '$source.controller'}),
            ('Whenever a creature card is put into a graveyard from anywhere, you gain 1 life.', None),
        ):
            with self.subTest(text=text):
                ir = self.compile(text, type_line='Enchantment')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual('card.enter_graveyard', node.event)
                self.assertIn('trigger.event.normalized_anywhere_graveyard', node.capability_dependencies)
                if predicate is not None:
                    self.assertIn(predicate, node.event_condition['all'])

    def test_public_target_counter_missing_producer_open_body_and_schema_mutant_fail_closed(self):
        from test_bound_effect_programs import record
        from quorune.rules.capabilities import CapabilityRegistry
        text = 'Whenever one or more cards leave your graveyard, put a +1/+1 counter on target creature you control.'
        card = record(text, 'Enchantment')
        raw = read_capability_registry_document(REGISTRY_PATH)
        cap = next(r for r in raw['capabilities'] if r['id'] == 'counter.producer.fixed_public_target_event')
        cap.update(status='blocked', blockers=['withdrawn public target-counter producer'])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified('0' * 64)
        self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=withdrawn,
            capability_profile='commander_review').status)
        with patch('quorune.compiler.event_counter_results.public_event_target_counter_result', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=self.capabilities,
                capability_profile='commander_review').status)
        for body in ('put X +1/+1 counters on target creature you control.',
                     'you may put a +1/+1 counter on target creature you control.',
                     'put a +1/+1 counter on target creature you control, then draw a card.'):
            with self.subTest(body=body):
                boundary = record('Whenever one or more cards leave your graveyard, '+body, 'Enchantment')
                self.assertNotEqual('exact', compile_oracle_card(boundary, capability_registry=self.capabilities,
                    capability_profile='commander_review').status)
        from quorune.compiler.event_counter_results import public_event_target_counter_result
        binding = fixed_counter_trigger_binding(text, card_name=card.name)
        effect = {'op': 'place_counters', 'card': '$target.0', 'counter': '+1/+1', 'amount': 1, 'source': '$source'}
        schema = {'zones': ['battlefield'], 'categories': ['permanent'], 'count': 1, 'types_any': ['creature']}
        for changes in ({'count': True}, {'zones': ['hand']}, {'unknown': 1}):
            with self.subTest(schema=changes):
                self.assertIsNone(public_event_target_counter_result(binding, binding.body, card_name=card.name,
                    accepted_variants=(binding.variant,), effect_template=lambda *_args, **_kwargs:
                        ('test', (effect,), {**schema, **changes}, ('cr-122-counters', 'cr-115-targets'))))

    def test_public_event_fixed_target_counter_preserves_complete_target_schema(self):
        from test_bound_effect_programs import record
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry
        text = ('Whenever one or more artifact and/or creature cards leave your graveyard during your turn, '
                'put a +1/+1 counter on target creature you control.')
        card = record(text, 'Enchantment')
        ir = compile_oracle_card(card, capability_registry=self.capabilities, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual('$target.0', node.effects[0]['card'])
        self.assertEqual('you', node.target_schema['controller_relation'])
        self.assertEqual(['creature'], node.target_schema['types_any'])
        self.assertIn('one_or_more_event_batch', node.runtime_coverage)
        self.assertIn('counter.producer.fixed_public_target_event', node.capability_dependencies)
        self.assertIn('target.revalidate_resolution', node.capability_dependencies)
        program = compile_best_available_card_program(self.db, card, capability_registry=self.capabilities,
            capability_profile='commander_review', semantic_registry=SemanticRegistry())
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.capabilities,
            profile='commander_review')['strict_capability_ready'])

    _entry_clash = (
        "When this creature enters, clash with an opponent. "
        "If you win, put a +1/+1 counter on this creature."
    )

    def test_entry_clash_preserves_order_source_and_declaration_siblings(self):
        from quorune.rules.clash import CLASH_CAPABILITY, CLASH_MECHANIC, ENTRY_CLASH_CAPABILITY

        for sibling, template in (
            ("", None),
            ("This creature can't block.", "intrinsic-block-prohibition-v1"),
            ("All creatures able to block this creature do so.", "intrinsic-all-able-blockers-v1"),
        ):
            with self.subTest(sibling=sibling):
                text = (sibling + "\n" if sibling else "") + self._entry_clash
                ir = self.compile(text, type_line="Creature")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                face, = ir.faces
                *others, entry = face.nodes
                self.assertEqual(int(bool(sibling)), len(others))
                if sibling:
                    static, = others
                    self.assertEqual(("combat.declaration", template), (static.event, static.template_id))
                    self.assertEqual(sibling, text[static.span.start:static.span.end])
                    self.assertIn("combat.declaration.typed_components", static.capability_closure)
                    self.assertTrue(static.handlers)
                    self.assertLessEqual(static.span.end, entry.span.start)
                self.assertEqual(self._entry_clash, text[entry.span.start:entry.span.end])
                self.assertEqual(("permanent.enter.self", "battlefield", "entry-clash-self-counter-v1"),
                                 (entry.event, entry.active_zone, entry.template_id))
                self.assertIsNone(entry.event_condition)
                self.assertIsNone(entry.target_schema)
                self.assertIsNone(entry.trigger_limit)
                self.assertFalse(entry.handlers)
                self.assertEqual((
                    {"op": "choose_cards_apnap", "entry_clash": 1, "player": "$controller", "if_win": "source_counter"},
                    {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
                     "counter": "+1/+1", "amount": 1},
                ), entry.effects)
                self.assertIn(CLASH_MECHANIC, entry.runtime_coverage)
                self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, entry.runtime_coverage)
                self.assertLessEqual({
                    ENTRY_CLASH_CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
                    "trigger.placement.apnap", "counter.producer.fixed_effect",
                }, set(entry.capability_dependencies))
                self.assertNotIn(CLASH_CAPABILITY, entry.capability_closure)

    def test_entry_clash_rejects_other_rounds_targets_and_extra_results(self):
        for original, changed in (
            ("this creature enters", "another creature enters"),
            ("enters", "attacks"),
            ("with an opponent", "with defending player"),
            ("an opponent", "target opponent"),
            ("clash with an opponent.", "clash."),
            ("If you win", "If an opponent wins"),
            ("If you win", "Whenever you win a clash"),
            ("a +1/+1 counter", "two +1/+1 counters"),
            ("on this creature.", "on target creature."),
            ("on this creature.", "on this creature. Draw a card."),
        ):
            with self.subTest(changed=changed):
                ir = self.compile(self._entry_clash.replace(original, changed), type_line="Creature")
                self.assertTrue(ir.material_residuals)
                self.assertFalse(any(n.template_id == "entry-clash-self-counter-v1"
                                     for face in ir.faces for n in face.nodes))

    def test_entry_clash_requires_registry_and_each_trigger_and_counter_owner(self):
        from quorune.rules.clash import ENTRY_CLASH_CAPABILITY

        card = minimal_card_record(
            oracle_id="00000000-0000-4000-8000-000000000001", name="Compiler Fixture",
            mana_cost="{2}", mana_value=2.0, type_line="Creature", power="2", toughness="2",
            oracle_text=self._entry_clash,
        )
        missing = compile_oracle_card(card, capability_registry=None, capability_profile="commander_review")
        self.assertIn("capability:" + ENTRY_CLASH_CAPABILITY,
                      {b for residual in missing.material_residuals for b in residual.blockers})
        from types import SimpleNamespace
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.program_generation import register_generated_programs
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.semantics import SemanticRegistry
        from scripts.update_capability_evidence import discover_tests

        profile = "commander_review"
        authorities = (ENTRY_CLASH_CAPABILITY, "trigger.event.normalized_zone_change",
                       "trigger.effect.fixed_event", "trigger.placement.apnap", "counter.producer.fixed_effect")
        registry = self.capabilities
        options = dict(capability_registry=registry, capability_profile=profile)
        original = compile_oracle_card(card, **options)
        self.assertEqual("exact", original.status, original.material_residuals)
        entry, = original.faces[0].nodes
        self.assertEqual("permanent.enter.self", entry.event)
        self.assertCountEqual(authorities, entry.capability_dependencies)
        semantics = SemanticRegistry()
        register_generated_programs(SimpleNamespace(rulings=lambda _record: ()), semantics, [card],
                                    **options, promote_exact_trigger_programs=True)
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == entry.event)
        self.assertCountEqual(authorities, program.capability_dependencies)
        live = bind_semantic_program_runtime(program, capability_registry=registry, profile=profile)
        self.assertTrue(live["strict"], live["blockers"])
        document = read_capability_registry_document(REGISTRY_PATH)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for capability in authorities:
            with self.subTest(capability=capability):
                raw = deepcopy(document)
                row, = [r for r in raw["capabilities"] if r["id"] == capability]
                self.assertEqual(registry.capability(capability), row)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withheld for entry clash"])
                withdrawn = build_verified_capability_registry(
                    raw, declaration_source=declarations, discovered_test_ids=known,
                )
                self.assertNotEqual(withdrawn.evidence_fingerprint, registry.evidence_fingerprint)
                denied = compile_oracle_card(card, capability_registry=withdrawn, capability_profile=profile)
                node, = denied.faces[0].nodes
                self.assertFalse(node.exact)
                self.assertEqual((entry.span, entry.template_id), (node.span, node.template_id))
                blockers = {b for r in denied.material_residuals if r.residual_id in node.residual_ids
                            for b in r.blockers}
                self.assertEqual({f"capability:status:{capability}:blocked"},
                                 {b for b in blockers if b.startswith("capability:status:")})
                self.assertFalse(any("unverified" in b for b in blockers))
                kept = tuple(c for c in program.capability_dependencies if c != capability)
                closure = registry.closure(kept, profile=profile).to_dict()
                self.assertTrue(closure["trusted"], closure)
                stripped = replace(program, capability_dependencies=kept, capability_closure=closure)
                bound = bind_semantic_program_runtime(stripped, capability_registry=registry, profile=profile)
                self.assertFalse(bound["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + capability, bound["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", bound["blockers"])
                self.assertNotIn("capability:closure_untrusted", bound["blockers"])
        self.assertEqual(original.semantic_hash, compile_oracle_card(card, **options).semantic_hash)

    def test_public_event_source_counter_dependency_omission_and_open_result_fail_closed(self):
        from test_bound_effect_programs import record
        from quorune.rules.capabilities import CapabilityRegistry
        text = 'Whenever another creature you control leaves the battlefield, put a +1/+1 counter on this creature.'
        card = record(text, 'Creature — Human Scout')
        raw = read_capability_registry_document(REGISTRY_PATH)
        capability = next(r for r in raw['capabilities'] if r['id'] == 'counter.producer.fixed_public_source_event')
        capability.update(status='blocked', blockers=['withdrawn public source-counter producer'])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified('0' * 64)
        self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=withdrawn,
                                                        capability_profile='commander_review').status)
        with patch('quorune.compiler.event_counter_results.public_event_source_counter_result', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=self.capabilities,
                                                            capability_profile='commander_review').status)
        sequence=record('Whenever another creature you control leaves the battlefield, put a +1/+1 counter on this creature, then draw a card.',
                        'Creature — Human Scout')
        self.assertEqual('exact',compile_oracle_card(sequence,capability_registry=self.capabilities,
            capability_profile='commander_review').status)
        for body in ('put a +1/+1 counter on that creature.',
                     'put X +1/+1 counters on this creature.',
                     'put a +1/+1 counter on this creature, then take an unrepresented action.',
                     'you may put a +1/+1 counter on this creature.'):
            with self.subTest(body=body):
                boundary = record('Whenever another creature you control leaves the battlefield, '+body,
                                  'Creature — Human Scout')
                ir = compile_oracle_card(boundary, capability_registry=self.capabilities,
                                         capability_profile='commander_review')
                self.assertNotEqual('exact', ir.status)
                self.assertTrue(ir.material_residuals)
        from quorune.compiler.event_counter_results import public_event_source_counter_result
        binding = fixed_counter_trigger_binding(text, card_name=card.name)
        valid = {'op': 'place_counters', 'card': '$source.zone_object', 'source': '$source',
                 'counter': '+1/+1', 'amount': 1}
        for changes in ({'amount': True}, {'card': {}}, {'counter': []}, {'source': '$target.0'}, {'extra': 1}):
            with self.subTest(malformed=changes):
                self.assertIsNone(public_event_source_counter_result(
                    binding, binding.body, card_name=card.name, accepted_variants=(binding.variant,),
                    effect_template=lambda *_args, **_kwargs: ('test', ({**valid, **changes},), None, ('cr-122-counters',)),
                ))

    def test_public_event_fixed_source_counter_preserves_subscription_and_incarnation(self):
        from test_bound_effect_programs import record
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        cases = (
            'Whenever another creature you control leaves the battlefield, put a +1/+1 counter on this creature.',
            'Whenever you cycle another card, put a +1/+1 counter on this creature.',
            'Whenever an enchantment you control is put into a graveyard from the battlefield, put an oil counter on this creature.',
            'Whenever one or more cards leave your graveyard, put a +1/+1 counter on this creature.',
        )
        for text in cases:
            with self.subTest(text=text):
                card = record(text, 'Creature — Human Scout')
                binding = fixed_counter_trigger_binding(text, card_name=card.name)
                ir = compile_oracle_card(card, capability_registry=self.capabilities,
                                         capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(binding.event.value, node.event)
                self.assertEqual(binding.event_condition, node.event_condition)
                self.assertEqual('$source.zone_object', node.effects[0]['card'])
                self.assertIn('counter.producer.fixed_public_source_event', node.capability_dependencies)
                program = compile_best_available_card_program(
                    self.db, card, semantic_registry=SemanticRegistry(),
                    capability_registry=self.capabilities, capability_profile='commander_review',
                )
                self.assertTrue(bind_card_program_runtime(
                    program, capability_registry=self.capabilities, profile='commander_review',
                )['strict_capability_ready'])

    def test_main_phase_schedules_bind_phase_step_and_controller_independently(self):
        from test_bound_effect_programs import record
        for schedule,phase in [('your first main phase','precombat_main'),('your precombat main phase','precombat_main'),
                               ('your second main phase','postcombat_main'),('your postcombat main phase','postcombat_main')]:
            text='At the beginning of '+schedule+', draw a card.'
            ir=compile_oracle_card(record(text,'Enchantment'),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0];self.assertEqual('step.begin',node.event)
            clauses=node.event_condition['all']
            self.assertIn({'field':'phase','op':'eq','value':phase},clauses)
            self.assertIn({'field':'step','op':'eq','value':'main'},clauses)
            self.assertIn({'field':'player','op':'eq','value':'$source.controller'},clauses)

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def compile(self, text: str, *, type_line: str = "Artifact"):
        return compile_oracle_card(
            minimal_card_record(
                oracle_id="00000000-0000-4000-8000-000000000001",
                name="Compiler Fixture",
                mana_cost="{2}",
                mana_value=2.0,
                type_line=type_line,
                oracle_text=text,
                power="2" if "Creature" in type_line else None,
                toughness="2" if "Creature" in type_line else None,
                released_at="2026-08-30",
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_tap_state_event_bindings_preserve_actual_transition_kind(self):
        # CR 603.2e distinguishes becoming tapped/untapped from entering in
        # that state. These bindings consume only the canonical transition.
        cases = (
            ("Whenever this creature becomes tapped, draw a card.", "permanent.tap"),
            ("Inspired — Whenever this creature becomes untapped, draw a card.", "permanent.untap"),
            ("Whenever a creature you control becomes tapped, draw a card.", "permanent.tap"),
            ("Whenever enchanted creature becomes untapped, draw a card.", "permanent.untap"),
        )
        for text, event in cases:
            with self.subTest(text=text):
                material = text.removeprefix("Inspired — ")
                binding = fixed_counter_trigger_binding(material, card_name="Compiler Fixture")
                self.assertIsNotNone(binding)
                self.assertEqual(event, binding.event.value)
                self.assertEqual("battlefield", binding.active_zone)

    def test_tap_state_owner_noop_undo_cost_and_sealed_source_order(self):
        first = CardInstance("z-first", "P1", "fixture:first", "Generic Permanent", "A", "A", "battlefield")
        second = CardInstance("a-second", "P2", "fixture:second", "Generic Observer", "B", "B", "battlefield")
        events = []
        host = SimpleNamespace(
            state=SimpleNamespace(cards={first.object_id: first, second.object_id: second}, turn_sequence=1,
                                  active_player="A", phase="precombat_main", step="main", tap_state_event_version=1, delayed_triggers=[], control_history_version=None),
            _effective_card_data=lambda card: {"type_line": "Creature — Goblin", "colors": [], "keywords": []},
            _type_parts=lambda line: ({"creature"}, {"goblin"}, set()),
            _semantic_event_sources=lambda: [first, second],
            _semantic_pause_annotation=lambda: None,
            _dispatch_semantic_event=lambda event, context, **kwargs: events.append((event, context, kwargs)),
            _log=lambda *args, **kwargs: None,
        )
        set_permanent_tapped(host, first.ref, actor="A", tapped=True, reason="effect")
        self.assertEqual("permanent.tap", events[0][0])
        self.assertEqual([second.object_id, first.object_id], [card.object_id for card in events[0][2]["sources"]])
        self.assertEqual(first.logical_object_id, events[0][1]["card_object_identity"])
        self.assertEqual(["goblin"], events[0][1]["subtypes"])
        set_permanent_tapped(host, first.ref, actor="A", tapped=True, reason="noop")
        self.assertEqual(1, len(events))
        set_permanent_tapped(host, first.ref, actor="A", tapped=False, reason="undo", revert=True)
        self.assertEqual(1, len(events))
        first.tapped = True
        set_permanent_tapped(host, first.ref, actor="A", tapped=False, reason="untap cost", untap_cost=True)
        self.assertEqual(["permanent.tap", "permanent.untap"], [event[0] for event in events])
        host.state.tap_state_event_version = None
        set_permanent_tapped(host, first.ref, actor="A", tapped=True, reason="historical owner mode")
        self.assertEqual(2, len(events))

    def test_tap_state_parser_exclusions_and_mutant_are_fail_closed(self):
        for text in (
            "Whenever this creature becomes tapped for the first time each turn, draw a card.",
            "Whenever this creature becomes tapped, draw a card. This ability triggers only once during your turn.",
            "Whenever a creature with power 2 or less becomes tapped, draw a card.",
        ):
            with self.subTest(text=text):
                self.assertTrue(self.compile(text, type_line="Creature — Test").material_residuals)
        with patch("quorune.compiler.tap_state_event_bindings.tap_state_event_binding_spec", return_value=None):
            self.assertIsNone(fixed_counter_trigger_binding("Whenever this creature becomes tapped, draw a card.", card_name="Compiler Fixture"))

    def test_tap_state_group_observes_complete_commit_and_vigilance(self):
        cards = [CardInstance(str(index), f"P{index}", "fixture", "Generic Creature", "A", "A", "battlefield") for index in range(2)]
        observations = []
        host = SimpleNamespace(
            state=SimpleNamespace(cards={card.object_id: card for card in cards}, turn_sequence=1,
                                  active_player="A", phase="combat", step="declare_attackers", tap_state_event_version=1, delayed_triggers=[], control_history_version=None),
            _effective_card_data=lambda card: {"type_line": "Creature", "keywords": ["Vigilance"] if card is cards[1] else []},
            _type_parts=lambda line: ({"creature"}, set(), set()),
            _semantic_event_sources=lambda: cards,
            _semantic_pause_annotation=lambda: None,
            _dispatch_semantic_event=lambda event, context, **kwargs: observations.append((event, context, tuple(card.tapped for card in cards))),
            _log=lambda *args, **kwargs: None,
        )
        self.assertEqual([cards[0].ref], tap_declared_attackers(host, cards))
        self.assertEqual((True, False), observations[0][2])
        self.assertTrue(observations[0][1]["declared_attacker"])
        observations.clear()
        for card in cards:
            card.tapped = True
        dispatch_tapped_cost_group(host, reversed(cards), reason="group cost")
        self.assertEqual(2, len(observations))
        self.assertTrue(all(row[2] == (True, True) and not row[1]["declared_attacker"] for row in observations))

    def test_event_controller_result_shapes_reject_unbound_and_targeted_forms(self):
        effect = {"op": "mill", "player": "$context.controller", "count": 1}
        arguments = {"target_schema": None, "mechanic_ids": ("tap-state-event-player-result", "mill")}
        self.assertEqual(("zone.mill.fixed", "trigger.event.normalized_public_action"), tap_state_event_player_node_capabilities(effects=(effect,), **arguments))
        for mutant in ({**effect, "count": True}, {**effect, "player": "$context.owner"}, {**effect, "unknown": 1}):
            self.assertEqual((), tap_state_event_player_node_capabilities(effects=(mutant,), **arguments))
        self.assertEqual((), tap_state_event_player_node_capabilities(effects=(effect,), target_schema={"count": 1}, mechanic_ids=arguments["mechanic_ids"]))

    def test_tap_state_whole_card_contract_preserves_nontargeted_controller(self):
        text = "Whenever a permanent becomes untapped, its controller mills a card."
        ir = self.compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertIsNone(node.target_schema)
        self.assertEqual({'kind':'occurrence_controller_information','schema_version':1}, node.effects[0]["player"])
        self.assertIn("zone.mill.fixed", node.capability_dependencies)
        self.assertIn('resolution.target_controller_information',node.capability_dependencies)
        self.assertNotIn('cr-115-targets',node.mechanics)

    def test_tap_state_target_body_is_accepted_by_corpus_assurance(self):
        text = "Whenever this creature becomes tapped, another target creature you control gets +2/+2 until end of turn."
        ir = self.compile(text, type_line="Creature — Test")
        record = CardRecord(
            oracle_id=ir.oracle_id, name="Compiler Fixture", mana_cost="{2}", mana_value=2,
            type_line="Creature — Test", oracle_text=text, power="2", toughness="2",
            loyalty=None, defense=None, colors=(), color_identity=(), keywords=(),
            produced_mana=(), layout="normal", released_at="2026-01-01",
            legalities={"commander": "legal"}, faces=(), raw={},
        )
        TargetEffectCorpusCollector().observe(record, ir)

    def test_direct_player_attack_target_body_is_accepted_by_corpus_assurance(self):
        from quorune.compiler.target_effect_corpus_assurance import TargetEffectAssuranceError
        from test_qualified_zone_event_queries import query_record

        capabilities = load_default_capability_registry()
        body = "target attacking creature gets -2/-0 until end of turn."
        for prefix in (
            "Whenever you attack a player, ",
            "Whenever you attack the player who has the initiative, ",
            "Whenever a player attacks you, ",
            "Whenever an opponent attacks you with two or more creatures, ",
        ):
            with self.subTest(prefix=prefix):
                record = replace(query_record(prefix + body), type_line="Creature — Scout")
                ir = compile_oracle_card(record, capability_registry=capabilities, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertIn(node.template_id, FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS)
                self.assertEqual("combat.player_attacked", node.event)
                TargetEffectCorpusCollector().observe(record, ir)

        mutants = (
            {"event": "creature.attacks"},
            {"event_condition": None},
            {"active_zone": "graveyard"},
            {"cost": {"mana": "{1}"}},
            {"template_id": "fixed-typed-effect-controller-spell-cast-trigger-v1"},
            {"event": "spell.cast", "template_id": "fixed-typed-effect-controller-spell-cast-trigger-v1"},
            {"mechanics": tuple(value for value in node.mechanics if value != "fixed-typed-event-effect-trigger")},
            {"capability_dependencies": tuple(value for value in node.capability_dependencies
                if value != "trigger.event.direct_player_attack")},
            {"capability_dependencies": tuple(value for value in node.capability_dependencies
                if value != "trigger.placement.apnap")},
            {"effects": ({**node.effects[0], "power": -3},)},
            {"target_schema": {**node.target_schema, "count": 2}},
        )
        for changes in mutants:
            with self.subTest(changes=changes):
                altered = replace(ir, faces=(replace(ir.faces[0], nodes=(replace(node, **changes),)),))
                with self.assertRaises(TargetEffectAssuranceError):
                    TargetEffectCorpusCollector().observe(record, altered)

        sibling = "Whenever a player attacks, if they aren't attacking you, that player chooses an attacking creature. It gets +2/+0 until end of turn."
        record = replace(query_record("Whenever a player attacks you, " + body + "\n" + sibling),
            type_line="Creature — Scout")
        partial = compile_oracle_card(record, capability_registry=capabilities, capability_profile="commander_review")
        self.assertEqual("partial", partial.status)
        self.assertTrue(any(residual.text == sibling for residual in partial.material_residuals))
        TargetEffectCorpusCollector().observe(record, partial)

    def test_tap_state_version_codec_and_record_provenance_are_explicit(self):
        from quorune.record_state_provenance import format_state_versions, validate_state_versions
        state = GameState(
            game_id="generic-version-witness", config=GameConfig(), players={}, cards={},
            deck_names={}, commander_oracle_ids={}, turn_order=[], current_turn=None,
            last_normal_turn_player=None,
        )
        legacy = state.to_dict()
        self.assertNotIn("tap_state_event_version", legacy)
        self.assertIsNone(GameState.from_dict(legacy).tap_state_event_version)
        state.tap_state_event_version = 1
        current = state.to_dict()
        self.assertEqual(1, GameState.from_dict(current).tap_state_event_version)
        manifest = {"format": format_state_versions(state)}
        validate_state_versions(manifest, state)
        manifest["format"]["tap_state_event_version"] = 0
        with self.assertRaisesRegex(ValueError, "Tap-state event provenance"):
            validate_state_versions(manifest, state)
        for malformed in (True, 0, 2, "1"):
            with self.subTest(malformed=malformed):
                state.tap_state_event_version = malformed
                with self.assertRaisesRegex(ValueError, "tap-state occurrence version"):
                    state.to_dict()

    def test_tap_state_prior_runtime_manifest_is_explicitly_incompatible(self):
        from quorune.record_trust import _validate_runtime_trust_provenance, runtime_trust_provenance
        current = runtime_trust_provenance()
        previous = {**current, "capability_registry_fingerprint": "prior-runtime-content-identity"}
        with self.assertRaisesRegex(ValueError, "Runtime trust provenance mismatch"):
            _validate_runtime_trust_provenance(previous, context="record manifest")
        _validate_runtime_trust_provenance(current, context="record manifest")

    def test_fixed_typed_event_effect_triggers_compile_closed_bodies(self):
        cases = (
            (
                "At the beginning of your upkeep, draw a card.",
                "Artifact",
                "step.begin",
                "draw",
                "fixed-typed-effect-step-trigger-v1",
            ),
            (
                "Landfall — Whenever a land you control enters, create a "
                "1/1 white Human creature token.",
                "Creature — Elemental",
                "land.enter",
                "create_token",
                "fixed-typed-effect-controlled-land-entry-trigger-v1",
            ),
            (
                "Whenever you cast a noncreature spell, surveil 1.",
                "Creature — Human Wizard",
                "spell.cast",
                "surveil",
                "fixed-typed-effect-controller-spell-cast-trigger-v1",
            ),
            (
                "Whenever you gain life, each opponent loses 1 life.",
                "Creature — Avatar",
                "life.gained",
                "lose_life_each_opponent",
                "fixed-typed-effect-controller-life-gain-trigger-v1",
            ),
            (
                "Whenever you draw a card, this creature deals 1 damage "
                "to any target.",
                "Creature — Wizard",
                "card.drawn",
                "damage",
                "fixed-typed-effect-controller-card-draw-trigger-v1",
            ),
            (
                "Whenever you draw your second card each turn, scry 1.",
                "Creature — Faerie",
                "card.second_draw",
                "scry",
                "fixed-typed-effect-controller-second-draw-trigger-v1",
            ),
            (
                "Whenever another creature you control enters, you gain "
                "1 life.",
                "Enchantment",
                "creature.enter",
                "life",
                "fixed-typed-effect-creature-entry-trigger-v1",
            ),
            (
                "Whenever another Vampire you control enters, target "
                "creature gets +1/+1 until end of turn.",
                "Creature — Vampire Knight",
                "permanent.enter",
                "modify_stats_until_end_of_turn",
                "fixed-typed-effect-subtype-entry-trigger-v1",
            ),
            (
                "Whenever a creature dies, draw a card.",
                "Artifact",
                "creature.dies",
                "draw",
                "fixed-typed-effect-creature-death-trigger-v1",
            ),
        )
        for text, type_line, event, operation, template_id in cases:
            with self.subTest(text=text):
                record = replace(
                    self.db.lookup("Scheduled Counter Trigger Fixture"),
                    name="Compiler Fixture",
                    oracle_text=text,
                    type_line=type_line,
                    keywords=(),
                    faces=(),
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                TargetEffectCorpusCollector().observe(record, ir)
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertEqual(event, node.event)
                self.assertIn(operation, {
                    str(effect.get("op") or "")
                    for effect in node.effects
                })
                self.assertIn(
                    FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
                    node.mechanics,
                )
                self.assertIn(
                    "trigger.effect.fixed_event",
                    node.capability_dependencies,
                )
                self.assertIn(
                    "trigger.placement.apnap",
                    node.capability_closure,
                )
                programs = [
                    program
                    for program in generated_programs(
                        self.db,
                        record,
                        trust_level="trusted",
                        capability_registry=self.capabilities,
                        capability_profile="commander_review",
                    )
                    if program.provenance.get("template_id") == template_id
                ]
                self.assertEqual(1, len(programs))
                self.assertTrue(programs[0].capability_closure["trusted"])

        counter = self.compile(
            "At the beginning of your upkeep, put a charge counter on "
            "this artifact."
        )
        counter_node = next(
            value
            for value in counter.faces[0].nodes
            if value.template_id == "fixed-counter-step-trigger-v1"
        )
        self.assertIn(
            FIXED_COUNTER_EVENT_TRIGGER_MECHANIC,
            counter_node.mechanics,
        )
        self.assertNotIn(
            FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
            counter_node.mechanics,
        )

    def test_trigger_ability_words_reuse_existing_typed_owners(self):
        cases = (
            (
                "Keen Senses — When this creature enters, draw a card.",
                "Creature — Bear",
                "permanent.enter.self",
                "draw-controller-v1",
            ),
            (
                "Combat Inspiration — At the beginning of combat on your "
                "turn, target creature you control gets +1/+0 until end of "
                "turn.",
                "Creature — Human Bard",
                "step.begin",
                "fixed-typed-effect-step-trigger-v1",
            ),
            (
                "Flurry of Blows — Whenever you cast your second spell each "
                "turn, put a +1/+1 counter on this creature.",
                "Creature — Human Monk",
                "spell.cast",
                "fixed-counter-spell-cast-trigger-v1",
            ),
            (
                "Constellation — Whenever an enchantment you control enters, "
                "tap target creature an opponent controls.",
                "Creature — Unicorn",
                "permanent.enter",
                "fixed-typed-effect-constellation-entry-trigger-v1",
            ),
        )
        for text, type_line, event, template_id in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertTrue(node.exact)
                self.assertEqual("triggered_ability", node.kind)
                self.assertEqual(event, node.event)
                self.assertEqual(template_id, node.template_id)
                self.assertEqual(text, node.text)
                self.assertEqual(text, text[node.span.start : node.span.end])

    def test_trigger_ability_word_boundary_fails_closed(self):
        chosen = self.compile("Heroic — Whenever you cast a spell of the chosen color, draw a card.")
        self.assertEqual("exact", chosen.status)
        self.assertIn("trigger.event.spell_cast_chosen_color", chosen.faces[0].nodes[0].capability_dependencies)
        text = "Keen Senses — When this creature enters, draw a card."
        self.assertEqual("exact", self.compile(text).status)
        with patch(
            "quorune.oracle_ir.trigger_ability_word_material_line",
            side_effect=lambda value: value,
        ):
            self.assertNotEqual("exact", self.compile(text).status)

        exclusions = (
            "Threshold — As long as seven cards are in your graveyard, this "
            "creature gets +1/+1.",
            "Heroic — Whenever you cast a spell of a color chosen by an opponent, draw a "
            "card.",
            "I — Draw a card.",
        )
        for excluded in exclusions:
            with self.subTest(text=excluded):
                self.assertNotEqual(
                    "exact",
                    self.compile(
                        excluded,
                        type_line="Creature — Wizard",
                    ).status,
                )

    def test_closed_cast_and_source_attack_bindings_compile_exactly(self):
        cases = (
            (
                "Whenever you cast an artifact spell, draw a card.",
                "Artifact",
                "spell.cast",
                "fixed-typed-effect-spell-cast-trigger-v1",
                {
                    "all": [
                        {
                            "field": "controller",
                            "op": "eq",
                            "value": "$source.controller",
                        },
                        {
                            "field": "types",
                            "op": "contains_any",
                            "value": ["artifact"],
                        },
                    ]
                },
                "trigger.event.normalized_spell_cast",
            ),
            (
                "Whenever an opponent casts a spell, you gain 1 life.",
                "Artifact",
                "spell.cast",
                "fixed-typed-effect-spell-cast-trigger-v1",
                {
                    "field": "controller",
                    "op": "ne",
                    "value": "$source.controller",
                },
                "trigger.event.normalized_spell_cast",
            ),
            (
                "Whenever a player casts a spell, you gain 1 life.",
                "Artifact",
                "spell.cast",
                "fixed-typed-effect-spell-cast-trigger-v1",
                None,
                "trigger.event.normalized_spell_cast",
            ),
            (
                "Whenever this creature attacks, you gain 1 life.",
                "Creature — Soldier",
                "creature.attacks",
                "fixed-typed-effect-source-attacks-trigger-v1",
                {
                    "field": "card",
                    "op": "eq",
                    "value": "$source.ref",
                },
                "trigger.event.normalized_self_attack",
            ),
        )
        for (
            text,
            type_line,
            event,
            template_id,
            condition,
            event_capability,
        ) in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(text)
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(event, binding.event.value)
                self.assertEqual(condition, binding.event_condition)
                self.assertEqual(
                    template_id.replace(
                        "fixed-typed-effect-",
                        "fixed-counter-",
                    ),
                    binding.template_id,
                )
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertEqual(condition, node.event_condition)
                self.assertIn(event_capability, node.capability_dependencies)
                self.assertIn(
                    "trigger.effect.fixed_event",
                    node.capability_dependencies,
                )

        counter = self.compile(
            "Whenever this creature attacks, put a +1/+1 counter on "
            "this creature.",
            type_line="Creature — Soldier",
        )
        counter_node = next(
            value
            for value in counter.faces[0].nodes
            if value.template_id == "fixed-counter-source-attacks-trigger-v1"
        )
        self.assertEqual("exact", counter.status)
        self.assertIn(
            "trigger.event.normalized_self_attack",
            counter_node.capability_dependencies,
        )
        self.assertIn(
            "counter.producer.fixed_event_trigger",
            counter_node.capability_dependencies,
        )

        optional = self.compile(
            "Whenever an opponent casts an artifact spell, you may put a "
            "charge counter on this artifact."
        )
        optional_node = next(
            value
            for value in optional.faces[0].nodes
            if value.template_id
            == "fixed-counter-spell-cast-trigger-optional-v1"
        )
        self.assertEqual("exact", optional.status)
        self.assertIn(
            "counter.producer.optional_fixed_event_trigger",
            optional_node.capability_dependencies,
        )

        with self.assertRaises(ValueError):
            FixedSpellCastSubject(
                controller="source_controller",
                quality=FixedSpellCastQuality.ANY,
            )
        with self.assertRaises(ValueError):
            FixedSpellCastSubject(
                controller=FixedSpellCastController.SOURCE,
                quality="artifact",
            )

    def test_static_spell_cast_characteristic_bindings_compile_exactly(self):
        cases = (
            (
                "Whenever you cast a white spell, draw a card.",
                {
                    "all": [
                        {
                            "field": "controller",
                            "op": "eq",
                            "value": "$source.controller",
                        },
                        {
                            "field": "colors",
                            "op": "contains_any",
                            "value": ["W"],
                        },
                    ]
                },
            ),
            (
                "Whenever an opponent casts a colorless spell, you gain 1 life.",
                {
                    "all": [
                        {
                            "field": "controller",
                            "op": "ne",
                            "value": "$source.controller",
                        },
                        {"field": "colors", "op": "falsy", "value": True},
                    ]
                },
            ),
            (
                "Whenever a player casts a multicolored spell, scry 1.",
                {"field": "colors", "op": "count_gte", "value": 2},
            ),
            (
                "Whenever you cast a legendary or Spirit spell, draw a card.",
                {
                    "all": [
                        {
                            "field": "controller",
                            "op": "eq",
                            "value": "$source.controller",
                        },
                        {
                            "any": [
                                {
                                    "field": "subtypes",
                                    "op": "contains_any",
                                    "value": ["spirit"],
                                },
                                {
                                    "field": "supertypes",
                                    "op": "contains_any",
                                    "value": ["legendary"],
                                },
                            ]
                        },
                    ]
                },
            ),
            (
                "Whenever you cast a Spirit or Arcane spell, surveil 1.",
                {
                    "all": [
                        {
                            "field": "controller",
                            "op": "eq",
                            "value": "$source.controller",
                        },
                        {
                            "any": [
                                {
                                    "field": "subtypes",
                                    "op": "contains_any",
                                    "value": ["arcane"],
                                },
                                {
                                    "field": "subtypes",
                                    "op": "contains_any",
                                    "value": ["spirit"],
                                },
                            ]
                        },
                    ]
                },
            ),
        )
        for text, condition in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(text)
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(condition, binding.event_condition)
                self.assertIn(
                    FIXED_SPELL_CAST_CHARACTERISTIC_MECHANIC,
                    binding.event_mechanics,
                )
                ir = self.compile(text)
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id
                    == "fixed-typed-effect-spell-cast-characteristic-trigger-v1"
                )
                self.assertEqual(condition, node.event_condition)
                self.assertIn(
                    "trigger.event.normalized_spell_cast",
                    node.capability_dependencies,
                )
                self.assertIn(
                    "trigger.effect.fixed_event",
                    node.capability_dependencies,
                )

        counter = self.compile(
            "Whenever you cast a blue spell, put a +1/+1 counter on "
            "this creature.",
            type_line="Creature — Wizard",
        )
        counter_node = next(
            value
            for value in counter.faces[0].nodes
            if value.template_id
            == "fixed-counter-spell-cast-characteristic-trigger-v1"
        )
        self.assertEqual("exact", counter.status)
        self.assertIn(
            "counter.producer.fixed_event_trigger",
            counter_node.capability_dependencies,
        )
        self.assertIn(
            "trigger.event.normalized_spell_cast",
            counter_node.capability_dependencies,
        )

        query = FixedSpellCastCharacteristicQuery(
            (
                FixedSpellCastCharacteristicTerm(
                    FixedSpellCastCharacteristicKind.SUBTYPE,
                    "Spirit",
                ),
            )
        )
        self.assertEqual("subtypes-spirit", query.terms_any[0].variant)
        with self.assertRaises(ValueError):
            FixedSpellCastCharacteristicQuery(())
        with self.assertRaises(ValueError):
            FixedSpellCastCharacteristicTerm(
                FixedSpellCastCharacteristicKind.COLORLESS,
                "colorless",
            )

    def test_typed_spell_cast_fact_predicates_compile_exactly(self):
        cases = (
            (
                "When you cast this spell, draw a card.",
                "Creature — Eldrazi",
                "stack",
                {"field": "card", "op": "eq", "value": "$source.ref"},
            ),
            (
                "Whenever you cast your second spell each turn, draw a card.",
                "Artifact",
                "battlefield",
                {
                    "field": "caster_spell_number",
                    "op": "eq",
                    "value": 2,
                },
            ),
            (
                "Whenever you cast a creature spell with mana value 5 or "
                "greater, draw a card.",
                "Artifact",
                "battlefield",
                {"field": "mana_value", "op": "gte", "value": 5},
            ),
            (
                "Whenever you cast a spell from anywhere other than your "
                "hand, draw a card.",
                "Artifact",
                "battlefield",
                {"field": "from", "op": "ne", "value": "hand"},
            ),
            (
                "Whenever you cast your first spell during each opponent's "
                "turn, draw a card.",
                "Artifact",
                "battlefield",
                {
                    "field": "active_player",
                    "op": "ne",
                    "value": "$source.controller",
                },
            ),
            (
                "Whenever you cast a kicked spell, draw a card.",
                "Artifact",
                "battlefield",
                {"field": "kicked", "op": "truthy", "value": True},
            ),
            (
                "Whenever you cast a spell with {X} in its mana cost, "
                "draw a card.",
                "Artifact",
                "battlefield",
                {"field": "has_x_cost", "op": "truthy", "value": True},
            ),
            (
                "Whenever you cast a spell you don't own, draw a card.",
                "Artifact",
                "battlefield",
                {
                    "field": "owner",
                    "op": "ne",
                    "value": "$source.controller",
                },
            ),
            (
                "Whenever you cast a green permanent spell, draw a card.",
                "Artifact",
                "battlefield",
                {
                    "field": "colors",
                    "op": "contains_any",
                    "value": ["G"],
                },
            ),
            (
                "Whenever you cast a creature spell that has an Adventure, "
                "draw a card.",
                "Artifact",
                "battlefield",
                {
                    "field": "has_adventure",
                    "op": "truthy",
                    "value": True,
                },
            ),
        )
        for text, type_line, active_zone, leaf in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(text)
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(active_zone, binding.active_zone)
                self.assertIn(
                    FIXED_SPELL_CAST_CHARACTERISTIC_MECHANIC,
                    binding.event_mechanics,
                )
                serialized = json.dumps(binding.event_condition, sort_keys=True)
                self.assertIn(json.dumps(leaf, sort_keys=True), serialized)
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.event == "spell.cast"
                )
                self.assertEqual(active_zone, node.active_zone)
                self.assertEqual(binding.event_condition, node.event_condition)

        historic = fixed_counter_trigger_binding(
            "Whenever you cast a historic spell, draw a card."
        )
        self.assertIsNotNone(historic)
        assert historic is not None
        historic_condition = json.dumps(
            historic.event_condition,
            sort_keys=True,
        )
        for value in ("artifact", "legendary", "saga"):
            self.assertIn(value, historic_condition)

    def test_dynamic_spell_cast_characteristic_variants_remain_material(self):
        chosen = self.compile("Whenever you cast a spell of the chosen color, draw a card.")
        self.assertEqual("exact", chosen.status)
        self.assertIn({'field':'source_annotation.chosen_color','op':'in','value':'$context.colors'},
                      chosen.faces[0].nodes[0].event_condition['all'])
        joined = self.compile("Whenever you play a land or cast a spell, draw a card.")
        self.assertEqual("exact", joined.status)
        self.assertEqual(
            {"land.played", "spell.cast"},
            {row["event"] for row in joined.faces[0].nodes[0].event_condition["event_subscriptions"]},
        )
        variants = (
            "Whenever you cast a spell with mana value 3, draw a card.",
            "Whenever you cast a spell that targets only a creature, draw a card.",
            "Whenever you cast or copy a Spirit spell, draw a card.",
            "Whenever you cast a Spirit spell, if a chosen player controls "
            "an artifact, draw a card.",
            "Whenever you cast a spell of a color chosen by an opponent, draw a card.",
            "Whenever you cast a spell with mana value greater than the "
            "number of counters on this artifact, draw a card.",
            "Whenever you put a land onto the battlefield or cast a spell, draw a card.",
        )
        for text in variants:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.faces[0].residuals)

    def test_public_state_intervening_if_contract_matrix(self):
        cases = (
            (
                "At the beginning of your upkeep, if you control an artifact, "
                "draw a card.",
                "Creature — Advisor",
                "step.begin",
                "query_count_at_least",
            ),
            (
                "When this creature enters, if you gained life this turn, "
                "draw a card.",
                "Creature — Wizard",
                "permanent.enter.self",
                "public_fact_at_least",
            ),
            (
                "Whenever this creature attacks, if there are four or more "
                "card types among cards in your graveyard, this creature gets "
                "+2/+2 until end of turn.",
                "Creature — Horror",
                "creature.attacks",
                "public_fact_at_least",
            ),
            (
                "At the beginning of each end step, if you're the monarch, "
                "create a 1/1 white Human creature token.",
                "Enchantment",
                "step.begin",
                "controller_is_monarch",
            ),
        )

        def fields(condition: Mapping | None) -> set[str]:
            if not isinstance(condition, Mapping):
                return set()
            result = (
                {str(condition["field"])}
                if isinstance(condition.get("field"), str)
                else set()
            )
            for key in ("all", "any"):
                for child in condition.get(key, ()):
                    result.update(
                        fields(child if isinstance(child, Mapping) else None)
                    )
            return result

        for text, type_line, event, condition_kind in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(event, node.event)
                self.assertIn(
                    "fixed_public_state_condition",
                    fields(node.event_condition),
                )
                serialized = json.dumps(node.event_condition, sort_keys=True)
                self.assertIn(condition_kind, serialized)
                self.assertIn("intervening_condition", node.runtime_coverage)
                self.assertIn(
                    "fixed_public_state_intervening_condition",
                    node.runtime_coverage,
                )
                self.assertIn(
                    CURRENT_ABILITY_FRAGMENT_COVERAGE,
                    node.runtime_coverage,
                )
                self.assertIn(
                    "trigger.condition.fixed_public_state",
                    node.capability_dependencies,
                )

        excluded = (
            "At the beginning of your upkeep, if a chosen player controls an "
            "artifact, draw a card.",
            "At the beginning of your upkeep, if you control an artifact or "
            "enchantment and have seven cards in hand, draw a card.",
            "At the beginning of your upkeep, if you control an artifact, "
            "draw a card. Otherwise, discard a card.",
        )
        for text in excluded:
            with self.subTest(excluded=text):
                self.assertNotEqual("exact", self.compile(text).status)

    def test_intervening_public_facts_preserve_numeric_and_subtype_meaning(self):
        cases = (
            (
                "At the beginning of your upkeep, if two or more nonland "
                "permanents entered the battlefield under your control this "
                "turn, draw a card.",
                "controller_nonland_permanents_entered_this_turn",
                2,
                None,
            ),
            (
                "At the beginning of your upkeep, if two or more creatures "
                "died under your control this turn, draw a card.",
                "controller_creatures_died_this_turn",
                2,
                None,
            ),
            (
                "At the beginning of your upkeep, if you attacked with two "
                "or more Goblins this turn, draw a card.",
                "controller_attacked_with_subtype_this_turn",
                2,
                "goblin",
            ),
            (
                "At the beginning of your upkeep, if you attacked with two "
                "or more Elves this turn, draw a card.",
                "controller_attacked_with_subtype_this_turn",
                2,
                "elf",
            ),
            (
                "At the beginning of your upkeep, if you attacked with two "
                "or more Samurai this turn, draw a card.",
                "controller_attacked_with_subtype_this_turn",
                2,
                "samurai",
            ),
        )

        def public_condition(value: Mapping) -> Mapping:
            if value.get("field") == "fixed_public_state_condition":
                condition = value.get("condition")
                if isinstance(condition, Mapping):
                    return condition
            for key in ("all", "any"):
                for child in value.get(key, ()):
                    if isinstance(child, Mapping):
                        found = public_condition(child)
                        if found:
                            return found
            return {}

        for text, fact, amount, parameter in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Advisor")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                condition = public_condition(ir.faces[0].nodes[0].event_condition)
                self.assertEqual("public_fact_at_least", condition["kind"])
                self.assertEqual(4, condition["schema_version"])
                self.assertEqual(amount, condition["amount"])
                self.assertEqual(fact, condition["fact"])
                self.assertEqual(parameter, condition["fact_parameter"])

        malformed = self.compile(
            "At the beginning of your upkeep, if you attacked with two or "
            "more Shinythings this turn, draw a card.",
            type_line="Creature — Advisor",
        )
        self.assertNotEqual("exact", malformed.status)
        self.assertTrue(malformed.material_residuals)

    def test_fixed_typed_event_effect_trigger_variants_remain_material(self):
        cases = (
            "Whenever an opponent casts or copies a spell, draw a card.",
            "Whenever this creature is attacking alone, draw a card.",
            "When you do, draw a card.",
            "At the beginning of your upkeep, choose one —",
        )
        for text in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(
                    any(
                        node.template_id in FIXED_TYPED_EVENT_TEMPLATE_IDS
                        for node in ir.faces[0].nodes
                    )
                )
                self.assertTrue(ir.faces[0].residuals)

    def test_public_state_intervening_if_dependency_and_parser_fail_closed(self):
        text = (
            "At the beginning of your upkeep, if you control an artifact, "
            "draw a card."
        )
        registry = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in registry["capabilities"]
            if row["id"] == "trigger.condition.fixed_public_state"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["focused intervening-condition mutation"]
        blocked = compile_oracle_card(
            replace(
                self.db.lookup("Scheduled Counter Trigger Fixture"),
                name="Intervening Dependency Fixture",
                oracle_text=text,
                type_line="Creature — Advisor",
                keywords=(),
                faces=(),
            ),
            capability_registry=CapabilityRegistry(registry),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)
        self.assertIn(
            "capability:status:trigger.condition.fixed_public_state:blocked",
            {
                blocker
                for residual in blocked.material_residuals
                for blocker in residual.blockers
            },
        )
        with patch(
            "quorune.compiler.public_trigger_conditions."
            "fixed_public_state_condition",
            return_value=None,
        ):
            mutated = self.compile(text, type_line="Creature — Advisor")
        self.assertNotEqual("exact", mutated.status)
        self.assertTrue(mutated.material_residuals)

    def test_fixed_source_zone_and_damage_bindings_compile_exactly(self):
        source_identity={'field':'source_logical_object_id','op':'eq','value':'$source.logical_object_id'}
        cases = (
            (
                "When this Vehicle enters, draw a card.",
                "Artifact — Vehicle",
                "permanent.enter.self",
                "fixed-typed-effect-source-vehicle-entry-trigger-v1",
                None,
                "trigger.event.normalized_zone_change",
            ),
            (
                "When this Vehicle dies, create a Clue token.",
                "Artifact — Vehicle",
                "creature.dies.self",
                "fixed-typed-effect-source-vehicle-death-trigger-v1",
                None,
                "trigger.event.normalized_zone_change",
            ),
            (
                "When this artifact is put into a graveyard from the "
                "battlefield, draw a card.",
                "Artifact",
                "permanent.graveyard.self",
                "fixed-typed-effect-source-graveyard-trigger-v1",
                None,
                "trigger.event.normalized_zone_change",
            ),
            (
                "Whenever this creature deals combat damage to a player, "
                "draw a card.",
                "Creature — Rogue",
                "damage.dealt.self",
                "fixed-typed-effect-source-combat-damage-player-trigger-v1",
                {
                    "all": [
                        {
                            "field": "target_kind",
                            "op": "eq",
                            "value": "player",
                        },
                        {
                            "field": "combat",
                            "op": "truthy",
                            "value": True,
                        },
                        source_identity,
                    ]
                },
                "trigger.event.normalized_damage",
            ),
            (
                "Whenever this creature deals combat damage to an opponent, "
                "draw a card.",
                "Creature — Rogue",
                "damage.dealt.self",
                "fixed-typed-effect-source-combat-damage-opponent-trigger-v1",
                {
                    "all": [
                        {
                            "field": "target_kind",
                            "op": "eq",
                            "value": "player",
                        },
                        {
                            "field": "combat",
                            "op": "truthy",
                            "value": True,
                        },
                        {
                            "field": "target",
                            "op": "ne",
                            "value": "$source.controller",
                        },
                        source_identity,
                    ]
                },
                "trigger.event.normalized_damage",
            ),
            (
                "Whenever this creature deals damage to an opponent, draw "
                "a card.",
                "Creature — Rogue",
                "damage.dealt.self",
                "fixed-typed-effect-source-damage-opponent-trigger-v1",
                {
                    "all": [
                        {
                            "field": "target_kind",
                            "op": "eq",
                            "value": "player",
                        },
                        {
                            "field": "target",
                            "op": "ne",
                            "value": "$source.controller",
                        },
                        source_identity,
                    ]
                },
                "trigger.event.normalized_damage",
            ),
            (
                "Whenever this creature is dealt damage, you gain 1 life.",
                "Creature — Beast",
                "damage.received",
                "fixed-typed-effect-source-received-damage-trigger-v1",
                {
                    "field": "target",
                    "op": "eq",
                    "value": "$source.ref",
                },
                "trigger.event.normalized_received_damage",
            ),
        )
        for (
            text,
            type_line,
            event,
            template_id,
            condition,
            event_capability,
        ) in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(text)
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(event, binding.event.value)
                self.assertEqual(condition, binding.event_condition)
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertEqual(event, node.event)
                self.assertEqual(condition, node.event_condition)
                self.assertIn(
                    FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
                    node.mechanics,
                )
                self.assertIn(
                    event_capability,
                    node.capability_dependencies,
                )
                self.assertIn(
                    "trigger.effect.fixed_event",
                    node.capability_dependencies,
                )

    def test_fixed_source_event_near_misses_remain_material(self):
        creature = self.compile("Whenever this creature deals damage to a creature, draw a card.",
                                type_line="Creature — Fixture")
        self.assertEqual("exact", creature.status)
        node = creature.faces[0].nodes[0]
        self.assertEqual("damage.dealt", node.event)
        self.assertIn("trigger.event.damage_permanent_recipient", node.capability_dependencies)
        self.assertIn({'field':'source_logical_object_id','op':'eq','value':'$source.logical_object_id'},
                      node.event_condition['all'][0]['all'])
        self.assertIn({'field':'target_kind','op':'eq','value':'permanent'},node.event_condition['all'])
        supported = self.compile(
            "Whenever this creature deals damage, draw a card.",
            type_line="Creature — Fixture",
        )
        self.assertEqual("exact", supported.status)
        self.assertFalse(supported.material_residuals)
        node = supported.faces[0].nodes[0]
        self.assertEqual("damage.dealt.self", node.event)
        vehicle_ltb = self.compile(
            "When this Vehicle leaves the battlefield, draw a card.",
            type_line="Creature — Fixture",
        )
        self.assertEqual("exact", vehicle_ltb.status)
        self.assertFalse(vehicle_ltb.material_residuals)
        ltb_node = vehicle_ltb.faces[0].nodes[0]
        self.assertEqual("draw-controller-v1", ltb_node.template_id)
        self.assertEqual("permanent.leave.self", ltb_node.event)
        self.assertEqual(
            ({"op": "draw", "player": "$controller", "count": 1, "private": True},),
            ltb_node.effects,
        )
        cases = (
            "When this Vehicle enters, if a chosen player controls an "
            "artifact, draw a card.",
            "When this creature is put into a graveyard from the battlefield, "
            "draw a card.",
            "Whenever this creature deals damage to an attacking creature, draw a card.",
            "Whenever this creature deals damage, draw a card for each counter on it.",
            "Whenever equipped creature deals combat damage to two opponents, draw "
            "a card.",
            "Whenever one or more creatures deal combat damage to a player, "
            "draw a card.",
        )
        for text in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Fixture")
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(
                    any(
                        node.template_id in FIXED_TYPED_EVENT_TEMPLATE_IDS
                        for node in ir.faces[0].nodes
                    )
                )
                self.assertTrue(ir.material_residuals)

    def test_fixed_source_event_capabilities_fail_closed(self):
        cases = (
            (
                "When this Vehicle enters, draw a card.",
                "Artifact — Vehicle",
                "trigger.event.normalized_zone_change",
                "fixed-typed-effect-source-vehicle-entry-trigger-v1",
            ),
            (
                "Whenever this creature deals combat damage to a player, "
                "draw a card.",
                "Creature — Rogue",
                "trigger.event.normalized_damage",
                "fixed-typed-effect-source-combat-damage-player-trigger-v1",
            ),
        )
        for text, type_line, capability_id, template_id in cases:
            with self.subTest(capability=capability_id):
                registry = read_capability_registry_document(REGISTRY_PATH)
                dependency = next(
                    row
                    for row in registry["capabilities"]
                    if row["id"] == capability_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused source-event mutation"]
                record = replace(
                    self.db.lookup("Scheduled Counter Trigger Fixture"),
                    name="Compiler Fixture",
                    oracle_text=text,
                    type_line=type_line,
                    keywords=(),
                    faces=(),
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=CapabilityRegistry(registry),
                    capability_profile="commander_review",
                )
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertFalse(node.exact)
                self.assertTrue(node.residual_ids)
                self.assertNotEqual("exact", ir.status)

    def test_fixed_typed_event_effect_trigger_dependency_and_compiler_mutation_fail_closed(
        self,
    ):
        text = "At the beginning of your upkeep, draw a card."
        registry = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in registry["capabilities"]
            if row["id"] == "trigger.effect.fixed_event"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["focused fixed-event mutation"]
        blocked = compile_oracle_card(
            replace(
                self.db.lookup("Scheduled Counter Trigger Fixture"),
                name="Compiler Fixture",
                oracle_text=text,
                keywords=(),
                faces=(),
            ),
            capability_registry=CapabilityRegistry(registry),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)
        self.assertIn(
            "capability:status:trigger.effect.fixed_event:blocked",
            {
                blocker
                for residual in blocked.faces[0].residuals
                for blocker in residual.blockers
            },
        )

        with patch(
            "quorune.compiler.controlled_spell_counter_nodes.fixed_typed_event_effect_trigger_node",
            return_value=None,
        ):
            mutated = self.compile(text)
        self.assertNotEqual("exact", mutated.status)
        self.assertFalse(
            any(
                node.template_id in FIXED_TYPED_EVENT_TEMPLATE_IDS
                for node in mutated.faces[0].nodes
            )
        )

    def test_source_named_artifact_entry_player_counter_trigger_compiles_exactly(
        self,
    ):
        card_name = "Gonti's Aether Heart"
        text = (
            "Whenever Gonti's Aether Heart or another artifact you control "
            "enters, you get {E}{E} (two energy counters)."
        )
        self.assertIsNone(fixed_counter_trigger_binding(text))
        binding = fixed_counter_trigger_binding(text, card_name=card_name)
        self.assertIsNotNone(binding)
        assert binding is not None
        self.assertEqual(FixedCounterTriggerEvent.ARTIFACT_ENTER, binding.event)
        self.assertEqual(
            "artifact:source_controller:including_source:any_object",
            binding.variant,
        )
        self.assertEqual(
            {
                "field": "controller",
                "op": "eq",
                "value": "$source.controller",
            },
            binding.event_condition,
        )
        record = replace(
            self.db.lookup("Scheduled Counter Trigger Fixture"),
            name=card_name,
            oracle_text=text,
            type_line="Legendary Artifact",
            keywords=(),
            faces=(),
        )

        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        node = next(
            value
            for value in ir.faces[0].nodes
            if value.template_id == "fixed-counter-artifact-entry-trigger-v1"
        )

        self.assertEqual("exact", ir.status)
        self.assertEqual(
            (
                {
                    "op": "place_player_counters",
                    "subjects": "controller",
                    "counter": "energy",
                    "amount": 2,
                    "source": "$source",
                },
            ),
            node.effects,
        )
        self.assertTrue(
            {
                "counter.producer.fixed_event_trigger",
                "counter.producer.fixed_player_effect",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
            }.issubset(node.capability_dependencies)
        )
        self.assertIn(
            "counter.placement.quantity_replacement",
            node.capability_closure,
        )
        program = next(
            value
            for value in generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
            if value.provenance.get("template_id")
            == "fixed-counter-artifact-entry-trigger-v1"
        )
        self.assertEqual("trusted", program.trust_level)
        self.assertTrue(program.capability_closure["trusted"])

    def test_single_subtype_entry_counter_triggers_compile_exactly(self):
        cases = (
            (
                "Whenever another Human you control enters, put a +1/+1 "
                "counter on this creature.",
                None,
                "permanent:source_controller:other:any_object:subtype-human",
                {
                    "all": [
                        {
                            "field": "controller",
                            "op": "eq",
                            "value": "$source.controller",
                        },
                        {
                            "field": "subtypes",
                            "op": "contains_any",
                            "value": ["human"],
                        },
                        {
                            "field": "card",
                            "op": "ne",
                            "value": "$source.ref",
                        },
                    ]
                },
                "fixed-counter-subtype-entry-trigger-v1",
            ),
            (
                "Whenever this creature or another Ally you control enters, "
                "you may put a +1/+1 counter on this creature.",
                None,
                "permanent:source_controller:including_source:any_object:subtype-ally",
                {
                    "all": [
                        {
                            "field": "controller",
                            "op": "eq",
                            "value": "$source.controller",
                        },
                        {
                            "any": [
                                {
                                    "field": "card",
                                    "op": "eq",
                                    "value": "$source.ref",
                                },
                                {
                                    "field": "subtypes",
                                    "op": "contains_any",
                                    "value": ["ally"],
                                },
                            ]
                        },
                    ]
                },
                "fixed-counter-subtype-entry-trigger-optional-v1",
            ),
            (
                "Whenever Compiler Fixture or another Elf enters, put a "
                "+1/+1 counter on this creature.",
                "Compiler Fixture",
                "permanent:any:including_source:any_object:subtype-elf",
                {
                    "any": [
                        {
                            "field": "card",
                            "op": "eq",
                            "value": "$source.ref",
                        },
                        {
                            "field": "subtypes",
                            "op": "contains_any",
                            "value": ["elf"],
                        },
                    ]
                },
                "fixed-counter-subtype-entry-trigger-v1",
            ),
        )
        for text, card_name, variant, condition, template_id in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(
                    text,
                    card_name=card_name,
                )
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(
                    FixedCounterTriggerEvent.PERMANENT_ENTER,
                    binding.event,
                )
                self.assertEqual(variant, binding.variant)
                self.assertEqual(condition, binding.event_condition)
                self.assertEqual(
                    template_id.replace("-optional-v1", "-v1"),
                    binding.template_id,
                )

                ir = self.compile(text, type_line="Creature — Soldier")
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertEqual("permanent.enter", node.event)
                self.assertEqual(condition, node.event_condition)
                self.assertIn(
                    "trigger.event.normalized_zone_change",
                    node.capability_dependencies,
                )
                self.assertIn(
                    "counter.placement.quantity_replacement",
                    node.capability_closure,
                )

        with self.assertRaises(ValueError):
            FixedCounterZoneSubject(
                "permanent",
                FixedCounterZoneController.ANY,
                subtype="Time Lord",
            )
        with self.assertRaises(ValueError):
            FixedCounterZoneSubject(
                "permanent",
                FixedCounterZoneController.ANY,
                include_source=True,
            )
        with self.assertRaises(ValueError):
            FixedCounterZoneSubject(
                "permanent",
                FixedCounterZoneController.ANY,
                exclude_source=True,
                subtype="Human",
                include_source=True,
            )

    def test_subtype_entry_counter_trigger_dependencies_fail_closed(self):
        text = (
            "Whenever another Human you control enters, put a +1/+1 "
            "counter on this creature."
        )
        for dependency_id in (
            "counter.producer.fixed_event_trigger",
            "counter.placement.quantity_replacement",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ):
            with self.subTest(dependency=dependency_id):
                registry = read_capability_registry_document(REGISTRY_PATH)
                dependency = next(
                    row
                    for row in registry["capabilities"]
                    if row["id"] == dependency_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused subtype dependency mutation"]
                ir = compile_oracle_card(
                    replace(
                        self.db.lookup("Scheduled Counter Trigger Fixture"),
                        name="Subtype Dependency Fixture",
                        oracle_text=text,
                        type_line="Creature — Soldier",
                        keywords=(),
                        faces=(),
                    ),
                    capability_registry=CapabilityRegistry(registry),
                    capability_profile="commander_review",
                )
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id
                    == "fixed-counter-subtype-entry-trigger-v1"
                )
                self.assertFalse(node.exact)
                self.assertTrue(node.residual_ids)
                self.assertNotEqual("exact", ir.status)

        with patch(
            "quorune.compiler.fixed_counter_trigger_nodes._SUBTYPE_ENTRY_TRIGGER"
        ) as grammar:
            grammar.fullmatch.return_value = None
            mutated = self.compile(text, type_line="Creature — Soldier")
        self.assertFalse(
            any(
                node.template_id
                == "fixed-counter-subtype-entry-trigger-v1"
                for node in mutated.faces[0].nodes
            )
        )
        # The specialized owner must be lost by this mutation; the independently
        # capability-bound qualified-query production remains a legal fallback.
        self.assertEqual("exact", mutated.status)
        self.assertIn("trigger.event.qualified_zone_change", mutated.faces[0].nodes[0].capability_dependencies)

    def test_optional_fixed_counter_event_triggers_compile_exactly(self):
        cases = (
            (
                "At the beginning of your upkeep, you may put two charge counters on this artifact.",
                "Artifact",
                "fixed-counter-step-trigger-optional-v1",
            ),
            (
                "Landfall — Whenever a land you control enters, you may put a +1/+1 counter on this creature.",
                "Creature — Elemental",
                "fixed-counter-controlled-land-entry-trigger-optional-v1",
            ),
            (
                "Whenever you cast a noncreature spell, you may put a charge counter on this artifact.",
                "Artifact",
                "fixed-counter-controller-spell-cast-trigger-optional-v1",
            ),
            (
                "Whenever you draw a card, you may put a +1/+1 counter on this creature.",
                "Creature — Snake",
                "fixed-counter-controller-card-draw-trigger-optional-v1",
            ),
            (
                "Whenever another creature you control dies, you may put a +1/+1 counter on this creature.",
                "Creature — Vampire",
                "fixed-counter-creature-death-trigger-optional-v1",
            ),
            (
                "At the beginning of combat on your turn, you may put a +1/+1 counter on target creature you control.",
                "Artifact",
                "fixed-counter-step-trigger-optional-v1",
            ),
        )
        for text, type_line, template_id in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertTrue(node.exact)
                self.assertEqual(
                    OPTIONAL_COUNTER_PLACEMENT_OPERATION,
                    node.effects[0]["op"],
                )
                self.assertEqual("$controller", node.effects[0]["player"])
                self.assertEqual(
                    "place_counters",
                    node.effects[0]["effect"]["op"],
                )
                self.assertIn(
                    OPTIONAL_FIXED_COUNTER_EVENT_TRIGGER_MECHANIC,
                    node.mechanics,
                )
                self.assertNotIn(
                    FIXED_COUNTER_EVENT_TRIGGER_MECHANIC,
                    node.mechanics,
                )
                self.assertTrue(
                    {
                        "counter.producer.optional_fixed_event_trigger",
                        "counter.producer.fixed_effect",
                        "trigger.placement.apnap",
                    }.issubset(node.capability_dependencies)
                )
                self.assertIn(
                    "counter.placement.quantity_replacement",
                    node.capability_closure,
                )

    def test_optional_counter_choice_rejects_malformed_nested_effect(self):
        handler = OptionalCounterPlacementHandler()
        query = SnapshotSemanticChoiceQuery(
            seat_order=("A", "B"),
            active_order=("A", "B"),
        )
        context = SemanticChoiceContext(
            actor="A",
            stack_ref="S1",
            stack_controller="A",
            stack_label="Optional counter fixture",
            source_ref="source",
            card_ref=None,
            semantic_program_id="optional-counter-fixture",
            semantic_program_version=1,
            query=query,
        )
        malformed = {
            "op": OPTIONAL_COUNTER_PLACEMENT_OPERATION,
            "player": "A",
            "effect": {
                "op": "place_counters",
                "card": "source",
                "counter": "charge",
                "amount": True,
                "source": "source",
            },
        }
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(malformed, context)
        malformed["player"] = "B"
        malformed["effect"]["amount"] = 1
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(malformed, context)

    def test_normalized_player_result_events_are_strict_public_values(self):
        draw = CardDrawEvent(
            player="A",
            draw_ordinal=2,
            in_own_draw_step=False,
            draw_step_ordinal=None,
        )
        self.assertTrue(draw.is_second_draw)
        self.assertFalse(draw.is_first_own_draw_step_draw)
        self.assertEqual(
            {
                "player": "A",
                "draw_ordinal": 2,
                "in_own_draw_step": False,
                "draw_step_ordinal": None,
            },
            dict(draw.semantic_context()),
        )
        self.assertNotIn("object", draw.semantic_context())
        self.assertNotIn("card", draw.semantic_context())
        with self.assertRaises(FrozenInstanceError):
            draw.player = "B"
        with self.assertRaises(PlayerResultEventError):
            CardDrawEvent("A", 0, False, None)
        with self.assertRaises(PlayerResultEventError):
            CardDrawEvent("A", 1, True, None)

        gain = LifeGainEvent(
            event_id="life:test:1",
            player="B",
            amount=3,
        )
        self.assertEqual(
            {"player": "B", "amount": 3},
            dict(gain.semantic_context()),
        )
        self.assertNotIn("source", gain.semantic_context())
        with self.assertRaises(FrozenInstanceError):
            gain.amount = 4
        with self.assertRaises(PlayerResultEventError):
            LifeGainEvent("life:test:zero", "B", 0)

    def test_draw_counter_ownership_by_source_reference(self):
        from quorune.compiler.counter_threshold_reset import _source_reward
        from quorune.rules.counter_threshold_reset import DRAW_COUNTER_TEMPLATE

        clause = "Whenever you draw a card, put a +1/+1 counter on {}."
        title = "Pilot and the Crew"
        for name, reference in (
            (title, "this creature"), (title, title), (title, "Crew"),
            ("Pilot, Crew Captain", "Pilot"), ("Pilot, Crew Captain", "Pilot, Crew Captain"),
        ):
            with self.subTest(name=name, reference=reference):
                self.assertIsNone(_source_reward(clause.format(reference), name))
        reward = _source_reward(clause.format("Pilot"), title)
        self.assertIsNotNone(reward)
        self.assertEqual(DRAW_COUNTER_TEMPLATE, reward[0])
        self.assertEqual("$source.zone_object", reward[3][0]["card"])

    def test_closed_event_bindings_compile_exact_counter_effect_bodies(self):
        expected = (
            (
                "At the beginning of your upkeep, put two charge counters on this artifact.",
                "Artifact",
                FixedCounterTriggerEvent.STEP_BEGIN,
                "your upkeep",
                "fixed-counter-step-trigger-v1",
                "charge",
                2,
                (),
            ),
            (
                "At the beginning of each end step, put a charge counter on this artifact.",
                "Artifact",
                FixedCounterTriggerEvent.STEP_BEGIN,
                "each end step",
                "fixed-counter-step-trigger-v1",
                "charge",
                1,
                (),
            ),
            (
                "Landfall — Whenever a land you control enters, put a +1/+1 counter on this creature.",
                "Creature — Elemental",
                FixedCounterTriggerEvent.CONTROLLED_LAND_ENTER,
                "controlled_land",
                "fixed-counter-controlled-land-entry-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-zone-change",),
            ),
            (
                "Landfall — Whenever a land you control enters, put two +1/+1 counters on target creature you control. It gains vigilance until end of turn.",
                "Creature — Elf Soldier",
                FixedCounterTriggerEvent.CONTROLLED_LAND_ENTER,
                "controlled_land",
                "fixed-counter-controlled-land-entry-trigger-v1",
                "+1/+1",
                2,
                ("trigger-event-normalized-zone-change",),
            ),
            (
                "Whenever you cast a noncreature spell, put a +1/+1 counter on this creature.",
                "Creature — Artificer",
                FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST,
                "noncreature",
                "fixed-counter-controller-spell-cast-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-spell-cast",),
            ),
            (
                "Whenever you cast an instant or sorcery spell, put a charge counter on this artifact.",
                "Artifact",
                FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST,
                "instant_or_sorcery",
                "fixed-counter-controller-spell-cast-trigger-v1",
                "charge",
                1,
                ("trigger-event-normalized-spell-cast",),
            ),
            (
                "Whenever you gain life, put a +1/+1 counter on this creature.",
                "Creature — Cat Soldier",
                FixedCounterTriggerEvent.CONTROLLER_LIFE_GAIN,
                "controller_life_gain",
                "fixed-counter-controller-life-gain-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-life-gain",),
            ),
            (
                "Whenever you gain life, put a +1/+1 counter on target creature you control. It gains indestructible until end of turn.",
                "Creature — Spider Human Hero",
                FixedCounterTriggerEvent.CONTROLLER_LIFE_GAIN,
                "controller_life_gain",
                "fixed-counter-controller-life-gain-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-life-gain",),
            ),
            (
                "Whenever you draw a card, put a +1/+1 counter on this creature.",
                "Creature — Snake",
                FixedCounterTriggerEvent.CONTROLLER_CARD_DRAW,
                "controller_card_draw",
                "fixed-counter-controller-card-draw-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-card-draw",),
            ),
            (
                "Whenever you draw your second card each turn, put a +1/+1 counter on this creature.",
                "Creature — Faerie Rogue",
                FixedCounterTriggerEvent.CONTROLLER_SECOND_DRAW,
                "controller_second_draw",
                "fixed-counter-controller-second-draw-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-card-draw",),
            ),
            (
                "Whenever an artifact you control enters, put a charge counter on this artifact.",
                "Artifact",
                FixedCounterTriggerEvent.ARTIFACT_ENTER,
                "artifact:source_controller:including_source:any_object",
                "fixed-counter-artifact-entry-trigger-v1",
                "charge",
                1,
                ("trigger-event-normalized-zone-change",),
            ),
            (
                "Whenever another nontoken creature you control enters, put a +1/+1 counter on this creature.",
                "Creature — Citizen",
                FixedCounterTriggerEvent.CREATURE_ENTER,
                "creature:source_controller:other:nontoken",
                "fixed-counter-creature-entry-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-zone-change",),
            ),
            (
                "Whenever another enchantment you control enters, put a lore counter on this enchantment.",
                "Enchantment",
                FixedCounterTriggerEvent.ENCHANTMENT_ENTER,
                "enchantment:source_controller:other:any_object",
                "fixed-counter-enchantment-entry-trigger-v1",
                "lore",
                1,
                ("trigger-event-normalized-zone-change",),
            ),
            (
                "Whenever a permanent you don't control enters, put a charge counter on this artifact.",
                "Artifact",
                FixedCounterTriggerEvent.PERMANENT_ENTER,
                "permanent:opponent:including_source:any_object",
                "fixed-counter-permanent-entry-trigger-v1",
                "charge",
                1,
                ("trigger-event-normalized-zone-change",),
            ),
            (
                "Whenever this creature or another creature dies, put a +1/+1 counter on each Vampire you control.",
                "Creature — Vampire",
                FixedCounterTriggerEvent.CREATURE_DIES,
                "creature:any:including_source:any_object",
                "fixed-counter-creature-death-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-zone-change",),
            ),
            (
                "Whenever a creature an opponent controls dies, put a +1/+1 counter on this creature.",
                "Creature — Vampire",
                FixedCounterTriggerEvent.CREATURE_DIES,
                "creature:opponent:including_source:any_object",
                "fixed-counter-creature-death-trigger-v1",
                "+1/+1",
                1,
                ("trigger-event-normalized-zone-change",),
            ),
        )
        for (
            text,
            type_line,
            event,
            variant,
            template_id,
            counter_name,
            amount,
            event_mechanics,
        ) in expected:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(text)
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(event, binding.event)
                self.assertEqual(variant, binding.variant)
                self.assertEqual(template_id, binding.template_id)
                self.assertEqual(event_mechanics, binding.event_mechanics)
                with self.assertRaises(FrozenInstanceError):
                    binding.body = "mutated"

                ir = self.compile(text, type_line=type_line)
                TargetEffectCorpusCollector().observe(
                    replace(
                        self.db.lookup(
                            "Scheduled Counter Trigger Fixture"
                        ),
                        name="Compiler Fixture",
                        oracle_text=text,
                        type_line=type_line,
                        keywords=(),
                        faces=(),
                    ),
                    ir,
                )
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertEqual("exact", ir.status)
                self.assertTrue(node.exact)
                self.assertEqual("triggered_ability", node.kind)
                self.assertEqual(event.value, node.event)
                self.assertEqual(text, text[node.span.start : node.span.end])
                self.assertEqual(counter_name, node.effects[0]["counter"])
                self.assertEqual(amount, node.effects[0]["amount"])
                self.assertIn(
                    FIXED_COUNTER_EVENT_TRIGGER_MECHANIC,
                    node.mechanics,
                )
                self.assertTrue(
                    {
                        "counter.producer.fixed_event_trigger",
                        "trigger.placement.apnap",
                    }.issubset(node.capability_dependencies)
                )
                self.assertTrue(
                    any(
                        dependency.startswith("counter.producer.")
                        and dependency
                        != "counter.producer.fixed_event_trigger"
                        for dependency in node.capability_dependencies
                    )
                )
                programs = [
                    program
                    for program in generated_programs(
                        self.db,
                        replace(
                            self.db.lookup(
                                "Scheduled Counter Trigger Fixture"
                            ),
                            name="Compiler Fixture",
                            oracle_text=text,
                            type_line=type_line,
                            keywords=(),
                            faces=(),
                        ),
                        trust_level="trusted",
                        capability_registry=self.capabilities,
                        capability_profile="commander_review",
                    )
                    if program.provenance.get("template_id") == template_id
                ]
                self.assertEqual(1, len(programs))
                self.assertTrue(programs[0].capability_closure["trusted"])

        artifact = fixed_counter_trigger_binding(
            "Whenever an artifact you control enters, put a charge counter on this artifact."
        )
        self.assertIsNotNone(artifact)
        assert artifact is not None
        self.assertEqual(
            {
                "field": "controller",
                "op": "eq",
                "value": "$source.controller",
            },
            artifact.event_condition,
        )
        death = fixed_counter_trigger_binding(
            "Whenever another nontoken creature you control dies, put a +1/+1 counter on this creature."
        )
        self.assertIsNotNone(death)
        assert death is not None
        self.assertEqual(
            {
                "all": [
                    {
                        "field": "controller",
                        "op": "eq",
                        "value": "$source.controller",
                    },
                    {
                        "field": "card",
                        "op": "ne",
                        "value": "$source.ref",
                    },
                    {"field": "token", "op": "eq", "value": False},
                ]
            },
            death.event_condition,
        )
        any_death = fixed_counter_trigger_binding(
            "Whenever this creature or another creature dies, put a +1/+1 counter on this creature."
        )
        self.assertIsNotNone(any_death)
        assert any_death is not None
        self.assertEqual(
            {
                "field": "token",
                "op": "in",
                "value": [False, True],
            },
            any_death.event_condition,
        )

        with self.assertRaises(ValueError):
            FixedCounterTriggerBinding("step.begin", "your upkeep", "body")
        with self.assertRaises(ValueError):
            FixedCounterZoneSubject(
                "creature",
                "source_controller",
            )
        with self.assertRaises(ValueError):
            FixedCounterTriggerBinding(
                FixedCounterTriggerEvent.CREATURE_DIES,
                "creature:any:including_source:any_object",
                "body",
            )
        with self.assertRaises(ValueError):
            FixedCounterTriggerBinding(
                FixedCounterTriggerEvent.STEP_BEGIN,
                "your upkeep",
                "body",
                FixedCounterZoneSubject(
                    "creature",
                    FixedCounterZoneController.ANY,
                ),
            )

        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantics import SemanticRegistry

        promoted_cases = (
            ("Innkeeper's Talent", "counter.placement.quantity_replacement"),
            ("Invasion of Moag // Bloomwielder Dryads", "counter.producer.fixed_permanent_set_effect"),
        )
        for name, companion in promoted_cases:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                compiled = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                trigger_nodes = [
                    node
                    for face in compiled.faces
                    for node in face.nodes
                    if node.template_id in TEMPLATE_IDS
                ]
                self.assertEqual(1, len(trigger_nodes))
                self.assertTrue(trigger_nodes[0].exact)
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                self.assertTrue(any(
                    node.exact and companion in node.capability_dependencies
                    for face in compiled.faces for node in face.nodes
                ))
                program = compile_best_available_card_program(
                    self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=self.capabilities, capability_profile="commander_review",
                )
                self.assertTrue(bind_card_program_runtime(
                    program, capability_registry=self.capabilities, profile="commander_review",
                )["strict_capability_ready"])

                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                next(row for row in raw["capabilities"] if row["id"] == companion).update(
                    status="blocked", blockers=["Withdraw the represented counter companion"],
                )
                withdrawn = CapabilityRegistry(raw)
                withdrawn.mark_evidence_verified(self.capabilities.evidence_fingerprint)
                partial = compile_oracle_card(record, capability_registry=withdrawn, capability_profile="commander_review")
                self.assertTrue(partial.material_residuals)
                retained = partial
                if name == "Innkeeper's Talent":
                    unsupported = (
                        "If you would put one or more counters on a creature or planeswalker you control or on yourself, "
                        "put that many of each of those kinds of counters minus one instead."
                    )
                    ordinary = replace(
                        record, oracle_id="fixture:counter-companion-boundary", name="Fixture Counter Enchantment",
                        type_line="Enchantment", oracle_text=f"{trigger_nodes[0].text}\n{unsupported}",
                    )
                    retained = compile_oracle_card(
                        ordinary, capability_registry=self.capabilities, capability_profile="commander_review",
                    )
                    self.assertTrue(any(unsupported in residual.text for residual in retained.material_residuals))
                self.assertTrue(any(node.exact and node.template_id in TEMPLATE_IDS
                                    for face in retained.faces for node in face.nodes))
                unready = compile_best_available_card_program(
                    self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=withdrawn, capability_profile="commander_review",
                )
                self.assertFalse(bind_card_program_runtime(
                    unready, capability_registry=withdrawn, profile="commander_review",
                )["strict_capability_ready"])

                trigger_programs = [
                    program
                    for program in generated_programs(
                        self.db,
                        record,
                        trust_level="trusted",
                        capability_registry=self.capabilities,
                        capability_profile="commander_review",
                    )
                    if program.provenance.get("template_id") in TEMPLATE_IDS
                ]
                self.assertEqual(1, len(trigger_programs))
                self.assertTrue(
                    trigger_programs[0].capability_closure["trusted"]
                )

        spore_flower = self.db.lookup("Spore Flower", fuzzy=False)
        compiled = compile_oracle_card(
            spore_flower,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", compiled.status)
        templates = {
            node.template_id: node
            for face in compiled.faces
            for node in face.nodes
        }
        trigger_nodes = [
            node
            for template_id, node in templates.items()
            if template_id in TEMPLATE_IDS
        ]
        self.assertEqual(1, len(trigger_nodes))
        self.assertTrue(trigger_nodes[0].exact)
        prevention = templates["damage-prevention-all-combat-v1"]
        self.assertTrue(prevention.lowerable)
        self.assertTrue(prevention.exact)
        self.assertEqual(
            "create_damage_prevention_shield",
            prevention.effects[0]["op"],
        )
        self.assertIn(
            "damage.prevention.persistent_amount",
            prevention.capability_dependencies,
        )
        self.assertIn(
            "activation.source_counter_removal.fixed",
            prevention.capability_dependencies,
        )
        self.assertFalse(
            any(
                "Prevent all combat damage" in residual.text
                for residual in compiled.material_residuals
            )
        )
        self.assertFalse(compiled.material_residuals)

    def test_aggregate_zone_counter_and_limited_tap_compositions_are_exact(self):
        aggregate=self.compile('Whenever one or more creatures die, put a +1/+1 counter on this creature.',type_line='Creature — Fixture')
        self.assertEqual('exact',aggregate.status,aggregate.material_residuals)
        node=next(n for f in aggregate.faces for n in f.nodes if n.exact)
        self.assertIn('one_or_more_event_batch',node.runtime_coverage)
        limited=self.compile('Whenever a creature you control becomes tapped, you may gain 1 life. This ability triggers only once each turn.',type_line='Creature — Fixture')
        self.assertEqual('exact',limited.status,limited.material_residuals)
        node=next(n for f in limited.faces for n in f.nodes if n.exact)
        self.assertEqual({'schema_version':1,'kind':'once_per_turn'},dict(node.trigger_limit))
        self.assertIn('trigger.usage.once_per_turn',node.capability_dependencies)

    def test_adjacent_event_and_effect_variants_remain_material(self):
        removal = self.compile("At the beginning of your upkeep, remove a charge counter from this artifact.")
        self.assertEqual("exact", removal.status)
        self.assertEqual("step.begin", removal.faces[0].nodes[0].event)
        self.assertEqual(({'op':'remove_counters','card':'$source.zone_object','counter':'charge','amount':1,
                           'source':'$source'},),removal.faces[0].nodes[0].effects)
        draw_third = self.compile(
            "Whenever you draw your third card each turn, put a +1/+1 counter on this creature.",
            type_line="Creature — Fixture",
        )
        self.assertEqual("exact", draw_third.status)
        self.assertFalse(draw_third.material_residuals)
        draw_node = draw_third.faces[0].nodes[0]
        self.assertEqual("fixed-counter-controller-card-draw-trigger-v1", draw_node.template_id)
        self.assertEqual("card.drawn", draw_node.event)
        self.assertEqual(
            {"all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "draw_ordinal", "op": "eq", "value": 3},
            ]},
            draw_node.event_condition,
        )
        self.assertEqual(
            ({"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1", "amount": 1, "source": "$source"},),
            draw_node.effects,
        )
        variants = (
            "Whenever you cast or copy a noncreature spell, put a +1/+1 counter on this creature.",
            "Whenever an opponent casts or copies a noncreature spell, put a +1/+1 counter on this creature.",
            "Whenever this creature is attacking alone, put a +1/+1 counter on this creature.",
            "Whenever an opponent gains life, put a +1/+1 counter on this creature.",
            "At the beginning of your upkeep, if a chosen player controls a "
            "creature, put a charge counter on this artifact.",
            "At the beginning of your upkeep, put X charge counters on this artifact.",
            "At the beginning of your upkeep, you may put X charge counters on this artifact.",
            "At the beginning of your upkeep, you may put a charge counter on this artifact. If you do, draw a card.",
            "At the beginning of your upkeep, you may put a charge counter on this artifact, then gain 1 life.",
            "You may put a charge counter on this artifact.",
            "At the beginning of your upkeep, move a charge counter from this artifact onto target creature.",
            "At the beginning of your upkeep, remove a charge counter from a permanent of an opponent's choice.",
            "Whenever one or more creatures die, put a +1/+1 counter on each of them.",
            "Whenever another creature of the chosen type you control enters or dies, put a +1/+1 counter on this creature.",
            "Whenever another creature of the chosen type you control leaves the battlefield, put a +1/+1 counter on this creature.",
            "Whenever another creature with a counter of the chosen kind on it dies, put a +1/+1 counter on this creature.",
            "Whenever another legendary Human you control enters, put a +1/+1 counter on this creature.",
        )
        for text in variants:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Fixture")
                self.assertFalse(
                    any(
                        node.template_id in ALL_TEMPLATE_IDS
                        for node in ir.faces[0].nodes
                    )
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_another_dying_creature_needs_a_counter_and_excludes_the_original_source(self):
        ir = self.compile("Whenever another creature with a counter on it dies, put a +1/+1 counter on this creature.",
                          type_line="Creature — Fixture")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("creature.dies", node.event)
        self.assertIn("trigger.event.counter_qualified_zone_change", node.capability_dependencies)
        self.assertEqual({"all": [
            {"all": [{"field": "types", "op": "contains_any", "value": ["creature"]},
                     {"field": "card", "op": "ne", "value": "$source.ref"}]},
            {"field": "counter_names", "op": "count_gte", "value": 1},
        ]}, node.event_condition)
        self.assertEqual(("$source.zone_object", "+1/+1", 1),
                         tuple(node.effects[0][key] for key in ("card", "counter", "amount")))

    def test_public_counter_results_compose_with_paired_and_departure_events(self):
        cases = (
            ('Whenever another creature you control enters or dies, put a +1/+1 counter on this creature.',
             'permanent.enter', 'fixed-qualified-zone-event-pair-v1'),
            ('Whenever another creature you control leaves the battlefield, put a +1/+1 counter on this creature.',
             'permanent.leave', 'fixed-counter-public-zone-trigger-v1'),
        )
        for text, event, template in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line='Creature — Fixture')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(template, node.template_id)
                self.assertEqual(event, node.event)
                self.assertEqual('$source.zone_object', node.effects[0]['card'])
                self.assertEqual('place_counters', node.effects[0]['op'])
                self.assertEqual(1, node.effects[0]['amount'])
                if event == 'permanent.enter':
                    self.assertEqual(['permanent.enter', 'creature.dies'],
                        [row['event'] for row in node.event_condition['event_subscriptions']])
                else:
                    self.assertIn({'field': 'previous_controller', 'op': 'eq', 'value': '$source.controller'},
                        node.event_condition['all'])

    def test_qualified_public_zone_carriers_promote_prior_leaf_boundaries(self):
        from quorune.compiler.fixed_counter_trigger_nodes import _zone_change_trigger_binding

        cases = (
            ("Whenever another legendary creature you control enters, draw a card.", "permanent.enter"),
            ("When a creature an opponent controls enters, return this creature to its owner's hand.", "permanent.enter"),
            ("Whenever another artifact dies, put a charge counter on this artifact.", "permanent.graveyard"),
            ("Whenever this artifact or another creature enters, put a charge counter on this artifact.", "permanent.enter"),
            ("Whenever another Human or Zombie you control enters, put a +1/+1 counter on this creature.", "permanent.enter"),
            ("Whenever another human you control enters, put a +1/+1 counter on this creature.", "permanent.enter"),
        )
        for text, event in cases:
            with self.subTest(text=text):
                # The strict historical leaf remains closed; integration now has
                # a separately capability-bound public characteristic owner.
                self.assertIsNone(_zone_change_trigger_binding(text))
                ir = self.compile(text, type_line="Creature — Fixture")
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertEqual(event, node.event)
                self.assertIn("trigger.event.qualified_zone_change", node.capability_dependencies)

    def test_fixed_counter_event_trigger_dependencies_and_compiler_mutation_fail_closed(
        self,
    ):
        cases = (
            (
                "Scheduled Counter Trigger Fixture",
                "counter.producer.fixed_event_trigger",
            ),
            (
                "Scheduled Counter Trigger Fixture",
                "counter.placement.quantity_replacement",
            ),
            (
                "Scheduled Counter Trigger Fixture",
                "trigger.placement.apnap",
            ),
            (
                "Landfall Counter Trigger Fixture",
                "trigger.event.normalized_zone_change",
            ),
            (
                "Creature Death Counter Trigger Fixture",
                "trigger.event.normalized_zone_change",
            ),
            (
                "Noncreature Cast Counter Trigger Fixture",
                "trigger.event.normalized_spell_cast",
            ),
            (
                "Ajani's Pridemate",
                "trigger.event.normalized_life_gain",
            ),
            (
                "Lorescale Coatl",
                "trigger.event.normalized_card_draw",
            ),
        )
        for card_name, dependency_id in cases:
            with self.subTest(card_name=card_name, dependency=dependency_id):
                registry = read_capability_registry_document(REGISTRY_PATH)
                dependency = next(
                    row
                    for row in registry["capabilities"]
                    if row["id"] == dependency_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused dependency mutation"]
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=CapabilityRegistry(registry),
                    capability_profile="commander_review",
                )
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id in TEMPLATE_IDS
                )
                self.assertFalse(node.exact)
                self.assertTrue(node.residual_ids)
                self.assertNotEqual("exact", ir.status)

        record = self.db.lookup("Landfall Counter Trigger Fixture")
        with patch(
            "quorune.compiler.fixed_counter_trigger_nodes.fixed_counter_event_trigger_node",
            return_value=None,
        ):
            mutated = compile_oracle_card(
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertFalse(
            any(
                node.template_id in TEMPLATE_IDS
                for node in mutated.faces[0].nodes
            )
        )
        self.assertNotEqual("exact", mutated.status)

    def test_new_event_bindings_fail_closed_with_event_capability(self):
        cases = (
            (
                "Whenever this creature attacks, you gain 1 life.",
                "Creature — Soldier",
                "trigger.event.normalized_self_attack",
                "fixed-typed-effect-source-attacks-trigger-v1",
            ),
            (
                "Whenever this creature attacks, put a +1/+1 counter on "
                "this creature.",
                "Creature — Soldier",
                "trigger.event.normalized_self_attack",
                "fixed-counter-source-attacks-trigger-v1",
            ),
            (
                "Whenever an opponent casts an artifact spell, draw a card.",
                "Artifact",
                "trigger.event.normalized_spell_cast",
                "fixed-typed-effect-spell-cast-trigger-v1",
            ),
            (
                "Whenever you cast a multicolored spell, draw a card.",
                "Artifact",
                "trigger.event.normalized_spell_cast",
                "fixed-typed-effect-spell-cast-characteristic-trigger-v1",
            ),
        )
        for text, type_line, dependency_id, template_id in cases:
            with self.subTest(text=text, dependency=dependency_id):
                registry = read_capability_registry_document(REGISTRY_PATH)
                dependency = next(
                    row
                    for row in registry["capabilities"]
                    if row["id"] == dependency_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused event mutation"]
                record = replace(
                    self.db.lookup("Scheduled Counter Trigger Fixture"),
                    name="Compiler Fixture",
                    oracle_text=text,
                    type_line=type_line,
                    keywords=(),
                    faces=(),
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=CapabilityRegistry(registry),
                    capability_profile="commander_review",
                )
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertFalse(node.exact)
                self.assertTrue(node.residual_ids)
                self.assertNotEqual("exact", ir.status)

    def test_optional_counter_event_trigger_dependencies_and_mutations_fail_closed(
        self,
    ):
        record = self.db.lookup("Optional Scheduled Counter Trigger Fixture")
        for dependency_id in (
            "counter.producer.optional_fixed_event_trigger",
            "counter.producer.fixed_effect",
            "counter.placement.quantity_replacement",
            "trigger.placement.apnap",
        ):
            with self.subTest(dependency=dependency_id):
                registry = read_capability_registry_document(REGISTRY_PATH)
                dependency = next(
                    row
                    for row in registry["capabilities"]
                    if row["id"] == dependency_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused dependency mutation"]
                ir = compile_oracle_card(
                    record,
                    capability_registry=CapabilityRegistry(registry),
                    capability_profile="commander_review",
                )
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id in OPTIONAL_TEMPLATE_IDS
                )
                self.assertFalse(node.exact)
                self.assertTrue(node.residual_ids)
                self.assertNotEqual("exact", ir.status)

        with patch(
            "quorune.compiler.fixed_counter_trigger_nodes.OPTIONAL_COUNTER_PLACEMENT_OPERATION",
            "mutated_optional_counter_operation",
        ):
            mutated = compile_oracle_card(
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        node = next(
            value
            for value in mutated.faces[0].nodes
            if value.template_id in OPTIONAL_TEMPLATE_IDS
        )
        self.assertFalse(node.exact)
        self.assertTrue(node.residual_ids)
        self.assertNotEqual("exact", mutated.status)


    def test_public_action_trigger_bindings_compile_exactly(self):
        cases = (
            (
                "Whenever a creature you control attacks alone, you may tap "
                "target creature.",
                "Enchantment",
                "creature.attacks",
                "fixed-typed-effect-public-attack-trigger-v1",
            ),
            (
                "Whenever a creature with flying attacks, you may draw a card.",
                "Creature — Sphinx",
                "creature.attacks",
                "fixed-typed-effect-public-attack-trigger-v1",
            ),
            (
                "Whenever a creature you control with defender blocks, you may "
                "gain 2 life.",
                "Creature — Soldier",
                "creature.blocks",
                "fixed-typed-effect-public-block-trigger-v1",
            ),
            (
                "Whenever this creature becomes blocked, you may draw a card.",
                "Creature — Nautilus",
                "creature.becomes_blocked",
                "fixed-typed-effect-public-block-trigger-v1",
            ),
            (
                "When you cycle this card, you may gain 2 life.",
                "Instant",
                "card.cycled.self",
                "fixed-typed-effect-public-cycle-trigger-v1",
            ),
            (
                "Whenever a player cycles a card, you may put a +1/+1 counter "
                "on target creature.",
                "Enchantment",
                "card.cycled",
                "fixed-counter-public-cycle-trigger-optional-v1",
            ),
            (
                "Whenever a permanent is turned face up, you may draw a card.",
                "Creature — Human Wizard",
                "permanent.turned_face_up",
                "fixed-typed-effect-public-face-up-trigger-v1",
            ),
            (
                "When this creature is turned face up, you may draw a card.",
                "Creature — Human Wizard",
                "permanent.turned_face_up",
                "fixed-typed-effect-public-face-up-trigger-v1",
            ),
        )
        for text, type_line, event, template_id in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(text)
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(event, binding.event.value)
                ir = self.compile(text, type_line=type_line)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertTrue(node.exact)
                self.assertEqual(event, node.event)
                self.assertIn(
                    "trigger.event.normalized_public_action",
                    node.capability_dependencies,
                )
                if text.startswith("When this"):
                    self.assertEqual(
                        {
                            "field": "card",
                            "op": "eq",
                            "value": "$source.ref",
                        },
                        node.event_condition,
                    )

    def test_public_event_binding_closure_compiles_exact_bodies(self):
        event_capabilities = {
            "card.cycled": "trigger.event.normalized_public_action",
            "card.leave_graveyard": "trigger.event.normalized_zone_change",
            "creature.attacks": "trigger.event.normalized_public_action",
            "creature.becomes_blocked": (
                "trigger.event.normalized_public_action"
            ),
            "creature.dies": "trigger.event.normalized_zone_change",
            "creature.enter": "trigger.event.normalized_zone_change",
            "damage.dealt": "trigger.event.normalized_damage",
            "permanent.graveyard": "trigger.event.normalized_zone_change",
            "step.begin": "trigger.placement.apnap",
        }
        cases = (
            (
                "Whenever equipped creature attacks, draw a card.",
                "Artifact — Equipment",
                "creature.attacks",
            ),
            (
                "Whenever equipped creature attacks alone, you may draw a card.",
                "Artifact — Equipment",
                "creature.attacks",
            ),
            (
                "When enchanted creature dies, you gain 2 life.",
                "Enchantment — Aura",
                "creature.dies",
            ),
            (
                "Whenever enchanted creature deals damage to an opponent, "
                "you may draw a card.",
                "Enchantment — Aura",
                "damage.dealt",
            ),
            (
                "Whenever equipped creature deals combat damage to a player, "
                "draw a card, then discard a card.",
                "Artifact — Equipment",
                "damage.dealt",
            ),
            (
                "Whenever equipped creature dies, each opponent loses 1 life.",
                "Artifact — Equipment",
                "creature.dies",
            ),
            (
                "At the beginning of the end step, return this creature to "
                "its owner's hand.",
                "Creature — Dragon",
                "step.begin",
            ),
            (
                "Whenever this creature becomes blocked by a creature, this "
                "creature gets +1/+1 until end of turn.",
                "Creature — Cat",
                "creature.becomes_blocked",
            ),
            (
                "Whenever an enchantment you control is put into a graveyard "
                "from the battlefield, draw a card.",
                "Creature — Warlock",
                "permanent.graveyard",
            ),
            (
                "Whenever another creature you control with power 2 or less "
                "enters, this creature gains flying until end of turn.",
                "Creature — Spirit",
                "creature.enter",
            ),
            (
                "Whenever you cycle another card, you gain 1 life.",
                "Creature — Cleric",
                "card.cycled",
            ),
            (
                "Whenever this creature or another creature or artifact you "
                "control dies, target opponent loses 1 life and you gain 1 "
                "life.",
                "Creature — Human Artificer",
                "permanent.graveyard",
            ),
            (
                "At the beginning of each combat, tap up to one target creature.",
                "Creature — Spirit",
                "step.begin",
            ),
            (
                "Whenever another colorless creature you control enters, "
                "target opponent loses 1 life.",
                "Creature — Eldrazi Drone",
                "creature.enter",
            ),
            (
                "Whenever one or more creature cards leave your graveyard, "
                "create a 2/2 red and white Spirit creature token.",
                "Creature — Spirit",
                "card.leave_graveyard",
            ),
        )
        for text, type_line, event in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(event, node.event)
                self.assertIn(
                    event_capabilities[event],
                    node.capability_dependencies,
                )
                if text.startswith(("When enchanted", "Whenever enchanted", "Whenever equipped")):
                    self.assertIn(
                        "attachment.reference.current_or_lki",
                        node.capability_dependencies,
                    )
                self.assertIn(
                    CURRENT_ABILITY_FRAGMENT_COVERAGE,
                    node.runtime_coverage,
                )
                if event == "card.leave_graveyard":
                    self.assertIn(
                        "one_or_more_event_batch",
                        node.runtime_coverage,
                    )

    def test_public_action_event_contract_matrix_compiles_exactly(self):
        cases = (
            (
                "Whenever you attack, draw a card.",
                "Creature — Advisor",
                "creature.attacks",
                "controller_attack_batch",
                True,
            ),
            (
                "Whenever you attack with three or more creatures, draw a card.",
                "Creature — Advisor",
                "creature.attacks",
                "controller_attack_batch_at_least_3",
                True,
            ),
            (
                "Whenever you sacrifice a Clue, you gain 1 life.",
                "Creature — Detective",
                "permanent.sacrificed",
                "controller_sacrifices_clue",
                False,
            ),
            (
                "Whenever an opponent sacrifices a creature, draw a card.",
                "Creature — Advisor",
                "permanent.sacrificed",
                "opponent_sacrifices_creature",
                False,
            ),
            (
                "Whenever you discard a land card, create a Treasure token.",
                "Creature — Shaman",
                "card.discarded",
                "controller_discards_land",
                False,
            ),
            (
                "Whenever a player discards a card, you gain 1 life.",
                "Creature — Cleric",
                "card.discarded",
                "player_discards_card",
                False,
            ),
            (
                "Whenever you cycle a card, you gain 1 life.",
                "Creature — Cleric",
                "card.cycled",
                "controller_cycles",
                False,
            ),
            (
                "Whenever one or more cards leave your graveyard during your "
                "turn, you gain 1 life.",
                "Creature — Spirit",
                "card.leave_graveyard",
                "one_or_more_controller_cards_leave_graveyard_during_turn",
                True,
            ),
            (
                "Whenever one or more creatures you control deal combat "
                "damage to a player, create a Treasure token.",
                "Creature — Rogue",
                "damage.dealt",
                "one_or_more_controlled_creatures_combat_damage_player",
                True,
            ),
            (
                "Whenever this creature deals combat damage to a player or "
                "battle, draw a card.",
                "Creature — Scout",
                "damage.dealt",
                "source_combat_damage_player_or_battle",
                False,
            ),
            (
                "Whenever one or more tokens you control enter, each opponent "
                "loses 1 life and you gain 1 life.",
                "Creature — Advisor",
                "permanent.enter",
                "one_or_more_controlled_tokens_enter",
                True,
            ),
            (
                "Whenever another creature or artifact you control is put into "
                "a graveyard from the battlefield, draw a card.",
                "Creature — Artificer",
                "permanent.graveyard",
                "another_controlled_creature_or_artifact_graveyard",
                False,
            ),
            (
                "When this land enters untapped, draw a card.",
                "Land",
                "permanent.enter.self",
                "source_land_enters_untapped",
                False,
            ),
        )
        for text, type_line, event, variant, one_or_more in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(
                    text,
                    card_name="Compiler Fixture",
                )
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(event, binding.event.value)
                self.assertEqual(variant, binding.variant)
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(event, node.event)
                self.assertIn(
                    CURRENT_ABILITY_FRAGMENT_COVERAGE,
                    node.runtime_coverage,
                )
                self.assertEqual(
                    one_or_more,
                    "one_or_more_event_batch" in node.runtime_coverage,
                )

    def test_public_action_event_suffixes_remain_fail_closed(self):
        self.assertEqual("exact", self.compile("Whenever this creature becomes tapped, draw a card.", type_line="Creature — Advisor").status)
        combined = self.compile("Whenever you cycle or discard a card, draw a card.", type_line="Creature — Advisor")
        self.assertEqual("exact", combined.status, combined.material_residuals)
        self.assertEqual("card.discarded", combined.faces[0].nodes[0].event)
        self.assertIn("trigger.event.cycle_or_discard", combined.faces[0].nodes[0].capability_dependencies)
        direct = self.compile("Whenever you attack a player, draw a card.", type_line="Creature — Advisor")
        self.assertEqual("exact", direct.status, direct.material_residuals)
        self.assertEqual("combat.player_attacked", direct.faces[0].nodes[0].event)
        self.assertIn("trigger.event.direct_player_attack", direct.faces[0].nodes[0].capability_dependencies)
        food = self.compile(
            "Whenever you sacrifice one or more Foods, draw a card.", type_line="Creature — Advisor",
        )
        self.assertEqual("exact", food.status, food.material_residuals)
        self.assertEqual("permanent.sacrificed", food.faces[0].nodes[0].event)
        self.assertIn(
            "trigger.event.controller_food_sacrifice_group",
            food.faces[0].nodes[0].capability_dependencies,
        )
        cases = (
            "Whenever this creature becomes tapped for the first time each turn, draw a card.",
            "Whenever you cycle or discard a card for the first time each turn, draw a card.",
            "Whenever you discard a card for the first time each turn, draw a card.",
            "Whenever you sacrifice one or more Foods during combat, draw a card.",
            "Whenever one or more creature tokens you control deal combat "
            "damage to a player, draw a card.",
            "Whenever you attack a player with exactly two creatures, draw a card.",
        )
        for text in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Advisor")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_public_action_event_dependencies_and_parser_mutant_fail_closed(self):
        cases = (
            (
                "trigger.event.normalized_public_action",
                "Whenever you attack, draw a card.",
            ),
            (
                "trigger.event.normalized_damage",
                "Whenever one or more creatures you control deal combat damage "
                "to a player, draw a card.",
            ),
            (
                "trigger.event.normalized_zone_change",
                "Whenever you sacrifice a Clue, you gain 1 life.",
            ),
        )
        for capability_id, text in cases:
            with self.subTest(capability_id=capability_id):
                registry = read_capability_registry_document(REGISTRY_PATH)
                dependency = next(
                    row
                    for row in registry["capabilities"]
                    if row["id"] == capability_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused public-action dependency"]
                ir = compile_oracle_card(
                    replace(
                        self.db.lookup("Scheduled Counter Trigger Fixture"),
                        name="Compiler Fixture",
                        oracle_text=text,
                        type_line="Creature — Advisor",
                        keywords=(),
                        faces=(),
                    ),
                    capability_registry=CapabilityRegistry(registry),
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        import quorune.compiler.tap_state_event_bindings as tap_bindings
        with patch.object(
            tap_bindings, "_LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC", None
        ), patch(
            "quorune.compiler.fixed_public_action_event_bindings."
            "fixed_public_action_event_binding_spec",
            return_value=None,
        ):
            mutated = self.compile(
                "Whenever you attack with two or more creatures, draw a card.",
                type_line="Creature — Advisor",
            )
        self.assertNotEqual("exact", mutated.status)
        self.assertTrue(mutated.material_residuals)

    def test_fixed_multi_event_trigger_contract_matrix(self):
        cases = (
            (
                "Whenever this creature enters or attacks, draw a card.",
                "Creature — Scout",
                ("permanent.enter", "creature.attacks"),
            ),
            (
                "When this creature enters or dies, create a Treasure token.",
                "Creature — Citizen",
                ("permanent.enter", "creature.dies"),
            ),
            (
                "Whenever this creature attacks or blocks, scry 1.",
                "Creature — Soldier",
                ("creature.attacks", "creature.blocks"),
            ),
            (
                "When this artifact enters or leaves the battlefield, draw a card.",
                "Artifact",
                ("permanent.enter", "permanent.leave"),
            ),
            (
                "When this artifact enters or is put into a graveyard from the "
                "battlefield, draw a card.",
                "Artifact",
                ("permanent.enter", "permanent.graveyard"),
            ),
            (
                "When this creature enters or is turned face up, create a 1/1 "
                "colorless Thopter artifact creature token with flying.",
                "Creature — Artificer",
                ("permanent.enter", "permanent.turned_face_up"),
            ),
            (
                "Whenever this creature enters or deals combat damage to a "
                "player, draw a card.",
                "Creature — Rogue",
                ("permanent.enter", "damage.dealt"),
            ),
            (
                "When this artifact enters and when you sacrifice it, draw a card.",
                "Artifact",
                ("permanent.enter", "permanent.sacrificed"),
            ),
            (
                "Whenever Compiler Fixture enters or attacks, you gain 1 life.",
                "Creature — Knight",
                ("permanent.enter", "creature.attacks"),
            ),
            (
                "When this creature enters or becomes monstrous, draw a card.",
                "Creature — Kraken",
                ("permanent.enter", "permanent.designated_monstrous"),
            ),
            (
                "Whenever enchanted creature attacks or blocks, you gain 1 life.",
                "Enchantment — Aura",
                ("creature.attacks", "creature.blocks"),
            ),
            (
                "Whenever this creature attacks or blocks while you control a "
                "Dinosaur, draw a card.",
                "Creature — Human",
                ("creature.attacks", "creature.blocks"),
            ),
            (
                "Whenever an enchantment you control enters and whenever you fully "
                "unlock a Room, draw a card.",
                "Creature — Fixture",
                ("permanent.enter", "room.fully_unlocked"),
            ),
        )
        for text, type_line, expected_events in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(
                    text,
                    card_name="Compiler Fixture",
                )
                self.assertIsNotNone(binding)
                assert binding is not None
                subscriptions = FixedEventSubscriptionSet.from_condition(
                    binding.event_condition
                )
                self.assertIsNotNone(subscriptions)
                assert subscriptions is not None
                self.assertEqual(
                    expected_events,
                    tuple(
                        subscription.event
                        for subscription in subscriptions.subscriptions
                    ),
                )
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(expected_events[0], node.event)
                self.assertIn(
                    "trigger.subscription.fixed_multi_event",
                    node.capability_dependencies,
                )
                self.assertIn(
                    CURRENT_ABILITY_FRAGMENT_COVERAGE,
                    node.runtime_coverage,
                )
                self.assertIn(
                    "fixed_multi_event_subscription",
                    node.runtime_coverage,
                )

    def test_fixed_multi_event_trigger_near_misses_remain_material(self):
        promoted='Whenever a creature you control of the chosen type enters or attacks, draw a card.'
        self.assertEqual('exact',self.compile(promoted,type_line='Creature — Fixture').status)
        from quorune.compiler.fixed_public_multi_event_bindings import fixed_public_multi_event_binding_spec
        self.assertIsNone(fixed_public_multi_event_binding_spec(promoted))
        cases = (
            "Whenever your commander enters or attacks, draw a card.",
            "When you cycle this card and when this creature dies, draw a card.",
            "Whenever an enchantment you control enters and whenever an opponent "
            "fully unlocks a Room, draw a card.",
            "When this creature enters or the creature it haunts dies, draw a card.",
            "Whenever another creature you control with an unrepresented quality enters or dies, draw a card.",
            "Whenever this creature enters or becomes renowned, draw a card.",
            "Whenever this creature enters, attacks, or blocks, draw a card.",
            "Whenever a creature you control of the remembered type enters or "
            "attacks, draw a card.",
        )
        for text in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Fixture")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_fixed_multi_event_subscription_model_rejects_malformed(self):
        condition = fixed_event_subscription_condition(
            (
                FixedEventSubscription("permanent.enter", None),
                FixedEventSubscription("creature.attacks", None),
            )
        )
        self.assertEqual(
            ("permanent.enter", "creature.attacks"),
            tuple(
                subscription.event
                for subscription in (
                    FixedEventSubscriptionSet.from_condition(condition)
                    or self.fail("subscription set missing")
                ).subscriptions
            ),
        )
        with self.assertRaisesRegex(EventSubscriptionError, "at least two"):
            fixed_event_subscription_condition(
                (FixedEventSubscription("permanent.enter", None),)
            )
        with self.assertRaisesRegex(EventSubscriptionError, "unique"):
            fixed_event_subscription_condition(
                (
                    FixedEventSubscription("permanent.enter", None),
                    FixedEventSubscription("permanent.enter", None),
                )
            )
        with self.assertRaisesRegex(EventSubscriptionError, "only"):
            FixedEventSubscriptionSet.from_condition(
                {"event_subscriptions": [], "field": "card"}
            )

    def test_fixed_multi_event_dependency_and_parser_mutant_fail_closed(self):
        text = "Whenever this creature enters or attacks, draw a card."
        registry = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in registry["capabilities"]
            if row["id"] == "trigger.subscription.fixed_multi_event"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["focused multi-event dependency"]
        ir = compile_oracle_card(
            replace(
                self.db.lookup("Scheduled Counter Trigger Fixture"),
                name="Compiler Fixture",
                oracle_text=text,
                type_line="Creature — Scout",
                keywords=(),
                faces=(),
            ),
            capability_registry=CapabilityRegistry(registry),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)
        import quorune.compiler.tap_state_event_bindings as tap_bindings
        with patch.object(
            tap_bindings, "_LAZY_IMPORTS_PUBLIC_TRIGGER_BINDING_SPEC", None
        ), patch(
            "quorune.compiler.fixed_public_multi_event_bindings."
            "fixed_public_multi_event_binding_spec",
            return_value=None,
        ):
            mutated = self.compile(text, type_line="Creature — Scout")
        self.assertNotEqual("exact", mutated.status)
        self.assertTrue(mutated.material_residuals)

    def test_public_zone_damage_and_cast_predicates_compile_exactly(self):
        cases = (
            (
                "Whenever another creature you control with power 3 or greater "
                "enters, you may draw a card.",
                "Creature — Beast",
                "creature.enter",
                "fixed-typed-effect-public-zone-trigger-v1",
            ),
            (
                "Whenever this creature or another artifact creature dies, you "
                "may untap target artifact.",
                "Artifact Creature — Scorpion",
                "creature.dies",
                "fixed-typed-effect-public-zone-trigger-v1",
            ),
            (
                "Whenever a creature you control deals combat damage to an "
                "opponent, you may draw a card.",
                "Enchantment",
                "damage.dealt",
                "fixed-typed-effect-public-damage-trigger-v1",
            ),
            (
                "Whenever an opponent draws a card, you may draw two cards.",
                "Creature — Sphinx",
                "card.drawn",
                "fixed-typed-effect-opponent-card-draw-trigger-v1",
            ),
            (
                "Whenever an opponent casts a blue spell during your turn, you "
                "may create a 4/4 green Elemental creature token.",
                "Enchantment",
                "spell.cast",
                "fixed-typed-effect-spell-cast-characteristic-trigger-v1",
            ),
            (
                "Whenever you cast an instant spell during your main phase, you "
                "may return this enchantment to its owner's hand.",
                "Enchantment",
                "spell.cast",
                "fixed-typed-effect-spell-cast-trigger-v1",
            ),
        )
        for text, type_line, event, template_id in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertTrue(node.exact)
                self.assertEqual(event, node.event)

    def test_subtype_death_and_graveyard_wordings_keep_distinct_events(self):
        cases = (
            (
                "Whenever another Goblin dies, draw a card.",
                FixedCounterTriggerEvent.CREATURE_DIES,
                "subtype_goblin_dies",
            ),
            (
                "Whenever another Goblin is put into a graveyard from the "
                "battlefield, draw a card.",
                FixedCounterTriggerEvent.PERMANENT_GRAVEYARD,
                "subtype_goblin_graveyard",
            ),
        )
        conditions = []
        for text, event, variant in cases:
            with self.subTest(text=text):
                binding = fixed_counter_trigger_binding(text)
                self.assertIsNotNone(binding)
                assert binding is not None
                self.assertEqual(event, binding.event)
                self.assertEqual(variant, binding.variant)
                conditions.append(binding.event_condition)

                ir = self.compile(text, type_line="Creature — Goblin")
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id
                    == "fixed-typed-effect-public-zone-trigger-v1"
                )
                self.assertEqual(event.value, node.event)
                self.assertEqual(binding.event_condition, node.event_condition)
                self.assertIn(
                    "trigger.event.normalized_zone_change",
                    node.capability_dependencies,
                )
        self.assertEqual(conditions[0], conditions[1])

    def test_public_counter_event_effect_variants_compile_exactly(self):
        cases = (
            (
                "Whenever a land enters, put a +1/+1 counter on this creature.",
                "land.enter",
                "fixed-counter-public-zone-trigger-v1",
            ),
            (
                "Whenever an opponent draws a card, put a +1/+1 counter on this creature.",
                "card.drawn",
                "fixed-counter-opponent-card-draw-trigger-v1",
            ),
            (
                "Whenever another Zombie you control dies, put a +1/+1 counter on this creature.",
                "creature.dies",
                "fixed-counter-public-zone-trigger-v1",
            ),
            (
                "Whenever another Zombie you control dies, you may put a +1/+1 counter on this creature.",
                "creature.dies",
                "fixed-counter-public-zone-trigger-optional-v1",
            ),
            (
                "Whenever another Human you control dies, put a +1/+1 counter on this creature.",
                "creature.dies",
                "fixed-counter-public-zone-trigger-v1",
            ),
        )
        for text, event, template_id in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Fixture")
                self.assertEqual("exact", ir.status)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id == template_id
                )
                self.assertTrue(node.exact)
                self.assertEqual(event, node.event)
                self.assertFalse(ir.material_residuals)

    def test_counter_event_optional_token_body_is_precisely_promoted(self):
        text = "Whenever one or more +1/+1 counters are put on this creature, you may create a 1/1 green Squirrel creature token."
        ir = self.compile(text, type_line="Creature — Fixture")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual("counter.put", node.event)
        self.assertIn("trigger.event.normalized_counter_placement", node.capability_dependencies)
        optional = node.effects[0]
        self.assertEqual("offer_optional_effect", optional["op"])
        self.assertEqual("$controller", optional["player"])
        token = optional["effects"][0]
        self.assertEqual("create_token", token["op"])
        self.assertEqual("Squirrel Token", token["name"])
        self.assertEqual(1, token["characteristics"]["literal_token_name_version"])
        self.assertEqual(1, token["quantity"])
        self.assertEqual("$controller", token["controller"])
        self.assertEqual(["G"], token["characteristics"]["colors"])

    def test_public_event_near_misses_remain_material(self):
        self.assertEqual("exact", self.compile("Whenever a creature you control becomes tapped, you may gain 1 life.", type_line="Creature — Fixture").status)
        self.assertEqual("exact", self.compile("Whenever one or more creatures you control attack, you may draw a card.", type_line="Creature — Fixture").status)
        cases = (
            "Whenever an opponent discards one or more cards, you may draw a card.",
            "Whenever you sacrifice a green creature, you may gain 2 life.",
            "Whenever equipped creature attacks alone with power 4 or greater, "
            "you may draw a card.",
            "Whenever enchanted permanent dies, you may gain 2 life.",
            "Whenever equipped creature deals damage to each opponent simultaneously, you "
            "may draw a card.",
            "Whenever enchanted creature deals combat damage to a chosen player, "
            "you may draw a card.",
            "Whenever one or more cards leave an opponent's graveyard, create a 2/2 "
            "red and white Spirit creature token.",
            "Whenever another creature you control with power X or less "
            "enters, you may draw a card.",
            "Whenever you cycle one or more cards, you may gain 1 life.",
            "Whenever one or more creatures you control attack for the first time each turn, you may draw a card.",
            "Whenever a creature you control becomes the target of a spell for the first time each turn, you "
            "may draw a card.",
            "Whenever a creature you control becomes tapped, you may gain 1 life. This ability triggers only once during each opponent's turn.",
            "Whenever one or more +1/+1 counters are put on this creature for the first time each turn, you "
            "may create a 1/1 green Squirrel creature token.",
            "When you cycle this card and when this creature dies, you may draw "
            "a card.",
            "When you do, you may draw a card.",
            "When another creature is turned face up, you may draw a card.",
            "When this creature turns face up, you may draw a card.",
        )
        for text in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Fixture")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_public_action_event_capability_fails_closed(self):
        registry = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in registry["capabilities"]
            if row["id"] == "trigger.event.normalized_public_action"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["focused public action mutation"]
        text = "Whenever a creature you control attacks, you may gain 1 life."
        ir = compile_oracle_card(
            replace(
                self.db.lookup("Scheduled Counter Trigger Fixture"),
                name="Compiler Fixture",
                oracle_text=text,
                type_line="Enchantment",
                keywords=(),
                faces=(),
            ),
            capability_registry=CapabilityRegistry(registry),
            capability_profile="commander_review",
        )
        node = next(
            value
            for value in ir.faces[0].nodes
            if value.template_id
            == "fixed-typed-effect-public-attack-trigger-v1"
        )
        self.assertFalse(node.exact)
        self.assertNotEqual("exact", ir.status)

    def test_public_event_binding_closure_dependencies_and_parser_mutant_fail_closed(
        self,
    ):
        cases = (
            (
                "attachment.reference.current_or_lki",
                "Whenever equipped creature attacks, draw a card.",
                "Artifact — Equipment",
            ),
            (
                "trigger.event.normalized_damage",
                "Whenever enchanted creature deals damage to an opponent, "
                "you may draw a card.",
                "Enchantment — Aura",
            ),
            (
                "trigger.event.normalized_zone_change",
                "Whenever one or more creature cards leave your graveyard, "
                "create a 2/2 red and white Spirit creature token.",
                "Creature — Spirit",
            ),
            (
                "trigger.event.normalized_public_action",
                "Whenever you cycle another card, you gain 1 life.",
                "Creature — Cleric",
            ),
        )
        for capability_id, text, type_line in cases:
            with self.subTest(capability_id=capability_id):
                registry = read_capability_registry_document(REGISTRY_PATH)
                dependency = next(
                    row
                    for row in registry["capabilities"]
                    if row["id"] == capability_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused closure dependency"]
                ir = compile_oracle_card(
                    replace(
                        self.db.lookup("Scheduled Counter Trigger Fixture"),
                        name="Compiler Fixture",
                        oracle_text=text,
                        type_line=type_line,
                        keywords=(),
                        faces=(),
                    ),
                    capability_registry=CapabilityRegistry(registry),
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        with patch(
            "quorune.compiler.fixed_public_event_trigger_bindings."
            "fixed_public_event_binding_spec",
            return_value=None,
        ):
            mutated = self.compile(
                "Whenever equipped creature attacks, draw a card.",
                type_line="Artifact — Equipment",
            )
        self.assertNotEqual("exact", mutated.status)
        self.assertTrue(mutated.material_residuals)

    def test_source_combat_growth_triggers_compile_exactly_and_fail_closed(self):
        qualified = self.compile("Whenever this creature blocks a creature without flying, this creature gets +3/+0 until end of turn.",
                                 type_line="Creature — Test")
        self.assertEqual("exact", qualified.status)
        self.assertIn("trigger.event.block_counterpart_characteristics",qualified.faces[0].nodes[0].capability_dependencies)
        self.assertEqual(['flying'],qualified.faces[0].nodes[0].event_condition['all'][2]['query']['keywords_none'])
        cases = (
            (
                "Whenever this creature attacks, it gets +2/+0 until end of turn.",
                "creature.attacks",
                "fixed-typed-effect-source-attacks-trigger-v1",
                "modify_stats_until_end_of_turn",
                {"field": "card", "op": "eq", "value": "$source.ref"},
            ),
            (
                "Whenever this creature blocks, it gets +0/+2 until end of turn.",
                "creature.blocks",
                "fixed-typed-effect-public-block-trigger-v1",
                "modify_stats_until_end_of_turn",
                {"field": "card", "op": "eq", "value": "$source.ref"},
            ),
            (
                "Whenever this creature becomes blocked, it gets +1/+1 until end of turn.",
                "creature.becomes_blocked",
                "fixed-typed-effect-public-block-trigger-v1",
                "modify_stats_until_end_of_turn",
                {"field": "card", "op": "eq", "value": "$source.ref"},
            ),
            (
                "Whenever this creature blocks a creature with flying, this creature gets +3/+0 until end of turn.",
                "creature.blocks",
                "fixed-typed-effect-public-block-trigger-v1",
                "modify_stats_until_end_of_turn",
                {
                    "all": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {
                            "field": "blocked_attacker_keywords",
                            "op": "contains_any",
                            "value": ["flying"],
                        },
                    ]
                },
            ),
            (
                "Whenever this creature deals combat damage to a player, put a +1/+1 counter on it.",
                "damage.dealt.self",
                "fixed-counter-source-combat-damage-player-trigger-v1",
                "place_counters",
                {
                    "all": [
                        {"field": "target_kind", "op": "eq", "value": "player"},
                        {"field": "combat", "op": "truthy", "value": True},
                        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                    ]
                },
            ),
        )
        for text, event, template_id, operation, condition in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Test")
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertEqual(event, node.event)
                self.assertEqual(template_id, node.template_id)
                self.assertEqual(operation, node.effects[0]["op"])
                self.assertEqual("$source.zone_object", node.effects[0]["card"])
                self.assertEqual(condition, node.event_condition)
                self.assertEqual(
                    (CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                    node.runtime_coverage,
                )
                self.assertIn("trigger.placement.apnap", node.capability_dependencies)

        exclusions = (
            "Whenever this creature attacks or blocks, it gets +1/+1 until end of turn.",
            "Whenever this creature attacks, it gets +X/+X until end of turn.",
            "Whenever this creature attacks, it gets +X/+0 until end of turn.",
            "Whenever this creature attacks, you may put a +1/+1 counter on it. If you do, draw a card.",
            "Whenever this creature attacks, put X +1/+1 counters on it.",
            "Whenever this creature attacks, put a charge counter on it for each creature that attacked this way.",
            "Whenever a creature deals damage to an opponent, put a +1/+1 counter on it.",
            "Whenever this creature blocks a creature with greater power than this creature, this creature gets +3/+0 until end of turn.",
        )
        for text in exclusions:
            with self.subTest(excluded=text):
                self.assertNotEqual(
                    "exact",
                    self.compile(text, type_line="Creature — Test").status,
                )

        with patch(
            "quorune.compiler.trigger_binding_result_fallback."
            "fixed_source_combat_growth_effect_template",
            return_value=(None, (), None, ()),
        ):
            mutated = self.compile(
                "Whenever this creature attacks, it gets +2/+0 until end of turn.",
                type_line="Creature — Test",
            )
        # The legacy specialized leaf stays narrow, while the complete generic
        # source-pronoun result independently owns the same fixed instruction.
        self.assertEqual('exact', mutated.status, mutated.material_residuals)
        self.assertEqual('fixed-typed-effect-source-attacks-trigger-v1', mutated.faces[0].nodes[0].template_id)
        self.assertEqual('$source.zone_object', mutated.faces[0].nodes[0].effects[0]['card'])
        with patch('quorune.compiler.source_self_effect_templates.normalized_source_result_body', return_value=None), patch(
            'quorune.compiler.trigger_binding_result_fallback.fixed_source_combat_growth_effect_template',
            return_value=(None, (), None, ())):
            unavailable = self.compile('Whenever this creature attacks, it gets +2/+0 until end of turn.',
                type_line='Creature — Test')
        self.assertNotEqual('exact', unavailable.status)
        zero = self.compile('Whenever this creature attacks, it gets +0/+0 until end of turn.', type_line='Creature — Test')
        self.assertEqual('exact', zero.status, zero.material_residuals)
        self.assertEqual((0, 0), (zero.faces[0].nodes[0].effects[0]['power'], zero.faces[0].nodes[0].effects[0]['toughness']))

    def test_fixed_entry_return_requirements_compile_exactly_and_fail_closed(self):
        cases = (
            (
                "When this land enters, return a land you control to its owner's hand.",
                "Land",
                "choose_cards_apnap",
            ),
            (
                "When this creature enters, sacrifice it unless you return another creature you control to its owner's hand.",
                "Creature — Faerie",
                "choose_option",
            ),
            (
                "When a Dragon you control enters, return this enchantment to its owner's hand.",
                "Enchantment",
                "bounce",
            ),
            (
                "When another creature enters, return this creature to its owner's hand.",
                "Creature — Drake",
                "bounce",
            ),
        )
        for text, type_line, operation in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual("permanent.enter", node.event)
                self.assertEqual(
                    "fixed-typed-effect-entry-return-public-zone-trigger-v1",
                    node.template_id,
                )
                self.assertEqual(operation, node.effects[0]["op"])
                self.assertIn(
                    "choice.controller.fixed_return_owner_hand",
                    node.capability_dependencies,
                )
                self.assertEqual(
                    (CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                    node.runtime_coverage,
                )

        targeted = self.compile(
            "When this creature enters, return up to one target creature you "
            "control to its owner's hand.",
            type_line="Creature — Test",
        )
        self.assertEqual("exact", targeted.status, targeted.material_residuals)
        targeted_node = targeted.faces[0].nodes[0]
        self.assertEqual("permanent.enter.self", targeted_node.event)
        self.assertEqual(
            "return-target-creature-you-v2-fixed-up-to-1-target-set-v1",
            targeted_node.template_id,
        )
        self.assertEqual(
            "return_permanent_targets_to_owner_hand",
            targeted_node.effects[0]["op"],
        )
        self.assertIn(
            "resolution.effect.fixed_homogeneous_target_set",
            targeted_node.capability_dependencies,
        )

        for text in (
            "When this creature enters, you may return another creature you control to its owner's hand.",
            "When this creature enters, return another creature you control to its owner's hand, then draw a card.",
        ):
            with self.subTest(composed_return=text):
                ir = self.compile(text, type_line="Creature — Test")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertIn("choice.controller.bounded_return_owner_hand", ir.faces[0].nodes[0].capability_dependencies)

        public_set = "When this creature enters, return each other creature you control to its owner's hand."
        self.assertEqual('exact', self.compile(public_set, type_line='Creature — Test').status)
        exclusions = (
            "When this creature enters, return each other creature you control with the chosen name to its owner's hand.",
            "When this creature enters, you may return another creature you control with power 5 or greater to its owner's hand.",
            "When this creature enters, return X creatures you control to their owner's hand.",
            "When this creature enters, return another creature you control with power 5 or greater to its owner's hand, then draw a card.",
        )
        for text in exclusions:
            with self.subTest(excluded=text):
                self.assertNotEqual(
                    "exact",
                    self.compile(text, type_line="Creature — Test").status,
                )

    def test_entry_return_untapped_basic_land_subtypes_compile_exactly(self):
        for subtype in ("Plains", "Island", "Swamp", "Mountain", "Forest"):
            with self.subTest(subtype=subtype):
                ir = self.compile(
                    "When this land enters, return an untapped "
                    f"{subtype} you control to its owner's hand.",
                    type_line="Land",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                effect = node.effects[0]
                self.assertEqual("choose_cards_apnap", effect["op"])
                self.assertEqual(["land"], effect["predicate"]["types_all"])
                self.assertEqual(
                    [subtype.casefold()],
                    effect["predicate"]["subtypes_all"],
                )
                self.assertFalse(effect["predicate"]["tapped"])

    def test_entry_return_counts_lower_as_many_and_exact_unless_shapes(self):
        for word, count, quality, pronoun in (
            ("a", 1, "creature", "its"),
            ("two", 2, "creatures", "their"),
            ("three", 3, "creatures", "their"),
        ):
            with self.subTest(count=count, payment="as-many-as-possible"):
                ordinary = self.compile(
                    "When this land enters, return "
                    f"{word} {quality} you control to {pronoun} owner's hand.",
                    type_line="Land",
                )
                self.assertEqual("exact", ordinary.status, ordinary.material_residuals)
                choice = ordinary.faces[0].nodes[0].effects[0]
                self.assertEqual("choose_cards_apnap", choice["op"])
                self.assertEqual(count, choice["count"])
                self.assertNotIn("require_full_count", choice)
                self.assertNotIn("fallback_effects", choice)

            with self.subTest(count=count, payment="exact-unless"):
                unless = self.compile(
                    "When this land enters, sacrifice it unless you return "
                    f"{word} {quality} you control to {pronoun} owner's hand.",
                    type_line="Land",
                )
                self.assertEqual("exact", unless.status, unless.material_residuals)
                option = unless.faces[0].nodes[0].effects[0]
                choice = option["then_by_choice"]["return"][0]
                self.assertEqual("choose_cards_apnap", choice["op"])
                self.assertEqual(count, choice["count"])
                self.assertTrue(choice["require_full_count"])
                fallback = [
                    {"op": "sacrifice_if_present", "card": "$source.zone_object"}
                ]
                self.assertEqual(fallback, choice["fallback_effects"])
                self.assertEqual(
                    fallback,
                    option["then_by_choice"]["sacrifice"],
                )

    def test_entry_return_capability_dependency_fails_closed(self):
        text = "When this land enters, return a land you control to its owner's hand."
        value = read_capability_registry_document(REGISTRY_PATH)
        capability = next(
            row
            for row in value["capabilities"]
            if row["id"] == "choice.controller.fixed_return_owner_hand"
        )
        capability["status"] = "blocked"
        capability["blockers"] = ["focused entry-return dependency mutation"]
        registry = CapabilityRegistry(value)
        registry.mark_evidence_verified("0" * 64)
        record = replace(
            self.db.lookup("Generic Entry Land Return Fixture"),
            oracle_text=text,
        )
        ir = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

    def test_entry_return_capability_shape_mutants_fail_closed(self):
        ir = self.compile(
            "When this creature enters, sacrifice it unless you return "
            "another creature you control to its owner's hand.",
            type_line="Creature — Faerie",
        )
        node = ir.faces[0].nodes[0]
        arguments = {
            "target_schema": node.target_schema,
            "mechanic_ids": node.mechanics,
        }
        self.assertEqual(
            ("choice.controller.fixed_return_owner_hand",),
            fixed_entry_return_node_capabilities(
                effects=node.effects,
                **arguments,
            ),
        )
        self.assertEqual(1, node.effects[0]["entry_return_payment_version"])
        branch = node.effects[0]["then_by_choice"]["return"][0]
        self.assertEqual("$source.zone_object", branch["exclude_ref"])
        legacy = deepcopy(node.effects[0])
        legacy.pop("entry_return_payment_version")
        legacy["then_by_choice"]["return"][0]["exclude_ref"] = "$source"
        self.assertEqual(
            ("choice.controller.fixed_return_owner_hand",),
            fixed_entry_return_node_capabilities(effects=(legacy,), **arguments),
        )
        wrong_incarnation = deepcopy(node.effects[0])
        wrong_incarnation["then_by_choice"]["return"][0]["exclude_ref"] = "$target.0"
        wrong_payment_version = deepcopy(node.effects[0])
        wrong_payment_version["entry_return_payment_version"] = True
        from types import SimpleNamespace
        from quorune.rules.entry_return_capability_shapes import checked_entry_return_runtime_dependencies
        program = dict(effects=node.effects, target_schema=node.target_schema, event=node.event,
                       active_zone=node.active_zone, event_condition=node.event_condition,
                       handlers=node.handlers, cost_schema=node.cost, trigger_limit=node.trigger_limit)
        self.assertEqual(
            ("choice.controller.fixed_return_owner_hand",),
            checked_entry_return_runtime_dependencies(SimpleNamespace(**program)),
        )
        for altered in ({"event_condition": None}, {"effects": (wrong_payment_version,)}):
            with self.assertRaises(ValueError):
                checked_entry_return_runtime_dependencies(SimpleNamespace(**{**program, **altered}))
        unexpected_field = deepcopy(node.effects[0])
        unexpected_field["unsupported"] = True
        wrong_option = deepcopy(node.effects[0])
        wrong_option["options"][0]["id"] = "decline"
        wrong_fallback = deepcopy(node.effects[0])
        wrong_fallback["then_by_choice"]["sacrifice"] = [
            {"op": "draw", "count": 1}
        ]
        open_return = deepcopy(node.effects[0])
        open_return["then_by_choice"]["return"][0]["predicate"][
            "controller"
        ] = "$actor"
        for mutant in (
            unexpected_field,
            wrong_option,
            wrong_fallback,
            open_return,
            wrong_incarnation,
            wrong_payment_version,
        ):
            with self.subTest(mutant=mutant):
                self.assertEqual(
                    (),
                    fixed_entry_return_node_capabilities(
                        effects=(mutant,),
                        **arguments,
                    ),
                )


class FlavorNamedTriggerCompilerTests(unittest.TestCase):
    # CR 207.2c-d: ability words and flavor words do not alter the rules body.
    # Normalize only a complete leading label before a triggered ability;
    # preserve its original source span and every body exclusion.
    compile = FixedCounterEventTriggerCompilerTests.compile

    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()

    def test_flavor_and_numeric_trigger_labels_preserve_body_and_source(self):
        cases = (
            ("Rapid-fire Battle Cannon", "Whenever this creature attacks, draw a card."),
            ("Do You Like Squirrels?", "Whenever this creature enters or attacks, create a 1/1 green Squirrel creature token."),
            ("Descend 4", "Whenever this creature attacks, if there are four or more permanent cards in your graveyard, draw a card."),
        )
        fields = ("event", "effects", "handlers", "target_schema", "event_condition", "trigger_limit", "runtime_coverage", "capability_dependencies")
        for label, body in cases:
            with self.subTest(label=label):
                text = label + " \u2014 " + body
                ir = self.compile(text, type_line="Creature \u2014 Test")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(text, node.text)
                self.assertEqual((0, len(text), 1), (node.span.start, node.span.end, node.span.line))
                expected = self.compile(body, type_line="Creature \u2014 Test").faces[0].nodes[0]
                for field in fields:
                    self.assertEqual(getattr(expected, field), getattr(node, field), field)

    def test_flavor_label_omission_mutant_is_killed(self):
        import re
        text = "Rapid-fire Battle Cannon \u2014 Whenever this creature attacks, draw a card."
        self.assertEqual("exact", self.compile(text, type_line="Creature \u2014 Test").status)
        old_pattern = re.compile(r"^[A-Za-z][A-Za-z ']+\s+[\u2014-]\s+(?P<body>(?:when|whenever|at the beginning of)\b.+)$", re.I)
        with patch("quorune.compiler.draw_templates._TRIGGER_ABILITY_WORD", old_pattern):
            mutant = self.compile(text, type_line="Creature \u2014 Test")
        self.assertNotEqual("exact", mutant.status)
        self.assertTrue(mutant.material_residuals)

    def test_flavor_labels_keep_unrepresented_bodies_and_inner_dashes_residual(self):
        cases = (
            "Not Yet! \u2014 Whenever this creature attacks, choose a card name, then draw a card with that name.",
            "Reflexive? \u2014 When you do, draw a card.",
            "A Mode! \u2014 Choose one \u2014 Draw a card.",
            "Whenever this creature attacks, each opponent faces a villainous choice \u2014 That player draws a card or sacrifices a creature.",
        )
        for text in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature \u2014 Test")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)


import test_bound_effect_programs as _witnesses
@bind_witness_methods(_witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class FlavorNamedTriggerRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "flavor-named-triggers.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/flavor-named-trigger-cards.json"], path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Flavor named triggers', land_count=99, db=cls.db)

    tearDownClass = native_database_teardown()


    def assert_whole_admission(self, session, name):
        try:
            from capability_registry_support import assert_whole_admission as _assert_whole_admission
        except ImportError:
            from tests.capability_registry_support import assert_whole_admission as _assert_whole_admission
        _assert_whole_admission(self, session, self.db.lookup(name))

    def test_original_screamer_flavor_trigger_uses_real_cast_target_and_replay(self):
        session = self.session(334010)
        self.add(session.engine, "Screamer-Killer")
        spell = self.add(session.engine, "Generic Flavor Trigger Big Spell", zone="hand")
        self.assert_whole_admission(session, "Screamer-Killer")
        self.assert_whole_admission(session, spell.printed_name)
        life = {seat: session.state.players[seat].life for seat in "ABCD"}
        action = self.ready(session, spell, {"C": 5})
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", {"action_id": action["id"], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        cast = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("semantic.target", self.resolve(session).kind)
        self.assertEqual(life, {seat: session.state.players[seat].life for seat in "ABCD"})
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", {"action_id": "choose", "targets": ["B"]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        choice = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.resolve(session)
        self.assertEqual(life["B"] - 5, session.state.players["B"].life)
        for seat in "ACD":
            self.assertEqual(life[seat], session.state.players[seat].life)
        self.assertEqual("battlefield", session.state.cards[spell.object_id].zone)
        self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
        self.replay(session, load=True)

    def test_original_squirrel_flavor_attack_creates_one_token_and_replays(self):
        session = self.session(334011)
        engine = session.engine
        source = self.add(engine, "The Unbeatable Squirrel Girl")
        self.assert_whole_admission(session, source.printed_name)
        engine.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.active_player = "A"
        session.state.started = True
        session.state.phase = "combat"
        session.state.step = "declare_attackers"
        session.state.phase_index = 5
        session.state.combat = CombatState()
        source.acquired_control_turn_count = -1
        engine._issue_attackers()
        self.checkpoint(session)
        attack = scenario.accepted_action(self, session.act, "pilot:A", {"a": "attack", "atk": {source.ref: "B"}})
        self.resolve(session)
        tokens = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.object_kind == "token"]
        self.assertEqual(1, len(tokens))
        data = engine._effective_card_data(tokens[0])
        self.assertEqual(("1", "1"), (data["power"], data["toughness"]))
        self.assertEqual(["G"], data["colors"])
        self.assertIn("Squirrel", data["type_line"])
        self.assertEqual("A", tokens[0].controller)
        self.replay(session, load=True)

    def test_original_screamer_flavor_keeps_cast_mana_value_predicate(self):
        session = self.session(334012)
        self.add(session.engine, "Screamer-Killer")
        spell = self.add(session.engine, "Generic Bound Mentor", zone="hand")
        self.assert_whole_admission(session, "Screamer-Killer")
        life = {seat: session.state.players[seat].life for seat in "ABCD"}
        action = self.ready(session, spell, {"C": 2})
        self.checkpoint(session)
        cast = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(life, {seat: session.state.players[seat].life for seat in "ABCD"})
        self.assertEqual("battlefield", session.state.cards[spell.object_id].zone)
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_original_squirrel_flavor_entry_creates_one_token_and_replays(self):
        session = self.session(334013)
        source = self.add(session.engine, "The Unbeatable Squirrel Girl", zone="hand")
        self.assert_whole_admission(session, source.printed_name)
        action = self.ready(session, source, {"C": 1, "G": 3})
        self.checkpoint(session)
        cast = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.resolve(session)
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        tokens = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.object_kind == "token"]
        self.assertEqual(1, len(tokens))
        data = session.engine._effective_card_data(tokens[0])
        self.assertEqual(("1", "1"), (data["power"], data["toughness"]))
        self.assertEqual(["G"], data["colors"])
        self.assertIn("Squirrel", data["type_line"])
        self.assertEqual("A", tokens[0].controller)
        self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual(0, session.state.players["A"].mana_pool.get("G", 0))
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()


class MainPhaseTriggerRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'main-phase.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/main-phase-trigger-cards.json'],path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Main phase', db=cls.db)
    tearDownClass = native_database_teardown()
    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Witnesses
    session=_Witnesses.session
    add=_Witnesses.add
    checkpoint=_Witnesses.checkpoint
    replay=_Witnesses.replay
    resolve=_Witnesses.resolve

    def boundary(self,s,seat,index):
        e=s.engine;e.permissions.invalidate_current();e.state.pending_decision=None;e.state.started=True
        e.state.active_player=seat;e.state.priority_passes=[];e.state.phase_index=index
        from quorune.engine import TURN_STEPS
        e.state.phase,e.state.step=TURN_STEPS[index];e._grant_priority(seat);e.pump();self.checkpoint(s)

    def pass_to_main(self,s,phase):
        for _ in range(24):
            if s.state.phase==phase and s.state.step=='main':return
            accepted=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(accepted.ok,accepted.summary)
        self.fail('Main phase boundary did not advance')

    def test_original_survivor_second_main_condition_and_controller_grid_replay(self):
        from quorune.engine import TURN_STEPS
        for seat,tapped in [('A',True),('A',False),('B',True)]:
            s=self.session(362001+int(tapped)+(seat=='B'));e=s.engine;source=self.add(e,'Cautious Survivor');source.tapped=tapped
            self.boundary(s,seat,TURN_STEPS.index(('combat','end_combat')));life=e.state.players['A'].life
            self.pass_to_main(s,'postcombat_main');self.resolve(s)
            self.assertEqual(life+(2 if seat=='A' and tapped else 0),e.state.players['A'].life)
            self.replay(s,load=True)

    def test_original_hulking_raptor_first_main_mana_is_triggered_and_excludes_second_phase(self):
        from quorune.engine import TURN_STEPS
        s=self.session(362006);e=s.engine;source=self.add(e,'Hulking Raptor')
        self.boundary(s,'A',TURN_STEPS.index(('beginning','draw')));self.pass_to_main(s,'precombat_main')
        self.assertEqual(0,e.state.players['A'].mana_pool['G']);self.assertEqual(1,len(e.state.stack))
        self.resolve(s);self.assertEqual(2,e.state.players['A'].mana_pool['G']);self.replay(s,load=True)
        self.boundary(s,'A',TURN_STEPS.index(('combat','end_combat')));self.pass_to_main(s,'postcombat_main')
        self.assertFalse(e.state.stack);self.assertEqual(0,e.state.players['A'].mana_pool['G']);self.replay(s,load=True)

    def test_original_four_knocks_first_main_private_draw_and_replay(self):
        from quorune.engine import TURN_STEPS
        s=self.session(362007);e=s.engine;source=self.add(e,'Four Knocks');source.counters['time']=4
        self.boundary(s,'A',TURN_STEPS.index(('beginning','draw')));hand=len(e.state.players['A'].zones['hand'])
        self.pass_to_main(s,'precombat_main');self.resolve(s)
        self.assertEqual(hand+1,len(e.state.players['A'].zones['hand']))
        projection=json.dumps(s.projector._snapshot('pilot:D'),sort_keys=True)
        for seat in 'ABC':
            for oid in e.state.players[seat].zones['hand']:self.assertNotIn(e.state.cards[oid].ref,projection)
        self.replay(s,load=True)

    def test_main_phase_schedule_omission_mutant_is_killed(self):
        from quorune.compiler import fixed_counter_trigger_nodes as owner
        original=owner._SCHEDULED_TRIGGER
        with patch.object(owner,'_SCHEDULED_TRIGGER',re.compile(r'(?!)')):
            with self.assertRaises(AssertionError):
                self.test_original_hulking_raptor_first_main_mana_is_triggered_and_excludes_second_phase()

    def test_fam_trigger_w2_vogar_and_long_feng_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        vogar_record = {
            "oracle_id": "1d704c2f-cd24-4a04-a51a-da7984dcd358",
            "name": "Vogar, Necropolis Tyrant",
            "mana_cost": "{3}{B}{B}",
            "cmc": 5.0,
            "type_line": "Legendary Creature \u2014 Zombie Giant",
            "oracle_text": (
                "Menace\n"
                "Whenever another creature dies during your turn, put a +1/+1 counter on Vogar.\n"
                "When Vogar dies, draw a card for each +1/+1 counter on it."
            ),
            "power": "4", "toughness": "4", "loyalty": None, "defense": None,
            "colors": ["B"], "color_identity": ["B"], "keywords": ["Menace"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2022-10-14",
        }
        long_feng_record = {
            "oracle_id": "9bf9fe83-b0df-4ef8-ac54-c0d223d4e410",
            "name": "Long Feng, Grand Secretariat",
            "mana_cost": "{1}{B/G}{B/G}",
            "cmc": 3.0,
            "type_line": "Legendary Creature \u2014 Human Advisor",
            "oracle_text": (
                "Whenever another creature you control or a land you control is put into a graveyard "
                "from the battlefield, put a +1/+1 counter on target creature you control."
            ),
            "power": "2", "toughness": "3", "loyalty": None, "defense": None,
            "colors": ["B", "G"], "color_identity": ["B", "G"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2025-11-21",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fixture_json = Path(tmp) / "vogar-long-feng.json"
            fixture_json.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data",
                "schema_version": 1,
                "cards": [vogar_record, long_feng_record],
                "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "vogar-long-feng.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fixture_json,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                for name in ("Vogar, Necropolis Tyrant", "Long Feng, Grand Secretariat"):
                    rec = local_db.lookup(name)
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                    prog = compile_best_available_card_program(
                        local_db, rec, semantic_registry=SemanticRegistry(),
                        capability_registry=self.registry, capability_profile="commander_review",
                    )
                    binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                    self.assertTrue(binding["strict_capability_ready"], (name, binding))
                    self.assertEqual("capability_closed", binding["trust_basis"], name)
                    self.assertEqual([], binding["blockers"], name)

                # Fail-closed negative checks for unsupported during-your-turn modifiers.
                vogar_orig = local_db.lookup("Vogar, Necropolis Tyrant")
                for bad in (
                    "Whenever a creature you control dies during your turn",
                    "Whenever a nontoken creature dies during your turn",
                ):
                    malformed = replace(
                        vogar_orig,
                        oracle_text=vogar_orig.oracle_text.replace("Whenever another creature dies during your turn", bad),
                    )
                    self.assertNotEqual("exact", compile_oracle_card(malformed, capability_registry=self.registry).status, bad)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def move_to_gy(session, *oids):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        for oid in oids:
                            eng.move_card(oid, "graveyard", semantic_events=True)
                        eng.pump()

                    # --- Vogar live behavioral test ---
                    vs = self.session(362901)
                    ve = vs.engine
                    register_generated_programs(
                        local_db, ve.semantics, (vogar_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    vogar = self.add(ve, "Vogar, Necropolis Tyrant")
                    victim_b = self.add(ve, "Generic Bound Body", seat="B", ref="victim-b")
                    victim_a = self.add(ve, "Generic Bound Body", seat="A", ref="victim-a")
                    # Opponent B's turn: creature dying must NOT trigger Vogar.
                    self.boundary(vs, "B", main_step)
                    move_to_gy(vs, victim_b.object_id)
                    self.assertEqual([], ve.state.stack)
                    self.assertEqual({}, vogar.counters)
                    # Controller A's turn: another creature dying DOES trigger Vogar.
                    self.boundary(vs, "A", main_step)
                    move_to_gy(vs, victim_a.object_id)
                    self.assertEqual(1, len(ve.state.stack))
                    self.checkpoint(vs)
                    self.assertIsNone(self.resolve(vs))
                    self.assertEqual({"+1/+1": 1}, vogar.counters)
                    self.replay(vs, load=True)
                    # Vogar itself dying does NOT trigger its +1/+1 ability; it triggers its draw-1 ability.
                    hand_before = len(ve.state.players["A"].zones["hand"])
                    move_to_gy(vs, vogar.object_id)
                    self.assertEqual(1, len(ve.state.stack))
                    self.checkpoint(vs)
                    self.assertIsNone(self.resolve(vs))
                    self.assertEqual(hand_before + 1, len(ve.state.players["A"].zones["hand"]))
                    self.replay(vs, load=True)

                    # --- Long Feng live behavioral test ---
                    ls = self.session(362902)
                    le = ls.engine
                    long_orig = local_db.lookup("Long Feng, Grand Secretariat")
                    register_generated_programs(
                        local_db, le.semantics, (long_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    lf = self.add(le, "Long Feng, Grand Secretariat")
                    opp_body = self.add(le, "Generic Bound Body", seat="B", ref="opp-body")
                    opp_land = self.add(le, "Generic Bound Plains", seat="B", ref="opp-land")
                    own_body = self.add(le, "Generic Bound Body", seat="A", ref="own-body")
                    own_land = self.add(le, "Generic Bound Plains", seat="A", ref="own-land")
                    # Opponent's creature and land dying must NOT trigger Long Feng.
                    self.boundary(ls, "A", main_step)
                    move_to_gy(ls, opp_body.object_id, opp_land.object_id)
                    self.assertEqual([], le.state.stack)
                    # Own non-source creature dying triggers Long Feng -> target lf -> +1/+1 counter.
                    move_to_gy(ls, own_body.object_id)
                    self.assertEqual(1, len(le.state.stack))
                    self.checkpoint(ls)
                    if le.state.pending_decision and le.state.pending_decision.kind == "semantic.target":
                        res = ls.act("pilot:A", {"action_id": "choose", "targets": [lf.ref]})
                        self.assertTrue(res.ok, res.summary)
                    self.assertIsNone(self.resolve(ls))
                    self.assertEqual({"+1/+1": 1}, lf.counters)
                    self.replay(ls, load=True)
                    # Own land put into graveyard triggers Long Feng -> target lf -> 2nd +1/+1 counter.
                    move_to_gy(ls, own_land.object_id)
                    self.assertEqual(1, len(le.state.stack))
                    self.checkpoint(ls)
                    if le.state.pending_decision and le.state.pending_decision.kind == "semantic.target":
                        res = ls.act("pilot:A", {"action_id": "choose", "targets": [lf.ref]})
                        self.assertTrue(res.ok, res.summary)
                    self.assertIsNone(self.resolve(ls))
                    self.assertEqual({"+1/+1": 2}, lf.counters)
                    self.replay(ls, load=True)
                    # Long Feng itself dying does NOT trigger itself.
                    move_to_gy(ls, lf.object_id)
                    self.assertEqual([], le.state.stack)
            finally:
                local_db.close()

    def test_fam_trigger_w3_endless_evil_and_starfleet_security_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        endless_record = {
            "oracle_id": "2c8d8b7b-6e8a-4e21-9b34-1f4d3f22b901",
            "name": "Endless Evil",
            "mana_cost": "{2}{U}",
            "cmc": 3.0,
            "type_line": "Enchantment \u2014 Aura",
            "oracle_text": (
                "Enchant creature you control\n"
                "At the beginning of your upkeep, create a token that's a copy of enchanted creature, except the token is 1/1.\n"
                "When enchanted creature dies, if that creature was a Horror, return this card to its owner's hand."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": ["U"], "color_identity": ["U"], "keywords": ["Enchant"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2022-06-10",
        }
        starfleet_record = {
            "oracle_id": "5f0d92a4-8c42-4b67-a1e9-8f3c6a91d202",
            "name": "Starfleet Security",
            "mana_cost": "{1}{R}",
            "cmc": 2.0,
            "type_line": "Creature \u2014 Human Officer",
            "oracle_text": (
                "Haste\n"
                "When this creature dies during your turn, investigate. "
                "(Create a Clue token. It's an artifact with \"{2}, Sacrifice this token: Draw a card.\")"
            ),
            "power": "2", "toughness": "2", "loyalty": None, "defense": None,
            "colors": ["R"], "color_identity": ["R"], "keywords": ["Haste"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2026-08-01",
        }
        horror_record = {
            "oracle_id": "9a1c3f11-44f2-4a99-8c12-112233445566",
            "name": "Fixture Bound Horror",
            "mana_cost": "{1}{B}",
            "cmc": 2.0,
            "type_line": "Creature \u2014 Horror",
            "oracle_text": "",
            "power": "2", "toughness": "2", "loyalty": None, "defense": None,
            "colors": ["B"], "color_identity": ["B"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2022-06-10",
        }

        with tempfile.TemporaryDirectory() as tmp:
            fixture_json = Path(tmp) / "w3-cards.json"
            fixture_json.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data",
                "schema_version": 1,
                "cards": [endless_record, starfleet_record, horror_record],
                "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "w3-cards.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fixture_json,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                for name in ("Endless Evil", "Starfleet Security"):
                    rec = local_db.lookup(name)
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                    prog = compile_best_available_card_program(
                        local_db, rec, semantic_registry=SemanticRegistry(),
                        capability_registry=self.registry, capability_profile="commander_review",
                    )
                    binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                    self.assertTrue(binding["strict_capability_ready"], (name, binding))
                    self.assertEqual("capability_closed", binding["trust_basis"], name)
                    self.assertEqual([], binding["blockers"], name)

                endless_orig = local_db.lookup("Endless Evil")
                starfleet_orig = local_db.lookup("Starfleet Security")
                # Fail-closed negative checks.
                for bad in (
                    "When enchanted creature dies, if that creature was an Horror, return this card to its owner's hand.",
                    "When enchanted creature dies, if that creature was a Notarealsubtype, return this card to its owner's hand.",
                ):
                    malformed = replace(
                        endless_orig,
                        oracle_text=endless_orig.oracle_text.replace(
                            "When enchanted creature dies, if that creature was a Horror, return this card to its owner's hand.",
                            bad,
                        ),
                    )
                    self.assertNotEqual("exact", compile_oracle_card(malformed, capability_registry=self.registry).status, bad)
                malformed_sf = replace(
                    starfleet_orig,
                    oracle_text="Haste\nWhen this creature enters during your turn, investigate.",
                )
                self.assertNotEqual("exact", compile_oracle_card(malformed_sf, capability_registry=self.registry).status)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def move_to_gy(session, *oids):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        for oid in oids:
                            eng.move_card(oid, "graveyard", semantic_events=True)
                        eng.pump()

                    def clue_count(eng, seat="A"):
                        return sum(
                            1 for oid in eng.state.players[seat].zones["battlefield"]
                            if eng.state.cards[oid].printed_name == "Clue Token"
                        )

                    # --- Endless Evil live behavioral test (non-Horror vs Horror) ---
                    es = self.session(363001)
                    ee = es.engine
                    register_generated_programs(
                        local_db, ee.semantics, (endless_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(es, "A", main_step)
                    human = self.add(ee, "Generic Bound Body", seat="A", ref="human-host")
                    aura_non = self.add(ee, "Endless Evil", seat="A", ref="endless-non")
                    aura_non.attached_to = human.object_id
                    human.attachments.append(aura_non.object_id)
                    move_to_gy(es, human.object_id)
                    self.assertEqual([], ee.state.stack)
                    self.assertEqual("graveyard", aura_non.zone)

                    horror = self.add(ee, "Fixture Bound Horror", seat="A", ref="horror-host")
                    aura_yes = self.add(ee, "Endless Evil", seat="A", ref="endless-yes")
                    aura_yes.attached_to = horror.object_id
                    horror.attachments.append(aura_yes.object_id)
                    move_to_gy(es, horror.object_id)
                    self.assertEqual(1, len(ee.state.stack))
                    self.checkpoint(es)
                    self.assertIsNone(self.resolve(es))
                    self.assertEqual("hand", aura_yes.zone)
                    self.replay(es, load=True)

                    # --- Starfleet Security live behavioral test (off-turn vs on-turn) ---
                    ss = self.session(363002)
                    se = ss.engine
                    register_generated_programs(
                        local_db, se.semantics, (starfleet_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    sf_off = self.add(se, "Starfleet Security", seat="A", ref="sf-off")
                    sf_on = self.add(se, "Starfleet Security", seat="A", ref="sf-on")
                    self.boundary(ss, "B", main_step)
                    move_to_gy(ss, sf_off.object_id)
                    self.assertEqual([], se.state.stack)
                    self.assertEqual(0, clue_count(se))

                    self.boundary(ss, "A", main_step)
                    move_to_gy(ss, sf_on.object_id)
                    self.assertEqual(1, len(se.state.stack))
                    self.checkpoint(ss)
                    self.assertIsNone(self.resolve(ss))
                    self.assertEqual(1, clue_count(se))
                    self.replay(ss, load=True)
            finally:
                local_db.close()

    def test_fam_trigger_w4_nested_ghoul_and_dunedain_rangers_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.ring_state import player_controls_ring_bearer
        from quorune.semantics import SemanticRegistry

        ghoul_record = {
            "oracle_id": "c7f19f83-6a1b-4449-9b48-3c8a5e0a3101",
            "name": "Nested Ghoul",
            "mana_cost": "{3}{B}{B}",
            "cmc": 5.0,
            "type_line": "Creature \u2014 Phyrexian Zombie Warrior",
            "oracle_text": "Whenever a source deals damage to this creature, create a 2/2 black Phyrexian Zombie creature token.",
            "power": "4", "toughness": "2", "loyalty": None, "defense": None,
            "colors": ["B"], "color_identity": ["B"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2011-02-04",
        }
        rangers_record = {
            "oracle_id": "a9d0b1e2-1357-4c9a-9f88-223344556677",
            "name": "D\u00fanedain Rangers",
            "mana_cost": "{3}{G}",
            "cmc": 4.0,
            "type_line": "Creature \u2014 Human Ranger",
            "oracle_text": "Landfall \u2014 Whenever a land you control enters, if you don't control a Ring-bearer, the Ring tempts you.",
            "power": "4", "toughness": "4", "loyalty": None, "defense": None,
            "colors": ["G"], "color_identity": ["G"], "keywords": ["Landfall"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2023-06-23",
        }

        with tempfile.TemporaryDirectory() as tmp:
            fixture_json = Path(tmp) / "w4-cards.json"
            fixture_json.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data",
                "schema_version": 1,
                "cards": [ghoul_record, rangers_record],
                "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "w4-cards.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fixture_json,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                for name in ("Nested Ghoul", "D\u00fanedain Rangers"):
                    rec = local_db.lookup(name)
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                    prog = compile_best_available_card_program(
                        local_db, rec, semantic_registry=SemanticRegistry(),
                        capability_registry=self.registry, capability_profile="commander_review",
                    )
                    binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                    self.assertTrue(binding["strict_capability_ready"], (name, binding))
                    self.assertEqual("capability_closed", binding["trust_basis"], name)
                    self.assertEqual([], binding["blockers"], name)

                ghoul_orig = local_db.lookup("Nested Ghoul")
                rangers_orig = local_db.lookup("D\u00fanedain Rangers")
                # Negative fail-closed checks.
                bad_ghoul = replace(
                    ghoul_orig,
                    oracle_text="Whenever a source deals damage to this creature, that source's controller mills that many cards.",
                )
                self.assertNotEqual("exact", compile_oracle_card(bad_ghoul, capability_registry=self.registry).status)
                bad_rangers = replace(
                    rangers_orig,
                    oracle_text="Landfall \u2014 Whenever a land you control enters, if you control a Ring-bearer, the Ring tempts you.",
                )
                self.assertNotEqual("exact", compile_oracle_card(bad_rangers, capability_registry=self.registry).status)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    # --- Nested Ghoul live behavioral test ---
                    gs = self.session(364001)
                    ge = gs.engine
                    register_generated_programs(
                        local_db, ge.semantics, (ghoul_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(gs, "A", main_step)
                    ghoul = self.add(ge, "Nested Ghoul", seat="A", ref="nested-ghoul")
                    dealer = self.add(ge, "Generic Bound Body", seat="B", ref="damage-source")
                    bf_before = len(ge.state.players["A"].zones["battlefield"])
                    ge.permissions.invalidate_current()
                    ge.state.pending_decision = None
                    ge.state.priority_player = None
                    from quorune.effect_runtime.damage_life_and_turns import _apply_damage
                    _apply_damage(
                        ge,
                        {"op": "damage", "source": dealer.ref, "target": ghoul.ref, "amount": 1},
                        actor="B",
                        operation="damage",
                        reason="test damage",
                    )
                    ge.pump()
                    self.assertEqual(1, len(ge.state.stack))
                    self.checkpoint(gs)
                    self.assertIsNone(self.resolve(gs))
                    self.assertEqual(bf_before + 1, len(ge.state.players["A"].zones["battlefield"]))
                    created = [
                        ge.state.cards[oid]
                        for oid in ge.state.players["A"].zones["battlefield"]
                        if oid not in {ghoul.object_id}
                    ]
                    self.assertEqual(1, len(created))
                    self.assertIn("Zombie", created[0].printed_name)
                    self.replay(gs, load=True)

                    # --- Dúnedain Rangers live behavioral test ---
                    rs = self.session(364002)
                    re_eng = rs.engine
                    register_generated_programs(
                        local_db, re_eng.semantics, (rangers_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(rs, "A", main_step)
                    rangers = self.add(re_eng, "D\u00fanedain Rangers", seat="A", ref="dunedain-rangers")
                    land_1 = self.add(re_eng, "Generic Bound Plains", seat="A", zone="hand", ref="land-1")
                    land_2 = self.add(re_eng, "Generic Bound Plains", seat="A", zone="hand", ref="land-2")
                    self.assertFalse(player_controls_ring_bearer(re_eng.state, "A"))

                    def enter_land(card_obj):
                        re_eng.permissions.invalidate_current()
                        re_eng.state.pending_decision = None
                        re_eng.state.priority_player = None
                        re_eng.move_card(card_obj.object_id, "battlefield", semantic_events=True)
                        re_eng.pump()

                    # First land enters while A controls NO Ring-bearer -> triggers!
                    enter_land(land_1)
                    self.assertEqual(1, len(re_eng.state.stack))
                    self.checkpoint(rs)
                    self.resolve(rs)
                    if re_eng.state.pending_decision and re_eng.state.pending_decision.kind != "priority":
                        res = rs.act("pilot:A", {"action_id": "choose", "objects": [rangers.ref]})
                        self.assertTrue(res.ok, res.summary)
                    self.assertTrue(player_controls_ring_bearer(re_eng.state, "A"))
                    self.replay(rs, load=True)

                    # Second land enters while A controls a Ring-bearer -> must NOT trigger!
                    enter_land(land_2)
                    self.assertEqual([], re_eng.state.stack)
                    self.checkpoint(rs)
                    self.replay(rs, load=True)
            finally:
                local_db.close()

    def test_p1_w6_planar_void_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.discarded_card_exile import discarded_card_exile_runtime_dependencies
        from quorune.semantics import SemanticRegistry

        void_record = {
            "oracle_id": "2c8d8b7b-6e8a-4e21-9b34-1f4d3f22b144",
            "name": "Planar Void",
            "mana_cost": "{B}",
            "cmc": 1.0,
            "type_line": "Enchantment",
            "oracle_text": "Whenever another card is put into a graveyard from anywhere, exile that card.",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": ["B"], "color_identity": ["B"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "1998-10-12",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w6.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [void_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w6.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                void_orig = local_db.lookup("Planar Void")
                ir = compile_oracle_card(void_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, void_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                # Fail-closed negative check: wrong event rejected by runtime dependency validator.
                from types import SimpleNamespace
                from quorune.rules.discarded_card_exile import graveyard_arrival_exile_effect
                bad_prog = SimpleNamespace(
                    event="creature.dies", active_zone="battlefield",
                    effects=(graveyard_arrival_exile_effect(),),
                    target_schema=None, cost_schema=None, handlers=(), trigger_limit=None,
                )
                with self.assertRaises(ValueError):
                    discarded_card_exile_runtime_dependencies(bad_prog)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def move_to_gy(session, card_obj):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        eng.move_card(card_obj.object_id, "graveyard", semantic_events=True)
                        eng.pump()

                    s = self.session(366001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (void_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    pvoid = self.add(eng, "Planar Void", seat="A", ref="planar-void")
                    body_a = self.add(eng, "Generic Bound Body", seat="A", ref="body-a")
                    body_b = self.add(eng, "Generic Bound Body", seat="B", zone="library", ref="body-b")
                    body_lki = self.add(eng, "Generic Bound Body", seat="A", zone="hand", ref="body-lki")

                    # 1. Battlefield -> graveyard (own card) triggers Planar Void -> exiles.
                    move_to_gy(s, body_a)
                    self.assertEqual(1, len(eng.state.stack))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("exile", body_a.zone)
                    self.replay(s, load=True)

                    # 2. Library -> graveyard (opponent card) triggers Planar Void -> exiles.
                    move_to_gy(s, body_b)
                    self.assertEqual(1, len(eng.state.stack))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("exile", body_b.zone)
                    self.replay(s, load=True)

                    # 3. CR 400.7: card leaves graveyard before trigger resolves -> stays in hand, NOT exiled.
                    move_to_gy(s, body_lki)
                    self.assertEqual(1, len(eng.state.stack))
                    eng.move_card(body_lki.object_id, "hand", semantic_events=False)
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("hand", body_lki.zone)
                    self.replay(s, load=True)

                    # 4. Self-exclusion: Planar Void itself going to graveyard does NOT trigger itself.
                    move_to_gy(s, pvoid)
                    self.assertEqual([], eng.state.stack)
                    self.assertEqual("graveyard", pvoid.zone)
                    self.checkpoint(s)
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w7_anje_falkenrath_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry
        from quorune.zone_transition_model import ZoneTransitionKind

        anje_record = {
            "oracle_id": "2385f993-1c4f-4689-a26e-f78f3c6a0076",
            "name": "Anje Falkenrath",
            "mana_cost": "{1}{B}{R}",
            "cmc": 3.0,
            "type_line": "Legendary Creature \u2014 Vampire",
            "oracle_text": (
                "Haste\n"
                "{T}, Discard a card: Draw a card.\n"
                "Whenever you discard a card, if it has madness, untap Anje Falkenrath."
            ),
            "power": "1", "toughness": "3", "loyalty": None, "defense": None,
            "colors": ["B", "R"], "color_identity": ["B", "R"], "keywords": ["Haste"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2019-08-23",
        }
        madness_record = {
            "oracle_id": "44444444-5555-6666-7777-888888880076",
            "name": "Fixture Madness Spell",
            "mana_cost": "{1}{R}",
            "cmc": 2.0,
            "type_line": "Sorcery",
            "oracle_text": "Madness {R}",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": ["R"], "color_identity": ["R"], "keywords": ["Madness"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2019-08-23",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w7.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [anje_record, madness_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w7.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                anje_orig = local_db.lookup("Anje Falkenrath")
                ir = compile_oracle_card(anje_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, anje_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                # Fail-closed negative checks.
                for bad in (
                    "Whenever you discard a card, if it has cycling, untap Anje Falkenrath.",
                    "Whenever an opponent discards a card, if it has madness, untap Anje Falkenrath.",
                ):
                    malformed = replace(
                        anje_orig,
                        oracle_text=anje_orig.oracle_text.replace(
                            "Whenever you discard a card, if it has madness, untap Anje Falkenrath.", bad,
                        ),
                    )
                    self.assertNotEqual("exact", compile_oracle_card(malformed, capability_registry=self.registry).status, bad)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def discard_card(session, card_obj):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        eng.move_card(
                            card_obj.object_id, "graveyard",
                            semantic_events=True, transition_kind=ZoneTransitionKind.DISCARD,
                        )
                        eng.pump()

                    s = self.session(367001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (anje_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    anje = self.add(eng, "Anje Falkenrath", seat="A", ref="anje")
                    anje.tapped = True
                    plain = self.add(eng, "Generic Bound Body", seat="A", zone="hand", ref="plain-card")
                    mad_a = self.add(eng, "Fixture Madness Spell", seat="A", zone="hand", ref="mad-a")
                    mad_b = self.add(eng, "Fixture Madness Spell", seat="B", zone="hand", ref="mad-b")

                    def anje_triggers():
                        return [item for item in eng.state.stack if item.source_object_id == anje.object_id]

                    # Non-madness discard by A does NOT trigger Anje.
                    discard_card(s, plain)
                    self.assertEqual([], anje_triggers())
                    self.assertTrue(anje.tapped)

                    # Madness discard by opponent B triggers B's Madness, NOT Anje.
                    discard_card(s, mad_b)
                    self.assertEqual([], anje_triggers())
                    self.assertTrue(anje.tapped)

                    # Madness discard by controller A queues BOTH A's Madness and Anje's trigger (CR 603.3b).
                    discard_card(s, mad_a)
                    self.assertEqual("exile", mad_a.zone)
                    self.checkpoint(s)
                    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "trigger.order":
                        order_payload = eng.state.pending_decision.payload_by_actor["A"]
                        items = order_payload["triggers"]
                        # Order bottom-to-top: Anje trigger last so it sits on top and resolves first.
                        ordered = sorted(items, key=lambda it: "Anje" in it["label"])
                        res = s.act("pilot:A", {"action_id": "order", "order": [it["id"] for it in ordered]})
                        self.assertTrue(res.ok, (res.summary, order_payload))
                    self.assertEqual(1, len(anje_triggers()), eng.state.stack)
                    # Resolve top-of-stack triggers until Anje is untapped (decline Madness if prompted).
                    for _ in range(10):
                        if not anje.tapped:
                            break
                        dec = eng.state.pending_decision
                        if dec is not None and dec.kind != "priority":
                            res = s.act("pilot:A", {"action_id": "choose", "choice": False})
                            if not res.ok:
                                res = s.act("pilot:A", {"action_id": "pass"})
                            self.assertTrue(res.ok, (res.summary, dec.kind, dec.payload_by_actor))
                        else:
                            self.resolve(s)
                    self.assertFalse(anje.tapped)
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w8_ghyrson_starn_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.effect_runtime.damage_life_and_turns import _apply_damage
        from quorune.errors import GameRuleError
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        ghyrson_record = {
            "oracle_id": "2c8d8b7b-6e8a-4e21-9b34-1f4d3f22b112",
            "name": "Ghyrson Starn, Kelermorph",
            "mana_cost": "{1}{U}{R}",
            "cmc": 3.0,
            "type_line": "Legendary Creature \u2014 Tyranid Human",
            "oracle_text": (
                "Ward {2} (Whenever this creature becomes the target of a spell or ability an opponent controls, counter it unless that player pays {2}.)\n"
                "Three Autostubs \u2014 Whenever another source you control deals exactly 1 damage to a permanent or player, "
                "Ghyrson Starn deals 2 damage to that permanent or player."
            ),
            "power": "3", "toughness": "2", "loyalty": None, "defense": None,
            "colors": ["U", "R"], "color_identity": ["U", "R"], "keywords": ["Ward"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2022-10-07",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w8.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [ghyrson_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w8.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                ghyrson_orig = local_db.lookup("Ghyrson Starn, Kelermorph")
                ir = compile_oracle_card(ghyrson_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, ghyrson_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                # Fail-closed negative compiler checks.
                for bad in ("exactly 2 damage", "that permanent or player's controller"):
                    bad_text = ghyrson_orig.oracle_text.replace(
                        "exactly 1 damage" if "2 damage" in bad else "that permanent or player", bad,
                    )
                    self.assertNotEqual("exact", compile_oracle_card(replace(ghyrson_orig, oracle_text=bad_text), capability_registry=self.registry).status, bad)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def hit(session, src_obj, target_ref, amount, actor="A"):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        _apply_damage(
                            eng,
                            {"op": "damage", "source": src_obj.ref, "target": target_ref, "amount": amount},
                            actor=actor, operation="damage", reason="test damage",
                        )
                        eng.pump()

                    s = self.session(368001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (ghyrson_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    ghyrson = self.add(eng, "Ghyrson Starn, Kelermorph", seat="A", ref="ghyrson")
                    ally = self.add(eng, "Generic Bound Body", seat="A", ref="ally-pinger")
                    opp_src = self.add(eng, "Generic Bound Body", seat="B", ref="opp-pinger")
                    victim = self.add(eng, "Generic Bound Body", seat="B", ref="victim-body")
                    # Malformed version guard.
                    with self.assertRaises(GameRuleError):
                        _apply_damage(
                            eng,
                            {"op": "damage", "source": ghyrson.ref, "target": "B", "amount": 2,
                             "exact_damage_recipient_v1": 2, "target_kind": "player"},
                            actor="A", operation="damage", reason="bad",
                        )

                    # 1. Ally deals 2 damage to B -> does NOT trigger Ghyrson.
                    hit(s, ally, "B", 2, actor="A")
                    self.assertEqual([], eng.state.stack)
                    # 2. Opponent's source deals 1 damage to C -> does NOT trigger Ghyrson.
                    hit(s, opp_src, "C", 1, actor="B")
                    self.assertEqual([], eng.state.stack)
                    # 3. Ghyrson itself deals 1 damage to B -> does NOT trigger itself.
                    hit(s, ghyrson, "B", 1, actor="A")
                    self.assertEqual([], eng.state.stack)

                    # 4. Ally deals 1 damage to player B -> triggers Ghyrson for 2 more damage (3 total).
                    life_b = eng.state.players["B"].life
                    hit(s, ally, "B", 1, actor="A")
                    self.assertEqual(1, len(eng.state.stack))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(life_b - 3, eng.state.players["B"].life)
                    self.replay(s, load=True)

                    # 5. Ally deals 1 damage to creature -> triggers Ghyrson for 2 more damage (3 marked total).
                    hit(s, ally, victim.ref, 1, actor="A")
                    self.assertEqual(1, len(eng.state.stack))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(3, victim.marked_damage)
                    self.replay(s, load=True)

                    # 6. CR 400.7: victim leaves battlefield before trigger resolves -> 0 extra damage, no crash.
                    hit(s, ally, victim.ref, 1, actor="A")
                    self.assertEqual(1, len(eng.state.stack))
                    eng.move_card(victim.object_id, "hand", semantic_events=False)
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("hand", victim.zone)
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w9_undercover_butler_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.model import CombatState
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        butler_record = {
            "oracle_id": "7a1d0f9b-88c1-4432-9912-001122334459",
            "name": "Undercover Butler",
            "mana_cost": "{1}{U}",
            "cmc": 2.0,
            "type_line": "Creature \u2014 Human Rogue",
            "oracle_text": (
                "Whenever this creature attacks the player with the most life or tied for most life, "
                "it can't be blocked this turn."
            ),
            "power": "2", "toughness": "2", "loyalty": None, "defense": None,
            "colors": ["U"], "color_identity": ["U"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2026-03-01",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w9.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [butler_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w9.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                butler_orig = local_db.lookup("Undercover Butler")
                ir = compile_oracle_card(butler_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, butler_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                for bad in ("least life", "next turn"):
                    bad_text = butler_orig.oracle_text.replace("most life" if "least" in bad else "this turn", bad)
                    self.assertNotEqual("exact", compile_oracle_card(replace(butler_orig, oracle_text=bad_text), capability_registry=self.registry).status, bad)

                with patch.object(self, "db", local_db):
                    def run_attack(seed, life_map, defender_seat):
                        s = self.session(seed)
                        e = s.engine
                        register_generated_programs(
                            local_db, e.semantics, (butler_orig,),
                            trust_level="trusted", capability_registry=self.registry,
                            capability_profile="commander_review",
                            promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                        )
                        butler = self.add(e, "Undercover Butler", seat="A", ref="butler")
                        butler.acquired_control_turn_count = -1
                        for seat, life in life_map.items():
                            s.state.players[seat].life = life
                        s.state.started = True
                        s.state.active_player = "A"
                        s.state.phase = "combat"
                        s.state.step = "declare_attackers"
                        s.state.phase_index = 5
                        s.state.combat = CombatState()
                        e._issue_attackers()
                        self.checkpoint(s)
                        accepted = s.act("pilot:A", {"action_id": "attack", "attackers": {butler.ref: defender_seat}})
                        self.assertTrue(accepted.ok, accepted.summary)
                        return s, e, butler

                    # 1. C (30) is NOT most life when A=40, B=40 -> must NOT trigger.
                    s1, e1, _ = run_attack(369001, {"A": 40, "B": 40, "C": 30, "D": 20}, "C")
                    self.assertEqual([], e1.state.stack)
                    self.replay(s1, load=True)

                    # 2. B (40) is tied for most life with A (40) -> triggers -> unblockable this turn!
                    s2, e2, b2 = run_attack(369002, {"A": 40, "B": 40, "C": 30, "D": 20}, "B")
                    self.assertEqual(1, len(e2.state.stack))
                    self.checkpoint(s2)
                    self.assertIsNone(self.resolve(s2))
                    # Verify unblockable restriction actually attached to Butler.
                    self.assertTrue(any(
                        any(row.object_id == b2.object_id for row in getattr(effect, "locked_objects", ()))
                        and "unblockable" in str(getattr(getattr(effect, "restriction", None), "template_id", ""))
                        for effect in e2.state.continuous_effects
                    ), e2.state.continuous_effects)
                    self.replay(s2, load=True)

                    # 3. B (40) is strictly below controller A (50) -> must NOT trigger!
                    s3, e3, _ = run_attack(369003, {"A": 50, "B": 40, "C": 30, "D": 20}, "B")
                    self.assertEqual([], e3.state.stack)
                    self.replay(s3, load=True)
            finally:
                local_db.close()

    def test_p1_w10_glasskite_kira_cub_cluster_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.model import StackItem
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.target_announcements import TargetAnnouncement, TARGET_ANNOUNCEMENT_EVENT
        from quorune.semantics import SemanticRegistry

        cards = [
            {
                "oracle_id": "6f8a9b10-1122-4334-9556-001122334158",
                "name": "Shimmering Glasskite",
                "mana_cost": "{3}{U}", "cmc": 4.0,
                "type_line": "Creature \u2014 Spirit",
                "oracle_text": (
                    "Flying\n"
                    "Whenever this creature becomes the target of a spell or ability for the first time each turn, "
                    "counter that spell or ability."
                ),
                "power": "2", "toughness": "3", "loyalty": None, "defense": None,
                "colors": ["U"], "color_identity": ["U"], "keywords": ["Flying"], "produced_mana": [],
                "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2005-02-04",
            },
            {
                "oracle_id": "6f8a9b10-1122-4334-9556-001122334159",
                "name": "Jetting Glasskite",
                "mana_cost": "{4}{U}{U}", "cmc": 6.0,
                "type_line": "Creature \u2014 Spirit",
                "oracle_text": (
                    "Flying\n"
                    "Whenever this creature becomes the target of a spell or ability for the first time each turn, "
                    "counter that spell or ability."
                ),
                "power": "4", "toughness": "4", "loyalty": None, "defense": None,
                "colors": ["U"], "color_identity": ["U"], "keywords": ["Flying"], "produced_mana": [],
                "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2005-02-04",
            },
            {
                "oracle_id": "6f8a9b10-1122-4334-9556-001122334160",
                "name": "Glyph Keeper",
                "mana_cost": "{3}{U}{U}", "cmc": 5.0,
                "type_line": "Creature \u2014 Sphinx",
                "oracle_text": (
                    "Flying\n"
                    "Whenever this creature becomes the target of a spell or ability for the first time each turn, "
                    "counter that spell or ability.\n"
                    "Embalm {5}{U}{U} ({5}{U}{U}, Exile this card from your graveyard: Create a token that's a copy of it, "
                    "except it's a white Zombie Sphinx with no mana cost. Embalm only as a sorcery.)"
                ),
                "power": "5", "toughness": "3", "loyalty": None, "defense": None,
                "colors": ["U"], "color_identity": ["U"], "keywords": ["Flying", "Embalm"], "produced_mana": [],
                "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2017-04-28",
            },
            {
                "oracle_id": "6f8a9b10-1122-4334-9556-001122334161",
                "name": "Angelic Cub",
                "mana_cost": "{1}{W}", "cmc": 2.0,
                "type_line": "Creature \u2014 Cat Angel",
                "oracle_text": (
                    "Whenever this creature becomes the target of a spell or ability for the first time each turn, "
                    "put a +1/+1 counter on it.\n"
                    "As long as this creature has three or more +1/+1 counters on it, it has flying."
                ),
                "power": "1", "toughness": "1", "loyalty": None, "defense": None,
                "colors": ["W"], "color_identity": ["W"], "keywords": [], "produced_mana": [],
                "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2024-06-14",
            },
            {
                "oracle_id": "6f8a9b10-1122-4334-9556-001122334162",
                "name": "Kira, Great Glass-Spinner",
                "mana_cost": "{1}{U}{U}", "cmc": 3.0,
                "type_line": "Legendary Creature \u2014 Spirit",
                "oracle_text": (
                    "Flying\n"
                    'Creatures you control have "Whenever this creature becomes the target of a spell or ability '
                    'for the first time each turn, counter that spell or ability."'
                ),
                "power": "2", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["U"], "color_identity": ["U"], "keywords": ["Flying"], "produced_mana": [],
                "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2005-02-04",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w10.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": cards, "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w10.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                for row in cards:
                    rec = local_db.lookup(row["name"])
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, (row["name"], ir.material_residuals))
                    prog = compile_best_available_card_program(
                        local_db, rec, semantic_registry=SemanticRegistry(),
                        capability_registry=self.registry, capability_profile="commander_review",
                    )
                    binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                    self.assertTrue(binding["strict_capability_ready"], (row["name"], binding))
                    self.assertEqual("capability_closed", binding["trust_basis"], row["name"])
                    self.assertEqual([], binding["blockers"], row["name"])

                gk_orig = local_db.lookup("Shimmering Glasskite")
                cub_orig = local_db.lookup("Angelic Cub")
                for bad in ("for the second time each turn, counter", "for the first time each turn, draw a card."):
                    bad_text = gk_orig.oracle_text.replace(
                        "for the first time each turn, counter" if "second" in bad else "for the first time each turn, counter that spell or ability.",
                        bad,
                    )
                    self.assertNotEqual("exact", compile_oracle_card(replace(gk_orig, oracle_text=bad_text), capability_registry=self.registry).status, bad)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def target_card(session, target_obj, stack_ref, stack_kind="activated_ability"):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        item = StackItem(
                            stack_id=f"test-{stack_ref}-{eng.state.turn_sequence}",
                            ref=stack_ref, kind=stack_kind, controller="B",
                            label=f"Test {stack_ref}", source_object_id=None,
                            targets=[target_obj.ref], visibility=list(eng.seats),
                        )
                        eng.state.stack.append(item)
                        occ = TargetAnnouncement(
                            stack_ref, "B", stack_kind, target_obj.ref,
                            target_obj.controller, target_obj.logical_object_id, ("creature",),
                        )
                        eng._dispatch_semantic_event(TARGET_ANNOUNCEMENT_EVENT, occ.to_context())
                        eng.pump()
                        return item

                    # --- Shimmering Glasskite live behavioral test (1st countered, 2nd not, next turn countered) ---
                    s = self.session(370001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (gk_orig, cub_orig),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    gk = self.add(eng, "Shimmering Glasskite", seat="A", ref="glasskite")
                    cub = self.add(eng, "Angelic Cub", seat="A", ref="cub")

                    # Turn 1: 1st target on Glasskite -> triggers -> counters S1!
                    s1 = target_card(s, gk, "T1")
                    self.assertEqual(2, len(eng.state.stack))
                    self.assertEqual(gk.object_id, eng.state.stack[-1].source_object_id)
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertNotIn(s1, eng.state.stack)
                    self.replay(s, load=True)

                    # Turn 1: 2nd target on Glasskite -> does NOT trigger (once_per_turn)!
                    s2 = target_card(s, gk, "T2")
                    self.assertEqual([s2.ref], [item.ref for item in eng.state.stack])
                    eng.state.stack.remove(s2)

                    # Turn 1: 1st target on Angelic Cub -> triggers -> +1/+1 counter; 2nd -> suppressed!
                    c1 = target_card(s, cub, "C1")
                    self.assertEqual(2, len(eng.state.stack))
                    self.checkpoint(s)
                    self.resolve(s)
                    self.assertEqual({"+1/+1": 1}, cub.counters)
                    eng.state.stack.remove(c1)
                    eng.permissions.invalidate_current()
                    eng.state.pending_decision = None
                    c2 = target_card(s, cub, "C2")
                    self.assertEqual([c2.ref], [item.ref for item in eng.state.stack])
                    eng.state.stack.remove(c2)

                    # Turn 2: Glasskite's once-per-turn resets -> counters again!
                    from quorune.turn_history import roll_turn_history
                    eng.state.turn_sequence += 1
                    eng.state.turn_history = roll_turn_history(
                        eng.state.turn_history,
                        next_turn_sequence=eng.state.turn_sequence,
                        previous_active_player="A",
                    )
                    self.boundary(s, "B", main_step)
                    t2_item = target_card(s, gk, "T3")
                    self.assertEqual(2, len(eng.state.stack))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertNotIn(t2_item, eng.state.stack)
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w11_curse_of_shaken_faith_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.spell_cast_events import SpellCastEvent, SpellCopyEvent
        from quorune.semantics import SemanticRegistry

        curse_record = {
            "oracle_id": "2c8d8b7b-6e8a-4e21-9b34-1f4d3f22b100",
            "name": "Curse of Shaken Faith",
            "mana_cost": "{1}{R}", "cmc": 2.0,
            "type_line": "Enchantment \u2014 Aura Curse",
            "oracle_text": (
                "Enchant player\n"
                "Whenever enchanted player casts a spell other than the first spell they cast each turn "
                "or copies a spell, this Aura deals 2 damage to them."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": ["R"], "color_identity": ["R"], "keywords": ["Enchant"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2021-09-24",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w11.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [curse_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w11.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                curse_orig = local_db.lookup("Curse of Shaken Faith")
                ir = compile_oracle_card(curse_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, curse_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                for bad in ("3 damage", "second spell"):
                    bad_text = curse_orig.oracle_text.replace("2 damage" if "3" in bad else "first spell", bad)
                    self.assertNotEqual("exact", compile_oracle_card(replace(curse_orig, oracle_text=bad_text), capability_registry=self.registry).status, bad)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def dispatch_action(session, ctx):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        eng._dispatch_semantic_event("spell.cast_or_copy", ctx)
                        eng.pump()

                    s = self.session(371001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (curse_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "B", main_step)
                    curse = self.add(eng, "Curse of Shaken Faith", seat="A", ref="curse")
                    curse.attached_to = "player:B"
                    eng.state.players["B"].attachments.append(curse.object_id)

                    def cast_ctx(seat, num):
                        return SpellCastEvent(
                            schema_version=7, card_ref=f"sp-{seat}-{num}",
                            object_id=f"obj-{seat}-{num}", logical_object_id=f"obj-{seat}-{num}@0",
                            controller=seat, origin="hand", stack_ref=f"S{seat}{num}",
                            types=("instant",), mana_value=1.0, owner=seat, active_player="B",
                            caster_spell_number=num, kicked=False, has_x_cost=False,
                            has_adventure=False, keywords=(), phase="precombat_main",
                            targets=(), creature_target_controllers=(), mana_spent_total=1,
                        ).to_context()

                    def copy_ctx(seat, idx):
                        return SpellCopyEvent(
                            card_ref=f"cp-{seat}-{idx}", object_id=f"cobj-{seat}-{idx}",
                            logical_object_id=f"cobj-{seat}-{idx}@0", controller=seat,
                            stack_ref=f"C{seat}{idx}", copied_from_stack_ref=f"S{seat}{idx}",
                            types=("instant",),
                        ).to_context()

                    life_b = eng.state.players["B"].life
                    # 1. B's 1st spell -> 0 triggers.
                    dispatch_action(s, cast_ctx("B", 1))
                    self.assertEqual([], eng.state.stack)
                    # 2. C's 2nd spell (not enchanted player) -> 0 triggers.
                    dispatch_action(s, cast_ctx("C", 2))
                    self.assertEqual([], eng.state.stack)
                    # 3. C copies a spell (not enchanted player) -> 0 triggers.
                    dispatch_action(s, copy_ctx("C", 1))
                    self.assertEqual([], eng.state.stack)

                    # 4. B's 2nd spell -> triggers -> 2 damage to B!
                    dispatch_action(s, cast_ctx("B", 2))
                    self.assertEqual(1, len(eng.state.stack))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(life_b - 2, eng.state.players["B"].life)
                    self.replay(s, load=True)

                    # 5. B copies a spell -> triggers -> 2 more damage to B (4 total)!
                    dispatch_action(s, copy_ctx("B", 1))
                    self.assertEqual(1, len(eng.state.stack))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(life_b - 4, eng.state.players["B"].life)
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w12_mindblade_render_replay(self):
        from types import SimpleNamespace
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.damage import DamageEvent
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.controlled_subtype_damage_batch import dispatch_controlled_subtype_damage_batches
        from quorune.semantics import SemanticRegistry

        render_record = {
            "oracle_id": "2c8d8b7b-6e8a-4e21-9b34-1f4d3f22b132",
            "name": "Mindblade Render",
            "mana_cost": "{1}{B}", "cmc": 2.0,
            "type_line": "Creature \u2014 Azra Warrior",
            "oracle_text": (
                "Whenever your opponents are dealt combat damage, if any of that damage was dealt by a Warrior, "
                "you draw a card and you lose 1 life."
            ),
            "power": "1", "toughness": "3", "loyalty": None, "defense": None,
            "colors": ["B"], "color_identity": ["B"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2018-06-08",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w12.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [render_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w12.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                render_orig = local_db.lookup("Mindblade Render")
                ir = compile_oracle_card(render_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, render_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                for bad in ("an Warrior", "a Notarealsubtype"):
                    bad_text = render_orig.oracle_text.replace("a Warrior", bad)
                    self.assertNotEqual("exact", compile_oracle_card(replace(render_orig, oracle_text=bad_text), capability_registry=self.registry).status, bad)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def hit_ev(src_ctrl, target_seat, subtypes, *, combat=True, dealt=2, idx=0):
                        return DamageEvent(
                            source=f"w-{src_ctrl}-{idx}", source_object_id=f"oid-{src_ctrl}-{idx}",
                            source_logical_object_id=f"oid-{src_ctrl}-{idx}@0",
                            source_oracle_id="00000000-0000-0000-0000-000000000001",
                            source_commander_designation_id=None, source_controller=src_ctrl,
                            source_owner=src_ctrl, source_types=("creature",),
                            source_subtypes=tuple(subtypes), source_colors=("B",),
                            source_keywords=(), source_is_commander=False,
                            target=target_seat, target_kind="player", target_object_id=None,
                            target_controller=target_seat, target_types=(), target_subtypes=(),
                            assigned_amount=dealt, dealt_amount=dealt, prevented_amount=0,
                            combat=combat, source_zone="battlefield",
                        )

                    def run_batch(session, batch_id, events):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        batch = []
                        sources = eng._semantic_event_sources(zones={"battlefield"})
                        source_zones = {card.object_id: card.zone for card in sources}
                        dispatch_controlled_subtype_damage_batches(
                            eng,
                            SimpleNamespace(event_batch_id=batch_id, events=tuple(events)),
                            sources=sources, source_zones=source_zones, trigger_batch=batch,
                        )
                        eng.state.stack.extend(batch)
                        eng.pump()
                        return batch

                    s = self.session(372001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (render_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    self.add(eng, "Mindblade Render", seat="A", ref="mindblade")

                    # 1. Non-Warrior combat damage -> 0 triggers.
                    self.assertEqual([], run_batch(s, "b1", [hit_ev("A", "B", ("human",))]))
                    # 2. Warrior noncombat damage -> 0 triggers.
                    self.assertEqual([], run_batch(s, "b2", [hit_ev("A", "B", ("warrior",), combat=False)]))
                    # 3. Opponent B's Warrior hits A (NOT an opponent of A) -> 0 triggers.
                    self.assertEqual([], run_batch(s, "b3", [hit_ev("B", "A", ("warrior",))]))

                    # 4. Opponent B's Warrior hits C AND D simultaneously -> EXACTLY 1 trigger for A!
                    hand_before = len(eng.state.players["A"].zones["hand"])
                    life_before = eng.state.players["A"].life
                    b4 = run_batch(s, "b4", [hit_ev("B", "C", ("warrior",), idx=1), hit_ev("B", "D", ("warrior",), idx=2)])
                    self.assertEqual(1, len(b4))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(hand_before + 1, len(eng.state.players["A"].zones["hand"]))
                    self.assertEqual(life_before - 1, eng.state.players["A"].life)
                    self.replay(s, load=True)

                    # 5. Two of A's Warriors hit B -> EXACTLY 1 trigger!
                    b5 = run_batch(s, "b5", [hit_ev("A", "B", ("warrior",), idx=3), hit_ev("A", "B", ("warrior",), idx=4)])
                    self.assertEqual(1, len(b5))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(hand_before + 2, len(eng.state.players["A"].zones["hand"]))
                    self.assertEqual(life_before - 2, eng.state.players["A"].life)
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w13_primo_the_unbounded_replay(self):
        from types import SimpleNamespace
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.damage import DamageEvent
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.controlled_subtype_damage_batch import dispatch_controlled_subtype_damage_batches
        from quorune.semantics import SemanticRegistry

        primo_record = {
            "oracle_id": "6f7d22a1-9b1c-4f25-8f57-c4d49100a001",
            "name": "Primo, the Unbounded",
            "mana_cost": "{X}{G}{G}{U}", "cmc": 3.0,
            "type_line": "Legendary Creature \u2014 Fractal Wolf",
            "oracle_text": (
                "Trample\n"
                "Primo enters with twice X +1/+1 counters on it.\n"
                "Whenever one or more creatures you control with base power 0 deal combat damage to a player, "
                "create a 0/0 green and blue Fractal creature token. "
                "Put a number of +1/+1 counters on it equal to the damage dealt."
            ),
            "power": "0", "toughness": "0", "loyalty": None, "defense": None,
            "colors": ["G", "U"], "color_identity": ["G", "U"], "keywords": ["Trample"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2026-04-01",
        }
        one_power_record = {
            **primo_record,
            "oracle_id": "6f7d22a1-9b1c-4f25-8f57-c4d49100a002",
            "name": "One Power Cub",
            "mana_cost": "{G}", "cmc": 1.0,
            "type_line": "Creature \u2014 Bear",
            "oracle_text": "",
            "power": "1", "toughness": "1", "colors": ["G"], "color_identity": ["G"], "keywords": [],
        }
        zero_power_record = {
            **one_power_record,
            "oracle_id": "6f7d22a1-9b1c-4f25-8f57-c4d49100a003",
            "name": "Zero Power Ooze",
            "type_line": "Creature \u2014 Ooze",
            "power": "0", "toughness": "0",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w13.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [primo_record, one_power_record, zero_power_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w13.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                primo_orig = local_db.lookup("Primo, the Unbounded")
                ir = compile_oracle_card(primo_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, primo_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        replace(primo_orig, oracle_text=primo_orig.oracle_text.replace("base power 0", "base power 1")),
                        capability_registry=self.registry,
                    ).status,
                )

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def hit_ev(card, target_seat, dealt, *, combat=True, target_kind="player",
                               target_object_id=None, target_logical_object_id=None):
                        return DamageEvent(
                            source=card.ref, source_object_id=card.object_id,
                            source_logical_object_id=card.logical_object_id,
                            source_oracle_id=card.oracle_id,
                            source_commander_designation_id=None, source_controller=card.controller,
                            source_owner=card.owner, source_types=("creature",),
                            source_subtypes=(), source_colors=("G",),
                            source_keywords=(), source_is_commander=False,
                            target=target_seat, target_kind=target_kind, target_object_id=target_object_id,
                            target_logical_object_id=target_logical_object_id,
                            target_controller=target_seat if target_kind == "player" else card.controller,
                            target_types=(), target_subtypes=(),
                            assigned_amount=dealt, dealt_amount=dealt, prevented_amount=0,
                            combat=combat, source_zone="battlefield",
                        )

                    def run_batch(session, batch_id, events):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        batch = []
                        sources = eng._semantic_event_sources(zones={"battlefield"})
                        source_zones = {card.object_id: card.zone for card in sources}
                        dispatch_controlled_subtype_damage_batches(
                            eng,
                            SimpleNamespace(event_batch_id=batch_id, events=tuple(events)),
                            sources=sources, source_zones=source_zones, trigger_batch=batch,
                        )
                        eng.state.stack.extend(batch)
                        eng.pump()
                        return batch

                    def fractals(eng, seat):
                        return [
                            c for c in eng.state.cards.values()
                            if c.zone == "battlefield" and c.controller == seat and c.is_token
                            and "Fractal" in (c.printed_name or "")
                        ]

                    s = self.session(373001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (primo_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    primo = self.add(eng, "Primo, the Unbounded", seat="A", ref="primo")
                    primo.counters["+1/+1"] = 3
                    ooze = self.add(eng, "Zero Power Ooze", seat="A", ref="ooze")
                    ooze.counters["+1/+1"] = 2
                    cub = self.add(eng, "One Power Cub", seat="A", ref="cub")

                    # 1. Base power 1 -> 0 triggers.
                    self.assertEqual([], run_batch(s, "p1", [hit_ev(cub, "B", 1)]))
                    # 2. Base power 0 noncombat -> 0 triggers.
                    self.assertEqual([], run_batch(s, "p2", [hit_ev(primo, "B", 3, combat=False)]))
                    # 3. Base power 0 permanent damage -> 0 triggers.
                    self.assertEqual([], run_batch(s, "p3", [hit_ev(
                        primo, "cub", 3, target_kind="permanent",
                        target_object_id=cub.object_id, target_logical_object_id=cub.logical_object_id,
                    )]))

                    # 4. Single base-power-0 creature deals 3 combat damage -> 1 Fractal with 3 +1/+1 counters.
                    b4 = run_batch(s, "p4", [hit_ev(primo, "B", 3)])
                    self.assertEqual(1, len(b4))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    toks = fractals(eng, "A")
                    self.assertEqual(1, len(toks))
                    self.assertEqual(3, toks[0].counters.get("+1/+1", 0))
                    self.replay(s, load=True)

                    # 5. Two base-power-0 creatures deal 3 + 2 = 5 to B -> 1 trigger, Fractal with 5 +1/+1 counters!
                    b5 = run_batch(s, "p5", [hit_ev(primo, "B", 3), hit_ev(ooze, "B", 2)])
                    self.assertEqual(1, len(b5))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    toks = sorted(fractals(eng, "A"), key=lambda c: c.counters.get("+1/+1", 0))
                    self.assertEqual([3, 5], [t.counters.get("+1/+1", 0) for t in toks])
                    self.replay(s, load=True)

                    # 6. Layer 7b sets ooze base power to 4 -> does NOT trigger!
                    commit_continuous_effect(
                        eng.state,
                        ContinuousEffect(
                            effect_id="set-ooze-4",
                            source_id=primo.object_id,
                            layer=Layer.POWER_TOUGHNESS,
                            sublayer="7b",
                            timestamp=eng._next_zone_timestamp(),
                            origin=ContinuousEffectOrigin.RESOLUTION,
                            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                            operations=(ContinuousOperation("set_power_toughness", [4, 4]),),
                            locked_objects=(ContinuousObjectIdentity(ooze.object_id, ooze.logical_object_id),),
                        ),
                    )
                    self.assertEqual([], run_batch(s, "p6", [hit_ev(ooze, "B", 4)]))

                    # 7. Layer 7b sets cub (printed 1/1) base power to 0 -> DOES trigger for 2!
                    commit_continuous_effect(
                        eng.state,
                        ContinuousEffect(
                            effect_id="set-cub-0",
                            source_id=primo.object_id,
                            layer=Layer.POWER_TOUGHNESS,
                            sublayer="7b",
                            timestamp=eng._next_zone_timestamp(),
                            origin=ContinuousEffectOrigin.RESOLUTION,
                            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                            operations=(ContinuousOperation("set_power_toughness", [0, 2]),),
                            locked_objects=(ContinuousObjectIdentity(cub.object_id, cub.logical_object_id),),
                        ),
                    )
                    b7 = run_batch(s, "p7", [hit_ev(cub, "B", 2)])
                    self.assertEqual(1, len(b7))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    toks = sorted(fractals(eng, "A"), key=lambda c: c.counters.get("+1/+1", 0))
                    self.assertEqual([2, 3, 5], [t.counters.get("+1/+1", 0) for t in toks])
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w14_ran_and_shaw_etb_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry
        from quorune.source_entry_cast_information import (
            SOURCE_ENTRY_CAST_INFORMATION_FIELD, CastSpellReceipt, EntryCastInformation,
            source_entry_cast_condition,
        )

        # Simulate unified where b1-f6 de0727737 already compiles 'Flying, firebending 2'.
        rs_record = {
            "oracle_id": "9a1c33d0-2e4b-4b11-9d21-c4d49100b001",
            "name": "Ran and Shaw",
            "mana_cost": "{3}{R}{R}", "cmc": 5.0,
            "type_line": "Legendary Creature \u2014 Dragon",
            "oracle_text": (
                "Flying\n"
                "When Ran and Shaw enter, if you cast them and there are three or more Dragon and/or Lesson "
                "cards in your graveyard, create a token that's a copy of Ran and Shaw, except it's not legendary.\n"
                "{3}{R}: Dragons you control get +2/+0 until end of turn."
            ),
            "power": "4", "toughness": "4", "loyalty": None, "defense": None,
            "colors": ["R"], "color_identity": ["R"], "keywords": ["Flying"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2026-04-01",
        }
        dragon_rec = {
            **rs_record,
            "oracle_id": "9a1c33d0-2e4b-4b11-9d21-c4d49100b002",
            "name": "Cinder Dragon", "type_line": "Creature \u2014 Dragon", "oracle_text": "",
            "power": "3", "toughness": "3", "keywords": [],
        }
        lesson_rec = {
            **dragon_rec,
            "oracle_id": "9a1c33d0-2e4b-4b11-9d21-c4d49100b003",
            "name": "Fire Lesson", "type_line": "Sorcery \u2014 Lesson", "power": None, "toughness": None,
        }
        human_rec = {
            **dragon_rec,
            "oracle_id": "9a1c33d0-2e4b-4b11-9d21-c4d49100b004",
            "name": "Ordinary Citizen", "type_line": "Creature \u2014 Human",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w14-rs.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [rs_record, dragon_rec, lesson_rec, human_rec], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w14-rs.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                rs_orig = local_db.lookup("Ran and Shaw")
                ir = compile_oracle_card(rs_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, rs_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        replace(rs_orig, oracle_text=rs_orig.oracle_text.replace("Lesson", "Notarealsubtype")),
                        capability_registry=self.registry,
                    ).status,
                )
                for bad in (
                    {"subtypes": ["lesson", "dragon"], "minimum": 3},
                    {"subtypes": ["dragon", "dragon"], "minimum": 3},
                    {"subtypes": ["dragon"], "minimum": 0},
                    {"subtypes": [], "minimum": 1},
                ):
                    with self.assertRaises(ValueError):
                        source_entry_cast_condition(graveyard_subtype_minimum=bad)

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def fire_etb(session, card, *, cast=True, idx=0):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        receipt = (
                            CastSpellReceipt("A", "hand", "A", f"stack:rs-{idx}", f"{card.object_id}@{idx}")
                            if cast else None
                        )
                        info = EntryCastInformation(
                            ContinuousObjectIdentity(card.object_id, card.logical_object_id), receipt,
                        ).to_dict()
                        batch = []
                        sources = eng._semantic_event_sources(zones={"battlefield"})
                        source_zones = {c.object_id: c.zone for c in sources}
                        eng._dispatch_semantic_event(
                            "permanent.enter",
                            {
                                "event_id": f"etb:rs-{idx}",
                                "card": card.ref,
                                "object_id": card.object_id,
                                "logical_object_id": card.logical_object_id,
                                "controller": card.controller,
                                "source_object_id": card.object_id,
                                "source_logical_object_id": card.logical_object_id,
                                SOURCE_ENTRY_CAST_INFORMATION_FIELD: info,
                            },
                            sources=sources, source_zones=source_zones, trigger_batch=batch,
                        )
                        eng.state.stack.extend(batch)
                        eng.pump()
                        return batch

                    def put_gy(eng, name, ref):
                        c = self.add(eng, name, seat="A", ref=ref)
                        eng.move_card(c.object_id, "graveyard", reason="fixture", semantic_events=False)
                        return c

                    def copy_tokens(eng):
                        return [
                            c for c in eng.state.cards.values()
                            if c.zone == "battlefield" and c.controller == "A" and c.is_token
                            and c.printed_name == "Ran and Shaw"
                        ]

                    s = self.session(374001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (rs_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    rs = self.add(eng, "Ran and Shaw", seat="A", ref="rs-main")
                    put_gy(eng, "Cinder Dragon", "gy-d1")
                    put_gy(eng, "Cinder Dragon", "gy-d2")
                    put_gy(eng, "Ordinary Citizen", "gy-h1")

                    # 1. Only 2 Dragon/Lesson cards (+1 Human) -> 0 triggers!
                    self.assertEqual([], fire_etb(s, rs, cast=True, idx=1))

                    # 2. Add a Lesson (total 3: 2 Dragons + 1 Lesson), but NOT cast -> 0 triggers!
                    lesson = put_gy(eng, "Fire Lesson", "gy-l1")
                    self.assertEqual([], fire_etb(s, rs, cast=False, idx=2))

                    # 3. Cast with 3 Dragon/Lesson cards -> triggers & creates NONLEGENDARY token copy!
                    b3 = fire_etb(s, rs, cast=True, idx=3)
                    self.assertEqual(1, len(b3))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    toks = copy_tokens(eng)
                    self.assertEqual(1, len(toks))
                    eff = eng._effective_card_data(toks[0])
                    self.assertNotIn("Legendary", str(eff.get("type_line") or ""))
                    self.assertIn("Dragon", str(eff.get("type_line") or ""))
                    self.replay(s, load=True)

                    # 4. CR 603.4 intervening-if: exile the Lesson before resolution -> 0 new tokens!
                    b4 = fire_etb(s, rs, cast=True, idx=4)
                    self.assertEqual(1, len(b4))
                    eng.move_card(lesson.object_id, "exile", reason="response-exile", semantic_events=False)
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(1, len(copy_tokens(eng)))
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w15_portcullis_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        portcullis_record = {
            "oracle_id": "4d2f99b1-1c3a-4e20-9a11-c4d49100c001",
            "name": "Portcullis",
            "mana_cost": "{4}", "cmc": 4.0,
            "type_line": "Artifact",
            "oracle_text": (
                "Whenever a creature enters, if there are two or more other creatures on the battlefield, "
                "exile that creature. Return that card to the battlefield under its owner's control "
                "when this artifact leaves the battlefield."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": [], "color_identity": [], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "1998-03-02",
        }
        bear_record = {
            **portcullis_record,
            "oracle_id": "4d2f99b1-1c3a-4e20-9a11-c4d49100c002",
            "name": "Grizzly Sample",
            "mana_cost": "{1}{G}", "cmc": 2.0,
            "type_line": "Creature \u2014 Bear",
            "oracle_text": "",
            "power": "2", "toughness": "2", "colors": ["G"], "color_identity": ["G"],
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w15-port.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [portcullis_record, bear_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w15-port.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                port_orig = local_db.lookup("Portcullis")
                ir = compile_oracle_card(port_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, port_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                for bad in ("one or more", "zero or more"):
                    bad_text = port_orig.oracle_text.replace("two or more", bad)
                    self.assertNotEqual(
                        "exact",
                        compile_oracle_card(replace(port_orig, oracle_text=bad_text), capability_registry=self.registry).status,
                    )

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))

                    def fire_creature_enter(session, card, idx):
                        eng = session.engine
                        eng.permissions.invalidate_current()
                        eng.state.pending_decision = None
                        eng.state.priority_player = None
                        batch = []
                        sources = eng._semantic_event_sources(zones={"battlefield"})
                        source_zones = {c.object_id: c.zone for c in sources}
                        eng._dispatch_semantic_event(
                            "creature.enter",
                            {
                                "event_id": f"enter:port-{idx}",
                                "card": card.ref,
                                "object_id": card.object_id,
                                "logical_object_id": card.logical_object_id,
                                "card_object_identity": card.logical_object_id,
                                "controller": card.controller,
                            },
                            sources=sources, source_zones=source_zones, trigger_batch=batch,
                        )
                        eng.state.stack.extend(batch)
                        eng.pump()
                        return batch

                    s = self.session(375001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (port_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    port = self.add(eng, "Portcullis", seat="A", ref="portcullis")

                    # 1. Creature #1 enters (0 other creatures) -> 0 triggers.
                    b1 = self.add(eng, "Grizzly Sample", seat="A", ref="bear-1")
                    self.assertEqual([], fire_creature_enter(s, b1, 1))

                    # 2. Creature #2 enters (1 other creature) -> 0 triggers.
                    b2 = self.add(eng, "Grizzly Sample", seat="A", ref="bear-2")
                    self.assertEqual([], fire_creature_enter(s, b2, 2))

                    # 3. Creature #3 enters owned by B, controlled by A (2 other creatures) -> EXILED!
                    b3 = self.add(eng, "Grizzly Sample", seat="B", ref="bear-3")
                    eng.move_card(b3.object_id, "graveyard", reason="fixture", semantic_events=False)
                    eng.move_card(b3.object_id, "battlefield", controller="A", reason="fixture", semantic_events=False)
                    t3 = fire_creature_enter(s, b3, 3)
                    self.assertEqual(1, len(t3))
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("exile", b3.zone)
                    self.replay(s, load=True)

                    # 4. CR 603.4 intervening-if: creature #4 triggers, then b2 leaves before resolution -> NOT exiled!
                    b4 = self.add(eng, "Grizzly Sample", seat="A", ref="bear-4")
                    t4 = fire_creature_enter(s, b4, 4)
                    self.assertEqual(1, len(t4))
                    eng.move_card(b2.object_id, "graveyard", reason="response-removal", semantic_events=False)
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("battlefield", b4.zone)
                    self.replay(s, load=True)

                    # 5. Portcullis leaves battlefield -> bear-3 returns under its OWNER B's control!
                    eng.move_card(port.object_id, "graveyard", reason="destroy-portcullis", semantic_events=True)
                    eng.pump()
                    self.assertEqual("battlefield", b3.zone)
                    self.assertEqual("B", b3.controller)
                    self.checkpoint(s)
                    self.replay(s, load=True)

                    # 6. CR 610.3a: Portcullis #2 leaves BEFORE its trigger resolves -> creature #5 NOT exiled!
                    port2 = self.add(eng, "Portcullis", seat="A", ref="portcullis-2")
                    b5 = self.add(eng, "Grizzly Sample", seat="A", ref="bear-5")
                    t5 = fire_creature_enter(s, b5, 5)
                    self.assertEqual(1, len(t5))
                    eng.move_card(port2.object_id, "graveyard", reason="destroy-before-resolve", semantic_events=True)
                    self.checkpoint(s)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("battlefield", b5.zone)
                    self.replay(s, load=True)
            finally:
                local_db.close()

    def test_p1_w16_owlin_spiralmancer_and_x_history(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.spell_cast_events import FIRST_X_COST_SPELL_FIELD, first_x_cost_spell_this_turn_holds
        from quorune.semantics import SemanticRegistry
        from quorune.turn_history_model import TurnHistoryEvent

        owlin_record = {
            "oracle_id": "7b2e11c4-5a9d-4c11-8e22-c4d49100d001",
            "name": "Owlin Spiralmancer",
            "mana_cost": "{3}{U}", "cmc": 4.0,
            "type_line": "Creature \u2014 Bird Wizard",
            "oracle_text": (
                "Flying, vigilance\n"
                "Whenever you cast your first spell with {X} in its mana cost each turn, "
                "you may copy it. You may choose new targets for the copy. "
                "(A copy of a permanent spell becomes a token.)"
            ),
            "power": "3", "toughness": "4", "loyalty": None, "defense": None,
            "colors": ["U"], "color_identity": ["U"], "keywords": ["Flying", "Vigilance"], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2026-04-01",
        }
        # Hash-compat check: has_x_cost omitted when None, preserved when bool.
        ev_plain = TurnHistoryEvent(kind="spell_cast", actor="A", object_incarnation="c1@0")
        self.assertNotIn("has_x_cost", ev_plain.to_dict())
        ev_x = TurnHistoryEvent(kind="spell_cast", actor="A", object_incarnation="c2@0", has_x_cost=True)
        self.assertIs(True, TurnHistoryEvent.from_dict(ev_x.to_dict()).has_x_cost)
        with self.assertRaises(ValueError):
            TurnHistoryEvent(kind="permanent_entered", actor="A", object_incarnation="c3@0", has_x_cost=True)

        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w16-owlin.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [owlin_record], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w16-owlin.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/main-phase-trigger-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                owlin_orig = local_db.lookup("Owlin Spiralmancer")
                ir = compile_oracle_card(owlin_orig, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, owlin_orig, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])
                # Commit 271de6eae added first|second|third|fourth X-spell ordinals;
                # out-of-range ordinals (e.g. "fifth spell") still fail closed.
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        replace(owlin_orig, oracle_text=owlin_orig.oracle_text.replace("first spell", "fifth spell")),
                        capability_registry=self.registry,
                    ).status,
                )

                with patch.object(self, "db", local_db):
                    from quorune.engine import TURN_STEPS
                    main_step = TURN_STEPS.index(("precombat_main", "main"))
                    s = self.session(376001)
                    eng = s.engine
                    register_generated_programs(
                        local_db, eng.semantics, (owlin_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    self.boundary(s, "A", main_step)
                    owlin = self.add(eng, "Owlin Spiralmancer", seat="A", ref="owlin")
                    cond = {"field": FIRST_X_COST_SPELL_FIELD, "op": "eq", "value": True}

                    # Non-X spell does not hold.
                    eng._record_turn_history("spell_cast", actor="A", object_incarnation="n0@0")
                    self.assertFalse(first_x_cost_spell_this_turn_holds(eng, cond, {"controller": "A", "has_x_cost": False}, source=owlin))

                    # First X spell holds; second X spell does NOT (CR 603.2 even if Owlin entered mid-turn).
                    eng._record_turn_history("spell_cast", actor="A", object_incarnation="x1@0", has_x_cost=True)
                    self.assertTrue(first_x_cost_spell_this_turn_holds(eng, cond, {"controller": "A", "has_x_cost": True}, source=owlin))
                    eng._record_turn_history("spell_cast", actor="A", object_incarnation="x2@0", has_x_cost=True)
                    self.assertFalse(first_x_cost_spell_this_turn_holds(eng, cond, {"controller": "A", "has_x_cost": True}, source=owlin))
                    # Opponent's first X spell does not match A's Owlin.
                    self.assertFalse(first_x_cost_spell_this_turn_holds(eng, cond, {"controller": "B", "has_x_cost": True}, source=owlin))
                    self.checkpoint(s)
                    self.replay(s, load=True)
            finally:
                local_db.close()
