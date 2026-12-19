"""Integration boundaries for paid and intrinsic stack lifecycles."""

from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch

import test_fixed_zone_cast_lifecycles as zones
import test_nonmana_buyback_costs as rewards
from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FixedCastLifecycleKind,
    fixed_cast_lifecycle_resolution_destination,
)
from quorune.compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_spec
from quorune.record import authoritative_state_hash
from quorune.rules.buyback_exit import prepare_buyback_exit
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.zone_object_state import mark_card_flashed_back


class StackLifecycleTests(unittest.TestCase):
    def fixture(self, case):
        class IsolatedFixture(case):
            pass

        IsolatedFixture.setUpClass()
        self.addCleanup(IsolatedFixture.tearDownClass)
        return IsolatedFixture()

    def test_jump_start_prebuilt_proposal_rechecks_result_before_payment(self):
        fixture = self.fixture(zones.FixedZoneCastLifecycleRuntimeTests)
        session = fixture.session(2472501, players=4)
        engine = session.engine
        source = fixture.add_card(
            session, name="Jump-start Lifecycle Fixture", ref="JUMP", zone="graveyard",
        )
        discard = fixture.add_card(
            session, name="Sol Ring", ref="PRIVATE-DISCARD", register=False,
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        fixture.prepare_main(session)
        request = CastProposalRequest.from_submission("A", {
            "card": source.ref, "from": "graveyard", "cost_option": "jump-start",
            "discard_cards": [discard.ref], "pay": "auto",
        })
        proposal = build_cast_proposal(engine, request)
        before = authoritative_state_hash(engine.state)
        projection = "quorune.rules.cross_zone_characteristics.prospective_cross_zone_spell_type_line"
        with patch(projection, return_value="Creature"), self.assertRaises(CastProposalError) as caught:
            commit_cast(engine, proposal, request.response())
        self.assertEqual("stale_fixed_cast_lifecycle_contract", caught.exception.reason)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(("graveyard", "hand"), (source.zone, discard.zone))
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        commit_cast(engine, proposal, request.response())
        self.assertEqual(("stack", "graveyard"), (source.zone, discard.zone))
        self.assertEqual(1, len(engine.state.stack))

    def test_redundant_rebound_uses_one_receipt_and_one_delayed_trigger(self):
        fixture = self.fixture(zones.FixedZoneCastLifecycleRuntimeTests)
        for count in (0, 1, 2):
            with self.subTest(instances=count):
                session = fixture.session(2472502 + count, players=4)
                engine = session.engine
                source = fixture.add_card(session, name="Rebound Lifecycle Fixture", ref="REBOUND")
                engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
                fixture.prepare_main(session)
                spec = compiled_fixed_cast_lifecycle_spec(engine, source, FixedCastLifecycleKind.REBOUND)
                self.assertIsNotNone(spec)
                another = replace(spec, line_index=spec.line_index + 1, ability_id=f"ab{spec.line_index + 2}")
                lower = "quorune.semantic_runtime.cast_lifecycles.FixedCastLifecycleRegistry.lower"
                with patch(lower, return_value=(spec, spec)):
                    self.assertIsNone(compiled_fixed_cast_lifecycle_spec(
                        engine, source, FixedCastLifecycleKind.REBOUND,
                    ))
                with patch(lower, return_value=(spec, another)[:count]):
                    engine.permissions.invalidate_current()
                    engine._cast("A", {"card": source.ref, "cost_option": "normal", "pay": "auto"})
                    receipt = engine.state.stack[-1].context.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
                    self.assertEqual(spec.to_dict() if count else None, receipt)
                    engine.state.priority_player = None
                    engine._prepare_stack_resolution()
                self.assertEqual("exile" if count else "graveyard", source.zone)
                self.assertEqual(int(count > 0), len(engine.state.delayed_triggers))

    def test_competing_exit_preserves_paid_receipt_across_repeated_preparation(self):
        fixture = self.fixture(rewards.NonmanaBuybackCostTests)
        session = fixture.session(2472505)
        source = fixture.add(session.engine, "Reaping the Rewards", zone="hand")
        land = fixture.add(session.engine, "Forest")
        fixture.prepare(session, mana={"W": 1})
        fixture.checkpoint(session)
        fixture.cast(session, "A", source, {"W": 1}, buyback=True, sacrifice_cards=[land.ref])
        card = session.state.cards[source.object_id]
        mark_card_flashed_back(card)
        fixture.checkpoint(session)
        item = deepcopy(session.state.stack[-1])
        item.context["currently_resolving"] = True
        frozen = deepcopy(item.context)
        before = authoritative_state_hash(session.state)
        for _ in range(2):
            move = prepare_buyback_exit(
                session.engine, item=item, card=card, destination=item.default_destination,
                selections=(), error_type=ValueError,
            )
            self.assertIsNotNone(move)
            self.assertEqual(frozen, item.context)
            self.assertEqual(("graveyard", "exile"), (move.requested_destination, move.destination))
            self.assertEqual("graveyard", fixed_cast_lifecycle_resolution_destination(
                item, move.requested_destination, replacement_prepared=True,
            ))
            self.assertEqual("hand", fixed_cast_lifecycle_resolution_destination(item, "graveyard"))
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertIsNone(fixture.resolve(session))
        self.assertEqual("exile", session.state.cards[source.object_id].zone)
        fixture.replay(session, load=True)

    def test_refused_permanent_copy_exits_as_spell_copy_once(self):
        import test_copy_objects as copies

        fixture = self.fixture(copies.CopyObjectLifecycleTests)
        for refused in (True, False):
            with self.subTest(refused=refused):
                engine = fixture.make_session(2472506).engine
                original = fixture.put_spell_on_stack(engine, "A", "Sol Ring", ref="COPY-SOURCE")
                copied = fixture.copy_spell(engine, original)
                card = engine.state.cards[copied.card_object_id]
                move = engine.move_card
                attempts = []

                def observe(object_id, destination, **kwargs):
                    if object_id == card.object_id:
                        attempts.append((destination, card.object_kind))
                        if destination == "battlefield" and refused:
                            return None
                    return move(object_id, destination, **kwargs)

                with patch.object(engine, "move_card", side_effect=observe):
                    engine._begin_resolve_item(copied, [], "battlefield")
                expected = [("battlefield", "token")]
                if refused:
                    expected.append(("graveyard", "spell_copy"))
                self.assertEqual(expected, attempts)
                self.assertNotIn(copied, engine.state.stack)
                self.assertIn(original, engine.state.stack)
                self.assertNotEqual("stack", card.zone)
                if not refused:
                    self.assertEqual("battlefield", card.zone)
                    self.assertTrue(card.is_token)

    def test_escape_receipt_and_counter_amount_share_method_on_reload(self):
        import test_escaped_entry_counters as escape
        from quorune.rules.entry_cast_information import capture_stack_cast_receipt

        fixture = self.fixture(escape.EscapedEntryCounterRuntimeTests)
        session = fixture.session(2472507)
        source = fixture.add(session.engine, "Voracious Typhon", zone="graveyard")
        fodder = [
            fixture.add(session.engine, "Generic Bound Plains", zone="graveyard", ref=f"FUEL-{i}")
            for i in range(4)
        ]
        fixture.prepare(session, mana={"C": 5, "G": 2})
        fixture.checkpoint(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row.get("card") == source.ref)
        result = session.act("pilot:A", {
            "action_id": action["id"], "cost_option": "escape",
            "exile_cards": [card.ref for card in fodder], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        amount = escape.DynamicEntryCounterAmountSpec(
            escape.DynamicEntryCounterValueSource.ESCAPED,
            escape.DynamicEntryCounterCalculation.FIXED_IF_AT_LEAST,
            coefficient=3, minimum=1,
        )
        session = fixture.replay(session, load=True)
        engine = session.engine
        card = engine.state.cards[source.object_id]
        item = engine.state.stack[-1]
        before = authoritative_state_hash(engine.state)

        def read():
            receipt = capture_stack_cast_receipt(engine, card, include_escape=True)
            counters = escape.dynamic_entry_counter_amount(
                engine, card=card, destination_controller="B", amount_spec=amount,
            )
            return receipt, counters

        receipt, counters = read()
        self.assertTrue(receipt.escaped)
        self.assertEqual(card.logical_object_id, receipt.stack_logical_object_id)
        self.assertEqual(3, counters)
        from quorune.cast_lifecycles import FIXED_CAST_LIFECYCLE_STACK_ANNOTATION
        with patch.dict(item.context):
            del item.context[FIXED_CAST_LIFECYCLE_CONTEXT_FIELD]
            with self.assertRaisesRegex(ValueError, "original cast designation"):
                read()
            with patch.dict(card.annotations):
                card.annotations.pop(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION, None)
                other, counters = read()
                self.assertFalse(other.escaped)
                self.assertEqual(0, counters)
        with patch.dict(item.context, {"cast_origin": "hand"}):
            with self.assertRaises(ValueError):
                read()
            self.assertEqual(0, escape.dynamic_entry_counter_amount(
                engine, card=card, destination_controller="A", amount_spec=amount,
            ))
        with patch.dict(item.context, {FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: {"kind": "escape"}}):
            with self.assertRaises(ValueError):
                read()
            with self.assertRaises(ValueError):
                escape.dynamic_entry_counter_amount(
                    engine, card=card, destination_controller="A", amount_spec=amount,
                )
        with patch.object(item, "kind", "spell_copy"), patch.object(item, "mana_spent_counts", None):
            self.assertEqual((None, 0), read())
        self.assertEqual(before, authoritative_state_hash(engine.state))
        fixture.resolve(session)
        self.assertEqual({"+1/+1": 3}, session.state.cards[source.object_id].counters)
