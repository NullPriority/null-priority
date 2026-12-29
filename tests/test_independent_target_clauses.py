"""Independent printed target occurrences reuse the existing spell composer."""
import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace
from quorune.oracle_ir import compile_oracle_card,generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from test_granted_skulk import record
from fixture_db_support import attach_fixture_db_deck


_DRAW_AND_COUNTER_BODY = (
    "Target opponent draws three cards. "
    "Put two +1/+1 counters on up to one target creature you control."
)


class IndependentTargetClauseCompilerTests(unittest.TestCase):
    def test_named_fixed_damage_amounts_preserve_the_independent_optional_target(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.oracle_source_text import material_source_lines

        registry = load_default_capability_registry()
        options = {"capability_registry": registry, "capability_profile": "commander_review"}
        template = ("Ember Relay deals {amount} damage to target creature or planeswalker an opponent controls. "
                    "Put a +1/+1 counter on up to one target creature you control.")
        source = replace(record(template.format(amount=3), "Sorcery"), name="Ember Relay")
        for amount in (1, 3, 12):
            with self.subTest(amount=amount):
                card = replace(source, oracle_text=template.format(amount=amount))
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                damage, counter = ir.faces[0].nodes
                self.assertEqual(1, damage.span.line)
                self.assertEqual(1, counter.span.line)
                self.assertEqual(card.oracle_text, damage.text + " " + counter.text)
                spell, = generated_programs(
                    SimpleNamespace(rulings=lambda _: ()), card, trust_level="trusted", **options,
                )
                binding = bind_semantic_program_runtime(
                    spell, capability_registry=registry, profile="commander_review",
                )
                self.assertTrue(binding["strict"], binding["blockers"])
                self.assertEqual([(1, 1, "opponent"), (0, 1, "you")], [
                    (group["min"], group["max"], group["controller_relation"])
                    for group in spell.target_schema["groups"]
                ])
                hit, grant = spell.effects
                self.assertEqual((amount, "$target_group.clause_0.0"), (hit["amount"], hit["target"]))
                self.assertEqual((1, "$target_group.clause_1"), (grant["amount"], grant["cards"]))
        for text in (
            *(template.format(amount=value) for value in ("0", "-1", "03", "X", "that much")),
            source.oracle_text.replace("an opponent controls", "a teammate controls"),
            source.oracle_text.replace("creature you control", "creature an opponent controls"),
        ):
            with self.subTest(neighbor=text):
                self.assertEqual(1, len(tuple(material_source_lines(text, type_line=source.type_line))))
                self.assertTrue(compile_oracle_card(replace(source, oracle_text=text), **options).material_residuals)

    def test_draw_and_optional_counter_keep_their_own_source_spans_and_target_groups(self):
        registry = load_default_capability_registry()
        source = record(_DRAW_AND_COUNTER_BODY, 'Sorcery')
        ir = compile_oracle_card(source, capability_registry=registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        first, second = ir.faces[0].nodes
        self.assertEqual((0, 34, 35, len(_DRAW_AND_COUNTER_BODY)),
                         (first.span.start, first.span.end, second.span.start, second.span.end))
        self.assertEqual('draw', first.effects[0]['op'])
        self.assertEqual('place_counters_on_targets', second.effects[0]['op'])
        program, = generated_programs(SimpleNamespace(rulings=lambda _: ()), source,
                                      capability_registry=registry, capability_profile='commander_review',
                                      trust_level='trusted')
        groups = program.target_schema['groups']
        self.assertEqual([(1, 1), (0, 1)], [(group['min'], group['max']) for group in groups])
        self.assertEqual(('opponent', 'you'), (groups[0]['player_relation'], groups[1]['controller_relation']))
        for invalid in (
            _DRAW_AND_COUNTER_BODY.replace('up to one target', 'up to two target').replace('creature you', 'creatures you'),
            _DRAW_AND_COUNTER_BODY.replace('creature you control', 'creature an opponent controls'),
        ):
            with self.subTest(invalid=invalid):
                ir = compile_oracle_card(record(invalid, 'Sorcery'), capability_registry=registry,
                                         capability_profile='commander_review')
                self.assertNotEqual('exact', ir.status)

    def test_independent_bounded_target_sets_do_not_become_one_shared_set(self):
        from test_public_query_effect_amounts import query_amount_record,_NoRulingsDatabase
        from quorune.card_programs import compile_card_program,bind_card_program_runtime
        text=('Target opponent loses 1 life and you gain 1 life.\n'
            'Up to one target creature gets +1/+1 until end of turn.\n'
            'Up to one target creature gets -1/-1 until end of turn.')
        registry=load_default_capability_registry()
        program=compile_card_program(_NoRulingsDatabase(),query_amount_record(text,suffix=365211711),
            capability_registry=registry,capability_profile='commander_review',trust_level='trusted')
        self.assertEqual(3,len(program.abilities[0].target_schema['groups']))
        bound=bind_card_program_runtime(program,capability_registry=registry,profile='commander_review')
        self.assertTrue(bound['strict_capability_ready'],bound['blockers'])
        from copy import deepcopy
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        ability=program.abilities[0];effects=deepcopy(ability.effects)
        self.assertIn('cards',effects[1]);self.assertIn('cards',effects[2])
        effects[2]['cards']=effects[1]['cards']
        bad=replace(ability,effects=effects)
        bound=bind_semantic_program_runtime(bad,capability_registry=registry,profile='commander_review')
        self.assertFalse(bound['strict']);self.assertTrue(any('component owners and target roles' in b for b in bound['blockers']))

    def program(self,text):
        registry=load_default_capability_registry();card=record(text,'Instant')
        ir=compile_oracle_card(card,capability_registry=registry)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        programs=generated_programs(SimpleNamespace(rulings=lambda _:()),card,capability_registry=registry)
        self.assertEqual(1,len(programs));return ir,programs[0]

    def test_single_line_another_clause_preserves_distinct_roles_and_exact_source_spans(self):
        text='Target creature gets +1/+1 until end of turn. Another target creature gets -1/-1 until end of turn.'
        ir,program=self.program(text)
        self.assertEqual(2,len(ir.faces[0].nodes));self.assertTrue(program.target_schema.get('globally_distinct',False))
        self.assertEqual(['$target_group.clause_0.0','$target_group.clause_1.0'],[e['card'] for e in program.effects])
        self.assertEqual([(1,1),(-1,-1)],[(e['power'],e['toughness']) for e in program.effects])
        for node in ir.faces[0].nodes:self.assertEqual(node.text,text[node.span.start:node.span.end])
        self.assertEqual(['clause_0','clause_1'],[g['id'] for g in program.target_schema['groups']])

    def test_unqualified_target_occurrences_remain_separate_and_allow_the_same_object(self):
        text='Target creature gets +3/+0 until end of turn. Target creature gets +0/+3 until end of turn.'
        _ir,program=self.program(text)
        self.assertEqual(2,len(program.target_schema['groups']));self.assertFalse(program.target_schema.get('globally_distinct',False))
        self.assertEqual(['$target_group.clause_0.0','$target_group.clause_1.0'],[e['card'] for e in program.effects])

    def test_target_source_audit_keeps_previous_clause_distinctness_and_rejects_forged_context(self):
        from dataclasses import replace
        from quorune.compiler.target_effect_corpus_assurance import TargetEffectCorpusCollector,TargetEffectAssuranceError
        from quorune.compiler.program_composition import DISTINCT_CLAUSE_TARGET_COVERAGE
        text='Target creature gets +1/+1 until end of turn. Another target creature gets -1/-1 until end of turn.'
        card=record(text,'Instant');ir,_program=self.program(text)
        collector=TargetEffectCorpusCollector();collector.observe(card,ir);self.assertEqual(2,len(collector._observations))
        face=ir.faces[0];first,second=face.nodes
        changed=replace(second,runtime_coverage=tuple(v for v in second.runtime_coverage if v!=DISTINCT_CLAUSE_TARGET_COVERAGE))
        with self.assertRaisesRegex(TargetEffectAssuranceError,'differs from source lowering'):
            TargetEffectCorpusCollector().observe(card,replace(ir,faces=(replace(face,nodes=(first,changed)),)))
        changed=replace(first,runtime_coverage=(*first.runtime_coverage,DISTINCT_CLAUSE_TARGET_COVERAGE))
        with self.assertRaisesRegex(TargetEffectAssuranceError,'does not match its complete printed source'):
            TargetEffectCorpusCollector().observe(card,replace(ir,faces=(replace(face,nodes=(changed,second)),)))

    def test_stat_and_counter_source_keeps_leaf_rejection_and_complete_independent_composition(self):
        from quorune.compiler.fixed_target_effect_sequences import fixed_target_effect_sequence_template,fixed_target_characteristics_effect_template
        text='Target creature gets +1/+1 until end of turn. Put a +1/+1 counter on target creature.'
        self.assertIsNone(fixed_target_characteristics_effect_template(text))
        self.assertIsNone(fixed_target_effect_sequence_template(text,card_name='Generic Source'))
        ir,program=self.program(text)
        self.assertEqual(2,len(ir.faces[0].nodes));self.assertEqual(2,len(program.target_schema['groups']))
        self.assertFalse(program.target_schema.get('globally_distinct',False))
        self.assertEqual(2,len(program.effects));self.assertEqual((1,1),(program.effects[0]['power'],program.effects[0]['toughness']))

    def test_unrepresented_sibling_choices_and_ambiguous_another_chains_stay_residual(self):
        registry=load_default_capability_registry()
        for text in ('Target creature gets +1/+1 until end of turn. Another target creature gets -1/-1 until end of turn. Rewrite history.',
                'Target creature gets +1/+1 until end of turn. Another target creature gets -1/-1 until end of turn. Another target creature gains flying until end of turn.'):
            self.assertNotEqual('exact',compile_oracle_card(record(text,'Instant'),capability_registry=registry).status)

    def test_composed_public_query_clause_closes_without_activation_context(self):
        from quorune.compiler.program_composition import (
            COMPOSED_SPELL_EFFECT_SEQUENCE,
            is_closed_composed_spell_effect_program,
        )
        from quorune.compiler.program_generation import _closed_effect_recognizers

        _, program = self.program(
            "Target creature gets +1/+1 until end of turn. "
            "Put a +1/+1 counter on target creature for each Elf you control."
        )
        self.assertEqual(COMPOSED_SPELL_EFFECT_SEQUENCE, program.provenance["template_id"])
        self.assertTrue(is_closed_composed_spell_effect_program(
            program, component_recognizers=_closed_effect_recognizers(),
        ))

    def test_existing_composition_certificate_rejects_a_dropped_distinct_constraint_or_marker(self):
        from dataclasses import replace
        from copy import deepcopy
        from quorune.compiler.program_composition import is_closed_composed_spell_effect_program,DISTINCT_CLAUSE_TARGET_COVERAGE
        from quorune.compiler.program_generation import _closed_effect_recognizers
        _,program=self.program('Target creature gets +1/+1 until end of turn. Another target creature gets -1/-1 until end of turn.')
        closed=lambda p:is_closed_composed_spell_effect_program(p,component_recognizers=_closed_effect_recognizers())
        self.assertTrue(closed(program))
        self.assertFalse(closed(replace(program,target_schema={k:v for k,v in program.target_schema.items() if k!='globally_distinct'})))
        provenance=deepcopy(program.provenance)
        for component in provenance['components']:component['coverage']=[v for v in component['coverage'] if v!=DISTINCT_CLAUSE_TARGET_COVERAGE]
        self.assertFalse(closed(replace(program,provenance=provenance)))

    def test_another_role_marker_omission_mutation_is_killed(self):
        from unittest.mock import patch
        import quorune.compiler.independent_target_rows as owner
        original=owner.independent_target_source_rows
        def omitted(*args,**kwargs):
            rows,_spans=original(*args,**kwargs);return rows,set()
        with patch.object(owner,'independent_target_source_rows',side_effect=omitted):
            result=unittest.TestResult()
            IndependentTargetClauseCompilerTests('test_single_line_another_clause_preserves_distinct_roles_and_exact_source_spans').run(result)
        self.assertFalse(result.errors,result.errors);self.assertTrue(result.failures)


import json,tempfile
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class IndependentTargetClauseNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'independent-targets.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/independent-target-clause-cards.json'],path)
        attach_fixture_db_deck(
            cls,
            path,
            'Independent target clauses',
            commander='Isamaru, Hound of Konda',
            land_count=14,
        )

    def reject(self,s,seat,command):
        before=authoritative_state_hash(s.state);result=s.act('pilot:'+seat,command)
        self.assertFalse(result.ok,result.summary);self.assertEqual(before,authoritative_state_hash(s.state))

    def stats(self,s,card):return tuple(s.engine._numeric_stat(card.object_id,k) for k in ('power','toughness'))

    def test_actual_consume_strength_offers_distinct_roles_and_applies_only_each_roles_scalar_result(self):
        s=self.session(115360121);spell=self.add(s.engine,'Consume Strength',zone='hand')
        first=self.add(s.engine,'Phyrexian Walker',seat='B',ref='independent-positive')
        second=self.add(s.engine,'Phyrexian Walker',seat='D',ref='independent-negative')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='independent-private')
        self.assert_closed(s,spell);self.prepare(s,mana={'B':1,'G':1,'C':1});self.checkpoint(s)
        action=next(r for r in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if r['id']=='cast:'+spell.ref)
        self.assertEqual(2,len(action['target_schema']['groups']));self.assertTrue(action['target_schema']['globally_distinct'])
        self.reject(s,'A',{'action_id':action['id'],'targets':[first.ref,first.ref],'pay':'auto'})
        self.reject(s,'C',{'action_id':action['id'],'targets':[first.ref,second.ref],'pay':'auto'})
        self.cast(s,'A',spell,[first.ref,second.ref]);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual((2,5),self.stats(s,first));self.assertEqual((-2,1),self.stats(s,second))
        for viewer in 'ABD':self.assertNotIn(private.ref,json.dumps(s.packet('pilot:'+viewer,full=True)))
        self.replay(s,load=True)

    def test_actual_martial_glory_keeps_same_object_legal_and_partial_blink_is_local_to_its_role(self):
        for same in (True,False):
            with self.subTest(same=same):
                s=self.session(115360130+int(same));spell=self.add(s.engine,'Martial Glory',zone='hand')
                first=self.add(s.engine,'Phyrexian Walker',seat='B',ref='independent-martial-first')
                second=first if same else self.add(s.engine,'Phyrexian Walker',seat='D',ref='independent-martial-second')
                blink=self.add(s.engine,'Cloudshift',seat='B',zone='hand');self.add(s.engine,'Plains',seat='B')
                self.assert_closed(s,spell);self.assert_closed(s,blink)
                self.prepare(s,mana={'R':1,'W':1});self.checkpoint(s);self.cast(s,'A',spell,[first.ref,second.ref])
                if not same:self.cast(s,'B',blink,[first.ref]);self.resolve_top(s)
                s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                self.assertEqual((3,6) if same else (0,3),self.stats(s,first))
                if not same:self.assertEqual((0,6),self.stats(s,second))
                self.replay(s,load=True)

    def test_actual_copy_rebinds_separate_roles_and_preserves_original_per_group_counts(self):
        s=self.session(115360140);spell=self.add(s.engine,'Martial Glory',zone='hand')
        copy=self.add(s.engine,'Reverberate',seat='B',zone='hand');s.state.players['B'].mana_pool.update({'R':2})
        targets={seat:self.add(s.engine,'Phyrexian Walker',seat=seat,ref='independent-copy-'+seat) for seat in 'ACD'}
        scenario.prepare_checkpoint(self, s, spell, copy, mana={'R':1,'W':1})
        self.cast(s,'A',spell,[targets['A'].ref,targets['A'].ref]);self.cast(s,'B',copy,[s.state.stack[-1].ref])
        decision=self.resolve(s);self.assertEqual('semantic.choice',decision.kind)
        self.reject(s,'B',{'action_id':'choose','targets':[targets['C'].ref]})
        self.reject(s,'A',{'action_id':'choose','targets':[targets[p].ref for p in 'CD']})
        s=self.replay(s,load=True);result=s.act('pilot:B',{'action_id':'choose','targets':[targets[p].ref for p in 'CD']});self.assertTrue(result.ok,result.summary)
        self.resolve_top(s);self.assertEqual((3,3),self.stats(s,targets['C']));self.assertEqual((0,6),self.stats(s,targets['D']))
        self.assertEqual((0,3),self.stats(s,targets['A']));self.assertIsNone(self.resolve(s))
        self.assertEqual((3,6),self.stats(s,targets['A']));self.replay(s,load=True)

    def test_maw_keeps_both_target_roles_and_the_departed_incarnation(self):
        for mode in ('shared', 'creature_leaves', 'land_leaves'):
            with self.subTest(mode=mode):
                session = self.session(115_857_010 + len(mode))
                spell = self.add(session.engine, 'Into the Maw of Hell', zone='hand')
                land = self.add(session.engine, 'Dryad Arbor' if mode == 'shared' else 'Forest', seat='B')
                creature = land if mode == 'shared' else self.add(session.engine, 'Phyrexian Walker', seat='B')
                if mode == 'creature_leaves':
                    response = self.add(session.engine, 'Cloudshift', seat='B', zone='hand')
                    self.add(session.engine, 'Plains', seat='B')
                if mode == 'land_leaves':
                    response = self.add(session.engine, 'Boomerang', seat='B', zone='hand')
                    self.add(session.engine, 'Island', seat='B', ref='response-island-1')
                    self.add(session.engine, 'Island', seat='B', ref='response-island-2')
                scenario.prepare_checkpoint(self, session, spell, mana={'C': 4, 'R': 2})
                action = self.action(session, 'A', spell)
                self.assertEqual(2, len(action['target_schema']['groups']))
                self.reject(session, 'A', {'action_id': action['id'], 'targets': [land.ref], 'pay': 'auto'})
                self.cast(session, 'A', spell, [land.ref, creature.ref])
                old_creature = session.state.cards[creature.object_id].logical_object_id
                if mode != 'shared':
                    target = creature if mode == 'creature_leaves' else land
                    self.cast(session, 'B', response, [target.ref])
                    self.resolve_top(session)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                current_land = session.state.cards[land.object_id]
                current_creature = session.state.cards[creature.object_id]
                self.assertEqual('hand' if mode == 'land_leaves' else 'graveyard', current_land.zone)
                self.assertEqual('battlefield' if mode == 'creature_leaves' else 'graveyard', current_creature.zone)
                self.assertNotEqual(old_creature, current_creature.logical_object_id)
                self.replay(session, load=True)

    def test_chandras_revolution_keeps_both_land_steps_after_its_creature_target_leaves(self):
        session = self.session(115_857_031)
        spell = self.add(session.engine, "Chandra's Revolution", zone='hand')
        land = self.add(session.engine, 'Forest', seat='B')
        creature = self.add(session.engine, 'Phyrexian Walker', seat='B')
        response = self.add(session.engine, 'Cloudshift', seat='B', zone='hand')
        self.add(session.engine, 'Plains', seat='B')
        land.tapped = True
        self.assert_closed(session, spell)
        self.prepare(session, mana={'C': 3, 'R': 1})
        from quorune.turn_step_owner import TURN_STEPS
        session.state.phase, session.state.step = 'postcombat_main', 'main'
        session.state.phase_index = TURN_STEPS.index(('postcombat_main', 'main'))
        self.checkpoint(session)
        action = self.action(session, 'A', spell)
        self.reject(session, 'A', {'action_id': action['id'], 'targets': [land.ref, creature.ref], 'pay': 'auto'})
        self.cast(session, 'A', spell, [creature.ref, land.ref])
        self.cast(session, 'B', response, [creature.ref])
        self.resolve_top(session)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        current_land = session.state.cards[land.object_id]
        self.assertTrue(current_land.tapped)
        self.assertTrue(current_land.annotations['does_not_untap_next'])
        self.assertEqual('battlefield', session.state.cards[creature.object_id].zone)
        self.until(session, lambda state: state.state.active_player == 'B' and state.state.step == 'upkeep')
        current_land = session.state.cards[land.object_id]
        self.assertTrue(current_land.tapped)
        self.assertNotIn('does_not_untap_next', current_land.annotations)
        self.replay(session, load=True)

    def test_practiced_offense_keeps_its_player_counters_and_creature_choice_separate(self):
        for creature_leaves in (False, True):
            with self.subTest(creature_leaves=creature_leaves):
                session = self.session(115_857_042 + creature_leaves)
                spell = self.add(session.engine, 'Practiced Offense', zone='hand' if creature_leaves else 'graveyard')
                counter_recipient = self.add(session.engine, 'Phyrexian Walker', seat='C', ref='offense-counter')
                creature = self.add(session.engine, 'Phyrexian Walker', seat='B', ref='offense-keyword')
                if creature_leaves:
                    response = self.add(session.engine, 'Cloudshift', seat='B', zone='hand')
                    self.add(session.engine, 'Plains', seat='B')
                scenario.prepare_checkpoint(self, session, spell, mana={'C': 2, 'W': 1})
                self.cast(session, 'A', spell, ['C', creature.ref])
                if not creature_leaves:
                    from dataclasses import replace
                    from quorune.compiler.program_composition import is_closed_composed_spell_effect_program
                    from quorune.compiler.program_generation import _closed_effect_recognizers

                    program = session.engine.semantics.get(session.state.stack[-1].semantic_key)
                    choice = program.effects[-1]
                    self.assertEqual('$target_group.clause_1.0', choice['target'])
                    forged = replace(program, effects=[program.effects[0],
                        {**choice, 'target': '$target_group.clause_0.0'}])
                    self.assertFalse(is_closed_composed_spell_effect_program(
                        forged, component_recognizers=_closed_effect_recognizers()))
                if creature_leaves:
                    self.cast(session, 'B', response, [creature.ref])
                    self.resolve_top(session)
                session = self.replay(session, load=True)
                decision = self.resolve(session)
                self.assertEqual(1, session.state.cards[counter_recipient.object_id].counters['+1/+1'])
                if creature_leaves:
                    self.assertIsNone(decision)
                else:
                    self.assertEqual('semantic.choice', decision.kind)
                    command = {'action_id': 'choose', 'choice': 'Lifelink'}
                    self.reject(session, 'B', command)
                    session = self.replay(session, load=True)
                    result = scenario.accepted_action(self, session.act, 'pilot:A', command)
                    self.assertIsNone(self.resolve(session))
                current = session.state.cards[creature.object_id]
                self.assertEqual(not creature_leaves, 'lifelink' in session.engine._combat_keywords(current))
                self.assertEqual('graveyard' if creature_leaves else 'exile',
                                 session.state.cards[spell.object_id].zone)
                self.replay(session, load=True)

class IndependentDrawCounterNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        template = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        fixture = folder / 'original-draw-counter.json'
        rows = [*template['cards'][:2], {
            'oracle_id': '00000000-0000-4000-8000-000000092145',
            'name': 'Rally Assessment', 'type_line': 'Sorcery', 'mana_cost': '{2}{W}',
            'cmc': 3, 'oracle_text': _DRAW_AND_COUNTER_BODY, 'keywords': [],
            'colors': ['W'], 'color_identity': ['W'], 'layout': 'normal',
            'released_at': '2026-01-01', 'legalities': {'commander': 'legal'},
        }, {
            'oracle_id': '00000000-0000-4000-8000-000000092146',
            'name': 'Workshop Dormant', 'type_line': 'Artifact Creature — Construct',
            'power': '1', 'toughness': '3', 'mana_cost': '{2}', 'cmc': 2, 'oracle_text': '',
            'keywords': [], 'colors': [], 'color_identity': [], 'layout': 'normal',
            'released_at': '2026-01-01', 'legalities': {'commander': 'legal'},
        }, {
            'oracle_id': '00000000-0000-4000-8000-000000092147',
            'name': 'Record Dismissal', 'type_line': 'Instant', 'mana_cost': '{2}{U}',
            'cmc': 3, 'oracle_text': "Return target creature to its owner's hand.", 'keywords': [],
            'colors': ['U'], 'color_identity': ['U'], 'layout': 'normal',
            'released_at': '2026-01-01', 'legalities': {'commander': 'legal'},
        }]
        fixture.write_text(json.dumps({**template, 'cards': rows, 'rulings': []}), encoding='utf-8')
        database = folder / 'original-draw-counter.sqlite3'
        build_fixture_database([fixture], database)
        attach_fixture_db_deck(cls, database, 'Original independent targets')

    def test_independent_draw_counter_orders_effects_and_revalidates_only_the_illegal_target(self):
        for index, mode in enumerate(('declined', 'selected', 'departed')):
            with self.subTest(mode=mode):
                session = self.session(9214500 + index)
                spell = self.add(session.engine, 'Rally Assessment', zone='hand', ref='rally')
                recipient = self.add(session.engine, 'Workshop Dormant', ref='owned-recipient')
                opposing = self.add(session.engine, 'Workshop Dormant', seat='C', ref='foreign-recipient')
                response = self.add(session.engine, 'Record Dismissal', seat='B', zone='hand', ref='response')
                self.assert_closed(session, spell)
                session.state.players['B'].mana_pool.update({'U': 1, 'C': 2})
                scenario.prepare_checkpoint(self, session, mana={'W': 1, 'C': 2})
                action = next(entry for entry in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                              if entry['id'] == f'cast:{spell.ref}')
                self.assertEqual([(1, 1), (0, 1)], [(group['min'], group['max'])
                                                     for group in action['target_schema']['groups']])
                before = authoritative_state_hash(session.state)
                player_group, creature_group = (group['id'] for group in action['target_schema']['groups'])
                player_target = {'group': player_group, 'ref': 'B'}
                for invalid in ([], [{'group': player_group, 'ref': 'A'}],
                                [player_target, {'group': creature_group, 'ref': opposing.ref}]):
                    accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': invalid, 'pay': 'auto'})
                    self.assertFalse(accepted.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                hand_before = len(session.state.players['B'].zones['hand'])
                targets = [player_target]
                if mode != 'declined':
                    targets.append({'group': creature_group, 'ref': recipient.ref})
                self.cast(session, 'A', spell, targets)
                if mode == 'departed':
                    self.cast(session, 'B', response, [recipient.ref])
                    self.resolve_top(session)
                    hand_before -= 1
                    self.assertEqual('hand', session.state.cards[recipient.object_id].zone)
                session = self.replay(session, load=True)
                event_before = session.state.event_sequence
                self.assertIsNone(self.resolve(session))
                self.assertEqual(hand_before + 3, len(session.state.players['B'].zones['hand']))
                amount = session.state.cards[recipient.object_id].counters.get('+1/+1', 0)
                self.assertEqual(2 if mode == 'selected' else 0, amount)
                events = [row.code for row in session.state.events if row.event_id > event_before]
                self.assertIn('card.draw', events)
                if mode == 'selected':
                    self.assertLess(events.index('card.draw'), events.index('counter.add'))
                else:
                    self.assertNotIn('counter.add', events)
                self.replay(session, load=True)


class IndependentOptionalCounterTests(InheritedNativeFixture, unittest.TestCase):
    """CR 115.7, 608.2b and 702.29 cover distinct targets, copies and typecycling."""

    spell = "Awaken the Inferno"
    reject = IndependentTargetClauseNativeTests.reject

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        source = folder / "optional-counter.json"
        card = {
            "oracle_id": "e729fce5-a1cf-4e95-9fd5-fccf4f704d31", "name": "Awaken the Inferno",
            "type_line": "Sorcery", "mana_cost": "{4}{R}", "cmc": 5.0,
            "oracle_text": (
                "Awaken the Inferno deals 6 damage to target creature or planeswalker an opponent controls. "
                "Put a +1/+1 counter on up to one target creature you control.\n"
                "Basic landcycling {2} ({2}, Discard this card: Search your library for a basic land card, "
                "reveal it, put it into your hand, then shuffle.)"
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2026-10-02", "colors": ["R"], "color_identity": ["R"],
            "keywords": ["Landcycling", "Basic landcycling", "Typecycling", "Cycling"],
            "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
                "tlr": "not_legal", "vintage": "legal",
            },
        }
        source.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [card], "rulings": [],
        }), encoding="utf-8")
        support = {
            "all-kind-counter-cards.json": {"Mountain", "Island", "Reverberate"},
            "attacking-token-result-cards.json": {"Jace Beleren"},
            "activation-restriction-material-cards.json": {"Cloudshift", "Plains"},
            "fixed-basic-type-setting-cards.json": {"Darksteel Citadel"},
            "independent-target-clause-cards.json": {"Chandra's Revolution"},
        }
        path = folder / "optional-counter.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", source,
            *(write_fixture_card_subset(fixtures, folder, filename, names)
              for filename, names in support.items()),
        ], path)
        finish_bound_native_database(cls, path, deck_name="Damage and independent targets")

    def test_pinned_damage_and_optional_counter_keep_source_roles_and_hand_activation(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.oracle_source_text import material_source_lines
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        options = {"capability_registry": self.registry, "capability_profile": profile}
        record = self.db.lookup(self.spell, fuzzy=False)
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        face, = ir.faces
        damage, counter, cycle = face.nodes
        first, second = record.oracle_text.splitlines()
        self.assertEqual([1, 1, 2], [node.span.line for node in face.nodes])
        self.assertEqual([first.split(". ", 1)[0] + ".", first.split(". ", 1)[1], second], [
            record.oracle_text[node.span.start:node.span.end] for node in face.nodes
        ])
        self.assertEqual(("opponent", ["creature", "planeswalker"]),
                         (damage.target_schema["controller_relation"], damage.target_schema["types_any"]))
        self.assertEqual(("you", 1), (counter.target_schema["controller_relation"], counter.target_schema["up_to"]))
        self.assertEqual(("hand", "activate", "fixed-typecycling-activation-v1"),
                         (cycle.active_zone, cycle.event, cycle.template_id))
        self.assertIn("activation.typecycling.hand", cycle.capability_dependencies)
        self.assertTrue(cycle.cost["discard_source"])
        self.assertEqual(2, cycle.cost["mana"]["GENERIC"])
        self.assertEqual({"types": ["land"], "supertypes": ["basic"]}, cycle.effects[0]["selector"])
        report, semantics = register_card(self.db, self.registry, self.spell)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        programs = semantics.programs_for_oracle(record.oracle_id)
        spell, = [p for p in programs if p.event == "resolve"]
        self.assertIn("ability:ab2", {p.ability_id for p in programs})
        self.assertEqual([(1, 1), (0, 1)], [(g["min"], g["max"]) for g in spell.target_schema["groups"]])
        hit, grant = spell.effects
        self.assertEqual(("damage", 6, "$target_group.clause_0.0"), (hit["op"], hit["amount"], hit["target"]))
        self.assertEqual(("place_counters_on_targets", "+1/+1", 1, "$target_group.clause_1"),
                         (grant["op"], grant["counter"], grant["amount"], grant["cards"]))
        alias = replace(spell, effects=[hit, {**grant, "cards": "$target_group.clause_0"}])
        binding = bind_semantic_program_runtime(alias, capability_registry=self.registry, profile=profile)
        self.assertFalse(binding["strict"])
        for old, new in (("an opponent controls", "a teammate controls"),
                         ("up to one target", "up to X target"), ("Basic landcycling {2}", "Basic landcycling {X}"),
                         (self.spell + " deals", "Some other spell deals")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status, changed.oracle_text)
        # A different independent damage pair still uses its existing partitioner.
        adjacent = self.db.lookup("Chandra's Revolution", fuzzy=False)
        self.assertEqual(1, len(list(material_source_lines(adjacent.oracle_text, type_line=adjacent.type_line))))
        bound, adjacent_registry = register_card(self.db, self.registry, adjacent.name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        original, = [p for p in adjacent_registry.programs_for_oracle(adjacent.oracle_id) if p.event == "resolve"]
        self.assertEqual([(1, 1), (1, 1)], [(g["min"], g["max"]) for g in original.target_schema["groups"]])

    def _game(self, seed, *, lands=5):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, self.spell, zone="hand")
        for index in range(lands):
            self.add(game.engine, "Mountain", ref=f"spell-mana-{index}")
        return game, spell

    @staticmethod
    def _targets(primary, bonus=None):
        targets = [{"group": "clause_0", "ref": primary.ref}]
        if bonus is not None:
            targets.append({"group": "clause_1", "ref": bonus.ref})
        return targets

    def test_original_targets_are_independent_when_either_or_both_become_illegal(self):
        for index, mode in enumerate(("both", "primary gone", "bonus gone", "all gone", "planeswalker only")):
            with self.subTest(mode=mode):
                game, spell = self._game(115859100 + index)
                primary = self.add(game.engine, "Generic Bound Body", seat="B")
                primary.counters["+1/+1"] = 1
                walker = self.add(game.engine, "Jace Beleren", seat="B")
                walker.counters["loyalty"] = 8
                ally = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, "Grizzly Bears", ref="other-ally")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.add(game.engine, "Island", seat="C")
                scenario.prepare_checkpoint(self, game, spell, blink, bounce)
                action = self.action(game, "A", spell)
                harm, benefit = action["target_schema"]["groups"]
                self.assertCountEqual([primary.ref, walker.ref], harm["legal_refs"])
                self.assertCountEqual([ally.ref, other.ref], benefit["legal_refs"])
                selected = self._targets(primary, ally)
                for bad in ([], selected[1:], self._targets(ally), self._targets(primary, primary),
                            [*selected, {"group": "clause_1", "ref": other.ref}]):
                    self.reject(game, "A", {"action_id": action["id"], "pay": "auto", "targets": bad})
                self.reject(game, "D", {"action_id": action["id"], "pay": "auto", "targets": selected})
                walker_only = mode == "planeswalker only"
                self.cast(game, "A", spell, self._targets(walker) if walker_only else selected)
                original_ref = game.state.stack[-1].ref
                if mode in {"primary gone", "all gone"}:
                    old = game.state.cards[primary.object_id].logical_object_id
                    self.cast(game, "B", blink, [primary.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(old, game.state.cards[primary.object_id].logical_object_id)
                if mode in {"bonus gone", "all gone"}:
                    self.cast(game, "C", bounce, [ally.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[ally.object_id].zone)
                game = self.replay(game, load=True)
                start = game.state.event_sequence
                self.assertIsNone(self.resolve(game))
                events = [e for e in game.state.events if e.event_id > start]
                self.assertEqual(mode == "all gone", any(
                    e.code == "stack.counter" and e.details.get("stack") == original_ref
                    and e.details.get("counter_kind") == "rules" for e in events
                ))
                self.assertEqual(6 if mode in {"both", "bonus gone"} else 0,
                                 game.state.cards[primary.object_id].marked_damage)
                self.assertEqual(2 if walker_only else 8, game.state.cards[walker.object_id].counters["loyalty"])
                self.assertEqual(int(mode in {"both", "primary gone"}),
                                 game.state.cards[ally.object_id].counters.get("+1/+1", 0))
                self.assertFalse(game.state.cards[other.object_id].counters)
                if mode == "both":
                    codes = [e.code for e in events]
                    self.assertLess(codes.index("effect.damage"), codes.index("counter.add"))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_copy_preserves_optional_count_and_retargets_from_its_own_controller(self):
        for include in (False, True):
            with self.subTest(include=include):
                game, spell = self._game(115859110 + include)
                copy = self.add(game.engine, "Reverberate", seat="B", zone="hand")
                for number in range(2):
                    self.add(game.engine, "Mountain", seat="B", ref=f"copy-mana-{number}")
                creatures = {s: self.add(game.engine, "Grizzly Bears", seat=s, ref=f"bear-{s}") for s in "ABCD"}
                scenario.prepare_checkpoint(self, game, spell, copy)
                self.cast(game, "A", spell, self._targets(creatures["D"], creatures["A"] if include else None))
                self.cast(game, "B", copy, [game.state.stack[-1].ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                recipients = [creatures["C"].ref, creatures["B"].ref]
                selected = recipients if include else recipients[:1]
                command = {"action_id": "choose", "targets": selected}
                self.reject(game, "A", command)
                self.reject(game, "B", {**command, "targets": recipients[:1] if include else recipients})
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:B", command)
                self.assertEqual(("B", selected), (game.state.stack[-1].controller, game.state.stack[-1].targets))
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[creatures["C"].object_id].zone)
                self.assertEqual("battlefield", game.state.cards[creatures["D"].object_id].zone)
                self.assertFalse(game.state.cards[creatures["A"].object_id].counters)
                self.assertEqual(int(include), game.state.cards[creatures["B"].object_id].counters.get("+1/+1", 0))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[creatures["D"].object_id].zone)
                self.assertEqual(int(include), game.state.cards[creatures["A"].object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_basic_landcycling_discards_then_searches_privately_reveals_and_shuffles_once(self):
        for find in (True, False):
            with self.subTest(find=find):
                game, spell = self._game(115859120 + find, lands=2)
                basic = self.add(game.engine, "Island", zone="library", ref="private-basic")
                nonbasic = self.add(game.engine, "Darksteel Citadel", zone="library", ref="private-artifact-land")
                scenario.prepare_checkpoint(self, game, spell)
                offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                activation = "activate:" + spell.ref + ":ab2"
                self.assertIn(activation, {row["id"] for row in offered})
                command = {"action_id": activation, "pay": "auto"}
                self.reject(game, "B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertTrue(all(game.state.cards[f"fixture:spell-mana-{i}"].tapped for i in range(2)))
                self.assertEqual("semantic.search", self.resolve(game).kind)
                packet = game.packet("pilot:A", full=True)["decision"]
                candidates = {row["id"] for row in packet["ctx"]["search_cards"]}
                self.assertIn(basic.ref, candidates)
                self.assertNotIn(nonbasic.ref, candidates)
                for viewer in "BCD":
                    public = json.dumps(game.packet("pilot:" + viewer, full=True))
                    self.assertNotIn("search_cards", public)
                    self.assertNotIn(basic.ref, public)
                    self.assertNotIn(nonbasic.ref, public)
                self.reject(game, "A", {"action_id": "choose", "search_card": nonbasic.ref})
                game = self.replay(game, load=True)
                start = game.state.event_sequence
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": "choose", "search_cards": [basic.ref] if find else [],
                })
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if find else "library", game.state.cards[basic.object_id].zone)
                self.assertEqual("library", game.state.cards[nonbasic.object_id].zone)
                self.assertEqual(1, sum(e.code == "library.shuffle" and e.event_id > start for e in game.state.events))
                for viewer in "BCD":
                    public = json.dumps(game.packet("pilot:" + viewer, full=True))
                    self.assertEqual(find, basic.ref in public)
                    self.assertNotIn(nonbasic.ref, public)
                self.replay(game, load=True)
