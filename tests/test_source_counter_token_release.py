"""Replicating Ring uses the resolved night count and a native snow-token ability."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from attachment_damage_fixture import AttachmentDamageFixture
from common import ROOT
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_counter_token_release import CAPABILITY
from scripts.build_test_database import build_fixture_database


class SourceCounterTokenReleaseTests(AttachmentDamageFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'source-night-counter-release.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/source-counter-token-release-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Night-counter release witnesses', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def ring(self, game, count):
        ring = self.add(game.engine, 'Replicating Ring')
        if count:
            ring.counters['night'] = count
        return ring

    def pending_upkeep(self, game, source):
        self.ready(game, {})
        self.assert_closed(game, source)
        self.assertFalse(self.tokens(game))
        self.step(game, 'A', 'beginning', 'upkeep')
        self.until(game, lambda s: any(item.source_object_id == source.object_id and item.kind == 'triggered_ability'
                                       for item in s.state.stack))
        self.assertEqual(('A', 'upkeep'), (game.state.active_player, game.state.step))

    def tokens(self, game):
        return [card for card in game.state.cards.values() if card.zone == 'battlefield' and card.is_token]

    def assert_snow_tokens(self, game, count):
        tokens = self.tokens(game)
        self.assertEqual(count, len(tokens))
        self.assertEqual(count, len({card.logical_object_id for card in tokens}))
        for card in tokens:
            self.assertEqual(('Replicated Ring', 'A'), (card.printed_name, card.controller))
            data = game.engine._effective_card_data(card)
            types, _subtypes, supertypes = type_parts(data['type_line'])
            self.assertEqual({'artifact'}, types)
            self.assertIn('snow', supertypes)
            self.assertFalse(data.get('colors'))
        return tokens

    def add_color(self, game, source, color):
        self.priority(game, 'A')
        legal = game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action, = (row for row in legal if row['id'].startswith(f'activate:{source.ref}:'))
        before = authoritative_state_hash(game.state)
        invalid = game.act('pilot:A', {'action_id': action['id'], 'mana_output': {'C': 1}})
        self.assertFalse(invalid.ok, invalid.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        outcome = game.act('pilot:A', {'action_id': action['id'], 'mana_output': {color: 1}})
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertEqual(1, game.state.players['A'].mana_pool[color])
        self.assertEqual(1, game.engine._snow_mana_pool('A', None)[color])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual('battlefield', game.state.cards[source.object_id].zone)

    def test_below_threshold_retains_night_counters_and_original_snow_mana(self):
        game = self.session(1301001)
        source = self.ring(game, 0)
        self.pending_upkeep(game, source)
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual({'night': 1}, dict(game.state.cards[source.object_id].counters))
        self.assertFalse(self.tokens(game))
        self.add_color(game, source, 'R')
        self.private(game)
        self.replay(game, load=True)

    def test_threshold_clears_only_night_counters_and_creates_eight_snow_mana_sources(self):
        game = self.session(1301002)
        source = self.ring(game, 7)
        source.counters['charge'] = 2
        golem = self.add(game.engine, 'Icehide Golem', zone='hand')
        self.pending_upkeep(game, source)
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual({'charge': 2}, dict(game.state.cards[source.object_id].counters))
        token = self.assert_snow_tokens(game, 8)[0]
        self.until(game, lambda s: s.state.phase == 'precombat_main'
                   and s.state.pending_decision is not None and s.state.pending_decision.kind == 'priority')
        self.add_color(game, token, 'U')
        self.cast(game, 'A', golem)
        self.assertEqual(('U',), tuple(game.state.stack[-1].mana_colors_spent))
        self.assertEqual(0, game.state.players['A'].mana_pool['U'])
        self.settle(game)
        self.assertEqual('battlefield', game.state.cards[golem.object_id].zone)
        self.assert_snow_tokens(game, 8)
        self.private(game)
        self.replay(game, load=True)

    def test_actual_counter_replacement_changes_threshold_and_token_quantity(self):
        for index, (initial, replacement, count) in enumerate((
                (6, 'Doubling Season', 16), (9, 'Solemnity', 8))):
            with self.subTest(replacement=replacement):
                game = self.session(1301010 + index)
                source = self.ring(game, initial)
                observer = self.add(game.engine, replacement)
                self.assert_closed(game, observer)
                self.pending_upkeep(game, source)
                self.assertEqual(initial, game.state.cards[source.object_id].counters['night'])
                self.assertFalse(self.tokens(game))
                game = self.replay(game, load=True)
                self.settle(game)
                self.assertNotIn('night', game.state.cards[source.object_id].counters)
                self.assert_snow_tokens(game, count)
                self.replay(game, load=True)

    def test_departure_after_the_trigger_uses_the_original_count_and_never_resets_reentry(self):
        game = self.session(1301020)
        source = self.ring(game, 7)
        aura = self.add(game.engine, 'Ensoul Artifact')
        attach_objects(game.state.cards, aura, source, source_timestamp=aura.zone_timestamp)
        bastion = self.add(game.engine, "Karn's Bastion")
        blink = self.add(game.engine, 'Flicker of Fate', zone='hand')
        for index in range(6):
            self.add(game.engine, 'Plains', ref=f'flicker-payment-{index}')
        self.pending_upkeep(game, source)
        original = source.logical_object_id
        self.priority(game, 'A')
        actions = game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action, = (row for row in actions if row['id'].startswith(f'activate:{bastion.ref}:')
                   and 'proliferate' in row['label'].casefold())
        result = game.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('semantic.choice', self.resolve(game).kind)
        result = game.act('pilot:A', {'action_id': 'choose', 'objects': [source.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual({'night': 8}, dict(game.state.cards[source.object_id].counters))
        self.assertFalse(self.tokens(game))
        self.cast(game, 'A', blink, [source.ref])
        self.resolve_top(game)
        live = game.state.cards[source.object_id]
        self.assertEqual('battlefield', live.zone)
        self.assertNotEqual(original, live.logical_object_id)
        self.assertFalse(live.counters)
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertFalse(game.state.cards[source.object_id].counters)
        self.assert_snow_tokens(game, 8)
        self.private(game)
        self.replay(game, load=True)

    def test_whole_shape_requires_upkeep_and_the_fixed_snow_definition(self):
        record = self.db.lookup('Replicating Ring', fuzzy=False)
        for text in (record.oracle_text.replace('eight or more', 'seven or more'),
                     record.oracle_text.replace('colorless snow artifact', 'colorless artifact'),
                     record.oracle_text.replace('your upkeep', 'each upkeep')):
            candidate = compile_oracle_card(replace(record, oracle_text=text),
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertTrue(candidate.material_residuals, text)
        game = self.session(1301030)
        source = self.ring(game, 0)
        self.assert_closed(game, source)
        upkeep, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                   if program.event == 'step.begin')
        self.assertIn(CAPABILITY, upkeep.capability_dependencies)
        deps = tuple(dependency for dependency in upkeep.capability_dependencies if dependency != CAPABILITY)
        reduced = replace(upkeep, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile='commander_review')
        self.assertIn('capability:undeclared_runtime_dependency:' + CAPABILITY, binding['blockers'])
