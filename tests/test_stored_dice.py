"""CR 706.8 linked permanent rolls, using real card checkpoints and seeded publication."""

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.model import CardInstance, StackItem
from quorune.rules.die_roll_occurrence import FixedDieRollOccurrence
from quorune.rules.random_selection import roll_fixed_die
from quorune.rules.stored_dice import (
    StoredDiceInstruction,
    StoredResult,
    read_stored_dice,
)
from quorune.zone_object_state import reset_card_after_zone_change


class StoredDiceTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance(
            object_id="private-identity", ref="C1", oracle_id="private-oracle",
            printed_name="Centaur of Attention", owner="A", controller="B", zone="battlefield",
        )
        self.source = ContinuousObjectIdentity(self.card.object_id, self.card.logical_object_id)
        self.players = ("A", "B", "C", "D")
        self.events = []
        self.host = SimpleNamespace(
            state=SimpleNamespace(
                config=SimpleNamespace(seed=4611), players=dict.fromkeys(self.players),
                cards={self.card.object_id: self.card},
            ),
            _log=lambda *args, **kwargs: self.events.append((args, kwargs)),
        )

    def read(self, pair="private-pair"):
        return read_stored_dice(self.host, source=self.source, ability_pair=pair)

    def command(self, stack, pair="private-pair"):
        self.host.state.stack = [StackItem(
            stack_id="private-" + stack, ref=stack, kind="triggered_ability", controller="B",
            label="Stored results", source_object_id=self.card.object_id,
            context={"source_logical_object_id": self.source.logical_object_id, "currently_resolving": True},
        )]
        return StoredDiceInstruction.bind(self.host, ability_pair=pair, instruction_pointer=2)

    def checkpoint(self):
        return json.dumps(self.card.to_dict(), sort_keys=True)

    def test_centaur_controller_choice_and_zero_rerolls(self):
        batch = self.command("S1").store(self.host, kinds=(6,) * 5)
        self.assertEqual([6] * 5, [row.sides for row in batch.slots])
        self.assertEqual([event[0][3]["result"] for event in self.events],
                         [row.value for row in batch.slots])
        self.card.controller = "C"
        choice = self.command("S2")
        offers = [choice.offer(self.host, viewer=player) for player in self.players]
        self.assertEqual([None, [
            {"slot": index, "sides": 6, "value": row.value}
            for index, row in enumerate(batch.slots)
        ], None, None], offers)
        self.assertNotIn("private-", json.dumps([offers, self.events]))
        before = self.checkpoint()
        self.assertEqual(batch, choice.reroll(self.host, actor="B", selected=()))
        self.assertEqual(before, self.checkpoint())
        self.assertEqual(5, len(self.events))

    def test_same_value_distinct_kinds_and_repeated_store(self):
        with patch("quorune.rules.stored_dice.publish_resolution_die_roll", return_value=4):
            self.command("S1").store(self.host, kinds=(6,))
            self.command("S2").store(self.host, kinds=(20,))
        self.assertEqual((StoredResult(6, 4), StoredResult(20, 4)), self.read().slots)
        self.assertNotEqual(*self.read().slots)

    def test_subset_mixed_dice_seeded_ordinals_and_reload(self):
        batch = self.command("S1").store(self.host, kinds=(6, 6, 8, 6))
        before = self.checkpoint()
        self.events.clear()
        command = self.command("S2")
        pending = json.dumps(command.to_dict())
        result = command.reroll(self.host, actor="B", selected=(3, 0, 2))
        expected = [
            StoredResult(sides, roll_fixed_die(sides, seed=4611, instruction_key=key, seat="B"))
            for sides, key in ((6, "S2|2"), (8, "S2|2|roll:2"), (6, "S2|2|roll:3"))
        ]
        self.assertEqual((expected[0], batch.slots[1], expected[1], expected[2]), result.slots)
        self.assertEqual([
            {"player": "B", "stack": "S2", "sides": row.sides, "result": row.value}
            for row in expected
        ], [event[0][3] for event in self.events])
        after, events = self.checkpoint(), self.events.copy()
        self.card = CardInstance.from_dict(json.loads(before))
        self.host.state.cards[self.card.object_id] = self.card
        self.events.clear()
        restored = StoredDiceInstruction.from_dict(json.loads(pending))
        replay = restored.reroll(self.host, actor="B", selected=(0, 2, 3))
        self.assertEqual((result, after, events), (replay, self.checkpoint(), self.events))

    def test_linked_grants_and_zone_change(self):
        first = self.command("S1").store(self.host, kinds=(6, 8))
        self.assertEqual((), self.read("grant").slots)
        other = self.command("S2", "grant").store(self.host, kinds=(20,))
        self.assertEqual(first, self.read())
        self.command("S3").reroll(self.host, actor="B", selected=(0,))
        self.assertEqual(other, self.read("grant"))
        old = self.command("S4")
        reset_card_after_zone_change(self.card, destination="graveyard", stack_to_battlefield=False)
        self.card.zone_change_counter += 2
        self.source = ContinuousObjectIdentity(self.card.object_id, self.card.logical_object_id)
        self.assertEqual((), self.read().slots)
        self.assertEqual((), self.read("grant").slots)
        with self.assertRaises(ValueError):
            old.reroll(self.host, actor="B", selected=(1,))
        self.assertEqual(4, len(self.events))

    def test_invalid_choices_and_stale_equal_faces_do_not_publish(self):
        self.command("S1").store(self.host, kinds=(6, 6))
        stale = self.command("S2")
        with patch("quorune.rules.stored_dice.publish_resolution_die_roll",
                   return_value=stale.expected.slots[0].value):
            stale.reroll(self.host, actor="B", selected=(0,))
        self.assertEqual(stale.expected.slots, self.read().slots)
        before = self.checkpoint()
        with self.assertRaises(ValueError):
            stale.reroll(self.host, actor="B", selected=(0,))
        current = self.command("S3")
        for command, actor, selected in (
            (stale, "B", (1,)), (current, "A", (0,)), (current, "B", (0, 0)),
            (current, "B", (0, 2)), (current, "B", (-1,)), (current, "B", (True,)),
        ):
            with self.subTest(actor=actor, selected=selected), self.assertRaises(ValueError):
                command.reroll(self.host, actor=actor, selected=selected)
        with self.assertRaises(ValueError):
            current.store(self.host, kinds=(6, False))
        self.assertEqual(before, self.checkpoint())
        self.assertEqual(2, len(self.events))

    def test_resolving_stack_binding_expires_without_a_roll(self):
        self.command("S1").store(self.host, kinds=(6,))
        choice = self.command("S2")
        before = self.checkpoint()
        item, = self.host.state.stack
        item.context["currently_resolving"] = False
        with self.assertRaises(ValueError):
            choice.reroll(self.host, actor="B", selected=(0,))
        item.context["currently_resolving"] = True
        item.context["source_logical_object_id"] = "private-identity@4"
        with self.assertRaises(ValueError):
            choice.offer(self.host, viewer="B")
        self.assertEqual(before, self.checkpoint())
        self.assertEqual(1, len(self.events))

    def test_choice_checkpoint_rejects_unknowns_and_forged_link(self):
        self.command("S1").store(self.host, kinds=(8,))
        choice = self.command("S2")
        raw = choice.to_dict()
        for invalid in (dict(raw, actor="A"), dict(raw, schema_version=True), dict(raw, instruction_pointer=-1)):
            with self.assertRaises(ValueError):
                StoredDiceInstruction.from_dict(invalid)
        before = self.checkpoint()
        raw["expected"]["ability_pair"] = "other"
        forged = StoredDiceInstruction.from_dict(raw)
        with self.assertRaises(ValueError):
            forged.reroll(self.host, actor="B", selected=(0,))
        self.assertEqual(before, self.checkpoint())
        self.assertEqual(1, len(self.events))

    def test_retained_results_skip_ignored_samples_and_preserve_adjustments(self):
        store = self.command("S1")
        occurrence = FixedDieRollOccurrence("B", "S1|2", 6, (1, 6, 3), (0,), (7, 2))
        batch = store.store_retained(self.host, occurrence=occurrence, kinds=(6, 6))
        self.assertEqual((StoredResult(6, 7), StoredResult(6, 2)), batch.slots)
        reroll = self.command("S2")
        next_roll = FixedDieRollOccurrence("B", "S2|2", 6, (2, 4), (0,), (5,))
        updated = reroll.reroll_retained(self.host, actor="B", selected=(0,), occurrence=next_roll)
        self.assertEqual((StoredResult(6, 5), StoredResult(6, 2)), updated.slots)
        self.assertEqual([], self.events)

    def test_retained_results_require_matching_resolution_kind_count_and_player(self):
        self.command("S1").store(self.host, kinds=(6, 8))
        reroll = self.command("S2")
        before = self.checkpoint()
        occurrence = FixedDieRollOccurrence("B", "S2|2", 6, (3,), (), (3,))
        for invalid in (
            replace(occurrence, seat="A"),
            replace(occurrence, instruction_key="S1|2"),
            replace(occurrence, instruction_key="S2|1"),
            replace(occurrence, sides=8),
            replace(occurrence, samples=(3, 4), results=(3, 4)),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                reroll.reroll_retained(self.host, actor="B", selected=(0,), occurrence=invalid)
        with self.assertRaises(ValueError):
            reroll.reroll_retained(self.host, actor="B", selected=(0, 1),
                                   occurrence=replace(occurrence, samples=(3, 4), results=(3, 4)))
        self.assertEqual(before, self.checkpoint())
        self.assertEqual(2, len(self.events))

    def test_interrupted_batch_never_commits_a_partial_replacement(self):
        first = self.command("S1").store(self.host, kinds=(6, 8))
        reroll = self.command("S2")
        before = self.checkpoint()
        with patch("quorune.rules.stored_dice.publish_resolution_die_roll",
                   side_effect=[3, RuntimeError("interrupted")]):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                reroll.reroll(self.host, actor="B", selected=(0, 1))
        self.assertEqual(first, self.read())
        self.assertEqual(before, self.checkpoint())
        reroll.reroll(self.host, actor="B", selected=(0, 1))
        self.assertEqual(first.revision + 1, self.read().revision)

    def test_phasing_preserves_the_link_but_blocks_choices_until_return(self):
        batch = self.command("S1").store(self.host, kinds=(8,))
        choice = self.command("S2")
        self.card.phased_out = True
        with self.assertRaises(ValueError):
            choice.offer(self.host, viewer="B")
        with self.assertRaises(ValueError):
            choice.reroll(self.host, actor="B", selected=(0,))
        self.card.phased_out = False
        self.assertEqual(batch, self.read())
        self.assertEqual(1, len(self.events))

    def test_invalid_checkpoint_is_never_treated_as_empty(self):
        self.command("S1").store(self.host, kinds=(8,))
        records = self.card.annotations["stored_dice_v1"]
        records.append(records[0])
        with self.assertRaises(ValueError):
            self.read()
        records.pop()
        records[0]["slots"][0]["value"] = True
        with self.assertRaises(ValueError):
            self.read()

    def test_retained_mixed_kind_store_and_selected_adjustments(self):
        store = self.command("S1")
        kinds = (6, 8, 6, 6)
        rolls = store.plan_store(self.host, kinds=kinds)
        self.assertEqual([(6, 3, "S1|2|kind:6"), (8, 1, "S1|2|kind:8")], [
            (roll.sides, len(roll.results), roll.instruction_key) for roll in rolls
        ])
        before = store.store_retained(self.host, kinds=kinds, occurrence=rolls)
        self.assertEqual(
            [rolls[0].results[0], rolls[1].results[0], *rolls[0].results[1:]],
            [slot.value for slot in before.slots],
        )
        choice = self.command("S2")
        selected = (3, 1, 0)
        d6, d8 = choice.plan_reroll(self.host, actor="B", selected=selected)
        self.assertEqual((2, 1), (len(d6.results), len(d8.results)))
        self.assertEqual("S2|2|kind:6", d6.instruction_key)
        self.assertEqual("S2|2|kind:8", d8.instruction_key)
        final = (
            replace(d6, samples=(2, 1, 6), ignored_indices=(1,), results=(3, 7)),
            replace(d8, samples=(4,), results=(4,)),
        )
        after = choice.reroll_retained(self.host, actor="B", selected=selected, occurrence=final)
        self.assertEqual(
            (StoredResult(6, 3), StoredResult(8, 4), before.slots[2], StoredResult(6, 7)),
            after.slots,
        )
        self.assertEqual(before.revision + 1, after.revision)
        self.assertEqual([], self.events)
        with self.assertRaises(ValueError):
            choice.plan_reroll(self.host, actor="B", selected=selected)

    def test_retained_group_mismatch_is_atomic(self):
        self.command("S1").store(self.host, kinds=(6, 8, 6))
        choice = self.command("S2")
        selected = (0, 1, 2)
        d6, d8 = choice.plan_reroll(self.host, actor="B", selected=selected)
        snapshot = self.checkpoint()
        for invalid in (
            (), (d6,), (d8, d6), (d6, d6), (d6, d8, d8), [d6, d8],
            (d6, replace(d8, seat="C")),
            (d6, replace(d8, instruction_key="S2|2")),
            (d6, replace(d8, samples=(2, 3), results=(2, 3))),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                choice.reroll_retained(self.host, actor="B", selected=selected, occurrence=invalid)
            self.assertEqual(snapshot, self.checkpoint())
        for seat in ("A", "C", "D"):
            self.assertIsNone(choice.offer(self.host, viewer=seat))
            with self.assertRaises(ValueError):
                choice.plan_reroll(self.host, actor=seat, selected=selected)
        self.assertEqual(3, len(self.events))

    def test_retained_group_checkpoint_seeded_replay_and_zero_choice(self):
        original = self.command("S1").store(self.host, kinds=(8, 6, 8))
        choice = self.command("S2")
        snapshot = self.checkpoint()
        self.assertEqual((), choice.plan_reroll(self.host, actor="B", selected=()))
        self.assertEqual(original, choice.reroll_retained(
            self.host, actor="B", selected=(), occurrence=(),
        ))
        self.assertEqual(snapshot, self.checkpoint())
        pending = json.dumps(choice.to_dict())
        rolls = choice.plan_reroll(self.host, actor="B", selected=(2, 1, 0))
        choice.reroll_retained(self.host, actor="B", selected=(2, 1, 0), occurrence=rolls)
        after = self.checkpoint()
        self.card = CardInstance.from_dict(json.loads(snapshot))
        self.host.state.cards[self.card.object_id] = self.card
        restored = StoredDiceInstruction.from_dict(json.loads(pending))
        replay = restored.plan_reroll(self.host, actor="B", selected=(0, 1, 2))
        self.assertEqual(rolls, replay)
        restored.reroll_retained(self.host, actor="B", selected=(0, 1, 2), occurrence=replay)
        self.assertEqual(after, self.checkpoint())
        self.assertEqual(3, len(self.events))
