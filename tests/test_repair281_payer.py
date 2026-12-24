from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune import cost_payments as costs
from quorune import mana_payment_continuations as frames
from quorune.errors import GameRuleError
from quorune.mana_provenance import ManaProvenanceHostMixin, mana_origin_lots
from quorune.util import normalize_mana_bundle


class PayerTests(TestCase):
    def test_repair281_payer_PayerTests_departed(self):
        host = ManaProvenanceHostMixin()
        player = NS(stats={}, mana_pool={})
        item = NS(ref="stack1", kind="activated_ability", source_object_id="card",
                  context={"source_logical_object_id": "before"})
        host.state = NS(players={"B": player}, stack=[item],
                        cards={"card": NS(logical_object_id="after")})
        host._add_mana_to_pool("B", {"G": 1}, source_ref=item.ref)
        item.kind, item.ref = "spell_copy", "stack2"
        host._add_mana_to_pool("B", {"G": 1}, source_ref=item.ref)
        ability, spell = mana_origin_lots(player)
        self.assertEqual(("card", "before"), ability.producer_identity)
        self.assertEqual(("stack2", None), (spell.source_ref, spell.producer_identity))
        host.state.mana_origin_version = None
        host._add_mana_to_pool("B", {"G": 1}, source_ref=item.ref)
        self.assertEqual((ability, spell), mana_origin_lots(player))

    def test_repair281_payer_PayerTests_split(self):
        host = ManaProvenanceHostMixin()
        player = NS(stats={}, mana_pool={})
        host.state = NS(players={"B": player}, stack=[])
        host._log = Mock()
        host._mana_restriction_allows = lambda restriction, context: context == "eligible"
        host._add_mana_to_pool("B", {"R": 3}, restriction="legendary_spell_uncounterable",
                               source_ref="hidden", producer_identity=("card", "before"))
        with self.assertRaises(ValueError):
            host._apply_mana_spend("B", {"R": 1}, "ineligible")
        self.assertEqual(3, player.mana_pool["R"])
        with patch("quorune.mana_provenance._mark_uncounterable_spell_payment") as mark:
            host._apply_mana_spend("B", {"R": 2}, "eligible")
            self.assertEqual(2, mark.call_count)
            self.assertEqual(("card", "before"), mana_origin_lots(player)[0].producer_identity)
            self.assertEqual({"bundle": {"R": 1}}, host._log.call_args.args[3])
            host._apply_mana_spend("B", {"R": 1}, "eligible")
            self.assertEqual(3, mark.call_count)
            self.assertFalse(mana_origin_lots(player))

    def test_quotes(self):
        host = NS()
        quote = costs.cost_affordability_quote(host, "A", spend_context=None)
        for bad in (None, {"GENERIC": False}, {"X": 1}, {"R": -1}):
            self.assertIsNone(quote.batch_for_plain_costs(iter([{}, bad])))
            self.assertFalse(quote(bad))
            with self.assertRaises(GameRuleError):
                costs.pay_for_cost(host, "A", bad, {})

    @patch.object(costs, "current_mana_spending_policy", return_value=None)
    def test_repair281_payer_PayerTests_funding(self, policy):
        player = NS(mana_pool={"B": 1})
        host = NS(state=NS(players={"A": player}), _activate_mana_plan=Mock(),
                  _apply_mana_spend=Mock(), _snow_mana_pool=lambda *_: normalize_mana_bundle(None),
                  _spendable_mana_pool=lambda *_: normalize_mana_bundle(player.mana_pool))
        step = {"source": "land"}
        price = {"B": 1, "GENERIC": 2}
        for extra in ({"payment": {"B": 1}}, {"payment": {"B": 4}},
                      {"mana_pool_payment": {"entry": 2}},
                      {"mana_pool_payment": {"entry": True}},
                      {"mana": [{"source": []}], "payment": {"B": 3}},
                      {"allow_mana_abilities": False, "payment": {"B": 3}}):
            with self.assertRaises(GameRuleError):
                costs.pay_for_cost(host, "A", price, {"pay": "manual", "mana": [step], **extra})
        host._activate_mana_plan.assert_not_called()
        host._apply_mana_spend.assert_not_called()
        costs.pay_for_cost(host, "A", {"B": 1}, {"pay": "manual", "allow_mana_abilities": False,
                                                "payment": {"B": 1}})
        self.assertEqual([], host._activate_mana_plan.call_args.args[1])
        self.assertEqual(1, host._apply_mana_spend.call_args.args[1]["B"])

    @patch.object(frames, "execute_mana_choice_capable_priority_action")
    def test_repair281_payer_PayerTests_resume(self, dispatch):
        host = NS(state=NS(priority_player="A"))
        for token in (True, 17, " ", " id", {}):
            with self.assertRaises(GameRuleError):
                frames.resume_mana_choice_capable_priority_action(
                    host, seat="A", action="activate", response={"_mana_payment_id": token})
        dispatch.assert_not_called()
        response = {"_mana_payment_id": "id", "payment": {"W": 1}}
        frames.resume_mana_choice_capable_priority_action(host, seat="A", action="activate",
                                                         response=response)
        self.assertEqual(response, dispatch.call_args.kwargs["response"])
