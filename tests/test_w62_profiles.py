"""Supplemental test proposal for the authorized isolated W62 verification endpoint only."""
import unittest
from copy import deepcopy
from common import keep_all, resolve_pinned_card_db, register_current_fixture_programs
from fixture_db_support import attach_fixture_db_deck
from native_database_fixture import native_database_teardown
from engine_advance_support import clear_engine_priority
from scenario_protocol_fixture import accepted_action
import test_bound_effect_programs as bound
from quorune.card_programs.binding import bind_semantic_program_runtime, bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.oracle_ir import compile_oracle_card
from quorune.session import CommanderSession
from quorune.model import GameConfig
from quorune.semantics import SemanticRegistry

CARD = '5f9dd005-1648-451e-b888-69ef81331c95'
CAP = 'zone.command.player_return_controlled_commanders'
DESIGNATION = 'state_query.commander.permanent_designation'


class W62ProfileControls(unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls):
        attach_fixture_db_deck(cls, resolve_pinned_card_db(), "Profile control",
                               commander="Isamaru, Hound of Konda", land="Plains", land_count=32)
        cls.record = cls.db.by_oracle_id(CARD)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_traditional_is_a_withheld_outcome(self):
        ir = compile_oracle_card(self.record, capability_registry=self.registry, capability_profile='traditional')
        self.assertNotEqual('exact', ir.status)
        self.assertIn('capability:profile:' + DESIGNATION + ':traditional',
                      {b for residual in ir.material_residuals for b in residual.blockers})

    def _exercise(self, profile, seats, occupied):
        seed = 6214900 + len(seats) + int(occupied)
        # Resolution mode follows seat count. Compiler profile and session
        # review policy are separate axes even in a two-player game.
        mode = 'commander_duel' if len(seats) == 2 else 'commander_multiplayer'
        if mode == 'commander_duel':
            from quorune.commander import validate_commander_configuration

            with self.assertRaisesRegex(ValueError, "Unsupported review profile"):
                validate_commander_configuration(
                    GameConfig(seed=seed, review_profile='commander_duel'), {s: self.deck for s in seats},
                )
        session = CommanderSession.create(
            self.db, {s: deepcopy(self.deck) for s in seats}, first_player='A', seed=seed,
            config=GameConfig(seed=seed, review_profile='commander_review', profile=mode, auto_pass_empty_priority=False),
        )
        keep_all(session)
        engine = session.engine
        clear_engine_priority(engine, clear_passes=True)
        session.state.config.semantic_policy = 'trusted_only'
        self.assertEqual('commander_review', session.state.config.review_profile)
        self.assertEqual(mode, session.state.config.effective_profile(len(session.state.players)))
        self.assertEqual(len(seats), len(session.state.players))
        self.assertEqual('Leadership Vacuum', self.record.name)
        self.assertEqual(3, len(self.db.rulings(self.record)))
        # Prove a genuine profile-specific card AND semantic binding before
        # separately registering the engine's required review policy.
        self._strict_binding(SemanticRegistry(), profile)
        self._strict_binding(engine.semantics, session.state.config.review_profile)
        actor = session.state.players['A']
        commander, = [c for c in session.state.cards.values() if c.is_commander and c.owner == 'B']
        if occupied:
            engine.move_card(commander.object_id, 'battlefield', controller='B', log=False)
        hand = len(actor.zones['hand'])
        spell = bound.BoundEffectProgramRuntimeTests.add(self, engine, self.record.name, seat='A', zone='hand')
        offer = bound.BoundEffectProgramRuntimeTests.ready(self, session, spell, {'C': 2, 'U': 1})
        bound.BoundEffectProgramRuntimeTests.checkpoint(self, session)
        accepted_action(self, session.act, 'pilot:A',
                        {'action_id': offer['id'], 'targets': ['B'], 'pay': 'auto'})
        self.assertEqual(['B'], session.state.stack[-1].targets)
        session = bound.BoundEffectProgramRuntimeTests.replay(self, session, load=True)
        self.assertEqual(mode, session.state.config.effective_profile(len(session.state.players)))
        self.assertEqual('commander_review', session.state.config.review_profile)
        self.assertIsNone(bound.BoundEffectProgramRuntimeTests.resolve(self, session))
        self.assertEqual('command', session.state.cards[commander.object_id].zone)
        self.assertEqual('graveyard', session.state.cards[spell.object_id].zone)
        self.assertEqual(hand + 1, len(session.state.players['A'].zones['hand']))
        bound.BoundEffectProgramRuntimeTests.replay(self, session, load=True)

    def _strict_binding(self, semantics, profile):
        ir = compile_oracle_card(self.record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        register_current_fixture_programs(self.db, semantics, (self.record,),
                                          capability_registry=self.registry, profile=profile)
        ability, = semantics.programs_for_oracle(CARD, event='resolve')
        self.assertTrue({CAP, DESIGNATION, 'zone.draw.library_to_hand'} <= set(ability.capability_dependencies))
        self.assertEqual(['move_public_zone_set', 'draw'], [e['op'] for e in ability.effects])
        checked = bind_semantic_program_runtime(ability, capability_registry=self.registry, profile=profile)
        self.assertTrue(checked['strict'], checked['blockers'])
        self.assertFalse(checked['compatibility_path'])
        self.assertEqual(profile, checked['profile'])
        self.assertEqual(profile, checked['capability_closure']['profile'])
        program = compile_best_available_card_program(self.db, self.record, semantic_registry=semantics,
                                                      capability_registry=self.registry, capability_profile=profile)
        result = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(result['strict_capability_ready'], result['blockers'])

    def test_duel_resolution(self):
        for occupied in (True, False):
            with self.subTest(commander_present=occupied):
                self._exercise('commander_duel', 'AB', occupied)

    def test_review_resolution(self):
        for occupied in (True, False):
            with self.subTest(commander_present=occupied):
                self._exercise('commander_review', 'ABCD', occupied)
