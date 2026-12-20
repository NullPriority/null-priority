"""Targeted B7-w2 conformance witnesses for actionable CR 702 slice C rules."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
import test_fixed_zone_cast_lifecycles as lifecycle_fixtures
import test_granted_saga_read_ahead as read_ahead_fixtures
import test_impl242_16 as enlist_fixtures
import test_morph_rules as morph_fixtures
from quorune.abilities import parse_activated_abilities
from quorune.activation_usage import ActivationLimit, begin_activation_usage, exhaust_begun_this_turn
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle, current_fixed_zone_cast_designation
from quorune.errors import GameRuleError
from quorune.keyword_abilities import normalized_effective_keywords
from quorune.model import CardInstance, PlayerState
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules import enlist
from quorune.rules.casting.disturb_costs import with_more_than_meets_the_eye_base
from quorune.rules.morph_actions import build_turn_face_up_offer
from quorune.rules.staged_cast_lifecycles import (
    PlotOrigin,
    build_staged_cast_offer,
    commit_staged_cast_lifecycle,
    staged_candidates,
)
from quorune.zone_object_state import mark_fixed_zone_cast_designation


class B7w2EnlistMultipleTests(unittest.TestCase):
    """CR 702.154d — multiple enlist instances function independently."""

    def test_b7w2_702_154d_multiple_enlist_instances_independent_and_reject_partial_binding(self):
        fixture = enlist_fixtures.EnlistLinkTests()
        fixture.setUpClass()
        try:
            game, source, left, right = fixture.setup_attack(70215401)
            keys = fixture.offer(game, source)["instance_keys"]
            self.assertEqual(2, len(keys))
            self.assertEqual(2, len(set(keys)))
            first, second = keys
            # Binding right donor strictly to second instance leaves left untapped.
            plans = enlist.prepare_enlist_costs(
                game.engine, "A", [(source, "D")], {source.ref: {second: right.ref}},
            )
            self.assertEqual(1, len(plans))
            self.assertEqual(second, plans[0].trigger_key)
            # Partial key set must fail closed without tapping either donor.
            with patch.object(enlist, "_linked_trigger_keys", return_value=(second,)):
                with self.assertRaises(GameRuleError):
                    enlist.commit_enlist_costs(game.engine, plans)
            self.assertFalse(left.tapped or right.tapped)
            # Committing both distinct donors binds each to its own instance key.
            both = enlist.prepare_enlist_costs(
                game.engine, "A", [(source, "D")], {source.ref: {first: left.ref, second: right.ref}},
            )
            self.assertEqual({first, second}, {plan.trigger_key for plan in both})
            self.assertEqual({left.object_id, right.object_id}, {plan.donor.object_id for plan in both})
            enlist.commit_enlist_costs(game.engine, both)
            self.assertTrue(left.tapped and right.tapped)
        finally:
            fixture.tearDownClass()


class B7w2ReadAheadRedundancyTests(unittest.TestCase):
    """CR 702.155c — multiple instances of read ahead on the same object are redundant."""

    @classmethod
    def setUpClass(cls):
        read_ahead_fixtures.GrantedSagaReadAheadTests.setUpClass()

    @classmethod
    def tearDownClass(cls):
        read_ahead_fixtures.GrantedSagaReadAheadTests.tearDownClass()

    def test_b7w2_702_155c_printed_and_granted_read_ahead_give_single_choice(self):
        helper = read_ahead_fixtures.GrantedSagaReadAheadTests()
        helper.db = read_ahead_fixtures.GrantedSagaReadAheadTests.db
        witness, session = helper.start()
        engine = session.engine
        # Barbara Wright grants Read Ahead to Love Song of Night and Day, which already has printed Read Ahead.
        witness.add_permanent(engine, seat="C", name="Barbara Wright", ref="extra-read-ahead")
        saga = helper.entrance(witness, session, seat="C", name="Love Song of Night and Day")
        _decision, options = witness.replacement_options(session, "C")
        self.assertEqual({"1", "2", "3"}, {label.rsplit(":", 1)[-1] for label in options})
        witness.choose_replacement(session, "C", next(v for v in options if v.endswith(":chapter:2")))
        saga = session.state.cards[saga.object_id]
        self.assertEqual("battlefield", saga.zone)
        self.assertIn("read ahead", normalized_effective_keywords(engine, saga))
        self.assertEqual(2, saga.counters["lore"])
        # Only one chapter II choice is prompted (redundant instances do not re-prompt a replacement).
        decision = engine.state.pending_decision
        self.assertFalse(decision is not None and decision.kind == "replacement")


class B7w2CraftTests(unittest.TestCase):
    """CR 702.167a & 702.167b — craft routes, sorcery speed, exile self + bare type materials."""

    def test_b7w2_702_167a_craft_routes_are_sorcery_speed_and_exile_source(self):
        routes = parse_activated_abilities(
            card_name="Workshop Relic",
            oracle_text="Craft with artifact {2}{U}",
        )
        self.assertEqual({"craft_battlefield", "craft_graveyard"}, {r.ability_id for r in routes})
        for route in routes:
            self.assertTrue(route.sorcery_speed)
            self.assertTrue(route.exile_source)
            self.assertEqual({"GENERIC": 2, "U": 1}, {k: v for k, v in route.mana.items() if v})

    def test_b7w2_702_167b_bare_type_matches_battlefield_or_graveyard_card(self):
        routes = parse_activated_abilities(
            card_name="Foundry",
            oracle_text="Craft with artifact and a creature {3}",
        )
        by_id = {r.ability_id: r for r in routes}
        self.assertIn("craft_battlefield_graveyard", by_id)
        combo = by_id["craft_battlefield_graveyard"]
        self.assertEqual(("battlefield", "graveyard"), tuple(c.zone for c in combo.choices))
        self.assertEqual(("artifact", "creature"), tuple(c.card_type for c in combo.choices))


class B7w2DisguiseTurnUpTests(unittest.TestCase):
    """CR 702.168d — turning a disguised permanent face up uses no stack and does not trigger ETB."""

    _runtime = morph_fixtures.FixedManaMorphRuntimeTests
    setUpClass = classmethod(_runtime.setUpClass.__func__)
    tearDownClass = classmethod(_runtime.tearDownClass.__func__)
    session = _runtime.session
    add_card = _runtime.add_card
    prepare_priority = staticmethod(_runtime.prepare_priority)
    resolve_spell_with_passes = staticmethod(_runtime.resolve_spell_with_passes)
    cast_face_down = _runtime.cast_face_down

    def test_b7w2_702_168d_turn_face_up_uses_no_stack_and_does_not_trigger_etb(self):
        session = self.session(70216804)
        engine = session.engine
        card = self.add_card(session, name="Defenestrated Phantom", ref="DISGUISE-ETB")
        engine.state.players["B"].mana_pool.update({"C": 7, "W": 1})
        self.prepare_priority(session)
        self.cast_face_down(session, card, method="disguise")
        incarnation = card.logical_object_id
        events_before = len(engine.state.events)
        offer = build_turn_face_up_offer(engine, "B", card)
        self.assertIsNotNone(offer)
        result = session.act("pilot:B", {"action_id": offer.action_id, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(card.face_down)
        self.assertEqual(incarnation, card.logical_object_id)
        self.assertEqual([], list(engine.state.stack))
        self.assertEqual([], list(engine.state.pending_trigger_batches))
        new_codes = [ev.code for ev in engine.state.events[events_before:]]
        self.assertNotIn("zone.battlefield.enter", new_codes)


class B7w2PlotZoneTests(unittest.TestCase):
    """CR 702.170d & 702.170f — plotted cast without keyword and plot from graveyard."""

    _runtime = lifecycle_fixtures.FixedZoneCastLifecycleRuntimeTests
    setUpClass = classmethod(_runtime.setUpClass.__func__)
    tearDownClass = classmethod(_runtime.tearDownClass.__func__)
    session = _runtime.session
    add_card = _runtime.add_card
    prepare_main = staticmethod(_runtime.prepare_main)

    def test_b7w2_702_170d_plotted_designation_persists_without_plot_keyword(self):
        from quorune.cast_lifecycles import fixed_zone_cast_designation

        spec = compile_fixed_cast_lifecycle(material_line="Plot {1}{R}", oracle_line="Plot {1}{R}", line_index=0)
        card = CardInstance("plot-1", "P1", "o1", "Plain Card", "A", "A", "exile")
        mark_fixed_zone_cast_designation(card, spec=spec, turn_sequence=1, viewers=("A", "B"))
        # Same turn cannot cast via plotted designation.
        state = SimpleNamespace(turn_sequence=1, players={"A": PlayerState("A", "A")})
        self.assertIsNone(fixed_zone_cast_designation(state, card, actor="A"))
        # Next turn allows owner even though card carries no plot keyword text.
        state.turn_sequence = 2
        designation = fixed_zone_cast_designation(state, card, actor="A")
        self.assertIsNotNone(designation)
        self.assertEqual(spec, designation.lifecycle)
        self.assertIsNone(fixed_zone_cast_designation(state, card, actor="B"))

    def test_b7w2_702_170f_plot_from_graveyard_exiles_from_graveyard_and_rejects_wrong_turn(self):
        session = self.session(70217006)
        engine = session.engine
        card = self.add_card(session, name="Plot Lifecycle Fixture", ref="PLOT-GY", zone="graveyard")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_main(session)
        wrong_turn = PlotOrigin("A", card.logical_object_id, "graveyard", engine.state.turn_sequence + 1, "gy-grant")
        with patch.object(type(engine.turn_priority), "plot_origins", create=True, return_value=(wrong_turn,)):
            self.assertIsNone(build_staged_cast_offer(engine, "A", card))
            self.assertNotIn(card, list(staged_candidates(engine, "A")))
        grant = PlotOrigin("A", card.logical_object_id, "graveyard", engine.state.turn_sequence, "gy-grant")
        with patch.object(type(engine.turn_priority), "plot_origins", create=True, return_value=(grant,)):
            self.assertIn(card, list(staged_candidates(engine, "A")))
            offer = build_staged_cast_offer(engine, "A", card)
            self.assertIsNotNone(offer)
            # Clear the pending priority decision only inside the direct special-action commit check.
            engine.state.pending_decision = None
            commit_staged_cast_lifecycle(engine, seat="A", response={**offer.to_dict(), "pay": "auto"})
        self.assertEqual("exile", card.zone)
        self.assertIsNotNone(current_fixed_zone_cast_designation(card))
        self.assertNotIn(card.object_id, engine.state.players["A"].zones["graveyard"])


class B7w2ExhaustTurnStartTests(unittest.TestCase):
    """CR 702.177b — beginning to activate an exhaust ability records the turn on the player."""

    def test_b7w2_702_177b_seat_exhaust_marker_is_per_player_and_turn_scoped(self):
        player_a = PlayerState("A", "A")
        player_b = PlayerState("B", "B")
        self.assertFalse(exhaust_begun_this_turn(player_a, 5))
        begin_activation_usage(player_a, ActivationLimit.EXHAUST_ONCE, 5)
        self.assertTrue(exhaust_begun_this_turn(player_a, 5))
        self.assertFalse(exhaust_begun_this_turn(player_b, 5))
        self.assertFalse(exhaust_begun_this_turn(player_a, 6))
        with self.assertRaises(ValueError):
            exhaust_begun_this_turn(player_a, 4)
