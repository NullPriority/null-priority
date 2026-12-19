import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.commander import StartingLife, validate_commander_configuration
from quorune.counter_permission import (
    CounterPermissionSnapshot, CounterProhibitionRule, FixedCounterProhibitionSpec,
)
from quorune.counter_placement import CounterPlacementRequest, prepare_counter_placements
from quorune.counter_state import (
    CounterChange, CounterStateError, commit_counter_changes, plan_counter_changes,
    player_counter_snapshot,
)
from quorune.life_change import LifeChangeRequest, prepare_life_change_batch
from quorune.life_gain_permission import LifeGainPermissionSnapshot, ResolvedLifeGainProhibition
from quorune.life_state import (
    LifeChange, LifeStateError, available_life_for_payment, commit_life_changes,
    commit_life_payments, plan_life_changes, prepare_life_payment,
)
from quorune.model import GameConfig, PlayerState
from quorune.state_based_actions import player_loss_seats
from quorune.team import TeamLedger


def giant():
    config = GameConfig(format_name="two_headed_giant",
                        giant_teams={"A": "red", "B": "red", "C": "blue", "D": "blue"})
    setup = StartingLife.resolve(config, "ACBD")
    players = {s: PlayerState(s, s, life=setup.for_player(s)) for s in "ACBD"}
    state = SimpleNamespace(config=config, players=players, revision=1, event_sequence=0,
                            active_seats=lambda: list(players))
    return SimpleNamespace(state=state, active_seats=list(players))


def poison(seat, amount):
    return CounterChange("player", seat, "poison", amount)


class SharedLedgerTests(unittest.TestCase):
    def test_limits_and_roles(self):
        for variant, seats, expected in (
            ("ordinary", "AB", 20), ("commander", "AB", 40), ("commander", "ABCD", 40),
            ("brawl", "AB", 25), ("brawl", "ABC", 30),
        ):
            with self.subTest(variant=variant, seats=seats):
                plan = StartingLife.resolve(GameConfig(format_name=variant), seats)
                self.assertEqual(tuple((s, expected) for s in seats), plan.totals)
        config = GameConfig(format_name="vanguard", vanguard_modifiers={"A": 3, "B": -4})
        self.assertEqual((("A", 23), ("B", 16)), StartingLife.resolve(config, "AB").totals)
        config.vanguard_modifiers["B"] = True
        with self.assertRaises(ValueError):
            StartingLife.resolve(config, "AB")
        for role in "AB":
            config = GameConfig(format_name="archenemy", archenemy_seat=role)
            replay = GameConfig.from_dict(json.loads(json.dumps(config.to_dict())))
            plan = StartingLife.resolve(replay, "CBA")
            self.assertEqual([40 if s == role else 20 for s in "ABC"],
                             [plan.for_player(s) for s in "ABC"])
        self.assertNotIn("giant_teams", GameConfig().to_dict())

    def test_topology_and_admission(self):
        config = giant().state.config
        replay = GameConfig.from_dict(json.loads(json.dumps(config.to_dict())))
        plan = StartingLife.resolve(replay, "DCBA")
        self.assertEqual((("A", 30), ("C", 30)), plan.totals)
        self.assertEqual(StartingLife.resolve(config, "ACBD"), plan)
        with self.assertRaises(ValueError):
            validate_commander_configuration(config, dict.fromkeys("ABCD"))
        config.giant_teams["D"] = "red"
        with self.assertRaises(ValueError):
            StartingLife.resolve(config, "ABCD")
        config.format_name = "commander"
        with self.assertRaises(ValueError):
            validate_commander_configuration(config, dict.fromkeys("ABCD"))

    def test_life_attribution_and_replay(self):
        host = giant()
        events = []
        host._record_turn_history = lambda kind, **kw: events.append((kind, kw["target"], kw["amount"]))
        plan = plan_life_changes(host, (LifeChange("A", -3), LifeChange("B", 1)))
        self.assertEqual(("A", "B"), plan.changed_players)
        transitions = commit_life_changes(host, plan)
        self.assertEqual([("A", 30, 27), ("B", 27, 28)],
                         [(t.player, t.before, t.after) for t in transitions])
        self.assertEqual([("player_lost_life", "A", 3), ("player_gained_life", "B", 1)], events)
        self.assertEqual(transitions, commit_life_changes(giant(), plan))
        with self.assertRaises(LifeStateError):
            commit_life_changes(host, plan)
        self.assertEqual([28, 28, 30, 30], [host.state.players[s].life for s in "ABCD"])
        commit_life_changes(host, plan_life_changes(host, (LifeChange("B", -11),)))
        self.assertEqual([17, 17], [available_life_for_payment(host, s) for s in "AB"])

    def test_reservations_and_stale_topology(self):
        host = giant()
        commit_life_changes(host, plan_life_changes(host, (LifeChange("B", -25),)))
        a, b = (prepare_life_payment(host, s, 3) for s in "AB")
        with self.assertRaisesRegex(LifeStateError, "Combined"):
            commit_life_payments(host, (a, b))
        self.assertEqual([5, 5], [host.state.players[s].life for s in "AB"])
        commit_life_payments(host, (prepare_life_payment(host, "A", 2), b))
        self.assertEqual([0, 0], [host.state.players[s].life for s in "AB"])
        commit_life_changes(host, plan_life_changes(host, (LifeChange("B", -1),)))
        commit_life_payments(host, (prepare_life_payment(host, "A", 0),))
        self.assertEqual(-1, host.state.players["B"].life)
        host = giant()
        plan = plan_life_changes(host, (LifeChange("B", 3),))
        host.state.config.giant_teams.update(B="blue", C="red")
        with self.assertRaisesRegex(LifeStateError, "team change"):
            commit_life_changes(host, plan)
        self.assertEqual(30, host.state.players["B"].life)

    def test_team_permissions(self):
        host = giant()
        for delta in (3, -3):
            permissions = (LifeGainPermissionSnapshot(("A",)) if delta > 0
                           else LifeGainPermissionSnapshot((), ("A",)))
            requests = tuple(LifeChangeRequest(s, s, delta) for s in "BC")
            batch = prepare_life_change_batch(host, requests, gain_permissions=permissions)
            self.assertEqual([("B", 0), ("C", delta)], [(r.player, r.delta) for r in batch.records])
            commit_life_changes(host, batch.plan)
            self.assertEqual(30, host.state.players["B"].life)
        host._semantic_event_sources = lambda **kwargs: ()
        payable = prepare_life_payment(host, "B", 1)
        host.state.continuous_effects = [
            ResolvedLifeGainProhibition("effect", "source", 1, "A", ("A",),
                                        affected_player_relation="controller")
        ]
        with self.assertRaises(LifeStateError):
            prepare_life_payment(host, "B", 1)
        with self.assertRaises(LifeStateError):
            commit_life_payments(host, (payable,))
        self.assertEqual(0, prepare_life_payment(host, "B", 0).amount)
        self.assertEqual(30, available_life_for_payment(host, "C"))

    def test_reject_divergent_projection_before_writes(self):
        host = giant()
        life = plan_life_changes(host, (LifeChange("C", -4), LifeChange("A", 1)))
        counters = plan_counter_changes(host, (poison("C", 4), poison("A", 1)))
        host.state.players["B"].life = 29
        host.state.players["B"].poison = 1
        with self.assertRaisesRegex(LifeStateError, "Inconsistent|Invalid current life total"):
            commit_life_changes(host, life)
        with self.assertRaisesRegex(CounterStateError, "Inconsistent"):
            commit_counter_changes(host, counters)
        self.assertEqual(30, host.state.players["C"].life)
        self.assertEqual(0, host.state.players["C"].poison)

    def test_singleton_seats_and_scoped_public_data(self):
        host = giant()
        host.state.config = GameConfig()
        host.state.players["A"].zones["hand"].append("secret-card")
        plan = plan_life_changes(host, (LifeChange("A", -1),))
        self.assertNotIn("secret-card", repr(plan))
        self.assertEqual(("A",), plan.changed_players)
        commit_life_changes(host, plan)
        commit_counter_changes(host, plan_counter_changes(host, (poison("A", 1),)))
        self.assertEqual([29, 30], [host.state.players[s].life for s in "AB"])
        self.assertEqual([1, 0], [host.state.players[s].poison for s in "AB"])

    def test_poison_projection_and_removal(self):
        host = giant()
        state = host.state
        plan = plan_counter_changes(host, (poison("A", 1), poison("B", 1), poison("C", 7)))
        transitions = commit_counter_changes(host, plan)
        self.assertEqual([("A", 1), ("B", 2), ("C", 7)],
                         [(t.subject_id, t.after) for t in transitions])
        self.assertEqual(transitions, commit_counter_changes(giant(), plan))
        self.assertEqual(7, TeamLedger.read(state).poison_total(state, "CD"))
        commit_counter_changes(host, plan_counter_changes(host, (
            poison("A", 3), CounterChange("player", "A", "energy", 1))))
        self.assertEqual(5, state.players["B"].poison)
        commit_counter_changes(host, plan_counter_changes(host, (poison("B", -2),)))
        self.assertEqual({"poison": 3, "energy": 1}, player_counter_snapshot(state.players["A"]))
        self.assertEqual({"poison": 3}, player_counter_snapshot(state.players["B"]))
        commit_counter_changes(host, plan_counter_changes(host, (poison("A", -3),)))
        self.assertEqual({}, player_counter_snapshot(state.players["B"]))
        self.assertEqual(7, state.players["D"].poison)

    def test_poison_stale_batch_and_threshold(self):
        host = giant()
        plan = plan_counter_changes(host, (poison("C", 2), poison("A", 1)))
        commit_counter_changes(host, plan_counter_changes(host, (poison("B", 14),)))
        with self.assertRaises(CounterStateError):
            commit_counter_changes(host, plan)
        self.assertEqual(0, host.state.players["D"].poison)
        self.assertEqual((), player_loss_seats(host.state, "ABCD"))
        commit_counter_changes(host, plan_counter_changes(host, (poison("A", 1),)))
        self.assertEqual(("A", "B"), player_loss_seats(host.state, "ABCD"))

    def test_poison_immunity(self):
        host = giant()
        permissions = CounterPermissionSnapshot((CounterProhibitionRule(
            FixedCounterProhibitionSpec("player", "you", "poison"), "source", "A"),))
        requests = (CounterPlacementRequest("player", "B", "poison", 1, "C"),
                    CounterPlacementRequest("player", "C", "poison", 1, "C"),
                    CounterPlacementRequest("player", "B", "energy", 1, "C"))
        with patch("quorune.semantic_runtime.counter_permissions.collect_counter_permissions",
                   return_value=permissions), patch(
                       "quorune.counter_placement.collect_counter_placement_replacement_effects",
                       return_value=()):
            result = prepare_counter_placements(host, requests)
        self.assertEqual([("B", 0), ("C", 1), ("B", 1)],
                         [(e.affected_player, e.payload["amount"]) for e in result.events])
