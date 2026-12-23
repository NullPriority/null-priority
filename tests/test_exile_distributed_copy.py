"""Original target, distributed copy values, rollback and replay witnesses."""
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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


TEXT = "Exile target nonland permanent. Each player other than its controller creates a token that's a copy of it."


class ExileDistributedCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [r for r in base['cards'] if r['name'] in {'Generic Bound Commander', 'Generic Bound Plains'}]
        def row(i, name, kind, cost, cmc, text='', power=None, toughness=None):
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{929200+i:012d}',
                    'name': name, 'type_line': kind, 'mana_cost': cost, 'cmc': cmc, 'oracle_text': text,
                    'power': power, 'toughness': toughness, 'colors': [], 'color_identity': [], 'keywords': []}
        source = row(0, 'Fractured Identity', 'Sorcery', '{3}{W}{U}', 5, TEXT)
        source.update(oracle_id='1515b0c2-1b55-4cd4-ad81-fb6b1f3e8188', colors=['U','W'], color_identity=['U','W'])
        cards.extend((source, row(1, 'Copy Model', 'Creature — Bear', '{1}{G}', 2, power='2', toughness='3'),
                      row(2, 'Copy Removal', 'Instant', '{B}', 1, 'Destroy target creature.'),
                      row(3, 'Copy Control', 'Instant', '{U}', 1, 'Gain control of target creature until end of turn.')))
        fixture = folder/'exile-distributed-copy.json'
        fixture.write_text(json.dumps({**base, 'cards': cards, 'rulings': []}), encoding='utf-8')
        database = folder/'exile-distributed-copy.sqlite3'
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Distributed copies', [DeckEntry('Generic Bound Commander',1,'commander'),
                                  DeckEntry('Generic Bound Plains',30)], ['Generic Bound Commander'])

    def test_exact_source_and_mutated_native_grammar(self):
        source = self.db.lookup('Fractured Identity', fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile': 'commander_review'}
        ir = compile_oracle_card(source, **options)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        with patch('quorune.compiler.exile_distributed_copy.native_exile_distributed_copy_body', return_value=False):
            self.assertNotEqual('exact', compile_oracle_card(source, **options).status)
        altered = replace(source, oracle_text=TEXT.replace('nonland', 'creature'))
        self.assertNotEqual('exact', compile_oracle_card(altered, **options).status)

    def test_original_spell_copies_last_copiable_values_for_every_other_player(self):
        game = self.session(929200)
        source = self.add(game.engine, 'Fractured Identity', zone='hand')
        model = self.add(game.engine, 'Copy Model', seat='B', ref='other-player-copy-model')
        model.counters['+1/+1'] = 2
        land = self.add(game.engine, 'Generic Bound Plains', seat='B', ref='illegal-land-model')
        scenario.prepare_checkpoint(self, game, source, mana={'C':3,'W':1,'U':1})
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A', {'action_id':'cast', 'card':source.ref, 'targets':[land.ref], 'pay':'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, 'A', source, [model.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual('exile', game.state.cards[model.object_id].zone)
        copies = [card for card in game.state.cards.values() if card.is_token and card.printed_name == 'Copy Model'
                  and card.zone == 'battlefield']
        self.assertEqual({'A','C','D'}, {card.controller for card in copies})
        self.assertEqual(3, len(copies))
        for card in copies:
            self.assertEqual(0, card.counters.get('+1/+1', 0))
            self.assertEqual(2, game.engine._numeric_stat(card.object_id, 'power'))
            self.assertEqual(3, game.engine._numeric_stat(card.object_id, 'toughness'))
        self.replay(game, load=True)

    def test_controller_at_resolution_is_the_excluded_player(self):
        game = self.session(929202)
        source = self.add(game.engine, 'Fractured Identity', zone='hand')
        model = self.add(game.engine, 'Copy Model', seat='B')
        control = self.add(game.engine, 'Copy Control', seat='C', zone='hand')
        self.assert_closed(game, source)
        self.assert_closed(game, control)
        self.prepare(game, mana={'C':3,'W':1,'U':1})
        game.state.players['C'].mana_pool['U'] = 1
        self.checkpoint(game)
        self.cast(game, 'A', source, [model.ref])
        self.cast(game, 'C', control, [model.ref])
        self.assertIsNone(self.resolve(game))
        copies = [card for card in game.state.cards.values() if card.is_token and card.printed_name == 'Copy Model'
                  and card.zone == 'battlefield']
        self.assertEqual({'A','B','D'}, {card.controller for card in copies})
        self.replay(game, load=True)
    def test_original_target_becoming_illegal_prevents_all_copies(self):
        game = self.session(929201)
        source = self.add(game.engine, 'Fractured Identity', zone='hand')
        model = self.add(game.engine, 'Copy Model', seat='B')
        removal = self.add(game.engine, 'Copy Removal', seat='B', zone='hand')
        self.assert_closed(game, source)
        self.assert_closed(game, removal)
        self.prepare(game, mana={'C':3,'W':1,'U':1})
        game.state.players['B'].mana_pool['B'] = 1
        self.checkpoint(game)
        self.cast(game, 'A', source, [model.ref])
        self.cast(game, 'B', removal, [model.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard', game.state.cards[model.object_id].zone)
        self.assertFalse(any(card.is_token and card.printed_name == 'Copy Model' and card.zone == 'battlefield'
                             for card in game.state.cards.values()))
        self.replay(game, load=True)

class ExileDistributedCopyNativeMutationTests(unittest.TestCase):
    def test_recipients_preserve_apnap_and_exclude_original_controller(self):
        from _quorune_rules_native import native_exile_copy_recipients
        self.assertEqual(['A', 'C', 'D'], native_exile_copy_recipients(['A','B','C','D'], 'B'))
        self.assertEqual(['B'], native_exile_copy_recipients(['B','A'], 'A'))
        with self.assertRaises(ValueError):
            native_exile_copy_recipients(['A','B','B'], 'B')
        with self.assertRaises(ValueError):
            native_exile_copy_recipients(['A','B'], 'C')

    def test_wrong_target_or_missing_marker_has_no_node_authority(self):
        from quorune.rules.exile_distributed_copy import MECHANIC, exile_effect, node_capabilities, target_schema
        mechanics = ('exile', 'cr-115-targets', MECHANIC)
        self.assertTrue(node_capabilities((exile_effect(),), target_schema(), mechanics))
        self.assertFalse(node_capabilities(({**exile_effect(), 'card': '$target.1'},), target_schema(), mechanics))
        self.assertFalse(node_capabilities(({k:v for k,v in exile_effect().items() if k != 'exile_distributed_copy_version'},),
                                           target_schema(), mechanics))
        self.assertFalse(node_capabilities((exile_effect(),), {**target_schema(), 'types_none': []}, mechanics))

    def test_runtime_admission_rejects_changed_spell_frame(self):
        from types import SimpleNamespace
        from quorune.rules.exile_distributed_copy import (CAPABILITY, MECHANIC, exile_effect, runtime_dependencies, target_schema)
        program = SimpleNamespace(effects=(exile_effect(),), target_schema=target_schema(),
            coverage=(MECHANIC,'exile','cr-115-targets'), event='resolve', active_zone='stack',
            ability_id='spell:copy', event_condition=None, cost_schema=None, handlers=(), capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY, runtime_dependencies(program))
        for field, value in (('event','activate'), ('active_zone','battlefield'), ('ability_id','trigger:forged')):
            candidate = SimpleNamespace(**{**vars(program), field:value})
            with self.assertRaises(ValueError):
                runtime_dependencies(candidate)
