import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.replacement.application import apply_replacement
from quorune.replacement.applicability import replacement_choice
from quorune.replacement.model import (
    ReplaceableEvent, ReplacementClass, ReplacementEffect, ReplacementEffectError,
)
from quorune.replacement.operations import SetField
from dataclasses import make_dataclass
from quorune.semantic_runtime.zone_replacements import _reserve_prepared_entry_costs


class EntryTests(unittest.TestCase):
    def test_combined_reservations(self):
        Plan = make_dataclass("Plan", ["object_id", "origin", "destination", "devour_sacrifices", "graveyard_copy_exiles", "entry_land_discard", "entry_basic_land_sacrifice", "requested_destination"])
        def plan(oid):
            return Plan(oid, "hand", "battlefield", (), (), None, None, "battlefield")

        first, second = plan("a"), plan("b")
        snapshot = SimpleNamespace(subjects=(first, second))
        paid = replace(plan("secret"), requested_destination="graveyard", destination="graveyard")
        plans = {"a": replace(first, entry_land_discard=paid),
                 "b": replace(second, entry_land_discard=replace(paid, object_id="other"))}
        _reserve_prepared_entry_costs(snapshot, plans, ValueError)
        for invalid in (paid, first):
            bad = dict(plans, b=replace(second, entry_land_discard=invalid))
            with self.assertRaisesRegex(ValueError, "distinct available objects") as caught:
                _reserve_prepared_entry_costs(snapshot, bad, ValueError)
            self.assertNotIn("secret", str(caught.exception))
        _reserve_prepared_entry_costs(snapshot, plans, ValueError)

    def test_saved_zone_choice(self):
        event = ReplaceableEvent("move", "zone.change", "A", {"destination": "battlefield"})
        effect = ReplacementEffect("tap", "source", event.kind, ReplacementClass.OTHER,
                                   conditions={"destination": {"eq": "battlefield"}},
                                   operations=(SetField("tapped", True),))
        offer = replacement_choice(event, (effect,))
        self.assertTrue(apply_replacement(offer, (effect,), "tap").payload["tapped"])
        late = replace(effect, effect_id="late")
        with self.assertRaises(ReplacementEffectError):
            apply_replacement(offer, (effect, late), "tap")
        stale = replace(offer, event=replace(event, payload={"destination": "exile"}))
        with self.assertRaises(ReplacementEffectError):
            apply_replacement(stale, (effect,), "tap")
