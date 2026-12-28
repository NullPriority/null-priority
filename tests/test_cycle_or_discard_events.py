from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

"""CR 702.29d: a cycling discard is one occurrence for the combined wording."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject
from session_fixture_support import setup_pinned_db_cls
from quorune.carddb import CardRecord
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
import test_spree_mode_costs as actions
import test_self_public_zone_casting as zone_actions
from native_database_fixture import native_database_teardown, finish_bound_native_database


FIXTURE = ROOT / 'tests/fixtures/cycle-or-discard-event-cards.json'
CAPABILITY = 'trigger.event.cycle_or_discard'


class CycleOrDiscardCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, registry=None):
        record = CardRecord(oracle_id='fixture:cycle-or-discard', name='Discard Observer',
            mana_cost='{2}{U}', mana_value=3, type_line='Creature — Human', oracle_text=text,
            power='2', toughness='3', loyalty=None, defense=None, colors=('U',), color_identity=('U',),
            keywords=(), produced_mana=(), layout='normal', released_at='2026-01-01',
            legalities={'commander': 'legal'}, faces=(), raw={})
        return compile_oracle_card(record, capability_registry=registry or self.registry,
            capability_profile='commander_review')

    def test_combined_binding_uses_one_discard_occurrence_and_preserves_another(self):
        from quorune.compiler.cycle_or_discard_bindings import cycle_or_discard_binding_spec
        for subject in ('a', 'another'):
            text = f'Whenever you cycle or discard {subject} card, draw a card.'
            binding = cycle_or_discard_binding_spec(text)
            self.assertEqual('card.discarded', binding.event)
            predicate = {'field': 'previous_controller', 'op': 'eq', 'value': '$source.controller'}
            exclusion = {'field': 'card', 'op': 'ne', 'value': '$source.ref'}
            self.assertEqual({'all': [predicate, exclusion]} if subject == 'another' else predicate, binding.condition)
            ir = self.compile(text)
            self.assertEqual('exact', ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(text, node.text)
            self.assertEqual((0, len(text)), (node.span.start, node.span.end))
            self.assertIn(CAPABILITY, node.capability_dependencies)
        for result in ('this creature gets +1/+1 until end of turn.',
                'this creature gains indestructible until end of turn.'):
            ir = self.compile('Whenever you cycle or discard a card, ' + result)
            self.assertEqual('exact', ir.status, ir.material_residuals)
            self.assertEqual('$source.zone_object', ir.faces[0].nodes[0].effects[0]['card'])

    def test_unknown_unions_results_and_missing_dependencies_remain_residual(self):
        for text in ('Whenever you cycle or discard a creature card, draw a card.',
                'Whenever a player cycles or discards a card, draw a card.',
                'Whenever you cycle or exile a card, draw a card.',
                'Whenever you cycle and discard a card, draw a card.',
                'Whenever you cycle or discard a card, rewrite history.'):
            with self.subTest(text=text):
                self.assertNotEqual('exact', self.compile(text).status)
        text = 'Whenever you cycle or discard a card, draw a card.'
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        for capability in (CAPABILITY, 'trigger.event.normalized_zone_change', 'trigger.placement.apnap'):
            changed = json.loads(json.dumps(raw))
            next(r for r in changed['capabilities'] if r['id'] == capability).update(status='blocked', blockers=['owner omitted'])
            self.assertNotEqual('exact', self.compile(text, CapabilityRegistry(changed)).status)


class CycleOrDiscardRuntimeTests(unittest.TestCase):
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
        path = Path(cls.temp.name) / 'cycle-discard.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json', FIXTURE], path)
        finish_bound_native_database(cls, path, deck_name='Cycle/discard witness')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def finish(self, session):
        for _ in range(80):
            decision = self.resolve(session)
            if decision is None:
                return
            self.assertEqual('trigger.order', decision.kind)
            principal = session.pending_principals()[0]
            packet = session.packet(principal, full=True)['decision']
            result = scenario.accepted_action(self, session.act, principal,
                {'action_id': 'order', 'triggers': [row['id'] for row in packet['ctx']['triggers']]})
        self.fail('Combined discard triggers did not finish')

    @staticmethod
    def stats(engine, card):
        return engine._numeric_stat(card.object_id, 'power'), engine._numeric_stat(card.object_id, 'toughness')

    def test_actual_cycling_grows_only_the_controller_observer_once_before_private_draw(self):
        session = self.session(702029401)
        engine = session.engine
        observer = self.add(engine, 'Hekma Sentinels', ref='cycle-discard-own')
        other = self.add(engine, 'Hekma Sentinels', seat='B', ref='cycle-discard-other')
        source = self.add(engine, 'Curator of Mysteries', zone='hand', ref='cycle-discard-card')
        private = self.add(engine, 'Generic Bound Growth', seat='C', zone='hand', ref='cycle-discard-private')
        self.assert_closed(session, observer)
        self.assert_closed(session, source)
        self.prepare(session, mana={'U': 1})
        offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if row['id'].startswith('activate:' + source.ref + ':'))
        draws = {seat: len(session.state.players[seat].draw_history) for seat in 'ABCD'}
        self.checkpoint(session)
        self.reject(session, offered['id'], 'D')
        self.assertNotIn(private.ref, json.dumps(session.packet('pilot:B', full=True)))
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertEqual('graveyard', source.zone)
        self.assertEqual(draws['A'], len(session.state.players['A'].draw_history))
        self.assertEqual(2, len(session.state.stack))
        self.replay(session, load=True)
        self.finish(session)
        self.assertEqual((3, 4), self.stats(engine, observer))
        self.assertEqual((2, 3), self.stats(engine, other))
        self.assertEqual(draws['A'] + 1, len(session.state.players['A'].draw_history))
        for seat in 'BCD':
            self.assertEqual(draws[seat], len(session.state.players[seat].draw_history))
        self.replay(session)

    def test_actual_whole_hand_discard_triggers_per_card_and_keeps_other_seats_separate(self):
        session = self.session(702029402)
        engine = session.engine
        observer = self.add(engine, 'Hekma Sentinels', ref='discard-own')
        other = self.add(engine, 'Hekma Sentinels', seat='B', ref='discard-other')
        spell = self.add(engine, 'One with Nothing', zone='hand', ref='discard-whole-hand')
        self.add(engine, 'Generic Bound Growth', zone='hand', ref='discard-extra')
        self.assert_closed(session, observer)
        self.assert_closed(session, spell)
        self.prepare(session, mana={'B': 1})
        count = len(session.state.players['A'].zones['hand']) - 1
        self.assertGreater(count, 1)
        self.checkpoint(session)
        self.reject(session, 'cast:' + spell.ref, 'C', pay='auto')
        result = session.act('pilot:A', {'action_id': 'cast:' + spell.ref, 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.finish(session)
        self.assertEqual([], session.state.players['A'].zones['hand'])
        self.assertEqual((2 + count, 3 + count), self.stats(engine, observer))
        self.assertEqual((2, 3), self.stats(engine, other))
        self.replay(session, load=True)

    def test_controller_predicate_mutation_keeps_admission_but_changes_native_consequences(self):
        from quorune.compiler import cycle_or_discard_bindings as bindings
        original = bindings.cycle_or_discard_binding_spec

        def inverted(text):
            spec = original(text)
            if spec is None:
                return None
            return replace(spec, condition={'field': 'previous_controller', 'op': 'ne', 'value': '$source.controller'})

        witness = type(self)('test_actual_cycling_grows_only_the_controller_observer_once_before_private_draw')
        result = unittest.TestResult()
        with mock.patch.object(bindings, 'cycle_or_discard_binding_spec', inverted):
            witness.run(result)
        self.assertEqual(1, result.testsRun)
        self.assertEqual([], result.errors)
        self.assertEqual(1, len(result.failures))
        self.assertIn('(3, 4)', result.failures[0][1])

    def test_actual_ability_removal_and_departure_keep_discovery_and_locked_trigger_distinct(self):
        for removed_before_cycle in (False, True):
            with self.subTest(removed_before_cycle=removed_before_cycle):
                session = self.session(702029403 + removed_before_cycle)
                engine = session.engine
                observer = self.add(engine, 'Hekma Sentinels', ref='temporal-discard-observer')
                source = self.add(engine, 'Curator of Mysteries', zone='hand', ref='temporal-cycle-card')
                response = self.add(engine, 'Humble' if removed_before_cycle else 'Unsummon',
                    zone='hand', ref='temporal-discard-response')
                scenario.prepare_checkpoint(self, session, observer, mana={'C': 1, 'W': 1, 'U': 2})
                if removed_before_cycle:
                    self.cast(session, 'A', response, [observer.ref])
                    self.finish(session)
                    self.assertEqual((0, 1), self.stats(engine, observer))
                action = 'activate:' + source.ref + ':ab3'
                self.assertIn(action, [row['id'] for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']])
                result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action, 'pay': 'auto'})
                self.assertEqual(1 if removed_before_cycle else 2, len(session.state.stack))
                if not removed_before_cycle:
                    self.cast(session, 'A', response, [observer.ref])
                self.replay(session, load=True)
                self.finish(session)
                self.assertEqual('battlefield' if removed_before_cycle else 'hand', observer.zone)
                self.assertEqual((0, 1) if removed_before_cycle else (2, 3), self.stats(engine, observer))
                self.assertEqual('graveyard', source.zone)
                self.replay(session)

    def test_actual_replaced_cycling_discard_still_triggers_once(self):
        session = self.session(702029405)
        engine = session.engine
        observer = self.add(engine, 'Hekma Sentinels', ref='replaced-discard-observer')
        source = self.add(engine, 'Curator of Mysteries', zone='hand', ref='replaced-cycle-card')
        self.add(engine, 'Dauthi Voidwalker', seat='B', ref='discard-exile-replacement')
        scenario.prepare_checkpoint(self, session, observer, mana={'U': 1})
        result = session.act('pilot:A', {'action_id': 'activate:' + source.ref + ':ab3', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('exile', source.zone)
        self.assertEqual(1, source.counters.get('void'))
        self.assertEqual(2, len(session.state.stack))
        self.replay(session, load=True)
        self.finish(session)
        self.assertEqual((3, 4), self.stats(engine, observer))
        self.replay(session)

    def test_actual_archfiend_cycles_one_discard_into_one_counter_for_each_opponent_creature(self):
        session = self.session(702029406)
        engine = session.engine
        observer = self.add(engine, 'Archfiend of Ifnir', ref='discard-counter-observer')
        source = self.add(engine, 'Curator of Mysteries', zone='hand', ref='discard-counter-cycle')
        others = [self.add(engine, 'Hekma Sentinels', seat=seat, ref='discard-counter-' + seat) for seat in 'BCD']
        scenario.prepare_checkpoint(self, session, observer, mana={'U': 1})
        result = session.act('pilot:A', {'action_id': 'activate:' + source.ref + ':ab3', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, len(session.state.stack))
        self.finish(session)
        self.assertEqual(0, observer.counters.get('-1/-1', 0))
        for card in others:
            self.assertEqual(1, card.counters.get('-1/-1'))
            self.assertEqual((1, 2), self.stats(engine, card))
        self.replay(session, load=True)

    def test_actual_faith_payment_resolves_once_and_retains_private_pending_choice(self):
        for pay in (False, True):
            with self.subTest(pay=pay):
                session = self.session(702029407 + pay)
                engine = session.engine
                observer = self.add(engine, 'Faith of the Devoted', ref='discard-payment-observer')
                source = self.add(engine, 'Curator of Mysteries', zone='hand', ref='discard-payment-cycle')
                self.assert_closed(session, observer)
                self.prepare(session, mana={'C': 1, 'U': 1})
                life = {seat: session.state.players[seat].life for seat in 'ABCD'}
                self.checkpoint(session)
                result = session.act('pilot:A', {'action_id': 'activate:' + source.ref + ':ab3', 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(2, len(session.state.stack))
                pending = self.resolve(session)
                self.assertIsNotNone(pending)
                self.assertEqual(['A'], pending.actors)
                for seat in 'BCD':
                    self.assertIsNone(session.packet('pilot:' + seat, full=True)['decision'])
                session = self.replay(session, load=True)
                self.reject(session, 'choose', 'B', pay=True)
                result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'pay': pay})
                self.finish(session)
                self.assertEqual(life['A'] + (2 if pay else 0), session.state.players['A'].life)
                for seat in 'BCD':
                    self.assertEqual(life[seat] - (2 if pay else 0), session.state.players[seat].life)
                self.assertEqual(0 if pay else 1, session.state.players['A'].mana_pool.get('C', 0))
                self.replay(session)

    def test_original_cards_require_complete_results_and_normal_registration(self):
        for raw in json.loads(FIXTURE.read_text(encoding='utf-8'))['cards']:
            if 'cycle or discard' not in raw['oracle_text'].casefold():
                continue
            with self.subTest(card=raw['name']):
                record = self.db.lookup(raw['name'])
                program = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry, capability_profile='commander_review')
                bound = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                expected = True
                self.assertEqual(expected, bound['strict_capability_ready'], program.residuals)
                semantics = SemanticRegistry()
                register_generated_programs(self.db, semantics, (record,), trust_level='provisional',
                    capability_registry=self.registry, capability_profile='commander_review',
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
                if expected:
                    programs = tuple(p for p in semantics.programs_for_oracle(record.oracle_id)
                        if 'generated_oracle_ir' in p.coverage)
                    self.assertTrue(programs)
                    self.assertTrue(all(p.trust_level == 'trusted' for p in programs))


class LandDiscardCombatConniveTests(InheritedNativeFixture, unittest.TestCase):
    observer = "Doctor Doom, King of Latveria"

    @classmethod
    def setUpClass(cls):
        setup_pinned_db_cls(cls, db_path=resolve_pinned_card_db(), deck_name="Grouped land discards")

    def test_menace_connive_current_choice_owner(self):
        from runtime_assertion_support import assert_trigger_choice_owner

        assert_trigger_choice_owner(
            self, 'Doctor Doom, King of Latveria', 'trigger:front:n2',
            'connive', 'choice.hand.fixed-connive.v1',
            (
                'hand.connive.fixed_count',
            ),
        )

    def test_original_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        card = self.db.lookup(self.observer, fuzzy=False)
        self.assertEqual(("9c9cd0fd-bfe9-409c-a9a9-146f5f4a2ef4", "{1}{U}{B}{R}",
                          "Legendary Creature \u2014 Human Noble Villain", "3", "3", "normal"),
                         (card.oracle_id, card.mana_cost, card.type_line, card.power, card.toughness, card.layout))
        self.assertEqual(card, self.db.by_oracle_id("9c9cd0fd-bfe9-409c-a9a9-146f5f4a2ef4"))
        self.assertEqual((4, ("B", "R", "U"), ("B", "R", "U"), ("Connive",), "2026-06-26", "legal"),
                         (card.mana_value, card.colors, card.color_identity, card.keywords, card.released_at,
                          card.legalities["commander"]))
        self.assertEqual([], self.db.rulings(card.oracle_id))
        self.assertFalse(card.faces)
        lines = [
            "Whenever you discard one or more land cards, each opponent loses 2 life.",
            "At the beginning of combat on your turn, target Villain you control gains menace until end of turn. "
            "It connives. (Draw a card, then discard a card. If you discarded a nonland card, "
            "put a +1/+1 counter on that creature.)",
        ]
        self.assertEqual(lines, card.oracle_text.splitlines())
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(lines, [card.oracle_text[n.span.start:n.span.end] for n in nodes])
        self.assertEqual(["card.discarded.batch", "step.begin"], [n.event for n in nodes])
        self.assertEqual(["grant_keyword_until_end_of_turn", "connive"], [e["op"] for e in nodes[1].effects])
        game = self.session(831000)
        source = self.add(game.engine, self.observer)
        self.assert_closed(game, source)
        programs = game.engine.semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual({"trigger:front:n1", "trigger:front:n2"}, {p.ability_id for p in programs})
        from quorune.card_programs.validation import program_source_is_current, rulings_source_hash

        for program in programs:
            self.assertEqual(rulings_source_hash(self.db, card), program.provenance["source_rulings_hash"])
            self.assertEqual(card.oracle_id, program.oracle_id)
            self.assertIn("generated_oracle_ir", program.coverage)
            self.assertTrue(program_source_is_current(self.db, program))
            for field in ("source_oracle_hash", "source_rulings_hash"):
                stale = replace(program, provenance={**program.provenance, field: "0" * 64})
                self.assertFalse(program_source_is_current(self.db, stale))

        def bound(program):
            return bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")

        for program in programs:
            self.assertTrue(bound(program)["strict"])
            altered = ([{**program.effects[0], "amount": 1}] if program.event == "card.discarded.batch"
                       else list(reversed(program.effects)))
            self.assertFalse(bound(replace(program, effects=altered))["strict"])
            self.assertFalse(bound(replace(program, event_condition=None))["strict"])
            for cap in program.capability_dependencies:
                with self.subTest(event=program.event, omitted=cap):
                    reduced = tuple(key for key in program.capability_dependencies if key != cap)
                    closure = self.registry.closure(reduced, profile="commander_review").to_dict()
                    self.assertFalse(bound(replace(program, capability_dependencies=reduced,
                                                   capability_closure=closure))["strict"])
        for old, new in (("land cards", "nonland cards"), ("Villain you control", "Villain an opponent controls"),
                         ("It connives.", "It connives twice.")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)),
                                          capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", changed.status)

    def test_grouped_discards(self):
        for lands in (0, 1, 2):
            with self.subTest(lands=lands):
                game = self.session(831010 + lands)
                source = self.add(game.engine, self.observer)
                loot = self.add(game.engine, "Faithless Looting", zone="hand")
                selected = [self.add(game.engine, "Forest" if i < lands else "Divination", zone="hand",
                                     ref=f"private-discard-{i}") for i in range(2)]
                scenario.prepare_checkpoint(self, game, source, loot, mana={"R": 1})
                self.cast(game, "A", loot)
                self.assertEqual("choice.apnap", self.resolve(game).kind)
                command = {"action_id": "choose", "cards": [card.ref for card in selected]}
                reject(self, game, "pilot:B", command)
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(int(bool(lands)), len(game.state.stack))
                if lands:
                    trigger, = game.state.stack
                    self.assertEqual(("card.discarded.batch", 2, "A"),
                                     (trigger.context["event"], trigger.context["discard_count"], trigger.controller))
                    self.assertTrue(trigger.context["discarded_land"])
                    self.assertFalse(trigger.targets)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([40] + [38 if lands else 40] * 3, [game.state.players[p].life for p in "ABCD"])
                self.assertFalse(any(e.code == "connive.complete" for e in game.state.events))
                self.replay(game, load=True)

    def test_controlled_target_and_connive(self):
        for index, mode in enumerate(("land", "nonland", "prevented", "kindred")):
            with self.subTest(discard=mode):
                game = self.session(831020 + index)
                source = self.add(game.engine, self.observer, zone="hand")
                target = source if mode == "land" else self.add(
                    game.engine, "Firdoch Core" if mode == "kindred" else "Changeling Outcast")
                if mode == "prevented":
                    self.add(game.engine, "Solemnity")
                foreign = self.add(game.engine, "Changeling Outcast", seat="B", ref="foreign-villain")
                other = self.add(game.engine, "Grizzly Bears")
                discard = self.add(game.engine, "Forest" if mode == "land" else "Divination",
                                   zone="hand", ref="private-connive")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "U": 1, "B": 1, "R": 1})
                self.cast(game, "A", source)
                self.resolve_top(game)
                self.until(game, lambda s: s.state.step == "beginning_combat")
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                for refs in ([], [foreign.ref], [other.ref], [target.ref, target.ref]):
                    reject(self, game, "pilot:A", {"action_id": "choose", "targets": refs})
                self.target(game, "A", [target.ref])
                self.assertNotIn("menace", game.engine._combat_keywords(game.state.cards[target.object_id]))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertIn("menace", game.engine._combat_keywords(game.state.cards[target.object_id]))
                self.assertFalse(any(e.code == "connive.complete" for e in game.state.events))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(discard.ref, json.dumps(game.packet(viewer, full=True)))
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "cards": [discard.ref]}
                reject(self, game, "pilot:B", command)
                for refs in ([], [target.ref], [discard.ref, discard.ref]):
                    reject(self, game, "pilot:A", {**command, "cards": refs})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                reject(self, game, "pilot:A", command)
                completed, = [e for e in game.state.events if e.code == "connive.complete"]
                self.assertEqual((target.object_id, int(mode != "land"), mode != "kindred"),
                                 (completed.details["conniver_object_id"], completed.details["nonlands_discarded"],
                                  completed.details["conniver_is_creature"]))
                self.assertEqual("graveyard", game.state.cards[discard.object_id].zone)
                self.assertEqual(int(mode in ("nonland", "kindred")),
                                 game.state.cards[target.object_id].counters.get("+1/+1", 0))
                self.assertEqual(int(mode == "land"), len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                self.assertEqual([40] + [38 if mode == "land" else 40] * 3,
                                 [game.state.players[p].life for p in "ABCD"])
                self.replay(game, load=True)

    def test_target_removed_or_loses_subtype(self):
        for index, spell in enumerate(("Unsummon", "Turn to Frog")):
            with self.subTest(response=spell):
                game = self.session(831030 + index)
                source = self.add(game.engine, self.observer)
                answer = self.add(game.engine, spell, zone="hand", seat="B")
                self.add(game.engine, "Island", seat="B")
                self.add(game.engine, "Plains", seat="B")
                scenario.prepare_checkpoint(self, game, source, answer)
                self.target(game, "A", [source.ref])
                self.cast_for(game, "B", answer, [source.ref])
                self.resolve_top(game)
                before = list(game.state.players["A"].zones["library"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before, game.state.players["A"].zones["library"])
                self.assertFalse(any(e.code == "connive.complete" for e in game.state.events))
                self.replay(game, load=True)

    def test_menace_after_prevented_draw_and_empty_discard(self):
        game = self.session(831040)
        source = self.add(game.engine, self.observer)
        source.acquired_control_turn_count = -1
        self.add(game.engine, "Omen Machine")
        blockers = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"blocker-{i}") for i in range(2)]
        for oid in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(oid, "library", log=False)
        scenario.prepare_checkpoint(self, game, source)
        self.target(game, "A", [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.players["A"].zones["hand"])
        event, = [e for e in game.state.events if e.code == "connive.complete"]
        self.assertEqual((source.object_id, 0), (event.details["conniver_object_id"], event.details["nonlands_discarded"]))
        self.assertFalse(game.state.cards[source.object_id].counters)
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        reject(self, game, "pilot:B", {"action_id": "block", "blocks": {blockers[0].ref: source.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {card.ref: source.ref for card in blockers},
        })
        self.replay(game, load=True)

    def test_committed_connive_rollback_and_observer(self):
        from quorune.errors import GameRuleError
        from quorune.semantic_choices.resolution_intent_host import ResolutionIntentMixin

        game = self.session(831041)
        source = self.add(game.engine, self.observer)
        observer = self.add(game.engine, "Iron Monger, Sadistic Tycoon")
        discard = self.add(game.engine, "Divination", zone="hand", ref="private-nonland")
        scenario.prepare_checkpoint(self, game, source, observer)
        self.target(game, "A", [source.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        execute = ResolutionIntentMixin.complete_connive_intent

        def fault(host, intent):
            execute(host, intent)
            self.assertEqual(1, host.state.cards[source.object_id].counters["+1/+1"])
            self.assertEqual("graveyard", host.state.cards[discard.object_id].zone)
            raise GameRuleError("Injected after committed connive")

        command = {"action_id": "choose", "cards": [discard.ref]}
        with mock.patch.object(ResolutionIntentMixin, "complete_connive_intent", new=fault):
            denied = reject(self, game, "pilot:A", command)
            self.assertIn("Injected after committed connive", denied.summary)
        self.assertFalse(any(e.code == "connive.complete" for e in game.state.events))
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        trigger, = game.state.stack
        self.assertEqual((observer.object_id, "permanent.connives", source.object_id),
                         (trigger.source_object_id, trigger.context["event"], trigger.context["conniver_object_id"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([2, 1], [game.state.cards[c.object_id].counters["+1/+1"] for c in (source, observer)])
        self.replay(game, load=True)

    def test_discard_and_combat_verified_dependency_withdrawals(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from capability_registry_support import strict_bind_status
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        record = self.db.by_oracle_id("9c9cd0fd-bfe9-409c-a9a9-146f5f4a2ef4")
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declared = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())

        def admitted(registry, card):
            return strict_bind_status(
                self.db, registry, card, compile_program_fn=compile_best_available_card_program,
                semantic_registry_cls=SemanticRegistry, bind_runtime_fn=bind_card_program_runtime,
            )[0]

        control = self.db.lookup("Grizzly Bears", fuzzy=False)
        self.assertTrue(admitted(self.registry, record))
        self.assertTrue(admitted(self.registry, control))
        from quorune.rules.connive_capability_shapes import COMBAT_CONNIVE_CAPABILITY

        for cap, affected in (
            (COMBAT_CONNIVE_CAPABILITY, 1),
            ("trigger.event.normalized_discard_batch", 0),
            ("life.change.effect", 0),
            ("hand.connive.fixed_count", 1),
            ("combat.block.menace", 1),
            ("continuous.resolution.fixed_characteristics_until_end_of_turn", 1),
            ("target.revalidate_resolution", 1),
        ):
            with self.subTest(withdrawn=cap):
                changed = deepcopy(raw)
                row = next(r for r in changed["capabilities"] if r["id"] == cap)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withdraw one event or result owner"],
                           dependency_fail_closed_status="not_run")
                denied = build_verified_capability_registry(
                    changed, declaration_source=declared, discovered_test_ids=discovered,
                )
                ir = compile_oracle_card(record, capability_registry=denied, capability_profile="commander_review")
                self.assertFalse(ir.faces[0].nodes[affected].exact)
                blockers = {b for residual in ir.material_residuals for b in residual.blockers}
                self.assertTrue(any("status:" + cap + ":blocked" in b for b in blockers), blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers), blockers)
                self.assertFalse(admitted(denied, record))
                self.assertTrue(admitted(denied, control))

    def _paid_combat_trigger(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, self.observer, zone="hand")
        recipient = self.add(game.engine, "Changeling Outcast")
        land = self.add(game.engine, "Island", zone="hand", ref="private-land-for-connive")
        answer = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B", ref="response-mana")
        scenario.prepare_checkpoint(self, game, source, answer, mana={"C": 1, "B": 1, "R": 1, "U": 1})
        offer = self.action(game, "A", source)
        command = {"action_id": offer["id"], "targets": [], "pay": "auto"}
        reject(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        spell, = game.state.stack
        self.assertEqual(("spell", source.object_id), (spell.kind, spell.card_object_id))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.target(game, "A", [recipient.ref])
        trigger, = game.state.stack
        self.assertEqual((source.object_id, "A", "beginning_combat"),
                         (trigger.source_object_id, trigger.controller, trigger.context["step"]))
        return game, source, recipient, land, answer

    def test_paid_combat_source_departure_and_locked_discard(self):
        for index, timing in enumerate(("before_connive", "after_discard")):
            with self.subTest(response=timing):
                game, source, recipient, land, answer = self._paid_combat_trigger(831060 + index)
                if timing == "before_connive":
                    self.cast_for(game, "B", answer, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                self.assertIn("menace", game.engine._combat_keywords(game.state.cards[recipient.object_id]))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(land.ref, json.dumps(game.packet(viewer, full=True)))
                command = {"action_id": "choose", "cards": [land.ref]}
                reject(self, game, "pilot:C", command)
                reject(self, game, "pilot:A", {**command, "cards": [answer.ref]})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                event, = [e for e in game.state.events if e.code == "connive.complete"]
                self.assertEqual((recipient.object_id, 0),
                                 (event.details["conniver_object_id"], event.details["nonlands_discarded"]))
                if timing == "after_discard":
                    pending, = game.state.stack
                    self.assertEqual(("card.discarded.batch", source.object_id),
                                     (pending.context["event"], pending.source_object_id))
                    self.cast_for(game, "B", answer, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self.assertEqual(pending.ref, game.state.stack[-1].ref)
                else:
                    self.assertFalse(game.state.stack)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([40] + [38 if index else 40] * 3, [game.state.players[p].life for p in "ABCD"])
                self.replay(game, load=True)

    def test_land_discard_occurrence_mutation(self):
        from quorune import zone_trigger_processing as owner
        from quorune.record import authoritative_state_hash

        game, source, recipient, land, _ = self._paid_combat_trigger(831070)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        altered = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        dispatch = owner._dispatch_live_event
        seen = []

        def omit_land(host, event, context, *args, **kwargs):
            if event == "card.discarded.batch":
                seen.append((context["previous_controller"], context["discard_count"], context["discarded_land"]))
                context = {**context, "discarded_land": False}
            return dispatch(host, event, context, *args, **kwargs)

        def finish(session):
            scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": [land.ref]})
            self.assertIsNone(self.resolve(session))
            event, = [e for e in session.state.events if e.code == "connive.complete"]
            self.assertEqual(recipient.object_id, event.details["conniver_object_id"])
            self.assertEqual("graveyard", session.state.cards[land.object_id].zone)
            self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
            self.assertIn("menace", session.engine._combat_keywords(session.state.cards[recipient.object_id]))
            return [session.state.players[p].life for p in "ABCD"]

        self.assertEqual([40, 38, 38, 38], finish(game))
        with mock.patch.object(owner, "_dispatch_live_event", new=omit_land):
            self.assertEqual([40, 40, 40, 40], finish(altered))
        self.assertEqual([("A", 1, True)], seen)
        self.assertEqual([40, 38, 38, 38], finish(restored))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def test_combat_menace_commit_mutation(self):
        from quorune.effect_runtime import temporary_characteristic_effects as owner
        from quorune.record import authoritative_state_hash

        game, _, recipient, land, _ = self._paid_combat_trigger(831071)
        altered = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        commit = owner._commit_temporary_characteristic_effect
        seen = []

        def omit_menace(host, effect, card, **options):
            if card.object_id == recipient.object_id and effect.get("keyword", "").casefold() == "menace":
                seen.append(card.object_id)
                return True
            return commit(host, effect, card, **options)

        def observe(session):
            self.assertEqual("semantic.choice", self.resolve(session).kind)
            current = session.state.cards[recipient.object_id]
            return "menace" in session.engine._combat_keywords(current)

        self.assertTrue(observe(game))
        with mock.patch.object(owner, "_commit_temporary_characteristic_effect", new=omit_menace):
            self.assertFalse(observe(altered))
        self.assertEqual([recipient.object_id], seen)
        self.assertTrue(observe(restored))
        for session in (game, altered, restored):
            scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": [land.ref]})
            self.assertIsNone(self.resolve(session))
            event, = [e for e in session.state.events if e.code == "connive.complete"]
            self.assertEqual(recipient.object_id, event.details["conniver_object_id"])
            self.assertEqual([40, 38, 38, 38], [session.state.players[p].life for p in "ABCD"])
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)
