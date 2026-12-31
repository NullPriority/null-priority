"""Visible replacement and attack-trigger predictions must preserve actual power and recipients."""
from unittest import TestCase

from quorune.local_ai_damage import dealt, modifier, on_declaration
from quorune.local_ai_dynamics import operations
from quorune.local_ai_features import _permanent
from quorune.local_ai_next import NextPilot
from quorune.local_ai_next_combat import Unit, exchange
from quorune.local_ai_scoring import Candidate
from test_local_ai import choose, creature, decision, position, target
from test_local_ai_policy import issue, spell


class DamageForecastTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.state = self.obs["state"]
        self.me = self.state["players"]["A"]
        self.opponent = self.state["players"]["B"]
        del self.state["players"]["C"]
        self.effect = {"damage_multiplier": 1, "damage_extra": 2, "damage_colors": ["R"]}
        self.amplifier = creature("amp", 2, 4, colors=["R"], forecast={"static": self.effect})
        self.hero = creature("unit", 1, 1, colors=["R"], tok=1)
        self.me.update(life=20, bf=[self.hero, self.amplifier])
        self.pilot = NextPilot()

    def board(self):
        return self.pilot.history.read(self.obs, decision("priority", ["pass"]), True)

    def test_boost_is_per_event_not_a_power_bonus(self):
        board = self.board()
        attacker = Unit.read(self.hero, board)
        self.assertEqual((attacker.power, attacker.hit), (1, 3))
        blocker = Unit.read(creature("wall", 0, 3))
        result = exchange(attacker, [blocker])
        self.assertGreater(result.killed, 0)
        self.assertEqual(result.damage, 0)
        self.assertEqual(dealt(0, 2, 8), 0)
        self.hero.update(k=["Double Strike", "Lifelink"])
        double = Unit.read(self.hero, self.board())
        self.assertEqual(exchange(double, []).gain, 6)
        self.hero["colors"] = ["U"]
        self.assertEqual(Unit.read(self.hero, self.board()).hit, 2)

    def test_halving_prevention_uses_each_hit_and_does_not_treat_life_loss_as_damage(self):
        info = {}
        _permanent({"handler_id": "prevention.damage.half_rounded_up.v1",
                    "condition": {"recipient": "controller_or_controlled_permanent"},
                    "modification": {"amount": "half", "rounding": "up"}}, info)
        self.opponent["bf"].append({"id": "shield", "t": "Enchantment", "forecast": {"prevention": info}})
        self.hero["k"] = ["Double strike", "Lifelink"]
        board = self.board()
        # 1 plus the visible 2 per hit, then prevent two. Each strike deals one.
        attacker = Unit.read(self.hero, board)
        self.assertEqual((2, 2), (attacker.hit, exchange(attacker, []).gain))
        self.hero["colors"] = ["U"]
        self.assertEqual(0, Unit.read(self.hero, self.board()).hit)
        self.me["hand"] = [spell("spell", "{R}", 1, {"damage": 3, "lose_life": 3})]
        action = Candidate(issue("spell", ["B"]), {"targets": {"t": ["B"]}}, {"damage": 3, "lose_life": 3})
        ops = operations(self.board(), action)
        self.assertEqual((1, 3), (ops["damage"], ops["lose_life"]))

    def test_replacement_with_a_restricted_target_is_not_universally_applied(self):
        rule = {"handler_id": "replacement.damage.quantity.v2",
                "condition": {"source_controller_relation": "source_controller",
                              "target_controller_relation": "opponent", "target_kinds": ["player"]},
                "modification": {"multiplier": 1, "additional": 2}}
        out = {}
        _permanent(rule, out)
        self.assertFalse(out)

    def test_known_attack_triggers_can_finish_before_blocks(self):
        trigger = {"controller_event": True, "trigger": "creature.attacks", "damage_per_attack": 1}
        self.me["bf"].append(creature("bell", 1, 1, colors=["R"], forecast={"trigger": trigger}))
        self.me["bf"].extend(creature(f"t{i}", 1, 1, tok=1, colors=["U"]) for i in range(4))
        refs = [f"t{i}" for i in range(4)]
        self.opponent.update(life=12, bf=[creature(f"wall{i}", 7, 7) for i in range(5)])
        req = decision("combat.attackers", ["attack"], candidates=refs, defenders=["B"])
        self.assertEqual(on_declaration(self.board(), "A", refs), 12)
        answer = choose(self.pilot, self.obs, req)
        self.assertEqual(answer.choices["attackers"], dict.fromkeys(refs, "B"))
        trigger["maximum_attacker_power"] = 0
        self.assertEqual(on_declaration(self.board(), "A", refs), 0)

    def test_trample_assigns_original_power_before_modifiers(self):
        self.hero.update(p=3, k=["Trample", "Lifelink"])
        result = exchange(Unit.read(self.hero, self.board()), [Unit.read(creature("wall", 0, 2))])
        self.assertEqual(result.damage, 3)
        self.assertEqual(result.gain, 7)
        self.effect["combat_only"] = False
        self.assertEqual(modifier(self.board(), self.hero, "A", combat=True), (1, 0))

    def test_do_not_sacrifice_a_fresh_attacker_to_ping_a_healthy_player(self):
        self.me["bf"].pop()
        self.hero.update(effects={"ability:ab1": {"damage": 1}})
        act = dict(id="ping", action="activate", ability="ab1", source="unit",
                   cost_summary={"sac_self": 1}, target_schema={"groups": [target(["B"])]})
        req = decision("priority", ["pass", act])
        self.assertEqual("pass", choose(self.pilot, self.obs, req).action_id)
        self.opponent["life"] = 1
        self.assertEqual("ping", choose(self.pilot, self.obs, req).action_id)

    def test_spell_modifier_is_not_applied_twice_in_a_forward_branch(self):
        self.me["hand"] = [spell("hit", "{R}", 1, {"damage": 1})]
        self.me["hand"][0]["colors"] = ["R"]
        board = self.board()
        move = Candidate(issue("hit", ["B"]), {"targets": {"t": ["B"]}}, {"damage": 1})
        adjusted = operations(board, move)
        self.assertEqual(adjusted["damage"], 3)
        self.assertEqual(operations(board, Candidate(move.action, move.choices, adjusted))["damage"], 3)
        self.assertEqual(move.effects, {"damage": 1})
