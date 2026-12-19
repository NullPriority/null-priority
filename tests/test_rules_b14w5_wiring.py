from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.amass import (
    FixedAmassSpec,
    amassed_army_result_binding,
    bind_amassed_army_follow_up,
)
from quorune.carddb import CardDatabase
from quorune.compiler.amass_templates import (
    AMASSED_ARMY_RESULT_REF,
    AmassedArmyResultBinding,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_query import ObjectQueryResult
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.amass import (
    AMASS_COMPLETED,
    AmassCompletion,
    commit_amass_completion,
)
from quorune.semantic_choices.context import (
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.self_counter_keyword_actions import (
    FixedSelfCounterKeywordActionHandler,
)
from scripts.build_test_database import build_fixture_database


def _object_row(*, counters: dict[str, int] | None = None) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id="fixture:b14w5-source",
        logical_object_id="logical:b14w5-source",
        ref="A-b14w5-source",
        printed_name="Adapt Zero Fixture",
        owner="A",
        controller="A",
        zone="battlefield",
        types=("creature",),
        counters=FrozenMap(counters or {}),
    )


def _choice_context(row: ObjectQueryResult) -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor="A",
        stack_ref="S-b14w5-1",
        stack_controller="A",
        stack_label="Adapt 0",
        source_ref=row.ref,
        card_ref=None,
        semantic_program_id="fixture:b14w5-adapt-zero",
        semantic_program_version=1,
        query=SnapshotSemanticChoiceQuery(
            seat_order=("A", "B"),
            active_order=("A", "B"),
            object_rows=(row,),
            libraries_by_seat=FrozenMap({"A": (), "B": ()}),
        ),
        source_logical_object_id=row.logical_object_id,
    )


class RulesB14W5AdaptZeroTests(unittest.TestCase):
    def setUp(self):
        self.handler = FixedSelfCounterKeywordActionHandler()

    def test_b14w5_701_46a_adapt_zero_resolves_without_counters(self):
        effect = {
            "op": self.handler.operation,
            "action": "adapt",
            "amount": 0,
            "source": "A-b14w5-source",
        }
        empty_row = _object_row()
        prepared = self.handler.prepare(effect, _choice_context(empty_row))
        self.assertIsNone(prepared.request)
        self.assertEqual((), prepared.preparation_intents)
        self.assertIsNotNone(prepared.auto_continue)
        self.assertIn("adapt", prepared.auto_continue.reason)

        countered_row = _object_row(counters={"+1/+1": 1})
        already = self.handler.prepare(effect, _choice_context(countered_row))
        self.assertIsNone(already.request)
        self.assertEqual((), already.preparation_intents)
        self.assertIsNotNone(already.auto_continue)
        self.assertIn("already has", already.auto_continue.reason)

        for malformed in (-1, True, "0"):
            with self.subTest(amount=malformed):
                with self.assertRaises(SemanticChoiceError):
                    self.handler.prepare(
                        {**effect, "amount": malformed},
                        _choice_context(empty_row),
                    )


class RulesB14W5AmassBindingTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b14w5_rules.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json"],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Rules B14-w5",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_b14w5_701_47c_amassed_army_binding_wired_to_completion_and_commit(self):
        game = self.session(7014703)
        engine = game.engine
        dispatched = []
        original_dispatch = type(engine)._dispatch_semantic_event

        def spy(host, event, context, **kwargs):
            if event == "player.amasses":
                dispatched.append(dict(context))
            return original_dispatch(host, event, context, **kwargs)

        follow_up = {
            "op": "grant_keyword",
            "target": AMASSED_ARMY_RESULT_REF,
            "keyword": "hexproof",
        }

        with patch.object(type(engine), "_dispatch_semantic_event", autospec=True, side_effect=spy):
            no_army = AmassCompletion(
                actor="A",
                stack="stack:b14w5-none",
                spec=FixedAmassSpec(subtype="Orc", amount=2),
                army=None,
                army_object_id=None,
                army_logical_object_id=None,
            )
            self.assertIsNone(no_army.army_binding())
            self.assertIsNone(no_army.bind_follow_up(follow_up))
            self.assertIsNone(commit_amass_completion(engine, no_army.record()))

            army = self.add(engine, "Generic Bound Body", ref="b14w5-amassed-army")
            with_army = AmassCompletion(
                actor="A",
                stack="stack:b14w5-one",
                spec=FixedAmassSpec(subtype="Zombie", amount=1),
                army=army.ref,
                army_object_id=army.object_id,
                army_logical_object_id=army.logical_object_id,
            )
            committed = commit_amass_completion(engine, with_army.record())

        expected_binding = amassed_army_result_binding(
            object_id=army.object_id,
            object_ref=army.ref,
            logical_object_id=army.logical_object_id,
            subtype="Zombie",
        )
        self.assertIsInstance(committed, AmassedArmyResultBinding)
        self.assertEqual(expected_binding, committed)
        self.assertEqual(expected_binding, with_army.army_binding())
        self.assertEqual(
            {
                "op": "grant_keyword",
                "target": army.ref,
                "keyword": "hexproof",
            },
            with_army.bind_follow_up(follow_up),
        )
        self.assertEqual(
            with_army.bind_follow_up(follow_up),
            bind_amassed_army_follow_up(committed, follow_up),
        )

        # Event payload remains unchanged (no extra keys injected into player.amasses).
        events = [ev for ev in engine.state.events if ev.code == AMASS_COMPLETED]
        self.assertEqual(2, len(events))
        self.assertEqual(2, len(dispatched))
        self.assertEqual({"player": "A", **events[0].details}, dispatched[0])
        self.assertEqual({"player": "A", **events[1].details}, dispatched[1])


if __name__ == "__main__":
    unittest.main()
