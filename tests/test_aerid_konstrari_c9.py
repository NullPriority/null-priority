"""Heartwood production and ordered current-artifact-count result."""
import json, unittest
from fixture_db_support import (
    assert_original_and_native_mutation_blocks,
    setup_bound_fixture_class,
)
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash

TEXT=('Flying\nWhen Aerid Konstrari enters or dies, create a Heartwood token. '
      '(It\'s a red and green artifact with "{T}: Add {R} or {G}.")\n'
      '{6}: Create a Heartwood token. Then Aerid Konstrari gets +X/+0 until end of turn, '
      'where X is the number of artifacts you control.')

class AeridKonstrariC9Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_fixture_class(
            cls,
            ("bound-effect-program-cards.json", "edhrec-c9-originals.json"),
            deck_name="Heartwood",
        )

    def test_c273_original_and_mana_token_native_mutation(self):
        assert_original_and_native_mutation_blocks(
            self,
            self.db.lookup("Aerid Konstrari", fuzzy=False),
            "quorune.rules.red_green_mana_token.native_red_green_mana_token_creation",
            compile_fn=compile_oracle_card,
        )

    def test_c273_activation_creates_before_count_and_mana_token_replays(self):
        game=self.session(929273);source=self.add(game.engine,'Aerid Konstrari')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='aerid-private')
        self.assert_closed(game,source);self.prepare(game,mana={'C':6});self.checkpoint(game);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+source.ref+':'))
        command={'action_id':action['id'],'pay':'auto'};before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
        tokens=[c for c in game.state.cards.values() if c.is_token and c.printed_name=='Heartwood' and c.zone=='battlefield']
        self.assertEqual(1,len(tokens));token=tokens[0];data=game.engine._effective_card_data(token)
        self.assertEqual({'R','G'},set(data['colors']));self.assertEqual(6,int(game.engine._effective_card_data(source)['power']))
        self.assertIn('Heartwood',data['type_line'])
        game=self.replay(game,load=True);self.priority(game,'A')
        mana=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+token.ref+':'))
        self.assertTrue(game.act('pilot:A',{'action_id':mana['id'],'mana_output':{'G':1}}).ok)
        self.assertEqual(1,game.state.players['A'].mana_pool['G'])
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)
    def test_c273_entry_and_death_each_create_one_heartwood_token(self):
        game=self.session(929275);source=self.add(game.engine,'Aerid Konstrari',zone='hand')
        removal=self.add(game.engine,'Murder',seat='B',zone='hand')
        self.assert_closed(game,source);self.assert_closed(game,removal);self.prepare(game,mana={'C':1,'R':1,'G':2})
        game.state.players['B'].mana_pool.update({'C':1,'B':2});self.checkpoint(game)
        self.cast(game,'A',source);self.assertIsNone(self.resolve(game))
        tokens=lambda:[c for c in game.state.cards.values() if c.is_token and c.printed_name=='Heartwood' and c.zone=='battlefield']
        self.assertEqual(1,len(tokens()));self.cast(game,'B',removal,[source.ref]);game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[source.object_id].zone)
        self.assertEqual(2,len(tokens()));self.replay(game,load=True)
