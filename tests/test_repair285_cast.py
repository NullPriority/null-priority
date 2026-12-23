import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_discarding_player_experience as paired
from quorune.record import authoritative_state_hash
from quorune.rules.casting import commit
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT


class CastPaymentTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(paired.PairedKickerSourceCastNativeTests.setUpClass.__func__)

    def test_paid_stack_boundary(self):
        game = self.session(9232045)
        source = self.add(game.engine, "Harbor Crosswind", zone="hand", ref="crosswind")
        self.add(game.engine, "Brass Receipt", seat="B", ref="foreign-receipt")
        self.add(game.engine, "Canal Otter", seat="C", ref="foreign-otter")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 1, "U": 1})
        action = self.action(game, "A", source)
        command = {"action_id": action["id"], "cost_option": "paired-kicker:3", "pay": "auto"}
        before = authoritative_state_hash(game.state)
        original = commit.commit_turn_cast_grant_use


        def change_receipt(host, option, **kwargs):
            original(host, option, **kwargs)
            spell = next(row for row in host.state.stack if row.kind == "spell")
            if field == "active_face":
                kwargs["spell"].active_face = "other"
            else:
                spell.context[field] = 999

        for field in ("active_face", "mana_spent_total", ANNOUNCED_DAMAGE_CONTEXT, "target_groups"):
            with self.subTest(field=field), patch.object(
                commit, "commit_turn_cast_grant_use", side_effect=change_receipt
            ) as hook:
                self.assertFalse(game.act("pilot:A", dict(command)).ok)
                hook.assert_called_once()
                self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", dict(command))
        self.assertTrue(result.ok, result.summary)
        self.replay(game, load=True)

    def test_prior_payment(self):
        for kind in ("spell", "ability"):
            entry = NS(kind=kind, context={"mana_spent_total": 2, "cost_option": "a"},
                       mana_colors_spent=("R",))
            payment = commit._StackPayment.capture(entry)
            entry.targets = ["C"]
            payment.validate()
            entry.context["cost_option"] = "b"
            with self.assertRaises(commit.CastProposalError):
                payment.validate()
            entry.context["cost_option"] = "a"
            entry.mana_colors_spent = ("G",)
            with self.assertRaises(commit.CastProposalError):
                payment.validate()
