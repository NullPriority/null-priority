import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.conditional_exile_model import ConditionalExileBinding
from quorune.conditional_exile_return import return_from_departure_snapshots
from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.errors import GameRuleError
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR
from quorune.model import CardInstance
from quorune.rules.battlefield_phase_hold import admitted_phase_hold_source


class ReturnTests(unittest.TestCase):
    def test_reexile_uses_only_live_destination(self):
        card = CardInstance(object_id="x", ref="X", oracle_id="fixture:x", printed_name="X",
                            owner="B", controller="B", zone="exile", zone_change_counter=2)
        host = NS(state=NS(cards={"x": card}), active_seats=("A", "B", "C"))
        live = ExiledObjectIdentity("x", "X", card.logical_object_id)
        old = ExiledObjectIdentity("x", "X", "x@1")
        a, b = Identity("a", "a@1"), Identity("b", "b@1")

        def snapshots(first):
            groups = (ConditionalExileBinding("one", a, (first,)),
                      ConditionalExileBinding("two:" + OPPOSING_HAND_CREATURE_EXILE_PAIR, b, (live,), 3))
            return tuple((NS(object_id=g.source.object_id), NS(origin="battlefield",
                          logical_object_id=g.source.logical_object_id, conditional_returns=(g,)))
                         for g in groups)

        with patch("quorune.phasing.return_held_phasing_after_departures") as release, patch(
                "quorune.conditional_exile_return.ZoneTransitionOwner") as owner:
            with self.assertRaises(GameRuleError):
                return_from_departure_snapshots(host, snapshots(live))
            release.assert_not_called()
            owner.assert_not_called()
            move = owner.return_value.move_cards_simultaneously
            move.return_value = (card,)
            self.assertEqual((card,), return_from_departure_snapshots(host, snapshots(old)))
            release.assert_called_once_with(host, (a, b))
            self.assertEqual((("x", "hand"),), move.call_args.args[0])
            self.assertEqual({}, move.call_args.kwargs["destination_controllers"])

    def test_phase_hold_rejects_rebound_source(self):
        item = NS(ref="s", controller="A", semantic_key="k", kind="triggered_ability", source_object_id="a",
                  context=dict(currently_resolving=True, targets_revalidated=True, source_logical_object_id="a@1"))
        host = NS(state=NS(stack=[item]), semantics={"k": object()}, semantic_program_is_current_trusted=lambda p: True)
        source = dict(stack_ref="s", object_id="a", logical_object_id="a@1", card_ref="A")
        effect = {"_runtime_source": source}
        self.assertEqual(Identity("a", "a@1"), admitted_phase_hold_source(host, effect, actor="A")[2])
        source["logical_object_id"] = "a@2"
        with self.assertRaises(ValueError):
            admitted_phase_hold_source(host, effect, actor="A")
