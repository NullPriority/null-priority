"""CR 705 and 706.1. Trusted random instructions and committed v1 effects."""

import itertools
import random
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.rules.random_selection import (
    RandomMethodAgreement, RollPlan, bind_coin_receipt, flip_fixed_coin, resolve_coin, roll_fixed_die,
)


class CoinAndDieTests(unittest.TestCase):
    seats = ("A", "B", "C", "D")

    def setUp(self):
        self.host = SimpleNamespace(
            state=SimpleNamespace(config=SimpleNamespace(seed=19), players=dict.fromkeys(self.seats)),
            _log=Mock(),
        )
        self.item = SimpleNamespace(ref="S7", controller="B", context={})
        self.roll = dict(controller="B", stack_ref="S7", instruction_pointer=0)

    def flip(self, **kwargs):
        return resolve_coin(seed=19, instruction_key="S7|0", seat="B", participants=self.seats, **kwargs)

    def test_coin_designation_must_match_the_agreed_sampler_order(self):
        for labels in (("heads", "tails"), ("tails", "heads")):
            agreement = RandomMethodAgreement(self.seats[::-1], labels, (3, 3))
            for bit in (False, True):
                sample = Mock(return_value=bit)
                result = self.flip(call="tails", caller="B", sampler=sample, agreement=agreement)
                self.assertEqual(labels[int(bit)], result.natural)
                self.assertEqual(result.natural, result.face)
                self.assertEqual(("B", None) if result.face == "tails" else (None, "B"),
                                 (result.winner, result.loser))
                sample.assert_called_once_with(seed=19, instruction_key="S7|0", seat="B")

    def test_rejects_bad_method_actor_or_override_before_coin_draw(self):
        sample = Mock(return_value=True)
        labels = ("heads", "tails")
        for seats, faces, weights in (
            (self.seats[:-1], labels, (1, 1)),
            (("A", "B", "C", "C"), labels, (1, 1)),
            (self.seats, labels, (1, 2)),
            (self.seats, labels, (0, 0)),
            (self.seats, labels, (True, True)),
            (self.seats, ("heads", "heads"), (1, 1)),
            (self.seats, ("heads", "tails", "edge"), (1, 1, 1)),
        ):
            with self.subTest(faces=faces, seats=seats, weights=weights), self.assertRaises(ValueError):
                self.flip(call=None, agreement=RandomMethodAgreement(seats, faces, weights), sampler=sample)
        for bad in (
            dict(call="tails", caller="D"), dict(call="heads"), dict(call=None, caller="B"),
            dict(call="edge", caller="B"), dict(call=None, forced_face="edge"),
            dict(call=None, forced_winner="Z"), dict(call=None, agreement={}),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.flip(sampler=sample, **bad)
        sample.assert_not_called()

    def test_forced_face_and_winner_precedence_including_unscored_observations(self):
        faces = (None, "heads", "tails")
        for raw, call, forced, awarded in itertools.product(
            ("heads", "tails"), faces, faces, (None, "B", "D"),
        ):
            with self.subTest(raw=raw, call=call, forced=forced, awarded=awarded):
                outcome = self.flip(call=call, caller="B" if call else None,
                                    sampler=Mock(return_value=raw == "heads"),
                                    forced_face=forced, forced_winner=awarded)
                final = forced or raw
                self.assertEqual(("B", raw, final, call),
                                 (outcome.flipper, outcome.natural, outcome.face, outcome.call))
                if awarded is not None:
                    expected = (awarded, None)
                elif call is None:
                    expected = (None, None)
                elif final == call:
                    expected = ("B", None)
                else:
                    expected = (None, "B")
                self.assertEqual(expected, (outcome.winner, outcome.loser))

    def test_bad_binary_result_never_commits_or_publishes_an_outcome(self):
        for sample in (1, 0, "heads", None):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                bind_coin_receipt(self.host, self.item, "coin", first_step=True,
                                  sampler=Mock(return_value=sample))
            self.assertEqual({}, self.item.context)
            self.host._log.assert_not_called()

    def test_v1_target_and_source_replay_the_same_key_and_publish_once(self):
        target = SimpleNamespace(ref="S6", stack_id=6)
        for seed, chosen in itertools.product(range(16), (target, None)):
            self.host.state.config.seed = seed
            self.host._log.reset_mock()
            self.item.context.clear()
            kwargs = dict(sampler=flip_fixed_coin, target=chosen)
            result = bind_coin_receipt(self.host, self.item, "coin", first_step=True, **kwargs)
            expected = bool(random.Random(f"{seed}|S7|0|coin-flip|B").getrandbits(1))
            self.assertIs(expected, self.item.context["coin"]["won"])
            self.assertEqual("heads" if expected else "tails", result.natural)
            self.assertEqual(result, bind_coin_receipt(
                self.host, self.item, "coin", first_step=False, **kwargs,
            ))
            self.host._log.assert_called_once()
            logged = self.host._log.call_args.args[3]
            self.assertEqual(self.item.context["coin"], logged)
            self.assertIsNot(self.item.context["coin"], logged)

    def test_resumed_coin_rejects_stale_or_retyped_receipts_without_recommit(self):
        target = SimpleNamespace(ref="S6", stack_id=6)
        kwargs = dict(sampler=flip_fixed_coin, target=target)
        with self.assertRaises(ValueError):
            bind_coin_receipt(self.host, self.item, "coin", first_step=False, **kwargs)
        self.host._log.assert_not_called()
        bind_coin_receipt(self.host, self.item, "coin", first_step=True, **kwargs)
        receipt = self.item.context["coin"]
        for change in ({"won": int(receipt["won"])}, {"won": not receipt["won"]},
                       {"schema_version": True}, {"target_stack_id": 6.0},
                       {"target_stack_id": 7}, {"source": "S2"}, {"target": "S4"},
                       {"player": "A"}, {"forced_winner": "C"}):
            for first in (False, True):
                self.item.context["coin"] = {**receipt, **change}
                with self.subTest(change=change, first=first), self.assertRaises(ValueError):
                    bind_coin_receipt(self.host, self.item, "coin", first_step=first, **kwargs)
                self.assertEqual({**receipt, **change}, self.item.context["coin"])
        self.item.context["coin"] = None
        with self.assertRaises(ValueError):
            bind_coin_receipt(self.host, self.item, "coin", first_step=True, **kwargs)
        self.host._log.assert_called_once()

    def test_coin_revalidation_rejects_replacement_actor_before_branching(self):
        emitted = bind_coin_receipt(self.host, self.item, "coin", first_step=True,
                                    sampler=flip_fixed_coin)
        original = self.item.context["coin"].copy()
        self.item.controller = "D"
        with self.assertRaises(ValueError):
            bind_coin_receipt(self.host, self.item, "coin", first_step=False, sampler=flip_fixed_coin)
        self.assertEqual(original, self.item.context["coin"])
        self.item.controller = "B"
        with self.assertRaises(ValueError):
            bind_coin_receipt(self.host, self.item, "coin", first_step=False,
                              sampler=Mock(return_value=emitted.natural == "tails"))
        self.assertEqual(original, self.item.context["coin"])
        self.host._log.assert_called_once()

    def test_ordered_pair_requires_valid_kind_count_and_exact_digital_equivalence(self):
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", wraps=roll_fixed_die) as draw:
            for sides, count in ((None, 2), (True, 1), (0, 1), (6, 0), (6, -1), (6, True), (6, 1.0)):
                with self.subTest(sides=sides, count=count), self.assertRaises(ValueError):
                    RollPlan(sides, count).publish(self.host, **self.roll)
            plan = RollPlan(6, 2)
            faces = (1, 2, 3, 4, 5, 6)
            for voters, values, weights in (
                (self.seats[:-1], faces, (1,) * 6),
                (self.seats, faces, (1,) * 5 + (2,)),
                (self.seats, faces[:-1], (1,) * 5),
                (self.seats, (True, 2, 3, 4, 5, 6), (1,) * 6),
                (self.seats, (1, 1, 3, 4, 5, 6), (1,) * 6),
            ):
                agreement = RandomMethodAgreement(voters, values, weights)
                with self.subTest(agreement=agreement), self.assertRaises(ValueError):
                    plan.publish(self.host, agreement=agreement, **self.roll)
            draw.assert_not_called()
            self.host._log.assert_not_called()
            agreement = RandomMethodAgreement(self.seats[::-1], faces, (2,) * 6)
            results = plan.publish(self.host, agreement=agreement, **self.roll)
            keys = ("S7|0", "S7|0|die:2")
            self.assertEqual(keys, tuple(row.kwargs["instruction_key"] for row in draw.call_args_list))
            self.assertEqual(tuple(random.Random(f"19|{k}|die-roll|B").randint(1, 6) for k in keys), results)
            self.assertEqual(results, tuple(row.args[3]["result"] for row in self.host._log.call_args_list))

    def test_alternate_method_rechecks_participants_and_size_on_replay(self):
        agreement = RandomMethodAgreement(self.seats, tuple(range(1, 7)), (1,) * 6)
        plan = RollPlan(6, 2)
        first = plan.publish(self.host, agreement=agreement, **self.roll)
        original_events = list(self.host._log.call_args_list)
        self.host._log.reset_mock()
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die") as draw:
            with self.assertRaises(ValueError):
                RollPlan(20).publish(self.host, agreement=agreement, **self.roll)
            self.host.state.players = dict.fromkeys(("A", "B", "C", "E"))
            with self.assertRaises(ValueError):
                plan.publish(self.host, agreement=agreement, **self.roll)
            draw.assert_not_called()
        self.host._log.assert_not_called()
        self.host.state.players = dict.fromkeys(reversed(self.seats))
        self.assertEqual(first, plan.publish(self.host, agreement=agreement, **self.roll))
        self.assertEqual(original_events, self.host._log.call_args_list)

    def test_invalid_second_sample_cannot_publish_the_first_die(self):
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=(4, 7)):
            with self.assertRaises(ValueError):
                RollPlan(6, 2).publish(self.host, **self.roll)
        self.host._log.assert_not_called()

    def test_d20_uses_the_full_numbered_interval_and_rejects_nonpositive_sizes(self):
        for sides in (True, False, 0, -1, 1.0):
            with self.subTest(sides=sides), self.assertRaises(ValueError):
                roll_fixed_die(sides, seed=19, instruction_key="S7|0", seat="B")
        with patch("quorune.rules.random_selection._instruction_randomizer") as factory:
            factory.return_value.randint.side_effect = range(1, 21)
            values = RollPlan(20, 20).publish(self.host, **self.roll)
            self.assertEqual(tuple(range(1, 21)), values)
            self.assertEqual([(1, 20)] * 20,
                             [row.args for row in factory.return_value.randint.call_args_list])
