"""Current chapter membership, including multiple abilities at one symbol."""
from types import SimpleNamespace
import unittest

from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, StaticComponentSpec
from quorune.model import CardInstance, StackItem
from quorune.saga_lifecycle import CurrentChapters, FINAL_SAGA_CHAPTER_RESOLVED_EVENT, SagaLifecycleError
from quorune.saga_progression import (
    SagaProgressionError, dispatch_resolved_final_saga_chapter, represented_chapter_numbers,
    saga_final_chapter_snapshot,
)
from quorune.state_based_actions import PermanentSnapshot, evaluate_permanent_state_based_actions


class SagaFinalityTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("saga", "A1", "ordinary", "Saga", "A", "C", "battlefield")
        self.card.counters["lore"] = 3
        self.programs = {
            key: SimpleNamespace(
                key=key, event=f"saga.chapter.{chapter}", handlers=(),
                coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            )
            for key, chapter in (("chapter:first", 1), ("chapter:last", 3), ("chapter:tied", 3))
        }
        self.current = set(self.programs)
        self.trusted = set(self.programs)
        self.observer = CardInstance("observer", "C1", "observer", "Observer", "C", "C", "battlefield")
        self.watch = SimpleNamespace(event=FINAL_SAGA_CHAPTER_RESOLVED_EVENT)
        self.events = []
        self.host = SimpleNamespace(
            state=SimpleNamespace(
                cards={"saga": self.card, "observer": self.observer}, stack=[], pending_trigger_batches=[],
                players={"C": SimpleNamespace(zones={"battlefield": ["saga", "observer"]})},
                saga_intrinsic_ability_version=2,
            ),
            semantics=SimpleNamespace(
                get=self.programs.get,
                programs_for_oracle=lambda oracle: tuple(self.programs.values()) if oracle == "ordinary" else (self.watch,),
                programs_for_event=lambda event: (self.watch,) if event == self.watch.event else (),
            ),
            semantic_program_is_current_trusted=lambda program: program.key in self.trusted,
            _effective_card_data=lambda card: {
                "type_line": "Enchantment — Saga", "mana_value": 4,
                "ability_fragments": [StaticComponentSpec(key) for key in sorted(self.current)],
            },
            _dispatch_semantic_event=lambda event, context: self.events.append((event, context)),
        )

    def item(self, key):
        return StackItem(
            stack_id=key, ref=f"S-{key}", kind="triggered_ability", controller="C", label=key,
            source_object_id=self.card.object_id, semantic_key=key, visibility=["A", "B", "C", "D"],
            context={"source_logical_object_id": self.card.logical_object_id},
        )

    def sacrifices(self):
        snapshot = saga_final_chapter_snapshot(self.host, self.card)
        permanent = PermanentSnapshot(
            object_id="saga", card_types=frozenset({"enchantment"}), subtypes=frozenset({"saga"}),
            controller="C", saga=snapshot,
        )
        return evaluate_permanent_state_based_actions([permanent]).saga_sacrifices

    def test_gaps_loss_and_empty_are_distinct_from_untrusted_chapters(self):
        def current():
            return CurrentChapters(represented_chapter_numbers(self.host, self.card))

        self.assertEqual((1, 3), current().numbers)
        self.assertEqual(3, current().final_chapter_number)
        self.card.counters["lore"] = 1
        self.assertEqual((), self.sacrifices())
        self.current = {"chapter:first"}
        self.assertEqual(1, current().final_chapter_number)
        self.assertEqual(1, len(self.sacrifices()))
        self.current.clear()
        self.assertEqual(0, current().final_chapter_number)
        self.assertFalse(current().is_final(0))
        self.assertEqual((), self.sacrifices())
        self.trusted.clear()
        with self.assertRaises(SagaProgressionError):
            self.sacrifices()
        for malformed in ((1, 1), (3, 1), (False,), (0,)):
            with self.assertRaises(SagaLifecycleError):
                CurrentChapters(malformed)

    def test_both_highest_abilities_dispatch_but_earlier_symbol_does_not(self):
        for key in ("chapter:first", "chapter:tied", "chapter:last"):
            dispatch_resolved_final_saga_chapter(self.host, self.item(key))
        self.assertEqual([
            (FINAL_SAGA_CHAPTER_RESOLVED_EVENT, {
                "card": "A1", "card_object_identity": self.card.logical_object_id,
                "controller": "C", "chapter": 3, "mana_value": 4,
            }),
        ] * 2, self.events)
        self.current.clear()
        dispatch_resolved_final_saga_chapter(self.host, self.item("chapter:last"))
        self.assertEqual(2, len(self.events))

    def test_pending_batch_and_live_incarnation_are_both_required(self):
        item = self.item("chapter:first")
        pending = self.host.state.pending_trigger_batches
        pending.append({"groups": [{"items": [item]}]})
        self.assertEqual((), self.sacrifices())
        item.context["source_logical_object_id"] = "previous"
        self.assertEqual(1, len(self.sacrifices()))
        pending.clear()
        self.card.phased_out = True
        self.assertEqual((), self.sacrifices())

    def test_earlier_chapter_protects_until_it_leaves_the_stack(self):
        stack = self.host.state.stack
        stack.extend([self.item("chapter:first"), self.item("chapter:last")])
        self.assertEqual((), self.sacrifices())
        dispatch_resolved_final_saga_chapter(self.host, stack.pop())
        self.assertEqual((), self.sacrifices())
        earlier = stack.pop()
        completed, = self.sacrifices()
        self.assertEqual("C", completed.controller)
        self.assertEqual(3, completed.final_chapter_number)
        earlier.context["source_logical_object_id"] = "old-incarnation"
        stack.append(earlier)
        self.assertEqual((completed,), self.sacrifices())
