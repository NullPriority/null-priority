"""Opening policies and seat-relative multiplayer restrictions."""
from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.card_programs.runtime import _FixedPublicStateSnapshotResolver
from quorune.continuous_conditions import FixedPublicStateFact
from quorune.fixed_damage_set import snapshot_fixed_damage_set
from quorune.fixed_damage_set_model import FixedDamageSetSpec, PlayerDamageGroup, PlayerDamageRelation
from quorune.model import GameConfig
from quorune.next_turn_attack_restriction_model import ResolvedDirectionalAttackRestriction
from quorune.replacement.damage_redirection import seal_damage_influence
from quorune.replacement.model import ReplacementEffectError
from quorune.rules.influence import eligible_choosers, influence_at_turn_start
from quorune.rules.influence_snapshot import InfluenceError
from quorune.rules.next_turn_attack_restrictions import attack_declaration_targets


SEATS = tuple("ABCD")


def giant():
    return GameConfig(format_name="two_headed_giant", giant_teams=dict(zip(SEATS, "1122")))


def table():
    players = {s: NS(in_game=True, zones={"hand": [None] * n})
               for s, n in zip(SEATS, (3, 4, 5, 2))}
    state = NS(config=giant(), players=players, turn_order=SEATS, continuous_effects=(),
               cards={}, influence_snapshot=influence_at_turn_start(SEATS, 1))
    return NS(state=state, active_seats=SEATS)


class MultiplayerTests(TestCase):
    def test_opening_policy_roundtrip(self):
        for config, count, free, draw in (
            (GameConfig(format_name="brawl"), 2, 1, False),
            (GameConfig(profile="commander_duel"), 4, 1, True),
            (GameConfig(profile="commander_multiplayer"), 2, 0, False),
            (giant(), 4, 1, False),
        ):
            restored = GameConfig.from_dict(config.to_dict())
            self.assertEqual(restored.effective_free_mulligans(count), free)
            self.assertIs(restored.effective_first_player_draws(count), draw)

    def test_attack_uses_protector_and_frozen_seats(self):
        host = table()
        walkers = [{"id": s.lower(), "controller": s} for s in SEATS]
        battles = [{"id": "near", "controller": "C", "protector": "D"},
                   {"id": "far", "controller": "D", "protector": "C"}]
        self.assertEqual(attack_declaration_targets(host, "A", walkers, battles), ["D", "d", "near"])
        host.active_seats = tuple("ABC")
        self.assertEqual(attack_declaration_targets(host, "A", walkers, battles), [])
        host.state.influence_snapshot = influence_at_turn_start(host.active_seats, 1)
        self.assertEqual(attack_declaration_targets(host, "A", walkers, battles), ["C", "c", "far"])

    def test_direction_skips_ally_before_range_filter(self):
        host = table()
        host.state.continuous_effects = (
            ResolvedDirectionalAttackRestriction("ce", "s", "s1", 1, "A", "left"),
        )
        self.assertEqual(attack_declaration_targets(host, "A", [], []), [])
        host.state.influence_snapshot = None
        self.assertEqual(attack_declaration_targets(host, "A", [], []), ["C"])

    def test_damage_and_information_share_opponent_scope(self):
        host = table()
        host.fixed_damage_active_seats = lambda: SEATS
        host.fixed_damage_apnap_order = lambda: tuple("DABC")
        host.fixed_damage_object_rows = lambda actor: ()
        spec = FixedDamageSetSpec((PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),))
        resolver = _FixedPublicStateSnapshotResolver(host.state, None, None)
        for radius, expected, advantage in ((1, ["D"], 1), (None, ["D", "C"], 0)):
            host.state.influence_snapshot = influence_at_turn_start(SEATS, radius)
            result = snapshot_fixed_damage_set(host, actor="A", spec=spec)
            self.assertEqual([r.ref for r in result.recipients], expected)
            self.assertEqual(resolver._player_fact_quantity(
                NS(controller="A"), FixedPublicStateFact.CONTROLLER_HAND_ADVANTAGE,
            ), advantage)

    def test_invalid_choice_and_reused_damage_facts(self):
        for ring in (None, influence_at_turn_start(SEATS, 1)):
            self.assertEqual(eligible_choosers(ring, "A", ("C",)), ("C",))
            with self.assertRaises(InfluenceError):
                eligible_choosers(ring, "A", ("C", "C"))
            with self.assertRaises(ReplacementEffectError):
                seal_damage_influence(NS(influence_snapshot=ring), NS(payload={"damage_influence_v1": {}}))
