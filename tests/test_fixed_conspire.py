from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Pinned CR 702.78: disjoint tap pairs and one copy trigger per paid instance."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT
from quorune.carddb import CardDatabase, CardRecord
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.conspire_model import FixedConspireSpec, CONSPIRE_CAPABILITY, validate_conspire_fact
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
import test_spree_mode_costs as actions
import test_self_public_zone_casting as zone_actions


FIXTURE = ROOT / 'tests/fixtures/fixed-conspire-cards.json'


class FixedConspireModelCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def record(self, keyword='Conspire', body='Destroy target artifact or enchantment.', **changes):
        return replace(CardRecord(oracle_id='fixture:conspire-boundary', name='Conspire Witness',
            mana_cost='{1}{G}', mana_value=2, type_line='Sorcery', oracle_text=body + '\n' + keyword,
            power=None, toughness=None, loyalty=None, defense=None, colors=('G',), color_identity=('G',),
            keywords=('Conspire',), produced_mana=(), layout='normal', released_at=None,
            legalities={'commander': 'legal'}, faces=(), raw={}), **changes)

    def compile(self, record=None, registry=None):
        return compile_oracle_card(record or self.record(), capability_registry=registry or self.registry,
            capability_profile='commander_review')

    def test_conspire_spec_and_paid_pair_have_closed_distinct_incarnations(self):
        spec = FixedConspireSpec('front:conspire:line:2')
        self.assertEqual(spec, FixedConspireSpec.from_dict(spec.to_dict()))
        rows = [{'ref': 'R1', 'logical_object_id': 'object:1@0'}, {'ref': 'R2', 'logical_object_id': 'object:2@0'}]
        fact = spec.payment_fact(rows)
        rows[0]['ref'] = 'changed'
        self.assertEqual('R1', fact['objects'][0]['ref'])
        for change in ({'schema_version': True}, {'instance_id': ''}, {'extra': 1}):
            with self.assertRaises(ValueError):
                FixedConspireSpec.from_dict({**spec.to_dict(), **change})
        for change in ({'schema_version': True}, {'objects': []}, {'objects': [fact['objects'][0]] * 2},
                {'objects': [{'ref': 'R1', 'logical_object_id': True}, fact['objects'][1]]}, {'extra': 1}):
            with self.assertRaises(ValueError):
                validate_conspire_fact({**fact, **change})

    def test_conspire_source_span_handler_and_unsupported_payment_combinations(self):
        from quorune.semantic_runtime.conspire import FixedConspireHandler
        record = self.record()
        ir = self.compile(record)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[-1]
        self.assertEqual('Conspire', node.text)
        self.assertEqual(record.oracle_text.index('Conspire'), node.span.start)
        self.assertIn(CONSPIRE_CAPABILITY, node.capability_dependencies)
        handler = FixedConspireHandler()
        self.assertEqual('front:conspire:line:2', handler.validate(node.handlers[0]).instance_id)
        for field, value in [('schema_version', True), ('requires_complete_card_program', False), ('extra', 1)]:
            with self.assertRaises(SemanticNodeError):
                handler.validate({**node.handlers[0], field: value})
        for keyword in ('Conspire {2}', 'Conspire\nConspire {2}', 'Convoke\nConspire', 'Replicate {G}\nConspire'):
            self.assertNotEqual('exact', self.compile(self.record(keyword=keyword)).status)
        for change in ({'type_line': 'Creature — Wizard', 'power': '2', 'toughness': '2'},
                {'mana_cost': '{X}{G}'}, {'oracle_text': 'Invent an unrepresented sibling.\nConspire'}):
            self.assertNotEqual('exact', self.compile(self.record(**change)).status)
        registry = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        for capability in (CONSPIRE_CAPABILITY, 'target.revalidate_resolution', 'trigger.placement.apnap'):
            changed = deepcopy(registry)
            next(row for row in changed['capabilities'] if row['id'] == capability).update(status='blocked', blockers=['Conspire owner withdrawn'])
            self.assertNotEqual('exact', self.compile(registry=CapabilityRegistry(changed)).status)

    def test_printed_conspire_instances_preserve_distinct_lines_and_admission_boundary(self):
        record = self.record(keyword='Conspire\nConspire')
        registry = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        conspire = next(row for row in registry['capabilities'] if row['id'] == CONSPIRE_CAPABILITY)
        conspire['version'] = 1
        self.assertNotEqual('exact', self.compile(record, registry=CapabilityRegistry(registry)).status)
        ir = self.compile(record)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        nodes = [node for node in ir.faces[0].nodes if node.text == 'Conspire']
        self.assertEqual([2, 3], [node.span.line for node in nodes])
        self.assertEqual(['front:conspire:line:2', 'front:conspire:line:3'],
            [node.handlers[0]['conspire']['instance_id'] for node in nodes])
        for keyword in ('Conspire, conspire', 'Conspire\nConspire {1}', 'Conspire\nConvoke\nConspire'):
            self.assertNotEqual('exact', self.compile(self.record(keyword=keyword)).status)

    def test_payment_context_preserves_singletons_and_isolates_replay_payloads(self):
        from quorune.conspire_model import CONSPIRE_FIELD
        from quorune.rules.casting.conspire_costs import conspire_cast_context
        pairs = [FixedConspireSpec(f'front:conspire:line:{line}').payment_fact([
            {'ref': f'R{line}{n}', 'logical_object_id': f'object:{line}{n}@0'} for n in range(2)])
            for line in (2, 3)]
        self.assertEqual({}, conspire_cast_context({}))
        for raw in (pairs[0], pairs[1], pairs):
            option = {CONSPIRE_FIELD: deepcopy(raw)}
            context = conspire_cast_context(option)
            self.assertEqual({CONSPIRE_FIELD: raw}, context)
            first = option[CONSPIRE_FIELD][0] if isinstance(raw, list) else option[CONSPIRE_FIELD]
            first['objects'][0]['ref'] = 'spoof'
            self.assertEqual(raw, context[CONSPIRE_FIELD])
        for bad in (None, [], [pairs[0]], [pairs[1], pairs[1]]):
            with self.assertRaises(ValueError):
                conspire_cast_context({CONSPIRE_FIELD: bad})

    def test_three_declarations_enumerate_all_independent_disjoint_pairs(self):
        from types import SimpleNamespace
        from quorune.conspire_model import CONSPIRE_FIELD, ConspireLedger
        from quorune.rules.casting.conspire_costs import _expand_payments

        specs = tuple(FixedConspireSpec(f'front:conspire:line:{n}') for n in (2, 3, 4))
        candidates = tuple(SimpleNamespace(ref=f'R{i}', logical_object_id=f'object:{i}@0',
            printed_name='Creature') for i in range(6))
        bases = [{'id': 'base', 'label': 'Ordinary'}]
        options = _expand_payments(specs, candidates, bases)
        self.assertEqual(bases, [{'id': 'base', 'label': 'Ordinary'}])
        self.assertEqual(bases[0], options[0])
        self.assertEqual(options, _expand_payments(specs, candidates, bases))
        self.assertEqual(len(options), len({o['id'] for o in options}))
        counts = [1, 0, 0, 0]
        combinations = set()
        for option in options[1:]:
            facts = ConspireLedger.from_wire(option[CONSPIRE_FIELD]).facts
            counts[len(facts)] += 1
            ids = [fact['instance_id'] for fact in facts]
            self.assertEqual([spec.instance_id for spec in specs if spec.instance_id in ids], ids)
            pairs = tuple(tuple(obj['ref'] for obj in fact['objects']) for fact in facts)
            self.assertEqual(2 * len(ids), len({ref for pair in pairs for ref in pair}))
            self.assertTrue(all(left < right for left, right in pairs))
            combinations.add(tuple(zip(ids, pairs, strict=True)))
        # There are 15 first pairs, 6 remaining pairs, and 1 last pair.
        self.assertEqual([1, 3 * 15, 3 * 15 * 6, 15 * 6], counts)
        self.assertEqual(len(options) - 1, len(combinations))

    def test_multiple_payments_reject_shared_creatures_and_duplicate_instances(self):
        from quorune.conspire_model import bind_conspire_payments
        specs = tuple(FixedConspireSpec(f'front:conspire:line:{i}') for i in (2, 3))
        rows = [{'ref': f'R{i}', 'logical_object_id': f'object:{i}@0'} for i in range(4)]
        first = specs[0].payment_fact(rows[:2])
        second = specs[1].payment_fact(rows[2:])
        self.assertEqual(((specs[0], first), (specs[1], second)), bind_conspire_payments(specs, [first, second]))
        for duplicate in (rows[0], {**rows[2], 'ref': rows[0]['ref']},
                {**rows[2], 'logical_object_id': rows[0]['logical_object_id']}):
            with self.assertRaises(ValueError):
                bind_conspire_payments(specs, [first, specs[1].payment_fact([duplicate, rows[3]])])
        for bad in ([], [first], [second, first], [first, specs[0].payment_fact(rows[2:])],
                [first, {**second, 'instance_id': 'unprinted'}]):
            with self.assertRaises(ValueError):
                bind_conspire_payments(specs, bad)

    def test_conspire_ledger_keeps_disjointness_after_wire_mutation(self):
        from quorune.conspire_model import ConspireLedger

        rows = [{'ref': f'R{i}', 'logical_object_id': f'C{i}@0'} for i in range(4)]
        first, second = (FixedConspireSpec(f'front:conspire:line:{i}') for i in (2, 3))
        supplied = first.payment_fact(rows[:2])
        expected = deepcopy(supplied)
        ledger = ConspireLedger().extend(supplied)
        self.assertIsNotNone(ledger)
        for alias in (supplied, ledger.to_wire(), ledger.facts[0]):
            alias['instance_id'] = second.instance_id
            alias['objects'][0].update(rows[2])
        self.assertEqual(expected, ledger.to_wire())
        self.assertIsNone(ledger.extend(second.payment_fact([rows[0], rows[3]])))
        with self.assertRaises(ValueError):
            ledger.extend({**expected, 'instance_id': second.instance_id, 'objects': [rows[2]] * 2})
        with self.assertRaises(ValueError):
            ledger.extend(first.payment_fact(rows[2:]))
        both = ledger.extend(second.payment_fact(rows[2:]))
        self.assertIsNotNone(both)
        both.to_wire()[1]['objects'].clear()
        self.assertEqual([expected, second.payment_fact(rows[2:])], both.to_wire())
        self.assertEqual(expected, ledger.to_wire())

    def test_conspire_committed_subset_drives_only_matching_copy_templates(self):
        """Exercise the trigger consumer independently of production compiler admission."""
        from types import SimpleNamespace
        from quorune.conspire import conspire_trigger_items, validated_conspire_trigger
        from quorune.conspire_model import CONSPIRE_FIELD
        from quorune.errors import StateInvariantError
        from quorune.model import StackItem
        from quorune.rules.casting.conspire_costs import conspire_cast_context

        specs = tuple(FixedConspireSpec(f'front:conspire:line:{i}') for i in (2, 3))
        rows = [{'ref': f'R{i}', 'logical_object_id': f'C{i}@0'} for i in range(4)]
        first, second = (spec.payment_fact(rows[i:i+2]) for spec, i in zip(specs, (0, 2), strict=True))
        card = SimpleNamespace(object_id='original')
        host = SimpleNamespace(seats=('A', 'B', 'C', 'D'), _next_ref=mock.Mock(),
            _stable_runtime_id=lambda kind, ref: kind + ref, _stack_target_schema=lambda spell, program: {})
        spell = StackItem(stack_id='stackS1', ref='S1', kind='spell', controller='A',
            label='Witness', card_object_id=card.object_id, targets=['B'])
        with mock.patch('quorune.rules.casting.conspire_costs.compiled_conspire_spec', return_value=specs):
            for raw, expected in ((None, []), (second, [second]), (first, [first]),
                                  ([first, second], [first, second])):
                with self.subTest(raw=raw):
                    host._next_ref.reset_mock()
                    host._next_ref.side_effect = ('S2', 'S3')
                    option = {} if raw is None else {CONSPIRE_FIELD: raw}
                    spell.context = json.loads(json.dumps(conspire_cast_context(option)))
                    items = conspire_trigger_items(host, spell=spell, card=card, program=None)
                    self.assertEqual(len(expected), host._next_ref.call_count)
                    self.assertEqual(expected, [item.context[CONSPIRE_FIELD] for item in items])
                    spell.context.clear()
                    for item, paid in zip(items, expected, strict=True):
                        self.assertEqual(paid['instance_id'], item.context['conspire_spec']['instance_id'])
                        count, template = validated_conspire_trigger(item)
                        self.assertEqual((1, 'S1', ['B']), (count, template['source_spell_ref'], template['targets']))
                        template['targets'].append('D')
                        self.assertEqual(['B'], validated_conspire_trigger(item)[1]['targets'])
            for invalid in ([second, first], [first, second | {'objects': first['objects']}],
                            [first, second | {'instance_id': 'foreign'}]):
                host._next_ref.reset_mock()
                spell.context = {CONSPIRE_FIELD: invalid}
                with self.assertRaises(StateInvariantError):
                    conspire_trigger_items(host, spell=spell, card=card, program=None)
                host._next_ref.assert_not_called()

    def test_conspire_producer_omission_fails_the_independent_positive_contract(self):
        with mock.patch('quorune.compiler.conspire_nodes.printed_conspire_spec', return_value=None):
            with self.assertRaises(AssertionError):
                self.test_conspire_source_span_handler_and_unsupported_payment_combinations()


class FixedConspireRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    replay = actions.SpreeModeCostRuntimeTests.replay
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed
    reject = actions.SpreeModeCostRuntimeTests.reject
    cast = zone_actions.SelfPublicZoneRuntimeTests.cast

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'conspire.sqlite3'
        witness = Path(cls.temp.name) / 'multiple-conspire.json'
        row = next(card for card in json.loads(FIXTURE.read_text(encoding='utf-8'))['cards']
            if card['name'] == 'Gleeful Sabotage')
        row.update(name='Double Conspire Witness', oracle_id='fixture:double-conspire',
            oracle_text='Destroy target artifact or enchantment.\nConspire\nConspire')
        dual = next(card for card in json.loads(FIXTURE.read_text(encoding='utf-8'))['cards']
            if card['name'] == 'Burn Trail')
        dual.update(name='Chromatic Trail', oracle_id='fixture:chromatic-trail',
            mana_cost='{2}{U}{R}', colors=['U', 'R'], color_identity=['U', 'R'],
            oracle_text='Chromatic Trail deals 3 damage to any target.\nConspire')
        witness.write_text(json.dumps({'schema_version': 1, 'cards': [row, dual]}), encoding='utf-8')
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json', FIXTURE, witness], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Conspire witness', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def conspire_option(self, session, source, *, cost_base=None):
        for _ in range(16):
            if session.state.priority_player == 'A':
                break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        source = session.state.cards[source.object_id]
        offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if row['id'] == 'cast:' + source.ref)
        options = [row for row in offered['cost_options'] if '+conspire:' in row['id']
            and (cost_base is None or row['id'].startswith(cost_base + '+conspire:'))]
        self.assertEqual(1, len(options), options)
        return offered['id'], options[0]['id']

    def cast_conspired(self, session, source, targets=(), *, cost_base=None, **payment):
        action_id, option = self.conspire_option(session, source, cost_base=cost_base)
        result = session.act('pilot:A', {'action_id': action_id, 'cost_option': option,
            'targets': list(targets), 'pay': 'auto', **payment})
        self.assertTrue(result.ok, result.summary)

    def choose_copy(self, session, targets):
        result = session.act('pilot:A', {'action_id': 'choose', 'copy_targets': [list(targets)]})
        self.assertTrue(result.ok, result.summary)

    @staticmethod
    def pair_suffix(instance, pair):
        import hashlib
        from quorune.util import stable_json

        fact = {'schema_version': 1, 'instance_id': instance,
            'objects': [{'ref': c.ref, 'logical_object_id': c.logical_object_id} for c in pair]}
        return '+conspire:' + instance + ':' + hashlib.sha256(stable_json(fact).encode()).hexdigest()

    def test_red_blue_pair_retargets_without_reusing_a_creature(self):
        session = self.session(70278110)
        source = self.add(session.engine, 'Chromatic Trail', zone='hand', ref='dual-source')
        red = self.add(session.engine, 'Raging Goblin', ref='dual-red')
        blue = self.add(session.engine, 'Merfolk of the Pearl Trident', ref='dual-blue')
        hidden = {seat: self.add(session.engine, 'Generic Bound Growth', zone='hand',
            seat=seat, ref=f'secret-growth-{seat}') for seat in 'ABCD'}
        self.assert_closed(session, source)
        self.prepare(session, mana={'C': 2, 'R': 1, 'U': 1})
        self.checkpoint(session)
        life = {seat: session.state.players[seat].life for seat in 'ABCD'}
        action, option = self.conspire_option(session, source)
        self.assertEqual({'U', 'R'}, set(session.engine._effective_card_data(source)['colors']))
        from quorune.conspire_model import CONSPIRE_FIELD
        from quorune.rules.casting.conspire_costs import conspire_payment_cards, conspire_tap_cards
        spec = FixedConspireSpec('front:conspire:line:2')
        fact = spec.payment_fact([{'ref': c.ref, 'logical_object_id': c.logical_object_id} for c in (blue, red)])
        chosen = {CONSPIRE_FIELD: fact}
        self.assertEqual((blue.ref, red.ref), tuple(c.ref for c in conspire_tap_cards(
            session.engine, 'A', source, chosen)))
        self.assertIsNone(conspire_payment_cards(session.engine, 'A', source, chosen, [red]))
        for malformed in (
            {**fact, 'instance_id': 'front:conspire:line:3'},
            {**fact, 'objects': [fact['objects'][1]] * 2},
            {**fact, 'objects': [fact['objects'][0], {**fact['objects'][1], 'logical_object_id': 'stale'}]},
        ):
            with self.assertRaises(ValueError):
                conspire_tap_cards(session.engine, 'A', source, {CONSPIRE_FIELD: malformed})
        # Forge the exact ID that a pair generator allowing replacement would produce.
        base = option.split('+conspire:')[0]
        self.assertEqual(option, base + self.pair_suffix('front:conspire:line:2', (blue, red)))
        invalid = base + self.pair_suffix('front:conspire:line:2', (red, red))
        self.reject(session, action, cost_option=invalid, targets=['B'], pay='auto')
        self.assertFalse(any(session.state.cards[c.object_id].tapped for c in (red, blue)))
        self.cast_conspired(session, source, ['B'])
        self.assertTrue(all(session.state.cards[c.object_id].tapped for c in (red, blue)))
        self.assertEqual('semantic.storm', self.resolve(session).kind)
        self.reject(session, 'choose', 'D', copy_targets=[['C']])

        def projections(game):
            views = {}
            for viewer in 'ABCD':
                packet = json.dumps(game.packet('pilot:' + viewer, full=True), sort_keys=True)
                views[viewer] = tuple(card.ref in packet for card in hidden.values())
                self.assertEqual(tuple(viewer == owner for owner in hidden), views[viewer])
            return views

        before = projections(session)
        session = self.replay(session, load=True)
        self.assertEqual(before, projections(session))
        self.choose_copy(session, ['C'])
        self.assertEqual(1, sum(item.kind == 'spell_copy' for item in session.state.stack))
        self.assertIsNone(self.resolve(session))
        self.assertEqual([0, 3, 3, 0], [life[s] - session.state.players[s].life for s in 'ABCD'])
        self.assertEqual(1, len(session.engine._current_turn_history('spell_cast')))
        self.replay(session)

    def test_separate_conspire_payments_and_independent_triggers(self):
        from quorune.conspire_model import CONSPIRE_FIELD, CONSPIRE_SEMANTIC_KEY, ConspireLedger

        instances = ('front:conspire:line:2', 'front:conspire:line:3')
        for index, expected in enumerate(((), instances[:1], instances[1:], instances)):
            with self.subTest(expected=expected):
                session = self.session(70278100 + index)
                engine = session.engine
                source = self.add(engine, 'Double Conspire Witness', zone='hand', ref='double-source')
                elves = [self.add(engine, 'Llanowar Elves', ref=f'double-elf-{i}') for i in range(4)]
                targets = [self.add(engine, 'Sphere of Resistance', seat=seat, ref=f'double-target-{seat}')
                    for seat in 'BCD']
                hidden = {seat: self.add(engine, 'Generic Bound Growth', zone='hand',
                    seat=seat, ref=f'private-double-{seat}') for seat in 'ABCD'}
                self.assert_closed(session, source)
                self.prepare(session, mana={'C': 4, 'G': 1})
                self.checkpoint(session)
                offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                    if row['id'] == 'cast:' + source.ref)
                ids = [row['id'] for row in offered['cost_options']]
                # Six ways to pay either individual instance, six complementary ordered pairs.
                self.assertEqual([1, 12, 6], [sum(key.count('+conspire:') == n for key in ids) for n in range(3)])
                self.assertEqual(len(ids), len(set(ids)))
                option = next(key for key in ids if tuple(instance for instance in instances
                    if '+conspire:' + instance + ':' in key) == expected)
                if expected == instances:
                    # Each single-instance suffix is valid in isolation, but the same pair cannot pay twice.
                    base = option.split('+conspire:')[0]
                    first, second = [self.pair_suffix(instance, elves[:2]) for instance in instances]
                    self.assertIn(base + first, ids)
                    self.assertIn(base + second, ids)
                    invalid = base + first + second
                    self.assertNotIn(invalid, ids)
                    self.reject(session, offered['id'], cost_option=invalid, targets=[targets[0].ref], pay='auto')
                result = session.act('pilot:A', {'action_id': offered['id'], 'cost_option': option,
                    'targets': [targets[0].ref], 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                decision = session.state.pending_decision
                if decision and decision.kind == 'trigger.order':
                    rows = session.packet('pilot:A', full=True)['decision']['ctx']['triggers']
                    result = session.act('pilot:A', {'action_id': 'order', 'triggers': [r['id'] for r in rows]})
                    self.assertTrue(result.ok, result.summary)
                spell = next(item for item in session.state.stack if item.kind == 'spell')
                facts = ConspireLedger.from_wire(spell.context[CONSPIRE_FIELD]).facts if expected else ()
                if not expected:
                    self.assertNotIn(CONSPIRE_FIELD, spell.context)
                self.assertEqual(expected, tuple(fact['instance_id'] for fact in facts))
                tapped = {elf.ref for elf in elves if session.state.cards[elf.object_id].tapped}
                self.assertEqual(2 * len(expected), len(tapped))
                self.assertEqual(tapped, {obj['ref'] for fact in facts for obj in fact['objects']})
                triggers = [item for item in session.state.stack if item.semantic_key == CONSPIRE_SEMANTIC_KEY]
                self.assertCountEqual(list(facts), [item.context[CONSPIRE_FIELD] for item in triggers])
                self.assertEqual(len(expected), len({item.ref for item in triggers}))
                if expected == instances:
                    from quorune.conspire import validated_conspire_trigger
                    from quorune.errors import StateInvariantError
                    for item, sibling in (triggers, triggers[::-1]):
                        changed = deepcopy(item)
                        changed.context[CONSPIRE_FIELD] = sibling.context[CONSPIRE_FIELD]
                        with self.assertRaises(StateInvariantError):
                            validated_conspire_trigger(changed)
                        count, template = validated_conspire_trigger(item)
                        self.assertEqual(1, count)
                        self.assertEqual(spell.ref, template['source_spell_ref'])
                def visible_hands(game):
                    views = {}
                    for viewer in 'ABCD':
                        packet = json.dumps(game.packet('pilot:' + viewer, full=True), sort_keys=True)
                        views[viewer] = [seat for seat, secret in hidden.items() if secret.ref in packet]
                        self.assertEqual([viewer], views[viewer])
                    return views

                before = visible_hands(session)
                session = self.replay(session, load=True)
                self.assertEqual(before, visible_hands(session))
                for i in range(len(expected)):
                    self.assertEqual('semantic.storm', self.resolve(session).kind)
                    self.reject(session, 'choose', 'D', copy_targets=[[targets[i + 1].ref]])
                    self.assertEqual(before, visible_hands(session))
                    self.choose_copy(session, [targets[i + 1].ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(['graveyard'] * (1 + len(expected)) + ['battlefield'] * (2 - len(expected)),
                    [session.state.cards[target.object_id].zone for target in targets])
                self.assertEqual(1, len(session.engine._current_turn_history('spell_cast')))
                self.replay(session)

    def test_actual_sabotage_taps_newly_cast_creatures_and_retargets_one_copy(self):
        session = self.session(70278001)
        engine = session.engine
        source = self.add(engine, 'Gleeful Sabotage', zone='hand', ref='conspire-sabotage')
        first = self.add(engine, 'Llanowar Elves', zone='hand', ref='conspire-first-elf')
        second = self.add(engine, 'Llanowar Elves', zone='hand', ref='conspire-second-elf')
        original_target = self.add(engine, 'Sphere of Resistance', seat='B', ref='conspire-original-target')
        copy_target = self.add(engine, 'Sphere of Resistance', seat='C', ref='conspire-copy-target')
        private = self.add(engine, 'Generic Bound Growth', seat='D', zone='hand', ref='conspire-private')
        self.assert_closed(session, source)
        self.prepare(session, mana={'C': 7, 'G': 3})
        self.checkpoint(session)
        self.cast(session, 'A', first)
        self.resolve(session)
        self.cast(session, 'A', second)
        self.resolve(session)
        for card in (first, second):
            current = session.state.cards[card.object_id]
            self.assertFalse(current.tapped)
            offered = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            self.assertFalse(any(row['id'].startswith('activate:') and row.get('source') == current.ref for row in offered))
        self.assertNotIn(private.ref, json.dumps(session.packet('pilot:C', full=True)))
        offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if row['id'] == 'cast:' + source.ref)
        option = next(row['id'] for row in offered['cost_options'] if '+conspire:' in row['id'])
        self.reject(session, offered['id'], 'B', cost_option=option, targets=[original_target.ref], pay='auto')
        result = session.act('pilot:A', {'action_id': offered['id'], 'cost_option': option,
            'targets': [original_target.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(all(session.state.cards[c.object_id].tapped for c in (first, second)))
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.assertEqual(2, len(session.state.stack))
        pending = self.resolve(session)
        self.assertEqual('semantic.storm', pending.kind)
        self.reject(session, 'choose', 'C', copy_targets=[[copy_target.ref]])
        session = self.replay(session, load=True)
        result = session.act('pilot:A', {'action_id': 'choose', 'copy_targets': [[copy_target.ref]]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, sum(item.kind == 'spell_copy' for item in session.state.stack))
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[original_target.object_id].zone)
        self.assertEqual('graveyard', session.state.cards[copy_target.object_id].zone)
        self.assertEqual(3, len(session.engine._current_turn_history('spell_cast')))
        self.assertFalse(session.state.stack)
        self.replay(session)

    def test_multicolored_source_accepts_different_shared_colors_and_rejects_ineligible_pairs(self):
        session = self.session(70278002)
        engine = session.engine
        source = self.add(engine, 'Memory Sluice', zone='hand', ref='conspire-multicolored')
        blue = self.add(engine, 'Merfolk of the Pearl Trident', ref='conspire-blue')
        black = self.add(engine, 'Walking Corpse', ref='conspire-black-foreign-owner')
        black.owner = 'D'
        wrong_color = self.add(engine, 'Llanowar Elves', ref='conspire-wrong-color')
        tapped = self.add(engine, 'Merfolk of the Pearl Trident', ref='conspire-tapped')
        phased = self.add(engine, 'Merfolk of the Pearl Trident', ref='conspire-phased')
        foreign = self.add(engine, 'Merfolk of the Pearl Trident', seat='B', ref='conspire-foreign-controller')
        curiosity = self.add(engine, 'Curiosity', zone='hand', ref='conspire-blue-noncreature')
        tapped.tapped = True
        phased.phased_out = True
        self.assert_closed(session, source)
        self.prepare(session, mana={'U': 2})
        library = len(session.state.players['B'].zones['library'])
        self.checkpoint(session)
        self.cast(session, 'A', curiosity, [wrong_color.ref])
        self.resolve(session)
        self.assertEqual(wrong_color.object_id, session.state.cards[curiosity.object_id].attached_to)
        self.assertEqual(['B', 'U'], sorted(session.engine._effective_card_data(source)['colors']))
        self.cast_conspired(session, source, ['B'])
        self.assertTrue(session.state.cards[blue.object_id].tapped)
        self.assertTrue(session.state.cards[black.object_id].tapped)
        for card in (wrong_color, phased, foreign, curiosity):
            self.assertFalse(session.state.cards[card.object_id].tapped)
        self.assertEqual('semantic.storm', self.resolve(session).kind)
        session = self.replay(session, load=True)
        result = session.act('pilot:A', {'action_id': 'choose'})
        self.assertTrue(result.ok, result.summary)
        self.resolve(session)
        self.assertEqual(library - 8, len(session.state.players['B'].zones['library']))
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.replay(session)

    def test_conspirators_cannot_also_produce_cast_mana_and_manual_double_use_rolls_back(self):
        for pooled in (False, True):
            with self.subTest(pooled=pooled):
                session = self.session(70278003 + pooled)
                engine = session.engine
                source = self.add(engine, 'Barkshell Blessing', zone='hand', ref='conspire-mana-boundary')
                first = self.add(engine, 'Llanowar Elves', ref='conspire-mana-first')
                second = self.add(engine, 'Llanowar Elves', ref='conspire-mana-second')
                for card in (first, second):
                    card.acquired_control_turn_count = -1
                self.assert_closed(session, source)
                self.prepare(session, mana={'G': 1} if pooled else {})
                self.checkpoint(session)
                if not pooled:
                    offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                        if row['id'] == 'cast:' + source.ref)
                    self.assertFalse(any('+conspire:' in row['id'] for row in offered['cost_options']))
                    self.cast(session, 'A', source, [first.ref])
                    self.assertEqual(1, len(session.state.stack))
                    self.assertEqual(1, sum(session.state.cards[c.object_id].tapped for c in (first, second)))
                else:
                    action_id, option = self.conspire_option(session, source)
                    self.reject(session, action_id, cost_option=option, targets=[first.ref], pay='manual',
                        mana=[{'source': first.ref, 'bundle': {'G': 1}}], payment={'G': 1})
                    self.cast_conspired(session, source, [first.ref])
                    self.assertEqual('semantic.storm', self.resolve(session).kind)
                    self.choose_copy(session, [second.ref])
                    self.assertTrue(all(session.state.cards[c.object_id].tapped for c in (first, second)))
                session = self.replay(session, load=True)
                self.resolve(session)
                self.assertEqual(3, session.engine._numeric_stat(first.object_id, 'power'))
                self.assertEqual(3 if pooled else 1, session.engine._numeric_stat(second.object_id, 'power'))
                self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
                self.replay(session)

    def test_departed_and_returned_conspirator_invalidates_old_pair_option(self):
        session = self.session(70278005)
        engine = session.engine
        source = self.add(engine, 'Memory Sluice', zone='hand', ref='conspire-incarnation-spell')
        blue = self.add(engine, 'Merfolk of the Pearl Trident', ref='conspire-incarnation-blue')
        self.add(engine, 'Walking Corpse', ref='conspire-incarnation-black')
        bounce = self.add(engine, 'Unsummon', zone='hand', ref='conspire-incarnation-bounce')
        self.assert_closed(session, source)
        self.prepare(session, mana={'U': 3})
        self.checkpoint(session)
        _, old_option = self.conspire_option(session, source)
        old_identity = blue.logical_object_id
        self.cast(session, 'A', bounce, [blue.ref])
        self.resolve(session)
        self.cast(session, 'A', blue)
        self.resolve(session)
        self.assertNotEqual(old_identity, session.state.cards[blue.object_id].logical_object_id)
        action_id, current_option = self.conspire_option(session, source)
        self.assertNotEqual(old_option, current_option)
        self.reject(session, action_id, cost_option=old_option, targets=['B'], pay='auto')
        self.cast_conspired(session, source, ['B'])
        self.assertEqual('semantic.storm', self.resolve(session).kind)
        self.choose_copy(session, ['C'])
        session = self.replay(session, load=True)
        self.resolve(session)
        self.replay(session)

    def test_countered_original_keeps_one_paid_conspire_copy_and_no_extra_cast(self):
        session = self.session(70278006)
        engine = session.engine
        source = self.add(engine, 'Burn Trail', zone='hand', ref='conspire-countered')
        goblins = [self.add(engine, 'Raging Goblin', ref='conspire-red-' + str(i)) for i in range(2)]
        counter = self.add(engine, 'Counterspell', seat='B', zone='hand', ref='conspire-original-counter')
        self.assert_closed(session, source)
        engine.state.players['B'].mana_pool['U'] = 2
        self.prepare(session, mana={'C': 3, 'R': 1})
        lives = {seat: session.state.players[seat].life for seat in 'CD'}
        self.checkpoint(session)
        self.cast_conspired(session, source, ['D'])
        original = next(item for item in session.state.stack if item.kind == 'spell')
        self.cast(session, 'B', counter, [original.ref])
        self.assertEqual('semantic.storm', self.resolve(session).kind)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual(1, len(session.state.stack))
        session = self.replay(session, load=True)
        self.choose_copy(session, ['C'])
        self.resolve(session)
        self.assertEqual(lives['C'] - 3, session.state.players['C'].life)
        self.assertEqual(lives['D'], session.state.players['D'].life)
        self.assertEqual(2, len(session.engine._current_turn_history('spell_cast')))
        self.assertTrue(all(session.state.cards[card.object_id].tapped for card in goblins))
        self.assertFalse(session.state.stack)
        self.replay(session)

    def test_free_base_keeps_conspire_tap_cost_and_independent_mill_targets(self):
        from quorune.impulse_access import grant_temporary_cast_permission
        from quorune.impulse_access_model import TemporaryCastPermissionGrant, ImpulseAccessDuration
        session = self.session(70278007)
        engine = session.engine
        source = self.add(engine, 'Memory Sluice', zone='hand', ref='conspire-free-base')
        bodies = [self.add(engine, 'Merfolk of the Pearl Trident', ref='conspire-free-' + str(i)) for i in range(2)]
        self.assert_closed(session, source)
        grant_temporary_cast_permission(engine, card=source,
            grant=TemporaryCastPermissionGrant(player='A', duration=ImpulseAccessDuration.END_OF_TURN,
                not_before_turn_sequence=None, without_mana_cost=True, source='conspire-free-base-contract'),
            reason='Free base does not waive an optional Conspire tap payment')
        self.prepare(session, mana={})
        libraries = {seat: len(session.state.players[seat].zones['library']) for seat in 'BC'}
        self.checkpoint(session)
        self.cast_conspired(session, source, ['B'], cost_base='without_mana_cost')
        self.assertTrue(all(session.state.cards[card.object_id].tapped for card in bodies))
        self.assertEqual('semantic.storm', self.resolve(session).kind)
        self.choose_copy(session, ['C'])
        session = self.replay(session, load=True)
        self.resolve(session)
        for seat in 'BC':
            self.assertEqual(libraries[seat] - 4, len(session.state.players[seat].zones['library']))
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.replay(session)

    def test_actual_rally_spell_and_copy_create_two_untapped_independent_creature_tokens(self):
        session = self.session(70278009)
        engine = session.engine
        source = self.add(engine, 'Rally the Galadhrim', zone='hand', ref='conspire-rally')
        blue = self.add(engine, 'Merfolk of the Pearl Trident', ref='conspire-rally-blue')
        green = self.add(engine, 'Llanowar Elves', ref='conspire-rally-green')
        self.assert_closed(session, source)
        self.prepare(session, mana={'C': 2, 'G': 1, 'U': 1})
        self.checkpoint(session)
        self.cast_conspired(session, source, [blue.ref])
        self.assertTrue(all(session.state.cards[c.object_id].tapped for c in (blue, green)))
        self.assertEqual('semantic.storm', self.resolve(session).kind)
        self.choose_copy(session, [green.ref])
        session = self.replay(session, load=True)
        self.resolve(session)
        tokens = [card for card in session.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual(2, len(tokens))
        self.assertEqual({'Merfolk of the Pearl Trident', 'Llanowar Elves'},
            {session.engine._effective_card_data(card)['name'] for card in tokens})
        self.assertTrue(all(not card.tapped for card in tokens))
        self.assertEqual(1, len(session.engine._current_turn_history('spell_cast')))
        self.assertEqual(0, sum(session.state.players['A'].mana_pool.values()))
        self.replay(session)

    def test_original_conspire_cards_require_complete_normal_registration(self):
        expected = {'Ghastly Discovery', 'Gleeful Sabotage', 'Burn Trail', 'Rally the Galadhrim',
            'Memory Sluice', 'Barkshell Blessing', 'Aethertow', 'Giantbaiting', 'Disturbing Plot', 'Mine Excavation',
            "Traitor's Roar"}
        rows = [r for r in json.loads(FIXTURE.read_text(encoding='utf-8'))['cards']
            if 'Conspire' in r.get('keywords', ())]
        self.assertEqual(11, len(rows))
        for row in rows:
            with self.subTest(name=row['name']):
                record = self.db.by_oracle_id(row['oracle_id'])
                program = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile='commander_review')
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                self.assertEqual(row['name'] in expected, binding['strict_capability_ready'], binding)
                if row['name'] in expected:
                    session = self.session(70278008)
                    source = self.add(session.engine, row['name'], zone='hand', ref='conspire-original-table')
                    self.assert_closed(session, source)

    def test_omitted_tap_commit_keeps_admission_but_fails_actual_cost_consequence(self):
        from quorune.rules.casting import commit as owner
        calls = []
        def omitted(*args, **kwargs):
            calls.append((args, kwargs))
        result = unittest.TestResult()
        witness = type(self)('test_actual_sabotage_taps_newly_cast_creatures_and_retargets_one_copy')
        with mock.patch.object(owner, 'set_permanent_tapped', omitted):
            witness.run(result)
        self.assertTrue(calls)
        self.assertFalse(result.errors)
        self.assertEqual(1, len(result.failures))
        self.assertIn('Tap occurrence requires a current committed permanent', result.failures[0][1])
