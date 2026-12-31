"""Composition tests use typed abilities only and no deck or card identity checks."""
from types import SimpleNamespace
from unittest import TestCase

from quorune.local_ai_event_links import event_links
from quorune.local_ai_next import NextPilot
from quorune.local_ai_recycle import _payoffs, recycle
from quorune.local_ai_scoring import Candidate
from test_local_ai import creature, decision, position


def extract(event, effects, *, condition=None, ability=None, targets=None):
    handlers = () if ability is None else ({"handler_id": "activation.catalog.pinned.v1", "ability": ability},)
    program = SimpleNamespace(event=event, active_zone="battlefield", event_condition=condition,
                              handlers=handlers, effects=effects, target_schema=targets)
    tags = {}
    event_links(program, tags)
    return tags


class LinkedEvents(TestCase):
    def setUp(self):
        self.obs = position()
        self.players = self.obs["state"]["players"]
        self.source = dict(id="source", t="Artifact", forecast={"a": {"sacrifice_outlet": True}})
        self.body = creature("body", 1, 1, colors=["B"], forecast={"ability:use": {
            "return_price": (("B", 1), ("GENERIC", 1))}})
        self.engine = dict(id="rewards", t="Enchantment", forecast={
            "d": {"payoffs": (("dies", (), "loss", 1),)},
            "e": {"payoffs": (("return", ("B",), "damage", 1),)},
        })
        self.players["A"].update(life=15, mana={"B": 2}, bf=[self.source, self.body, self.engine])
        for other in ("B", "C"):
            self.players[other].update(life=3, bf=[])
        self.offer = Candidate(dict(id="convert", action="activate", source="source"), {"cost_cards": ["body"]}, {})

    def board(self):
        board = NextPilot().history.read(self.obs, decision("priority", ["pass"]), True)
        board.reserve_prices = {}
        return board

    def plan(self):
        board = self.board()
        return recycle(board, self.offer, board.cards["source"], self.source["forecast"]["a"])

    def test_repeat_requires_typed_unconditional_reentry_in_exchange_for_mana(self):
        move = dict(op="self_zone_move", origin="graveyard", destination="battlefield", source_form="card")
        ability = dict(zones=["graveyard"], mana={"B": 1, "GENERIC": 2})
        self.assertEqual({"B": 1, "GENERIC": 2}, dict(extract("activate", [move], ability=ability)["return_price"]))
        for change in ({"tap_source": True}, {"mana": {}}, {"activation_conditions": [{}]},
                       {"zones": ["hand"]}, {"life_payment": 1}, {"sacrifice_source": True}):
            self.assertNotIn("return_price", extract("activate", [move], ability={**ability, **change}))
        self.assertFalse(extract("activate", [{**move, "destination": "hand"}], ability=ability))

    def test_mixed_event_subscriptions_ignore_wrong_player_and_unknown_restrictions(self):
        owner = dict(field="owner", op="eq", value="$source.controller")
        note = dict(event_subscriptions=[
            dict(event="card.leave_graveyard.lookback.v1", condition=owner),
            dict(event="creature.dies", condition=dict(field="card", op="ne", value="$source.ref")),
            dict(event="creature.enter", condition=dict(field="controller", op="ne", value="$source.controller")),
            dict(event="permanent.enter", condition={"unmodeled": True}),
        ])
        ops = [dict(op="damage_fixed_set", amount=1, groups=[dict(kind="players", relation="opponents")])]
        tags = extract("card.leave_graveyard.lookback.v1", ops, condition=note)
        self.assertEqual((("leave", (), "damage", 1), ("dies", (), "damage", 1)), tags["payoffs"])
        self.assertFalse(extract("creature.dies", ops, condition=owner, targets={"count": 1}))

    def test_available_color_return_and_all_rivals_matter(self):
        self.assertGreater(self.plan()[0], 300)
        self.players["C"]["life"] = 10
        self.assertLess(self.plan()[0], 300)
        self.body["colors"] = ["R"]
        self.assertIsNone(self.plan())
        self.body["colors"] = ["B"]
        self.players["A"]["mana"] = {"R": 2}
        self.assertIsNone(self.plan())

    def test_selective_suppression_and_prevention_are_distinct(self):
        self.players["B"]["bf"].append(dict(id="prevent", forecast={"a": {"prevent_half": True}}))
        board = self.board()
        death, entry = _payoffs(board, self.body)
        self.assertEqual((1, 1, 0, 1), (death["B"], death["C"], entry["B"], entry["C"]))
        self.engine["forecast"]["stop"] = {"silences_entry": True}
        self.assertIsNone(self.plan())
        death, entry = _payoffs(self.board(), self.body)
        self.assertEqual((1, 1, 0, 0), (death["B"], death["C"], entry["B"], entry["C"]))

    def test_do_not_plan_to_recover_a_token_or_an_opponents_card(self):
        self.body["tok"] = 1
        self.assertIsNone(self.plan())
        self.body.update(tok=0, owner="C")
        self.assertIsNone(self.plan())

    def test_never_stack_mutually_dependent_steps_or_forecast_an_unbounded_loop(self):
        self.obs["state"]["stack"] = [dict(id="pending", ctl="A")]
        self.assertIsNone(self.plan())
        self.obs["state"]["stack"] = []
        self.players["A"]["mana"] = {"B": 30}
        self.players["B"]["life"] = self.players["C"]["life"] = 10
        self.assertIsNone(self.plan())
