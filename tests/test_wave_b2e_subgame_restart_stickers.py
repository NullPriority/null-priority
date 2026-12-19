from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.game_frame import GameFrame, Position
from quorune.rules import name_stickers as stickers
from quorune.rules.name_sticker_sheets import NAME_STICKER_SHEETS
from tests.test_subgame_transfer import _end, _finish, _parent, _start
from tests.test_repair274_frame import resolving


class WaveB2eSubgameRestartTests(unittest.TestCase):
    def test_short_subgame_preserves_attempted_empty_draw_across_mulligan(self):
        parent = _parent()
        player = parent.state.players["A"]
        for uid in ("A0", "A1", "A2", "A3", "A4"):
            player.zones["library"].remove(uid)
            player.zones["exile"].append(uid)
            parent.state.cards[uid].zone = "exile"
        frame = _start(parent)  # subgame (_restart_instruction is None)
        with patch("quorune.engine.CommanderEngine") as factory, patch(
                "quorune.turn_step_owner.TurnStepOwner.start_first_turn"):
            factory.side_effect = lambda db, state, sem: SimpleNamespace(
                state=state, _deal_opening_hands=lambda: None,
            )
            engine = frame.deal(None)
            engine.turn_steps.start_first_turn()
            # CR 730.3: A entered subgame with 5 cards (< 7 opening hand).
            self.assertTrue(engine.state.players["A"].attempted_empty_draw)
            self.assertFalse(engine.state.players["B"].attempted_empty_draw)

    def test_restart_tail_cannot_end_game_before_first_turn(self):
        parent = _parent()
        frame = _start(parent, restart=True)
        host = SimpleNamespace(state=frame.opening.state.transaction_snapshot())

        def bad_tail(engine, item, reserved):
            engine.state.game_over = True
            engine.state.winner = "A"

        with self.assertRaisesRegex(ValueError, "Restart triggers must wait for first priority"):
            frame._finish_restart(host, bad_tail)

    def test_bring_in_leave_collector_cannot_mutate_parent_revision(self):
        parent = _parent()
        frame = _start(parent)
        child = frame.opening
        card = parent.state.cards["A9"]

        def bump_revision(saved, source):
            saved.revision += 1

        with self.assertRaisesRegex(ValueError, "Parent leave triggers must stay deferred"):
            frame.bring_in(child, card, revision=0, leave=bump_revision)

    def test_commander_exemption_keeps_commander_designation_in_exile(self):
        parent = _parent()
        leader = parent.state.cards["A-leader"]
        zones = parent.state.players["A"].zones
        zones["command"].remove(leader.object_id)
        zones["exile"].append(leader.object_id)
        leader.zone = "exile"
        frame = _start(parent, restart=True, reserved=(leader.object_id,))
        child = frame.opening.state
        # CR 728.5a: exempted commander starts in exile, not command zone,
        # yet remains that deck's commander for the new game.
        self.assertEqual("exile", child.cards[leader.object_id].zone)
        self.assertIn(leader.object_id, child.players["A"].zones["exile"])
        self.assertNotIn(leader.object_id, child.players["A"].zones["command"])
        self.assertIn(leader.oracle_id, child.commander_oracle_ids["A"])

    def test_nested_subgame_restart_keeps_parent_suspension_and_returns_once(self):
        parent = _parent()
        outer = _start(parent)
        restarted = outer.restart(resolving(outer), stack_id="saved", revision=0, seed=91)
        self.assertIs(outer.current(), restarted)
        with self.assertRaises(ValueError):
            outer.resume(outer.opening, revision=0, finish=_finish, release=lambda _: None)
        resumed = _end(restarted)
        self.assertEqual("parent", resumed.state.game_id)


class WaveB2eStickerTests(unittest.TestCase):
    sheet = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"

    def test_reject_game_insert_normalizes_type_line_case_and_whitespace(self):
        for type_line in ("Stickers", "stickers", "  Stickers  ", "\tSTICKERS\n"):
            with self.subTest(type_line=type_line):
                with self.assertRaisesRegex(GameRuleError, "Sticker sheets register separately"):
                    stickers.reject_game_insert(SimpleNamespace(type_line=type_line, oracle_id="other"))
        # Ordinary card with unrelated oracle_id passes.
        self.assertIsNone(
            stickers.reject_game_insert(SimpleNamespace(type_line="Creature — Bear", oracle_id="other")),
        )

    def test_slot_inventory_rejects_sequence_behind_card_zone_timestamp(self):
        marker = stickers.Marker(self.sheet, stickers.MarkerKind.ART, 0)
        player = SimpleNamespace(
            stats={stickers.ACCESS: stickers.limited_registration(opened=[self.sheet], chosen=[self.sheet])},
        )
        card = SimpleNamespace(
            owner="A",
            zone="battlefield",
            zone_timestamp=5,
            annotations={stickers.PLACEMENTS: [stickers.MarkerPlacement(marker, 3).to_dict()]},
        )
        state = SimpleNamespace(players={"A": player}, cards={"c1": card}, timestamp_sequence=4)
        with self.assertRaisesRegex(GameRuleError, "timestamp sequence"):
            stickers.unused_slots(state, "A")
        # Sequence at or above card.zone_timestamp succeeds.
        state.timestamp_sequence = 5
        self.assertNotIn(marker, stickers.unused_slots(state, "A"))
        # Boolean sequence is rejected.
        state.timestamp_sequence = True
        with self.assertRaisesRegex(GameRuleError, "timestamp sequence"):
            stickers.unused_slots(state, "A")

    def test_name_sticker_word_rules_letters_and_unique_vowels(self):
        # CR 123.6a-b: blank lines ignored, hyphenated words stay one word, nameless becomes sticker text.
        self.assertEqual(["Wolf", "in", "Clothing"], stickers.name_words("Wolf in ________ Clothing"))
        self.assertEqual("Dark", stickers.name_with_sticker("", "Dark", 2))
        self.assertEqual("Dark Well-Known Bear", stickers.name_with_sticker("Well-Known Bear", "Dark", 0))
        self.assertEqual("Well-Known Dark Bear", stickers.name_with_sticker("Well-Known Bear", "Dark", 1))
        self.assertEqual("Well-Known Bear Dark", stickers.name_with_sticker("Well-Known Bear", "Dark", 9))
        with self.assertRaises(ValueError):
            stickers.name_with_sticker("Bear", "Dark", True)  # type: ignore[arg-type]

        # CR 123.6d-e: case-insensitive letter count and unique vowels including Y.
        slot = stickers.NameSticker(self.sheet, 0)
        text = NAME_STICKER_SHEETS[self.sheet][1][0]
        expected_vowels = sum(v in text.upper() for v in "AEIOUY")
        self.assertEqual(expected_vowels, slot.red_mana)
        first_alpha = next(ch for ch in text if ch.isalpha())
        expected_count = sum(ch.upper() == first_alpha.upper() for ch in text)
        self.assertEqual(expected_count, slot.letter_count(first_alpha.lower() + first_alpha.upper()))
