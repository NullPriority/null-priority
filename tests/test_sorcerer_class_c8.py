"""Class-level restricted mana and the original cast spell as damage source."""
import json,tempfile,unittest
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


class SorcererClassC8Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,oracle):return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{928246+i:012d}',
            'name':name,'type_line':'Instant','mana_cost':'{1}','cmc':1,'oracle_text':oracle,'power':None,'toughness':None,
            'colors':[],'color_identity':[],'keywords':[]}
        cards.extend((row(1,'Class Cast Witness','Draw a card.'),row(2,'Class Counter Witness','Counter target spell.')))
        fixture=folder/'sorcerer.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'sorcerer.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Sorcerer Class',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_class_and_native_damage_mutation(self):
        record=self.db.lookup('Sorcerer Class',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.sorcerer_class_cast_damage.native_sorcerer_cast_damage',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_restricted_mana_allows_spell_and_class_level_but_not_creatures_or_other_abilities(self):
        from quorune.rules.class_level_restricted_mana import RESTRICTION,CONTEXT
        from quorune.mana_restrictions import mana_restriction_allows,spell_mana_spend_context
        self.assertTrue(mana_restriction_allows(RESTRICTION,CONTEXT))
        self.assertTrue(mana_restriction_allows(RESTRICTION,spell_mana_spend_context('Instant')))
        self.assertTrue(mana_restriction_allows(RESTRICTION,spell_mana_spend_context('Sorcery')))
        self.assertFalse(mana_restriction_allows(RESTRICTION,spell_mana_spend_context('Creature — Human')))
        self.assertFalse(mana_restriction_allows(RESTRICTION,'ability'))

    def test_level_two_creatures_pay_genuine_class_level_with_replay(self):
        game=self.session(928246);source=self.add(game.engine,'Sorcerer Class');source.class_level=2
        elves=[self.add(game.engine,'Generic Bound Body',ref='class-mana-'+str(i)) for i in range(2)]
        for elf in elves:elf.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game,mana={'C':3});self.checkpoint(game)
        for card,color in zip(elves,('U','R')):
            self.priority(game,'A');action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                if a['id'].startswith('activate:'+card.ref+':') and a.get('mana_ability'))
            result=game.act('pilot:A',{'action_id':action['id'],'mana_output':{color:1}});self.assertTrue(result.ok,result.summary)
        self.priority(game,'A');ability,=[a for a in game.engine._activated_abilities(game.state.cards[source.object_id]) if a.effect_text=='Level 3']
        game=self.replay(game,load=True);result=game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}','pay':'auto'})
        self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(game));self.assertEqual(3,game.state.cards[source.object_id].class_level)
        self.replay(game,load=True)

    def test_level_three_uses_original_spell_lki_if_it_is_countered_before_trigger(self):
        game=self.session(928247);source=self.add(game.engine,'Sorcerer Class');source.class_level=3
        spell=self.add(game.engine,'Class Cast Witness',zone='hand');counter=self.add(game.engine,'Class Counter Witness',seat='B',zone='hand')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='sorcerer-private')
        for card in (source,spell,counter):self.assert_closed(game,card)
        self.prepare(game,mana={'C':1});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
        life={p:game.state.players[p].life for p in 'BCD'};self.cast(game,'A',spell)
        original=next(item.ref for item in game.state.stack if item.card_object_id==spell.object_id)
        self.cast(game,'B',counter,[original]);self.resolve_top(game);game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[spell.object_id].zone)
        for p in 'BCD':self.assertEqual(life[p]-1,game.state.players[p].life)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_entering_draws_two_before_discarding_two_and_replays(self):
        game=self.session(928249);source=self.add(game.engine,'Sorcerer Class',zone='hand')
        first=self.add(game.engine,'Generic Bound Body',zone='hand',ref='class-discard-one')
        second=self.add(game.engine,'Generic Bound Body',zone='hand',ref='class-discard-two')
        self.assert_closed(game,source);self.prepare(game,mana={'U':1,'R':1});self.checkpoint(game)
        hand=len(game.state.players['A'].zones['hand']);self.cast(game,'A',source)
        decision=self.resolve(game);self.assertIsNotNone(decision);self.assertEqual('choice.apnap',decision.kind)
        self.assertEqual(hand-1+2,len(game.state.players['A'].zones['hand']))
        command={'action_id':'choose','cards':[first.ref,second.ref]};before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[first.object_id].zone);self.assertEqual('graveyard',game.state.cards[second.object_id].zone)
        self.assertEqual(hand-1,len(game.state.players['A'].zones['hand']));self.replay(game,load=True)
