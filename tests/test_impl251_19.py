"""Printed entry values follow only the final copy form (CR 209.1, 210.1, 616.1c)."""

import unittest

import test_entry_copy_values as copies
from common import change_permanent_counter
from quorune.entry_counters import IntrinsicEntryCounter, intrinsic_entry_counter_effects, intrinsic_entry_counters
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.replacement import (
    ReplacementChoiceRequired, ReplacementClass, ReplacementEffect, ReplacementEffectError,
    SetField, apply_replacement,
    replacement_choice,
)
from quorune.semantic_runtime.zone_replacement_inputs import zone_change_snapshot_event
from quorune.semantic_runtime.zone_replacements import (
    capture_zone_change_replacement_snapshot, form_intrinsic_entry_effects,
    prepare_zone_change_replacement_snapshot,
)


class PrintedCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = copies.EntryCopyValueRuntimeTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.cards = fixture()

    def _snapshot(self, kind, field, original, donor_value, *, plain=False):
        session = self.cards.session(251190 + original)
        engine = session.engine
        values = {"type_line": "Token Creature", "power": "3", "toughness": "4"}
        if not plain:
            values["type_line"] += f" {kind}"
            values[field] = str(donor_value)
        ref, = engine.create_token("B", name="Copy target", characteristics=values)
        donor = next(card for card in engine.state.cards.values() if card.ref == ref)
        if not plain:
            change_permanent_counter(engine, donor, field, 1 - donor_value)
        source = self.cards.add(engine, "Clone", zone="hand", ref="entry-source")
        self.cards.assert_closed(session, source)
        # Exercise the real copy graph with explicit prospective printed characteristics.
        preview = dict(engine._effective_card_data(source))
        preview.update({"type_line": f"Creature {kind}", field: str(original)})
        before = authoritative_state_hash(engine.state)
        snapshot = capture_zone_change_replacement_snapshot(
            engine, ((source.object_id, "battlefield"),),
            destination_controllers={source.object_id: "A"},
            entry_characteristics={source.object_id: preview},
        )
        subject, = snapshot.subjects
        event = zone_change_snapshot_event(snapshot, subject)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(original, subject.intrinsic_entry_counters[0].amount)
        if not plain:
            self.assertEqual(1, donor.counters[field])
        return event, snapshot.effects, ref

    def _select(self, event, effects, ref, *, decline=False):
        pending = replacement_choice(event, effects)
        self.assertIsNotNone(pending)
        self.assertEqual(ReplacementClass.ENTERS_COPY, pending.replacement_class)
        option, = [key for key in pending.options if key.endswith(":" + ref)]
        self.assertIn(option, pending.optional_options)
        self.assertFalse(event.children)
        result = apply_replacement(pending, effects, ("decline:" if decline else "") + option)
        self.assertFalse(result.children)
        return result

    def _one_seed(self, event, effects, field, amount):
        pending = replacement_choice(event, effects)
        self.assertIsNotNone(pending)
        only, = pending.options
        self.assertFalse(pending.optional_options)
        result = apply_replacement(pending, effects, only)
        child, = result.children
        self.assertEqual("counter.place", child.kind)
        self.assertEqual((field, amount, "A", "A"), tuple(
            child.payload[key] for key in ("counter_name", "amount", "placing_player", "target_controller")
        ))
        self.assertIsNone(replacement_choice(result, effects))
        return result

    def test_same_type_copy_uses_starting_loyalty_once(self):
        event, effects, ref = self._snapshot("Planeswalker", "loyalty", 2, 4)
        chosen = self._select(event, effects, ref)
        first = self._one_seed(chosen, effects, "loyalty", 4)
        replay = self._select(event, tuple(reversed(effects)), ref)
        self.assertEqual(first.to_dict(), self._one_seed(replay, effects, "loyalty", 4).to_dict())
        self.assertFalse(event.children)

    def test_decline_keeps_original_loyalty(self):
        event, effects, ref = self._snapshot("Planeswalker", "loyalty", 4, 7)
        chosen = self._select(event, effects, ref, decline=True)
        self.assertIsNone(chosen.payload.get("entry_copy_form"))
        self._one_seed(chosen, effects, "loyalty", 4)

    def test_copy_without_printed_type_has_no_counter_child(self):
        for kind, field, amount in (("Planeswalker", "loyalty", 4), ("Battle", "defense", 6)):
            with self.subTest(kind=kind):
                event, effects, ref = self._snapshot(kind, field, amount, None, plain=True)
                chosen = self._select(event, effects, ref)
                self.assertIsNone(replacement_choice(chosen, effects))
                self.assertFalse(chosen.children)

    def test_same_type_copy_uses_printed_defense_once(self):
        event, effects, ref = self._snapshot("Battle", "defense", 3, 6)
        chosen = self._select(event, effects, ref)
        self._one_seed(chosen, effects, "defense", 6)
        declined = self._select(event, effects, ref, decline=True)
        self._one_seed(declined, effects, "defense", 3)

    def test_equal_values_never_offer_two_producers(self):
        for kind, field, amount in (("Planeswalker", "loyalty", 4), ("Battle", "defense", 6)):
            with self.subTest(kind=kind):
                event, effects, ref = self._snapshot(kind, field, amount, amount)
                chosen = self._select(event, effects, ref)
                listed = replacement_choice(chosen, effects)
                copied, = listed.options
                declined = self._select(event, effects, ref, decline=True)
                original, = replacement_choice(declined, effects).options
                self.assertNotEqual(original, copied)
                with self.assertRaises(ReplacementEffectError):
                    apply_replacement(listed, effects, original)
                self.assertFalse(chosen.children)
                self._one_seed(chosen, effects, field, amount)

    def test_zero_original_does_not_hide_nonzero_donor(self):
        event, effects, ref = self._snapshot("Planeswalker", "loyalty", 0, 4)
        chosen = self._select(event, effects, ref)
        self._one_seed(chosen, effects, "loyalty", 4)
        declined = self._select(event, effects, ref, decline=True)
        self.assertIsNone(replacement_choice(declined, effects))
        self.assertFalse(declined.children)

    def test_second_copy_replaces_first_form_before_any_seed(self):
        event, effects, ref = self._snapshot("Planeswalker", "loyalty", 2, 4)
        chosen = self._select(event, effects, ref)
        # Model an acquired copy instruction whose final form has no loyalty.
        # A form guard alone would still let the first donor seed too early.
        acquired = ReplacementEffect(
            effect_id="second-form", source_id=event.payload["object_ref"],
            event_kind="zone.change", replacement_class=ReplacementClass.ENTERS_COPY,
            conditions={"entry_copy_form": {"eq": chosen.payload["entry_copy_form"]}},
            operations=(
                SetField("entry_copy_source", "final-donor"),
                SetField("entry_copy_form", "final"),
                SetField("entry_copy", {"name": "Final", "type_line": "Artifact"}),
                SetField("object_types", ("artifact",)),
            ),
        )
        combined = (*effects, acquired)
        pending = replacement_choice(chosen, combined)
        self.assertEqual((acquired.effect_id,), pending.options)
        final = apply_replacement(pending, combined, acquired.effect_id)
        self.assertFalse(final.children)
        self.assertIsNone(replacement_choice(final, combined))

    def test_zero_instruction_preserves_sequence_and_unrelated_producers(self):
        printed = intrinsic_entry_counters(
            {"loyalty": "0", "defense": "6"}, card_types=("planeswalker", "battle"),
        )
        other = IntrinsicEntryCounter("defense", 6, None, "122.6a")
        saga, = intrinsic_entry_counters({}, card_types=("enchantment",), card_subtypes=("saga",))
        inputs = dict(object_ref="entrant", destination_controller="A", counters=(*printed, other, saga))
        original = intrinsic_entry_counter_effects(**inputs)
        self.assertEqual(original, form_intrinsic_entry_effects(**inputs, copy_possible=False))
        defense, distinct, lore = form_intrinsic_entry_effects(**inputs, copy_possible=True)
        self.assertEqual((1, 2, 3), tuple(row.operations[0].sequence for row in (defense, distinct, lore)))
        self.assertEqual(("defense", 6), (defense.operations[0].counter_name, defense.operations[0].amount))
        self.assertEqual({"eq": None}, defense.conditions["entry_copy_form"])
        self.assertEqual(ReplacementClass.OTHER, defense.replacement_class)
        self.assertEqual(original[1:], (distinct, lore))

    def test_simultaneous_entrant_without_copy_keeps_original_effects(self):
        session = self.cards.session(251211)
        engine = session.engine
        source = self.cards.add(engine, "Clone", zone="hand", ref="copy-entrant")
        other = self.cards.add(engine, "Generic Bound Plains", zone="hand", ref="other-entrant")
        engine.create_token(
            "B", name="Creature donor",
            characteristics={"type_line": "Token Creature", "power": "2", "toughness": "3"},
        )
        before = authoritative_state_hash(engine.state)
        entrants = (source, other)
        snapshot = capture_zone_change_replacement_snapshot(
            engine, tuple((card.object_id, "battlefield") for card in entrants),
            destination_controllers={card.object_id: "A" for card in entrants},
            entry_characteristics={
                card.object_id: {
                    **engine._effective_card_data(card), "type_line": "Creature Planeswalker", "loyalty": "4",
                }
                for card in entrants
            },
        )
        subject = next(row for row in snapshot.subjects if row.object_id == other.object_id)
        event = zone_change_snapshot_event(snapshot, subject)
        existing, = intrinsic_entry_counter_effects(
            object_ref=other.ref, destination_controller="A", counters=subject.intrinsic_entry_counters,
        )
        self.assertIn(existing, snapshot.effects)
        self._one_seed(event, snapshot.effects, "loyalty", 4)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_four_player_batch_suspends_and_replays_only_final_choices(self):
        session = self.cards.session(251212)
        engine = session.engine
        entrants = {
            seat: self.cards.add(engine, "Clone", seat=seat, zone="hand", ref=f"copy-{seat}")
            for seat in ("B", "A")
        }
        donor, = engine.create_token("C", name="Donor", characteristics={
            "type_line": "Token Creature Planeswalker", "loyalty": "4",
            "power": "2", "toughness": "3",
        })
        before = authoritative_state_hash(engine.state)
        snapshot = capture_zone_change_replacement_snapshot(
            engine, tuple((card.object_id, "battlefield") for card in entrants.values()),
            destination_controllers={card.object_id: seat for seat, card in entrants.items()},
            entry_characteristics={
                card.object_id: {
                    **engine._effective_card_data(card), "type_line": "Creature Planeswalker", "loyalty": "2",
                }
                for card in entrants.values()
            },
        )

        def prepare(*choices):
            return prepare_zone_change_replacement_snapshot(snapshot, host=engine, selections=choices)

        with self.assertRaises(ReplacementChoiceRequired) as first:
            prepare()
        pending = first.exception.pending.choice
        self.assertEqual("A", pending.chooser)
        self.assertFalse(pending.event.children)
        accepted, = [key for key in pending.options if key.endswith(":" + donor)]
        with self.assertRaises(ReplacementChoiceRequired) as second:
            prepare(accepted)
        pending = second.exception.pending.choice
        self.assertEqual("B", pending.chooser)
        self.assertFalse(pending.event.children)
        alternative, = [key for key in pending.options if key.endswith(":" + donor)]
        self.assertNotEqual(accepted, alternative)
        with self.assertRaises(ReplacementEffectError):
            prepare(accepted, accepted)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        choices = (accepted, "decline:" + alternative)
        results = prepare(*choices)
        repeated = prepare(*choices)
        for seat, amount in (("A", 4), ("B", 2)):
            object_id = entrants[seat].object_id
            result = results[object_id]
            counter, = result.counter_events
            self.assertEqual((seat, "loyalty", amount), tuple(
                counter.payload[key] for key in ("placing_player", "counter_name", "amount")
            ))
            self.assertTrue(result.journal)
            self.assertEqual(result.journal, repeated[object_id].journal)
            self.assertEqual(result.event.to_dict(), repeated[object_id].event.to_dict())
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_cast_clone_of_depleted_battle_reloads_with_new_protector(self):
        session = self.cards.session(251213)
        engine = session.engine
        ref, = engine.create_token("B", name="Defending creature", characteristics={
            "type_line": "Token Creature Battle", "defense": "6", "power": "3", "toughness": "4",
        })
        donor = next(card for card in engine.state.cards.values() if card.ref == ref)
        change_permanent_counter(engine, donor, "defense", -5)
        self.assertEqual("B", donor.battle_protector)
        source = self.cards.add(engine, "Clone", zone="hand", ref="battle-copy")
        self.cards.assert_closed(session, source)
        self.cards.prepare(session, mana={"U": 4, "C": 4})
        self.cards.checkpoint(session)
        self.cards.cast(session, "A", source)
        pending = self.cards.resolve(session)
        self.assertEqual("replacement.order", pending.kind)
        session = self.cards.replay(session, load=True)
        projection = StateProjector(self.cards.db, session.state)
        for seat in ("B", "C", "D"):
            self.assertIsNone(projection._decision(f"pilot:{seat}"))
        decision = projection._decision("pilot:A")
        option, = [
            row["id"] for row in decision["ctx"]["options"]
            if ref in row["id"] and not row["id"].startswith("decline:")
        ]
        before = authoritative_state_hash(session.state)
        action = {"action_id": "choose", "replacement": option}
        self.assertFalse(session.act("pilot:B", dict(action)).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", action)
        self.assertTrue(result.ok, result.summary)
        self.cards.resolve(session)
        restored = self.cards.replay(session, load=True)
        for current in (session, restored):
            with self.subTest(reloaded=current is restored):
                clone = current.state.cards[source.object_id]
                original = current.state.cards[donor.object_id]
                self.assertEqual(("battlefield", "A", 6), (
                    clone.zone, clone.battle_protector, clone.counters["defense"],
                ))
                self.assertEqual(("B", 1), (original.battle_protector, original.counters["defense"]))
