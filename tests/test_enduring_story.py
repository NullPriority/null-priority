"""Persistent story threshold and independently repeated Dwarf trigger witnesses."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT = ('Storied (If you control three or more artifacts, legendaries, and/or Sagas, you have an enduring story for the rest of the game.)\n'
        'Whenever Bifur enters or attacks, put a +1/+1 counter on target creature.\n'
        'As long as you have an enduring story, if a triggered ability of a Dwarf you control triggers, that ability triggers an additional time.')

class EnduringStoryTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory(); folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[row for row in base['cards'] if row['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{920500+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,
                'power':power,'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Bifur, Melodic Rider','Legendary Creature — Dwarf Bard','{4}{R/W}{R/W}',6,TEXT,'4','5')
        source.update(oracle_id='b8d563e4-e2bc-4e8b-8841-6655beff9138',colors=['R','W'],color_identity=['R','W'],keywords=['Storied'])
        cards.extend((source,row(1,'Story Relic','Legendary Artifact','{1}',1),row(2,'Story Other Relic','Artifact','{1}',1),
            row(3,'Story Source Removal','Instant','{B}',1,'Destroy target creature.')))
        fixture=folder/'enduring-story.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'enduring-story.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Enduring story',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_two_holders(self):
        from quorune.rules.enduring_story import has_story, synchronize_enduring_story
        game = self.session(920503)
        for seat in "AB":
            for i, name in enumerate(("Story Relic", "Story Other Relic", "Bifur, Melodic Rider")):
                self.add(game.engine, name, seat=seat, ref=f"probe-{seat}-{i}")
        for seat in "CD":
            for i in range(3):
                self.add(game.engine, "Story Other Relic", seat=seat, ref=f"probe-{seat}-{i}")
        phased = self.add(game.engine, "Bifur, Melodic Rider", seat="D", ref="phased-story")
        phased.phased_out = True
        self.prepare(game)
        game.engine._stabilize()
        for seat in "AB":
            self.assertTrue(has_story(game.state.players[seat]))
        for seat in "CD":
            self.assertFalse(has_story(game.state.players[seat]))
        self.assertFalse(synchronize_enduring_story(game.engine))
        self.assertCountEqual(["A", "B"], [event.actor for event in game.state.events
                                           if event.code == "player.enduring_story"])

    def test_native_threshold_counts_each_permanent_once(self):
        from _quorune_rules_native import native_enduring_story_threshold
        self.assertFalse(native_enduring_story_threshold([(True,True,True),(False,False,True)]))
        self.assertTrue(native_enduring_story_threshold([(True,True,True),(False,False,True),(False,True,False)]))
        self.assertFalse(native_enduring_story_threshold([]))

    def test_original_source_has_both_independent_components(self):
        record=self.db.lookup('Bifur, Melodic Rider',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        result=compile_oracle_card(record,**options);self.assertEqual('exact',result.status,result.material_residuals)
        with patch('quorune.rules.enduring_story.native_enduring_story_dwarf_multiplier',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**options).status)

    def test_three_qualifying_permanents_without_storied_do_not_acquire_designation(self):
        from quorune.rules.enduring_story import STORIED_HANDLER, has_story, synchronize_enduring_story
        game=self.session(920502)
        for index in range(3):
            self.add(game.engine,'Story Other Relic',ref=f'no-story-relic-{index}')
        self.prepare(game);self.checkpoint(game)
        self.assertFalse(has_story(game.state.players['A']))
        self.assertEqual((), game.engine.semantics.programs_for_handler(STORIED_HANDLER))
        with patch.object(game.engine, '_effective_card_data') as read:
            self.assertFalse(synchronize_enduring_story(game.engine))
            read.assert_not_called()
        self.priority(game,'A')
        self.assertFalse(has_story(game.state.players['A']))
        self.replay(game,load=True)

    def test_independent_runtime_components_reject_changed_descriptor_and_zone(self):
        from types import SimpleNamespace
        from quorune.rules.enduring_story import STORIED_CAPABILITY, story_descriptor, runtime_dependencies
        program=SimpleNamespace(event='characteristics.evaluate',active_zone='battlefield',handlers=(story_descriptor(),),
            effects=(),target_schema=None,cost_schema=None,capability_dependencies=(STORIED_CAPABILITY,),provenance={})
        self.assertIn(STORIED_CAPABILITY,runtime_dependencies(program))
        with self.assertRaises(ValueError):
            runtime_dependencies(SimpleNamespace(**{**vars(program),'active_zone':'graveyard'}))
        with self.assertRaises(ValueError):
            runtime_dependencies(SimpleNamespace(**{**vars(program),'handlers':({**story_descriptor(),'schema_version':True},)}))
    def test_third_qualifying_source_acquires_story_before_its_two_entry_triggers(self):
        from quorune.rules.enduring_story import STORIED_HANDLER, has_story
        game=self.session(920501)
        first=self.add(game.engine,'Story Relic'); second=self.add(game.engine,'Story Other Relic')
        self.assertEqual((), game.engine.semantics.programs_for_handler(STORIED_HANDLER))
        source=self.add(game.engine,'Bifur, Melodic Rider',zone='hand')
        indexed = game.engine.semantics.programs_for_handler(STORIED_HANDLER)
        self.assertEqual([source.oracle_id], [program.oracle_id for program in indexed])
        target_a=self.add(game.engine,'Generic Bound Body',ref='story-first-target')
        target_b=self.add(game.engine,'Generic Bound Body',seat='B',ref='story-second-target')
        removal=self.add(game.engine,'Story Source Removal',seat='B',zone='hand')
        for card in (source,first,second,removal):self.assert_closed(game,card)
        self.prepare(game,mana={'C':4,'W':2});game.state.players['B'].mana_pool['B']=1
        self.assertFalse(has_story(game.state.players['A']));self.checkpoint(game)
        self.cast(game,'A',source)
        decision=self.resolve(game)
        if decision is not None and decision.kind=='trigger.order':
            rows=game.packet('pilot:A',full=True)['decision']['ctx']['triggers']
            ordered=game.act('pilot:A',{'action_id':'order','triggers':[row['id'] for row in rows]})
            self.assertTrue(ordered.ok,ordered.summary)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.assertTrue(has_story(game.state.players['A']))
        self.target(game,'A',[target_a.ref])
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.target(game,'A',[target_b.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1,game.state.cards[target_a.object_id].counters.get('+1/+1'))
        self.assertEqual(1,game.state.cards[target_b.object_id].counters.get('+1/+1'))
        self.cast(game,'B',removal,[source.ref]);self.assertIsNone(self.resolve(game))
        self.assertTrue(has_story(game.state.players['A']))
        self.replay(game,load=True)
