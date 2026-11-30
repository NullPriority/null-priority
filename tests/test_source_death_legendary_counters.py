"""Aerith copies the dying incarnation's counters to the live legendary cohort."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from attachment_damage_fixture import AttachmentDamageFixture
from common import ROOT
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.named_card_copy import NAMES as GARTH_NAMES
from quorune.rules.source_death_legendary_counters import CAPABILITY
from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT
from scripts.build_test_database import build_fixture_database


class SourceDeathLegendaryCountersTests(AttachmentDamageFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        fixture_dir = ROOT / 'tests/fixtures'
        path = Path(cls.temporary.name) / 'source-death-legendary-counters.sqlite3'
        bound = fixture_dir / 'bound-effect-program-cards.json'
        # Disenchant already has a row in the bound fixture.
        owned_ids = {card['oracle_id'] for card in json.loads(bound.read_bytes())['cards']}
        required = set(GARTH_NAMES.values()) - owned_ids
        subset = json.loads((fixture_dir / 'distinct-named-card-copy-cards.json').read_bytes())
        subset['cards'] = [card for card in subset['cards'] if card['oracle_id'] in required]
        subset['rulings'] = [ruling for ruling in subset.get('rulings', []) if ruling['oracle_id'] in required]
        if {card['oracle_id'] for card in subset['cards']} != required:
            raise AssertionError("The named-copy fixture must supply every missing Garth choice")
        named_copies = path.with_name('garth-named-copy-subset.json')
        named_copies.write_text(json.dumps(subset), encoding='utf-8')
        build_fixture_database([bound, named_copies, fixture_dir / 'source-death-legendary-counters-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Aerith death witness', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def aerith(self, game, *, seat='A', plus=2):
        source = self.add(game.engine, 'Aerith Gainsborough', seat=seat)
        if plus:
            source.counters['+1/+1'] = plus
        return source

    def death_trigger(self, game, source):
        matching = [item for item in game.state.stack if item.source_object_id == source.object_id
                    and item.kind == 'triggered_ability' and item.context.get('event') == 'creature.dies'
                    and item.semantic_key.startswith(source.oracle_id + ':')]
        trigger, = matching
        return trigger

    def sealed_counters(self, trigger):
        return trigger.context[SCALAR_REFERENCE_CONTEXT]['source']['counters']

    def plus(self, game, card, amount):
        self.assertEqual(amount, game.state.cards[card.object_id].counters.get('+1/+1', 0))

    def test_independent_life_gain_and_current_legendary_creature_cohort(self):
        game = self.session(1341001)
        source = self.aerith(game)
        source.counters['charge'] = 4
        gain = self.add(game.engine, 'Swords to Plowshares', zone='hand')
        victim = self.add(game.engine, 'Grizzly Bears', ref='life-gain-permanent')
        ordinary = self.add(game.engine, 'Grizzly Bears', ref='nonlegendary-creature')
        legendary = self.add(game.engine, 'Isamaru, Hound of Konda')
        second = self.add(game.engine, 'Yargle and Multani')
        noncreature = self.add(game.engine, 'Mox Amber')
        borrowed = self.add(game.engine, 'Garth One-Eye', seat='B')
        game.engine.change_control(borrowed.object_id, 'A', reason='Borrowed legendary recipient fixture')
        blink = self.add(game.engine, 'Flicker of Fate', zone='hand')
        kill = self.add(game.engine, 'Go for the Throat', zone='hand')
        self.ready(game, {'W': 2, 'C': 2, 'B': 1})
        self.assert_closed(game, source)
        self.assertIn('lifelink', game.engine._combat_keywords(source))
        self.cast(game, 'A', gain, [victim.ref])
        self.settle(game)
        self.assertEqual(42, game.state.players['A'].life)
        self.plus(game, source, 3)
        self.cast(game, 'A', kill, [source.ref])
        self.resolve_top(game)
        trigger = self.death_trigger(game, source)
        self.assertEqual(('A', {'+1/+1': 3, 'charge': 4}),
                         (trigger.controller, dict(self.sealed_counters(trigger))))
        self.assertFalse(trigger.targets)
        self.cast(game, 'A', blink, [borrowed.ref])
        self.resolve_top(game)
        self.assertEqual('B', game.state.cards[borrowed.object_id].controller)
        game = self.replay(game, load=True)
        self.settle(game)
        for recipient in (legendary, second):
            self.plus(game, recipient, 3)
            self.assertNotIn('charge', game.state.cards[recipient.object_id].counters)
        for excluded in (ordinary, noncreature, borrowed):
            self.plus(game, excluded, 0)
        self.private(game)
        self.replay(game, load=True)

    def test_legal_live_cohort_uses_independent_replacement_for_each_recipient(self):
        game = self.session(1341002)
        source = self.aerith(game, plus=3)
        first = self.add(game.engine, 'Isamaru, Hound of Konda')
        second = self.add(game.engine, 'Yargle and Multani')
        foreign = self.add(game.engine, 'Garth One-Eye', seat='B')
        effect = self.add(game.engine, 'Doubling Season')
        kill = self.add(game.engine, 'Go for the Throat', zone='hand')
        self.ready(game, {'B': 1, 'C': 1})
        self.assert_closed(game, source)
        self.assert_closed(game, effect)
        self.cast(game, 'A', kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual(3, self.sealed_counters(self.death_trigger(game, source))['+1/+1'])
        game = self.replay(game, load=True)
        self.settle(game)
        self.plus(game, first, 6)
        self.plus(game, second, 6)
        self.plus(game, foreign, 0)
        self.replay(game, load=True)

    def test_blink_before_death_leaves_a_zero_count_and_no_counter_events(self):
        game = self.session(1341003)
        source = self.aerith(game)
        ally = self.add(game.engine, 'Isamaru, Hound of Konda')
        blink = self.add(game.engine, 'Flicker of Fate', zone='hand')
        kill = self.add(game.engine, 'Go for the Throat', zone='hand')
        self.ready(game, {'C': 2, 'W': 1, 'B': 1})
        old_identity = source.logical_object_id
        self.cast(game, 'A', blink, [source.ref])
        self.settle(game)
        self.assertNotEqual(old_identity, game.state.cards[source.object_id].logical_object_id)
        self.cast(game, 'A', kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual({}, dict(self.sealed_counters(self.death_trigger(game, source))))
        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.settle(game)
        self.plus(game, ally, 0)
        self.assertFalse(any(event.code == 'counter.add' for event in game.state.events[start:]))
        self.replay(game, load=True)

    def test_actual_control_and_reentry_keep_the_old_counter_amount(self):
        for index, owner in enumerate(('A', 'B')):
            with self.subTest(owner=owner):
                game = self.session(1341010 + index)
                source = self.aerith(game, seat=owner, plus=3)
                ally = self.add(game.engine, 'Isamaru, Hound of Konda')
                foreign = self.add(game.engine, 'Garth One-Eye', seat='B')
                theft = self.add(game.engine, 'Act of Treason', zone='hand') if owner == 'B' else None
                feign = self.add(game.engine, 'Feign Death', zone='hand')
                kill = self.add(game.engine, 'Go for the Throat', zone='hand')
                self.ready(game, {'R': 1, 'B': 2, 'C': 3})
                if theft is not None:
                    self.cast(game, 'A', theft, [source.ref])
                    self.settle(game)
                self.assertEqual('A', game.state.cards[source.object_id].controller)
                self.cast(game, 'A', feign, [source.ref])
                self.settle(game)
                original = source.logical_object_id
                self.cast(game, 'A', kill, [source.ref])
                self.resolve_top(game)
                self.assertEqual('trigger.order', game.state.pending_decision.kind)
                batch, = game.state.pending_trigger_batches
                group, = batch.groups
                self.assertEqual('A', group.controller)
                dying = next(item for item in group.items
                             if item.payload['semantic_key'].startswith(source.oracle_id + ':'))
                returning = next(item for item in group.items if item.ref != dying.ref)
                result = game.act('pilot:A', {'action_id': 'order', 'triggers': [dying.ref, returning.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(returning.ref, game.state.stack[-1].ref)
                self.resolve_top(game)
                returned = game.state.cards[source.object_id]
                self.assertEqual(('battlefield', owner), (returned.zone, returned.controller))
                self.assertNotEqual(original, returned.logical_object_id)
                self.plus(game, source, 1)
                trigger = self.death_trigger(game, source)
                self.assertEqual('A', trigger.controller)
                self.assertEqual(3, self.sealed_counters(trigger)['+1/+1'])
                game = self.replay(game, load=True)
                self.settle(game)
                self.plus(game, ally, 3)
                self.plus(game, foreign, 0)
                self.plus(game, source, 4 if owner == 'A' else 1)
                self.replay(game, load=True)

    def test_lethal_opposing_counters_do_not_erase_the_death_snapshot(self):
        game = self.session(1341020)
        source = self.aerith(game, plus=2)
        large = self.add(game.engine, 'Yargle and Multani')
        zenith = self.add(game.engine, "Black Sun's Zenith", zone='hand')
        self.ready(game, {'B': 2, 'C': 5})
        self.assert_closed(game, zenith)
        self.priority(game, 'A')
        result = game.act('pilot:A', {'action_id': f'cast:{zenith.ref}', 'x': 5, 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[source.object_id].zone)
        saved = self.sealed_counters(self.death_trigger(game, source))
        self.assertEqual((2, 5), (saved['+1/+1'], saved['-1/-1']))
        self.assertEqual(5, game.state.cards[large.object_id].counters['-1/-1'])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual({'-1/-1': 3}, dict(game.state.cards[large.object_id].counters))
        self.replay(game, load=True)

    def test_exact_holder_rejects_other_event_and_counter_shapes(self):
        record = self.db.lookup('Aerith Gainsborough', fuzzy=False)
        for text in (record.oracle_text.replace('each legendary creature', 'each creature'),
                     record.oracle_text.replace('number of +1/+1 counters', 'number of charge counters'),
                     record.oracle_text.replace('Aerith Gainsborough dies', 'Aerith Gainsborough enters')):
            candidate = compile_oracle_card(replace(record, oracle_text=text),
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertFalse(any(CAPABILITY in node.capability_dependencies for face in candidate.faces for node in face.nodes))
        game = self.session(1341030)
        source = self.aerith(game)
        self.assert_closed(game, source)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == 'creature.dies.self')
        invalid = bind_semantic_program_runtime(replace(program, event='step.begin'),
            capability_registry=self.registry, profile='commander_review')
        self.assertFalse(invalid['strict'])
        deps = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        reduced = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile='commander_review')
        self.assertIn('capability:undeclared_runtime_dependency:' + CAPABILITY, binding['blockers'])
