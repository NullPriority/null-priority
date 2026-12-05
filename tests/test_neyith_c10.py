"""Pinned Neyith grouping, original target timing and bounded hybrid payment."""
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

class NeyithC10Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();db=Path(cls.temporary.name)/'neyith.sqlite3'
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        zero={**base['cards'][0],'oracle_id':'00000000-0000-4000-8000-000000930288','name':'C288 Zero Power Witness',
            'type_line':'Creature — Human','mana_cost':'{1}','cmc':1,'oracle_text':'','power':'0','toughness':'4',
            'colors':[],'color_identity':[],'keywords':[]}
        extra=Path(cls.temporary.name)/'zero.json';extra.write_text(json.dumps({**base,'cards':[zero],'rulings':[]},ensure_ascii=False),encoding='utf8')
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/edhrec-c10-originals.json',
            ROOT/'tests/fixtures/fixed-creature-power-damage-cards.json',
            ROOT/'tests/fixtures/most-lands-attack-sacrifice-cards.json',extra],db)
        cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Combat grouping',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c288_pinned_original_and_distinct_native_grammar_mutations(self):
        record=self.db.lookup('Neyith of the Dire Hunt',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        self.assertEqual('exact',compile_oracle_card(record,**opts).status)
        for name in ('quorune.compiler.fight_block_group_draw.native_fight_or_block_draw_text',
                     'quorune.compiler.hybrid_combat_payment.native_hybrid_combat_payment_text'):
            with patch(name,return_value=False):self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_c288_payment_targets_before_choice_and_pays_one_hybrid_alternative(self):
        for color in ('R','G'):
            with self.subTest(color=color):
                game=self.session(930288+int(color=='G'));source=self.add(game.engine,'Neyith of the Dire Hunt')
                target=self.add(game.engine,'Generic Bound Body');target.acquired_control_turn_count=-1
                blocker=self.add(game.engine,'Generic Bound Body',seat='B',ref='neyith-required-blocker');self.assert_closed(game,source)
                for index in range(2):
                    self.add(game.engine, 'Generic Bound Plains', ref=f'neyith-generic-source-{index}')
                self.add(game.engine, 'Mountain' if color == 'R' else 'Forest')
                self.prepare(game);self.checkpoint(game)
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
                before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',{'action_id':'choose','targets':[target.ref]}).ok)
                self.assertEqual(before,authoritative_state_hash(game.state))
                self.assertTrue(game.act('pilot:A',{'action_id':'choose','targets':[target.ref]}).ok)
                self.assertEqual('semantic.choice',self.resolve(game).kind)
                options=game.packet('pilot:A',full=True)['decision']['ctx']['options']
                paid,=[row for row in options if row['id']!='decline']
                game=self.replay(game,load=True)
                self.assertTrue(game.act('pilot:A',{'action_id':'choose','choice':paid['id']}).ok)
                self.assertEqual(4,int(game.engine._effective_card_data(game.state.cards[target.object_id])['power']))
                self.assertTrue(any(r.attacker.logical_object_id==target.logical_object_id and r.blocker is None
                                    for r in game.state.combat.blocking_requirements))
                self.attack(game,[(target,'B')])
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.blockers')
                before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',{'action_id':'block','blocks':{}}).ok)
                self.assertEqual(before,authoritative_state_hash(game.state))
                self.assertTrue(game.act('pilot:B',{'action_id':'block','blocks':{blocker.ref:target.ref}}).ok)
                self.replay(game,load=True)

    def test_c288_native_group_counts_each_controller_once_and_rejects_forgery(self):
        from _quorune_rules_native import native_fight_or_block_group_qualifies
        rows=[('A','a@1'),('A','b@1'),('B','c@2')]
        self.assertTrue(native_fight_or_block_group_qualifies('A',rows))
        self.assertTrue(native_fight_or_block_group_qualifies('B',rows))
        self.assertFalse(native_fight_or_block_group_qualifies('C',rows))
        self.assertIsNone(native_fight_or_block_group_qualifies('A',rows+[('A','a@1')]))

    def test_c288_two_blocked_creatures_make_one_draw_and_replay(self):
        game=self.session(930290);source=self.add(game.engine,'Neyith of the Dire Hunt')
        attackers=[self.add(game.engine,'Generic Bound Body',ref='neyith-attacker-'+str(i)) for i in range(2)]
        blockers=[self.add(game.engine,'Generic Bound Body',seat='B',ref='neyith-blocker-'+str(i)) for i in range(2)]
        for card in attackers:card.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game,mana={'C':2,'R':1});self.checkpoint(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','targets':[attackers[0].ref]}).ok)
        self.assertEqual('semantic.choice',self.resolve(game).kind)
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','choice':'decline'}).ok)
        self.attack(game,[(card,'B') for card in attackers])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='combat.blockers')
        blocks={blockers[index].ref:attackers[index].ref for index in range(2)}
        self.assertTrue(game.act('pilot:B',{'action_id':'block','blocks':blocks}).ok)
        self.assertEqual(1,self.trigger_count(game,source));before=len(game.state.players['A'].zones['hand'])
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual(before+1,len(game.state.players['A'].zones['hand']));self.replay(game,load=True)

    def test_c288_zero_damage_fight_still_triggers_once(self):
        game=self.session(930292);source=self.add(game.engine,'Neyith of the Dire Hunt')
        first=self.add(game.engine,'C288 Zero Power Witness',ref='neyith-fighter')
        second=self.add(game.engine,'C288 Zero Power Witness',seat='B',ref='neyith-rival')
        spell=self.add(game.engine,'Fixed Fight',zone='hand');self.assert_closed(game,source);self.assert_closed(game,spell)
        self.prepare(game,mana={'C':1,'G':1});self.checkpoint(game);self.cast(game,'A',spell,[first.ref,second.ref])
        before=len(game.state.players['A'].zones['hand']);self.resolve_top(game)
        self.assertEqual(1,self.trigger_count(game,source));game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual(before+1,len(game.state.players['A'].zones['hand']));self.replay(game,load=True)

    def test_c288_illegal_target_prevents_payment_and_combat_requirement(self):
        game=self.session(930293);source=self.add(game.engine,'Neyith of the Dire Hunt')
        target=self.add(game.engine,'Generic Bound Body');bounce=self.add(game.engine,'Unsummon',seat='B',zone='hand')
        self.add(game.engine,'Island',seat='B');self.assert_closed(game,source);self.assert_closed(game,bounce)
        land = self.add(game.engine, 'Mountain')
        self.prepare(game);self.checkpoint(game)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','targets':[target.ref]}).ok)
        self.cast(game,'B',bounce,[target.ref]);self.resolve_top(game);game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game));self.assertEqual('hand',game.state.cards[target.object_id].zone)
        self.assertFalse(any(r.attacker.object_id==target.object_id for r in game.state.combat.blocking_requirements))
        self.assertFalse(game.state.cards[land.object_id].tapped);self.replay(game,load=True)
