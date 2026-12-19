"""Copy projections and replay boundaries for CR 707."""
from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.copy_value_types import CopySnapshot, COPIABLE_ORACLE_FIELD, validate_copy_fields
from quorune.entry_copy import finalized_copy_event
from quorune.errors import GameRuleError
from quorune.effect_runtime.persistent_public_copy import original_copy_permanent
from quorune.replacement.face_status_copy import (
    CopyExpiry, CopyValueState, ENTRY_COPY_HISTORY_FIELD, ScopedCopyValues,
)
from quorune.replacement.immutable import FrozenMap
from quorune.replacement.operations import SetField


class CopyBoundaryTests(TestCase):
    def test_repair281_copy_CopyBoundaryTests_incarnation(self):
        card = NS(ref="c", object_id="p", logical_object_id="l", zone_change_counter=1,
                  zone="battlefield", phased_out=False, name="New")
        host = NS(_resolve_object=lambda *args, **kwargs: card)
        target = dict(vars(card), name="Old")
        item = NS(controller="B", context={"target_snapshots": {"c": target}})
        self.assertIs(original_copy_permanent(host, item, "c"), card)
        for card.zone_change_counter in (True, 2):
            with self.assertRaises(GameRuleError):
                original_copy_permanent(host, item, "c")

    def test_repair281_copy_CopyBoundaryTests_note(self):
        from quorune.rules.named_card_copy import GraveyardNote, LibrarySelectionObjectIdentity

        identity = LibrarySelectionObjectIdentity("id", "logical", "ref")
        values = {"name": "First", "type_line": "Instant"}
        note = GraveyardNote(identity, "oracle", "A", FrozenMap(values))
        values["name"] = "Second"
        self.assertEqual(note.values["name"], "First")
        with self.assertRaises(ValueError):
            GraveyardNote(identity, "oracle", "A", FrozenMap(dict(values, zone="graveyard")))

    def test_repair281_copy_CopyBoundaryTests_planes(self):
        validate_copy_fields({"copy_overrides": {"name": "New"}})
        for key in ("zone_timestamp", "linked_exile", "counters", "copy_overrides"):
            with self.assertRaises(ValueError):
                validate_copy_fields({"token_characteristics": {key: {}}})

    def test_recapture(self):
        raw = {COPIABLE_ORACLE_FIELD: "oracle", "mana_cost": "{U}", "keywords": ["Flying"]}
        first = CopySnapshot(raw)
        raw["mana_cost"] = "{R}"
        raw["keywords"].append("Haste")
        first.materialize()["keywords"].clear()
        self.assertEqual(first.materialize()["colors"], ["U"])
        self.assertEqual(first.materialize()["keywords"], ["Flying"])
        self.assertEqual(CopySnapshot(raw).materialize()["colors"], ["R"])

    def test_final_form(self):
        payload = {"entry_copy": {"name": "B"}, "entry_copy_form": "second",
                   ENTRY_COPY_HISTORY_FIELD: ScopedCopyValues(
                       CopyValueState({"name": "A"}),
                       ((CopyExpiry.END_OF_TURN, CopyValueState({"name": "B"})),),
                   ).to_dict()}
        event = NS(event_id="e", payload=FrozenMap(payload))
        choice = NS(effect_id="b", occurrence_id="o",
                    operations=tuple(SetField(k, v) for k, v in payload.items()))
        rows = [NS(effect_id="b", path=(), event_id="e")]
        self.assertIs(finalized_copy_event(event, [choice], rows), event)
        for key in payload:
            event.payload = FrozenMap({k: v for k, v in payload.items() if k != key})
            with self.assertRaises(ValueError):
                finalized_copy_event(event, [choice], rows)
