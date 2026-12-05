"""Hand Plot keeps its exact incarnation, later-turn timing and private choice."""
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

class KellanJoinsUpC10Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/edhrec-c10-originals.json'],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('External Plot',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c293_original_and_native_plot_grammar_mutation(self):
        record=self.db.lookup('Kellan Joins Up',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.optional_hand_plot.native_optional_plot_hand_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c293_actual_plot_is_private_and_not_castable_this_turn(self):
        from quorune.cast_lifecycles import FIXED_ZONE_CAST_DESIGNATION_FIELD,fixed_zone_cast_designation
        game=self.session(930293);source=self.add(game.engine,'Kellan Joins Up',zone='hand')
        spell=self.add(game.engine,'Generic Bound Growth',zone='hand',ref='kellan-private-spell')
        land=self.add(game.engine,'Generic Bound Plains',zone='hand',ref='kellan-ineligible-land')
        body=self.add(game.engine,'Generic Bound Body',ref='kellan-plot-target')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='kellan-other-private')
        self.assert_closed(game,source);self.assert_closed(game,spell);self.prepare(game,mana={'G':1,'W':1,'U':1});self.checkpoint(game)
        self.cast(game,'A',source);self.resolve_top(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
        command={'action_id':'choose','cards':[spell.ref]};old=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertFalse(game.act('pilot:A',{'action_id':'choose','cards':[land.ref]}).ok)
        self.assertEqual(old,authoritative_state_hash(game.state));self.assertNotIn(spell.ref,json.dumps(game.packet('pilot:B',full=True)))
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
        plotted=game.state.cards[spell.object_id];self.assertEqual('exile',plotted.zone);self.assertIn(FIXED_ZONE_CAST_DESIGNATION_FIELD,plotted.annotations)
        self.assertIsNone(fixed_zone_cast_designation(game.state,plotted,actor='A'))
        self.priority(game,'A');self.assertFalse(any(a.get('card')==plotted.ref and a.get('kind')=='cast' for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']))
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        first_turn=game.state.turn_sequence
        for seat in 'BCDA':
            for _ in range(8):
                self.until(game,lambda s:s.state.pending_decision is not None and (
                    s.state.pending_decision.kind=='cleanup.discard' or
                    (s.state.active_player==seat and s.state.turn_sequence>first_turn and s.state.phase=='precombat_main'
                     and s.state.pending_decision.kind=='priority')))
                if game.state.pending_decision.kind!='cleanup.discard':break
                principal,=game.pending_principals();ctx=game.packet(principal,full=True)['decision']['ctx']
                self.assertTrue(game.act(principal,{'action_id':'discard','cards':[row['id'] for row in ctx['hand'][:ctx['count']]]}).ok)
            else:self.fail('The later main phase did not arrive')
        plotted=game.state.cards[spell.object_id];self.assertIsNotNone(fixed_zone_cast_designation(game.state,plotted,actor='A'))
        action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==plotted.ref and a.get('kind')=='cast')
        self.assertTrue(game.act('pilot:A',{'action_id':action['id'],'cost_option':'plot','targets':[body.ref],'pay':'auto'}).ok)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[spell.object_id].zone)
        self.replay(game,load=True)

    def test_c293_each_legendary_creature_entry_places_one_counter_on_current_team(self):
        game=self.session(930294);source=self.add(game.engine,'Kellan Joins Up')
        body=self.add(game.engine,'Generic Bound Body');entrant=self.add(game.engine,'Generic Bound Commander',zone='hand',ref='kellan-legendary-entrant')
        for card in (source,body,entrant):self.assert_closed(game,card)
        self.prepare(game,mana={'W':1});self.checkpoint(game);self.cast(game,'A',entrant)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual(1,game.state.cards[body.object_id].counters['+1/+1']);self.assertEqual(1,game.state.cards[entrant.object_id].counters['+1/+1'])
        self.replay(game,load=True)
