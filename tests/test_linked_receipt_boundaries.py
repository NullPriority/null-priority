"""CR 607.2a/q and 607.3. Observe both consumers of actual exile receipts."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.beheld_exile_state import PaidBeheldExile, commit_beheld_exile_entry
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    commit_linked_graveyard_entry,
    current_linked_ability_exile,
    exile_graveyard_card_for_linked_ability,
    exile_permanent_for_linked_activation,
    public_linked_exile_refs,
    record_linked_ability_exile,
    return_linked_ability_exile,
)
from quorune.linked_exile_return_model import ExiledObjectIdentity, LINKED_ABILITY_BINDING_PREFIX
from quorune.model import CardInstance
from quorune.replacement.model import AffectedObject, EntryReplacementScope, ReplaceableEvent
from quorune.rules.graveyard_entry_copy import GraveyardCopyCard
from quorune.rules.linked_exile_copy import LINKED_EXILE_COPY_PAIR
from quorune.rules.linked_graveyard_entry import (
    LINKED_GRAVEYARD_CHOICES_FIELD,
    LINKED_GRAVEYARD_RESULTS_FIELD,
    LINKED_VEHICLE_IMPRINT_PAIR,
    LinkedGraveyardEntryOperation,
    LinkedGraveyardEntrySelection,
    PreparedLinkedGraveyardEntry,
    apply_linked_graveyard_entry_selection,
    has_linked_graveyard_entry_source,
    linked_graveyard_entry_actual_exiles,
    linked_graveyard_entry_choices,
    linked_graveyard_entry_counters,
    materialize_linked_graveyard_entry,
    unprepared_linked_graveyard_entry_choices,
    validate_linked_graveyard_resume,
)
from quorune.semantic_runtime.zone_replacement_model import PreparedZoneChange, ZoneReplacementError


class LinkedReceiptTests(TestCase):
    def setUp(self):
        self.source = CardInstance("source", "S1", "source-model", "Source", "A", "A", "battlefield")
        self.first = CardInstance("first", "F1", "first-model", "First", "B", "B", "exile")
        self.second = CardInstance("second", "F2", "second-model", "Second", "C", "C", "exile")
        self.cards = {c.object_id: c for c in (self.second, self.first, self.source)}
        self.host = SimpleNamespace(state=SimpleNamespace(cards=self.cards))
        self.origin = ContinuousObjectIdentity(self.source.object_id, self.source.logical_object_id)

    @staticmethod
    def identity(card):
        return ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)

    def selected(self, pair="native"):
        return current_linked_ability_exile(self.host, source=self.origin, ability_pair=pair)

    def record(self, *cards):
        return record_linked_ability_exile(
            self.host, source=self.origin, ability_pair="native",
            objects=tuple(self.identity(c) for c in cards),
        )

    def test_repeated_retained_member_rejects_whole_batch_without_mutation(self):
        original = self.identity(self.first)
        self.assertEqual((original,), self.record(self.first))
        before = deepcopy(self.first.annotations)
        self.assertEqual((), self.record(self.first))
        for batch in ((self.first, self.first), (self.first, self.second, self.first),
                      (self.second, self.first, self.second)):
            with self.subTest(batch=[c.ref for c in batch]):
                with self.assertRaisesRegex(GameRuleError, "cannot repeat"):
                    self.record(*batch)
                self.assertEqual(before, self.first.annotations)
                self.assertEqual({}, self.second.annotations)
                self.assertEqual((original,), self.selected())
        self.assertEqual((self.identity(self.second),), self.record(self.first, self.second))

    def test_same_pair_returns_every_current_member_without_exposing_hidden_links(self):
        self.record(self.second)
        self.record(self.first)
        self.second.face_down = True
        expected = (self.identity(self.first), self.identity(self.second))
        self.assertEqual(expected, self.selected())
        self.assertEqual((), self.selected("other"))
        self.assertEqual(["F1"], list(public_linked_exile_refs(self.source, self.cards, lambda c: True)))
        self.assertEqual([], list(public_linked_exile_refs(self.source, self.cards, lambda c: False)))
        with patch("quorune.linked_ability_exile_state.return_linked_exiled_objects") as returned:
            for order in (("A", "C", "B"), ("A", "B", "C")):
                return_linked_ability_exile(
                    self.host, source=self.origin, ability_pair="native", actor="A",
                    reason="linked return", owner_order=order,
                )
                members = returned.call_args.args[1]["objects"]
                ordered = expected if order[1] == "B" else expected[::-1]
                self.assertEqual([member.to_dict() for member in ordered], members)
        self.first.zone_change_counter += 2
        self.assertEqual((expected[1],), self.selected())
        self.assertEqual([], list(public_linked_exile_refs(self.source, self.cards, lambda c: True)))

    def _apply_move(self, route, card, destination):
        result = SimpleNamespace(
            object_id=card.object_id, object_ref=card.ref, logical_object_id=card.logical_object_id,
            actual_destination=destination, exiled=destination == "exile",
        )
        if route == "graveyard":
            with patch("quorune.public_zone_moves.exile_public_graveyard_card_transition", return_value=result):
                self.assertEqual(card.ref, exile_graveyard_card_for_linked_ability(
                    self.host, object_ref=card.ref, source=self.origin, ability_pair="native",
                    actor="A", reason="graveyard ability",
                ))
        else:
            intent = SimpleNamespace(
                object_ref=card.ref, actor="A", reason="activation", replacement_selections=(),
                linked_source=self.origin, linked_pair="native",
            )
            with patch("quorune.permanent_exile.exile_permanent", return_value=result):
                self.assertIs(result, exile_permanent_for_linked_activation(self.host, intent))

    def test_both_exile_routes_retain_only_on_original_live_source(self):
        with patch("quorune.entry_results.retain_linked_copy_forms") as retain:
            for route, card in (("graveyard", self.first), ("activation", self.second)):
                with self.subTest(route=route):
                    card.zone = "hand"
                    self._apply_move(route, card, "hand")
                    self.assertEqual({}, card.annotations)
                    retain.assert_not_called()
                    card.zone = "exile"
                    self._apply_move(route, card, "exile")
                    retain.assert_called_once_with(self.source)
                    retain.reset_mock()
                    self.assertIn(self.identity(card), self.selected())
            self.source.zone_change_counter += 2
            for route, card in (("activation", self.first), ("graveyard", self.second)):
                card.zone_change_counter += 2
                self._apply_move(route, card, "exile")
                retain.assert_not_called()
            self.assertEqual((self.identity(self.first), self.identity(self.second)), self.selected())
            self.assertEqual([], list(public_linked_exile_refs(self.source, self.cards, lambda c: True)))

    def test_spell_price_links_only_the_paid_incarnation_after_stack_entry(self):
        pair = LINKED_ABILITY_BINDING_PREFIX + "f" * 24
        receipt = PaidBeheldExile(self.origin, pair, self.identity(self.first))
        receipt = PaidBeheldExile.from_dict(receipt.to_dict())
        departure = SimpleNamespace(
            origin="stack", logical_object_id=self.source.logical_object_id, paid_beheld_exile=receipt,
        )
        self.record(self.second)
        departure.origin = "graveyard"
        with self.assertRaises(GameRuleError):
            commit_beheld_exile_entry(self.host, self.source, departure)
        self.assertEqual((), self.selected(pair))
        departure.origin = "stack"
        commit_beheld_exile_entry(self.host, self.source, departure)
        self.assertEqual((receipt.exiled,), self.selected(pair))
        self.assertEqual((self.identity(self.second),), self.selected())
        self.first.zone_change_counter += 2
        commit_beheld_exile_entry(self.host, self.source, departure)
        self.assertEqual((), self.selected(pair))
        self.source.zone_change_counter += 2
        with self.assertRaises(GameRuleError):
            commit_beheld_exile_entry(self.host, self.source, departure)


class LinkedEntryReceiptTests(TestCase):
    def setUp(self):
        first = GraveyardCopyCard("first", "first@0", "F1", "A")
        second = GraveyardCopyCard("second", "second@12", "F2", "B")
        self.first = ExiledObjectIdentity("first", "F1", "first@1")
        self.second = ExiledObjectIdentity("second", "F2", "second@13")
        self.plans = (
            SimpleNamespace(object_id="first", destination="exile"),
            SimpleNamespace(object_id="second", destination="exile"),
        )
        self.choices = [
            LinkedGraveyardEntrySelection("copy", "A", 1, (first,)).to_dict(),
            LinkedGraveyardEntrySelection("vehicle", "A", 1, (second,), version=2).to_dict(),
        ]
        self.results = [
            {"component_id": "copy", "actual_exiled": [self.first.to_dict()]},
            {"component_id": "vehicle", "actual_exiled": [self.second.to_dict()]},
        ]
        self.event = SimpleNamespace(payload={
            LINKED_GRAVEYARD_CHOICES_FIELD: self.choices,
            LINKED_GRAVEYARD_RESULTS_FIELD: self.results,
        })

    def test_each_replacement_links_only_its_direct_exiles_after_redirection(self):
        select = linked_graveyard_entry_actual_exiles
        self.assertEqual((self.first,), select(self.event, self.plans, version=1))
        self.assertEqual((self.second,), select(self.event, self.plans, version=2))
        self.results.reverse()
        self.plans[0].destination = "library"
        with self.assertRaises(ValueError):
            select(self.event, self.plans, version=2)
        self.results[1]["actual_exiled"] = []
        self.assertEqual((), select(self.event, self.plans, version=1))
        self.assertEqual((self.second,), select(self.event, self.plans))
        self.results[1]["actual_exiled"] = [self.second.to_dict()]
        with self.assertRaises(ValueError):
            select(self.event, self.plans, version=1)

    def test_replayed_entry_rejects_duplicate_reservations_and_orphan_results(self):
        self.assertEqual(2, len(linked_graveyard_entry_choices(self.event)))
        self.choices.append(deepcopy(self.choices[0]))
        with self.assertRaisesRegex(ValueError, "Duplicate linked entry component"):
            linked_graveyard_entry_choices(self.event)
        self.choices[-1]["component_id"] = "another"
        with self.assertRaisesRegex(ValueError, "cannot share"):
            linked_graveyard_entry_choices(self.event)
        self.choices.clear()
        with self.assertRaises(ValueError):
            linked_graveyard_entry_actual_exiles(self.event, self.plans)
        self.results.clear()
        self.assertEqual((), linked_graveyard_entry_actual_exiles(self.event, ()))

    def test_malformed_result_containers_fail_before_link_selection(self):
        for raw in (None, {}, "", [None], [{"component_id": [], "actual_exiled": []}]):
            with self.subTest(raw=raw):
                self.event.payload[LINKED_GRAVEYARD_RESULTS_FIELD] = raw
                with self.assertRaises(ValueError):
                    linked_graveyard_entry_actual_exiles(self.event, self.plans)
        self.event.payload[LINKED_GRAVEYARD_RESULTS_FIELD] = self.results
        self.assertEqual((self.first,), linked_graveyard_entry_actual_exiles(self.event, self.plans, version=1))

    def test_two_incarnations_cannot_both_be_one_replacement_result(self):
        members = self.results[0]["actual_exiled"]
        for extra in (self.first.to_dict(), {**self.first.to_dict(), "logical_object_id": "first@3"}):
            members.append(extra)
            before = deepcopy(self.event.payload)
            with self.assertRaisesRegex(ValueError, "selected actual exiles"):
                linked_graveyard_entry_actual_exiles(self.event, self.plans)
            self.assertEqual(before, self.event.payload)
            members.pop()
        self.assertEqual((self.first, self.second), linked_graveyard_entry_actual_exiles(self.event, self.plans))

    def _entry(self):
        source = CardInstance("source", "S1", "source-model", "Source", "A", "A", "battlefield")
        first = CardInstance("first", "F1", "first-model", "First", "A", "A", "exile")
        second = CardInstance("second", "F2", "second-model", "Second", "B", "B", "exile")
        first.zone_change_counter = 1
        second.zone_change_counter = 13
        cards = {card.object_id: card for card in (source, first, second)}
        prepared = SimpleNamespace(event=self.event, graveyard_copy_exiles=self.plans)
        return SimpleNamespace(state=SimpleNamespace(cards=cards)), prepared, source

    def test_replay_distinguishes_absent_choices_from_malformed_empty_containers(self):
        host, prepared, source = self._entry()
        batch = SimpleNamespace(events=(self.event,))
        self.event.payload.clear()
        for raw in (None, "", {}, False, 0, [None]):
            with self.subTest(raw=raw):
                self.event.payload[LINKED_GRAVEYARD_CHOICES_FIELD] = raw
                before = deepcopy(self.event.payload)
                with self.assertRaises(GameRuleError):
                    validate_linked_graveyard_resume(host, batch, (), None, error_type=GameRuleError)
                with self.assertRaises(ValueError):
                    commit_linked_graveyard_entry(host, prepared, source)
                self.assertEqual(before, self.event.payload)
                self.assertTrue(all(not card.annotations for card in host.state.cards.values()))
        for payload in ({}, {LINKED_GRAVEYARD_CHOICES_FIELD: ()}, {LINKED_GRAVEYARD_CHOICES_FIELD: []}):
            self.event.payload = payload
            self.assertEqual((), linked_graveyard_entry_choices(self.event))
            validate_linked_graveyard_resume(host, batch, (), None, error_type=GameRuleError)

    def test_forged_single_receipt_cannot_resolve_count_or_commit_another_pair(self):
        host, prepared, source = self._entry()
        self.event.payload.update(destination="battlefield", destination_controller="A")
        for change in ({"logical_object_id": "second@12"}, {"logical_object_id": "second@15"},
                       {"logical_object_id": "first@13"}, {"ref": "F1"}):
            with self.subTest(change=change):
                self.results[1]["actual_exiled"] = [{**self.second.to_dict(), **change}]
                before = deepcopy(self.event.payload)
                with self.assertRaises(ValueError):
                    unprepared_linked_graveyard_entry_choices(self.event)
                with self.assertRaises(ValueError):
                    linked_graveyard_entry_counters(self.event)
                with self.assertRaises(ValueError):
                    linked_graveyard_entry_actual_exiles(self.event, self.plans, version=1)
                with self.assertRaises(ValueError):
                    commit_linked_graveyard_entry(host, prepared, source)
                self.assertEqual(before, self.event.payload)
                self.assertTrue(all(not card.annotations for card in host.state.cards.values()))
        self.results.pop()
        pending = unprepared_linked_graveyard_entry_choices(self.event)
        self.assertEqual(("vehicle",), tuple(row.component_id for row in pending))
        with self.assertRaisesRegex(ValueError, "missing"):
            commit_linked_graveyard_entry(host, prepared, source)
        self.results.append({"component_id": "vehicle", "actual_exiled": [self.second.to_dict()]})
        self.assertEqual((), unprepared_linked_graveyard_entry_choices(self.event))
        counters = linked_graveyard_entry_counters(self.event)
        self.assertEqual([("copy", 3, "A")], [(c.source_ref, c.amount, c.placing_player) for c in counters])

    def test_late_live_mismatch_leaves_both_pairs_and_source_unchanged(self):
        host, prepared, source = self._entry()
        cards = host.state.cards
        origin = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        cards["first"].annotations["unrelated"] = "preserved"
        for field, value in (("zone_change_counter", 15), ("zone", "hand"), ("ref", "different")):
            with self.subTest(field=field):
                previous = getattr(cards["second"], field)
                setattr(cards["second"], field, value)
                before = deepcopy({key: card.annotations for key, card in cards.items()})
                with self.assertRaisesRegex(GameRuleError, "absent or changed"):
                    commit_linked_graveyard_entry(host, prepared, source)
                self.assertEqual(before, {key: card.annotations for key, card in cards.items()})
                setattr(cards["second"], field, previous)
        commit_linked_graveyard_entry(host, prepared, source)
        self.assertTrue(has_linked_graveyard_entry_source(source))
        self.assertEqual("preserved", cards["first"].annotations["unrelated"])
        before = deepcopy({key: card.annotations for key, card in cards.items()})
        self.results.reverse()
        commit_linked_graveyard_entry(host, prepared, source)
        self.assertEqual(before, {key: card.annotations for key, card in cards.items()})
        for pair, expected in ((LINKED_EXILE_COPY_PAIR, self.first), (LINKED_VEHICLE_IMPRINT_PAIR, self.second)):
            self.assertEqual((expected,), current_linked_ability_exile(host, source=origin, ability_pair=pair))
        cards["second"].face_down = True
        self.assertEqual(["F1"], list(public_linked_exile_refs(source, cards, lambda _: True)))

    def test_malformed_later_ledger_cannot_publish_the_valid_first_pair(self):
        from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION

        host, prepared, source = self._entry()
        cards = host.state.cards
        cards["second"].annotations[LINKED_ABILITY_EXILE_ANNOTATION] = [{}]
        before = deepcopy({key: card.annotations for key, card in cards.items()})
        with self.assertRaisesRegex(GameRuleError, "closed schema"):
            commit_linked_graveyard_entry(host, prepared, source)
        self.assertEqual(before, {key: card.annotations for key, card in cards.items()})
        cards["second"].annotations[LINKED_ABILITY_EXILE_ANNOTATION] = []
        commit_linked_graveyard_entry(host, prepared, source)
        self.assertEqual({"F1", "F2"}, set(public_linked_exile_refs(source, cards, lambda _: True)))

    def test_redirected_copy_keeps_only_vehicle_link_and_no_source_scope(self):
        host, prepared, source = self._entry()
        self.plans[0].destination = "library"
        self.results[0]["actual_exiled"] = []
        self.event.payload.update(destination="battlefield", destination_controller="A")
        host.state.cards["first"].zone = "library"
        self.assertEqual((), linked_graveyard_entry_counters(self.event))
        commit_linked_graveyard_entry(host, prepared, source)
        self.assertFalse(has_linked_graveyard_entry_source(source))
        self.assertEqual({}, host.state.cards["first"].annotations)
        origin = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        self.assertEqual((self.second,), current_linked_ability_exile(
            host, source=origin, ability_pair=LINKED_VEHICLE_IMPRINT_PAIR))

    def _source_event(self, payload=None):
        return ReplaceableEvent(
            "enter", "zone.change", None,
            {"destination": "battlefield", "destination_controller": "A", "object_ref": "S1",
             **(payload or {})},
            affected_object=AffectedObject("source", "A", "A"),
            entry_scope=EntryReplacementScope(("source",)),
        )

    @staticmethod
    def _child_plan(selection, destination="exile"):
        chosen, = selection.cards
        child = ReplaceableEvent(
            f"{selection.component_id}:exile:{chosen.ref}", "zone.change", None,
            {"destination": destination, "object_ref": chosen.ref},
            affected_object=AffectedObject(chosen.object_id, chosen.owner, chosen.owner),
        )
        return PreparedZoneChange(
            object_id=chosen.object_id, logical_object_id=chosen.incarnation, origin="graveyard",
            requested_destination="exile", destination_controller=None, entry_face_id="front",
            state_revision=7, event_sequence=1, destination=destination, event=child,
        )

    @staticmethod
    def _parent_plan(event, children):
        return PreparedZoneChange(
            object_id="source", logical_object_id="source@0", origin="stack",
            requested_destination="battlefield", destination_controller="A", entry_face_id="front",
            state_revision=7, event_sequence=1, destination="battlefield", event=event,
            graveyard_copy_exiles=children,
        )

    def test_selection_cannot_overwrite_malformed_or_conflicting_reservations(self):
        event = self._source_event()
        first = LinkedGraveyardEntrySelection.from_dict(self.choices[0])
        operation = LinkedGraveyardEntryOperation("A", "copy", 1, first.cards)
        for patch in (
            {LINKED_GRAVEYARD_CHOICES_FIELD: {}},
            {LINKED_GRAVEYARD_CHOICES_FIELD: ""},
            {LINKED_GRAVEYARD_CHOICES_FIELD: [{**self.choices[0], "component_id": "prior"}]},
            {LINKED_GRAVEYARD_RESULTS_FIELD: [self.results[0]]},
            {LINKED_GRAVEYARD_RESULTS_FIELD: {}},
        ):
            with self.subTest(patch=patch):
                payload = {**event.to_dict()["payload"], **patch}
                before = deepcopy(payload)
                with self.assertRaises(ValueError):
                    apply_linked_graveyard_entry_selection(event, payload, event.entry_scope, operation, ["F1"])
                self.assertEqual(before, payload)
        payload = event.to_dict()["payload"]
        before = deepcopy(payload)
        conflict = event.entry_scope.reserve_zone_changes(("first",))
        with self.assertRaisesRegex(ValueError, "not eligible"):
            apply_linked_graveyard_entry_selection(event, payload, conflict, operation, ["F1"])
        self.assertEqual(before, payload)
        accepted = apply_linked_graveyard_entry_selection(event, payload, event.entry_scope, operation, ["F1"])
        self.assertEqual(("first",), accepted.reserved_zone_changes)
        self.assertEqual((), event.entry_scope.reserved_zone_changes)
        self.assertEqual([self.choices[0]], payload[LINKED_GRAVEYARD_CHOICES_FIELD])

    def test_missing_or_duplicate_plan_is_not_a_redirected_exile(self):
        host, prepared, source = self._entry()
        self.results[1]["actual_exiled"] = []
        self.plans[1].destination = "library"
        host.state.cards["second"].zone = "library"
        for plans in (self.plans[:1], (*self.plans, self.plans[1])):
            with self.subTest(plans=plans):
                prepared.graveyard_copy_exiles = plans
                with self.assertRaisesRegex(ValueError, "movement plan"):
                    commit_linked_graveyard_entry(host, prepared, source)
                self.assertTrue(all(not card.annotations for card in host.state.cards.values()))
        # Other graveyard-copy components can share the parent. Their
        # committed exiles have no authority to join this source's links.
        unrelated = SimpleNamespace(object_id="other", destination="exile")
        prepared.graveyard_copy_exiles = (unrelated, *self.plans)
        commit_linked_graveyard_entry(host, prepared, source)
        self.assertTrue(has_linked_graveyard_entry_source(source))
        self.assertEqual(["F1"], list(public_linked_exile_refs(source, host.state.cards, lambda _: True)))

    def test_resume_and_selection_share_exact_nonempty_reference_validation(self):
        event = self._source_event()
        first = LinkedGraveyardEntrySelection.from_dict(self.choices[0])
        op = LinkedGraveyardEntryOperation("A", "copy", 1, first.cards)
        effects = (SimpleNamespace(effect_id="effect", operations=(op,)),)
        batch = SimpleNamespace(events=(event,))
        for refs in (None, {}, "", [], ["F2"], ["F1", "F1"], [[]], {"F1": True}):
            with self.subTest(refs=refs):
                with self.assertRaises(ValueError):
                    op.select(event, refs)
                with self.assertRaises(GameRuleError):
                    validate_linked_graveyard_resume(
                        None, batch, effects, {"effect_id": "effect", "objects": refs},
                        error_type=GameRuleError)
        self.assertEqual(first, op.select(event, ("F1",)))
        self.assertEqual(first, op.select(event, ["F1"]))

    def test_serialized_entry_rejects_substitution_before_prepared_zone_commit(self):
        event = self._source_event()
        payload = event.to_dict()["payload"]
        scope = event.entry_scope
        for raw in self.choices:
            selection = LinkedGraveyardEntrySelection.from_dict(raw)
            operation = LinkedGraveyardEntryOperation(
                "A", selection.component_id, 1, selection.cards, selection.version)
            scope = apply_linked_graveyard_entry_selection(
                event, payload, scope, operation, [selection.cards[0].ref])
            event = event.with_payload(payload, applied_effect=selection.component_id, entry_scope=scope)
        self.assertEqual(("first", "second"), event.entry_scope.reserved_zone_changes)
        copy, vehicle = unprepared_linked_graveyard_entry_choices(event)
        children = self._child_plan(copy), self._child_plan(vehicle)
        first = PreparedLinkedGraveyardEntry(copy, children[:1], (self.first,), 0)
        second = PreparedLinkedGraveyardEntry(vehicle, children[1:], (self.second,), 0)
        self.assertEqual((3, 0), (first.counters, second.counters))
        partial = materialize_linked_graveyard_entry(event, first)
        self.assertEqual((vehicle,), unprepared_linked_graveyard_entry_choices(partial))
        snapshot = partial.to_dict()
        forged = ExiledObjectIdentity("second", "F2", "second@15")
        missing = PreparedLinkedGraveyardEntry(vehicle, (), (), 0)
        with self.assertRaisesRegex(ValueError, "missing a movement plan"):
            materialize_linked_graveyard_entry(partial, missing)
        # A malformed empty iterable must not be normalized to a redirection
        # when creating the immutable event from the typed preview.
        redirected_plan = self._child_plan(vehicle, "library")
        for raw in ({}, "", None):
            with self.subTest(raw=raw):
                malformed = PreparedLinkedGraveyardEntry(vehicle, (redirected_plan,), raw, 0)
                with self.assertRaisesRegex(ValueError, "immutable exiles"):
                    materialize_linked_graveyard_entry(partial, malformed)
                self.assertEqual(snapshot, partial.to_dict())
        redirected = PreparedLinkedGraveyardEntry(vehicle, (redirected_plan,), (), 0)
        diverted = materialize_linked_graveyard_entry(partial, redirected)
        diverted_plan = self._parent_plan(diverted, (*children[:1], *redirected.exiles))
        self.assertEqual((self.first,), linked_graveyard_entry_actual_exiles(
            diverted_plan.event, diverted_plan.graveyard_copy_exiles))
        for identities in ((forged,), (), (self.second, self.second)):
            with self.subTest(identities=identities):
                bad = PreparedLinkedGraveyardEntry(vehicle, children[1:], identities, 0)
                with self.assertRaises(ValueError):
                    materialize_linked_graveyard_entry(partial, bad)
                self.assertEqual(snapshot, partial.to_dict())
        complete = materialize_linked_graveyard_entry(ReplaceableEvent.from_dict(snapshot), second)
        serialized = complete.to_dict()
        tampered = deepcopy(serialized)
        tampered["payload"][LINKED_GRAVEYARD_RESULTS_FIELD][1]["actual_exiled"] = [forged.to_dict()]
        with self.assertRaisesRegex(ZoneReplacementError, "selected actual exiles"):
            self._parent_plan(ReplaceableEvent.from_dict(tampered), children)
        with self.assertRaisesRegex(ZoneReplacementError, "selected actual exiles"):
            self._parent_plan(complete, (self._child_plan(copy, "library"), children[1]))
        replayed = ReplaceableEvent.from_dict(serialized)
        self.assertEqual(serialized, replayed.to_dict())
        host, _, source = self._entry()
        source.zone_change_counter = 1
        plan = self._parent_plan(replayed, children)
        commit_linked_graveyard_entry(host, plan, source)
        self.assertEqual((self.first, self.second), linked_graveyard_entry_actual_exiles(
            plan.event, plan.graveyard_copy_exiles))
        self.assertEqual({"F1", "F2"}, set(public_linked_exile_refs(source, host.state.cards, lambda _: True)))
        self.assertEqual(serialized, plan.event.to_dict())


class NativeLinkedEntryReplayTests(TestCase):
    @classmethod
    def setUpClass(cls):
        from test_linked_exile_copy import LinkedExileCopyTests

        # Reuse the admitted cards and native session actions without adding
        # the fixture's other TestCase methods to discovery in this module.
        class Fixture(LinkedExileCopyTests):
            pass

        Fixture.setUpClass()
        cls.addClassCleanup(Fixture.tearDownClass)
        cls.fixture_type = Fixture

    def _pending_entry(self, seed):
        fixture = self.fixture_type()
        game = fixture.session(seed)
        source = fixture.add(game.engine, fixture.source_name, zone="hand", ref="RECEIPT-SOURCE")
        first = fixture.add(game.engine, fixture.first_model, zone="graveyard", ref="MODEL-ONE")
        second = fixture.add(game.engine, fixture.second_model, zone="graveyard", ref="MODEL-TWO")
        other = fixture.add(game.engine, fixture.first_model, zone="graveyard", seat="B", ref="FOREIGN-MODEL")
        hidden = fixture.add(game.engine, fixture.first_model, zone="hand", seat="C", ref="UNSEEN-MODEL")
        fixture.assert_closed(game, source)
        fixture.prepare(game, mana={"C": 4, "B": 1, "G": 1, "U": 1})
        fixture.checkpoint(game)
        fixture._cast_announced_entry(game, source, 2)
        self.assertIsNotNone(fixture.resolve(game))
        return fixture, game, source, first, second, other, hidden

    def test_corrupt_resume_and_preview_preserve_the_same_pending_native_choice(self):
        from dataclasses import replace

        from quorune.record import authoritative_state_hash
        from quorune.rules.linked_graveyard_entry import prepare_linked_graveyard_entry

        fixture, game, source, first, second, _, _ = self._pending_entry(607_292_07)
        choice, _ = fixture._entry_choice(game)
        command = {"action_id": "choose", "replacement": choice,
                   "replacement_objects": [first.ref, second.ref]}
        before = authoritative_state_hash(game.state)
        pending = game.state.pending_decision.decision_id

        def corrupt_resume(host, batch, effects, selection, *, error_type):
            event, *remaining = batch.events
            payload = event.to_dict()["payload"]
            payload[LINKED_GRAVEYARD_CHOICES_FIELD] = {}
            bad = replace(event, payload=payload)
            return validate_linked_graveyard_resume(
                host, SimpleNamespace(events=(bad, *remaining)), effects, selection, error_type=error_type)

        def corrupt_preview(*args, **kwargs):
            preview = prepare_linked_graveyard_entry(*args, **kwargs)
            original, later = preview.actual_exiled
            stale = replace(later, logical_object_id=preview.selection.cards[1].incarnation)
            return replace(preview, actual_exiled=(original, stale))

        # Inject only malformed inputs. Preserve the real decoding, movement,
        # action transaction, rejection response and retry path in both cases.
        for path, corrupt in (
            ("quorune.rules.linked_graveyard_entry.validate_linked_graveyard_resume", corrupt_resume),
            ("quorune.semantic_runtime.graveyard_copy_preparation.prepare_linked_graveyard_entry", corrupt_preview),
        ):
            with self.subTest(path=path):
                with patch(path, side_effect=corrupt) as injected:
                    result = game.act("pilot:A", command)
                injected.assert_called()
                self.assertFalse(result.ok, result.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual(pending, game.state.pending_decision.decision_id)
                self.assertEqual(choice, fixture._entry_choice(game)[0])
                self.assertEqual(("stack", "graveyard", "graveyard"),
                                 tuple(game.state.cards[c.object_id].zone for c in (source, first, second)))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(fixture.resolve(game))
        self.assertEqual(6, game.state.cards[source.object_id].counters["+1/+1"])

    def test_two_direct_exiles_survive_save_but_reexile_cannot_rebind_one(self):
        import json

        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner

        fixture, game, source, first, second, other, hidden = self._pending_entry(607_292_06)
        game = fixture.replay(game, load=True)
        choice, context = fixture._entry_choice(game)
        self.assertEqual({first.ref, second.ref}, set(context["object_choices"][choice]["legal_refs"]))
        self.assertNotIn(hidden.ref, json.dumps(context))
        command = {"action_id": "choose", "replacement": choice}
        before = authoritative_state_hash(game.state)
        for seat, raw in (("A", {}), ("A", ""), ("A", [first.ref, other.ref]),
                          ("B", [first.ref, second.ref])):
            rejected = game.act("pilot:" + seat, {**command, "replacement_objects": raw})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", {**command, "replacement_objects": [second.ref, first.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(fixture.resolve(game))
        game = fixture.replay(game, load=True)
        cards = game.state.cards
        current = cards[source.object_id]
        self.assertEqual(("battlefield", 6), (current.zone, current.counters.get("+1/+1")))
        self.assertEqual(("exile", "exile", "graveyard", "hand"),
                         tuple(cards[c.object_id].zone for c in (first, second, other, hidden)))
        origin = ContinuousObjectIdentity(current.object_id, current.logical_object_id)
        survivors = tuple(ExiledObjectIdentity(c.object_id, c.ref, cards[c.object_id].logical_object_id)
                          for c in (first, second))
        self.assertCountEqual(survivors, current_linked_ability_exile(
            game.engine, source=origin, ability_pair=LINKED_EXILE_COPY_PAIR))
        owner = ZoneTransitionOwner(game.engine)
        owner.move_card(first.object_id, "graveyard", reason="The first direct exile ends")
        reexiled = owner.move_card(first.object_id, "exile", reason="Unrelated movement")
        self.assertNotEqual(survivors[0].logical_object_id, reexiled.logical_object_id)
        fixture.checkpoint(game)
        game = fixture.replay(game, load=True)
        self.assertEqual((survivors[1],), current_linked_ability_exile(
            game.engine, source=origin, ability_pair=LINKED_EXILE_COPY_PAIR))
        current = game.state.cards[source.object_id]
        # Direct fixture moves left the pre-move priority offer outstanding.
        # Even the surviving target cannot be used with that stale proposal.
        stale = fixture.quote(game, current)
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": stale["id"], "targets": [second.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertIn("proposal is stale", rejected.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Retire the decision and its capabilities before granting fresh priority.
        game.engine.permissions.invalidate_current()
        game.engine._grant_priority("A")
        game.engine.pump()
        fixture.checkpoint(game)
        game = fixture.replay(game, load=True)
        current = game.state.cards[source.object_id]
        offer = fixture.quote(game, current)
        self.assertNotIn(hidden.ref, json.dumps(offer))
        self.assertNotIn(reexiled.ref, json.dumps(offer))
        fixture.activate(game, current, second, reject=(reexiled, hidden))
        self.assertIsNone(fixture.resolve(game))
        self.assertEqual(fixture.second_model, game.engine.display_name(current.object_id))
        self.assertEqual(6, game.state.cards[current.object_id].counters["+1/+1"])
        fixture.replay(game, load=True)
