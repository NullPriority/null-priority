"""Role-bound choices at the cast and activation proposal boundary."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.rules.activation.model import ActivationProposalRequest, ActivationProposalError
from quorune.rules.casting.model import CastProposalRequest, CastProposalError
from quorune.rules.casting.proposal import AnnouncementRole, bind_announcement


class AnnouncementRoleTests(unittest.TestCase):
    seats = ("A", "B", "C", "D")
    source = SimpleNamespace(ref="card:9", logical_object_id="object:42")

    def cast(self, **choices):
        return CastProposalRequest.from_submission("D", {"card": self.source.ref, **choices})

    def activation(self, **choices):
        return ActivationProposalRequest.from_submission(
            "D", {"source": self.source.ref, "ability": 2, **choices}
        )

    def begin(self, request, *steps):
        return AnnouncementRole.begin(request, self.source, "turn:8/decision:7", self.seats[:3], steps)

    def test_delegated_modes_then_controller_targets(self):
        request = self.cast(x=3)
        role = self.begin(request, ("modes", True), ("targets", False))
        self.assertEqual(role.prompt("D"), ("opponent", ("A", "B", "C")))
        self.assertIsNone(role.prompt("B"))
        selected = role.answer("D", role.cursor, self.seats, "opponent", "B")
        with self.assertRaises(ValueError):
            selected.answer("D", selected.cursor, self.seats, "modes", ["draw"])
        with self.assertRaises(ValueError):
            selected.answer("B", role.cursor, self.seats, "modes", ["draw"])
        modes = ["draw"]
        pending = selected.answer("B", selected.cursor, self.seats, "modes", modes)
        modes.clear()
        self.assertIsNone(pending.prompt("B"))
        self.assertEqual(pending.prompt("D"), ("targets", ()))
        completed = pending.answer("D", pending.cursor, self.seats, "targets", ["C"])
        result = completed.bind(request, self.source, role.checkpoint, self.seats)
        self.assertEqual(result.modes, ("draw",))
        self.assertEqual(result.response(), {"card": "card:9", "modes": ["draw"], "targets": ["C"], "x": 3})
        self.assertEqual(request.response(), {"card": "card:9", "x": 3})
        with self.assertRaises(ValueError):
            completed.bind(self.cast(x=4), self.source, role.checkpoint, self.seats)
        with self.assertRaises(ValueError):
            self.begin(self.cast(modes=["draw"]), ("modes", True))

    def test_activation_target_bound_to_living_nominee(self):
        request = self.activation()
        start = self.begin(request, ("targets", True))
        with self.assertRaises(ValueError):
            start.answer("D", start.cursor, ("A", "C", "D"), "opponent", "B")
        pending = start.answer("D", start.cursor, self.seats, "opponent", "B")
        for other in "ACD":
            self.assertIsNone(pending.prompt(other))
            with self.assertRaises(ValueError):
                pending.answer(other, pending.cursor, self.seats, "targets", ["D"])
        with self.assertRaises(ValueError):
            pending.answer("B", pending.cursor, ("A", "C", "D"), "targets", ["A"])
        with self.assertRaises(ValueError):
            self.begin(self.activation(targets=["A"]), ("targets", True))
        done = pending.answer("B", pending.cursor, self.seats, "targets", {"player": ["A"]})
        host = SimpleNamespace(active_seats=self.seats, pending_announcement=lambda *_: (done, done.checkpoint))
        bound = bind_announcement(host, request, self.source, ActivationProposalError)
        self.assertEqual(bound.response()["targets"], {"player": ["A"]})
        self.assertEqual(bound.ability_selector, 2)
        with self.assertRaises(ActivationProposalError):
            bind_announcement(host, request, SimpleNamespace(ref="card:9", logical_object_id="object:43"), ActivationProposalError)
        with self.assertRaises(ActivationProposalError):
            bind_announcement(host, self.activation(x=2), self.source, ActivationProposalError)

    def test_joint_order_and_replay_on_active_opponents_turn(self):
        for request, field in ((self.cast(), "modes"), (self.activation(), "targets")):
            def replay():
                start = self.begin(request, (field, False), (field, True))
                first = start.answer("D", start.cursor, self.seats, "opponent", "A")
                with self.assertRaises(ValueError):
                    first.answer("A", first.cursor, self.seats, field, ["B"])
                second = first.answer("D", first.cursor, self.seats, field, ["C"])
                with self.assertRaises(ValueError):
                    second.answer("D", second.cursor, self.seats, field, ["A"])
                done = second.answer("A", second.cursor, self.seats, field, ["B"])
                return done.bind(request, self.source, start.checkpoint, self.seats)
            result = replay()
            self.assertEqual(result.response()[field], ["C", "B"])
            self.assertEqual(result, replay())
            self.assertNotIn(field, request.response())

    def test_incomplete_stale_and_overlapping_groups_are_atomic(self):
        request = self.cast()
        role = AnnouncementRole.begin(request, self.source, "step", ("A",),
                                      (("targets", False), ("targets", True)))
        first = role.answer("D", role.cursor, self.seats, "targets", {"g": ["B"]})
        host = SimpleNamespace(active_seats=self.seats, pending_announcement=lambda *_: (first, "step"))
        with self.assertRaises(CastProposalError):
            bind_announcement(host, request, self.source, CastProposalError)
        with self.assertRaises(ValueError):
            first.answer("A", first.cursor, self.seats, "targets", {"g": ["A"]})
        done = first.answer("A", first.cursor, self.seats, "targets", {"h": ["C"]})
        with self.assertRaises(ValueError):
            done.bind(request, self.source, "new step", self.seats)
        bound = done.bind(request, self.source, "step", self.seats)
        self.assertEqual(bound.response()["targets"], {"g": ["B"], "h": ["C"]})
        self.assertEqual(request.response(), {"card": "card:9"})


class AnnouncedXTests(unittest.TestCase):
    def test_one_cast_x_across_price_and_targets(self):
        from quorune.rules.casting.proposal import _CastXBinding

        request = CastProposalRequest.from_submission("D", {"card": "card:9", "x": 3})
        quote = {"announced_target_x": 3, "announced_additional_x": 3}
        _CastXBinding.from_request(request).validate(quote)
        for field in quote:
            for altered in (2, 3.0, None):
                with self.assertRaises(CastProposalError):
                    _CastXBinding.from_request(request).validate({**quote, field: altered})
        with self.assertRaises(CastProposalError):
            _CastXBinding.from_request(replace(request, x_value=2))
        self.assertEqual(request.response()["x"], 3)

    def test_only_the_free_policy_forces_zero(self):
        from quorune.rules.casting.proposal import _CastXBinding

        paid = CastProposalRequest.from_submission("A", {"card": "spell", "x": 3})
        reduced = {"requirements": {"GENERIC": 0}, "announced_target_x": 3}
        _CastXBinding.from_request(paid).validate(reduced)
        with self.assertRaises(CastProposalError):
            _CastXBinding.from_request(paid).validate({"x_value_policy": "zero"})
        for response in ({"card": "spell"}, {"card": "spell", "x": 0}):
            free = CastProposalRequest.from_submission("A", response)
            _CastXBinding.from_request(free).validate({"x_value_policy": "zero", "announced_target_x": 0})

    def test_each_activation_owns_an_explicit_scalar(self):
        from quorune.activation_x import chosen_activation_x
        from quorune.rules.casting_additional_costs import AdditionalCostError, announced_cost_x

        ability = SimpleNamespace(chooses_activation_x=True, announced_x_minimum=0)
        first = ActivationProposalRequest.from_submission("D", {"source": "host", "x": 2})
        second = ActivationProposalRequest.from_submission("D", {"source": "host", "x": 5})
        for request, expected in ((second, 5), (first, 2)):
            self.assertEqual(chosen_activation_x(ability, request.response()), expected)
        for invalid in (True, 2.0, "2", -1):
            with self.assertRaises(ValueError):
                chosen_activation_x(ability, {"x": invalid})
            with self.assertRaises(AdditionalCostError):
                announced_cost_x(invalid)
        with self.assertRaises(ValueError):
            chosen_activation_x(ability, {})
        self.assertEqual(announced_cost_x(None), 0)
        ability.chooses_activation_x = False
        self.assertIsNone(chosen_activation_x(ability, {"x": 9}))
