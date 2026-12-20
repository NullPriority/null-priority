from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import unittest
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_public_query_effect_amounts import query_amount_record


class FixedEnergyPaymentCompilerTests(unittest.TestCase):
    def test_energy_payment_missing_producer_and_open_cost_remain_untrusted(self):
        import json
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        next(r for r in raw['capabilities'] if r['id'] == 'cost.energy.fixed_resolution_payment').update(
            status='blocked', blockers=['Energy payment producer withdrawn'])
        text = 'Whenever this creature attacks, you may pay {E}{E}. If you do, put a +1/+1 counter on it.'
        self.assertNotEqual('exact', compile_oracle_card(query_amount_record(text, suffix=365203011,
            type_line='Creature — Rhino'), capability_registry=CapabilityRegistry(raw)).status)
        for cost in ('pay {E}{X}', 'pay {E} and 1 life', 'pay {E} any number of times'):
            self.assertIsNone(fixed_effect_payment_spec(cost))

    def test_attack_boost_requires_fixed_energy_and_original_attacker(self):
        text = 'Whenever this creature attacks, you may pay {E}. If you do, it gets +2/+0 until end of turn.'
        registry = load_default_capability_registry()
        def compile_text(line):
            return compile_oracle_card(query_amount_record(line, suffix=365203014, type_line='Creature — Cat'),
                                       capability_registry=registry)

        ir = compile_text(text)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual(text, node.text)
        self.assertIn('cost.energy.fixed_resolution_payment', node.capability_dependencies)
        self.assertIn('continuous.resolution.fixed_source_characteristics_until_end_of_turn',
                      node.capability_dependencies)
        result, = node.effects[0]['effects']
        self.assertEqual(('$source.zone_object', 2, 0), (result['card'], result['power'], result['toughness']))
        for old, new in (('{E}', '{E}{X}'), ('+2/+0', '+X/+0'), ('end of turn', 'your next turn'),
                         ('it gets', 'it and another creature get')):
            with self.subTest(new=new):
                self.assertNotEqual('exact', compile_text(text.replace(old, new)).status)

    def test_fixed_energy_payment_binds_cost_before_source_result(self):
        text = 'Whenever this creature attacks, you may pay {E}{E}. If you do, put a +1/+1 counter on it.'
        ir = compile_oracle_card(query_amount_record(text, suffix=365203001, type_line='Creature — Rhino'),
            capability_registry=load_default_capability_registry())
        self.assertEqual('exact', ir.status, ir.material_residuals)
        wrapper = ir.faces[0].nodes[0].effects[0]
        self.assertEqual('energy', wrapper['payment']['kind'])
        self.assertEqual(2, wrapper['payment']['amount'])
        self.assertEqual('$source.zone_object', wrapper['effects'][0]['card'])


class FixedEnergyPaymentModelTests(unittest.TestCase):
    def test_unavailable_counter_subject_is_empty_after_complete_shape_validation(self):
        from types import SimpleNamespace
        from quorune.semantic_runtime.counter_placement_handlers import FixedCounterPlacementHandler
        from quorune.semantic_runtime.context import SemanticNodeError
        context = SimpleNamespace(actor='A', default_reason='Unavailable original source')
        effect = {'op': 'place_counters', 'card': None, 'counter': '+1/+1', 'amount': 1, 'source': 'old-source'}
        plan = FixedCounterPlacementHandler().lower(effect, context)
        self.assertEqual((), plan.intents[0].object_refs)
        for malformed in ({**effect, 'unknown': True}, {**effect, 'amount': True},
                {**effect, 'counter': ''}, {**effect, 'source': None},
                {**effect, 'cards': ['other', 'subject']}):
            with self.assertRaises(SemanticNodeError):
                FixedCounterPlacementHandler().lower(malformed, context)

    def test_energy_payment_counter_transaction_mutant_is_killed(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.semantic_runtime.energy_payment import PayEnergyIntent
        from quorune.energy_payment import execute_energy_payment
        player = SimpleNamespace(energy=2, poison=0, counters={})
        host = SimpleNamespace(state=SimpleNamespace(players={'A': player}), _log=lambda *a, **k: None)
        with patch('quorune.counter_state.commit_counter_changes', return_value=()):
            execute_energy_payment(host, PayEnergyIntent('A', 'A', 2, 'Mutation'))
            with self.assertRaises(AssertionError):
                self.assertEqual(0, player.energy)

    def test_energy_cost_requires_full_resource_and_preserves_unrelated_counters(self):
        from types import SimpleNamespace
        from quorune.fixed_effect_payment import FixedEffectPaymentSpec
        from quorune.semantic_runtime.energy_payment import PayEnergyIntent
        from quorune.energy_payment import execute_energy_payment
        from quorune.errors import GameRuleError
        player = SimpleNamespace(energy=2, poison=4, counters={})
        host = SimpleNamespace(state=SimpleNamespace(players={'A': player}), _log=lambda *a, **k: None)
        spec = FixedEffectPaymentSpec('energy', amount=2)
        self.assertEqual(spec, FixedEffectPaymentSpec.from_dict(spec.to_dict()))
        execute_energy_payment(host, PayEnergyIntent('A', 'A', 2, 'Fixed test payment'))
        self.assertEqual((0, 4), (player.energy, player.poison))
        with self.assertRaises(GameRuleError):
            execute_energy_payment(host, PayEnergyIntent('A', 'A', 1, 'Unpayable'))
        self.assertEqual(0, player.energy)
        for amount in (-1, 0, True, 1.5):
            with self.assertRaises(ValueError):
                PayEnergyIntent('A', 'A', amount, 'Invalid')
        with self.assertRaises(ValueError):
            PayEnergyIntent('B', 'A', 1, 'Wrong payer')


class FixedEnergyPaymentActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'energy-payments.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/fixed-energy-payment-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Energy', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    import test_bound_effect_programs as _bound
    import test_live_battlefield_quantities as _live
    session = _bound.BoundEffectProgramRuntimeTests.session
    add = _bound.BoundEffectProgramRuntimeTests.add
    ready = _bound.BoundEffectProgramRuntimeTests.ready
    checkpoint = _bound.BoundEffectProgramRuntimeTests.checkpoint
    replay = _bound.BoundEffectProgramRuntimeTests.replay
    resolve = _bound.BoundEffectProgramRuntimeTests.resolve
    attack = _live.LiveBattlefieldQuantityActionTests.attack
    action = _live.LiveBattlefieldQuantityActionTests.action
    register_fixture_cards_on_add = True

    def test_entry_attack_and_artifact_damage_award_different_energy_batches(self):
        from inherited_composition_fixture import InheritedNativeFixture

        session = self.session(365203040)
        for name in ("Phyrexian Ironworks", "Automated Assembly Line"):
            self.add(session.engine, name)
        attackers = [self.add(session.engine, name) for name in ("Memnite", "Gingerbrute")]
        siphoner = self.add(session.engine, "Glint-Sleeve Siphoner", zone="hand")
        offer = self.ready(session, siphoner, {"C": 1, "B": 1})
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, session.state.players["A"].energy)
        self.attack(session, [*attackers, session.state.cards[siphoner.object_id]])
        while session.state.pending_decision.kind == "trigger.order":
            ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
            ordered = session.act("pilot:A", {"action_id": "order", "triggers": [r["id"] for r in ctx["triggers"]]})
            self.assertTrue(ordered.ok, ordered.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(3, session.state.players["A"].energy)
        InheritedNativeFixture.until(self, session, lambda g: g.state.phase_index >= 9)
        self.assertEqual(4, session.state.players["A"].energy)
        self.assertEqual(0, session.state.players["B"].energy)
        self.replay(session, load=True)

    def test_attack_energy_choice_changes_only_the_attacker_until_end_of_turn(self):
        from quorune.record import authoritative_state_hash
        cases = (
            ('Aetherstream Leopard', {'G': 1, 'C': 2}, 1, (2, 3), (4, 3)),
            ('Riparian Tiger', {'G': 2, 'C': 3}, 2, (4, 4), (6, 6)),
        )
        for name, mana, energy, normal, boosted in cases:
            for pay in (True, False):
                with self.subTest(name=name, pay=pay):
                    session = self.session(365203020 + 2 * energy + pay)
                    source = self.add(session.engine, name, zone='hand')
                    other = self.add(session.engine, name, ref='other')
                    offer = self.ready(session, source, mana)
                    self.checkpoint(session)
                    cast = session.act('pilot:A', {'action_id': offer['id'], 'pay': 'auto'})
                    self.assertTrue(cast.ok, cast.summary)
                    self.resolve(session)
                    self.assertEqual(energy, session.state.players['A'].energy)
                    self.attack(session, [session.state.cards[source.object_id]])
                    self.assertEqual('semantic.choice', self.resolve(session).kind)
                    session = self.replay(session, load=True)
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act('pilot:B', {'action_id': 'choose', 'pay': True}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    accepted = session.act('pilot:A', {'action_id': 'choose', 'pay': pay})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.resolve(session)
                    self.assertEqual(0 if pay else energy, session.state.players['A'].energy)
                    for card, expected in ((source, boosted if pay else normal), (other, normal)):
                        self.assertEqual(expected, tuple(session.engine._numeric_stat(card.object_id, field)
                                                         for field in ('power', 'toughness')))
                    self.replay(session)

    def test_original_thriving_rhino_cast_attack_payment_decline_and_pending_replay(self):
        from quorune.record import authoritative_state_hash
        for pay in (True, False):
            with self.subTest(pay=pay):
                session = self.session(365203002 + pay)
                source = self.add(session.engine, 'Thriving Rhino', zone='hand')
                offer = self.ready(session, source, {'G': 1, 'C': 2})
                self.checkpoint(session)
                accepted = session.act('pilot:A', {'action_id': offer['id'], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual(2, session.state.players['A'].energy)
                self.attack(session, [session.state.cards[source.object_id]])
                self.assertEqual('semantic.choice', self.resolve(session).kind)
                for seat in 'BCD':
                    self.assertIsNone(session.packet('pilot:' + seat, full=True)['decision'])
                session = self.replay(session, load=True)
                for principal, amount in (('pilot:B', True), ('pilot:A', 'true')):
                    before = authoritative_state_hash(session.state)
                    denied = session.act(principal, {'action_id': 'choose', 'pay': amount})
                    self.assertFalse(denied.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act('pilot:A', {'action_id': 'choose', 'pay': pay})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual(0 if pay else 2, session.state.players['A'].energy)
                self.assertEqual(int(pay), session.state.cards[source.object_id].counters.get('+1/+1', 0))
                self.replay(session)

    def test_original_aether_chaser_pays_energy_then_creates_exact_servo(self):
        session = self.session(365203004)
        source = self.add(session.engine, 'Aether Chaser', zone='hand')
        offer = self.ready(session, source, {'R': 1, 'C': 1})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': offer['id'], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.assertEqual(2, session.state.players['A'].energy)
        self.attack(session, [session.state.cards[source.object_id]])
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        session = self.replay(session, load=True)
        accepted = session.act('pilot:A', {'action_id': 'choose', 'pay': True})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        tokens = [c for c in session.state.cards.values() if c.zone == 'battlefield' and c.is_token]
        self.assertEqual(1, len(tokens))
        data = session.engine._effective_card_data(tokens[0])
        self.assertIn('Artifact Creature', data['type_line'])
        self.assertIn('Servo', data['type_line'])
        self.assertEqual([], data['colors'])
        self.assertEqual(('1', '1'), (data['power'], data['toughness']))
        self.assertEqual(0, session.state.players['A'].energy)
        self.replay(session)

    def test_original_rhino_blink_cannot_receive_old_counter_and_insufficient_payment_rejects(self):
        from quorune.record import authoritative_state_hash
        session = self.session(365203005)
        engine = session.engine
        source = self.add(engine, 'Thriving Rhino')
        blink = self.add(engine, 'Cloudshift', zone='hand')
        engine.state.players['A'].energy = 2
        engine.state.players['A'].mana_pool['W'] = 1
        self.attack(session, [source])
        self.action(session, blink, targets=[source.ref])
        for _ in range(4):
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        session = self.replay(session, load=True)
        self.assertEqual(4, session.state.players['A'].energy)
        accepted = session.act('pilot:A', {'action_id': 'choose', 'pay': True})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual(2, session.state.players['A'].energy)
        self.assertEqual(0, session.state.cards[source.object_id].counters.get('+1/+1', 0))
        self.replay(session)
        # A separate exact-action initial state has fewer than the printed cost.
        session = self.session(365203006)
        source = self.add(session.engine, 'Thriving Rhino')
        session.state.players['A'].energy = 1
        self.attack(session, [source])
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:A', {'action_id': 'choose', 'pay': True})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A', {'action_id': 'choose', 'pay': False}).ok)
        self.resolve(session)
        self.assertEqual(1, session.state.players['A'].energy)
        self.replay(session)

    def test_original_eddytrail_hawk_selects_target_before_energy_choice(self):
        from quorune.record import authoritative_state_hash
        session = self.session(365203007)
        engine = session.engine
        source = self.add(engine, 'Eddytrail Hawk', zone='hand')
        body = self.add(engine, 'Generic Bound Body')
        enemy = self.add(engine, 'Generic Bound Body', seat='B', ref='energy-wrong-target')
        offer = self.ready(session, source, {'W': 1, 'C': 1})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': offer['id'], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.assertEqual(2, session.state.players['A'].energy)
        self.attack(session, [session.state.cards[source.object_id], body])
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        for target in (source.ref, enemy.ref):
            before = authoritative_state_hash(session.state)
            denied = session.act('pilot:A', {'action_id': 'choose', 'targets': [target]})
            self.assertFalse(denied.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        chosen = session.act('pilot:A', {'action_id': 'choose', 'targets': [body.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        session = self.replay(session, load=True)
        paid = session.act('pilot:A', {'action_id': 'choose', 'pay': True})
        self.assertTrue(paid.ok, paid.summary)
        self.resolve(session)
        self.assertEqual(1, session.state.players['A'].energy)
        self.assertIn('flying', session.engine._combat_keywords(session.state.cards[body.object_id]))
        self.assertNotIn('flying', session.engine._combat_keywords(session.state.cards[enemy.object_id]))
        self.replay(session)
