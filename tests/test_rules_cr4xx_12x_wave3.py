"""Wave 3 hermetic promotion tests for CR 120.10, 122.1d, 400.4b, 400.7m, 400.9, 405.6g, and 405.6h."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT, make_rules_fixture_session
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.excess_damage import ExcessThreshold
from quorune.model import CardInstance, StackItem
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.name_sticker_sheets import NAME_STICKER_SHEETS
from quorune.rules.name_stickers import PLACEMENTS, placements
from quorune.tap_state import STUN_COUNTER_NAME, TapStateError, untap_permanent
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


def _fixture_db(tmp: TemporaryDirectory) -> tuple[CardDatabase, DeckDefinition]:
    db_path = Path(tmp.name) / "w46-w3.sqlite3"
    build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], db_path)
    db = CardDatabase(db_path)
    deck = DeckDefinition(
        "W46 W3 Fixture",
        [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
        ["Generic Bound Commander"],
    )
    return db, deck


class RulesCr120ExcessDamageWave3Tests(unittest.TestCase):
    def test_cr120_10_excess_damage_creature_planeswalker_battle_and_multitype(self):
        # Creature: toughness 4, marked 1 -> lethal is 3, dealing 5 leaves 2 excess
        cr = ExcessThreshold(creature=(4, 1, False), loyalty=None, defense=None)
        self.assertEqual(2, cr.excess(5, False))
        self.assertEqual(0, cr.excess(3, False))
        # Interaction: deathtouch makes any damage > 1 excess (dealing 4 -> 3 excess)
        self.assertEqual(3, cr.excess(4, True))
        # Planeswalker: loyalty 3 -> dealing 5 leaves 2 excess
        pw = ExcessThreshold(creature=None, loyalty=3, defense=None)
        self.assertEqual(2, pw.excess(5, False))
        self.assertEqual(0, pw.excess(2, False))
        # Battle: defense 4 -> dealing 7 leaves 3 excess
        bt = ExcessThreshold(creature=None, loyalty=None, defense=4)
        self.assertEqual(3, bt.excess(7, False))
        # Multi-type: greatest excess across creature (5-3=2), planeswalker (5-4=1), battle (5-1=4) -> 4
        multi = ExcessThreshold(creature=(3, 0, False), loyalty=4, defense=1)
        self.assertEqual(4, multi.excess(5, False))
        # Negative: invalid facts fail closed
        with self.assertRaises(ValueError):
            cr.excess(-1, False)


class RulesCr122And400And405Wave3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = TemporaryDirectory()
        cls.db, cls.deck = _fixture_db(cls._tmp)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmp.cleanup()

    def _session(self, seed: int, *, players: int = 4):
        return make_rules_fixture_session(self.db, self.deck, self.deck, players=players, seed=seed)

    def _add_card(self, host, seat: str, ref: str, *, zone: str = "battlefield", tapped: bool = False):
        oracle_id = self.db.lookup("Generic Bound Body").oracle_id
        card = CardInstance(
            object_id=f"w3:{ref}",
            ref=ref,
            oracle_id=oracle_id,
            printed_name=ref,
            owner=seat,
            controller=seat,
            zone=zone,
            tapped=tapped,
            known_to=list(host.seats),
            revealed_to=list(host.seats),
        )
        host.state.cards[card.object_id] = card
        host.state.players[seat].zones[zone].append(card.object_id)
        return card

    def test_cr122_1d_stun_counter_replaces_untap_with_single_removal(self):
        session = self._session(12210, players=2)
        host = session.engine
        card = self._add_card(host, "A", "stun-target", tapped=True)
        card.counters[STUN_COUNTER_NAME] = 2
        # Positive: first untap removes exactly one stun counter and leaves permanent tapped
        self.assertFalse(untap_permanent(host, card, actor="A", reason="test"))
        self.assertTrue(card.tapped)
        self.assertEqual(1, card.counters[STUN_COUNTER_NAME])
        # Interaction: second untap removes last stun counter and still stays tapped
        self.assertFalse(untap_permanent(host, card, actor="A", reason="test"))
        self.assertTrue(card.tapped)
        self.assertEqual(0, card.counters.get(STUN_COUNTER_NAME, 0))
        # Positive: third untap with zero stun counters untaps normally
        self.assertTrue(untap_permanent(host, card, actor="A", reason="test"))
        self.assertFalse(card.tapped)
        # Negative: malformed negative stun count fails closed before mutation
        card.tapped = True
        card.counters[STUN_COUNTER_NAME] = -1
        with self.assertRaises(TapStateError):
            untap_permanent(host, card, actor="A", reason="test")
        self.assertTrue(card.tapped)

    def test_cr400_4b_nontraditional_and_dungeon_cards_remain_in_command_zone(self):
        session = self._session(40040, players=2)
        host = session.engine
        owner = ZoneTransitionOwner(host)
        for kind in ("Conspiracy", "Phenomenon", "Plane", "Scheme", "Vanguard"):
            with self.subTest(card_type=kind):
                card = self._add_card(host, "A", f"cmd-{kind.lower()}", zone="command")
                fake_record = SimpleNamespace(type_line=f"{kind} — Test")
                orig_lookup = host.card_db.by_oracle_id
                with patch.object(host.card_db, "by_oracle_id", side_effect=lambda oid: fake_record if oid == card.oracle_id else orig_lookup(oid)):
                    owner.move_card(card.object_id, "battlefield", reason="test", log=False)
                self.assertEqual("command", card.zone)
                self.assertIn(card.object_id, host.state.players["A"].zones["command"])
        # Interaction: dungeon in command zone also cannot leave
        dungeon = CardInstance(
            object_id="w3:dungeon",
            ref="dungeon",
            oracle_id=self.db.lookup("Generic Bound Body").oracle_id,
            printed_name="Dungeon",
            owner="A",
            controller="A",
            zone="command",
            object_kind="dungeon",
        )
        host.state.cards[dungeon.object_id] = dungeon
        host.state.players["A"].zones["command"].append(dungeon.object_id)
        with self.assertRaisesRegex(GameRuleError, "dungeon"):
            owner.move_card(dungeon.object_id, "graveyard", reason="test", log=False)
        self.assertEqual("command", dungeon.zone)
        # Negative: ordinary card in command zone CAN move to battlefield
        normal = self._add_card(host, "A", "cmd-normal", zone="command")
        owner.move_card(normal.object_id, "battlefield", reason="test", log=False)
        self.assertEqual("battlefield", normal.zone)

    def test_cr400_7m_stickers_retained_with_renewed_timestamps_across_public_zones(self):
        session = self._session(40070, players=2)
        host = session.engine
        sheet = next(iter(NAME_STICKER_SHEETS))
        card = self._add_card(host, "A", "sticker-card", zone="battlefield")
        initial_stamp = ZoneTransitionOwner(host).next_timestamp()
        card.annotations[PLACEMENTS] = [{"sticker": f"{sheet}:0", "position": 0, "timestamp": initial_stamp}]
        self.assertEqual(1, len(placements(card)))
        # Positive: moving battlefield -> graveyard retains sticker with renewed timestamp
        ZoneTransitionOwner(host).move_card(card.object_id, "graveyard", reason="test", log=False)
        gy_rows = placements(card)
        self.assertEqual(1, len(gy_rows))
        self.assertEqual(f"{sheet}:0", gy_rows[0].sticker.key)
        self.assertGreater(gy_rows[0].timestamp, initial_stamp)
        # Interaction: moving graveyard -> exile retains sticker with newer timestamp again
        ZoneTransitionOwner(host).move_card(card.object_id, "exile", reason="test", log=False)
        ex_rows = placements(card)
        self.assertEqual(1, len(ex_rows))
        self.assertGreater(ex_rows[0].timestamp, gy_rows[0].timestamp)
        # Negative: stickers cannot remain on a hidden-zone object
        card.zone = "hand"
        with self.assertRaises(ValueError):
            placements(card)

    def test_cr400_9_command_zone_turn_face_down_creates_new_object(self):
        session = self._session(40090, players=2)
        host = session.engine
        card = self._add_card(host, "A", "cmd-face", zone="command")
        before_logical = card.logical_object_id
        owner = ZoneTransitionOwner(host)
        # Positive: turning face-up command-zone object face down advances identity in place
        self.assertTrue(owner.turn_face_down(card))
        self.assertEqual("command", card.zone)
        self.assertTrue(card.face_down)
        self.assertNotEqual(before_logical, card.logical_object_id)
        self.assertEqual(["A"], card.known_to)
        self.assertEqual([], card.revealed_to)
        # Negative: turning an already face-down command object face down is a no-op
        after_logical = card.logical_object_id
        self.assertFalse(owner.turn_face_down(card))
        self.assertEqual(after_logical, card.logical_object_id)

    def test_cr405_6g_out_of_turn_self_concession_immediate_and_replays(self):
        session = self._session(40560, players=4)
        session.engine.permissions.invalidate_current()
        session.engine.state.priority_player = "A"
        session.engine.state.priority_passes = []
        session.engine.permissions.issue(
            kind="priority", role="pilot", actors=["A"], allowed_actions=["pass"], payload_by_actor={"A": {}},
        )
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        before = authoritative_state_hash(session.state)
        did = session.state.pending_decision.decision_id
        # Negative: missing confirmation or stale decision_id rejects atomically
        self.assertFalse(session.act("pilot:B", {"action": "concede_self", "confirm_concede": False, "decision_id": did}).ok)
        self.assertFalse(session.act("pilot:B", {"action": "concede_self", "confirm_concede": True, "decision_id": "stale"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        # Positive + Multiplayer: out-of-turn player B concedes immediately during A's decision without using the stack
        stack_before = len(session.state.stack)
        res = session.act("pilot:B", {"action": "concede_self", "confirm_concede": True, "decision_id": did})
        self.assertTrue(res.ok, res.summary)
        self.assertIn("B", session.state.eliminated_players)
        self.assertNotIn("B", session.engine.active_seats)
        self.assertEqual(stack_before, len(session.state.stack))
        # Replay: saved record verifies identically
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr405_6g"
            session.save(target)
            self.assertTrue(replay_record(target, self.db, verify=True)["ok"])

    def test_cr405_6h_multiplayer_departure_cleans_up_immediately(self):
        session = self._session(40561, players=4)
        host = session.engine
        owned = self._add_card(host, "B", "b-owned", zone="battlefield")
        hidden = self._add_card(host, "B", "b-hand", zone="hand")
        hidden.known_to = ["B"]
        hidden.revealed_to = []
        noncard = StackItem("b-src", "S-B-W3", "triggered_ability", "B", "B trigger")
        host.state.stack.append(noncard)
        host.state.priority_player = "B"
        # Positive: elimination synchronously removes owned objects, ceases noncards, redacts hidden, passes priority
        host._eliminate_players(["B"], reason="conceded")
        self.assertEqual("outside", owned.zone)
        self.assertEqual("outside", hidden.zone)
        self.assertTrue(hidden.annotations.get("hidden_after_owner_left"))
        self.assertEqual(["B"], hidden.known_to)
        self.assertFalse(any(item.ref == "S-B-W3" for item in host.state.stack))
        self.assertEqual("C", host.state.priority_player)
        # Negative: remaining seats A, C, D stay active
        self.assertEqual({"A", "C", "D"}, set(host.active_seats))


if __name__ == "__main__":
    unittest.main()
