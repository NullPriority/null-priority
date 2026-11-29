"""Native Illusionist's Bracers timing, copy choices, and replay."""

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
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.nonmana_activation_copy import ATTACHED_ACTIVATION_COPY_CAPABILITY
from quorune.rules.nonmana_activation_copy_model import ACTIVATION_COPY_CONTEXT, ActivationCopySource
from scripts.build_test_database import build_fixture_database


class EquippedActivationCopyTests(AttachmentDamageFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'equipped-activation-copy.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/equipped-activation-copy-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Equipped activation copy witnesses', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def attach_fixture(self, game, attachment, target):
        attach_objects(game.state.cards, attachment, target, source_timestamp=attachment.zone_timestamp)

    def activate_native(self, game, seat, source, *, modal=False, **details):
        self.priority(game, seat)
        actions = game.packet(f'pilot:{seat}', full=True)['decision']['ctx']['legal']['actions']
        offer = next((entry for entry in actions if entry['id'].startswith(f'activate:{source.ref}:')
                      and (not modal or (entry.get('target_schema') or {}).get('legal_modes'))), None)
        self.assertIsNotNone(offer, actions)
        command = {'action_id': offer['id'], 'pay': 'auto', **details}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:D', command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act(f'pilot:{seat}', command)
        self.assertTrue(result.ok, result.summary)

    def copy_occurrences(self, game, bracers):
        return [item for item in game.state.stack if item.source_object_id == bracers.object_id
                and item.kind == 'triggered_ability' and ACTIVATION_COPY_CONTEXT in item.context]

    def choose_copy_targets(self, game, seat, targets, invalid):
        pending = self.resolve(game)
        self.assertEqual(('semantic.choice', [seat]), (pending.kind, pending.actors))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f'pilot:{seat}', {'action_id': 'choose', **invalid}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act(f'pilot:{seat}', {'action_id': 'choose', 'targets': targets})
        self.assertTrue(result.ok, result.summary)
        return game

    def test_opponent_activation_copies_paid_x_for_the_equipment_controller(self):
        game = self.session(1291001)
        bracers = self.add(game.engine, "Illusionist's Bracers")
        source = self.add(game.engine, 'Candelabra of Tawnos', seat='B')
        source.acquired_control_turn_count = -1
        ensoul = self.add(game.engine, 'Ensoul Artifact', seat='B')
        self.attach_fixture(game, ensoul, source)
        self.attach_fixture(game, bracers, source)
        targets = [self.add(game.engine, 'Forest', seat=seat, ref=f'land-{seat}-{index}')
                   for seat in 'AB' for index in range(2)]
        for target in targets:
            target.tapped = True
        self.ready(game, {})
        game.state.players['B'].mana_pool['C'] = 3
        self.checkpoint(game)
        self.assert_closed(game, bracers)
        self.assert_closed(game, source)
        original_targets = [target.ref for target in targets[2:]]
        copied_targets = [target.ref for target in targets[:2]]
        self.activate_native(game, 'B', source, x=2, targets=original_targets)
        original, trigger = game.state.stack
        self.assertEqual('B', original.controller)
        self.assertEqual('A', trigger.controller)
        self.assertEqual(bracers.object_id, trigger.source_object_id)
        self.assertEqual(original.ref, ActivationCopySource.from_dict(trigger.context[ACTIVATION_COPY_CONTEXT]).item().ref)
        game = self.choose_copy_targets(game, 'A', copied_targets, {'targets': copied_targets[:1]})
        copy = game.state.stack[-1]
        self.assertEqual(('activated_ability', 'A', 2, copied_targets),
                         (copy.kind, copy.controller, copy.x_value, copy.targets))
        self.assertEqual(original.ref, copy.context['copied_from_stack'])
        self.assertEqual(1, game.state.players['B'].mana_pool['C'])
        self.assertFalse(sum(game.state.players['A'].mana_pool.values()))
        self.settle(game)
        self.assertTrue(all(not game.state.cards[target.object_id].tapped for target in targets))
        self.private(game)
        self.replay(game, load=True)

    def test_named_equipment_and_equip_preserve_the_original_activation_mode(self):
        game = self.session(1291002)
        bracers = self.add(game.engine, "Illusionist's Bracers", zone='hand')
        jitte = self.add(game.engine, 'Lost Jitte')
        jitte.counters['charge'] = 1
        aura = self.add(game.engine, 'Ensoul Artifact', zone='hand')
        destroy = self.add(game.engine, 'Disenchant', zone='hand')
        original_target = self.add(game.engine, 'Forest', ref='modal-original-land')
        copy_target = self.add(game.engine, 'Forest', seat='B', ref='modal-copy-land')
        creature = self.add(game.engine, 'Grizzly Bears', seat='B')
        original_target.tapped = True
        copy_target.tapped = True
        self.ready(game, {'C': 7, 'U': 1, 'W': 1})
        self.assert_closed(game, bracers)
        self.assert_closed(game, jitte)
        self.cast(game, 'A', bracers)
        self.settle(game)
        self.attach_cast(game, aura, jitte)
        self.activate_native(game, 'A', bracers, targets=[jitte.ref])
        self.settle(game)
        self.assertEqual(jitte.object_id, game.state.cards[bracers.object_id].attached_to)
        self.activate_native(game, 'A', jitte, modal=True, modes=['mode_1'], targets=[original_target.ref])
        original = game.state.stack[0]
        self.assertEqual(['mode_1'], original.modes)
        self.cast(game, 'A', destroy, [bracers.ref])
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[bracers.object_id].zone)
        game = self.choose_copy_targets(game, 'A', [copy_target.ref], {'targets': [creature.ref]})
        copied = game.state.stack[-1]
        self.assertEqual(original.modes, copied.modes)
        self.assertEqual(original.ref, copied.context['copied_from_stack'])
        self.settle(game)
        self.assertFalse(game.state.cards[original_target.object_id].tapped)
        self.assertFalse(game.state.cards[copy_target.object_id].tapped)
        self.assertEqual(0, game.state.cards[jitte.object_id].counters.get('charge', 0))
        self.replay(game, load=True)

    def test_payment_sacrifices_of_either_role_stop_only_their_observer(self):
        for index, payer in enumerate(('equipment', 'creature', 'other')):
            with self.subTest(payer=payer):
                game = self.session(1291010 + index)
                bracers = self.add(game.engine, "Illusionist's Bracers")
                creature = self.add(game.engine, 'Arcbound Ravager')
                creature.counters['+1/+1'] = 1
                other = self.add(game.engine, 'Sol Ring')
                paid = {'equipment': bracers, 'creature': creature, 'other': other}[payer]
                self.attach_fixture(game, bracers, creature)
                self.ready(game, {})
                self.assert_closed(game, creature)
                self.activate_native(game, 'A', creature, cost_cards=[paid.ref])
                self.assertEqual('graveyard', game.state.cards[paid.object_id].zone)
                observed = self.copy_occurrences(game, bracers)
                self.assertEqual(1 if payer == 'other' else 0, len(observed))
                game = self.replay(game, load=True)
                if payer == 'other':
                    self.settle(game)
                    self.assertEqual(3, game.state.cards[creature.object_id].counters['+1/+1'])
                    self.replay(game, load=True)

    def test_equipped_mana_ability_and_unattached_nonmana_source_do_not_trigger(self):
        game = self.session(1291020)
        bracers = self.add(game.engine, "Illusionist's Bracers")
        elf = self.add(game.engine, 'Llanowar Elves')
        dealer = self.add(game.engine, 'Prodigal Sorcerer')
        for card in (elf, dealer):
            card.acquired_control_turn_count = -1
        self.attach_fixture(game, bracers, elf)
        self.ready(game, {})
        self.activate_native(game, 'A', elf)
        self.assertEqual(1, game.state.players['A'].mana_pool['G'])
        self.assertFalse(self.copy_occurrences(game, bracers))
        self.activate_native(game, 'A', dealer, targets=['B'])
        self.assertFalse(self.copy_occurrences(game, bracers))
        self.settle(game)
        self.assertEqual(39, game.state.players['B'].life)
        self.replay(game, load=True)

    def test_exact_compiler_and_runtime_require_the_equipped_occurrence(self):
        card = self.db.lookup("Illusionist's Bracers", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        for text in (card.oracle_text.replace('equipped creature', 'a creature you control'),
                     card.oracle_text.replace("isn't a mana ability", 'is a mana ability')):
            candidate = compile_oracle_card(replace(card, oracle_text=text),
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertTrue(candidate.material_residuals, text)
        game = self.session(1291030)
        source = self.add(game.engine, "Illusionist's Bracers")
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if program.event == 'ability.nonmana.activated')
        with_wrong_condition = replace(program, event_condition={'field': 'player', 'op': 'eq',
                                                                 'value': '$source.controller'})
        result = bind_semantic_program_runtime(with_wrong_condition, capability_registry=self.registry,
                                               profile='commander_review')
        self.assertFalse(result['strict'])
        self.assertIn(ATTACHED_ACTIVATION_COPY_CAPABILITY, program.capability_dependencies)
