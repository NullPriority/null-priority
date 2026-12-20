"""CR702.116b: each printed Myriad instance survives keyword composition."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import unittest
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record


class MyriadKeywordCompositionCompilerTests(unittest.TestCase):
    def test_single_keyword_programs_keep_their_existing_complete_ir_payload(self):
        from unittest.mock import patch
        from contextlib import ExitStack
        from quorune.compiler import keyword_nodes as owner
        registry=load_default_capability_registry()
        for text in ('Myriad','Flying','Flying, haste','Cascade'):
            record=replace(query_record(text),type_line='Creature — Squirrel',power='2',toughness='2',keywords=('Flying','Haste','Myriad','Cascade'))
            with ExitStack() as context:
                for name in ('_GROUPED_SPLIT_MECHANICS','_INSTANCE_PART_MECHANICS'):
                    context.enter_context(patch.object(owner,name,tuple(m for m in getattr(owner,name) if m!='myriad')))
                context.enter_context(patch.object(owner,'_SPLIT_MECHANICS',owner._SPLIT_MECHANICS-{'myriad'}))
                before=compile_oracle_card(record,capability_registry=registry).to_dict()
            self.assertEqual(before,compile_oracle_card(record,capability_registry=registry).to_dict(),text)

    def test_each_myriad_instance_has_its_own_node_span_and_sibling_keywords(self):
        registry=load_default_capability_registry()
        for text, count, flying in (('Myriad, myriad',2,False),('Flying, myriad',1,True),
                ('Flying, myriad, myriad',2,True)):
            with self.subTest(text=text):
                record=replace(query_record(text),type_line='Creature — Squirrel',power='2',toughness='2',keywords=('Flying','Myriad'))
                ir=compile_oracle_card(record,capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                nodes=[n for n in ir.faces[0].nodes if n.template_id=='fixed-myriad-trigger-v1']
                self.assertEqual(count,len(nodes))
                self.assertEqual(count,len({n.node_id for n in nodes}))
                from quorune.compiler.generated_program_identity import generated_ability_id
                identities=[generated_ability_id(kind=node.kind,face_id='front',line=node.span.line,
                    static_declaration=False,node_id=node.node_id) for node in nodes]
                self.assertEqual(count,len(set(identities)))
                self.assertEqual(count,len({(n.span.start,n.span.end) for n in nodes}))
                for node in nodes:
                    self.assertEqual('myriad',text[node.span.start:node.span.end].casefold())
                    self.assertEqual('choose_myriad_token_destinations',node.effects[0]['op'])
                if flying:
                    self.assertTrue(any(n not in nodes for n in ir.faces[0].nodes))

    def test_unknown_siblings_parameters_and_owner_withdrawal_do_not_admit_myriad(self):
        import json
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index,discover_tests
        registry=load_default_capability_registry()
        for text in ('Flying, myriad 2','Myriad, draw a card','Myriad, whenever this creature attacks, draw a card'):
            with self.subTest(text=text):
                record=replace(query_record(text),type_line='Creature — Squirrel',keywords=('Flying','Myriad'))
                self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=registry).status)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(c for c in raw['capabilities'] if c['id']=='combat.entry.lifecycle.fixed_public').update(
            status='blocked',blockers=['Myriad lifecycle owner withdrawn'])
        blocked=CapabilityRegistry(raw)
        index=build_index(registry_value=raw,declaration_source=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json'),
            discovered_test_ids=set(discover_tests(ROOT).values()))
        blocked.mark_evidence_verified(validate_capability_evidence_index(index,registry=blocked))
        for text,expected in (('Flying',True),('Flying, myriad',False),('Myriad, myriad',False)):
            record=replace(query_record(text),type_line='Creature — Squirrel',keywords=('Flying','Myriad'))
            self.assertEqual(expected,compile_oracle_card(record,capability_registry=blocked).status=='exact')

    def test_discarding_independent_myriad_instances_is_killed(self):
        from unittest.mock import patch
        from quorune.compiler import keyword_nodes as owner
        case=type(self)('test_each_myriad_instance_has_its_own_node_span_and_sibling_keywords')
        baseline=unittest.TestResult();case.run(baseline);self.assertTrue(baseline.wasSuccessful())
        with patch.object(owner,'_GROUPED_SPLIT_MECHANICS',tuple(m for m in owner._GROUPED_SPLIT_MECHANICS if m!='myriad')):
            mutant=unittest.TestResult();case.run(mutant)
        self.assertFalse(mutant.wasSuccessful());self.assertFalse(mutant.errors)

    def test_collapsing_myriad_registration_identities_is_killed(self):
        from unittest.mock import patch
        from quorune.compiler import generated_program_identity as owner
        original=owner.generated_ability_id
        def mutate(**values):
            if values['kind']=='triggered_ability' and ':myriad:' in values.get('node_id',''):
                return f"trigger:{values['face_id']}:n{values['line']}"
            return original(**values)
        case=type(self)('test_each_myriad_instance_has_its_own_node_span_and_sibling_keywords')
        baseline=unittest.TestResult();case.run(baseline);self.assertTrue(baseline.wasSuccessful())
        with patch.object(owner,'generated_ability_id',mutate):
            mutant=unittest.TestResult();case.run(mutant)
        self.assertFalse(mutant.wasSuccessful());self.assertFalse(mutant.errors)


import json,tempfile
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class MyriadKeywordCompositionNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'myriad-composition.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/myriad-composition-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Myriad composition',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),
            DeckEntry('Generic Bound Plains',20)],['Isamaru, Hound of Konda'])

    def test_actual_scurry_has_two_independent_optional_triggers_and_both_copy_groups_exile(self):
        s=self.session(702116002)
        source=self.add(s.engine,'Scurry of Squirrels');fog=self.add(s.engine,'Fog',zone='hand')
        forest=self.add(s.engine,'Forest');private=self.add(s.engine,'Counterspell',seat='C',zone='hand')
        self.assert_closed(s,source);self.assert_closed(s,fog);self.prepare(s);self.checkpoint(s)
        self.attack(s,[(source,'B')])
        items=[item for item in s.state.stack if item.source_object_id==source.object_id]
        self.assertEqual(2,len(items));self.assertEqual(2,len({item.ref for item in items}))
        for index,opponent in enumerate(('C','D')):
            decision=self.resolve(s);self.assertEqual('semantic.choice',decision.kind)
            command={'action_id':'choose','attacking':{f'myriad:{seat}':'create' if seat==opponent else 'decline' for seat in 'CD'}}
            before=authoritative_state_hash(s.state)
            self.assertFalse(s.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
            self.assertFalse(s.act('pilot:A',{'action_id':'choose','attacking':{'myriad:C':'create'}}).ok)
            self.assertEqual(before,authoritative_state_hash(s.state))
            result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
            self.assertEqual('semantic.choice',s.state.pending_decision.kind)
            if index==0:s=self.replay(s,load=True)
            result=s.act('pilot:A',{'action_id':'choose','attacking':{f'myriad:{opponent}:0':opponent}})
            self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s))
        copies=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield' and c.oracle_id==source.oracle_id]
        self.assertEqual(2,len(copies));self.assertTrue(all(c.tapped for c in copies))
        self.assertEqual({'C','D'},{c.attacking for c in copies})
        self.assertEqual(2,len(s.state.delayed_triggers))
        self.assertTrue(all(str(s.engine._effective_card_data(c)['power'])=='2' for c in copies))
        for seat in 'ABD':self.assertNotIn(private.ref,json.dumps(s.packet('pilot:'+seat,full=True)))
        self.priority(s,'A');actions=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        action=next(r for r in actions if r.get('mana_ability') and forest.ref in r['id'])
        result=s.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.cast(s,'A',fog,[]);self.resolve_top(s)
        self.until(s,lambda game:game.state.phase=='postcombat_main')
        self.assertEqual([40,40,40,40],[s.state.players[seat].life for seat in 'ABCD'])
        self.assertTrue(all(s.state.cards[c.object_id].zone=='outside' for c in copies))
        self.assertEqual('battlefield',s.state.cards[source.object_id].zone)
        self.assertFalse(any(trigger.active for trigger in s.state.delayed_triggers))
        self.replay(s,load=True)


if __name__=='__main__':unittest.main()


class TriggeredTokenMovementProtectionTests(InheritedNativeFixture, unittest.TestCase):
    WARD = 'Safeguard of the Mooring'
    RAID = 'Lantern Armada'
    SACRIFICE = 'Gather the Tithe'
    TARGET = 'Send Away the Watch'
    EXILE_ALL = 'Release the Hounds'
    ACTIVATE = 'Stoke the Market Furnace'
    ORDINARY = 'Lantern Watcher'
    TEXT = "Triggered abilities you control can't cause you to sacrifice or exile creature tokens you control."

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text,keywords=()):
            creature = kind.startswith('Creature')
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{994264+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':'2' if creature else None,
                    'toughness':'4' if creature else None,'keywords':list(keywords)}

        rows=[row(0,cls.WARD,'Enchantment',cls.TEXT),row(1,cls.RAID,'Creature — Scout','Myriad',('Myriad',)),
              row(2,cls.SACRIFICE,'Enchantment','When this enchantment enters, sacrifice a permanent.'),
              row(3,cls.TARGET,'Creature — Scout','When this creature enters, exile target creature.'),
              row(4,cls.EXILE_ALL,'Enchantment','When this enchantment enters, exile all creatures.'),
              row(5,cls.ACTIVATE,'Artifact','Sacrifice a creature: Add {C}{C}.'),
              row(6,cls.ORDINARY,'Creature — Scout','')]
        fixture = folder/'original-triggered-token-protection.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*rows],'rulings':[]}),encoding='utf-8')
        path = folder/'original-triggered-token-protection.sqlite3'
        build_fixture_database([fixture],path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Independent triggered token protection',
                                  [DeckEntry(commander,1,'commander'),DeckEntry('Generic Bound Plains',30)],[commander])

    def test_static_protection_has_distinct_authority_and_no_legacy_receipt(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantic_choices.completed_choice import _intent_data
        from quorune.semantic_runtime.zone_move_intent import ZoneMoveIntent
        from quorune.triggered_token_movement_model import CAPABILITY, TriggeredTokenMovementCause

        source = self.db.lookup(self.WARD,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':'commander_review'}
        report = compile_oracle_card(source,**options)
        self.assertEqual('exact',report.status,report.material_residuals)
        node, = report.faces[0].nodes
        self.assertIn(CAPABILITY,node.capability_dependencies)
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        raw['capabilities'] = [entry for entry in raw['capabilities'] if entry['id'] != CAPABILITY]
        denied = CapabilityRegistry(raw)
        denied.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertNotEqual('exact',compile_oracle_card(source,**(options|{'capability_registry':denied})).status)
        ordinary = ZoneMoveIntent('A','ordinary',('battlefield',),'exile','explicit exile')
        receipt = TriggeredTokenMovementCause('S1','sealed-stack','A','A')
        self.assertEqual(_intent_data(ordinary), _intent_data(replace(ordinary,triggered_movement_cause=receipt)))
        self.assertNotIn('triggered_movement_cause',_intent_data(ordinary))
        with self.assertRaises(ValueError):
            replace(ordinary,triggered_movement_cause=replace(receipt,actor='B'))

    def test_disabling_the_native_prohibition_is_killed_by_nonmyriad_exile(self):
        from unittest.mock import patch
        from quorune.semantic_runtime import triggered_token_movement as owner

        def witness():
            game,_,token = self._scene()
            effect = self.add(game.engine,self.TARGET,zone='hand')
            self.assert_closed(game,effect)
            self.prepare(game,mana={'W':1})
            self.checkpoint(game)
            self.cast(game,'A',effect)
            self.assertEqual('semantic.target',self.resolve(game).kind)
            self.target(game,'A',[token.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual('battlefield',game.state.cards[token.object_id].zone)

        witness()
        with patch.object(owner,'native_triggered_creature_token_move_subject',return_value=False):
            with self.assertRaises(AssertionError):
                witness()

    def _token(self,game,name,*,creature=True,seat='A'):
        refs = game.engine.create_token(seat,name=name,characteristics={
            'type_line':'Token Creature — Scout' if creature else 'Token Artifact',
            'colors':['W'] if creature else [], **({'power':'1','toughness':'3'} if creature else {}),
        })
        ref, = refs
        return next(card for card in game.state.cards.values() if card.ref==ref)

    def _scene(self):
        game = self.session(934264)
        guard = self.add(game.engine,self.WARD,ref='current-token-guard')
        token = self._token(game,'Shutter Scout')
        self.assert_closed(game,guard)
        return game,guard,token

    def test_delayed_myriad_cleanup_still_triggers_without_exiling_the_created_tokens(self):
        game,_,_ = self._scene()
        raid = self.add(game.engine,self.RAID,ref='myriad-original-attacker')
        raid.acquired_control_turn_count = -1
        self.assert_closed(game,raid)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game,[(raid,'B')])
        self.assertEqual('semantic.choice',self.resolve(game).kind)
        made = game.act('pilot:A',{'action_id':'choose','attacking':{'myriad:C':'create','myriad:D':'decline'}})
        self.assertTrue(made.ok,made.summary)
        aimed = game.act('pilot:A',{'action_id':'choose','attacking':{'myriad:C:0':'C'}})
        self.assertTrue(aimed.ok,aimed.summary)
        self.assertIsNone(self.resolve(game))
        produced, = [card for card in game.state.cards.values() if card.is_token and card.oracle_id==raid.oracle_id]
        waiting, = [entry for entry in game.state.delayed_triggers if produced.object_id in entry.referred_object_ids]
        self.until(game,lambda s:any(item.context.get('delayed_trigger_ref')==waiting.ref for item in s.state.stack))
        self.assertEqual('battlefield',game.state.cards[produced.object_id].zone)
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[produced.object_id].zone)
        self.assertFalse(any(entry.active and entry.ref==waiting.ref for entry in game.state.delayed_triggers))
        self.replay(game,load=True)

    def test_direct_targeted_and_batch_exile_respect_only_the_controller_own_trigger(self):
        for case in ('direct-own','direct-foreign','batch'):
            with self.subTest(case=case):
                game,_,token = self._scene()
                seat = 'B' if case=='direct-foreign' else 'A'
                source = self.add(game.engine,self.EXILE_ALL if case=='batch' else self.TARGET,seat=seat,zone='hand')
                ordinary = self.add(game.engine,self.ORDINARY,ref='ordinary-exile-contrast')
                foreign_token = self._token(game,'Borrowed Gull',seat='B')
                self.assert_closed(game,source)
                self.prepare(game,actor=seat,active=seat,mana={'W':1})
                self.checkpoint(game)
                self.cast(game,seat,source)
                if case != 'batch':
                    self.assertEqual('semantic.target',self.resolve(game).kind)
                    self.target(game,seat,[token.ref])
                game = self.replay(game,load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual('outside' if case=='direct-foreign' else 'battlefield',game.state.cards[token.object_id].zone)
                if case=='batch':
                    self.assertEqual('exile',game.state.cards[ordinary.object_id].zone)
                    self.assertEqual('outside',game.state.cards[foreign_token.object_id].zone)
                self.replay(game,load=True)

    def test_sacrifice_offer_excludes_only_creature_token_and_mana_payment_remains_independent(self):
        game,_,token = self._scene()
        batch = self.add(game.engine,self.SACRIFICE,zone='hand',ref='explicit-sacrifice-trigger-source')
        artifact_token = self._token(game,'Shutter Gear',creature=False)
        ability = self.add(game.engine,self.ACTIVATE,ref='independent-activation')
        for card in (batch,ability):
            self.assert_closed(game,card)
        self.prepare(game,mana={'W':1})
        self.checkpoint(game)
        self.cast(game,'A',batch)
        self.assertEqual('choice.apnap',self.resolve(game).kind)
        pending = game.packet('pilot:A',full=True)['decision']['ctx']
        self.assertNotIn(token.ref,json.dumps(pending))
        self.assertIn(artifact_token.ref,json.dumps(pending))
        snapshot = authoritative_state_hash(game.state)
        denied = game.act('pilot:A',{'action_id':'choose','cards':[token.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(snapshot,authoritative_state_hash(game.state))
        game = self.replay(game,load=True)
        accepted = game.act('pilot:A',{'action_id':'choose','cards':[artifact_token.ref]})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[token.object_id].zone)
        self.priority(game,'A')
        packet = game.packet('pilot:A',full=True)
        activate, = [row for row in packet['decision']['ctx']['legal']['actions'] if row['id'].startswith(f'activate:{ability.ref}:')]
        paid = game.act('pilot:A',{'action_id':activate['id'],'pay':'auto','cost_cards':[token.ref]})
        self.assertTrue(paid.ok,paid.summary)
        self.assertEqual('outside',game.state.cards[token.object_id].zone)
        self.assertEqual(2,game.state.players['A'].mana_pool.get('C',0))
        self.replay(game,load=True)
