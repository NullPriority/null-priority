"""November CR 609.3 and 110.3 through the existing fixture stack and layer owners."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
import tempfile
import unittest
from unittest.mock import patch

from common import assert_fixture_replays, load_fixture_decks
import test_fixed_counter_removal_effects as fixed
import test_rule_generated_counter_removals as exact
from quorune.carddb_characteristics import base_card_characteristics
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
    expire_end_of_turn_continuous_effects,
)
from quorune.continuous_effects import ContinuousOperation, Layer
from quorune.counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    CounterRemovalPlan,
    commit_counter_removal_effect,
    commit_counter_removals,
    plan_counter_removal_effect,
    plan_counter_removals,
)
from quorune.model import GameState, StackItem
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.activation.counter_costs import (
    SourceCounterActivationCostError,
    plan_source_counter_removal_payment,
)
from quorune.rules.activation_counter_cost import (
    ANNOUNCED_NAMED_COUNTER_COST_VERSION,
    SourceCounterRemovalCost,
)
from quorune.rules.first_main_charge_removal_mana import FOLLOWUP
from quorune.rules.upkeep_power_counter_balance import REMOVAL_FOLLOWUP
from quorune.semantic_runtime.context import SemanticSourceContext
from quorune.semantics import SemanticProgram


class RemovalBoundaryTests(unittest.TestCase):
    host = staticmethod(exact.CounterRemovalTransactionTests.host)

    def test_same_request_has_partial_effect_and_exact_cost_semantics(self):
        # Independently enumerated. The tuple is stock, removed, residue, payable.
        for stock, removed, residue, payable in (
            (0, 0, 0, False), (1, 1, 0, False), (2, 2, 0, False),
            (3, 3, 0, True), (4, 3, 1, True),
        ):
            with self.subTest(stock=stock):
                charges = {"charge": stock} if stock else {}
                host, (first, target) = self.host({"luck": 1}, charges)
                request = CounterRemoval(target.object_id, "Charge", 3)
                batch = (CounterRemoval(first.object_id, "luck", 1), request)
                effect = plan_counter_removal_effect(host, request)
                self.assertEqual(effect, plan_counter_removal_effect(host, request))
                if payable:
                    cost = plan_counter_removals(host, batch)
                    self.assertEqual(effect.counter_plan.transitions[0],
                                     cost.counter_plan.transitions[1])
                else:
                    with self.assertRaisesRegex(CounterRemovalError, "enough counters"):
                        plan_counter_removals(host, batch)
                    with self.assertRaises(CounterRemovalError):
                        CounterRemovalPlan((request,), effect.counter_plan)
                self.assertEqual({"luck": 1}, first.counters)
                self.assertEqual(charges, target.counters)
                result = commit_counter_removal_effect(host, effect)
                self.assertEqual((3, removed, stock, residue), (
                    result.requested, result.removed, result.before, result.after,
                ))
                self.assertEqual({"charge": residue} if residue else {}, target.counters)
                if payable:
                    # Paying from an already consumed snapshot cannot take the first cost.
                    with self.assertRaises(CounterRemovalError):
                        commit_counter_removals(host, cost)
                    self.assertEqual({"luck": 1}, first.counters)

    def test_impossible_or_malformed_witness_rejected_before_commit(self):
        host, (card,) = self.host({"charge": 2})
        request = CounterRemoval(card.object_id, "charge", 3,
                                 expected_logical_object_id=card.logical_object_id)
        effect = plan_counter_removal_effect(host, request)
        transition, = effect.counter_plan.transitions
        for edits in (
            {"applied_delta": -1, "after": 1},  # consistent arithmetic, not maximal
            {"applied_delta": 0, "after": 2},
            {"applied_delta": -3, "after": -1},
            {"after": False}, {"before": 2.0}, {"requested_delta": -3.0},
            {"applied_delta": -2.0}, {"counter_name": "luck"},
            {"subject_id": "other"}, {"expected_zone": "exile"},
            {"expected_logical_object_id": None},
        ):
            with self.subTest(edits=edits):
                invalid = replace(effect.counter_plan, transitions=(replace(transition, **edits),))
                with self.assertRaises(CounterRemovalError):
                    replace(effect, counter_plan=invalid)
                self.assertEqual({"charge": 2}, card.counters)
        card.zone_change_counter += 1
        with self.assertRaises(CounterRemovalError):
            commit_counter_removal_effect(host, effect)
        self.assertEqual({"charge": 2}, card.counters)
        fresh = replace(request, expected_logical_object_id=card.logical_object_id)
        self.assertEqual(2, commit_counter_removal_effect(
            host, plan_counter_removal_effect(host, fresh)
        ).removed)

    def test_announced_native_and_fixed_activation_prices_require_full_stock(self):
        # Native announced X and fixed named prices must agree on the
        # boundary. Neither may fall back to partial effect semantics.
        fixed_price = SourceCounterRemovalCost("charge", 3)
        announced = SourceCounterRemovalCost(
            "charge", 0, schema_version=ANNOUNCED_NAMED_COUNTER_COST_VERSION,
        )
        for stock, payable, residual in ((0, False, 0), (2, False, 2),
                                         (3, True, 0), (4, True, 1)):
            with self.subTest(stock=stock):
                initial = {"charge": stock} if stock else {}
                host, (source,) = self.host(initial)
                if payable:
                    cost = plan_source_counter_removal_payment(host, source, fixed_price)
                    variable = plan_source_counter_removal_payment(
                        host, source, announced, response={"x": 3},
                    )
                    self.assertEqual(cost, variable)
                    self.assertEqual(initial, source.counters)
                    self.assertEqual(source.logical_object_id,
                                     cost.removals[0].expected_logical_object_id)
                    commit_counter_removals(host, variable)
                else:
                    with self.assertRaises(SourceCounterActivationCostError):
                        plan_source_counter_removal_payment(host, source, fixed_price)
                    with self.assertRaises(SourceCounterActivationCostError):
                        plan_source_counter_removal_payment(
                            host, source, announced, response={"x": 3},
                        )
                self.assertEqual({"charge": residual} if residual else {}, source.counters)
                with self.assertRaises(SourceCounterActivationCostError):
                    plan_source_counter_removal_payment(
                        host, source, announced, response={"x": True},
                    )
                self.assertIsNone(plan_source_counter_removal_payment(
                    host, source, announced, response={"x": 0},
                ))
                self.assertEqual({"charge": residual} if residual else {}, source.counters)

    def test_typed_batch_cannot_split_one_cost_into_duplicate_requests(self):
        host, (first, second) = self.host({"luck": 2}, {"charge": 1})
        spend = CounterRemoval(first.object_id, "luck", 1)
        other = CounterRemoval(second.object_id, "charge", 1)
        plan = plan_counter_removals(host, (other, spend))
        initial, last = plan.counter_plan.transitions
        self.assertEqual((spend, other), plan.removals)
        # Both writes would validate against the generic shadow ledger.
        # The removal owner requires one exact price per permanent and kind.
        repeated = replace(initial, before=1, after=0)
        for requests, transitions in (
            ((spend, spend), (initial, repeated)),
            ((other, spend), (last, initial)),
            ([spend, other], (initial, last)),
            ((spend, other), [initial, last]),
        ):
            with self.subTest(requests=requests, transitions=transitions):
                forged = replace(plan.counter_plan, transitions=transitions)
                with self.assertRaises(CounterRemovalError):
                    CounterRemovalPlan(requests, forged)
        self.assertEqual({"luck": 2}, first.counters)
        self.assertEqual({"charge": 1}, second.counters)
        commit_counter_removals(host, plan)
        self.assertEqual({"luck": 1}, first.counters)
        self.assertEqual({}, second.counters)

    def test_new_stock_invalidates_an_empty_effect_until_replanned(self):
        host, (card,) = self.host({})
        request = CounterRemoval(card.object_id, "charge", 3)
        empty = plan_counter_removal_effect(host, request)
        mutable = replace(empty.counter_plan, transitions=list(empty.counter_plan.transitions))
        with self.assertRaises(CounterRemovalError):
            replace(empty, counter_plan=mutable)
        card.counters["charge"] = 2
        with self.assertRaises(CounterRemovalError):
            commit_counter_removal_effect(host, empty)
        self.assertEqual({"charge": 2}, card.counters)
        fresh = plan_counter_removal_effect(host, request)
        self.assertEqual(2, commit_counter_removal_effect(host, fresh).removed)
        self.assertEqual({}, card.counters)

    def test_exact_plan_cannot_drop_the_incarnation_guard(self):
        host, (card,) = self.host({"charge": 3})
        request = CounterRemoval(card.object_id, "charge", 3,
                                 expected_logical_object_id=card.logical_object_id)
        plan = plan_counter_removals(host, (request,))
        transition, = plan.counter_plan.transitions
        for edits in ({"expected_logical_object_id": None}, {"expected_zone": None},
                      {"after": False}, {"applied_delta": -3.0}):
            with self.subTest(edits=edits):
                forged = replace(plan.counter_plan, transitions=(replace(transition, **edits),))
                with self.assertRaises(CounterRemovalError):
                    replace(plan, counter_plan=forged)
        self.assertEqual({"charge": 3}, card.counters)
        commit_counter_removals(host, plan)
        self.assertEqual({}, card.counters)


class ResolutionBoundaryTests(unittest.TestCase):
    session = fixed.FixedCounterRemovalRuntimeTests.session
    add = fixed.FixedCounterRemovalRuntimeTests.add_permanent
    effect = staticmethod(fixed.FixedCounterRemovalRuntimeTests.effect)

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.db = fixed.focused_card_database(temporary.name)
        cls.addClassCleanup(cls.db.close)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    def prepare(self, controller, stock):
        session = self.session(6093000 + stock, players=4)
        engine = session.engine
        first = self.add(engine, seat="B", name="Island", ref="short-removal")
        second = self.add(engine, seat="C", name="Island", ref="independent-removal")
        if stock:
            first.counters["charge"] = stock
        second.counters["charge"] = 4
        program = SemanticProgram(
            key="fixture:partial-then-independent",
            label="Partial removal followed by independent removal",
            effects=[self.effect(first.ref, amount=3), self.effect(second.ref, amount=1)],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        engine.state.stack.append(StackItem(
            stack_id="partial-then-independent", ref="S-partial-then-independent",
            kind="triggered_ability", controller=controller, label=program.label,
            semantic_key=program.key, visibility=list(engine.seats),
        ))
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        return session, first.object_id, second.object_id

    def test_short_and_empty_continue_with_independent_action_and_replay(self):
        for controller, stock in (("A", 2), ("B", 0), ("C", 2), ("D", 0)):
            with self.subTest(controller=controller, stock=stock):
                session, first, second = self.prepare(controller, stock)
                sequence = session.state.event_sequence
                for seat in session.engine.seats:
                    receipt = session.act("pilot:" + seat, {"action_id": "pass"})
                    self.assertTrue(receipt.ok, receipt.summary)
                self.assertFalse(session.state.stack)
                self.assertEqual({}, session.state.cards[first].counters)
                self.assertEqual({"charge": 3}, session.state.cards[second].counters)
                changes = [
                    event for event in session.state.events
                    if event.event_id > sequence and event.code == "permanent.counter"
                ]
                self.assertEqual([
                    ("short-removal", -3, -stock, stock, 0, [first] if stock else []),
                    ("independent-removal", -1, -1, 4, 3, [second]),
                ], [
                    (row.details["object"], row.details["requested_delta"],
                     row.details["delta"], row.details["before"], row.details["after"],
                     list(row.changed_objects))
                    for row in changes
                ])
                for seat in session.engine.seats:
                    view = json.dumps(session.packet("pilot:" + seat, full=True)["state"])
                    self.assertIn("independent-removal", view)
                    for other in session.engine.seats:
                        if seat != other:
                            for oid in session.state.players[other].zones["hand"]:
                                self.assertNotIn(json.dumps(session.state.cards[oid].ref), view)
                assert_fixture_replays(self, session, self.db, "partial-then-independent")

    def test_linked_quantities_follow_commit_and_empty_emits_no_reward(self):
        session = self.session(6093010, players=4)
        source = self.add(session.engine, seat="A", name="Arcum Dagsson", ref="linked-removal")
        context = replace(
            fixed.FixedCounterRemovalRuntimeTests.context(),
            source=SemanticSourceContext(
                "S-linked", source.object_id, source.logical_object_id, source.ref,
            ),
        )
        for name, flag, operation, field in (
            ("charge", FOLLOWUP, "choose_mana", "amount"),
            ("+1/+1", REMOVAL_FOLLOWUP, "life", "delta"),
        ):
            with self.subTest(counter=name):
                # Exercise the typed handler after binding, with a shortage
                # at execution. The fixture grants no new compiler authority.
                effect = {
                    **self.effect(source.ref, amount=3), "source": source.ref,
                    "counter": name, flag: 1,
                }
                source.counters[name] = 2
                plan = fixed.FixedCounterRemovalHandler().lower(effect, context)
                reward = fixed.execute_intent_plan(session.engine, plan)
                instruction, = reward.effects
                self.assertEqual(operation, instruction["op"])
                self.assertEqual(2, instruction[field])
                self.assertNotIn(name, source.counters)
                self.assertEqual((), fixed.execute_intent_plan(session.engine, plan).effects)

    def test_zero_removal_never_discovers_a_trigger_source(self):
        session, first, _ = self.prepare("D", 0)
        engine = session.engine
        request = CounterRemoval(first, "charge", 3)
        plan = plan_counter_removal_effect(engine, request)
        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_semantic_event_sources",
                          side_effect=AssertionError("no removal occurred")):
            result = commit_counter_removal_effect(engine, plan)
        self.assertEqual(0, result.removed)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_dispatch_failure_rolls_back_and_same_plan_can_retry(self):
        session, first, _ = self.prepare("C", 2)
        engine = session.engine
        request = CounterRemoval(first, "charge", 3)
        plan = plan_counter_removal_effect(engine, request)
        original = authoritative_state_hash(engine.state)
        baseline = engine.state.transaction_snapshot()
        attempted = []

        def interrupt(host, events):
            attempted.append(dict(host.state.cards[first].counters))
            raise RuntimeError("injected dispatch failure")

        with patch("quorune.counter_removal_events.dispatch_counter_removal_events",
                   side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, "injected dispatch failure"):
                with engine.transaction():
                    commit_counter_removal_effect(engine, plan)
        self.assertEqual([{}], attempted)
        self.assertEqual(original, authoritative_state_hash(engine.state))
        with engine.transaction():
            retried = commit_counter_removal_effect(engine, plan)
        self.assertEqual(2, retried.removed)
        self.assertEqual({}, engine.state.cards[first].counters)
        # Independent expected state differs only in the exhausted counter.
        baseline.cards[first].counters.pop("charge")
        self.assertEqual(authoritative_state_hash(baseline), authoritative_state_hash(engine.state))

    def test_printed_nontoken_values_survive_layer_expiry_and_reload(self):
        session = self.session(1103001, players=4)
        engine = session.engine
        permanent = self.add(engine, seat="B", name="Arcum Dagsson", ref="printed-two")
        other = self.add(engine, seat="C", name="Arcum Dagsson", ref="other-two")
        record = self.db.lookup("Arcum Dagsson")
        original = deepcopy(record)
        self.assertFalse(permanent.is_token)
        self.assertEqual(("2", "2"), (record.power, record.toughness))

        def check(expected):
            current = engine.state.cards[permanent.object_id]
            base = base_card_characteristics(current, record)
            self.assertEqual(("2", "2"), (base["power"], base["toughness"]))
            copy_base = engine._copyable_characteristics(current)
            self.assertEqual(("2", "2"), (copy_base["power"], copy_base["toughness"]))
            data = engine._effective_card_data(current)
            self.assertEqual((expected, expected), (data["power"], data["toughness"]))
            unmodified = engine._effective_card_data(engine.state.cards[other.object_id])
            self.assertEqual(("2", "2"), (unmodified["power"], unmodified["toughness"]))
            self.assertEqual(original, record)
            self.assertEqual(original, self.db.lookup("Arcum Dagsson"))

        check("2")
        boost = create_resolution_continuous_effect(
            engine, source=ResolutionEffectSource("S-printed-two"), targets=(permanent,),
            layer=Layer.POWER_TOUGHNESS, sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (1, 1)),),
        )
        self.assertIsNotNone(boost)
        check("3")
        checkpoint = engine.state.to_dict()
        self.assertEqual(1, expire_end_of_turn_continuous_effects(engine.state))
        check("2")
        expired = authoritative_state_hash(engine.state)
        engine.state = GameState.from_dict(checkpoint)
        check("3")
        self.assertEqual(1, expire_end_of_turn_continuous_effects(engine.state))
        check("2")
        self.assertEqual(expired, authoritative_state_hash(engine.state))
        self.assertEqual(0, expire_end_of_turn_continuous_effects(engine.state))

    def test_temporary_modifier_cannot_follow_a_returned_printing(self):
        engine = self.session(1103002, players=4).engine
        card = self.add(engine, seat="D", name="Arcum Dagsson", ref="returning-two")
        previous = card.logical_object_id
        record = deepcopy(self.db.lookup(card.printed_name))
        engine.apply_effect({
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": ObjectQuerySpec(
                zones=("battlefield",), controller="D", types_all=("creature",),
            ).to_dict(),
            "power": 1, "toughness": 1,
        }, actor="D")

        def stats():
            data = engine._effective_card_data(engine.state.cards[card.object_id])
            return data["power"], data["toughness"]

        self.assertEqual(("3", "3"), stats())
        engine.move_card(card.object_id, "graveyard", reason="change incarnation")
        engine.move_card(card.object_id, "battlefield", controller="D", reason="return")
        self.assertNotEqual(previous, engine.state.cards[card.object_id].logical_object_id)
        self.assertEqual(("2", "2"), stats())
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(("2", "2"), stats())
        self.assertEqual(record, self.db.lookup(card.printed_name))
