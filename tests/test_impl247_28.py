import json
import unittest
from types import SimpleNamespace

from quorune.characteristic_fragments import CharacteristicQuantityScope as Scope
from quorune.commander import StartingLife, validate_commander_configuration
from quorune.counter_permission import (
    CounterPermissionSnapshot, CounterProhibitionRule, FixedCounterProhibitionSpec,
)
from quorune.counter_state import (
    CounterChange, commit_counter_changes, plan_counter_changes, player_counter_snapshot,
)
from quorune.damage_results import (
    DamageResultError, commit_damage_result_plan, plan_damage_result_commit,
    prepare_damage_results, project_damage_result_host,
)
from quorune.life_gain_permission import (
    LifeGainPermissionSnapshot, ResolvedLifeGainProhibition, temporary_opponent_life_gain_effect,
)
from quorune.life_state import (
    LifeChange, LifeStateError, commit_life_changes, commit_life_payments, plan_life_changes,
    prepare_life_payment,
)
from quorune.model import GameConfig, GameState, PlayerState
from quorune.replacement_effects import ReplaceableEvent
from quorune.rules.live_modifier_quantities import (
    current_half_starting_life_count, current_modifier_quantity, current_player_life_total,
)
from quorune.semantic_runtime.life_prohibitions import (
    apply_temporary_life_gain_prohibition, collect_life_gain_permissions,
)
from quorune.state_based_actions import player_loss_seats
from quorune.team import TeamLedger


def table(config=None, seats="ACBD"):
    config = config or GameConfig(format_name="two_headed_giant",
                                  giant_teams={"A": "1", "B": "1", "C": "2", "D": "2"})
    config = GameConfig.from_dict(json.loads(json.dumps(config.to_dict())))
    setup = StartingLife.resolve(config, seats)
    players = {p: PlayerState(p, p, life=setup.for_player(p)) for p in seats}
    state = GameState("test", config, players, {}, {}, {}, list(players), None, None)
    state.continuous_effects = []
    return SimpleNamespace(state=state, active_seats=list(players), apnap_order=state.active_seats,
                           _semantic_event_sources=lambda **kw: (), _next_ref=lambda prefix: prefix + "1",
                           _log=lambda *args, **kw: None, _next_zone_timestamp=lambda: 1)


def hit(player, amount, *keywords, source="C"):
    return ReplaceableEvent(
        event_id="hit:" + player, kind="damage", affected_player=player,
        payload={"target": player, "target_kind": "player", "source": "creature-" + source,
                 "source_controller": source, "source_types": ["creature"],
                 "source_keywords": list(keywords), "amount": amount, "combat": True,
                 "source_toxic_value": 1 if "toxic" in keywords else 0},
    )


def poison(host, *changes):
    return commit_counter_changes(host, plan_counter_changes(host, tuple(
        CounterChange("player", seat, "poison", amount) for seat, amount in changes
    )))


def opponents(host, player):
    return current_modifier_quantity(host, SimpleNamespace(controller=player),
                                     SimpleNamespace(scope=Scope.OPPONENT_POISON_COUNTERS))


class TeamIntegrationTests(unittest.TestCase):
    def test_damage_projection_detaches_both_pools(self):
        host = table()
        host.state.players["B"].zones["hand"].append("private")
        events = (hit("A", 3, "toxic"), hit("C", 1, "lifelink", source="B"))
        prepared = prepare_damage_results(host, events, effects=())
        self.assertNotIn("private", repr(prepared))
        plan = plan_damage_result_commit(host, prepared)
        shadow = project_damage_result_host(host, plan)
        self.assertEqual([(28, 1), (28, 1), (29, 0), (29, 0)],
                         [(shadow.state.players[s].life, shadow.state.players[s].poison)
                          for s in "ABCD"])
        self.assertEqual([(30, 0)] * 4, [(p.life, p.poison) for p in host.state.players.values()])
        self.assertEqual([("A", -3), ("B", 1), ("C", -1)],
                         [(t.player, t.requested_delta) for t in plan.life.transitions])
        result = commit_damage_result_plan(host, plan)
        self.assertEqual(("A", "B", "C", "D"), result.changed_players)
        replay = table()
        self.assertEqual(result, commit_damage_result_plan(replay, plan))
        self.assertEqual([28, 28, 29, 29], [current_player_life_total(host, p) for p in "ABCD"])

    def test_poison_permission_precedes_infect_and_toxic(self):
        for relation, expected in (("you", (0, 0, 3, 3)), ("opponent", (3, 3, 0, 0))):
            host = table()
            permissions = CounterPermissionSnapshot((CounterProhibitionRule(
                FixedCounterProhibitionSpec("player", relation, "poison"), "source", "A"),))
            prepared = prepare_damage_results(host, (hit("B", 2, "infect", "toxic"),
                                                      hit("D", 2, "infect", "toxic")),
                                              effects=(), counter_permissions=permissions)
            plan = plan_damage_result_commit(host, prepared)
            projected = project_damage_result_host(host, plan)
            self.assertEqual(expected, tuple(projected.state.players[p].poison for p in "ABCD"))
            self.assertEqual((0, 0, 0, 0), tuple(host.state.players[p].poison for p in "ABCD"))
            commit_damage_result_plan(host, plan)
            self.assertEqual(expected, tuple(host.state.players[p].poison for p in "ABCD"))
            self.assertEqual([30] * 4, [p.life for p in host.state.players.values()])

    def test_stale_damage_rejects_before_mutation(self):
        host = table()
        prepared = prepare_damage_results(host, (hit("B", 2, "infect"), hit("D", 4)), effects=())
        plan = plan_damage_result_commit(host, prepared)
        host.state.config.giant_teams.update(A="2", C="1")
        with self.assertRaisesRegex(DamageResultError, "Stale shared"):
            plan_damage_result_commit(host, prepared)
        with self.assertRaises(DamageResultError):
            commit_damage_result_plan(host, plan)
        self.assertEqual([(30, 0)] * 4, [(p.life, p.poison) for p in host.state.players.values()])

    def test_opponent_scope_and_payment_recheck(self):
        host = table()
        payment = prepare_life_payment(host, "B", 1)
        apply_temporary_life_gain_prohibition(host, "A", temporary_opponent_life_gain_effect())
        self.assertEqual(("C", "D"), host.state.continuous_effects[0].denied_players)
        self.assertEqual(LifeGainPermissionSnapshot(("C", "D")), collect_life_gain_permissions(host))
        host.state.continuous_effects.append(ResolvedLifeGainProhibition(
            "e2", "source", 2, "A", ("A",), affected_player_relation="controller"))
        permissions = collect_life_gain_permissions(host)
        self.assertEqual(("A", "B"), permissions.denied_loss_players)
        with self.assertRaises(LifeStateError):
            commit_life_payments(host, (prepare_life_payment(host, "C", 2), payment))
        commit_life_payments(host, (prepare_life_payment(host, "B", 0),))
        self.assertEqual([30] * 4, [p.life for p in host.state.players.values()])

    def test_damage_denials_and_poison_quantity(self):
        host = table()
        prepared = prepare_damage_results(
            host, (hit("B", 3, "lifelink", source="D"),), effects=(),
            gain_permissions=LifeGainPermissionSnapshot(("C",), ("A",)))
        self.assertFalse(plan_damage_result_commit(host, prepared).life.transitions)
        poison(host, ("A", 4), ("C", 4), ("D", 3))
        self.assertEqual(7, opponents(host, "B"))
        poison(host, ("D", -6))
        self.assertEqual(1, opponents(host, "A"))
        self.assertEqual({"poison": 1}, player_counter_snapshot(host.state.players["C"]))
        host.state.players["C"].poison = 2
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            opponents(host, "B")

    def test_coalition_life_and_individual_poison(self):
        host = table(GameConfig(format_name="archenemy_commander", archenemy_seat="C"))
        with self.assertRaises(ValueError):
            validate_commander_configuration(host.state.config, host.state.players)
        self.assertEqual([60] * 4, [p.life for p in host.state.players.values()])
        commit_life_payments(host, tuple(prepare_life_payment(host, p, 10) for p in "ABD"))
        self.assertEqual([30, 30, 60, 30], [host.state.players[p].life for p in "ABCD"])
        poison(host, ("A", 6), ("B", 4), ("C", 9))
        self.assertEqual((), player_loss_seats(host.state, "ABCD"))
        self.assertEqual((10, 9), (opponents(host, "C"), opponents(host, "B")))
        poison(host, ("B", 6), ("C", 1))
        self.assertEqual(("B", "C"), player_loss_seats(host.state, "ABCD"))
        self.assertEqual([6, 10, 10, 0], [host.state.players[p].poison for p in "ABCD"])
        commit_life_changes(host, plan_life_changes(host, (LifeChange("D", -30),)))
        self.assertEqual(tuple("DACB"), player_loss_seats(host.state, iter("DACB")))

    def test_team_loss_and_malformed_profiles(self):
        host = table()
        host.state.players["B"].attempted_empty_draw = True
        self.assertEqual(("B", "A"), player_loss_seats(host.state, "DBCA"))
        host.state.config.archenemy_seat = "C"
        with self.assertRaises(ValueError):
            TeamLedger.read(host.state)
        host.state.config.format_name = "archenemy_commander"
        with self.assertRaises(ValueError):
            TeamLedger.read(host.state)
        host.state.config.giant_teams = None
        host.state.config.archenemy_seat = "unknown"
        with self.assertRaises(ValueError):
            TeamLedger.read(host.state)

    def test_half_starting_life_uses_profile_and_opponents(self):
        for config, seats, life in (
            (GameConfig(format_name="ordinary"), "AB", 20),
            (GameConfig(format_name="brawl"), "AB", 25),
            (GameConfig(format_name="brawl"), "ABC", 30),
            (GameConfig(format_name="vanguard", vanguard_modifiers={"A": 3, "B": -4}), "AB", 16),
            (GameConfig(format_name="archenemy", archenemy_seat="B"), "ABC", 40),
        ):
            host = table(config, seats)
            self.assertEqual(life, host.state.players["B"].life)
            scope = Scope.OPPONENTS_BELOW_HALF_STARTING_LIFE
            host.state.players["B"].life = (life + 1) // 2
            self.assertEqual(0, current_half_starting_life_count(host.state, "A", scope))
            host.state.players["B"].life -= 1
            self.assertEqual(1, current_half_starting_life_count(host.state, "A", scope))
        host = table()
        commit_life_changes(host, plan_life_changes(host, (LifeChange("A", -20), LifeChange("C", -15))))
        self.assertEqual(0, current_half_starting_life_count(host.state, "B", scope))
        self.assertEqual(2, current_half_starting_life_count(host.state, "D", scope))

    def test_coalition_immunity_is_individual(self):
        host = table(GameConfig(format_name="archenemy_commander", archenemy_seat="D"))
        permissions = CounterPermissionSnapshot((CounterProhibitionRule(
            FixedCounterProhibitionSpec("player", "you", "poison"), "source", "A"),))
        prepared = prepare_damage_results(host, (hit("A", 3, "infect", source="D"),
                                                  hit("B", 3, "infect", source="D")),
                                          effects=(), counter_permissions=permissions)
        plan = plan_damage_result_commit(host, prepared)
        self.assertEqual(("B",), plan.changed_players)
        commit_damage_result_plan(host, plan)
        self.assertEqual([0, 3, 0, 0], [host.state.players[p].poison for p in "ABCD"])

    def test_regular_archenemy_allies_have_individual_life(self):
        host = table(GameConfig(format_name="archenemy", archenemy_seat="D"))
        apply_temporary_life_gain_prohibition(host, "B", temporary_opponent_life_gain_effect())
        self.assertEqual(("D",), collect_life_gain_permissions(host).denied_players)
        commit_life_changes(host, plan_life_changes(host, (LifeChange("B", -5),)))
        self.assertEqual([20, 15, 20, 40], [host.state.players[p].life for p in "ABCD"])
        poison(host, ("A", 1), ("C", 4), ("D", 7))
        self.assertEqual((7, 5), (opponents(host, "B"), opponents(host, "D")))
