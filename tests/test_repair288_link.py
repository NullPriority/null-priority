from unittest import TestCase

from common import find_fixture_card
import test_impl247_17 as origins
from quorune.activation_usage import commit_activation_usage, permanent_activated_this_turn
from quorune.errors import GameRuleError
from quorune.mana_activation import complete_mana_plan_activations
from quorune.mana_undo import ManaUndoError, ReversibleManaActivation, available_mana_undo, undo_mana_activation
from quorune.model import GameState


class ActivationHistoryTests(TestCase):
    def setUp(self):
        fixture = origins.OriginRuntimeTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        self.engine = fixture.engine()
        self.card = find_fixture_card(self.engine, "A", "Island")
        self.engine.move_card(self.card.object_id, "battlefield", controller="A", log=False)
        self.turn = self.engine.state.turn_sequence

    def test_repair288_link_ActivationHistoryTests_plan(self):
        step = {"source": self.card.object_id, "source_ref": self.card.ref, "bundle": {"U": 1}}
        with self.assertRaises(GameRuleError):
            complete_mana_plan_activations(self.engine, "A", [{**step, "source_ref": "stale"}])
        self.assertFalse(permanent_activated_this_turn(self.card, turn_sequence=self.turn))
        complete_mana_plan_activations(self.engine, "A", [step])
        restored = GameState.from_dict(self.engine.state.to_dict()).cards[self.card.object_id]
        self.assertTrue(permanent_activated_this_turn(restored, turn_sequence=self.turn))
        self.assertFalse(permanent_activated_this_turn(restored, turn_sequence=self.turn + 1))

    def test_undo(self):
        ability = self.engine._activated_abilities(self.card)[0]
        for earlier in (False, True):
            if earlier:
                commit_activation_usage(self.card, ability_id="prior", limit=None, turn_sequence=self.turn)
            self.engine._activate("A", {"source": self.card.ref, "ability": ability.ability_id})
            self.assertTrue(permanent_activated_this_turn(self.card, turn_sequence=self.turn))
            restored = GameState.from_dict(self.engine.state.to_dict())
            entry = available_mana_undo(restored, "A")
            self.assertIsNotNone(entry)
            self.assertEqual(earlier, entry.previous_activation is not None)
            with self.assertRaises(ManaUndoError):
                ReversibleManaActivation.from_dict({
                    **entry.to_dict(), "previous_activation": [self.card.logical_object_id, True],
                })
            undo_mana_activation(self.engine, "A", {"source": self.card.ref})
            self.assertEqual(earlier, permanent_activated_this_turn(self.card, turn_sequence=self.turn))
