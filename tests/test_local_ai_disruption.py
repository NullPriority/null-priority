"""A cast and the target chosen after entry have different grants and may see different threats."""
from types import SimpleNamespace
from unittest import TestCase

from quorune.local_ai_disruption import entry_answer, entry_window, target_impact
from quorune.local_ai_next import NextPilot
from test_local_ai import choose, creature, decision, position, target
from test_local_ai_objectives import projected
from test_local_ai_policy import issue


def answer(mode="source_departure"):
    program = SimpleNamespace(
        event="permanent.enter.self", active_zone="battlefield",
        target_schema={"categories": ["permanent"], "zones": ["battlefield"], "count": 1,
                       "types_none": ["land"], "source_exclusion": True},
        effects=[{"op": "linked_exile_return", "phase": "exile", "cards": "$targets",
                  "spec": {"timing": mode, "controller": "owner"}}],
    )
    return program


def effect():
    return dict(id="rescue", t="Enchantment", m="{2}{W}", mv=3,
                forecast={"ab": {"trigger": "permanent.enter.self", "entry_answer": entry_answer(answer())}},
                effects={"ab": {"linked_exile_return": 0}})


class DelayedRemovalTests(TestCase):
    def setUp(self):
        self.obs = position()
        p = self.obs["state"]["players"]
        p["A"].update(hand=[effect(), creature("body", 3, 3, mv=3)], mana={"W": 3}, life=30,
                      cmd_dmg=[{"cid": "attacker-command", "amount": 13}])
        self.threat = creature("opponent", 8, 7, cmd=True, cmd_id="attacker-command")
        p["B"]["bf"] = [self.threat]
        p["C"]["bf"] = [creature("small", 2, 3)]
        self.obs["state"]["turn"].update(phase="precombat_main", step="main")

    def test_requires_a_relevant_entry_effect_and_a_representable_domain(self):
        for entering in ("source_departure", "linked_ability"):
            self.assertEqual("exile_permanent", entry_answer(answer(entering))[0])
        for other in ("immediate", "next_end_step"):
            self.assertIsNone(entry_answer(answer(other)))
        program = answer()
        program.event = "permanent.leave.self"
        self.assertIsNone(entry_answer(program))
        program = answer()
        program.target_schema["controller_relation"] = "you"
        self.assertIsNone(entry_answer(program))
        program = answer()
        program.target_schema["maximum_mana_value"] = 1
        self.assertIsNone(entry_answer(program))

    def test_choose_the_answer_without_inventing_an_early_target(self):
        cast = issue("rescue", price={"W": 1, "GENERIC": 2})
        request = decision("priority", ["pass", issue("body"), cast])
        move = choose(NextPilot(), self.obs, request)
        self.assertEqual("rescue", move.action_id)
        self.assertNotIn("targets", move.choices)
        self.assertGreater(target_impact(projected(self.obs), "opponent"), 90)
        self.obs["state"]["players"]["A"]["cmd_dmg"][0]["cid"] = "different"
        self.assertLess(target_impact(projected(self.obs), "opponent"), 20)
        self.threat["k"] = ["Hexproof"]
        self.obs["state"]["players"]["C"]["bf"] = [dict(id="land", t="Land")]
        self.assertEqual("pass", choose(NextPilot(), self.obs, decision("priority", ["pass", cast])).action_id)

    def test_recompute_the_target_from_newly_legal_references(self):
        self.obs["state"]["stack"] = [{**effect(), "id": "trigger", "kind": "triggered_ability", "ctl": "A"}]
        def pick(options):
            schema = {"groups": [target(options)]}
            req = decision("semantic.target", [{"id": "choose", "action": "choose", "target_schema": schema}],
                           stack="trigger", target_schema=schema)
            return choose(NextPilot(), self.obs, req).choices["targets"]["t"]
        self.assertEqual(["opponent"], pick(["a", "small", "opponent"]))
        self.assertEqual(["small"], pick(["a", "small"]))

    def test_no_credit_through_stopped_entry_trigger(self):
        ally = self.obs["state"]["players"]["A"]["bf"][0]
        ally["forecast"] = {"stop": {"silences_entry": True}}
        self.assertIsNone(entry_window(projected(self.obs), effect()))
