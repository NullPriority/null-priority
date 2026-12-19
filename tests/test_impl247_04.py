"""CR 702.64 with real characteristic layers, replacement and commit."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.damage import commit_prepared_damage_batch, prepare_damage_batch
from quorune.damage_prevention import DamageModifierDuration, DamageRedirectionEffect, DamageSubject
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.replacement_effects import ReplacementChoiceRequired, ReplacementEffectError


class AbsorbIntegrationTests(DamageReplacementPipelineBase):
    def stage(self, *values):
        self.game = self.session(702640, players=4)
        engine = self.game.engine
        source, target = (
            self.add_permanent(engine, seat=seat, name="Mishra, Eminent One", ref=f"{seat}-hit")
            for seat in ("A", "B")
        )
        target.annotations["copy_overrides"] = {"keywords": [f"Absorb {n}" for n in values]}
        return engine, self.proposal(engine, source=source, target=target), target

    def test_live_damage_and_permission(self):
        for combat in (False, True):
            for locked, expected in ((False, 1), (True, 3)):
                with self.subTest(combat=combat, locked=locked):
                    engine, hit, target = self.stage(2)
                    packet = replace(
                        hit, combat=combat, unpreventable=locked,
                        effect_controller=None if combat else hit.effect_controller,
                    )
                    prepared = prepare_damage_batch(engine, (packet,))
                    self.assertEqual(0, target.marked_damage)
                    commit_prepared_damage_batch(engine, prepared)
                    self.assertEqual(expected, target.marked_damage)
                    self.assertEqual([], engine.state.damage_prevention_shields)

    def test_split_allocation_rejection_replay_and_reset(self):
        engine, hit, target = self.stage(2)
        packets = (hit, replace(hit, proposal_id="second"))
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ReplacementChoiceRequired) as raised:
            prepare_damage_batch(engine, packets)
        choice = raised.exception.pending
        self.assertEqual("B", choice.choice.chooser)
        effect, = choice.choice.options
        self.assertNotIn(target.logical_object_id, effect)
        with self.assertRaises(ReplacementEffectError):
            prepare_damage_batch(engine, packets, selections=(
                {"effect_id": effect, "allocation": {"second": 3}},
            ))
        selected = ({"effect_id": effect, "allocation": {"second": 2}},)
        prepared = prepare_damage_batch(engine, packets, selections=selected)
        replay = prepare_damage_batch(engine, packets, selections=selected)
        self.assertEqual(prepared.events, replay.events)
        self.assertEqual(prepared.journal, replay.journal)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(4, target.marked_damage)
        later = prepare_damage_batch(engine, (replace(hit, proposal_id="later"),))
        self.assertEqual(1, later.events[0].payload["amount"])

    def test_sources_are_independent(self):
        engine, hit, target = self.stage(2)
        other = self.add_permanent(engine, seat="C", name="Mishra, Eminent One", ref="C-hit")
        packet = self.proposal(engine, source=other, target=target, event_id="other")
        prepared = prepare_damage_batch(engine, (hit, packet))
        self.assertEqual([1, 1], [row.payload["amount"] for row in prepared.events])
        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(2, target.marked_damage)

    def test_independent_copy_instances(self):
        engine, hit, target = self.stage(1, 1)
        with self.assertRaises(ReplacementChoiceRequired) as raised:
            prepare_damage_batch(engine, (hit,))
        options = raised.exception.pending.choice.options
        self.assertEqual(2, len(set(options)))
        for first in options:
            prepared = prepare_damage_batch(engine, (hit,), selections=(first,))
            self.assertEqual(1, prepared.events[0].payload["amount"])
            self.assertEqual(set(options), {item.effect_id for item in prepared.journal})
        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(1, target.marked_damage)

    def redirect(self, engine, target):
        engine.state.damage_redirections.append(DamageRedirectionEffect(
            redirection_id="redirect", source_id="effect:redirect", controller="C",
            subject=DamageSubject("C", "player", "C"),
            destination=DamageSubject(
                target.ref, "permanent", "B", target.object_id, target.logical_object_id, "B",
            ),
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=engine.state.turn_sequence,
        ))
        return self.proposal(
            engine, source=engine.state.cards["fixture:A-hit"], target="C", amount=3, event_id="late",
        )

    def test_redirect_into_absorb_and_locked_damage(self):
        for locked, expected in ((False, 1), (True, 3)):
            engine, _, target = self.stage(2)
            packet = replace(self.redirect(engine, target), unpreventable=locked)
            prepared = prepare_damage_batch(engine, (packet,))
            commit_prepared_damage_batch(engine, prepared)
            self.assertEqual(40, engine.state.players["C"].life)
            self.assertEqual(expected, target.marked_damage)
            self.assertEqual([], engine.state.damage_redirections)

    def test_late_redirect_uses_only_unused_capacity(self):
        for initial, expected in ((1, 2), (2, 3), (3, 4)):
            engine, hit, target = self.stage(2)
            packets = (replace(hit, amount=initial), self.redirect(engine, target))
            prepared = prepare_damage_batch(engine, packets)
            replay = prepare_damage_batch(engine, packets)
            self.assertEqual(prepared.journal, replay.journal)
            commit_prepared_damage_batch(engine, prepared)
            self.assertEqual(expected, target.marked_damage)
            self.assertEqual(40, engine.state.players["C"].life)

    def test_combat_order_private_and_replayable(self):
        engine, hit, target = self.stage(1, 1)
        engine.state.active_player = "A"
        engine.state.phase = "combat"
        engine.state.step = "combat_damage"
        self.assertTrue(engine._apply_combat_assignments([
            {"source": hit.source.ref, "target": target.ref, "amount": 3},
        ]))
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        projector = StateProjector(self.db, engine.state)
        for seat in ("A", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        view = projector._decision("pilot:B")
        serialized = json.dumps(view, sort_keys=True)
        for private in (target.object_id, hit.source.object_id, target.logical_object_id):
            self.assertNotIn(private, serialized)
        effect_ids = sorted(view["ctx"]["prevention_allocations"])
        self.assertEqual(2, len(effect_ids))
        self.game.initial_checkpoint = checkpoint_envelope(engine.state)
        self.game.commands.clear()
        self.game.decisions.clear()
        result = self.game.act("pilot:B", {
            "action_id": "choose", "choices": {"replacement": effect_ids[0]},
        })
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, engine.state.cards[target.object_id].marked_damage)
        with tempfile.TemporaryDirectory() as temporary:
            record = Path(temporary) / "absorb"
            self.game.save(record)
            replay = replay_record(record, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_bounded_redirect_preserves_original_remainder(self):
        engine, _, target = self.stage(2)
        packet = self.redirect(engine, target)
        engine.state.damage_redirections[0] = replace(
            engine.state.damage_redirections[0], maximum_damage=1, creature_destination_only=True,
        )
        prepared = prepare_damage_batch(engine, (packet,))
        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(38, engine.state.players["C"].life)
        self.assertEqual(0, target.marked_damage)

    def test_typed_copy_overrides_display_and_removed_instances(self):
        for instances, expected in (([2], 1), ([], 3)):
            engine, hit, target = self.stage(1)
            target.annotations["copy_overrides"] = {
                "keywords": ["Absorb 1"], "absorb_instances": instances,
            }
            prepared = prepare_damage_batch(engine, (hit,))
            self.assertEqual(expected, prepared.events[0].payload["amount"])

    def test_explicit_spill_precedes_prevention(self):
        from quorune.damage import ExcessRoute, recipient_snapshot

        engine, hit, target = self.stage(2)
        toughness = engine._numeric_stat(target.object_id, "toughness")
        destination = recipient_snapshot(engine, "D", actor="A")
        prepared = prepare_damage_batch(
            engine, (replace(hit, amount=toughness + 3),),
            excess_route=ExcessRoute(hit.proposal_id, destination, "legacy:trample:1"),
        )
        self.assertEqual("legacy:trample:1", prepared.events[-1].event_id)
        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(37, engine.state.players["D"].life)
        self.assertEqual(toughness - 2, target.marked_damage)
        self.assertEqual([0], [row.amount for row in result.excess])

    def test_pending_choice_cannot_move_to_another_instance(self):
        engine, hit, target = self.stage(1, 1)
        with self.assertRaises(ReplacementChoiceRequired) as raised:
            prepare_damage_batch(engine, (hit,))
        original = raised.exception.pending.choice.options[0]
        target.annotations["copy_overrides"] = {"keywords": ["Absorb 2", "Absorb 2"]}
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ReplacementEffectError):
            prepare_damage_batch(engine, (hit,), selections=(original,))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with self.assertRaises(ReplacementChoiceRequired) as changed:
            prepare_damage_batch(engine, (hit,))
        self.assertNotIn(original, changed.exception.pending.choice.options)

    def test_redirect_away_before_or_after_prevention(self):
        for redirect_first, loss in ((True, 3), (False, 1)):
            engine, hit, target = self.stage(2)
            self.redirect(engine, target)
            original = engine.state.damage_redirections[0]
            redirect = replace(original, subject=original.destination, destination=original.subject)
            engine.state.damage_redirections[0] = redirect
            with self.assertRaises(ReplacementChoiceRequired) as raised:
                prepare_damage_batch(engine, (hit,))
            options = raised.exception.pending.choice.options
            self.assertIn(redirect.effect_id, options)
            absorb, = set(options) - {redirect.effect_id}
            selected = redirect.effect_id if redirect_first else absorb
            prepared = prepare_damage_batch(engine, (hit,), selections=(selected,))
            commit_prepared_damage_batch(engine, prepared)
            self.assertEqual(40 - loss, engine.state.players["C"].life)
            self.assertEqual(0, target.marked_damage)
