"""Contract token preserves its controller and the attached attacker's occurrence."""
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

class ScrivC9Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        db=folder/'cards.sqlite3';build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/upkeep-target-opponent-hand-life-gain-cards.json',
            ROOT/'tests/fixtures/edhrec-c9-originals.json'],db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Attached Contract',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c268_pinned_source_and_contract_native_mutation(self):
        record=self.db.lookup('Scriv, the Obligator',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.contract_aura_token.native_contract_token_trigger_source',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c268_contract_tracks_opponent_attack_or_controller_loss_with_replay(self):
        for defending,boost in (('C',True),('A',False)):
            with self.subTest(defending=defending):
                game=self.session(929268+boost);source=self.add(game.engine,'Scriv, the Obligator',zone='hand')
                creature=self.add(game.engine,'Generic Bound Body',seat='B',ref='contract-bearer');creature.acquired_control_turn_count=-1
                self.assert_closed(game,source);self.prepare(game,mana={'C':2,'W':1,'B':1});self.checkpoint(game)
                self.cast(game,'A',source);self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
                before=authoritative_state_hash(game.state);wrong={'action_id':'choose','targets':[creature.ref]}
                self.assertFalse(game.act('pilot:B',wrong).ok);self.assertEqual(before,authoritative_state_hash(game.state))
                self.assertTrue(game.act('pilot:A',wrong).ok);self.assertIsNone(self.resolve(game))
                aura,=[c for c in game.state.cards.values() if c.is_token and c.printed_name=='Contract' and c.zone=='battlefield']
                self.assertEqual(creature.object_id,aura.attached_to);self.assertEqual('A',aura.controller)
                self.until(game,lambda s:s.state.active_player=='B' and s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
                command={'action_id':'attack','attackers':{creature.ref:defending}}
                self.assertTrue(game.act('pilot:B',command).ok);self.until(game,lambda s:any(i.source_object_id==aura.object_id for i in s.state.stack))
                life=game.state.players['B'].life;game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
                self.assertEqual(life-(0 if boost else 2),game.state.players['B'].life)
                self.assertEqual(4 if boost else 2,int(game.engine._effective_card_data(game.state.cards[creature.object_id])['power']))
                self.replay(game,load=True)
    def test_c268_removed_attacker_uses_departure_controller_and_replays(self):
        game=self.session(929284);source=self.add(game.engine,'Scriv, the Obligator',zone='hand')
        creature=self.add(game.engine,'Generic Bound Body',seat='B',ref='contract-departing-bearer');creature.acquired_control_turn_count=-1
        removal=self.add(game.engine,'Murder',seat='C',zone='hand')
        for index, name in enumerate(('Swamp', 'Swamp', 'Generic Bound Plains')):
            self.add(game.engine, name, seat='C', ref=f'contract-removal-land-{index}')
        self.assert_closed(game,source);self.assert_closed(game,removal);self.prepare(game,mana={'C':2,'W':1,'B':1})
        self.checkpoint(game);self.cast(game,'A',source)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','targets':[creature.ref]}).ok);self.assertIsNone(self.resolve(game))
        aura,=[c for c in game.state.cards.values() if c.is_token and c.printed_name=='Contract' and c.zone=='battlefield']
        self.until(game,lambda s:s.state.active_player=='B' and s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.attackers')
        self.assertTrue(game.act('pilot:B',{'action_id':'attack','attackers':{creature.ref:'A'}}).ok)
        self.until(game,lambda s:any(i.source_object_id==aura.object_id for i in s.state.stack))
        self.cast(game,'C',removal,[creature.ref]);self.resolve_top(game);life=game.state.players['B'].life
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[creature.object_id].zone)
        self.assertEqual(life-2,game.state.players['B'].life);self.replay(game,load=True)
