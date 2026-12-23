"""Native and admission checks for typed multi-event trigger subscriptions."""

import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
from scripts.build_test_database import build_fixture_database


class ConditionedMultiEventTriggerTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="conditioned-triggers.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "qualified-attack-cards.json",
            "conditioned-multi-event-cards.json",
        ),
        deck_name="Conditioned subscriptions",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
        land_count=20,
    )

    def samurai(self, session):
        return [card for card in session.state.cards.values()
                if card.is_token and card.zone == 'battlefield' and card.controller == 'A']

    def test_naomi_own_entry_and_attack_resolve_even_after_source_leaves(self):
        session = self.session(603_040_101)
        source = self.add(session.engine, 'Naomi, Pillar of Order', zone='hand')
        ring = self.add(session.engine, 'Sol Ring')
        haste = self.add(session.engine, 'Fervor')
        unrelated = self.add(session.engine, 'Universal Automaton', zone='hand')
        response = self.add(session.engine, 'Unsummon', seat='B', zone='hand')
        self.add(session.engine, 'Island', seat='B')
        private = self.add(session.engine, 'Generic Bound Body', seat='C', zone='hand',
                           ref='private-conditioned-event')
        for card in (source, ring, haste, unrelated, response):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={'C': 4, 'W': 1, 'B': 1})

        self.cast(session, 'A', source)
        self.resolve_top(session)
        self.assertEqual(1, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, len(self.samurai(session)))
        self.cast(session, 'A', unrelated)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, len(self.samurai(session)))

        self.attack(session, [(source, 'B')])
        self.assertEqual(1, self.trigger_count(session, source))
        self.cast_for(session, 'B', response, [source.ref])
        self.resolve_top(session)
        self.assertEqual('hand', session.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(session, source))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        tokens = self.samurai(session)
        self.assertEqual(2, len(tokens))
        for token in tokens:
            self.assertIn('Samurai', session.engine._effective_card_data(token)['type_line'])
            self.assertEqual((2, 2), tuple(session.engine._numeric_stat(token.object_id, stat)
                                           for stat in ('power', 'toughness')))
            self.assertIn('vigilance', session.engine._combat_keywords(token))
        for viewer in 'ABD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        self.assertIn(private.ref, json.dumps(session.packet('pilot:C', full=True)))
        self.replay(session)

    def test_naomi_skips_false_entry_and_rechecks_the_attack_condition(self):
        session = self.session(603_040_102)
        source = self.add(session.engine, 'Naomi, Pillar of Order', zone='hand')
        ring = self.add(session.engine, 'Sol Ring', zone='hand')
        self.add(session.engine, 'Sol Ring', seat='C', ref='opposing-sol-ring')
        self.add(session.engine, 'Fervor')
        response = self.add(session.engine, 'Disenchant', seat='B', zone='hand')
        self.add(session.engine, 'Plains', seat='B')
        self.add(session.engine, 'Wastes', seat='B')
        for card in (source, ring, response):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={'C': 4, 'W': 1, 'B': 1})

        self.cast(session, 'A', source)
        self.resolve_top(session)
        self.assertEqual(0, self.trigger_count(session, source))
        self.cast(session, 'A', ring)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([], self.samurai(session))
        self.attack(session, [(source, 'B')])
        self.assertEqual(1, self.trigger_count(session, source))

        self.priority(session, 'B')
        offered = self.action(session, 'B', session.state.cards[response.object_id])
        before = authoritative_state_hash(session.state)
        rejected = scenario.rejected_action_without_message(self, session.act, 'pilot:B', {'action_id': offered['id'],
                                          'targets': [source.ref], 'pay': 'auto'})
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.cast_for(session, 'B', response, [ring.ref])
        self.resolve_top(session)
        self.assertEqual('graveyard', session.state.cards[ring.object_id].zone)
        self.assertEqual(1, self.trigger_count(session, source))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([], self.samurai(session))
        self.assertTrue(any(event.code == 'stack.trigger.removed'
                            and event.details.get('reason') == 'intervening_condition_false'
                            for event in session.state.events))
        self.replay(session)

    def test_dusk_urchins_puts_one_counter_on_the_combat_source(self):
        for index, controller in enumerate(("A", "B")):
            with self.subTest(controller=controller):
                session = self.session(603_040_110 + index)
                source = self.add(session.engine, "Dusk Urchins", seat=controller)
                source.acquired_control_turn_count = -1
                attacker = source
                if controller == "B":
                    attacker = self.add(session.engine, "Generic Bound Body", ref="urchins-opposing-attacker")
                    attacker.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, session, source)
                self.attack(session, [(attacker, "B")])
                if controller == "B":
                    self.assertEqual(0, self.trigger_count(session, source))
                    self.until(session, lambda game: game.state.pending_decision is not None
                               and game.state.pending_decision.kind == "combat.blockers")
                    accepted = session.act("pilot:B", {"a": "block", "blk": {source.ref: attacker.ref}})
                    self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(1, self.trigger_count(session, source))
                self.assertEqual(0, session.state.cards[source.object_id].counters.get("-1/-1", 0))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(1, session.state.cards[source.object_id].counters.get("-1/-1"))
                self.replay(session, load=True)

    def test_scurrilous_sentry_connives_on_its_own_entry_and_attack(self):
        session = self.session(603_040_112)
        engine = session.engine
        source = self.add(engine, "Scurrilous Sentry", zone="hand")
        haste = self.add(engine, "Fervor")
        nonland = self.add(engine, "Generic Bound Growth", zone="hand", ref="sentry-private-nonland")
        land = self.add(engine, "Generic Bound Plains", zone="hand", ref="sentry-private-land")
        for card in (source, haste):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 3, "B": 1})
        self.cast(session, "A", source)
        self.resolve_top(session)
        for index, selected in enumerate((nonland, land)):
            if index:
                self.attack(session, [(source, "B")])
            self.assertEqual(1, self.trigger_count(session, source))
            decision = self.resolve(session)
            self.assertEqual("semantic.choice", decision.kind)
            self.assertEqual(["A"], list(decision.actors))
            self.assertNotIn(selected.ref, json.dumps(session.packet("pilot:B", full=True)))
            choice = {"action_id": "choose", "cards": [selected.ref]}
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:B", choice).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            accepted = scenario.accepted_action(self, session.act, "pilot:A", choice)
            current = session.state.cards[source.object_id]
            self.assertEqual(1, current.counters.get("+1/+1"))
            self.assertEqual("graveyard", session.state.cards[selected.object_id].zone)
            complete = [event for event in session.state.events if event.code == "connive.complete"]
            self.assertEqual(index + 1, len(complete))
            self.assertEqual(current.logical_object_id, complete[-1].details["conniver_logical_object_id"])
        self.replay(session, load=True)

    def test_conditioned_subscriptions_require_the_shared_predicate_and_coverage(self):
        session = self.session(603_040_103)
        source = self.add(session.engine, 'Naomi, Pillar of Order')
        self.assert_closed(session, source)
        program, = session.engine.semantics.programs_for_oracle(source.oracle_id)
        subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
        self.assertIsNotNone(subscriptions)
        self.assertEqual(['permanent.enter', 'creature.attacks'],
                         [subscription.event for subscription in subscriptions.subscriptions])
        self.assertIsNotNone(subscriptions.shared_public_state_condition())
        self.assertEqual(program.event_condition, subscriptions.to_condition())

        mismatched = subscriptions.to_condition()
        mismatched['event_subscriptions'][1]['condition']['all'][-1]['value'] = False
        bad_coverage = tuple(value for value in program.coverage if value != 'intervening_condition')
        dependency = 'trigger.condition.fixed_public_state'
        reduced = tuple(value for value in program.capability_dependencies if value != dependency)
        cases = (
            (replace(program, event_condition=mismatched), 'runtime_event_subscription'),
            (replace(program, coverage=bad_coverage), 'runtime_event_subscription'),
            (replace(program, capability_dependencies=reduced,
                     capability_closure=self.registry.closure(reduced, profile='commander_review').to_dict()),
             'capability:undeclared_runtime_dependency:' + dependency),
        )
        for altered, blocker in cases:
            result = bind_semantic_program_runtime(altered, capability_registry=self.registry,
                                                   profile='commander_review')
            self.assertFalse(result['strict'])
            self.assertTrue(any(value.startswith(blocker) for value in result['blockers']), result)
