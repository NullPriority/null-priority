"""Use only a real grant, an affordable partner and a public win trigger."""
from unittest import TestCase

from quorune.local_ai_next import NextPilot
from quorune.local_ai_objectives import finish_choice, tutor_priority
from quorune.local_ai_scoring import Candidate
from test_local_ai import choose, decision, position
from test_local_ai_policy import issue, spell


def setup():
    obs = position()
    obs["state"]["turn"].update(step="main", phase="precombat_main")
    obs["deck_profile"] = dict(spell_singletons=True, all_singletons=True, separate_commanders=True,
                               plans={"empty_library": 1})
    hero = obs["state"]["players"]["A"]
    hero.update(life=20, lib_n=62, mana={"U": 2, "B": 1}, cmd=[dict(id="cmd", n="Leader", cmd=True)])
    payoff = dict(id="pay", t="Creature", m="{U}{U}", p=1, q=3, mv=2,
                  effects={"entry": {"variable_library_selection": 0}},
                  forecast={"entry": {"plan_signals": ("empty_win",), "trigger": "permanent.enter.self"}})
    enabler = dict(spell("cost", "{B}", 1, {"reveal_until": 1}, plan_signals=["name_exile"]),
                   n="Single copy", owner="A")
    hero["hand"] = [payoff, enabler]
    return obs, hero, payoff, enabler


def projected(obs, kind="priority", **ctx):
    return NextPilot().history.read(obs, decision(kind, ["pass"], **ctx), True)


class TypedObjectivesTests(TestCase):
    def test_initiate_only_when_the_joint_colored_cost_is_payable(self):
        obs, hero, payoff, enabler = setup()
        request = decision("priority", ["pass", issue("pay", price={"U": 2}), issue("cost", price={"B": 1})])
        self.assertEqual("pay", choose(NextPilot(), obs, request).action_id)
        hero["mana"] = {"U": 2, "R": 1}
        self.assertEqual("pass", choose(NextPilot(), obs, request).action_id)
        hero["mana"]["B"] = 1
        obs["state"]["players"]["B"]["bf"].append({"id": "stop", "forecast": {"a": {"silences_entry": True}}})
        self.assertEqual("pass", choose(NextPilot(), obs, request).action_id)

    def test_reobserve_owner_timing_and_intervening_actions(self):
        obs, hero, payoff, enabler = setup()
        hero["hand"] = [enabler]
        offer = decision("priority", ["pass", issue("cost", price={"B": 1})])
        stack = obs["state"]["stack"] = [{**payoff, "id": "trigger", "kind": "spell", "ctl": "A"}]
        self.assertEqual("pass", choose(NextPilot(), obs, offer).action_id)
        stack[0].update(kind="triggered_ability", ctl="B")
        self.assertEqual("pass", choose(NextPilot(), obs, offer).action_id)
        stack[0]["ctl"] = "A"
        self.assertEqual("cost", choose(NextPilot(), obs, offer).action_id)
        stack.insert(0, {"id": "other", "kind": "spell", "ctl": "C"})
        self.assertEqual("pass", choose(NextPilot(), obs, offer).action_id)

    def test_naming_uses_visible_commander_or_the_own_single_copy_spell_only(self):
        obs, hero, payoff, enabler = setup()
        hero["hand"] = []
        obs["state"]["stack"] = [{**enabler, "id": "s", "kind": "spell", "ctl": "A"},
                                 {**payoff, "id": "tr", "kind": "triggered_ability", "ctl": "A"}]
        def pick():
            field = {"name": "card_name", "control": "text"}
            candidate = Candidate({"form": {"fields": [field]}}, {"card_name": "Initial"}, {})
            finish_choice(projected(obs, "semantic.choice", stack="s"), candidate)
            return candidate.choices["card_name"]
        self.assertEqual("Leader", pick())
        hero["cmd"][0]["fd"] = True
        self.assertEqual("Single copy", pick())
        obs["deck_profile"]["spell_singletons"] = False
        self.assertEqual("Initial", pick())

    def test_optional_reference_needs_singletons_and_the_matching_trigger(self):
        obs, hero, payoff, enabler = setup()
        hero["hand"] = []
        top = spell("s", "{1}{B}", 2, {"exile_library_top_until_same_name": 0}, plan_signals=["repeated_exile"])
        obs["state"]["stack"] = [{**top, "kind": "spell", "ctl": "A"},
                                 {**payoff, "id": "tr", "kind": "triggered_ability", "ctl": "A"}]
        field = {"name": "objects", "control": "refs", "minimum": 0}
        def pick():
            candidate = Candidate({"form": {"fields": [field]}}, {"objects": ["x"]}, {})
            finish_choice(projected(obs, "semantic.choice", stack="s"), candidate)
            return candidate.choices["objects"]
        self.assertEqual([], pick())
        field["minimum"] = 1
        self.assertEqual(["x"], pick())
        field["minimum"] = 0
        obs["deck_profile"]["all_singletons"] = False
        self.assertEqual(["x"], pick())

    def test_tutor_likes_the_other_half_only_for_a_useful_destination(self):
        obs, hero, payoff, enabler = setup()
        hero["hand"] = [payoff]
        board = projected(obs)
        self.assertGreater(tutor_priority(board, enabler, "hand"), 0)
        self.assertEqual(0, tutor_priority(board, enabler, "battlefield"))
        self.assertEqual(0, tutor_priority(board, enabler, "graveyard"))
        hero["hand"] = []
        self.assertEqual(0, tutor_priority(projected(obs), enabler, "hand"))
