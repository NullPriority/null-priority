"""Forecast only actions made possible by the visible return attack and disclosed text."""
from unittest import TestCase

from quorune.local_ai_intent import gear_value
from quorune.local_ai_next import NextPilot
from quorune.local_ai_next_combat import Unit, intercept
from quorune.local_ai_race import next_attack
from test_local_ai import choose, creature, decision, position, target
from test_local_ai_policy import issue, spell


class RaceTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        del self.state["players"]["C"]
        self.me = self.state["players"]["A"]
        self.enemy = self.state["players"]["B"]
        self.turn = self.state["turn"]
        self.turn.update(phase="precombat_main", step="main")
        self.pilot = NextPilot()

    def board(self):
        return self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)

    def test_unattached_equipment_becomes_a_lethal_threat_only_when_affordable(self):
        self.me["life"] = 6
        self.me["bf"] = [creature("guard", 4, 4)]
        lands = [dict(id=f"land{n}", t="Land") for n in range(3)]
        gear = {"id": "wings", "t": "Artifact — Equipment", "forecast": {
            "a": {"equip": 4, "equip_generic": 2}, "b": {"add_power": 2, "adds": ["flying"]}}}
        self.enemy["bf"] = [creature("carrier", 4, 4, tap=1), gear, *lands]
        self.assertFalse(next_attack(self.board())[0])
        self.enemy["bf"].append(dict(id="discount", t="Enchantment", forecast={"static": {"equip_adjustment": -1}}))
        self.assertTrue(next_attack(self.board())[0])
        self.assertFalse(next_attack(self.board(), excluded={"wings"})[0])
        self.me["hand"] = [creature("huge", 11, 11, mv=10), spell("answer", "{1}{G}", 2, {"destroy": 0})]
        req = decision("priority", ["pass", issue("huge"), issue("answer", ["wings"])])
        self.assertEqual("answer", choose(self.pilot, self.obs, req).action_id)
        self.assertTrue(gear.get("forecast"))
        self.assertNotIn("at", gear)

    def test_team_attack_only_boosts_matching_attackers(self):
        self.me.update(life=8, bf=[])
        trigger = {"self_attack": True, "team_power": 1, "team_toughness": 1,
                   "team": ("trample",), "minimum_power": 4}
        self.enemy["bf"] = [creature("leader", 4, 4, forecast={"t": trigger}), creature("other", 2, 2)]
        self.assertEqual((False, 7), next_attack(self.board()))
        self.enemy["bf"][1]["p"] = 4
        self.assertEqual((True, 10), next_attack(self.board()))
        self.assertEqual((False, 4), next_attack(self.board(), excluded={"leader"}))

    def test_flying_attacker_does_not_need_protection_from_ground_only_blocker(self):
        self.me["bf"][0]["k"] = ["Flying"]
        self.me["bf"].append(creature("g", 1, 2,
            forecast={"ability:ab1": {"granted": "protection", "protection_colors": ("G",)}},
            effects={"ability:ab1": {"grant_keyword_until_end_of_turn": 0}}))
        self.enemy["bf"] = [creature("wall", 0, 7, colors=["G"])]
        self.state["combat"] = {"atk": {"a": "B"}, "blk": {}}
        self.turn.update(step="declare_attackers", phase="combat")
        req = decision("priority", ["pass", dict(id="shield", action="activate", ability="ab1",
            source="g", cost_summary={"tap": 1}, target_schema={"groups": [target(["a"])]})])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.enemy["bf"][0]["k"] = ["Reach"]
        self.assertEqual("shield", choose(self.pilot, self.obs, req).action_id)

    def test_visible_restriction_and_unrelated_text_are_distinct(self):
        unit = Unit.read(creature("attacker", 3, 2))
        effect = dict(operation="restriction", category="combat", match="can't block")
        guard = creature("guard", 5, 5, display_v1={"changes": [effect]})
        self.assertFalse(intercept(Unit.read(guard), unit))
        effect["match"] = "can't be blocked"
        self.assertTrue(intercept(Unit.read(guard), unit))

    def test_defer_ordinary_damage_until_the_previous_spell_resolves(self):
        self.me["hand"] = [spell("deal", "{R}", 1, {"damage": 3})]
        self.state["players"]["C"] = {"life": 3, "bf": []}
        self.enemy["life"] = 1
        self.state["stack"] = [{"id": "first", "kind": "spell", "ctl": "A", "targets": ["B"],
                                "effects": {"spell:front": {"damage": 1}}}]
        req = decision("priority", ["pass", issue("deal", ["B", "C"])])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.state["stack"].clear()
        self.enemy["in"] = False
        self.assertEqual("deal", choose(self.pilot, self.obs, decision("priority", ["pass", issue("deal", ["C"])])).action_id)

    def test_look_beyond_equipment_mana_value_to_a_two_turn_payment(self):
        self.me["bf"].extend(dict(id=f"l{i}", t="Land", tap=int(i > 0)) for i in range(3))
        fast = dict(t="Artifact — Equipment", mv=1, forecast={"e": {"equip": 2, "add_power": 1, "adds": ["lifelink"]}})
        slow = dict(t="Artifact — Equipment", mv=3, forecast={"e": {"equip": 3, "add_power": 3, "adds": ["lifelink"]}})
        board = self.board()
        self.assertGreater(gear_value(board, fast), gear_value(board, slow))

    def test_reserve_flexible_damage_when_an_affordable_commander_can_be_removed(self):
        self.me["hand"] = [spell("answer", "{R}", 1, {"damage": 3})]
        self.enemy["life"] = 20
        self.enemy["bf"] = [dict(id=f"land{i}", t="Land") for i in range(2)]
        self.enemy["cmd"] = [creature("engine", 2, 3, mv=3, forecast={"payoff": {"drain_caster": 2}})]
        action = issue("answer", ["B"])
        action["target_schema"] = dict(categories=["player", "permanent"], groups=[target(["B"])])
        req = decision("priority", ["pass", action])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.enemy["life"] = 3
        self.assertEqual("answer", choose(self.pilot, self.obs, req).action_id)
