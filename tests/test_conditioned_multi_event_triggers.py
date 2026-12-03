"""Native and admission checks for typed multi-event trigger subscriptions."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
from scripts.build_test_database import build_fixture_database


_INSPECTION_OBSERVER = "Kiln Surveyor"
_INSPECTION_TEXT = "Whenever you surveil or scry, draw one card."
_SCRY_WITNESS = "Sort the Stencils"
_SURVEIL_WITNESS = "Cull the Ash"


class PairedLibraryInspectionTriggerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import _card_payload
        from test_bound_effect_programs import record

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "paired-inspection.json"
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        rows = [row for row in base["cards"] if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}]
        for i, (name, text, kind) in enumerate((
            (_INSPECTION_OBSERVER, _INSPECTION_TEXT, "Enchantment"),
            (_SCRY_WITNESS, "Scry 2.", "Instant"),
            (_SURVEIL_WITNESS, "Surveil 2.", "Instant"),
        )):
            rows.append(_card_payload(replace(
                record(text, kind), name=name, oracle_id=f"00000000-0000-4000-8000-{330010+i:012}",
                mana_cost="{0}", mana_value=0,
            )))
        fixture.write_text(json.dumps({"schema_version": 1, "cards": rows}), encoding="utf-8")
        path = folder / "paired-inspection.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paired inspection", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_both_inspections_compile_one_limit_free_actor_subscription_owner(self):
        from quorune.oracle_ir import compile_oracle_card

        card = self.db.lookup(_INSPECTION_OBSERVER)
        def compile_text(text):
            return compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                       capability_profile="commander_review")
        ir = compile_text(_INSPECTION_TEXT)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        relation = {"field": "player", "op": "eq", "value": "$source.controller"}
        self.assertEqual({"event_subscriptions": [
            {"event": "player.scried", "condition": relation}, {"event": "player.surveilled", "condition": relation},
        ]}, node.event_condition)
        self.assertEqual(({"op": "draw", "player": "$controller", "count": 1, "private": True},), node.effects)
        self.assertTrue({"current_ability_fragment_required", "fixed_multi_event_subscription"} <= set(node.runtime_coverage))
        game = self.session(330011)
        observer = self.add(game.engine, _INSPECTION_OBSERVER)
        program, = game.engine.semantics.programs_for_oracle(observer.oracle_id)
        self.assertIsNone(program.trigger_limit)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        for unsupported in ("Whenever an opponent surveils or scries, draw one card.",
                            "Whenever you surveil or scry, target player draws one card.",
                            "Whenever you surveil and scry, draw one card."):
            with self.subTest(unsupported=unsupported):
                self.assertNotEqual("exact", compile_text(unsupported).status)

    def command(self, game, actor, response, *, valid=True):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act(f"pilot:{actor}", response)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def assert_inspection_settles(self, game, observer, spell, *, actor, kind, looked=2, move=True):
        key = "bottom" if kind == "scry" else "graveyard"
        event = "player.scried" if kind == "scry" else "player.surveilled"
        self.cast_for(game, actor, spell)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        self.assertEqual(0, self.trigger_count(game, observer))
        schema = pending.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        refs = schema["legal_refs"]
        self.assertEqual(looked, len(refs))
        for viewer in "ABCD":
            packet = game.packet(f"pilot:{viewer}", full=True)
            if viewer == actor:
                self.assertTrue(all(json.dumps(ref) in json.dumps(packet["decision"]) for ref in refs))
            else:
                self.assertIsNone(packet["decision"])
                self.assertTrue(all(json.dumps(ref) not in json.dumps(packet) for ref in refs))
        moved = refs[:1] if move else []
        kept = refs[1:] if move else refs
        choice = {"action_id": "choose", "cards": {"top": kept, key: moved}}
        self.command(game, "D", choice, valid=False)
        self.command(game, actor, {"action_id": "choose", "cards": {"top": [], key: []}}, valid=False)
        self.assertEqual(0, self.trigger_count(game, observer))
        game = self.replay(game, load=True)
        self.command(game, actor, choice)
        queued = [item for item in game.state.stack if item.source_object_id == observer.object_id]
        if actor == observer.controller:
            item, = queued
            self.assertEqual((event, actor, 2, looked, observer.logical_object_id),
                             (item.context["event"], item.context["player"], item.context["count"],
                              item.context["looked_count"], item.context["source_logical_object_id"]))
        else:
            self.assertEqual([], queued)
            item = None
        for viewer in (seat for seat in "ABCD" if seat != actor):
            rendered = json.dumps(game.packet(f"pilot:{viewer}", full=True))
            self.assertTrue(all(json.dumps(ref) not in rendered for ref in kept))
            if kind == "surveil":
                self.assertTrue(all(json.dumps(ref) in rendered for ref in moved))
            else:
                self.assertTrue(all(json.dumps(ref) not in rendered for ref in moved))
        hand_before = len(game.state.players[observer.controller].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_before + int(item is not None), len(game.state.players[observer.controller].zones["hand"]))
        return game, item

    def test_same_holder_draws_once_on_each_own_inspection_including_the_next_turn_and_replays(self):
        game = self.session(330012)
        observer = self.add(game.engine, _INSPECTION_OBSERVER)
        for object_id in game.state.players["A"].zones["hand"][:3]:
            game.engine.move_card(object_id, "library", log=False)
        scry = self.add(game.engine, _SCRY_WITNESS, zone="hand")
        surveil = self.add(game.engine, _SURVEIL_WITNESS, zone="hand")
        later = self.add(game.engine, _SURVEIL_WITNESS, zone="hand", ref="inspection-next-turn")
        foreign = self.add(game.engine, _SCRY_WITNESS, zone="hand", seat="B", ref="inspection-foreign")
        for card in (observer, scry, surveil):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        turn = game.state.turn_sequence
        game, first = self.assert_inspection_settles(game, observer, scry, actor="A", kind="scry")
        game, second = self.assert_inspection_settles(game, observer, surveil, actor="A", kind="surveil")
        game, _ = self.assert_inspection_settles(game, observer, foreign, actor="B", kind="scry")
        self.assertEqual(turn, game.state.turn_sequence)
        self.until(game, lambda current: current.state.turn_sequence > turn and current.state.active_player == "B"
                   and current.state.phase == "precombat_main" and current.state.pending_decision is not None)
        game, third = self.assert_inspection_settles(game, observer, later, actor="A", kind="surveil")
        self.assertEqual(first.semantic_key, second.semantic_key)
        self.assertEqual(first.semantic_key, third.semantic_key)
        self.assertEqual(len({first.ref, second.ref, third.ref}), 3)
        self.replay(game, load=True)

    def test_a_positive_short_inspection_queues_one_draw_with_distinct_request_and_look_counts(self):
        game = self.session(330013)
        observer = self.add(game.engine, _INSPECTION_OBSERVER)
        surveil = self.add(game.engine, _SURVEIL_WITNESS, zone="hand")
        for object_id in game.state.players["A"].zones["library"][:-1]:
            game.engine.move_card(object_id, "graveyard", log=False)
        self.prepare(game)
        self.checkpoint(game)
        game, item = self.assert_inspection_settles(game, observer, surveil,
                                                    actor="A", kind="surveil", looked=1, move=False)
        self.assertEqual((2, 1), (item.context["count"], item.context["looked_count"]))
        self.assertFalse(game.state.players["A"].zones["library"])
        self.replay(game, load=True)


class ConditionedMultiEventTriggerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / 'conditioned-triggers.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/qualified-attack-cards.json',
            ROOT / 'tests/fixtures/conditioned-multi-event-cards.json',
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Conditioned subscriptions', [
            DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 20),
        ], ['Generic Bound Commander'])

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
        self.prepare(session, mana={'C': 4, 'W': 1, 'B': 1})
        self.checkpoint(session)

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
        self.prepare(session, mana={'C': 4, 'W': 1, 'B': 1})
        self.checkpoint(session)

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
        rejected = session.act('pilot:B', {'action_id': offered['id'],
                                          'targets': [source.ref], 'pay': 'auto'})
        self.assertFalse(rejected.ok)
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
                self.assert_closed(session, source)
                self.prepare(session)
                self.checkpoint(session)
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
        self.prepare(session, mana={"C": 3, "B": 1})
        self.checkpoint(session)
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
            accepted = session.act("pilot:A", choice)
            self.assertTrue(accepted.ok, accepted.summary)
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
