"""Development plans must depend on available resources, payoffs and actual prices."""
from unittest import TestCase

from quorune.local_ai_development import can_cash_attachment, entry_size, resource_value
from quorune.local_ai_lines import _equipment_price, _price
from quorune.local_ai_next import NextPilot
from quorune.local_ai_planning import Play
from quorune.local_ai_scoring import Candidate
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


class DevelopmentTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        del self.state["players"]["C"]
        self.me = self.state["players"]["A"]
        self.me["life"] = 20
        self.state["turn"].update(step="main", phase="precombat_main")
        self.pilot = NextPilot()

    def board(self):
        return self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)

    def test_grow_before_committing_zero_toughness_body(self):
        body = creature("x", 0, 0, mv=2, m="{X}{U}{G}",
                        forecast={"static": {"x_counters": 1, "counter_offset": 0}})
        self.me["hand"] = [body]
        self.me["mana"] = {"U": 1, "G": 1}
        x = {"x": {"type": "integer", "minimum": 0, "maximum": 0}}
        offer = issue("x", price={"U": 1, "G": 1}, fields=x)
        self.assertEqual("pass", choose(self.pilot, self.obs, decision("priority", ["pass", offer])).action_id)
        x["x"]["maximum"] = 3
        self.me["mana"]["G"] = 4
        reply = choose(self.pilot, self.obs, decision("priority", ["pass", offer]))
        self.assertEqual(("x", 3), (reply.action_id, reply.choices["x"]))
        self.me["bf"].append(creature("buff", 3, 3, forecast={"entry": {"entry_power": True}}))
        self.assertEqual(6, entry_size(self.board(), body, 3))

    def test_preserve_cantrip_for_affordable_next_turn_trigger_only_with_known_drop(self):
        self.me["bf"] = [dict(id=f"land{i}", t="Land", produced_mana=["U"]) for i in range(3)]
        draw = spell("look", "{U}", 1, {"draw": 1})
        engine = creature("payoff", 2, 2, mv=4, m="{2}{U}{U}", effects={"reward": {"create_token": 1}},
                          forecast={"reward": {"own_cast": True, "trigger": "spell.cast", "cast_types": ["instant"]}})
        self.me["hand"] = [engine, draw, {"id": "drop", "t": "Land", "produced_mana": ["U"]}]
        candidate = Candidate(issue("look"), {}, {"draw": 1})
        self.assertLess(resource_value(self.board(), candidate, draw, candidate.effects)[0], 0)
        self.me["hand"].pop()
        self.assertEqual(0, resource_value(self.board(), candidate, draw, candidate.effects)[0])

    def test_land_life_payment_needs_both_a_play_and_a_safe_margin(self):
        self.me["bf"] = []
        land = dict(id="land", t="Land", produced_mana=["W"], forecast={"entry": {"enters_tapped": True}})
        action = dict(id="drop", action="play_land", card="land", choice_schema={
            "pay_life": {"default": False, "life": 2, "type": "boolean", "effect": "enters untapped"},
        })
        self.me["hand"] = [land]
        req = decision("priority", ["pass", action])
        self.assertFalse(choose(self.pilot, self.obs, req).choices["pay_life"])
        self.me["hand"].append(creature("cheap", 1, 2, m="{W}", mv=1))
        self.assertTrue(choose(self.pilot, self.obs, req).choices["pay_life"])
        self.me["life"] = 3
        self.assertFalse(choose(self.pilot, self.obs, req).choices["pay_life"])

    def test_equipment_plan_prices_only_the_generic_discount(self):
        self.me["hand"] = [creature("maker", 2, 2, mv=2, forecast={"static": {"equip_adjustment": -3}})]
        self.me["bf"].append({"id": "gear", "t": "Artifact — Equipment", "mv": 1})
        board = self.board()
        reducer = Candidate(issue("maker", price={"GENERIC": 1, "W": 1}), {"cost_option": "normal"}, {})
        equip = Candidate(dict(id="equip", action="activate", source="gear",
                               cost_summary={"m": {"GENERIC": 2, "U": 1}}), {"targets": {"t": ["a"]}}, {"attach": 1})
        line = [Play.describe(board, (10, action, "")) for action in (equip, reducer)]
        price, lead = _equipment_price(board, line, {id(p): _price(p) for p in line})
        self.assertEqual(dict(price), {"GENERIC": 1, "U": 1, "W": 1})
        self.assertIs(lead[0].candidate, reducer)

    def test_expiring_equipment_intent_follows_card_onto_battlefield_until_attached(self):
        req = decision("priority", ["pass"])
        self.pilot.history.read(self.obs, req, True)
        self.pilot.history.commitment = ("8ef48ac1", 10)
        gear = {"id": "g", "cid": "8ef48ac1", "t": "Artifact — Equipment"}
        self.me["bf"].append(gear)
        self.assertEqual(gear["cid"], self.board().commitment)
        gear["at"] = "a"
        self.assertIsNone(self.board().commitment)

    def test_equipment_death_draw_distinguishes_surplus_body_from_commander(self):
        unit = creature("unit", 1, 1, tok=1)
        self.me["bf"].append(unit)
        helm = {"id": "g", "t": "Artifact — Equipment",
                "effects": {"reward": {"draw": 2}}, "forecast": {
                    "cost": {"add_toughness": -1}, "reward": {"attached_death": True},
                }}
        self.assertGreater(can_cash_attachment(self.board(), helm, "unit")[0], 0)
        unit["cmd"] = True
        self.assertLess(can_cash_attachment(self.board(), helm, "unit")[0], 0)
        unit["cmd"] = False
        self.me["lib_n"] = 1
        self.assertLess(can_cash_attachment(self.board(), helm, "unit")[0], 0)
