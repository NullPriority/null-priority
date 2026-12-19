"""Independent copy captures through the four-seat native fixture."""

from types import SimpleNamespace
import unittest

import test_persistent_public_copy as public_copy
import test_retained_color_copy as retained
from quorune.ability_fragments import canonical_ability_fragments, granted_triggered_specs
from quorune.rules.copied_flip_faces import FLIPPED_STATUS
from quorune.rules.persistent_public_copy import persistent_public_copy_values
from quorune.copy_value_types import CopySnapshot
from quorune.entry_copy import COPIABLE_ORACLE_FIELD, copied_entry_preview
from quorune.record import authoritative_state_hash


class CopySnapshotTests(unittest.TestCase):
    def test_nested_values_are_detached_and_program_origin_is_required(self):
        values = {COPIABLE_ORACLE_FIELD: "model", "colors": ["U"],
                  "ability_fragments": [{"key": "single"}]}
        captured = CopySnapshot(values)
        values["colors"].append("R")
        first = captured.materialize()
        first["ability_fragments"][0]["key"] = "edited"
        self.assertEqual(["U"], first["colors"])
        self.assertEqual([{"key": "single"}], captured.materialize()["ability_fragments"])
        self.assertEqual(["U", "R"], CopySnapshot(values).materialize()["colors"])
        for bad in (None, "", " ", True):
            with self.subTest(origin=bad), self.assertRaises(ValueError):
                CopySnapshot({COPIABLE_ORACLE_FIELD: bad})

    def test_previews_isolate_the_prepared_payload_and_ignore_search_text(self):
        fixture = public_copy.PersistentPublicCopyTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game = fixture.session(707_241_27)
        recipient = fixture.add(game.engine, fixture.first_model, ref="PREVIEW")
        payload = {"oracle_text": "Search for a copy."}
        plan = SimpleNamespace(event=SimpleNamespace(payload=payload))
        self.assertIsNone(copied_entry_preview(recipient, plan))
        payload["entry_copy"] = {COPIABLE_ORACLE_FIELD: "projected", "colors": ["G"]}
        preview = copied_entry_preview(recipient, plan)
        preview.annotations["copy_overrides"]["colors"].append("W")
        self.assertEqual(["G"], payload["entry_copy"]["colors"])
        self.assertEqual(["G"], copied_entry_preview(recipient, plan).annotations["copy_overrides"]["colors"])
        self.assertNotIn("copy_overrides", recipient.annotations)
        self.assertEqual(recipient.logical_object_id, preview.logical_object_id)

    def test_changed_model_requires_new_capture_without_moving_or_losing_growth(self):
        fixture = public_copy.PersistentPublicCopyTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game = fixture.session(707_241_28)
        add = fixture.add
        first, change, again = [
            add(game.engine, fixture.copy_spell, zone="hand", ref=ref)
            for ref in ("FIRST-CAPTURE", "CHANGE-MODEL", "SECOND-CAPTURE")
        ]
        growth = add(game.engine, fixture.growth_spell, zone="hand", ref="PUMP")
        recipient = add(game.engine, fixture.first_model, ref="RECEIVER")
        model = add(game.engine, fixture.second_model, seat="B", ref="MODEL")
        other = add(game.engine, fixture.first_model, seat="C", ref="OTHER")
        secret = add(game.engine, fixture.secret, seat="D", zone="hand", ref="PRIVATE")
        model.tapped = True
        model.counters["+1/+1"] = 2
        identity = recipient.logical_object_id
        printed = game.engine._numeric_stat(other.object_id, "power")
        fixture._begin(game, (first, change, again, growth), {"C": 12, "U": 6, "G": 1})
        before = authoritative_state_hash(game.state)
        invalid = fixture._command(game, first, (recipient, secret))
        self.assertFalse(game.act("pilot:A", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        fixture._cast(game, growth, recipient)
        self.assertIsNone(fixture.resolve(game))
        fixture._cast(game, first, recipient, model)
        self.assertIsNone(fixture.resolve(game))
        self.assertEqual(fixture.second_model, fixture._values(game, recipient)["name"])
        fixture._cast(game, change, model, other)
        self.assertIsNone(fixture.resolve(game))
        game = fixture.replay(game, load=True)
        self.assertEqual(fixture.first_model, fixture._values(game, model)["name"])
        self.assertEqual(fixture.second_model, fixture._values(game, recipient)["name"])
        fixture._cast(game, fixture._current(game, again), recipient, model)
        self.assertIsNone(fixture.resolve(game))
        current = fixture._current(game, recipient)
        self.assertEqual(identity, current.logical_object_id)
        self.assertFalse(current.tapped)
        self.assertEqual(0, current.counters.get("+1/+1", 0))
        self.assertEqual(fixture.first_model, fixture._values(game, recipient)["name"])
        self.assertEqual(printed + 3, game.engine._numeric_stat(current.object_id, "power"))
        self.assertFalse(game.state.stack)
        fixture.replay(game, load=True)

    def test_recopy_preserves_one_grant_and_selects_the_receivers_face(self):
        fixture = retained.RetainedColorCopyTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game = fixture.session(707_241_29)
        model = fixture.add(game.engine, fixture.flip_normal, seat="B", ref="FLIP-MODEL")
        source = fixture._entry(game, model)
        self.assertEqual(1, len(fixture._grants(game, source)))
        receiver = game.state.cards[model.object_id]
        normal = CopySnapshot(persistent_public_copy_values(game.engine, source, recipient=receiver))
        receiver.annotations[FLIPPED_STATUS] = True
        flipped = CopySnapshot(persistent_public_copy_values(game.engine, source, recipient=receiver))
        for capture, name in ((normal, fixture.flip_normal), (flipped, fixture.flip_alternative)):
            result = capture.materialize()
            self.assertEqual((name, ["U"]), (result["name"], result["colors"]))
            fragments = canonical_ability_fragments(result["ability_fragments"])
            grants = [spec for spec in granted_triggered_specs(fragments) if spec.event == "step.begin"]
            self.assertEqual(1, len(grants))
        self.assertEqual(fixture.flip_normal, game.engine._effective_card_data(source)["name"])
