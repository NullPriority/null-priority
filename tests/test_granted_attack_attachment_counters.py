"""Animal Friend's original providers, live attachments, and post-entry counters."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from attachment_damage_fixture import AttachmentDamageFixture
from common import ROOT
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.created_token_counter_model import ATTACHMENT_COUNT_COUNTER_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.granted_attack_attachment_counters import ATTACK_ATTACHMENT_CONTEXT
from scripts.build_test_database import build_fixture_database


class GrantedAttackAttachmentCounterTests(AttachmentDamageFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'granted-attack-attachment.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/granted-attack-attachment-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Granted attack attachment witnesses', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def attach_fixture(self, game, attachment, body):
        attach_objects(game.state.cards, attachment, body, source_timestamp=attachment.zone_timestamp)

    def attacker(self, game, name='Grizzly Bears'):
        body = self.add(game.engine, name)
        body.acquired_control_turn_count = -1
        return body

    def attached_attack_items(self, game):
        return [item for item in game.state.stack if ATTACK_ATTACHMENT_CONTEXT in item.context]

    def squirrels(self, game):
        squirrels = [card for card in game.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual(len(squirrels), len({card.logical_object_id for card in squirrels}))
        for squirrel in squirrels:
            data = game.engine._copyable_characteristics(squirrel)
            self.assertEqual(('1', '1'), (str(data['power']), str(data['toughness'])))
            self.assertEqual(['G'], list(data['colors']))
            self.assertIn('squirrel', data['type_line'].casefold())
            self.assertEqual('A', squirrel.controller)
        return squirrels

    def test_cast_aura_creates_an_ordinary_squirrel_without_counting_itself(self):
        game = self.session(1221001)
        body = self.attacker(game)
        aura = self.add(game.engine, 'Animal Friend', zone='hand')
        self.ready(game, {'C': 1, 'G': 1})
        self.assert_closed(game, aura)
        self.attach_cast(game, aura, body)
        self.attack_for(game, 'A', [(body, 'B')])
        item, = self.attached_attack_items(game)
        binding = item.context[ATTACK_ATTACHMENT_CONTEXT]
        self.assertEqual(body.logical_object_id, binding['attacker']['logical_object_id'])
        self.assertEqual(aura.logical_object_id, binding['grantor']['logical_object_id'])
        self.assertFalse(item.targets)
        game = self.replay(game, load=True)
        self.settle(game)
        squirrel, = self.squirrels(game)
        self.assertFalse(squirrel.counters)
        self.private(game)
        self.replay(game, load=True)

    def test_each_grant_survives_and_excludes_only_its_own_aura_after_removal(self):
        game = self.session(1221002)
        body = self.attacker(game)
        removed = self.add(game.engine, 'Animal Friend', ref='removed-grantor')
        remaining = self.add(game.engine, 'Animal Friend', ref='remaining-grantor')
        equipment = self.add(game.engine, 'Bonesplitter')
        resonator = self.add(game.engine, 'Strionic Resonator')
        disenchant = self.add(game.engine, 'Disenchant', seat='B', zone='hand')
        for seat in 'AB':
            self.add(game.engine, 'Plains', seat=seat, ref=f'first-plains-{seat}')
            self.add(game.engine, 'Plains', seat=seat, ref=f'second-plains-{seat}')
        for attachment in (removed, remaining, equipment):
            self.attach_fixture(game, attachment, body)
        self.ready(game, {})
        self.attack(game, [(body, 'B')])
        grants = self.attached_attack_items(game)
        self.assertEqual({removed.object_id, remaining.object_id},
                         {item.context[ATTACK_ATTACHMENT_CONTEXT]['grantor']['object_id'] for item in grants})
        self.assertEqual(2, len(grants))
        self.cast(game, 'B', disenchant, [removed.ref])
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[removed.object_id].zone)
        self.assertTrue(all(item.context[ATTACK_ATTACHMENT_CONTEXT]['last_known'] is None for item in grants))
        original = next(item for item in grants
                        if item.context[ATTACK_ATTACHMENT_CONTEXT]['grantor']['object_id'] == removed.object_id)
        self.activate(game, 'A', resonator, [original.ref])
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual('triggered_ability', copied.kind)
        self.assertEqual(original.ref, copied.context['copied_from_stack'])
        self.assertEqual(original.context[ATTACK_ATTACHMENT_CONTEXT], copied.context[ATTACK_ATTACHMENT_CONTEXT])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual([1, 2, 2], sorted(card.counters['+1/+1'] for card in self.squirrels(game)))
        self.private(game)
        self.replay(game, load=True)

    def test_original_attacker_lki_and_actual_token_replacements_after_one_one_entry(self):
        game = self.session(1221003)
        body = self.attacker(game, 'Centaur Courser')
        aura = self.add(game.engine, 'Animal Friend')
        equipment = self.add(game.engine, 'Bonesplitter', ref='remaining-equipment')
        gone = self.add(game.engine, 'Bonesplitter', ref='destroyed-equipment')
        self.add(game.engine, 'Doubling Season')
        observer = self.add(game.engine, 'Generic Small Entry Observer')
        blink = self.add(game.engine, 'Flicker of Fate', zone='hand')
        disenchant = self.add(game.engine, 'Disenchant', seat='B', zone='hand')
        for seat in 'AB':
            self.add(game.engine, 'Plains', seat=seat, ref=f'first-plains-{seat}')
            self.add(game.engine, 'Plains', seat=seat, ref=f'second-plains-{seat}')
        for attachment in (aura, equipment, gone):
            self.attach_fixture(game, attachment, body)
        self.ready(game, {})
        self.attack_for(game, 'A', [(body, 'B')])
        original = body.logical_object_id
        self.cast(game, 'B', disenchant, [gone.ref])
        self.resolve_top(game)
        self.cast(game, 'A', blink, [body.ref])
        self.resolve_top(game)
        current = game.state.cards[body.object_id]
        self.assertEqual('battlefield', current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.assertFalse(current.attachments)
        trigger, = self.attached_attack_items(game)
        pinned = trigger.context[ATTACK_ATTACHMENT_CONTEXT]['last_known']
        self.assertEqual({aura.object_id, equipment.object_id}, {row['object_id'] for row in pinned})
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([2, 2], sorted(card.counters['+1/+1'] for card in self.squirrels(game)))
        if game.state.pending_decision.kind == 'trigger.order':
            refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            self.assertEqual(2, len(refs))
            result = game.act('pilot:A', {'action_id': 'order', 'triggers': refs})
            self.assertTrue(result.ok, result.summary)
        entry_triggers = [item for item in game.state.stack if item.source_object_id == observer.object_id]
        self.assertEqual(2, len(entry_triggers), 'Entry observer sees power 1 before counters make it 3')
        self.private(game)
        self.replay(game, load=True)

    def test_closed_provider_grammar_rejects_foreign_name_and_wrong_trigger(self):
        card = self.db.lookup('Animal Friend', fuzzy=False)
        mutations = (
            card.oracle_text.replace('other than Animal Friend', 'other than Bonesplitter'),
            card.oracle_text.replace('this creature attacks', 'this creature blocks'),
            card.oracle_text.replace('1/1 green Squirrel', '2/2 green Squirrel'),
        )
        for text in mutations:
            result = compile_oracle_card(replace(card, oracle_text=text),
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertTrue(result.material_residuals, text)
        game = self.session(1221005)
        aura = self.add(game.engine, 'Animal Friend', zone='hand')
        program, = (program for program in game.engine.semantics.programs_for_oracle(aura.oracle_id)
                    if program.event == 'creature.attacks')
        without_grant = dict(program.provenance)
        del without_grant['granted_only']
        for mutated in (replace(program, event_condition=None), replace(program, provenance=without_grant)):
            binding = bind_semantic_program_runtime(
                mutated, capability_registry=self.registry, profile='commander_review',
            )
            self.assertFalse(binding['strict'])
        dependencies = tuple(cap for cap in program.capability_dependencies
                             if cap != ATTACHMENT_COUNT_COUNTER_CAPABILITY)
        reduced = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(
            reduced, capability_registry=self.registry, profile='commander_review',
        )
        self.assertIn('capability:undeclared_runtime_dependency:' + ATTACHMENT_COUNT_COUNTER_CAPABILITY,
                      binding['blockers'])

    def test_phased_attacker_uses_its_last_observable_attachments(self):
        game = self.session(1221004)
        body = self.attacker(game, 'Blink Dog')
        aura = self.add(game.engine, 'Animal Friend')
        equipment = self.add(game.engine, 'Bonesplitter')
        for index in range(4):
            self.add(game.engine, 'Plains', ref=f'phase-payment-{index}')
        for attachment in (aura, equipment):
            self.attach_fixture(game, attachment, body)
        self.ready(game, {})
        self.attack_for(game, 'A', [(body, 'B')])
        self.activate(game, 'A', body)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[body.object_id].phased_out)
        trigger, = self.attached_attack_items(game)
        pinned = trigger.context[ATTACK_ATTACHMENT_CONTEXT]['last_known']
        self.assertEqual({aura.object_id, equipment.object_id}, {row['object_id'] for row in pinned})
        game = self.replay(game, load=True)
        self.settle(game)
        squirrel, = self.squirrels(game)
        self.assertEqual({'+1/+1': 1}, dict(squirrel.counters))
        self.replay(game, load=True)
