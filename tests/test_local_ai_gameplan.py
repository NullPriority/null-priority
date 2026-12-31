"""Transferable plan weights and scope of the new seat-private summary."""
from collections import Counter
from types import SimpleNamespace
from unittest import TestCase

from quorune.local_ai_gameplan import CONNECTIONS, identify, plan_value, program_signals, tags
from quorune.local_ai_profile import compile_profile
from test_local_ai_profile import record


def program(*effects, handlers=(), event="resolve"):
    return SimpleNamespace(effects=effects, handlers=handlers, event=event)


class RelationshipTests(TestCase):
    def test_independent_pairs_overlap_without_classifying_the_deck_by_name(self):
        plans = identify(dict(tokens=6, team=4, token_body=7, token_payoff=3,
                              spell=20, spell_payoff=3, draw=9, draw_payoff=3, early_body=1))
        for name in ("instant_sorcery", "wide_board", "token_engine", "draw_payoffs"):
            self.assertEqual(1., plans[name])
        self.assertLess(plans["fast_combat"], .1)
        self.assertNotIn("blink", plans)
        self.assertNotIn("empty_library", identify({"empty_win": 7}))
        self.assertNotIn("wide_board", identify({"tokens": 50, "team": 4}))

    def test_each_relationship_values_both_directions_and_only_bounded_ties(self):
        for name, (supply, count, payoff, need) in CONNECTIONS.items():
            with self.subTest(plan=name):
                plans = identify({supply: count, payoff: need})
                self.assertEqual(1, plans[name])
                view = {name: 1}
                base = plan_value({supply}, view, Counter(), Counter(), defensive=False)
                now = plan_value({supply}, view, Counter({payoff: 1}), Counter(), defensive=False)
                future = plan_value({payoff}, view, Counter(), Counter({supply: 2}), defensive=False)
                self.assertGreater(now, base)
                self.assertGreater(future, base)
                self.assertLessEqual(future, 5)
                self.assertEqual(0, plan_value({"unrelated"}, view, Counter(), Counter(), defensive=False))
        self.assertGreater(plan_value({"tokens", "guard"}, {"token_engine": 1}, Counter(), Counter(), defensive=True),
                           plan_value({"tokens"}, {"token_engine": 1}, Counter(), Counter(), defensive=True))

    def test_no_blink_credit_for_hostile_or_library_exile(self):
        effect = {"op": "linked_exile_return", "phase": "exile"}
        for timing in ("source_departure", "controller_next_end_step", "linked_ability"):
            self.assertNotIn("blink", program_signals(program({**effect, "spec": {"timing": timing}})))
        self.assertIn("blink", program_signals(program({**effect, "spec": {"timing": "immediate"}})))
        self.assertNotIn("blink", tags({"effects": {"a": {"linked_exile_return": 1}}}))

    def test_distinguishes_search_destination_and_typed_token(self):
        search = {"op": "search", "selector": {"types": ["land"]}}
        self.assertIn("land_ramp", program_signals(program({**search, "destination": "battlefield"})))
        self.assertNotIn("find", program_signals(program({**search, "destination": "hand"})))
        self.assertIn("find", program_signals(program({"op": "search", "destination": "hand"})))
        token = {"op": "create_token", "controller": "$controller", "characteristics": {"type_line": "Token Artifact",
                                                          "activated_ability_profile": "tap_sac_any_color_mana_v1"}}
        self.assertEqual(("artifact_token", "mana"), program_signals(program(token)))
        token["characteristics"]["type_line"] += " Creature"
        self.assertIn("token_body", program_signals(program(token)))
        self.assertIn("storm", program_signals(program(handlers=[{"handler_id": "ability.trigger.storm.v1"}])))

    def test_uncertain_registration_and_multi_copy_lands_are_different(self):
        catalog = {"isle": record("x", "Basic Land", 0), "spell": record("y", "Instant", 12)}
        db = SimpleNamespace(lookup=lambda name, *, fuzzy: catalog[name])
        registry = SimpleNamespace(programs_for_oracle=lambda oid: [])
        roster = {"main": [("isle", 2), ("spell", 1)], "commanders": []}
        profile = compile_profile(roster, db, registry)
        self.assertTrue(profile["spell_singletons"])
        self.assertFalse(profile["all_singletons"])
        self.assertEqual(12, profile["maximum_cost"])
        roster["main"].append(("spell", 1))
        self.assertFalse(compile_profile(roster, db, registry)["spell_singletons"])
        roster["main"] = [("isle", 1), ("missing", 1)]
        uncertain = compile_profile(roster, db, registry)
        self.assertFalse(uncertain["spell_singletons"] or uncertain["all_singletons"])
        self.assertIsNone(uncertain["maximum_cost"])
