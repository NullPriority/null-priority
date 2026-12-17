from __future__ import annotations

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from quorune.damage_prevention import collect_damage_modifier_effects
from quorune.damage_prevention_scope import AbsorbLimit, DamageModifierError
from quorune.damage_source import DamageSourceSnapshot
from quorune.damage_values import DamageProposal, DamageRecipientSnapshot
from quorune.replacement import (
    ReplacementEffect, ReplacementEffectError, ReplacementEventBatch,
    advance_replacement_batch,
)


class AbsorbTests(unittest.TestCase):
    def setUp(self):
        self.card = SimpleNamespace(
            zone="battlefield", phased_out=False, ref="b1",
            logical_object_id="private-target-id",
        )
        self.data = {"absorb_instances": [2]}
        self.host = SimpleNamespace(
            state=SimpleNamespace(
                cards={"b": self.card}, damage_prevention_shields=[], damage_redirections=[],
            ),
            _effective_card_data=lambda card: self.data,
        )

    def packet(self, key, amount=3, *, seat="A", combat=False, locked=False):
        return DamageProposal(
            proposal_id=key, reason="fixture", combat=combat,
            amount=amount, unpreventable=locked,
            source=DamageSourceSnapshot(
                ref=seat + "1", object_id=seat + "-object",
                logical_object_id=seat + "-private-source-id",
                controller=seat, owner=seat, zone="battlefield",
                types=("creature",),
            ),
            recipient=DamageRecipientSnapshot(
                ref="b1", kind="permanent", controller="B", owner="B",
                types=("creature",), object_id="b",
                logical_object_id="private-target-id",
            ),
        )

    def resolve(self, *packets, choices=(), restore=False):
        effects = collect_damage_modifier_effects(self.host, proposals=packets)
        batch = ReplacementEventBatch(
            batch_id="damage:" + packets[0].proposal_id,
            events=tuple(packet.event() for packet in packets),
            apnap_order=("A", "B", "C", "D"),
        )
        if restore:
            batch = ReplacementEventBatch.from_dict(json.loads(json.dumps(batch.to_dict())))
            effects = tuple(
                ReplacementEffect.from_dict(json.loads(json.dumps(effect.to_dict())))
                for effect in effects
            )
        return advance_replacement_batch(batch, effects, selections=choices)

    def amounts(self, *packets, choices=()):
        progress = self.resolve(*packets, choices=choices)
        self.assertIsNone(progress.pending)
        return [event.payload["amount"] for event in progress.batch.events]

    def test_combat_effect_and_unpreventable(self):
        for combat in (True, False):
            self.assertEqual([1], self.amounts(self.packet("one", combat=combat)))
            self.assertEqual([3], self.amounts(self.packet("two", combat=combat, locked=True)))
        self.assertEqual([0], self.amounts(self.packet("small", 1)))
        self.card.phased_out = True
        self.assertEqual([3], self.amounts(self.packet("out")))
        self.card.phased_out = False
        self.card.logical_object_id = "returned"
        self.assertEqual([3], self.amounts(self.packet("old")))

    def test_sources_and_event_reset(self):
        self.assertEqual([4], self.amounts(self.packet("six", 6)))
        self.assertEqual([1, 1], self.amounts(self.packet("one"), self.packet("two", seat="C")))
        self.assertEqual([1], self.amounts(self.packet("later")))
        self.assertEqual([], self.host.state.damage_prevention_shields)

    def test_split_packet_allocation_and_replay(self):
        packets = (self.packet("left"), self.packet("right"))
        pending = self.resolve(*packets).pending
        self.assertEqual("B", pending.choice.chooser)
        allocation, = pending.prevention_allocations
        self.assertEqual(2, allocation.available)
        self.assertTrue(allocation.allocation_required)
        self.assertNotIn("private", allocation.effect_id)
        choice = {"effect_id": allocation.effect_id, "allocation": {"left": 2}}
        first = self.resolve(*packets, choices=(choice,))
        self.assertIsNone(first.pending)
        self.assertEqual([1, 3], [row.payload["amount"] for row in first.batch.events])
        replay = self.resolve(*packets, choices=(choice,), restore=True)
        self.assertEqual(first.batch, replay.batch)
        self.assertEqual([3, 1], self.amounts(*reversed(packets), choices=(choice,)))
        self.assertEqual(pending, self.resolve(*packets).pending)

    def test_separate_instances_and_effective_override(self):
        self.data = {"keywords": ["Absorb 1"]}
        packet = self.packet("three")
        self.assertEqual([2], self.amounts(packet))
        self.data["absorb_instances"] = [1, 1]
        options = self.resolve(packet).pending.choice.options
        self.assertEqual(2, len(set(options)))
        for effect in options:
            self.assertEqual([1], self.amounts(packet, choices=(effect,)))
        self.data["absorb_instances"] = []
        self.assertEqual([3], self.amounts(packet))

    def test_invalid_instances(self):
        for value in (None, "2", [True], [1, -1], [1.5]):
            with self.assertRaises(DamageModifierError):
                AbsorbLimit.instances({"absorb_instances": value})

    def test_rejected_allocation_preserves_budget(self):
        packets = self.packet("left"), self.packet("right")
        before = self.resolve(*packets)
        effect, = before.pending.choice.options
        for allocation in ({"left": 3}, {"left": 1}, {"other": 2}):
            with self.assertRaises(ReplacementEffectError):
                self.resolve(*packets, choices=({"effect_id": effect, "allocation": allocation},))
            self.assertEqual(before, self.resolve(*packets))
        selected = {"effect_id": effect, "allocation": {"left": 1, "right": 1}}
        self.assertEqual([2, 2], self.amounts(*packets, choices=(selected,)))

    def test_independent_recipients_and_source_incarnations(self):
        first = self.packet("first")
        self.host.state.cards["d"] = SimpleNamespace(
            zone="battlefield", phased_out=False, ref="d1", logical_object_id="second-target",
        )
        second = replace(first, proposal_id="second", recipient=replace(
            first.recipient, ref="d1", object_id="d", controller="D",
            owner="D", logical_object_id="second-target",
        ))
        self.assertEqual([1, 1], self.amounts(first, second))
        returned = replace(first, proposal_id="returned", source=replace(
            first.source, logical_object_id="returned-source",
        ))
        self.assertEqual([1, 1], self.amounts(first, returned))
        walker = replace(second, recipient=replace(second.recipient, types=("planeswalker",)))
        self.assertEqual([1, 3], self.amounts(first, walker))

    def test_locked_row_cannot_consume_shared_limit(self):
        locked = self.packet("locked", locked=True)
        open_packet = self.packet("open")
        self.assertEqual([3, 1], self.amounts(locked, open_packet))
        self.assertEqual([1, 3], self.amounts(open_packet, locked))
