"""A regenerated choice must make sense in its actual window and through the final planner."""
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai_combinations import burn
from quorune.local_ai_intent import gear_value
from quorune.local_ai_next import NextPilot
from test_local_ai import choose, creature, decision, position, target
from test_local_ai_policy import issue, spell


class TimingTests(TestCase):
    def setUp(self):
        self.obs = position()
        state = self.obs["state"]
        self.me = state["players"]["A"]
        self.me.update(life=10, mana={"R": 4})
        self.enemy = state["players"]["B"]
        self.enemy.update(life=15, bf=[creature("enemy", 6, 3, colors=["G"])])
        del state["players"]["C"]
        self.turn = state["turn"]
        self.turn.update(phase="precombat_main", step="main")
        self.state, self.pilot = state, NextPilot()
        notes = dict(can_protect=True, granted="protection", tap_required=True,
                     protection_colors=("G", "B", "W", "U", "R", "colorless"))
        self.guard = creature("guard", 1, 2, forecast={"ability:ab1": notes},
                              effects={"ability:ab1": {"grant_keyword_until_end_of_turn": 0}})
        self.protect = dict(id="shield", action="activate", source="guard", ability="ab1",
                            cost_summary={"tap": True}, target_schema={"groups": [target(["a"])]})

    def test_bind_x_before_filtering_damage_and_do_not_spend_it_twice(self):
        self.me["hand"] = [spell("burn", "{X}{R}", 1, {"damage": 1}, damage_x=1),
                           spell("small", "{1}", 1, {"draw": 1})]
        move = issue("burn", ["enemy"], price={"R": 1}, fields={"x": {"type": "integer", "minimum": 0, "maximum": 3}})
        req = decision("priority", ["pass", move, issue("small")])
        original = deepcopy((self.obs, req))
        answer = choose(self.pilot, self.obs, req)
        self.assertEqual("burn", answer.action_id)
        self.assertEqual(3, answer.choices["x"])
        self.assertEqual(0, self.pilot.last_metrics["plans"])
        self.assertEqual(original, (self.obs, req))

    def test_reserve_free_protection_until_opponent_aims_at_a_permanent(self):
        self.me["bf"].append(self.guard)
        req = decision("priority", ["pass", self.protect])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.state["stack"] = [{"id": "reply", "ctl": "A", "targets": ["a"], "kind": "spell"}]
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.state["stack"][0].update(ctl="B", effects={"spell:front": {"destroy": 0}})
        answer = choose(self.pilot, self.obs, req)
        self.assertEqual("shield", answer.action_id)
        self.assertEqual({"t": ["a"]}, answer.choices["targets"])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.assertEqual(0, self.pilot.last_metrics["alternatives"])

    def test_pick_threat_color_even_when_our_only_source_is_a_different_color(self):
        self.me["bf"].append(self.guard)
        self.state["stack"] = [{**self.guard, "id": "ability", "kind": "activated_ability", "ctl": "A", "targets": ["a"]},
                               {"id": "answer", "kind": "spell", "ctl": "B", "targets": ["a"], "colors": ["G"]}]
        action = {"id": "choose", "action": "choose",
                  "choice_schema": {"field": "choice", "legal_values": list("WUBRG")}}
        req = decision("semantic.choice", [action], stack="ability", operation="choose_option")
        self.assertEqual({"choice": "G"}, choose(self.pilot, self.obs, req).choices)

    def test_project_a_color_window_only_for_an_available_enabler(self):
        self.me["bf"].append(self.guard)
        self.enemy.update(life=2, bf=[creature("wall", 9, 9, colors=["G"])])
        self.turn.update(phase="combat", step="beginning_combat")
        req = decision("priority", ["pass", self.protect])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.turn["step"] = "declare_attackers"
        attack = decision("combat.attackers", ["attack"], candidates=["a", "guard"], defenders=["B"])
        self.assertEqual({"a": "B"}, choose(self.pilot, self.obs, attack).choices["attackers"])
        self.state["combat"] = {"atk": {"a": "B"}, "blk": {}}
        self.assertEqual("shield", choose(self.pilot, self.obs, req).action_id)
        self.turn["seq"] += 2
        self.state["combat"] = {}
        self.assertFalse(choose(self.pilot, self.obs, attack).choices["attackers"])

    def test_creature_only_damage_cannot_count_as_a_finisher(self):
        card = spell("damage", "{R}", 1, {"damage": 4}, targets_players=False)
        self.assertEqual(0, burn(card, 1))
        card["forecast"]["spell:front"]["targets_players"] = True
        self.assertEqual(4, burn(card, 1))

    def test_prefer_free_evasive_attachment_to_a_delayed_one(self):
        board = self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)
        equipped = dict(t="Artifact — Equipment", mv=3, forecast={
            "a": {"add_power": 2, "adds": ["flying", "first strike"]},
            "b": {"free_attach": True}, "c": {"equip": 4},
        })
        delayed = deepcopy(equipped)
        delayed["forecast"]["b"].clear()
        self.assertGreater(gear_value(board, equipped), gear_value(board, delayed))

    def test_dont_remove_same_creature_twice_while_first_kill_is_pending(self):
        self.me["hand"] = [spell("remove", "{B}", 1, {"destroy": 0})]
        self.state["stack"] = [{"id": "fight", "kind": "spell", "ctl": "A", "targets": ["a", "enemy"],
                               "effects": {"spell:front": {"creature_power_damage": 1}}}]
        self.me["bf"][0]["p"] = 4
        req = decision("priority", ["pass", issue("remove", ["enemy"])])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.state["stack"].clear()
        self.assertEqual("remove", choose(self.pilot, self.obs, req).action_id)

    def test_choice_that_would_trigger_lethal_before_resolution(self):
        self.me.update(life=2, hand=[spell("finish", "{R}", 1, {"damage": 3})])
        self.enemy.update(life=3)
        punishment = {"trigger": "spell.cast", "drain_caster": 2, "opponent_cast": True, "noncreature": True}
        self.enemy["bf"][0]["forecast"] = {"trigger:1": punishment}
        req = decision("priority", ["pass", issue("finish", ["B"])])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.me["life"] += 1
        self.assertEqual("finish", choose(self.pilot, self.obs, req).action_id)

    def test_free_counters_have_a_cost_when_they_require_the_last_blocker(self):
        self.me["life"] = 3
        self.me["bf"] = [creature("guard", 1, 5, effects={"ability:ab1": {"double_counters_on_targets": 0}}),
                         creature("small", 2, 2, ctr={"+1/+1": 1}, tap=1)]
        activate = dict(id="grow", action="activate", source="guard", ability="ab1", cost_summary={"tap": True},
                        target_schema={"groups": [target(["small"])]})
        req = decision("priority", ["pass", activate])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.enemy["bf"].clear()
        self.assertEqual("grow", choose(self.pilot, self.obs, req).action_id)
