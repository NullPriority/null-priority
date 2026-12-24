# CR 300.2b, 307.5a, 308.1. Printed type and pre-announcement facts.

import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace

import common
import test_archmage_of_echoes as echoes
from inherited_composition_fixture import InheritedNativeFixture
from quorune.cast_timing import (
    ActionWindow, CastTimingPermission, CastTimingPermissionError,
    cast_timing_is_legal, commander_target_cast_requirement,
)


class TimingTests(unittest.TestCase):
    def test_kindred_needs_a_type_even_when_timing_is_waived(self):
        state = SimpleNamespace(active_player="A", phase="precombat_main", stack=[],
                                priority_player="A", config=SimpleNamespace(strict_timing=False))
        flash = (CastTimingPermission(),)
        for line in ("Kindred", "Legendary Kindred — Instant", "Kindred — Aura",
                     "Kindred — Wizard // Instant", "Sorcery // Kindred"):
            with self.subTest(line=line):
                self.assertFalse(cast_timing_is_legal(state, "A", line, flash))
                for waived in (False, True):
                    self.assertIsNone(commander_target_cast_requirement(
                        state, "A", line, flash, ignore_timing=waived))

    def test_kindred_inherits_the_other_type(self):
        state = SimpleNamespace(active_player="B", phase="postcombat_main", stack=[],
                                priority_player="A", config=SimpleNamespace(strict_timing=True))
        self.assertTrue(cast_timing_is_legal(state, "A", "Kindred Instant — Faerie"))
        permanent = "Kindred Enchantment — Faerie"
        self.assertFalse(cast_timing_is_legal(state, "A", permanent))
        self.assertTrue(cast_timing_is_legal(state, "A", permanent, (CastTimingPermission(),)))
        state.active_player = "A"
        self.assertTrue(cast_timing_is_legal(state, "A", permanent))
        self.assertFalse(cast_timing_is_legal(state, "A", "Kindred Land — Faerie"))

    def test_recorded_window_is_independent_of_permission(self):
        state = SimpleNamespace(active_player="A", phase="precombat_main", stack=[],
                                priority_player="A", config=SimpleNamespace(strict_timing=True))
        ordinary = ActionWindow.capture(state, "A").to_dict()
        resolving = ActionWindow.capture(state, "A", during_resolution=True).to_dict()
        state.priority_player = None
        self.assertTrue(cast_timing_is_legal(state, "A", "Instant"))
        self.assertEqual(resolving, ActionWindow.capture(state, "A").to_dict())
        state.stack.append("announced")
        self.assertTrue(ActionWindow.from_dict(ordinary).as_sorcery)
        self.assertFalse(ActionWindow.from_dict(resolving).as_sorcery)
        self.assertTrue(ActionWindow.from_dict(resolving).empty_own_main)
        for bad in ({}, dict(ordinary, schema_version=True), dict(ordinary, schema_version=2),
                    dict(ordinary, has_priority=1), dict(ordinary, empty_own_main="false"),
                    dict(ordinary, as_sorcery=True)):
            with self.assertRaises(CastTimingPermissionError):
                ActionWindow.from_dict(bad)


class KindredResolutionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(echoes.ArchmageOfEchoesTests.setUpClass.__func__)

    def test_companion_type_controls_destination_and_replay(self):
        game = self.session(2733081)
        wizard = self.add(game.engine, echoes.WIZARD, seat="B", zone="hand", ref="timing-wizard")
        trickery = self.add(game.engine, echoes.TRICKERY, zone="hand", ref="timing-trickery")
        self.prepare(game, active="B", mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", wizard)
        original, = game.state.stack
        self.cast_for(game, "A", trickery, [original.ref])
        self.settle(game)
        game = self.replay(game, load=True)
        self.assertEqual("exile", game.state.cards[wizard.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[trickery.object_id].zone)

        game = self.session(2733082)
        enchantment = self.add(game.engine, echoes.FAERIE, zone="hand", ref="timing-faerie")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "B": 1})
        self.cast_for(game, "A", enchantment)
        self.settle(game)
        game = self.replay(game, load=True)
        self.assertEqual("battlefield", game.state.cards[enchantment.object_id].zone)
