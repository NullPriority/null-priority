"""Adversarial checks for the actor-local decision audit."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

if __package__:
    from . import losses
else:
    import losses


def fixture():
    actor = 2
    players = [
        {"seat": seat, "life": life, "eliminated": False, "library": 6}
        for seat, life in enumerate([25, 40, 3, 43])
    ]
    objects = [
        {"value": {"kind": "target", "target": {"kind": "player", "seat": 0}}},
        {"value": {"kind": "target", "target": {"kind": "object", "object": 1}},
         "controller": 1, "name": "Threat", "power": 3, "toughness": 3},
    ]
    slot = {"id": "target_0", "options": objects, "selected": [deepcopy(objects[0])]}
    offers = [{"action": {"kind": "cast"}, "source_name": "Bolt", "slots": [slot]}]
    context = {"offers": offers, "active": actor, "players": players, "stack_depth": 0}
    return context, {"Bolt": {"type": "burn", "count": 4}}


class LocalObjectiveTests(unittest.TestCase):
    def setUp(self):
        self.context, self.facts = fixture()

    def grade(self):
        return losses.objective(2, "Draw", self.context, 0, self.facts)

    def test_burn_survival_review_requires_offered_opposing_body(self):
        finding = self.grade()
        self.assertEqual((finding.score, finding.option), (1, 1))
        target = self.context["offers"][0]["slots"][0]["options"][1]
        for change in ({"controller": 2}, {"toughness": 5}, {"power": 1}):
            old = deepcopy(target)
            target.update(change)
            self.assertIsNone(self.grade().score)
            target.update(old)

    def test_discounted_life_total_is_not_assumed(self):
        self.context["players"][0]["life"] = 6
        self.assertIsNone(self.grade().score)
        self.context["players"][0]["life"] = 4
        self.assertEqual(self.grade().score, 4)
        slot = self.context["offers"][0]["slots"][0]
        slot["selected"] = [deepcopy(slot["options"][1])]
        self.assertEqual(self.grade().reason, "possible_finish")

    def test_selected_value_must_belong_to_issued_domain(self):
        self.context["offers"][0]["slots"][0]["selected"][0]["value"]["target"]["seat"] = 1
        with self.assertRaisesRegex(ValueError, "not offered"):
            self.grade()

    def test_outcome_shadow_and_policy_are_not_scoring_inputs(self):
        expected = self.grade()
        self.context.update(outcome={"winner": 2}, shadow_logits=[1e9], step_after="cleanup")
        self.assertEqual(self.grade(), expected)
        self.context["players"][2]["life"] = 30
        self.assertEqual(self.grade().score, 2)

    def test_mandatory_pass_abstains_and_draw_respects_current_capacity(self):
        self.facts["Bolt"] = {"type": "draw", "count": 6}
        self.assertEqual(self.grade().score, 3)
        self.context["players"][2]["library"] = 5
        self.assertEqual(self.grade().score, 0)
        self.context["offers"][0]["action"]["kind"] = "pass"
        self.assertIsNone(self.grade().score)

    def test_gear_not_scored_is_a_review_lead_only(self):
        self.facts["Bolt"] = {"type": "equip"}
        self.context["offers"][0]["action"]["kind"] = "activate"
        self.context["offers"][0]["slots"][0]["options"][1]["controller"] = 2
        self.context["offers"].append({"action": {"kind": "pass"}, "source_name": None})
        row = dict(review=self.context, actor=2, chosen_index=1, offer_kinds=["Activate", "Pass"],
                   policy_trace=dict(offers=[dict(status="excluded"), dict(status="chosen")], details=[]))
        self.assertEqual(losses.cues(row, self.facts), {"equipment_not_scored"})
        self.assertIsNone(losses.objective(2, "PrecombatMain", self.context, 1, self.facts).score)
        self.context["stack_depth"] = 1
        self.assertFalse(losses.cues(row, self.facts))

    def test_identity_and_final_turn_drift(self):
        row = dict(seed=4, first=2, decks=["a", "b", "c", "d"], budget=5,
                   policies=["v7"] * 4, turns=2, decisions=1, outcome={"winner": 1})
        header = dict(catalog="abc", profile="commander_review", schema=2, provenance={"x": 1})
        trace = SimpleNamespace(header=dict(row, **header, format=2), rows=[dict(turn=2)],
                                result=dict(stop="terminal", decisions=1, outcome={"winner": 1},
                                            replay_verified=True))
        losses.match(trace, row, header)
        for field, value in (("first", 1), ("turns", 3), ("decisions", 2), ("outcome", {"winner": 2})):
            with self.assertRaises(ValueError):
                losses.match(trace, dict(row, **{field: value}), header)


    def test_repeated_offer_has_one_seat_turn_per_game(self):
        row = dict(turn=1, selected="Pass", reason="pass", flags="equipment_not_scored",
                   score=None, shadow_gap=1)
        stats = losses.group_stats([[row, row], [row]])
        self.assertEqual(stats["cues"]["equipment_not_scored"], 3)
        self.assertEqual(stats["cue_seat_turns"]["equipment_not_scored"], 2)
        self.assertEqual(stats["cue_seat_games"]["equipment_not_scored"], 2)


class PositionTests(unittest.TestCase):
    @staticmethod
    def body(i, power=2, keywords=()):
        return dict(object=dict(id=i, incarnation=1), name="Body", types=["creature"],
                    power=power, keywords=keywords, tapped=False, face_down=False)

    def setUp(self):
        self.review, self.facts = fixture()
        self.review["position"] = dict(
            players=[dict(seat=i, hand=[], battlefield=[]) for i in range(4)],
            attacks=[], blocks=[], stack=[])
        self.boards = self.review["position"]["players"]
        self.me = self.boards[2]
        self.offer = self.review["offers"][0]

    def grade(self):
        return losses.objective(2, "DeclareAttackers", self.review, 0, self.facts)

    def test_fresh_haste_window_needs_a_clear_lane_and_library(self):
        body = self.body(44)
        body["held_since_start"] = False
        self.me["battlefield"] = [body]
        self.offer["source_name"] = "Cantrip"
        self.facts["Cantrip"] = {"type": "trick", "keywords": ["haste"], "count": 1}
        self.offer["slots"][0]["options"][1]["value"]["target"]["object"] = body["object"]
        self.offer["slots"][0]["selected"] = []
        self.review["offers"].append({"action": {"kind": "pass"}, "source_name": None, "slots": []})

        def grade():
            return losses.objective(2, "PrecombatMain", self.review, 1, self.facts)
        self.assertEqual(grade().reason, "haste_window_review")
        body["held_since_start"] = True
        self.assertEqual(grade().reason, "pass")
        body["held_since_start"] = False
        self.review["players"][2]["library"] = 1
        self.assertEqual(grade().reason, "pass")
        self.review["players"][2]["library"] = 5
        for p in self.boards:
            if p["seat"] != 2:
                p["battlefield"] = [self.body(80 + p["seat"])]
        self.assertEqual(grade().reason, "pass")

    def test_only_the_visible_cast_source_can_earn_body_credit(self):
        body = self.body(39)
        body["toughness"] = 3
        self.me["hand"] = [body]
        self.offer["action"]["source"] = self.body(99)["object"]
        score = lambda: losses.objective(2, "PrecombatMain", self.review, 0, {})
        self.assertIsNone(score().score)
        self.offer["action"]["source"] = body["object"]
        self.assertEqual(score().reason, "deploy_body")
        self.review["stack_depth"] = 1
        self.assertIsNone(score().score)

    def test_unseen_hand_must_not_enter_a_grade(self):
        self.boards[3]["hand"] = [self.body(103)]
        with self.assertRaisesRegex(ValueError, "foreign hand"):
            self.grade()

    def test_opening_needs_exactly_visible_hand(self):
        self.offer["action"] = dict(kind="keep")
        self.me["hand"] = [self.body(i) for i in range(7)]
        self.me["hand"][0]["types"] = ["land"]
        self.assertIsNone(self.grade().score)
        self.me["hand"][1]["types"] = ["land"]
        self.assertEqual(self.grade().score, 3)
        self.me["hand"][4]["name"] = None
        self.assertIsNone(self.grade().score)

    def test_evasion_and_joint_lethal_do_not_count_one_attacker_twice(self):
        self.me["battlefield"] = [self.body(1, 2, ["flying"]), self.body(2, 2)]
        self.offer["action"] = dict(kind="declare_attackers")
        self.review["players"][0]["life"] = 4
        op = [dict(value=dict(target=dict(kind="player", seat=s))) for s in (0, 1)]
        self.offer["slots"] = [dict(id=f"{i + 1}:1", options=op, selected=[op[i]], max=1)
                               for i in (0, 1)]
        self.assertEqual(self.grade().reason, "concentration_review")
        self.offer["slots"][1]["selected"] = [op[0]]
        self.assertEqual(self.grade().reason, "visible_open_finish")
        self.boards[0]["battlefield"] = [self.body(3, 2)]
        self.assertIsNone(self.grade().score)
        self.review["players"][0]["life"] = 2
        self.assertEqual(self.grade().reason, "visible_open_finish")
        self.boards[0]["battlefield"][0]["keywords"] = ["reach"]
        self.assertIsNone(self.grade().score)

    def test_ordinary_block_can_save_actor_but_menace_or_trample_needs_review(self):
        threat = self.body(7, 3)
        self.boards[1]["battlefield"] = [threat]
        self.me["battlefield"] = [self.body(1)]
        self.offer["action"] = dict(kind="declare_blockers")
        option = dict(value=dict(target=dict(kind="object", object=threat["object"])))
        self.review["position"]["attacks"] = [dict(attacker=threat["object"], defender=2)]
        self.offer["slots"] = [dict(id="1:1", options=[option], selected=[], max=1)]
        self.assertEqual(self.grade().reason, "unblocked_lethal_review")
        for keyword in ("menace", "trample"):
            threat["keywords"] = [keyword]
            self.assertIsNone(self.grade().score)
        threat["keywords"] = []
        self.offer["slots"][0]["selected"] = [option]
        self.assertEqual(self.grade().reason, "intercepted_apparent_lethal")
        self.review["position"]["attacks"][0]["permanent"] = {"object": dict(id=11)}
        self.assertIsNone(self.grade().score)


if __name__ == "__main__":
    unittest.main()
