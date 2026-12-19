"""Protection retention through the live Rust verdict and fragment codec."""

from dataclasses import dataclass, replace
from types import SimpleNamespace
from unittest import TestCase

from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict
from quorune.protection import ProtectionSource, ProtectionVerdict, protection_verdict
from quorune.protection_attachment_exceptions import (
    CurrentProtectionAttachment, ProtectionAttachmentRetention, RetentionKind,
    attached_protection_runtime_dependencies, simultaneous_attachment_protection_sources,
    simultaneous_protection_attachment_entries,
)


class AttachmentGrantTests(TestCase):
    def setUp(self):
        self.white = ProtectionSource(colors=frozenset({"W"}))
        self.independent = ProtectionSpec(ProtectionQualityKind.COLOR, "W")
        self.self_only = replace(self.independent, schema_version=3, exempt_aura_incarnation="ward@1")
        self.scope = ProtectionAttachmentRetention("ward@1", "bear@2", "A", 7)
        self.blessing = replace(self.independent, schema_version=5, attachment_retention=self.scope)
        self.all_auras = replace(self.blessing, attachment_retention=ProtectionAttachmentRetention(
            "ward@1", "bear@2", None, None, RetentionKind.ALL_AURAS,
        ))
        self.ward = CurrentProtectionAttachment("ward@1", "bear@2", "A", 7)
        self.other = CurrentProtectionAttachment("other@1", "bear@2", "B", 6)

    def check(self, expected, *specs, current=None, aura=True, batch=()):
        rows = [ability_fragment_to_dict(spec) for spec in specs]
        self.assertIs(expected, protection_verdict(
            {"ability_fragments": rows}, self.white,
            retaining_aura=current.incarnation if aura and current else None,
            retaining_attachment=current, simultaneous_sources=batch,
        ))

    def test_self_and_all_auras_filter_per_grant(self):
        allow, block = ProtectionVerdict.ALLOWED, ProtectionVerdict.BLOCKED
        self.check(allow, self.self_only, current=self.ward)
        self.check(block, self.self_only, current=self.other)
        for current in (self.ward, self.other):
            self.check(allow, self.all_auras, current=current)
            for grants in ((self.all_auras, self.independent), (self.independent, self.all_auras)):
                self.check(block, *grants, current=current)
        self.check(block, self.all_auras, self.self_only, current=self.other)
        self.check(block, self.all_auras, current=self.other, aura=False)
        self.check(block, self.all_auras, current=replace(self.other, incarnation="bear@1"))
        self.check(ProtectionVerdict.UNRESOLVED, self.all_auras, current=replace(self.other, incarnation="unbound"))
        self.check(block, self.all_auras, current=replace(self.other, target_incarnation="bear@3"))
        self.check(block, self.all_auras, current=replace(self.ward, incarnation="ward@2"))
        self.check(block, self.all_auras)

    def test_closed_retention_replay_and_no_static_authority(self):
        for spec in (self.blessing, self.all_auras):
            self.assertEqual(spec, ProtectionSpec.from_dict(spec.to_dict()))
            row = ability_fragment_to_dict(spec)
            with self.assertRaises(ValueError):
                attached_protection_runtime_dependencies(SimpleNamespace(handlers=({"nested": row},)))
        self.assertEqual({"source_incarnation": "ward@1", "target_incarnation": "bear@2",
                          "controller": "A", "cutoff": 7}, self.scope.to_dict())
        raw = self.all_auras.attachment_retention.to_dict()
        for extra in ({"kind": "unknown"}, {"controller": "A"}, {"cutoff": 7},
                      {"source_incarnation": "ward"}, {"target_incarnation": "ward@1"}):
            with self.assertRaises(ValueError):
                ProtectionAttachmentRetention.from_dict({**raw, **extra})

    def test_blessing_rechecks_window_control_and_incarnation(self):
        allow, block = ProtectionVerdict.ALLOWED, ProtectionVerdict.BLOCKED
        prior = replace(self.other, controller="A", timestamp=7)
        self.check(allow, self.blessing, current=prior, aura=False)
        self.check(allow, self.blessing, current=self.ward)
        self.check(allow, self.all_auras, self.blessing, current=prior)
        self.check(block, self.all_auras, self.blessing, current=self.other)
        self.check(block, self.all_auras, self.blessing, current=prior, aura=False)
        self.check(block, self.blessing, self.independent, current=prior)
        for stale in (self.other, replace(prior, timestamp=8), replace(prior, target_incarnation="bear@3"),
                      replace(self.ward, incarnation="ward@2"), replace(prior, timestamp=True)):
            self.check(block, self.blessing, current=stale, batch={"ward@1"})
        self.check(allow, self.blessing, current=prior)

    def test_simultaneous_entry_uses_live_incarnation_and_unwinds(self):
        source = SimpleNamespace(zone="battlefield", logical_object_id="ward@2")
        entering = SimpleNamespace(zone="graveyard", object_id="other")
        state = SimpleNamespace(cards={"ward": source, "other": entering})
        live = replace(self.blessing, attachment_retention=replace(self.scope, source_incarnation="ward@2"))
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with simultaneous_protection_attachment_entries(state, ("ward", "other")):
                batch = simultaneous_attachment_protection_sources(state, entering)
                self.assertEqual(frozenset({"ward@2"}), batch)
                self.check(ProtectionVerdict.ALLOWED, live, batch=batch)
                self.check(ProtectionVerdict.BLOCKED, self.blessing, batch=batch)
                self.check(ProtectionVerdict.BLOCKED, live, self.independent, batch=batch)
                self.assertFalse(simultaneous_attachment_protection_sources(SimpleNamespace(), entering))
                raise RuntimeError("abort")
        self.assertFalse(simultaneous_attachment_protection_sources(state, entering))
        self.check(ProtectionVerdict.BLOCKED, live)

    def test_fixed_compiler_requires_independent_authority_and_live_binding(self):
        from quorune.compiler.attached_protection_exceptions import attached_protection_exception_handler
        from quorune.protection_attachment_exceptions import (
            ALL_AURAS_CAPABILITY, bind_attached_protection_exceptions,
        )

        line = "Enchanted creature has protection from white. This effect doesn't remove all Auras."
        _, handler, deps = attached_protection_exception_handler(line)
        self.assertIn(ALL_AURAS_CAPABILITY, deps)
        required = attached_protection_runtime_dependencies(SimpleNamespace(handlers=(handler,)))
        self.assertIn(ALL_AURAS_CAPABILITY, required)
        self.assertIsNone(attached_protection_exception_handler(line.replace("all Auras", "all permanents")))

        @dataclass(frozen=True)
        class Node:
            add_ability_fragments: tuple

        node = Node(tuple(handler["modifier"]["add_ability_fragments"]))
        with self.assertRaises(ValueError):
            bind_attached_protection_exceptions(node, "ward@1")
        bound = bind_attached_protection_exceptions(node, "ward@1", "bear@2")
        self.assertEqual((ability_fragment_to_dict(self.all_auras),), bound.add_ability_fragments)
        self.check(ProtectionVerdict.ALLOWED, self.all_auras, current=self.other)
        self.assertIs(ProtectionVerdict.UNRESOLVED, protection_verdict(
            {"ability_fragments": node.add_ability_fragments}, self.white,
            retaining_aura=self.other.incarnation, retaining_attachment=self.other,
        ))
        self.assertIs(ProtectionVerdict.UNRESOLVED, protection_verdict(
            {"ability_fragments": bound.add_ability_fragments}, self.white,
            retaining_aura=self.ward.incarnation, retaining_attachment=self.other,
        ))
        second = bind_attached_protection_exceptions(node, "ward@3", "bear@4")
        self.assertNotEqual(bound, second)
        self.assertEqual(bound, bind_attached_protection_exceptions(node, "ward@1", "bear@2"))
