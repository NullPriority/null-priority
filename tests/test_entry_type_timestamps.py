"""Order, identity and failed-commit controls for CR 613.7n."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectOrigin, ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.model import CardInstance
from quorune.rules.borg_entry_setting import FIELD, BorgEntrySetting, commit_entry
from quorune.rules.entry_enchantment_setting import (
    ENTRY_ENCHANTMENT_FIELD, EntryEnchantmentSetting, commit_resolution_entry_enchantment,
    resolution_entry_type_characteristics,
)
from quorune.rules.entry_subtype_grants import EntrySubtypeGrant, commit_entry_subtype_grants
from quorune.semantic_runtime.entry_enchantment_return_intent import EntryEnchantmentReturnIntent
from quorune.semantic_runtime.zone_move_intent import ZoneMoveIntent
from quorune.zone_transitions import ZoneTransitionOwner


class EntryTimestampTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance(
            object_id="obj", ref="C", printed_name="Card", oracle_id="id", owner="A", controller="B",
            zone="battlefield", zone_timestamp=11,
        )
        self.state = SimpleNamespace(cards={"obj": self.card}, timestamp_sequence=11, continuous_effects=[])
        self.host = SimpleNamespace(state=self.state)
        self.host._next_zone_timestamp = ZoneTransitionOwner(self.host).next_timestamp
        self.event = SimpleNamespace(payload={ENTRY_ENCHANTMENT_FIELD: EntryEnchantmentSetting("source").to_dict()})

    def test_static_type_setter_precedes_the_simultaneous_resolution_result(self):
        # Deliberately invert lexical order. The object's own source timestamp
        # must be earlier than the entry result, even with reversed input order.
        own = ContinuousEffect(
            "z-own", self.card.object_id, Layer.TYPE, "4", self.card.zone_timestamp,
            (ContinuousOperation("set_types", ("Artifact",), field="card_types"),),
        )
        commit_resolution_entry_enchantment(self.host, self.card, self.event)
        effect, = self.state.continuous_effects
        self.assertEqual(12, effect.timestamp)
        self.assertEqual(ContinuousEffectOrigin.RESOLUTION, effect.origin)
        self.assertEqual((ContinuousObjectIdentity("obj", self.card.logical_object_id),), effect.locked_objects)
        for pair in ((effect, own), (own, effect)):
            context = {"zone": "battlefield", "object_id": "obj", "logical_object_id": self.card.logical_object_id}
            result = evaluate_continuous_effects(CharacteristicState("Card", card_types={"creature"}), pair,
                                                 context=context)
            self.assertEqual(("z-own", effect.effect_id), result.applied_effects)
            self.assertEqual({"enchantment"}, {x.casefold() for x in result.characteristics["card_types"]})
            stale = evaluate_continuous_effects(CharacteristicState("Card", card_types={"creature"}), pair,
                                                context={**context, "logical_object_id": "later"})
            self.assertEqual(("z-own",), stale.applied_effects)
            self.assertEqual({"artifact"}, {x.casefold() for x in stale.characteristics["card_types"]})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            commit_resolution_entry_enchantment(self.host, self.card, self.event)
        self.assertEqual((12, [effect]), (self.state.timestamp_sequence, self.state.continuous_effects))

    def test_subtype_batch_validates_every_result_before_the_first_clock_write(self):
        replacement = EntrySubtypeGrant("replacement", "elf")
        resolution = EntrySubtypeGrant("spell", "wizard", origin=ContinuousEffectOrigin.RESOLUTION)
        for batch in ((replacement, replacement), (resolution, None), (object(),)):
            with self.assertRaises(ValueError):
                commit_entry_subtype_grants(self.host, self.card, batch)
            self.assertEqual((11, []), (self.state.timestamp_sequence, self.state.continuous_effects))
        effects = commit_entry_subtype_grants(self.host, self.card, (replacement, resolution))
        self.assertEqual([12, 13], [item.timestamp for item in effects])
        self.assertEqual([(), ("creature", "kindred")], [item.applies.types_any for item in effects])
        self.assertEqual([replacement.origin, resolution.origin], [item.origin for item in effects])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            commit_entry_subtype_grants(self.host, self.card, (replace(replacement, sequence=1), resolution))
        self.assertEqual((13, list(effects)), (self.state.timestamp_sequence, self.state.continuous_effects))

    def test_all_entry_type_producers_reject_detached_objects_and_stale_clocks(self):
        borg = SimpleNamespace(payload={FIELD: BorgEntrySetting("source").to_dict()})
        for commit, arg in (
            (commit_entry, borg), (commit_resolution_entry_enchantment, self.event),
            (commit_entry_subtype_grants, (EntrySubtypeGrant("spell", "wizard"),)),
        ):
            with self.assertRaises(ValueError):
                commit(self.host, replace(self.card), arg)
            for clock in (10, True, None):
                self.state.timestamp_sequence = clock
                with self.assertRaises(ValueError):
                    commit(self.host, self.card, arg)
                self.assertEqual((clock, []), (self.state.timestamp_sequence, self.state.continuous_effects))
            self.state.timestamp_sequence = 11
        commit_entry(self.host, self.card, borg)
        effect, = self.state.continuous_effects
        self.assertEqual(12, effect.timestamp)
        self.assertEqual(["add_types", "set_creature_subtypes"], [op.op for op in effect.operations])
        self.assertEqual((ContinuousObjectIdentity("obj", self.card.logical_object_id),), effect.locked_objects)

    def test_enchantment_entry_only_accepts_the_typed_source_and_current_payload(self):
        self.assertEqual(EntryEnchantmentSetting("source"), EntryEnchantmentSetting.from_dict(self.event.payload[ENTRY_ENCHANTMENT_FIELD]))
        original = {"type_line": "Legendary Creature — Elf"}
        self.assertEqual("Legendary Enchantment", resolution_entry_type_characteristics(
            original, EntryEnchantmentSetting("source"),
        )["type_line"])
        with self.assertRaises(ValueError):
            resolution_entry_type_characteristics(original, object())
        for payload in (
            {"resolution_entry_enchantment_form": "legacy"},
            {ENTRY_ENCHANTMENT_FIELD: {"source_ref": "source"}},
            {ENTRY_ENCHANTMENT_FIELD: {"schema_version": True, "source_ref": "source"}},
            {**self.event.payload, FIELD: BorgEntrySetting("conflict").to_dict()},
        ):
            event = SimpleNamespace(payload=payload)
            with self.assertRaises(ValueError):
                commit_resolution_entry_enchantment(self.host, self.card, event)
            self.assertEqual((11, []), (self.state.timestamp_sequence, self.state.continuous_effects))
        fields = dict(
            actor="A", object_ref="C", expected_zones=("graveyard",), destination="battlefield",
            reason="return", expected_zone_change_counter=1, optional_if_missing=True, new_controller="A",
            tapped_policy="untapped",
        )
        intent = EntryEnchantmentReturnIntent(**fields, entry_source_ref="source")
        self.assertEqual("source", intent.entry_source_ref)
        with self.assertRaisesRegex(ValueError, "^Enchantment return requires one original graveyard incarnation$"):
            ZoneMoveIntent(**fields, entry_enchantment=EntryEnchantmentSetting("source"))
        with self.assertRaises(ValueError):
            replace(intent, transformed_entry=True, tapped_policy="tapped")
