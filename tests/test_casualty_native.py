"""Actual Casualty casts sacrifice before one independently retargetable copy."""
import unittest
import casualty_fixture as fixtures
from quorune.record import authoritative_state_hash


class CasualtyNativeTests(fixtures.CasualtyFixture, unittest.TestCase):
    def test_actual_casualty_current_power_buff_and_original_counter_do_not_erase_retained_copy(self):
        s = self.session(702153003)
        source = self.add(s.engine, "Light 'Em Up", zone='hand')
        price = self.add(s.engine, 'Llanowar Elves')
        grow = self.add(s.engine, 'Giant Growth', zone='hand')
        counter = self.add(s.engine, 'Counterspell', seat='B', zone='hand')
        targets = [self.add(s.engine, 'Grizzly Bears', seat=p, ref='countered-casualty-target-' + p) for p in 'BC']
        s.state.players['B'].mana_pool['U'] = 2
        self.assert_closed(s, source);self.ready(s, {'C': 1, 'R': 1, 'G': 1})
        offered = next(row for row in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row['id'] == 'cast:' + source.ref)
        self.assertFalse(any('+casualty:' in row['id'] for row in offered['cost_options']))
        self.cast_for(s, 'A', grow, [price.ref], reserve={'C': 1, 'R': 1});self.settle(s)
        self.assertEqual(4, s.engine._numeric_stat(s.state.cards[price.object_id].object_id, 'power'))
        self.cast_casualty(s, source, price, [targets[0].ref])
        original = next(item for item in s.state.stack if item.kind == 'spell')
        self.cast(s, 'B', counter, [original.ref])
        self.assertEqual('semantic.storm', self.resolve(s).kind)
        self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
        s = self.replay(s, load=True)
        self.choose_copy(s, [targets[1].ref]);self.settle(s)
        self.assertEqual('battlefield', s.state.cards[targets[0].object_id].zone)
        self.assertEqual('graveyard', s.state.cards[targets[1].object_id].zone)
        self.assertEqual(3, len(s.engine._current_turn_history('spell_cast')))
        self.private(s);self.replay(s, load=True)

    def test_actual_casualty_redirected_sacrifice_retains_private_pending_cast_and_exact_replay(self):
        s = self.session(702153004)
        source = self.add(s.engine, 'Join the Maestros', zone='hand')
        price = self.add(s.engine, 'Grizzly Bears')
        for i in range(2):self.add(s.engine, 'Dauthi Voidwalker', seat='B', ref='casualty-destination-' + str(i))
        self.assert_closed(s, source);self.ready(s, {'C': 4, 'B': 1})
        self.cast_casualty(s, source, price)
        self.assertEqual('replacement.order', s.state.pending_decision.kind)
        self.assertEqual('battlefield', s.state.cards[price.object_id].zone)
        self.assertNotIn('private-recipient-hand', str(s.packet('pilot:C', full=True)))
        s = self.replay(s, load=True)
        while s.state.pending_decision.kind == 'replacement.order':
            principal = s.pending_principals()[0]
            option = s.packet(principal, full=True)['decision']['ctx']['options'][0]['id']
            before = authoritative_state_hash(s.state)
            self.assertFalse(s.act('pilot:D', {'action_id': 'choose', 'replacement': option}).ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
            accepted = s.act(principal, {'action_id': 'choose', 'replacement': option})
            self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual('exile', s.state.cards[price.object_id].zone)
        for _ in range(8):
            self.resolve(s)
            if s.state.pending_decision.kind != 'replacement.order':break
            principal = s.pending_principals()[0]
            option = s.packet(principal, full=True)['decision']['ctx']['options'][0]['id']
            accepted = s.act(principal, {'action_id': 'choose', 'replacement': option})
            self.assertTrue(accepted.ok, accepted.summary)
        self.settle(s)
        tokens = [c for c in s.state.cards.values() if c.zone == 'battlefield' and c.is_token and c.controller == 'A']
        self.assertEqual(2, len(tokens))
        self.assertTrue(all(s.engine._numeric_stat(c.object_id, 'power') == 4 for c in tokens))
        self.assertEqual(1, len(s.engine._current_turn_history('spell_cast')))
        self.private(s);self.replay(s, load=True)

    def test_actual_make_disappear_copy_and_original_issue_independent_target_controller_payments(self):
        s = self.session(702153005)
        source = self.add(s.engine, 'Make Disappear', zone='hand')
        price = self.add(s.engine, 'Grizzly Bears')
        victim = self.add(s.engine, 'Divination', seat='B', zone='hand', ref='casualty-counter-victim')
        self.add(s.engine, 'Vedalken Orrery', seat='B')
        s.state.players['B'].mana_pool.update({'C': 4, 'U': 1})
        self.assert_closed(s, source);self.ready(s, {'C': 1, 'U': 1})
        self.cast(s, 'B', victim)
        target = next(item.ref for item in s.state.stack if item.card_object_id == victim.object_id)
        self.cast_casualty(s, source, price, [target])
        self.assertEqual('semantic.storm', self.resolve(s).kind)
        self.choose_copy(s, [target])
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        self.assertEqual(['pilot:B'], s.pending_principals())
        s = self.replay(s, load=True)
        first = s.act('pilot:B', {'action_id': 'choose', 'pay': True});self.assertTrue(first.ok, first.summary)
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        second = s.act('pilot:B', {'action_id': 'choose', 'pay': False});self.assertTrue(second.ok, second.summary)
        self.settle(s)
        self.assertEqual('graveyard', s.state.cards[victim.object_id].zone)
        self.assertEqual(0, s.state.players['B'].mana_pool['C'])
        self.assertEqual(2, len(s.engine._current_turn_history('spell_cast')))
        self.private(s);self.replay(s, load=True)

    def test_actual_casualty_power_offer_reads_hand_size_after_cast_source_placement(self):
        s = self.session(702153006)
        for oid in tuple(s.state.players['A'].zones['hand']):s.engine.move_card(oid, 'library', log=False)
        source = self.add(s.engine, "Light 'Em Up", zone='hand')
        price = self.add(s.engine, 'Maro')
        target = self.add(s.engine, 'Grizzly Bears', seat='B')
        self.assert_closed(s, source);self.assert_closed(s, price)
        self.ready(s, {'C': 1, 'R': 1})
        self.assertEqual(2, len(s.state.players['A'].zones['hand']))
        self.assertEqual(2, s.engine._numeric_stat(price.object_id, 'power'))
        offered = next(row for row in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row['id'] == 'cast:' + source.ref)
        self.assertFalse(any('+casualty:' in row['id'] for row in offered['cost_options']))
        self.cast(s, 'A', source, [target.ref]);self.settle(s)
        self.assertEqual('battlefield', s.state.cards[price.object_id].zone)
        self.assertEqual(1, s.engine._numeric_stat(price.object_id, 'power'))
        self.assertEqual('graveyard', s.state.cards[target.object_id].zone)
        self.private(s);self.replay(s, load=True)

    def test_actual_light_em_up_sacrifices_a_tapped_current_creature_and_retargets_once(self):
        s = self.session(702153001)
        source = self.add(s.engine, "Light 'Em Up", zone='hand')
        price = self.add(s.engine, 'Grizzly Bears', ref='casualty-tapped-price');price.tapped = True
        small = self.add(s.engine, 'Ornithopter')
        foreign = self.add(s.engine, 'Gigantosaurus', seat='B', ref='foreign-casualty-price')
        targets = [self.add(s.engine, 'Grizzly Bears', seat=p, ref='casualty-target-' + p) for p in 'BC']
        self.assert_closed(s, source);self.ready(s, {'C': 1, 'R': 1})
        action, option = self.casualty_action(s, source)
        self.assertIn(price.ref, option['choice_schema']['sacrifice_cards']['legal_refs'])
        self.assertNotIn(small.ref, option['choice_schema']['sacrifice_cards']['legal_refs'])
        self.assertNotIn(foreign.ref, option['choice_schema']['sacrifice_cards']['legal_refs'])
        before = authoritative_state_hash(s.state)
        for refs in ([small.ref], [foreign.ref], [price.ref, small.ref]):
            self.assertFalse(s.act('pilot:A', {'action_id': action['id'], 'cost_option': option['id'], 'sacrifice_cards': refs, 'targets': [targets[0].ref], 'pay': 'auto'}).ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
        self.cast_casualty(s, source, price, [targets[0].ref])
        self.assertEqual('graveyard', s.state.cards[price.object_id].zone)
        self.assertEqual(2, len(s.state.stack))
        self.assertEqual('semantic.storm', self.resolve(s).kind)
        s = self.replay(s, load=True)
        self.choose_copy(s, [targets[1].ref]);self.settle(s)
        self.assertTrue(all(s.state.cards[t.object_id].zone == 'graveyard' for t in targets))
        self.assertEqual(1, len(s.engine._current_turn_history('spell_cast')))
        self.private(s);self.replay(s, load=True)

    def test_actual_join_maestros_without_eligible_price_keeps_ordinary_cast_and_one_token(self):
        s = self.session(702153002)
        source = self.add(s.engine, 'Join the Maestros', zone='hand')
        self.assert_closed(s, source);self.ready(s, {'C': 4, 'B': 1})
        action = next(row for row in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row['id'] == 'cast:' + source.ref)
        self.assertFalse(any('+casualty:' in row['id'] for row in action['cost_options']))
        self.cast(s, 'A', source);self.settle(s)
        tokens = [c for c in s.state.cards.values() if c.zone == 'battlefield' and c.is_token and c.controller == 'A']
        self.assertEqual(1, len(tokens));self.assertEqual(4, s.engine._numeric_stat(tokens[0].object_id, 'power'))
        self.assertEqual(1, len(s.engine._current_turn_history('spell_cast')))
        self.private(s);self.replay(s, load=True)


    def test_declining_eligible_casualty_preserves_victim_and_makes_no_copy(self):
        s = self.session(702153007)
        source = self.add(s.engine, 'Join the Maestros', zone='hand')
        victim = self.add(s.engine, 'Grizzly Bears')
        self.ready(s, {'C': 4, 'B': 1})
        action, paid = self.casualty_action(s, source)
        self.assertIn(victim.ref, paid['choice_schema']['sacrifice_cards']['legal_refs'])
        ordinary = next(row for row in action['cost_options'] if '+casualty:' not in row['id'])
        result = s.act('pilot:A', {'action_id': action['id'], 'cost_option': ordinary['id'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(['spell'], [item.kind for item in s.state.stack])
        self.settle(s)
        self.assertEqual('battlefield', s.state.cards[victim.object_id].zone)
        self.assertEqual(1, sum(c.is_token and c.zone == 'battlefield' for c in s.state.cards.values()))
        self.private(s)
        self.replay(s, load=True)

    def test_sealed_payments_reject_cross_instance_reuse_and_stale_frame(self):
        from quorune.casualty_model import CasualtyPaymentSet, FixedCasualtySpec
        from quorune.rules.casting.ordered_zone_cost_frame import OrderedZoneCostFrame, ReplacementEffectError
        first, second = FixedCasualtySpec('first', 2), FixedCasualtySpec('second', 1)
        pair = CasualtyPaymentSet(((first, 'bears', 'bear@1'), (second, 'elf', 'elf@1')))
        raw = pair.to_wire()
        self.assertEqual(pair, CasualtyPaymentSet.from_wire(raw, (first, second), exact=True))
        for rows in ([raw[0], raw[0]], list(reversed(raw)), [raw[1]], raw[0],
                     [raw[0], {**raw[1], 'minimum_power': 2}],
                     [raw[0], second.payment_fact({'ref': 'elf', 'logical_object_id': 'bear@1'})],
                     [raw[0], second.payment_fact({'ref': 'bears', 'logical_object_id': 'other@1'})]):
            with self.assertRaises(ValueError):
                CasualtyPaymentSet.from_wire(rows, (first, second), exact=True)
        frame = OrderedZoneCostFrame('source', 'cast+casualty:first+casualty:second',
                                     (('battlefield', 'bears'), ('battlefield', 'elf')), casualty=True)
        restored = OrderedZoneCostFrame.from_dict(frame.to_dict())
        self.assertEqual(frame, restored)
        response = {'card': 'source', 'cost_option': frame.option_id, 'sacrifice_cards': ['bears', 'elf']}
        restored.validate_response(response)
        for change in ({'sacrifice_cards': ['elf', 'bears']}, {'sacrifice_cards': ['elf', 'elf']},
                       {'cost_option': 'cast+casualty:first'}):
            with self.assertRaises(ReplacementEffectError):
                restored.validate_response({**response, **change})
        with self.assertRaises(ReplacementEffectError):
            OrderedZoneCostFrame.from_dict({**frame.to_dict(), 'schema_version': 1})

    def test_synthetic_second_declaration_pays_and_triggers_independently(self):
        from quorune.casualty_model import FixedCasualtySpec
        self._exercise_second_declaration(FixedCasualtySpec('fixture:second', 1))

    def test_compiled_second_declaration_reverse_payment_order_and_replay(self):
        # Exercise the real compiler and handler without promoting a residual
        # program to trusted. Only the test fixture's declaration list changes.
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantic_runtime.cast_costs import default_cast_cost_component_registry
        from test_qualified_zone_event_queries import query_record

        text = 'Casualty 2\nCasualty 1\nCreate a 4/3 black Ogre Warrior creature token.'
        record = replace(query_record(text), type_line='Sorcery', keywords=('Casualty',))
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertNotEqual('exact', ir.status)
        registry = default_cast_cost_component_registry()
        first, second = (spec for node in ir.faces[0].nodes if node.event == 'cast.cost'
                         for handler in node.handlers for spec in registry.lower(handler, None))
        self.assertEqual(('front:casualty:line:2', 1), (second.instance_id, second.minimum_power))
        self._exercise_second_declaration(second, expected_first=first, reverse=True)

    def _exercise_second_declaration(self, second, *, expected_first=None, reverse=False):
        from unittest.mock import patch
        from quorune.casualty_model import CASUALTY_FIELD, CASUALTY_SEMANTIC_KEY
        from quorune.rules.casting import casualty_costs
        compiled = casualty_costs.compiled_casualty_specs

        def declarations(host, card):
            specs = compiled(host, card)
            if specs and card.printed_name == 'Join the Maestros':
                if expected_first is not None:
                    self.assertEqual((expected_first,), specs)
                return (*specs, second)
            return specs

        for count in (1, 2):
            with self.subTest(count=count), patch.object(casualty_costs, 'compiled_casualty_specs', declarations):
                s = self.session(702153010 + count)
                source = self.add(s.engine, 'Join the Maestros', zone='hand')
                bears = self.add(s.engine, 'Grizzly Bears')
                elf = self.add(s.engine, 'Llanowar Elves')
                self.ready(s, {'C': 4, 'B': 1})
                action, _ = self.casualty_action(s, source)
                last = expected_first if count == 2 and reverse else second
                option = next(row for row in action['cost_options']
                              if row['id'].count('+casualty:') == count
                              and row['id'].endswith('+casualty:' + last.instance_id))
                self.assertEqual(count, option['choice_schema']['sacrifice_cards']['count'])
                refs = [bears.ref, elf.ref] if count == 2 else [elf.ref]
                if reverse:
                    refs.reverse()
                command = {'action_id': action['id'], 'cost_option': option['id'], 'pay': 'auto',
                           'sacrifice_cards': refs}
                before = authoritative_state_hash(s.state)
                if count == 2:
                    for bad in ([bears.ref, bears.ref], refs[::-1], [bears.ref]):
                        self.assertFalse(s.act('pilot:A', {**command, 'sacrifice_cards': bad}).ok)
                        self.assertEqual(before, authoritative_state_hash(s.state))
                self.assertFalse(s.act('pilot:D', command).ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
                result = s.act('pilot:A', command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual('graveyard', s.state.cards[elf.object_id].zone)
                self.assertEqual('graveyard' if count == 2 else 'battlefield', s.state.cards[bears.object_id].zone)
                self.private(s)
                s = self.replay(s, load=True)
                if s.state.pending_decision.kind == 'trigger.order':
                    ctx = s.packet('pilot:A', full=True)['decision']['ctx']
                    order = [row['id'] for row in ctx['triggers']]
                    result = s.act('pilot:A', {'action_id': 'order', 'triggers': order})
                    self.assertTrue(result.ok, result.summary)
                triggers = [item for item in s.state.stack if item.semantic_key == CASUALTY_SEMANTIC_KEY]
                self.assertEqual(count, len(triggers))
                facts = {item.context[CASUALTY_FIELD]['instance_id']: item.context[CASUALTY_FIELD]['object']['ref']
                         for item in triggers}
                self.assertEqual(count, len(facts))
                self.assertEqual(elf.ref, facts[second.instance_id])
                self.assertCountEqual(refs, facts.values())
                self.settle(s)
                tokens = [c for c in s.state.cards.values() if c.is_token and c.zone == 'battlefield']
                self.assertEqual(1 + count, len(tokens))
                self.assertEqual(1, len(s.engine._current_turn_history('spell_cast')))
                self.private(s)
                self.replay(s, load=True)

    def test_finalization_rechecks_current_power_after_offer(self):
        from quorune.rules.casting.casualty_costs import expand_casualty_options, finalize_casualty_option
        s = self.session(702153013)
        source = self.add(s.engine, 'Join the Maestros', zone='hand')
        elf = self.add(s.engine, 'Llanowar Elves')
        elf.counters['+1/+1'] = 1
        self.ready(s, {'C': 4, 'B': 1})
        options = expand_casualty_options(s.engine, 'A', source, [{'id': 'normal'}],
                                          suppress_source_costs=False, mechanics=(), mandatory=())
        self.assertEqual(2, len(options))
        option = options[1]
        option['additional_costs'] = option.pop('_additional_option_costs')
        option['selected_additional_costs'] = [{'operation': 'sacrifice_one', 'cost_position': 0, 'card': elf.ref}]
        self.assertTrue(finalize_casualty_option(s.engine, 'A', source, dict(option), hint=False))
        del elf.counters['+1/+1']
        before = authoritative_state_hash(s.state)
        self.assertFalse(finalize_casualty_option(s.engine, 'A', source, option, hint=False))
        self.assertNotIn('casualty_paid', option)
        self.assertEqual(before, authoritative_state_hash(s.state))
