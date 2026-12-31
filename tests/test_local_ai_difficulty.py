"""Difficulty changes priorities and planning, never a seat's observation or authority."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from quorune.local_ai import LocalPilot
from quorune.local_ai_planning import _fits
from test_local_ai import choose, creature, decision, position, target


class DifficultyTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.me = self.obs["state"]["players"]["A"]

    def test_presets_are_bounded(self):
        self.assertEqual(LocalPilot().difficulty, 4)
        for level in (0, True, "3", 5, 2.5):
            with self.assertRaises(ValueError):
                LocalPilot(difficulty=level)
        with self.assertRaises(ValueError):
            LocalPilot(difficulty=1, enhanced=True)
        with self.assertRaises(ValueError):
            LocalPilot(beam_width=0)

    def test_card_evaluation_changes_before_tactical_layer(self):
        self.me["hand"] = [creature("small", 1, 1), creature("large", 4, 4)]
        offers = [dict(action="cast", card=r, id=r) for r in ("small", "large")]
        request = decision("priority", ["pass", *offers])
        actual = [choose(LocalPilot(difficulty=level), self.obs, request).action_id for level in range(1, 5)]
        self.assertEqual(actual, ["small", "large", "large", "large"])

    def test_simple_price_ranking_vs_complete_second_play(self):
        self.me["mana"] = {"G": 4}
        self.me["hand"] = [creature(r, p, p, mv=m) for r, p, m in
                           (("four", 4, 4), ("two", 3, 2), ("other", 3, 2))]
        offers = [dict(id=r, action="cast", card=r, cost_options=[
            {"id": "normal", "requirements": {"GENERIC": m-1, "G": 1}}
        ]) for r, m in (("four", 4), ("two", 2), ("other", 2))]
        request = decision("priority", ["pass", *offers])
        saved = deepcopy((self.obs, request))
        self.assertEqual(choose(LocalPilot(difficulty=3), self.obs, request).action_id, "four")
        advanced = LocalPilot(difficulty=4)
        reply = choose(advanced, self.obs, request)
        self.assertEqual(reply.action_id, "two")
        self.assertGreater(advanced.last_metrics["planned"], 0)
        self.assertFalse(reply.actions)
        self.assertEqual(saved, (self.obs, request))
        # A changed quote cannot be replayed as a queued second cast.
        self.me["mana"] = {"G": 1}
        self.assertEqual(choose(advanced, self.obs, decision("priority", ["pass"])).action_id, "pass")
        narrow = LocalPilot(difficulty=4, beam_width=1)
        self.assertEqual(choose(narrow, self.obs, request).action_id, "four")
        self.assertEqual(narrow.last_metrics["pruned"], 2)

    def test_payment_x_and_joint_references_are_submitted_together(self):
        cast = dict(id="variable", action="cast", card="s", cost_options=[{
            "id": "normal", "choice_schema": {
                "convoke_cards": {"type": "object_ref_array", "minimum": 0, "maximum": 1, "legal_refs": ["a"]},
                "x": {"type": "integer", "minimum": 0, "maximum": 5}
            }}])
        request = decision("priority", ["pass", cast])
        for field in request["legal_actions"][1]["form"]["variants"]["options"][0]["fields"]:
            field.update({"payment_refs": ["a"]} if field["name"] == "convoke_cards" else {"payment_x": 4})
        for level in range(1, 5):
            result = choose(LocalPilot(difficulty=level), self.obs, request)
            self.assertEqual(result.choices, {"cost_option": "normal", "convoke_cards": ["a"], "x": 4})

    def test_rejected_price_is_not_repeated_every_priority_window(self):
        pilot = LocalPilot()
        request = decision("priority", ["pass", dict(id="cast", action="cast", card="s")])
        self.assertEqual(choose(pilot, self.obs, request).action_id, "cast")
        retry = {**self.obs, "retry": {"attempt": 2, "error": "action_rejected"}}
        self.assertEqual(choose(pilot, retry, request).action_id, "pass")
        request["id"] = "later"
        self.assertEqual(choose(pilot, self.obs, request).action_id, "pass")
        self.me["mana"] = {"G": 1}
        self.assertEqual(choose(pilot, self.obs, request).action_id, "cast")
        self.me["mana"] = {}
        self.obs["state"]["turn"]["seq"] += 1
        self.assertEqual(choose(pilot, self.obs, request).action_id, "cast")

    def test_only_projected_unchanged_windows_can_yield(self):
        self.obs["state"]["turn"]["active"] = "B"
        request = decision("priority", ["pass"], yield_modes=["none", "until_public_change"])
        self.assertEqual(choose(LocalPilot(), self.obs, request).choices, {"yield": "until_public_change"})
        self.obs["state"]["stack"] = [{"id": "s", "ctl": "B"}]
        self.assertFalse(choose(LocalPilot(), self.obs, request).choices)
        self.obs["state"]["stack"] = []
        self.obs["principal"] = "pilot:C"
        self.assertFalse(choose(LocalPilot(), self.obs, request).choices)

    def test_equivalent_token_blockers_preserve_every_reference_and_domain(self):
        # Exchangeable combat stats must not erase different granted domains.
        count = 128
        attackers = [f"enemy-{i:03}" for i in range(count)]
        blockers = [f"guard-{i:03}" for i in range(count)]
        self.me["bf"] = [creature(r, 1, 1, tok=1) for r in blockers]
        self.obs["state"]["players"]["B"]["bf"] = [creature(r, 1, 1, tok=1) for r in attackers]
        domains = {r: attackers[i % 2::2] for i, r in enumerate(blockers)}
        request = decision("combat.blockers", ["block"], blockers=blockers, legal_blocks=domains)
        pilot = LocalPilot(milliseconds=1000)
        blocked = choose(pilot, self.obs, request).choices["blocks"]
        self.assertEqual(set(blocked), set(blockers))
        self.assertCountEqual(blocked.values(), attackers)
        self.assertTrue(all(attacker in domains[guard] for guard, attacker in blocked.items()))
        self.assertFalse(pilot.last_metrics["budget_exhausted"])

    def test_flexible_mana_is_not_counted_twice(self):
        sources = [{"G", "U"}, {"R"}]
        self.assertFalse(_fits(Counter(G=1, U=1), Counter(), sources))
        self.assertTrue(_fits(Counter(G=1, U=1, GENERIC=1), Counter(U=1), sources))
        self.assertEqual(len(sources), 2)

    def test_do_not_plan_two_actions_using_the_same_spell_or_target(self):
        self.me["mana"] = {"U": 6}
        self.me["hand"] = [{"id": "one", "mv": 2, "effects": {"spell:front": {"destroy": 1}}}]
        actions = [dict(id=i, card="one", action="cast", target_schema={"groups": [target(["c"])]})
                   for i in ("front", "other")]
        reply = choose(LocalPilot(difficulty=4), self.obs, decision("priority", actions))
        self.assertNotIn("second", reply.reason)

    def test_last_blocker_in_multiplayer(self):
        self.me["life"] = 4
        self.me["bf"] = [creature("guard", 2, 3, k=["Flying"])]
        self.obs["state"]["players"]["C"].update(life=20, bf=[creature("c", 5, 4, k=["Flying"])])
        request = decision("combat.attackers", ["attack"], candidates=["guard"], defenders=["B", "C"])
        self.assertEqual(choose(LocalPilot(difficulty=3), self.obs, request).choices["attackers"], {"guard": "B"})
        self.assertEqual(choose(LocalPilot(difficulty=4), self.obs, request).choices["attackers"], {})
        self.me["bf"][0]["k"].append("Vigilance")
        self.assertTrue(choose(LocalPilot(difficulty=4), self.obs, request).choices["attackers"])

    def test_optional_draw_respects_resources_and_issued_menu(self):
        for n, expected in ((1, "decline"), (9, "draw")):
            self.me["lib_n"] = n
            for choices in (["decline", "draw"], ["draw", "decline"]):
                request = decision("semantic.choice", [{"id": "choose", "action": "choose",
                                   "choice_schema": {"field": "choice", "legal_values": choices}}],
                                   operation="offer_draw", count=2, drawer="A")
                self.assertEqual(choose(LocalPilot(), self.obs, request).choices, {"choice": expected})

    def test_pilot_respects_issued_joint_payment(self):
        spell = {"action": "cast", "id": "cast", "card": "s", "cost_options": [{
            "id": "normal", "choice_schema": {
                "improvise_cards": {"type": "object_ref_array", "legal_refs": ["land", "artifact", "rock"],
                                    "minimum": 0, "maximum": 3}}}]}
        request = decision("priority", ["pass", spell])
        field = request["legal_actions"][1]["form"]["variants"]["options"][0]["fields"][0]
        field["payment_refs"] = ["artifact"]
        for i in range(1, 5):
            response = choose(LocalPilot(difficulty=i), self.obs, request)
            self.assertEqual(response.choices["improvise_cards"], ["artifact"])
        field["payment_refs"] = ["removed"]
        response = choose(LocalPilot(), self.obs, request)
        self.assertNotIn("removed", response.choices["improvise_cards"])

    def test_reordering_public_stack_changes_whether_intervention_is_useful(self):
        state = self.obs["state"]
        self.me["life"] = 3
        self.me["hand"] = [{"id": "counter", "effects": {"spell:front": {"counter_stack_target": 0}}}]
        state["players"]["B"]["life"] = 3
        harm = {"id": "harm", "ctl": "B", "kind": "spell", "targets": ["A"],
                "effects": {"spell:front": {"damage": 3}}}
        rescue = {"id": "rescue", "ctl": "C", "kind": "spell", "targets": ["B"],
                  "effects": {"spell:front": {"damage": 3}}}
        spell = {"id": "answer", "action": "cast", "card": "counter",
                 "target_schema": {"groups": [target(["harm", "rescue"])]}}
        request = decision("priority", ["pass", spell])
        state["stack"] = [rescue, harm]
        self.assertEqual(choose(LocalPilot(), self.obs, request).action_id, "pass")
        state["stack"] = [harm, rescue]
        response = choose(LocalPilot(), self.obs, request)
        self.assertEqual(response.action_id, "answer")
        self.assertEqual(response.choices["targets"], {"t": ["harm"]})

    def test_split_an_open_attack_with_unequal_life_totals(self):
        players = self.obs["state"]["players"]
        players["A"]["bf"] = [creature(f"r{n}", n, 1) for n in (1, 3, 7)]
        for seat, life in zip("BCD", (3, 7, 1)):
            players[seat].update(life=life, bf=[], **{"in": 1})
        req = decision("combat.attackers", ["attack"], candidates=["r7", "r1", "r3"], defenders=["D", "C", "B"])
        self.assertEqual(choose(LocalPilot(), self.obs, req).choices["attackers"],
                         {"r1": "D", "r3": "B", "r7": "C"})

    def test_life_is_not_disposable_when_answering_a_tax(self):
        req = decision("semantic.choice", [{"id": "choose", "action": "choose", "choice_schema": {
            "field": "pay", "legal_values": [True, False]}}], operation="ward_counter_unless_pay",
            payable=True, life_payment=self.me["life"])
        for level in range(1, 5):
            self.assertEqual(choose(LocalPilot(difficulty=level), self.obs, req).choices, {"pay": False})

    def test_seat_secret_invariance_at_every_level(self):
        self.me["mana"] = {"U": 3}
        self.me["hand"] = [creature(r, i, 1, mv=1) for i, r in enumerate("123")]
        actions = [dict(id=r, action="cast", card=r) for r in "123"]
        request = decision("priority", ["pass", *actions])
        for level in range(1, 5):
            outcomes = []
            for name in ("unknown one", "unknown two"):
                view = deepcopy(self.obs)
                view["state"]["players"]["B"]["hand"] = [creature("secret", 99, 99, n=name)]
                view["state"]["players"]["B"]["library"] = [name]
                pilot = LocalPilot(difficulty=level)
                outcomes.append((choose(pilot, view, request), pilot.last_metrics))
                for key in ("secret", name):
                    self.assertNotIn(key, str(outcomes[-1]))
            self.assertEqual(*outcomes)
