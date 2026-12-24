"""November 2026 alternate-form controls. No admission or review claims."""

import scenario_protocol_fixture as scenario
import json
from types import SimpleNamespace
import unittest

from quorune.read_ahead import saga_chapter_line, saga_chapter_numbers
from quorune.record import authoritative_state_hash
from quorune.rules.copied_flip_faces import (
    CopiedFlipFaces,
    current_flip_copy_values,
    current_flipped_status,
)
from quorune.saga_progression import (
    SagaProgressionError,
    dispatch_saga_chapters,
    dispatch_saga_entry_chapters,
)
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.entry_designations import resolve_entry_card_name
from quorune.entry_results import record_temporary_copy
from quorune.permanent_transform import commit_source_flip
from quorune.carddb_characteristics import library_card_rules_names
import test_activated_self_transform as transform_fixture
import test_persistent_public_copy as copy_fixture
import test_morph_rules as morph_fixture
import test_saga_counter_progression as saga_fixture
import test_layer_boundaries as layer_fixture


class AlternateFormControls(unittest.TestCase):
    def isolated_fixture(self, base):
        # Avoid changing the fixture class's own DB and prepared rules when
        # both suites are loaded in the same process.
        class Fixture(base):
            pass

        fixture = Fixture()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        return fixture

    def test_two_distinguishable_morphs_and_only_permanent_turn_up(self):
        """708.1, 708.2a-b, 708.6-7. Only the chosen battlefield object turns up."""
        fixture = self.isolated_fixture(morph_fixture.FixedManaMorphRuntimeTests)
        session = fixture.session(708061, players=4)
        engine = session.engine
        left, right = (
            fixture.add_card(session, name="Lumithread Field", ref=ref)
            for ref in ("MASK1", "MASK2")
        )
        engine.state.players["B"].mana_pool.update({"W": 1, "C": 7})
        fixture.prepare_priority(session)
        fixture.cast_face_down(session, left, method="morph")
        fixture.prepare_priority(session)
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": f"cast-morph:{right.ref}"})
        self.assertEqual("stack", right.zone)
        self.assertTrue(right.face_down)
        before = authoritative_state_hash(engine.state)
        turn = f"turn-face-up:{right.ref}"
        self.assertNotIn(turn, {a["id"] for a in engine._priority_action_hints("B")["actions"]})
        self.assertFalse(session.act("pilot:B", {"action_id": turn}).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        # A failed command may have restored a checkpoint with fresh card instances.
        left, right = (engine.state.cards[c.object_id] for c in (left, right))
        fixture.resolve_spell_with_passes(session, right)
        self.assertNotEqual(left.ref, right.ref)
        field = engine.state.players["B"].zones["battlefield"]
        self.assertLess(field.index(left.object_id), field.index(right.object_id))
        for card in (left, right):
            values = engine._copyable_characteristics(card)
            self.assertEqual(
                ("", "Creature", "", "2", "2"),
                tuple(values[key] for key in ("name", "type_line", "mana_cost", "power", "toughness")),
            )
            self.assertFalse(values.get("oracle_text"))
        owner = ZoneTransitionOwner(engine)
        before = authoritative_state_hash(engine.state)
        snapshot = engine._copyable_characteristics(left)
        self.assertFalse(owner.turn_face_down(left))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(snapshot, engine._copyable_characteristics(left))
        for seat in "ACD":
            state = json.dumps(session.packet(f"pilot:{seat}", full=True)["state"])
            self.assertIn(left.ref, state)
            self.assertIn(right.ref, state)
            self.assertNotIn(right.printed_name, state)
        fixture.prepare_priority(session)
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": turn})
        self.assertTrue(left.face_down)
        self.assertFalse(right.face_down)
        self.assertEqual("Lumithread Field", engine._effective_card_data(right)["name"])
        self.assertTrue(owner.turn_face_down(right))
        self.assertEqual(snapshot, engine._copyable_characteristics(right))
        self.assertFalse(owner.turn_face_down(right))
        self.assertEqual(snapshot, engine._copyable_characteristics(right))

    def test_flip_descriptor_zone_status_and_characteristics(self):
        """710.1a-c, 710.2-3. A tapped copied model still uses its receiver's status."""
        shared = {"mana_cost": "{2}{W}", "colors": ["W"]}
        top = dict(shared, name="First", oracle_text="Flying", type_line="Creature — Bird",
                   power="1", toughness="2")
        bottom = dict(shared, name="Second", oracle_text="Vigilance",
                      type_line="Legendary Creature — Spirit", power="3", toughness="4")
        faces = CopiedFlipFaces(top, bottom)
        host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=lambda _: None))
        for zone in ("battlefield", "hand", "graveyard", "library", "stack", "command", "exile"):
            for tapped in (False, True):
                for status in (True, False, None):
                    with self.subTest(zone=zone, tapped=tapped, status=status):
                        card = SimpleNamespace(
                            zone=zone, tapped=tapped, oracle_id="copy",
                            annotations={} if status is None else {"flipped": status},
                        )
                        expected = zone == "battlefield" and status is True
                        self.assertIs(current_flipped_status(host, card), expected)
                        values = current_flip_copy_values(card, faces.current_values(flipped=False))
                        self.assertEqual(bottom if expected else top, {k: values[k] for k in top})
        for changes in ({"colors": ["R"]}, {"mana_cost": "{W}"}, {"name": "First"}):
            with self.assertRaises(ValueError):
                CopiedFlipFaces(top, {**bottom, **changes})
        with self.assertRaises(ValueError):
            faces.face(flipped=1)

    def test_chapter_symbols_expand_and_leave_other_abilities_independent(self):
        """715.1a, 715.2a and 715.2c. Ordinary keywords remain outside expansion."""
        body = "Draw a card."
        combined = saga_chapter_line(f"I, III — {body}")
        separate = [saga_chapter_line(f"{s} — {body}") for s in ("I", "III")]
        self.assertEqual((1, 3), combined.chapters)
        self.assertEqual([(1, body), (3, body)], [(n, combined.body) for n in combined.chapters])
        self.assertEqual(
            [(n, combined.body) for n in combined.chapters],
            [(n, line.body) for line in separate for n in line.chapters],
        )
        self.assertEqual((1, 2, 3, 4), saga_chapter_numbers([
            f"I, III — {body}", "II — Gain 2 life.", "IV — Draw two cards.", "Vigilance",
        ]))
        for malformed in ("Vigilance", "IIII — Draw.", "I, I — Draw.", "II — "):
            self.assertIsNone(saga_chapter_line(malformed))

    def test_hidden_copy_keeps_latest_model_under_the_status_layer(self):
        # CR 708.10 at the characteristic boundary only. This does not
        # authorize a turn-up payment on a previously copied permanent.
        fixture = layer_fixture.LayerBoundaryTests()
        near = layer_fixture.effect("near", "1a", 1, "copy_values", {"name": "Earlier"})
        far = layer_fixture.effect("far", "1a", 2, "copy_values", {"name": "Later"})
        hidden = layer_fixture.effect("hidden", "1b", 3, "face_down", {})
        for plan, expected in (((near,), "Earlier"), ((far, near), "Later")):
            concealed = fixture.evaluate((*plan, hidden)).characteristics
            self.assertEqual("", concealed["name"])
            self.assertEqual((2, 2), (concealed["power"], concealed["toughness"]))
            self.assertNotIn(expected, repr(concealed))
            revealed = fixture.evaluate(plan).characteristics
            self.assertEqual(expected, revealed["copiable_values"]["name"])
            self.assertEqual(expected, revealed["name"])

    def test_lore_thresholds_across_entry_and_existing_saga(self):
        """715.2, 715.2b-c. Shared chapter text produces separate crossed triggers."""
        fixture = self.isolated_fixture(saga_fixture.SagaCounterProgressionTests)
        session = fixture.session(715020, players=4)
        engine = session.engine
        record = fixture.register_ordinary_saga_chapters(engine)
        saga = fixture.add_saga(
            engine, seat="B", ref="ordinary-saga-b", zone="battlefield",
            oracle_id=record.oracle_id,
        )

        def events(after, *, before=None, chosen=None):
            saga.counters["lore"] = after
            batch = []
            if before is None:
                dispatch_saga_entry_chapters(
                    engine, saga, read_ahead_chapter=chosen, trigger_batch=batch,
                )
            else:
                dispatch_saga_chapters(engine, saga, previous_lore=before, trigger_batch=batch)
            self.assertTrue(all(item.source_object_id == saga.object_id for item in batch))
            return [engine.semantics.get(item.semantic_key).event for item in batch]

        all_three = ["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"]
        for after in (0, 1, 2, 3, 8):
            with self.subTest(after=after):
                self.assertEqual(all_three[:after], events(after))
                self.assertEqual(all_three[:after], events(after, before=0))
                self.assertEqual([], events(after, before=after))
                expected = [all_three[after - 1]] if 1 <= after <= 3 else []
                self.assertEqual(expected, events(after, chosen=1))
        self.assertEqual(all_three[1:], events(3, before=1))
        self.assertEqual(all_three[2:], events(4, before=2))
        for after in (True, "2", -1, 1.5):
            for kwargs in ({"before": 0}, {"chosen": 1}):
                with self.subTest(after=after, kwargs=kwargs), self.assertRaises(SagaProgressionError):
                    events(after, **kwargs)
        with self.assertRaises(SagaProgressionError):
            events(1, before=2)
        saga.counters["lore"] = 2
        batch = []
        before = authoritative_state_hash(engine.state)
        for bad in (True, False, "yes", 0, -1, 1.5):
            with self.subTest(chapter=bad), self.assertRaises(SagaProgressionError):
                dispatch_saga_entry_chapters(
                    engine, saga, read_ahead_chapter=bad, trigger_batch=batch,
                )
        for bad in (True, "yes", None, -1, 1.5):
            with self.subTest(previous=bad), self.assertRaises(SagaProgressionError):
                dispatch_saga_chapters(
                    engine, saga, previous_lore=bad, trigger_batch=batch,
                )
        # Entry-only choices cannot be combined with an existing lore count.
        from inspect import signature

        with self.assertRaisesRegex(TypeError, "read_ahead_chapter"):
            signature(dispatch_saga_chapters).bind(
                engine, saga, previous_lore=1, trigger_batch=batch, read_ahead_chapter=1,
            )
        self.assertEqual([], batch)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        saga.phased_out = True
        self.assertEqual([], events(3))
        self.assertEqual([], events(3, chosen=1))

    def test_live_copy_under_mask_and_reveal_on_same_incarnation(self):
        fixture = self.isolated_fixture(morph_fixture.FixedManaMorphRuntimeTests)
        game = fixture.session(708010, players=4)
        engine = game.engine
        receiver = fixture.add_card(
            game, name="Brine Elemental", ref="RECEIVER", zone="battlefield",
        )
        model = fixture.add_card(
            game, name="Lumithread Field", ref="MODEL", zone="battlefield",
        )
        owner = ZoneTransitionOwner(engine)
        receiver.zone_timestamp = engine.state.timestamp_sequence
        original = receiver.logical_object_id
        self.assertTrue(owner.turn_face_down(receiver))
        down = engine._copyable_characteristics(receiver)
        values = engine._copyable_characteristics(model)
        record_temporary_copy(receiver, values)
        self.assertEqual(down, engine._copyable_characteristics(receiver))
        self.assertEqual("", engine._effective_card_data(receiver)["name"])
        self.assertFalse(owner.turn_face_down(receiver))
        self.assertEqual(values["name"], receiver.annotations["copy_overrides"]["name"])
        # This is a status transition invoked after permission has been
        # established, not an assertion that the original morph cost is legal.
        from quorune.semantic_runtime import SemanticNodeError

        before_turn = authoritative_state_hash(engine.state)
        with self.assertRaises(SemanticNodeError):
            owner.turn_face_up(receiver, viewers=tuple(engine.seats), copy_selections=("unoffered",))
        self.assertEqual(before_turn, authoritative_state_hash(engine.state))
        self.assertTrue(owner.turn_face_up(receiver, viewers=tuple(engine.seats)))
        self.assertFalse(receiver.face_down)
        self.assertEqual(original, receiver.logical_object_id)
        self.assertEqual("Lumithread Field", engine._effective_card_data(receiver)["name"])
        self.assertEqual("Lumithread Field", engine._copyable_characteristics(receiver)["name"])
        self.assertEqual("Brine Elemental", receiver.printed_name)
        from quorune.entry_results import expire_copy_scope
        from quorune.replacement.face_status_copy import CopyExpiry

        expire_copy_scope(receiver, CopyExpiry.END_OF_TURN)
        self.assertEqual("Brine Elemental", engine._effective_card_data(receiver)["name"])
        self.assertEqual(original, receiver.logical_object_id)

    def test_flip_one_way_then_new_zone_loses_status(self):
        """710.1-5. Name choice is distinct from the current in-zone characteristics."""
        fixture = self.isolated_fixture(transform_fixture.TriggeredTransformRuntimeTests)
        game = fixture.session(7100401)
        engine = game.engine
        front = "Faithful Squire"
        alternative = "Kaiso, Memory of Loyalty"
        card = fixture.add(engine, f"{front} // {alternative}")
        record = engine.card_record(card)
        self.assertEqual((front,), library_card_rules_names(record))
        from dataclasses import replace
        from quorune.carddb_characteristics import base_card_characteristics
        from quorune.rules.copied_flip_faces import capture_copied_flip_faces

        faces = capture_copied_flip_faces(engine, card)
        for zone in ("battlefield", "graveyard", "hand", "stack"):
            for flag in (False, True, None):
                with self.subTest(zone=zone, flag=flag):
                    view = replace(
                        card, zone=zone, active_face=alternative,
                        annotations={} if flag is None else {"flipped": flag},
                    )
                    expected = zone == "battlefield" and flag is not False
                    name = alternative if expected else front
                    self.assertIs(expected, current_flipped_status(engine, view))
                    self.assertEqual(name, base_card_characteristics(view, record)["name"])
                    saved = faces.current_values(flipped=True)
                    self.assertEqual(name, current_flip_copy_values(view, saved)["name"])
        malformed = replace(card, annotations={"flipped": 1})
        with self.assertRaises(ValueError):
            base_card_characteristics(malformed, record)
        with self.assertRaises(ValueError):
            current_flip_copy_values(malformed, faces.current_values(flipped=True))
        for name in (front, alternative):
            self.assertEqual(name, resolve_entry_card_name(fixture.db, name, nonland=True))
        with self.assertRaises(ValueError):
            resolve_entry_card_name(fixture.db, record.name, nonland=False)
        with self.assertRaises(ValueError):
            resolve_entry_card_name(fixture.db, alternative, nonland=False, land_only=True)
        self.assertEqual((front, alternative), tuple(face["name"] for face in record.faces))
        before = engine._effective_card_data(card)
        self.assertEqual(front, before["name"])
        intent = SimpleNamespace(
            object_id=card.object_id, card_ref=card.ref,
            incarnation=card.logical_object_id, actor=card.controller, reason="flip",
        )
        card.tapped = True
        card.counters["ki"] = 2
        self.assertEqual(card.ref, commit_source_flip(engine, intent))
        for tapped in (True, False):
            card.tapped = tapped
            current = engine._effective_card_data(card)
            self.assertTrue(current_flipped_status(engine, card))
            self.assertEqual(alternative, current["name"])
            self.assertEqual(2, card.counters["ki"])
            for key in ("colors", "mana_cost", "mana_value"):
                self.assertEqual(before[key], current[key])
            before_retry = authoritative_state_hash(engine.state)
            self.assertIsNone(commit_source_flip(engine, intent))
            self.assertEqual(before_retry, authoritative_state_hash(engine.state))
        engine.move_card(card.object_id, "hand", reason="recheck flip status")
        card = engine.state.cards[card.object_id]
        self.assertNotEqual(intent.incarnation, card.logical_object_id)
        self.assertFalse(current_flipped_status(engine, card))
        self.assertEqual(front, engine._effective_card_data(card)["name"])
        self.assertIsNone(commit_source_flip(engine, intent))

    def test_persistent_copy_spell_targets_hidden_receiver_and_replays(self):
        fixture = self.isolated_fixture(copy_fixture.PersistentPublicCopyTests)
        game = fixture.session(7080102)
        engine = game.engine
        spell = fixture.add(engine, fixture.copy_spell, zone="hand", ref="COPY")
        receiver = fixture.add(engine, fixture.secret, ref="MASKED")
        model = fixture.add(engine, fixture.first_model, seat="C", ref="PUBLIC")
        receiver.zone_timestamp = engine.state.timestamp_sequence
        self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(receiver))
        receiver.known_to = ["A"]
        identity = receiver.logical_object_id
        fixture._begin(game, (spell,), {"C": 4, "U": 2})
        before = authoritative_state_hash(game.state)
        denied = fixture._command(game, spell, (receiver, receiver))
        self.assertFalse(game.act("pilot:A", denied).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        fixture._cast(game, spell, receiver, model)
        self.assertIsNone(fixture.resolve(game))
        game = fixture.replay(game, load=True)
        current = fixture._current(game, receiver)
        self.assertEqual(identity, current.logical_object_id)
        self.assertTrue(current.face_down)
        self.assertEqual(fixture.first_model, current.annotations["copy_overrides"]["name"])
        masked = game.engine._copyable_characteristics(current)
        self.assertEqual(("", "2", "2"), (masked["name"], str(masked["power"]), str(masked["toughness"])))
        for seat in "BCD":
            packet = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(fixture.secret, packet)
            self.assertNotIn(current.oracle_id, packet)
        owner = ZoneTransitionOwner(game.engine)
        self.assertTrue(owner.turn_face_up(current, viewers=tuple(game.engine.seats)))
        self.assertEqual(fixture.first_model, fixture._values(game, current)["name"])
        self.assertEqual(fixture.first_model, game.engine._copyable_characteristics(current)["name"])
        self.assertEqual(identity, current.logical_object_id)
