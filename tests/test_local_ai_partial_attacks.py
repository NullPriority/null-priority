"""A shared blocker can stop only one creature. The counterattack still has to be safe."""
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai import Budget
from quorune.local_ai_next import NextPilot
from quorune.local_ai_next_combat import Combat, improve
from test_local_ai import choose, creature, decision, position


def setup(*, flyers=5, ground=False, life=7, rival=9, pressure=(5, 5), hand=2,
          keywords=("Flying",), loss=False):
    obs = position()
    players = obs["state"]["players"]
    del players["C"]
    birds = [creature(f"u{i}", 2, 2, k=["Flying"], tok=1, mv=0) for i in range(flyers)]
    ours = ([creature("guard", 2, 2, mv=4)] if ground else []) + birds
    blocker = creature("air", 3, 4, k=list(keywords), mv=3)
    if loss:
        blocker["forecast"] = {"on": {"loss_trigger": ("death", "any", "drain", 3)}}
    threats = [creature(f"g{i}", n, n, mv=3) for i, n in enumerate(pressure)]
    players["A"].update(life=life, bf=ours)
    players["B"].update(life=rival, bf=[blocker, *threats], hand_n=hand)
    obs["state"]["turn"].update(phase="combat", step="declare_attackers")
    req = decision("combat.attackers", ["attack"], candidates=[c["id"] for c in ours], defenders=["B"])
    return obs, req


def forecast(obs, req, *, limit=2048):
    board = NextPilot().history.read(obs, req, True)
    return Combat(board, Budget(150, limit, lambda: False, False), {"B": 1.})


class PartialAttacks(TestCase):
    def attack(self, **options):
        obs, req = setup(**options)
        before = deepcopy((obs, req))
        pilot = NextPilot()
        reply = choose(pilot, obs, req)
        self.assertEqual(before, (obs, req))
        self.assertFalse(reply.automatic_fallback)
        self.assertLessEqual(pilot.last_metrics.get("combat_nodes", 0), 2048)
        chosen = reply.choices["attackers"]
        self.assertLessEqual(set(chosen), set(req["ctx"]["candidates"]))
        self.assertFalse(set(chosen.values()) - {"B"})
        return chosen

    def test_one_blocker_one_loss_and_two_guards(self):
        chosen = self.attack()
        self.assertEqual(len(chosen), 3)
        c = forecast(*setup())
        result, gone = c.defend("B", list(chosen), {})
        self.assertEqual((result[3], len(gone)), (4, 1))
        self.assertEqual(c.counterattack(chosen, set(), gone=gone)[0], 3)
        for n in (4, 5):
            plan = dict.fromkeys((f"u{i}" for i in range(n)), "B")
            self.assertGreaterEqual(c.counterattack(plan, set())[0], c.b.me["life"])

    def test_mixed_board_prefers_the_open_lane_over_a_ground_attacker_first(self):
        chosen = self.attack(flyers=4, ground=True)
        self.assertEqual(len(chosen), 3)
        self.assertNotIn("guard", chosen)

    def test_reach_instead_of_flying_and_a_second_reserve_count(self):
        chosen = self.attack(flyers=6, rival=12, life=8, pressure=(3, 3, 3), hand=0, keywords=("Reach",))
        self.assertEqual(len(chosen), 4)

    def test_lethal_return_hit_and_lifelink_can_make_the_attack_bad(self):
        self.assertEqual(self.attack(life=3), {})
        self.assertEqual(self.attack(keywords=("Flying", "Lifelink")), {})
        self.assertEqual(self.attack(loss=True), {})

    def test_current_lethal_still_wins_and_small_board_search_is_unchanged(self):
        self.assertEqual(len(self.attack(life=1, rival=8)), 5)
        self.assertEqual(len(self.attack(flyers=4, pressure=(3,), rival=7, life=4, hand=0)), 3)

    def test_only_offered_targets_and_bounded_counts_in_a_four_player_shape(self):
        obs, req = setup(flyers=14)
        obs["state"]["players"].update(C={"life": 30, "bf": []}, D={"life": 40, "bf": []})
        c = forecast(obs, req)
        lanes = [("B", ["u0","u1","u2","u3","u4"]), ("C", ["u2","u3","u4","u5"]),
                 ("D", ["u6","u7","u8","u9","u10","u11","u12","u13"])]
        candidates = list(c._partial_attacks(lanes))
        self.assertLessEqual(len(candidates), 3 * len(lanes))
        self.assertEqual({next(iter(p.values())) for p in candidates[:3]}, set("BCD"))
        for plan in candidates:
            self.assertEqual(len(set(plan.values())), 1)
            self.assertLessEqual(set(plan), set(dict(lanes)[next(iter(plan.values()))]))

    def test_do_not_skip_the_full_attack_on_a_short_budget(self):
        c = forecast(*setup(), limit=1)
        domains = {f"u{i}":["B"] for i in range(5)}
        examined = []
        c.attack_value = lambda plan: examined.append(len(plan)) or float(len(plan))
        selected = c.attack(domains, {}, lambda _:True)
        self.assertEqual(examined, [0, 5])
        self.assertEqual(len(selected), 5)
        self.assertLessEqual(c.budget.expansions, 1)

    def test_complex_declaration_is_left_intact(self):
        obs, req = setup()
        b = forecast(obs, req).b
        b.context["declaration_constraints"] = {"restrictions":[{"id":"restricted"}]}
        supplied = {"u2":"B"}
        result = improve(b, req["legal_actions"][0]["form"]["fields"][0], supplied,
                         Budget(150, 8, lambda:False, False), {"B":1.})
        self.assertIs(result, supplied)
