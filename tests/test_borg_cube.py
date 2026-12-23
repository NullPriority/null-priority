"""Linked Borg assimilation keeps original exile and entry identities."""
import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.rules.borg_assimilation import AssimilationLink, AssimilationSubject, OPERATION, pair
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database, read_card_fixture

TEXT=("Affinity for artifact creatures\nWhenever this Spacecraft enters or attacks, assimilate a creature card exiled with it. If you can't, exile up to one target creature. "
      "(To assimilate a card, put it onto the battlefield under your control with a +1/+1 counter. It's a Borg artifact creature and loses all other creature types.)\n"
      "Station\n12+ | Artifact creatures you control have flying.")

class BorgCubeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=read_card_fixture(ROOT/'tests/fixtures/bound-effect-program-cards.json')
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        cards.append({**base['cards'][0],'oracle_id':'a59b854c-0e04-4581-b9d3-1516263d7ace','name':'Borg Cube',
            'type_line':'Artifact — Spacecraft','mana_cost':'{5}{W}{B}','cmc':7,'oracle_text':TEXT,
            'power':'6','toughness':'6','colors':['B','W'],'color_identity':['B','W'],'keywords':['Assimilate','Affinity','Station']})
        cards.append({**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000925239','name':'Model Myr',
            'type_line':'Artifact Creature — Myr','mana_cost':'{1}','cmc':1,'oracle_text':'','power':'2','toughness':'2',
            'colors':[],'color_identity':[],'keywords':[]})
        for index, (name, kind) in enumerate((('Model Relic', 'Artifact'), ('Model Flash', 'Instant'))):
            cards.append({**cards[-1], 'name': name, 'type_line': kind, 'power': None, 'toughness': None,
                          'oracle_id': f'00000000-0000-4000-8000-00000092524{index}'})
        fixture=folder/'borg.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'borg.sqlite3';build_fixture_database([fixture],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Borg Cube',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_ability_and_source_scoped_borg_entry_grammar(self):
        record=self.db.lookup('Borg Cube',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.borg_assimilation.native_borg_assimilation_line',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        from quorune.creature_subtypes import canonical_creature_subtype
        self.assertEqual('borg', canonical_creature_subtype('Borg'))
        self.assertIsNone(canonical_creature_subtype('Borg Cube'))

    def test_exile_then_assimilate_original_card_with_live_entry_type_and_replay(self):
        game=self.session(925239);source=self.add(game.engine,'Borg Cube',zone='hand')
        victim=self.add(game.engine,'Model Myr',seat='B');other=self.add(game.engine,'Generic Bound Body',seat='C')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='borg-private')
        self.assert_closed(game,source);self.prepare(game,mana={'C':5,'W':1,'B':1});self.checkpoint(game)
        self.cast(game,'A',source);self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:D',{'action_id':'choose','targets':[victim.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));self.target(game,'A',[victim.ref]);self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[victim.object_id].zone);game=self.replay(game,load=True)
        source=game.state.cards[source.object_id];source.counters['charge']=12;source.acquired_control_turn_count=-1
        self.checkpoint(game);self.attack(game,[(source,'B')]);self.target(game,'A',[])
        self.assertIsNone(self.resolve(game));result=game.state.cards[victim.object_id]
        self.assertEqual(('battlefield','A',1),(result.zone,result.controller,result.counters.get('+1/+1')))
        types,subtypes,_=game.engine._type_parts(game.engine._effective_card_data(result)['type_line'])
        self.assertTrue({'artifact','creature'}<=types);self.assertIn('borg',subtypes);self.assertNotIn('myr',subtypes)
        self.assertIn('flying',game.engine._combat_keywords(result));self.assertEqual('battlefield',game.state.cards[other.object_id].zone)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        link = self._cube_link(game.engine, source)
        self.assertEqual((result,), link.current(game.state))
        game = self.replay(game, load=True)
        source = game.state.cards[source.object_id]
        result = game.state.cards[victim.object_id]
        self.assertEqual((result,), link.current(game.state))
        other_cube = self.add(game.engine, 'Borg Cube', ref='second-cube')
        self.assertEqual((), self._cube_link(game.engine, other_cube).current(game.state))
        wrong = AssimilationLink(link.source, pair(source.oracle_id, 'other', 999))
        self.assertEqual((), wrong.current(game.state))
        moves = ZoneTransitionOwner(game.engine)
        moves.move_card(source.object_id, 'exile')
        returned = moves.move_card(source.object_id, 'battlefield', controller='A')
        self.assertNotEqual(link.source.logical_object_id, returned.logical_object_id)
        self.assertEqual((), self._cube_link(game.engine, returned).current(game.state))
        self.assertEqual((result,), link.current(game.state))
        moves.move_card(result.object_id, 'exile')
        moves.move_card(result.object_id, 'battlefield', controller='B')
        self.assertEqual((), link.current(game.state))

    def test_linked_permanent_entry_rejects_instant_and_respects_cube_restriction(self):
        from dataclasses import replace
        from quorune.linked_ability_exile_state import record_linked_ability_exile
        from quorune.linked_exile_return_model import ExiledObjectIdentity
        from quorune.semantic_choices.borg_assimilation import assimilation_return
        from quorune.semantic_choices.model import SemanticChoiceError

        game = self.session(925240)
        engine = game.engine
        source = self.add(engine, 'Borg Cube')
        artifact = self.add(engine, 'Model Relic', seat='B', zone='exile')
        second = self.add(engine, 'Model Relic', ref='another-relic', seat='D', zone='exile')
        instant = self.add(engine, 'Model Flash', seat='C', zone='exile')
        link = self._cube_link(engine, source)
        record_linked_ability_exile(
            engine, source=link.source, ability_pair=link.ability_pair,
            objects=tuple(ExiledObjectIdentity(c.object_id, c.ref, c.logical_object_id)
                          for c in (artifact, instant, second)),
        )
        rows = {r.ref: r for r in engine._semantic_choice_object_rows('A')}
        relic = rows[artifact.ref]
        before = authoritative_state_hash(game.state)
        self.assertEqual((), tuple(link.eligible_exile(engine, AssimilationSubject.CUBE_CREATURE)))
        eligible = tuple(link.eligible_exile(engine, AssimilationSubject.PERMANENT_CARD))
        self.assertEqual((second.ref, artifact.ref), tuple(i.ref for i in eligible))
        with self.assertRaises(SemanticChoiceError):
            assimilation_return('A', relic, link, 'stack:strict', subject=AssimilationSubject.CUBE_CREATURE)
        for invalid in (rows[instant.ref], replace(relic, token=True), replace(relic, face_down=True),
                        replace(relic, zone='battlefield'), replace(relic, physical_card=False)):
            with self.subTest(invalid=invalid), self.assertRaises(SemanticChoiceError):
                assimilation_return('A', invalid, link, 'stack:generic', subject=AssimilationSubject.PERMANENT_CARD)
        intent = assimilation_return('A', relic, link, 'stack:generic', subject=AssimilationSubject.PERMANENT_CARD)
        from quorune.semantic_choices.intent_replacement import semantic_intent_identity, validate_semantic_intent_identity
        kind, identity = semantic_intent_identity(intent)
        self.assertEqual([], identity['required_types'])
        self.assertEqual(identity, validate_semantic_intent_identity(kind, identity))
        for change in ({'required_types': ('artifact',)}, {'tapped_policy': 'tapped'},
                       {'semantic_events': False}, {'controlled_only': True}, {'owned_only': True},
                       {'reason': 'not an assimilation'}, {'optional_if_missing': False},
                       {'effect_entry_counters': (replace(intent.effect_entry_counters[0], additional=True),)},
                       {'linked_source': ContinuousObjectIdentity(source.object_id, 'another-cube@0')}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(intent, **change)
        self.assertEqual('', engine.move_object_intent(replace(
            intent, object_ref=instant.ref, expected_zone_change_counter=instant.zone_change_counter)))
        self.assertEqual('', engine.move_object_intent(replace(
            intent, expected_zone_change_counter=artifact.zone_change_counter + 1)))
        self.assertEqual('', engine.move_object_intent(replace(
            intent, linked_pair=pair(source.oracle_id, 'other', 999))))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual((), link.current(game.state))
        self.assertEqual(artifact.ref, engine.move_object_intent(intent))
        result = game.state.cards[artifact.object_id]
        self.assertNotEqual(relic.logical_object_id, result.logical_object_id)
        self.assertEqual(('battlefield', 'A', 'B', 1),
                         (result.zone, result.controller, result.owner, result.counters.get('+1/+1')))
        types, subtypes, _ = engine._type_parts(engine._effective_card_data(result)['type_line'])
        self.assertTrue({'artifact', 'creature'} <= set(types))
        self.assertIn('borg', subtypes)
        self.assertEqual((result,), link.current(game.state))
        self.assertEqual('exile', game.state.cards[instant.object_id].zone)
        after = authoritative_state_hash(game.state)
        self.assertEqual('', engine.move_object_intent(intent))
        self.assertEqual(after, authoritative_state_hash(game.state))
        another = assimilation_return('A', rows[second.ref], link, 'stack:second',
                                      subject=AssimilationSubject.PERMANENT_CARD)
        self.assertEqual(second.ref, engine.move_object_intent(another))
        self.assertEqual((second.ref, result.ref), tuple(c.ref for c in link.current(game.state)))
        ZoneTransitionOwner(engine).move_card(second.object_id, 'graveyard')
        self.assertEqual((result,), link.current(game.state))

        from quorune.phasing import commit_untap_phasing, phase_out_permanent, plan_untap_phasing
        identity = ContinuousObjectIdentity(result.object_id, result.logical_object_id)
        engine.change_control(result.object_id, 'C', reason='Temporary custody')
        self.assertEqual('C', result.controller)
        self.assertEqual((result,), link.current(game.state))
        self.assertEqual(result.ref, phase_out_permanent(engine, identity, actor='C', reason='Phase out'))
        self.assertEqual((), link.current(game.state))
        game.state.active_player = 'C'
        self.assertEqual((identity,), commit_untap_phasing(engine, plan_untap_phasing(engine, 'C')))
        self.assertEqual(identity.logical_object_id, result.logical_object_id)
        self.assertEqual((result,), link.current(game.state))

    @staticmethod
    def _cube_link(engine, source):
        binding, = (
            effect['binding_id'] for program in engine.semantics.programs_for_oracle(source.oracle_id)
            for effect in program.effects if effect.get('op') == OPERATION
        )
        return AssimilationLink(ContinuousObjectIdentity(source.object_id, source.logical_object_id), binding)

    def test_cube_choice_revalidates_identity_and_omits_face_down_cards(self):
        from dataclasses import replace
        from quorune.linked_exile_return_model import ExiledObjectIdentity
        from quorune.object_query import ObjectQueryResult
        from quorune.rules.borg_assimilation import effect
        from quorune.semantic_choices.borg_assimilation import BorgAssimilationChoiceHandler
        from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.intent_replacement import semantic_intent_identity, validate_semantic_intent_identity
        from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame
        from quorune.semantic_choices.model import SemanticChoiceError

        seats = ('A', 'B', 'C', 'D')
        rows = tuple(ObjectQueryResult(
            object_id=seat, ref='card-' + seat, printed_name='Myr ' + seat, owner=seat,
            controller=seat, zone='exile', types=('creature',), logical_object_id=seat + '@1',
            face_down=seat == 'D',
        ) for seat in seats[1:])
        query = SnapshotSemanticChoiceQuery(seats, seats, object_rows=rows)
        binding = pair('model', 'front', 2)
        source = ContinuousObjectIdentity('cube', 'cube@1')
        identities = [ExiledObjectIdentity(r.object_id, r.ref, r.logical_object_id).to_dict() for r in rows]
        bound = dict(effect(binding), cards=[], player='A', _source=source.to_dict(),
                     _eligible=identities, _parent='trigger:1')
        context = SemanticChoiceContext(
            actor='A', stack_controller='A', stack_ref='trigger:1', stack_label='Assimilation',
            source_ref='cube', card_ref=None, semantic_program_id='model', semantic_program_version=1,
            query=query, source_logical_object_id=source.logical_object_id, source_object_id=source.object_id,
        )
        handler = BorgAssimilationChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(bound, replace(context, source_logical_object_id='cube@3'))
        prepared = handler.prepare(bound, context)
        self.assertEqual(('card-B', 'card-C'), prepared.request.choice.legal_refs)
        self.assertEqual(('Myr B', 'Myr C'), tuple(r['name'] for r in prepared.request.public_context['objects']))
        original = SemanticChoiceContinuation(
            handler_id=handler.handler_id, handler_version=handler.schema_version, stack_ref='trigger:1',
            effect=prepared.continuation_effect, remaining=(), destination=None, note='',
            semantic_frame=SemanticChoiceFrame('model', 1, 'trigger:1', 0, 'A'),
        )
        continuation = SemanticChoiceContinuation.from_dict(original.to_dict())
        self.assertEqual(original.to_dict(), continuation.to_dict())
        intent, = handler.complete(continuation, {'card': 'card-C'}, query).intents
        self.assertEqual((source, binding, 'card-C', ('creature',), 1),
                         (intent.linked_source, intent.linked_pair, intent.object_ref,
                          intent.required_types, intent.expected_zone_change_counter))
        self.assertEqual(('card-B', 'card-C'),
                         tuple(i['ref'] for i in continuation.effect['_eligible']))
        revealed = replace(query, object_rows=(*rows[:2], replace(rows[2], face_down=False)))
        for snapshot in (query, revealed):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, {'card': 'card-D'}, snapshot)
        for change in ({'known_to_actor': False}, {'token': True}, {'physical_card': False},
                       {'types': ('artifact',)}, {'zone': 'hand'}, {'phased_out': True}):
            snapshot = replace(query, object_rows=(rows[0], replace(rows[1], **change)))
            with self.subTest(change=change), self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, {'card': 'card-C'}, snapshot)
        for change in ({'handler_id': 'other'}, {'handler_version': 2},
                       {'effect': dict(bound, _eligible=identities[:1])},
                       {'effect': dict(bound, cards=['first', 'second'])},
                       {'effect': dict(bound, cards=[False])}):
            with self.subTest(change=change), self.assertRaises(SemanticChoiceError):
                handler.complete(replace(continuation, **change), {'card': 'card-B'}, query)
        stale = replace(query, object_rows=(rows[0], replace(rows[1], logical_object_id='C@3')))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {'card': 'card-C'}, stale)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(dict(bound, _eligible=[identities[0], dict(identities[1], ref='card-B')]), context)
        for malformed in ('other@1', 'B@01', 'B@-1', 'B@'):
            invalid = [dict(identities[0], logical_object_id=malformed), identities[1]]
            with self.subTest(incarnation=malformed), self.assertRaises(SemanticChoiceError):
                handler.prepare(dict(bound, _eligible=invalid), context)
        kind, identity = semantic_intent_identity(intent)
        self.assertEqual('borg_assimilation_return', kind)
        self.assertEqual(identity, validate_semantic_intent_identity(kind, identity))
        with self.assertRaises(SemanticChoiceError):
            validate_semantic_intent_identity(kind, dict(identity, linked_pair='invalid'))
        for change in ({'required_types': ['artifact']}, {'tapped_policy': 'tapped'},
                       {'reason': 'other'}, {'owned_only': True}, {'controlled_only': True},
                       {'semantic_events': False}, {'manifest_entry': False},
                       {'linked_source': {'object_id': 'cube', 'logical_object_id': 'other@1'}},
                       {'linked_source': {'object_id': 'cube', 'logical_object_id': 'cube@01'}},
                       {'linked_source': {'object_id': 'cube', 'logical_object_id': 'cube@\u0661'}},
                       {'effect_entry_counters': [dict(identity['effect_entry_counters'][0], additional=True)]},
                       {'effect_entry_counters': []}, {'entry_source_ref': 'trigger:9'}):
            with self.subTest(change=change), self.assertRaises(SemanticChoiceError):
                validate_semantic_intent_identity(kind, {**identity, **change})
        continuation = replace(continuation, stack_ref='trigger:2')
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {'card': 'card-C'}, query)

    def test_cube_multiple_links_choose_one_after_reload_and_ignore_other_sources(self):
        from quorune.linked_ability_exile_state import record_linked_ability_exile
        from quorune.linked_exile_return_model import ExiledObjectIdentity

        game = self.session(925241)
        engine = game.engine
        cube = self.add(engine, 'Borg Cube')
        cube.counters['charge'] = 12
        cube.acquired_control_turn_count = -1
        other = self.add(engine, 'Borg Cube', seat='C', ref='foreign-cube')
        first = self.add(engine, 'Model Myr', seat='B', zone='exile', ref='linked-one')
        second = self.add(engine, 'Model Myr', seat='C', zone='exile', ref='linked-two')
        foreign = self.add(engine, 'Model Myr', seat='D', zone='exile', ref='foreign-myr')
        relic = self.add(engine, 'Model Relic', seat='B', zone='exile')
        instant = self.add(engine, 'Model Flash', seat='C', zone='exile')
        hidden = self.add(engine, 'Generic Bound Body', seat='D', zone='hand', ref='hidden-hand-body')
        link = self._cube_link(engine, cube)
        other_link = self._cube_link(engine, other)
        for owner, cards in ((link, (second, relic, instant, first)), (other_link, (foreign,))):
            record_linked_ability_exile(
                engine, source=owner.source, ability_pair=owner.ability_pair,
                objects=tuple(ExiledObjectIdentity(c.object_id, c.ref, c.logical_object_id) for c in cards),
            )
        scenario.prepare_checkpoint(self, game, mana={})
        self.attack(game, [(cube, 'B')])
        self.target(game, 'A', [])
        decision = self.resolve(game)
        self.assertEqual('semantic.choice', decision.kind)
        public = game.packet('pilot:A', full=True)['decision']
        self.assertEqual([first.ref, second.ref],
                         list(public['legal_actions'][0]['choice_schema']['legal_refs']))
        for principal in ('pilot:A', 'pilot:B', 'pilot:C', 'spectator'):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        before = authoritative_state_hash(game.state)
        for seat, card in (('B', second), ('A', foreign), ('A', relic), ('A', instant)):
            with self.subTest(seat=seat, card=card.ref):
                self.assertFalse(game.act('pilot:' + seat, {'action_id': 'choose', 'card': card.ref}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        chosen = game.act('pilot:A', {'action_id': 'choose', 'card': second.ref})
        self.assertTrue(chosen.ok, chosen.summary)
        game = self.replay(game, load=True)
        moved = game.state.cards[second.object_id]
        self.assertEqual(('battlefield', 'A', 'C', 1),
                         (moved.zone, moved.controller, moved.owner, moved.counters.get('+1/+1')))
        self.assertEqual((moved,), link.current(game.state))
        self.assertEqual((), other_link.current(game.state))
        for card in (first, foreign, relic, instant):
            self.assertEqual('exile', game.state.cards[card.object_id].zone)

    def test_source_scoped_type_form_preserves_noncreature_subtypes(self):
        from quorune.rules.borg_entry_setting import characteristics
        row=characteristics({'type_line':'Legendary Artifact Creature — Vehicle Myr','power':'2'})
        self.assertIn('Vehicle',row['type_line']);self.assertIn('Borg',row['type_line']);self.assertNotIn('Myr',row['type_line'])
        self.assertEqual('2',row['power'])
