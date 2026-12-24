import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.abilities import parse_activated_abilities
from quorune.activation_usage import ActivationLimit, begin_activation_usage, exhaust_begun_this_turn
from quorune.rules.activation.commit import _craft_exile_receipt
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import _bind_activation_role, _check_bound_choices
from quorune.rules.activation_costs import craft_materials
from quorune.rules.casting.proposal import AnnouncementRole


class ActivationTests(unittest.TestCase):
    def test_exhaust_seat(self):
        a, b = NS(stats={}), NS(stats={})
        begin_activation_usage(a, ActivationLimit.POWER_UP_ONCE, 3)
        self.assertFalse(exhaust_begun_this_turn(a, 3))
        begin_activation_usage(a, ActivationLimit.EXHAUST_ONCE, 3)
        self.assertTrue(exhaust_begun_this_turn(a, 3))
        self.assertFalse(exhaust_begun_this_turn(b, 3))
        self.assertFalse(exhaust_begun_this_turn(a, 4))
        with self.assertRaises(ValueError):
            exhaust_begun_this_turn(a, 2)

    def test_same_answers_changed_opponent(self):
        request = ActivationProposalRequest("B", "p1", ("battlefield",), "tap")
        source = NS(ref="p1", logical_object_id="old")
        seats = ("A", "B", "C", "D")
        def choose(seat):
            role = AnnouncementRole.begin(request, source, "one", ("A", "C"), (("targets", True),))
            role = role.answer("B", role.cursor, seats, "opponent", seat)
            return role.answer(seat, role.cursor, seats, "targets", ["D"])
        role = choose("A")
        host = NS(active_seats=seats, pending_announcement=lambda *_: (role, "one"))
        bound, original = _bind_activation_role(host, request, source)
        _check_bound_choices(host, source, request, bound, role=original)
        role = choose("C")
        self.assertEqual(bound, _bind_activation_role(host, request, source)[0])
        with self.assertRaises(ActivationProposalError):
            _check_bound_choices(host, source, request, bound, role=original)

    def test_craft(self):
        routes = parse_activated_abilities(card_name="Workshop", oracle_text="Craft with artifact and a creature {2}")
        ability = next(a for a in routes if a.ability_id == "craft_battlefield_graveyard")
        cards = {x: NS(object_id=x, logical_object_id=x, zone="exile", is_token=False) for x in "ab"}
        host = NS(_resolve_object=lambda actor, ref, **kw: cards[ref])
        def bind(refs):
            return craft_materials(host, "A", NS(object_id="s"), ability, {"cost_cards": refs})
        with patch("quorune.rules.activation_costs.activation_choice_candidates",
                   side_effect=lambda h, a, s, choice: ["a" if choice.zone == "battlefield" else "b"]):
            pinned = bind(["a", "b"])
            for refs in (["b", "a"], ["a", "a"], ["a"]):
                with self.assertRaises(ActivationProposalError):
                    bind(refs)
            cards["a"].logical_object_id = "new"
            self.assertNotEqual(pinned, bind(["a", "b"]))
        cards["b"].is_token = True
        self.assertEqual([{"object_id": "a", "logical_object_id": "new"}],
                         _craft_exile_receipt(cards, pinned, ["a", "b"]))
        with self.assertRaises(ActivationProposalError):
            _craft_exile_receipt(cards, pinned, ["b", "a"])
        cards["a"].zone = "graveyard"
        self.assertEqual([], _craft_exile_receipt(cards, pinned, ["a", "b"]))
