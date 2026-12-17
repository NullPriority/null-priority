import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune import commander as setup
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.opening_hand_model import OpeningHandFrame, OpeningOrder
from quorune.rules import activated_companion, name_stickers
from quorune.variant_setup import Card, FirstChoice, Kind, Profile, Seat, VariantSetup
from tests import test_closure273_join_start as fixture
from tests import test_opening_hand_reveal as dual


class OpeningTests(unittest.TestCase):
    def setUp(self):
        fixture.StartTests.setUp(self)

    def review(self, config, **kw):
        return setup.initial_review_state(self.db, dict.fromkeys("ABC", self.plain), config=config, **kw)

    def test_repair274_opening_OpeningTests_match(self):
        config = GameConfig(format_name="ordinary", seed=4)
        choice = FirstChoice("B", "C", "A", "B")
        state = self.review(config, decision=choice)
        self.assertEqual(state.turn_order, list("CAB"))
        self.assertEqual(FirstChoice(**state.players["B"].stats["first_turn_choice"]), choice)
        with self.assertRaises(ValueError):
            self.review(config, decision=replace(choice, chooser="A"))

    def test_repair274_opening_OpeningTests_team(self):
        config = GameConfig(format_name="archenemy", seed=4, archenemy_seat="B")
        state = self.review(config, first_player="A")
        self.assertEqual(state.turn_order, list("BCA"))
        order = OpeningOrder.read(state)
        self.assertEqual(order.blocks, (("B",), ("C", "A")))
        with self.assertRaises(ValueError):
            self.review(config, operations=(setup.OpponentShuffle("C", "A"),))
        order = OpeningOrder((("B",), ("C", "A", "D")))
        frame = OpeningHandFrame(order.seats, (), index=1, version=2)
        seats = order.select(frame, order.remaining(frame), "first:D")
        self.assertEqual(seats, tuple("BDCA"))
        frame = replace(frame, seats=seats, index=2)
        self.assertEqual(order.select(frame, order.remaining(frame), "first:A"), tuple("BDAC"))
        with self.assertRaises(GameRuleError):
            order.select(frame, order.remaining(frame), "first:D")

    def test_repair274_opening_OpeningTests_hand(self):
        config = GameConfig(format_name="vanguard", seed=4, vanguard_modifiers=dict.fromkeys("ABC", 0))
        cards = {s: Card(s, s, Kind.VANGUARD, True, hand_modifier=n) for s, n in zip("ABC", (-2, 0, 1))}
        state = self.review(config, vanguard_cards=cards)
        host = SimpleNamespace(state=state)
        host._opening_hand_size = lambda seat: CommanderEngine._opening_hand_size(host, seat)
        self.assertEqual([host._opening_hand_size(s) for s in "ABC"], [5, 7, 8])
        state.players["A"].mulligan_penalty = 5
        self.assertTrue(CommanderEngine._mulligan_limit_reached(host, "A"))
        self.assertFalse(CommanderEngine._mulligan_limit_reached(host, "B"))
        with self.assertRaises(ValueError):
            self.review(config, vanguard_cards={**cards, "B": replace(cards["B"], hand_modifier=-8)})

    def test_repair274_opening_OpeningTests_piles(self):
        def refs(*ops):
            state = self.review(GameConfig(format_name="ordinary", seed=9), operations=ops)
            return [[state.cards[k].ref for k in p.zones["library"]] for p in state.players.values()]
        original = refs()
        cut = setup.OpponentShuffle("C", "B", 5)
        self.assertEqual(refs(cut), [original[0], original[1][5:] + original[1][:5], original[2]])
        other = setup.OpponentShuffle("A", "B")
        self.assertEqual(refs(other, cut), refs(other, cut))
        self.assertNotEqual(refs(other), original)
        for bad in (replace(cut, actor="B"), replace(cut, cut=True), replace(cut, cut=60)):
            with self.assertRaises(ValueError):
                refs(bad)
        with self.assertRaises(ValueError):
            refs(cut, cut)

    def test_supplement(self):
        deck = tuple(Card(str(i), str(i), Kind.SCHEME, True) for i in range(20))
        def resolve(*ops):
            return VariantSetup.resolve(Profile.ARCHENEMY, (Seat("A"), Seat("B", deck), Seat("C")),
                                        1, archenemy="B", operations=ops).command[1].deck
        before = resolve()
        self.assertEqual(resolve(setup.OpponentShuffle("A", "B", 4)), before[4:] + before[:4])
        with self.assertRaises(ValueError):
            resolve(setup.OpponentShuffle("A", "C"))

    def test_sheets(self):
        first, second = list(name_stickers.NAME_STICKER_SHEETS)[:2]
        config = GameConfig(format_name="ordinary", seed=4)
        sheets = dict.fromkeys("ABC", setup.LimitedSheets((first, second), (second,)))
        state = self.review(config, limited_sheets=sheets)
        self.assertEqual(name_stickers.access(state.players["A"])["registered"], [second])
        with self.assertRaises(GameRuleError):
            self.review(config, limited_sheets={**sheets, "A": setup.LimitedSheets((first,), (second,))})

    def test_snapshot(self):
        deck = fixture.DeckDefinition("Deck", [fixture.DeckEntry("Spell", 1),
            fixture.DeckEntry("Other", 1, board="sideboard")], [])
        self.assertEqual(activated_companion._starting_records(self.db, deck), (self.db.lookup("Spell"),))
        deck.entries.append(fixture.DeckEntry("Other", True, board="companion"))
        with self.assertRaises(ValueError):
            activated_companion.validate_role(self.db, None, deck)


class ActionTests(unittest.TestCase):
    def test_place_first(self):
        case = dual.OpeningRevealRuntimeTests()
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        session = case.session(103636, {"A": ["Generic Opening Dual Action", "Sphinx of Foresight"],
                                        "B": ["Leyline of Sanctity"]})
        case.keep(session)
        case.action(session, "Begin with Generic Opening Dual Action")
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertNotIn("Reveal Generic Opening Dual Action", [r["label"] for r in options])
        case.action(session, "Reveal Sphinx of Foresight")
        self.assertEqual(session.state.pending_decision.actors, ["B"])
        case.replay(session, load=True)
