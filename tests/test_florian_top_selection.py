"""Postcombat public loss history, private library window, and ordinary play."""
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
from scripts.build_test_database import build_fixture_database

TEXT=('First strike\nAt the beginning of each of your postcombat main phases, look at the top X cards of your library, '
      'where X is the total amount of life your opponents lost this turn. Exile one of those cards and put the rest '
      'on the bottom of your library in a random order. You may play the exiled card this turn.')

class FlorianTopSelectionTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{923000+i:012d}',
                'name':name,'type_line':kind,'mana_cost':'{1}','cmc':1,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Florian, Voldaren Scion','Legendary Creature — Vampire Noble',TEXT,'3','3')
        source.update(oracle_id='d74a2cbf-4d13-401d-9b3f-bfbde4942afd',colors=['B','R'],color_identity=['B','R'],keywords=['First strike'])
        cards.extend((source,row(1,'Every Player Life Loss','Sorcery','Each player loses 1 life.'),
            row(2,'Exiled Life Spell','Sorcery','You gain 1 life.'),row(3,'Hidden Top One','Sorcery','You gain 1 life.'),
            row(4,'Hidden Top Two','Sorcery','You gain 1 life.')))
        fixture=folder/'florian.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'florian.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Life loss selection',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_and_closed_native_grammar(self):
        source=self.db.lookup('Florian, Voldaren Scion',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.florian_top_selection.native_florian_look_trigger',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_opponent_loss_looks_at_three_and_only_selected_card_is_public_and_playable(self):
        game=self.session(923001);source=self.add(game.engine,'Florian, Voldaren Scion')
        loss=self.add(game.engine,'Every Player Life Loss',zone='hand')
        selected=self.add(game.engine,'Exiled Life Spell',zone='library',ref='florian-chosen')
        hidden1=self.add(game.engine,'Hidden Top One',zone='library',ref='florian-hidden-one')
        hidden2=self.add(game.engine,'Hidden Top Two',zone='library',ref='florian-hidden-two')
        self.add(game.engine, 'Generic Bound Plains', ref='florian-postcombat-mana')
        self.assert_closed(game,source);self.assert_closed(game,loss);self.prepare(game,mana={'C':2});self.checkpoint(game)
        self.cast(game,'A',loss);self.assertIsNone(self.resolve(game));self.attack(game,[])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        own=game.packet('pilot:A',full=True)['decision']['ctx'];self.assertEqual(3,len(own['objects']))
        for principal in ('pilot:B','pilot:C','pilot:D','spectator'):
            packet=json.dumps(game.packet(principal,full=True));self.assertNotIn(hidden1.ref,packet);self.assertNotIn(hidden2.ref,packet)
        before=authoritative_state_hash(game.state)
        invalid=game.act('pilot:B',{'action_id':'choose','cards':[selected.ref]});self.assertFalse(invalid.ok)
        self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
        result=game.act('pilot:A',{'action_id':'choose','cards':[selected.ref]});self.assertTrue(result.ok,result.summary)
        self.assertEqual('exile',game.state.cards[selected.object_id].zone)
        for hidden in (hidden1,hidden2):self.assertEqual('library',game.state.cards[hidden.object_id].zone)
        self.assertIsNone(self.resolve(game));game=self.replay(game,load=True)
        self.cast(game,'A',game.state.cards[selected.object_id]);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[selected.object_id].zone);self.replay(game,load=True)

    def test_no_opponent_loss_produces_no_inspection(self):
        game=self.session(923002);source=self.add(game.engine,'Florian, Voldaren Scion')
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.attack(game,[])
        self.until(game,lambda s:s.state.phase=='postcombat_main' and s.state.pending_decision is not None and s.state.pending_decision.kind=='priority')
        self.assertIsNone(self.resolve(game));self.assertFalse(any(c.zone=='exile' for c in game.state.cards.values()))
        self.replay(game,load=True)

class FlorianSelectionScopeTests(unittest.TestCase):
    def test_native_total_counts_loss_not_gain_and_rejects_bad_amount(self):
        from _quorune_rules_native import native_opponent_life_lost_total as total
        self.assertEqual(6,total([(False,99),(True,2),(True,4)]))
        self.assertEqual(0,total([]));self.assertIsNone(total([(True,-1)]))
