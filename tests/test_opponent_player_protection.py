"""Printed opponent Protection: source control, targets, damage and replay."""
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


TEXT = ("This spell can't be countered.\nFlying\nYou have protection from each of your opponents. "
        "(You can't be dealt damage, enchanted, or targeted by anything controlled by your opponents.)")


class OpponentPlayerProtectionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [row for row in base['cards'] if row['name'] in {'Generic Bound Commander', 'Generic Bound Plains'}]
        def row(i, name, kind, cost, cmc, text='', power=None, toughness=None):
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{920400+i:012d}',
                    'name':name, 'type_line':kind, 'mana_cost':cost, 'cmc':cmc, 'oracle_text':text,
                    'power':power, 'toughness':toughness, 'colors':[], 'color_identity':[], 'keywords':[]}
        source = row(0, 'Absolute Virtue', 'Legendary Creature — Avatar Warrior', '{6}{W}{U}', 8, TEXT, '8', '8')
        source.update(oracle_id='d4fddf20-6b3a-42c3-a245-002dacbb4725', colors=['U','W'],
                      color_identity=['U','W'], keywords=['Flying'])
        cards.extend((source, row(1, 'Opponent Damage Probe', 'Instant', '{R}', 1,
                                  'Opponent Damage Probe deals 2 damage to any target.'),
                      row(2, 'Opponent Life Probe', 'Sorcery', '{B}', 1, 'Each player loses 1 life.'),
                      row(3, 'Opponent Mass Probe', 'Sorcery', '{R}', 1, 'Opponent Mass Probe deals 2 damage to each player.'),
                      {**row(4, 'Protection Curse', 'Enchantment — Aura Curse', '{B}', 1, 'Enchant player'), 'keywords':['Enchant']}))
        fixture = folder/'opponent-player-protection.json'
        fixture.write_text(json.dumps({**base, 'cards':cards, 'rulings':[]}), encoding='utf-8')
        database = folder/'opponent-player-protection.sqlite3'
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Opponent player protection', [DeckEntry('Generic Bound Commander',1,'commander'),
                                  DeckEntry('Generic Bound Plains',30)], ['Generic Bound Commander'])

    def test_exact_printed_source_and_runtime_frame_are_independently_guarded(self):
        from types import SimpleNamespace
        from quorune.rules.opponent_player_protection import CAPABILITY, descriptor, runtime_dependencies
        source = self.db.lookup('Absolute Virtue', fuzzy=False)
        options = {'capability_registry':self.registry, 'capability_profile':'commander_review'}
        original = compile_oracle_card(source, **options)
        self.assertEqual('exact', original.status, original.material_residuals)
        with patch('quorune.rules.opponent_player_protection.native_opponent_player_protection_body', return_value=False):
            self.assertNotEqual('exact', compile_oracle_card(source, **options).status)
        program = SimpleNamespace(event='characteristics.evaluate',active_zone='battlefield',handlers=(descriptor(),),
            effects=(), target_schema=None, cost_schema=None, capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY, runtime_dependencies(program))
        with self.assertRaises(ValueError):
            runtime_dependencies(SimpleNamespace(**{**vars(program), 'active_zone':'graveyard'}))
        self.assertNotEqual('exact', compile_oracle_card(replace(source, oracle_text=TEXT.replace('each of your opponents','each player')), **options).status)

    def test_source_entry_removes_only_opponent_controlled_player_aura(self):
        from quorune.attachments import attach_to_player
        game = self.session(920403)
        source = self.add(game.engine, 'Absolute Virtue', zone='hand')
        enemy = self.add(game.engine, 'Protection Curse', seat='B', ref='opponent-player-aura')
        own = self.add(game.engine, 'Protection Curse', seat='A', ref='own-player-aura')
        for card in (source, enemy, own):
            self.assert_closed(game, card)
        for aura in (enemy, own):
            attach_to_player(game.state.cards, game.state.players, aura, 'A', source_timestamp=aura.zone_timestamp)
        self.prepare(game, mana={'C':6,'W':1,'U':1})
        self.checkpoint(game)
        self.cast(game, 'A', source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard', game.state.cards[enemy.object_id].zone)
        self.assertEqual('battlefield', game.state.cards[own.object_id].zone)
        self.replay(game, load=True)
    def test_opponent_non_targeted_damage_is_prevented_for_the_protected_player(self):
        game = self.session(920402)
        source = self.add(game.engine, 'Absolute Virtue')
        mass = self.add(game.engine, 'Opponent Mass Probe', seat='B', zone='hand')
        self.assert_closed(game, source)
        self.assert_closed(game, mass)
        self.prepare(game, actor='B', active='B', mana={'R': 1})
        self.checkpoint(game)
        self.cast(game, 'B', mass)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players['A'].life)
        self.assertEqual([38,38,38], [game.state.players[seat].life for seat in 'BCD'])
        self.replay(game, load=True)
    def test_live_source_qualities_and_untargeted_life_loss_replay(self):
        from quorune.protection import ProtectionSource, ProtectionVerdict, protection_verdict
        from quorune.semantic_runtime.player_target_protection import current_player_protection_characteristics
        game = self.session(920401)
        source = self.add(game.engine, 'Absolute Virtue')
        own_bolt = self.add(game.engine, 'Opponent Damage Probe', zone='hand')
        other_bolt = self.add(game.engine, 'Opponent Damage Probe', seat='B', zone='hand', ref='opponent-damage')
        life_loss = self.add(game.engine, 'Opponent Life Probe', zone='hand')
        for card in (source, own_bolt, other_bolt, life_loss):
            self.assert_closed(game, card)
        self.prepare(game, mana={'R':1, 'B':1})
        game.state.players['B'].mana_pool['R'] = 1
        self.checkpoint(game)
        facts = current_player_protection_characteristics(game.engine, 'A')
        known = ProtectionSource(card_types=frozenset({'instant'}))
        self.assertEqual(ProtectionVerdict.ALLOWED, protection_verdict(facts, known, source_player='A'))
        for opponent in 'BCD':
            self.assertEqual(ProtectionVerdict.BLOCKED, protection_verdict(facts, known, source_player=opponent))
        self.cast(game, 'A', own_bolt, ['A'])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players['A'].life)
        self.cast(game, 'A', life_loss)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players['A'].life)
        self.priority(game, 'B')
        offer = self.action(game, 'B', other_bolt)
        self.assertNotIn('A', offer['target_schema']['legal_refs'])
        self.assertIn('C', offer['target_schema']['legal_refs'])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B', {'action_id':offer['id'], 'targets':['A'], 'pay':'auto'}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)
