"""Independent source and private selection witnesses for three subtype slots."""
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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


TEXT = ('When Kaalia enters, look at the top six cards of your library. You may reveal an Angel card, '
        'a Demon card, and/or a Dragon card from among them and put them into your hand. '
        'Put the rest on the bottom of your library in a random order.')


class ThreeSubtypeLibraryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [row for row in base['cards'] if row['name'] in {'Generic Bound Commander', 'Generic Bound Plains'}]
        def row(index, name, kind, cost='{1}', text='', keywords=()):
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{924800+index:012d}',
                    'name': name, 'type_line': kind, 'oracle_text': text, 'mana_cost': cost, 'cmc': 1,
                    'colors': [], 'color_identity': [], 'power': '2', 'toughness': '2', 'keywords': list(keywords)}
        source = row(0, 'Kaalia, Zenith Seeker', 'Legendary Creature — Human Cleric', cost='{R}{W}{B}', text='Flying, vigilance\n'+TEXT,
                     keywords=('Flying', 'Vigilance'))
        source.update(oracle_id='6307ec34-bef6-4ac6-a363-f9bef0d03b3b', cmc=3, power='3', toughness='3',
                      colors=['B', 'R', 'W'], color_identity=['B', 'R', 'W'])
        cards.extend((source, row(1, 'Slot Angel', 'Creature — Angel'), row(2, 'Slot Demon', 'Creature — Demon'),
                      row(3, 'Slot Dragon', 'Creature — Dragon'), row(4, 'Two Slot Body', 'Creature — Angel Demon'),
                      row(5, 'Second Angel', 'Creature — Angel'), row(6, 'Unrelated Body', 'Creature — Bear')))
        fixture = folder/'private-three-slots.json'
        fixture.write_text(json.dumps({**base, 'cards': cards, 'rulings': []}), encoding='utf-8')
        db = folder/'private-three-slots.sqlite3'
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Private slots', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    def test_exact_original_and_native_grammar_mutation(self):
        source = self.db.lookup('Kaalia, Zenith Seeker', fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile': 'commander_review'}
        result = compile_oracle_card(source, **options)
        self.assertEqual('exact', result.status, result.material_residuals)
        entry = next(node for node in result.faces[0].nodes if node.event == 'permanent.enter.self')
        effect, = entry.effects
        self.assertEqual(('optional_slots', 0, 3, False, True, 'random'),
            (effect['selection_policy'], effect['minimum'], effect['maximum'], effect['public_reveal'],
             effect['selected_reveal'], effect['remainder_order']))
        with patch('quorune.compiler.three_subtype_library.native_three_subtype_private_selection', return_value=False):
            self.assertNotEqual('exact', compile_oracle_card(source, **options).status)

    def test_original_entry_private_distinct_slots_and_replay(self):
        for select in (False, True):
            with self.subTest(select=select):
                game = self.session(924800+select)
                engine = game.engine
                for oid in tuple(game.state.players['A'].zones['library']):
                    engine.move_card(oid, 'outside', log=False)
                names = ('Slot Angel', 'Slot Demon', 'Slot Dragon', 'Two Slot Body', 'Second Angel', 'Unrelated Body')
                looked = [self.add(engine, name, zone='library', ref=f'private-slot-{i}') for i, name in enumerate(names)]
                source = self.add(engine, 'Kaalia, Zenith Seeker', zone='hand')
                self.assert_closed(game, source)
                self.prepare(game, mana={'R': 1, 'W': 1, 'B': 1})
                self.checkpoint(game)
                self.cast(game, 'A', source)
                self.assertEqual('semantic.choice', self.resolve(game).kind)
                for seat in 'BCD':
                    packet = json.dumps(game.packet('pilot:'+seat, full=True))
                    self.assertTrue(all(card.ref not in packet for card in looked))
                for principal, selected in (('pilot:B', [looked[0].ref]),
                    ('pilot:A', [looked[0].ref, looked[4].ref]),
                    ('pilot:A', [looked[0].ref, looked[0].ref]), ('pilot:A', [looked[5].ref])):
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act(principal, {'action_id':'choose', 'cards':selected}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                selected = [looked[i].ref for i in (3, 1, 2)] if select else []
                result = game.act('pilot:A', {'action_id':'choose', 'cards':selected})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                for card in looked:
                    self.assertEqual('hand' if card.ref in selected else 'library', game.state.cards[card.object_id].zone)
                self.replay(game, load=True)
