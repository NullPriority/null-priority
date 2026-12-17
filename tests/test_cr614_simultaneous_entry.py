"""CR 614 simultaneous entry boundaries, including an independently leaving card."""

from dataclasses import replace
import json
import unittest

import test_devour as fixtures
from quorune.devour import DevourObject
from quorune.replacement.model import (
    EntryReplacementScope,
    ReplacementEffectError,
    ReplacementEventBatch,
)
from quorune.replacement.ordering import (
    apply_batch_replacement,
    next_batch_replacement_choice,
    replacement_choice_payload,
    resolve_replacement_batch,
)
from quorune.replacement_decisions import _replacement_selection
from quorune.semantic_runtime.zone_replacement_inputs import snapshot_entry_scope
from quorune.semantic_runtime.zone_replacements import prepare_zone_change_replacement_snapshot


class EntryBoundaryTests(unittest.TestCase):
    def mixed_boundary(self):
        batch, effects = fixtures.DevourReplacementModelTests().boundary(2)
        scope = EntryReplacementScope(("new0", "new1"), ("new1",), ("old1",))
        events = tuple(replace(event, entry_scope=scope) for event in batch.events)
        contenders = (
            DevourObject("new0", "new-incarnation0", "SELF"),
            DevourObject("new1", "new-incarnation1", "SIBLING"),
        )
        updated = []
        for effect in effects:
            operation, = effect.operations
            operation = replace(operation, candidates=(*contenders, *operation.candidates))
            updated.append(replace(effect, operations=(operation,)))
        return replace(batch, events=events), tuple(updated)

    def test_offer_and_commit_exclude_self_sibling_departure_and_spent_cost(self):
        batch, effects = self.mixed_boundary()
        for first, second in ((0, 1), (1, 0)):
            with self.subTest(first=first):
                current = batch
                for index, legal in ((first, ["OLD0", "OLD2"]), (second, ["OLD2"])):
                    pending = next_batch_replacement_choice(current, effects)
                    payload = replacement_choice_payload(pending, effects)
                    self.assertEqual("A", payload["chooser"])
                    schema = payload["legal_actions"][0]["choice_schema"]["replacement_objects"]
                    self.assertEqual(legal, schema["legal_refs"])
                    effect_id = f"devour{index}"
                    self.assertEqual(legal, payload["object_choices"][effect_id]["legal_refs"])
                    self.assertNotIn("incarnation", json.dumps(payload))
                    before = current.to_dict()
                    selection = {"effect_id": effect_id}
                    if index == first:
                        selection["event_id"] = f"event{index}"
                    for forbidden in ("SELF", "SIBLING", "OLD1", "foreign", "OLD0"):
                        if forbidden in legal:
                            continue
                        with self.assertRaises(ReplacementEffectError):
                            apply_batch_replacement(
                                current, effects, pending,
                                {**selection, "objects": [legal[0], forbidden]},
                            )
                        self.assertEqual(before, current.to_dict())
                    current = apply_batch_replacement(
                        current, effects, pending, {**selection, "objects": legal[:1]},
                    )
                    current = ReplacementEventBatch.from_dict(json.loads(json.dumps(current.to_dict())))
                self.assertEqual([("OLD0",), ("OLD2",)], [s.objects for s in current.journal])
                for event in current.events:
                    self.assertEqual(("old1", "old0", "old2"), event.entry_scope.reserved_zone_changes)
                replay = resolve_replacement_batch(batch, effects, selections=current.journal)
                self.assertEqual(current.to_dict(), replay.to_dict())

    def test_foreign_scope_cannot_offer_or_apply_even_an_empty_devour(self):
        batch, effects = fixtures.DevourReplacementModelTests().boundary()
        event, = batch.events
        for scope in (None, EntryReplacementScope(("other",))):
            with self.subTest(scope=scope):
                altered = replace(batch, events=(replace(event, entry_scope=scope),))
                pending = next_batch_replacement_choice(altered, effects)
                with self.assertRaises(ReplacementEffectError):
                    replacement_choice_payload(pending, effects)
                with self.assertRaises(ReplacementEffectError):
                    apply_batch_replacement(
                        altered, effects, pending, {"effect_id": "devour0", "objects": []},
                    )
                self.assertFalse(altered.journal)
                self.assertNotIn("devour_proposals", altered.events[0].payload)

    def test_object_response_preserves_zero_and_rejects_ambiguous_alternatives(self):
        batch, effects = fixtures.DevourReplacementModelTests().boundary()
        pending = next_batch_replacement_choice(batch, effects)
        selected = {"replacement": "devour0", "replacement_objects": []}
        self.assertEqual(
            {"effect_id": "devour0", "objects": []},
            _replacement_selection(selected, pending, error_type=ValueError),
        )
        declined = {"replacement": "decline:devour0"}
        self.assertEqual(
            "decline:devour0", _replacement_selection(declined, pending, error_type=ValueError)
        )
        for change in ({"replacement_objects": None}, {"prevention_allocation": {}}, declined):
            with self.subTest(change=change), self.assertRaises(ValueError):
                _replacement_selection({**selected, **change}, pending, error_type=ValueError)

    def test_live_and_replayed_reference_lists_agree_without_coercing_null_to_zero(self):
        batch, effects = fixtures.DevourReplacementModelTests().boundary()
        pending = next_batch_replacement_choice(batch, effects)
        for invalid in (None, True, "OLD0", ["OLD0", "OLD0"], [""], [None], [["OLD0"]]):
            with self.subTest(invalid=invalid):
                with self.assertRaises(RuntimeError):
                    _replacement_selection(
                        {"replacement": "devour0", "replacement_objects": invalid},
                        pending, error_type=RuntimeError,
                    )
                with self.assertRaises(ReplacementEffectError):
                    apply_batch_replacement(
                        batch, effects, pending, {"effect_id": "devour0", "objects": invalid},
                    )
        with self.assertRaises(ReplacementEffectError):
            apply_batch_replacement(
                batch, effects, pending, {"effect_id": "decline:devour0", "objects": []},
            )
        with self.assertRaises(RuntimeError):
            _replacement_selection(
                {"replacement": "devour0", "replacement_objects": ("OLD0",)},
                pending, error_type=RuntimeError,
            )
        selected = _replacement_selection(
            {"replacement": "devour0", "replacement_objects": ["OLD2", "OLD0"]},
            pending, error_type=RuntimeError,
        )
        live = apply_batch_replacement(batch, effects, pending, selected)
        restored = apply_batch_replacement(
            batch, effects, pending, {"effect_id": "devour0", "objects": ("OLD2", "OLD0")},
        )
        self.assertEqual(("OLD2", "OLD0"), live.journal[0].objects)
        self.assertEqual(live.to_dict(), restored.to_dict())
        self.assertFalse(batch.journal)

    def test_library_order_filters_only_entrants_before_counting_the_top(self):
        snapshot = fixtures.DevourPreparationTests().snapshot(2)
        first, second = snapshot.subjects
        snapshot = replace(snapshot, subjects=(
            replace(first, origin="library"), replace(second, origin="library"),
        ))
        scope = snapshot_entry_scope(snapshot)
        self.assertEqual(("new0", "new1"), scope.entering_from_library)
        library = ("bottom", "new1", "ordinary", "new0", "top")
        for restored in (scope, EntryReplacementScope.from_dict(scope.to_dict())):
            self.assertEqual(("ordinary", "top"), restored.library_order_for_replacement(library)[-2:])
            self.assertEqual((), restored.library_order_for_replacement(("new1", "new0")))
            self.assertEqual(("top",), restored.library_order_for_replacement(("top",)))
        self.assertEqual(library, snapshot_entry_scope(
            replace(snapshot, subjects=(first, second))
        ).library_order_for_replacement(library))

    def test_prepared_sacrifices_bind_before_entry_and_cannot_be_paid_twice(self):
        snapshot = fixtures.DevourPreparationTests().snapshot(2)
        first = {"effect_id": "devour0", "event_id": "zone.change:0:1:NEW0", "objects": ["OLD0", "OLD2"]}
        second = {"effect_id": "devour1", "objects": ["OLD1"]}
        before = snapshot.subjects
        with self.assertRaises(ValueError):
            prepare_zone_change_replacement_snapshot(
                snapshot, selections=(first, {**second, "objects": ["OLD1", "OLD2"]}),
            )
        self.assertEqual(before, snapshot.subjects)
        result = prepare_zone_change_replacement_snapshot(snapshot, selections=(first, second))
        for entrant, ids, amount in (("new0", ["old0", "old2"], 8), ("new1", ["old1"], 4)):
            entry = result[entrant]
            self.assertEqual(ids, [cost.object_id for cost in entry.devour_sacrifices])
            self.assertEqual(["graveyard"] * len(ids), [cost.destination for cost in entry.devour_sacrifices])
            self.assertEqual(amount, entry.counter_events[0].payload["amount"])


class EntryResumeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixtures.DevourRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.DevourRuntimeTests.tearDownClass.__func__)
    session = fixtures.DevourRuntimeTests.session
    add = fixtures.DevourRuntimeTests.add
    fund = fixtures.DevourRuntimeTests.fund
    checkpoint = fixtures.DevourRuntimeTests.checkpoint
    resolve = fixtures.DevourRuntimeTests.resolve
    replay = fixtures.DevourRuntimeTests.replay
    reject = fixtures.DevourRuntimeTests.reject
    cast_to_devour = fixtures.DevourRuntimeTests.cast_to_devour
    choose_devour = fixtures.DevourRuntimeTests.choose_devour
    devour_legal_refs = fixtures.DevourRuntimeTests.devour_legal_refs

    def test_second_instance_hides_reserved_object_and_rolls_back_failed_reuse_after_load(self):
        game = self.session(614_130_021)
        source = self.add(game.engine, "Generic Multiple Devour", zone="hand", ref="twice")
        spent = self.add(game.engine, "Generic Bound Body", ref="first-cost")
        free = self.add(game.engine, "Generic Bound Body", ref="remaining-cost")
        hidden = self.add(game.engine, "Generic Bound Growth", zone="hand", ref="secret-hand")
        self.cast_to_devour(game, source)
        self.assertCountEqual([spent.ref, free.ref], self.devour_legal_refs(game))
        self.choose_devour(game, [spent.ref])
        self.assertIsNotNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.assertEqual([free.ref], self.devour_legal_refs(game))
        for opponent in "BCD":
            packet = game.packet("pilot:" + opponent, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(hidden.ref, json.dumps(packet))
        choice = game.packet("pilot:A", full=True)["decision"]["ctx"]
        option, = [row["id"] for row in choice["options"] if not row["decline"]]
        for refs in ([spent.ref], [free.ref, spent.ref], [source.ref]):
            self.reject(game, action_id="choose", replacement=option, replacement_objects=refs)
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        for body in (spent, free):
            self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        self.choose_devour(game, [free.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(3, game.state.cards[source.object_id].counters["+1/+1"])
        for body in (spent, free):
            self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
        self.replay(game, load=True)
