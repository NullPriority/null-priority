"""Per-opponent total mana-value exile and turn-only free-cast witnesses."""
import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT=('Each opponent exiles cards from the top of their library until they have exiled cards with total mana value '
      '5 or greater this way. Until end of turn, you may cast cards exiled this way without paying their mana costs.')

class OpponentTotalManaFreeCastTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[row for row in base['cards'] if row['name'] in {'Generic Bound Commander','Generic Bound Plains'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{921500+i:012d}','name':name,
                'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,'toughness':toughness,
                'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Dream Harvest','Sorcery','{5}{U/B}{U/B}',7,TEXT)
        source.update(oracle_id='70b9497f-0dd6-4b66-9675-57c7041fe3c0',colors=['B','U'],color_identity=['B','U'])
        cards.extend((source,row(1,'Scan Two','Creature — Bear','{2}',2,power='2',toughness='2'),
            row(2,'Scan Three','Creature — Bear','{3}',3,power='3',toughness='3'),
            row(3,'Scan Five','Creature — Bear','{5}',5,power='5',toughness='5'),
            row(4,'Scan Six','Creature — Bear','{6}',6,power='6',toughness='6')))
        fixture=folder/'opponent-total-mana.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'opponent-total-mana.sqlite3'
        build_fixture_database([fixture, ROOT/'tests/fixtures/tashas-hideous-laughter-cards.json'], database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Separate opponent scans',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def _top(self,game,seat,name,ref):
        return self.add(game.engine,name,seat=seat,zone='library',ref=ref)

    def test_original_exact_and_native_scan_mutation(self):
        source=self.db.lookup('Dream Harvest',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**options);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.rules.opponent_total_free_cast.native_opponent_total_free_cast_body',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)
        self.assertNotEqual('exact',compile_oracle_card(replace(source,oracle_text=TEXT.replace('5 or greater','4 or greater')),**options).status)

    def test_tasha_locks_twenty_per_opponent_and_requires_its_native_exile_only_clause(self):
        from quorune.rules.opponent_total_free_cast import EXILE_CAPABILITY, EXILE_SCOPE, instruction

        source = self.db.lookup("Tasha's Hideous Laughter", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(EXILE_CAPABILITY, node.capability_dependencies)
        self.assertEqual((instruction(scope=EXILE_SCOPE),), tuple(node.effects))
        self.assertNotEqual("exact", compile_oracle_card(replace(source, oracle_text=source.oracle_text.replace("20", "19")), **options).status)
        with patch("quorune.rules.opponent_total_free_cast.native_opponent_total_exile_only_body", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(source, **options).status)

    def test_tasha_exiles_each_opponents_prefix_until_twenty_or_exhaustion_without_cast_permission(self):
        game = self.session(921509)
        source = self.add(game.engine, "Tasha's Hideous Laughter", zone="hand")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        for seat in "BCD":
            for oid in tuple(game.state.players[seat].zones["library"]):
                game.engine.move_card(oid, "outside", log=False)
        untouched = [self._top(game, seat, "Scan Six", f"tasha-kept-{seat}") for seat in "BD"]
        prefixes = {
            "B": ("Generic Bound Plains", "Scan Six", "Scan Six", "Scan Six", "Scan Two"),
            "C": ("Scan Two", "Scan Three"),
            "D": ("Scan Six", "Scan Six", "Scan Six", "Scan Five"),
        }
        expected = [self._top(game, seat, card, f"tasha-top-{seat}-{index}")
                    for seat, prefix in prefixes.items() for index, card in reversed(tuple(enumerate(prefix)))]
        for card in (*untouched, *expected):
            card.known_to = []
            card.revealed_to = []
        actor_library = tuple(game.state.players["A"].zones["library"])
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "U": 2})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(actor_library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual([], game.state.players["C"].zones["library"])
        for card in untouched:
            self.assertEqual([card.object_id], game.state.players[card.owner].zones["library"])
        for card in expected:
            current = game.state.cards[card.object_id]
            self.assertEqual(("exile", card.owner, False), (current.zone, current.owner, current.face_down))
            self.assertNotIn("temporary_play_permission", current.annotations)
        for seat in "ABCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            for card in untouched:
                self.assertNotIn(card.ref, packet)
            for card in expected:
                self.assertIn(game.state.cards[card.object_id].ref, packet)
        self.replay(game, load=True)

    def test_each_opponent_scans_own_total_and_casts_only_committed_cards_free(self):
        from quorune.impulse_access import FREE_CAST_EXILE_INCARNATION, temporary_play_permission_is_current
        game=self.session(921501);source=self.add(game.engine,'Dream Harvest',zone='hand')
        for seat in 'BCD':
            for oid in tuple(game.state.players[seat].zones['library']):game.engine.move_card(oid,'outside',log=False)
        below=self._top(game,'B','Scan Six','b-below-threshold')
        b_three=self._top(game,'B','Scan Three','b-second-three')
        b_two=self._top(game,'B','Scan Two','b-first-two')
        c_five=self._top(game,'C','Scan Five','c-second-five')
        c_zero=self._top(game,'C','Generic Bound Plains','c-first-zero')
        d_six=self._top(game,'D','Scan Six','d-first-six')
        for card in (source,b_two,b_three,c_five,d_six):self.assert_closed(game,card)
        self.prepare(game,mana={'C':5,'U':2});self.checkpoint(game)
        self.cast(game,'A',source);self.assertIsNone(self.resolve(game))
        for card in (b_two,b_three,c_zero,c_five,d_six):
            current=game.state.cards[card.object_id]
            self.assertEqual('exile',current.zone)
            permission=current.annotations['temporary_play_permission']
            self.assertEqual(current.logical_object_id,permission[FREE_CAST_EXILE_INCARNATION])
            self.assertTrue(permission['without_mana_cost']);self.assertFalse(permission['allow_land'])
            self.assertTrue(temporary_play_permission_is_current(game.state,'A',current,permission))
        self.assertEqual('library',game.state.cards[below.object_id].zone)
        game=self.replay(game,load=True)
        self.cast(game,'A',b_two);self.assertIsNone(self.resolve(game))
        self.assertEqual('battlefield',game.state.cards[b_two.object_id].zone)
        self.assertEqual('A',game.state.cards[b_two.object_id].controller)
        self.assertEqual('B',game.state.cards[b_two.object_id].owner)
        self.replay(game,load=True)

class OpponentTotalManaNativeTests(unittest.TestCase):
    def test_scan_stops_at_each_threshold_without_overscan(self):
        from _quorune_rules_native import native_opponent_total_scan_complete
        self.assertFalse(native_opponent_total_scan_complete([0,2],5))
        self.assertTrue(native_opponent_total_scan_complete([0,2,3],5))
        self.assertTrue(native_opponent_total_scan_complete([6],5))
        with self.assertRaises(ValueError):native_opponent_total_scan_complete([5,1],5)
        with self.assertRaises(ValueError):native_opponent_total_scan_complete([-1],5)

    def test_independent_runtime_requires_original_spell_and_fixed_threshold(self):
        from types import SimpleNamespace
        from quorune.rules.opponent_total_free_cast import CAPABILITY, MECHANIC, instruction, runtime_dependencies
        program=SimpleNamespace(event='resolve',active_zone='stack',ability_id='spell:scan',effects=(instruction(),),
            target_schema=None,coverage=(MECHANIC,),handlers=(),cost_schema=None,
            event_condition=None,capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY,runtime_dependencies(program))
        for patch_value in ({'event':'activate'}, {'effects':({**instruction(),'minimum_total':4},)},
                            {'ability_id':'trigger:forged'}):
            with self.assertRaises(ValueError):runtime_dependencies(SimpleNamespace(**{**vars(program),**patch_value}))
