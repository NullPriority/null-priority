"""Each directly attacked player keeps a distinct goad or draw/loss occurrence."""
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


class KarazikarAttackTests(InheritedNativeFixture,unittest.TestCase):
    def test_attack_pair_native_choice_keeps_order_after_a_player_leaves(self):
        from _quorune_rules_native import native_attack_pair_choice

        effect = {
            "op": "attacker_controller_draw_lose_life", "schema_version": 1, "player": "A",
            "attacker": "B", "recipients": ["B", "A"], "stage": "loss",
        }
        self.assertEqual((False, ["B", "A"]), native_attack_pair_choice(effect, "A", "A", ["A", "B", "C"]))
        self.assertEqual((False, ["A"]), native_attack_pair_choice(effect, "A", "A", ["A", "C"]))
        self.assertIsNone(native_attack_pair_choice({**effect, "recipients": ["A", "A"]}, "A", "A", ["A", "B"]))

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        fixture=folder/'karazikar.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'karazikar.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Karazikar',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_and_native_attack_role_mutations(self):
        record=self.db.lookup('Karazikar, the Eye Tyrant',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.karazikar_attacks.native_karazikar_attack_clause',return_value=0):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_attack_player_taps_and_goads_only_that_players_target(self):
        game=self.session(928258);source=self.add(game.engine,'Karazikar, the Eye Tyrant')
        attacker=self.add(game.engine,'Generic Bound Body');attacker.acquired_control_turn_count=-1
        target=self.add(game.engine,'Generic Bound Body',seat='B',ref='karazikar-defender')
        other=self.add(game.engine,'Generic Bound Body',seat='C',ref='karazikar-other')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='karazikar-private')
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game);self.attack(game,[(attacker,'B')])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        group,=game.packet('pilot:A',full=True)['decision']['ctx']['target_schema']['groups']
        self.assertIn(target.ref,group['legal_refs']);self.assertNotIn(other.ref,group['legal_refs'])
        game=self.replay(game,load=True);self.target(game,'A',[target.ref]);self.assertIsNone(self.resolve(game))
        current=game.state.cards[target.object_id];self.assertTrue(current.tapped);self.assertTrue(current.goaded_by)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_opponent_attacking_another_opponent_draws_and_loses_for_original_pair(self):
        from test_temporary_protected_attack_payment import TemporaryProtectedAttackPaymentTests
        game=self.session(928259);source=self.add(game.engine,'Karazikar, the Eye Tyrant')
        attacker=self.add(game.engine,'Generic Bound Body',seat='B');attacker.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
        TemporaryProtectedAttackPaymentTests.advance(self,game,seat='B',kind='combat.attackers')
        life={p:game.state.players[p].life for p in 'ABCD'};hand={p:len(game.state.players[p].zones['hand']) for p in 'ABCD'}
        command={'action_id':'attack','attackers':{attacker.ref:'C'}};before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:B',command).ok);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        for p in 'AB':self.assertEqual(life[p]-1,game.state.players[p].life);self.assertEqual(hand[p]+1,len(game.state.players[p].zones['hand']))
        for p in 'CD':self.assertEqual(life[p],game.state.players[p].life);self.assertEqual(hand[p],len(game.state.players[p].zones['hand']))
        self.replay(game,load=True)
