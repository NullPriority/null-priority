"""Per-attacker dealer snapshots and ordered Cadet haste activation."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

TEXT=('Flying\nWhenever a creature you control attacks, that creature deals 1 damage to each opponent.\n'
      '{4}: Create a 2/2 colorless Wizard Soldier creature token named Cadet. Then creatures you control gain haste until end of turn.')

class AttackerCadetTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{924400+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Ingris Stingerquill','Legendary Creature — Elder Sphinx','{B}{R}{R}',3,TEXT,'1','4')
        source.update(oracle_id='bda098cb-31ec-41a1-a9d7-122877cc69d2',colors=['B','R'],color_identity=['B','R'],keywords=['Flying'])
        lifelink=row(1,'Lifelink Attacker','Creature — Human','{1}',1,'Lifelink','2','2');lifelink['keywords']=['Lifelink']
        cards.extend((
            source, lifelink,
            row(2, 'Return Attack Source', 'Instant', '{U}', 1, "Return target creature to its owner's hand."),
            row(3, 'Combat Response Island', 'Basic Land — Island', '', 0),
        ))
        fixture=folder/'attacker-cadet.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'attacker-cadet.sqlite3';build_fixture_database([fixture],database)
        cls.db=CardDatabase(database);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Attacker source Cadet',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_two_results_and_native_mutations(self):
        record=self.db.lookup('Ingris Stingerquill',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.attacker_cadet.native_attacker_each_opponent_damage',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)
        with patch('quorune.rules.attacker_cadet.native_cadet_then_haste',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.attacker_cadet import ATTACK_CAPABILITY
        from quorune.semantics import SemanticRegistry

        program = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(), **opts)
        attack, = (ability for ability in program.abilities if ATTACK_CAPABILITY in ability.capability_dependencies)
        dependencies = [item for item in attack.capability_dependencies if item != ATTACK_CAPABILITY]
        altered = replace(attack, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{ATTACK_CAPABILITY}", binding["blockers"])

    def test_departed_attacker_is_damage_source_and_lifelink_applies(self):
        game=self.session(924401);source=self.add(game.engine,'Ingris Stingerquill')
        attacker=self.add(game.engine,'Lifelink Attacker');attacker.acquired_control_turn_count=-1
        bounce=self.add(game.engine,'Return Attack Source',seat='B',zone='hand')
        self.add(game.engine, 'Combat Response Island', seat='B')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='ingris-private')
        self.assert_closed(game,source);self.assert_closed(game,bounce);self.prepare(game)
        self.checkpoint(game);life={seat:game.state.players[seat].life for seat in 'ABCD'}
        self.attack(game,[(attacker,'B')]);self.assertEqual(1,self.trigger_count(game,source))
        self.cast(game,'B',bounce,[attacker.ref]);self.resolve_top(game);game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game));self.assertEqual('hand',game.state.cards[attacker.object_id].zone)
        self.assertEqual(life['A']+3,game.state.players['A'].life)
        for seat in 'BCD':self.assertEqual(life[seat]-1,game.state.players[seat].life)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_cadet_enters_before_controlled_haste_snapshot(self):
        game=self.session(924402);source=self.add(game.engine,'Ingris Stingerquill')
        existing=self.add(game.engine,'Generic Bound Body');self.assert_closed(game,source)
        self.prepare(game,mana={'C':4});self.checkpoint(game);self.priority(game,'A')
        action=next(row for row in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    if row['id'].startswith('activate:'+source.ref+':'))
        result=game.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(game));tokens=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield']
        self.assertEqual(1,len(tokens));self.assertEqual('Cadet',game.engine._effective_card_data(tokens[0])['name'])
        self.assertIn('haste',game.engine._combat_keywords(tokens[0]));self.assertIn('haste',game.engine._combat_keywords(game.state.cards[existing.object_id]))
        later=self.add(game.engine,'Generic Bound Body',ref='later-haste-body')
        self.assertNotIn('haste',game.engine._combat_keywords(later));self.checkpoint(game);self.replay(game,load=True)
