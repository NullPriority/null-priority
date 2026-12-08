"""Delegated blocking chooser and independent defender payment."""
import json
import tempfile
import unittest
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

TEXT=('Whenever a creature you control attacks, defending player loses 1 life and you gain 1 life.\n'
      '{3}{R/W}{R/W}: Creatures your opponents control block this turn if able, and you choose how those creatures block.')

class OpponentBlockControlTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{921900+i:012d}',
                'name':name,'type_line':kind,'mana_cost':'{1}','cmc':1,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Brutal Hordechief','Creature — Orc Warrior',TEXT,'3','3')
        source.update(oracle_id='e70cac5e-674e-4df7-94c7-77f8801e3941',mana_cost='{3}{B}',cmc=4,colors=['B'],color_identity=['B','R','W'])
        cards.extend((source,row(1,'Block Cost Rule','Enchantment',"Creatures can't block unless their controller pays {1} for each of those creatures.")))
        pool = json.loads((ROOT / "tests/fixtures/shared-card-records.json").read_bytes())["cards"]
        cards.append(pool["Rest in Peace"])
        cards.append(row(2, "Block Payment Relic", "Artifact", "{T}, Sacrifice this artifact: Add {C}."))
        fixture=folder/'block-control.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'block-control.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Delegated blockers',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_hybrid_activation_and_native_grammar(self):
        source=self.db.lookup('Brutal Hordechief',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.opponent_block_control.native_opponent_block_control',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**opts).status)

    def scene(self,seed,*,taxed,replacement_payment=False):
        game=self.session(seed);source=self.add(game.engine,'Brutal Hordechief')
        attacker=self.add(game.engine,'Generic Bound Body');attacker.acquired_control_turn_count=-1
        blocker=self.add(game.engine,'Generic Bound Body',seat='B',ref='delegated-blocker')
        self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='block-private')
        if taxed:
            self.add(game.engine, 'Block Cost Rule')
            if replacement_payment:
                relic = self.add(game.engine, "Block Payment Relic", seat="B", ref="block-payment-relic")
                first = self.add(game.engine, "Rest in Peace", ref="block-payment-first-rest")
                second = self.add(game.engine, "Rest in Peace", seat="D", ref="block-payment-rest")
                for piece in (relic, first, second):
                    self.assert_closed(game, piece)
            else:
                self.add(game.engine, 'Generic Bound Plains', seat='B', ref='block-cost-mana')
        self.assert_closed(game,source);self.prepare(game,mana={'C':3,'R':2})
        self.checkpoint(game);self.priority(game,'A')
        action=next(row for row in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    if row['id'].startswith('activate:'+source.ref+':'))
        result=game.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game));self.attack(game,[(attacker,'B')]);self.assertIsNone(self.resolve(game))
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.blockers')
        return game,source,attacker,blocker

    def test_delegated_no_cost_block_uses_chooser_and_preserves_ordinary_combat(self):
        game,source,attacker,blocker=self.scene(921901,taxed=False)
        self.assertEqual(['A'],game.state.pending_decision.actors)
        command={'action_id':'block','blocks':{blocker.ref:attacker.ref}}
        before=authoritative_state_hash(game.state);self.assertFalse(game.act('pilot:B',command).ok)
        self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
        result=game.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertIn(blocker.object_id,game.state.combat.blockers[attacker.object_id])
        self.assertNotEqual('combat.block_payment',game.state.pending_decision.kind)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn('block-private',json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_defender_can_decline_affordable_block_payment_and_choose_again(self):
        game,source,attacker,blocker=self.scene(921902,taxed=True)
        selected=game.act('pilot:A',{'action_id':'block','blocks':{blocker.ref:attacker.ref}})
        self.assertTrue(selected.ok,selected.summary);decision=game.state.pending_decision
        self.assertEqual(('combat.block_payment',['B']),(decision.kind,decision.actors))
        self.assertTrue(game.packet('pilot:B',full=True)['decision']['ctx']['payable'])
        game=self.replay(game,load=True);before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A',{'action_id':'choose','pay':True}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        result=game.act('pilot:B',{'action_id':'choose','pay':False});self.assertTrue(result.ok,result.summary)
        self.assertEqual(('combat.blockers',['A']),(game.state.pending_decision.kind,game.state.pending_decision.actors))
        result=game.act('pilot:A',{'action_id':'block','blocks':{}});self.assertTrue(result.ok,result.summary)
        self.assertNotIn(attacker.object_id,game.state.combat.blockers);self.replay(game,load=True)

    def test_defender_can_pay_the_selected_block_after_replay(self):
        game,source,attacker,blocker=self.scene(921903,taxed=True)
        result=game.act('pilot:A',{'action_id':'block','blocks':{blocker.ref:attacker.ref}})
        self.assertTrue(result.ok,result.summary);self.assertEqual('combat.block_payment',game.state.pending_decision.kind)
        game=self.replay(game,load=True)
        result=game.act('pilot:B',{'action_id':'choose','pay':True});self.assertTrue(result.ok,result.summary)
        self.assertIn(blocker.object_id,game.state.combat.blockers[attacker.object_id])
        self.assertEqual(0,game.state.players['B'].mana_pool.get('C',0));self.replay(game,load=True)

    def test_defender_mana_replacement_resumes_the_pinned_block_assignment(self):
        game, _, attacker, blocker = self.scene(921904, taxed=True, replacement_payment=True)
        relic = next(card for card in game.state.cards.values() if card.ref == "block-payment-relic")
        opened = game.act("pilot:A", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
        self.assertTrue(opened.ok, opened.summary)
        self.assertEqual(("combat.block_payment", ["B"]),
                         (game.state.pending_decision.kind, game.state.pending_decision.actors))
        accepted = game.act("pilot:B", {"action_id": "choose", "pay": True})
        self.assertTrue(accepted.ok, accepted.summary)
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual("battlefield", game.state.cards[relic.object_id].zone)
        self.assertNotIn(attacker.object_id, game.state.combat.blockers)

        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        selected, = (row for row in options if "block-payment-rest" in row["id"])
        response = {"action_id": "choose", "replacement": selected["id"]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", response).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        committed = game.act("pilot:B", response)
        self.assertTrue(committed.ok, committed.summary)
        self.assertEqual("exile", game.state.cards[relic.object_id].zone)
        self.assertIn(blocker.object_id, game.state.combat.blockers[attacker.object_id])
        self.replay(game, load=True)


class OpponentBlockControlScopeTests(unittest.TestCase):
    def test_native_exact_clause_and_latest_live_controller(self):
        from _quorune_rules_native import native_opponent_block_control as parse,native_latest_block_controller as latest
        self.assertTrue(parse('Creatures your opponents control block this turn if able, and you choose how those creatures block.'))
        self.assertFalse(parse('Creatures your opponents control block this turn if able.'))
        self.assertEqual(2,latest([(2,True),(9,False),(4,True)]));self.assertIsNone(latest([(2,False)]))
