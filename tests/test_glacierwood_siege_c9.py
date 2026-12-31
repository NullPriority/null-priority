"""Faction entry independently gates targeted mill and normal graveyard land play."""
import json,unittest
from fixture_db_support import (
    assert_original_and_native_mutation_blocks,
    setup_bound_fixture_class,
)
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash

class GlacierwoodSiegeC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_fixture_class(
            cls,
            ("bound-effect-program-cards.json", "edhrec-c9-originals.json"),
            deck_name="Faction land and mill",
        )

    def enter(self,game,source,choice):
        self.cast(game,'A',source);pending=self.resolve(game);self.assertEqual('replacement.order',pending.kind)
        offered={row['id'].rsplit(':',1)[-1]:row['id'] for row in game.packet('pilot:A',full=True)['decision']['ctx']['options']}
        self.assertEqual({'Temur','Sultai'},set(offered));command={'action_id':'choose','choices':{'replacement':offered[choice]}}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok)
        self.assertEqual(choice,game.state.cards[source.object_id].annotations['chosen_temur_sultai_faction']);return game

    def test_c279_pinned_source_and_native_family_mutation(self):
        assert_original_and_native_mutation_blocks(
            self,
            self.db.lookup("Glacierwood Siege", fuzzy=False),
            "quorune.compiler.temur_sultai_faction.native_temur_sultai_faction_family",
            compile_fn=compile_oracle_card,
        )

    def test_c279_sultai_allows_own_land_play_and_missing_choice_does_not(self):
        game=self.session(929279);source=self.add(game.engine,'Glacierwood Siege',zone='hand');land=self.add(game.engine,'Generic Bound Plains',zone='graveyard',ref='siege-land')
        self.assert_closed(game,source);self.prepare(game,mana={'C':1,'G':1,'U':1});self.checkpoint(game)
        game=self.enter(game,source,'Sultai');self.priority(game,'A')
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('kind')=='play_land' and a.get('card')==land.ref)
        self.assertTrue(game.act('pilot:A',{'action_id':action['id']}).ok);self.assertEqual('battlefield',game.state.cards[land.object_id].zone);self.replay(game,load=True)

    def test_c279_temur_mills_target_player_and_does_not_allow_land_play(self):
        game=self.session(929281);source=self.add(game.engine,'Glacierwood Siege',zone='hand');spell=self.add(game.engine,'Generic Bound Growth',zone='hand')
        body=self.add(game.engine,'Generic Bound Body');land=self.add(game.engine,'Generic Bound Plains',zone='graveyard',ref='temur-unavailable-land')
        self.assert_closed(game,source);self.assert_closed(game,spell);self.prepare(game,mana={'C':1,'G':2,'U':1});self.checkpoint(game)
        game=self.enter(game,source,'Temur');self.priority(game,'A')
        self.assertFalse(any(a.get('kind')=='play_land' and a.get('card')==land.ref for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']))
        before=len(game.state.players['B'].zones['graveyard']);self.cast(game,'A',spell,[body.ref])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','targets':['B']}).ok)
        game=self.replay(game,load=True);self.resolve_top(game)
        self.assertEqual(before+4,len(game.state.players['B'].zones['graveyard']));self.assertIsNone(self.resolve(game));self.replay(game,load=True)
    def test_c279_unchosen_source_grants_neither_faction_branch(self):
        game=self.session(929283);source=self.add(game.engine,'Glacierwood Siege')
        land=self.add(game.engine,'Generic Bound Plains',zone='graveyard',ref='unchosen-siege-land')
        spell=self.add(game.engine,'Generic Bound Growth',zone='hand');body=self.add(game.engine,'Generic Bound Body')
        self.assert_closed(game,source);self.assert_closed(game,spell);self.prepare(game,mana={'G':1});self.checkpoint(game);self.priority(game,'A')
        self.assertNotIn('chosen_temur_sultai_faction',game.state.cards[source.object_id].annotations)
        self.assertFalse(any(a.get('kind')=='play_land' and a.get('card')==land.ref for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']))
        self.cast(game,'A',spell,[body.ref]);self.assertIsNone(self.resolve(game))
        self.assertFalse(any(item.source_object_id==source.object_id for item in game.state.stack));self.replay(game,load=True)
