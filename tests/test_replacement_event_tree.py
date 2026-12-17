from __future__ import annotations

import json
import random
import unittest

from quorune.replacement_effects import (
    AddAmount,
    AffectedObject,
    EntryReplacementScope,
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEventBatch,
    ReplacementSelection,
    advance_replacement_batch,
    apply_batch_replacement,
    apply_replacement,
    apply_tree_replacement,
    next_batch_replacement_choice,
    replacement_choice,
    replacement_choice_payload,
    replacement_tree_choice,
    resolve_replacement_batch,
    resolve_replacements,
)


def effect(
    effect_id: str,
    event_kind: str,
    *operations: dict,
    optional: bool = False,
    conditions: dict | None = None,
) -> ReplacementEffect:
    return ReplacementEffect(
        effect_id=effect_id,
        source_id=f"source:{effect_id}",
        event_kind=event_kind,
        replacement_class=ReplacementClass.OTHER,
        conditions=conditions or {},
        operations=tuple(operations),
        optional=optional,
        label=effect_id.replace("-", " ").title(),
    )


class ReplacementAffectedSubjectTests(unittest.TestCase):
    def test_affected_object_controller_chooses_before_owner(self):
        controlled = ReplaceableEvent(
            event_id="damage:controlled",
            kind="damage",
            affected_player=None,
            affected_object=AffectedObject(
                object_id="permanent:1",
                owner="A",
                controller="C",
            ),
            payload={"amount": 3},
        )
        owner_only = ReplaceableEvent(
            event_id="card:uncontrolled",
            kind="zone.change",
            affected_player=None,
            affected_object=AffectedObject(
                object_id="card:1",
                owner="A",
                controller=None,
            ),
            payload={"destination": "graveyard"},
        )

        self.assertEqual("C", controlled.chooser)
        self.assertEqual("A", owner_only.chooser)

    def test_event_requires_exactly_one_affected_subject(self):
        with self.assertRaisesRegex(ValueError, "exactly one affected subject"):
            ReplaceableEvent(
                event_id="invalid:none",
                kind="damage",
                affected_player=None,
                payload={"amount": 1},
            )
        with self.assertRaisesRegex(ValueError, "exactly one affected subject"):
            ReplaceableEvent(
                event_id="invalid:both",
                kind="damage",
                affected_player="A",
                affected_object=AffectedObject(
                    object_id="permanent:1",
                    owner="A",
                    controller="A",
                ),
                payload={"amount": 1},
            )


class ReplacementNestedEventTests(unittest.TestCase):
    def test_614_1_redirect_rechecks_nested_subject_and_replay(self):
        from quorune.replacement.operations import RedirectDamage

        root = ReplaceableEvent("damage:private", "damage", "A", {"amount": 2})
        initial = ReplacementEventBatch("redirect", (root,), ("D", "A", "B", "C"))
        before = initial.to_dict()
        child = {"kind": "counter.add", "payload": {"amount": 1, "hidden": "secret-id"}}
        effects = (
            effect("redirect", "damage",
                   RedirectDamage(target="C", target_kind="player", target_controller="C").to_dict(),
                   {"op": "nested_event", "event": child},
                   {"op": "nested_event", "event": {**child, "affected_player": "D"}},
                   conditions={"affected_player": "A"}),
            effect("obsolete", "damage", {"op": "add", "field": "amount", "amount": 100},
                   conditions={"affected_player": "A"}),
            effect("new", "damage", {"op": "multiply", "field": "amount", "factor": 3},
                   conditions={"affected_player": "C"}),
            effect("old-child", "counter.add", {"op": "add", "field": "amount", "amount": 10},
                   conditions={"affected_player": "A"}),
            effect("new-child", "counter.add", {"op": "add", "field": "amount", "amount": 2},
                   conditions={"affected_player": "C"}),
        )
        first = next_batch_replacement_choice(initial, effects)
        self.assertEqual(("obsolete", "redirect"), first.choice.options)
        changed = apply_batch_replacement(initial, effects, first, "redirect")
        snapshot = changed.to_dict()
        second = next_batch_replacement_choice(changed, effects)
        self.assertEqual(((), "C", ("new",)), (second.path, second.choice.chooser, second.choice.options))
        with self.assertRaisesRegex(ValueError, "stale"):
            apply_batch_replacement(changed, effects, first, "obsolete")
        self.assertEqual(snapshot, changed.to_dict())

        parent_done = apply_batch_replacement(changed, effects, second, "new")
        third = next_batch_replacement_choice(parent_done, effects)
        self.assertEqual(((0,), "C", ("new-child",)),
                         (third.path, third.choice.chooser, third.choice.options))
        public = json.dumps(replacement_choice_payload(third, effects))
        self.assertNotIn("secret-id", public)
        self.assertNotIn("damage:private", public)
        resolved = apply_batch_replacement(parent_done, effects, third, "new-child")
        self.assertIsNone(next_batch_replacement_choice(resolved, effects))
        actual, = resolved.events
        self.assertEqual(6, actual.payload["amount"])
        self.assertEqual({"redirect": "A", "new": "C"}, dict(actual.payload["replacement_choosers"]))
        self.assertEqual([("C", 3), ("D", 1)],
                         [(item.chooser, item.payload["amount"]) for item in actual.children])
        journal = (
            ReplacementSelection(root.event_id, (), "A", "redirect"),
            ReplacementSelection(root.event_id, (), "C", "new"),
            ReplacementSelection(root.event_id, (0,), "C", "new-child"),
        )
        self.assertEqual(journal, resolved.journal)
        replay = resolve_replacement_batch(ReplacementEventBatch.from_dict(before),
                                           reversed(effects), selections=journal)
        self.assertEqual(resolved.to_dict(), replay.to_dict())
        self.assertEqual(before, initial.to_dict())

    def test_614_1_redirect_reorders_remaining_choices_by_current_seat(self):
        from quorune.replacement.operations import RedirectDamage

        initial = ReplacementEventBatch("simultaneous", (
            ReplaceableEvent("other", "damage", "B", {"amount": 4}),
            ReplaceableEvent("redirected", "damage", "A", {"amount": 1}),
        ), ("A", "B", "C", "D"))
        effects = (
            effect("move", "damage",
                   {"op": "nested_event", "event": {"kind": "counter.add", "payload": {"amount": 1}}},
                   RedirectDamage(target="D", target_kind="player", target_controller="D").to_dict(),
                   conditions={"affected_player": "A"}),
            effect("add", "damage", {"op": "add", "field": "amount", "amount": 1},
                   conditions={"affected_player": "B"}),
            effect("double", "damage", {"op": "multiply", "field": "amount", "factor": 2},
                   conditions={"affected_player": "D"}),
            effect("child", "counter.add", {"op": "add", "field": "amount", "amount": 3},
                   conditions={"affected_player": "A"}),
        )
        journal = (
            ReplacementSelection("redirected", (), "A", "move"),
            ReplacementSelection("other", (), "B", "add"),
            ReplacementSelection("redirected", (), "D", "double"),
            ReplacementSelection("redirected", (0,), "A", "child"),
        )
        with self.assertRaisesRegex(ValueError, "path or chooser diverged"):
            resolve_replacement_batch(initial, effects, selections=(journal[0], journal[2]))
        result = resolve_replacement_batch(initial, effects, selections=journal)
        self.assertEqual(journal, result.journal)
        other, redirected = result.events
        self.assertEqual(("B", 5), (other.chooser, other.payload["amount"]))
        self.assertEqual(("D", 2), (redirected.chooser, redirected.payload["amount"]))
        # A child formed before redirection keeps its original recipient.
        child, = redirected.children
        self.assertEqual(("A", 4), (child.chooser, child.payload["amount"]))

    def test_614_6_impossible_placement_is_absent_from_trigger_occurrences(self):
        from dataclasses import replace
        from types import SimpleNamespace

        from quorune.counter_permission import (
            CounterPermissionSnapshot, CounterProhibitionRule, FixedCounterProhibitionSpec,
        )
        from quorune.counter_permission_events import COUNTER_PERMISSIONS_FIELD, counter_event_is_prohibited
        from quorune.counter_placement import prepared_counter_events_from_tree
        from quorune.counter_placement_events import capture_counter_placement_occurrences

        permissions = CounterPermissionSnapshot((CounterProhibitionRule(
            FixedCounterProhibitionSpec("permanent", "any", "+1/+1"), "secret-source", "D",
        ),))
        root = ReplaceableEvent(
            event_id="entry", kind="zone.change", affected_player=None,
            affected_object=AffectedObject("entrant", "A", "A"),
            payload={"destination": "battlefield", COUNTER_PERMISSIONS_FIELD: permissions.to_dict()},
        )

        def placement(name):
            return {
                "kind": "counter.place",
                "affected_object": {"object_id": "recipient", "owner": "B", "controller": "C"},
                "payload": {
                    "amount": 2, "requested_amount": 2, "counter_name": name,
                    "target_kind": "permanent", "target_zone": "battlefield",
                    "target_controller": "C", "target_types": ["creature"],
                    "target_logical_object_id": "recipient:1", "placing_player": "A",
                    "effect_generated": True,
                },
            }

        effects = (
            effect("replace-entry", "zone.change", {
                "op": "nested_event", "event": {
                    "kind": "effect", "children": [placement("+1/+1"), placement("charge")],
                },
            }),
            effect("double", "counter.place", {"op": "multiply", "field": "amount", "factor": 2}),
        )
        initial = ReplacementEventBatch("entry-batch", (root,), ("A", "B", "C", "D"))
        first = next_batch_replacement_choice(initial, effects)
        changed = apply_batch_replacement(initial, effects, first, "replace-entry")
        pending = next_batch_replacement_choice(changed, effects)
        self.assertEqual(((0, 1), "C", ("double",)),
                         (pending.path, pending.choice.chooser, pending.choice.options))
        self.assertNotIn("secret-source", json.dumps(replacement_choice_payload(pending, effects)))
        journal = (
            ReplacementSelection("entry", (), "A", "replace-entry"),
            ReplacementSelection("entry", (0, 1), "C", "double"),
        )
        with self.assertRaisesRegex(ValueError, "path or chooser diverged"):
            resolve_replacement_batch(initial, effects, selections=(
                journal[0], ReplacementSelection("entry", (0, 0), "C", "double"),
            ))
        self.assertEqual((), root.children)
        resolved = apply_batch_replacement(changed, effects, pending, "double")
        self.assertEqual(journal, resolved.journal)
        replay = resolve_replacement_batch(initial, reversed(effects), selections=journal)
        self.assertEqual(resolved.to_dict(), replay.to_dict())
        prepared = prepared_counter_events_from_tree(
            resolved.events[0], effects=effects, journal=resolved.journal,
        )
        leaves = prepared.events
        denied, placed = leaves
        self.assertTrue(counter_event_is_prohibited(denied))
        self.assertEqual((2, 0, ()), (denied.payload["requested_amount"], denied.payload["amount"],
                                      denied.applied_effects))
        self.assertEqual((4, ("double",)), (placed.payload["amount"], placed.applied_effects))

        card = SimpleNamespace(ref="R", logical_object_id="recipient:1", zone="battlefield",
                               controller="C", owner="B", object_kind="card", zone_change_counter=1)
        host = SimpleNamespace(state=SimpleNamespace(cards={"recipient": card}),
                               active_seats=initial.apnap_order,
                               _effective_card_data=lambda _: {"type_line": "Creature"})
        occurrence, = capture_counter_placement_occurrences(host, leaves, reason="entry")
        context = occurrence.context
        self.assertEqual(("charge", 4, "C", "A"),
                         tuple(context[key] for key in ("counter", "amount", "controller", "placing_player")))
        self.assertEqual(("entry/0/1",), tuple(context["counter_event_ids"]))

        # The same prohibition is absent when its source has already been
        # reserved for another zone change at this simultaneous entry.
        scope = EntryReplacementScope(entering_objects=("entrant",)).reserve_zone_changes(("secret-source",))
        other = replace(initial, events=(replace(root, entry_scope=scope),))
        available = resolve_replacement_batch(other, effects, selections=(
            journal[0], ReplacementSelection("entry", (0, 0), "C", "double"), journal[1],
        ))
        both = available.events[0].children[0].children
        self.assertFalse(any(counter_event_is_prohibited(item) for item in both))
        self.assertEqual([("+1/+1", 4), ("charge", 4)], [
            (item.context["counter"], item.context["amount"])
            for item in capture_counter_placement_occurrences(host, both, reason="entry")
        ])

    def test_614_6_malformed_instruction_rolls_back_permission_refresh(self):
        from dataclasses import replace

        from quorune.counter_permission import (
            CounterPermissionError, CounterPermissionSnapshot, CounterProhibitionRule,
            FixedCounterProhibitionSpec,
        )
        from quorune.counter_permission_events import (
            COUNTER_PERMISSIONS_FIELD, counter_event_is_prohibited, refresh_entry_counter_permissions,
        )

        snapshot = CounterPermissionSnapshot((CounterProhibitionRule(
            FixedCounterProhibitionSpec("player", "opponent"), "shield", "B",
        ),))
        root = ReplaceableEvent("entry", "zone.change", None, {
            "destination": "battlefield", COUNTER_PERMISSIONS_FIELD: snapshot.to_dict(),
        }, affected_object=AffectedObject("entrant", "A", "A"))
        target = ReplaceableEvent("poison", "counter.place", "A", {
            "target_kind": "player", "counter_name": "poison", "amount": 1, "requested_amount": 1,
        })
        malformed = replace(target, event_id="bad", payload={**target.payload, "amount": -1})
        children = [target, malformed]
        with self.assertRaisesRegex(CounterPermissionError, "nonnegative"):
            refresh_entry_counter_permissions(root, root.payload, children)
        self.assertEqual([target, malformed], children)

        children[1] = replace(target, event_id="allowed", affected_player="B")
        refresh_entry_counter_permissions(root, root.payload, children)
        self.assertEqual([True, False], [counter_event_is_prohibited(child) for child in children])
        self.assertEqual([0, 1], [child.payload["amount"] for child in children])
        refresh_entry_counter_permissions(root, {
            **root.payload, COUNTER_PERMISSIONS_FIELD: CounterPermissionSnapshot().to_dict(),
        }, children)
        self.assertFalse(any(counter_event_is_prohibited(child) for child in children))
        self.assertEqual([1, 1], [child.payload["amount"] for child in children])
        for child in children:
            self.assertEqual(CounterPermissionSnapshot(), CounterPermissionSnapshot.from_dict(
                child.payload[COUNTER_PERMISSIONS_FIELD],
            ))

    def test_containing_event_is_replaced_before_nested_event(self):
        child = ReplaceableEvent(
            event_id="counter:1",
            kind="counter.add",
            affected_player=None,
            affected_object=AffectedObject(
                object_id="token:voice",
                owner="A",
                controller="A",
            ),
            payload={"amount": 1, "counter": "+1/+1"},
        )
        root = ReplaceableEvent(
            event_id="token:1",
            kind="token.create",
            affected_player="A",
            payload={"quantity": 1},
            children=(child,),
        )
        effects = (
            effect(
                "a-child-double",
                "counter.add",
                {"op": "multiply", "field": "amount", "factor": 2},
            ),
            effect(
                "z-outer-double",
                "token.create",
                {"op": "multiply", "field": "quantity", "factor": 2},
            ),
        )

        first = replacement_tree_choice(root, effects)
        self.assertEqual((), first.path)
        self.assertEqual(("z-outer-double",), first.choice.options)

        after_outer = apply_tree_replacement(
            root, effects, first, "z-outer-double"
        )
        second = replacement_tree_choice(after_outer, effects)
        self.assertEqual((0,), second.path)
        self.assertEqual(("a-child-double",), second.choice.options)

    def test_nested_event_operation_creates_replayable_child(self):
        root = ReplaceableEvent(
            event_id="token:1",
            kind="token.create",
            affected_player="A",
            payload={"quantity": 1},
        )
        nested = effect(
            "make-counter-event",
            "token.create",
            {
                "op": "nested_event",
                "event": {
                    "kind": "counter.add",
                    "affected_object": {
                        "object_id": "token:1",
                        "owner": "A",
                        "controller": "A",
                    },
                    "payload": {"counter": "+1/+1", "amount": 1},
                },
            },
        )

        choice = replacement_choice(root, (nested,))
        changed = apply_replacement(choice, (nested,), nested.effect_id)

        self.assertEqual(1, len(changed.children))
        self.assertEqual("token:1/0", changed.children[0].event_id)
        self.assertEqual(
            changed,
            ReplaceableEvent.from_dict(changed.to_dict()),
        )

    def test_nested_event_rejects_nonobject_children(self):
        root = ReplaceableEvent(
            event_id="token:malformed",
            kind="token.create",
            affected_player="A",
            payload={"quantity": 1},
        )
        malformed = effect(
            "malformed-child",
            "token.create",
            {
                "op": "nested_event",
                "event": {
                    "kind": "counter.add",
                    "affected_player": "A",
                    "payload": {"amount": 1},
                    "children": [42],
                },
            },
        )

        with self.assertRaisesRegex(ValueError, "contain only objects"):
            apply_replacement(
                replacement_choice(root, (malformed,)),
                (malformed,),
                malformed.effect_id,
            )

    def test_replacement_created_token_and_counter_events_remain_replaceable(self):
        root = ReplaceableEvent(
            event_id="effect:1",
            kind="effect",
            affected_player="A",
            payload={"resolved": False},
        )
        creates_nested_events = effect(
            "create-token-and-counter",
            "effect",
            {
                "op": "nested_event",
                "event": {
                    "kind": "token.create",
                    "affected_player": "A",
                    "payload": {"quantity": 1},
                    "children": [
                        {
                            "kind": "counter.add",
                            "affected_object": {
                                "object_id": "token:1",
                                "owner": "A",
                                "controller": "A",
                            },
                            "payload": {"counter": "+1/+1", "amount": 1},
                        }
                    ],
                },
            },
        )
        token_double = effect(
            "double-token",
            "token.create",
            {"op": "multiply", "field": "quantity", "factor": 2},
        )
        counter_double = effect(
            "double-counter",
            "counter.add",
            {"op": "multiply", "field": "amount", "factor": 2},
        )
        resolved = resolve_replacement_batch(
            ReplacementEventBatch(
                batch_id="batch:614.16",
                events=(root,),
                apnap_order=("A", "B", "C", "D"),
            ),
            (creates_nested_events, token_double, counter_double),
            selections=(
                ReplacementSelection(
                    event_id="effect:1",
                    path=(),
                    chooser="A",
                    effect_id="create-token-and-counter",
                ),
                ReplacementSelection(
                    event_id="effect:1",
                    path=(0,),
                    chooser="A",
                    effect_id="double-token",
                ),
                ReplacementSelection(
                    event_id="effect:1",
                    path=(0, 0),
                    chooser="A",
                    effect_id="double-counter",
                ),
            ),
        )

        token_event = resolved.events[0].children[0]
        self.assertEqual(2, token_event.payload["quantity"])
        self.assertEqual(2, token_event.children[0].payload["amount"])


class ReplacementEntryScopeTests(unittest.TestCase):
    def test_entering_objects_and_reserved_objects_cannot_change_zones(self):
        scope = EntryReplacementScope(
            entering_objects=("ghoul", "elder"),
            entering_from_library=("elder",),
        )

        self.assertEqual(
            ("bear", "wurm"),
            scope.eligible_zone_choices(("ghoul", "bear", "elder", "wurm")),
        )
        reserved = scope.reserve_zone_changes(("bear",))
        self.assertEqual(
            ("wurm",),
            reserved.eligible_zone_choices(
                ("ghoul", "bear", "elder", "wurm")
            ),
        )
        with self.assertRaisesRegex(ValueError, "not eligible"):
            reserved.reserve_zone_changes(("elder",))
        with self.assertRaisesRegex(ValueError, "not eligible"):
            reserved.reserve_zone_changes(("bear",))

    def test_library_top_ignores_cards_entering_from_library(self):
        scope = EntryReplacementScope(
            entering_objects=("pool", "companion"),
            entering_from_library=("pool", "companion"),
        )

        self.assertEqual(
            ("next-card", "following-card"),
            scope.library_order_for_replacement(
                ("pool", "next-card", "companion", "following-card")
            ),
        )
        self.assertEqual(
            scope,
            EntryReplacementScope.from_dict(scope.to_dict()),
        )


class ReplacementBatchTests(unittest.TestCase):
    def setUp(self):
        self.effects = tuple(
            effect(
                f"replace-{seat}",
                "damage",
                {"op": "set", "field": "prevented_by", "value": seat},
                conditions={"affected_player": seat},
            )
            for seat in "ABCD"
        )

    @staticmethod
    def event(seat: str) -> ReplaceableEvent:
        return ReplaceableEvent(
            event_id=f"damage:{seat}",
            kind="damage",
            affected_player=seat,
            payload={"amount": 1},
        )

    def test_simultaneous_choices_are_collected_in_apnap_order(self):
        batch = ReplacementEventBatch(
            batch_id="damage:simultaneous",
            events=(self.event("A"), self.event("C"), self.event("B")),
            apnap_order=("B", "C", "D", "A"),
        )

        expected = ("B", "C", "A")
        for seat in expected:
            pending = next_batch_replacement_choice(batch, self.effects)
            self.assertEqual(seat, pending.choice.chooser)
            batch = apply_batch_replacement(
                batch,
                self.effects,
                pending,
                f"replace-{seat}",
            )

        self.assertIsNone(next_batch_replacement_choice(batch, self.effects))
        self.assertEqual(expected, tuple(item.chooser for item in batch.journal))

    def test_forced_singletons_do_not_consume_later_explicit_selection(self):
        events = (self.event("A"), self.event("B"))
        alternatives = (
            *self.effects,
            effect(
                "replace-A-alternative",
                "damage",
                {
                    "op": "set",
                    "field": "prevented_by",
                    "value": "A-alt",
                },
                conditions={"affected_player": "A"},
            ),
            effect(
                "replace-B-alternative",
                "damage",
                {
                    "op": "set",
                    "field": "prevented_by",
                    "value": "B-alt",
                },
                conditions={"affected_player": "B"},
            ),
        )
        progress = advance_replacement_batch(
            ReplacementEventBatch(
                batch_id="damage:choice-forced-choice",
                events=events,
                apnap_order=("A", "B", "C", "D"),
            ),
            alternatives,
            selections=("replace-A", "replace-B"),
        )

        self.assertIsNone(progress.pending)
        self.assertEqual(
            ["A", "A", "B", "B"],
            [selection.chooser for selection in progress.batch.journal],
        )
        self.assertEqual(
            [
                "replace-A",
                "replace-A-alternative",
                "replace-B",
                "replace-B-alternative",
            ],
            [selection.effect_id for selection in progress.batch.journal],
        )

    def test_prefix_resolution_reports_only_explicit_choices_consumed(self):
        events = (self.event("A"), self.event("B"))
        alternatives = (
            *self.effects,
            effect(
                "replace-A-alternative",
                "damage",
                {"op": "add", "field": "amount", "amount": 1},
                conditions={"affected_player": "A"},
            ),
        )

        progress = advance_replacement_batch(
            ReplacementEventBatch(
                batch_id="damage:phase-prefix",
                events=events,
                apnap_order=("A", "B", "C", "D"),
            ),
            alternatives,
            selections=("replace-A", "later-phase-choice"),
            require_all_selections=False,
        )

        self.assertIsNone(progress.pending)
        self.assertEqual(1, progress.consumed_selections)
        self.assertEqual(
            ["replace-A", "replace-A-alternative", "replace-B"],
            [selection.effect_id for selection in progress.batch.journal],
        )

    def test_batch_round_trip_and_path_checked_replay_are_exact(self):
        initial = ReplacementEventBatch(
            batch_id="damage:replay",
            events=(self.event("A"), self.event("B")),
            apnap_order=("A", "B", "C", "D"),
        )
        selections = (
            ReplacementSelection(
                event_id="damage:A",
                path=(),
                chooser="A",
                effect_id="replace-A",
            ),
            ReplacementSelection(
                event_id="damage:B",
                path=(),
                chooser="B",
                effect_id="replace-B",
            ),
        )

        first = resolve_replacement_batch(
            initial, self.effects, selections=selections
        )
        restored = ReplacementEventBatch.from_dict(first.to_dict())
        replayed = resolve_replacement_batch(
            initial, self.effects, selections=selections
        )

        self.assertEqual(first, restored)
        self.assertEqual(first, replayed)

    def test_choice_payload_does_not_expose_authoritative_event_payload(self):
        event = ReplaceableEvent(
            event_id="library:SECRET-OBJECT",
            kind="damage",
            affected_player="A",
            payload={"amount": 1, "top_library_object": "SECRET-OBJECT"},
            applied_effects=("prior-secret-effect",),
        )
        batch = ReplacementEventBatch(
            batch_id="hidden:SECRET-OBJECT",
            events=(event,),
            apnap_order=("A", "B", "C", "D"),
            journal=(
                ReplacementSelection(
                    event_id="library:SECRET-OBJECT",
                    path=(),
                    chooser="A",
                    effect_id="prior-secret-effect",
                ),
            ),
        )
        pending = next_batch_replacement_choice(batch, self.effects)

        payload = replacement_choice_payload(pending, self.effects)

        self.assertNotIn("SECRET-OBJECT", json.dumps(payload))
        self.assertEqual("A", payload["chooser"])
        self.assertEqual(
            {"chooser", "prompt", "options", "legal_actions"},
            set(payload),
        )
        self.assertEqual({"replace-A"}, {row["id"] for row in payload["options"]})

    def test_declining_one_optional_effect_does_not_decline_the_others(self):
        event = self.event("A")
        optional = (
            effect(
                "optional-one",
                "damage",
                {"op": "set", "field": "prevented_by", "value": "one"},
                optional=True,
            ),
            effect(
                "optional-two",
                "damage",
                {"op": "set", "field": "prevented_by", "value": "two"},
                optional=True,
            ),
        )
        first = replacement_choice(event, optional)
        declined = apply_replacement(
            first, optional, "decline:optional-one"
        )
        second = replacement_choice(declined, optional)

        self.assertEqual(("optional-one",), declined.applied_effects)
        self.assertEqual(("optional-two",), second.options)

    def test_duplicate_effect_ids_fail_closed(self):
        duplicates = (
            effect(
                "duplicate",
                "damage",
                {"op": "set", "field": "prevented_by", "value": "first"},
            ),
            effect(
                "duplicate",
                "damage",
                {"op": "set", "field": "prevented_by", "value": "second"},
            ),
        )

        with self.assertRaisesRegex(ValueError, "must be unique"):
            replacement_choice(self.event("A"), duplicates)

    def test_three_thousand_permuted_transitions_are_deterministic(self):
        randomizer = random.Random(616_001)
        effects = (
            effect(
                "add-three",
                "damage",
                {"op": "add", "field": "amount", "amount": 3},
            ),
            effect(
                "double",
                "damage",
                {"op": "multiply", "field": "amount", "factor": 2},
            ),
            effect(
                "add-five",
                "damage",
                {"op": "add", "field": "amount", "amount": 5},
            ),
        )
        for example in range(1_000):
            supplied = list(effects)
            selected = [value.effect_id for value in effects]
            randomizer.shuffle(supplied)
            randomizer.shuffle(selected)
            initial_amount = randomizer.randint(0, 20)
            expected = initial_amount
            by_id = {value.effect_id: value for value in effects}
            for effect_id in selected:
                operation = by_id[effect_id].operations[0]
                if isinstance(operation, AddAmount):
                    expected += operation.amount
                else:
                    expected *= operation.factor
            resolved = resolve_replacements(
                ReplaceableEvent(
                    event_id=f"fuzz:{example}",
                    kind="damage",
                    affected_player="A",
                    payload={"amount": initial_amount},
                ),
                supplied,
                selections=selected,
            )
            self.assertEqual(expected, resolved.payload["amount"])
            self.assertEqual(tuple(selected), resolved.applied_effects)
            self.assertIsNone(replacement_choice(resolved, supplied))


if __name__ == "__main__":
    unittest.main()
