"""Declared token history and ordinary play of the exact exiled incarnation."""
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

TEXT=('Attacking tokens you control have double strike.\nWhenever one or more tokens you control attack a player, '
      'exile the top card of your library. During any turn you attacked with a token, you may play that card.')

class TokenAttackPlayTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{922700+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,"Neyali, Suns' Vanguard",'Legendary Creature — Human Rebel','{2}{R}{W}',4,TEXT,'3','3')
        source.update(oracle_id='4012b400-7dcd-43d6-8806-39a3cb743d8f',colors=['R','W'],color_identity=['R','W'])
        cards.extend((source,row(1,'Token Attack Exiled Spell','Sorcery','{1}',1,'You gain 1 life.')))
        fixture=folder/'token-attack-play.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'token-attack-play.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Token attack play',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_source_and_native_exact_clause(self):
        source=self.db.lookup("Neyali, Suns' Vanguard",fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.token_attack_play.native_token_attack_exile_trigger',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def test_grouped_player_attack_exiles_per_player_and_retains_ordinary_timing(self):
        from quorune.rules.token_attack_play import PERMISSIONS,current_permission
        game=self.session(922701);source=self.add(game.engine,"Neyali, Suns' Vanguard")
        model=self.add(game.engine,'Generic Bound Body');private=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='token-play-private')
        top1=self.add(game.engine,'Token Attack Exiled Spell',zone='library',ref='token-play-top-one')
        top2=self.add(game.engine,'Token Attack Exiled Spell',zone='library',ref='token-play-top-two')
        tokens=[]
        for i in range(3):
            ref,=game.engine.create_token('A',name=f'token witness {i}',copy_of=model.ref,reason='token attack fixture')
            token=next(card for card in game.state.cards.values() if card.ref==ref)
            token.acquired_control_turn_count=-1;tokens.append(token)
        self.assert_closed(game,source);self.prepare(game,mana={'C':2});self.checkpoint(game)
        self.attack(game,[(tokens[0],'B'),(tokens[1],'B'),(tokens[2],'C')]);self.assertEqual(2,self.trigger_count(game,source))
        self.assertTrue(all('double strike' in game.engine._combat_keywords(game.state.cards[t.object_id]) for t in tokens))
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        for top in (top1,top2):
            card=game.state.cards[top.object_id];self.assertEqual('exile',card.zone)
            self.assertIn('A',card.annotations[PERMISSIONS]);self.assertIsNotNone(current_permission(game.state,'A',card))
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(private.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_token_left_before_neyali_reenters_and_its_attack_still_allows_the_card(self):
        from quorune.rules.token_attack_play import current_permission
        game=self.session(922702);source=self.add(game.engine,"Neyali, Suns' Vanguard")
        model=self.add(game.engine,'Generic Bound Body');top=self.add(game.engine,'Token Attack Exiled Spell',zone='library',ref='prior-token-exile')
        ref,=game.engine.create_token('A',name='prior token',copy_of=model.ref,reason='prior declared token')
        token=next(card for card in game.state.cards.values() if card.ref==ref);token.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game,mana={'C':2,'R':1,'W':1});self.checkpoint(game)
        self.attack(game,[(token,'B')]);self.assertIsNone(self.resolve(game))
        exiled=game.state.cards[top.object_id];self.assertEqual('exile',exiled.zone)
        game.engine.move_card(source.object_id,'hand',reason='Source leaves before later re-entry')
        game.engine.move_card(token.object_id,'exile',reason='Declared token leaves before source re-entry')
        self.prepare(game,mana={'C':2,'R':1,'W':1});self.checkpoint(game)
        self.assertIsNotNone(current_permission(game.state,'A',game.state.cards[top.object_id]))
        self.cast(game,'A',game.state.cards[source.object_id]);self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[source.object_id].zone)
        self.assertIsNotNone(current_permission(game.state,'A',game.state.cards[top.object_id]))
        self.replay(game,load=True)

    def test_token_entering_attacking_does_not_count_as_a_declared_attack(self):
        from quorune.rules.token_attack_play import PERMISSIONS,current_permission
        game=self.session(922703);source=self.add(game.engine,"Neyali, Suns' Vanguard")
        model=self.add(game.engine,'Generic Bound Body');card=self.add(game.engine,'Token Attack Exiled Spell',zone='exile',ref='already-exiled')
        card.annotations[PERMISSIONS]={'A':{'schema_version':1,'player':'A','zone':'exile','allow_land':True,
            'allow_spell':True,'without_mana_cost':False,'duration':'until_used','not_before_turn_sequence':0,
            'linked_play_incarnation':card.logical_object_id,'logical_object_id':card.logical_object_id}}
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.attack(game,[])
        refs=game.engine.create_token('A',name='entered attacking',copy_of=model.ref,tapped=True,attacking='B',reason='enters attacking witness')
        self.assertEqual(1,len(refs));self.assertEqual(0,self.trigger_count(game,source))
        self.assertIsNone(current_permission(game.state,'A',game.state.cards[card.object_id]))
        self.checkpoint(game);self.replay(game,load=True)

class TokenAttackHistoryScopeTests(unittest.TestCase):
    def test_departed_token_fact_survives_source_arrival_and_entering_attacking_is_not_a_declaration(self):
        from quorune.model import GameConfig,TurnHistory,TurnHistoryEvent
        from quorune.rules.token_attack_play import PERMISSIONS,current_permission
        permission={'schema_version':1,'player':'A','zone':'exile','allow_land':True,'allow_spell':True,
            'without_mana_cost':False,'duration':'until_used','not_before_turn_sequence':1,
            'linked_play_incarnation':'card@2','logical_object_id':'card@2'}
        card=SimpleNamespace(annotations={PERMISSIONS:{'A':permission}},logical_object_id='card@2',
            owner='A',zone='exile',face_down=False,is_card_object=True)
        history=TurnHistory(turn_sequence=7,events=[TurnHistoryEvent(kind='creature_attacked',actor='A',
            object_incarnation='ceased-token@1',target='B',target_kind='player',types=('creature',),token=True)])
        state=SimpleNamespace(config=GameConfig(token_attack_history_version=1),turn_sequence=7,turn_history=history)
        self.assertIsNotNone(current_permission(state,'A',card))
        self.assertEqual(True,TurnHistoryEvent.from_dict(history.events[0].to_dict()).token)
        # Entering attacking does not add the canonical creature_attacked occurrence.
        state.turn_history=TurnHistory(turn_sequence=7,events=[])
        self.assertIsNone(current_permission(state,'A',card))
        state.turn_history=history;state.config=GameConfig.from_dict({})
        self.assertIsNone(state.config.token_attack_history_version);self.assertIsNone(current_permission(state,'A',card))

    def test_native_token_fact_rejects_other_players_attacks(self):
        from _quorune_rules_native import native_has_token_attack
        self.assertFalse(native_has_token_attack([(True,False),(False,True)]))
        self.assertTrue(native_has_token_attack([(False,True),(True,True)]))
