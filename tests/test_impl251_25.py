"""Joint announcements use one X per payment witness, including in previews."""

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
import test_ordered_x_modal as modal
import test_announced_x_pitch_alternatives as shoal
from quorune.announced_damage import (
    DamageAllocationSpec, VariableDamageAllocationSpec,
)
from quorune.public_alternative_costs import ANNOUNCED_X_PITCH_POLICY
from quorune.rules.announced_x_ordered_modes import ordered_x_modal_schema
from quorune.rules.casting.additional_zone_costs import ANNOUNCED_PITCH_X
from quorune.rules.casting.costs import _announcement_for_payment, _bind_payment_allocation
from quorune.rules.casting.target_cardinality import bind_target_count_option


def pitch(value):
    return {"x_value_policy": ANNOUNCED_X_PITCH_POLICY, ANNOUNCED_PITCH_X: value}


class PaymentAnnouncementTests(unittest.TestCase):
    def test_modal_quote_binds_each_payment_independently(self):
        program = SimpleNamespace(target_schema=ordered_x_modal_schema(), cost_schema={})
        request = {}
        for value in (2, 0, 1, 2):
            option = pitch(value)
            branch = _announcement_for_payment(option, request, hint=True)
            preview = bind_target_count_option(
                program, option, branch, has_mana_x=True, target_limit=8, hint=True,
            )
            committed = bind_target_count_option(
                program, option, {"x": value}, has_mana_x=True, target_limit=8, hint=False,
            )
            self.assertEqual(preview, committed)
            groups = preview["target_schema"]["modes"]
            self.assertEqual(value, groups[modal.CREATURE]["groups"][0]["mana_value_max"])
            self.assertEqual({}, request)
        self.assertIs(request, _announcement_for_payment({}, request, hint=True))

    def test_stale_or_malformed_witness_never_supplies_x(self):
        for bad in (None, -1, True, "1", 1.0):
            self.assertIsNone(_announcement_for_payment(pitch(bad), {}, hint=True))
        self.assertIsNone(_announcement_for_payment(pitch(1), {}, hint=False))
        for hint in (True, False):
            for bad in (0, 2, True, "1", 1.0):
                self.assertIsNone(_announcement_for_payment(pitch(1), {"x": bad}, hint=hint))
            self.assertEqual({"x": 0}, _announcement_for_payment(pitch(0), {"x": 0}, hint=hint))

    def test_distribution_cannot_borrow_a_different_payment_total(self):
        host = SimpleNamespace(state=SimpleNamespace(cards={}, players=list("ABCD")))
        schema = {"damage_allocation": VariableDamageAllocationSpec().to_dict(), "groups": [{"max": 0}]}
        for value in (1, 2):
            option = pitch(value)
            response = _announcement_for_payment(option, {}, hint=True)
            bound = _bind_payment_allocation(
                host, "A", None, schema, option, response, hint=True, has_x=True,
            )["target_schema"]
            self.assertEqual(value, bound["groups"][0]["max"])
            allocation = DamageAllocationSpec.from_dict(bound["damage_allocation"])
            split = {"B": 1, "D": 1}
            if value == 1:
                with self.assertRaises(ValueError):
                    allocation.announce(tuple(split), split)
            else:
                self.assertEqual([1, 1], allocation.announce(tuple(split), split)["shares"])
        self.assertEqual(0, schema["groups"][0]["max"])


class CoupledCastTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(modal.OrderedXModalNativeTests.setUpClass.__func__)
    world = modal.OrderedXModalNativeTests.world
    start = modal.OrderedXModalNativeTests.start
    command = modal.OrderedXModalNativeTests.command
    reject = modal.OrderedXModalNativeTests.reject
    private = modal.OrderedXModalNativeTests.private

    def test_later_x_enables_both_exile_modes_and_rejects_stale_pair(self):
        game, source, hidden = self.world(2512501)
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        cards = [self.add(game.engine, "Generic Bound Plains", seat=seat, zone="graveyard", ref=f"grave-{seat}")
                 for seat in ("C", "D")]
        self.start(game, mana={"C": 4})
        command = self.command(
            game, source, 2, [modal.CREATURE, modal.GRAVEYARD],
            modal.targets(mode_3=(victim.ref,), mode_4=tuple(card.ref for card in cards)),
        )
        self.reject(game, "A", {**command, "x": 1})
        self.reject(game, "A", {**command, "x": 3})
        self.private(game, hidden.ref, "D")
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.stack[-1].x_value)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card in (victim, *cards):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        self.private(game, hidden.ref, "D")
        self.replay(game, load=True)

    def test_free_alternative_cannot_borrow_paid_x(self):
        game, source, hidden = self.world(2512502)
        giver = self.add(game.engine, "Omniscience")
        self.assert_closed(game, giver)
        grave = self.add(game.engine, "Generic Bound Plains", seat="C", zone="graveyard")
        self.start(game, mana={})
        option, = self.action(game, "A", source)["cost_options"]
        command = self.command(game, source, 0, [modal.SCRY, modal.GRAVEYARD],
                               modal.targets(mode_2=("D",), mode_4=()))
        command["cost_option"] = option["id"]
        for invalid in (1, False, "0", 0.5):
            self.reject(game, "A", {**command, "x": invalid})
        self.reject(game, "A", {**command, "targets": modal.targets(mode_2=("D",), mode_4=(grave.ref,))})
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.private(game, hidden.ref, "D")
        self.replay(game, load=True)


class PaymentObjectTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(shoal.AnnouncedXPitchAlternativeTests.setUpClass.__func__)
    _options = shoal.AnnouncedXPitchAlternativeTests._options
    _pitch = shoal.AnnouncedXPitchAlternativeTests._pitch
    _cast = shoal.AnnouncedXPitchAlternativeTests._cast
    reject = modal.OrderedXModalNativeTests.reject
    private = modal.OrderedXModalNativeTests.private

    def test_payment_reference_must_match_quoted_x_before_cast(self):
        game = self.session(2512503)
        source = self.add(game.engine, "Blazing Shoal", zone="hand")
        zero = self.add(game.engine, "Kobolds of Kher Keep", zone="hand", ref="hidden-zero-25125")
        one = self.add(game.engine, "Lightning Bolt", zone="hand", ref="hidden-one-25125")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={})
        self.checkpoint(game)
        action, options = self._options(game, source)
        self.assertEqual({0, 1}, set(options))
        command = self._pitch(action, options[1], 1, one, [target.ref])
        self.reject(game, "A", {**command, "exile_cards": [zero.ref]})
        self.reject(game, "A", {**command, "cost_option": options[0]["id"]})
        self.reject(game, "A", {**command, "targets": ["B"]})
        self.private(game, one.ref, "A")
        self._cast(game, command, source, 1)
        self.assertEqual("exile", game.state.cards[one.object_id].zone)
        self.assertEqual("hand", game.state.cards[zero.object_id].zone)
        self.private(game, zero.ref, "A")
        self.replay(game, load=True)
