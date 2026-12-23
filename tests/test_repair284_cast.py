import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_discarding_player_experience as paired
from quorune.record import authoritative_state_hash
from quorune.rules.casting import commit
from quorune.rules.casting.replicate_costs import REPLICATE_FIELD
from quorune.rules.casting.multikicker_costs import MULTIKICKER_FIELD
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT


class CastReceipts(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(paired.PairedKickerSourceCastNativeTests.setUpClass.__func__)

    def test_final_grant_boundary(self):
        game = self.session(9232045)
        source = self.add(game.engine, "Harbor Crosswind", zone="hand", ref="crosswind")
        self.add(game.engine, "Brass Receipt", seat="B", ref="foreign-receipt")
        self.add(game.engine, "Canal Otter", seat="C", ref="foreign-otter")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 1, "U": 1})
        action = self.action(game, "A", source)
        command = {"action_id": action["id"], "cost_option": "paired-kicker:3", "pay": "auto"}
        before = authoritative_state_hash(game.state)
        original = commit.commit_turn_cast_grant_use

        def change_price(host, option, **kwargs):
            original(host, option, **kwargs)
            spell = next(row for row in host.state.stack if row.kind == "spell")
            self.assertEqual(3, spell.context["paired_kicker_paid"]["mask"])
            spell.context["paired_kicker_paid"]["mask"] = 1

        with patch.object(commit, "commit_turn_cast_grant_use", side_effect=change_price) as hook:
            self.assertFalse(game.act("pilot:A", dict(command)).ok)
            hook.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", dict(command))
        self.assertTrue(result.ok, result.summary)
        spell = next(row for row in game.state.stack if row.kind == "spell")
        self.assertEqual(3, spell.context["paired_kicker_paid"]["mask"])
        self.replay(game, load=True)

    def test_record_and_incarnation(self):
        card = NS(object_id="o", logical_object_id="v", zone="stack")
        item = NS(controller="A", stack_id="s", card_object_id="o", semantic_key="k",
                  targets=["B", "C"], modes=["a"], x_value=2, chosen_face=None,
                  kind="spell", context={"target_groups": [["B", "C"]],
                  ANNOUNCED_DAMAGE_CONTEXT: [1, 1], "was_foretold": True,
                  REPLICATE_FIELD: {"instances": [1]}, MULTIKICKER_FIELD: {"count": 2}})
        host = NS(state=NS(cards={"o": card}, stack=[item]))
        option = {"id": "paired-kicker:3", "selected_discard_card": "D"}
        response = {"pay": "auto"}
        seal = commit._PlacedSpell(item, "v", "s", commit._PlacedSpell.capture(item),
                                  commit._PlacedSpell.payment_key(option, response))
        seal.validate(host, card, option, response)
        for key in tuple(item.context):
            old = item.context.pop(key)
            with self.assertRaises(commit.CastProposalError):
                seal.validate(host, card, option, response)
            item.context[key] = old
        for key in option:
            with self.assertRaises(commit.CastProposalError):
                seal.validate(host, card, {**option, key: "other"}, response)
        alias = NS(stack_id="s2", card_object_id="o", kind="triggered_ability")
        host.state.stack.append(alias)
        seal.validate(host, card, option, response)
        alias.kind = "spell"
        with self.assertRaises(commit.CastProposalError):
            seal.validate(host, card, option, response)
