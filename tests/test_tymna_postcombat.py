"""Count current opponents with actual combat damage once for Tymna's life price."""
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


class TymnaPostcombatTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        fixture=folder/'tymna.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'tymna.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Tymna',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_and_native_grammar_fail_closed(self):
        record=self.db.lookup('Tymna the Weaver',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.postcombat_damage_life_draw.native_tymna_postcombat',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_two_opponents_three_creatures_charge_two_and_replay(self):
        for pay in (False,True):
            with self.subTest(pay=pay):
                game=self.session(928257+pay);source=self.add(game.engine,'Tymna the Weaver')
                attackers=[self.add(game.engine,'Generic Bound Body',ref='tymna-attacker-'+str(i)) for i in range(3)]
                for attacker in attackers:attacker.acquired_control_turn_count=-1
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='tymna-private')
                self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
                self.attack(game,[(attackers[0],'B'),(attackers[1],'B'),(attackers[2],'C')])
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.choice')
                life=game.state.players['A'].life;hand=len(game.state.players['A'].zones['hand'])
                command={'action_id':'choose','pay':pay};before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
                game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
                self.assertEqual(life-(2 if pay else 0),game.state.players['A'].life)
                self.assertEqual(hand+(2 if pay else 0),len(game.state.players['A'].zones['hand']))
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def test_native_excludes_noncombat_zero_and_duplicate_recipients(self):
        from _quorune_rules_native import native_distinct_damaged_opponents
        rows=[('B',True,1),('B',True,3),('C',False,10),('D',True,0),('A',True,2),('C',True,1)]
        self.assertEqual(2,native_distinct_damaged_opponents('A',['A','B','C','D'],rows))
