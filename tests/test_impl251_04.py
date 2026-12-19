"""Copy snapshots at the entry and resolution boundaries."""

from types import SimpleNamespace
import unittest

import test_persistent_public_copy as public_copy
from quorune.copy_value_types import CopySnapshot
from quorune.entry_copy import COPIABLE_ORACLE_FIELD, copied_entry_preview
from quorune.face_down_copy import ANONYMOUS_FACE_DOWN_SOURCE
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
from quorune.record import authoritative_state_hash
from quorune.rules.persistent_public_copy import persistent_public_copy_values


class PermanentCopyBoundaryTests(unittest.TestCase):
    def test_noncharacteristics_rejected_even_when_empty(self):
        base = {COPIABLE_ORACLE_FIELD: "projected", "colors": ["R"]}
        for key in ("chosen_creature_type", "chosen_color", "counters", "tapped",
                    "stickers", "known_to", "annotations", "marked_damage", "owner"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                CopySnapshot({**base, key: None})
        self.assertEqual(base, CopySnapshot(base).materialize())

    def test_preview_does_not_inherit_choices_or_share_mutable_state(self):
        fixture = public_copy.PersistentPublicCopyTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game = fixture.session(707_251_04)
        card = fixture.add(game.engine, fixture.first_model, ref="OLD-CHOICES")
        card.annotations.update(chosen_creature_type="Elf", chosen_color="G",
                                chosen_creature_type_adds_subtype=True, retained=["safe"])
        before = authoritative_state_hash(game.state)
        values = {COPIABLE_ORACLE_FIELD: "projected", "colors": ["U"]}
        plan = SimpleNamespace(event=SimpleNamespace(payload={"entry_copy": values}))
        preview = copied_entry_preview(card, plan)
        self.assertEqual(card.logical_object_id, preview.logical_object_id)
        for key in ("chosen_creature_type", "chosen_color", "chosen_creature_type_adds_subtype"):
            self.assertNotIn(key, preview.annotations)
        preview.annotations["retained"].append("preview")
        preview.annotations["chosen_creature_type"] = "Goblin"
        preview.counters["charge"] = 2
        preview.known_to.append("C")
        self.assertEqual(before, authoritative_state_hash(game.state))
        values["chosen_color"] = "G"
        with self.assertRaises(ValueError):
            copied_entry_preview(card, plan)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_hidden_recipient_keeps_underlying_copy_across_reload(self):
        fixture = public_copy.PersistentPublicCopyTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game = fixture.session(707_251_05)
        spell = fixture.add(game.engine, fixture.copy_spell, zone="hand", ref="COPY")
        recipient = fixture.add(game.engine, fixture.first_model, ref="MASK")
        model = fixture.add(game.engine, fixture.second_model, seat="B", ref="VISIBLE")
        observer = fixture.add(game.engine, fixture.first_model, seat="C", ref="NEXT")
        recipient.face_down = True
        recipient.known_to = ["A"]
        recipient.revealed_to = []
        recipient.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        fixture._begin(game, (spell,), {"C": 4, "U": 2})
        fixture._cast(game, spell, recipient, model)
        self.assertIsNone(fixture.resolve(game))
        game = fixture.replay(game, load=True)
        current = fixture._current(game, recipient)
        self.assertTrue(current.face_down)
        self.assertEqual(fixture.second_model, current.annotations["copy_overrides"]["name"])
        masked = persistent_public_copy_values(
            game.engine, current, recipient=fixture._current(game, observer),
        )
        self.assertEqual(ANONYMOUS_FACE_DOWN_SOURCE, masked[COPIABLE_ORACLE_FIELD])
        self.assertEqual("", masked["name"])
        self.assertNotIn(model.oracle_id, str(masked))
