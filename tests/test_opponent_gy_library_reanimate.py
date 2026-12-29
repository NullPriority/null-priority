"""Focused unit and engine tests for end-step opponent-graveyard library reanimation."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.opponent_gy_library_reanimate_templates import (
    opponent_gy_library_reanimate_body,
    opponent_gy_library_reanimate_template,
    opponent_gy_library_reanimate_trigger_template,
    parse_permanent_card_types_phrase,
)
from quorune.errors import GameRuleError
from quorune.milling import MillRequest, mill_cards
from quorune.record import authoritative_state_hash
from quorune.rules import opponent_gy_library_reanimate as owner
from quorune.zone_transitions import ZoneTransitionOwner

END_STEP_SCHEDULE = {
    "all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "end_step"},
    ]
}

EXACT_BODY = (
    "choose target artifact or creature card in an opponent's graveyard "
    "that was put there from their library this turn. "
    "Put it onto the battlefield under your control."
)
EXACT_FULL_LINE = f"At the beginning of your end step, {EXACT_BODY}"
TARGET_ORACLE_ID = "cfb23c6b-6e4a-4fc9-b3bb-a3ddc2ba06b8"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class OpponentGyLibraryReanimateUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_type_generalization(self) -> None:
        compiled = opponent_gy_library_reanimate_template(
            EXACT_FULL_LINE,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.opponent_gy_library_reanimate_effect(),))
        self.assertEqual(
            schema,
            owner.opponent_gy_library_reanimate_target_schema(
                types_any=("artifact", "creature"),
                owner_relation="opponent",
            ),
        )
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(owner.node_dependencies(effects, schema), owner.DEPENDENCIES)

        # Body helper matches exact full template including curly apostrophe and no period
        curly_body = (
            "Choose target artifact or creature card in an opponent\u2019s graveyard "
            "that was put there from their library this turn. "
            "Put it onto the battlefield under your control"
        )
        self.assertEqual(
            opponent_gy_library_reanimate_body(curly_body, source_is_permanent=True),
            compiled,
        )

        # Trigger adapter accepts battlefield end-step bindings and rejects others
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="step.begin"),
            active_zone="battlefield",
            variant="your end step",
        )
        self.assertEqual(
            opponent_gy_library_reanimate_trigger_template(good_binding, EXACT_BODY),
            compiled,
        )
        for bad_binding in (
            None,
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield", variant="your end step"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="graveyard", variant="your end step"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="your upkeep"),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(opponent_gy_library_reanimate_trigger_template(bad_binding, EXACT_BODY))

        # Generalized permanent card types
        type_cases = (
            ("creature", ("creature",)),
            ("artifact", ("artifact",)),
            ("enchantment", ("enchantment",)),
            ("land", ("land",)),
            ("planeswalker", ("planeswalker",)),
            ("battle", ("battle",)),
            ("permanent", tuple(sorted(owner.SUPPORTED_PERMANENT_TYPES))),
            ("creature or artifact", ("artifact", "creature")),
            ("artifact, enchantment, or planeswalker", ("artifact", "enchantment", "planeswalker")),
        )
        for phrase, expected_types in type_cases:
            with self.subTest(phrase=phrase):
                self.assertEqual(parse_permanent_card_types_phrase(phrase), expected_types)
                line = (
                    f"At the beginning of your end step, choose target {phrase} card in an "
                    "opponent's graveyard that was put there from their library this turn. "
                    "Put it onto the battlefield under your control."
                )
                result = opponent_gy_library_reanimate_template(line, source_is_permanent=True)
                self.assertIsNotNone(result)
                self.assertEqual(result[2]["types_any"], list(expected_types))
                self.assertEqual(owner.node_dependencies(result[1], result[2]), owner.DEPENDENCIES)

    def test_negative_nearby_wordings_fail_closed_opponent_gy_library_reanimate(self) -> None:
        self.assertIsNone(opponent_gy_library_reanimate_template(EXACT_FULL_LINE, source_is_permanent=False))
        self.assertIsNone(opponent_gy_library_reanimate_template(EXACT_FULL_LINE, source_is_permanent=None))
        self.assertIsNone(opponent_gy_library_reanimate_body(EXACT_BODY, source_is_permanent=False))

        bad_lines = (
            "",
            EXACT_BODY,
            "At the beginning of your upkeep, " + EXACT_BODY,
            "At the beginning of your end step, you may choose target artifact or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose up to one target artifact or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target instant card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target creature or sorcery card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target creature or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target nonland permanent card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in your graveyard that was put there from your library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in a graveyard that was put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from the battlefield this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from their hand this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from anywhere this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was discarded or put there from their library this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was milled this turn. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from their library. Put it onto the battlefield under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield tapped under your control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under its owner's control.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control with a finality counter on it.",
            "At the beginning of your end step, choose target artifact or creature card in an opponent's graveyard that was put there from their library this turn. Put it onto the battlefield under your control, then draw a card.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(opponent_gy_library_reanimate_template(bad, source_is_permanent=True))

    def test_program_and_schema_shape_invariants(self) -> None:
        effect = owner.opponent_gy_library_reanimate_effect()
        schema = owner.opponent_gy_library_reanimate_target_schema(types_any=("artifact", "creature"))
        base_program = {
            "event": "step.begin",
            "active_zone": "battlefield",
            "event_condition": END_STEP_SCHEDULE,
            "cost_schema": None,
            "target_schema": schema,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(owner.runtime_dependencies(SimpleNamespace(**base_program)), owner.DEPENDENCIES)

        # Unrelated program returns empty tuple
        unrelated = {
            **base_program,
            "target_schema": None,
            "capability_dependencies": (),
        }
        self.assertEqual(owner.runtime_dependencies(SimpleNamespace(**unrelated)), ())

        # Every mutation of a claiming program raises ValueError
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "step", "op": "eq", "value": "upkeep"}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": (owner.opponent_gy_library_reanimate_effect(tapped=True),)},
            {"effects": (owner.opponent_gy_library_reanimate_effect(controller="$target.owner.0"),)},
            {"target_schema": {**schema, "owner_relation": "you"}},
            {"target_schema": {**schema, "count": 2}},
            {"target_schema": {**schema, "types_any": ["creature", "artifact"]}},
            {"target_schema": {**schema, "types_any": ["instant"]}},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.runtime_dependencies(SimpleNamespace(**{**base_program, **mutation}))

        for bad_types in ((), ("instant",), ("creature", "creature"), "creature"):
            with self.subTest(bad_types=bad_types):
                with self.assertRaises(ValueError):
                    owner.canonical_types_any(bad_types)

    def test_pinned_record_end_step_clause_matches_template(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertIn(EXACT_FULL_LINE, lines)
        compiled = opponent_gy_library_reanimate_template(EXACT_FULL_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(owner.node_dependencies(compiled[1], compiled[2]), owner.DEPENDENCIES)


class OpponentGyLibraryReanimateEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.registry = None
        cls.deck = DeckDefinition(
            "Opponent graveyard library reanimate",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def add(self, engine, card_name: str, *, seat: str = "A", zone: str = "battlefield", ref: str | None = None):
        from quorune.model import CardInstance

        row = self.db.lookup(card_name)
        key = ref or card_name.lower().replace(" ", "-")
        card = CardInstance(
            object_id="fixture:" + key,
            ref=key,
            oracle_id=row.oracle_id,
            printed_name=row.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _put_on_top_of_library(self, engine, card_name: str, *, seat: str, ref: str):
        # add(..., zone="library") appends to library[-1] (the top drawn/milled first).
        return self.add(engine, card_name, seat=seat, zone="library", ref=ref)

    def test_mill_and_surveil_are_legal_while_battlefield_hand_previous_turn_own_gy_and_wrong_type_are_not(self) -> None:
        game = self.session(80501001)
        engine = game.engine

        # Legal: opponent B's creature milled this turn
        opp_milled_creature = self._put_on_top_of_library(engine, "Grizzly Bears", seat="B", ref="b-milled-cr")
        mill_cards(engine, MillRequest(actor="A", player="B", count=1, reason="test_mill"))
        self.assertEqual(opp_milled_creature.zone, "graveyard")

        # Legal: opponent C's artifact moved directly from library to graveyard (surveil-style, no mill event)
        opp_surveil_artifact = self._put_on_top_of_library(engine, "Sol Ring", seat="C", ref="c-surveil-art")
        ZoneTransitionOwner(engine).move_card(
            opp_surveil_artifact.object_id,
            "graveyard",
            reason="test_surveil_to_gy",
            semantic_events=True,
        )
        self.assertEqual(opp_surveil_artifact.zone, "graveyard")

        # Illegal: opponent B's creature sent from battlefield this turn
        opp_from_bf = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-from-bf")
        ZoneTransitionOwner(engine).move_card(
            opp_from_bf.object_id,
            "graveyard",
            reason="test_died",
            semantic_events=True,
        )

        # Illegal: opponent B's creature discarded from hand this turn
        opp_from_hand = self.add(engine, "Grizzly Bears", seat="B", zone="hand", ref="b-from-hand")
        ZoneTransitionOwner(engine).move_card(
            opp_from_hand.object_id,
            "graveyard",
            reason="test_discarded",
            semantic_events=True,
        )

        # Illegal: controller A's own creature milled from A's library this turn
        own_milled = self._put_on_top_of_library(engine, "Grizzly Bears", seat="A", ref="a-own-milled")
        mill_cards(engine, MillRequest(actor="A", player="A", count=1, reason="test_self_mill"))

        # Illegal for artifact|creature filter: opponent B's land milled this turn
        opp_milled_land = self._put_on_top_of_library(engine, "Plains", seat="B", ref="b-milled-land")
        mill_cards(engine, MillRequest(actor="A", player="B", count=1, reason="test_mill_land"))

        # Illegal for artifact|creature filter: opponent B's instant milled this turn
        opp_milled_instant = self._put_on_top_of_library(engine, "Opt", seat="B", ref="b-milled-instant")
        mill_cards(engine, MillRequest(actor="A", player="B", count=1, reason="test_mill_instant"))

        eligible = owner.eligible_opponent_gy_library_targets(
            engine,
            actor="A",
            types_any=("artifact", "creature"),
            owner_relation="opponent",
        )
        self.assertEqual([c.ref for c in eligible], ["b-milled-cr", "c-surveil-art"])

        # Generalized permanent type filter: ("land",) picks only opponent B's milled land
        land_eligible = owner.eligible_opponent_gy_library_targets(
            engine,
            actor="A",
            types_any=("land",),
            owner_relation="opponent",
        )
        self.assertEqual([c.ref for c in land_eligible], ["b-milled-land"])

        # Generalized permanent type filter: all permanent types picks artifact, creature, and land (not instant)
        perm_eligible = owner.eligible_opponent_gy_library_targets(
            engine,
            actor="A",
            types_any=owner.SUPPORTED_PERMANENT_TYPES,
            owner_relation="opponent",
        )
        self.assertEqual(
            [c.ref for c in perm_eligible],
            ["b-milled-cr", "b-milled-land", "c-surveil-art"],
        )

        # Illegal refs fizzle cleanly without mutating state
        baseline_hash = authoritative_state_hash(game.state)
        for ref, expected_reason in (
            (opp_from_bf.ref, "not_from_library_this_turn"),
            (opp_from_hand.ref, "not_from_library_this_turn"),
            (own_milled.ref, "illegal_owner"),
            (opp_milled_land.ref, "illegal_type"),
            (opp_milled_instant.ref, "illegal_type"),
        ):
            with self.subTest(ref=ref):
                res = owner.resolve_opponent_gy_library_reanimate(
                    engine,
                    actor="A",
                    target_ref=ref,
                    types_any=("artifact", "creature"),
                    owner_relation="opponent",
                )
                self.assertTrue(res.fizzled)
                self.assertFalse(res.reanimated)
                self.assertEqual(res.fizzle_reason, expected_reason)
                self.assertEqual(authoritative_state_hash(game.state), baseline_hash)

        # Advancing to the next turn makes those earlier library arrivals ineligible
        game.state.turn_sequence += 1
        self.assertEqual(
            owner.eligible_opponent_gy_library_targets(
                engine,
                actor="A",
                types_any=("artifact", "creature"),
                owner_relation="opponent",
            ),
            (),
        )
        stale_res = owner.resolve_opponent_gy_library_reanimate(
            engine,
            actor="A",
            target_ref=opp_milled_creature.ref,
            types_any=("artifact", "creature"),
            owner_relation="opponent",
        )
        self.assertTrue(stale_res.fizzled)
        self.assertEqual(stale_res.fizzle_reason, "not_from_library_this_turn")

    def test_multiplayer_control_owner_preservation_replay_and_privacy(self) -> None:
        game = self.session(80501002)
        engine = game.engine

        b_creature = self._put_on_top_of_library(engine, "Grizzly Bears", seat="B", ref="mp-b-creature")
        mill_cards(engine, MillRequest(actor="A", player="B", count=1, reason="test_mp_mill"))
        c_artifact = self._put_on_top_of_library(engine, "Sol Ring", seat="C", ref="mp-c-artifact")
        ZoneTransitionOwner(engine).move_card(
            c_artifact.object_id,
            "graveyard",
            reason="test_mp_surveil",
            semantic_events=True,
        )
        # Unrelated hidden hand card for privacy sentinel verification
        secret_hand_card = self.add(engine, "Opt", seat="D", zone="hand", ref="sentinel-d-secret-hand")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        # Wrong actor / mismatched stack_item controller fail closed with rollback hash preserved
        with self.assertRaises(GameRuleError):
            owner.resolve_opponent_gy_library_reanimate(
                engine,
                actor="B",
                target_ref=b_creature.ref,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        with self.assertRaises(GameRuleError):
            owner.resolve_opponent_gy_library_reanimate(
                engine,
                actor="Z",
                target_ref=b_creature.ref,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Replay(load=True) preserves the checkpointed authoritative state hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        # Seat A reanimates seat B's creature and seat C's artifact under A's control
        res_b = owner.resolve_opponent_gy_library_reanimate(
            engine,
            actor="A",
            target_ref=b_creature.ref,
            expected_logical_object_id=b_creature.logical_object_id,
            types_any=("artifact", "creature"),
            owner_relation="opponent",
        )
        self.assertTrue(res_b.reanimated)
        self.assertFalse(res_b.fizzled)
        self.assertEqual(res_b.owner, "B")
        self.assertEqual(res_b.controller, "A")
        self.assertEqual(res_b.destination, "battlefield")
        self.assertEqual(b_creature.zone, "battlefield")
        self.assertEqual(b_creature.controller, "A")
        self.assertEqual(b_creature.owner, "B")

        res_c = owner.resolve_opponent_gy_library_reanimate(
            engine,
            actor="A",
            target_ref=c_artifact.ref,
            expected_logical_object_id=c_artifact.logical_object_id,
            types_any=("artifact", "creature"),
            owner_relation="opponent",
        )
        self.assertTrue(res_c.reanimated)
        self.assertEqual(res_c.owner, "C")
        self.assertEqual(res_c.controller, "A")
        self.assertEqual(c_artifact.zone, "battlefield")
        self.assertEqual(c_artifact.controller, "A")
        self.assertEqual(c_artifact.owner, "C")

        # When seat B's creature later dies, it returns to seat B's graveyard (owner preserved)
        ZoneTransitionOwner(engine).move_card(
            b_creature.object_id,
            "graveyard",
            reason="test_post_reanimate_death",
            semantic_events=True,
        )
        self.assertEqual(b_creature.zone, "graveyard")
        self.assertIn(b_creature.object_id, game.state.players["B"].zones["graveyard"])
        self.assertNotIn(b_creature.object_id, game.state.players["A"].zones["graveyard"])

        # Privacy sentinel: seat D's hidden hand card stays redacted from other seats and spectators
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(secret_hand_card.ref, packet_text)

    def test_left_graveyard_and_changed_incarnation_fizzle_cleanly(self) -> None:
        game = self.session(80501003)
        engine = game.engine

        # Target leaves graveyard before resolution -> fizzles cleanly
        exiled_before = self._put_on_top_of_library(engine, "Grizzly Bears", seat="B", ref="b-exiled-before")
        mill_cards(engine, MillRequest(actor="A", player="B", count=1, reason="test_fizzle_mill"))
        original_lid = exiled_before.logical_object_id
        ZoneTransitionOwner(engine).move_card(
            exiled_before.object_id,
            "exile",
            reason="test_gy_hate",
            semantic_events=True,
        )
        after_exile_hash = authoritative_state_hash(game.state)
        fizzle_left = owner.resolve_opponent_gy_library_reanimate(
            engine,
            actor="A",
            target_ref=exiled_before.ref,
            expected_logical_object_id=original_lid,
        )
        self.assertTrue(fizzle_left.fizzled)
        self.assertFalse(fizzle_left.reanimated)
        self.assertEqual(fizzle_left.fizzle_reason, "left_graveyard")
        self.assertEqual(authoritative_state_hash(game.state), after_exile_hash)

        # Target leaves graveyard and returns from exile (new incarnation, non-library origin) -> fizzles
        ZoneTransitionOwner(engine).move_card(
            exiled_before.object_id,
            "graveyard",
            reason="test_return_from_exile",
            semantic_events=True,
        )
        self.assertNotEqual(exiled_before.logical_object_id, original_lid)
        after_return_hash = authoritative_state_hash(game.state)
        fizzle_incarnation = owner.resolve_opponent_gy_library_reanimate(
            engine,
            actor="A",
            target_ref=exiled_before.ref,
            expected_logical_object_id=original_lid,
        )
        self.assertTrue(fizzle_incarnation.fizzled)
        self.assertEqual(fizzle_incarnation.fizzle_reason, "incarnation_changed")
        self.assertEqual(authoritative_state_hash(game.state), after_return_hash)


if __name__ == "__main__":
    unittest.main()
