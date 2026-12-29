"""Mana designations use this player's own supplies and only issued identifiers."""
from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase

from quorune.entry_designations import EXCLUDED_COLOR_ENTRY_HANDLER_ID
from quorune.local_ai import LocalPilot
from quorune.local_ai_next import NextPilot
from quorune.projection_decisions import _present_library_bounds
from quorune.local_ai_resources import choose_land_pair
from test_local_ai import choose, decision, position


class ResourcePlanTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.obs["deck_profile"] = {"colors": {"R": 44, "B": 16}}
        self.me = self.obs["state"]["players"]["A"]
        self.pilot = NextPilot()

    def land(self, ref):
        return dict(id=ref, t="Land", incarnation=1, produced_mana=list("WUBRG"),
                    forecast={"static": {"designated_mana": True, "fixed_colors": ("U",)}})

    def pick(self, ref, legal="BR"):
        self.me["hand"] = [self.land(ref)]
        prefix = f"{EXCLUDED_COLOR_ENTRY_HANDLER_ID}:{ref}:public:1:"
        options = [dict(id=prefix + c, source=ref) for c in "BR"]
        options.append(dict(id=prefix + "G", source="different"))
        schema = {"replacement": {"legal_values": [prefix + c for c in legal]}}
        req = decision("replacement.order", [dict(id="choose", action="choose", choice_schema=schema)],
                       options=options)
        original = deepcopy(self.obs)
        answer = choose(self.pilot, self.obs, req)
        self.assertEqual(self.obs, original)
        self.assertFalse(answer.automatic_fallback)
        self.assertIn(answer.choices["replacement"], schema["replacement"]["legal_values"])
        return answer.choices["replacement"].split(":")[-1]

    def test_prefer_breadth_after_covering_the_dominant_color(self):
        self.assertEqual("R", self.pick("land1"))
        self.me["bf"].append(self.land("land1"))
        self.assertEqual("B", self.pick("land2"))
        self.assertEqual(list("WUBRG"), self.me["bf"][-1]["produced_mana"])
        self.me["bf"].pop()
        self.assertEqual("R", self.pick("land3"))
        self.assertFalse(self.pilot.history.chosen_colors)

    def test_rejected_choice_different_game_and_blink_are_not_confirmation(self):
        for change in ("retry", "blink", "game"):
            with self.subTest(change=change):
                self.setUp()
                self.assertEqual("R", self.pick("src"))
                self.me["bf"].append(self.land("src"))
                if change == "retry":
                    self.obs["retry"] = {"attempt": 2}
                elif change == "blink":
                    self.pick("other")
                    self.me["bf"][-1]["incarnation"] += 1
                else:
                    self.obs["state"]["game"]["id"] = "new"
                self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)
                self.assertNotIn("src", self.pilot.history.chosen_colors)

    def test_fresh_connection_recovers_only_visible_designations(self):
        self.me["bf"].append({**self.land("src"), "chosen_color": "R"})
        self.assertEqual("B", self.pick("another"))
        self.me["bf"][-1]["chosen_color"] = "B"
        self.assertEqual("R", self.pick("third"))

    def test_reverse_profile_and_constrained_menu(self):
        self.obs["deck_profile"]["colors"] = {"B": 44, "R": 16}
        self.assertEqual("B", self.pick("src"))
        self.assertEqual("R", self.pick("other", "R"))

    def test_required_shared_subtype_compares_legal_pairs_and_declines_a_second_if_needed(self):
        board = SimpleNamespace(kind="semantic.search", color_need=lambda color: int(color == "R"),
                                cards={ref: {"produced_mana": [c]} for ref, c in zip("abcd", "GRGR")})
        pair = dict(kind="shared_land_type", land_types=dict(a=["x"], b=["y"], c=["x"], d=["y"]))
        rule = dict(field="search_cards", minimum=0, maximum=2, legal_refs=list("abcd"), pair_constraint=pair)
        options = [dict(value=k) for k in "abcd"]
        field = dict(name="search_cards", control="refs", options=options)
        candidate = SimpleNamespace(action=dict(choice_schema=rule, form={"fields": [field]}),
                                    choices={"search_cards": ["a", "b"]})
        choose_land_pair(board, candidate)
        self.assertEqual(["b", "d"], candidate.choices["search_cards"])
        options[-1]["available"] = False
        choose_land_pair(board, candidate)
        self.assertEqual(["a", "c"], candidate.choices["search_cards"])
        options[-2]["available"] = False
        candidate.choices["search_cards"] = ["a", "b"]
        choose_land_pair(board, candidate)
        self.assertEqual(["a"], candidate.choices["search_cards"])


class LibraryDestinations(TestCase):
    def setUp(self):
        self.obs = position()
        self.obs["state"]["players"]["A"]["bf"] = [{"id": str(i), "t": "Land"} for i in range(6)]
        self.ctx = dict(operation="fixed_library_selection", preview_cards=[
            dict(id="x", t="Creature", p=2, q=3, mv=2),
            dict(id="y", t="Creature", p=7, q=7, mv=5),
            dict(id="z", t="Land"),
        ])

    def request(self, destination, eligible, flipped, *, minimum=0, cap=None):
        groups = {destination: {"order": "selection_order"}, "bottom": {"order": "bottom_to_top"}}
        if flipped:
            groups = dict(reversed(groups.items()))
        schema = dict(field="cards", shape="ordered_partition", legal_refs=["x", "y", "z"], partitions=groups)
        req = decision("semantic.choice", [dict(id="choose", action="choose", choice_schema=schema)], **self.ctx)
        effect = dict(op=self.ctx["operation"], _choice_actor="A", _effective_minimum=minimum,
                      _effective_maximum=1, selection_policy="one_matching", _eligible_groups=[eligible])
        if cap is not None:
            effect.update(_looked_mana_values={"x": 2, "y": 5, "z": 0}, total_mana_value_max=cap)
        _present_library_bounds(SimpleNamespace(continuation={"effect": effect}), "A", req["legal_actions"][0]["form"])
        return req

    def test_issued_destination_precedes_the_remainder_for_all_levels(self):
        for target in ("hand", "battlefield", "top"):
            for flipped in (False, True):
                for eligible in ([], ["x"], ["z"]):
                    req = self.request(target, eligible, flipped)
                    for pilot in (LocalPilot(difficulty=1), LocalPilot(), NextPilot()):
                        with self.subTest(target=target, reversed=flipped, eligible=eligible, pilot=pilot.implementation_id):
                            original = deepcopy(req)
                            result = choose(pilot, self.obs, req).choices["cards"]
                            self.assertEqual(original, req)
                            self.assertEqual(eligible, result[target])
                            self.assertCountEqual(list("xyz"), result[target] + result["bottom"])

    def test_sorted_transport_and_retry_do_not_move_an_ineligible_card_to_hand(self):
        for eligible in (["x"], ["y"], []):
            req = self.request("hand", eligible, False)
            req = json.loads(json.dumps(req, sort_keys=True))
            original = deepcopy(req)
            for retry in (False, True):
                packet = {**self.obs, "retry": {"attempt": 2}} if retry else self.obs
                result = choose(NextPilot(), packet, req).choices["cards"]
                self.assertEqual(eligible, result["hand"])
                self.assertEqual(original, req)
                self.assertCountEqual(list("xyz"), result["hand"] + result["bottom"])

    def test_costed_choice_respects_the_budget_even_in_an_ordered_transport(self):
        req = self.request("hand", ["x", "y"], False, minimum=1, cap=2)
        req = json.loads(json.dumps(req, sort_keys=True))
        selected = choose(NextPilot(), self.obs, req).choices["cards"]
        self.assertEqual(["x"], selected["hand"])
        self.assertCountEqual(["y", "z"], selected["bottom"])
