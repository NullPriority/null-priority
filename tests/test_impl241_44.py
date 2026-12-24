"""Gift instructions and announcement boundaries, without new card admissions."""

import unittest
from types import SimpleNamespace

from quorune.gift_card_model import GIFT_CARD_PROMISE_FIELD, GiftCardPromise, GiftKind
from quorune.rules.casting.gift_card_costs import expand_gift_card_costs, validate_gift_commit
from quorune.rules.gift_card_spells import (
    bind_gift_stack_schema, deliver_gift, gift_destruction_cost_schema,
    gift_destruction_effect, gift_destruction_target_schema,
)


class GiftDispatchTests(unittest.TestCase):
    def setUp(self):
        self.host = SimpleNamespace(
            state=SimpleNamespace(players=dict.fromkeys("ABCD")),
            active_seats=tuple("ABCD"), semantic_program_is_current_trusted=lambda program: True,
        )

    def test_token_recipient_profiles_and_creature_sizes(self):
        for kind, name in ((GiftKind.FOOD, "Food"), (GiftKind.TREASURE, "Treasure"),
                           (GiftKind.FISH, "Fish"), (GiftKind.OCTOPUS, "Octopus")):
            with self.subTest(name=name):
                effect, = deliver_gift(self.host, GiftCardPromise("C"), kind)
                self.assertEqual((effect["op"], effect["controller"], effect["quantity"]), ("create_token", "C", 1))
                traits = effect["characteristics"]
                self.assertEqual(effect.get("tapped", False), name == "Fish")
                if name in ("Food", "Treasure"):
                    self.assertEqual(traits["type_line"], f"Token Artifact — {name}")
                    self.assertTrue(traits["activated_ability_profile"])
                else:
                    self.assertEqual(traits["type_line"], f"Token Creature — {name}")
                    size = "1" if name == "Fish" else "8"
                    self.assertEqual((traits["colors"], traits["power"], traits["toughness"]), (["U"], size, size))

    def test_declined_departed_and_unknown_recipients(self):
        promise = GiftCardPromise("C")
        self.assertEqual(deliver_gift(self.host, promise, GiftKind.CARD),
                         [{"op": "draw", "player": "C", "count": 1, "private": True}])
        self.assertEqual(deliver_gift(self.host, promise, GiftKind.EXTRA_TURN),
                         [{"op": "extra_turn", "player": "C", "source": "$stack"}])
        self.host.active_seats = tuple("ABD")
        for kind in GiftKind:
            self.assertEqual(deliver_gift(self.host, GiftCardPromise(None), kind), [])
            self.assertEqual(deliver_gift(self.host, promise, kind), [])
            with self.assertRaises(ValueError):
                deliver_gift(self.host, GiftCardPromise("Z"), kind)
        self.assertEqual(promise.recipient, "C")

    def test_commit_and_copy_reject_changed_branch_and_boolean_count(self):
        program = SimpleNamespace(
            cost_schema=gift_destruction_cost_schema(), provenance={}, event="resolve", active_zone="stack",
            event_condition=None, handlers=(), target_schema=gift_destruction_target_schema(False),
            effects=[gift_destruction_effect(False)],
        )
        options = expand_gift_card_costs(self.host, "A", program, [{"id": "normal"}], suppress_source_costs=False)
        self.assertEqual([o[GIFT_CARD_PROMISE_FIELD]["recipient"] for o in options], [None, "B", "C", "D"])
        self.assertEqual([o["target_schema"]["count"] for o in options], [1, 2, 2, 2])
        for option in options:
            validate_gift_commit(self.host, "A", program, option)
        for recipient in ("A", ["B", "C"]):
            with self.assertRaises(ValueError):
                validate_gift_commit(self.host, "A", program, {
                    **options[1], GIFT_CARD_PROMISE_FIELD: {"schema_version": 1, "recipient": recipient},
                })
        for count in (True, 2, 1.0):
            altered = {**options[0]["target_schema"], "count": count}
            with self.assertRaises(ValueError):
                validate_gift_commit(self.host, "A", program, {**options[0], "target_schema": altered})
            item = SimpleNamespace(kind="spell_copy", context={
                GIFT_CARD_PROMISE_FIELD: options[0][GIFT_CARD_PROMISE_FIELD], "target_schema_override": altered,
            })
            with self.assertRaises(ValueError):
                bind_gift_stack_schema(program, item, altered)
        self.assertEqual(options[0]["target_schema"]["count"], 1)
