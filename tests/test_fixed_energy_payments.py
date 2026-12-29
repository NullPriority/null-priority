from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import unittest
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_public_query_effect_amounts import query_amount_record
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck
from tests.engine_card_fixture_support import bind_witness_methods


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


import test_bound_effect_programs as _bound
@bind_witness_methods(_bound.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "replay", "resolve")
class FixedEnergyPaymentActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'energy-payments.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/fixed-energy-payment-cards.json'], path)
        attach_fixture_db_deck(cls, path, 'Energy')

    tearDownClass = native_database_teardown()

    import test_live_battlefield_quantities as _live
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
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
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
                accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'pay': pay})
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
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'pay': True})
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
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'pay': True})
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
        chosen = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'targets': [body.ref]})
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        session = self.replay(session, load=True)
        paid = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'pay': True})
        self.resolve(session)
        self.assertEqual(1, session.state.players['A'].energy)
        self.assertIn('flying', session.engine._combat_keywords(session.state.cards[body.object_id]))
        self.assertNotIn('flying', session.engine._combat_keywords(session.state.cards[enemy.object_id]))
        self.replay(session)


class PaidAttackingCounterTests(InheritedNativeFixture, unittest.TestCase):
    ROC = "Aetherstorm Roc"
    DOMINATOR = "Assaultron Dominator"
    IDS = {ROC: "06f09e5a-5cfb-437f-9dd1-1682d71f4e7f", DOMINATOR: "2c7818f4-a818-4603-9af1-05aee2d56ec8"}
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Declared attackers", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, name, energy=0, *, zone="battlefield", seat="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        card = self.add(game.engine, name, seat=seat, zone=zone)
        self.assertEqual(self.IDS[name], card.oracle_id)
        self.assert_closed(game, card)
        game.state.players["A"].energy = energy
        card.acquired_control_turn_count = -1
        return game, card

    def _reject(self, game, seat="A", **answer):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:" + seat, {"action_id": "choose", **answer},
        )

    def _choose(self, game, **answer):
        self._reject(game, "B", **answer)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", **answer})

    def _decision(self, game, kind):
        self.assertEqual(kind, game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True)["decision"])
        return game.packet("pilot:A", full=True)["decision"]["ctx"]

    def _offer(self, game):
        self.assertIsNotNone(self.resolve(game))
        ctx = self._decision(game, "semantic.choice")
        self.assertEqual("offer_optional_mana_payment", ctx["operation"])
        self._reject(game, pay="true")

    def _kinds(self, game):
        self.assertIsNotNone(self.resolve(game))
        ctx = self._decision(game, "semantic.choice")
        self.assertEqual("choose_option", ctx["operation"])
        self.assertEqual(["+1/+1", "first strike", "trample"], [o["id"] for o in ctx["options"]])

    def _paid(self, game, *amounts):
        self.assertEqual(list(amounts), [event.details["amount"] for event in game.state.events
                                         if event.code == "energy.pay" and event.details["player"] == "A"])

    def _attacking_entry(self, name, seed):
        game, source = self._scene(seed, name, 2, zone="hand" if name == self.ROC else "battlefield")
        boar = self.add(game.engine, "Ilharg, the Raze-Boar")
        boar.acquired_control_turn_count = -1
        entering = source if name == self.ROC else self.add(game.engine, "Memnite", zone="hand")
        scenario.prepare_checkpoint(self, game, boar, entering)
        self.attack(game, [(boar, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._choose(game, card=entering.ref)
        self._choose(game, choice="C")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("C", game.state.combat.attackers[entering.object_id])
        self.assertEqual(2 + int(name == self.ROC), game.state.players["A"].energy)
        self.assertFalse(game.state.cards[entering.object_id].counters)
        self._paid(game)
        self.replay(game, load=True)

    def test_roc_entry_and_flying(self):
        game, roc = self._scene(2406001, self.ROC, zone="hand")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        other = self.add(game.engine, "Memnite", zone="hand")
        enemy = self.add(game.engine, "Ashcoat Bear", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"G": 2})
        scenario.prepare_checkpoint(self, game, flicker, enemy, mana={"C": 4, "W": 2, "U": 1})
        self.cast_for(game, "A", roc, reserve={"U": 1, "C": 2})
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, roc))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.players["A"].energy)
        self.cast_for(game, "B", enemy)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.cast_for(game, "A", other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].energy)
        self.cast_for(game, "A", flicker, [roc.ref, other.ref])
        self.resolve_top(game)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        items = game.state.pending_trigger_batches[0].items
        self.assertCountEqual([roc.ref, other.ref], [i.event_facts["card"] for i in items])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": [i.ref for i in items]})
        self.assertEqual(2, self.trigger_count(game, roc))
        game = self.replay(game, load=True)
        for energy in (3, 4):
            self.resolve_top(game)
            self.assertEqual(energy, game.state.players["A"].energy)
        self.assertEqual(0, game.state.players["B"].energy)
        self.replay(game)

        game, roc = self._scene(2406002, self.ROC)
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        flyer = self.add(game.engine, "Wind Drake", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.assertIn("flying", game.engine._combat_keywords(roc))
        self.attack(game, [(roc, "B")])
        self._choose(game, targets=[])
        self._offer(game)
        self._choose(game, pay=False)
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(roc.ref, legal.get(ground.ref, []))
        self.assertIn(roc.ref, legal[flyer.ref])
        self._reject(game, "B", action_id="block", blocks={ground.ref: roc.ref})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {flyer.ref: roc.ref}})
        self.replay(game, load=True)

    def test_roc_announcement_and_optional_zero(self):
        self._attacking_entry(self.ROC, 2406003)
        for index, (recipient, energy, pay) in enumerate((
            ("player", 2, True), ("walker", 1, False), ("battle", 3, False),
        )):
            with self.subTest(recipient=recipient):
                game, roc = self._scene(2406010 + index, self.ROC, energy)
                wing = self.add(game.engine, "Memnite")
                wing.acquired_control_turn_count = -1
                legal = self.add(game.engine, "Wind Drake", seat="B")
                foreign = self.add(game.engine, "Giant Spider", seat="C")
                destination = "B"
                if recipient == "walker":
                    target = self.add(game.engine, "Jace Beleren", seat="B")
                    target.counters["loyalty"] = 3
                    destination = target.ref
                if recipient == "battle":
                    target = self.add(game.engine, "Invasion of Zendikar", seat="C")
                    target.counters["defense"], target.battle_protector = 3, "B"
                    destination = target.ref
                scenario.prepare_checkpoint(self, game)
                self.attack(game, [(roc, destination), (wing, "C")])
                self._decision(game, "semantic.target")
                for refs in ([foreign.ref], [wing.ref], [roc.ref], [legal.ref, legal.ref]):
                    self._reject(game, targets=refs)
                game = self.replay(game, load=True)
                selected = [] if pay else [legal.ref]
                self._choose(game, targets=selected)
                trigger, = game.state.stack
                self.assertEqual((roc.object_id, "B", selected),
                                 (trigger.source_object_id, trigger.context["defending_player"], trigger.targets))
                self._offer(game)
                self._reject(game, targets=[legal.ref], pay=True)
                if energy < 2:
                    self._reject(game, pay=True)
                self.assertEqual(energy, game.state.players["A"].energy)
                self._choose(game, pay=pay)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(energy - 2 * pay, game.state.players["A"].energy)
                self.assertEqual(int(pay), game.state.cards[roc.object_id].counters.get("+1/+1", 0))
                self.assertFalse(game.state.cards[legal.object_id].tapped)
                self._paid(game, *([2] if pay else []))
                self.replay(game, load=True)

    def test_roc_recheck_before_payment(self):
        for index, response in enumerate(("Unsummon", "Cloudshift")):
            with self.subTest(response=response):
                game, roc = self._scene(2406020 + index, self.ROC, 3)
                creature = self.add(game.engine, "Giant Spider", seat="B")
                identity = creature.logical_object_id
                spell = self.add(game.engine, response, zone="hand", seat="B")
                self.add(game.engine, "Island" if index == 0 else "Plains", seat="B")
                scenario.prepare_checkpoint(self, game, spell)
                self.attack(game, [(roc, "B")])
                self._choose(game, targets=[creature.ref])
                self.cast_for(game, "B", spell, [creature.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                current = game.state.cards[creature.object_id]
                self.assertNotEqual(identity, current.logical_object_id)
                self.assertEqual("battlefield" if index else "hand", current.zone)
                self.assertEqual([creature.ref], game.state.stack[-1].targets)
                self.assertIsNone(self.resolve(game))
                self._reject(game, pay=True)
                self._paid(game)
                self.assertEqual(3, game.state.players["A"].energy)
                self.assertFalse(game.state.cards[roc.object_id].counters)
                self.assertFalse(game.state.cards[creature.object_id].tapped)
                self.replay(game, load=True)

        for blink in (False, True):
            with self.subTest(reselected_then_blinked=blink):
                game, source = self._scene(2406022 + int(blink), self.ROC, 2)
                blocker = self.add(game.engine, "Wind Drake", seat="B")
                other = self.add(game.engine, "Giant Spider", seat="C")
                signpost = self.add(game.engine, "Misleading Signpost", seat="B", zone="hand")
                for i in range(3):
                    self.add(game.engine, "Island", seat="B", ref=f"signpost-{i}")
                if blink:
                    exile = self.add(game.engine, "Cloudshift", zone="hand")
                    self.add(game.engine, "Plains")
                scenario.prepare_checkpoint(self, game, signpost)
                self.attack(game, [(source, "B")])
                self._choose(game, targets=[blocker.ref])
                original = source.logical_object_id
                trigger = game.state.stack[-1].ref
                self.cast_for(game, "B", signpost)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "targets": [source.ref]})
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "C"})
                self.assertEqual("C", game.state.combat.attackers[source.object_id])
                if blink:
                    self.cast_for(game, "A", exile, [source.ref])
                    self.resolve_top(game)
                    self.assertNotIn(source.object_id, game.state.combat.attackers)
                    self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                previous = game.state.combat.last_attacks[source.object_id]
                self.assertEqual((original, "C"), (previous["attacker"], previous["defending_player"]))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertTrue(any(e.code == "stack.counter" and e.details.get("stack") == trigger
                                    and e.details.get("reason") == "all targets illegal on resolution"
                                    for e in game.state.events))
                self._paid(game)
                self.assertEqual(2 + int(blink), game.state.players["A"].energy)
                self.assertFalse(game.state.cards[source.object_id].counters)
                self.assertFalse(any(game.state.cards[c.object_id].tapped for c in (blocker, other)))
                self.replay(game, load=True)

    def test_roc_payment_counter_and_tap(self):
        for index, (modifier, count) in enumerate(((None, 1), ("Hardened Scales", 2), ("Solemnity", 0))):
            with self.subTest(modifier=modifier):
                game, roc = self._scene(2406030 + index, self.ROC, 3)
                blocker = self.add(game.engine, "Giant Spider", seat="B")
                other = self.add(game.engine, "Wind Drake", seat="B")
                land = self.add(game.engine, "Mountain")
                if modifier:
                    self.assert_closed(game, self.add(game.engine, modifier))
                scenario.prepare_checkpoint(self, game)
                self.attack(game, [(roc, "B")])
                self._choose(game, targets=[blocker.ref])
                self._offer(game)
                self.assertFalse(game.state.cards[blocker.object_id].tapped)
                game = self.replay(game, load=True)
                self._choose(game, pay=True)
                self.assertIsNone(self.resolve(game))
                self._reject(game, pay=True)
                self.assertEqual(1, game.state.players["A"].energy)
                self._paid(game, 2)
                self.assertEqual(count, game.state.cards[roc.object_id].counters.get("+1/+1", 0))
                self.assertTrue(game.state.cards[blocker.object_id].tapped)
                self.assertFalse(game.state.cards[land.object_id].tapped)
                self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
                legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                self.assertNotIn(roc.ref, legal.get(blocker.ref, []))
                self.assertIn(roc.ref, legal[other.ref])
                self.replay(game, load=True)

    def test_dominator_enter_and_per_attacker_order(self):
        game, source = self._scene(2406040, self.DOMINATOR, zone="hand")
        give = self.add(game.engine, "Donate", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand", seat="B")
        self.add(game.engine, "Plains", seat="B")
        own = self.add(game.engine, "Memnite")
        own.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, give, blink, mana={"C": 3, "R": 1, "U": 1})
        self.cast_for(game, "A", source, reserve={"C": 2, "U": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].energy)
        original = game.state.cards[source.object_id].logical_object_id
        self.cast_for(game, "A", give, ["B", source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.cast_for(game, "B", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
        self.assertEqual("B", game.state.stack[-1].controller)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([2, 2], [game.state.players[seat].energy for seat in "AB"])
        self.attack(game, [(own, "B")])
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

        game, source = self._scene(2406041, self.DOMINATOR, 1)
        self.add(game.engine, "Fervor")
        create = self.add(game.engine, "Servo Exhibition", zone="hand")
        normal = self.add(game.engine, "Grizzly Bears")
        scenario.prepare_checkpoint(self, game, create, mana={"C": 1, "W": 1})
        self.cast_for(game, "A", create)
        self.assertIsNone(self.resolve(game))
        first, second = [c for c in game.state.cards.values() if c.is_token and c.printed_name == "Servo Token"]
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "attack", "attackers": {
            source.ref: "B", first.ref: "C", second.ref: "D", normal.ref: "B",
        }})
        self._decision(game, "trigger.order")
        occurrences = game.state.pending_trigger_batches[0].items
        self.assertEqual(3, len(occurrences))
        by_ref = {i.event_facts["card"]: i.ref for i in occurrences}
        self.assertEqual({source.ref, first.ref, second.ref}, set(by_ref))
        game = self.replay(game, load=True)
        self._reject(game, action_id="order", triggers=[by_ref[first.ref]] * 3)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": [
            by_ref[source.ref], by_ref[second.ref], by_ref[first.ref],
        ]})
        self.assertEqual(3, self.trigger_count(game, source))
        self.assertEqual(first.ref, game.state.stack[-1].context["card"])
        self._offer(game)
        self._choose(game, pay=False)
        self._offer(game)
        self.assertEqual(1, game.state.players["A"].energy)
        self.assertEqual(second.ref, game.state.stack[-1].context["card"])
        self._choose(game, pay=True)
        self._kinds(game)
        self._choose(game, choice="first strike")
        self._offer(game)
        self.assertEqual(0, game.state.players["A"].energy)
        self._reject(game, pay=True)
        self._choose(game, pay=False)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[second.object_id].counters["first strike"])
        for card in (first, normal, source):
            self.assertFalse(game.state.cards[card.object_id].counters)
        self._paid(game, 1)
        self.replay(game, load=True)
        self._attacking_entry(self.DOMINATOR, 2406042)

    def test_dominator_each_kind_after_payment(self):
        for index, (kind, modifier, existing, placed) in enumerate((
            ("+1/+1", None, 0, 1), ("first strike", None, 0, 1), ("trample", None, 0, 1),
            ("first strike", "Doubling Season", 1, 2), ("trample", "Solemnity", 0, 0),
        )):
            with self.subTest(counter=kind, prior=existing, modifier=modifier):
                game, source = self._scene(2406050 + index, self.DOMINATOR, 2)
                body = self.add(game.engine, "Memnite")
                body.acquired_control_turn_count = -1
                if existing:
                    body.counters[kind] = existing
                if modifier:
                    self.assert_closed(game, self.add(game.engine, modifier))
                scenario.prepare_checkpoint(self, game)
                self.attack(game, [(body, "B")])
                trigger, = game.state.stack
                self.assertEqual((source.object_id, body.ref, []),
                                 (trigger.source_object_id, trigger.context["card"], trigger.targets))
                self._offer(game)
                self._reject(game, pay=True, choice=kind)
                self.assertEqual(2, game.state.players["A"].energy)
                game = self.replay(game, load=True)
                self._choose(game, pay=True)
                self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                self._kinds(game)
                self.assertEqual(1, game.state.players["A"].energy)
                self.assertEqual(existing, game.state.cards[body.object_id].counters.get(kind, 0))
                self.assertFalse(game.state.cards[source.object_id].tapped)
                self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
                self._paid(game, 1)
                game = self.replay(game, load=True)
                for invalid in ({"choice": "vigilance"}, {"pay": True}, {"choice": kind, "pay": True},
                                {"choice": kind, "targets": [source.ref]}, {"choice": kind, "card": source.ref}):
                    self._reject(game, **invalid)
                self._choose(game, choice=kind)
                self.assertIsNone(self.resolve(game))
                self._reject(game, choice=kind)
                current = game.state.cards[body.object_id]
                self.assertEqual(existing + placed, current.counters.get(kind, 0))
                self.assertFalse(game.state.cards[source.object_id].counters)
                if kind == "+1/+1":
                    self.assertEqual([2, 2], [game.engine._numeric_stat(body.object_id, stat)
                                              for stat in ("power", "toughness")])
                else:
                    self.assertEqual(bool(existing + placed), kind in game.engine._combat_keywords(current))
                self.assertEqual(1, game.state.players["A"].energy)
                self._paid(game, 1)
                self.replay(game, load=True)

    def test_stale_attacker_denial_and_replay(self):
        for index, name in enumerate((self.ROC, self.DOMINATOR)):
            with self.subTest(attack=name):
                game, source = self._scene(2406060 + index, name, 2)
                attacker = source if name == self.ROC else self.add(game.engine, "Memnite")
                attacker.acquired_control_turn_count = -1
                old = attacker.logical_object_id
                blocker = self.add(game.engine, "Wind Drake", seat="B")
                blink = self.add(game.engine, "Cloudshift", zone="hand")
                self.add(game.engine, "Plains")
                scenario.prepare_checkpoint(self, game, blink)
                self.attack(game, [(attacker, "B")])
                if name == self.ROC:
                    self._choose(game, targets=[blocker.ref])
                self.cast_for(game, "A", blink, [attacker.ref])
                self._offer(game)
                self.assertNotEqual(old, game.state.cards[attacker.object_id].logical_object_id)
                self.assertEqual(3 if name == self.ROC else 2, game.state.players["A"].energy)
                game = self.replay(game, load=True)
                self._choose(game, pay=True)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.cards[attacker.object_id].counters)
                self.assertEqual(1, game.state.players["A"].energy)
                self.assertEqual(name == self.ROC, game.state.cards[blocker.object_id].tapped)
                self._paid(game, 2 if name == self.ROC else 1)
                self.replay(game, load=True)

        game, source = self._scene(2406062, self.ROC, 2)
        blocker = self.add(game.engine, "Giant Spider", seat="B")
        steal = self.add(game.engine, "Word of Seizing", seat="C", zone="hand")
        game.state.players["C"].energy = 5
        for index in range(5):
            self.add(game.engine, "Mountain", seat="C", ref=f"seizure-{index}")
        scenario.prepare_checkpoint(self, game, steal)
        self.attack(game, [(source, "B")])
        self._choose(game, targets=[blocker.ref])
        self.cast_for(game, "C", steal, [source.ref])
        self._offer(game)
        self.assertEqual("C", game.state.cards[source.object_id].controller)
        self._reject(game, "C", pay=True)
        self._choose(game, pay=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([0, 5], [game.state.players[s].energy for s in "AC"])
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertTrue(game.state.cards[blocker.object_id].tapped)
        self.replay(game, load=True)

        game, source = self._scene(2406063, self.DOMINATOR, 1)
        attacker = self.add(game.engine, "Memnite")
        attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "B")])
        self._offer(game)
        self._choose(game, pay=True)
        self._kinds(game)
        stale = self.replay(game, load=True)
        stale.engine.move_card(attacker.object_id, "hand", reason="Invalidate the pending subject")
        stale.engine.move_card(attacker.object_id, "battlefield", reason="A new incarnation")
        self.assertNotEqual(attacker.logical_object_id, stale.state.cards[attacker.object_id].logical_object_id)
        self._reject(stale, choice="trample")
        self.assertFalse(stale.state.cards[attacker.object_id].counters)
        self._choose(game, choice="trample")
        self.assertIsNone(self.resolve(game))
        self.assertIn("trample", game.engine._combat_keywords(game.state.cards[attacker.object_id]))
        self.replay(game, load=True)

    def _registered(self, name):
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup(name, fuzzy=False)
        self.assertEqual(self.IDS[name], record.oracle_id)
        self.assertEqual(12 if name == self.ROC else 10, len(self.db.rulings(record)))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=self.PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(record.oracle_text.splitlines(), [record.oracle_text[n.span.start:n.span.end] for n in nodes])
        self.assertTrue(all(n.exact and n.lowerable for n in nodes))
        report, registered = register_card(self.db, self.registry, name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        programs = registered.programs_for_oracle(record.oracle_id)
        self.assertEqual(len(nodes), len(programs))
        attack, = [p for p in programs if p.event == "creature.attacks"]
        self.assertEqual("trigger:front:n3" if name == self.ROC else "trigger:front:n2", attack.ability_id)
        self.assertFalse(attack.requires_arbiter)
        self.assertEqual("battlefield", attack.active_zone)
        self.assertIsNone(attack.trigger_limit)
        self.assertIsNone(attack.cost_schema)
        return record, attack

    def test_independent_counter_result_correspondence(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.fixed_effect_payment_shapes import fixed_payment_result_capabilities

        def strict(program):
            return bind_semantic_program_runtime(program, capability_registry=self.registry,
                                                 profile=self.PROFILE)["strict"]

        for name in (self.ROC, self.DOMINATOR):
            with self.subTest(printed=name):
                record, attack = self._registered(name)
                self.assertTrue(strict(attack))
                wrapper, = thaw_value(attack.effects)
                schema = thaw_value(attack.target_schema)
                self.assertEqual(("offer_optional_mana_payment", 2, "$controller", "energy", 2 if name == self.ROC else 1),
                                 (wrapper["op"], wrapper["schema_version"], wrapper["player"],
                                  wrapper["payment"]["kind"], wrapper["payment"]["amount"]))
                children = wrapper["effects"]
                caps = fixed_payment_result_capabilities(
                    effects=children, target_schema=schema, mechanic_ids=attack.coverage,
                )
                self.assertIn("counter.producer.fixed_effect", caps)
                bad = [{**wrapper, "player": "B"}, {**wrapper, "schema_version": True},
                       {**wrapper, "effects": [*children, children[0]]}, {**wrapper, "effects": []}]
                for amount in (True, 0, 3):
                    bad.append({**wrapper, "payment": {**wrapper["payment"], "amount": amount}})
                variants = [("If you do", "When you do"), ("you may pay", "pay")]
                if name == self.ROC:
                    self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"], "up_to": 1,
                                      "types_any": ["creature"], "controller_seat": "$context.defending_player"}, schema)
                    self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, attack.event_condition)
                    self.assertEqual([
                        {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
                         "amount": 1, "counter": "+1/+1"},
                        {"op": "tap_targets", "cards": "$targets", "maximum_targets": 1},
                    ], children)
                    self.assertIn("permanent.tap.effect", caps)
                    first, tap = children
                    for changed in ([tap, first], [first], [{**first, "card": "$source"}, tap],
                                    [{**first, "amount": True}, tap], [first, {**tap, "maximum_targets": True}]):
                        bad.append({**wrapper, "effects": changed})
                    for change in ({"controller_seat": "$controller"}, {"up_to": True}, {"up_to": 2}):
                        self.assertFalse(strict(replace(attack, target_schema={**schema, **change})))
                    variants += [("up to one", "up to two"), ("defending player", "an opponent")]
                else:
                    self.assertIsNone(schema)
                    self.assertEqual({"all": [
                        {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["artifact"]},
                        {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    ]}, thaw_value(attack.event_condition))
                    choice, = children
                    self.assertIn("counter.characteristic.keyword", caps)
                    self.assertEqual("choose_option", choice["op"])
                    self.assertEqual(["+1/+1", "first strike", "trample"], [o["id"] for o in choice["options"]])
                    branches = choice["then_by_choice"]
                    for kind in ("+1/+1", "first strike", "trample"):
                        self.assertEqual([{"op": "place_counters", "card": "$context.card", "source": "$stack",
                                           "counter": kind, "amount": 1}], branches[kind])
                    for change in ({"options": choice["options"][:2]},
                                   {"options": [{**o, "label": "Wrong"} for o in choice["options"]]},
                                   {"then_by_choice": {**branches, "trample": branches["first strike"]}},
                                   {"paid_attacker_counter_choice": True}):
                        bad.append({**wrapper, "effects": [{**choice, **change}]})
                    variants += [("an artifact creature", "a nontoken artifact creature"),
                                 ("an artifact creature you control attacks", "one or more artifact creatures you control attack"),
                                 ("or trample", "or vigilance")]
                for modified in bad:
                    self.assertFalse(strict(replace(attack, effects=[modified])), modified)
                for changed in ({"event": "permanent.enter"}, {"event_condition": None}, {"active_zone": "graveyard"}):
                    self.assertFalse(strict(replace(attack, **changed)))
                for before, after in variants:
                    self.assertIn(before, record.oracle_text)
                    adjacent = replace(record, oracle_text=record.oracle_text.replace(before, after))
                    ir = compile_oracle_card(adjacent, capability_registry=self.registry, capability_profile=self.PROFILE)
                    self.assertNotEqual("exact", ir.status, after)
                self.assertTrue(strict(attack))

    def test_payment_withdrawal_and_omission_restore(self):
        from copy import deepcopy
        from dataclasses import replace
        from unittest.mock import patch

        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.record import authoritative_state_hash
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        evidence = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        common = {"cost.energy.fixed_resolution_payment", "counter.placement.quantity_replacement",
                  "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
                  "effect.choice.optional_fixed_mana_payment", "trigger.placement.apnap"}
        roots = {self.ROC: "trigger.attack.pay_two_energy_counter_and_tap",
                 self.DOMINATOR: "trigger.attack.artifact_creature_may_pay_energy_choice_counter"}
        for index, name in enumerate((self.ROC, self.DOMINATOR)):
            record, attack = self._registered(name)
            required = common | {roots[name]}
            if name == self.ROC:
                required.update({"trigger.event.normalized_self_attack", "target.revalidate_resolution",
                                 "resolution.effect.fixed_homogeneous_target_set", "resolution.effect_sequence.fixed_clauses",
                                 "permanent.tap.effect"})
            else:
                required.update({"trigger.event.normalized_public_action", "trigger.event.qualified_attack_singular",
                                 "counter.characteristic.keyword"})
            self.assertTrue(required <= set(attack.capability_dependencies))
            for missing in sorted(required):
                with self.subTest(card=name, withdrawal=missing):
                    retained = [c for c in attack.capability_dependencies if c != missing]
                    changed = replace(attack, capability_dependencies=retained,
                                      capability_closure=self.registry.closure(retained, profile=self.PROFILE).to_dict())
                    denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=self.PROFILE)
                    self.assertFalse(denied["strict"], denied)
                    altered = deepcopy(raw)
                    next(r for r in altered["capabilities"] if r["id"] == missing).update(
                        status="blocked", blockers=["Withdrawn paid attack authority"],
                    )
                    withdrawn = build_verified_capability_registry(altered, declaration_source=evidence,
                                                                   discovered_test_ids=discovered)
                    ir = compile_oracle_card(record, capability_registry=withdrawn, capability_profile=self.PROFILE)
                    self.assertNotEqual("exact", ir.status)
                    self.assertFalse(ir.faces[0].nodes[-1].exact)
                    blockers = {b for residual in ir.material_residuals for b in residual.blockers}
                    self.assertIn("capability:status:" + missing + ":blocked", blockers)
                    self.assertFalse(any("unverified" in b for b in blockers))
                    if missing == roots[name]:
                        self.assertTrue(all(n.exact for n in ir.faces[0].nodes[:-1]))
                        control = compile_oracle_card(self.db.lookup("Thriving Rhino"), capability_registry=withdrawn,
                                                      capability_profile=self.PROFILE)
                        self.assertEqual("exact", control.status, control.material_residuals)
            self.assertTrue(bind_semantic_program_runtime(
                attack, capability_registry=self.registry, profile=self.PROFILE,
            )["strict"])
            game, source = self._scene(2406070 + index, name, 2)
            blocker = self.add(game.engine, "Wind Drake", seat="B")
            scenario.prepare_checkpoint(self, game)
            self.attack(game, [(source, "B")])
            if name == self.ROC:
                self._choose(game, targets=[blocker.ref])
            self._offer(game)
            before = authoritative_state_hash(game.state)

            def finish(branch):
                self._choose(branch, pay=True)
                if name == self.DOMINATOR:
                    self._kinds(branch)
                    self._choose(branch, choice="+1/+1")
                self.assertIsNone(self.resolve(branch))
                self._paid(branch, 2 if name == self.ROC else 1)
                self.assertEqual(index, branch.state.players["A"].energy)
                return (branch.state.cards[source.object_id].counters.get("+1/+1", 0),
                        branch.state.cards[blocker.object_id].tapped)

            skipped = self.replay(game, load=True)
            with patch.object(type(game.engine), "place_counters_intent", return_value=()) as omitted:
                self.assertEqual((0, name == self.ROC), finish(skipped))
            self.assertTrue(omitted.called)
            if name == self.ROC:
                untapped = self.replay(game, load=True)
                with patch("quorune.tap_state.set_permanent_tapped", return_value=False) as omitted_tap:
                    self.assertEqual((1, False), finish(untapped))
                self.assertTrue(omitted_tap.called)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual((1, name == self.ROC), finish(game))
            self.replay(game, load=True)


class CombatEnergyBonusTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.3d and 608.2b select the creature before the one resolution payment."""

    cases = (
        ("Smelted Chargebug", "creature.attacks", "menace"),
        ("Conduit Goblin", "step.begin", "haste"),
    )
    _reject = PaidAttackingCounterTests._reject
    _choose = PaidAttackingCounterTests._choose
    _decision = PaidAttackingCounterTests._decision
    _offer = PaidAttackingCounterTests._offer
    _paid = PaidAttackingCounterTests._paid

    @classmethod
    def setUpClass(cls):
        import json
        import tempfile
        from pathlib import Path
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        shared = {
            "cmc": 2.0, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2024-06-14", "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "not_legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal",
                "pioneer": "not_legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal",
                "tlr": "legal", "vintage": "legal",
            },
        }
        cards = [
            {
                **shared, "oracle_id": "8bc30bd5-554e-4fcf-9dec-c7634921858a", "name": "Smelted Chargebug",
                "mana_cost": "{1}{R}", "type_line": "Artifact Creature — Insect",
                "power": "1", "toughness": "3", "keywords": ["Menace"],
                "colors": ["R"], "color_identity": ["R"],
                "oracle_text": (
                    "Menace\nWhen this creature enters, you get {E}{E} (two energy counters).\n"
                    "Whenever this creature attacks, you may pay {E}. If you do, another target attacking "
                    "creature gets +1/+0 and gains menace until end of turn."
                ),
            },
            {
                **shared, "oracle_id": "0d3a38ff-4b75-4e97-9d8f-c54f441f8208", "name": "Conduit Goblin",
                "mana_cost": "{R}{W}", "type_line": "Creature — Goblin Warrior",
                "power": "2", "toughness": "2", "keywords": [],
                "colors": ["R", "W"], "color_identity": ["R", "W"],
                "oracle_text": (
                    "When this creature enters, you get {E}{E} (two energy counters).\n"
                    "At the beginning of combat on your turn, you may pay {E}. If you do, another target "
                    "creature you control gets +1/+0 and gains haste until end of turn."
                ),
            },
        ]
        comments = (
            "Energy counters are a kind of counter that a player may have. They're not associated with any "
            "specific permanents.",
            "Energy counters aren't mana. They don't go away as steps, phases, and turns end, and effects "
            "that add mana \"of any type\" can't give you energy counters.",
            "If a spell or ability with one or more targets states that you \"may pay\" some amount of {E}, "
            "and each permanent that it targets has become an illegal target, the spell or ability won't "
            "resolve. You can't pay any {E} even if you want to.",
            "If an effect says you get one or more {E}, you get that many energy counters. To pay one or "
            "more {E}, you lose that many energy counters. You can't pay more energy counters than you "
            "have. Any effects that interact with counters a player gets, has, or loses can interact with "
            "energy counters.",
            "Keep track of how many energy counters each player has. Potential ways to track this include "
            "writing theme down on paper or using dice, but any method that is clear and mutually "
            "agreeable is fine. (At higher levels of tournament play, dice may not be allowed for tracking "
            "counters that players have.)",
            "Some spells and abilities that give you {E} may require targets. If each target chosen is an "
            "illegal target as that spell or ability tries to resolve, it won't resolve. You won't get any "
            "{E}.",
            "Some triggered abilities state that you \"may pay\" a certain amount of {E}. You can't pay that "
            "amount multiple times to multiply the effect. You simply choose whether or not to pay that "
            "amount of {E} as the ability resolves.",
            "Some triggered abilities that state that you \"may pay\" a certain amount of {E} describe an "
            "effect that happens \"If you do.\" In that case, no player may take actions to try to stop the "
            "ability's effect after you make your choice. If the payment is followed by the phrase \"When "
            "you do,\" then you'll choose any targets for that reflexive triggered ability and put it on "
            "the stack before players can take actions.",
            "{E} is the energy symbol. It represents one energy counter.",
        )
        source = folder / "combat-energy.json"
        source.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards,
            "rulings": [
                {"oracle_id": card["oracle_id"], "source": "wotc", "published_at": "2024-06-07", "comment": comment}
                for card in cards for comment in comments
            ],
        }), encoding="utf-8")
        support = {
            "activation-restriction-material-cards.json": {"Memnite", "Plains", "Cloudshift"},
            "all-kind-counter-cards.json": {"Mountain"},
            "attacking-token-result-cards.json": {"Fervor"},
        }
        path = folder / "combat-energy.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", source,
            *(write_fixture_card_subset(fixtures, folder, filename, names)
              for filename, names in support.items()),
        ], path)
        finish_bound_native_database(cls, path, deck_name="Combat energy bonuses")

    def test_pinned_events_prices_and_another_creature_roles_are_closed(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}

        def strict(program):
            return bind_semantic_program_runtime(
                program, capability_registry=self.registry, profile="commander_review",
            )["strict"]

        for name, event, keyword in self.cases:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                face, = ir.faces
                self.assertEqual(card.oracle_text.splitlines(), [
                    card.oracle_text[node.span.start:node.span.end] for node in face.nodes
                ])
                report, registry = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                trigger, = [p for p in registry.programs_for_oracle(card.oracle_id) if p.event == event]
                self.assertTrue(strict(trigger))
                attacking = event == "creature.attacks"
                role = {"combat_state": "attacking"} if attacking else {"controller_relation": "you"}
                self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                                  "types_any": ["creature"], "source_exclusion": True, **role},
                                 trigger.target_schema)
                wrapper, = trigger.effects
                self.assertEqual(2, wrapper["schema_version"])
                self.assertEqual(("offer_optional_mana_payment", "$controller", "energy", 1),
                                 (wrapper["op"], wrapper["player"], wrapper["payment"]["kind"],
                                  wrapper["payment"]["amount"]))
                result, = wrapper["effects"]
                self.assertEqual(("$targets", 1, 1, 0, [keyword.title()]),
                                 (result["cards"], result["maximum_targets"], result["power"],
                                  result["toughness"], result["keywords"]))
                for cap in ("cost.energy.fixed_resolution_payment", "effect.choice.optional_fixed_mana_payment",
                            "target.revalidate_resolution", "continuous.resolution.fixed_target_characteristic_set",
                            "combat.block.menace" if attacking else "combat.attack.haste"):
                    self.assertIn(cap, trigger.capability_dependencies)
                    deps = [d for d in trigger.capability_dependencies if d != cap]
                    closure = self.registry.closure(deps, profile="commander_review").to_dict()
                    missing = replace(trigger, capability_dependencies=deps, capability_closure=closure)
                    self.assertFalse(strict(missing))
                for bad in (
                    replace(trigger, event_condition=None),
                    replace(trigger, target_schema={**trigger.target_schema, "source_exclusion": False}),
                    replace(trigger, effects=[{**wrapper, "payment": {**wrapper["payment"], "amount": 2}}]),
                    replace(trigger, effects=[{**wrapper, "effects": [{**result, "toughness": 1}]}]),
                ):
                    self.assertFalse(strict(bad))
                for old, new in (("pay {E}.", "pay {E}{X}."), ("pay {E}.", "pay {E} any number of times."),
                                 ("+1/+0", "+X/+0"), ("until end of turn", "until the end of combat")):
                    neighbor = replace(card, oracle_text=card.oracle_text.replace(old, new))
                    self.assertTrue(compile_oracle_card(neighbor, **options).material_residuals, neighbor.oracle_text)

    def _announce(self, seed, name, event, *, cast=False, blink=False):
        import json

        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        attacking = event == "creature.attacks"
        zone = "hand" if cast else "battlefield"
        source = self.add(game.engine, name, zone=zone)
        recipient = self.add(game.engine, "Memnite", zone=zone)
        other = self.add(game.engine, "Grizzly Bears")
        other.acquired_control_turn_count = -1
        idle = self.add(game.engine, "Generic Bound Body")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="defending-bear")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="second-blocker")
        hidden = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="other-private-spell")
        self.add(game.engine, "Mountain")
        self.add(game.engine, "Plains")
        response = self.add(game.engine, "Cloudshift", zone="hand") if blink else None
        if cast and attacking:
            self.assert_closed(game, self.add(game.engine, "Fervor"))
        if not cast:
            source.acquired_control_turn_count = recipient.acquired_control_turn_count = -1
            game.state.players["A"].energy = 2 if blink else 0
        scenario.prepare_checkpoint(self, game, source)
        if cast:
            self.cast(game, "A", recipient)
            self.assertIsNone(self.resolve(game))
            self.cast(game, "A", source)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2, game.state.players["A"].energy)
            self.assertEqual(0, game.state.players["B"].energy)
        if attacking:
            self.assertIn("menace", game.engine._combat_keywords(game.state.cards[source.object_id]))
            self.attack(game, [(source, "B"), (recipient, "B"), (other, "B")])
        else:
            self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
            self.assertEqual("beginning_combat", game.state.step)
            self.assertFalse(game.state.combat.attackers)
        ctx = self._decision(game, "semantic.target")
        expected = [recipient.ref, other.ref] if attacking else [recipient.ref, other.ref, idle.ref]
        self.assertCountEqual(expected, ctx["target_schema"]["legal_refs"])
        for refs in ([], [source.ref], [enemy.ref], [recipient.ref, other.ref]):
            self._reject(game, targets=refs)
        if attacking:
            self._reject(game, targets=[idle.ref])
        for viewer in "ABD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        self._reject(game, pay=True)
        self._choose(game, targets=[recipient.ref])
        trigger, = game.state.stack
        self.assertEqual((source.object_id, [recipient.ref]), (trigger.source_object_id, trigger.targets))
        return game, recipient, other, enemy, response

    def _assert_bonus(self, game, creature, keyword, active):
        card = game.state.cards[creature.object_id]
        self.assertEqual((1 + int(active), 1), tuple(
            game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")
        ))
        self.assertEqual(active, keyword in game.engine._combat_keywords(card))

    def test_cast_select_pay_or_decline_affects_real_combat_and_expires(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        for index, (name, event, keyword) in enumerate(self.cases):
            game, recipient, other, enemy, _ = self._announce(7021300 + index, name, event, cast=True)
            self._offer(game)
            self.assertEqual(2, game.state.players["A"].energy)
            self._reject(game, pay=True, targets=[other.ref])
            for pay in (False, True):
                with self.subTest(name=name, pay=pay):
                    branch = self.replay(game, load=True)
                    self._choose(branch, pay=pay)
                    self.assertFalse(branch.state.stack)
                    self._reject(branch, pay=True)
                    self._paid(branch, *([1] if pay else []))
                    self.assertEqual(2 - int(pay), branch.state.players["A"].energy)
                    self._assert_bonus(branch, recipient, keyword, pay)
                    self.assertEqual(2, branch.engine._numeric_stat(other.object_id, "power"))
                    self.assertNotIn(keyword, branch.engine._combat_keywords(branch.state.cards[other.object_id]))
                    if keyword == "haste":
                        self.until(branch, lambda g: g.state.pending_decision.kind == "combat.attackers")
                        if pay:
                            self.attack(branch, [(recipient, "B")])
                            self.assertIn(recipient.object_id, branch.state.combat.attackers)
                        else:
                            assert_rejected_action_preserves_state_hash(self, branch, "pilot:A", {
                                "action_id": "attack", "attackers": {recipient.ref: "B"},
                            })
                    elif pay:
                        self.until(branch, lambda g: g.state.pending_decision.kind == "combat.blockers")
                        assert_rejected_action_preserves_state_hash(self, branch, "pilot:B", {
                            "action_id": "block", "blocks": {enemy.ref: recipient.ref},
                        })
                    self.until(branch, lambda g: g.state.active_player == "B")
                    self._assert_bonus(branch, recipient, keyword, False)
                    self.assertEqual(2 - int(pay), branch.state.players["A"].energy)
                    self.replay(branch, load=True)

    def test_blinked_target_prevents_the_payment_even_with_energy_available(self):
        for index, (name, event, keyword) in enumerate(self.cases):
            with self.subTest(name=name):
                game, recipient, _, _, blink = self._announce(7021310 + index, name, event, blink=True)
                before = game.state.cards[recipient.object_id].logical_object_id
                self.cast(game, "A", blink, [recipient.ref])
                self.resolve_top(game)
                self.assertNotEqual(before, game.state.cards[recipient.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self._reject(game, pay=True)
                self._paid(game)
                self.assertEqual(2, game.state.players["A"].energy)
                self._assert_bonus(game, recipient, keyword, False)
                self.replay(game, load=True)

    def test_mana_cannot_pay_for_energy_and_decline_preserves_the_target(self):
        for index, (name, event, keyword) in enumerate(self.cases):
            with self.subTest(name=name):
                game, recipient, _, _, _ = self._announce(7021320 + index, name, event)
                self._offer(game)
                self.assertEqual(0, game.state.players["A"].energy)
                self._reject(game, pay=True)
                self._choose(game, pay=False)
                self.assertIsNone(self.resolve(game))
                self._paid(game)
                self._assert_bonus(game, recipient, keyword, False)
                self.replay(game, load=True)
