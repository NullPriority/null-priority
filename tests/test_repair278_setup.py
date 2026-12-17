from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.commander import initial_review_state, LimitedSheets
from quorune.deck import DeckEntry
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.opening_hand import begin_opening_hand_actions, _issue_next
from quorune.opening_hand_model import OpeningHandFrame, OpeningOrder
from quorune.rules.name_stickers import NAME_STICKER_SHEETS
from quorune.session import PlanechasePreparation
from quorune.variant_setup import Card, FirstChoice, Seat, Kind
from tests import test_closure273_join_start as fixture


class Setup(unittest.TestCase):
    def setUp(self):
        fixture.StartTests.setUp(self)

    def test_repair278_setup_Setup_receipt(self):
        sheet = next(iter(NAME_STICKER_SHEETS))
        self.db.cards["Spell"] = replace(self.db.cards["Spell"], layout="transform")
        self.db.cards["Plan"] = replace(self.db.cards["Lead"], name="Plan",
                                         oracle_id="plan", type_line="Conspiracy")
        self.plain.entries.append(DeckEntry("Plan", 1, "sideboard"))
        events = []

        def start(slots):
            return initial_review_state(
                self.db, dict.fromkeys("AB", self.plain), first_player="B",
                config=GameConfig(format_name="ordinary", seed=4),
                limited_sheets=dict.fromkeys("AB", LimitedSheets((sheet,), (sheet,))),
                conspiracy_draft={"A": (0,), "B": ()}, review_events=events,
                represented={"A": slots, "B": ()},
            )

        for slots in ((60,), (1, 1), (True,), (-1,)):
            with self.assertRaises(ValueError):
                start(slots)
            self.assertFalse(events)
        state = start((59, 0))
        self.assertEqual([(e.rule, e.seat) for e in events],
                         [("103.2" + stage, seat) for stage in "ade" for seat in "BA"])
        self.assertEqual(events[1].references, ("A01", "A60"))
        self.assertFalse(events[-2].references)
        self.assertEqual(events[-1].references, ("A-conspiracy-1",))
        self.assertEqual(len(state.players["A"].zones["library"]), 60)
        for card in state.cards.values():
            if card.ref in events[1].references:
                self.assertFalse(card.revealed_to)
        prior = list(events)
        self.db.cards["Spell"] = replace(self.db.cards["Spell"], layout="normal")
        with self.assertRaises(ValueError):
            start((0,))
        self.assertEqual(events, prior)

    def test_rumble(self):
        config = GameConfig(format_name="supervillain_rumble", seed=4)
        decks = dict.fromkeys("ABC", self.plain)
        state = initial_review_state(self.db, decks, config=config, first_player="B")
        self.assertEqual(OpeningOrder.read(state).blocks, (("B",), ("C",), ("A",)))
        self.assertEqual([p.life for p in state.players.values()], [40] * 3)
        with self.assertRaises(ValueError):
            initial_review_state(self.db, decks, config=replace(config, archenemy_seat="B"))

    def test_vanguard(self):
        config = GameConfig(format_name="vanguard", seed=4, vanguard_modifiers={"A": -2, "B": 2})
        cards = {s: Card(s, s, Kind.VANGUARD, True, hand_modifier=n, life_modifier=n)
                 for s, n in config.vanguard_modifiers.items()}
        state = initial_review_state(self.db, dict.fromkeys("AB", self.plain),
                                     config=config, vanguard_cards=cards)
        host = SimpleNamespace(state=state, seats=list("AB"), _opening_hand_signals=lambda s: {})
        host._opening_hand_size = lambda s: CommanderEngine._opening_hand_size(host, s)
        for seat, size in (("A", 5), ("B", 9)):
            self.assertEqual(state.players[seat].life, size + 13)
            payload = CommanderEngine._mulligan_hand_payload(host, seat)
            self.assertEqual(payload["if_mulligan"]["resulting_hand_size"], size - 1)
            self.assertIn(f"{size - 1}-card", payload["decision_policy"])

    def test_repair278_setup_Setup_planes(self):
        seats = tuple(Seat(s, tuple(Card(s+str(i), str(i),
                      Kind.PHENOMENON if i == 0 else Kind.PLANE, True)
                      for i in range(10))) for s in "AB")
        for actions in (False, True):
            prepared = PlanechasePreparation.prepare(
                self.db, dict.fromkeys("AB", self.plain), seats, seed=4,
                decision=FirstChoice("B", "A"), die=("planeswalker", "chaos") + ("blank",) * 4)
            state = prepared.state
            for player in state.players.values():
                player.mulligan_status = "kept"
                player.kept_hand = True
            turns = []
            host = SimpleNamespace(state=state, turn_steps=SimpleNamespace(
                start_first_turn=lambda: turns.append(state.planar_table)))
            with self.assertRaises(GameRuleError):
                begin_opening_hand_actions(host)
            self.assertIsNone(state.planar_table)
            host.finish_planar_opening = prepared.finish_opening
            if actions:
                _issue_next(host, OpeningHandFrame(tuple("AB"), (), index=2))
                self.assertEqual(turns, [state.planar_table])
            else:
                self.assertFalse(begin_opening_hand_actions(host))
            self.assertIs(state.planar_table.plan.command[0].placed[0].kind, Kind.PLANE)
