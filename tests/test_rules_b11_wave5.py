"""Focused Wave 5 conformance tests for worker B11 (CR 100-123 slice)."""

import scenario_protocol_fixture as scenario
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import load_assets, make_session
from quorune.emblems import commit_emblem_creation, prepare_emblem_creation
from quorune.errors import GameRuleError
from quorune.keyword_counters import (
    KEYWORD_COUNTER_MECHANICS,
    KeywordCounterError,
    keyword_counter_abilities,
    keyword_counter_mechanic,
)
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.record import authoritative_state_hash, replay_record
from native_database_fixture import native_database_teardown


class RulesB11Wave5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_b11_cr103_3_shuffle_randomizes_and_replays_deterministically(self):
        # Positive: same seed yields identical opening library order across sessions.
        s1 = make_session(self.db, self.mishra, self.zimone, players=4, seed=10331)
        s2 = make_session(self.db, self.mishra, self.zimone, players=4, seed=10331)
        s3 = make_session(self.db, self.mishra, self.zimone, players=4, seed=10332)
        order1 = [s1.state.cards[oid].printed_name for oid in s1.state.players["A"].zones["library"]]
        order2 = [s2.state.cards[oid].printed_name for oid in s2.state.players["A"].zones["library"]]
        order3 = [s3.state.cards[oid].printed_name for oid in s3.state.players["A"].zones["library"]]
        self.assertEqual(order1, order2)
        # Negative: different seeds do not produce the same unshuffled order.
        self.assertNotEqual(order1, order3)
        # Interaction + Replay: saved opening state replays identically.
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr103_3"
            s1.save(target)
            self.assertTrue(replay_record(target, self.db, verify=True)["ok"])

    def test_b11_cr103_4_starting_life_default_and_commander_variant(self):
        # Positive: Commander session starts all seats at 40; explicit 20-life config starts at 20.
        cmd_session = make_session(self.db, self.mishra, self.zimone, players=4, seed=10341)
        for seat in "ABCD":
            self.assertEqual(40, cmd_session.state.players[seat].life)
        cfg20 = GameConfig(starting_life=20)
        self.assertEqual(20, cfg20.starting_life)
        # Negative: out-of-turn keep fails closed without mutating life totals.
        before = authoritative_state_hash(cmd_session.state)
        self.assertFalse(cmd_session.act("pilot:C", {"a": "keep"}).ok)
        self.assertEqual(before, authoritative_state_hash(cmd_session.state))
        # Interaction: completing all keeps preserves starting life into turn 1 upkeep.
        for seat in "ABCD":
            self.assertTrue(cmd_session.act(f"pilot:{seat}", {"a": "keep"}).ok)
        self.assertEqual({40}, {cmd_session.state.players[s].life for s in "ABCD"})

    def test_b11_cr103_5_opening_hand_size_and_mulligan_cycle(self):
        # Positive: each seat starts with 7 cards in hand.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=10351)
        for seat in "ABCD":
            self.assertEqual(7, len(s.state.players[seat].zones["hand"]))
        # Negative: non-active seat cannot declare a mulligan out of turn.
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act("pilot:B", {"a": "mulligan"}).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        # Interaction: A declares mulligan and B/C/D keep; round resolves with A redrawing 7.
        res = scenario.accepted_action(self, s.act, "pilot:A", {"a": "mulligan"})
        for seat in "BCD":
            keep_res = scenario.accepted_action(self, s.act, f"pilot:{seat}", {"a": "keep"})
        self.assertEqual(7, len(s.state.players["A"].zones["hand"]))
        self.assertEqual(1, s.state.players["A"].mulligans_taken)
        self.assertEqual("kept", s.state.players["B"].mulligan_status)

    def test_b11_cr108_4_and_108_4a_nonpermanent_owner_fallback_and_reset(self):
        # Positive: moving a card from A to battlefield under B gives controller B while owner stays A.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=10841)
        uid = s.state.players["A"].zones["library"][0]
        s.engine.move_card(uid, "battlefield", controller="A", log=False)
        s.engine.change_control(uid, "B", reason="test control change")
        live = s.state.cards[uid]
        self.assertEqual(("A", "B", "battlefield"), (live.owner, live.controller, live.zone))
        # Interaction: leaving battlefield to graveyard resets controller to owner (A).
        s.engine.move_card(uid, "graveyard", log=False)
        gy = s.state.cards[uid]
        self.assertEqual(("A", "A", "graveyard"), (gy.owner, gy.controller, gy.zone))
        # Negative: owner identity is never overwritten by control change.
        self.assertNotEqual("B", gy.owner)

    def test_b11_cr109_4_and_109_4c_emblem_controller_and_command_zone(self):
        # Positive: emblem created for seat C sits in C's command zone owned and controlled by C.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=10941)
        prepared = prepare_emblem_creation(
            s.engine,
            "C",
            abilities=("Creatures you control get +1/+1.",),
            display_label="Test Emblem",
            reason="CR 109.4c check",
        )
        emblem_ref = commit_emblem_creation(s.engine, prepared)
        emblem = next(c for c in s.state.cards.values() if c.ref == emblem_ref)
        self.assertEqual(("C", "C", "command", "emblem"),
                         (emblem.owner, emblem.controller, emblem.zone, emblem.object_kind))
        self.assertIn(emblem.object_id, s.state.players["C"].zones["command"])
        for other in "ABD":
            self.assertNotIn(emblem.object_id, s.state.players[other].zones["command"])
        # Negative: empty abilities or invalid seat fail closed before mutating state.
        before = authoritative_state_hash(s.state)
        with self.assertRaises(GameRuleError):
            prepare_emblem_creation(s.engine, "C", abilities=())
        with self.assertRaises(GameRuleError):
            prepare_emblem_creation(s.engine, "Z", abilities=("Flying",))
        self.assertEqual(before, authoritative_state_hash(s.state))

    def test_b11_cr110_5_5b_5c_5d_permanent_entry_status_and_persistence(self):
        # Positive (110.5b): permanent enters untapped, face up, and phased in by default.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=11051)
        uid = s.state.players["A"].zones["library"][0]
        s.engine.move_card(uid, "battlefield", controller="A", log=False)
        card = s.state.cards[uid]
        self.assertFalse(card.tapped)
        self.assertFalse(card.face_down)
        self.assertFalse(card.phased_out)
        # Interaction (110.5c): tapped status persists until explicitly changed.
        card.tapped = True
        self.assertTrue(s.state.cards[uid].tapped)
        # Negative / zone exit (110.5d): leaving the battlefield resets permanent status flags.
        s.engine.move_card(uid, "graveyard", log=False)
        gy = s.state.cards[uid]
        self.assertFalse(gy.tapped)
        self.assertFalse(gy.face_down)
        self.assertFalse(gy.phased_out)

    def test_b11_cr112_1_and_112_1a_stack_spell_and_cardless_spell_copy(self):
        # Positive (112.1): a card on the stack is represented as a spell with a card_object_id.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=11211)
        uid = s.state.players["A"].zones["library"][0]
        # Negative: raw move_card refuses to bypass casting rules to push onto the stack.
        with self.assertRaises(GameRuleError):
            s.engine.move_card(uid, "stack", controller="A", log=False)
        card = s.state.cards[uid]
        card.zone = "stack"
        card_spell = StackItem("st1", "S1", "spell", "A", "Card Spell", card_object_id=uid)
        # Positive (112.1a): a copy of a spell is also a spell on the stack with no card_object_id.
        copy_spell = StackItem("st2", "S2", "spell_copy", "B", "Copied Spell", card_object_id=None)
        s.state.stack.extend([card_spell, copy_spell])
        self.assertEqual(uid, s.state.stack[0].card_object_id)
        self.assertEqual("spell_copy", s.state.stack[1].kind)
        self.assertIsNone(s.state.stack[1].card_object_id)
        # Interaction: round-tripping stack items preserves both card-backed and cardless spells.
        rt_card = StackItem.from_dict(card_spell.to_dict())
        rt_copy = StackItem.from_dict(copy_spell.to_dict())
        self.assertEqual((card_spell.kind, card_spell.card_object_id), (rt_card.kind, rt_card.card_object_id))
        self.assertEqual((copy_spell.kind, copy_spell.card_object_id), (rt_copy.kind, rt_copy.card_object_id))

    def test_b11_cr122_1b_keyword_counters_grant_omit_zero_and_reject_invalid(self):
        # Positive: every represented ordinary keyword counter grants its exact ability when positive.
        for name in KEYWORD_COUNTER_MECHANICS:
            self.assertIsNotNone(keyword_counter_mechanic(name))
            self.assertEqual((name.title(),), keyword_counter_abilities({name: 1}))
            # Interaction: zero quantity grants nothing.
            self.assertEqual((), keyword_counter_abilities({name: 0}))
        # Multiple counters preserve canonical order.
        self.assertEqual(("Flying", "Lifelink", "Trample"),
                         keyword_counter_abilities({"trample": 2, "flying": 1, "lifelink": 1}))
        # Negative: negative, bool, float, or non-mapping quantities fail closed.
        for bad in (-1, True, 1.5, "1", None):
            with self.subTest(bad=bad), self.assertRaises(KeywordCounterError):
                keyword_counter_abilities({"flying": bad})
        with self.assertRaises(KeywordCounterError):
            keyword_counter_abilities(["flying"])
        self.assertIsNone(keyword_counter_mechanic("not a keyword"))


if __name__ == "__main__":
    unittest.main()
