"""Optional public creature copy through the original next-turn boundary."""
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

TEXT=("Photographic Reflexes — At the beginning of your first main phase, until your next turn, Taskmaster becomes "
      "a copy of up to one target creature on the battlefield or creature card in a graveyard, except his name is "
      "Taskmaster, Mercenary Mimic and he's a legendary Human Mercenary Villain creature.")

class FirstMainNamedCopyTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[row for row in base['cards'] if row['name'] in {'Generic Bound Commander','Generic Bound Plains'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{921400+i:012d}','name':name,
                'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,'toughness':toughness,
                'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Taskmaster, Mercenary Mimic','Legendary Creature — Human Mercenary Villain','{2}{U}{B}',4,TEXT,'3','5')
        source.update(oracle_id='dcd97730-b793-4c0c-b158-625ac3656b4a',colors=['B','U'],color_identity=['B','U'],keywords=['Photographic Reflexes'])
        cards.extend((source,row(1,'Artifact Dragon Model','Artifact Creature — Dragon','{3}',3,power='7',toughness='6'),
            row(2,'Grave Dragon Model','Creature — Dragon','{4}',4,power='4',toughness='4')))
        fixture=folder/'first-main-named-copy.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'first-main-named-copy.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('First main copy',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_scope_and_native_grammar_mutation(self):
        source=self.db.lookup('Taskmaster, Mercenary Mimic',fuzzy=False)
        options={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(source,**options);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.first_main_named_copy.native_first_main_named_copy_body',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,**options).status)

    def test_public_mixed_zone_models_and_own_next_turn_expiry_replay(self):
        for choice in ('battlefield','graveyard','none'):
            with self.subTest(choice=choice):
                game=self.session(921401+('battlefield','graveyard','none').index(choice))
                source=self.add(game.engine,'Taskmaster, Mercenary Mimic')
                live=self.add(game.engine,'Artifact Dragon Model',seat='B',ref='first-main-live-model')
                dead=self.add(game.engine,'Grave Dragon Model',seat='C',zone='graveyard',ref='first-main-grave-model')
                self.assert_closed(game, source)
                for player in game.state.players.values():
                    for object_id in tuple(player.zones["hand"])[5:]:
                        game.engine.move_card(object_id, "library", log=False)
                self.prepare(game)
                game.engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.phase, game.state.step, game.state.phase_index = "beginning", "draw", 2
                game.engine._grant_priority("A")
                game.engine.pump()
                self.checkpoint(game)
                self.until(game,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
                schema=game.packet('pilot:A',full=True)['decision']['ctx']['target_schema'];group,=schema['groups']
                self.assertIn(live.ref,group['legal_refs']);self.assertIn(dead.ref,group['legal_refs'])
                self.assertIn(source.ref,group['legal_refs'])
                self.target(game,'A',[] if choice=='none' else [live.ref if choice=='battlefield' else dead.ref])
                self.assertIsNone(self.resolve(game))
                current=game.state.cards[source.object_id];data=game.engine._effective_card_data(current)
                self.assertEqual('Taskmaster, Mercenary Mimic',data['name'])
                self.assertEqual('Legendary Creature — Human Mercenary Villain',data['type_line'])
                self.assertEqual({'battlefield':'7','graveyard':'4','none':'3'}[choice],data['power'])
                if choice!='none':
                    copiable=game.engine._copyable_characteristics(current)
                    self.assertEqual(data['name'],copiable['name']);self.assertEqual(data['type_line'],copiable['type_line'])
                    self.assertEqual(data['power'],str(copiable['power']))
                game=self.replay(game,load=True)
                for next_seat in ("B", "C", "D", "A"):
                    previous_turn = game.state.turn_sequence
                    self.until(game, lambda session: session.state.turn_sequence > previous_turn
                               and session.state.active_player == next_seat and session.state.step == "upkeep")
                    if next_seat != "A":
                        turn_model = game.engine._effective_card_data(game.state.cards[source.object_id])
                        self.assertEqual(data["power"], turn_model["power"])
                original=game.engine._effective_card_data(game.state.cards[source.object_id])
                self.assertEqual('3',original['power']);self.assertEqual('5',original['toughness'])
                self.replay(game,load=True)

class FirstMainNamedCopyScopeTests(unittest.TestCase):
    def test_runtime_binding_rejects_other_schedule_or_malformed_target(self):
        from types import SimpleNamespace
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.first_main_named_copy import CAPABILITY, MECHANIC, condition, effect, runtime_dependencies, target_schema
        program=SimpleNamespace(event='step.begin',active_zone='battlefield',event_condition=condition(),
            ability_id='trigger:copy',effects=(effect('Example Name'),),target_schema=target_schema(),handlers=(),
            cost_schema=None,trigger_limit=None,coverage=(MECHANIC,'cr-115-targets',CURRENT_ABILITY_FRAGMENT_COVERAGE),
            capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY,runtime_dependencies(program))
        for mutation in ({'event':'resolve'}, {'active_zone':'graveyard'}, {'target_schema':{**target_schema(),'up_to':True}}):
            with self.assertRaises(ValueError):runtime_dependencies(SimpleNamespace(**{**vars(program),**mutation}))
