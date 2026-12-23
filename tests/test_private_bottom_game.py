"""Original end-step trigger, private inspection, and paid permanent cast."""
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.poison_private_exile import BOTTOM_DEPENDENCIES
from quorune.rules.private_opponent_top_exile import current_private_top_exile_permission
from scripts.build_test_database import build_fixture_database

NAME = "Arvinox, the Mind Flail"
TEXT = ("Arvinox isn't a creature unless you control three or more permanents you don't own.\n"
        "At the beginning of your end step, exile the bottom card of each opponent's library face down. "
        "For as long as those cards remain exiled, you may look at them, you may cast permanent spells "
        "from among them, and you may spend mana as though it were mana of any color to cast those spells.")
PROFILE = "commander_review"


class PrivateBottomGameTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [row for row in base['cards'] if row['name'] in {
            'Generic Bound Commander', 'Generic Bound Plains', 'Generic Bound Body'}]
        body = next(row for row in cards if row['name'] == 'Generic Bound Body')
        cards.extend([
            {**body, 'oracle_id': '9abecd23-a2d9-43c7-8d01-f8afdc53026e', 'name': NAME,
             'type_line': 'Legendary Enchantment Creature — Horror', 'mana_cost': '{4}{B}{B}{B}',
             'cmc': 7, 'oracle_text': TEXT, 'power': '9', 'toughness': '9',
             'colors': ['B'], 'color_identity': ['B'], 'keywords': []},
            {**body, 'oracle_id': '00000000-0000-4000-8000-000000230701', 'name': 'Hidden Red Courier',
             'oracle_text': 'Flash', 'keywords': ['Flash'], 'mana_cost': '{R}',
             'colors': ['R'], 'color_identity': ['R']},
            {**body, 'oracle_id': '00000000-0000-4000-8000-000000230702', 'name': 'Hidden White Insight',
             'type_line': 'Instant', 'oracle_text': 'Draw a card.', 'keywords': [],
             'power': None, 'toughness': None},
        ])
        fixture = folder / 'bottom.json'
        fixture.write_text(json.dumps({**base, 'cards': cards, 'rulings': []}), encoding='utf8')
        database = folder / 'bottom.sqlite3'
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Private bottom', [DeckEntry('Generic Bound Commander', 1, 'commander'),
                                  DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    def test_bottom_changed_contract_and_native_mutation(self):
        source = self.db.lookup(NAME, fuzzy=False)
        def compile_source(text):
            return compile_oracle_card(replace(source, oracle_text=text), capability_registry=self.registry,
                                       capability_profile=PROFILE)
        original = compile_source(TEXT)
        self.assertEqual('exact', original.status, original.material_residuals)
        with patch('_quorune_rules_native.native_private_bottom_body', return_value=False) as mutant:
            self.assertNotEqual('exact', compile_source(TEXT).status)
            self.assertTrue(mutant.called)
        for old, new in (('bottom card', 'top card'), ('face down', 'face up'),
                         ('permanent spells', 'instant spells'), ('your end step', 'each end step'),
                         ('any color', 'any type')):
            with self.subTest(change=new):
                self.assertNotEqual('exact', compile_source(TEXT.replace(old, new)).status)

    def test_bottom_runtime_dependencies_withdrawn(self):
        report, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(report['strict_capability_ready'], report['blockers'])
        source = self.db.lookup(NAME, fuzzy=False)
        trigger, = (program for program in semantics.programs_for_oracle(source.oracle_id)
                    if program.event == 'step.begin')
        for key in BOTTOM_DEPENDENCIES:
            with self.subTest(key=key):
                self.assertIn(key, trigger.capability_dependencies)
                retained = tuple(k for k in trigger.capability_dependencies if k != key)
                changed = replace(trigger, capability_dependencies=retained,
                                  capability_closure=self.registry.closure(retained, profile=PROFILE).to_dict())
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result['strict'])
                self.assertIn('capability:undeclared_runtime_dependency:' + key, result['blockers'])

    def test_bottom_private_permanent_paid_cast_and_replay(self):
        game = self.session(230701)
        source = self.add(game.engine, NAME, ref='bottom-source')
        mana = self.add(game.engine, 'Generic Bound Plains', ref='bottom-white')
        self.assert_closed(game, source)
        bottoms, tops = [], []
        for seat, name in zip('BCD', ('Hidden Red Courier', 'Hidden White Insight', 'Generic Bound Plains')):
            bottom = self.add(game.engine, name, seat=seat, zone='library', ref='private-bottom-' + seat)
            top = self.add(game.engine, 'Generic Bound Body', seat=seat, zone='library', ref='decoy-top-' + seat)
            library = game.state.players[seat].zones['library']
            library.remove(bottom.object_id)
            library.insert(0, bottom.object_id)
            for card in (bottom, top):
                card.known_to, card.revealed_to = [], []
            bottoms.append(bottom)
            tops.append(top)
        for card in bottoms[:2]:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = 'trusted_only'
        scenario.prepare_checkpoint(self, game, mana={})
        self.until(game, lambda s: s.state.step == 'end_step' and any(
            item.source_object_id == source.object_id for item in s.state.stack))
        self.assertIsNone(self.resolve(game))
        for bottom, top in zip(bottoms, tops):
            current = game.state.cards[bottom.object_id]
            self.assertEqual('library', game.state.cards[top.object_id].zone)
            self.assertEqual(('exile', True, ['A']), (current.zone, current.face_down, current.known_to))
            permission = current_private_top_exile_permission(game.state, 'A', current)
            self.assertTrue(permission['color_only'])
            self.assertFalse(permission['allow_land'])
            for seat in 'BCD':
                self.assertIsNone(current_private_top_exile_permission(game.state, seat, current))
                if bottom in bottoms[:2]:
                    self.assertNotIn(current.printed_name, json.dumps(game.packet('pilot:' + seat, full=True)))
        self.priority(game, 'A')
        def actions():
            return game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        activate = next(row for row in actions() if row['id'].startswith('activate:' + mana.ref + ':'))
        paid = game.act('pilot:A', {'action_id': activate['id'], 'pay': 'auto'})
        self.assertTrue(paid.ok, paid.summary)
        creature, instant, land = (game.state.cards[card.object_id] for card in bottoms)
        ids = {row['id'] for row in actions()}
        self.assertIn('cast:' + creature.ref, ids)
        self.assertNotIn('cast:' + instant.ref, ids)
        self.assertFalse(game.engine._temporary_play_permission('A', land)['allow_land'])
        before = authoritative_state_hash(game.state)
        denied = game.act('pilot:A', {'action_id': 'cast:' + instant.ref, 'pay': 'auto'})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, 'A', creature)
        self.assertIsNone(self.resolve(game))
        arrived = game.state.cards[creature.object_id]
        self.assertEqual(('battlefield', 'A', 'B'), (arrived.zone, arrived.controller, arrived.owner))
        self.assertIsNone(current_private_top_exile_permission(game.state, 'A', arrived))
        self.replay(game, load=True)
