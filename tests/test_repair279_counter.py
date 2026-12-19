import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from quorune.counter_state import CounterChange, CounterStateError, commit_counter_changes, plan_counter_changes
from quorune.model import CardInstance, PlayerState


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("A", "target", "o", "Stone", "A", "A", "battlefield")
        self.player = PlayerState("A", "Alice")
        self.state = NS(cards={"A": self.card}, players={"A": self.player},
                        timestamp_sequence=1, keyword_counter_timestamp_version=2)

    def change(self, *rows):
        plan = plan_counter_changes(self, [CounterChange(kind, "A", name, amount)
                                          for kind, name, amount in rows])
        commit_counter_changes(self, plan)

    def test_shared_clock(self):
        self.change(("player", "charge", 2), ("permanent", "charge", 1),
                    ("player", "poison", 1), ("player", "charge", 1),
                    ("permanent", "flying", 1), ("player", "charge", -1))
        self.assertEqual(self.player.counter_timestamps, {"poison": 3, "charge": 4})
        self.assertEqual(self.card.keyword_counter_timestamps, {"charge": 2, "flying": 5})
        self.assertEqual(self.player.counters, {"charge": 2})
        self.state.timestamp_sequence = 2
        with self.assertRaises(CounterStateError):
            self.change(("player", "energy", 1), ("player", "charge", 1))
        self.assertEqual((self.player.energy, self.state.timestamp_sequence), (0, 2))
        self.state.timestamp_sequence = 5
        self.change(("player", "charge", -2), ("permanent", "charge", -1))
        self.assertEqual(self.player.counter_timestamps, {"poison": 3})
        self.assertEqual(self.card.keyword_counter_timestamps, {"flying": 5})

    def test_legacy(self):
        self.state.keyword_counter_timestamp_version = 1
        self.change(("player", "energy", 1), ("permanent", "charge", 1),
                    ("permanent", "flying", 2))
        self.assertEqual(self.player.counter_timestamps, {})
        self.assertEqual(self.card.keyword_counter_timestamps, {"flying": 2})

    def test_variants(self):
        from quorune.entry_counters import EffectEntryCounter, effect_entry_counter_effects
        from quorune.qualified_hexproof import qualified_hexproof_prohibits
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        names = ("hexproof from red", "trample over planeswalkers")
        effects = effect_entry_counter_effects(object_ref=self.card.ref, counters=[
            EffectEntryCounter(name, 1, "A", "source", "122.6a") for name in names])
        self.change(*[("permanent", row.operations[0].counter_name, row.operations[0].amount)
                      for row in effects])
        base = dict(name="Stone", type_line="Artifact", colors=["G"], keywords=[])
        for zone in ("battlefield", "graveyard"):
            copy = replace(self.card, zone=zone)
            view = evaluate_card_characteristics(copy, base)
            keywords = {word.casefold() for word in view["keywords"]}
            self.assertEqual(keywords, set(names))
            self.assertTrue(qualified_hexproof_prohibits(keywords, NS(colors={"R"})))
            self.assertFalse(qualified_hexproof_prohibits(keywords, NS(colors={"U"})))

    def test_repair279_counter_CounterTests_ordinal(self):
        from quorune.rules.counter_threshold_reset import (
            printed_threshold_reset, counter_threshold_runtime_dependencies, hour_threshold_effects,
            CURRENT_ABILITY_FRAGMENT_COVERAGE, COUNTER_TRANSITION_EVENT, CAPABILITY)
        line = ("When the third charge counter is put on this artifact, shuffle your hand and "
                "graveyard into your library, then draw seven cards. Exile this artifact.")
        template, condition = printed_threshold_reset(line)
        self.assertIsNone(printed_threshold_reset(line + " Draw a card."))
        program = NS(label="Clock — " + line, provenance={"template_id": template},
                     event=COUNTER_TRANSITION_EVENT, active_zone="battlefield", ability_id="trigger:1",
                     event_condition=condition, target_schema=None, cost_schema=None, handlers=[],
                     trigger_limit=None, coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE],
                     effects=hour_threshold_effects())
        self.assertIn(CAPABILITY, counter_threshold_runtime_dependencies(program, None))
        lower, upper = condition["all"][-2:]
        self.assertEqual((lower, upper), (dict(field="before", op="lt", value=3),
                                         dict(field="after", op="gte", value=3)))
        lower["value"] = 2
        with self.assertRaises(ValueError):
            counter_threshold_runtime_dependencies(program, None)

    def test_repair279_counter_CounterTests_departure(self):
        from quorune.compiler.counter_movement_templates import (
            departure_counter_transfer_binding, fixed_counter_movement_trigger_result)
        from quorune.semantic_choices.departure_counter_transfer import (
            DepartureCounterTransferHandler, SemanticChoiceError)
        line = ("Whenever a permanent you control leaves the battlefield, if it had counters on it, "
                "put its charge and flying counters on target permanent you control.")
        spec = departure_counter_transfer_binding(line)
        self.assertIsNone(departure_counter_transfer_binding(line.replace("flying", "charge")))
        binding = NS(event=NS(value=spec.event), variant=spec.variant, body=spec.body,
                     active_zone=spec.active_zone, event_condition=spec.condition)
        _, (effect,), _, _ = fixed_counter_movement_trigger_result(binding, binding.body)
        resolved = dict(effect, card="target", player="A", counters={"charge": 2, "hour": 4})
        query = NS(active_seats=["A"], object=lambda ref, zones: NS(
            phased_out=False, controller="A", logical_object_id="A:1"))
        context = NS(actor="A", stack_controller="A", stack_label="transfer", stack_ref="item", query=query)
        handler = DepartureCounterTransferHandler()
        intent, = handler.prepare(resolved, context).preparation_intents
        self.assertEqual([(p.counter_name, p.amount) for p in intent.placements], [("charge", 2)])
        self.assertFalse(handler.prepare(dict(resolved, counters={"hour": 4}), context).preparation_intents)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(dict(resolved, recipient_identity="A:2"), context)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(dict(resolved, counter_kinds=[]), context)

    def test_merge_stickers(self):
        from quorune.rules.name_stickers import (
            NAME_STICKER_SHEETS, PLACEMENTS, NameSticker, NameStickerPlacement, placements)
        from quorune.rules.composition_merge import combine_stickers, prepare_composition_merge
        from quorune.zone_transitions import ZoneTransitionOwner
        sheet = next(iter(NAME_STICKER_SHEETS))
        def placed(index, stamp):
            return NameStickerPlacement(NameSticker(sheet, index), 0, stamp).to_dict()
        self.card.annotations[PLACEMENTS] = [placed(0, 3)]
        incoming = replace(self.card, object_id="B", zone="stack", annotations={PLACEMENTS: [placed(1, 2)]})
        self.state.cards["B"] = incoming
        with self.assertRaisesRegex(ValueError, "future timestamp"):
            prepare_composition_merge(self, target=self.card, source=incoming, stack_ref="s", position=None)
        combine_stickers(self.card, incoming)
        self.state.timestamp_sequence = 4
        ZoneTransitionOwner(self)._renew_stickers(self.card)
        self.assertEqual([(r.sticker.slot, r.timestamp) for r in placements(self.card)], [(1, 5), (0, 6)])

    def test_repair279_counter_CounterTests_apnap(self):
        from quorune.transform_timestamp_order import select_transform_timestamp_cards, _issue
        from quorune.transform_order_model import TransformTimestampOrderRequired
        self.apnap_order = lambda: ("A", "B")
        other = replace(self.card, object_id="B", ref="second")
        third = replace(self.card, object_id="C", ref="third", controller="B")
        self.state.cards.update(B=other, C=third)
        with self.assertRaises(TransformTimestampOrderRequired) as raised:
            select_transform_timestamp_cards(
                self, [self.card, other, third], reason="transform",
                day_night_instruction=False,
                expected_counts={c.object_id: c.transform_count for c in (self.card, other, third)},
            )
        request = raised.exception.request
        self.assertEqual(request.choices, (("A", ("target", "second")),))
        self.apnap_order = lambda: ("B", "A")
        with self.assertRaisesRegex(ValueError, "APNAP"):
            _issue(self, NS(request=request))

    def test_setter_batch(self):
        from quorune.continuous_effects import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer, order_continuous_effects)
        own = ContinuousEffect("z", "A", Layer.COLOR, "5", 5,
            (ContinuousOperation("set_colors", ("R",)),), origin=ContinuousEffectOrigin.STATIC_ABILITY)
        setter = ContinuousEffect("a", "spell", Layer.COLOR, "5", 5,
            (ContinuousOperation("set_colors", ("U",)),), origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ContinuousObjectIdentity("A", "A:1"), ContinuousObjectIdentity("B", "B:1")))
        other = replace(own, effect_id="y", source_id="B")
        for group in ((setter, own, other), (other, setter, own)):
            ordered, cycles = order_continuous_effects(group)
            self.assertFalse(cycles)
            self.assertEqual(ordered[-1], setter)
        self.assertEqual(order_continuous_effects((replace(own, timestamp=6), setter))[0][0], setter)
