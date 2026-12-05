"""All original target roles survive independently in printed instruction order."""
import tempfile,unittest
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

class EverythingPizzaC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c9-originals.json'],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Mixed targets',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c271_pinned_original_and_native_result_mutation(self):
        record=self.db.lookup('Everything Pizza',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.mixed_target_ordered_results.native_mixed_target_pizza_result',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c271_each_opponent_discards_between_draw_and_damage_with_replay(self):
        game=self.session(929271);source=self.add(game.engine,'Everything Pizza');body=self.add(game.engine,'Generic Bound Body')
        self.assert_closed(game,source);self.prepare(game,mana={'C':2,'W':1,'U':1,'B':1,'R':1,'G':1});self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        command = {'action_id': f'activate:{source.ref}:{ability.ability_id}',
                   'targets': {'target_1': 'B', 'target_2': 'C', 'target_3': body.ref}, 'pay': 'auto'}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        life={p:game.state.players[p].life for p in 'ABCD'};self.assertTrue(game.act('pilot:A',command).ok)
        self.assertEqual('graveyard',game.state.cards[source.object_id].zone)
        for seat in 'BCD':
            self.assertEqual('choice.apnap', self.resolve(game).kind)
            self.assertEqual(life['B']+3,game.state.players['B'].life);self.assertEqual(life['C'],game.state.players['C'].life)
            choice=game.state.cards[game.state.players[seat].zones['hand'][0]].ref
            game=self.replay(game,load=True);self.assertTrue(game.act('pilot:'+seat,{'action_id':'choose','cards':[choice]}).ok)
        self.assertIsNone(self.resolve(game));self.assertEqual(life['C']-3,game.state.players['C'].life)
        self.assertEqual(3,game.state.cards[body.object_id].counters['+1/+1']);self.replay(game,load=True)
    def test_c271_invalid_counter_target_keeps_other_roles_and_replays(self):
        game=self.session(929272);source=self.add(game.engine,'Everything Pizza');body=self.add(game.engine,'Generic Bound Body')
        removal=self.add(game.engine,'Murder',seat='B',zone='hand');self.assert_closed(game,source);self.assert_closed(game,removal)
        self.prepare(game,mana={'C':2,'W':1,'U':1,'B':1,'R':1,'G':1});game.state.players['B'].mana_pool.update({'C':1,'B':2})
        self.checkpoint(game);self.priority(game,'A');ability,=[a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        self.assertTrue(game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}',
            'targets': {'target_1': 'B', 'target_2': 'C', 'target_3': body.ref}, 'pay':'auto'}).ok)
        self.cast(game,'B',removal,[body.ref]);self.resolve_top(game);self.assertEqual('graveyard',game.state.cards[body.object_id].zone)
        life={p:game.state.players[p].life for p in 'BCD'}
        for seat in 'BCD':
            self.assertEqual('choice.apnap', self.resolve(game).kind)
            card=game.state.cards[game.state.players[seat].zones['hand'][0]].ref
            game=self.replay(game,load=True);self.assertTrue(game.act('pilot:'+seat,{'action_id':'choose','cards':[card]}).ok)
        self.assertIsNone(self.resolve(game));self.assertEqual(life['B']+3,game.state.players['B'].life)
        self.assertEqual(life['C']-3,game.state.players['C'].life);self.assertEqual('graveyard',game.state.cards[body.object_id].zone)
        self.replay(game,load=True)
