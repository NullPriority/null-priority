"""CR 701.69a and 702.2b. Healing clears marks on a single incarnation."""

import json

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.damage_results import (
    DamageResultError,
    HealIntent,
    clear_permanent_damage,
    consume_deathtouch_damage_checks,
    heal_permanent,
)
from quorune.engine import CommanderEngine
from quorune.model import GameState
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope


class HealTests(DamageReplacementPipelineBase):
    def marked_pair(self):
        engine = self.session(701690, players=3).engine
        subject = self.add_permanent(engine, seat="B", name="White Knight", ref="wounded")
        other = self.add_permanent(engine, seat="C", name="White Knight", ref="bystander")
        subject.counters["+1/+1"] = 4
        subject.marked_damage = 3
        other.marked_damage = 1
        return engine, subject, other

    def test_passive_healing_uses_current_controller_and_preserves_other_marks(self):
        engine, subject, other = self.marked_pair()
        state = engine.state
        intent = HealIntent(subject.object_id, subject.logical_object_id)
        # The controller can change while the permanent remains the same object.
        state.players["B"].zones["battlefield"].remove(subject.object_id)
        state.players["A"].zones["battlefield"].append(subject.object_id)
        subject.controller = "A"
        self.assertEqual("B", subject.owner)
        for viewer in ("pilot:A", "pilot:B", "pilot:C"):
            projection = StateProjector(self.db, state)
            self.assertEqual(3, projection._obj(subject, viewer)["dmg"])
            self.assertEqual(1, projection._obj(other, viewer)["dmg"])
        before_life = {seat: player.life for seat, player in state.players.items()}
        self.assertEqual(3, heal_permanent(engine, intent))
        self.assertEqual(0, subject.marked_damage)
        self.assertEqual({"+1/+1": 4}, subject.counters)
        self.assertEqual(1, other.marked_damage)
        self.assertEqual(before_life, {seat: player.life for seat, player in state.players.items()})
        event = state.events[-1]
        self.assertEqual(("damage.healed", "A"), (event.code, event.actor))
        self.assertEqual({"target": subject.ref, "amount": 3}, event.details)
        self.assertEqual([subject.object_id], event.changed_objects)
        for viewer in ("pilot:A", "pilot:B", "pilot:C"):
            projection = StateProjector(self.db, state)
            public = projection._obj(subject, viewer)
            self.assertNotIn("dmg", public)
            self.assertEqual(1, projection._obj(other, viewer)["dmg"])
            self.assertTrue(projection._event_visible(event, viewer))
            serialized = json.dumps([public, event.summary, event.details])
            self.assertNotIn(subject.object_id, serialized)
            self.assertNotIn(subject.logical_object_id, serialized)

    def test_explicit_actor_and_single_heal_from_restored_checkpoint(self):
        engine, subject, other = self.marked_pair()
        intent = HealIntent(subject.object_id, subject.logical_object_id, actor="C")
        snapshot = checkpoint_envelope(engine.state)
        restored = CommanderEngine(self.db, GameState.from_dict(snapshot["state"]), engine.semantics)
        for host in (engine, restored):
            self.assertEqual(snapshot["state_hash"], authoritative_state_hash(host.state))
            self.assertEqual(3, heal_permanent(host, intent))
            self.assertEqual(1, host.state.cards[other.object_id].marked_damage)
            event = host.state.events[-1]
            self.assertEqual(("C", "damage.healed", 3), (event.actor, event.code, event.details["amount"]))
            after = authoritative_state_hash(host.state)
            self.assertEqual(0, heal_permanent(host, intent))
            self.assertEqual(after, authoritative_state_hash(host.state))
            self.assertEqual([event], [row for row in host.state.events if row.code == "damage.healed"])
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored.state))
        self.assertEqual(engine.state.events[-1], restored.state.events[-1])

    def test_stale_or_inactive_healing_fails_before_mutation(self):
        engine, subject, other = self.marked_pair()
        for intent in (
            HealIntent("missing", subject.logical_object_id),
            HealIntent(subject.object_id, other.logical_object_id),
            HealIntent(subject.object_id, subject.logical_object_id, actor="D"),
            HealIntent(subject.object_id, subject.logical_object_id, actor=""),
        ):
            with self.subTest(intent=intent):
                before = authoritative_state_hash(engine.state)
                size = len(engine.state.events)
                with self.assertRaises(DamageResultError):
                    heal_permanent(engine, intent)
                self.assertEqual(before, authoritative_state_hash(engine.state))
                self.assertEqual(size, len(engine.state.events))
        original = HealIntent(subject.object_id, subject.logical_object_id)
        subject.phased_out = True
        with self.assertRaises(DamageResultError):
            heal_permanent(engine, original)
        subject.phased_out = False
        subject.zone_change_counter += 2
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(DamageResultError):
            heal_permanent(engine, original)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual((3, 1), (subject.marked_damage, other.marked_damage))

    def test_healing_preserves_deathtouch_check_until_consumed(self):
        engine, subject, other = self.marked_pair()
        subject.deathtouch_damage = other.deathtouch_damage = True
        intent = HealIntent(subject.object_id, subject.logical_object_id)
        self.assertEqual(3, heal_permanent(engine, intent))
        self.assertEqual(0, subject.marked_damage)
        self.assertTrue(subject.deathtouch_damage)
        self.assertEqual(0, heal_permanent(engine, intent))
        self.assertTrue(subject.deathtouch_damage)
        consume_deathtouch_damage_checks(engine, (subject.object_id,))
        self.assertFalse(subject.deathtouch_damage)
        self.assertTrue(other.deathtouch_damage)
        # Lifecycle clearing retains its prior semantics and never emits a heal.
        self.assertTrue(clear_permanent_damage(
            engine, other.object_id, logical_object_id=other.logical_object_id,
        ))
        self.assertEqual((0, False), (other.marked_damage, other.deathtouch_damage))
        self.assertEqual(1, sum(event.code == "damage.healed" for event in engine.state.events))

    def test_heal_removes_committed_marks_without_rewriting_dealt_damage(self):
        from _quorune_rules_native import committed_permanent_damage_totals
        from quorune.damage import resolve_damage_batch
        from quorune.damage_results import damage_dealt_by_sources

        engine = self.session(701691, players=4).engine
        named = self.add_permanent(engine, seat="A", name="White Knight", ref="named-source")
        other = self.add_permanent(engine, seat="C", name="White Knight", ref="other-source")
        subject = self.add_permanent(engine, seat="B", name="Daunting Defender", ref="defender")
        separate = self.add_permanent(engine, seat="D", name="White Knight", ref="other-target")
        subject.counters["+1/+1"] = 10
        named.temporary_keywords.append("Deathtouch")
        proposals = tuple(
            self.proposal(engine, source=dealer, target=target, amount=amount, event_id=event_id)
            for dealer, target, amount, event_id in (
                (named, subject, 3, "heal:partial"),
                (other, subject, 6, "heal:unrelated"),
                (other, separate, 1, "heal:separate"),
            )
        )
        result = resolve_damage_batch(engine, proposals)
        expected = [
            (subject.object_id, subject.logical_object_id, 7, True),
            (separate.object_id, separate.logical_object_id, 1, False),
        ]
        self.assertEqual(expected, committed_permanent_damage_totals(result.events))
        self.assertEqual([1, 1, 0], [hit.prevented_amount for hit in result.events])
        self.assertEqual(2, damage_dealt_by_sources(
            result.events, source_logical_object_ids=(named.logical_object_id,),
        ))
        self.assertEqual((7, True), (subject.marked_damage, subject.deathtouch_damage))
        intent = HealIntent(subject.object_id, subject.logical_object_id, actor="D")
        self.assertEqual(7, heal_permanent(engine, intent))
        self.assertEqual((0, True), (subject.marked_damage, subject.deathtouch_damage))
        self.assertEqual(1, separate.marked_damage)
        self.assertEqual({"+1/+1": 10}, subject.counters)
        self.assertEqual(expected, committed_permanent_damage_totals(result.events))

    def test_apply_heal_dispatch_privacy_and_mutation_guards(self):
        from unittest.mock import patch

        from quorune.effect_runtime.damage_life_and_turns import _apply_heal
        from quorune.errors import GameRuleError

        engine, subject, other = self.marked_pair()
        subject.deathtouch_damage = True
        for bad in (
            {"op": "heal", "target": subject.ref, "passive": "yes"},
            {"op": "heal", "target": "", "passive": True},
            {"op": "heal", "target": subject.ref, "passive": True, "extra": 1},
            {"op": "other", "target": subject.ref, "passive": True},
        ):
            before = authoritative_state_hash(engine.state)
            with self.subTest(bad=bad), self.assertRaises(GameRuleError):
                _apply_heal(engine, bad, actor="A", operation="heal", reason="bad")
            self.assertEqual(before, authoritative_state_hash(engine.state))
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            _apply_heal(engine, {"op": "heal", "target": subject.ref, "passive": False},
                        actor="D", operation="heal", reason="inactive")
        self.assertEqual(before, authoritative_state_hash(engine.state))

        snapshot = checkpoint_envelope(engine.state)
        replayed = CommanderEngine(self.db, GameState.from_dict(snapshot["state"]), engine.semantics)
        for host in (engine, replayed):
            removed = _apply_heal(
                host, {"op": "heal", "target": subject.ref, "passive": True},
                actor="A", operation="heal", reason="dispatch heal",
            )
            self.assertEqual(3, removed)
            live = host.state.cards[subject.object_id]
            self.assertEqual((0, True), (live.marked_damage, live.deathtouch_damage))
            self.assertEqual(1, host.state.cards[other.object_id].marked_damage)
            event = host.state.events[-1]
            self.assertEqual(("damage.healed", "B"), (event.code, event.actor))
            for viewer in ("pilot:A", "pilot:B", "pilot:C"):
                serialized = json.dumps([StateProjector(self.db, host.state)._obj(live, viewer), event.details])
                self.assertNotIn(subject.object_id, serialized)
                self.assertNotIn(subject.logical_object_id, serialized)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(replayed.state))

        def mutant_clear_deathtouch(card):
            removed = card.marked_damage
            card.marked_damage = 0
            card.deathtouch_damage = False
            return removed

        with patch("quorune.damage_results._remove_marked_damage", side_effect=mutant_clear_deathtouch):
            eng2, subj2, _ = self.marked_pair()
            subj2.deathtouch_damage = True
            _apply_heal(eng2, {"op": "heal", "target": subj2.ref, "passive": True},
                        actor="A", operation="heal", reason="mutant")
            with self.assertRaises(AssertionError):
                self.assertTrue(subj2.deathtouch_damage)

        with patch("quorune.damage_results._damage_subject",
                   side_effect=lambda host, oid, logical_object_id: host.state.cards[oid]):
            eng3, subj3, _ = self.marked_pair()
            subj3.zone_change_counter += 2
            with self.assertRaises(AssertionError):
                with self.assertRaises(DamageResultError):
                    heal_permanent(eng3, HealIntent(subj3.object_id, subj3.logical_object_id))
