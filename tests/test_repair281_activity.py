import json
import unittest
from types import SimpleNamespace as NS

from quorune.abilities import ActivatedAbility, _ability_zones
from quorune.activation_usage import ActivationLimit, ActivationUsageError, commit_activation_usage
from quorune.rules.activation.proposal import (
    ActivationProposalError, _activation_effect_context, _announced_modes, unique_activation_instance,
)
from quorune.rules.activation.query import bind_donor_activation_catalog
from quorune.rules.activation.commit import _activation_payment_context


class ActivityTests(unittest.TestCase):
    def test_modes(self):
        schema = {"modes": {"a": {}, "b": {}}, "mode_count": 2}
        self.assertEqual(_announced_modes(schema, ("b", "a")), ["a", "b"])
        self.assertEqual(_announced_modes(None, ()), [])
        for target, modes in ((None, ("a",)), (schema, ("a", "a")), (schema, ())):
            with self.assertRaises(ActivationProposalError):
                _announced_modes(target, modes)
        with self.assertRaises(ActivationProposalError):
            _activation_effect_context(None, None, None, None, (), {"damage_allocation": {}})

    def test_repair281_activity_ActivityTests_receipt(self):
        facts = {"mana_value": 3, "nested": [1]}
        host = NS(state=NS(cards={"id": NS(ref="C1")}), _target_snapshot=lambda ref: facts)
        receipt = _activation_payment_context(host, ["id"], None)
        facts["nested"].append(2)
        self.assertEqual(receipt["cost_object_snapshots"][0]["nested"], [1])
        self.assertEqual(receipt["cost_mana_value_plus_one"], 4)

    def test_grant_usage(self):
        ability = ActivatedAbility("a", 0, "Pay 1 life: Draw a card.", "Pay 1 life",
                                   "Draw a card.", ("battlefield",), {}, life_payment=1,
                                   activation_limit=ActivationLimit.ONCE_PER_TURN)
        def acquire(binding):
            return bind_donor_activation_catalog(NS(logical_object_id="donor"), [(ability, "draw")],
                binding_identity=binding, ability_prefix="battlefield-creature", first_line_index=35000)[0]
        first, second = acquire("one"), acquire("two")
        self.assertIs(first.activation_limit, ActivationLimit.ONCE_PER_TURN)
        source = NS(annotations={}, logical_object_id="r", zone="battlefield")
        def use(item, turn):
            commit_activation_usage(source, ability_id=item.ability_id,
                                    limit=item.activation_limit, turn_sequence=turn)
        use(first, 1)
        source.annotations = json.loads(json.dumps(source.annotations))
        with self.assertRaises(ActivationUsageError):
            use(acquire("one"), 1)
        use(second, 1)
        use(first, 2)
        with self.assertRaises(ActivationProposalError):
            unique_activation_instance((first, first), first.ability_id)

    def scope(self, text, cost="Pay 1 life", discard=False):
        return _ability_zones(line=f"{cost}: {text}", cost_text=cost,
                              keyword_prefix=None, keywords=(), discard_source=discard)

    def test_repair281_activity_ActivityTests_scope(self):
        self.assertEqual(self.scope("Draw a card. This ability only functions from your graveyard or exile."
                                    " This ability functions only in exile."), ("exile",))
        with self.assertRaises(ValueError):
            self.scope("Draw a card. This ability only functions from your graveyard.",
                       "Discard this card", True)

    def test_exclusions(self):
        zones = self.scope("Draw a card. This ability doesn't function from your graveyard nor exile.")
        self.assertTrue({"pregame", "outside_game", "battlefield"} <= set(zones))
        self.assertFalse({"graveyard", "exile"} & set(zones))
        with self.assertRaises(ValueError):
            self.scope("This ability functions only in exile. This ability doesn't function from exile.")

    def test_movement(self):
        text = "At the beginning of your next end step, put this card from your graveyard onto the battlefield."
        self.assertEqual(self.scope(text), ("graveyard",))
        self.assertEqual(self.scope(text, "Sacrifice this creature"), ("battlefield",))
        with self.assertRaises(ValueError):
            self.scope(text + " This ability functions only in exile.")
