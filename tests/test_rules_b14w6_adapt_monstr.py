from __future__ import annotations

import unittest

from quorune.compiler.self_counter_keyword_actions import (
    compound_self_counter_keyword_action_template,
    fixed_self_counter_keyword_action_template,
    variable_self_counter_keyword_action_template,
    zero_adapt_effect_template,
    zero_monstrosity_effect_template,
)
from quorune.model import CardInstance
from quorune.object_query import ObjectQueryResult
from quorune.permanent_designations import (
    PermanentDesignationError,
    current_monstrosity_x,
    monstrosity_x,
    permanent_numeric_designations,
)
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.context import (
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.self_counter_keyword_actions import (
    FixedSelfCounterKeywordActionHandler,
)
from quorune.semantic_runtime import BecomeMonstrousIntent, PlaceCountersIntent


def _object_row(
    *,
    counters: dict[str, int] | None = None,
    monstrous_value: int | None = None,
    logical_object_id: str = "logical:source",
    zone: str = "battlefield",
    phased_out: bool = False,
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id="fixture:source",
        logical_object_id=logical_object_id,
        ref="A-source",
        printed_name="Source fixture",
        owner="A",
        controller="A",
        zone=zone,
        types=("creature",),
        counters=FrozenMap(counters or {}),
        phased_out=phased_out,
        monstrous_value=monstrous_value,
    )


def _context(row: ObjectQueryResult) -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor="A",
        stack_ref="S1",
        stack_controller="A",
        stack_label="B14-w6 self-counter keyword action",
        source_ref=row.ref,
        card_ref=None,
        semantic_program_id="fixture:b14w6-self-counter",
        semantic_program_version=1,
        query=SnapshotSemanticChoiceQuery(
            seat_order=("A", "B"),
            active_order=("A", "B"),
            object_rows=(row,),
            libraries_by_seat=FrozenMap({"A": (), "B": ()}),
        ),
        source_logical_object_id="logical:source",
    )


class RulesB14w6AdaptMonstrosityTests(unittest.TestCase):
    def setUp(self):
        self.handler = FixedSelfCounterKeywordActionHandler()

    def test_b14w6_adapt_zero_template_and_handler_noop(self):
        for text in ("Adapt 0.", "Adapt zero.", "adapt 0"):
            with self.subTest(text=text):
                self.assertIsNone(fixed_self_counter_keyword_action_template(text))
                compiled = zero_adapt_effect_template(text)
                self.assertIsNotNone(compiled)
                assert compiled is not None
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual("keyword-action-adapt-zero-v1", template_id)
                self.assertIsNone(target_schema)
                self.assertEqual(("adapt", "cr-122-counters"), mechanics)
                self.assertEqual(
                    (
                        {
                            "op": "fixed_self_counter_keyword_action",
                            "action": "adapt",
                            "amount": 0,
                            "source": "$source",
                        },
                    ),
                    effects,
                )

        effect = {
            "op": self.handler.operation,
            "action": "adapt",
            "amount": 0,
            "source": "A-source",
        }
        empty_row = _object_row()
        prep = self.handler.prepare(effect, _context(empty_row))
        self.assertEqual((), prep.preparation_intents)
        self.assertEqual(0, prep.continuation_effect["amount"])

        with_counter = _object_row(counters={"+1/+1": 2})
        prep_blocked = self.handler.prepare(effect, _context(with_counter))
        self.assertEqual((), prep_blocked.preparation_intents)
        self.assertIn("already has", prep_blocked.auto_continue.reason)

        with self.assertRaises(SemanticChoiceError):
            self.handler.prepare({**effect, "amount": -1}, _context(empty_row))

    def test_b14w6_adapt_variable_and_compound_lowerings(self):
        self.assertIsNone(fixed_self_counter_keyword_action_template("Adapt X."))
        symbolic = variable_self_counter_keyword_action_template("Adapt X.")
        self.assertIsNotNone(symbolic)
        assert symbolic is not None
        self.assertEqual("keyword-action-adapt-variable-v1", symbolic[0])
        self.assertEqual("$x", symbolic[1][0]["amount"])
        self.assertEqual("adapt", symbolic[1][0]["action"])

        resolved = variable_self_counter_keyword_action_template("Adapt X.", resolved_x=4)
        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(4, resolved[1][0]["amount"])
        prep = self.handler.prepare(
            {**resolved[1][0], "source": "A-source"},
            _context(_object_row()),
        )
        self.assertEqual((PlaceCountersIntent,), tuple(type(i) for i in prep.preparation_intents))
        self.assertEqual(4, prep.preparation_intents[0].amount)

        resolved_zero = variable_self_counter_keyword_action_template("Adapt X.", resolved_x=0)
        self.assertIsNotNone(resolved_zero)
        assert resolved_zero is not None
        prep_zero = self.handler.prepare(
            {**resolved_zero[1][0], "source": "A-source"},
            _context(_object_row()),
        )
        self.assertEqual((), prep_zero.preparation_intents)

        with self.assertRaises(ValueError):
            variable_self_counter_keyword_action_template("Adapt X.", resolved_x=-1)
        with self.assertRaises(ValueError):
            variable_self_counter_keyword_action_template("Adapt X.", resolved_x=True)

        compound = compound_self_counter_keyword_action_template("Adapt 2, then draw a card.")
        self.assertIsNotNone(compound)
        assert compound is not None
        self.assertEqual("keyword-action-adapt-compound-draw-v1", compound[0])
        self.assertEqual(("adapt", "cr-122-counters", "draw"), compound[3])
        self.assertEqual(2, len(compound[1]))
        self.assertEqual(2, compound[1][0]["amount"])
        self.assertEqual({"op": "draw", "player": "$controller", "amount": 1}, compound[1][1])

        compound_x = compound_self_counter_keyword_action_template(
            "Adapt X, then draw two cards.", resolved_x=3
        )
        self.assertIsNotNone(compound_x)
        assert compound_x is not None
        self.assertEqual(3, compound_x[1][0]["amount"])
        self.assertEqual(2, compound_x[1][1]["amount"])

    def test_b14w6_monstrosity_zero_template_and_handler(self):
        for text in ("Monstrosity 0.", "Monstrosity zero.", "monstrosity 0"):
            with self.subTest(text=text):
                self.assertIsNone(fixed_self_counter_keyword_action_template(text))
                compiled = zero_monstrosity_effect_template(text)
                self.assertIsNotNone(compiled)
                assert compiled is not None
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual("keyword-action-monstrosity-zero-v1", template_id)
                self.assertIsNone(target_schema)
                self.assertEqual(("monstrosity", "cr-122-counters"), mechanics)
                self.assertEqual(0, effects[0]["amount"])

        effect = {
            "op": self.handler.operation,
            "action": "monstrosity",
            "amount": 0,
            "source": "A-source",
        }
        prep = self.handler.prepare(effect, _context(_object_row()))
        self.assertEqual((BecomeMonstrousIntent,), tuple(type(i) for i in prep.preparation_intents))
        self.assertEqual(0, prep.preparation_intents[0].value)

        already = self.handler.prepare(
            {**effect, "amount": 5},
            _context(_object_row(monstrous_value=0)),
        )
        self.assertEqual((), already.preparation_intents)
        self.assertIn("already monstrous", already.auto_continue.reason)

    def test_b14w6_monstrosity_variable_and_compound_lowerings(self):
        self.assertIsNone(fixed_self_counter_keyword_action_template("Monstrosity X."))
        symbolic = variable_self_counter_keyword_action_template("Monstrosity X.")
        self.assertIsNotNone(symbolic)
        assert symbolic is not None
        self.assertEqual("keyword-action-monstrosity-variable-v1", symbolic[0])
        self.assertEqual("$x", symbolic[1][0]["amount"])

        resolved = variable_self_counter_keyword_action_template("Monstrosity X.", resolved_x=3)
        self.assertIsNotNone(resolved)
        assert resolved is not None
        prep = self.handler.prepare(
            {**resolved[1][0], "source": "A-source"},
            _context(_object_row()),
        )
        self.assertEqual(
            (PlaceCountersIntent, BecomeMonstrousIntent),
            tuple(type(i) for i in prep.preparation_intents),
        )
        self.assertEqual(3, prep.preparation_intents[0].amount)
        self.assertEqual(3, prep.preparation_intents[1].value)

        compound = compound_self_counter_keyword_action_template(
            "Monstrosity 3, then draw a card."
        )
        self.assertIsNotNone(compound)
        assert compound is not None
        self.assertEqual("keyword-action-monstrosity-compound-draw-v1", compound[0])
        self.assertEqual(("monstrosity", "cr-122-counters", "draw"), compound[3])
        self.assertEqual(3, compound[1][0]["amount"])
        self.assertEqual({"op": "draw", "player": "$controller", "amount": 1}, compound[1][1])

        compound_x = compound_self_counter_keyword_action_template(
            "Monstrosity X, then draw 2 cards.", resolved_x=0
        )
        self.assertIsNotNone(compound_x)
        assert compound_x is not None
        self.assertEqual(0, compound_x[1][0]["amount"])
        self.assertEqual(2, compound_x[1][1]["amount"])

    def test_b14w6_monstrosity_x_tracks_recorded_value_not_current_counters(self):
        # CR 701.37c: X is the value recorded when the creature became monstrous,
        # including 0, regardless of counters added or removed afterward.
        card_zero = CardInstance(
            object_id="fixture:m0",
            ref="A-m0",
            oracle_id="oracle:m0",
            printed_name="Monstrous Zero",
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=1,
            acquired_control_turn_count=0,
            counters={"+1/+1": 5},
            monstrous_value=0,
        )
        self.assertEqual(0, monstrosity_x(card_zero))
        self.assertEqual(0, current_monstrosity_x(card_zero, card_zero.logical_object_id))
        self.assertEqual(0, permanent_numeric_designations(card_zero)["monstrosity_x"])

        card_three = CardInstance(
            object_id="fixture:m3",
            ref="A-m3",
            oracle_id="oracle:m3",
            printed_name="Monstrous Three",
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=2,
            acquired_control_turn_count=0,
            counters={},  # All counters later removed
            monstrous_value=3,
        )
        self.assertEqual(3, monstrosity_x(card_three))
        self.assertEqual(3, current_monstrosity_x(card_three, card_three.logical_object_id))
        self.assertEqual(3, permanent_numeric_designations(card_three)["monstrosity_x"])

        # Stale incarnation, phased out, and off-battlefield return None
        self.assertIsNone(current_monstrosity_x(card_three, "logical:old"))
        card_three.phased_out = True
        self.assertIsNone(current_monstrosity_x(card_three, card_three.logical_object_id))
        card_three.phased_out = False
        card_three.zone = "graveyard"
        self.assertIsNone(current_monstrosity_x(card_three, card_three.logical_object_id))

        # Malformed monstrous value is rejected at construction and on read
        with self.assertRaises(ValueError):
            CardInstance(
                object_id="fixture:mbad",
                ref="A-mbad",
                oracle_id="oracle:mbad",
                printed_name="Malformed",
                owner="A",
                controller="A",
                zone="battlefield",
                zone_timestamp=3,
                acquired_control_turn_count=0,
                monstrous_value=-1,
            )
        card_bad = CardInstance(
            object_id="fixture:mbad",
            ref="A-mbad",
            oracle_id="oracle:mbad",
            printed_name="Malformed",
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=3,
            acquired_control_turn_count=0,
            monstrous_value=0,
        )
        card_bad.monstrous_value = -1
        with self.assertRaises(PermanentDesignationError):
            monstrosity_x(card_bad)


if __name__ == "__main__":
    unittest.main()
