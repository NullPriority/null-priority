"""Deck priors distinguish available payoffs without predicting the actual next card."""
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from quorune.local_ai_synergy import payoff_value
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


def enablers(spells, creatures, spell_cost=2):
    def slots(count, cost):
        return tuple(count if i == cost else 0 for i in range(10))
    return {"size": 99, "windows": {"instant": slots(spells, spell_cost), "body": slots(creatures, 3)}}


def payoff(ref, attack, trigger):
    return creature(ref, attack, 2, mv=3, effects={"trigger": {"damage_each_opponent": 1}},
                    forecast={"trigger": trigger})


class SynergyTests(TestCase):
    def setUp(self):
        self.packet = position()
        self.state = self.packet["state"]
        del self.state["players"]["C"]
        self.me, self.rival = (self.state["players"][s] for s in "AB")
        self.me.update(life=10, lib_n=90, bf=[{"id": "s" + str(i), "t": "Land"} for i in range(4)])
        self.rival.update(life=1, bf=[])
        self.pilot = NextPilot()
        self.cast = payoff("engine", 2, {"trigger": "spell.cast", "own_cast": True, "cast_types": ["instant"]})
        self.enter = payoff("growth", 3, {"trigger": "creature.enter", "controller_event": True})
        self.me["gy"] = [self.enter, self.cast]
        self.me["hand"] = [spell("recover", "{B}", 1, {"reanimate": 0, "lose_life": 1}, pay_mana_value=1)]
        self.req = decision("priority", ["pass", issue("recover", ["growth", "engine"])])

    def selected(self):
        answer = choose(self.pilot, self.packet, self.req)
        return answer.choices["targets"]["t"] if answer.action_id == "recover" else []

    def test_same_board_different_disclosed_deck_changes_selected_plan(self):
        self.packet["deck_profile"] = enablers(45, 5)
        self.assertEqual(self.selected(), ["engine"])
        self.packet["deck_profile"] = enablers(5, 45)
        self.assertEqual(self.selected(), ["growth"])

    def test_a_public_prohibition_can_overturn_the_prior(self):
        self.packet["deck_profile"] = enablers(5, 45)
        self.assertEqual(self.selected(), ["growth"])
        self.rival["bf"].append({"id": "shut", "t": "Enchantment",
                                  "forecast": {"static": {"silences_creature_events": True}}})
        self.assertEqual(self.selected(), ["engine"])
        self.rival["bf"].clear()
        self.assertEqual(self.selected(), ["growth"])

    def test_tax_only_changes_availability_of_cards_near_the_mana_limit(self):
        self.rival["bf"].append({"id": "tax", "t": "Artifact",
                                  "forecast": {"static": {"cost_relation": "all_players", "noncreature_cost": 1}}})
        self.packet["deck_profile"] = enablers(45, 8, 2)
        self.assertEqual(self.selected(), ["engine"])
        self.packet["deck_profile"] = enablers(45, 8, 4)
        self.assertEqual(self.selected(), ["growth"])

    def test_recovery_consumes_the_spell_used_to_pay_for_the_effect(self):
        board = self.pilot.history.read(self.packet, self.req, True)
        self.assertGreater(payoff_value(board, self.cast), 0)
        self.assertEqual(payoff_value(board, self.cast, spent="recover"), 0)

    def test_no_density_can_override_fatal_life_cost(self):
        self.packet["deck_profile"] = enablers(45, 5)
        self.me["life"] = 3
        self.assertFalse(self.selected())

    def test_attack_forecast_uses_only_bonuses_from_actual_attackers(self):
        self.me["bf"] = [
            creature("source", 4, 3, forecast={"t": {
                "self_attack": True, "team_power": 1, "team_toughness": 1,
                "team": ["trample"], "minimum_power": 4,
            }}),
            creature("other", 4, 4), creature("large", 8, 8),
        ]
        self.rival.update(life=12, bf=[creature("defender", 1, 6)])
        self.state["turn"].update(step="declare_attackers", phase="combat")
        req = decision("combat.attackers", ["attack"], candidates=["source", "other", "large"], defenders=["B"])
        out = choose(self.pilot, self.packet, req)
        self.assertEqual(out.choices["attackers"], dict.fromkeys(["source", "other", "large"], "B"))
        self.assertEqual([4, 4, 8], [c["p"] for c in self.me["bf"]])
