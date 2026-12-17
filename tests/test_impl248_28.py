"""Shared life selection at the existing resolution and exchange boundaries."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from .test_life_effect_runtime import _Host
else:
    from test_life_effect_runtime import _Host
from quorune.effect_runtime import life_effects
from quorune.effect_runtime.life_total_setting import LifeRecipientRequired, LifeRecipientSelection
from quorune.effect_runtime.player_life_exchange import _resolve_pair
from quorune.errors import GameRuleError
from quorune.life_gain_permission import LifeGainPermissionSnapshot
from quorune.life_total_setting_model import LifeTotalValueSpec
from quorune.rules.player_life_exchange import plan_life_redistribution
from quorune.team import TeamLedger


def table():
    host = _Host(tuple("ACBD"))
    host.state.config = SimpleNamespace(
        starting_life=30, format_name="two_headed_giant",
        giant_teams=dict(A="left", B="left", C="right", D="right"),
    )
    for seat, player in host.state.players.items():
        player.life = 20 if seat in "AB" else 10
        player.zones = {"library": list(range(dict(A=4, B=11, C=8, D=16)[seat]))}
    return host


def totals(host):
    return tuple(host.state.players[seat].life for seat in "ABCD")


def resolve(host, **extra):
    effect = dict(op="set_life_total", schema_version=1,
                  scope="all_active_players", value=LifeTotalValueSpec("library").to_dict())
    if "player" in extra:
        del effect["scope"]
    effect.update(extra)
    return life_effects.apply_effect(
        host, effect, actor="C", operation=effect["op"], reason="fixture",
    )


def exchange(host, seats):
    return _resolve_pair(host, seats, effect={}, actor="A", reason="fixture")


class PooledSettingTests(unittest.TestCase):
    def test_single_loss_and_unchanged(self):
        host = table()
        fixed = LifeTotalValueSpec("fixed", 12).to_dict()
        self.assertEqual({"A": 12}, resolve(host, player="A", value=fixed))
        self.assertEqual((12, 12, 10, 10), totals(host))
        self.assertEqual({"A": -8}, host.logs[-1][0][3]["deltas"])
        self.assertEqual({"B": 12}, resolve(host, player="B", value=fixed))
        self.assertEqual({"B": 0}, host.logs[-1][0][3]["deltas"])
        self.assertEqual([], host.logs[-1][1]["changed_players"])
        self.assertEqual([], host.logs[-1][0][3]["life_events"])
        self.assertEqual([], host.semantic_events)

    def test_private_retry_and_replay(self):
        host = table()
        with self.assertRaises(LifeRecipientRequired) as first:
            resolve(host)
        left = first.exception.prompt
        self.assertEqual(("A", "B"), left.members)
        prefix = (LifeRecipientSelection(left, "A", "B"),)
        host.private_life_recipients = prefix
        with self.assertRaises(LifeRecipientRequired) as second:
            resolve(host)
        right = second.exception.prompt
        self.assertEqual(("C", "D"), right.members)
        self.assertNotIn("B", str(second.exception))
        host.private_life_recipients = prefix + (LifeRecipientSelection(right, "D", "A"),)
        with self.assertRaisesRegex(GameRuleError, "Invalid life recipient"):
            resolve(host)
        self.assertEqual((20, 20, 10, 10), totals(host))
        self.assertEqual(([], []), (host.logs, host.semantic_events))
        host.private_life_recipients = prefix + (LifeRecipientSelection(right, "D", "D"),)
        replay = table()
        replay.private_life_recipients = host.private_life_recipients
        for current in (host, replay):
            self.assertEqual({"B": 11, "D": 16}, resolve(current))
            self.assertEqual((11, 11, 16, 16), totals(current))
            self.assertEqual({"B": -9, "D": 6}, current.logs[-1][0][3]["deltas"])
            self.assertNotIn("LifeRecipientPrompt", repr(current.logs))
            self.assertEqual([("life.gained", {"player": "D", "amount": 6})],
                             [(name, ctx) for name, ctx, _ in current.semantic_events])
        self.assertEqual(host.logs, replay.logs)

    def test_stale_and_injected_answers(self):
        host = table()
        with self.assertRaises(GameRuleError):
            resolve(host, private_life_recipients=("A", "C"))
        with self.assertRaises(LifeRecipientRequired) as request:
            resolve(host)
        host.private_life_recipients = (LifeRecipientSelection(request.exception.prompt, "A", "B"),)
        host.state.revision += 1
        with self.assertRaisesRegex(GameRuleError, "Invalid life recipient"):
            resolve(host)
        self.assertEqual([], host.logs)

    def test_distinct_exchange_and_ally_noop(self):
        host = table()
        with patch.object(life_effects, "prepare_life_effect_changes") as prepare:
            self.assertIsNone(exchange(host, ("A", "B")))
            prepare.assert_not_called()
        self.assertEqual((20, 20, 10, 10), totals(host))
        self.assertEqual({"B": 10, "C": 20}, exchange(host, ("B", "C")))
        self.assertEqual((10, 10, 20, 20), totals(host))

    def test_exchange_checks_teammate_denial_and_divergence(self):
        host = table()
        with patch("quorune.effect_runtime.player_life_exchange.collect_life_gain_permissions",
                   return_value=LifeGainPermissionSnapshot(("D",))):
            self.assertIsNone(exchange(host, ("A", "C")))
        self.assertEqual((20, 20, 10, 10), totals(host))
        host.state.players["B"].life = 5
        with self.assertRaises(GameRuleError):
            exchange(host, ("A", "C"))
        with self.assertRaises(GameRuleError):
            resolve(host, player="A")
        self.assertEqual((20, 5, 10, 10), totals(host))

    def test_redistribution_rejects_even_unchanged_second_member(self):
        host = table()
        ledger = TeamLedger.read(host.state)
        lives = dict(zip("ABCD", totals(host)))
        def plan(*pairs):
            return plan_life_redistribution(pairs, lives, LifeGainPermissionSnapshot(), ledger=ledger)
        self.assertIsNone(plan(("A", "A"), ("B", "B")))
        self.assertIsNone(plan(("A", "C"), ("C", "A"), ("B", "B")))
        self.assertEqual((), plan(("A", "A"), ("C", "C")))
        changes = plan(("A", "C"), ("C", "A"))
        self.assertEqual([("A", -10), ("C", 10)], [(c.player, c.amount) for c in changes])

    def test_stale_preparation_rejects_both_instructions(self):
        original = life_effects.prepare_life_effect_changes

        def stale(host, changes, **kwargs):
            batch = original(host, changes, **kwargs)
            host.state.event_sequence += 1
            return batch

        for action in (lambda h: resolve(h, player="B"), lambda h: exchange(h, ("B", "D"))):
            host = table()
            with patch.object(life_effects, "prepare_life_effect_changes", side_effect=stale):
                with self.assertRaises(GameRuleError):
                    action(host)
            self.assertEqual((20, 20, 10, 10), totals(host))
            self.assertEqual(([], []), (host.logs, host.semantic_events))

    def test_team_selection_before_gain_replacement_and_apnap(self):
        from quorune.replacement import MultiplyAmount, ReplacementClass, ReplacementEffect

        host = table()
        fixed = LifeTotalValueSpec("fixed", 25).to_dict()
        host.private_life_recipients = ()
        for chooser, recipient in (("A", "B"), ("D", "C")):
            with self.assertRaises(LifeRecipientRequired) as pending:
                resolve(host, value=fixed)
            host.private_life_recipients += (
                LifeRecipientSelection(pending.exception.prompt, chooser, recipient),
            )
        double = ReplacementEffect(
            "double", "DOUBLER", "life.change", ReplacementClass.OTHER,
            {"direction": "gain", "affected_player": "B"}, (MultiplyAmount("amount", 2),),
        )
        with patch.object(life_effects, "collect_life_change_replacement_effects", return_value=(double,)):
            result = resolve(host, value=fixed)
        self.assertEqual(["C", "B"], list(result))
        self.assertEqual((30, 30, 25, 25), totals(host))
        self.assertEqual({"C": 15, "B": 10}, host.logs[-1][0][3]["deltas"])
        self.assertEqual({"C", "B"}, {ctx["player"] for _, ctx, _ in host.semantic_events})

    def test_wrong_chooser_duplicate_extra_and_malformed_history(self):
        host = table()
        with self.assertRaises(LifeRecipientRequired) as first:
            resolve(host)
        left = LifeRecipientSelection(first.exception.prompt, "A", "B")
        host.private_life_recipients = (left,)
        with self.assertRaises(LifeRecipientRequired) as second:
            resolve(host)
        right = LifeRecipientSelection(second.exception.prompt, "C", "D")
        for history in (
            (LifeRecipientSelection(first.exception.prompt, "C", "B"),),
            (left, left), (right, left), (left, right, left),
            (left, {"recipient": "C"}), [left, right],
        ):
            with self.subTest(history=history):
                host.private_life_recipients = history
                with self.assertRaises(GameRuleError):
                    resolve(host)
                self.assertIs(host.private_life_recipients, history)
                self.assertEqual((20, 20, 10, 10), totals(host))
                self.assertEqual(([], []), (host.logs, host.semantic_events))

    def test_replay_binds_instruction_and_pool_before_replacement(self):
        from dataclasses import replace

        host = table()
        with self.assertRaises(LifeRecipientRequired) as first:
            resolve(host)
        prompt = first.exception.prompt
        for field in ("revision", "sequence", "before"):
            with self.assertRaises(GameRuleError):
                replace(prompt, **{field: False})
        for wrong in (
            replace(prompt, before=18),
            replace(prompt, actor="D"),
            replace(prompt, source="unrelated"),
            replace(prompt, value=LifeTotalValueSpec("fixed", 3)),
            replace(prompt, members=("B", "A")),
        ):
            host.private_life_recipients = (LifeRecipientSelection(wrong, "B", "A"),)
            with patch.object(life_effects, "prepare_life_effect_changes") as prepare:
                with self.assertRaisesRegex(GameRuleError, "Invalid life recipient"):
                    resolve(host)
                prepare.assert_not_called()
        self.assertEqual((20, 20, 10, 10), totals(host))

    def test_unchosen_members_do_not_supply_counts(self):
        host = table()
        host.private_life_recipients = ()
        for seat in ("B", "C"):
            with self.assertRaises(LifeRecipientRequired) as request:
                resolve(host)
            host.private_life_recipients += (
                LifeRecipientSelection(request.exception.prompt, seat, seat),
            )
        # Only B and C should have their individual library sizes queried.
        del host.state.players["A"].zones["library"]
        del host.state.players["D"].zones["library"]
        self.assertEqual({"C": 8, "B": 11}, resolve(host))
        self.assertEqual((11, 11, 8, 8), totals(host))
        self.assertEqual([], host.semantic_events)
