"""Yojimbo's original chapter targets, tax and opponent count."""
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

TEXT=("(As this Saga enters and after your draw step, add a lore counter. Sacrifice after IV.)\n"
      "I — Exile target artifact, enchantment, or tapped creature an opponent controls.\n"
      "II, III — Until your next turn, creatures can't attack you unless their controller pays {2} for each of those creatures.\n"
      "IV — Create X Treasure tokens, where X is the number of opponents who control a creature with power 4 or greater.\nVigilance")

class YojimboChapterTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,power=None,toughness=None):
            return {**base['cards'][0], 'oracle_id':f'00000000-0000-4000-8000-{925230+i:012d}',
                'name':name,'type_line':kind,'mana_cost':'{1}','cmc':1,'oracle_text':'','power':power,'toughness':toughness,
                'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Summon: Yojimbo','Enchantment Creature — Saga Samurai','5','5')
        source.update(oracle_id='ff70d743-280e-476f-a3b8-92026419419d',mana_cost='{3}{W}',cmc=4,
            oracle_text=TEXT,layout='saga',colors=['W'],color_identity=['W'],keywords=['Vigilance','Treasure'])
        cards.extend((source,row(1,'Qualifying Artifact','Artifact'),row(2,'Qualifying Giant','Creature — Giant','5','5')))
        fixture=folder/'yojimbo.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        db=folder/'yojimbo.sqlite3';build_fixture_database([fixture,ROOT/'tests/fixtures/reflexive-payment-cards.json'],db)
        cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Yojimbo Saga',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_chapters_and_native_scope_mutations(self):
        record=self.db.lookup('Summon: Yojimbo',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.yojimbo_target.native_yojimbo_exile_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.opponent_power_treasure.native_opponent_power_treasure_text',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_first_chapter_filters_opponent_and_tapped_branch_with_replay(self):
        game=self.session(925230);source=self.add(game.engine,'Summon: Yojimbo',zone='hand')
        artifact=self.add(game.engine,'Qualifying Artifact',seat='B')
        creature=self.add(game.engine,'Generic Bound Body',seat='C');creature.tapped=True
        untapped=self.add(game.engine,'Generic Bound Body',seat='D',ref='yojimbo-untapped')
        own=self.add(game.engine,'Qualifying Artifact',ref='yojimbo-own-artifact')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='yojimbo-hidden')
        self.assert_closed(game,source);self.prepare(game,mana={'C':4,'W':1});self.checkpoint(game)
        self.cast(game,'A',source);self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        group,=game.packet('pilot:A',full=True)['decision']['ctx']['target_schema']['groups']
        self.assertIn(artifact.ref,group['legal_refs']);self.assertIn(creature.ref,group['legal_refs'])
        self.assertNotIn(untapped.ref,group['legal_refs']);self.assertNotIn(own.ref,group['legal_refs'])
        before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',{'action_id':'choose','targets':[artifact.ref]}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        game=self.replay(game,load=True);self.target(game,'A',[artifact.ref]);self.assertIsNone(self.resolve(game))
        self.assertEqual('exile',game.state.cards[artifact.object_id].zone)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_distinct_opponents_are_counted_at_resolution(self):
        from _quorune_rules_native import native_opponent_power_treasure_count,native_opponent_artifact_enchantment_or_tapped_creature
        self.assertEqual(2,native_opponent_power_treasure_count('A',['A','B','C','D'],[('A',9),('B',4),('B',8),('C',3),('D',5)]))
        self.assertFalse(native_opponent_artifact_enchantment_or_tapped_creature(['creature'],False))
        self.assertTrue(native_opponent_artifact_enchantment_or_tapped_creature(['creature'],True))
        self.assertTrue(native_opponent_artifact_enchantment_or_tapped_creature(['artifact','creature'],False))

    def test_fourth_chapter_counts_opponents_not_creatures(self):
        game=self.session(925234);source=self.add(game.engine,'Summon: Yojimbo');source.counters['lore']=3
        self.add(game.engine,'Qualifying Giant',seat='B');self.add(game.engine,'Qualifying Giant',seat='B',ref='second-b-giant')
        self.add(game.engine,'Qualifying Giant',seat='C',ref='c-qualifying-giant')
        self.add(game.engine,'Generic Bound Body',seat='D')
        lore=self.add(game.engine,'Generic Reflexive Lore',zone='hand');self.assert_closed(game,source)
        self.prepare(game,mana={'C':3});self.checkpoint(game);self.cast(game,'A',lore,[source.ref])
        self.resolve_top(game);game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        treasures=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A'
                   and 'treasure' in game.engine._effective_card_data(c)['type_line'].casefold()]
        self.assertEqual(2,len(treasures));self.replay(game,load=True)

    def test_chapter_tax_protects_player_but_not_planeswalker(self):
        from test_temporary_protected_attack_payment import TemporaryProtectedAttackPaymentTests
        game=self.session(925235);source=self.add(game.engine,'Summon: Yojimbo');source.counters['lore']=1
        attacker=self.add(game.engine,'Generic Bound Body',seat='B');attacker.acquired_control_turn_count=-1
        walker,=game.engine.create_token('A',name='Protected Witness',characteristics={'type_line':'Token Planeswalker — Test','loyalty':'4'})
        lore=self.add(game.engine,'Generic Reflexive Lore',zone='hand');self.assert_closed(game,source)
        self.prepare(game,mana={'C':3});self.checkpoint(game);self.cast(game,'A',lore,[source.ref]);self.assertIsNone(self.resolve(game))
        game=self.replay(game,load=True);TemporaryProtectedAttackPaymentTests.advance(self,game,seat='B',kind='combat.attackers')
        costs=game.packet('pilot:B',full=True)['decision']['ctx']['declaration_costs']
        self.assertTrue(any(row['variable']==attacker.ref and row['option']=='A' and row['mana']=={'GENERIC':2} for row in costs))
        self.assertFalse(any(row['option']==walker for row in costs));self.replay(game,load=True)
