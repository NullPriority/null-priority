import json
from copy import deepcopy
from unittest import TestCase

from quorune.entry_copy import (COPIABLE_ORACLE_FIELD, copied_entry_preview,
                                restore_prepared_copy_entry, serialize_prepared_copy_entry)


class RetainedCopies(TestCase):
    def test_inactive_projection(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from test_permanent_composition import CompositionCaptureNativeTests as Fixture
        from quorune.defined_token_faces import DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_ACTIVE_FACE_FIELD
        from quorune.token_creation_identity import token_copy_snapshot
        from quorune.token_copy_runtime import _recipe_snapshot
        from quorune.token_copy_recipes import TokenCopyExceptionSpec
        from quorune.record import authoritative_state_hash

        fixture = Fixture()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        engine = H.session(fixture, 707278).engine
        card = H.add(fixture, engine, "Ulvenwald Captive // Ulvenwald Abomination",
                     zone="graveyard", ref="paired")
        before = authoritative_state_hash(engine.state)
        raw = token_copy_snapshot(engine, card)
        exception = TokenCopyExceptionSpec()
        prepared = _recipe_snapshot(engine, raw, exception)
        self.assertEqual("Ulvenwald Captive", prepared["characteristics"][DEFINED_TOKEN_ACTIVE_FACE_FIELD])
        for key in ("known_to", "linked_entry_card_type", "linked_exile", "chosen_color"):
            bad = deepcopy(raw)
            bad["characteristics"][DEFINED_TOKEN_FACES_FIELD]["back"]["characteristics"][key] = "B"
            with self.subTest(key=key), self.assertRaises(ValueError):
                _recipe_snapshot(engine, bad, exception)
        self.assertEqual(prepared, _recipe_snapshot(engine, raw, exception))
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_original_entry_after_reload(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.semantic_runtime.entry_admission import BattlefieldEntryAdmission
        from quorune.semantic_runtime.zone_replacement_model import PreparedZoneChange
        from quorune.replacement_effects import ReplaceableEvent
        from quorune.model import CardInstance

        card = CardInstance("subject", "original", "oracle", "Renamed", "A", "B", "graveyard",
                            annotations={"linked_entry_card_type": "artifact", "linked_exile": ["old"]})
        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        admission = BattlefieldEntryAdmission(identity, "graveyard", False, False)
        event = ReplaceableEvent("move", "zone.change", "B", {
            "object_ref": card.ref, "entry_copy": {COPIABLE_ORACLE_FIELD: "model", "name": "New"}})
        plan = PreparedZoneChange(card.object_id, card.logical_object_id, "graveyard", "battlefield",
                                  "B", "front", 1, 1, "battlefield", event=event, entry_admission=admission)
        wire = json.loads(json.dumps(serialize_prepared_copy_entry(plan)))
        restored = restore_prepared_copy_entry(wire, revision=2)
        self.assertEqual(admission, restored.entry_admission)
        preview = copied_entry_preview(card, restored)
        self.assertTrue(set(card.annotations).isdisjoint(preview.annotations))
        self.assertEqual(["old"], card.annotations["linked_exile"])
        wire["entry_admission"]["subject"]["logical_object_id"] += "stale"
        with self.assertRaises(ValueError):
            restore_prepared_copy_entry(wire, revision=2)
