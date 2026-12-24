"""Retained copy inputs, public identity and physical orientation."""
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest import TestCase

from quorune.copy_value_types import CopySnapshot
from quorune.entry_copy import (
    COPIABLE_ORACLE_FIELD, copied_entry_preview, restore_prepared_copy_entry,
    serialize_prepared_copy_entry,
)
from quorune.model import CardInstance
from quorune.token_copy_faces import spell_copy_characteristics
from quorune.token_copy_runtime import _recipe_snapshot
from quorune.token_copy_recipes import TokenCopyExceptionSpec


class CopyBoundaryTests(TestCase):
    def test_renamed_entrant_rejects_alias_and_previous_designations(self):
        from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION
        fields = ("chosen_number", "chosen_basic_land_type", "chosen_faction",
                  "chosen_card_name", "linked_entry_opponent", LINKED_ABILITY_EXILE_ANNOTATION)
        card = CardInstance("subject", "original", "oracle", "New name", "A", "B", "stack",
                            annotations=dict.fromkeys(fields, "old"))
        values = {COPIABLE_ORACLE_FIELD: "new", "name": "Model"}
        event = SimpleNamespace(payload={"object_ref": card.ref, "entry_copy": values})
        plan = SimpleNamespace(event=event, object_id=card.object_id,
                               logical_object_id=card.logical_object_id)
        preview = copied_entry_preview(card, plan)
        self.assertTrue(set(fields).isdisjoint(preview.annotations))
        self.assertEqual(dict.fromkeys(fields, "old"), card.annotations)
        for invalid in (replace(card, ref="another"), replace(card, zone_change_counter=1)):
            with self.assertRaises(ValueError):
                copied_entry_preview(invalid, plan)
        for key in fields:
            with self.assertRaises(ValueError):
                CopySnapshot({**values, key: None})

    def test_token_recipe_rejects_state_before_disqualification(self):
        host = SimpleNamespace(_type_parts=lambda line: ({"instant"}, set(), set()))
        raw = dict(oracle_id="o", printed_name="Spell", annotations={},
                   characteristics={"type_line": "Instant"})
        exception = TokenCopyExceptionSpec()
        self.assertIsNone(_recipe_snapshot(host, raw, exception))
        for field in ("annotations", "characteristics"):
            for key in ("stickers", "counters", "chosen_number", "known_to"):
                with self.subTest(field=field, key=key), self.assertRaises(ValueError):
                    _recipe_snapshot(host, {**raw, field: {**raw[field], key: []}}, exception)

    def test_graveyard_note_rejects_injected_state_on_reload(self):
        from quorune.rules.named_card_copy import GraveyardNote
        raw = {"original": {"object_id": "id", "logical_object_id": "id@2", "ref": "r"},
               "oracle_id": "o", "owner": "A",
               "values": {"name": "Original", "type_line": "Instant", "colors": ["R"]}}
        note = GraveyardNote.from_dict(raw)
        raw["values"]["colors"].append("B")
        self.assertEqual(("R",), note.values["colors"])
        raw["values"]["known_to"] = []
        with self.assertRaises(ValueError):
            GraveyardNote.from_dict(raw)

    def test_copy_discard_roundtrip_revalidates_incarnation(self):
        from quorune.rules.entry_land_discard import FIELD, EntryLandDiscard
        from quorune.replacement_effects import ReplaceableEvent
        from quorune.semantic_runtime.zone_replacement_model import PreparedZoneChange
        from quorune.zone_trigger_events import ZoneTransitionKind

        selection = EntryLandDiscard("land", "r", "land@0", "A")
        discard = PreparedZoneChange(
            "land", "land@0", "hand", "graveyard", None, "front", 1, 2, "graveyard",
            transition_kind=ZoneTransitionKind.DISCARD,
            event=ReplaceableEvent("cost", "zone.change", "A", {"object_ref": "r"}))
        event = ReplaceableEvent("move", "zone.change", "A", {
            FIELD: selection.to_dict(), "entry_copy": {COPIABLE_ORACLE_FIELD: "model"}})
        move = PreparedZoneChange("copy", "copy@0", "stack", "battlefield", "A", "front",
                                  1, 1, "battlefield", event=event, entry_land_discard=discard)
        saved = json.loads(json.dumps(serialize_prepared_copy_entry(move)))
        restored = restore_prepared_copy_entry(saved, revision=2)
        self.assertEqual(replace(discard, state_revision=2), restored.entry_land_discard)
        for invalid in (None, dict(saved["entry_land_discard"], logical_object_id="land@1")):
            with self.assertRaises(ValueError):
                restore_prepared_copy_entry(dict(saved, entry_land_discard=invalid), revision=2)

    def test_graveyard_faces_and_back_spell_recopy(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from test_permanent_composition import CompositionCaptureNativeTests as Fixture
        from quorune.defined_token_faces import (
            DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_ACTIVE_FACE_FIELD,
        )
        from quorune.record import authoritative_state_hash
        from quorune.token_creation_identity import token_copy_snapshot

        fixture = Fixture()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        engine = H.session(fixture, 707274).engine
        front, back = "Ulvenwald Captive", "Ulvenwald Abomination"
        card = H.add(fixture, engine, front + " // " + back, zone="graveyard", ref="paired")
        before = authoritative_state_hash(engine.state)
        captured = token_copy_snapshot(engine, card)["characteristics"]
        self.assertEqual(front, captured[DEFINED_TOKEN_ACTIVE_FACE_FIELD])
        faces = captured[DEFINED_TOKEN_FACES_FIELD]
        self.assertEqual(front, faces["front"]["characteristics"]["name"])
        self.assertEqual(back, faces["back"]["characteristics"]["name"])
        self.assertEqual(before, authoritative_state_hash(engine.state))
        source = H.add(fixture, engine, front + " // " + back, zone="hand", ref="reverse")
        engine.state.players["A"].zones["hand"].remove(source.object_id)
        source.zone = "stack"
        source.active_face = back
        values = spell_copy_characteristics(engine, source)
        self.assertEqual(back, values[DEFINED_TOKEN_ACTIVE_FACE_FIELD])
        copied = engine._create_copy_object(controller="B", source=source,
                                            characteristics=values, object_kind="spell_copy", zone="stack")
        self.assertEqual(back, copied.active_face)
        again = spell_copy_characteristics(engine, copied)
        self.assertEqual(back, again[DEFINED_TOKEN_ACTIVE_FACE_FIELD])
        self.assertEqual(values[DEFINED_TOKEN_FACES_FIELD], again[DEFINED_TOKEN_FACES_FIELD])
        with self.assertRaises(ValueError):
            spell_copy_characteristics(engine, replace(copied, active_face=front))
