"""Conversion eligibility at the physical face commit boundary."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
import test_activated_self_transform as transform
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from quorune.permanent_transform import commit_transform_batch
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.transform_timestamp_model import TRANSFORM_EVENT
from scripts.build_test_database import build_fixture_database


class ConversionEligibilityTests(unittest.TestCase):
    session = transform.ActivatedTransformRuntimeTests.session
    add = transform.ActivatedTransformRuntimeTests.add
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        path = Path(directory.name) / "conversion.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json",
                "activated-self-transform-cards.json",
                "transform-opponent-designation-cards.json",
                "bounded-hand-cast-cards.json",
            )
        ], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Conversion", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)
        ], [commander])

    def setUp(self):
        self.game = self.session(120028)
        self.engine = self.game.engine
        self.assertEqual(1, self.engine.state.modal_dfc_transform_version)

    def convert(self, card, triggers):
        return commit_transform_batch(
            self.engine, (card,), reason="conversion eligibility", conversion=True,
            day_night_instruction=False, trigger_batch=triggers,
            expected_transform_counts={card.object_id: card.transform_count},
        )

    def assert_rejected(self, card):
        self.assertEqual("battlefield", card.zone)
        state = self.engine.state
        before = authoritative_state_hash(state)
        event_count = len(state.events)
        triggers = []
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as dispatch:
            self.assertEqual((), self.convert(card, triggers))
            dispatch.assert_not_called()
        self.assertEqual([], triggers)
        self.assertEqual(event_count, len(state.events))
        self.assertEqual(before, authoritative_state_hash(state))

    checkpoint = transform.ActivatedTransformRuntimeTests.checkpoint
    replay = transform.ActivatedTransformRuntimeTests.replay
    resolve = transform.ActivatedTransformRuntimeTests.resolve

    def test_prohibitions_stack_and_expire_for_both_verbs(self):
        from quorune.permanent_transform import set_transform_prohibition, transform_permanent

        card = self.add(self.engine, "Monica Rambeau // Photon, Living Light")
        timestamp = card.zone_timestamp
        for key in ("second", "first"):
            set_transform_prohibition(card, effect_id=key, active=True)
        self.checkpoint(self.game)
        self.game = self.replay(self.game, load=True)
        self.engine = self.game.engine
        card = self.game.state.cards[card.object_id]
        for key in ("first", "second"):
            self.assert_rejected(card)
            self.assertIsNone(transform_permanent(self.engine, card, expected_transform_count=0,
                                                 day_night_instruction=False))
            self.assertEqual((timestamp, 0), (card.zone_timestamp, card.transform_count))
            set_transform_prohibition(card, effect_id=key, active=False)
        change, = self.convert(card, [])
        self.assertEqual("Photon, Living Light", change.current_face)
        self.assertGreater(card.zone_timestamp, timestamp)
        self.assertIsNotNone(transform_permanent(self.engine, card, expected_transform_count=1,
                                                day_night_instruction=False))
        self.assertEqual(("Monica Rambeau", 2), (card.active_face, card.transform_count))

    def test_conversion_dispatch_fault_rolls_back_face_timestamp_and_event(self):
        card = self.add(self.engine, "Monica Rambeau // Photon, Living Light")
        before = authoritative_state_hash(self.engine.state)
        with patch.object(self.engine, "_dispatch_semantic_event", side_effect=RuntimeError("observer fault")):
            with self.assertRaisesRegex(RuntimeError, "observer fault"), self.engine.transaction():
                self.convert(card, [])
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        current = self.engine.state.cards[card.object_id]
        self.assertEqual(("Monica Rambeau", 0), (current.active_face, current.transform_count))
        self.assertEqual(1, self.convert(current, [])[0].transform_count)

    def schedule_face_change(self, engine, card, *, conversion, before_creation=None):
        from quorune.delayed_object_actions import apply_delayed_object_action, bind_delayed_object_instruction
        from quorune.delayed_object_model import (
            SCHEDULE_OBJECT_ACTION, delayed_source_convert_effect, delayed_source_transform_effect,
        )
        from quorune.model import StackItem

        creator = StackItem(stack_id="creator", ref="creator", kind="triggered_ability",
                            controller="A", label="Create delayed instruction",
                            source_object_id=card.object_id,
                            context={"source_logical_object_id": card.logical_object_id})
        template = delayed_source_convert_effect() if conversion else delayed_source_transform_effect()
        bound = bind_delayed_object_instruction(engine, template, creator)
        self.assertEqual(card.transform_count, bound["expected_transform_count"])
        if before_creation is not None:
            before_creation()
        bound["_runtime_source"] = {"object_id": card.object_id, "logical_object_id": card.logical_object_id}
        return apply_delayed_object_action(engine, bound, actor="A", operation=SCHEDULE_OBJECT_ACTION,
                                           reason="schedule face change")

    def place_delayed(self, engine, reference):
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase, engine.state.step, engine.state.phase_index = "combat", "end_combat", 8
        engine._enter_step()
        engine.pump()
        item, = engine.state.stack
        self.assertEqual(reference, item.context["delayed_trigger_ref"])
        return item

    def test_change_before_delayed_creation_does_not_invalidate_it(self):
        card = self.add(self.engine, "Monica Rambeau // Photon, Living Light")
        reference = self.schedule_face_change(
            self.engine, card, conversion=False, before_creation=lambda: self.convert(card, []),
        )
        item = self.place_delayed(self.engine, reference)
        effect, = item.context["dynamic_effects"]
        self.assertEqual(1, effect["expected_transform_count"])
        self.assertIsNone(self.resolve(self.game))
        current = self.engine.state.cards[card.object_id]
        self.assertEqual(("Monica Rambeau", 2), (current.active_face, current.transform_count))

    def test_delayed_face_schema_rejects_retagged_verbs_and_invalid_counts(self):
        from quorune.delayed_object_model import (
            delayed_source_convert_effect, delayed_source_transform_effect,
            validate_delayed_object_instruction,
        )

        for template, opposite in ((delayed_source_convert_effect(), "transform"),
                                   (delayed_source_transform_effect(), "convert")):
            self.assertEqual(template, validate_delayed_object_instruction(template, compiled=True))
            with self.assertRaises(ValueError):
                validate_delayed_object_instruction(dict(template, action=opposite), compiled=True)
            bound = dict(template, object={"reference": "permanent", "logical_object_id": "permanent@1"})
            for invalid in (-1, True, 0.0, "0"):
                with self.assertRaises(ValueError):
                    validate_delayed_object_instruction(dict(bound, expected_transform_count=invalid))

    def test_delayed_creation_count_survives_opposite_verb_and_reload(self):
        for conversion in (False, True):
            for changes in (0, 2):
                with self.subTest(conversion=conversion, changes=changes):
                    game = self.session(70128060 + changes + int(conversion))
                    card = self.add(game.engine, "Monica Rambeau // Photon, Living Light")
                    identity = card.logical_object_id
                    reference = self.schedule_face_change(game.engine, card, conversion=conversion)
                    for count in range(changes):
                        change, = commit_transform_batch(
                            game.engine, (card,), reason="opposite action", conversion=not conversion,
                            expected_transform_counts={card.object_id: count}, day_night_instruction=False,
                        )
                        self.assertEqual(count + 1, change.transform_count)
                    timestamp = card.zone_timestamp
                    self.checkpoint(game)
                    resumed = self.replay(game, load=True)
                    for branch in (game, resumed):
                        item = self.place_delayed(branch.engine, reference)
                        effect, = item.context["dynamic_effects"]
                        self.assertEqual(("convert" if conversion else "transform", 0),
                                         (effect["action"], effect["expected_transform_count"]))
                        self.assertIsNone(self.resolve(branch))
                        current = branch.state.cards[card.object_id]
                        self.assertEqual(identity, current.logical_object_id)
                        self.assertEqual(changes or 1, current.transform_count)
                        self.assertEqual("Monica Rambeau" if changes else "Photon, Living Light",
                                         current.active_face)
                        if changes:
                            self.assertEqual(timestamp, current.zone_timestamp)
                    self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))

    def test_delayed_conversion_chooses_opponent_before_face_and_observers(self):
        from quorune.rules.transform_opponent_designation import current_transform_opponent

        card = self.add(self.engine, "Trial Envoy // Trial Rival")
        reference = self.schedule_face_change(self.engine, card, conversion=True)
        item = self.place_delayed(self.engine, reference)
        self.checkpoint(self.game)
        pending = self.resolve(self.game)
        self.assertEqual(("permanent.transform_opponent", ["A"]), (pending.kind, pending.actors))
        game = self.replay(self.game, load=True)
        self.assertEqual([item.ref], [row.ref for row in game.state.stack])
        from quorune.errors import GameRuleError
        from quorune.transform_order_model import TransformTimestampContinuation
        from quorune.transform_timestamp_order import _resolution_item

        pending = game.state.pending_decision
        self.assertEqual({"A"}, set(pending.payload_by_actor))
        frame = TransformTimestampContinuation.from_dict(pending.continuation["transform_timestamp_order"])
        forged = dict(frame.resolution, effect=dict(frame.resolution["effect"], expected_transform_count=1))
        with self.assertRaises(GameRuleError):
            _resolution_item(game.engine, forged, designation=True)
        current = game.state.cards[card.object_id]
        self.assertEqual(("Trial Envoy", 0, None),
                         (current.active_face, current.transform_count, current_transform_opponent(current)))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": "choose", "choice": "B"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        observed = []
        dispatch = game.engine._dispatch_semantic_event

        def observe(event, context, **kwargs):
            if event == TRANSFORM_EVENT:
                observed.append((context["conversion"], current_transform_opponent(game.state.cards[card.object_id])))
            return dispatch(event, context, **kwargs)

        with patch.object(game.engine, "_dispatch_semantic_event", side_effect=observe):
            result = game.act("pilot:A", {"action_id": "choose", "choice": "B"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([(True, "B")], observed)
        self.assertEqual("Trial Rival", game.state.cards[card.object_id].active_face)
        self.assertFalse(game.state.stack)
        self.replay(game)


    def test_single_faced_card(self):
        card = self.add(self.engine, "Ashnod's Altar")
        self.assertFalse(card.is_token)
        self.assertEqual("normal", self.engine.card_record(card).layout)
        self.assert_rejected(card)

    def test_single_faced_token(self):
        self.engine.create_token("A", name="Treasure Token",
                                 characteristics=TREASURE_TOKEN_CHARACTERISTICS)
        token, = (card for card in self.engine.state.cards.values() if card.is_token)
        self.assertEqual("token", token.object_kind)
        self.assert_rejected(token)

    def test_modal_spell_destinations(self):
        for name, destination in (
            ("Bala Ged Recovery // Bala Ged Sanctuary", "Sorcery"),
            ("Jwari Disruption // Jwari Ruins", "Instant"),
        ):
            with self.subTest(destination=destination):
                card = self.add(self.engine, name)
                record = self.engine.card_record(card)
                self.assertEqual("modal_dfc", record.layout)
                front, back = record.faces
                self.assertEqual((destination, "Land"), (front["type_line"], back["type_line"]))
                card.active_face = back["name"]
                self.assert_rejected(card)

    def test_modal_permanent_destination(self):
        card = self.add(self.engine, "Monica Rambeau // Photon, Living Light")
        self.assertEqual("modal_dfc", self.engine.card_record(card).layout)
        self.assertEqual("Monica Rambeau", card.active_face)
        identity, timestamp = card.logical_object_id, card.zone_timestamp
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as dispatch:
            result, = self.convert(card, [])
            dispatch.assert_called_once()
            event, payload = dispatch.call_args.args
            self.assertEqual(TRANSFORM_EVENT, event)
            self.assertIs(True, payload["conversion"])
        self.assertEqual(identity, result.logical_object_id)
        self.assertEqual(identity, card.logical_object_id)
        self.assertEqual(("Photon, Living Light", 1), (card.active_face, card.transform_count))
        self.assertGreater(card.zone_timestamp, timestamp)

    def test_conversion_preserves_active_copy_and_rejects_stale_count(self):
        from quorune.entry_copy import COPIABLE_FACE_FIELD, COPIABLE_ORACLE_FIELD
        from quorune.permanent_transform import transform_permanent

        card = self.add(self.engine, "Monica Rambeau // Photon, Living Light")
        donor = self.add(self.engine, "Ashnod's Altar")
        values = self.engine._copyable_characteristics(donor)
        values.update({COPIABLE_ORACLE_FIELD: donor.oracle_id, COPIABLE_FACE_FIELD: "front"})
        card.annotations["copy_overrides"] = dict(values)
        original = card.logical_object_id
        result, = self.convert(card, [])
        self.assertEqual(original, result.logical_object_id)
        self.assertEqual("Photon, Living Light", card.active_face)
        self.assertEqual("Ashnod's Altar", self.engine.display_name(card.object_id))
        self.assertEqual(values, card.annotations["copy_overrides"])
        before = authoritative_state_hash(self.engine.state)
        self.assertIsNone(transform_permanent(self.engine, card, expected_transform_count=0,
                                             day_night_instruction=False))
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        del card.annotations["copy_overrides"]
        self.assertEqual("Photon, Living Light", self.engine.display_name(card.object_id))
        self.assertEqual(original, card.logical_object_id)


if __name__ == "__main__":
    unittest.main()
