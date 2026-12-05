"""A planeswalker loyalty result pins the target player's ordered choices."""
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

TEXT=('+3: Destroy target noncreature permanent.\n−2: Gain control of target creature.\n'
      '−9: Nicol Bolas deals 7 damage to target player or planeswalker. That player or that planeswalker\'s controller '
      'discards seven cards, then sacrifices seven permanents of their choice.')

class NicolBolasPlaneswalkerC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c9-originals.json'],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Loyalty',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c263_original_and_native_result_mutation(self):
        record=self.db.lookup('Nicol Bolas, Planeswalker',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.damage_discard_sacrifice.native_damage_discard_sacrifice_source',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c263_player_takes_damage_then_chooses_discard_and_sacrifice_with_replay(self):
        game=self.session(929263);source=self.add(game.engine,'Nicol Bolas, Planeswalker');source.counters['loyalty']=9
        permanent=self.add(game.engine,'Generic Bound Body',seat='B',ref='bolas-sacrifice')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='bolas-private')
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.loyalty_delta==-9]
        command={'action_id':f'activate:{source.ref}:{ability.ability_id}','targets':['B']}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:C',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        life=game.state.players['B'].life;self.assertTrue(game.act('pilot:A',command).ok)
        self.assertEqual('choice.apnap', self.resolve(game).kind)
        self.assertEqual(life-7,game.state.players['B'].life)
        hand=[game.state.cards[i].ref for i in game.state.players['B'].zones['hand']][:7]
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:B',{'action_id':'choose','cards':hand}).ok)
        self.assertEqual('choice.apnap', self.resolve(game).kind)
        self.assertTrue(game.act('pilot:B',{'action_id':'choose','cards':[permanent.ref]}).ok)
        self.assertEqual('graveyard',game.state.cards[permanent.object_id].zone)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)
    def test_c263_planeswalker_controller_discards_and_sacrifices_not_targeting_player(self):
        game=self.session(929264);source=self.add(game.engine,'Nicol Bolas, Planeswalker');source.counters['loyalty']=9
        walker=self.add(game.engine,'Nicol Bolas, Planeswalker',seat='B',ref='bolas-target-walker');walker.counters['loyalty']=10
        victim=self.add(game.engine,'Generic Bound Body',seat='B',ref='bolas-controller-victim')
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.loyalty_delta==-9]
        life=game.state.players['B'].life
        command={'action_id':f'activate:{source.ref}:{ability.ability_id}','targets':[walker.ref]}
        self.assertTrue(game.act('pilot:A',command).ok)
        self.assertEqual('choice.apnap', self.resolve(game).kind)
        self.assertEqual(life,game.state.players['B'].life);self.assertEqual(3,game.state.cards[walker.object_id].counters['loyalty'])
        hand=[game.state.cards[i].ref for i in game.state.players['B'].zones['hand']][:7]
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:B',{'action_id':'choose','cards':hand}).ok)
        self.assertEqual('choice.apnap', self.resolve(game).kind)
        self.assertTrue(game.act('pilot:B',{'action_id':'choose','cards':[walker.ref,victim.ref]}).ok)
        self.assertEqual('graveyard',game.state.cards[walker.object_id].zone)
        self.assertEqual('graveyard',game.state.cards[victim.object_id].zone);self.replay(game,load=True)
