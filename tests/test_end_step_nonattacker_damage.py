"""Kratos reads declared attack incarnations and live end-step creature control."""

from dataclasses import replace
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
from quorune.rules.end_step_nonattacker_damage import CAPABILITY
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT
from quorune.turn_history import current_turn_history_events
from scripts.build_test_database import build_fixture_database


class EndStepNonattackerDamageTests(AttachmentDamageFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'end-step-nonattacker-damage.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/end-step-nonattacker-damage-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Kratos end-step witness', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def kratos(self, game):
        return self.add(game.engine, 'Kratos, God of War')

    def trigger(self, game, source, seat):
        self.until(game, lambda s: any(
            item.source_object_id == source.object_id and item.context.get('step') == 'end_step'
            for item in s.state.stack
        ))
        item, = (item for item in game.state.stack
                 if item.source_object_id == source.object_id and item.context.get('step') == 'end_step')
        self.assertEqual(('A', seat, []), (item.controller, item.context.get('player'), item.targets))
        return item

    def declared(self, game):
        return {event.object_incarnation for event in current_turn_history_events(
            game.state.turn_history, turn_sequence=game.state.turn_sequence, kind='creature_attacked',
        )}

    def test_live_control_reentry_attacking_entry_and_next_turn_reset(self):
        game = self.session(1391001)
        source = self.kratos(game)
        captain = self.add(game.engine, 'Preeminent Captain')
        attacker = self.add(game.engine, 'Grizzly Bears', ref='reentering-attacker')
        soldier = self.add(game.engine, 'Vicious Conquistador', zone='hand')
        borrowed = self.add(game.engine, 'Grizzly Bears', seat='B', ref='borrowed-nonattacker')
        blink_attacker = self.add(game.engine, 'Flicker of Fate', zone='hand', ref='blink-declared-attacker')
        blink_borrowed = self.add(game.engine, 'Flicker of Fate', zone='hand', ref='blink-borrowed-nonattacker')
        borrow_for_a = self.add(game.engine, 'Act of Treason', zone='hand', ref='borrow-for-a')
        borrow_for_b = self.add(game.engine, 'Act of Treason', seat='B', zone='hand', ref='borrow-for-b')
        for index in range(4):
            self.add(game.engine, 'Plains', ref=f'a-plains-{index}')
        for seat in 'AB':
            for index in range(3):
                self.add(game.engine, 'Mountain', seat=seat, ref=f'{seat}-mountain-{index}')
        self.ready(game, {})
        self.assert_closed(game, source)
        self.assertIn('double strike', game.engine._combat_keywords(source))
        self.assertIn('haste', game.engine._combat_keywords(captain))
        self.attack(game, [(captain, 'C'), (attacker, 'C')])
        self.assertEqual('semantic.choice', self.resolve(game).kind)
        result = game.act('pilot:A', {'action_id': 'choose', 'card': soldier.ref})
        self.assertTrue(result.ok, result.summary)
        result = game.act('pilot:A', {'action_id': 'choose', 'choice': 'C'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('C', game.state.combat.attackers[soldier.object_id])
        captain_id = captain.logical_object_id
        old_attacker = attacker.logical_object_id
        self.assertEqual({captain_id, old_attacker}, self.declared(game))
        self.until(game, lambda s: s.state.phase == 'postcombat_main')
        self.cast(game, 'A', blink_attacker, [attacker.ref])
        self.settle(game)
        new_attacker = game.state.cards[attacker.object_id].logical_object_id
        self.assertNotEqual(old_attacker, new_attacker)
        self.assertNotIn(new_attacker, self.declared(game))
        self.cast(game, 'A', borrow_for_a, [borrowed.ref])
        self.settle(game)
        self.assertEqual('A', game.state.cards[borrowed.object_id].controller)
        self.trigger(game, source, 'A')
        self.cast(game, 'A', blink_borrowed, [borrowed.ref])
        self.resolve_top(game)
        self.assertEqual('B', game.state.cards[borrowed.object_id].controller)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(37, game.state.players['A'].life)
        self.assertEqual(40, game.state.players['B'].life)
        previous_turn = game.state.turn_sequence
        self.finish_turn(game)
        self.assertEqual('B', game.state.active_player)
        self.until(game, lambda s: s.state.active_player == 'B' and s.state.phase == 'precombat_main')
        self.assertGreater(game.state.turn_sequence, previous_turn)
        self.assertFalse(self.declared(game))
        self.cast(game, 'B', borrow_for_b, [captain.ref])
        self.settle(game)
        self.assertEqual(captain_id, game.state.cards[captain.object_id].logical_object_id)
        self.assertEqual('B', game.state.cards[captain.object_id].controller)
        self.trigger(game, source, 'B')
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(38, game.state.players['B'].life)
        self.assertEqual(37, game.state.players['A'].life)
        self.private(game)
        self.replay(game, load=True)

    def test_other_player_end_step_uses_departed_source_and_ordinary_prevention(self):
        game = self.session(1391002)
        source = self.kratos(game)
        original = source.logical_object_id
        healer = self.add(game.engine, 'Samite Healer', seat='B')
        healer.acquired_control_turn_count = -1
        self.add(game.engine, 'Grizzly Bears', seat='B')
        self.add(game.engine, 'Llanowar Elves', seat='B')
        self.add(game.engine, 'Swamp', seat='B')
        self.add(game.engine, 'Forest', seat='B')
        kill = self.add(game.engine, 'Go for the Throat', seat='B', zone='hand')
        self.ready(game, {})
        self.assert_closed(game, source)
        self.assert_closed(game, healer)
        self.step(game, 'B', 'ending', 'end_step')
        self.trigger(game, source, 'B')
        self.activate(game, 'B', healer, ['B'])
        self.resolve_top(game)
        self.cast(game, 'B', kill, [source.ref])
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[source.object_id].zone)
        pending = self.trigger(game, source, 'B')
        self.assertEqual(original, pending.context[SOURCE_DAMAGE_CONTEXT]['logical_object_id'])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(38, game.state.players['B'].life)
        self.assertEqual(40, game.state.players['A'].life)
        self.replay(game, load=True)

    def test_empty_current_cohort_resolves_without_a_damage_event(self):
        game = self.session(1391003)
        source = self.kratos(game)
        self.ready(game, {})
        self.step(game, 'B', 'ending', 'end_step')
        self.trigger(game, source, 'B')
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(40, game.state.players['B'].life)
        self.assertEqual((), tuple(current_turn_history_events(
            game.state.turn_history, turn_sequence=game.state.turn_sequence, kind='player_damaged',
        )))
        self.replay(game, load=True)

    def test_trigger_and_cohort_must_use_the_printed_occurrence(self):
        record = self.db.lookup('Kratos, God of War', fuzzy=False)
        for text in (record.oracle_text.replace("each player's end step", 'your end step'),
                     record.oracle_text.replace("didn't attack", 'attacked'),
                     record.oracle_text.replace('creatures that player controls', 'creatures you control')):
            candidate = compile_oracle_card(replace(record, oracle_text=text),
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertFalse(any(CAPABILITY in node.capability_dependencies
                                 for face in candidate.faces for node in face.nodes))
        game = self.session(1391040)
        source = self.kratos(game)
        self.assert_closed(game, source)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == 'step.begin')
        deps = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        reduced = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile='commander_review')
        self.assertIn('capability:undeclared_runtime_dependency:' + CAPABILITY, binding['blockers'])
