"""Gift spell dispatch must enforce the same source checks even without observers."""

from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from quorune.gift_card_model import GIFT_CARD_PROMISE_FIELD
from quorune.rules.casting.gift_card_costs import (
    expand_gift_card_costs, gift_card_context, validate_gift_commit,
)
from quorune.rules.gift_card_spells import (
    gift_destruction_cost_schema, gift_destruction_effect, gift_destruction_target_schema,
    prepare_gift_card_resolution,
)
from quorune.rules.gift_occurrence import GIFT_GIVEN_EVENT, dispatch_resolving_spell_gift


class GiftSpellBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.program = SimpleNamespace(
            cost_schema=gift_destruction_cost_schema(), provenance={}, event="resolve", active_zone="stack",
            event_condition=None, handlers=(), target_schema=gift_destruction_target_schema(False),
            effects=[gift_destruction_effect(False)],
        )
        self.host = SimpleNamespace(
            state=SimpleNamespace(players=dict.fromkeys("ABC"), stack=[]), active_seats=tuple("ABC"),
            semantics={"source": self.program}, semantic_program_is_current_trusted=lambda p: p is self.program,
            _dispatch_semantic_event=Mock(), _semantic_event_sources=Mock(return_value=("observer",)),
        )
        self.options = expand_gift_card_costs(
            self.host, "A", self.program, [{"id": "normal"}], suppress_source_costs=False,
        )
        self.item = SimpleNamespace(
            semantic_key="source", ref="copy:1", kind="spell_copy", controller="B",
            context={**gift_card_context(self.options[2]), "targets_revalidated": True},
        )
        self.host.state.stack.append(self.item)

    def prepare(self):
        return prepare_gift_card_resolution(self.host, self.item, self.program.effects)

    def test_copy_binds_actual_giver_and_preserves_original_private_recipient(self):
        validate_gift_commit(self.host, "A", self.program, self.options[2])
        self.assertEqual(self.options[2]["label"], "Cast and promise a card to C")
        original = json.dumps(self.item.context, sort_keys=True)
        expected = [{"op": "draw", "player": "C", "count": 1, "private": True},
                    {"op": "destroy_targets", "cards": "$targets", "maximum_targets": 2}]
        self.assertEqual(self.prepare(), expected)
        self.host._dispatch_semantic_event.assert_not_called()
        self.item.context = json.loads(original)
        self.assertEqual(self.prepare(), expected)
        self.assertEqual(json.dumps(self.item.context, sort_keys=True), original)
        with patch("quorune.rules.gift_occurrence.event_has_capability_subscriber", return_value=True):
            dispatch_resolving_spell_gift(self.host, self.item)
        self.host._dispatch_semantic_event.assert_called_once_with(
            GIFT_GIVEN_EVENT, {"player": "B", "gift_recipient": "C", "gift_stack_ref": "copy:1"},
            sources=("observer",),
        )

    def test_missing_or_invalid_authority_rejects_before_delivery_without_observers(self):
        original = deepcopy(self.item.context)
        for change in ({"kind": "triggered_ability"}, {"controller": "Z"}, {"semantic_key": "absent"},
                       {"context": {**original, "targets_revalidated": 1}},
                       {"context": {"targets_revalidated": True}},
                       {"context": {**original, GIFT_CARD_PROMISE_FIELD: {"schema_version": 1, "recipient": "Z"}}}):
            with self.subTest(change=change), patch.multiple(self.item, **change), self.assertRaises(ValueError):
                self.prepare()
        with patch.object(self.host, "semantic_program_is_current_trusted", return_value=False):
            with self.assertRaises(ValueError):
                self.prepare()
        self.host.state.stack.append(deepcopy(self.item))
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(self.item.context, original)
        self.host._dispatch_semantic_event.assert_not_called()

    def test_departure_preserves_bonus_and_decline_has_no_occurrence(self):
        self.host.active_seats = ("A", "B")
        with self.assertRaises(ValueError):
            validate_gift_commit(self.host, "A", self.program, self.options[2])
        self.assertEqual(self.prepare(), [{"op": "destroy_targets", "cards": "$targets", "maximum_targets": 2}])
        self.item.context.update(gift_card_context(self.options[0]))
        self.assertEqual(self.prepare(), [{"op": "destroy", "card": "$target.0"}])
        with patch("quorune.rules.gift_occurrence.event_has_capability_subscriber", return_value=True):
            dispatch_resolving_spell_gift(self.host, self.item)
        self.host._dispatch_semantic_event.assert_not_called()

    def test_unrecognized_token_program_cannot_inject_delivery(self):
        for field in ("gift_a_food", "gift_a_treasure", "gift_an_octopus"):
            with self.subTest(field=field), patch.object(self.program, "cost_schema", {field: {"schema_version": 1}}):
                self.assertEqual(expand_gift_card_costs(
                    self.host, "A", self.program, [{"id": "normal"}], suppress_source_costs=False,
                ), [])
                with self.assertRaises(ValueError):
                    validate_gift_commit(self.host, "A", self.program, self.options[2])
                with self.assertRaises(ValueError):
                    self.prepare()
        self.host._dispatch_semantic_event.assert_not_called()

    def test_departed_caster_cannot_offer_or_commit(self):
        self.host.active_seats = ("B", "C")
        self.assertEqual(expand_gift_card_costs(
            self.host, "A", self.program, [{"id": "normal"}], suppress_source_costs=False,
        ), [])
        with self.assertRaises(ValueError):
            validate_gift_commit(self.host, "A", self.program, self.options[1])

    def test_fish_delivery_and_bonus_use_the_same_program_as_the_offer(self):
        from quorune.rules.gift_fish_spells import gift_fish_cost_schema, gift_fish_target_schema

        self.program.cost_schema = gift_fish_cost_schema()
        self.program.target_schema = gift_fish_target_schema(False)
        self.program.effects = [{"op": "bounce", "card": "$target.0"}]
        decline, _, paid = expand_gift_card_costs(
            self.host, "A", self.program, [{"id": "normal"}], suppress_source_costs=False,
        )
        self.assertEqual(paid["label"], "Cast and promise a tapped Fish to C")
        self.assertEqual(paid["target_schema"]["types_none"], ["land"])
        self.assertEqual(decline["target_schema"]["types_any"], ["creature"])
        validate_gift_commit(self.host, "A", self.program, paid)
        self.item.context.update(gift_card_context(paid))
        token, bounce = self.prepare()
        self.assertEqual((token["name"], token["controller"], token["tapped"]), ("Fish Token", "C", True))
        self.assertEqual(bounce, self.program.effects[0])
        self.item.context.update(gift_card_context(decline))
        self.assertEqual(self.prepare(), self.program.effects)

    def test_extra_turn_goes_to_declared_opponent_before_controller_effects(self):
        from quorune.gift_card_model import GIFT_EXTRA_TURN_COST_FIELD
        from quorune.rules.gift_extra_turn_spells import (
            GIFT_EXTRA_TURN_TEMPLATE, gift_extra_turn_protection_effects,
        )
        from quorune.rules.spell_self_exile import SELF_EXILE

        self.program.cost_schema = {GIFT_EXTRA_TURN_COST_FIELD: {"schema_version": 1}}
        self.program.target_schema = None
        self.program.provenance = {"template_id": GIFT_EXTRA_TURN_TEMPLATE}
        self.program.coverage = (SELF_EXILE.mechanic,)
        self.program.effects = list(gift_extra_turn_protection_effects())
        decline, _, paid = expand_gift_card_costs(
            self.host, "A", self.program, [{"id": "normal"}], suppress_source_costs=False,
        )
        self.assertEqual(paid["label"], "Cast and promise an extra turn to C")
        validate_gift_commit(self.host, "A", self.program, paid)
        self.item.context.update(gift_card_context(paid))
        turn, *remaining = self.prepare()
        self.assertEqual(turn, {"op": "extra_turn", "source": "$stack", "player": "C"})
        self.assertEqual(remaining, self.program.effects)
        self.item.context.update(gift_card_context(decline))
        self.assertEqual(self.prepare(), self.program.effects[:1])
        altered = deepcopy(self.program.effects)
        altered[0]["quantity"] = 4.0
        with self.assertRaises(ValueError):
            prepare_gift_card_resolution(self.host, self.item, altered)
