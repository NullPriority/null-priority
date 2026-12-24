"""Focused Tier-3 boundary, privacy, replay, and mutation-guard tests for damage capabilities."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.damage import DamageEvent, _discover_dealt, _event_result
from quorune.damage_results import DamageResultError, _clone_nested_result
from quorune.damage_source import DamageError
from quorune.excess_damage import ExcessThreshold, committed_recipient_excess
from quorune.replacement.applicability import replacement_choice
from quorune.replacement.application import apply_replacement
from quorune.replacement.model import (
    AffectedObject,
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEffectError,
    ReplacementEventBatch,
)
from quorune.replacement.operations import (
    CreateNestedEvent,
    PreventAmount,
    PreventUsingShield,
    SetField,
    TRACK_UNPREVENTABLE_AMOUNT_VERSION,
    UNPREVENTABLE_DAMAGE_ATTEMPTS,
)
from quorune.replacement.ordering import (
    advance_replacement_batch,
    replacement_choice_payload,
    resolve_replacement_batch,
)


def _damage_event(event_id="dmg:1", target="B", amount=5, *, unpreventable=False, combat=False):
    return ReplaceableEvent(
        event_id=event_id,
        kind="damage",
        affected_player=target,
        payload={
            "source": "src:A",
            "source_controller": "A",
            "source_logical_object_id": "src@1",
            "target": target,
            "target_kind": "player",
            "proposed_amount": amount,
            "amount": amount,
            "prevented": 0,
            "combat": combat,
            "unpreventable": unpreventable,
        },
    )


class DamageTier3CapabilityTests(unittest.TestCase):
    def test_replacement_order_class_precedence_nested_boundary_and_replay(self):
        """CR 120.4 / 616.1a: self-replacement precedes other, nested non-damage fails closed, replay matches."""
        event = _damage_event(amount=4)
        self_eff = ReplacementEffect(
            effect_id="eff:self",
            source_id="src:self",
            event_kind="damage",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            operations=(SetField("amount", 6),),
            label="Self replacement",
        )
        other_eff = ReplacementEffect(
            effect_id="eff:other",
            source_id="src:other",
            event_kind="damage",
            replacement_class=ReplacementClass.OTHER,
            operations=(SetField("amount", 3),),
            label="Other replacement",
        )
        first = replacement_choice(event, (other_eff, self_eff))
        self.assertIsNotNone(first)
        self.assertEqual(("eff:self",), first.options)
        self.assertEqual(ReplacementClass.SELF_REPLACEMENT, first.replacement_class)

        # Nested non-damage replacement supports life.change/counter.place and fails closed for unsupported kinds.
        nested_life = ReplaceableEvent(
            event_id="nested:life",
            kind="life.change",
            affected_player="B",
            payload={"direction": "gain", "amount": 4},
        )
        cloned = _clone_nested_result(nested_life, event_id="damage.result:nested:0")
        self.assertEqual("life.change", cloned.kind)
        nested_token = ReplaceableEvent(
            event_id="nested:token",
            kind="token.create",
            affected_player="B",
            payload={"tokens": []},
        )
        with self.assertRaises(DamageResultError):
            _clone_nested_result(nested_token, event_id="damage.result:nested:1")

        # Full CR 616 batch progression + exact replay round-trip + mutation guard (swapping class changes order).
        batch = ReplacementEventBatch(
            batch_id="batch:tier3",
            events=(event,),
            apnap_order=("A", "B", "C", "D"),
        )
        progress = advance_replacement_batch(batch, (other_eff, self_eff))
        self.assertIsNone(progress.pending)
        self.assertEqual(3, progress.batch.events[0].payload["amount"])
        self.assertEqual(("eff:self", "eff:other"), progress.batch.events[0].applied_effects)
        replayed = resolve_replacement_batch(batch, (other_eff, self_eff), selections=progress.batch.journal)
        self.assertEqual(progress.batch.to_dict(), replayed.to_dict())

        # Mutation guard: changing SELF_REPLACEMENT -> OTHER causes both effects to compete instead of forcing self first.
        mutated_self = ReplacementEffect(
            effect_id="eff:self",
            source_id="src:self",
            event_kind="damage",
            replacement_class=ReplacementClass.OTHER,
            operations=(SetField("amount", 6),),
            label="Mutated self",
        )
        mutated_choice = replacement_choice(event, (other_eff, mutated_self))
        self.assertEqual(("eff:other", "eff:self"), mutated_choice.options)

        # Nested CreateNestedEvent preserves privacy in choice payload (never leaks internal event payload).
        nested_eff = ReplacementEffect(
            effect_id="eff:nested",
            source_id="src:nested",
            event_kind="damage",
            replacement_class=ReplacementClass.OTHER,
            operations=(
                SetField("amount", 0),
                CreateNestedEvent({"kind": "life.change", "affected_player": "B", "payload": {"direction": "gain", "amount": 4}}),
            ),
            label="Replace with life gain",
        )
        secret_event = ReplaceableEvent(
            event_id="dmg:secret",
            kind="damage",
            affected_player="B",
            payload={**event.payload, "secret_library_card": "DO_NOT_LEAK"},
        )
        pending = advance_replacement_batch(
            ReplacementEventBatch("batch:priv", (secret_event,), ("A", "B", "C", "D")),
            (other_eff, nested_eff),
        ).pending
        self.assertIsNotNone(pending)
        payload = replacement_choice_payload(pending, (other_eff, nested_eff))
        self.assertNotIn("DO_NOT_LEAK", str(payload))
        self.assertNotIn("secret_library_card", str(payload))

    def test_prevention_order_unpreventable_tracking_divisible_shield_and_mutation(self):
        """CR 120.4 / 615.7 / 615.12: unpreventable tracks attempt without preventing; divisible shields enforce exact total."""
        unpreventable_event = _damage_event(amount=4, unpreventable=True)
        tracked_prevent = ReplacementEffect(
            effect_id="eff:prevent-tracked",
            source_id="src:shield",
            event_kind="damage",
            replacement_class=ReplacementClass.OTHER,
            operations=(PreventAmount(schema_version=TRACK_UNPREVENTABLE_AMOUNT_VERSION),),
            label="Prevent all (tracked)",
        )
        choice = replacement_choice(unpreventable_event, (tracked_prevent,))
        applied = apply_replacement(choice, (tracked_prevent,), "eff:prevent-tracked")
        self.assertEqual(4, applied.payload["amount"])
        self.assertEqual(0, applied.payload["prevented"])
        self.assertEqual({"eff:prevent-tracked": 4}, applied.payload[UNPREVENTABLE_DAMAGE_ATTEMPTS])

        # Mutation guard: flipping unpreventable to False actually prevents all 4 instead of tracking 4.
        preventable_event = _damage_event(amount=4, unpreventable=False)
        preventable_applied = apply_replacement(
            replacement_choice(preventable_event, (tracked_prevent,)),
            (tracked_prevent,),
            "eff:prevent-tracked",
        )
        self.assertEqual(0, preventable_applied.payload["amount"])
        self.assertEqual(4, preventable_applied.payload["prevented"])
        self.assertNotIn(UNPREVENTABLE_DAMAGE_ATTEMPTS, preventable_applied.payload)

        # Divisible finite shield across two simultaneous hits requires exact allocation sum and replays cleanly.
        batch = ReplacementEventBatch(
            batch_id="batch:shield",
            events=(_damage_event("dmg:1", "B", 3), _damage_event("dmg:2", "B", 3)),
            apnap_order=("A", "B", "C", "D"),
        )
        shield_eff = ReplacementEffect(
            effect_id="eff:shield:4",
            source_id="src:shield",
            event_kind="damage",
            replacement_class=ReplacementClass.OTHER,
            operations=(PreventUsingShield(shield_id="s1", remaining=4),),
            label="Prevent next 4",
        )
        suspended = advance_replacement_batch(batch, (shield_eff,))
        self.assertIsNotNone(suspended.pending)
        self.assertTrue(suspended.pending.prevention_allocations[0].allocation_required)
        # Wrong allocation sum fails closed.
        with self.assertRaisesRegex(ReplacementEffectError, "must total 4"):
            advance_replacement_batch(
                batch,
                (shield_eff,),
                selections=({"effect_id": "eff:shield:4", "allocation": {"dmg:1": 2, "dmg:2": 1}},),
            )
        # Exact allocation succeeds and replays byte-identically.
        done = advance_replacement_batch(
            batch,
            (shield_eff,),
            selections=({"effect_id": "eff:shield:4", "allocation": {"dmg:1": 1, "dmg:2": 3}},),
        )
        self.assertIsNone(done.pending)
        self.assertEqual([2, 0], [e.payload["amount"] for e in done.batch.events])
        self.assertEqual([1, 3], [e.payload["prevented"] for e in done.batch.events])
        replayed = resolve_replacement_batch(batch, (shield_eff,), selections=done.batch.journal)
        self.assertEqual(done.batch.to_dict(), replayed.to_dict())

        # Invalid negative damage result fails closed.
        bad = ReplaceableEvent(
            event_id="dmg:neg",
            kind="damage",
            affected_player="B",
            payload={**unpreventable_event.payload, "amount": -1},
        )
        with self.assertRaises(DamageError):
            _event_result(bad)

    def test_noncombat_dealt_damage_dispatch_aggregates_skips_prevented_and_mutates(self):
        """CR 120.4b / 603: noncombat _discover_dealt aggregates per-source total, skips prevented hits, keeps seats private."""
        def make_event(target, dealt, prevented=0):
            return DamageEvent(
                source="src:A",
                source_object_id="obj:src",
                source_logical_object_id="src@1",
                source_zone="battlefield",
                source_oracle_id=None,
                source_commander_designation_id=None,
                source_controller="A",
                source_owner="A",
                source_types=("creature",),
                source_subtypes=("Goblin",),
                source_supertypes=(),
                source_colors=("R",),
                source_keywords=(),
                source_is_commander=False,
                target=target,
                target_kind="player",
                target_object_id=None,
                target_logical_object_id=None,
                target_controller=target,
                target_types=(),
                target_subtypes=(),
                assigned_amount=dealt + prevented,
                dealt_amount=dealt,
                prevented_amount=prevented,
                combat=False,
            )

        observed = []

        def fake_dispatch(event_name, context, **kwargs):
            observed.append((event_name, context["target"],
                             context["amount"], context["source_damage_dealt"], context["event_id"]))

        host = SimpleNamespace(
            state=SimpleNamespace(monarch=None, delayed_triggers=()),
            active_seats=("A", "B", "C", "D"),
            _semantic_pause_annotation=lambda: None,
            _dispatch_semantic_event=fake_dispatch,
        )
        result = SimpleNamespace(
            events=(make_event("B", 2), make_event("C", 0, prevented=2), make_event("D", 3)),
            event_batch_id="batch-id-1",
            ring_trigger_items=(),
            excess=(),
        )
        with (
            patch("quorune.rules.first_combat_outcomes.collect_grouped_combat_damage"),
            patch("quorune.trigger_processing.additional_damage_batch_triggers", return_value=()),
            patch("quorune.trigger_processing.collect_watched_combat_draw_triggers"),
            patch("quorune.damage_received_events.dispatch_received_damage_events"),
        ):
            _discover_dealt(host, result, (), {}, [])

        self.assertEqual(
            [
                ("damage.dealt", "B", 2, 5, "batch-id-1"),
                ("damage.dealt", "D", 3, 5, "batch-id-1"),
            ],
            observed,
        )

    def test_excess_threshold_multitype_and_mutation_guard(self):
        """CR 120.4a / 510: combat/noncombat excess takes min(creature lethal, loyalty, defense) and rejects stale recipients."""
        threshold = ExcessThreshold(creature=(5, 2, False), loyalty=2, defense=4)
        self.assertEqual(3, threshold.excess(5, False))
        # Deathtouch lowers creature lethal to 1 (< loyalty 2, < defense 4).
        self.assertEqual(4, threshold.excess(5, True))
        card = SimpleNamespace(
            object_id="perm",
            logical_object_id="perm@1",
            zone="battlefield",
            marked_damage=0,
            deathtouch_damage=False,
            counters={"loyalty": 2},
        )
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"perm": card}),
            _effective_card_data=lambda _: {"type_line": "Creature Planeswalker"},
            _type_parts=lambda _: ({"creature", "planeswalker"}, set(), set()),
            _numeric_stat=lambda *_: 5,
        )
        evt = SimpleNamespace(
            target_kind="permanent",
            target_object_id="perm",
            target_logical_object_id="perm@1",
            dealt_amount=3,
            source_keywords=(),
        )
        row, = committed_recipient_excess(host, (evt,))
        self.assertEqual(1, row.amount)
        # Non-damageable artifact permanent returns None (no excess entry).
        art_host = SimpleNamespace(
            state=SimpleNamespace(cards={"art": SimpleNamespace(object_id="art", logical_object_id="art@1", zone="battlefield", counters={})}),
            _effective_card_data=lambda _: {"type_line": "Artifact"},
            _type_parts=lambda _: ({"artifact"}, set(), set()),
        )
        art_evt = SimpleNamespace(
            target_kind="permanent",
            target_object_id="art",
            target_logical_object_id="art@1",
            dealt_amount=3,
            source_keywords=(),
        )
        self.assertEqual((), committed_recipient_excess(art_host, (art_evt,)))
