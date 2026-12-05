"""Pinned color-cast and Forest-entry trigger: two independent occurrences."""
from dataclasses import replace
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

class NecklaceGirionC303Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();db=Path(cls.temporary.name)/'necklace.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/activation-target-view-cards.json',
            ROOT/'tests/fixtures/edhrec-c-second-01-originals.json'],db)
        cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Dual trigger',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_c303_pinned_whole_card_and_native_grammar_mutation(self):
        record=self.db.lookup('Necklace of Girion',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        self.assertEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.color_cast_land_counter.native_color_cast_basic_land_entry_counter',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.color_cast_land_counter import CAPABILITY
        from quorune.semantics import SemanticRegistry

        profile = opts["capability_profile"]
        program = compile_best_available_card_program(
            self.db, record, semantic_registry=SemanticRegistry(), capability_registry=self.registry,
            capability_profile=profile,
        )
        ability, = (row for row in program.abilities if CAPABILITY in row.capability_dependencies)
        remaining = tuple(key for key in ability.capability_dependencies if key != CAPABILITY)
        altered = replace(ability, capability_dependencies=remaining,
                          capability_closure=self.registry.closure(remaining, profile=profile).to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=profile)
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{CAPABILITY}", binding["blockers"])

    def test_c303_forest_entry_and_green_cast_are_independent_targeted_events(self):
        game=self.session(931303);source=self.add(game.engine,'Necklace of Girion')
        body=self.add(game.engine,'Generic Bound Body');forest=self.add(game.engine,'Forest',zone='hand')
        green=self.add(game.engine,'Llanowar Elves',zone='hand');self.assert_closed(game,source);self.assert_closed(game,green)
        self.prepare(game,mana={'G':1});self.checkpoint(game);self.priority(game,'A')
        self.assertNotIn(green.ref, str(game.packet('pilot:B', full=True)))
        action={'action_id':'play-land:'+forest.ref};before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',action).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        played = game.act('pilot:A', action)
        self.assertTrue(played.ok, played.summary)
        self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','targets':[body.ref]}).ok)
        game=self.replay(game,load=True);self.assertIsNone(self.resolve(game))
        self.assertEqual(1,game.state.cards[body.object_id].counters['+1/+1'])
        self.cast(game,'A',green);self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        self.assertTrue(game.act('pilot:A',{'action_id':'choose','targets':[body.ref]}).ok)
        self.resolve_top(game);self.assertEqual(2,game.state.cards[body.object_id].counters['+1/+1']);self.replay(game,load=True)

    def test_c303_distinct_principals_and_text_variants_fail_closed(self):
        from _quorune_rules_native import native_color_cast_basic_land_entry_counter as parse
        base='Whenever you cast a green spell and whenever a Forest you control enters, put a +1/+1 counter on target creature you control.'
        self.assertEqual(('green','forest'),parse(base))
        for text in (base.replace('you cast','an opponent casts'),base.replace('target creature you control','any target'),
                     base.replace('a +1/+1 counter','two +1/+1 counters')):self.assertIsNone(parse(text))
