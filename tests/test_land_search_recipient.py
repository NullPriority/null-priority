"""Focused tests for neutral land-subtype search onto the battlefield under a target player's control."""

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
from quorune.compiler.descriptor_template_common import player_target_schema
from quorune.compiler.land_search_recipient_templates import (
    land_search_recipient_body_template,
    land_search_recipient_template,
    land_search_recipient_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import land_search_recipient as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_search_rules import apply_library_search_prohibition
from quorune.semantic_choices.model import SemanticChoiceError


EXACT_BODY = (
    "you may search your library for a Forest card, "
    "put it onto the battlefield tapped under target player's control, then shuffle."
)
EXACT_FULL_LINE = (
    "When this creature enters, you may search your library for a Forest card, "
    "put it onto the battlefield tapped under target player's control, then shuffle."
)
SENTINEL_REF = "sentinel-hidden-lib-7a9c4e"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class LandSearchRecipientUnitTests(unittest.TestCase):
    def test_template_compilation_generalization_and_negative_wordings_land_search_recipient(self) -> None:
        compiled = land_search_recipient_body_template(EXACT_BODY, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(target_schema, player_target_schema("any"))
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.land_search_recipient_effect(
                    controller="$controller",
                    target_player="$target.0",
                    land_subtype="forest",
                    optional=True,
                    tapped=True,
                ),
            ),
        )
        self.assertEqual(
            owner.land_search_recipient_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Full trigger line + curly apostrophe + missing trailing period
        self.assertEqual(
            land_search_recipient_template(EXACT_FULL_LINE, source_is_permanent=True),
            compiled,
        )
        curly = (
            "When this creature enters, you may search your library for a Forest card, "
            "put it onto the battlefield tapped under target player\u2019s control, then shuffle"
        )
        self.assertEqual(
            land_search_recipient_template(curly, source_is_permanent=True),
            compiled,
        )

        # Trigger binding wrapper accepts battlefield permanent.enter.self only
        ok_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
        )
        self.assertEqual(
            land_search_recipient_trigger_template(ok_binding, EXACT_BODY),
            compiled,
        )
        for bad_event, bad_zone in (
            ("step.begin", "battlefield"),
            ("permanent.leave.self", "battlefield"),
            ("permanent.enter.self", "graveyard"),
            ("permanent.enter.self", "hand"),
        ):
            with self.subTest(event=bad_event, zone=bad_zone):
                bad_binding = SimpleNamespace(
                    event=SimpleNamespace(value=bad_event),
                    active_zone=bad_zone,
                )
                self.assertIsNone(
                    land_search_recipient_trigger_template(bad_binding, EXACT_BODY)
                )

        # Non-permanent / unknown source_is_permanent must fail closed
        self.assertIsNone(land_search_recipient_body_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(land_search_recipient_body_template(EXACT_BODY, source_is_permanent=None))
        self.assertIsNone(land_search_recipient_template(EXACT_FULL_LINE, source_is_permanent=False))
        self.assertIsNone(land_search_recipient_template(EXACT_FULL_LINE, source_is_permanent=None))

        # Generalizes cleanly across all supported land subtypes (including vowel-initial Island)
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
                text = (
                    f"You may search your library for {article} {subtype.capitalize()} card, "
                    "put it onto the battlefield tapped under target player's control, then shuffle."
                )
                result = land_search_recipient_body_template(text, source_is_permanent=True)
                self.assertIsNotNone(result)
                self.assertEqual(
                    result[1][0][owner.SPEC_FIELD]["land_subtype"],
                    subtype,
                )
                self.assertTrue(result[1][0][owner.SPEC_FIELD]["optional"])
                self.assertTrue(result[1][0][owner.SPEC_FIELD]["tapped"])

        # Mandatory variant supported cleanly
        mandatory_text = (
            "Search your library for a Forest card, "
            "put it onto the battlefield tapped under target player's control, then shuffle."
        )
        mandatory = land_search_recipient_body_template(mandatory_text, source_is_permanent=True)
        self.assertIsNotNone(mandatory)
        self.assertFalse(mandatory[1][0][owner.SPEC_FIELD]["optional"])

        # Negative nearby wordings must all fail closed
        bad_clauses = (
            "",
            "You may search your library for an Forest card, put it onto the battlefield tapped under target player's control, then shuffle.",
            "You may search your library for a Island card, put it onto the battlefield tapped under target player's control, then shuffle.",
            "You may search your library for a basic Forest card, put it onto the battlefield tapped under target player's control, then shuffle.",
            "You may search your library for a land card, put it onto the battlefield tapped under target player's control, then shuffle.",
            "You may search your library for a Dragon card, put it onto the battlefield tapped under target player's control, then shuffle.",
            "You may search your library for a Forest or Plains card, put it onto the battlefield tapped under target player's control, then shuffle.",
            "You may search your library for up to two Forest cards, put them onto the battlefield tapped under target player's control, then shuffle.",
            "You may search your library for a Forest card, put it onto the battlefield under target player's control, then shuffle.",
            "You may search your library for a Forest card, put it onto the battlefield tapped under target opponent's control, then shuffle.",
            "You may search your library for a Forest card, put it onto the battlefield tapped under your control, then shuffle.",
            "You may search your library for a Forest card, put it onto the battlefield tapped under target player's control, then shuffle, then draw a card.",
            "You may search target player's library for a Forest card, put it onto the battlefield tapped under target player's control, then shuffle.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(land_search_recipient_body_template(bad, source_is_permanent=True))

    def test_program_and_spec_mutation_invariants(self) -> None:
        effect = owner.land_search_recipient_effect()
        schema = player_target_schema("any")
        base_program = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "ability_id": "test:etb-land-search-recipient",
            "event_condition": None,
            "cost_schema": None,
            "target_schema": schema,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.land_search_recipient_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )

        # Every structural mutation must fail closed with ValueError
        for mutation in (
            {"event": "step.begin"},
            {"active_zone": "graveyard"},
            {"target_schema": None},
            {"target_schema": player_target_schema("opponent")},
            {"target_schema": {**schema, "count": 2}},
            {"target_schema": {**schema, "count": True}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 2},)},
            {"effects": ({**effect, owner.FIELD: True},)},
            {"effects": (owner.land_search_recipient_effect(controller="A"),)},
            {"effects": (owner.land_search_recipient_effect(target_player="B"),)},
            {"effects": ()},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.land_search_recipient_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        # Spec validation rejects unsupported subtypes, uppercase subtypes, and tapped=False
        for bad_kwargs in (
            {"land_subtype": "Forest"},
            {"land_subtype": "dragon"},
            {"land_subtype": ""},
            {"tapped": False},
            {"optional": "yes"},
            {"controller": ""},
            {"target_player": ""},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.LandSearchRecipientSpec(**bad_kwargs)


class LandSearchRecipientEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Land search recipient",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _shuffle_count(self, game, seat: str) -> int:
        return int(game.state.players[seat].stats.get("shuffle_count", 0))

    def _library_order(self, game, seat: str) -> tuple[str, ...]:
        return tuple(game.state.players[seat].zones["library"])

    def _clear_and_seed_library(self, game, seat: str, specs: list[tuple[str, str]]) -> list:
        player = game.state.players[seat]
        for oid in list(player.zones["library"]):
            game.state.cards.pop(oid, None)
        player.zones["library"].clear()
        added = []
        for name, ref in specs:
            card = self.add(game.engine, name, seat=seat, zone="library", ref=ref)
            added.append(card)
        return added

    def test_target_self_nonbasic_forest_enters_tapped_and_shuffles(self) -> None:
        game = self.session(80501001)
        cards = self._clear_and_seed_library(
            game,
            "A",
            [
                ("Plains", "lib-plains-1"),
                ("Stomping Ground", "lib-dual-forest-1"),
                ("Grizzly Bears", "lib-bear-1"),
                ("Breeding Pool", SENTINEL_REF),
            ],
        )
        nonbasic_forest = cards[1]
        self.checkpoint(game)
        before_shuffles_a = self._shuffle_count(game, "A")
        before_shuffles_b = self._shuffle_count(game, "B")
        effect = owner.land_search_recipient_effect(land_subtype="forest", optional=True)

        result = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player="A",
            accept=True,
            selected_ref=nonbasic_forest.ref,
            source_ref="src-etb-1",
        )
        self.assertTrue(result.accepted)
        self.assertFalse(result.fizzled)
        self.assertFalse(result.prohibited)
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertFalse(result.fail_to_find)
        self.assertEqual(result.destination, "battlefield")
        self.assertEqual(result.controller, "A")
        self.assertTrue(result.tapped)
        self.assertEqual(nonbasic_forest.zone, "battlefield")
        self.assertEqual(nonbasic_forest.controller, "A")
        self.assertEqual(nonbasic_forest.owner, "A")
        self.assertTrue(nonbasic_forest.tapped)
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles_a + 1)
        self.assertEqual(self._shuffle_count(game, "B"), before_shuffles_b)

        # Strict privacy: hidden sentinel library card never appears in opponent/spectator packets
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(SENTINEL_REF, packet_text)

        # Verify private search log visibility is restricted strictly to [actor, "analyst"]
        private_logs = [e for e in game.state.events if e.code == "library.search.private"]
        self.assertEqual(len(private_logs), 1)
        self.assertEqual(sorted(private_logs[0].visibility), ["A", "analyst"])
        public_logs = [e for e in game.state.events if e.code == "library.search"]
        self.assertEqual(len(public_logs), 1)
        self.assertNotIn(SENTINEL_REF, json.dumps(public_logs[0].details))

    def test_target_opponent_multiplayer_owner_and_only_searcher_shuffles(self) -> None:
        game = self.session(80501002)
        active = list(game.engine.active_seats)
        recipient = active[-1]
        self.assertNotEqual(recipient, "A")
        cards = self._clear_and_seed_library(
            game,
            "A",
            [
                ("Forest", "lib-basic-forest-mp"),
                ("Murmuring Bosk", SENTINEL_REF),
                ("Island", "lib-island-mp"),
            ],
        )
        found = cards[0]
        self.checkpoint(game)
        before_shuffles = {seat: self._shuffle_count(game, seat) for seat in active}
        before_recipient_lib = self._library_order(game, recipient)
        effect = owner.land_search_recipient_effect(land_subtype="forest", optional=True)

        result = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player=recipient,
            accept=True,
            selected_ref=found.ref,
            source_ref="src-etb-mp",
        )
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertEqual(result.destination, "battlefield")
        self.assertEqual(result.controller, recipient)
        self.assertTrue(result.tapped)
        self.assertEqual(found.zone, "battlefield")
        self.assertEqual(found.owner, "A")
        self.assertEqual(found.controller, recipient)
        self.assertTrue(found.tapped)

        # Only A shuffled; recipient and other seats did NOT shuffle
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles["A"] + 1)
        for seat in active:
            if seat != "A":
                self.assertEqual(self._shuffle_count(game, seat), before_shuffles[seat])
        self.assertEqual(self._library_order(game, recipient), before_recipient_lib)

        # Privacy: neither recipient nor any other opponent nor spectator sees sentinel card
        for seat in active:
            if seat != "A":
                packet_text = json.dumps(
                    packet_without_decision_capability(game.packet(f"pilot:{seat}", full=True))
                )
                self.assertNotIn(SENTINEL_REF, packet_text)
        spectator_text = json.dumps(
            packet_without_decision_capability(game.packet("spectator", full=True))
        )
        self.assertNotIn(SENTINEL_REF, spectator_text)

    def test_decline_leaves_library_unshuffled_and_fail_to_find_shuffles(self) -> None:
        game = self.session(80501003)
        self._clear_and_seed_library(
            game,
            "A",
            [
                ("Forest", "lib-forest-d1"),
                ("Stomping Ground", SENTINEL_REF),
                ("Plains", "lib-plains-d1"),
            ],
        )
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        before_order = self._library_order(game, "A")
        before_shuffles = self._shuffle_count(game, "A")
        effect = owner.land_search_recipient_effect(land_subtype="forest", optional=True)

        # Decline -> exact state hash, order, and shuffle count preserved
        declined = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player="B",
            accept=False,
            selected_ref=None,
            source_ref="src-etb-decline",
        )
        self.assertFalse(declined.accepted)
        self.assertFalse(declined.searched)
        self.assertFalse(declined.shuffled)
        self.assertFalse(declined.fizzled)
        self.assertEqual(self._library_order(game, "A"), before_order)
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual([e for e in game.state.events if e.code == "library.search"], [])

        # Fail-to-find (accept=True, selected_ref=None) is legal even with matching cards present,
        # moves nothing, logs count=0, and MUST shuffle A's library.
        ftf = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player="B",
            accept=True,
            selected_ref=None,
            source_ref="src-etb-ftf",
        )
        self.assertTrue(ftf.accepted)
        self.assertTrue(ftf.searched)
        self.assertTrue(ftf.shuffled)
        self.assertTrue(ftf.fail_to_find)
        self.assertIsNone(ftf.found_ref)
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles + 1)
        public_logs = [e for e in game.state.events if e.code == "library.search"]
        self.assertEqual(len(public_logs), 1)
        self.assertEqual(public_logs[0].details["count"], 0)
        self.assertNotIn(SENTINEL_REF, json.dumps(public_logs[0].details))

    def test_fizzle_on_hexproof_shroud_and_departed_target_player(self) -> None:
        game = self.session(80501004)
        self._clear_and_seed_library(
            game,
            "A",
            [("Forest", "lib-forest-fz"), ("Plains", SENTINEL_REF)],
        )
        self.add(game.engine, "Leyline of Sanctity", seat="B", ref="hexproof-b")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        before_order = self._library_order(game, "A")
        before_shuffles = self._shuffle_count(game, "A")
        effect = owner.land_search_recipient_effect(land_subtype="forest", optional=True)

        # Target opponent with hexproof fizzles cleanly (no search, no shuffle)
        fizzled_hex = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player="B",
            accept=True,
            selected_ref="lib-forest-fz",
            source_ref="src-etb-hex",
        )
        self.assertTrue(fizzled_hex.fizzled)
        self.assertFalse(fizzled_hex.searched)
        self.assertFalse(fizzled_hex.shuffled)
        self.assertEqual(self._library_order(game, "A"), before_order)
        self.assertEqual(self._shuffle_count(game, "A"), before_shuffles)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Target player who left / lost fizzles cleanly
        game.state.players["C"].in_game = False
        hash_after_loss = authoritative_state_hash(game.state)
        fizzled_left = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player="C",
            accept=True,
            selected_ref="lib-forest-fz",
            source_ref="src-etb-left",
        )
        self.assertTrue(fizzled_left.fizzled)
        self.assertFalse(fizzled_left.searched)
        self.assertFalse(fizzled_left.shuffled)
        self.assertEqual(authoritative_state_hash(game.state), hash_after_loss)

        # Target self with shroud fizzles cleanly
        game.state.players["A"].stats["shroud"] = True
        hash_after_shroud = authoritative_state_hash(game.state)
        fizzled_shroud = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player="A",
            accept=True,
            selected_ref="lib-forest-fz",
            source_ref="src-etb-shroud",
        )
        self.assertTrue(fizzled_shroud.fizzled)
        self.assertFalse(fizzled_shroud.searched)
        self.assertFalse(fizzled_shroud.shuffled)
        self.assertEqual(authoritative_state_hash(game.state), hash_after_shroud)

        # Self-targeting when A has hexproof (not shroud) is legal!
        game.state.players["A"].stats["shroud"] = False
        game.state.players["A"].stats["hexproof"] = True
        self.assertTrue(
            owner.target_player_is_legal_recipient(game.engine, actor="A", recipient="A")
        )
        ok_self = owner.resolve_land_search_recipient(
            game.engine,
            effect,
            actor="A",
            target_player="A",
            accept=True,
            selected_ref="lib-forest-fz",
            source_ref="src-etb-self-hex",
        )
        self.assertFalse(ok_self.fizzled)
        self.assertTrue(ok_self.searched)
        self.assertTrue(ok_self.shuffled)
        self.assertEqual(ok_self.controller, "A")

    def test_search_prohibition_rollback_wrong_actor_invalid_pick_and_replay(self) -> None:
        game = self.session(80501005)
        self._clear_and_seed_library(
            game,
            "A",
            [
                ("Plains", "lib-bad-plains"),
                ("Grizzly Bears", "lib-bad-creature"),
                ("Forest", "lib-ok-forest"),
                ("Breeding Pool", SENTINEL_REF),
            ],
        )
        opp_forest = self.add(game.engine, "Forest", seat="B", zone="library", ref="opp-lib-forest")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.land_search_recipient_effect(land_subtype="forest", optional=True)

        # Wrong actor rejected with exact rollback hash
        with self.assertRaises(GameRuleError):
            owner.resolve_land_search_recipient(
                game.engine,
                effect,
                actor="B",
                target_player="A",
                accept=True,
                selected_ref="lib-ok-forest",
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Decline with a selected card fails closed before mutation
        with self.assertRaises(GameRuleError):
            owner.resolve_land_search_recipient(
                game.engine,
                effect,
                actor="A",
                target_player="B",
                accept=False,
                selected_ref="lib-ok-forest",
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Mandatory search cannot be declined
        mandatory = owner.land_search_recipient_effect(land_subtype="forest", optional=False)
        with self.assertRaises(GameRuleError):
            owner.resolve_land_search_recipient(
                game.engine,
                mandatory,
                actor="A",
                target_player="B",
                accept=False,
                selected_ref=None,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Wrong subtype, non-land, opponent library card, and unknown ref all fail closed
        for bad_ref in ("lib-bad-plains", "lib-bad-creature", opp_forest.ref, "nonexistent-ref"):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_land_search_recipient(
                        game.engine,
                        effect,
                        actor="A",
                        target_player="B",
                        accept=True,
                        selected_ref=bad_ref,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Static/resolution search prohibition prevents searching and shuffling
        game2 = self.session(80501007)
        self._clear_and_seed_library(
            game2,
            "A",
            [("Forest", "lib-locked-forest"), ("Breeding Pool", SENTINEL_REF)],
        )
        apply_library_search_prohibition(game2.engine, actor="B", source_id="src-lock")
        self.checkpoint(game2)
        hash_with_lock = authoritative_state_hash(game2.state)
        shuffles_before_lock = self._shuffle_count(game2, "A")
        locked = owner.resolve_land_search_recipient(
            game2.engine,
            effect,
            actor="A",
            target_player="B",
            accept=True,
            selected_ref="lib-locked-forest",
            source_ref="src-etb-locked",
        )
        self.assertTrue(locked.prohibited)
        self.assertFalse(locked.searched)
        self.assertFalse(locked.shuffled)
        self.assertEqual(self._shuffle_count(game2, "A"), shuffles_before_lock)
        self.assertEqual(authoritative_state_hash(game2.state), hash_with_lock)

        # Record replay(load=True) preserves exact authoritative_state_hash
        replayed = self.replay(game2, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), hash_with_lock)

    def test_prepare_and_complete_private_choice_contract(self) -> None:
        game = self.session(80501006)
        self._clear_and_seed_library(
            game,
            "A",
            [("Forest", "lib-choice-forest"), ("Stomping Ground", SENTINEL_REF)],
        )
        self.checkpoint(game)
        effect = owner.land_search_recipient_effect(land_subtype="forest", optional=True)
        query = SimpleNamespace(host=game.engine, active_seats=game.engine.active_seats)
        context = SimpleNamespace(
            query=query,
            actor="A",
            targets=("B",),
            stack_item=None,
            stack_ref="stack-1",
            stack_label="ETB search",
        )

        prep = owner.prepare_land_search_recipient(effect, context)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        # Public context MUST NOT expose library card refs or sentinel
        public_json = json.dumps(dict(prep.request.public_context))
        self.assertNotIn("lib-choice-forest", public_json)
        self.assertNotIn(SENTINEL_REF, public_json)

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        # Decline produces empty completion (no domain intent)
        declined = owner.complete_land_search_recipient(
            continuation, {"accept": False, "objects": []}, query
        )
        self.assertEqual(declined.intents, ())

        # Fail-to-find emits domain intent with selected_ref=None
        ftf = owner.complete_land_search_recipient(
            continuation, {"accept": True, "objects": []}, query
        )
        self.assertEqual(len(ftf.intents), 1)
        self.assertIsNone(ftf.intents[0].effect["selected_ref"])

        # Valid pick emits domain intent targeting B
        picked = owner.complete_land_search_recipient(
            continuation, {"accept": True, "objects": [SENTINEL_REF]}, query
        )
        self.assertEqual(len(picked.intents), 1)
        self.assertEqual(picked.intents[0].effect["selected_ref"], SENTINEL_REF)
        self.assertEqual(picked.intents[0].effect["target_player"], "B")

        # Out-of-bounds / illegal selection fails closed
        with self.assertRaises(SemanticChoiceError):
            owner.complete_land_search_recipient(
                continuation, {"accept": True, "objects": ["not-legal"]}, query
            )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_land_search_recipient(
                continuation, {"accept": False, "objects": [SENTINEL_REF]}, query
            )


if __name__ == "__main__":
    unittest.main()
