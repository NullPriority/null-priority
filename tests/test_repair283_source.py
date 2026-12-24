import json
import unittest
from types import SimpleNamespace as NS

from quorune.abilities import ActivatedAbility, parse_activated_abilities
from quorune.activation_usage import ActivationLimit, activation_usage_verdict, commit_activation_usage
from quorune.rules.activation.query import activation_actor_allowed, bind_donor_activation_catalog
from quorune.rules.activation.battlefield_grants import _grant_binding
from quorune.rules.linked_exile_activations import GrantOrigin
from quorune.rules.announced_ability_copies import copy_prohibited


class SourceTests(unittest.TestCase):
    def parse(self, line):
        ability, = parse_activated_abilities(card_name="Donor", oracle_text=line)
        return ability

    def test_ticket(self):
        ability = self.parse("{2}, {TK3}: Draw a card.")
        self.assertTrue(ability.compiled_cost)
        self.assertEqual((2, 3), (ability.mana["GENERIC"], ability.ticket_payment))
        wire = ability.to_dict()
        self.assertEqual(ability, ActivatedAbility.from_dict(wire))
        for amount in (0, True, 2, "3"):
            with self.assertRaises(ValueError):
                ActivatedAbility.from_dict(dict(wire, ticket_payment=amount))
        del wire["ticket_payment"]
        with self.assertRaises(ValueError):
            ActivatedAbility.from_dict(wire)
        for cost in ("{TK}", "{TK03}", "{TK0}", "ignore {TK2}"):
            self.assertFalse(self.parse(cost + ": Draw a card.").compiled_cost)

    def test_repair283_source_SourceTests_scopes(self):
        ability = self.parse("{1}: Draw a card. This ability doesn't function while in any graveyard or on the battlefield.")
        for zone in ("pregame", "outside_game", "hand", "graveyard", "battlefield"):
            source = NS(zone=zone, owner="A")
            self.assertEqual(zone not in ("graveyard", "battlefield"),
                             activation_actor_allowed(None, "A", source, ability))
            self.assertFalse(activation_actor_allowed(None, "B", source, ability))

    def test_occurrences(self):
        ability = self.parse("{1}: Draw a card. Activate only once each turn.")
        origin = GrantOrigin("recipient", None, 0)
        donor = GrantOrigin("donor", None, 0)

        def grant(stamp, index):
            binding = _grant_binding(origin, donor, ("static:one", stamp, index))
            granted, = bind_donor_activation_catalog(
                NS(logical_object_id="donor"), [(ability, "builtin:draw")],
                binding_identity=binding, ability_prefix="battlefield-creature", first_line_index=35000)
            self.assertIs(ActivationLimit.ONCE_PER_TURN, granted.activation_limit)
            return dict(ability_id=granted.ability_id, limit=granted.activation_limit)

        source = NS(annotations={})
        commit_activation_usage(source, turn_sequence=3, **grant(8, 0))
        restored = NS(annotations=json.loads(json.dumps(source.annotations)))
        for stamp, index, turn, expected in ((8, 0, 3, False), (8, 1, 3, True),
                                             (9, 0, 3, True), (8, 0, 4, True)):
            self.assertEqual(expected, activation_usage_verdict(
                restored, turn_sequence=turn, **grant(stamp, index)).available)

    def test_repair283_source_SourceTests_stack(self):
        item = NS(kind="spell", context={}, card_object_id="c", ref="r", stack_id="s")
        card = NS(zone="stack", annotations={"cant_be_copied": True})
        host = NS(state=NS(cards={"c": card}, stack=[item]))
        self.assertTrue(copy_prohibited(host, item))
        card.zone = "graveyard"
        self.assertFalse(copy_prohibited(host, item))
        card.zone = "stack"
        host.state.stack = [NS(**(vars(item) | {"stack_id": "next"}))]
        self.assertFalse(copy_prohibited(host, item))
