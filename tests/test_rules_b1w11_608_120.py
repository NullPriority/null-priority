from __future__ import annotations

import copy
import unittest

from common import keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.model import CardInstance, DelayedTrigger, GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules.damage_snapshots import source_snapshot
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT
from quorune.selection.apnap import (
    RESOLVED_RELATIVE_ORDER_CONTEXT,
    AffectedActionSubject,
    read_resolved_relative_action_order,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.trigger_batches import (
    PendingTriggerBatch,
    TriggerControllerGroup,
    TriggerOccurrence,
)
from quorune.zone_transitions import ZoneTransitionOwner
from native_database_fixture import native_database_teardown


class B1w11Rules608And120Tests(unittest.TestCase):
    """B1w11 conformance tests for CR 608.2d, 608.2f, and CR 120.1/120.2/120.2b."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int, *, players: int = 3):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        return session, engine

    def put_battlefield_creature(self, engine, owner: str, *, ref: str) -> CardInstance:
        for card in engine.state.cards.values():
            if (
                card.owner == owner
                and not card.is_commander
                and card.zone != "battlefield"
                and "creature" in str(engine._effective_card_data(card).get("type_line") or "").casefold()
            ):
                engine._remove_from_zone(card)
                engine._reset_zone_change(card, "battlefield")
                card.zone = "battlefield"
                card.controller = owner
                card.ref = ref
                card.known_to = list(engine.seats)
                card.revealed_to = list(engine.seats)
                engine.state.players[owner].zones["battlefield"].append(card.object_id)
                return card
        raise AssertionError(f"No creature found for seat {owner}")

    def test_b1w11_608_2f_relative_order_persists_on_stack_item_and_replays(self) -> None:
        session, engine = self.make_engine(6081101, players=3)
        engine.state.active_player = "B"
        self.assertEqual(["B", "C", "A"], engine.apnap_order())

        b1 = self.put_battlefield_creature(engine, "B", ref="b1w11-b1")
        b2 = self.put_battlefield_creature(engine, "B", ref="b1w11-b2")
        c1 = self.put_battlefield_creature(engine, "C", ref="b1w11-c1")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-b1w11-rel"),
            ref="S-b1w11-rel",
            kind="spell",
            controller="A",
            label="Test Order Spell",
            card_object_id=None,
            default_destination="graveyard",
            visibility=list(engine.seats),
            context={"dynamic_effects": [], "currently_resolving": True},
        )
        engine.state.stack.append(item)

        subjects = (
            AffectedActionSubject(ref=b1.ref, affected_player="B", kind="object"),
            AffectedActionSubject(ref=b2.ref, affected_player="B", kind="object"),
            AffectedActionSubject(ref="player:B", affected_player="B", kind="player"),
            AffectedActionSubject(ref=c1.ref, affected_player="C", kind="object"),
        )
        paused = engine._issue_relative_order_choice(
            resolving_controller="A",
            subjects=subjects,
            continuation={
                "stack_ref": item.ref,
                "effects": [],
                "destination": "graveyard",
                "note": "CR 608.2f persist order",
            },
        )
        self.assertIsNone(paused)
        self.assertIsNone(read_resolved_relative_action_order(item))

        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        decision.responses["A"] = {"order": ["player:B", b2.ref, b1.ref]}
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None

        resolved = engine._complete_relative_order_choice(decision)
        expected_refs = ["player:B", b2.ref, b1.ref, c1.ref]
        self.assertIsNotNone(resolved)
        self.assertEqual(expected_refs, [entry.ref for entry in resolved])

        persisted = read_resolved_relative_action_order(item)
        self.assertIsNotNone(persisted)
        self.assertEqual(expected_refs, [entry.ref for entry in persisted])
        self.assertIn(RESOLVED_RELATIVE_ORDER_CONTEXT, item.context)

        # Replay determinism: GameState round-trip preserves exact hash and order.
        expected_hash = authoritative_state_hash(session.state)
        reloaded = GameState.from_dict(copy.deepcopy(session.state.to_dict()))
        self.assertEqual(expected_hash, authoritative_state_hash(reloaded))
        reloaded_item = next(x for x in reloaded.stack if x.ref == item.ref)
        self.assertEqual(
            expected_refs,
            [entry.ref for entry in read_resolved_relative_action_order(reloaded_item)],
        )

    def test_b1w11_608_2f_read_resolved_relative_order_rejects_malformed_or_duplicate(self) -> None:
        _, engine = self.make_engine(6081102, players=2)
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-b1w11-bad"),
            ref="S-b1w11-bad",
            kind="spell",
            controller="A",
            label="Bad Order",
            context={},
        )
        self.assertIsNone(read_resolved_relative_action_order(item))

        for bad in (
            "not-a-sequence",
            [{"ref": "x", "affected_player": "A", "kind": "object"}, {"ref": "x", "affected_player": "B", "kind": "object"}],
            [{"ref": "", "affected_player": "A", "kind": "object"}],
        ):
            item.context[RESOLVED_RELATIVE_ORDER_CONTEXT] = bad
            with self.subTest(bad=bad), self.assertRaises(GameRuleError):
                read_resolved_relative_action_order(item)

    def test_b1w11_608_2d_untargeted_distribution_caps_and_minimum_one(self) -> None:
        _, engine = self.make_engine(6081103, players=2)
        choice = engine._build_untargeted_distribution_choice(
            "damage",
            total=4,
            legal_recipients=("r1", "r2", "r3"),
            exact_total=True,
            minimum_each=1,
            recipient_limits={"r1": 2, "r2": 2, "r3": 0},
        )
        self.assertIsNotNone(choice)
        self.assertEqual(("r1", "r2"), choice.legal_refs)
        self.assertEqual(4, choice.exact_total)

        valid = engine._validate_untargeted_distribution(
            {"r2": 2, "r1": 2},
            total=4,
            legal_recipients=("r1", "r2", "r3"),
            exact_total=True,
            minimum_each=1,
            recipient_limits={"r1": 2, "r2": 2, "r3": 0},
        )
        self.assertEqual({"r1": 2, "r2": 2}, valid)

        for bad in (
            {"r1": 3, "r2": 1},
            {"r1": 2, "r2": 2, "r3": 0},
            {"r1": True, "r2": 3},
            {"r1": 2.0, "r2": 2},
            {"r1": 2, "r2": 1},
            {"illegal": 4},
        ):
            with self.subTest(bad=bad), self.assertRaises(SemanticChoiceError):
                engine._validate_untargeted_distribution(
                    bad,
                    total=4,
                    legal_recipients=("r1", "r2", "r3"),
                    exact_total=True,
                    minimum_each=1,
                    recipient_limits={"r1": 2, "r2": 2, "r3": 0},
                )

    def test_b1w11_120_source_snapshot_stack_card_incarnation_check_and_lki(self) -> None:
        _, engine = self.make_engine(1201101, players=2)
        spell_card = self.put_battlefield_creature(engine, "A", ref="b1w11-spell-card")
        orig_logical = spell_card.logical_object_id
        spell_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-b1w11-inc"),
            ref="S-b1w11-inc",
            kind="spell",
            controller="A",
            label="Incarnation Check",
            card_object_id=spell_card.object_id,
            context={"source_logical_object_id": orig_logical},
        )
        engine.state.stack.append(spell_item)

        initial = source_snapshot(engine, spell_item.ref, controller="A")
        self.assertTrue(initial.characteristics_known)
        self.assertEqual(orig_logical, initial.logical_object_id)

        # Blink the card -> new logical_object_id.
        moves = ZoneTransitionOwner(engine)
        moves.move_card(spell_card.object_id, "exile")
        moves.move_card(spell_card.object_id, "battlefield", controller="A")
        self.assertNotEqual(orig_logical, engine.state.cards[spell_card.object_id].logical_object_id)

        # Without LKI snapshot, must NOT bind the new incarnation.
        stale = source_snapshot(engine, spell_item.ref, controller="A")
        self.assertFalse(stale.characteristics_known)
        self.assertEqual(f"unrepresented:{spell_item.ref}", stale.object_id)

        # With captured SOURCE_DAMAGE_CONTEXT LKI, returns original snapshot.
        spell_item.context[SOURCE_DAMAGE_CONTEXT] = initial.to_dict()
        recovered = source_snapshot(engine, spell_item.ref, controller="A")
        self.assertTrue(recovered.characteristics_known)
        self.assertEqual(orig_logical, recovered.logical_object_id)

    def test_b1w11_120_source_snapshot_resolves_pending_trigger_batch_and_hides_face_down(self) -> None:
        _, engine = self.make_engine(1201102, players=2)
        source = self.put_battlefield_creature(engine, "A", ref="b1w11-pend-src")
        source.face_down = True
        orig_logical = source.logical_object_id

        occ = TriggerOccurrence.from_dict(
            {
                "stack_id": engine._stable_runtime_id("stack", "T-b1w11-pend"),
                "ref": "T-b1w11-pend",
                "kind": "triggered_ability",
                "controller": "A",
                "label": "Pending Trigger",
                "source_object_id": source.object_id,
                "context": {"source_logical_object_id": orig_logical},
            }
        )
        batch = PendingTriggerBatch(
            batch_id="batch-b1w11-1",
            ref="batch:b1w11-1",
            apnap_order=("A", "B"),
            groups=(TriggerControllerGroup(controller="A", items=(occ,)),),
            turn_sequence=engine.state.turn_sequence,
            priority_epoch=0,
        )
        engine.state.pending_trigger_batches.append(batch)

        snap = source_snapshot(engine, occ.ref, controller="A")
        self.assertTrue(snap.characteristics_known)
        self.assertEqual(source.object_id, snap.object_id)
        self.assertEqual(orig_logical, snap.logical_object_id)
        self.assertIsNone(snap.oracle_id)  # CR 708 face-down redaction

        # After blink without LKI, pending occurrence does not leak new incarnation.
        moves = ZoneTransitionOwner(engine)
        moves.move_card(source.object_id, "exile")
        moves.move_card(source.object_id, "battlefield", controller="A")
        stale = source_snapshot(engine, occ.ref, controller="A")
        self.assertFalse(stale.characteristics_known)
        self.assertEqual(f"unrepresented:{occ.ref}", stale.object_id)

        # With FrozenMap SOURCE_DAMAGE_CONTEXT LKI, resolves cleanly.
        occ_lki = TriggerOccurrence.from_dict(
            {
                "stack_id": engine._stable_runtime_id("stack", "T-b1w11-pend-lki"),
                "ref": "T-b1w11-pend-lki",
                "kind": "triggered_ability",
                "controller": "A",
                "label": "Pending Trigger LKI",
                "source_object_id": source.object_id,
                "context": {
                    "source_logical_object_id": orig_logical,
                    SOURCE_DAMAGE_CONTEXT: snap.to_dict(),
                },
            }
        )
        self.assertIsInstance(occ_lki.payload["context"][SOURCE_DAMAGE_CONTEXT], FrozenMap)
        engine.state.pending_trigger_batches[0] = PendingTriggerBatch(
            batch_id="batch-b1w11-2",
            ref="batch:b1w11-2",
            apnap_order=("A", "B"),
            groups=(TriggerControllerGroup(controller="A", items=(occ_lki,)),),
            turn_sequence=engine.state.turn_sequence,
            priority_epoch=0,
        )
        recovered = source_snapshot(engine, occ_lki.ref, controller="A")
        self.assertTrue(recovered.characteristics_known)
        self.assertEqual(orig_logical, recovered.logical_object_id)
        self.assertIsNone(recovered.oracle_id)

    def test_b1w11_120_source_snapshot_resolves_active_delayed_trigger_and_skips_inactive(self) -> None:
        _, engine = self.make_engine(1201103, players=2)
        source = self.put_battlefield_creature(engine, "A", ref="b1w11-delay-src")
        source.face_down = True
        orig_logical = source.logical_object_id

        delayed = DelayedTrigger(
            trigger_id="dt-b1w11-1",
            ref="DT-b1w11-1",
            controller="A",
            label="Delayed Damage",
            source_object_id=source.object_id,
            source_logical_object_id=orig_logical,
            event_kind="step.begin",
            condition={},
            stack_template={"context": {"source_logical_object_id": orig_logical}},
            active=True,
        )
        engine.state.delayed_triggers.append(delayed)

        live_snap = source_snapshot(engine, delayed.ref, controller="A")
        self.assertTrue(live_snap.characteristics_known)
        self.assertEqual(source.object_id, live_snap.object_id)
        self.assertEqual(orig_logical, live_snap.logical_object_id)
        self.assertIsNone(live_snap.oracle_id)

        # Inactive delayed trigger is skipped and falls back to unrepresented:.
        delayed.active = False
        inactive_snap = source_snapshot(engine, delayed.ref, controller="A")
        self.assertFalse(inactive_snap.characteristics_known)
        self.assertEqual(f"unrepresented:{delayed.ref}", inactive_snap.object_id)

        # Active delayed trigger after blink uses captured SOURCE_DAMAGE_CONTEXT LKI.
        delayed.active = True
        delayed.stack_template["context"][SOURCE_DAMAGE_CONTEXT] = live_snap.to_dict()
        moves = ZoneTransitionOwner(engine)
        moves.move_card(source.object_id, "exile")
        moves.move_card(source.object_id, "battlefield", controller="A")
        lki_snap = source_snapshot(engine, delayed.ref, controller="A")
        self.assertTrue(lki_snap.characteristics_known)
        self.assertEqual(orig_logical, lki_snap.logical_object_id)
        self.assertIsNone(lki_snap.oracle_id)

        # Completely missing raw ref preserves unrepresented: compatibility fallback.
        missing = source_snapshot(engine, "b1w11-missing-raw-ref", controller="A")
        self.assertFalse(missing.characteristics_known)
        self.assertEqual("unrepresented:b1w11-missing-raw-ref", missing.object_id)


if __name__ == "__main__":
    unittest.main()
