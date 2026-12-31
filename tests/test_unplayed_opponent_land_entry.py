"""Focused tests for neutral unplayed-opponent land-entry optional subtype search."""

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
from quorune.compiler.unplayed_opponent_land_entry_templates import (
    unplayed_opponent_land_entry_body_template,
    unplayed_opponent_land_entry_template,
    unplayed_opponent_land_entry_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import unplayed_opponent_land_entry as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_search_rules import apply_library_search_prohibition
from quorune.semantic_choices.model import SemanticChoiceError


EXACT_BODY = (
    "you may search your library for a Plains card, "
    "put it onto the battlefield tapped, then shuffle. "
    "Do this only once each turn."
)
EXACT_FULL_LINE = (
    "Whenever one or more lands enter under an opponent's control without being played, "
    "you may search your library for a Plains card, "
    "put it onto the battlefield tapped, then shuffle. "
    "Do this only once each turn."
)
ABILITY_WORD_LINE = f"Stone Sense \u2014 {EXACT_FULL_LINE}"
SENTINEL_REF = "sentinel-hidden-lib-9d4e21"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class UnplayedOpponentLandEntryUnitTests(unittest.TestCase):
    def test_template_compilation_and_negative_wordings_unplayed_opp_land_entry(self) -> None:
        compiled = unplayed_opponent_land_entry_body_template(
            EXACT_BODY,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.unplayed_opponent_land_entry_effect(
                    controller="$controller",
                    land_subtype="plains",
                    optional=True,
                    tapped=True,
                    once_per_turn=True,
                ),
            ),
        )
        self.assertEqual(
            owner.unplayed_opponent_land_entry_node_capabilities(
                effects,
                target_schema,
                trigger_limit=owner.TRIGGER_LIMIT_DICT,
                mechanic_ids=mechanics,
            ),
            owner.DEPENDENCIES,
        )

        # Full line with/without ability word, "enter the battlefield", curly apostrophe, no trailing period
        self.assertEqual(
            unplayed_opponent_land_entry_template(EXACT_FULL_LINE, source_is_permanent=True),
            compiled,
        )
        self.assertEqual(
            unplayed_opponent_land_entry_template(ABILITY_WORD_LINE, source_is_permanent=True),
            compiled,
        )
        etb_variant = (
            "Stone Sense \u2014 Whenever one or more lands enter the battlefield "
            "under an opponent\u2019s control without being played, "
            "you may search your library for a Plains card, "
            "put it onto the battlefield tapped, then shuffle. "
            "Do this only once each turn"
        )
        self.assertEqual(
            unplayed_opponent_land_entry_template(etb_variant, source_is_permanent=True),
            compiled,
        )

        # Trigger binding adapter accepts exact binding only
        ok_binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant=owner.VARIANT,
            public_state_condition=None,
            event_condition=owner.unplayed_opponent_land_entry_condition(),
            body=EXACT_BODY,
        )
        self.assertEqual(
            unplayed_opponent_land_entry_trigger_template(ok_binding, EXACT_BODY),
            compiled,
        )
        for bad_overrides in (
            {"event": SimpleNamespace(value="permanent.enter.self")},
            {"active_zone": "graveyard"},
            {"variant": "other"},
            {"public_state_condition": {"kind": "extra"}},
            {"event_condition": {}},
            {"body": "other"},
        ):
            with self.subTest(bad_overrides=bad_overrides):
                base = {
                    "event": SimpleNamespace(value=owner.EVENT),
                    "active_zone": owner.ACTIVE_ZONE,
                    "variant": owner.VARIANT,
                    "public_state_condition": None,
                    "event_condition": owner.unplayed_opponent_land_entry_condition(),
                    "body": EXACT_BODY,
                }
                base.update(bad_overrides)
                self.assertIsNone(
                    unplayed_opponent_land_entry_trigger_template(
                        SimpleNamespace(**base),
                        EXACT_BODY,
                    )
                )

        # Non-permanent or unknown source fails closed
        for bad_source in (False, None):
            self.assertIsNone(
                unplayed_opponent_land_entry_body_template(
                    EXACT_BODY,
                    source_is_permanent=bad_source,
                )
            )
            self.assertIsNone(
                unplayed_opponent_land_entry_template(
                    EXACT_FULL_LINE,
                    source_is_permanent=bad_source,
                )
            )

        # Generalizes across all land subtypes with proper a/an article
        for article, subtype in (
            ("a", "plains"),
            ("an", "island"),
            ("a", "swamp"),
            ("a", "mountain"),
            ("a", "forest"),
            ("a", "cave"),
            ("a", "desert"),
            ("a", "gate"),
            ("a", "town"),
        ):
            with self.subTest(subtype=subtype):
                line = (
                    "Whenever one or more lands enter under an opponent's control "
                    f"without being played, you may search your library for {article} "
                    f"{subtype.capitalize()} card, put it onto the battlefield tapped, "
                    "then shuffle. Do this only once each turn."
                )
                result = unplayed_opponent_land_entry_template(
                    line,
                    source_is_permanent=True,
                )
                self.assertIsNotNone(result)
                self.assertEqual(
                    result[1][0][owner.SPEC_FIELD]["land_subtype"],
                    subtype,
                )

        # Nearby negative wordings fail closed
        bad_lines = (
            "",
            f" \u2014 {EXACT_FULL_LINE}",
            f"First \u2014 Second \u2014 {EXACT_FULL_LINE}",
            "Whenever a land enters under an opponent's control without being played, you may search your library for a Plains card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control, you may search your library for a Plains card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under a player's control without being played, you may search your library for a Plains card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control without being played, you may search your library for an Plains card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control without being played, you may search your library for a Island card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control without being played, you may search your library for a basic Plains card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control without being played, you may search your library for a Plains or Island card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control without being played, you may search your library for a Plains card, put it onto the battlefield, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control without being played, search your library for a Plains card, put it onto the battlefield tapped, then shuffle. Do this only once each turn.",
            "Whenever one or more lands enter under an opponent's control without being played, you may search your library for a Plains card, put it onto the battlefield tapped, then shuffle.",
            "Whenever one or more lands enter under an opponent's control without being played, you may search your library for a Plains card, put it onto the battlefield tapped, then shuffle. This ability triggers only once each turn.",
            f"{EXACT_FULL_LINE} Draw a card.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(
                    unplayed_opponent_land_entry_template(
                        bad,
                        source_is_permanent=True,
                    )
                )

    def test_program_and_spec_mutation_invariants_unplayed_opp_land_entry(self) -> None:
        effect = owner.unplayed_opponent_land_entry_effect()
        base_program = {
            "event": owner.EVENT,
            "active_zone": owner.ACTIVE_ZONE,
            "ability_id": "trigger:unplayed-land-entry",
            "event_condition": owner.unplayed_opponent_land_entry_condition(),
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": dict(owner.TRIGGER_LIMIT_DICT),
            "handlers": (),
            "destination": None,
            "coverage": tuple(sorted(owner.REQUIRED_COVERAGE)),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
            "provenance": {"template_id": owner.TEMPLATE},
        }
        self.assertEqual(
            owner.unplayed_opponent_land_entry_program_dependencies(
                SimpleNamespace(**base_program)
            ),
            owner.DEPENDENCIES,
        )
        self.assertTrue(
            owner.is_closed_unplayed_opponent_land_entry_program(
                SimpleNamespace(**base_program)
            )
        )
        missing_cap = {**base_program, "capability_dependencies": owner.DEPENDENCIES[1:]}
        self.assertFalse(
            owner.is_closed_unplayed_opponent_land_entry_program(
                SimpleNamespace(**missing_cap)
            )
        )

        # Structural mutations must fail closed
        for mutation in (
            {"event": "permanent.enter.self"},
            {"active_zone": "hand"},
            {"ability_id": "activate:bad"},
            {"event_condition": {}},
            {"cost_schema": {"tap": True}},
            {"target_schema": {"zones": ["player"], "count": 1}},
            {"trigger_limit": None},
            {"trigger_limit": {"schema_version": 1, "kind": "once_per_turn"}},
            {"handlers": ("extra",)},
            {"destination": "battlefield"},
            {"coverage": ("current_ability_fragment",)},
            {"coverage": (*owner.REQUIRED_COVERAGE, "intervening_condition")},
            {"effects": ()},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 2},)},
            {"effects": (owner.unplayed_opponent_land_entry_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.unplayed_opponent_land_entry_program_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        # Spec validation rejects invalid fields
        for bad_kwargs in (
            {"land_subtype": "Plains"},
            {"land_subtype": "dragon"},
            {"land_subtype": ""},
            {"optional": False},
            {"tapped": False},
            {"once_per_turn": False},
            {"controller": ""},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.UnplayedOpponentLandEntrySpec(**bad_kwargs)

        # Played-land detection honors explicit bool and engine land-play causes
        self.assertTrue(owner.is_played_land_entry_context({"cause": "land play"}))
        self.assertTrue(owner.is_played_land_entry_context({"cause": "Vault 112 land play"}))
        self.assertTrue(owner.is_played_land_entry_context({"played_land": True, "cause": "ramp"}))
        self.assertFalse(owner.is_played_land_entry_context({"played_land": False, "cause": "land play"}))
        self.assertFalse(owner.is_played_land_entry_context({"cause": "spell resolution"}))
        self.assertFalse(owner.is_played_land_entry_context({}))
        with self.assertRaises(ValueError):
            owner.is_played_land_entry_context({"played_land": "no"})


class UnplayedOpponentLandEntryEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Unplayed opponent land entry",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _shuffle_count(self, game, seat: str) -> int:
        return int(game.state.players[seat].stats.get("shuffle_count", 0))

    def _library_order(self, game, seat: str) -> tuple[str, ...]:
        return tuple(game.state.players[seat].zones["library"])

    def _clear_and_seed_library(
        self,
        game,
        seat: str,
        specs: list[tuple[str, str]],
    ) -> list:
        player = game.state.players[seat]
        for oid in list(player.zones["library"]):
            game.state.cards.pop(oid, None)
        player.zones["library"].clear()
        added = []
        for name, ref in specs:
            added.append(self.add(game.engine, name, seat=seat, zone="library", ref=ref))
        return added

    def test_event_matching_and_multiplayer_batching_unplayed_opp_land_entry(self) -> None:
        game = self.session(80502001)
        active = list(game.engine.active_seats)
        opp_1 = active[1]
        opp_2 = active[2] if len(active) > 2 else active[1]
        self.checkpoint(game)

        # Played land does NOT trigger
        self.assertFalse(
            owner.event_matches_unplayed_opponent_land_entry(
                game.engine,
                source_controller="A",
                context={"types": ("land",), "controller": opp_1, "cause": "land play"},
            )
        )
        # Self-controlled unplayed land does NOT trigger
        self.assertFalse(
            owner.event_matches_unplayed_opponent_land_entry(
                game.engine,
                source_controller="A",
                context={"types": ("land",), "controller": "A", "cause": "effect"},
            )
        )
        # Non-land unplayed entry does NOT trigger
        self.assertFalse(
            owner.event_matches_unplayed_opponent_land_entry(
                game.engine,
                source_controller="A",
                context={"types": ("creature",), "controller": opp_1, "cause": "effect"},
            )
        )
        # Unplayed opponent land DOES trigger
        self.assertTrue(
            owner.event_matches_unplayed_opponent_land_entry(
                game.engine,
                source_controller="A",
                context={"types": ("land",), "controller": opp_1, "cause": "effect"},
            )
        )

        # Coalesces simultaneous lands under same opponent into one batch; keeps distinct opponents separate
        entries = [
            {"types": ("land",), "controller": opp_1, "cause": "effect", "card": "l1"},
            {"types": ("land",), "controller": opp_1, "cause": "effect", "card": "l2"},
            {"types": ("land",), "controller": opp_1, "cause": "land play", "card": "l3"},
            {"types": ("land",), "controller": "A", "cause": "effect", "card": "l4"},
            {"types": ("land",), "controller": opp_2, "cause": "effect", "card": "l5"},
        ]
        batches = owner.qualifying_unplayed_opponent_land_batches(
            game.engine,
            source_controller="A",
            entries=entries,
        )
        if opp_1 != opp_2:
            self.assertEqual(len(batches), 2)
            counts_by_seat = {batch[0]["controller"]: len(batch) for batch in batches}
            self.assertEqual(counts_by_seat, {opp_1: 2, opp_2: 1})
        else:
            self.assertEqual(len(batches), 1)
            self.assertEqual(len(batches[0]), 3)

        # Aggregation scope groups by entering controller
        prog = SimpleNamespace(
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            ability_id="trigger:unplayed-land-entry",
            event_condition=owner.unplayed_opponent_land_entry_condition(),
            cost_schema=None,
            target_schema=None,
            trigger_limit=dict(owner.TRIGGER_LIMIT_DICT),
            handlers=(),
            destination=None,
            coverage=tuple(sorted(owner.REQUIRED_COVERAGE)),
            effects=(owner.unplayed_opponent_land_entry_effect(),),
            capability_dependencies=owner.DEPENDENCIES,
            provenance={"template_id": owner.TEMPLATE},
        )
        self.assertEqual(
            owner.unplayed_opponent_land_entry_aggregation_scope(
                prog,
                {"controller": opp_1},
            ),
            {"controller": opp_1},
        )

    def test_search_tapped_privacy_and_nonbasic_subtype_unplayed_opp_land_entry(self) -> None:
        game = self.session(80502002)
        cards = self._clear_and_seed_library(
            game,
            "A",
            [
                ("Forest", "lib-forest-1"),
                ("Hallowed Fountain", "lib-dual-plains-1"),
                ("Grizzly Bears", "lib-bear-1"),
                ("Sacred Foundry", SENTINEL_REF),
            ],
        )
        dual_plains = cards[1]
        self.checkpoint(game)
        before_shuffles_a = self._shuffle_count(game, "A")
        before_shuffles_b = self._shuffle_count(game, "B")
        effect = owner.unplayed_opponent_land_entry_effect(land_subtype="plains")

        result = owner.resolve_unplayed_opponent_land_entry(
            game.engine,
            effect,
            actor="A",
            source_logical_object_id="perm-1@1",
            program_key="prog:unplayed-land-1",
            accept=True,
            selected_ref=dual_plains.ref,
            source_ref="src-trig-1",
        )
        self.assertTrue(result.accepted)
        self.assertFalse(result.already_used_this_turn)
        self.assertFalse(result.prohibited)
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertFalse(result.fail_to_find)
        self.assertEqual(result.destination, "battlefield")
        self.assertEqual(result.controller, "A")
        self.assertTrue(result.tapped)
        self.assertEqual(dual_plains.zone, "battlefield")
        self.assertEqual(dual_plains.controller, "A")
        self.assertTrue(dual_plains.tapped)
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles_a + 1)
        self.assertEqual(self._shuffle_count(game, "B"), before_shuffles_b)

        # Hidden sentinel library card never leaks to opponents or spectator
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(
                packet_without_decision_capability(game.packet(principal, full=True))
            )
            self.assertNotIn(SENTINEL_REF, packet_text)
        private_logs = [e for e in game.state.events if e.code == "library.search.private"]
        self.assertEqual(len(private_logs), 1)
        self.assertEqual(sorted(private_logs[0].visibility), ["A", "analyst"])
        public_logs = [e for e in game.state.events if e.code == "library.search"]
        self.assertEqual(len(public_logs), 1)
        self.assertNotIn(SENTINEL_REF, json.dumps(public_logs[0].details))

    def test_decline_keeps_use_while_fail_to_find_spends_and_new_incarnation_resets_unplayed_opp_land_entry(
        self,
    ) -> None:
        game = self.session(80502003)
        self._clear_and_seed_library(
            game,
            "A",
            [
                ("Plains", "lib-plains-u1"),
                ("Sacred Foundry", SENTINEL_REF),
                ("Forest", "lib-forest-u1"),
            ],
        )
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        before_order = self._library_order(game, "A")
        before_shuffles = self._shuffle_count(game, "A")
        effect = owner.unplayed_opponent_land_entry_effect(land_subtype="plains")
        src_id = "perm-src@1"
        prog_key = "prog:unplayed-land-u1"

        # Decline does NOT search, does NOT shuffle, exact hash preserved, keeps use available
        declined = owner.resolve_unplayed_opponent_land_entry(
            game.engine,
            effect,
            actor="A",
            source_logical_object_id=src_id,
            program_key=prog_key,
            accept=False,
            selected_ref=None,
            source_ref="src-trig-decline",
        )
        self.assertFalse(declined.accepted)
        self.assertFalse(declined.already_used_this_turn)
        self.assertFalse(declined.searched)
        self.assertFalse(declined.shuffled)
        self.assertEqual(self._library_order(game, "A"), before_order)
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertTrue(
            owner.optional_land_search_usage_available(
                game.engine,
                source_logical_object_id=src_id,
                program_key=prog_key,
                controller="A",
            )
        )

        # Fail-to-find IS legal, shuffles, AND spends the turn's single use
        ftf = owner.resolve_unplayed_opponent_land_entry(
            game.engine,
            effect,
            actor="A",
            source_logical_object_id=src_id,
            program_key=prog_key,
            accept=True,
            selected_ref=None,
            source_ref="src-trig-ftf",
        )
        self.assertTrue(ftf.accepted)
        self.assertTrue(ftf.searched)
        self.assertTrue(ftf.shuffled)
        self.assertTrue(ftf.fail_to_find)
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles + 1)
        self.assertFalse(
            owner.optional_land_search_usage_available(
                game.engine,
                source_logical_object_id=src_id,
                program_key=prog_key,
                controller="A",
            )
        )

        # Second stacked trigger from same incarnation sees already_used_this_turn=True
        hash_after_ftf = authoritative_state_hash(game.state)
        blocked = owner.resolve_unplayed_opponent_land_entry(
            game.engine,
            effect,
            actor="A",
            source_logical_object_id=src_id,
            program_key=prog_key,
            accept=True,
            selected_ref="lib-plains-u1",
            source_ref="src-trig-2",
        )
        self.assertTrue(blocked.already_used_this_turn)
        self.assertFalse(blocked.searched)
        self.assertFalse(blocked.shuffled)
        self.assertEqual(authoritative_state_hash(game.state), hash_after_ftf)

        # New incarnation (blink/re-entry) gets a fresh once-per-turn budget
        fresh = owner.resolve_unplayed_opponent_land_entry(
            game.engine,
            effect,
            actor="A",
            source_logical_object_id="perm-src@2",
            program_key=prog_key,
            accept=True,
            selected_ref="lib-plains-u1",
            source_ref="src-trig-fresh",
        )
        self.assertTrue(fresh.searched)
        self.assertFalse(fresh.already_used_this_turn)
        self.assertEqual(fresh.found_ref, "lib-plains-u1")
        self.assertTrue(fresh.tapped)

    def test_prohibition_rollback_wrong_actor_and_replay_unplayed_opp_land_entry(self) -> None:
        game = self.session(80502004)
        self._clear_and_seed_library(
            game,
            "A",
            [
                ("Forest", "lib-bad-forest"),
                ("Grizzly Bears", "lib-bad-creature"),
                ("Plains", "lib-ok-plains"),
                ("Hallowed Fountain", SENTINEL_REF),
            ],
        )
        opp_plains = self.add(game.engine, "Plains", seat="B", zone="library", ref="opp-lib-plains")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.unplayed_opponent_land_entry_effect(land_subtype="plains")

        # Wrong actor fails closed with exact rollback hash
        with self.assertRaises(GameRuleError):
            owner.resolve_unplayed_opponent_land_entry(
                game.engine,
                effect,
                actor="B",
                source_logical_object_id="perm-rb@1",
                program_key="prog:unplayed-rb",
                accept=True,
                selected_ref="lib-ok-plains",
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Decline with selected card fails closed
        with self.assertRaises(GameRuleError):
            owner.resolve_unplayed_opponent_land_entry(
                game.engine,
                effect,
                actor="A",
                source_logical_object_id="perm-rb@1",
                program_key="prog:unplayed-rb",
                accept=False,
                selected_ref="lib-ok-plains",
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Wrong subtype, non-land, opponent card, unknown ref all fail closed
        for bad_ref in ("lib-bad-forest", "lib-bad-creature", opp_plains.ref, "nonexistent-ref"):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_unplayed_opponent_land_entry(
                        game.engine,
                        effect,
                        actor="A",
                        source_logical_object_id="perm-rb@1",
                        program_key="prog:unplayed-rb",
                        accept=True,
                        selected_ref=bad_ref,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Library search prohibition prevents search/shuffle and keeps turn use available
        game2 = self.session(80502005)
        self._clear_and_seed_library(
            game2,
            "A",
            [("Plains", "lib-lock-plains"), ("Sacred Foundry", SENTINEL_REF)],
        )
        apply_library_search_prohibition(game2.engine, actor="B", source_id="src-lock")
        self.checkpoint(game2)
        hash_with_lock = authoritative_state_hash(game2.state)
        shuffles_before_lock = self._shuffle_count(game2, "A")
        locked = owner.resolve_unplayed_opponent_land_entry(
            game2.engine,
            effect,
            actor="A",
            source_logical_object_id="perm-lock@1",
            program_key="prog:unplayed-lock",
            accept=True,
            selected_ref="lib-lock-plains",
            source_ref="src-trig-lock",
        )
        self.assertTrue(locked.prohibited)
        self.assertFalse(locked.searched)
        self.assertFalse(locked.shuffled)
        self.assertEqual(self._shuffle_count(game2, "A"), shuffles_before_lock)
        self.assertTrue(
            owner.optional_land_search_usage_available(
                game2.engine,
                source_logical_object_id="perm-lock@1",
                program_key="prog:unplayed-lock",
                controller="A",
            )
        )
        self.assertEqual(authoritative_state_hash(game2.state), hash_with_lock)

        # Exact Game Record v3 replay preserves authoritative state hash
        replayed = self.replay(game2, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), hash_with_lock)

    def test_prepare_and_complete_private_choice_contract_unplayed_opp_land_entry(self) -> None:
        game = self.session(80502006)
        self._clear_and_seed_library(
            game,
            "A",
            [("Plains", "lib-choice-plains"), ("Sacred Foundry", SENTINEL_REF)],
        )
        self.checkpoint(game)
        effect = owner.unplayed_opponent_land_entry_effect(land_subtype="plains")
        query = SimpleNamespace(host=game.engine, active_seats=game.engine.active_seats)
        context = SimpleNamespace(
            query=query,
            actor="A",
            source_logical_object_id="perm-ch@1",
            program_key="prog:unplayed-ch",
            stack_ref="stack-1",
            stack_label="Unplayed land entry search",
        )

        prep = owner.prepare_unplayed_opponent_land_entry(effect, context)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        public_json = json.dumps(dict(prep.request.public_context))
        self.assertNotIn("lib-choice-plains", public_json)
        self.assertNotIn(SENTINEL_REF, public_json)

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        # Decline emits empty completion
        declined = owner.complete_unplayed_opponent_land_entry(
            continuation, {"accept": False, "objects": []}, query
        )
        self.assertEqual(declined.intents, ())

        # Fail-to-find emits domain intent with selected_ref=None
        ftf = owner.complete_unplayed_opponent_land_entry(
            continuation, {"accept": True, "objects": []}, query
        )
        self.assertEqual(len(ftf.intents), 1)
        self.assertIsNone(ftf.intents[0].effect["selected_ref"])

        # Valid pick emits domain intent
        picked = owner.complete_unplayed_opponent_land_entry(
            continuation, {"accept": True, "objects": [SENTINEL_REF]}, query
        )
        self.assertEqual(len(picked.intents), 1)
        self.assertEqual(picked.intents[0].effect["selected_ref"], SENTINEL_REF)
        self.assertEqual(
            picked.intents[0].effect["source_logical_object_id"], "perm-ch@1"
        )

        # Out-of-bounds / illegal selection fails closed
        with self.assertRaises(SemanticChoiceError):
            owner.complete_unplayed_opponent_land_entry(
                continuation, {"accept": True, "objects": ["not-legal"]}, query
            )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_unplayed_opponent_land_entry(
                continuation, {"accept": False, "objects": [SENTINEL_REF]}, query
            )

        # Once used this turn, prepare returns automatic_preparation (no prompt)
        owner.commit_optional_land_search_usage(
            game.engine,
            source_logical_object_id="perm-ch@1",
            program_key="prog:unplayed-ch",
            controller="A",
        )
        auto_prep = owner.prepare_unplayed_opponent_land_entry(effect, context)
        self.assertIsNone(auto_prep.request)

    def test_live_dispatch_choice_registry_and_condition_wiring_unplayed_opp_land_entry(self) -> None:
        from quorune.effect_runtime.damage_life_and_turns import HANDLERS
        from quorune.rules.aggregated_arrival_counters import capture_trigger_aggregation_context
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.trigger_discovery import semantic_event_condition_matches

        handler = default_semantic_choice_registry().handler_for_operation(owner.OPERATION)
        self.assertEqual(handler.operation, owner.OPERATION)

        game = self.session(80502006)
        self._clear_and_seed_library(game, "A", [("Plains", "lib-live-plains")])
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-live-gnome")

        # Choice handler prepare works with SemanticChoiceContext-style semantic_program_id fallback.
        effect = owner.unplayed_opponent_land_entry_effect(land_subtype="plains")
        context = SimpleNamespace(
            actor="A",
            stack_ref="stack-live-1",
            stack_label="Deep Gnome Terramancer",
            source_logical_object_id=source.logical_object_id,
            semantic_program_id="prog:unplayed-live",
            query=SimpleNamespace(
                active_seats=("A", "B", "C", "D"),
                host=game.engine,
            ),
        )
        prep = handler.prepare(effect, context)
        self.assertIsNotNone(prep.request)
        continuation = SimpleNamespace(effect=prep.continuation_effect)
        completion = handler.complete(
            continuation,
            {"accept": True, "objects": ["lib-live-plains"]},
            context.query,
        )
        self.assertEqual(len(completion.intents), 1)
        domain_effect = dict(completion.intents[0].effect)

        # Effect dispatch in damage_life_and_turns no longer raises TypeError and defaults accept/replacements.
        result = HANDLERS[owner.OPERATION](
            game.engine,
            {**domain_effect, "accept": None, "replacement_selections": None},
            actor="A",
            operation=owner.OPERATION,
            reason="live-unplayed-land-entry",
        )
        self.assertTrue(result.accepted)
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertEqual(result.found_ref, "lib-live-plains")
        self.assertTrue(result.tapped)

        # Live condition matching delegates to event_matches_unplayed_opponent_land_entry.
        cond = owner.unplayed_opponent_land_entry_condition()
        self.assertTrue(
            semantic_event_condition_matches(
                game.engine,
                cond,
                source=source,
                context={"types": ["land"], "controller": "B", "cause": "rampant growth"},
            )
        )
        self.assertFalse(
            semantic_event_condition_matches(
                game.engine,
                cond,
                source=source,
                context={"types": ["land"], "controller": "B", "cause": "land play"},
            )
        )
        self.assertFalse(
            semantic_event_condition_matches(
                game.engine,
                cond,
                source=source,
                context={"types": ["land"], "controller": "A", "cause": "rampant growth"},
            )
        )

        # Live aggregation scoping coalesces per (source, ability, entering_opponent).
        program = SimpleNamespace(
            key="prog:unplayed-live",
            ability_id="trigger:permanent.enter",
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            event_condition=cond,
            effects=(effect,),
            handlers=(),
            target_schema=None,
            cost_schema=None,
            trigger_limit=owner.TRIGGER_LIMIT_DICT,
            destination=None,
            capability_dependencies=owner.DEPENDENCIES,
            coverage=tuple(owner.REQUIRED_COVERAGE),
            provenance={"template_id": owner.TEMPLATE},
        )
        c_b1: dict[str, object] = {}
        c_b2: dict[str, object] = {}
        c_c1: dict[str, object] = {}
        capture_trigger_aggregation_context(
            c_b1, program, source, owner.EVENT, {"event_id": "batch-1", "controller": "B"}
        )
        capture_trigger_aggregation_context(
            c_b2, program, source, owner.EVENT, {"event_id": "batch-1", "controller": "B"}
        )
        capture_trigger_aggregation_context(
            c_c1, program, source, owner.EVENT, {"event_id": "batch-1", "controller": "C"}
        )
        self.assertEqual(c_b1["one_or_more_aggregation_id"], c_b2["one_or_more_aggregation_id"])
        self.assertNotEqual(c_b1["one_or_more_aggregation_id"], c_c1["one_or_more_aggregation_id"])


if __name__ == "__main__":
    unittest.main()
