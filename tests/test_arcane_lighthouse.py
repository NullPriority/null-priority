import json
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.temporary_keyword_removal import paired_prohibition, temporary_keyword_removal_instruction
from scripts.build_test_database import build_fixture_database


class BeaconTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / 'tests/fixtures'
        paths = [fixtures / 'bound-effect-program-cards.json']
        for filename, names in (
            ('temporary-keyword-removal-cards.json', {'Knight of Grace', 'Heroic Intervention', 'Cloudshift'}),
            ('source-attack-alone-cards.json', {'Isamaru, Hound of Konda'}),
            ('precons-wave3-cards.json', {'Arcane Lighthouse'}),
        ):
            data = json.loads((fixtures / filename).read_bytes())
            data['cards'] = [c for c in data['cards'] if c['name'] in names]
            ids = {c['oracle_id'] for c in data['cards']}
            data['rulings'] = [r for r in data.get('rulings', []) if r['oracle_id'] in ids]
            path = folder / filename
            path.write_text(json.dumps(data), encoding='utf-8')
            paths.append(path)
        build_fixture_database(paths, folder / 'test.db')
        cls.db = CardDatabase(folder / 'test.db')
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Beacon', [DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Isamaru, Hound of Konda'])

    def test_closed_pair(self):
        card = self.db.lookup('Arcane Lighthouse', fuzzy=False)
        self.assert_requires_capability(card.oracle_id, 'continuous.ability.opponent_keyword_prohibition')
        from quorune.rules.temporary_keyword_removal import (
            MECHANIC, PAIR_MECHANIC, temporary_keyword_removal_capabilities,
        )
        tags = {MECHANIC, 'cr-611-continuous-effects', 'hexproof', 'shroud'}
        def dependencies(effect, mechanics):
            return temporary_keyword_removal_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=mechanics)
        self.assertFalse(dependencies(paired_prohibition(), tags))
        self.assertIn('target.protection.hexproof_qualified',
                      dependencies(paired_prohibition(), tags | {PAIR_MECHANIC}))
        changed = replace(card, oracle_text=card.oracle_text.replace('or shroud', 'or flying'))
        self.assertNotEqual('exact', compile_oracle_card(changed, capability_registry=self.registry,
                                                        capability_profile='commander_review').status)
        for mutation in ({'prohibit_removed_keywords': 1}, {'remove_keywords': ['Hexproof']}, {'power': 1}):
            with self.assertRaises(ValueError):
                temporary_keyword_removal_instruction({**paired_prohibition(), **mutation})

    def test_activation_snapshot(self):
        game = self.session(314629)
        land = self.add(game.engine, 'Arcane Lighthouse')
        own = self.add(game.engine, 'Knight of Grace', ref='own-knight')
        knight = self.add(game.engine, 'Knight of Grace', seat='B', ref='their-knight')
        other = self.add(game.engine, 'Knight of Grace', seat='C', ref='third-knight')
        blink = self.add(game.engine, 'Cloudshift', seat='B', zone='hand')
        grant = self.add(game.engine, 'Heroic Intervention', seat='B', zone='hand')
        self.assert_closed(game, land)
        self.prepare(game, mana={'C': 1})
        game.state.players['B'].mana_pool.update({'W': 1, 'C': 1, 'G': 1})
        self.checkpoint(game)
        ability, = [a for a in game.engine._activated_abilities(land) if not a.mana_ability]
        command = {'action_id': f'activate:{land.ref}:{ability.ability_id}', 'pay': 'auto'}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B', command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:A', command).ok)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))

        def keywords(card):
            return game.engine._combat_keywords(game.state.cards[card.object_id])

        self.assertIn('hexproof from black', keywords(own))
        for card in (knight, other):
            self.assertNotIn('hexproof from black', keywords(card))
            data = game.engine._effective_card_data(game.state.cards[card.object_id])
            self.assertEqual({'hexproof', 'shroud'}, set(data['prohibited_keywords']))
        self.cast(game, 'B', grant)
        self.assertIsNone(self.resolve(game))
        self.assertNotIn('hexproof', keywords(knight))
        self.assertIn('indestructible', keywords(knight))
        self.cast(game, 'B', blink, [knight.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn('hexproof from black', keywords(knight))
        turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.turn_sequence > turn)
        self.assertIn('hexproof from black', keywords(other))
        self.replay(game, load=True)
