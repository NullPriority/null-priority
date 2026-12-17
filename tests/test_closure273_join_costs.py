import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.rules import named_card_copy as copies
from quorune.rules.casting.costs import _announcement_for_payment, _apply_payment_mechanics
from quorune.rules.casting.disturb_costs import cast_view_zone_permission
from quorune.rules.casting.face_queries import candidate_zone_cast_permission
from quorune.public_alternative_costs import ANNOUNCED_X_PITCH_POLICY


class JoinedCosts(unittest.TestCase):
    def test_delve_budget_and_identity(self):
        cards = {ref: NS(ref=ref, zone="graveyard", owner=seat, object_id=ref,
                         logical_object_id="inc-" + ref) for ref, seat in zip("abcd", "AAAB")}
        host = NS(state=NS(players={"A": NS(zones={"graveyard": list(cards)})}, cards=cards))
        def plan(refs, generic):
            option = {"requirements": {"GENERIC": generic, "B": 1}, "kind": "alternate"}
            payment = _apply_payment_mechanics(host, "A", option, [{"kind": "delve"}],
                {"delve_cards": list(refs)}, hint=False, spend_context=None)
            return option if payment is not None else None

        for bad in ("aa", "ad", "abc"):
            self.assertIsNone(plan(bad, 2))
        self.assertIsNone(plan("a", 0))
        self.assertTrue(all(card.zone == "graveyard" for card in cards.values()))
        paid = plan("ab", 2)
        self.assertEqual(0, paid["requirements"]["GENERIC"])
        self.assertEqual(1, paid["requirements"]["B"])
        self.assertEqual(paid, plan("ab", 2))

    def test_pitch_previews_bind_chosen_object(self):
        host = NS(state=NS(players={"A": NS(zones={"hand": ["one"]})},
                           cards={"one": NS(ref="known")}),
                  _effective_card_data=lambda card: {"mana_value": 1})
        request = {"exile_cards": ["known"]}
        def branch(x):
            return _announcement_for_payment(
                {"announced_pitch_x": x, "x_value_policy": ANNOUNCED_X_PITCH_POLICY},
                request, hint=True, host=host, seat="A")
        self.assertIsNone(branch(2))
        self.assertEqual({**request, "x": 1}, branch(1))
        request["exile_cards"] = ["foreign"]
        self.assertIsNone(branch(1))

    def test_exile_requires_live_view_and_result(self):
        card = NS(zone="exile", object_id="card", logical_object_id="v1", face_down=True,
                  known_to={"A"}, revealed_to=set(), annotations={}, active_face="Front", owner="A")
        host = NS(state=NS(cards={"card": card}),
                  _compiled_zone_cast_permission=lambda actor, view: view.active_face == "Back")
        view = NS(**{**vars(card), "active_face": "Back", "face_down": False})
        with patch("quorune.preparation.preparation_cast_permission", return_value=False), \
                patch("quorune.adventure.adventure_cast_permission", return_value=False):
            self.assertFalse(cast_view_zone_permission(host, "A", card))
            self.assertTrue(cast_view_zone_permission(host, "A", view))
            for actor in "BCD":
                self.assertFalse(candidate_zone_cast_permission(host, actor, view))
            card.known_to.clear()
            self.assertFalse(cast_view_zone_permission(host, "A", view))

    def test_copy_face_price_identity(self):
        card = NS(ref="copy", printed_name="Original")
        host = NS(card_record=lambda c: NS(layout="modal_dfc"))
        origin = copies.CopyCastOrigin.EXILE
        offer = NS(to_dict=lambda **kw: {"label": "Cast", "cost_options": [{"id": "paid"}]})
        with patch("quorune.rules.casting.face_queries.offered_cast_methods",
                   return_value=((None, "Front"), (None, "Back"))), patch(
                "quorune.rules.casting.proposal.build_cast_offer", return_value=NS(offer=offer)):
            pairs = copies._option_pairs(host, "A", card, origin)
        options = tuple(option for option, _ in pairs)
        self.assertEqual(["Front", "Back"], [option["face"] for option in options])
        self.assertNotEqual(options[0]["id"], options[1]["id"])
        intent = NS(options_fingerprint=copies.discover_options_fingerprint(options),
                    response={"cost_option": options[1]["id"], "face": "Back"})
        self.assertEqual("paid", copies._selected_price(intent, pairs))
        intent.response["face"] = "Front"
        with self.assertRaises(copies.GameRuleError):
            copies._selected_price(intent, pairs)

    def test_affinity_before_final_floor(self):
        from quorune.rules.casting.costs import _finish_mana_total
        option = {"kind": "alternate", "requirements": {"GENERIC": 3, "B": 1}}
        def reduce(host, seat, option, mechanic):
            option["requirements"]["GENERIC"] -= 3
        mechanics = ({"kind": "affinity"}, {"kind": "delve"})
        with patch("quorune.rules.casting.costs._apply_affinity", side_effect=reduce):
            remaining = _finish_mana_total(None, "A", option, mechanics, 3)
        self.assertEqual(({"kind": "delve"},), remaining)
        self.assertEqual({"GENERIC": 2, "B": 1}, option["requirements"])
