"""Focused public-value tests. The live GameService comparisons establish the actual outcomes."""
from types import SimpleNamespace as NS
import unittest

from quorune.local_ai_clock import wide_finish
from quorune.local_ai_horizon import Horizon, _event_value
from quorune.local_ai_outlook import combat_change
from quorune.local_ai_race import covers_return, preserve_life


def creature(ref, p, q, *keywords, tapped=False):
    return dict(id=ref, t="Creature", p=p, q=q, k=list(keywords), tap=tapped, zone="bf")


def board(allies, rivals, ours=1, theirs=5):
    players = {"A": {"life": ours}, "B": {"life": theirs}}
    groups = {"A": allies, "B": rivals}
    return NS(seat="A", players=players, me=players["A"], boards=groups,
              controller={c["id"]: seat for seat, group in groups.items() for c in group},
              cards={c["id"]: c for group in groups.values() for c in group}, mana_sources=set(),
              turn={"active": "A", "phase": "precombat_main", "step": "main"},
              combat={"atk": {}, "blk": {}}, stack=[], lands=3)


def spell():
    return NS(kind="cast", choices={}, action={})


def batch_pair():
    prize = dict(id="prize", t="Enchantment",
                 forecast={"on": {"trigger": "creature.enter", "controller_event": True}},
                 effects={"on": {"damage_each_opponent": 1}})
    wave = dict(id="wave", t="Sorcery", m="{2}{R}", mv=3,
                forecast={"spell:front": {"tokens": 3, "token_types": ["creature"],
                                          "token_power": 1, "token_toughness": 1}})
    return prize, wave


class PublicTactics(unittest.TestCase):
    def test_token_count_excludes_noncreatures_and_suppressed_arrivals(self):
        prize, wave = batch_pair()
        self.assertEqual(_event_value(prize, wave, False), 9)
        self.assertEqual(_event_value(prize, wave, True), 0)
        wave["forecast"]["spell:front"]["token_types"] = ["artifact"]
        self.assertEqual(_event_value(prize, wave, False), 0)

    def test_preexisting_trigger_cannot_earn_again_for_already_available_partner(self):
        prize, wave = batch_pair()
        h = Horizon.__new__(Horizon)
        h.board = NS(hand=[wave], castable={"wave"})
        h.funds = NS(can_untap_into=lambda *args: True)
        h.reward, h.tax, h.silenced, h.race = {}, 0, False, None
        self.assertEqual(h._continuation([prize], [], set()), (0., None))
        self.assertGreater(h._continuation([prize], [prize], set())[0], 0)
        self.assertEqual(h._continuation([prize], [prize], {"wave"}), (0., None))
        h.funds = NS(can_untap_into=lambda *args: False)
        self.assertEqual(h._continuation([prize], [prize], set()), (0., None))

    def test_team_pressure_respects_blockers_and_damage_prevention(self):
        _, wave = batch_pair()
        blocker = creature("guard", 1, 4)
        self.assertTrue(wide_finish(board([], [blocker], theirs=2), wave))
        self.assertFalse(wide_finish(board([], [blocker], theirs=3), wave))
        prevention = {"id": "ward", "forecast": {"a": {"prevent_half": True}}}
        self.assertFalse(wide_finish(board([], [blocker, prevention], theirs=2), wave))

    def test_haste_can_close_now_but_no_double_using_mana_creatures(self):
        payer = creature("mana", 1, 1)
        fast = creature("haste", 4, 3, "haste")
        def close(b):
            return combat_change(b, spell(), fast, (), {}, {})
        game = board([payer], [], theirs=5)
        self.assertGreaterEqual(close(game)[0], 300)
        game.mana_sources.add("mana")
        self.assertIsNone(close(game))
        self.assertIsNone(close(board([payer], [creature("guard", 2, 5)])))
        fast["forecast"] = {"continuous": {"enters_tapped": True}}
        self.assertIsNone(close(board([payer], [])))

    def test_a_clear_that_kills_the_only_guard_is_not_a_rescue(self):
        guard = creature("guard", 2, 2)
        low = creature("flyer", 1, 1, "flying", tapped=True)
        high = creature("other", 3, 3, tapped=True)
        sweep = {"damage_fixed_set": 2, "_creature_sweep": 1}
        self.assertIsNone(preserve_life(board([guard],[low,high]), spell(), {}, (), sweep))
        high["q"] = 2
        self.assertGreater(preserve_life(board([guard],[low,high]), spell(), {}, (), sweep)[0], 100)
        high["k"] = ["indestructible"]
        self.assertIsNone(preserve_life(board([guard],[low,high]), spell(), {}, (), sweep))

    def test_relevant_blocking_lane_controls_the_equipment_choice(self):
        guard = creature("guard", 2, 2, "vigilance")
        flyer = creature("sky", 1, 1, "flying", tapped=True)
        gear = {"id":"gear", "t":"Artifact Equipment", "forecast":{"bonus":{"adds":["flying"]}}}
        game = board([guard,gear], [flyer])
        self.assertTrue(covers_return(game, gear, "guard"))
        gear["forecast"]["bonus"] = {"add_power": 3, "add_toughness": 3}
        self.assertFalse(covers_return(game, gear, "guard"))

    def test_pending_trample_can_redirect_a_bounce_but_an_unblocked_flyer_still_counts(self):
        def ranked(guardian, first, second, boosted):
            b = board([guardian], [first, second], ours=1)
            b.turn = {"active":"B", "phase":"combat", "step":"declare_attackers"}
            b.combat["atk"] = {"left":"A","right":"A"}
            b.stack = [{"id":"trick","ctl":"B","targets":[boosted]}]
            b.cards["trick"] = {"id":"trick", "kind":"spell",
                "forecast":{"spell:front":{"granted":"trample", "toughness":1}},
                "effects":{"spell:front":{"modify_stats_until_end_of_turn":3}}}
            return [combat_change(b, spell(), {}, [ref], {"bounce":0}, {})[0] for ref in ("left","right")]
        p, q = creature("left",3,3), creature("right",3,3)
        guard = creature("guard",4,4)
        self.assertEqual(ranked(guard,p,q,"left"),list(reversed(ranked(guard,p,q,"right"))))
        self.assertGreater(ranked(guard,p,q,"left")[0],300)
        p["k"] = ["flying"]
        guard["q"] = 9
        left, right = ranked(guard,p,q,"right")
        self.assertGreater(left,right)

"""These checks use the helper constructors in test_tactical.py."""
from quorune.local_ai_outlook import risky_arrival
from quorune.local_ai_lines import SequenceSearch


class TimingTests(unittest.TestCase):
    def test_disclosed_entry_damage_is_risk_only_when_not_suppressed(self):
        hazard = dict(id="permanent", forecast={"t": {"trigger": "creature.enter"}}, effects={"t": {"damage": 2}})
        active = board([], [hazard])
        self.assertTrue(risky_arrival(active, 2))
        self.assertFalse(risky_arrival(active, 3))
        suppressor = dict(id="disabler", forecast={"s":{"silences_entry": True}})
        self.assertFalse(risky_arrival(board([suppressor], [hazard]), 1))
        hazard["forecast"]["t"]["controller_event"] = True
        self.assertFalse(risky_arrival(active, 2))

    def test_postcombat_reservation_does_not_outlive_its_cast_or_public_turn(self):
        hero = creature("guard", 2, 2, "vigilance")
        lands = [dict(id=f"source-{i}",t="Land",produced_mana=["R"]) for i in range(2)]
        game = board([hero, *lands], [creature("wing", 1, 1, "flying", tapped=True)])
        reset = dict(id="reset",t="Sorcery",mv=2)
        other = dict(id="instant",t="Instant",mv=1)
        game.cards.update(reset=reset,instant=other)
        game.hand = [reset,other]
        clear = NS(kind="cast",action={"card":"reset"},choices={},
                   effects={"_creature_sweep":1,"damage_fixed_set":2})
        alternative = NS(kind="cast",action={"card":"instant"},choices={},effects={"damage":1})
        scorer = NS(history=NS(identity=("pilot:A","game-1"),turn=10),combinations=[])
        planner = SequenceSearch(scorer)
        self.assertTrue(planner._attack_first(game, (136.,clear,"")))
        game.turn["phase"] = "combat"
        self.assertTrue(planner._attack_first(game, (20.,alternative,"")))
        self.assertFalse(planner._attack_first(game, (310.,alternative,"")))
        game.stack = [{"id":"new"}]
        self.assertFalse(planner._attack_first(game, (20.,alternative,"")))
        game.stack.clear()
        game.hand = [other]
        self.assertFalse(planner._attack_first(game, (20.,alternative,"")))
        game.hand = [reset,other]
        scorer.history.turn += 1
        self.assertFalse(planner._attack_first(game, (20.,alternative,"")))
        scorer.history.identity = ("pilot:A","game-2")
        scorer.history.turn -= 1
        self.assertFalse(planner._attack_first(game, (20.,alternative,"")))

    def test_single_trick_requires_a_ready_target_and_an_open_lane(self):
        hero = creature("unit",8,8)
        blocker = creature("guard",2,2,tapped=True)
        blocker["forecast"] = {"rule":{"trigger":"combat.declaration"}}
        game = board([hero],[blocker],theirs=11)
        game.hand = []
        game.cards.update(fast=creature("fast",6,1,"haste"),pump=dict(id="pump",t="Instant"))
        alternative=NS(action={"card":"fast"},effects={},choices={},kind="cast")
        buff=NS(action={"card":"pump"},effects={"modify_stats_until_end_of_turn":3},
                choices={"targets":{"target_0":["unit"]}},kind="cast")
        scorer=NS(history=NS(identity=("pilot:A","game-1"),turn=5),combinations=[buff])
        planner=SequenceSearch(scorer)
        top=(301.,alternative,"")
        self.assertTrue(planner._attack_first(game,top))
        blocker["tap"]=False
        self.assertFalse(planner._attack_first(game,top))
        blocker["tap"]=True
        hero["summoning_sick"]=True
        self.assertFalse(planner._attack_first(game,top))
