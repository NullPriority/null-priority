"""Focused compiler, validation, and runtime tests for P1-1 combat/ETB triggers.

Covers:
- Kinscaer Sentry (#27): attacking-creature-count bounded private hand entry (tapped & attacking).
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.attacking_card_entry_templates import fixed_attacking_card_entry_template
from quorune.hand_entry_queries import (
    ATTACKING_CREATURE_COUNT_HAND_KIND,
    attacking_creature_count_hand_query,
    bind_attacking_creature_count_hand_query,
    decode_hand_entry_queries,
    hand_entry_matches,
    hand_entry_query_capabilities,
)
from quorune.object_query import ObjectQueryResult
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
)
from quorune.semantic_choices.object_selection import PutTypedCardFromHandHandler


def _row(
    object_id: str,
    ref: str,
    *,
    owner: str = "A",
    controller: str = "A",
    zone: str = "battlefield",
    types: tuple[str, ...] = ("creature",),
    colors: tuple[str, ...] = (),
    mana_value: int = 0,
    attacking: bool = False,
    phased_out: bool = False,
    token: bool = False,
    name: str = "Fixture",
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=object_id,
        logical_object_id=f"{object_id}@0",
        ref=ref,
        printed_name=name,
        owner=owner,
        controller=controller,
        zone=zone,
        types=types,
        colors=colors,
        mana_value=mana_value,
        attacking=attacking,
        phased_out=phased_out,
        token=token,
    )


class _StubQuery:
    def __init__(
        self,
        *,
        battlefield: tuple[ObjectQueryResult, ...] = (),
        hand: tuple[ObjectQueryResult, ...] = (),
        library: tuple[ObjectQueryResult, ...] = (),
        active_seats: tuple[str, ...] = ("A", "B", "C", "D"),
    ) -> None:
        self._battlefield = battlefield
        self._hand = hand
        self._library = library
        self.active_seats = active_seats

    def objects(self, *, zones, controller=None, owner=None):
        pool: list[ObjectQueryResult] = []
        if "battlefield" in zones:
            pool.extend(self._battlefield)
        if "hand" in zones:
            pool.extend(self._hand)
        if "library" in zones:
            pool.extend(self._library)
        result = []
        for row in pool:
            if controller is not None and row.controller != controller:
                continue
            if owner is not None and row.owner != owner:
                continue
            result.append(row)
        return tuple(result)

    def object(self, ref: str, *, zones) -> ObjectQueryResult | None:
        for row in self.objects(zones=zones):
            if row.ref == ref:
                return row
        return None


def _pinned_db() -> CardDatabase | None:
    db_path = os.environ.get("QUORUNE_PINNED_CARD_DB") or os.environ.get("MTG_CARD_DB")
    if not db_path or not Path(db_path).exists():
        return None
    return CardDatabase(Path(db_path))


def _choice_context(actor: str, stack_ref: str, query: _StubQuery) -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=actor,
        stack_controller=actor,
        stack_ref=stack_ref,
        stack_label="Kinscaer Sentry trigger",
        source_ref="BF_SENTRY",
        card_ref="BF_SENTRY",
        semantic_program_id="kinscaer-sentry-trigger",
        semantic_program_version=1,
        query=query,
    )


class KinscaerSentryTests(unittest.TestCase):
    TRIGGER_BODY = (
        "You may put a creature card with mana value X or less from your hand "
        "onto the battlefield tapped and attacking, where X is the number of "
        "attacking creatures you control."
    )

    def test_pinned_catalog_compiles_exact(self):
        db = _pinned_db()
        if db is None:
            self.skipTest("MTG_CARD_DB / QUORUNE_PINNED_CARD_DB not configured")
        registry = load_default_capability_registry()
        card = db.lookup("Kinscaer Sentry")
        ir = compile_oracle_card(
            card, capability_registry=registry, capability_profile="commander_review"
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        trigger = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
        self.assertTrue(trigger.exact)
        self.assertIn("combat.entry.selected_card_attacking", trigger.capability_dependencies)
        self.assertIn("state_query.permanent.mana_value_filter", trigger.capability_dependencies)
        self.assertIn("zone.move.fixed_private_hand_choice", trigger.capability_dependencies)

    def test_query_schema_rejects_tampering(self):
        valid = attacking_creature_count_hand_query()
        self.assertEqual(ATTACKING_CREATURE_COUNT_HAND_KIND, valid["kind"])
        decode_hand_entry_queries(valid, resolved=False)
        with self.assertRaises(ValueError):
            decode_hand_entry_queries(valid, resolved=True)
        for bad in (
            {**valid, "limit": -1},
            {**valid, "limit": "2"},
            {**valid, "limit": True},
            {**valid, "extra": 1},
            {**valid, "schema_version": 2},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                decode_hand_entry_queries(bad, resolved=True)
        with self.assertRaises(ValueError):
            bind_attacking_creature_count_hand_query({**valid, "limit": 2}, _StubQuery(), "A")
        caps = hand_entry_query_capabilities(valid)
        self.assertIn("state_query.permanent.mana_value_filter", caps)

    def test_bind_counts_only_controlled_attacking_creatures(self):
        query = _StubQuery(
            battlefield=(
                _row("bf:1", "BF_1", controller="A", types=("creature",), attacking=True),
                _row("bf:2", "BF_2", controller="A", types=("creature",), attacking=True, token=True),
                _row("bf:3", "BF_3", controller="A", types=("creature",), attacking=False),
                _row("bf:4", "BF_4", controller="B", types=("creature",), attacking=True),
                _row("bf:5", "BF_5", controller="A", types=("artifact",), attacking=True),
            )
        )
        bound = bind_attacking_creature_count_hand_query(
            attacking_creature_count_hand_query(), query, "A"
        )
        self.assertEqual(2, bound["limit"])
        predicates = decode_hand_entry_queries(bound, resolved=True)
        mv2 = _row("h:1", "H_1", zone="hand", types=("creature",), mana_value=2)
        mv3 = _row("h:2", "H_2", zone="hand", types=("creature",), mana_value=3)
        inst = _row("h:3", "H_3", zone="hand", types=("instant",), mana_value=1)
        self.assertTrue(hand_entry_matches(mv2, predicates, descriptor=bound))
        self.assertFalse(hand_entry_matches(mv3, predicates, descriptor=bound))
        self.assertFalse(hand_entry_matches(inst, predicates, descriptor=bound))

    def test_handler_prepare_and_complete_attacking_entry(self):
        compiled = fixed_attacking_card_entry_template(self.TRIGGER_BODY)
        self.assertIsNotNone(compiled)
        _, effects, target_schema, mechanics = compiled
        self.assertIsNone(target_schema)
        self.assertIn("fixed-private-hand-entry", mechanics)
        self.assertIn("fixed-public-zone-move", mechanics)
        effect = {**effects[0], "player": "A"}

        mv1 = _row("h:1", "H_1", zone="hand", types=("creature",), mana_value=1)
        mv2 = _row("h:2", "H_2", zone="hand", types=("creature",), mana_value=2)
        mv3 = _row("h:3", "H_3", zone="hand", types=("creature",), mana_value=3)
        query = _StubQuery(
            battlefield=(
                _row("bf:1", "BF_1", controller="A", attacking=True),
                _row("bf:2", "BF_2", controller="A", attacking=True),
            ),
            hand=(mv1, mv2, mv3),
        )
        handler = PutTypedCardFromHandHandler()
        prep = handler.prepare(effect, _choice_context("A", "S_1", query))
        self.assertIsNotNone(prep.request)
        self.assertEqual(("H_1", "H_2"), tuple(prep.continuation_effect["_legal_refs"]))
        self.assertEqual(2, prep.continuation_effect["_choice_query"]["limit"])

        continuation = SemanticChoiceContinuation(
            handler_id=handler.handler_id,
            handler_version=handler.schema_version,
            effect=prep.continuation_effect,
            remaining=(),
            destination="battlefield",
            semantic_frame=SimpleNamespace(controller="A"),
            stack_ref="S_1",
            note="Kinscaer Sentry",
        )
        # Choosing a legal card emits a tapped-and-attacking move choice.
        done = handler.complete(continuation, {"card": "H_2"}, query)
        self.assertEqual(1, len(done.prepend_effects))
        choice = done.prepend_effects[0]
        self.assertEqual("choose_option", choice["op"])
        move = choice["attacking_card_entry"]
        self.assertEqual("H_2", move["card"])
        self.assertTrue(move["tapped"])
        self.assertEqual(2, move["hand_entry_query"]["limit"])

        # Declining produces no move.
        declined = handler.complete(continuation, {"card": ""}, query)
        self.assertEqual((), declined.prepend_effects)

        # Illegal (MV > X) card is rejected fail-closed.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"card": "H_3"}, query)

        # Dynamic reduction: if an attacker dies before preparation, MV-2 is no longer legal.
        shrunk_query = _StubQuery(
            battlefield=(_row("bf:1", "BF_1", controller="A", attacking=True),),
            hand=(mv1, mv2, mv3),
        )
        shrunk_prep = handler.prepare(effect, _choice_context("A", "S_2", shrunk_query))
        self.assertEqual(("H_1",), tuple(shrunk_prep.continuation_effect["_legal_refs"]))

    def test_zero_attackers_allows_only_mv_zero_and_non_attacking_excluded(self):
        compiled = fixed_attacking_card_entry_template(self.TRIGGER_BODY)
        effect = {**compiled[1][0], "player": "A"}
        mv0 = _row("h:0", "H_0", zone="hand", types=("creature",), mana_value=0)
        mv1 = _row("h:1", "H_1", zone="hand", types=("creature",), mana_value=1)
        query = _StubQuery(
            battlefield=(_row("bf:1", "BF_1", controller="A", attacking=False),),
            hand=(mv0, mv1),
        )
        handler = PutTypedCardFromHandHandler()
        prep = handler.prepare(effect, _choice_context("A", "S_3", query))
        self.assertEqual(("H_0",), tuple(prep.continuation_effect["_legal_refs"]))
        self.assertEqual(0, prep.continuation_effect["_choice_query"]["limit"])


if __name__ == "__main__":
    unittest.main()
