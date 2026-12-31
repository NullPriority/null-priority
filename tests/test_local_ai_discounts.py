"""A released cast can make a second ordinary offer affordable this turn."""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.local_ai import Budget
from quorune.local_ai_budget import resources
from quorune.local_ai_discounts import after_instant_or_sorcery, discounted_pairs
from quorune.local_ai_features import _read
from quorune.local_ai_horizon import available_payments
from quorune.local_ai_next import NextPilot
from quorune.local_ai_planning import Play
from quorune.local_ai_scoring import Candidate
from quorune.self_cast_reductions import (
    CastReductionMetric, CastReductionMetricKind, CastReductionTurnFact,
    SelfSpellCostReductionSpec, SelfSpellCostReductionTerm,
)
from test_local_ai import choose, creature, decision, position
from test_local_ai_horizon import land
from test_local_ai_policy import issue, spell


def rule(fact=CastReductionTurnFact.CONTROLLER_CAST_INSTANT_OR_SORCERY):
    metric = CastReductionMetric(kind=CastReductionMetricKind.TURN_FACT, turn_fact=fact)
    term = SelfSpellCostReductionTerm((("GENERIC", 2), ("U", 1)), metric)
    handler = dict(handler_id="modification.cast-cost.self-public.v1", schema_version=1, event="cast.cost.modify",
                   reduction=SelfSpellCostReductionSpec((term,)).to_dict())
    return SimpleNamespace(event="cast.cost.modify", active_zone="all", provenance={"face_id": "front"},
                           handlers=[handler], effects=[], target_schema={}, event_condition=None)


def offered(ref, cost, generic, blue):
    action = issue(ref, price={"GENERIC": generic, "U": blue})
    action.update(cost=cost, **{"from": "hand"})
    action["cost_options"][0]["kind"] = "mana"
    return action


class HeldDiscountTests(TestCase):
    def setUp(self):
        self.view = position()
        state = self.view["state"]
        del state["players"]["C"]
        state["turn"].update(step="main", phase="precombat_main")
        state["players"]["B"].update(life=20, bf=[])
        self.lands = [land(f"l{i}", c) for i, c in enumerate("UUURR")]
        self.cheap = spell("first", "{2}{U}", 3, {"draw": 2})
        self.body = creature("later", 4, 4, k=["flying"], m="{3}{U}{U}", mv=5,
                             forecast={"s": {"after_instant_sorcery": {"GENERIC": 2, "U": 1}}})
        state["players"]["A"].update(life=20, hand=[self.body, self.cheap], bf=self.lands)
        self.later = offered("later", "{3}{U}{U}", 3, 2)
        self.first = offered("first", "{2}{U}", 2, 1)

    def picks(self, *, native=True, horizon=True):
        req = decision("priority", ["pass", self.later, self.first])
        before = deepcopy((self.view, req))
        pilot = NextPilot(native=native, look_ahead=horizon)
        move = choose(pilot, self.view, req)
        self.assertEqual(before, (self.view, req))
        self.assertFalse(move.automatic_fallback)
        return move.action_id, pilot.last_metrics["plans"]

    def pairs(self, *, expansions=80):
        req = decision("priority", ["pass", self.later, self.first])
        board = NextPilot().history.read(self.view, req, True)
        offers = [Play.describe(board, (20, Candidate(o, {"cost_option": "normal"}, {}), ""))
                  for o in (self.later, self.first)]
        prices = {id(p): p.price for p in offers}
        budget = Budget(200, expansions, lambda: False, False)
        lines = list(discounted_pairs(board, offers, prices, resources(board), budget))
        return [([p.candidate.action["card"] for p in plan], price) for plan, ordered, price in lines
                if ordered and available_payments(board, plan, price) is not None]

    def test_closed_descriptor_exports_quantities_only(self):
        self.assertEqual({"after_instant_sorcery": {"GENERIC": 2, "U": 1}}, _read(rule()))
        self.assertIsNone(after_instant_or_sorcery(rule(CastReductionTurnFact.CONTROLLER_TURN)))
        for change in ({"active_zone": "battlefield"}, {"provenance": {"face_id": "back"}},
                       {"provenance": {}}, {"provenance": {"face_id": "alternate"}},
                       {"event": "spell.cast"}, {"handlers": [rule().handlers[0]] * 2}):
            program = rule()
            vars(program).update(change)
            self.assertIsNone(after_instant_or_sorcery(program))
        program = rule()
        terms = program.handlers[0]["reduction"]["terms"]
        terms.append(terms[0])
        self.assertIsNone(after_instant_or_sorcery(program))
        program = rule()
        program.handlers[0]["schema_version"] = 2
        self.assertIsNone(after_instant_or_sorcery(program))

    def test_only_the_first_granted_spell_is_issued_and_type_matters(self):
        self.assertEqual(["first", "later"], self.pairs()[0][0])
        for native in (False, True):
            self.assertEqual(("first", 1), self.picks(native=native))
        self.assertEqual(("later", 0), self.picks(horizon=False))
        self.cheap["t"] = "Sorcery"
        self.assertEqual(("first", 1), self.picks())
        self.cheap["t"] = "Enchantment"
        self.assertEqual(("later", 0), self.picks())
        self.cheap["t"] = "Instant"
        self.body["forecast"].clear()
        self.assertEqual(("later", 0), self.picks())

    def test_native_fixed_price_shortlist_cannot_prune_the_discounted_order(self):
        self.view["state"]["players"]["A"]["hand"].append(creature("spare", 1, 1, m="{1}", mv=1))
        request = decision("priority", ["pass", offered("spare", "{1}", 1, 0), self.later, self.first])

        def fixed_only(board, offers, prices, budget, planner):
            by_id = {p.candidate.action["card"]: p for p in offers}
            return [(by_id["spare"], by_id["first"])]

        with patch("quorune.local_ai_native.rank", side_effect=fixed_only) as rank:
            pilot = NextPilot()
            answer = choose(pilot, self.view, request)
            rank.assert_called_once()
            self.assertEqual("first", answer.action_id)
            self.assertEqual(2, pilot.last_metrics["plans"])

    def test_pair_needs_colored_mana_after_paying_for_the_first_cast(self):
        self.cheap["m"] = "{1}{U}{U}"
        self.first = offered("first", "{1}{U}{U}", 1, 2)
        self.lands[2] = land("l2", "R")
        self.assertEqual([], self.pairs())
        self.lands[2] = land("l2", "R", "U")
        self.assertEqual([(["first", "later"], Counter(GENERIC=2, U=3))], self.pairs())
        self.assertEqual([], self.pairs(expansions=0))
        self.lands.extend(land(f"add{i}", "U") for i in range(3))
        self.assertEqual([], self.pairs())  # The unmodified pair already fits.

    def test_reject_a_spent_discount_or_opaque_price(self):
        for fields in ({"GENERIC": 2}, {"W": 1, "GENERIC": 2}, {"U": True, "GENERIC": 2}):
            self.body["forecast"]["s"]["after_instant_sorcery"] = fields
            self.assertEqual([], self.pairs())
        self.body["forecast"]["s"]["after_instant_sorcery"] = {"GENERIC": 2, "U": 1}
        self.lands[0]["forecast"] = {"tax": {"trigger": "cast.cost.modify"}}
        self.assertEqual([], self.pairs())
        self.lands[0].pop("forecast")
        self.later["cost_options"][0]["requirements"] = {"GENERIC": 2, "U": 2}
        self.assertEqual([], self.pairs())
        self.later = offered("later", "{3}{U}{U}", 3, 2)
        self.first["cost_options"][0]["kind"] = "alternative"
        self.assertEqual([], self.pairs())
