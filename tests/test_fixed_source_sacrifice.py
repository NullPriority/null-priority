"""Source sacrifice is an identity-bound effect through the existing move owner."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.compiler.source_sacrifice_templates import fixed_source_sacrifice_template
from quorune.rules.source_sacrifice_shapes import (
    fixed_source_sacrifice_node_capabilities, fixed_source_sacrifice_runtime_dependencies,
)
from quorune.semantic_runtime.context import (
    ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticNodeError, SemanticSourceContext,
)
from quorune.semantic_runtime.source_sacrifice import (
    apply_fixed_source_sacrifice, lower_fixed_source_sacrifice,
)
from quorune.source_sacrifice_model import (
    SOURCE_SACRIFICE_CAPABILITY,
    SOURCE_SACRIFICE_FIELD,
    fixed_source_sacrifice_dependencies,
    fixed_source_sacrifice_effect,
)
from quorune.zone_trigger_events import ZoneTransitionKind


class FixedSourceSacrificeModelTests(unittest.TestCase):
    def context(self, *, actor='A', source=None):
        return ReadOnlyHandlerContext(actor, 'Resolve source instruction',
            ReadOnlyRulesQuery(tuple('ABCD'), tuple('ABCD'), tuple('ABCD')),
            source or SemanticSourceContext('stack', 'source-id', 'source@0', 'source-ref'))

    def intent(self):
        plan = lower_fixed_source_sacrifice(fixed_source_sacrifice_effect(), self.context(),
                                           handler_id='generic.self-zone-move.v1')
        self.assertEqual(1, len(plan.intents))
        return plan.intents[0]

    def host(self, **changes):
        card = SimpleNamespace(object_id='source-id', ref='source-ref', logical_object_id='source@0',
            zone='battlefield', phased_out=False, owner='B', controller='A', types=('land',))
        for key, value in changes.items():
            setattr(card, key, value)
        calls = []
        host = SimpleNamespace(state=SimpleNamespace(cards={'source-id': card}, stack=[]),
            move_objects_simultaneously_intent=lambda intent: calls.append(intent) or ('source-ref',))
        return host, card, calls

    def test_only_complete_explicit_source_permanent_clauses_compile(self):
        for subject in ('this creature', 'this enchantment', 'this Aura', 'this permanent',
                        'Generic Source'):
            with self.subTest(subject=subject):
                result = fixed_source_sacrifice_template('Sacrifice ' + subject + '.',
                    source_name='Generic Source', source_is_permanent=True)
                self.assertIsNotNone(result)
                self.assertIn(SOURCE_SACRIFICE_CAPABILITY, fixed_source_sacrifice_node_capabilities(
                    effects=result[1], target_schema=result[2], mechanic_ids=result[3]))
        for text in ('Sacrifice it.', 'Sacrifice target creature.', 'Sacrifice a creature.',
                'Sacrifice another Generic Source.', 'Sacrifice Foreign Source.',
                'Sacrifice this creature. Draw a card.'):
            with self.subTest(text=text):
                self.assertIsNone(fixed_source_sacrifice_template(text,
                    source_name='Generic Source', source_is_permanent=True))
        self.assertIsNone(fixed_source_sacrifice_template('Sacrifice Generic Source.',
            source_name='Generic Source', source_is_permanent=False))
        self.assertIsNotNone(fixed_source_sacrifice_template('Sacrifice Dr. Source.',
            source_name='Dr. Source', source_is_permanent=True))

    def test_versioned_payload_rejects_malformed_or_reinterpreted_movement(self):
        effect = fixed_source_sacrifice_effect()
        for change in ({SOURCE_SACRIFICE_FIELD: True}, {SOURCE_SACRIFICE_FIELD: 1.0},
                {'tapped': 0}, {'destination': 'exile'}, {'origin': 'graveyard'},
                {'source_form': 'card'}, {'player': 'B'}, {'_replacement_selections': 'choice'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                fixed_source_sacrifice_dependencies({**effect, **change})
        self.assertEqual((), fixed_source_sacrifice_dependencies({'op': 'sacrifice_if_present',
                                                                 'card': '$source.zone_object'}))

    def test_runtime_minimum_comes_from_payload_when_coverage_is_missing(self):
        program = SimpleNamespace(effects=(fixed_source_sacrifice_effect(),), handlers=(),
                                  coverage=(), active_zone='battlefield', capability_dependencies=())
        self.assertIn(SOURCE_SACRIFICE_CAPABILITY,
                      fixed_source_sacrifice_runtime_dependencies(program))
        missing = fixed_source_sacrifice_effect(); missing.pop(SOURCE_SACRIFICE_FIELD)
        program.effects = (missing,)
        with self.assertRaises(ValueError):
            fixed_source_sacrifice_runtime_dependencies(program)
        program.effects = (fixed_source_sacrifice_effect(),)
        program.active_zone = 'graveyard'
        with self.assertRaises(ValueError):
            fixed_source_sacrifice_runtime_dependencies(program)

    def test_lowering_seals_source_identity_and_handles_an_already_absent_source(self):
        intent = self.intent()
        self.assertEqual(('A', 'source-id', 'source@0', 'source-ref'),
            (intent.actor, intent.object_id, intent.logical_object_id, intent.card_ref))
        absent = self.context(source=SemanticSourceContext('stack'))
        result = lower_fixed_source_sacrifice(fixed_source_sacrifice_effect(), absent,
                                             handler_id='generic.self-zone-move.v1')
        self.assertEqual((), result.intents)
        partial = self.context(source=SemanticSourceContext('stack', 'source-id', 'source@0'))
        inactive = replace(self.context(), actor='D',
            query=ReadOnlyRulesQuery(tuple('ABCD'), tuple('ABC'), tuple('ABC')))
        for context in (partial, inactive, replace(self.context(), source=None)):
            with self.subTest(context=context), self.assertRaises(SemanticNodeError):
                lower_fixed_source_sacrifice(fixed_source_sacrifice_effect(), context,
                                             handler_id='generic.self-zone-move.v1')

    def test_same_controlled_foreign_owned_source_uses_canonical_sacrifice(self):
        host, card, calls = self.host()
        self.assertEqual(('source-ref',), apply_fixed_source_sacrifice(host, self.intent()))
        move, = calls
        self.assertEqual(('A', ('source-ref',), ('battlefield',), 'graveyard', True, False),
            (move.actor, move.object_refs, move.expected_zones, move.destination,
             move.controlled_only, move.owned_only))
        self.assertIs(ZoneTransitionKind.SACRIFICE, move.transition_kind)
        self.assertEqual('B', card.owner)
        self.assertEqual(('land',), card.types)

    def test_source_control_zone_phase_or_incarnation_changes_do_not_move_anything(self):
        for change in ({'controller': 'B'}, {'zone': 'graveyard'}, {'phased_out': True},
                       {'logical_object_id': 'source@2'}, {'ref': 'different-ref'}):
            with self.subTest(change=change):
                host, _, calls = self.host(**change)
                self.assertIsNone(apply_fixed_source_sacrifice(host, self.intent()))
                self.assertEqual([], calls)
        host, _, calls = self.host(); host.state.cards.clear()
        self.assertIsNone(apply_fixed_source_sacrifice(host, self.intent()))
        self.assertEqual([], calls)

    def test_historical_self_move_payload_still_uses_its_existing_intent(self):
        from quorune.semantic_runtime.self_zone_move import SelfZoneMoveEffectHandler
        from quorune.self_zone_move import SelfZoneMoveIntent
        plan = SelfZoneMoveEffectHandler().lower({'op': 'self_zone_move', 'origin': 'graveyard',
            'destination': 'hand', 'tapped': False, 'source_form': 'card'}, self.context())
        intent, = plan.intents
        self.assertIsInstance(intent, SelfZoneMoveIntent)


import tempfile
from pathlib import Path
from unittest.mock import patch
from common import ROOT
import scenario_protocol_fixture as scenario
from fixture_db_support import write_fixture_card_subset
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from inherited_composition_fixture import InheritedNativeFixture
import test_recipient_control as seat_actions
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown, finish_bound_native_database

ORIGINALS = ('Skittering Horror', 'Skittering Skirge', 'Skittering Monstrosity',
             'Straw Golem', 'Illusory Demon', 'Spiritual Asylum', 'Sleep Magic', 'Energy Field')


PROMISE = "Promise of Bunrei"
PROMISE_ID = "6158ab85-a929-472c-9618-8e76d2d4b228"


class _SourceSacrificeFixture:
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(); path = Path(cls.temp.name)/'source-sacrifice.sqlite3'
        fixtures = ROOT / "tests/fixtures"
        subset = [
            write_fixture_card_subset(fixtures, cls.temp.name, file, names)
            for file, names in (
                ("p2-support-catalog.json", {PROMISE}),
                ("shared-card-records.json", {"Flicker of Fate", "Rest in Peace", "Day of Judgment", "Stifle",
                                              "Soul Warden", "Act of Treason", "Parallel Lives"}),
                ("inherited-rule-composition-cards.json", {"Dingus Staff"}),
                ("source-excluded-sacrifice-cards.json", {"Korvold, Fae-Cursed King"}),
                ("attachment-death-transform-cards.json", {"Planar Cleansing"}),
            )
        ]
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "fixed-source-sacrifice-cards.json", *subset], path)
        finish_bound_native_database(cls, path, deck_name='Source sacrifice witnesses', land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute='temp')


class FixedSourceSacrificeCompilerTests(_SourceSacrificeFixture, unittest.TestCase):
    def test_eight_whole_originals_have_normal_complete_source_admission(self):
        semantics = SemanticRegistry(); cards = [self.db.lookup(name) for name in ORIGINALS]
        register_generated_programs(self.db, semantics, cards, trust_level='provisional',
            capability_registry=self.registry, capability_profile='commander_review',
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        for card in cards:
            with self.subTest(name=card.name):
                ir = compile_oracle_card(card, capability_registry=self.registry,
                                         capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                program = compile_best_available_card_program(self.db, card, semantic_registry=semantics,
                    capability_registry=self.registry, capability_profile='commander_review')
                binding = bind_card_program_runtime(program, capability_registry=self.registry,
                                                     profile='commander_review')
                self.assertEqual('capability_closed', binding['trust_basis'], binding['blockers'])
                self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
        for name in ('Hesitation', 'Lunar Force'):
            with self.subTest(name=name):
                result = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry,
                                             capability_profile='commander_review')
                self.assertEqual('exact', result.status, result.material_residuals)

    def test_missing_source_owner_dependency_cannot_be_hidden_by_removing_coverage(self):
        card = self.db.lookup('Skittering Horror')
        program = compile_best_available_card_program(self.db, card, semantic_registry=SemanticRegistry(),
            capability_registry=self.registry, capability_profile='commander_review')
        ability, = (a for a in program.abilities if SOURCE_SACRIFICE_CAPABILITY in a.capability_dependencies)
        dependencies = tuple(c for c in ability.capability_dependencies if c != SOURCE_SACRIFICE_CAPABILITY)
        modified = replace(ability, coverage=(), capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(modified, capability_registry=self.registry,
                                                profile='commander_review')
        self.assertFalse(binding['strict'])
        self.assertIn('capability:undeclared_runtime_dependency:' + SOURCE_SACRIFICE_CAPABILITY,
                      binding['blockers'])


class FixedSourceSacrificeNativeTests(_SourceSacrificeFixture, InheritedNativeFixture, unittest.TestCase):
    reject = seat_actions.RecipientControlNativeTests.reject
    finish = seat_actions.RecipientControlNativeTests.finish

    def source_items(self, session, source):
        return [item for item in session.state.stack if item.source_object_id == source.object_id]

    def base(self, name, seed, *, spell='Grizzly Bears', caster='A'):
        s = self.session(seed); source = self.add(s.engine, name)
        cast = self.add(s.engine, spell, seat=caster, zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand')
        self.assert_closed(s, source); self.assert_closed(s, cast)
        return s, source, cast, private

    def _promise_start(self, seed, *, victim_seat="A"):
        game = self.session(seed)
        promise = self.add(game.engine, PROMISE, ref="promise")
        self.assertEqual(PROMISE_ID, promise.oracle_id)
        self.assert_closed(game, promise)
        body = self.add(game.engine, "Grizzly Bears", seat=victim_seat, ref="dying-creature")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        return game, promise, body, bolt

    @staticmethod
    def _spirits(game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token
                and "spirit" in game.engine._effective_type_parts(card)[1]]

    def _order_deaths(self, game):
        for _ in range(4):
            if game.state.pending_decision.kind != "trigger.order":
                return
            decision = game.state.pending_decision
            actor, = decision.actors
            rows = decision.payload_by_actor[actor]["triggers"]
            command = {"action_id": "order", "triggers": [row["id"] for row in reversed(rows)]}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + actor, {"action_id": "order", "triggers": ["unknown-trigger"]},
            )
            scenario.accepted_action(self, game.act, "pilot:" + actor, command)
        self.fail("Unexpected additional death trigger order")

    def test_controlled_deaths_queue_one_sacrifice_per_creature(self):
        for mode in ("own", "foreign", "borrowed", "token", "bounce", "exiled"):
            with self.subTest(mode=mode):
                game, source, body, spell = self._promise_start(
                    812001, victim_seat="B" if mode in ("foreign", "borrowed") else "A",
                )
                if mode == "token":
                    ref, = game.engine.create_token("A", name="Observer", characteristics={
                        "type_line": "Token Creature — Soldier", "power": "1", "toughness": "1", "colors": ["W"],
                    })
                    body = game.engine._resolve_object("A", ref, zones={"battlefield"})
                if mode == "borrowed":
                    steal = self.add(game.engine, "Act of Treason", zone="hand")
                if mode == "exiled":
                    self.add(game.engine, "Rest in Peace")
                if mode == "bounce":
                    spell = self.add(game.engine, "Unsummon", zone="hand")
                scenario.prepare_checkpoint(self, game, source, spell, mana={"C": 2, "R": 2, "U": 1})
                if mode == "borrowed":
                    self.cast_for(game, "A", steal, [body.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(("B", "A"), (body.owner, game.state.cards[body.object_id].controller))
                self.cast_for(game, "A", spell, [body.ref])
                self.resolve_top(game)
                dies = mode in ("own", "borrowed", "token")
                self.assertEqual(int(dies), len(self.source_items(game, source)))
                if mode == "exiled":
                    self.assertEqual("exile", game.state.cards[body.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(4 if dies else 0, len(self._spirits(game)))
                self.assertEqual("graveyard" if dies else "battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

        game, source, body, _ = self._promise_start(812002)
        sweep = self.add(game.engine, "Planar Cleansing", zone="hand")
        scenario.prepare_checkpoint(self, game, source, sweep, mana={"C": 3, "W": 3})
        self.cast_for(game, "A", sweep)
        self.resolve_top(game)
        self.assertEqual(["graveyard", "graveyard"], [game.state.cards[c.object_id].zone for c in (body, source)])
        self.assertEqual(1, len(self.source_items(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._spirits(game))
        self.replay(game, load=True)

    def test_spirit_result_requires_a_committed_source_sacrifice(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.sacrifice_prohibition_model import ResolvedSacrificeProhibition

        for mode, name in (("prohibited", None), ("blink", "Flicker of Fate"), ("control", "Donate"),
                           ("removed", "Disenchant"), ("indestructible", "Heroic Intervention"),
                           ("redirected", "Rest in Peace")):
            with self.subTest(mode=mode):
                game, source, body, bolt = self._promise_start(812003)
                original = source.logical_object_id
                if mode == "prohibited":
                    commit_continuous_effect(game.state, ResolvedSacrificeProhibition(
                        "no-sacrifice", game.engine._next_zone_timestamp(),
                        ContinuousObjectIdentity(source.object_id, original),
                    ))
                else:
                    response = self.add(game.engine, name, zone="hand")
                    if mode in ("control", "redirected"):
                        self.add(game.engine, "Vedalken Orrery")
                scenario.prepare_checkpoint(self, game, source, mana={"R": 1, "C": 3, "U": 1, "W": 1, "G": 1})
                self.cast_for(game, "A", bolt, [body.ref])
                self.resolve_top(game)
                trigger, = self.source_items(game, source)
                self.assertFalse(trigger.targets)
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": "choose", "source": body.ref, "quantity": 8},
                )
                if name:
                    targets = {"control": ["B", source.ref], "indestructible": [], "redirected": []}
                    self.cast_for(game, "A", response, targets.get(mode, [source.ref]))
                    self.resolve_top(game)
                if mode == "blink":
                    self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                if mode == "control":
                    self.assertEqual("B", game.state.cards[source.object_id].controller)
                if mode == "indestructible":
                    self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.assertIsNone(self.resolve(game))
                expected_zone = {"removed": "graveyard", "indestructible": "graveyard", "redirected": "exile"}
                self.assertEqual(expected_zone.get(mode, "battlefield"), game.state.cards[source.object_id].zone)
                self.assertEqual(4 if mode in ("indestructible", "redirected") else 0, len(self._spirits(game)))
                self.replay(game, load=True)

    def test_simultaneous_deaths_create_only_one_group_for_each_sacrificed_source(self):
        for sources in (1, 2):
            with self.subTest(sources=sources):
                game, first, _, _ = self._promise_start(812004)
                promises = [first]
                if sources == 2:
                    promises.append(self.add(game.engine, PROMISE, ref="second-promise"))
                self.add(game.engine, "Grizzly Bears", ref="second-victim")
                staff = self.add(game.engine, "Dingus Staff", seat="B")
                sweep = self.add(game.engine, "Day of Judgment", zone="hand")
                stifle = self.add(game.engine, "Stifle", zone="hand")
                scenario.prepare_checkpoint(self, game, *promises, sweep, staff, mana={"C": 2, "W": 2, "U": 1})
                self.cast_for(game, "A", sweep, reserve={"U": 1} if sources == 2 else None)
                self.resolve_top(game)
                self._order_deaths(game)
                self.assertEqual(["A"] * (2 * sources) + ["B", "B"], [i.controller for i in game.state.stack])
                for card in promises:
                    self.assertEqual(2, len(self.source_items(game, card)))
                game = self.replay(game, load=True)
                if sources == 2:
                    self.assertEqual(1, game.state.players["A"].mana_pool["U"])
                    target = self.source_items(game, first)[0].ref
                    self.cast_for(game, "A", stifle, [target])
                    self.assertEqual([target], game.state.stack[-1].targets)
                    self.assertEqual(0, game.state.players["A"].mana_pool["U"])
                    self.resolve_top(game)
                    self.assertEqual(1, len(self.source_items(game, first)))
                for _ in range(2):
                    self.resolve_top(game)
                self.assertFalse(self._spirits(game))
                self.resolve_top(game)
                self.assertEqual(4, len(self._spirits(game)))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(4 * sources, len(self._spirits(game)))
                self.assertTrue(all(game.state.cards[p.object_id].zone == "graveyard" for p in promises))
                self.replay(game, load=True)

    def test_sacrificed_source_creates_four_colorless_spirits_in_one_batch(self):
        for doubled in (False, True):
            with self.subTest(doubled=doubled):
                game, source, body, bolt = self._promise_start(812005 + doubled)
                observer = self.add(game.engine, "Korvold, Fae-Cursed King")
                warden = self.add(game.engine, "Soul Warden")
                if doubled:
                    self.add(game.engine, "Parallel Lives")
                private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-spirit-control")
                scenario.prepare_checkpoint(self, game, source, observer, warden, mana={"R": 1})
                self.cast_for(game, "A", bolt, [body.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                tokens = self._spirits(game)
                amount = 8 if doubled else 4
                self.assertEqual(amount, len(tokens))
                self.assertEqual(1, len({t.zone_timestamp for t in tokens}))
                for token in tokens:
                    self.assertEqual(("A", "A"), (token.owner, token.controller))
                    self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, k)
                                                  for k in ("power", "toughness")))
                    self.assertFalse(game.engine._effective_card_data(token).get("colors"))
                    self.assertNotIn("flying", game.engine._combat_keywords(token))
                self._order_deaths(game)
                self.assertEqual(1, len(self.source_items(game, observer)))
                self.assertEqual(amount, len(self.source_items(game, warden)))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, game.state.cards[observer.object_id].counters.get("+1/+1"))
                self.assertEqual(40 + amount, game.state.players["A"].life)
                self.assertEqual([40, 40, 40], [game.state.players[seat].life for seat in "BCD"])
                self.finish(game, private)


    def test_original_own_cast_triggers_sacrifice_the_source_as_an_effect_to_its_owner(self):
        for number, name in enumerate(('Skittering Horror', 'Skittering Skirge',
                                      'Skittering Monstrosity', 'Illusory Demon')):
            with self.subTest(name=name):
                s, source, cast, private = self.base(name, 701210 + number); source.owner = 'B'
                observer = self.add(s.engine, 'Mortician Beetle'); self.assert_closed(s, observer)
                self.prepare(s, mana={'C': 8, 'G': 2}); self.checkpoint(s)
                self.cast(s, 'A', cast)
                self.assertEqual('battlefield', s.state.cards[source.object_id].zone)
                self.assertEqual('stack', s.state.cards[cast.object_id].zone)
                self.assertEqual(1, len(self.source_items(s, source)))
                self.resolve_top(s)
                self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
                self.assertIn(source.object_id, s.state.players['B'].zones['graveyard'])
                self.assertNotIn(source.object_id, s.state.players['A'].zones['graveyard'])
                decision = self.resolve(s)
                self.assertEqual('semantic.choice', decision.kind)
                command = {'action_id': 'choose', 'choice': 'put'}
                self.reject(s, 'B', command)
                result = s.act('pilot:A', command); self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(s))
                self.assertEqual(1, s.state.cards[observer.object_id].counters.get('+1/+1', 0))
                self.assertEqual('battlefield', s.state.cards[cast.object_id].zone)
                self.finish(s, private)

    def test_straw_golem_uses_opponent_creature_cast_not_own_or_noncreature_cast(self):
        s, source, own, private = self.base('Straw Golem', 701220)
        creature = self.add(s.engine, 'Grizzly Bears', seat='B', zone='hand', ref='opponent-cast-body')
        instant = self.add(s.engine, 'Lightning Bolt', seat='B', zone='hand')
        flash = self.add(s.engine, 'Vedalken Orrery', seat='B'); self.assert_closed(s, flash)
        self.prepare(s, mana={'C': 6, 'G': 1}); s.state.players['B'].mana_pool.update(C=4, G=1, R=1)
        self.checkpoint(s); self.cast(s, 'A', own); self.assertEqual([], self.source_items(s, source))
        self.assertIsNone(self.resolve(s)); self.cast(s, 'B', instant, ['A'])
        self.assertEqual([], self.source_items(s, source)); self.assertIsNone(self.resolve(s))
        self.cast(s, 'B', creature); self.assertEqual(1, len(self.source_items(s, source)))
        self.assertIsNone(self.resolve(s)); self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
        self.finish(s, private)

    def test_source_control_change_after_trigger_does_not_let_former_controller_sacrifice_it(self):
        s, source, cast, private = self.base('Skittering Horror', 701230)
        donation = self.add(s.engine, 'Donate', zone='hand'); self.assert_closed(s, donation)
        flash = self.add(s.engine, 'Vedalken Orrery'); self.assert_closed(s, flash)
        self.prepare(s, mana={'C': 8, 'G': 1, 'U': 1}); self.checkpoint(s)
        self.cast(s, 'A', cast); self.cast(s, 'A', donation, ['B', source.ref]); self.resolve_top(s)
        self.assertEqual('B', s.state.cards[source.object_id].controller)
        self.assertIsNone(self.resolve(s)); self.assertEqual('battlefield', s.state.cards[source.object_id].zone)
        self.finish(s, private)

    def test_source_blink_and_return_does_not_make_old_trigger_sacrifice_new_incarnation(self):
        s, source, cast, private = self.base('Skittering Horror', 701240)
        blink = self.add(s.engine, 'Momentary Blink', zone='hand'); self.assert_closed(s, blink)
        self.prepare(s, mana={'C': 8, 'G': 1, 'W': 1}); self.checkpoint(s)
        original = source.logical_object_id; self.cast(s, 'A', cast)
        self.cast(s, 'A', blink, [source.ref]); self.resolve_top(s)
        self.assertNotEqual(original, s.state.cards[source.object_id].logical_object_id)
        self.assertIsNone(self.resolve(s)); self.assertEqual('battlefield', s.state.cards[source.object_id].zone)
        self.finish(s, private)

    def test_source_type_change_and_indestructible_do_not_stop_sacrifice(self):
        for number, response_name in enumerate(('Song of the Dryads', 'Heroic Intervention')):
            with self.subTest(response=response_name):
                s, source, cast, private = self.base('Skittering Horror', 701250 + number)
                response = self.add(s.engine, response_name, zone='hand'); self.assert_closed(s, response)
                flash = self.add(s.engine, 'Vedalken Orrery'); self.assert_closed(s, flash)
                self.prepare(s, mana={'C': 8, 'G': 4}); self.checkpoint(s); self.cast(s, 'A', cast)
                self.cast(s, 'A', response, [source.ref] if response_name == 'Song of the Dryads' else [])
                self.resolve_top(s)
                if response_name == 'Song of the Dryads':
                    self.assertEqual({'land'}, s.engine._effective_type_parts(s.state.cards[source.object_id])[0])
                else:
                    self.assertIn('indestructible', s.engine._combat_keywords(s.state.cards[source.object_id]))
                self.assertIsNone(self.resolve(s)); self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
                self.finish(s, private)

    def test_asylum_sacrifices_its_observer_when_a_controlled_creature_attacks(self):
        s = self.session(701260); source = self.add(s.engine, 'Spiritual Asylum')
        attacker = self.add(s.engine, 'Grizzly Bears'); attacker.acquired_control_turn_count = -1
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand'); self.assert_closed(s, source)
        self.prepare(s); self.checkpoint(s); self.attack(s, [(attacker, 'B')])
        self.assertEqual(1, len(self.source_items(s, source))); self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
        self.assertEqual('battlefield', s.state.cards[attacker.object_id].zone); self.finish(s, private)

    def test_sleep_magic_damage_sacrifices_the_aura_not_its_enchanted_creature(self):
        s = self.session(701270); source = self.add(s.engine, 'Sleep Magic', zone='hand')
        body = self.add(s.engine, 'Centaur Courser', seat='B')
        shock = self.add(s.engine, 'Shock', zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand')
        for card in (source, shock): self.assert_closed(s, card)
        self.prepare(s, mana={'C': 6, 'U': 2, 'R': 1}); self.checkpoint(s)
        self.cast(s, 'A', source, [body.ref]); self.assertIsNone(self.resolve(s))
        self.cast(s, 'A', shock, [body.ref]); self.resolve_top(s)
        self.assertEqual(1, len(self.source_items(s, source))); self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
        self.assertEqual('battlefield', s.state.cards[body.object_id].zone)
        self.assertEqual(2, s.state.cards[body.object_id].marked_damage); self.finish(s, private)

    def test_energy_field_uses_own_graveyard_event_and_stops_preventing_after_source_sacrifice(self):
        s, source, own, private = self.base('Energy Field', 701280, spell='Lightning Bolt')
        body = self.add(s.engine, 'Centaur Courser', seat='B')
        first = self.add(s.engine, 'Lightning Bolt', seat='B', zone='hand', ref='field-opponent-first')
        second = self.add(s.engine, 'Lightning Bolt', seat='B', zone='hand', ref='field-opponent-second')
        self.prepare(s, mana={'R': 1}); s.state.players['B'].mana_pool.update(R=2)
        life = s.state.players['A'].life; self.checkpoint(s); self.cast(s, 'B', first, ['A'])
        self.assertIsNone(self.resolve(s)); self.assertEqual(life, s.state.players['A'].life)
        self.assertEqual('battlefield', s.state.cards[source.object_id].zone)
        self.cast(s, 'A', own, [body.ref]); self.resolve_top(s)
        self.assertEqual(1, len(self.source_items(s, source))); self.resolve_top(s)
        self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
        self.assertEqual([], self.source_items(s, source)); self.assertIsNone(self.resolve(s))
        self.cast(s, 'B', second, ['A']); self.assertIsNone(self.resolve(s))
        self.assertEqual(life - 3, s.state.players['A'].life); self.finish(s, private)

    def test_missing_sacrifice_commit_is_killed_by_original_complete_actions(self):
        method = 'test_original_own_cast_triggers_sacrifice_the_source_as_an_effect_to_its_owner'
        witness = type(self)(method)
        with patch('quorune.semantic_runtime.source_sacrifice.apply_fixed_source_sacrifice', return_value=None):
            with self.assertRaises(AssertionError):
                getattr(witness, method)()
