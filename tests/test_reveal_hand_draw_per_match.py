"""Focused tests for neutral reveal-opponent-hand and draw-per-union-match spells."""

from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.reveal_hand_draw_per_match_templates import (
    reveal_hand_draw_per_match_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import reveal_hand_draw_per_match as owner
from quorune.rules.capabilities import load_default_capability_registry

MOUNTAIN_RED_ORACLE_ID = "4135131d-4653-4767-ad1d-68c9bf393c3a"
FOREST_GREEN_ORACLE_ID = "9225016d-adfd-43c6-99cd-d41a7e0d35d6"

MOUNTAIN_RED_LINE = (
    "Target opponent reveals their hand. "
    "You draw a card for each Mountain and each red card in it."
)
FOREST_GREEN_LINE = (
    "Target opponent reveals their hand. "
    "You draw a card for each Forest and each green card in it."
)


class _StubCard:
    def __init__(
        self,
        object_id: str,
        ref: str,
        owner_seat: str,
        printed_name: str,
        *,
        type_line: str,
        colors: tuple[str, ...] = (),
        subtypes: tuple[str, ...] = (),
        zone: str = "hand",
        oracle_id: str | None = None,
        face_down: bool = False,
        is_card_object: bool = True,
    ) -> None:
        self.object_id = object_id
        self.logical_object_id = f"logical:{object_id}"
        self.ref = ref
        self.owner = owner_seat
        self.printed_name = printed_name
        self.type_line = type_line
        self.colors = list(colors)
        self.subtypes = list(subtypes)
        self.zone = zone
        self.oracle_id = oracle_id or f"oracle:{ref}"
        self.face_down = face_down
        self.is_card_object = is_card_object
        self.known_to = [owner_seat]
        self.revealed_to: list[str] = []


class _StubHost:
    def __init__(self, seats: tuple[str, ...], hands: dict[str, list[_StubCard]]) -> None:
        self.seats = list(seats)
        self.active_seats = list(seats)
        cards: dict[str, _StubCard] = {}
        players: dict[str, SimpleNamespace] = {}
        for seat in seats:
            seat_cards = hands.get(seat, [])
            for card in seat_cards:
                cards[card.object_id] = card
            players[seat] = SimpleNamespace(
                zones={"hand": [card.object_id for card in seat_cards], "library": []}
            )
        self.state = SimpleNamespace(cards=cards, players=players, stack=[])
        self.logs: list[dict[str, object]] = []
        self.begin_draw_calls: list[tuple[str, int, str, bool]] = []
        self.raw_draw_calls: list[tuple[str, int, str, bool]] = []

    def _require_seat(self, seat: str, *, in_game: bool = False) -> None:
        if seat not in (self.active_seats if in_game else self.seats):
            raise GameRuleError(f"Invalid seat: {seat}")

    def _effective_card_data(self, card: _StubCard) -> dict[str, object]:
        return {
            "type_line": card.type_line,
            "colors": list(card.colors),
            "subtypes": list(card.subtypes),
        }

    def _type_parts(self, type_line: str) -> tuple[list[str], list[str]]:
        if "\u2014" in type_line:
            left, right = type_line.split("\u2014", 1)
            return left.split(), right.split()
        if "-" in type_line:
            left, right = type_line.split("-", 1)
            return left.split(), right.split()
        return type_line.split(), []

    def _log(
        self,
        actor: str,
        event_type: str,
        summary: str,
        payload: dict[str, object],
        *,
        visibility: list[str] | None = None,
        importance: int = 0,
        changed_objects: tuple[str, ...] | list[str] = (),
        changed_players: list[str] | tuple[str, ...] = (),
    ) -> None:
        self.logs.append(
            {
                "actor": actor,
                "event_type": event_type,
                "summary": summary,
                "payload": deepcopy(payload),
                "visibility": visibility,
                "importance": importance,
                "changed_objects": list(changed_objects),
                "changed_players": list(changed_players),
            }
        )

    def _begin_draw_sequence(
        self,
        seat: str,
        count: int,
        *,
        reason: str,
        private: bool = False,
    ) -> None:
        self.begin_draw_calls.append((seat, count, reason, private))

    def draw(
        self,
        seat: str,
        count: int = 1,
        *,
        reason: str = "draw",
        private: bool = False,
    ) -> list[str]:
        self.raw_draw_calls.append((seat, count, reason, private))
        return []

    def snapshot_digest(self) -> dict[str, object]:
        return {
            "cards": {
                oid: {
                    "zone": c.zone,
                    "known_to": list(c.known_to),
                    "revealed_to": list(c.revealed_to),
                }
                for oid, c in sorted(self.state.cards.items())
            },
            "begin_draw_calls": list(self.begin_draw_calls),
            "raw_draw_calls": list(self.raw_draw_calls),
            "logs": deepcopy(self.logs),
        }


class RevealHandDrawPerMatchUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_template_generalizes_and_reuses_existing_caps_reveal_hand_draw_per_match(self) -> None:
        pairs = (
            ("Mountain", "red", "Mountain", "R", MOUNTAIN_RED_LINE),
            ("Forest", "green", "Forest", "G", FOREST_GREEN_LINE),
            ("Plains", "white", "Plains", "W", "Target opponent reveals their hand. You draw a card for each Plains and each white card in it."),
            ("Island", "blue", "Island", "U", "Target opponent reveals their hand. You draw a card for each Island and each blue card in it."),
            ("Swamp", "black", "Swamp", "B", "Target opponent reveals their hand. You draw a card for each Swamp and each black card in it."),
        )
        for subtype_word, color_word, canonical_subtype, color_letter, text in pairs:
            with self.subTest(subtype=subtype_word, color=color_word):
                compiled = reveal_hand_draw_per_match_template(text, source_is_permanent=False)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertEqual(target_schema, owner.reveal_hand_draw_per_match_target_schema())
                self.assertIn(owner.MECHANIC, mechanics)
                self.assertEqual(
                    effects,
                    (
                        owner.reveal_hand_draw_per_match_effect(
                            land_subtype=canonical_subtype,
                            color=color_letter,
                        ),
                    ),
                )
                caps = owner.reveal_hand_draw_per_match_node_capabilities(effects, target_schema)
                self.assertEqual(caps, owner.DEPENDENCIES)
                for cap in caps:
                    self.assertIsNotNone(self.registry.capability(cap))

    def test_negative_wordings_and_permanent_source_fail_closed_reveal_hand_draw_per_match(self) -> None:
        self.assertIsNone(reveal_hand_draw_per_match_template(MOUNTAIN_RED_LINE, source_is_permanent=True))
        bad_clauses = (
            "",
            "Target player reveals their hand. You draw a card for each Mountain and each red card in it.",
            "Each opponent reveals their hand. You draw a card for each Mountain and each red card in it.",
            "Target opponent looks at their hand. You draw a card for each Mountain and each red card in it.",
            "Target opponent reveals their hand. You draw a card for each Mountain or red card in it.",
            "Target opponent reveals their hand. You draw a card for each Mountain or each red card in it.",
            "Target opponent reveals their hand. You draw two cards for each Mountain and each red card in it.",
            "Target opponent reveals their hand. You draw a card for each Mountain and each purple card in it.",
            "Target opponent reveals their hand. You draw a card for each Desert and each red card in it.",
            MOUNTAIN_RED_LINE + " You gain 1 life.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(reveal_hand_draw_per_match_template(bad, source_is_permanent=False))

    def test_pinned_oracle_texts_compile_reveal_hand_draw_per_match(self) -> None:
        db_path = Path(os.environ["MTG_CARD_DB"]) if os.environ.get("MTG_CARD_DB") else resolve_pinned_card_db()
        db = CardDatabase(db_path)
        self.addCleanup(db.close)
        expected = (
            ("Baleful Stare", MOUNTAIN_RED_ORACLE_ID, "Mountain", "R"),
            ("Withering Gaze", FOREST_GREEN_ORACLE_ID, "Forest", "G"),
        )
        for card_name, oracle_id, land_subtype, color in expected:
            with self.subTest(card=card_name, oracle_id=oracle_id):
                try:
                    record = db.by_oracle_id(oracle_id)
                except KeyError:
                    self.skipTest(f"{card_name} ({oracle_id}) not present in {db_path.name}")
                compiled = reveal_hand_draw_per_match_template(
                    str(record.oracle_text or ""), source_is_permanent=False
                )
                self.assertIsNotNone(compiled)
                assert compiled is not None
                self.assertEqual(compiled[0], owner.TEMPLATE)
                self.assertEqual(
                    compiled[1],
                    (
                        owner.reveal_hand_draw_per_match_effect(
                            land_subtype=land_subtype,
                            color=color,
                        ),
                    ),
                )

    def test_union_count_no_double_count_on_dual_reveal_hand_draw_per_match(self) -> None:
        host = _StubHost(
            ("A", "B"),
            {
                "A": [],
                "B": [
                    _StubCard("b1", "obj:b1", "B", "Mountain Only", type_line="Basic Land \u2014 Mountain"),
                    _StubCard("b2", "obj:b2", "B", "Red Spell", type_line="Instant", colors=("R",)),
                    _StubCard("b3", "obj:b3", "B", "Red Mountain Dual", type_line="Land \u2014 Mountain Forest", colors=("R", "G")),
                    _StubCard("b4", "obj:b4", "B", "Nonmatching", type_line="Basic Land \u2014 Plains"),
                ],
            },
        )
        effect = owner.reveal_hand_draw_per_match_effect(land_subtype="Mountain", color="R")
        result = owner.resolve_reveal_hand_draw_per_match(
            host,
            effect,
            actor="A",
            target_player="B",
        )
        self.assertFalse(result.fizzled)
        self.assertEqual(result.draw_count, 3)
        self.assertEqual(result.matched_refs, ("obj:b1", "obj:b2", "obj:b3"))
        self.assertEqual(result.revealed_refs, ("obj:b1", "obj:b2", "obj:b3", "obj:b4"))
        self.assertEqual(host.begin_draw_calls, [("A", 3, owner.OPERATION, True)])
        self.assertEqual(host.raw_draw_calls, [])

    def test_zero_matches_draws_zero_reveal_hand_draw_per_match(self) -> None:
        host = _StubHost(
            ("A", "B"),
            {
                "A": [],
                "B": [
                    _StubCard("b1", "obj:b1", "B", "Island", type_line="Basic Land \u2014 Island"),
                    _StubCard("b2", "obj:b2", "B", "Blue Spell", type_line="Sorcery", colors=("U",)),
                ],
            },
        )
        effect = owner.reveal_hand_draw_per_match_effect(land_subtype="Forest", color="G")
        result = owner.resolve_reveal_hand_draw_per_match(
            host,
            effect,
            actor="A",
            target_player="B",
        )
        self.assertFalse(result.fizzled)
        self.assertEqual(result.draw_count, 0)
        self.assertEqual(result.matched_refs, ())
        self.assertEqual(host.begin_draw_calls, [])
        self.assertEqual(host.raw_draw_calls, [])
        self.assertEqual(host.state.cards["b1"].known_to, ["A", "B"])

    def test_draw_replacement_pipeline_used_reveal_hand_draw_per_match(self) -> None:
        host = _StubHost(
            ("A", "B"),
            {
                "A": [],
                "B": [
                    _StubCard("b1", "obj:b1", "B", "Forest", type_line="Basic Land \u2014 Forest"),
                    _StubCard("b2", "obj:b2", "B", "Green Creature", type_line="Creature \u2014 Elf", colors=("G",)),
                ],
            },
        )
        effect = owner.reveal_hand_draw_per_match_effect(land_subtype="Forest", color="G")
        result = owner.resolve_reveal_hand_draw_per_match(
            host,
            effect,
            actor="A",
            target_player="B",
        )
        self.assertEqual(result.draw_count, 2)
        self.assertEqual(len(host.begin_draw_calls), 1)
        self.assertEqual(host.begin_draw_calls[0], ("A", 2, owner.OPERATION, True))
        self.assertEqual(host.raw_draw_calls, [])

    def test_multiplayer_untargeted_opponent_hand_stays_private_reveal_hand_draw_per_match(self) -> None:
        host = _StubHost(
            ("A", "B", "C"),
            {
                "A": [],
                "B": [_StubCard("b1", "obj:b1", "B", "Mountain", type_line="Basic Land \u2014 Mountain")],
                "C": [_StubCard("c1", "obj:c1", "C", "Secret Red", type_line="Instant", colors=("R",))],
            },
        )
        effect = owner.reveal_hand_draw_per_match_effect(land_subtype="Mountain", color="R")
        result = owner.resolve_reveal_hand_draw_per_match(
            host,
            effect,
            actor="A",
            target_player="B",
        )
        self.assertEqual(result.draw_count, 1)
        self.assertEqual(host.state.cards["b1"].known_to, ["A", "B", "C"])
        # Untargeted opponent C's hand must remain strictly private.
        self.assertEqual(host.state.cards["c1"].known_to, ["C"])
        self.assertEqual(host.state.cards["c1"].revealed_to, [])
        self.assertEqual(len(host.logs), 1)
        self.assertEqual(host.logs[0]["event_type"], "hand.reveal")
        self.assertIsNone(host.logs[0]["visibility"])
        self.assertEqual(host.logs[0]["payload"]["player"], "B")

    def test_rollback_on_invalid_actor_or_self_target_reveal_hand_draw_per_match(self) -> None:
        host = _StubHost(
            ("A", "B"),
            {
                "A": [_StubCard("a1", "obj:a1", "A", "Self Card", type_line="Basic Land \u2014 Mountain")],
                "B": [_StubCard("b1", "obj:b1", "B", "Opp Card", type_line="Basic Land \u2014 Mountain")],
            },
        )
        before = authoritative_state_hash(host.snapshot_digest())
        effect = owner.reveal_hand_draw_per_match_effect(land_subtype="Mountain", color="R")
        with self.assertRaises(GameRuleError):
            owner.resolve_reveal_hand_draw_per_match(host, effect, actor="Z", target_player="B")
        with self.assertRaises(GameRuleError):
            owner.resolve_reveal_hand_draw_per_match(host, effect, actor="A", target_player="A")
        self.assertEqual(authoritative_state_hash(host.snapshot_digest()), before)

    def test_replay_load_round_trip_reveal_hand_draw_per_match(self) -> None:
        host = _StubHost(
            ("A", "B", "C"),
            {
                "A": [],
                "B": [
                    _StubCard("b1", "obj:b1", "B", "Dual", type_line="Land \u2014 Forest Mountain", colors=("G", "R")),
                ],
                "C": [_StubCard("c1", "obj:c1", "C", "Private", type_line="Basic Land \u2014 Forest")],
            },
        )
        effect = owner.reveal_hand_draw_per_match_effect(land_subtype="Forest", color="G")
        owner.resolve_reveal_hand_draw_per_match(host, effect, actor="A", target_player="B")
        digest_a = authoritative_state_hash(host.snapshot_digest())

        # Verify deterministic replay (load=True equivalent snapshot restoration) produces identical hash.
        replay_host = _StubHost(
            ("A", "B", "C"),
            {
                "A": [],
                "B": [
                    _StubCard("b1", "obj:b1", "B", "Dual", type_line="Land \u2014 Forest Mountain", colors=("G", "R")),
                ],
                "C": [_StubCard("c1", "obj:c1", "C", "Private", type_line="Basic Land \u2014 Forest")],
            },
        )
        owner.resolve_reveal_hand_draw_per_match(replay_host, effect, actor="A", target_player="B")
        digest_b = authoritative_state_hash(replay_host.snapshot_digest())
        self.assertEqual(digest_a, digest_b)


class RevealHandDrawPerMatchCatalogActionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = Path(os.environ["MTG_CARD_DB"]) if os.environ.get("MTG_CARD_DB") else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Reveal hand draw per match",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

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

    def _pass_priority_until_settled(self, game, *, max_steps: int = 20) -> None:
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return
            principal = principals[0]
            decision = (game.packet(principal, full=True) or {}).get("decision")
            if not decision:
                return
            self.assertEqual(decision.get("kind"), "priority", f"Unexpected decision: {decision.get('kind')!r}")
            if not game.state.stack:
                return
            result = game.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Stack did not settle within max_steps")

    def test_e2e_catalog_action_reveal_draw_privacy_and_rollback_reveal_hand_draw_per_match(self) -> None:
        import json
        from common import packet_without_decision_capability

        cases = (
            (
                "Baleful Stare",
                ("Mountain", "Lightning Bolt"),
                "Plains",
                8060111,
                "sentinel-c-hand-baleful-8c1a",
                "sentinel-a-draw-baleful-8c1b",
                2,
            ),
            (
                "Withering Gaze",
                ("Forest", "Giant Growth"),
                "Plains",
                8060112,
                "sentinel-c-hand-wither-8c2a",
                "sentinel-a-draw-wither-8c2b",
                2,
            ),
        )
        for card_name, matching_names, nonmatch_name, seed, c_sentinel_ref, draw_sentinel_ref, expected_draws in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(("Island", "Plains", "Plains")):
                    self.add(game.engine, land, seat="A", ref=f"e2e-rh-land-{seed}-{idx}")
                b_matches = [
                    self.add(game.engine, name, seat="B", zone="hand", ref=f"e2e-rh-match-{seed}-{idx}")
                    for idx, name in enumerate(matching_names)
                ]
                b_nonmatch = self.add(game.engine, nonmatch_name, seat="B", zone="hand", ref=f"e2e-rh-non-{seed}")
                c_secret = self.add(game.engine, matching_names[0], seat="C", zone="hand", ref=c_sentinel_ref)
                # Ensure unique sentinel card sits on top of A's library for the drawn card privacy check.
                self.add(game.engine, "Island", seat="A", zone="library", ref=f"e2e-rh-lib-below-{seed}")
                self.add(game.engine, "Island", seat="A", zone="library", ref=draw_sentinel_ref)
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-rh-spell-{seed}")
                self.prepare(game)

                programs = game.engine.semantics.programs_for_oracle(spell.oracle_id)
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                # Negative rollback: invalid target (self seat A) fails closed with hash preserved.
                before_hash = authoritative_state_hash(game.state)
                cast_action = self._find_cast_action(game, "A", spell.ref)
                bad_cast = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "targets": ["A"], "auto_pay": True},
                )
                self.assertFalse(bad_cast.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

                hand_before_a = len(game.state.players["A"].zones["hand"]) - 1  # excluding cast spell
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "targets": ["B"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                # Negative rollback: wrong seat attempting to pass priority fails closed.
                before_pass_hash = authoritative_state_hash(game.state)
                bad_pass = game.act("pilot:C", {"a": "pass"})
                self.assertFalse(bad_pass.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_pass_hash)

                self._pass_priority_until_settled(game)

                self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before_a + expected_draws)
                self.assertEqual(game.state.cards[spell.object_id].zone, "graveyard")
                # Target opponent B's hand was publicly revealed.
                for card in (*b_matches, b_nonmatch):
                    self.assertIn("A", game.state.cards[card.object_id].known_to)
                    self.assertIn("C", game.state.cards[card.object_id].known_to)
                # Untargeted opponent C's hand sentinel remains strictly private.
                c_card = game.state.cards[c_secret.object_id]
                self.assertEqual(c_card.known_to, ["C"])
                self.assertEqual(c_card.revealed_to, ["C"])
                for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
                    self.assertNotIn(c_sentinel_ref, pkt_text)
                for non_actor in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_actor, full=True)))
                    self.assertNotIn(draw_sentinel_ref, pkt_text)
                # Actor A sees its privately drawn sentinel card.
                a_pkt_text = json.dumps(packet_without_decision_capability(game.packet("pilot:A", full=True)))
                self.assertIn(draw_sentinel_ref, a_pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_dual_match_no_double_count_reveal_hand_draw_per_match(self) -> None:
        game = self.session(8060113)
        for idx, land in enumerate(("Island", "Plains", "Plains")):
            self.add(game.engine, land, seat="A", ref=f"e2e-rh-dual-land-{idx}")
        # Clear B's opening hand to isolate the single dual Forest+green card.
        for oid in tuple(game.state.players["B"].zones["hand"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)
        self._add_or_skip(game, "Dryad Arbor", seat="B", zone="hand", ref="e2e-rh-dryad-arbor")
        self.add(game.engine, "Plains", seat="B", zone="hand", ref="e2e-rh-dual-plains")
        spell = self._add_or_skip(game, "Withering Gaze", seat="A", zone="hand", ref="e2e-rh-dual-wither")
        self.prepare(game)

        hand_before_a = len(game.state.players["A"].zones["hand"]) - 1
        cast_action = self._find_cast_action(game, "A", spell.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "targets": ["B"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self._pass_priority_until_settled(game)

        # Dryad Arbor is BOTH a Forest AND a green card -> union count must be 1, not 2.
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before_a + 1)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
