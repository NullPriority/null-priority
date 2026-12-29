"""E2E catalog action tests for Aven Mimeomancer and Shadow Kin.

Covers via unmodified ``game.act(...)`` from ``legal["actions"]`` with zero
direct rule-owner calls and zero ``counters.pop(...)`` mutations:
1. Aven Mimeomancer (``176c0ca2-0ca1-45e2-8412-86de5dbead48``):
   - Live ``compile_oracle_card`` status ``exact`` against default registry.
   - Cast from hand via ``legal["actions"]`` and decline via live
     ``semantic.target`` + optional ``semantic.choice`` (``decline``).
   - Live upkeep trigger -> ``semantic.target`` -> optional ``semantic.choice``
     (``accept``) places a feather counter, sets base P/T to 3/1 (Layer 7b),
     grants Flying (Layer 6) while retaining Trample, persists after LTB,
     stacks with +1/+1 counter (Layer 7c -> 4/2), overwrites intervening
     Layer 7b/6 effect on a second feather counter, and stops affecting the
     old creature when feather counters are removed via ``commit_counter_removals``
     (without transferring to the destination creature).
   - Unique privacy sentinel stays hidden; illegal target/choice payloads roll
     back with unchanged ``authoritative_state_hash``; ``replay(load=True)``
     matches.
2. Shadow Kin (``7ecc506e-bed0-4ae2-9d2f-5143ef63f62c``):
   - Live ``compile_oracle_card`` status ``exact`` against default registry.
   - Cast from hand via ``legal["actions"]``; upkeep trigger runs the 2-step
     non-mutating mill-3 (APNAP order) -> live optional ``semantic.choice``
     over ``current_public_milled_cards`` filtered to creature cards.
   - Choosing a milled creature exiles it and commits a persistent copy
     retaining the upkeep trigger as a Layer 6 ``GrantedTriggeredAbilitySpec``
     that actually fires on upkeep 2 (copying Serra Angel).
   - Declining (``chosen_ref: []``) on upkeep 3 still mills 3 per player with
     no exile or copy.
   - Zero eligible milled creatures auto-continues cleanly with no prompt.
   - Deep-library & hand privacy sentinels remain hidden; illegal/hidden refs
     roll back with unchanged ``authoritative_state_hash``; departed source
     during choice exiles without copying onto the new incarnation;
     ``replay(load=True)`` matches.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_from_dict
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effect_values import ContinuousEffectDuration, ContinuousEffectOrigin
from quorune.continuous_effects import ContinuousEffect, ContinuousOperation, Layer
from quorune.counter_placement import place_counters_on_refs
from quorune.counter_removal import (
    CounterRemoval,
    commit_counter_removals,
    plan_counter_removals,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import upkeep_counter_and_mill_copy as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.condition_schema_common import controller_step_condition
from quorune.zone_transitions import ZoneTransitionOwner


AVEN_NAME = "Aven Mimeomancer"
AVEN_ORACLE_ID = "176c0ca2-0ca1-45e2-8412-86de5dbead48"
SHADOW_KIN_NAME = "Shadow Kin"
SHADOW_KIN_ORACLE_ID = "7ecc506e-bed0-4ae2-9d2f-5143ef63f62c"


class UpkeepCounterAndMillCopyE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Upkeep counter and mill copy",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _effective_pt(self, engine, card) -> tuple[int | None, int | None]:
        data = engine._effective_card_data(card)
        return (
            engine._numeric_stat(card.object_id, "power") if hasattr(engine, "_numeric_stat") else data.get("power"),
            engine._numeric_stat(card.object_id, "toughness") if hasattr(engine, "_numeric_stat") else data.get("toughness"),
        )

    def _effective_keywords(self, engine, card) -> set[str]:
        data = engine._effective_card_data(card)
        return {str(k).casefold() for k in (data.get("keywords") or ())}

    def _stack_library_top(self, game, seat: str, card_names: list[str], *, prefix: str) -> list:
        """Push cards onto the top of ``seat``'s library in drawn order (index 0 is top)."""
        engine = game.engine
        lib = engine.state.players[seat].zones["library"]
        created = []
        for idx, name in enumerate(card_names):
            card = self.add(engine, name, seat=seat, zone="library", ref=f"{prefix}-{seat}-{idx}")
            if card.object_id in lib:
                lib.remove(card.object_id)
            created.append(card)
        for card in reversed(created):
            lib.append(card.object_id)
        return created

    def _add_lands_and_tap_free(self, game, seat: str, lands: list[str], *, prefix: str) -> None:
        for idx, land_name in enumerate(lands):
            self.add(game.engine, land_name, seat=seat, zone="battlefield", ref=f"{prefix}-{seat}-{idx}")

    def _find_cast_action(self, game, seat: str, card_ref: str) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        actions = (decision.get("ctx") or {}).get("legal", {}).get("actions") or []
        match = next(
            (action for action in actions if action.get("action") == "cast" and action.get("card") == card_ref),
            None,
        )
        self.assertIsNotNone(match, f"Expected legal cast action for {card_ref!r} in {actions!r}")
        return match

    def _enter_controller_upkeep(self, game, seat: str = "A") -> None:
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.active_player = seat
        game.state.phase = "beginning"
        game.state.step = "upkeep"
        game.state.phase_index = 1
        game.engine._enter_step()
        game.engine.pump()

    def _pass_priority_until_non_priority(self, game, *, max_steps: int = 24):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            packet = game.packet(principal, full=True) or {}
            decision = packet.get("decision")
            if not decision:
                return None, None
            if decision.get("kind") != "priority":
                return principal, decision
            if not game.state.stack:
                return None, decision
            res = game.act(principal, {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not settle within max_steps")

    def _assert_live_priority_window(self, game, seat: str = "A") -> dict:
        self.priority(game, seat)
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision")
        self.assertIsNotNone(decision, f"Expected priority decision for pilot:{seat}")
        legal = (decision.get("ctx") or {}).get("legal") or {}
        actions = legal.get("actions") or []
        self.assertTrue(actions, f"Expected non-empty legal actions for pilot:{seat}")
        pass_action = find_legal_action(packet, action_id="pass")
        self.assertIsNotNone(pass_action, f"Expected legal pass action in priority window; actions={actions!r}")
        return packet

    def test_upkeep_counter_and_mill_copy_e2e_compile_status_and_specs(self) -> None:
        aven = require_catalog_card(self, self.db, AVEN_NAME)
        shadow = require_catalog_card(self, self.db, SHADOW_KIN_NAME)
        self.assertEqual(aven.oracle_id, AVEN_ORACLE_ID)
        self.assertEqual(shadow.oracle_id, SHADOW_KIN_ORACLE_ID)

        aven_ir = compile_oracle_card(aven, capability_registry=self.registry)
        shadow_ir = compile_oracle_card(shadow, capability_registry=self.registry)
        self.assertEqual(aven_ir.status, "exact")
        self.assertEqual(shadow_ir.status, "exact")
        self.assertEqual(aven_ir.faces[0].nodes[0].node_id, "front:n1")
        self.assertTrue(aven_ir.faces[0].nodes[0].exact)
        self.assertEqual(aven_ir.faces[0].nodes[0].mechanics, ("flying",))
        self.assertEqual(shadow_ir.faces[0].nodes[0].node_id, "front:n1:flash")
        self.assertTrue(shadow_ir.faces[0].nodes[0].exact)
        self.assertEqual(shadow_ir.faces[0].nodes[0].mechanics, ("flash",))

        self.assertEqual(owner.CONTROLLER_UPKEEP, controller_step_condition("upkeep"))
        aven_eff = owner.upkeep_counter_set_pt_keyword_effect()
        shadow_eff = owner.upkeep_each_mill_exile_copy_effect()
        self.assertEqual(
            owner.upkeep_counter_set_pt_keyword_node_capabilities(
                effects=(aven_eff,),
                target_schema=owner.upkeep_counter_set_pt_keyword_target_schema(),
                mechanic_ids=(owner.AVEN_MECHANIC,),
            ),
            owner.AVEN_DEPENDENCIES,
        )
        self.assertEqual(
            owner.upkeep_each_mill_exile_copy_node_capabilities(
                effects=(shadow_eff,),
                target_schema=None,
                mechanic_ids=(owner.SHADOW_KIN_MECHANIC,),
            ),
            owner.SHADOW_KIN_DEPENDENCIES,
        )
        for dep in owner.ALL_DEPENDENCIES:
            self.assertIsNotNone(self.registry.capability(dep), f"Missing capability {dep!r} in default registry")

        with self.assertRaises(ValueError):
            owner.parse_upkeep_counter_set_pt_keyword_effect({**aven_eff, "oracle_text": "bad"})
        with self.assertRaises(ValueError):
            owner.parse_upkeep_counter_set_pt_keyword_effect({**aven_eff, owner.AVEN_FIELD: 2})
        with self.assertRaises(ValueError):
            owner.parse_upkeep_each_mill_exile_copy_effect({**shadow_eff, "oracle_text": "bad"})
        with self.assertRaises(ValueError):
            owner.parse_upkeep_each_mill_exile_copy_effect({**shadow_eff, owner.SHADOW_KIN_FIELD: 2})
        with self.assertRaises(ValueError):
            owner.upkeep_counter_set_pt_keyword_program_dependencies(
                SimpleNamespace(
                    effects=(aven_eff,),
                    target_schema=owner.upkeep_counter_set_pt_keyword_target_schema(),
                    coverage=(owner.AVEN_MECHANIC,),
                    event="step.end",
                    active_zone=owner.ACTIVE_ZONE,
                    event_condition=owner.CONTROLLER_UPKEEP,
                )
            )
        with self.assertRaises(ValueError):
            owner.upkeep_each_mill_exile_copy_program_dependencies(
                SimpleNamespace(
                    effects=(shadow_eff,),
                    target_schema=None,
                    coverage=(owner.SHADOW_KIN_MECHANIC,),
                    event=owner.EVENT,
                    active_zone="graveyard",
                    event_condition=owner.CONTROLLER_UPKEEP,
                )
            )

    def test_upkeep_counter_and_mill_copy_e2e_aven_mimeomancer_cast_and_decline(self) -> None:
        aven_rec = require_catalog_card(self, self.db, AVEN_NAME)
        dreadmaw_rec = require_catalog_card(self, self.db, "Colossal Dreadmaw")
        ring_rec = require_catalog_card(self, self.db, "Sol Ring")
        sentinel = make_unique_sentinel("upkeep-counter-mill-copy", "aven-decline-hand")

        game = self.session(82411000)
        engine = game.engine
        self._add_lands_and_tap_free(game, "A", ["Plains", "Island", "Plains"], prefix="aven-dec-mana")
        aven = self.add(engine, aven_rec.name, seat="A", zone="hand", ref="aven-dec-cast")
        dreadmaw = self.add(engine, dreadmaw_rec.name, seat="B", zone="battlefield", ref="aven-dec-dreadmaw")
        self.add(engine, ring_rec.name, seat="B", zone="hand", ref=sentinel)
        self.prepare(game)

        cast_action = self._find_cast_action(game, "A", aven.ref)
        cast_res = game.act("pilot:A", {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True})
        self.assertTrue(cast_res.ok, cast_res.summary)
        principal, settled = self._pass_priority_until_non_priority(game)
        self.assertIsNone(principal, f"Unexpected pause while resolving cast: {settled!r}")
        self.assertEqual(game.state.cards[aven.object_id].zone, "battlefield")

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))

        self._enter_controller_upkeep(game, "A")
        principal, tgt_dec = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(tgt_dec["kind"], "semantic.target")
        tgt_schema = tgt_dec["legal_actions"][0]["target_schema"]
        self.assertIn(dreadmaw.ref, tgt_schema["legal_refs"])
        self.assertNotIn(sentinel, tgt_schema["legal_refs"])

        tgt_res = game.act("pilot:A", {"a": "choose", "targets": [dreadmaw.ref]})
        self.assertTrue(tgt_res.ok, tgt_res.summary)

        principal, choice_dec = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(choice_dec["kind"], "semantic.choice")
        choice_schema = choice_dec["legal_actions"][0]["choice_schema"]
        self.assertEqual(choice_schema["field"], "choice")
        self.assertEqual(choice_schema["legal_values"], ["accept", "decline"])
        self.assertTrue(choice_schema["optional"])

        # Decline via live semantic.choice: no counter, no continuous effect.
        decline_res = game.act("pilot:A", {"a": "choose", "choice": "decline"})
        self.assertTrue(decline_res.ok, decline_res.summary)
        principal, settled = self._pass_priority_until_non_priority(game)
        self.assertIsNone(principal, f"Unexpected pause after decline: {settled!r}")

        live_dm = game.state.cards[dreadmaw.object_id]
        self.assertEqual(live_dm.counters.get("feather", 0), 0)
        self.assertEqual(self._effective_pt(engine, live_dm), (6, 6))
        self.assertIn("trample", self._effective_keywords(engine, live_dm))
        self.assertNotIn("flying", self._effective_keywords(engine, live_dm))
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_replay_hash_match(self, self, game)

    def test_upkeep_counter_and_mill_copy_e2e_aven_mimeomancer_accept_and_rulings(self) -> None:
        aven_rec = require_catalog_card(self, self.db, AVEN_NAME)
        dreadmaw_rec = require_catalog_card(self, self.db, "Colossal Dreadmaw")
        bears_rec = require_catalog_card(self, self.db, "Grizzly Bears")
        ring_rec = require_catalog_card(self, self.db, "Sol Ring")
        sentinel = make_unique_sentinel("upkeep-counter-mill-copy", "aven-hand")

        game = self.session(82411001)
        engine = game.engine
        aven = self.add(engine, aven_rec.name, seat="A", zone="battlefield", ref="aven-src")
        dreadmaw = self.add(engine, dreadmaw_rec.name, seat="B", zone="battlefield", ref="aven-dreadmaw")
        bears = self.add(engine, bears_rec.name, seat="C", zone="battlefield", ref="aven-bears")
        sol_ring = self.add(engine, ring_rec.name, seat="B", zone="battlefield", ref="aven-ring")
        self.add(engine, ring_rec.name, seat="B", zone="hand", ref=sentinel)
        self.prepare(game)
        self.checkpoint(game)

        self._assert_live_priority_window(game, "A")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        self.assertEqual(self._effective_pt(engine, dreadmaw), (6, 6))
        self.assertIn("trample", self._effective_keywords(engine, dreadmaw))
        self.assertNotIn("flying", self._effective_keywords(engine, dreadmaw))

        # Trigger real upkeep -> semantic.target.
        self._enter_controller_upkeep(game, "A")
        principal, tgt_dec = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(tgt_dec["kind"], "semantic.target")
        legal_refs = tgt_dec["legal_actions"][0]["target_schema"]["legal_refs"]
        self.assertEqual(set(legal_refs), {aven.ref, dreadmaw.ref, bears.ref})
        self.assertNotIn(sol_ring.ref, legal_refs)
        self.assertNotIn(sentinel, legal_refs)

        # Rollback invariance on illegal target selections.
        for bad_principal, bad_payload in (
            ("pilot:B", {"a": "choose", "targets": [dreadmaw.ref]}),
            ("pilot:A", {"a": "choose", "targets": [sol_ring.ref]}),
            ("pilot:A", {"a": "choose", "targets": [sentinel]}),
        ):
            with self.subTest(stage="target", bad_principal=bad_principal, bad_payload=bad_payload):
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda bp=bad_principal, pl=bad_payload: game.act(bp, pl),
                )

        tgt_res = game.act("pilot:A", {"a": "choose", "targets": [dreadmaw.ref]})
        self.assertTrue(tgt_res.ok, tgt_res.summary)

        # Live optional semantic.choice prompt (accept / decline).
        principal, choice_dec = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(choice_dec["kind"], "semantic.choice")
        choice_schema = choice_dec["legal_actions"][0]["choice_schema"]
        self.assertEqual(choice_schema["field"], "choice")
        self.assertEqual(choice_schema["legal_values"], ["accept", "decline"])
        self.assertTrue(choice_schema["optional"])

        # Rollback invariance on illegal semantic.choice payloads.
        for bad_principal, bad_payload in (
            ("pilot:B", {"a": "choose", "choice": "accept"}),
            ("pilot:A", {"a": "choose", "choice": "bogus"}),
            ("pilot:A", {"a": "choose", "choice": True}),
        ):
            with self.subTest(stage="choice", bad_principal=bad_principal, bad_payload=bad_payload):
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda bp=bad_principal, pl=bad_payload: game.act(bp, pl),
                )

        accept_res = game.act("pilot:A", {"a": "choose", "choice": "accept"})
        self.assertTrue(accept_res.ok, accept_res.summary)
        principal, settled = self._pass_priority_until_non_priority(game)
        self.assertIsNone(principal, f"Unexpected pause after accept: {settled!r}")

        live_dm = game.state.cards[dreadmaw.object_id]
        self.assertEqual(live_dm.counters.get("feather", 0), 1)
        self.assertEqual(self._effective_pt(engine, live_dm), (3, 1))
        kws = self._effective_keywords(engine, live_dm)
        self.assertIn("flying", kws)
        self.assertIn("trample", kws)

        # Ruling 2009-05-01: effect persists after Aven Mimeomancer leaves the battlefield.
        ZoneTransitionOwner(engine).move_card(aven.object_id, "exile", reason="test-aven-ltb")
        self.assertEqual(engine.state.cards[aven.object_id].zone, "exile")
        self.assertEqual(self._effective_pt(engine, live_dm), (3, 1))
        self.assertIn("flying", self._effective_keywords(engine, live_dm))

        # Ruling 2009-10-01: +1/+1 counters (Layer 7c) apply on top of base 3/1 -> 4/2.
        place_counters_on_refs(
            engine,
            actor="B",
            object_refs=(live_dm.ref,),
            counter_name="+1/+1",
            amount=1,
            reason="test-layer-7c",
        )
        self.assertEqual(self._effective_pt(engine, live_dm), (4, 2))

        # Intervening Layer 7b (5/5) + Layer 6 (remove Flying) temporarily overwrites feather effect.
        intervening_ts = engine._next_zone_timestamp()
        locked_dm = (ContinuousObjectIdentity(live_dm.object_id, live_dm.logical_object_id),)
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="test:intervening-7b",
                source_id=live_dm.object_id,
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7b",
                timestamp=intervening_ts,
                operations=(ContinuousOperation("set_power_toughness", (5, 5)),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=locked_dm,
            ),
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="test:intervening-6",
                source_id=live_dm.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=intervening_ts,
                operations=(ContinuousOperation("remove_ability", "Flying"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.ZONE_OBJECT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=locked_dm,
            ),
        )
        self.assertEqual(self._effective_pt(engine, live_dm), (6, 6))
        self.assertNotIn("flying", self._effective_keywords(engine, live_dm))

        # Second live upkeep trigger puts a 2nd feather counter with a newer timestamp -> back to 4/2 + Flying!
        ZoneTransitionOwner(engine).move_card(aven.object_id, "battlefield", reason="test-aven-reenter")
        self._enter_controller_upkeep(game, "A")
        principal, tgt_dec2 = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(tgt_dec2["kind"], "semantic.target")
        self.assertTrue(game.act("pilot:A", {"a": "choose", "targets": [dreadmaw.ref]}).ok)
        principal, choice_dec2 = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(choice_dec2["kind"], "semantic.choice")
        self.assertTrue(game.act("pilot:A", {"a": "choose", "choice": "accept"}).ok)
        self._pass_priority_until_non_priority(game)

        live_dm = game.state.cards[dreadmaw.object_id]
        self.assertEqual(live_dm.counters.get("feather", 0), 2)
        self.assertEqual(self._effective_pt(engine, live_dm), (4, 2))
        self.assertIn("flying", self._effective_keywords(engine, live_dm))

        # Ruling 2009-05-01: removing all feather counters via commit_counter_removals ends the effect
        # on Dreadmaw (back to 5/5 + 1/+1 = 6/6, no Flying) and placing them on Bears does NOT transfer it.
        removal_plan = plan_counter_removals(
            engine,
            (CounterRemoval(live_dm.object_id, "feather", 2),),
        )
        commit_counter_removals(engine, removal_plan)
        place_counters_on_refs(
            engine,
            actor="C",
            object_refs=(bears.ref,),
            counter_name="feather",
            amount=2,
            reason="test-move-feather-counter",
        )
        live_dm = game.state.cards[dreadmaw.object_id]
        live_bears = game.state.cards[bears.object_id]
        self.assertEqual(live_dm.counters.get("feather", 0), 0)
        self.assertEqual(self._effective_pt(engine, live_dm), (6, 6))
        self.assertNotIn("flying", self._effective_keywords(engine, live_dm))
        self.assertEqual(self._effective_pt(engine, live_bears), (2, 2))
        self.assertNotIn("flying", self._effective_keywords(engine, live_bears))

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_replay_hash_match(self, self, game)

    def test_upkeep_counter_and_mill_copy_e2e_shadow_kin_cast_mill_copy_and_repeat(self) -> None:
        shadow_rec = require_catalog_card(self, self.db, SHADOW_KIN_NAME)
        dreadmaw_rec = require_catalog_card(self, self.db, "Colossal Dreadmaw")
        angel_rec = require_catalog_card(self, self.db, "Serra Angel")
        ring_rec = require_catalog_card(self, self.db, "Sol Ring")
        plains_rec = require_catalog_card(self, self.db, "Plains")
        sentinel_hand = make_unique_sentinel("upkeep-counter-mill-copy", "shadow-hand")
        sentinel_lib = make_unique_sentinel("upkeep-counter-mill-copy", "shadow-lib-deep")

        game = self.session(82411002)
        engine = game.engine
        self._add_lands_and_tap_free(game, "A", ["Island", "Plains", "Plains", "Plains"], prefix="sk-mana")
        shadow = self.add(engine, shadow_rec.name, seat="A", zone="hand", ref="shadow-kin-cast")
        orig_logical = shadow.logical_object_id
        self.add(engine, ring_rec.name, seat="B", zone="hand", ref=sentinel_hand)

        # Stack top 3 for each seat; place deep library sentinel directly beneath B's top 3.
        self._stack_library_top(game, "A", [plains_rec.name, ring_rec.name, plains_rec.name], prefix="mill1")
        b_top = self._stack_library_top(
            game, "B", [plains_rec.name, dreadmaw_rec.name, ring_rec.name], prefix="mill1"
        )
        deep_card = self.add(engine, dreadmaw_rec.name, seat="B", zone="library", ref=sentinel_lib)
        b_lib = engine.state.players["B"].zones["library"]
        b_lib.remove(deep_card.object_id)
        b_lib.insert(max(0, len(b_lib) - 3), deep_card.object_id)
        c_top = self._stack_library_top(
            game, "C", [plains_rec.name, angel_rec.name, plains_rec.name], prefix="mill1"
        )
        self._stack_library_top(game, "D", [plains_rec.name, plains_rec.name, plains_rec.name], prefix="mill1")

        self.prepare(game)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel_hand, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_sentinel_hidden(self, game, sentinel_lib, ("pilot:A", "pilot:C", "pilot:D", "spectator"))

        # Cast Shadow Kin from hand via legal["actions"].
        cast_action = self._find_cast_action(game, "A", shadow.ref)
        cast_res = game.act("pilot:A", {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True})
        self.assertTrue(cast_res.ok, cast_res.summary)
        principal, settled = self._pass_priority_until_non_priority(game)
        self.assertIsNone(principal, f"Unexpected pause while resolving Shadow Kin cast: {settled!r}")
        shadow = game.state.cards[shadow.object_id]
        orig_logical = shadow.logical_object_id
        self.assertEqual(shadow.zone, "battlefield")

        # Upkeep 1: mill 3 per player runs automatically, then live optional semantic.choice pauses.
        b_plains, b_dreadmaw, b_ring = b_top
        c_plains, c_angel, _ = c_top
        self._enter_controller_upkeep(game, "A")
        principal, choice_dec = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(choice_dec["kind"], "semantic.choice")
        choice_schema = choice_dec["legal_actions"][0]["choice_schema"]
        self.assertEqual(choice_schema["field"], "chosen_ref")
        self.assertTrue(choice_schema["optional"])
        self.assertEqual(choice_schema["minimum"], 0)
        self.assertEqual(choice_schema["maximum"], 1)
        self.assertEqual(set(choice_schema["legal_refs"]), {b_dreadmaw.ref, c_angel.ref})

        # Deep library & hand sentinels remain hidden after milling.
        assert_sentinel_hidden(self, game, sentinel_hand, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_sentinel_hidden(self, game, sentinel_lib, ("pilot:A", "pilot:C", "pilot:D", "spectator"))

        # Rollback invariance on wrong actor, noncreature ref, hidden sentinels, and multi-select.
        for bad_principal, bad_payload in (
            ("pilot:B", {"a": "choose", "chosen_ref": [b_dreadmaw.ref]}),
            ("pilot:A", {"a": "choose", "chosen_ref": [b_plains.ref]}),
            ("pilot:A", {"a": "choose", "chosen_ref": [b_ring.ref]}),
            ("pilot:A", {"a": "choose", "chosen_ref": [sentinel_hand]}),
            ("pilot:A", {"a": "choose", "chosen_ref": [sentinel_lib]}),
            ("pilot:A", {"a": "choose", "chosen_ref": [b_dreadmaw.ref, c_angel.ref]}),
        ):
            with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda bp=bad_principal, pl=bad_payload: game.act(bp, pl),
                )

        # Pick B's milled Colossal Dreadmaw!
        pick_res = game.act("pilot:A", {"a": "choose", "chosen_ref": [b_dreadmaw.ref]})
        self.assertTrue(pick_res.ok, pick_res.summary)
        principal, settled = self._pass_priority_until_non_priority(game)
        self.assertIsNone(principal, f"Unexpected pause after Shadow Kin choice: {settled!r}")

        self.assertEqual(engine.state.cards[b_dreadmaw.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[c_angel.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[b_plains.object_id].zone, "graveyard")
        shadow = engine.state.cards[shadow.object_id]
        self.assertEqual(engine.display_name(shadow.object_id), "Colossal Dreadmaw")
        self.assertEqual(self._effective_pt(engine, shadow), (6, 6))
        self.assertIn("trample", self._effective_keywords(engine, shadow))
        self.assertEqual(shadow.logical_object_id, orig_logical)

        # Verify retained Layer 6 GrantedTriggeredAbilitySpec matches the live trigger program.
        prog_key = f"{SHADOW_KIN_ORACLE_ID}:trigger:front:n2"
        program = engine.semantics.get(prog_key)
        copy_override = shadow.annotations.get("copy_overrides") or {}
        frags = [
            ability_fragment_from_dict(raw)
            for raw in (copy_override.get("ability_fragments") or ())
        ]
        retained = [
            f for f in frags
            if isinstance(f, GrantedTriggeredAbilitySpec)
            and f.semantic_key == prog_key
            and f.ability_id == program.ability_id
            and f.event == owner.EVENT
        ]
        self.assertEqual(len(retained), 1, f"Expected 1 retained upkeep trigger fragment, got {frags!r}")

        # Upkeep 2: retained GrantedTriggeredAbilitySpec ACTUALLY fires in the live engine!
        self._stack_library_top(game, "A", [plains_rec.name] * 3, prefix="mill2")
        self._stack_library_top(game, "B", [plains_rec.name] * 3, prefix="mill2")
        c_top2 = self._stack_library_top(
            game, "C", [plains_rec.name, angel_rec.name, ring_rec.name], prefix="mill2"
        )
        self._stack_library_top(game, "D", [plains_rec.name] * 3, prefix="mill2")
        self._enter_controller_upkeep(game, "A")
        principal, choice_dec2 = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(choice_dec2["kind"], "semantic.choice")
        self.assertEqual(choice_dec2["legal_actions"][0]["choice_schema"]["legal_refs"], [c_top2[1].ref])
        self.assertTrue(game.act("pilot:A", {"a": "choose", "chosen_ref": [c_top2[1].ref]}).ok)
        self._pass_priority_until_non_priority(game)

        shadow = engine.state.cards[shadow.object_id]
        self.assertEqual(engine.display_name(shadow.object_id), "Serra Angel")
        self.assertEqual(self._effective_pt(engine, shadow), (4, 4))
        self.assertIn("flying", self._effective_keywords(engine, shadow))
        self.assertIn("vigilance", self._effective_keywords(engine, shadow))
        self.assertEqual(engine.state.cards[c_top2[1].object_id].zone, "exile")

        # Upkeep 3 (decline): each player still mills 3, creature goes to graveyard, stays Serra Angel.
        self._stack_library_top(game, "A", [plains_rec.name] * 3, prefix="mill3")
        self._stack_library_top(game, "B", [plains_rec.name] * 3, prefix="mill3")
        c_top3 = self._stack_library_top(
            game, "C", [dreadmaw_rec.name, plains_rec.name, plains_rec.name], prefix="mill3"
        )
        self._stack_library_top(game, "D", [plains_rec.name] * 3, prefix="mill3")
        self._enter_controller_upkeep(game, "A")
        principal, choice_dec3 = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(choice_dec3["kind"], "semantic.choice")
        self.assertTrue(game.act("pilot:A", {"a": "choose", "chosen_ref": []}).ok)
        self._pass_priority_until_non_priority(game)

        self.assertEqual(engine.state.cards[c_top3[0].object_id].zone, "graveyard")
        self.assertEqual(engine.display_name(shadow.object_id), "Serra Angel")

        assert_sentinel_hidden(self, game, sentinel_hand, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_sentinel_hidden(self, game, sentinel_lib, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        assert_replay_hash_match(self, self, game)

    def test_upkeep_counter_and_mill_copy_e2e_shadow_kin_zero_eligible_and_departed(self) -> None:
        shadow_rec = require_catalog_card(self, self.db, SHADOW_KIN_NAME)
        dreadmaw_rec = require_catalog_card(self, self.db, "Colossal Dreadmaw")
        plains_rec = require_catalog_card(self, self.db, "Plains")

        # Case 1: 0 eligible creatures milled -> auto-continues cleanly with no choice prompt.
        game = self.session(82411003)
        engine = game.engine
        shadow = self.add(engine, shadow_rec.name, seat="A", zone="battlefield", ref="sk-zero")
        for seat in ("A", "B", "C", "D"):
            self._stack_library_top(game, seat, [plains_rec.name] * 3, prefix="zmill")
        self.prepare(game)
        self._enter_controller_upkeep(game, "A")
        principal, settled = self._pass_priority_until_non_priority(game)
        self.assertIsNone(principal, f"Expected auto-continue with 0 eligible creatures, got: {settled!r}")
        self.assertEqual(engine.display_name(shadow.object_id), SHADOW_KIN_NAME)
        for seat in ("A", "B", "C", "D"):
            self.assertEqual(len(engine.state.players[seat].zones["graveyard"]), 3)
        assert_replay_hash_match(self, self, game)

        # Case 2: Source leaves/blinks while choice is pending -> chosen card still exiled, no copy.
        game2 = self.session(82411004)
        engine2 = game2.engine
        shadow2 = self.add(engine2, shadow_rec.name, seat="A", zone="battlefield", ref="sk-dep")
        orig_logical2 = shadow2.logical_object_id
        for seat in ("A", "B", "C"):
            self._stack_library_top(game2, seat, [plains_rec.name] * 3, prefix="dmill")
        d_top = self._stack_library_top(
            game2, "D", [dreadmaw_rec.name, plains_rec.name, plains_rec.name], prefix="dmill"
        )
        self.prepare(game2)
        self._enter_controller_upkeep(game2, "A")
        principal, choice_dec = self._pass_priority_until_non_priority(game2)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(choice_dec["kind"], "semantic.choice")
        ZoneTransitionOwner(engine2).move_card(shadow2.object_id, "hand", reason="test-shadow-ltb")
        ZoneTransitionOwner(engine2).move_card(shadow2.object_id, "battlefield", reason="test-shadow-reenter")
        self.assertNotEqual(engine2.state.cards[shadow2.object_id].logical_object_id, orig_logical2)
        self.assertTrue(game2.act("pilot:A", {"a": "choose", "chosen_ref": [d_top[0].ref]}).ok)
        self._pass_priority_until_non_priority(game2)
        self.assertEqual(engine2.state.cards[d_top[0].object_id].zone, "exile")
        self.assertEqual(engine2.display_name(shadow2.object_id), SHADOW_KIN_NAME)
        assert_replay_hash_match(self, self, game2)


if __name__ == "__main__":
    unittest.main()
