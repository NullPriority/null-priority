"""Focused tests for targeted opponent-library searches onto the battlefield on real CommanderEngine."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.search_opp_lib_onto_bf_templates import (
    search_opp_lib_onto_bf_spell_template,
    search_opp_lib_onto_bf_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_query import ObjectQueryResult
from quorune.record import authoritative_state_hash
from quorune.rules import search_opp_lib_onto_bf as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner


PRIVATE_SENTINEL_REF = "sentinel-hidden-lib-7a2e9c"
CREATURE_LINE = (
    "Search target opponent's library for a creature card and put that card onto "
    "the battlefield under your control. Then that player shuffles."
)
ARTIFACT_LINE = (
    "Search target opponent's library for an artifact card and put that card onto "
    "the battlefield under your control. Then that player shuffles."
)


class _EngineSearchContext:
    """Thin adapter bridging real CommanderEngine state to search_opp_lib_onto_bf callbacks."""

    def __init__(
        self,
        engine,
        *,
        controller: str = "A",
        target_opponent: str = "B",
        search_window_limit: int | None = None,
        search_prohibited: bool = False,
    ) -> None:
        self._engine = engine
        self.controller = controller
        self.target_opponent = target_opponent
        self.active_seats = tuple(engine.active_seats)
        self.search_window_limit = search_window_limit
        self.search_prohibited = search_prohibited
        self.shuffles: list[str] = []

    def library_cards(self, player: str) -> list[ObjectQueryResult]:
        rows: list[ObjectQueryResult] = []
        for oid in self._engine.state.players[player].zones["library"]:
            card = self._engine.state.cards[oid]
            types = tuple(self._engine._effective_type_parts(card)[0])
            rows.append(
                ObjectQueryResult(
                    object_id=card.object_id,
                    logical_object_id=card.logical_object_id,
                    ref=card.ref,
                    printed_name=card.printed_name,
                    owner=card.owner,
                    controller=card.controller,
                    zone=card.zone,
                    types=types,
                )
            )
        return rows

    def move_to_battlefield(
        self,
        *,
        ref: str,
        from_owner: str,
        controller: str,
        replacement_selections: dict[str, object],
    ) -> dict[str, object]:
        del from_owner
        card = next(c for c in self._engine.state.cards.values() if c.ref == ref)
        moved = ZoneTransitionOwner(self._engine).move_card(
            card.object_id,
            "battlefield",
            reason="search_opp_lib_onto_bf",
            controller=controller,
            replacement_selections=tuple(replacement_selections.values()),
        )
        redirected = moved.zone != "battlefield"
        return {
            "object_id": moved.object_id,
            "logical_object_id": moved.logical_object_id,
            "controller": None if redirected else moved.controller,
            "redirected_by_replacement": redirected,
        }

    def shuffle_library(self, player: str) -> None:
        self._engine.shuffle_library(player, reason="search_opp_lib_onto_bf")
        self.shuffles.append(player)


class SearchOppLibOntoBfUnitTests(unittest.TestCase):
    def test_template_positive_variants_search_opp_lib_onto_bf(self) -> None:
        cases = (
            (CREATURE_LINE, "creature"),
            (ARTIFACT_LINE, "artifact"),
            (
                "Search target opponent\u2019s library for a creature card and put it onto "
                "the battlefield under your control. Then that player shuffles their library.",
                "creature",
            ),
            (
                "Search target opponent's library for an artifact card and put it onto "
                "the battlefield under your control. Then that player shuffles that library.",
                "artifact",
            ),
        )
        for text, expected_type in cases:
            with self.subTest(text=text):
                compiled = search_opp_lib_onto_bf_template(text, source_is_permanent=False)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertEqual(target_schema, owner.search_opp_lib_target_schema())
                self.assertIn(owner.MECHANIC, mechanics)
                self.assertEqual(effects, (owner.search_opp_lib_onto_bf_effect(card_type=expected_type),))
                self.assertEqual(
                    owner.search_opp_lib_onto_bf_node_capabilities(effects, target_schema, None, mechanics),
                    owner.DEPENDENCIES,
                )

        binding = SimpleNamespace(event=owner.EVENT, active_zone=owner.ACTIVE_ZONE, text=CREATURE_LINE)
        self.assertEqual(
            search_opp_lib_onto_bf_spell_template(binding, CREATURE_LINE),
            search_opp_lib_onto_bf_template(CREATURE_LINE, source_is_permanent=False),
        )

    def test_template_negative_wordings_and_bindings_search_opp_lib_onto_bf(self) -> None:
        self.assertIsNone(search_opp_lib_onto_bf_template(CREATURE_LINE, source_is_permanent=True))
        bad_lines = (
            "Search target player's library for a creature card and put that card onto the battlefield under your control. Then that player shuffles.",
            "Search your library for a creature card and put that card onto the battlefield under your control. Then shuffle.",
            "Search target opponent's library for an creature card and put that card onto the battlefield under your control. Then that player shuffles.",
            "Search target opponent's library for a artifact card and put that card onto the battlefield under your control. Then that player shuffles.",
            "Search target opponent's library for a land card and put that card onto the battlefield under your control. Then that player shuffles.",
            "Search target opponent's library for an enchantment card and put that card onto the battlefield under your control. Then that player shuffles.",
            "Search target opponent's library for a creature card and put that card onto the battlefield tapped under your control. Then that player shuffles.",
            "Search target opponent's library for a creature card and put that card onto the battlefield under their control. Then that player shuffles.",
            "Search target opponent's library for a creature card and put that card into your hand. Then that player shuffles.",
            "Search target opponent's library for a creature card and put that card onto the battlefield under your control.",
            "Search target opponent's library for a creature card and put that card onto the battlefield under your control. Then that player shuffles. Draw a card.",
            "You may search target opponent's library for a creature card and put that card onto the battlefield under your control. Then that player shuffles.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(search_opp_lib_onto_bf_template(bad, source_is_permanent=False))

        for bad_binding in (
            None,
            SimpleNamespace(event="permanent.enter.self", active_zone=owner.ACTIVE_ZONE, text=CREATURE_LINE),
            SimpleNamespace(event=owner.EVENT, active_zone="battlefield", text=CREATURE_LINE),
            SimpleNamespace(event=owner.EVENT, active_zone=owner.ACTIVE_ZONE, text=ARTIFACT_LINE),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(search_opp_lib_onto_bf_spell_template(bad_binding, CREATURE_LINE))

    def test_program_invariants_and_zero_new_capabilities_search_opp_lib_onto_bf(self) -> None:
        effect = owner.search_opp_lib_onto_bf_effect(card_type="artifact")
        program = SimpleNamespace(
            event=owner.EVENT, active_zone=owner.ACTIVE_ZONE,
            target_schema=owner.search_opp_lib_target_schema(),
            cost_schema=None, event_condition=None, trigger_limit=None,
            handlers=(), effects=(effect,), coverage=(owner.MECHANIC,),
        )
        self.assertEqual(owner.search_opp_lib_onto_bf_runtime_dependencies(program), owner.DEPENDENCIES)
        for bad in (
            {"op": owner.OPERATION, owner.FIELD: 99, owner.SPEC_FIELD: effect[owner.SPEC_FIELD]},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "card_type": "land"}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: effect[owner.SPEC_FIELD], "extra": True},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(
                    owner.search_opp_lib_onto_bf_node_capabilities((bad,), owner.search_opp_lib_target_schema()), (),
                )
                with self.assertRaises(ValueError):
                    owner.parse_search_opp_lib_onto_bf_effect(bad)

        bad_program = SimpleNamespace(
            event=owner.EVENT, active_zone=owner.ACTIVE_ZONE,
            target_schema={"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1},
            cost_schema=None, event_condition=None, trigger_limit=None,
            handlers=(), effects=(effect,), coverage=(owner.MECHANIC,),
        )
        with self.assertRaises(ValueError):
            owner.search_opp_lib_onto_bf_runtime_dependencies(bad_program)


class SearchOppLibOntoBfEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Search opp lib onto bf",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _reset_library(self, engine, seat: str, specs: tuple[tuple[str, str], ...], *, hide_from_owner: bool = False):
        for oid in list(engine.state.players[seat].zones["library"]):
            engine.state.cards.pop(oid, None)
        engine.state.players[seat].zones["library"].clear()
        cards = [self.add(engine, name, seat=seat, zone="library", ref=ref) for name, ref in specs]
        if hide_from_owner:
            for card in cards:
                card.known_to.clear()
                card.revealed_to.clear()
        return cards

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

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

    def _pass_priority_until_non_priority(self, game, *, max_steps: int = 20):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision")
            if not decision:
                return None, None
            if decision.get("kind") != "priority":
                return principal, decision
            if not game.state.stack:
                return principal, decision
            result = game.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Stack did not settle within max_steps")

    def test_e2e_catalog_action_pick_privacy_rollback_and_replay_search_opp_lib_onto_bf(self) -> None:
        cases = (
            (
                "Acquire",
                "f1c3d749-5cdb-4af2-967f-6413d6cb04fe",
                "artifact",
                (("Sol Ring", "e2e-art-match-85401"), ("Grizzly Bears", "sent-lib-nonmatch-acq"), ("Island", "sent-lib-land-acq")),
                "e2e-art-match-85401",
                "sent-lib-nonmatch-acq",
                "sent-lib-land-acq",
                "sent-hand-b-acq-7a11",
                85401101,
            ),
            (
                "Bribery",
                "6d194882-ca37-49bb-ac9f-a751c53850a8",
                "creature",
                (("Grizzly Bears", "e2e-cre-match-85402"), ("Sol Ring", "sent-lib-nonmatch-brb"), ("Island", "sent-lib-land-brb")),
                "e2e-cre-match-85402",
                "sent-lib-nonmatch-brb",
                "sent-lib-land-brb",
                "sent-hand-b-brb-9c22",
                85401102,
            ),
        )
        for (
            card_name,
            expected_oracle_id,
            card_type,
            lib_specs,
            match_ref,
            nonmatch_sentinel,
            land_sentinel,
            hand_sentinel,
            seed,
        ) in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                try:
                    lib_cards = self._reset_library(game.engine, "B", lib_specs, hide_from_owner=True)
                except KeyError:
                    self.skipTest(f"Fixture card missing for {card_name} in compact fixture database")
                target_card = next(c for c in lib_cards if c.ref == match_ref)
                target_oid = target_card.object_id
                self._add_or_skip(game, "Divination", seat="B", zone="hand", ref=hand_sentinel)
                for idx in range(5):
                    self.add(game.engine, "Island", seat="A", zone="battlefield", ref=f"e2e-isl-{seed}-{idx}")
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-spell-{seed}")
                self.prepare(game)

                self.assertEqual(spell.oracle_id, expected_oracle_id)
                programs = game.engine.semantics.programs_for_oracle(spell.oracle_id)
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                cast_action = self._find_cast_action(game, "A", spell.ref)
                self.assertEqual(cast_action["target_schema"]["player_relation"], "opponent")
                self.assertEqual(cast_action["target_schema"]["legal_refs"], ["B", "C", "D"])

                # Self-target must be rejected with rollback hash preserved.
                before_cast_hash = authoritative_state_hash(game.state)
                self_cast = game.act("pilot:A", {"a": "cast", "card": spell.ref, "targets": ["A"], "auto_pay": True})
                self.assertFalse(self_cast.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_cast_hash)

                # Cast targeting opponent B via the live catalog action.
                cast_res = game.act("pilot:A", {"a": "cast", "card": spell.ref, "targets": ["B"], "auto_pay": True})
                self.assertTrue(cast_res.ok, cast_res.summary)

                principal, decision = self._pass_priority_until_non_priority(game)
                self.assertEqual(principal, "pilot:A")
                self.assertEqual(list(game.pending_principals()), ["pilot:A"])
                self.assertIsNotNone(decision)
                self.assertEqual(decision["kind"], "semantic.choice")
                self.assertEqual(decision["actor"], "A")
                self.assertEqual(decision["ctx"]["operation"], "search_opp_lib_onto_bf")
                self.assertEqual(decision["ctx"]["target_opponent"], "B")
                self.assertEqual(decision["ctx"]["card_type"], card_type)

                choice_actions = decision["legal_actions"]
                self.assertEqual(len(choice_actions), 1)
                self.assertEqual(
                    choice_actions[0]["choice_schema"],
                    {"field": "selected_ref", "legal_values": [match_ref], "optional": True},
                )

                # Privacy: only pilot:A sees the eligible match_ref; non-matching library cards,
                # opponent library order, and B's hand sentinel never leak across seats/spectator.
                pkt_a = json.dumps(packet_without_decision_capability(game.packet("pilot:A", full=True)))
                self.assertIn(match_ref, pkt_a)
                for hidden in (nonmatch_sentinel, land_sentinel, hand_sentinel):
                    self.assertNotIn(hidden, pkt_a)

                pkt_b_obj = packet_without_decision_capability(game.packet("pilot:B", full=True))
                self.assertIsNone(pkt_b_obj.get("decision"))
                pkt_b = json.dumps(pkt_b_obj)
                for hidden in (match_ref, nonmatch_sentinel, land_sentinel):
                    self.assertNotIn(hidden, pkt_b)

                for viewer in ("pilot:C", "pilot:D", "spectator"):
                    pkt_obj = packet_without_decision_capability(game.packet(viewer, full=True))
                    self.assertIsNone(pkt_obj.get("decision"))
                    pkt_txt = json.dumps(pkt_obj)
                    for hidden in (match_ref, nonmatch_sentinel, land_sentinel, hand_sentinel):
                        self.assertNotIn(hidden, pkt_txt)

                events_before_choice = len(game.state.events)
                choice_hash = authoritative_state_hash(game.state)
                for bad_ref in (nonmatch_sentinel, "missing-sentinel-ref"):
                    bad_res = game.act("pilot:A", {"a": "choose", "selected_ref": bad_ref})
                    self.assertFalse(bad_res.ok)
                    self.assertEqual(authoritative_state_hash(game.state), choice_hash)
                    self.assertEqual(game.state.cards[target_oid].zone, "library")

                pick_res = game.act("pilot:A", {"a": "choose", "selected_ref": match_ref})
                self.assertTrue(pick_res.ok, pick_res.summary)

                moved = game.state.cards[target_oid]
                self.assertEqual(moved.zone, "battlefield")
                self.assertEqual(moved.controller, "A")
                self.assertEqual(moved.owner, "B")
                self.assertEqual(len(game.state.players["B"].zones["library"]), 2)
                new_events = game.state.events[events_before_choice:]
                self.assertTrue(any(ev.code == "library.shuffle" for ev in new_events))

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_fail_to_find_and_empty_match_still_shuffles_search_opp_lib_onto_bf(self) -> None:
        cases = (
            ("Acquire", (("Sol Ring", "ftf-art-85403"), ("Grizzly Bears", "ftf-cre-sent-acq"), ("Island", "ftf-land-sent-acq")), "ftf-art-85403", True, 85401201),
            ("Bribery", (("Grizzly Bears", "ftf-cre-85404"), ("Sol Ring", "ftf-art-sent-brb"), ("Island", "ftf-land-sent-brb")), "ftf-cre-85404", True, 85401202),
            ("Acquire", (("Grizzly Bears", "empty-cre-85405"), ("Island", "empty-land-85405")), None, False, 85401203),
            ("Bribery", (("Sol Ring", "empty-art-85406"), ("Island", "empty-land-85406")), None, False, 85401204),
        )
        for card_name, lib_specs, match_ref, expect_pause, seed in cases:
            with self.subTest(card=card_name, expect_pause=expect_pause):
                game = self.session(seed)
                try:
                    lib_cards = self._reset_library(game.engine, "B", lib_specs, hide_from_owner=True)
                except KeyError:
                    self.skipTest(f"Fixture card missing for {card_name} in compact fixture database")
                initial_lib_count = len(lib_cards)
                for idx in range(5):
                    self.add(game.engine, "Island", seat="A", zone="battlefield", ref=f"e2e-ftf-isl-{seed}-{idx}")
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-ftf-spell-{seed}")
                self.prepare(game)

                events_before_cast = len(game.state.events)
                cast_res = game.act("pilot:A", {"a": "cast", "card": spell.ref, "targets": ["B"], "auto_pay": True})
                self.assertTrue(cast_res.ok, cast_res.summary)

                principal, decision = self._pass_priority_until_non_priority(game)
                if expect_pause:
                    self.assertEqual(principal, "pilot:A")
                    self.assertEqual(decision["kind"], "semantic.choice")
                    self.assertEqual(
                        decision["legal_actions"][0]["choice_schema"],
                        {"field": "selected_ref", "legal_values": [match_ref], "optional": True},
                    )
                    decline_res = game.act("pilot:A", {"a": "choose", "selected_ref": None})
                    self.assertTrue(decline_res.ok, decline_res.summary)
                else:
                    self.assertEqual(decision["kind"], "priority")
                    self.assertFalse(game.state.stack)

                # All library cards remain in B's library and B still shuffles.
                self.assertEqual(len(game.state.players["B"].zones["library"]), initial_lib_count)
                if match_ref is not None:
                    kept = next(c for c in game.state.cards.values() if c.ref == match_ref)
                    self.assertEqual(kept.zone, "library")
                new_events = game.state.events[events_before_cast:]
                self.assertTrue(any(ev.code == "library.shuffle" for ev in new_events))

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_library_search_restrictions_search_opp_lib_onto_bf(self) -> None:
        # Mindlock Orb prohibits searching entirely (auto-continues, still shuffles).
        # Aven Mindcensor restricts opponent searches to the top 4 cards of the library.
        cases = (
            ("Acquire", "Mindlock Orb", "prohibited", "Sol Ring", 85401301),
            ("Bribery", "Aven Mindcensor", "top4_miss", "Grizzly Bears", 85401302),
            ("Bribery", "Aven Mindcensor", "top4_hit", "Grizzly Bears", 85401303),
        )
        for card_name, restrictor_name, mode, match_name, seed in cases:
            with self.subTest(card=card_name, mode=mode):
                game = self.session(seed)
                # Library order is bottom -> top.
                if mode == "prohibited":
                    lib_specs = (
                        (match_name, f"restr-match-{seed}"),
                        ("Island", f"restr-land-{seed}"),
                    )
                elif mode == "top4_miss":
                    lib_specs = (
                        (match_name, f"restr-deep-{seed}"),
                        ("Island", f"restr-top1-{seed}"),
                        ("Island", f"restr-top2-{seed}"),
                        ("Island", f"restr-top3-{seed}"),
                        ("Island", f"restr-top4-{seed}"),
                    )
                else:
                    lib_specs = (
                        (match_name, f"restr-deep-{seed}"),
                        (match_name, f"restr-top1-{seed}"),
                        ("Island", f"restr-top2-{seed}"),
                        ("Island", f"restr-top3-{seed}"),
                        ("Island", f"restr-top4-{seed}"),
                    )
                try:
                    lib_cards = self._reset_library(game.engine, "B", lib_specs, hide_from_owner=True)
                except KeyError:
                    self.skipTest(f"Fixture card missing for {card_name} in compact fixture database")
                initial_lib_count = len(lib_cards)
                self._add_or_skip(game, restrictor_name, seat="B", zone="battlefield", ref=f"restr-src-{seed}")
                for idx in range(5):
                    self.add(game.engine, "Island", seat="A", zone="battlefield", ref=f"e2e-restr-isl-{seed}-{idx}")
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-restr-spell-{seed}")
                self.prepare(game)

                events_before_cast = len(game.state.events)
                cast_res = game.act("pilot:A", {"a": "cast", "card": spell.ref, "targets": ["B"], "auto_pay": True})
                self.assertTrue(cast_res.ok, cast_res.summary)

                principal, decision = self._pass_priority_until_non_priority(game)
                if mode == "top4_hit":
                    top_ref = f"restr-top1-{seed}"
                    deep_ref = f"restr-deep-{seed}"
                    self.assertEqual(principal, "pilot:A")
                    self.assertEqual(decision["kind"], "semantic.choice")
                    self.assertEqual(
                        decision["legal_actions"][0]["choice_schema"],
                        {"field": "selected_ref", "legal_values": [top_ref], "optional": True},
                    )
                    self.assertNotIn(deep_ref, json.dumps(packet_without_decision_capability(game.packet("pilot:A", full=True))))
                    h_before = authoritative_state_hash(game.state)
                    bad_deep = game.act("pilot:A", {"a": "choose", "selected_ref": deep_ref})
                    self.assertFalse(bad_deep.ok)
                    self.assertEqual(authoritative_state_hash(game.state), h_before)
                    pick = game.act("pilot:A", {"a": "choose", "selected_ref": top_ref})
                    self.assertTrue(pick.ok, pick.summary)
                    self.assertEqual(len(game.state.players["B"].zones["library"]), initial_lib_count - 1)
                else:
                    self.assertEqual(decision["kind"], "priority")
                    self.assertFalse(game.state.stack)
                    self.assertEqual(len(game.state.players["B"].zones["library"]), initial_lib_count)
                new_events = game.state.events[events_before_cast:]
                self.assertTrue(any(ev.code == "library.shuffle" for ev in new_events))

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_privacy_sentinel_and_happy_path_move_search_opp_lib_onto_bf(self) -> None:
        game = self.session(85401001)
        engine = game.engine
        cre, _sec, _art = self._reset_library(
            engine, "B", (("Grizzly Bears", "cre-bottom"), ("Divination", PRIVATE_SENTINEL_REF), ("Sol Ring", "art-top")),
        )
        self.checkpoint(game)
        ctx = _EngineSearchContext(engine)
        effect = owner.search_opp_lib_onto_bf_effect(card_type="creature")
        prepared = owner.prepare_search_opp_lib_onto_bf(effect, ctx)

        self.assertNotIn(PRIVATE_SENTINEL_REF, repr(prepared.public_context))
        self.assertNotIn("cre-bottom", repr(prepared.public_context))
        self.assertEqual(prepared.legal_refs, ("cre-bottom",))
        self.assertEqual(prepared.private_context["eligible_refs"], ("cre-bottom",))

        result = owner.resolve_search_opp_lib_onto_bf(effect, ctx, {"selected_ref": "cre-bottom"})
        self.assertTrue(result.searched and result.found and result.shuffled)
        self.assertEqual(result.chosen_ref, "cre-bottom")
        self.assertEqual(result.entered_under_controller, "A")
        self.assertFalse(result.redirected_by_replacement)
        self.assertEqual(cre.zone, "battlefield")
        self.assertEqual(cre.controller, "A")
        self.assertEqual(ctx.shuffles, ["B"])
        self.checkpoint(game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), authoritative_state_hash(game.state))

    def test_fail_to_find_and_window_limit_search_opp_lib_onto_bf(self) -> None:
        game = self.session(85401002)
        engine = game.engine
        self._reset_library(
            engine,
            "B",
            (
                ("Sol Ring", "art-deep"),
                ("Island", "land-mid-1"),
                ("Plains", "land-mid-2"),
                ("Grizzly Bears", "cre-top-1"),
                ("Sol Ring", "art-top-2"),
            ),
        )
        self.checkpoint(game)
        ctx = _EngineSearchContext(engine, search_window_limit=4)
        effect = owner.search_opp_lib_onto_bf_effect(card_type="artifact")
        prepared = owner.prepare_search_opp_lib_onto_bf(effect, ctx)
        self.assertEqual(prepared.search_window_limit, 4)
        self.assertEqual(prepared.legal_refs, ("art-top-2",))

        with self.assertRaises(ValueError):
            owner.validate_search_opp_lib_choice(prepared, {"selected_ref": "art-deep"})

        fail_result = owner.resolve_search_opp_lib_onto_bf(effect, ctx, {"selected_ref": None})
        self.assertTrue(fail_result.searched and fail_result.shuffled)
        self.assertFalse(fail_result.found)
        self.assertIsNone(fail_result.chosen_ref)
        self.assertEqual(ctx.shuffles, ["B"])

    def test_illegal_target_and_prohibited_search_search_opp_lib_onto_bf(self) -> None:
        game = self.session(85401003)
        engine = game.engine
        self._reset_library(engine, "B", (("Grizzly Bears", "cre-1"),))
        self.checkpoint(game)
        effect = owner.search_opp_lib_onto_bf_effect(card_type="creature")
        before_hash = authoritative_state_hash(game.state)

        illegal_ctx = _EngineSearchContext(engine, controller="A", target_opponent="A")
        illegal_result = owner.resolve_search_opp_lib_onto_bf(effect, illegal_ctx, None)
        self.assertTrue(illegal_result.target_illegal_on_resolution)
        self.assertFalse(illegal_result.searched)
        self.assertFalse(illegal_result.shuffled)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        prohibited_ctx = _EngineSearchContext(engine, search_prohibited=True)
        prohibited_prepared = owner.prepare_search_opp_lib_onto_bf(effect, prohibited_ctx)
        self.assertTrue(prohibited_prepared.search_prohibited)
        self.assertEqual(prohibited_prepared.legal_refs, ())
        with self.assertRaises(ValueError):
            owner.validate_search_opp_lib_choice(prohibited_prepared, {"selected_ref": "cre-1"})
        prohibited_result = owner.resolve_search_opp_lib_onto_bf(effect, prohibited_ctx, None)
        self.assertFalse(prohibited_result.searched)
        self.assertTrue(prohibited_result.search_prohibited and prohibited_result.shuffled)
        self.assertEqual(prohibited_ctx.shuffles, ["B"])


if __name__ == "__main__":
    unittest.main()
