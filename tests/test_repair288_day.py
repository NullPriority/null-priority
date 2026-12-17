import unittest
from dataclasses import replace
from unittest.mock import patch

import test_main_action_order as main
import test_spell_history_transformations as spells
from quorune.day_night import apply_untap_day_night_transition
from quorune.turn_history import roll_turn_history
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
from quorune.turn_step_owner import TURN_STEPS


class Turn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main.LoreBoundaryTests.setUpClass()
        cls.addClassCleanup(main.LoreBoundaryTests.doClassCleanups)

    def test_repair288_day_Turn_coalition(self):
        for profile in ("archenemy", "archenemy_commander"):
            for prior, actors, expected in (
                ("day", "BB", "night"), ("day", "C", "day"),
                ("night", "ACBB", "night"), ("night", "CC", "day"),
            ):
                with self.subTest(profile=profile, prior=prior, actors=actors):
                    session = main.LoreBoundaryTests.fixture.session(288500, players=4)
                    spells.SpellHistoryTransformationTests.prepare_completed_turn(
                        session, sequence=10, active="A", spell_actors=tuple(actors),
                    )
                    engine = session.engine
                    state = engine.state
                    state.config.format_name = profile
                    state.config.archenemy_seat = "B"
                    state.turn_history = roll_turn_history(
                        state.turn_history, next_turn_sequence=11, previous_active_player="A",
                    )
                    state.turn_sequence = 11
                    state.active_player = "B"
                    state.day_night = prior
                    apply_untap_day_night_transition(engine, trigger_batch=[])
                    self.assertEqual(expected, state.day_night)

    def test_repair288_day_Turn_overlay(self):
        fixture = main.SupplementTests()
        host = fixture.table()
        host.state.config.format_name = "archenemy_commander"
        setup = host.main_action_setup
        with self.assertRaises(ValueError):
            fixture.enter(host)
        self.assertFalse(host.logs)
        deck = tuple(main.Card(f"private-scheme-{i}", f"Scheme {i}", main.Kind.SCHEME, True)
                     for i in range(20))
        variant = main.VariantSetup.resolve(
            main.Profile.ARCHENEMY_COMMANDER,
            (main.Seat("A", deck), main.Seat("B"), main.Seat("C"), main.Seat("D")),
            51, archenemy="A",
        )
        host.main_action_setup = replace(setup, variant=variant)
        command = host.state.players["A"].zones["command"]
        scheme_ids = {source.uid for source in deck}
        command[:] = [uid for uid in command if uid not in scheme_ids] + [
            source.uid for source in reversed(variant.command[0].deck)
        ]
        with patch("quorune.turn_counter_coordination.saga_step_batch",
                   wraps=main.sagas_batch) as lore, patch.object(host, "_log", wraps=host._log) as log:
            waiting = fixture.enter(host)
        self.assertIsNone(log.call_args_list[0].args[0])
        self.assertEqual("scheme.motion", lore.call_args.args[4][0].ref)
        self.assertEqual("scheme.motion", waiting[0].ref)
        self.assertEqual(["scheme.motion", "die.roll"], [row[1] for row in host.logs])
        with self.assertRaises(ValueError):
            fixture.enter(host)
        self.assertEqual(2, len(host.logs))

    def test_skip_chain(self):
        engine = main.LoreBoundaryTests.fixture.session(288501, players=4).engine
        state = engine.state
        state.phase, state.step = "postcombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        actor, other = engine.apnap_order()[:2]
        add = engine.turn_steps.schedule_beginning_step
        add(other, "draw", controller_only=True)
        add(actor, "draw", controller_only=True)
        add(other, "upkeep", before="draw", controller_only=False)
        engine.turn_steps.schedule_skip(actor, TurnSkipSpec(TurnBoundary.DRAW))
        engine._advance_step()
        self.assertEqual("upkeep", state.step)
        engine._advance_step()
        self.assertEqual("end_step", state.step)
        self.assertFalse(state.scheduled_turn_skips)
        self.assertFalse(any(m.get("kind") == "turn.insert_steps" for m in state.annotations))
