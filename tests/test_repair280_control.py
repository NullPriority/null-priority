import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune import control_effects as control
from quorune.control_history import CONTROL_HISTORY_VERSION
from quorune.player_result_events import settle_still_controlled_permanents
from quorune.trigger_batches import begin_pending_trigger_placement, create_pending_trigger_batch


class DepartureTests(unittest.TestCase):
    def test_group_exile(self):
        cards = {ref: NS(ref=ref, object_id=ref, owner=owner, controller=who,
                         zone="battlefield", phasing_record=None)
                 for ref, owner, who in (("z", "A", "C"), ("x", "A", "B"),
                                         ("y", "C", "B"), ("w", "A", "A"))}
        host = NS(state=NS(cards=cards, control_history_version=CONTROL_HISTORY_VERSION))
        with patch("quorune.zone_transitions.ZoneTransitionOwner.move_cards_simultaneously") as move:
            settle_still_controlled_permanents(host, ("C", "B"), publish_departures=True)
            move.assert_called_once_with([("x", "exile"), ("z", "exile")], reason="controller left game")

    def test_resume_placement(self):
        order = ("A", "B", "C")
        items = [dict(stack_id=s, ref=s, controller=s, kind="triggered_ability", label=s) for s in order]
        batch = create_pending_trigger_batch(batch_id="one", ref="TB1", items=items,
                                             apnap_order=order, turn_sequence=1, priority_epoch=1)
        started = begin_pending_trigger_placement(batch, apnap_order=order)
        resumed = begin_pending_trigger_placement(started, apnap_order=("C", "A"))
        self.assertEqual(tuple(g.controller for g in resumed.groups), ("A", "C"))
        self.assertEqual(len(started.groups), 3)
        self.assertIsNone(begin_pending_trigger_placement(started, apnap_order=("D",)))
        self.assertIs(begin_pending_trigger_placement(resumed, apnap_order=("A", "C")), resumed)

    def test_handoff(self):
        source = NS(stack_ref="S", object_id="o", logical_object_id="l")
        card = NS(ref="c", logical_object_id="l", zone="battlefield", phased_out=False)
        stack = NS(ref="S", controller="A", kind="triggered_ability", source_object_id="o",
                   context=dict(currently_resolving=True, event="step.begin", step="upkeep",
                                player="B", source_logical_object_id="l"))
        host = NS(active_seats=["A", "C"], state=NS(stack=[stack], cards={"o": card}, eliminated_players=["B"]),
                  _type_parts=lambda line: ((), (), ()), _effective_card_data=lambda obj: {})
        intent = NS(actor="A", controller="B", source=source, object_ref="c", reason="handoff",
                    duration=control.ContinuousEffectDuration.UNTIL_END_OF_TURN)
        with patch("quorune.tap_state.untap_permanent", return_value=False) as untap, patch(
                "quorune.sacrifice_prohibition_model.sacrifice_is_prohibited", return_value=True):
            self.assertEqual(control.execute_source_upkeep_handoff(host, intent), ("c",))
            host.state.eliminated_players.clear()
            with self.assertRaises(control.ControlEffectError):
                control.execute_source_upkeep_handoff(host, intent)
            untap.assert_called_once()
