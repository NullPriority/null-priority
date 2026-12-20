from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Pinned CR605/608: public amounts after costs and source LKI."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
import json
import shutil
import subprocess
from unittest.mock import patch

from common import ROOT, NODE_CHOICE_VALIDATION_TIMEOUT_SECONDS
from quorune.abilities import ActivatedAbility, parse_activated_abilities
from quorune.carddb import CardDatabase
from quorune.compiler.public_quantity_mana import public_quantity_mana_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_quantity_mana_abilities import compile_public_quantity_activated_mana_ability
from quorune.public_quantity_mana_model import PublicQuantityManaOutput
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, CapabilityRegistryError, load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card
from quorune.public_quantity_mana_model import CONTROLLED_CREATURE_THRESHOLD_MANA_CAPABILITY


THRESHOLD_MANA_CARD = "Leafkin Druid"
from test_qualified_zone_event_queries import query_record
import test_bound_effect_programs as witnesses


class PublicQuantityManaCompilerTests(unittest.TestCase):
    def test_other_creature_toughness_maximum_has_a_closed_source_excluding_shape(self):
        from quorune.public_characteristic_aggregate_model import PublicCharacteristicAggregateSpec

        body = "Add X mana of any one color, where X is the greatest toughness among other creatures you control."
        output = public_quantity_mana_template(body, source_name="Arbor Adherent")
        self.assertIsNotNone(output)
        self.assertEqual("choose_one", output.selection)
        aggregate = output.amount.aggregate
        self.assertEqual((5, "toughness", "maximum", True), (
            aggregate.schema_version, aggregate.characteristic, aggregate.reduction, aggregate.excludes_source,
        ))
        self.assertEqual(aggregate, PublicCharacteristicAggregateSpec.from_dict(aggregate.to_dict()))
        for forged in ({"schema_version": True}, {"reduction": "sum"}, {"controller_relation": "any"}):
            with self.subTest(forged=forged), self.assertRaises(ValueError):
                PublicCharacteristicAggregateSpec.from_dict({**aggregate.to_dict(), **forged})
        for text in (body.replace("toughness", "power"), body.replace("you control", "an opponent controls")):
            self.assertIsNone(public_quantity_mana_template(text, source_name="Arbor Adherent"))

    def test_paid_sacrifice_output_keeps_the_typed_price_and_capability(self):
        from quorune.compiler.activated_zone_change_costs import fixed_activated_zone_change_cost
        from quorune.compiler.paid_sacrifice_amount_templates import paid_sacrifice_activation_mana_output
        from quorune.public_quantity_mana_model import PAID_SACRIFICE_QUANTITY_MANA_CAPABILITY

        body = "Add an amount of {B} equal to the sacrificed creature's mana value."
        oracle = "{T}, Sacrifice another creature: " + body
        parsed, = parse_activated_abilities(card_name="Paid source witness", oracle_text=oracle)
        ability = fixed_activated_zone_change_cost(parsed)
        output = paid_sacrifice_activation_mana_output(ability)
        self.assertEqual(output, PublicQuantityManaOutput.from_dict(output.to_dict()))
        self.assertIsNotNone(compile_public_quantity_activated_mana_ability(ability, output))
        def assert_missing_tap_is_rejected():
            self.assertIsNone(compile_public_quantity_activated_mana_ability(replace(ability, tap_source=False), output))
        assert_missing_tap_is_rejected()
        with patch("quorune.public_quantity_mana_abilities._paid_sacrifice_mana_price", return_value=True):
            with self.assertRaises(AssertionError):
                assert_missing_tap_is_rejected()
        self.assertIsNone(paid_sacrifice_activation_mana_output(replace(ability, effect_text=body.replace("creature", "artifact"))))
        forged = {**output.to_dict(), "schema_version": 1}
        with self.assertRaises(ValueError):
            PublicQuantityManaOutput.from_dict(forged)

        record = query_record(oracle)
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(PAID_SACRIFICE_QUANTITY_MANA_CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == PAID_SACRIFICE_QUANTITY_MANA_CAPABILITY)
        capability.update(status="blocked", blockers=["selected sacrifice output withdrawn"])
        missing = CapabilityRegistry(raw)
        missing.mark_evidence_verified("0" * 64)
        self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=missing, capability_profile="commander_review").status)

    def test_chosen_devotion_mana_keeps_its_price_and_seals_color_authority(self):
        from quorune.compiler.public_quantity_mana import chosen_devotion_mana_template
        from quorune.public_quantity_mana_model import CHOSEN_DEVOTION_MANA_CAPABILITY

        body = "Choose a color. Add an amount of mana of that color equal to your devotion to that color."
        record = replace(query_record("{2}, {T}: " + body), type_line="Land")
        output = chosen_devotion_mana_template(body)
        self.assertEqual(output, PublicQuantityManaOutput.from_dict(output.to_dict()))
        with self.assertRaises(ValueError):
            PublicQuantityManaOutput.from_dict({**output.to_dict(), "colors": ["B", "C", "G", "R", "U", "W"]})
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(CHOSEN_DEVOTION_MANA_CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
        invalid, = parse_activated_abilities(card_name=record.name, oracle_text="{T}: " + body)

        def assert_missing_price_is_rejected():
            self.assertIsNone(compile_public_quantity_activated_mana_ability(invalid, output))

        assert_missing_price_is_rejected()
        with patch("quorune.public_quantity_mana_abilities._generic_two_tap_mana_price", return_value=True):
            with self.assertRaises(AssertionError):
                assert_missing_price_is_rejected()
        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in data["capabilities"] if row["id"] == CHOSEN_DEVOTION_MANA_CAPABILITY).update(
            status="blocked", blockers=["devotion owner unavailable"])
        missing = CapabilityRegistry(data)
        missing.mark_evidence_verified("0" * 64)
        self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=missing,
                                                       capability_profile="commander_review").status)

    def test_public_stat_aggregate_mana_codec_and_dependency_gate(self):
        import copy
        from quorune.card_programs import compile_card_program,bind_card_program_runtime
        registry=load_default_capability_registry()
        for type_line,prefix in (('Artifact','{T}: '),('Sorcery','')):
            text=prefix+'Add an amount of {G} equal to the greatest power among creatures you control.'
            record=replace(query_record(text),type_line=type_line)
            ir=compile_oracle_card(record,capability_registry=registry,capability_profile='commander_review')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            self.assertIn('quantity_expression.public_characteristic_aggregate',ir.faces[0].nodes[0].capability_dependencies)
            database=type('NoRulings',(),{'rulings':lambda self,record:()})()
            program=compile_card_program(database,record,capability_registry=registry,capability_profile='commander_review',trust_level='trusted')
            self.assertTrue(bind_card_program_runtime(program,capability_registry=registry,profile='commander_review')['strict_capability_ready'])
            raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
            altered=copy.deepcopy(raw)
            next(row for row in altered['capabilities'] if row['id']=='quantity_expression.public_characteristic_aggregate').update(status='blocked',blockers=['aggregate withdrawn'])
            self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=CapabilityRegistry(altered)).status)
        output=public_quantity_mana_template(text,source_name='Generic Source')
        self.assertEqual(output,PublicQuantityManaOutput.from_dict(output.to_dict()))
        payload=output.to_dict();payload['amount']['aggregate']['query']['zones']=['hand']
        with self.assertRaises(ValueError):PublicQuantityManaOutput.from_dict(payload)

    def test_quantity_mana_compiler_and_codec_close_existing_producers(self):
        for body in ('Add {G} for each creature you control.',
                     'Add {B} for each basic Swamp you control.',
                     'Add an amount of {G} equal to this creature\'s power.',
                     'Add X mana of any one color, where X is the number of charge counters on this artifact.',
                     'Add X mana in any combination of {G} and/or {U}, where X is the number of creatures you control.'):
            with self.subTest(body=body):
                text='{T}: '+body
                record=replace(query_record(text),type_line='Artifact Creature — Druid',power='3',toughness='3')
                ir=compile_oracle_card(record,capability_registry=load_default_capability_registry(),capability_profile='commander_review')
                self.assertEqual('exact',ir.status)
                node=ir.faces[0].nodes[0]
                self.assertEqual('activated-mana-public-quantity-v1',node.template_id)
                self.assertIn('mana.production.public_quantity',node.capability_dependencies)
                parsed=parse_activated_abilities(card_name=record.name,oracle_text=text)[0]
                output=public_quantity_mana_template(body,source_name=record.name)
                self.assertEqual(output,PublicQuantityManaOutput.from_dict(output.to_dict()))
                spec=compile_public_quantity_activated_mana_ability(parsed,output)
                ability=spec.to_activated_ability()
                self.assertEqual(ability,ActivatedAbility.from_dict(ability.to_dict()))
                self.assertEqual((0,len(text)),(node.span.start,node.span.end))
                self.assertEqual(body,ability.effect_text)

    def test_mixed_spell_spending_uses_independent_card_type_and_subtype_arms(self):
        from quorune.mana_restrictions import (
            ability_mana_spend_context, mana_restriction_allows, spell_mana_spend_context,
        )

        body = (
            "Add X mana of any one color, where X is the number of soul counters on this artifact. "
            "Spend this mana only to cast instant, sorcery, Demon, and Spirit spells."
        )
        output = public_quantity_mana_template(body, source_name="Mana witness")
        self.assertEqual("choose_one", output.selection)
        self.assertEqual(output, PublicQuantityManaOutput.from_dict(output.to_dict()))
        for type_line in ("Instant", "Sorcery", "Creature — Demon", "Creature — Spirit", "Kindred Enchantment — Spirit"):
            with self.subTest(type_line=type_line):
                self.assertTrue(mana_restriction_allows(output.restriction, spell_mana_spend_context(type_line)))
        for type_line in ("Artifact", "Creature — Human"):
            with self.subTest(type_line=type_line):
                self.assertFalse(mana_restriction_allows(output.restriction, spell_mana_spend_context(type_line)))
        self.assertFalse(mana_restriction_allows(output.restriction, ability_mana_spend_context("Creature — Spirit")))
        for text in (
            body.replace("Demon, and Spirit", "Demon, and Artifact"),
            body.replace("Demon, and Spirit", "Demon, and Demon"),
            body.replace("Spirit spells", "Spirit spells from your graveyard"),
            body + " Draw a card.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(public_quantity_mana_template(text, source_name="Mana witness"))

    def test_quantity_mana_grammar_cost_and_codec_boundaries(self):
        discard = '{T}, Discard a card: Add {G} for each creature you control.'
        compiled = compile_oracle_card(replace(query_record(discard), type_line='Artifact'),
                                       capability_registry=load_default_capability_registry())
        self.assertEqual('exact', compiled.status)
        node, = compiled.faces[0].nodes
        self.assertIn('activation.selected_zone_change.fixed', node.capability_dependencies)
        handler, = node.handlers
        self.assertEqual('ability.activated.mana.public-quantity.v1', handler['handler_id'])
        costs = handler['ability']['costs']
        self.assertTrue(costs['tap_source'])
        choice, = costs['choices']
        self.assertEqual(('discard_one', 1, 'hand'), (choice['kind'], choice['count'], choice['zone']))
        self.assertEqual(['creature'], handler['ability']['output']['amount']['query']['types_all'])
        for text in ('{T}: Add {G} for each card exiled with this artifact.',
                     '{T}: Add {G} for each creature you control. Draw a card.',
                     discard.replace('a card', 'a historic card'),
                     discard.replace('a card', 'two cards at random'),
                     '−2: Add {R} for each chosen land type you control.',
                     '{T}: Add {G} for each chosen creature type you control.'):
            with self.subTest(text=text):
                ir=compile_oracle_card(replace(query_record(text),type_line='Artifact'),capability_registry=load_default_capability_registry())
                self.assertNotEqual('exact',ir.status)
                self.assertFalse(any(handler.get('handler_id')=='ability.activated.mana.public-quantity.v1'
                    for node in ir.faces[0].nodes for handler in node.handlers))
        output=public_quantity_mana_template('Add {G} for each creature you control.',source_name='Generic Source').to_dict()
        for mutation in ({'schema_version':True},{'colors':['G','G']},{'selection':'arbitrary'},{'extra':0}):
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                PublicQuantityManaOutput.from_dict({**output,**mutation})
        promoted='Add X mana in any combination of colors, where X is the number of creatures you control.'
        self.assertEqual('exact',compile_oracle_card(replace(query_record(promoted),type_line='Sorcery'),capability_registry=load_default_capability_registry()).status)
        for text in ('Add {R} for each creature you control. You win the game.',
                     'Add X mana in any combination of colors, where X is the remembered number.'):
            ir=compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=load_default_capability_registry())
            self.assertNotEqual('exact',ir.status)

    def test_quantity_loyalty_mana_is_stack_effect_without_activated_mana_handler(self):
        record = replace(query_record('−2: Add {R} for each Mountain you control.'),
            type_line='Legendary Planeswalker — Generic', loyalty='4')
        ir = compile_oracle_card(record, capability_registry=load_default_capability_registry(),
            capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = next(node for face in ir.faces for node in face.nodes if node.kind == 'activated_ability')
        self.assertEqual(-2, node.cost['loyalty_delta'])
        self.assertEqual('public-quantity-resolution-mana-v1', node.template_id)
        self.assertEqual('mana', node.effects[0]['op'])
        self.assertEqual('public_query_effect_amount', node.effects[0]['amount']['kind'])
        self.assertFalse(any(handler.get('handler_id') == 'ability.activated.mana.public-quantity.v1'
            for handler in node.handlers))

    def test_quantity_mana_missing_producer_and_handler_dependencies_fail_closed(self):
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.evidence import validate_capability_evidence_index
        from scripts.update_capability_evidence import build_index,discover_tests
        source=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for cap in ('mana.production.public_quantity','quantity_expression.public_query_effect_amount',
                    'quantity_expression.scalar_effect_amount','activation.tap_untap_cost.haste'):
            value={**source,'capabilities':[row for row in source['capabilities'] if row['id']!=cap]}
            if cap != 'mana.production.public_quantity':
                with self.assertRaises(CapabilityRegistryError):CapabilityRegistry(value)
                continue
            value=json.loads(json.dumps(source))
            next(row for row in value['capabilities'] if row['id']==cap).update(status='blocked',blockers=['Public quantity mana owner withdrawn'])
            registry=CapabilityRegistry(value)
            index=build_index(registry_value=value,declaration_source=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json'),discovered_test_ids=set(discover_tests(ROOT).values()))
            registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
            card=replace(query_record('{T}: Add {G} for each creature you control.'),type_line='Artifact')
            ir=compile_oracle_card(card,capability_registry=registry,capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status)
        from quorune.public_quantity_mana_abilities import public_quantity_mana_handler_descriptor
        from quorune.semantic_runtime.mana_abilities import default_fixed_mana_ability_registry
        parsed=parse_activated_abilities(card_name='Generic Mana',oracle_text='{T}: Add {G} for each creature you control.')[0]
        spec=compile_public_quantity_activated_mana_ability(parsed,public_quantity_mana_template(parsed.effect_text,source_name='Generic Mana'))
        descriptor=public_quantity_mana_handler_descriptor(spec)
        for delta in ({'schema_version':True},{'event':'resolve'},{'extra':0}):
            with self.assertRaises(ValueError):default_fixed_mana_ability_registry().validate({**descriptor,**delta})


class PublicQuantityManaRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name)/'mana.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/public-quantity-mana-cards.json',
            ROOT/'tests/fixtures/live-tapped-land-mana-test-cards.json',
            ROOT/'tests/fixtures/named-graveyard-mana-test-cards.json'],path)
        cls.db=CardDatabase(path)
        cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Mana amount witness',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close();cls.temporary.cleanup()

    session=witnesses.BoundEffectProgramRuntimeTests.session
    add=witnesses.BoundEffectProgramRuntimeTests.add
    ready=witnesses.BoundEffectProgramRuntimeTests.ready
    checkpoint=witnesses.BoundEffectProgramRuntimeTests.checkpoint
    replay=witnesses.BoundEffectProgramRuntimeTests.replay
    resolve=witnesses.BoundEffectProgramRuntimeTests.resolve
    prepare = InheritedNativeFixture.prepare
    priority = InheritedNativeFixture.priority
    cast = InheritedNativeFixture.cast
    assert_closed = InheritedNativeFixture.assert_closed

    def test_arbor_adherent_uses_other_current_controlled_toughness_in_the_normal_mana_action(self):
        session = self.session(283066)
        engine = session.engine
        arbor = self.add(engine, "Arbor Adherent")
        arbor.acquired_control_turn_count = -1
        self.add(engine, "Leafkin Druid")
        self.add(engine, "Cradle Clearcutter", seat="B", ref="foreign-maximum-toughness")
        self.assert_closed(session, arbor)
        self.assertGreater(engine._numeric_stat(arbor.object_id, "toughness"), 3)
        self.ready(session, arbor, {})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana_actions = [row for row in actions if row.get("source") == arbor.ref
                        and "mana_output" in (row.get("choice_schema") or {})]
        self.assertEqual(2, len(mana_actions))
        action, = (row for row in mana_actions if row["choice_schema"]["mana_output"].get("total") == 3)
        self.checkpoint(session)
        command = {"action_id": action["id"], "mana_output": {"U": 3}, "pay": "auto"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertFalse(session.act("pilot:A", {**command, "mana_output": {"C": 3}}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.state.cards[arbor.object_id].tapped)
        self.assertEqual(3, session.state.players["A"].mana_pool["U"])
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def browser_errors(self, action, allocation):
        node = shutil.which('node')
        self.assertIsNotNone(node, 'The real TypeScript validator requires Node.js')
        script = """
            import {validateChoices} from './web/src/choices.ts';
            let input = '';
            for await (const chunk of process.stdin) input += chunk;
            const {form, allocation} = JSON.parse(input);
            process.stdout.write(JSON.stringify(validateChoices(form, {mana_output: allocation})));
        """
        result = subprocess.run([node, '--experimental-strip-types', '--input-type=module', '-e', script],
            input=json.dumps({'form': action['form'], 'allocation': allocation}),
            text=True, capture_output=True, cwd=ROOT, check=True,
            timeout=NODE_CHOICE_VALIDATION_TIMEOUT_SECONDS)
        return json.loads(result.stdout)

    def test_projected_lotus_form_accepts_legal_dynamic_allocation_in_real_browser_validator(self):
        session = self.session(283020)
        source = self.add(session.engine, 'Lotus Blossom')
        source.counters['petal'] = 3
        action = self.ready(session, source, {})
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['legal_actions']
            if row['id'] == action['id'])
        field = next(row for row in action['form']['fields'] if row['name'] == 'mana_output')
        self.assertTrue(field['required'])
        self.assertEqual(('mana_modes', 3, True), (field['control'], field['total'], field['single_color']))
        self.assertNotIn('options', field)
        allocation = {'U': 3}
        self.assertEqual([], self.browser_errors(action, allocation))
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': action['id'], 'mana_output': allocation})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual(3, session.state.players['A'].mana_pool['U'])
        self.replay(session, load=True)

    def test_projected_dynamic_allocation_rejects_same_malformed_browser_and_server_values(self):
        session = self.session(283023)
        source = self.add(session.engine, 'Generic Public Mixed Mana')
        for index in range(3):
            self.add(session.engine, 'Generic Bound Body', ref=f'quantity-{index}')
        action = self.ready(session, source, {})
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['legal_actions']
            if row['id'] == action['id'])
        self.checkpoint(session)
        for allocation in (None, 3, '3', [], {}, {'G': '3'}, {'G': True}, {'G': 1.5, 'U': 1.5},
                {'G': -1, 'U': 4}, {'G': 4}, {'G': 2}, {'R': 3}, {'G': 3, 'R': 0}):
            with self.subTest(allocation=allocation):
                self.assertTrue(self.browser_errors(action, allocation))
                before = authoritative_state_hash(session.state)
                denied = session.act('pilot:A', {'action_id': action['id'], 'mana_output': allocation})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
        allocation = {'G': 1, 'U': 2}
        self.assertEqual([], self.browser_errors(action, allocation))
        accepted = session.act('pilot:A', {'action_id': action['id'], 'mana_output': allocation})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual((1, 2), (session.state.players['A'].mana_pool['G'], session.state.players['A'].mana_pool['U']))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.replay(session, load=True)

    def test_combined_counter_price_and_choice_grammar_advertises_postcost_total(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        session = self.session(283021)
        source = self.add(session.engine, 'Generic Public Mixed Counter Mana')
        record = self.db.lookup(source.printed_name)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        program = compile_best_available_card_program(self.db, record, semantic_registry=session.engine.semantics,
            capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        source.counters['charge'] = 3
        action = self.ready(session, source, {})
        self.assertEqual(2, action['choice_schema']['mana_output']['total'])

    def test_projected_postcost_allocation_agrees_with_browser_and_command(self):
        session = self.session(283022)
        source = self.add(session.engine, 'Generic Public Mixed Counter Mana')
        source.counters['charge'] = 3
        action = self.ready(session, source, {})
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['legal_actions']
            if row['id'] == action['id'])
        self.checkpoint(session)
        allocation = {'G': 1, 'U': 1}
        self.assertEqual([], self.browser_errors(action, allocation))
        self.assertTrue(self.browser_errors(action, {'G': 3}))
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:A', {'action_id': action['id'], 'mana_output': {'G': 3}})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act('pilot:A', {'action_id': action['id'], 'mana_output': allocation})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(2, session.state.cards[source.object_id].counters['charge'])
        self.assertEqual((1, 1), (session.state.players['A'].mana_pool['G'], session.state.players['A'].mana_pool['U']))
        self.replay(session, load=True)

    def test_counter_price_zero_output_is_read_only_offered_and_paid_once(self):
        session = self.session(283024)
        source = self.add(session.engine, 'Generic Public Mixed Counter Mana')
        source.counters['charge'] = 1
        action = self.ready(session, source, {})
        from quorune.public_quantity_mana_runtime import public_quantity_mana_choice_schema
        ability = next(ability for ability in session.engine._activated_abilities(source)
            if ability.dynamic_mana_output is not None)
        before = authoritative_state_hash(session.state)
        self.assertEqual(action['choice_schema'], public_quantity_mana_choice_schema(session.engine, 'A', source, ability))
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(1, source.counters['charge'])
        self.assertEqual(0, action['choice_schema']['mana_output']['total'])
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['legal_actions']
            if row['id'] == action['id'])
        self.assertEqual([], self.browser_errors(action, {}))
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': action['id'], 'mana_output': {}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(0, session.state.cards[source.object_id].counters.get('charge', 0))
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.replay(session, load=True)

    def test_fixed_mana_then_named_graveyard_count_resolves_in_order_and_replays(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        session = self.session(283091)
        engine = session.engine
        name = "Cinder Test Spark"
        spell = self.add(engine, name, zone="hand")
        self.add(engine, name, zone="graveyard", ref="named-own-graveyard")
        self.add(engine, name, seat="C", zone="graveyard", ref="named-other-graveyard")
        self.add(engine, "Battle Hymn", seat="D", zone="graveyard", ref="different-spell")
        self.add(engine, name, seat="B", zone="hand", ref="named-private-hand")
        record = self.db.lookup(name)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        fixed, counted = node.effects
        self.assertEqual(2, fixed["amount"])
        self.assertEqual(name, counted["amount"]["quantity"]["literal_name"])
        self.assertIn("resolution.effect_program.closed_components", node.capability_dependencies)
        program = compile_best_available_card_program(
            self.db, record, semantic_registry=engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])

        action = self.ready(session, spell, {"G": 1})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, session.state.players["A"].mana_pool["G"])
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(4, session.state.players["A"].mana_pool["G"])
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.replay(session, load=True)

    def test_tapped_opponent_land_mana_samples_current_state_and_replays(self):
        session = self.session(283090)
        engine = session.engine
        spell = self.add(engine, "Tidal Test Burst", zone="hand")
        own = self.add(engine, "Generic Bound Plains", ref="own-tapped-land")
        later = self.add(engine, "Generic Bound Plains", seat="B", ref="opponent-land")
        early = self.add(engine, "Generic Bound Plains", seat="C", ref="already-tapped-land")
        self.add(engine, "Generic Bound Plains", seat="D", ref="untapped-opponent-land")
        own.tapped = early.tapped = True
        other = self.add(engine, "Generic Bound Body", seat="B", ref="tapped-nonland")
        other.tapped = True

        action = self.ready(session, spell, {"C": 1, "U": 1})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, session.state.players["A"].mana_pool["U"])

        self.assertEqual("A", session.state.priority_player)
        result = session.act("pilot:A", {"action_id": "pass"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("B", session.state.priority_player)
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"].startswith(f"activate:{later.ref}:"))
        result = session.act("pilot:B", {"action_id": offer["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.state.cards[later.object_id].tapped)

        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.assertEqual(2, session.state.players["A"].mana_pool["U"])
        self.replay(session, load=True)

    def test_quantity_mana_spell_counts_at_resolution_and_replays(self):
        session=self.session(283004);engine=session.engine
        self.add(engine,'Generic Bound Body')
        self.add(engine,'Generic Bound Body',seat='B',ref='other-body')
        spell=self.add(engine,'Battle Hymn',zone='hand')
        later=self.add(engine,'Generic Public Mana Flash Body',zone='hand')
        action=self.ready(session,spell,{'R':1,'C':1})
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(0,session.state.players['A'].mana_pool['R'])
        # A real intervening cast makes a creature enter after the mana spell
        # was announced. The count must be sampled at the later instruction.
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        flash=next(row for row in actions if row.get('card')==later.ref)
        cast=session.act('pilot:A',{'action_id':flash['id'],'pay':'auto'})
        self.assertTrue(cast.ok,cast.summary)
        self.resolve(session)
        self.assertEqual(2,session.state.players['A'].mana_pool['R'])
        self.assertEqual('graveyard',session.state.cards[spell.object_id].zone)
        self.replay(session,load=True)

    def test_quantity_mana_other_gate_excludes_source_and_pays_mana_price(self):
        session=self.session(283013);engine=session.engine
        source=self.add(engine,"Baldur's Gate")
        self.add(engine,'Azorius Guildgate');self.add(engine,'Rakdos Guildgate')
        self.add(engine,'Azorius Guildgate',seat='B',ref='enemy-gate')
        self.ready(session,source,{'C':2})
        action=next(row for row in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if row.get('source')==source.ref and row.get('choice_schema'))
        self.assertEqual(2,action['choice_schema']['mana_output']['total'])
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto','mana_choice':'R'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual((2,0),(session.state.players['A'].mana_pool['R'],session.state.players['A'].mana_pool['C']))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.replay(session,load=True)

    def test_original_nykthos_pays_its_cost_for_selected_current_devotion_and_replays(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        for index, (color, expected) in enumerate((("G", 3), ("U", 0))):
            with self.subTest(color=color):
                session = self.session(283050 + index)
                engine = session.engine
                land = self.add(engine, "Nykthos, Shrine to Nyx")
                self.add(engine, "Circle of Dreams Druid", ref="ordinary-devotion")
                self.add(engine, "Circle of Dreams Druid", seat="B", ref="other-devotion")
                phased = self.add(engine, "Circle of Dreams Druid", ref="phased-devotion")
                phased.phased_out = True
                private = self.add(engine, "Generic Bound Growth", zone="hand", seat="C", ref="private-C-devotion")
                original = self.db.lookup(land.printed_name, fuzzy=False)
                program = compile_best_available_card_program(self.db, original, semantic_registry=engine.semantics,
                    capability_registry=self.registry, capability_profile="commander_review")
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.ready(session, land, {"C": 2})
                actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
                offered = [action for action in actions if action["id"].startswith("activate:" + land.ref + ":")]
                self.assertEqual(2, len(offered))
                choice_action = next(action for action in offered if "mana_choice" in (action.get("choice_schema") or {}))
                self.assertTrue(choice_action["mana_ability"])
                field = next(field for field in choice_action["form"]["fields"] if field["name"] == "mana_choice")
                self.assertEqual(set("WUBRG"), {option["value"] for option in field["options"]})
                self.assertNotIn(private.ref, str(session.packet("pilot:B", full=True)))
                self.checkpoint(session)
                before = authoritative_state_hash(session.state)
                for seat, response in (("B", {"mana_choice": color}), ("A", {"mana_choice": "C"}),
                                       ("A", {"mana_output": {color: 90}})):
                    denied = session.act("pilot:" + seat, {"action_id": choice_action["id"], **response})
                    self.assertFalse(denied.ok, denied.summary)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", {"action_id": choice_action["id"], "mana_choice": color, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(expected, session.state.players["A"].mana_pool.get(color, 0))
                self.assertTrue(session.state.cards[land.object_id].tapped)
                self.assertEqual([], session.state.stack)
                self.replay(session, load=True)

    def test_quantity_mana_controller_query_is_offered_accepted_and_replayed(self):
        session=self.session(283001);engine=session.engine
        source=self.add(engine,'Circle of Dreams Druid',seat='B')
        engine.change_control(source.object_id,'A',reason='Mana activating controller')
        source.acquired_control_turn_count=-1
        self.add(engine,'Generic Bound Body')
        self.add(engine,'Generic Bound Body',seat='B',ref='enemy-body')
        private=self.add(engine,'Generic Bound Growth',seat='C',zone='hand',ref='private-c')
        action=self.ready(session,source,{})
        self.assertTrue(action.get('mana_ability'))
        self.assertNotIn(private.ref,str(session.packet('pilot:B',full=True)))
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:B',{'action_id':action['id']})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(2,session.state.players['A'].mana_pool['G'])
        self.assertEqual(0,session.state.players['B'].mana_pool['G'])
        self.assertEqual([],session.state.stack)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.replay(session,load=True)

    def test_quantity_mana_source_cost_uses_postcost_and_predeparture_values(self):
        session=self.session(283002);engine=session.engine
        source=self.add(engine,'Lotus Blossom')
        source.counters['petal']=3
        action=self.ready(session,source,{})
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'mana_choice':'U'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(3,session.state.players['A'].mana_pool['U'])
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.assertEqual({},session.state.cards[source.object_id].counters)
        self.replay(session,load=True)

    def test_paid_sacrifice_mana_uses_the_committed_creature_and_replays(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.public_quantity_reductions import public_mana_value

        cases = (
            (283040, "Soldevi Adnate", None, 2),
            (283041, "Illuminor Szeras", "Generic Bound Body", 1),
            (283042, "Illuminor Szeras", "Clone", 0),
            (283043, "Soldevi Adnate", "Ornithopter", 0),
            (283044, "Priest of Yawgmoth", "Sol Ring", 1),
        )
        for seed, name, other, expected in cases:
            with self.subTest(source=name, cost=other):
                session = self.session(seed)
                engine = session.engine
                source = self.add(engine, name)
                paid = self.add(engine, other) if other is not None else source
                noncandidate = self.add(engine, "Generic Bound Body" if other == "Sol Ring" else "Sol Ring",
                                         ref="wrong-paid-type")
                rival = self.add(engine, "Ornithopter", seat="D", ref="foreign-creature")
                if other == "Clone":
                    paid.annotations["copy_overrides"] = engine._copyable_characteristics(rival)
                    self.assertEqual(0, public_mana_value(engine._effective_card_data(paid)))
                private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand", ref="private-C-payer")
                record = self.db.lookup(name, fuzzy=False)
                program = compile_best_available_card_program(self.db, record, semantic_registry=engine.semantics,
                    capability_registry=self.registry, capability_profile="commander_review")
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                action = self.ready(session, source, {})
                self.assertTrue(action["mana_ability"])
                ability, = engine._activated_abilities(source)
                self.assertFalse(engine._mana_modes_for_ability("A", source, ability))
                self.assertNotIn(private.ref, str(session.packet("pilot:B", full=True)))
                self.checkpoint(session)
                initial = authoritative_state_hash(session.state)
                unauthorized = [("pilot:B", paid.ref), ("pilot:A", noncandidate.ref), ("pilot:A", rival.ref)]
                if name == "Illuminor Szeras":
                    unauthorized.append(("pilot:A", source.ref))
                for principal, ref in unauthorized:
                    rejected = session.act(principal, {"action_id": action["id"], "cost_cards": [ref]})
                    self.assertFalse(rejected.ok, rejected.summary)
                    self.assertEqual(initial, authoritative_state_hash(session.state))
                forged = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [paid.ref],
                                                "mana_output": {"B": expected + 1}})
                self.assertFalse(forged.ok, forged.summary)
                self.assertEqual(initial, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [paid.ref]})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(expected, session.state.players["A"].mana_pool.get("B", 0))
                self.assertEqual("graveyard", session.state.cards[paid.object_id].zone)
                if other == "Clone":
                    self.assertEqual(4, public_mana_value(engine._effective_card_data(session.state.cards[paid.object_id])))
                self.assertEqual([], session.state.stack)
                if paid is not source:
                    self.assertTrue(session.state.cards[source.object_id].tapped)
                self.replay(session, load=True)

    def test_quantity_mana_counter_cost_is_removed_before_counting(self):
        session=self.session(283005);engine=session.engine
        source=self.add(engine,'Generic Public Counter Mana');source.counters['charge']=3
        action=self.ready(session,source,{})
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(2,session.state.cards[source.object_id].counters['charge'])
        self.assertEqual(2,session.state.players['A'].mana_pool['C'])
        self.replay(session,load=True)

    def test_quantity_mana_mixed_allocation_and_zero_output_are_legal(self):
        session=self.session(283006);engine=session.engine
        source=self.add(engine,'Generic Public Mixed Mana')
        for index in range(3):self.add(engine,'Generic Bound Body',ref=f'own-{index}')
        action=self.ready(session,source,{})
        choice=action['choice_schema']['mana_output']
        self.assertEqual(['G','U'],choice['allowed_colors']);self.assertEqual(3,choice['total'])
        self.checkpoint(session);before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:A',{'action_id':action['id'],'mana_output':{'R':3}})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'mana_output':{'G':1,'U':2}})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual((1,2),(session.state.players['A'].mana_pool['G'],session.state.players['A'].mana_pool['U']))
        self.replay(session,load=True)
        empty=self.session(283007);source=self.add(empty.engine,'Generic Public Mixed Mana')
        action=self.ready(empty,source,{});self.checkpoint(empty)
        accepted=empty.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary);self.assertTrue(empty.state.cards[source.object_id].tapped)
        self.assertEqual(0,sum(empty.state.players['A'].mana_pool.values()))
        self.replay(empty,load=True)

    def test_quantity_mana_graveyard_count_includes_paid_source_sacrifice(self):
        session=self.session(283008);engine=session.engine
        source=self.add(engine,'Generic Public Grave Mana')
        self.add(engine,'Generic Bound Body',zone='graveyard')
        action=self.ready(session,source,{})
        self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(2,session.state.players['A'].mana_pool['B'])
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.replay(session,load=True)

    def test_quantity_mana_cleared_source_mutant_is_killed(self):
        from quorune import mana_activation
        original=mana_activation.mana_output_for_ability
        def cleared(host,seat,source,ability,response,**kwargs):
            return original(host,seat,source,ability,response)
        with patch.object(mana_activation,'mana_output_for_ability',side_effect=cleared):
            with self.assertRaises(AssertionError):
                self.test_quantity_mana_source_cost_uses_postcost_and_predeparture_values()

    def test_quantity_mana_unknown_counter_is_rejected_but_known_zero_pays(self):
        session=self.session(283009);engine=session.engine
        source=self.add(engine,'Lotus Blossom');source.counters['petal']=None
        ability=next(row for row in engine._activated_abilities(source) if row.dynamic_mana_output is not None)
        before=authoritative_state_hash(session.state)
        from quorune.errors import GameRuleError
        with self.assertRaises(GameRuleError):engine._mana_modes_for_ability('A',source,ability)
        self.assertEqual(before,authoritative_state_hash(session.state))
        source.counters.clear()
        action=self.ready(session,source,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.replay(session,load=True)

    def test_quantity_mana_current_source_power_and_restricted_provenance(self):
        session=self.session(283010);engine=session.engine
        source=self.add(engine,'Viridian Joiner');source.counters['+1/+1']=2
        source.acquired_control_turn_count=-1
        action=self.ready(session,source,{});self.checkpoint(session)
        self.assertEqual(3,engine._numeric_stat(source.object_id,'power'))
        accepted=session.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(3,session.state.players['A'].mana_pool['G'])
        self.replay(session,load=True)
        restricted=self.session(283011);engine=restricted.engine
        source=self.add(engine,'Generic Public Restricted Mana');self.add(engine,'Generic Bound Body')
        action=self.ready(restricted,source,{});self.checkpoint(restricted)
        accepted=restricted.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(1,restricted.state.players['A'].mana_pool['G'])
        ability=next(row for row in engine._activated_abilities(source) if row.dynamic_mana_output is not None)
        self.assertIsNotNone(ability.mana_spend_restriction)
        self.assertIn(ability.mana_spend_restriction,str(restricted.state.players['A'].stats))
        self.replay(restricted,load=True)

    def test_actual_seance_board_mana_pays_for_a_spirit_and_rejects_a_human(self):
        session = self.session(283068)
        engine = session.engine
        board = self.add(engine, "Séance Board")
        board.counters["soul"] = 2
        spirit = self.add(engine, "Kami of False Hope", zone="hand")
        human = self.add(engine, "Generic Bound Body", zone="hand")
        self.assert_closed(session, board)

        action = self.ready(session, board, {})
        self.assertEqual(2, action["choice_schema"]["mana_output"]["total"])
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        mixed = {"action_id": action["id"], "mana_output": {"W": 1, "B": 1}}
        self.assertFalse(session.act("pilot:A", mixed).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

        accepted = session.act("pilot:A", {"action_id": action["id"], "mana_output": {"W": 2}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(session.state.cards[board.object_id].tapped)
        self.assertFalse(session.state.stack)

        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row.get("card") == human.ref for row in actions))
        spirit_cast, = (row for row in actions if row.get("card") == spirit.ref)
        accepted = session.act("pilot:A", {"action_id": spirit_cast["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual("battlefield", session.state.cards[spirit.object_id].zone)
        self.assertEqual(1, session.state.players["A"].mana_pool["W"])
        self.replay(session, load=True)

    def test_quantity_mana_pure_tap_producer_pays_real_cast(self):
        session=self.session(283012);engine=session.engine
        source=self.add(engine,'Circle of Dreams Druid');source.acquired_control_turn_count=-1
        spell=self.add(engine,'Generic Bound Growth',zone='hand');target=self.add(engine,'Generic Bound Body')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto','targets':[target.ref]})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(1,session.state.players['A'].mana_pool['G'])
        self.resolve(session)
        self.replay(session,load=True)

    def test_quantity_mana_negative_source_power_and_history_use_existing_producers(self):
        session=self.session(283014);engine=session.engine
        source=self.add(engine,'Generic Public Mana Negative Power');source.acquired_control_turn_count=-1
        action=self.ready(session,source,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id']})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        self.replay(session,load=True)
        history=self.session(283015);engine=history.engine
        spell=self.add(engine,'Generic Public Mana History',zone='hand')
        action=self.ready(history,spell,{});self.checkpoint(history)
        accepted=history.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(history)
        self.assertEqual(43,history.state.players['A'].life)
        self.assertEqual(3,history.state.players['A'].mana_pool['G'])
        self.replay(history,load=True)

    def test_quantity_mana_invalid_allocation_rolls_back(self):
        session=self.session(283003);engine=session.engine
        source=self.add(engine,'Lotus Blossom');source.counters['petal']=3
        action=self.ready(session,source,{})
        self.checkpoint(session)
        for bundle in ({'U':4},{'U':1,'G':2},{'C':3},{'U':True},{'U':-3}):
            before=authoritative_state_hash(session.state)
            rejected=session.act('pilot:A',{'action_id':action['id'],'mana_output':bundle})
            self.assertFalse(rejected.ok,rejected.summary)
            self.assertEqual(before,authoritative_state_hash(session.state))
        source=session.state.cards[source.object_id]
        self.assertEqual('battlefield',source.zone);self.assertFalse(source.tapped)
        self.assertEqual(3,source.counters['petal'])

    def test_actual_threshold_mana_counts_tokens_and_funds_an_ordinary_cast(self):
        game = self.session(60500601)
        source = self.add(game.engine, THRESHOLD_MANA_CARD)
        source.acquired_control_turn_count = -1
        self.add(game.engine, "Grizzly Bears", ref="threshold-owned-creature")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="threshold-foreign-creature")
        raise_spell = self.add(game.engine, "Raise the Alarm", zone="hand")
        priced = self.add(game.engine, "Grizzly Bears", zone="hand", ref="threshold-paid-creature")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1, "W": 1})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": "cast:" + raise_spell.ref,
                                      "pay": "manual", "payment": {"C": 1, "W": 1}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(2, sum(card.is_token and card.controller == "A" and card.zone == "battlefield"
                                for card in game.state.cards.values()))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.priority(game, "A")
        action = "cast:" + priced.ref
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(action, tuple(row["id"] for row in actions))
        result = game.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        item, = game.state.stack
        self.assertEqual(priced.object_id, item.card_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[priced.object_id].zone)
        self.replay(game, load=True)

    def test_actual_threshold_mana_falls_to_one_after_a_creature_phases_out(self):
        game = self.session(60500602)
        source = self.add(game.engine, THRESHOLD_MANA_CARD)
        source.acquired_control_turn_count = -1
        creatures = [self.add(game.engine, "Grizzly Bears", ref=f"threshold-counted-{index}") for index in range(3)]
        self.add(game.engine, "Grizzly Bears", seat="B", ref="threshold-uncontrolled-creature")
        answer = self.add(game.engine, "Reality Ripple", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.assert_closed(game, answer)
        self.prepare(game, actor="B", active="B", mana={"C": 1, "U": 1})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast(game, "B", answer, [creatures[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[creatures[-1].object_id].phased_out)
        game = self.replay(game, load=True)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        command = {"action_id": offer["id"]}
        checkpoint = authoritative_state_hash(game.state)
        for actor, candidate in (("B", command), ("A", {**command, "mana_output": {"G": 2}})):
            result = game.act("pilot:" + actor, candidate)
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(checkpoint, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_threshold_mana_requires_the_exact_output_and_tap_price(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.public_quantity_mana_abilities import (
            PUBLIC_QUANTITY_MANA_HANDLER_ID, PublicQuantityActivatedManaAbilitySpec,
        )

        cap = CONTROLLED_CREATURE_THRESHOLD_MANA_CAPABILITY
        report, semantics = register_card(self.db, self.registry, THRESHOLD_MANA_CARD)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = semantics.programs_for_oracle(report["oracle_id"])
        program, = (row for row in programs if cap in row.capability_dependencies)
        handler, = (value for value in program.handlers if value["handler_id"] == PUBLIC_QUANTITY_MANA_HANDLER_ID)
        spec = PublicQuantityActivatedManaAbilitySpec.from_dict(handler["ability"])
        self.assertTrue(spec.costs.tap_source)
        self.assertEqual((4, ("G",)), (spec.output.amount.minimum_creatures, spec.output.colors))
        self.assertEqual(spec, PublicQuantityActivatedManaAbilitySpec.from_dict(spec.to_dict()))
        deps = tuple(value for value in program.capability_dependencies if value != cap)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + cap, bound["blockers"])
        source = self.db.lookup(THRESHOLD_MANA_CARD, fuzzy=False)
        for old, new in (("{T}:", "{1}, {T}:"), ("four or more", "four or fewer"),
                         ("more creatures", "more other creatures"), ("{G}{G} instead", "{G}{U} instead")):
            candidate = replace(source, oracle_text=source.oracle_text.replace(old, new))
            result = compile_oracle_card(candidate, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", result.status)


if __name__=='__main__':
    unittest.main()


class TapOnlyDevotionManaNativeTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Nyx Lotus"

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name) / "tap-devotion-mana.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/nyx-lotus-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Sliver Hivelord"
        cls.deck = DeckDefinition("Tap devotion mana", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        pass

    def actions(self, game, source):
        self.priority(game, "A")
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in offered if row["id"].startswith(f"activate:{source.ref}:")]

    def reject(self, game, seat, command):
        initial = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(initial, authoritative_state_hash(game.state))

    def choose(self, game, source, color):
        action, = self.actions(game, source)
        self.assertTrue(action["mana_ability"])
        self.assertEqual(set("WUBRG"), set(action["choice_schema"]["mana_choice"]["legal_values"]))
        command = {"action_id": action["id"], "mana_choice": color}
        self.reject(game, "B", command)
        self.reject(game, "A", {"action_id": action["id"]})
        self.reject(game, "A", {**command, "mana_choice": "C"})
        self.reject(game, "A", {**command, "mana_output": {color: 90}})
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        return command

    def test_original_nyx_enters_tapped_and_can_tap_for_an_explicit_zero_color(self):
        game = self.session(1390004)
        source = self.add(game.engine, self.source_name, zone="hand")
        untap = self.add(game.engine, "Dramatic Reversal", zone="hand")
        self.add(game.engine, "Porcelain Legionnaire", seat="B")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="nyx-hidden-other-hand")
        for card in (source, untap):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 5, "U": 1})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        source = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", True), (source.zone, source.tapped))
        self.assertEqual([], self.actions(game, source))
        self.cast(game, "A", untap)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        command = self.choose(game, game.state.cards[source.object_id], "W")
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
        self.assertEqual([], self.actions(game, game.state.cards[source.object_id]))
        self.reject(game, "A", command)
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_mixed_symbols_and_current_control_recompute_after_native_interaction(self):
        from quorune.attachments import attach_objects
        from quorune.devotion import current_devotion

        game = self.session(1390005)
        source = self.add(game.engine, self.source_name)
        hybrid = self.add(game.engine, "Kitchen Finks", seat="B")
        game.engine.change_control(hybrid.object_id, "A", reason="A is the current permanent controller")
        self.add(game.engine, "Reaper King")
        self.add(game.engine, "Porcelain Legionnaire")
        phased = self.add(game.engine, "Porcelain Legionnaire", ref="nyx-phased")
        phased.phased_out = True
        self.add(game.engine, "Sol Ring")
        self.add(game.engine, "Matter Reshaper")
        self.add(game.engine, "Porcelain Legionnaire", seat="B", ref="opponent-phyrexian")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B")
        aura = self.add(game.engine, "Pacifism")
        attach_objects(game.state.cards, aura, enemy, source_timestamp=aura.zone_timestamp, players=game.state.players)
        hidden = self.add(game.engine, "Porcelain Legionnaire", seat="C", zone="hand", ref="nyx-private")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        for card in (source, bounce):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.config.semantic_policy = "trusted_only"
        self.assertEqual(5, current_devotion(game.engine, "A", ("W",)))
        self.assertEqual(3, current_devotion(game.engine, "A", ("G",)))
        self.checkpoint(game)
        self.cast(game, "B", bounce, [hybrid.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("hand", "B"), (game.state.cards[hybrid.object_id].zone, game.state.cards[hybrid.object_id].owner))
        game = self.replay(game, load=True)
        self.choose(game, game.state.cards[source.object_id], "W")
        self.assertEqual(3, game.state.players["A"].mana_pool["W"])
        self.assertEqual(0, game.state.players["B"].mana_pool["W"])
        for seat in "ABD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_native_automatic_cast_funds_one_color_and_rechecks_after_tap(self):
        from quorune.devotion import current_devotion

        game = self.session(1390006)
        source = self.add(game.engine, self.source_name)
        self.add(game.engine, "Kalonian Tusker")
        self.add(game.engine, "Grizzly Bears")
        spell = self.add(game.engine, "Centaur Courser", zone="hand")
        for card in (source, spell):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        command = {"action_id": offered["id"], "pay": "auto"}
        self.reject(game, "B", command)

        def changed_on_tap(host, seat, colors):
            amount = current_devotion(host, seat, colors)
            return max(0, amount - 1) if host.state.cards[source.object_id].tapped else amount

        with patch("quorune.devotion.current_devotion", side_effect=changed_on_tap):
            self.reject(game, "A", command)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        item, = game.state.stack
        self.assertEqual(("spell", spell.object_id), (item.kind, item.card_object_id))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        produced, = [event for event in game.state.events if event.code == "mana.produce" and event.details["source"] == source.ref]
        self.assertEqual({"G": 3}, produced.details["bundle"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_tap_only_version_preserves_paid_transport_and_checks_separate_price(self):
        from quorune.compiler.public_quantity_mana import chosen_devotion_mana_template
        from quorune.public_quantity_mana_model import (
            CHOSEN_DEVOTION_MANA_VERSION, TAP_DEVOTION_MANA_CAPABILITY, TAP_DEVOTION_MANA_VERSION,
        )

        body = "Choose a color. Add an amount of mana of that color equal to your devotion to that color."
        original = self.db.lookup(self.source_name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(original, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        mana, = [node for node in ir.faces[0].nodes if node.kind == "mana_ability"]
        self.assertIn(TAP_DEVOTION_MANA_CAPABILITY, mana.capability_dependencies)
        paid = chosen_devotion_mana_template(body)
        tap = chosen_devotion_mana_template(body, tap_only=True)
        self.assertEqual(CHOSEN_DEVOTION_MANA_VERSION, paid.schema_version)
        self.assertEqual(TAP_DEVOTION_MANA_VERSION, tap.schema_version)
        self.assertEqual(tap, PublicQuantityManaOutput.from_dict(tap.to_dict()))
        tap_price, = parse_activated_abilities(card_name=original.name, oracle_text="{T}: " + body)
        paid_price, = parse_activated_abilities(card_name=original.name, oracle_text="{2}, {T}: " + body)
        self.assertIsNone(compile_public_quantity_activated_mana_ability(tap_price, paid))
        self.assertIsNone(compile_public_quantity_activated_mana_ability(paid_price, tap))
        forged = {**tap.to_dict(), "colors": ["B", "C", "G", "R", "U", "W"]}
        with self.assertRaises(ValueError):
            PublicQuantityManaOutput.from_dict(forged)
        with patch("quorune.compiler.public_quantity_mana_nodes.chosen_devotion_mana_template", return_value=None):
            stripped = compile_oracle_card(original, **options)
        self.assertEqual((mana.span,), tuple(residual.span for residual in stripped.material_residuals))


class ControlledPowerManaRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "power-conditioned-mana.sqlite3"
        fixture_root = ROOT / "tests/fixtures"
        build_fixture_database([
            fixture_root / "bound-effect-program-cards.json",
            fixture_root / "controlled-creature-power-mana-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Effective power mana", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @staticmethod
    def power_mana_offer(game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((action for action in actions if action["id"] == f"activate:{source.ref}:ab1"), None)

    def test_power_threshold_keeps_the_printed_fixed_mana_symbol(self):
        for enough in (False, True):
            with self.subTest(qualifies=enough):
                game = self.session(605911 + enough)
                source = self.add(game.engine, "Raucous Audience")
                source.acquired_control_turn_count = -1
                ally = self.add(game.engine, "Generic Bound Body", ref="ALLIED")
                rival = self.add(game.engine, "Generic Bound Body", ref="RIVAL", seat="B")
                rival.counters["+1/+1"] = 6
                base = game.engine._numeric_stat(ally.object_id, "power")
                ally.counters["+1/+1"] = (4 if enough else 3) - base
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                offer = self.power_mana_offer(game, source)
                self.assertIsNotNone(offer)
                command = {"action_id": offer["id"]}
                before = authoritative_state_hash(game.state)
                for wrong in ({"G": 1 if enough else 2}, {"R": 1 + enough}):
                    self.assertFalse(game.act("pilot:A", {**command, "mana_output": wrong}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                paid = game.act("pilot:A", command)
                self.assertTrue(paid.ok, paid.summary)
                self.assertEqual(1 + enough, game.state.players["A"].mana_pool["G"])
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_each_player_draws_using_the_resolving_sources_charge_counters(self):
        for amount in (0, 2):
            with self.subTest(counters=amount):
                game = self.session(605914 + amount)
                source = self.add(game.engine, "Otherworld Atlas")
                source.counters["charge"] = amount
                source.counters["unrelated"] = 3
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(r for r in rows if r["id"] == f"activate:{source.ref}:ab2")
                before = [len(game.state.players[seat].zones["hand"]) for seat in "ABCD"]
                accepted = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual(1, len(game.state.stack))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                actual = [len(game.state.players[seat].zones["hand"]) for seat in "ABCD"]
                self.assertEqual([n + amount for n in before], actual)
                self.replay(game, load=True)

    def test_power_mana_uses_live_controlled_power_for_the_offered_and_paid_amount(self):
        from common import packet_without_decision_capability

        game = self.session(605901)
        source = self.add(game.engine, "Ilysian Caryatid")
        source.acquired_control_turn_count = -1
        creature = self.add(game.engine, "Generic Bound Body", ref="power:A:ordinary")
        foreign = self.add(game.engine, "Generic Bound Body", seat="B", ref="power:B:large")
        foreign.counters["+1/+1"] = 6
        phased = self.add(game.engine, "Generic Bound Body", ref="power:A:phased")
        phased.counters["+1/+1"] = 6
        phased.phased_out = True
        grow = self.add(game.engine, "Generic Bound Growth", zone="hand", ref="private:A:grow")
        concealed = self.add(game.engine, "Generic Bound Plains", seat="D", zone="hand", ref="private:D:power")
        self.assert_closed(game, source)
        self.prepare(game, mana={"G": 1})
        self.checkpoint(game)
        before_buff = self.power_mana_offer(game, source)
        self.assertIsNotNone(before_buff)
        self.assertEqual(1, before_buff["choice_schema"]["mana_output"]["total"])
        self.cast(game, "A", grow, [creature.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.engine._numeric_stat(creature.object_id, "power"))
        offer = self.power_mana_offer(game, source)
        self.assertIsNotNone(offer)
        output = offer["choice_schema"]["mana_output"]
        self.assertEqual(2, output["total"])
        self.assertEqual(set("WUBRG"), set(output["allowed_colors"]))
        self.assertTrue(output["single_color"])
        command = {"action_id": offer["id"]}
        before = authoritative_state_hash(game.state)
        for seat, invalid in (("A", {"U": 1, "G": 1}), ("A", {"U": 1}),
                              ("A", {"C": 2}), ("B", {"U": 2})):
            result = game.act("pilot:" + seat, {**command, "mana_output": invalid})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {**command, "mana_output": {"U": 2}})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(2, game.state.players["A"].mana_pool["U"])
        self.assertFalse(game.state.stack)
        for seat in "ABC":
            packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(concealed.ref, json.dumps(packet))
            self.assertNotIn(concealed.object_id, json.dumps(packet))
        self.replay(game, load=True)

    def test_power_mana_does_not_offer_a_new_source_and_pays_one_without_a_match(self):
        casting = self.session(605902)
        fresh = self.add(casting.engine, "Ilysian Caryatid", zone="hand")
        self.assert_closed(casting, fresh)
        self.prepare(casting, mana={"C": 1, "G": 1})
        self.checkpoint(casting)
        self.cast(casting, "A", fresh)
        self.assertIsNone(self.resolve(casting))
        self.assertEqual("battlefield", casting.state.cards[fresh.object_id].zone)
        self.assertIsNone(self.power_mana_offer(casting, fresh))
        before = authoritative_state_hash(casting.state)
        denied = casting.act("pilot:A", {"action_id": f"activate:{fresh.ref}:ab1", "mana_output": {"G": 1}})
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, authoritative_state_hash(casting.state))
        self.replay(casting, load=True)

        game = self.session(605904)
        source = self.add(game.engine, "Ilysian Caryatid")
        source.acquired_control_turn_count = -1
        foreign = self.add(game.engine, "Generic Bound Body", seat="B")
        foreign.counters["+1/+1"] = 5
        self.prepare(game)
        self.checkpoint(game)
        offer = self.power_mana_offer(game, source)
        self.assertIsNotNone(offer)
        self.assertEqual(1, offer["choice_schema"]["mana_output"]["total"])
        result = game.act("pilot:A", {"action_id": offer["id"], "mana_output": {"G": 1}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.replay(game, load=True)

    def test_power_mana_funds_a_native_double_color_cast_when_its_source_qualifies(self):
        game = self.session(605903)
        source = self.add(game.engine, "Ilysian Caryatid")
        source.acquired_control_turn_count = -1
        source.counters["+1/+1"] = 3
        spell = self.add(game.engine, "Generic Double Blue Cost", zone="hand")
        self.assert_closed(game, source)
        self.assert_closed(game, spell)
        self.prepare(game)
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_power_mana_demotes_if_lowering_or_the_exact_capability_is_removed(self):
        from quorune.public_quantity_mana_model import CONTROLLED_CREATURE_POWER_MANA_CAPABILITY

        def witness():
            card = self.db.lookup("Ilysian Caryatid", fuzzy=False)
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertIn(CONTROLLED_CREATURE_POWER_MANA_CAPABILITY, node.capability_dependencies)
            data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(record for record in data["capabilities"]
                       if record["id"] == CONTROLLED_CREATURE_POWER_MANA_CAPABILITY)
            row.update(status="blocked", blockers=["effective power threshold withdrawn"])
            blocked_registry = CapabilityRegistry(data)
            blocked_registry.mark_evidence_verified("0" * 64)
            blocked = compile_oracle_card(card, capability_registry=blocked_registry, capability_profile="commander_review")
            self.assertTrue(blocked.material_residuals)
            for text in (
                card.oracle_text.replace("power", "toughness"),
                card.oracle_text.replace("or greater", "or less"),
                card.oracle_text.replace("{T}:", "{1}, {T}:"),
                card.oracle_text.replace("any one color", "any combination of colors"),
            ):
                candidate = replace(card, oracle_text=text)
                self.assertTrue(compile_oracle_card(candidate, capability_registry=self.registry,
                                                    capability_profile="commander_review").material_residuals)

        witness()
        with patch("quorune.compiler.public_quantity_mana_nodes.controlled_creature_power_mana_template",
                   return_value=None):
            with self.assertRaises(AssertionError):
                witness()
