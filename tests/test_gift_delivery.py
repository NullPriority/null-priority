"""CR 702.174e-g, j-k. Compare the three admitted spell delivery paths."""
from types import SimpleNamespace
import unittest

from quorune.gift_card_model import GIFT_CARD_PROMISE_FIELD, GiftCardPromise
from quorune.gift_card_model import GiftKind
from quorune.rules.gift_card_spells import deliver_gift, prepare_gift_card_resolution
from quorune.rules.linked_exile_return_shapes import LINKED_EXILE_RETURN_MECHANIC
from quorune.rules.gift_extra_turn_spells import (
    gift_extra_turn_protection_effects, GIFT_EXTRA_TURN_PRICE, GIFT_EXTRA_TURN_TEMPLATE, GIFT_EXTRA_TURN_COST_FIELD, SELF_EXILE,
)
from quorune.rules.gift_fish_spells import (
    gift_fish_cost_schema, gift_fish_target_schema, gift_bounce_effect,
)


class GiftDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.host = SimpleNamespace(state=SimpleNamespace(players=dict.fromkeys("ABC")),
                                    active_seats=("A", "B", "C"))
        self.program = self.fish_program(1, [gift_bounce_effect()])
        self.effects = list(gift_extra_turn_protection_effects())

    @staticmethod
    def fish_program(version, effects):
        return SimpleNamespace(
            event="resolve", active_zone="stack", handlers=(), event_condition=None, provenance={},
            cost_schema=gift_fish_cost_schema(version=version), effects=effects,
            target_schema=gift_fish_target_schema(False, version=version), ability_id="spell:gift",
            trigger_limit=None, coverage=(LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets", "exile"),
        )

    def resolve_copy(self, item, effects, program):
        self.host.semantics = {"copy": program}
        self.host.semantic_program_is_current_trusted = lambda value: value is program
        self.host.state.stack = [item]
        return prepare_gift_card_resolution(self.host, item, effects)

    def outcomes(self, recipient):
        promise = GiftCardPromise(recipient)
        item = SimpleNamespace(kind="spell_copy", semantic_key="copy", controller="B",
                               context={"targets_revalidated": True, GIFT_CARD_PROMISE_FIELD: promise.to_dict()})
        draw = deliver_gift(self.host, promise, GiftKind.CARD)
        fish = self.resolve_copy(item, [gift_bounce_effect()], self.program)
        turns = self.resolve_copy(item, self.effects, SimpleNamespace(
            event="resolve", active_zone="stack", handlers=(), event_condition=None,
            provenance={"template_id": GIFT_EXTRA_TURN_TEMPLATE}, effects=self.effects,
            cost_schema={GIFT_EXTRA_TURN_COST_FIELD: GIFT_EXTRA_TURN_PRICE},
            target_schema=None, coverage=(SELF_EXILE.mechanic,), destination=SELF_EXILE.destination,
        ))
        self.assertEqual({"targets_revalidated": True, GIFT_CARD_PROMISE_FIELD: promise.to_dict()}, item.context)
        return draw, fish, turns

    def test_copy_keeps_original_recipient_and_effect_order(self):
        result = self.outcomes("C")
        self.assertEqual(result, self.outcomes("C"))
        draw, fish, turns = result
        self.assertEqual([{"op": "draw", "player": "C", "count": 1, "private": True}], draw)
        self.assertEqual([{"op": "extra_turn", "player": "C", "source": "$stack"}, *self.effects], turns)
        self.assertEqual([{"op": "create_token", "controller": "C", "quantity": 1,
                           "name": "Fish Token", "tapped": True,
                           "characteristics": {"type_line": "Token Creature â€” Fish",
                                               "literal_token_name_version": 1, "colors": ["U"],
                                               "power": "1", "toughness": "1"}},
                          {"op": "bounce", "card": "$target.0"}], fish)

    def test_departure_preserves_promise_and_decline_does_not(self):
        self.host.active_seats = ("A", "B")
        self.assertEqual(([], [gift_bounce_effect()], self.effects), self.outcomes("C"))
        self.assertEqual(([], [gift_bounce_effect()], self.effects[:1]), self.outcomes(None))
        with self.assertRaises(ValueError):
            self.outcomes("D")
        with self.assertRaises(ValueError):
            GiftCardPromise("D").active_recipient(self.host)

    def test_counter_return_preserves_branch_when_recipient_leaves(self):
        from quorune.rules.gift_fish_spells import gift_fish_counter_return_effects

        effects = list(gift_fish_counter_return_effects())
        item = SimpleNamespace(kind="spell_copy", semantic_key="copy", controller="C",
                               context={"targets_revalidated": True, GIFT_CARD_PROMISE_FIELD: GiftCardPromise("C").to_dict()})
        self.program = self.fish_program(2, effects)
        resolve = self.resolve_copy
        fish, exile = resolve(item, effects, self.program)
        self.assertEqual("C", fish["controller"])
        self.assertEqual(effects[0], exile)
        self.host.active_seats = ("A", "B")
        self.assertEqual([exile], resolve(item, effects, self.program))
        item.context[GIFT_CARD_PROMISE_FIELD] = GiftCardPromise(None).to_dict()
        self.assertEqual(effects, resolve(item, effects, self.program))
        self.assertEqual(["exile", "return"], [entry["phase"] for entry in effects])
        with self.assertRaises(ValueError):
            resolve(item, effects[:1], self.program)

    def test_recheck_cast_authority_and_preserve_declared_branch(self):
        from quorune.rules.casting.gift_card_costs import (
            expand_gift_card_costs, validate_gift_commit, resolving_spell_gift_promise,
        )
        from quorune.rules.gift_card_spells import (
            gift_destruction_cost_schema, gift_destruction_effect, gift_destruction_target_schema,
        )

        program = SimpleNamespace(
            event="resolve", active_zone="stack", handlers=(), event_condition=None, provenance={},
            cost_schema=gift_destruction_cost_schema(), effects=[gift_destruction_effect(False)],
            target_schema=gift_destruction_target_schema(False),
        )
        host = self.host
        host.semantic_program_is_current_trusted = lambda value: value is program
        options = [{"id": "normal"}]
        offers = expand_gift_card_costs(host, "A", program, options, suppress_source_costs=False)
        self.assertEqual([None, "B", "C"], [o[GIFT_CARD_PROMISE_FIELD]["recipient"] for o in offers])
        self.assertEqual([1, 2, 2], [o["target_schema"]["count"] for o in offers])
        selected = offers[2]
        validate_gift_commit(host, "A", program, selected)
        for altered in (
            {**selected, "target_schema": offers[0]["target_schema"]},
            {**selected, GIFT_CARD_PROMISE_FIELD: GiftCardPromise("A").to_dict()},
        ):
            with self.assertRaises(ValueError):
                validate_gift_commit(host, "A", program, altered)
        with self.assertRaises(ValueError):
            validate_gift_commit(host, "A", program, {
                **offers[0], "target_schema": {**offers[0]["target_schema"], "count": True},
            })
        host.active_seats = ("A", "B")
        with self.assertRaises(ValueError):
            validate_gift_commit(host, "A", program, selected)
        host.semantics = {"key": program}
        item = SimpleNamespace(kind="spell", controller="A", semantic_key="key", context={
            GIFT_CARD_PROMISE_FIELD: selected[GIFT_CARD_PROMISE_FIELD], "targets_revalidated": True,
        })
        host.state.stack = [item]
        self.assertEqual("C", resolving_spell_gift_promise(host, item).recipient)
        item.context["targets_revalidated"] = False
        with self.assertRaises(ValueError):
            resolving_spell_gift_promise(host, item)
        item.context["targets_revalidated"] = True
        host.semantic_program_is_current_trusted = lambda value: False
        with self.assertRaises(ValueError):
            resolving_spell_gift_promise(host, item)
        with self.assertRaises(ValueError):
            validate_gift_commit(host, "A", program, offers[1])
        self.assertEqual([], expand_gift_card_costs(host, "A", program, options, suppress_source_costs=False))
        self.assertEqual([{"id": "normal"}], options)

    def test_copy_rejects_mistyped_nested_target_authority(self):
        from quorune.gift_card_model import bind_gift_promise_target_schema
        from quorune.rules.gift_graveyard_spells import greed_target_schema

        promised = greed_target_schema(True)
        item = SimpleNamespace(kind="spell_copy", context={
            GIFT_CARD_PROMISE_FIELD: GiftCardPromise("C").to_dict(),
            "target_schema_override": greed_target_schema(True),
        })
        branches = dict(promised=promised, unpromised=greed_target_schema(False))
        self.assertEqual(promised, bind_gift_promise_target_schema(item, **branches))
        item.context["target_schema_override"]["groups"][1]["count"] = True
        with self.assertRaises(ValueError):
            bind_gift_promise_target_schema(item, **branches)
        item.context["target_schema_override"] = list(promised.items())
        with self.assertRaises(ValueError):
            bind_gift_promise_target_schema(item, **branches)
