from __future__ import annotations

"""Focused live conformance tests for CR 702.85a resumable Cascade exile loops.

All test method names use the globally unique ``test_b1f5w2_`` prefix.
"""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.cascade import (
    CASCADE_SEMANTIC_KEY,
    _EXILE_OPERATION,
    _EXILE_RESUME,
    begin_cascade_resolution,
)
from quorune.engine import CommanderEngine as Engine
from quorune.errors import GameRuleError
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement.model import (
    AffectedObject,
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEventBatch,
)
from quorune.replacement.operations import SetField
from quorune.replacement.ordering import (
    ReplacementChoiceRequired,
    advance_replacement_batch,
)
import test_cascade_rules as cascade_cases


def _competing_exile_replacements(
    *,
    event_id: str,
    card,
    chooser: str,
    apnap_order: tuple[str, ...],
    redirect_to: str = "graveyard",
    effect_ids: tuple[str, str] = ("repl:cascade-gy", "repl:cascade-exile"),
    label_first: str = "Exile goes to graveyard instead",
    label_second: str = "Keep in exile",
):
    """Build two competing CR 616 zone-change replacement effects."""
    event = ReplaceableEvent(
        event_id=event_id,
        kind="zone.change",
        affected_player=None,
        affected_object=AffectedObject(
            object_id=card.object_id,
            owner=card.owner,
            controller=card.controller,
        ),
        payload={
            "origin": "library",
            "destination": "exile",
            "object_ref": card.ref,
            "logical_object_id": card.logical_object_id,
        },
    )
    effects = (
        ReplacementEffect(
            effect_id=effect_ids[0],
            source_id="fixture:repl-a",
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            conditions={"destination": {"eq": "exile"}},
            operations=(SetField("destination", redirect_to),),
            optional=False,
            label=label_first,
        ),
        ReplacementEffect(
            effect_id=effect_ids[1],
            source_id="fixture:repl-b",
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            conditions={"destination": {"eq": "exile"}},
            operations=(SetField("destination", "exile"),),
            optional=False,
            label=label_second,
        ),
    )
    batch = ReplacementEventBatch(
        batch_id=f"batch:{event_id}",
        events=(event,),
        apnap_order=apnap_order,
    )
    return batch, effects


def _maybe_pause_or_resolve_move(
    original_move,
    engine,
    object_id: str,
    destination: str,
    *,
    target_object_id: str,
    chooser: str,
    apnap_order: tuple[str, ...],
    redirect_to: str = "graveyard",
    effect_ids: tuple[str, str] = ("repl:cascade-gy", "repl:cascade-exile"),
    recorded_selections: list[tuple] | None = None,
    **kwargs,
):
    if object_id == target_object_id and destination == "exile":
        card = engine.state.cards[object_id]
        selections = tuple(kwargs.get("replacement_selections") or ())
        if recorded_selections is not None:
            recorded_selections.append(selections)
        batch, effects = _competing_exile_replacements(
            event_id=f"evt:cascade:{card.ref}",
            card=card,
            chooser=chooser,
            apnap_order=apnap_order,
            redirect_to=redirect_to,
            effect_ids=effect_ids,
        )
        progress = advance_replacement_batch(batch, effects, selections=selections)
        if progress.pending is not None:
            raise ReplacementChoiceRequired(
                batch=progress.batch,
                effects=effects,
                pending=progress.pending,
            )
        final_dest = progress.batch.events[0].payload["destination"]
        clean_kwargs = dict(kwargs)
        clean_kwargs.pop("replacement_selections", None)
        return original_move(engine, object_id, final_dest, **clean_kwargs)
    return original_move(engine, object_id, destination, **kwargs)


class RulesB1F5W2CascadeResumableTests(unittest.TestCase):
    """CR 702.85a resumable continuation across mid-exile replacement pauses."""

    fixture = cascade_cases.CascadeRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card
    register = fixture.register
    deck_card = staticmethod(fixture.deck_card)
    arrange_library = fixture.arrange_library
    cast_cascade_source = fixture.cast_cascade_source
    begin_top_resolution = staticmethod(fixture.begin_top_resolution)

    def _prepare_three_card_cascade(self, seed: int):
        session = self.session(seed, players=4)
        engine = session.engine
        island = self.deck_card(engine, "A", "Island")
        portal = self.deck_card(engine, "A", "Portal to Phyrexia")
        sol_ring = self.deck_card(engine, "A", "Sol Ring")
        self.arrange_library(
            engine,
            "A",
            (island.printed_name, portal.printed_name, sol_ring.printed_name),
        )
        self.cast_cascade_source(engine, "Maelstrom Colossus", ref=f"w2-src-{seed}")
        trigger = engine.state.stack[-1]
        self.assertEqual(CASCADE_SEMANTIC_KEY, trigger.semantic_key)
        return session, engine, trigger, island, portal, sol_ring

    def test_b1f5w2_replacement_pause_and_resume_mid_cascade_skips_redirected_and_hits_candidate(self):
        session, engine, trigger, island, portal, sol_ring = self._prepare_three_card_cascade(70285951)
        original_move = Engine.move_card
        recorded: list[tuple] = []

        def fake_move(self_engine, object_id, destination, **kwargs):
            return _maybe_pause_or_resolve_move(
                original_move,
                self_engine,
                object_id,
                destination,
                target_object_id=portal.object_id,
                chooser="A",
                apnap_order=tuple(self_engine.seats),
                redirect_to="graveyard",
                recorded_selections=recorded,
                **kwargs,
            )

        with patch.object(Engine, "move_card", new=fake_move):
            self.begin_top_resolution(engine)

            # Paused cleanly right before moving Portal to Phyrexia.
            pending = engine.state.pending_decision
            self.assertIsNotNone(pending)
            self.assertEqual("selection.cascade_action", pending.kind)
            self.assertEqual(["A"], pending.actors)
            self.assertEqual(
                _EXILE_OPERATION,
                pending.continuation["selection"]["operation_id"],
            )
            self.assertIn(_EXILE_RESUME, trigger.context)
            self.assertEqual("exile", engine.state.cards[island.object_id].zone)
            self.assertEqual("library", engine.state.cards[portal.object_id].zone)
            self.assertEqual(portal.object_id, engine.state.players["A"].zones["library"][-1])
            self.assertEqual("library", engine.state.cards[sol_ring.object_id].zone)
            self.assertEqual([()], recorded)

            # Hidden-info projection never leaks object_id / logical_object_id and is actor-scoped.
            projected = StateProjector(self.db, engine.state)._decision("pilot:A")
            self.assertIsNotNone(projected)
            serialized = json.dumps(projected, sort_keys=True)
            self.assertNotIn("object_id", serialized)
            self.assertNotIn("logical_object_id", serialized)
            for seat in ("B", "C", "D"):
                self.assertIsNone(StateProjector(self.db, engine.state)._decision(f"pilot:{seat}"))

            # Cannot re-enter begin_cascade_resolution while paused.
            with self.assertRaises(GameRuleError):
                begin_cascade_resolution(engine, trigger)

            # Choose the replacement that redirects Portal to Phyrexia to the graveyard.
            res = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:cascade-gy"})
            self.assertTrue(res.ok, res.summary)

            # Portal went to graveyard (skipped for eligibility and cleanup); Sol Ring exiled & offered.
            self.assertEqual("graveyard", engine.state.cards[portal.object_id].zone)
            self.assertEqual("exile", engine.state.cards[island.object_id].zone)
            self.assertEqual("exile", engine.state.cards[sol_ring.object_id].zone)
            self.assertNotIn(_EXILE_RESUME, trigger.context)
            self.assertEqual([(), ("repl:cascade-gy",)], recorded)
            self.assertIsNotNone(engine.state.pending_decision)
            self.assertEqual("selection.exile_cast", engine.state.pending_decision.kind)
            self.assertEqual(sol_ring.ref, engine.state.pending_decision.payload_by_actor["A"]["card"])

            # Declining cast bottoms only the actually-exiled cards; Portal stays in graveyard.
            declined = session.act("pilot:A", {"action_id": "decline"})
            self.assertTrue(declined.ok, declined.summary)
            self.assertEqual("graveyard", engine.state.cards[portal.object_id].zone)
            self.assertEqual("library", engine.state.cards[island.object_id].zone)
            self.assertEqual("library", engine.state.cards[sol_ring.object_id].zone)
            self.assertEqual(
                {island.object_id, sol_ring.object_id},
                set(engine.state.players["A"].zones["library"][:2]),
            )

    def test_b1f5w2_multi_step_replacement_on_same_card_accumulates_selections(self):
        session, engine, trigger, island, portal, sol_ring = self._prepare_three_card_cascade(70285952)
        original_move = Engine.move_card
        recorded: list[tuple] = []

        def three_effect_move(self_engine, object_id, destination, **kwargs):
            if object_id == sol_ring.object_id and destination == "exile":
                card = self_engine.state.cards[object_id]
                selections = tuple(kwargs.get("replacement_selections") or ())
                recorded.append(selections)
                event = ReplaceableEvent(
                    event_id="evt:cascade:three-step",
                    kind="zone.change",
                    affected_player=None,
                    affected_object=AffectedObject(
                        object_id=card.object_id,
                        owner=card.owner,
                        controller=card.controller,
                    ),
                    payload={
                        "origin": "library",
                        "destination": "exile",
                        "object_ref": card.ref,
                        "logical_object_id": card.logical_object_id,
                    },
                )
                effects = (
                    ReplacementEffect(
                        effect_id="repl:step-1",
                        source_id="fixture:s1",
                        event_kind="zone.change",
                        replacement_class=ReplacementClass.OTHER,
                        operations=(SetField("destination", "exile"),),
                        optional=False,
                        label="First replacement",
                    ),
                    ReplacementEffect(
                        effect_id="repl:step-2",
                        source_id="fixture:s2",
                        event_kind="zone.change",
                        replacement_class=ReplacementClass.OTHER,
                        operations=(SetField("destination", "exile"),),
                        optional=False,
                        label="Second replacement",
                    ),
                    ReplacementEffect(
                        effect_id="repl:step-3",
                        source_id="fixture:s3",
                        event_kind="zone.change",
                        replacement_class=ReplacementClass.OTHER,
                        operations=(SetField("destination", "exile"),),
                        optional=False,
                        label="Third replacement",
                    ),
                )
                batch = ReplacementEventBatch(
                    batch_id="batch:three-step",
                    events=(event,),
                    apnap_order=tuple(self_engine.seats),
                )
                progress = advance_replacement_batch(batch, effects, selections=selections)
                if progress.pending is not None:
                    raise ReplacementChoiceRequired(
                        batch=progress.batch,
                        effects=effects,
                        pending=progress.pending,
                    )
                clean_kwargs = dict(kwargs)
                clean_kwargs.pop("replacement_selections", None)
                return original_move(self_engine, object_id, "exile", **clean_kwargs)
            return original_move(self_engine, object_id, destination, **kwargs)

        with patch.object(Engine, "move_card", new=three_effect_move):
            self.begin_top_resolution(engine)
            self.assertEqual("selection.cascade_action", engine.state.pending_decision.kind)
            self.assertEqual([()], recorded)
            self.assertEqual("exile", engine.state.cards[island.object_id].zone)
            self.assertEqual("exile", engine.state.cards[portal.object_id].zone)

            first = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:step-1"})
            self.assertTrue(first.ok, first.summary)
            # Second choice still required on the exact same top card.
            self.assertEqual("selection.cascade_action", engine.state.pending_decision.kind)
            self.assertEqual("library", engine.state.cards[sol_ring.object_id].zone)
            self.assertEqual([(), ("repl:step-1",)], recorded)

            second = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:step-2"})
            self.assertTrue(second.ok, second.summary)
            self.assertEqual([(), ("repl:step-1",), ("repl:step-1", "repl:step-2")], recorded)
            self.assertNotIn(_EXILE_RESUME, trigger.context)
            self.assertEqual("exile", engine.state.cards[sol_ring.object_id].zone)
            self.assertEqual("selection.exile_cast", engine.state.pending_decision.kind)
            self.assertEqual(sol_ring.ref, engine.state.pending_decision.payload_by_actor["A"]["card"])

    def test_b1f5w2_invalid_replacement_and_changed_top_card_roll_back_cleanly(self):
        session, engine, trigger, island, portal, _sol_ring = self._prepare_three_card_cascade(70285953)
        original_move = Engine.move_card

        def fake_move(self_engine, object_id, destination, **kwargs):
            return _maybe_pause_or_resolve_move(
                original_move,
                self_engine,
                object_id,
                destination,
                target_object_id=portal.object_id,
                chooser="A",
                apnap_order=tuple(self_engine.seats),
                **kwargs,
            )

        with patch.object(Engine, "move_card", new=fake_move):
            self.begin_top_resolution(engine)
            paused_hash = authoritative_state_hash(engine.state)

            # Invalid replacement effect ID rolls back completely.
            bad = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:does-not-exist"})
            self.assertFalse(bad.ok)
            self.assertEqual(paused_hash, authoritative_state_hash(engine.state))

            # Non-chooser seat cannot answer the replacement prompt.
            wrong_seat = session.act("pilot:B", {"action_id": "choose", "replacement": "repl:cascade-gy"})
            self.assertFalse(wrong_seat.ok)
            self.assertEqual(paused_hash, authoritative_state_hash(engine.state))

            # Mutating the top card invalidates the continuation safely.
            saved_library = list(engine.state.players["A"].zones["library"])
            saved_ctx = dict(trigger.context)
            other = self.deck_card(engine, "A", "Sol Ring")
            engine.state.players["A"].zones["library"].remove(other.object_id)
            engine.state.players["A"].zones["library"].append(other.object_id)
            changed_top_hash = authoritative_state_hash(engine.state)
            stale = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:cascade-gy"})
            self.assertFalse(stale.ok)
            self.assertEqual(changed_top_hash, authoritative_state_hash(engine.state))

            # Restore library and verify tampered resume fingerprint fails closed too.
            # Re-fetch trigger from engine.state.stack after transaction rollback.
            engine.state.players["A"].zones["library"] = saved_library
            trigger = engine.state.stack[-1]
            trigger.context[_EXILE_RESUME] = "0" * 64
            tampered_hash = authoritative_state_hash(engine.state)
            tampered = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:cascade-gy"})
            self.assertFalse(tampered.ok)
            self.assertEqual(tampered_hash, authoritative_state_hash(engine.state))

            # Restore exact fingerprint and confirm the original choice still succeeds cleanly.
            trigger = engine.state.stack[-1]
            trigger.context = saved_ctx
            self.assertEqual("exile", engine.state.cards[island.object_id].zone)
            ok = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:cascade-gy"})
            self.assertTrue(ok.ok, ok.summary)
            self.assertEqual("graveyard", engine.state.cards[portal.object_id].zone)
            self.assertEqual("selection.exile_cast", engine.state.pending_decision.kind)

    def test_b1f5w2_empty_library_and_exhaustion_after_pause(self):
        # Case 1: Empty library at start of resolution resolves cleanly.
        session = self.session(70285954, players=4)
        engine = session.engine
        for object_id in list(engine.state.players["A"].zones["library"]):
            engine.move_card(object_id, "outside", log=False)
        self.cast_cascade_source(engine, "Maelstrom Colossus", ref="w2-empty-src")
        self.begin_top_resolution(engine)
        self.assertIsNone(engine.state.pending_decision)
        self.assertFalse(any(item.semantic_key == CASCADE_SEMANTIC_KEY for item in engine.state.stack))
        resolved = next(event for event in reversed(engine.state.events) if event.code == "cascade.resolve")
        self.assertEqual("no_candidate", resolved.details["outcome"])

        # Case 2: Single-card library pauses on replacement, redirects to graveyard -> empty exhaustion.
        session2 = self.session(70285955, players=4)
        engine2 = session2.engine
        portal = self.deck_card(engine2, "A", "Portal to Phyrexia")
        for object_id in list(engine2.state.players["A"].zones["library"]):
            if object_id != portal.object_id:
                engine2.move_card(object_id, "outside", log=False)
        self.cast_cascade_source(engine2, "Maelstrom Colossus", ref="w2-one-src")
        trigger2 = engine2.state.stack[-1]
        original_move = Engine.move_card

        def fake_move(self_engine, object_id, destination, **kwargs):
            return _maybe_pause_or_resolve_move(
                original_move,
                self_engine,
                object_id,
                destination,
                target_object_id=portal.object_id,
                chooser="A",
                apnap_order=tuple(self_engine.seats),
                redirect_to="graveyard",
                **kwargs,
            )

        with patch.object(Engine, "move_card", new=fake_move):
            self.begin_top_resolution(engine2)
            self.assertEqual("selection.cascade_action", engine2.state.pending_decision.kind)
            res = session2.act("pilot:A", {"action_id": "choose", "replacement": "repl:cascade-gy"})
            self.assertTrue(res.ok, res.summary)
            self.assertIsNotNone(engine2.state.pending_decision)
            self.assertEqual("priority", engine2.state.pending_decision.kind)
            self.assertEqual(["A"], engine2.state.pending_decision.actors)
            self.assertFalse(any(item.semantic_key == CASCADE_SEMANTIC_KEY for item in engine2.state.stack))
            self.assertNotIn(_EXILE_RESUME, trigger2.context)
            self.assertEqual([], engine2.state.players["A"].zones["library"])
            self.assertEqual("graveyard", engine2.state.cards[portal.object_id].zone)
            resolved2 = next(event for event in reversed(engine2.state.events) if event.code == "cascade.resolve")
            self.assertEqual("no_candidate", resolved2.details["outcome"])

    def test_b1f5w2_prohibited_top_card_stops_loop_without_hanging(self):
        session, engine, _trigger, island, portal, _sol_ring = self._prepare_three_card_cascade(70285956)
        original_move = Engine.move_card

        def block_portal(self_engine, object_id, destination, **kwargs):
            if object_id == portal.object_id and destination == "exile":
                return self_engine.state.cards[object_id]
            return original_move(self_engine, object_id, destination, **kwargs)

        with patch.object(Engine, "move_card", new=block_portal):
            self.begin_top_resolution(engine)

        self.assertIsNone(engine.state.pending_decision)
        self.assertEqual("library", engine.state.cards[portal.object_id].zone)
        self.assertEqual(portal.object_id, engine.state.players["A"].zones["library"][-1])
        self.assertEqual("library", engine.state.cards[island.object_id].zone)
        resolved = next(event for event in reversed(engine.state.events) if event.code == "cascade.resolve")
        self.assertEqual("no_candidate", resolved.details["outcome"])

    def test_b1f5w2_replay_determinism_across_replacement_pause_and_resume(self):
        session, engine, _trigger, island, portal, sol_ring = self._prepare_three_card_cascade(70285957)
        original_move = Engine.move_card

        def fake_move(self_engine, object_id, destination, **kwargs):
            return _maybe_pause_or_resolve_move(
                original_move,
                self_engine,
                object_id,
                destination,
                target_object_id=portal.object_id,
                chooser="A",
                apnap_order=tuple(self_engine.seats),
                redirect_to="graveyard",
                **kwargs,
            )

        with patch.object(Engine, "move_card", new=fake_move):
            self.begin_top_resolution(engine)
            self.assertEqual("selection.cascade_action", engine.state.pending_decision.kind)
            session.initial_checkpoint = checkpoint_envelope(engine.state)
            session.commands.clear()
            session.decisions.clear()

            chosen = session.act("pilot:A", {"action_id": "choose", "replacement": "repl:cascade-gy"})
            self.assertTrue(chosen.ok, chosen.summary)
            declined = session.act("pilot:A", {"action_id": "decline"})
            self.assertTrue(declined.ok, declined.summary)
            expected_hash = authoritative_state_hash(engine.state)
            self.assertEqual("graveyard", engine.state.cards[portal.object_id].zone)
            self.assertEqual("library", engine.state.cards[island.object_id].zone)
            self.assertEqual("library", engine.state.cards[sol_ring.object_id].zone)

            with tempfile.TemporaryDirectory() as directory:
                record_dir = Path(directory) / "cascade-resumable-replay"
                session.save(record_dir)
                replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(expected_hash, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
