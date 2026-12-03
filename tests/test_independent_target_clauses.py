"""Independent printed target occurrences reuse the existing spell composer."""
import unittest
from types import SimpleNamespace
from quorune.oracle_ir import compile_oracle_card,generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from test_granted_skulk import record


class IndependentTargetClauseCompilerTests(unittest.TestCase):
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

    def test_independent_sentences_keep_spans_and_cannot_infer_a_followup(self):
        from unittest.mock import patch
        from quorune.compiler.program_generation import _closed_effect_recognizers
        from quorune.compiler.program_composition import is_closed_composed_spell_effect_program

        text = "Target player draws two cards. Put a +1/+1 counter on up to one target creature you control."
        ir, program = self.program(text)
        self.assertEqual(2, len(ir.faces[0].nodes))
        self.assertEqual([node.text for node in ir.faces[0].nodes],
                         [text[node.span.start:node.span.end] for node in ir.faces[0].nodes])
        self.assertTrue(is_closed_composed_spell_effect_program(
            program, component_recognizers=_closed_effect_recognizers(),
        ))
        self.assertEqual([(1, 1), (0, 1)],
                         [(group["min"], group["max"]) for group in program.target_schema["groups"]])
        registry = load_default_capability_registry()
        with patch("quorune.compiler.independent_target_rows._independent_sentence_partition", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record(text, "Instant"), capability_registry=registry).status)
        for near in (
            "Target player draws two cards. If they do, put a +1/+1 counter on up to one target creature you control.",
            "Draw two cards. The previous player draws another card.",
            "Draw two cards. Untap target creature. Rewrite history.",
        ):
            with self.subTest(text=near):
                self.assertNotEqual("exact", compile_oracle_card(record(near, "Instant"), capability_registry=registry).status)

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
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class IndependentTargetClauseNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'independent-targets.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/independent-target-clause-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Independent target clauses',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',14)],['Isamaru, Hound of Konda'])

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

    def test_combat_tutorial_keeps_optional_creature_and_private_player_roles_separate(self):
        for choose_creature in (False, True):
            with self.subTest(choose_creature=choose_creature):
                game = self.session(115_857_071 + choose_creature)
                spell = self.add(game.engine, "Combat Tutorial", zone="hand")
                ally = self.add(game.engine, "Phyrexian Walker", ref="tutorial-ally")
                enemy = self.add(game.engine, "Phyrexian Walker", seat="B", ref="tutorial-enemy")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 2, "U": 1})
                self.checkpoint(game)

                action = self.action(game, "A", spell)
                groups = action["target_schema"]["groups"]
                self.assertEqual(["clause_0", "clause_1"], [group["id"] for group in groups])
                self.assertEqual([(1, 1), (0, 1)], [(group["min"], group["max"]) for group in groups])
                player_target = {"group": "clause_0", "ref": "B"}
                invalid = {"action_id": action["id"],
                           "targets": [player_target, {"group": "clause_1", "ref": enemy.ref}], "pay": "auto"}
                self.reject(game, "A", invalid)
                targets = [player_target]
                if choose_creature:
                    targets.append({"group": "clause_1", "ref": ally.ref})
                self.reject(game, "C", {**invalid, "targets": targets})
                before = len(game.state.players["B"].zones["hand"])
                self.cast(game, "A", spell, targets)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + 2, len(game.state.players["B"].zones["hand"]))
                self.assertEqual(int(choose_creature), game.state.cards[ally.object_id].counters.get("+1/+1", 0))
                self.assertEqual(0, game.state.cards[enemy.object_id].counters.get("+1/+1", 0))
                for viewer in "ACD":
                    self.assertNotIn("hand", game.packet(f"pilot:{viewer}", full=True)["state"]["players"]["B"])
                self.replay(game, load=True)

    def test_calamitous_tide_resolves_empty_or_partial_targets_and_fizzles_if_all_are_illegal(self):
        for route in ("empty", "partial", "all_illegal"):
            with self.subTest(route=route):
                game = self.session(115_857_080 + len(route))
                spell = self.add(game.engine, "Calamitous Tide", zone="hand")
                first = self.add(game.engine, "Phyrexian Walker", seat="B", ref="tide-first")
                second = self.add(game.engine, "Phyrexian Walker", seat="D", ref="tide-second")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.assert_closed(game, spell)
                self.assert_closed(game, blink)
                self.prepare(game, mana={"C": 4, "U": 2})
                self.checkpoint(game)
                targets = {"empty": [], "partial": [first.ref, second.ref], "all_illegal": [first.ref]}[route]
                self.cast(game, "A", spell, targets)
                before = len(game.state.players["A"].zones["hand"])
                if route != "empty":
                    self.cast(game, "B", blink, (first.ref,))
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                decision = self.resolve(game)
                self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
                self.assertEqual("hand" if route == "partial" else "battlefield",
                                 game.state.cards[second.object_id].zone)
                if route == "all_illegal":
                    self.assertIsNone(decision)
                    self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
                else:
                    self.assertEqual(("choice.apnap", ["A"]), (decision.kind, decision.actors))
                    self.assertEqual(before + 2, len(game.state.players["A"].zones["hand"]))
                    hand_card = game.state.cards[game.state.players["A"].zones["hand"][-1]]
                    choice = {"action_id": "choose", "cards": [hand_card.ref]}
                    self.reject(game, "B", choice)
                    outcome = game.act("pilot:A", choice)
                    self.assertTrue(outcome.ok, outcome.summary)
                    self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)

    def test_actual_copy_rebinds_separate_roles_and_preserves_original_per_group_counts(self):
        s=self.session(115360140);spell=self.add(s.engine,'Martial Glory',zone='hand')
        copy=self.add(s.engine,'Reverberate',seat='B',zone='hand');s.state.players['B'].mana_pool.update({'R':2})
        targets={seat:self.add(s.engine,'Phyrexian Walker',seat=seat,ref='independent-copy-'+seat) for seat in 'ACD'}
        self.assert_closed(s,spell);self.assert_closed(s,copy)
        self.prepare(s,mana={'R':1,'W':1});self.checkpoint(s)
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
                self.assert_closed(session, spell)
                self.prepare(session, mana={'C': 4, 'R': 2})
                self.checkpoint(session)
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
                self.assert_closed(session, spell)
                self.prepare(session, mana={'C': 2, 'W': 1})
                self.checkpoint(session)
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
                    result = session.act('pilot:A', command)
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(session))
                current = session.state.cards[creature.object_id]
                self.assertEqual(not creature_leaves, 'lifelink' in session.engine._combat_keywords(current))
                self.assertEqual('graveyard' if creature_leaves else 'exile',
                                 session.state.cards[spell.object_id].zone)
                self.replay(session, load=True)


class AnnouncedPlacementCounterTaxTests(InheritedNativeFixture, unittest.TestCase):
    """CR 107.3, 115, 608.2b–c, 608.2h, 701.6a, and 122."""

    NAME = "Tidemark Revision"
    ORACLE_ID = "74bce1b4-41ee-4c50-a56f-2e12755bfb1c"
    COST = "{X}{1}{U}"
    BODY = ("Put X +1/+1 counters on target creature you control. Then counter zero or one target spell "
            "unless its controller pays an amount of mana equal to the greatest power among creatures you control.")
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixture = scratch / "tidemark-witnesses.json"
        defaults = {"layout": "normal", "legalities": {"commander": "legal"}, "mana_cost": "{0}", "cmc": 0}
        cards = [
            {"name": cls.NAME, "oracle_id": cls.ORACLE_ID, "type_line": "Instant", "oracle_text": cls.BODY,
             "mana_cost": cls.COST, "cmc": 2, "colors": ["U"], "color_identity": ["U"]},
            {"name": "Tidemark Cartographer", "oracle_id": "737b1c73-77a2-4e0e-b888-3c3c126ac40e",
             "type_line": "Creature", "power": "2", "toughness": "3"},
            {"name": "Reef Harvester", "oracle_id": "add37863-ea7f-4fca-af6d-92a16315ff0c",
             "type_line": "Creature", "power": "4", "toughness": "4"},
            {"name": "Jetty Leviathan", "oracle_id": "24dfabdd-ae48-4eec-939b-938554963ad3",
             "type_line": "Creature", "power": "9", "toughness": "9"},
            {"name": "Dune Survey", "oracle_id": "76e68854-d24f-46af-bc57-108d3c827c1a",
             "type_line": "Instant", "oracle_text": "You gain 7 life."},
            {"name": "Estuary Diversion", "oracle_id": "9bc5e40c-3102-4686-93d8-25d14d5d964b",
             "type_line": "Instant", "oracle_text": "Gain control of target noncreature spell. You may choose new targets for it"},
            {"name": "Margin Objection", "oracle_id": "646374f4-be05-4bf9-8b70-71d8a74652ef",
             "type_line": "Instant", "oracle_text": "Counter target spell."},
            {"name": "Harbor Flare", "oracle_id": "94f57ec5-ec77-4a0e-af69-28881b1d8038",
             "type_line": "Instant", "oracle_text": "Harbor Flare deals 5 damage to any target."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [defaults | card for card in cards],
                                      "rulings": []}), encoding="utf-8")
        database = scratch / "tidemark.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Tidemark contract", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_announced_placement_and_optional_tax_keep_independent_roles_and_source_spans(self):
        from dataclasses import replace

        from quorune.carddb import CardRecord
        from quorune.query_effect_amount_model import CastXAmountSpec
        from quorune.rules.stack_controller_payment_cost import STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION
        from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

        record = CardRecord(oracle_id=self.ORACLE_ID, name=self.NAME, mana_cost=self.COST, mana_value=2,
                            type_line="Instant", oracle_text=self.BODY, power=None, toughness=None, loyalty=None,
                            defense=None, colors=("U",), color_identity=("U",), keywords=(), produced_mana=(),
                            layout="normal", released_at=None, legalities={"commander": "legal"}, faces=(), raw={})
        settings = {"capability_registry": self.registry, "capability_profile": self.PROFILE}
        ir = compile_oracle_card(record, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for node in ir.faces[0].nodes:
            self.assertEqual(node.text, self.BODY[node.span.start:node.span.end])
        program, = generated_programs(SimpleNamespace(rulings=lambda _: ()), record, **settings)
        first, second = program.target_schema["groups"]
        self.assertEqual(("clause_0", 1, 1, ("battlefield",), "you"),
                         (first["id"], first["min"], first["max"], tuple(first["zones"]), first["controller_relation"]))
        self.assertEqual(("clause_1", 0, 1, ("stack",), ("spell",)),
                         (second["id"], second["min"], second["max"], tuple(second["zones"]), tuple(second["categories"])))
        placement, tax = program.effects
        self.assertEqual(("place_counters", "$target_group.clause_0.0", CastXAmountSpec().to_dict()),
                         (placement["op"], placement["card"], placement["amount"]))
        self.assertEqual(("counter_unless_pay", "$target_group.clause_1.0", "$target_group.clause_1.current_controller.0",
                          STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION),
                         (tax["op"], tax["stack"], tax["player"], tax["schema_version"]))
        operand = ScalarEffectAmountSpec.from_dict(tax["cost"]["GENERIC"])
        self.assertEqual(ScalarAmountOrigin.PUBLIC_AGGREGATE, operand.origin)
        self.assertEqual(("power", "maximum", "source_controller"),
                         (operand.aggregate.characteristic, operand.aggregate.reduction, operand.aggregate.controller_relation))
        for body in (self.BODY + " Rewrite the stacks.", self.BODY.replace("zero or one", "up to two")):
            with self.subTest(body=body):
                self.assertNotEqual("exact", compile_oracle_card(replace(record, oracle_text=body), **settings).status)

    def prepare_test(self, game, revision, *, x):
        self.assert_closed(game, revision)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"U": 1, "C": 1 + x})
        game.state.players["B"].mana_pool["C"] = 7
        game.state.players["C"].mana_pool["C"] = 7
        self.checkpoint(game)

    def cast_revision(self, game, revision, creature, *, x, stack=None):
        self.priority(game, "A")
        offer = self.action(game, "A", revision)
        targets = [{"group": "clause_0", "ref": creature.ref}]
        if stack is not None:
            targets.append({"group": "clause_1", "ref": stack})
        command = {"action_id": offer["id"], "x": x, "targets": targets, "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "targets": targets[1:]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(x, game.state.stack[-1].x_value)
        return game.state.stack[-1].ref

    def test_committed_counters_set_the_live_tax_for_the_current_stack_controller(self):
        game = self.session(611229601)
        revision = self.add(game.engine, self.NAME, zone="hand")
        subject = self.add(game.engine, "Tidemark Cartographer")
        self.add(game.engine, "Reef Harvester")
        self.add(game.engine, "Jetty Leviathan", seat="D")
        victim = self.add(game.engine, "Dune Survey", seat="B", zone="hand")
        diversion = self.add(game.engine, "Estuary Diversion", seat="C", zone="hand")
        private = self.add(game.engine, "Dune Survey", seat="C", zone="hand", ref="private-dune-survey")
        self.prepare_test(game, revision, x=3)
        self.cast_for(game, "B", victim)
        target = game.state.stack[-1].ref
        self.cast_revision(game, revision, subject, x=3, stack=target)
        self.cast_for(game, "C", diversion, [target])
        self.resolve_top(game)
        self.assertEqual("C", next(item.controller for item in game.state.stack if item.ref == target))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
        self.assertEqual(3, game.state.cards[subject.object_id].counters["+1/+1"])
        self.assertEqual(5, game.packet("pilot:C", full=True)["decision"]["ctx"]["cost"]["GENERIC"])
        for viewer in "ABD":
            self.assertIsNone(game.packet("pilot:" + viewer, full=True)["decision"])
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        before = authoritative_state_hash(game.state)
        for actor, payment in (("B", True), ("C", "true")):
            self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", "pay": payment}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:C", {"action_id": "choose", "pay": True, "plan": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 47), tuple(game.state.players[seat].life for seat in "BC"))
        self.assertEqual((7, 2), tuple(game.state.players[seat].mana_pool["C"] for seat in "BC"))
        self.assertEqual(3, game.state.cards[subject.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_missing_and_illegal_targets_leave_only_the_surviving_instruction(self):
        for mode, x in (("omitted", 0), ("spell lost", 2), ("creature lost", 2), ("all lost", 2)):
            with self.subTest(mode=mode):
                game = self.session(611229611 + len(mode))
                revision = self.add(game.engine, self.NAME, zone="hand")
                subject = self.add(game.engine, "Tidemark Cartographer")
                self.add(game.engine, "Reef Harvester")
                victim = self.add(game.engine, "Dune Survey", seat="B", zone="hand")
                deny = self.add(game.engine, "Margin Objection", seat="B", zone="hand")
                removal = self.add(game.engine, "Harbor Flare", seat="B", zone="hand")
                self.prepare_test(game, revision, x=x)
                self.cast_for(game, "B", victim)
                target = game.state.stack[-1].ref
                self.cast_revision(game, revision, subject, x=x, stack=None if mode == "omitted" else target)
                if mode in {"spell lost", "all lost"}:
                    self.cast_for(game, "B", deny, [target])
                    self.resolve_top(game)
                if mode in {"creature lost", "all lost"}:
                    self.cast_for(game, "B", removal, [subject.ref])
                    self.resolve_top(game)
                pending = self.resolve(game)
                if mode == "creature lost":
                    self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
                    self.assertEqual(4, game.packet("pilot:B", full=True)["decision"]["ctx"]["cost"]["GENERIC"])
                    result = game.act("pilot:B", {"action_id": "choose", "pay": False})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                else:
                    self.assertIsNone(pending)
                current = game.state.cards[subject.object_id]
                self.assertEqual(2 if mode == "spell lost" else 0, current.counters.get("+1/+1", 0))
                self.assertEqual("graveyard" if mode in {"creature lost", "all lost"} else "battlefield", current.zone)
                self.assertEqual(47 if mode == "omitted" else 40, game.state.players["B"].life)
                self.assertEqual("graveyard", game.state.cards[revision.object_id].zone)
                self.replay(game, load=True)
