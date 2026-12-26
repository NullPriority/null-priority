"""The original legendary graveyard grant locks its resolution-time objects."""
import unittest
from fixture_db_support import (
    assert_original_and_native_mutation_blocks,
    setup_bound_fixture_class,
)
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash

class KethisC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_fixture_class(
            cls,
            ("bound-effect-program-cards.json", "edhrec-c9-originals.json"),
            deck_name="Legendary graveyard",
        )

    def test_c276_pinned_original_and_native_cost_mutation(self):
        assert_original_and_native_mutation_blocks(
            self,
            self.db.lookup("Kethis, the Hidden Hand", fuzzy=False),
            "quorune.rules.legendary_graveyard_turn_play.native_legendary_graveyard_play_text",
            compile_fn=compile_oracle_card,
        )

    def test_c276_two_exiles_grant_only_original_graveyard_incarnations_and_replay(self):
        from quorune.rules.legendary_graveyard_turn_play import permitted
        game=self.session(929276);source=self.add(game.engine,'Kethis, the Hidden Hand')
        paid=[self.add(game.engine,'Generic Bound Commander',zone='graveyard',ref='kethis-cost-'+str(i)) for i in range(2)]
        granted=self.add(game.engine,'Generic Bound Commander',zone='graveyard',ref='kethis-granted')
        nonlegend=self.add(game.engine,'Generic Bound Body',zone='graveyard',ref='kethis-nonlegend')
        removal=self.add(game.engine,'Murder',seat='B',zone='hand');self.assert_closed(game,source);self.assert_closed(game,removal)
        self.prepare(game,mana={'W':1});game.state.players['B'].mana_pool.update({'C':1,'B':2});self.checkpoint(game);self.priority(game,'A')
        ability,=[a for a in game.engine._activated_abilities(source) if a.choices]
        command={'action_id':f'activate:{source.ref}:{ability.ability_id}','cost_cards':[c.ref for c in paid]}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
        for card in paid:self.assertEqual('exile',game.state.cards[card.object_id].zone)
        self.assertTrue(permitted(game.engine,'A',game.state.cards[granted.object_id]));self.assertFalse(permitted(game.engine,'A',game.state.cards[nonlegend.object_id]))
        self.cast(game,'B',removal,[source.ref]);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[source.object_id].zone);self.assertFalse(permitted(game.engine,'A',game.state.cards[source.object_id]))
        game=self.replay(game,load=True);self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==granted.ref and a.get('kind')=='cast')
        self.assertTrue(game.act('pilot:A',{'action_id':action['id'],'from':'graveyard','pay':'auto'}).ok)
        self.assertIsNone(self.resolve(game));self.assertEqual('battlefield',game.state.cards[granted.object_id].zone);self.replay(game,load=True)
