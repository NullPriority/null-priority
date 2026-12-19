"""Focused B2w4 live CommanderEngine tests for CR 614.1 and CR 614.2."""

from __future__ import annotations

import unittest

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.damage import (
    commit_prepared_damage_batch,
    damage_proposal,
    prepare_damage_batch,
    resolve_damage_batch,
    source_snapshot,
)
from quorune.damage_prevention import (
    DamageModifierDuration,
    DamageRedirectionEffect,
    DamageSubject,
)
from quorune.model import GameState
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.replacement.applicability import (
    DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD,
    condition_matches,
)
from quorune.replacement_effects import ReplaceableEvent, ReplacementChoiceRequired
from quorune.replacement_shield_model import (
    ResolvedNextSourceDamageReflect,
    ResolvedUnblockedAttackerRedirect,
)


class Cr614Wave4LiveTests(DamageReplacementPipelineBase):
    def test_cr614_1_continuous_replacement_applies_at_event_time_not_locked_in(self):
        session = self.session(6140101, players=4)
        engine = session.engine
        furnace = self.add_permanent(engine, seat="A", name="Furnace of Rath", ref="a-furnace")
        source = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="a-source")

        # Positive: Furnace on the battlefield doubles the damage event at event time (2 -> 4).
        first = prepare_damage_batch(
            engine,
            (self.proposal(engine, source=source, target="B", amount=2, event_id="d1"),),
        )
        commit_prepared_damage_batch(engine, first)
        self.assertEqual(36, engine.state.players["B"].life)
        self.assertTrue(first.events[0].applied_effects)

        # Negative: removing Furnace before the next identical event means it is NOT locked in (2 -> 2).
        engine.state.players["A"].zones["battlefield"].remove(furnace.object_id)
        furnace.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(furnace.object_id)
        second = prepare_damage_batch(
            engine,
            (self.proposal(engine, source=source, target="B", amount=2, event_id="d2"),),
        )
        commit_prepared_damage_batch(engine, second)
        self.assertEqual(34, engine.state.players["B"].life)
        self.assertEqual((), second.events[0].applied_effects)

        # Interaction: returning Furnace alongside a redirection shield (B -> C) applies both
        # continuously as the event happens, redirecting 4 damage to C without touching B.
        engine.state.players["A"].zones["graveyard"].remove(furnace.object_id)
        furnace.zone = "battlefield"
        engine.state.players["A"].zones["battlefield"].append(furnace.object_id)
        redir = DamageRedirectionEffect(
            redirection_id="b2w4-redir",
            source_id="effect:b2w4-redir",
            controller="B",
            subject=DamageSubject("B", "player", "B"),
            destination=DamageSubject("C", "player", "C"),
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=engine.state.turn_sequence,
            label="Redirect B to C",
        )
        engine.state.damage_redirections.append(redir)
        with self.assertRaises(ReplacementChoiceRequired) as pending:
            prepare_damage_batch(
                engine,
                (self.proposal(engine, source=source, target="B", amount=2, event_id="d3"),),
            )
        self.assertEqual("B", pending.exception.pending.choice.chooser)
        self.assertIn(redir.effect_id, pending.exception.pending.choice.options)
        third = prepare_damage_batch(
            engine,
            (self.proposal(engine, source=source, target="B", amount=2, event_id="d3"),),
            selections=(redir.effect_id,),
        )
        self.assertEqual("C", third.events[0].affected_player)
        self.assertEqual(4, third.events[0].payload["amount"])
        commit_prepared_damage_batch(engine, third)
        self.assertEqual(34, engine.state.players["B"].life)
        self.assertEqual(36, engine.state.players["C"].life)
        self.assertEqual([], engine.state.damage_redirections)

        # Replay: checkpoint envelope round-trip preserves exact authoritative state hash.
        expected_hash = authoritative_state_hash(engine.state)
        envelope = checkpoint_envelope(engine.state)
        restored = GameState.from_dict(envelope["state"])
        self.assertEqual(expected_hash, authoritative_state_hash(restored))
        self.assertEqual(34, restored.players["B"].life)
        self.assertEqual(36, restored.players["C"].life)

    def test_cr614_2_source_color_and_self_exclusion_replace_selectively_live(self):
        session = self.session(6140201, players=4)
        engine = session.engine
        jaya = self.add_permanent(engine, seat="A", name="Jaya, Venerated Firemage", ref="a-jaya")
        red_source = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="a-mishra")
        white_source = self.add_permanent(engine, seat="A", name="White Knight", ref="a-knight")

        # Positive (red, other), negative (white), and self-exclusion (Jaya itself) in one batch.
        prepared = prepare_damage_batch(
            engine,
            (
                self.proposal(engine, source=red_source, target="B", amount=2, event_id="d-red"),
                self.proposal(engine, source=white_source, target="C", amount=2, event_id="d-white"),
                self.proposal(engine, source=jaya, target="D", amount=2, event_id="d-self"),
            ),
        )
        by_id = {event.event_id: event for event in prepared.events}
        self.assertEqual(3, by_id["d-red"].payload["amount"])
        self.assertTrue(by_id["d-red"].applied_effects)
        self.assertEqual(2, by_id["d-white"].payload["amount"])
        self.assertEqual((), by_id["d-white"].applied_effects)
        self.assertEqual(2, by_id["d-self"].payload["amount"])
        self.assertEqual((), by_id["d-self"].applied_effects)

        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(37, engine.state.players["B"].life)
        self.assertEqual(38, engine.state.players["C"].life)
        self.assertEqual(38, engine.state.players["D"].life)

        # Direct applicability predicate check for red-or-artifact source matching.
        cond = {DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD: True}
        red_evt = ReplaceableEvent("e-r", "damage", "B", payload={"source_colors": ["R"], "source_types": ["creature"]})
        art_evt = ReplaceableEvent("e-a", "damage", "B", payload={"source_colors": [], "source_types": ["artifact"]})
        wht_evt = ReplaceableEvent("e-w", "damage", "B", payload={"source_colors": ["W"], "source_types": ["creature"]})
        nondmg_evt = ReplaceableEvent("e-n", "draw", "B", payload={"source_colors": ["R"], "source_types": ["artifact"]})
        self.assertTrue(condition_matches(cond, red_evt))
        self.assertTrue(condition_matches(cond, art_evt))
        self.assertFalse(condition_matches(cond, wht_evt))
        self.assertFalse(condition_matches(cond, nondmg_evt))

    def test_cr614_2_last_known_source_properties_apply_after_source_leaves_battlefield(self):
        session = self.session(6140202, players=4)
        engine = session.engine
        self.add_permanent(engine, seat="A", name="Jaya, Venerated Firemage", ref="a-jaya")
        red_source = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="a-mishra")
        white_source = self.add_permanent(engine, seat="A", name="White Knight", ref="a-knight")

        # Pin last-known source snapshots while both sources are on the battlefield.
        red_lki = source_snapshot(engine, red_source.ref, controller="A", combat=False)
        white_lki = source_snapshot(engine, white_source.ref, controller="A", combat=False)
        self.assertIn("R", red_lki.colors)
        self.assertNotIn("R", white_lki.colors)

        # Remove both sources to the graveyard (CR 400.7 incarnation change).
        for card in (red_source, white_source):
            engine.state.players["A"].zones["battlefield"].remove(card.object_id)
            card.zone = "graveyard"
            card.zone_change_counter += 1
            engine.state.players["A"].zones["graveyard"].append(card.object_id)

        # Jaya still replaces damage from the departed red source via pinned LKI, and skips white.
        prepared = prepare_damage_batch(
            engine,
            (
                damage_proposal(
                    engine,
                    proposal_id="lki-red",
                    actor="A",
                    source_ref=red_source.ref,
                    target="B",
                    amount=2,
                    combat=False,
                    reason="cr614.2 lki red",
                    source_override=red_lki,
                ),
                damage_proposal(
                    engine,
                    proposal_id="lki-white",
                    actor="A",
                    source_ref=white_source.ref,
                    target="C",
                    amount=2,
                    combat=False,
                    reason="cr614.2 lki white",
                    source_override=white_lki,
                ),
            ),
        )
        by_id = {event.event_id: event for event in prepared.events}
        self.assertEqual(3, by_id["lki-red"].payload["amount"])
        self.assertTrue(by_id["lki-red"].applied_effects)
        self.assertEqual(2, by_id["lki-white"].payload["amount"])
        self.assertEqual((), by_id["lki-white"].applied_effects)
        commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(37, engine.state.players["B"].life)
        self.assertEqual(38, engine.state.players["C"].life)

    def test_cr614_2_pinned_source_incarnation_redirection_and_reflection(self):
        session = self.session(6140203, players=4)
        engine = session.engine
        attacker = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="a-mishra")
        other = self.add_permanent(engine, seat="A", name="White Knight", ref="a-knight")
        pinned_lid = attacker.logical_object_id

        commit_continuous_effect(
            engine.state,
            ResolvedUnblockedAttackerRedirect(
                effect_id="MST1",
                source_id="mirror-strike",
                protected_player="B",
                attacker_object_id=attacker.object_id,
                attacker_logical_object_id=pinned_lid,
                timestamp=1,
            ),
        )

        # Positive: pinned attacker's combat damage to B redirects to A.
        p1 = prepare_damage_batch(
            engine,
            (self.proposal(engine, source=attacker, target="B", amount=3, combat=True, event_id="m1"),),
        )
        commit_prepared_damage_batch(engine, p1)
        self.assertEqual(40, engine.state.players["B"].life)
        self.assertEqual(37, engine.state.players["A"].life)

        # Negative: different attacker is NOT redirected.
        p2 = prepare_damage_batch(
            engine,
            (self.proposal(engine, source=other, target="B", amount=2, combat=True, event_id="m2"),),
        )
        commit_prepared_damage_batch(engine, p2)
        self.assertEqual(38, engine.state.players["B"].life)
        self.assertEqual(37, engine.state.players["A"].life)

        # Interaction (CR 400.7): new incarnation of same physical object does NOT match old shield.
        attacker.zone_change_counter += 1
        self.assertNotEqual(pinned_lid, attacker.logical_object_id)
        p3 = prepare_damage_batch(
            engine,
            (self.proposal(engine, source=attacker, target="B", amount=3, combat=True, event_id="m3"),),
        )
        commit_prepared_damage_batch(engine, p3)
        self.assertEqual(35, engine.state.players["B"].life)
        self.assertEqual(37, engine.state.players["A"].life)

        # Reflection shield pinned to new incarnation ignores other sources, reflects once, then expires.
        commit_continuous_effect(
            engine.state,
            ResolvedNextSourceDamageReflect(
                effect_id="EFA1",
                source_id="eye-for-an-eye",
                protected_player="B",
                chosen_source_id=attacker.object_id,
                chosen_source_logical_id=attacker.logical_object_id,
                timestamp=2,
            ),
        )
        resolve_damage_batch(
            engine,
            (self.proposal(engine, source=other, target="B", amount=1, event_id="e-miss"),),
        )
        self.assertEqual(34, engine.state.players["B"].life)
        self.assertEqual(37, engine.state.players["A"].life)

        resolve_damage_batch(
            engine,
            (self.proposal(engine, source=attacker, target="B", amount=4, event_id="e-hit"),),
        )
        self.assertEqual(30, engine.state.players["B"].life)
        self.assertEqual(33, engine.state.players["A"].life)

        # Consumed shield does not reflect a second hit from the same source.
        resolve_damage_batch(
            engine,
            (self.proposal(engine, source=attacker, target="B", amount=2, event_id="e-after"),),
        )
        self.assertEqual(28, engine.state.players["B"].life)
        self.assertEqual(33, engine.state.players["A"].life)


if __name__ == "__main__":
    unittest.main()
