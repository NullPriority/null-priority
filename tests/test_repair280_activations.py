from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.activation_usage import (
    ActivationLimit, ActivationUsageError, begin_activation_usage, commit_activation_usage,
)
from quorune.rules.activation import proposal
from quorune.rules.activation.availability import activation_availability


class ActivationTests(TestCase):
    def test_repair280_activations_ActivationTests_catalog(self):
        origin = dict(oracle_line="", cost_text="", discard_source=False, exile_source=False,
                      tap_source=False, untap_source=False, sacrifice_source=False, forecast=False)
        first = NS(ability_id="grant", zones=("battlefield",), **origin)
        other = NS(ability_id="grant", zones=("graveyard",), **origin)
        source = NS(zone="battlefield", controller="A")
        with patch.object(proposal, "activation_actor_allowed", side_effect=lambda *args: args[-1] is first), patch.object(
            proposal, "choose_ability", return_value=first
        ):
            def select():
                return proposal._select_ability(None, source, "grant", actor="A", catalog=(first, other))

            self.assertIs(select(), first)
            other.zones = first.zones
            with self.assertRaises(proposal.ActivationProposalError) as caught:
                select()
            self.assertEqual(caught.exception.reason, "ambiguous_ability")

    def test_usage(self):
        source = NS(annotations={})
        limit = ActivationLimit.ONCE_PER_OBJECT
        def spend(key, price=limit):
            commit_activation_usage(source, ability_id=key, limit=price, turn_sequence=1)

        with self.assertRaises(ActivationUsageError):
            spend("a", limit.value)
        self.assertEqual(source.annotations, {})
        spend("a")
        spend("b")
        with self.assertRaises(ActivationUsageError):
            spend("a")

    def test_exhaust(self):
        player = NS(stats={})
        host = NS(state=NS(players={"A": player}, turn_sequence=1))
        ability = NS(ability_id="exhaust", activation_limit=ActivationLimit.EXHAUST_ONCE, zones=("battlefield",),
                     compiled_cost=False, oracle_line="", cost_text="", discard_source=False,
                     exile_source=False, tap_source=False, untap_source=False, sacrifice_source=False, forecast=False)
        def preview():
            return activation_availability(host, "A", NS(zone="battlefield"), ability)

        begin_activation_usage(player, ability.activation_limit, 1)
        self.assertEqual(preview(), ("unresolved", "unresolved_cost_semantics"))
        player.stats["last_exhaust_begun_turn"] = 2
        self.assertEqual(preview(), ("unresolved", "malformed_exhaust_history"))
        self.assertEqual(player.stats["last_exhaust_begun_turn"], 2)
