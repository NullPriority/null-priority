"""Combat copy admission, actual choice, and per-turn usage witnesses."""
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
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT=("Constellation — Whenever Calix or another enchantment you control enters, put a +1/+1 counter on target creature.\n"
      "Whenever Calix or an enchanted creature you control deals combat damage to a player, you may create a token that's "
      "a copy of a nonlegendary enchantment you control. Do this only once each turn.")

class CombatEnchantmentCopyTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{920300+i:012d}',
                'name':name,'type_line':kind,'mana_cost':'{1}','cmc':1,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Calix, Guided by Fate','Legendary Enchantment Creature — Human Druid',TEXT,'2','2')
        source.update(oracle_id='1bcc8ca6-5fd0-4fc9-8f0c-f81d8abf9249',colors=['G','W'],color_identity=['G','W'],keywords=['Constellation'])
        cards.extend((source,row(1,'Combat Copy Model','Enchantment'),row(2,'Combat Copy Legend','Legendary Enchantment'),
                      row(3,'Combat Copy Aura','Enchantment — Aura','Enchant creature.')))
        fixture=folder/'combat-copy.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'combat-copy.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Combat copy',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_and_native_mutation(self):
        source=self.db.lookup('Calix, Guided by Fate',fuzzy=False)
        opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.combat_enchantment_copy.native_combat_enchantment_copy_trigger',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_actual_combat_chooses_current_nonlegendary_model_and_replays(self):
        game=self.session(920301);source=self.add(game.engine,'Calix, Guided by Fate')
        model=self.add(game.engine,'Combat Copy Model');legend=self.add(game.engine,'Combat Copy Legend')
        private=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='combat-copy-private')
        source.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
        self.attack(game,[(source,'B')])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        game=self.replay(game,load=True)
        accepted=game.act('pilot:A',{'action_id':'choose','choice':'apply'});self.assertTrue(accepted.ok,accepted.summary)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        packet=game.packet('pilot:A',full=True);self.assertIn(model.ref,json.dumps(packet));self.assertNotIn(legend.ref,json.dumps(packet['decision']['ctx']))
        accepted=game.act('pilot:A',{'action_id':'choose','choice':model.ref});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.target(game, "A", [source.ref])
        self.assertIsNone(self.resolve(game))
        copies=[card for card in game.state.cards.values() if card.zone=='battlefield' and card.is_token and card.controller=='A']
        self.assertEqual(1,len(copies));self.assertEqual('Combat Copy Model',game.engine._effective_card_data(copies[0])['name'])
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(private.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_declining_one_trigger_does_not_consume_the_later_copy(self):
        from quorune.attachments import attach_objects
        game=self.session(920302);source=self.add(game.engine,'Calix, Guided by Fate')
        attacker=self.add(game.engine,'Generic Bound Body');model=self.add(game.engine,'Combat Copy Model')
        aura=self.add(game.engine,'Combat Copy Aura');attach_objects(game.state.cards,aura,attacker,
            source_timestamp=aura.zone_timestamp,players=game.state.players)
        for card in (source,attacker):card.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
        self.attack(game,[(source,'B'),(attacker,'C')])
        self.until(game,lambda s:self.trigger_count(s,source)==2)
        self.assertEqual('semantic.choice',self.resolve(game).kind)
        result=game.act('pilot:A',{'action_id':'choose','choice':'decline'});self.assertTrue(result.ok,result.summary)
        self.assertEqual('semantic.choice',self.resolve(game).kind)
        result=game.act('pilot:A',{'action_id':'choose','choice':'apply'});self.assertTrue(result.ok,result.summary)
        self.assertEqual('semantic.choice',game.state.pending_decision.kind)
        result=game.act('pilot:A',{'action_id':'choose','choice':model.ref});self.assertTrue(result.ok,result.summary)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.target(game, "A", [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1,sum(c.is_token and c.zone=='battlefield' for c in game.state.cards.values()))
        self.replay(game,load=True)

class CombatEnchantmentCopyScopeTests(unittest.TestCase):
    def test_native_observer_union_and_closed_runtime_shape(self):
        from _quorune_rules_native import native_combat_enchantment_copy_matches as matches
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.combat_enchantment_copy import CAPABILITY,EVENT,condition,effect,runtime_dependencies
        self.assertTrue(matches(True,False,False,False,True,True,True))
        self.assertTrue(matches(False,True,True,True,True,True,True))
        self.assertFalse(matches(False,False,True,True,True,True,True))
        self.assertFalse(matches(False,True,True,False,True,True,True))
        self.assertFalse(matches(True,True,True,True,False,True,True))
        p=SimpleNamespace(event=EVENT,active_zone='battlefield',ability_id='trigger:copy',event_condition=condition(),
            effects=(effect(),),trigger_limit={'schema_version':8,'kind':'optional_result_once_per_turn'},
            target_schema=None,cost_schema=None,handlers=(),coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_dependencies=(CAPABILITY,),provenance={})
        self.assertIn(CAPABILITY,runtime_dependencies(p))
        for change in ({'event':'resolve'},{'trigger_limit':None},{'target_schema':{'count':1}}):
            with self.assertRaises(ValueError):runtime_dependencies(SimpleNamespace(**{**vars(p),**change}))
