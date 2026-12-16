"""Declared Sphinx attackers and per-player actual Mill cast receipts."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT=('Eminence — As long as The Ur-Sphinx is in the command zone or on the battlefield, other Sphinx spells you cast cost {1} less to cast.\n'
      'Flying\nWhenever one or more Sphinxes you control attack, each player mills that many cards. '
      'For each player, you may cast a card that player milled this way without paying its mana cost.')

class SphinxAttackMillCastTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{920100+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'The Ur-Sphinx','Legendary Creature — Sphinx','{4}{W}{U}{B}',7,TEXT,'5','5')
        source.update(oracle_id='4a3fdb8e-4699-4bd9-84e6-3cc7fea0e1ef',colors=['W','U','B'],color_identity=['W','U','B'],keywords=['Flying','Eminence'])
        replacement = json.loads((ROOT / "tests/fixtures/committed-milled-creature-tokens-cards.json").read_bytes())
        cards.extend(card for card in replacement["cards"] if card["name"] == "Rest in Peace")
        cards.extend((source,row(1,'Attack Batch Sphinx','Creature — Sphinx','{3}{U}',4,power='3',toughness='3'),
                      row(2,'Milled Life Spell','Sorcery','{2}{W}',3,'You gain 1 life.'),
                      row(3,"Ordinary Cost Probe","Creature — Beast","{2}",2,power="2",toughness="2")))
        fixture=folder/'sphinx.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'sphinx.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Sphinx declaration',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_requires_both_independent_abilities(self):
        source=self.db.lookup('The Ur-Sphinx',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        self.assertEqual('exact',compile_oracle_card(source,**opts).status)
        with patch('quorune.compiler.sphinx_attack_mill_cast.native_sphinx_attack_trigger',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)
        with patch('quorune.rules.eminence_sphinx_cost.native_eminence_sphinx_cost_body',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_battlefield_and_command_cost_scope_excludes_source_and_other_types(self):
        for zone in ('battlefield','command'):
            with self.subTest(zone=zone):
                game=self.session(920110+(zone=='command'))
                source=self.add(game.engine,'The Ur-Sphinx',zone=zone)
                other=self.add(game.engine,'Attack Batch Sphinx',zone='hand')
                ordinary=self.add(game.engine,'Ordinary Cost Probe',zone='hand')
                self.assert_closed(game,source);self.prepare(game,mana={'C':6,'W':1,'U':1,'B':1});self.checkpoint(game)
                self.priority(game,'A')
                first=self.action(game,'A',other)
                option=next(row for row in first['cost_options'] if row['id']=='normal')
                self.assertEqual(2,option['requirements']['GENERIC'])
                normal=self.action(game,'A',ordinary)
                normal_cost=next(row for row in normal['cost_options'] if row['id']=='normal')
                self.assertEqual(2,normal_cost['requirements']['GENERIC'])
                if zone=='command':
                    self_cost=next(row for row in self.action(game,'A',source)['cost_options'] if row['id']=='normal')
                    self.assertEqual(4,self_cost['requirements']['GENERIC'])
                self.cast(game,'A',other);self.assertIsNone(self.resolve(game));self.replay(game,load=True)

    def test_two_attackers_mill_each_player_once_and_cast_one_per_receipt(self):
        game=self.session(920101);source=self.add(game.engine,'The Ur-Sphinx')
        other=self.add(game.engine,'Attack Batch Sphinx');bystander=self.add(game.engine,'Generic Bound Body')
        for card in (source,other,bystander):card.acquired_control_turn_count=-1
        private=self.add(game.engine,'Milled Life Spell',seat='D',zone='hand',ref='sphinx-unrelated-private')
        expected={}
        for seat in 'ABCD':
            life=self.add(game.engine,'Milled Life Spell',seat=seat,zone='library',ref=f'sphinx-milled-spell-{seat}')
            second = self.add(game.engine, 'Milled Life Spell' if seat == 'C' else 'Generic Bound Plains',
                              seat=seat, zone='library', ref=f'sphinx-second-{seat}')
            expected[seat]=(life.object_id,second.object_id)
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
        self.attack(game,[(source,'B'),(other,'C'),(bystander,'D')]);self.assertEqual(1,self.trigger_count(game,source))
        pending=self.resolve(game);self.assertEqual('semantic.choice',pending.kind)
        # C before A exercises controller-chosen ordering independent of APNAP.
        remaining = set('ABCD')
        for seat in ('C', 'A', None):
            options = game.packet('pilot:A', full=True)['decision']['ctx']['cast_options']
            offered = {f'sphinx-milled-spell-{owner}' for owner in remaining}
            if 'C' in remaining:
                offered.add('sphinx-second-C')
            self.assertEqual(offered, {row['card'] for row in options})
            game=self.replay(game,load=True);before=authoritative_state_hash(game.state)
            bad=game.act('pilot:B',{'action_id':'choose','choice':'cast','cast':{'cost_option':options[0]['id']}})
            self.assertFalse(bad.ok);self.assertEqual(before,authoritative_state_hash(game.state))
            answer = {'action_id':'choose','choice':'decline'}
            if seat is not None:
                self.assertEqual('graveyard',game.state.cards[expected[seat][1]].zone)
                option = next(row for row in options if row['card'] == f'sphinx-milled-spell-{seat}')
                answer = {'action_id':'choose','choice':'cast','cast':{'cost_option':option['id']}}
                remaining.remove(seat)
            result=game.act('pilot:A',answer);self.assertTrue(result.ok,result.summary)
            if seat is not None:
                self.assertEqual('semantic.choice',game.state.pending_decision.kind)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(private.ref,json.dumps(game.packet(principal,full=True)))
        self.assertEqual('stack',game.state.cards[expected['A'][0]].zone)
        self.assertEqual('graveyard',game.state.cards[expected['B'][0]].zone)
        self.assertEqual('stack',game.state.cards[expected['C'][0]].zone)
        self.assertEqual('graveyard',game.state.cards[expected['C'][1]].zone)
        self.assertEqual('graveyard',game.state.cards[expected['D'][0]].zone)
        self.assertIsNone(self.resolve(game));self.replay(game,load=True)

    def test_public_exile_replacement_preserves_the_milled_spell_offer_and_replay(self):
        game = self.session(920111)
        source = self.add(game.engine, "The Ur-Sphinx")
        rest = self.add(game.engine, "Rest in Peace", seat="D")
        spell = self.add(game.engine, "Milled Life Spell", zone="library", ref="sphinx-exile-spell")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.assert_closed(game, rest)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        game = self.replay(game, load=True)
        row, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertEqual((spell.ref, "exile"), (row["card"], row["from"]))
        result = game.act("pilot:A", {"action_id": "choose", "choice": "cast", "cast": {"cost_option": row["id"]}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)


class SphinxAttackScopeTests(unittest.TestCase):
    def test_receipts_use_committed_graveyard_incarnations_and_exact_owner_batch(self):
        from quorune.milling import MillObjectIdentity,MilledCardResult,MillResult
        from quorune.rules.sphinx_attack_mill_cast import COUNT,RECEIPTS,SphinxMillFollowup
        old=MillObjectIdentity('obj','obj@1','ref')
        card=SimpleNamespace(object_id='obj',logical_object_id='obj@2',ref='ref',owner='A',zone='graveyard',
            is_card_object=True,face_down=False)
        item=SimpleNamespace(ref='stack',controller='A',context={'currently_resolving':True,COUNT:1})
        host=SimpleNamespace(state=SimpleNamespace(stack=[item],cards={'obj':card}),apnap_order=lambda:('A','B'))
        good=MillResult('A',1,(MilledCardResult(old,'graveyard','obj@2'),))
        diverted=MillResult('B',1,())
        result=SphinxMillFollowup('stack',1).from_committed_results(host,(good,diverted))
        self.assertEqual(1,len(result.effects));self.assertEqual('A',result.effects[0]['owner'])
        self.assertEqual('obj@2',item.context[RECEIPTS][0]['cards'][0]['logical_object_id'])
        with self.assertRaises(Exception):SphinxMillFollowup('stack',1).from_committed_results(host,(good,diverted))
        item.context.pop(RECEIPTS)
        with self.assertRaises(Exception):SphinxMillFollowup('stack',1).from_committed_results(host,(diverted,good))
        card.logical_object_id='obj@3'
        result=SphinxMillFollowup('stack',1).from_committed_results(host,(good,diverted))
        self.assertEqual((),result.effects)

    def test_closed_runtime_and_declaration(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.sphinx_attack_mill_cast import CAPABILITY,MECHANIC,batch_condition,effect,runtime_dependencies
        p=SimpleNamespace(event='creature.attacks',active_zone='battlefield',ability_id='trigger:sphinx',
            event_condition=batch_condition(),effects=(effect(),),target_schema=None,cost_schema=None,handlers=(),trigger_limit=None,
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,'one_or_more_event_batch',MECHANIC),capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY,runtime_dependencies(p))
        for change in ({'event':'resolve'},{'target_schema':{'count':1}},{'effects':({'op':'mill','scope':'all_active_players','count':1},)}):
            with self.assertRaises(ValueError):runtime_dependencies(SimpleNamespace(**{**vars(p),**change}))
