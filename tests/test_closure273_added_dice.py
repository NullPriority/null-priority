import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.rules import night_shift_dice as night
from quorune.rules.die_roll_occurrence import (
    DieModifier, ModifierDecision, ModifierPlan, PlanarRoll, numeric_results,
    plan_fixed_die_roll, publish_roll_event,
)
from quorune.rules.random_selection import RandomMethodAgreement


class DiceConnections(unittest.TestCase):
    def setUp(self):
        self.host = Mock()
        self.host.state = SimpleNamespace(config=SimpleNamespace(seed=23), players=dict.fromkeys("ABC"),
                                          turn_sequence=3, game_id="table")
        self.host._semantic_event_sources.return_value = ()
        self.item = SimpleNamespace(ref="s", controller="A", context={})

    def test_retention(self):
        with (patch.object(night, "_available_adjustments", return_value=()),
              patch("quorune.rules.retained_die_roll._active_dice_sources", return_value=(1, ())),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=[5, 1, 6, 2, 2, 4]) as draw):
            with self.assertRaises(ValueError):
                plan_fixed_die_roll(True, seat="A", instruction_key="s", seed=23)
            draw.assert_not_called()
            roll = night.roll_adjusted_game_die(self.host, self.item, sides=6, instruction_pointer=1, count=2)
            self.assertEqual((5, 6), roll.results)
            self.assertEqual((1,), roll.ignored_indices)
            with self.assertRaises(ValueError):
                night.roll_adjusted_game_die(self.host, self.item, sides=6, instruction_pointer=1, count=2)
        self.assertEqual(self.host._log.call_count, 2)
        self.assertEqual([
            ("random.dice.rolled", {"player": "A"}),
            ("random.dice.result", {"player": "A", "result": 5, "sides": 6}),
            ("random.dice.result", {"player": "A", "result": 6, "sides": 6}),
        ], [event.args for event in self.host._dispatch_semantic_event.call_args_list])

    def test_repeat_receipt(self):
        source = SimpleNamespace(logical_object_id="src", annotations={}, ref="obj", printed_name="Night")
        method = RandomMethodAgreement(tuple("ABC"), tuple(range(1, 7)), (1,) * 6)
        args = dict(ordinal=2, agreement=method, adjustment=2)

        @night.with_night_shift_die_choice
        def bind(host, item, effect, *, instruction_pointer):
            return night.roll_adjusted_game_die(host, item, sides=6, instruction_pointer=instruction_pointer, **args)

        with (patch.object(night, "_available_adjustments", side_effect=lambda *_: () if source.annotations else (source,)),
              patch.object(night, "available_life_for_payment", return_value=2),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=6)):
            offer = bind(self.host, self.item, {})
            reply, = offer["then_by_choice"]["obj:die:1:-1"]
            for field, changed in (("ordinal", 1), ("agreement", None), ("adjustment", 1)):
                with patch.dict(args, {field: changed}), self.assertRaises(ValueError):
                    bind(self.host, self.item, reply)
            self.host.pay_life_intent.assert_not_called()
            result = bind(self.host, self.item, reply)
            self.assertEqual((result.samples, result.results, result.instruction_key), ((6,), (7,), "s|0|roll:2"))
            self.assertEqual(self.item.context, {})
            with self.assertRaises(ValueError):
                bind(self.host, self.item, reply)
            self.host.pay_life_intent.assert_called_once()

    def test_stale_stage(self):
        natural = plan_fixed_die_roll(6, seat="A", instruction_key="s|1|roll:2", seed=23)
        pending = night.PendingModifiers(ModifierPlan(natural, (
            DieModifier("again", 0, None), DieModifier("add", 0, 1, True, generic_mana=1),
        ), 23), 3)
        self.host.state.config.seed = 24
        with self.assertRaises(ValueError):
            pending.resume(self.host, self.item, 1, "A", ModifierDecision("again", True), ordinal=2)
        self.host.state.config.seed = 23
        pending = pending.resume(self.host, self.item, 1, "A", ModifierDecision("again", True), ordinal=2)
        with self.assertRaises(ValueError):
            pending.resume(self.host, self.item, 1, "A", ModifierDecision("add", True), ordinal=2,
                           mana_response={"pay": "manual", "payment": {"C": True}})
        self.host.transaction.assert_not_called()
        self.assertEqual(pending.resume(self.host, self.item, 1, "A", ModifierDecision("add", False),
                                        ordinal=2).plan.finish(), pending.plan.occurrence)

    def test_symbols(self):
        for face in ("blank", "planeswalker", "chaos"):
            event = PlanarRoll("C", face)
            self.assertEqual(numeric_results(event), ())
            publish_roll_event(self.host, event)
            self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "C"})
            self.host.reset_mock()
        with self.assertRaises(ValueError):
            publish_roll_event(self.host, 1)
        self.host._dispatch_semantic_event.assert_not_called()

    def test_retarget(self):
        from quorune.rules import stack_target_change_roll as target

        self.item.kind = "spell"
        self.item.targets = ("other",)
        self.item.context["currently_resolving"] = True
        self.host.state.stack = [SimpleNamespace(ref="other"), self.item]
        with (patch.object(target, "matches_announced_stack_target", return_value=True),
              patch.object(target, "current_public_characteristic_aggregate", return_value=2),
              patch.object(night, "_available_adjustments", return_value=()),
              patch("quorune.rules.retained_die_roll._active_dice_sources", return_value=(1, ())),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=[2, 13])):
            result = target.bind_power_adjusted_retarget_roll(
                self.host, self.item, target.power_adjusted_retarget_roll(), instruction_pointer=0,
            )
        self.assertTrue(result[target.COPY_AFTER_RETARGET])
        self.host._log.assert_called_once()
        self.assertEqual(self.host._log.call_args.args[3], {
            "player": "A", "sides": 20, "stack": "s", "natural_result": 13, "modifier": 2, "result": 15,
        })

    def test_planar_publication(self):
        from tests import test_planar_roll as fixture

        scene = fixture.PlanarRollTests()
        scene.setUp()
        scene.host._dispatch_semantic_event = Mock()
        for index in (1, 2, 3):
            with patch(fixture.SAMPLE, return_value=index):
                table, staged = scene.table.special(scene.host, scene.a)
            staged._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": scene.a})
            scene.host._dispatch_semantic_event.assert_not_called()
            event, = table.events
            self.assertEqual((event.results, event.price, bool(event.chaos)), ((), 0, index == 1))
            self.assertEqual(staged.state.priority_player, scene.a)
            self.assertEqual(len(staged.state.stack), int(index == 2))
            if index == 2:
                trigger, = staged.state.stack
                self.assertEqual((trigger.controller, trigger.source_object_id), (scene.a, None))
                self.assertEqual(table.plan, scene.table.plan)
        with patch(fixture.SAMPLE, return_value=3):
            table, staged = scene.table.forced(scene.host, scene.b)
            self.assertEqual(table.offer(staged.state, scene.a), 0)
            self.assertIsNone(table.offer(staged.state, scene.b))
            staged._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": scene.b})
