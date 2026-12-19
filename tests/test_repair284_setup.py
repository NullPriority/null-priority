import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.commander import initial_review_state
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader, MatchPool
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.opening_hand_model import OpeningOrder
from quorune.rules import activated_companion
from quorune.session import CommanderSession
from quorune.variant_setup import FirstChoice
from tests import test_impl248_20 as fixture


class Setup(unittest.TestCase):
    def setUp(self):
        self.db = fixture.DraftConstructionTests()
        self.db.setUp()
        self.db.cards["Lead"] = replace(self.db.cards["Lead"], layout="transform")

    def test_repair284_setup_Setup_pool(self):
        pool = MatchPool("limited", ("Lead",) + ("Spell",) * 39 + ("Lead",),
                         product_counts=(3, 3), represented=(0, 40))
        main = (*range(1, 40), 0)
        setup = DeckLoader(self.db).prepare_match(dict.fromkeys(
            (("A",), ("B",)), (pool, (main,))))
        decks = setup.review_decks({"A": 40})
        self.assertEqual(DeckDefinition.from_dict(decks["A"].to_dict()).represented_slots, (39,))
        self.assertEqual(decks["A"].entries[-1].board, "companion")
        with self.assertRaises(ValueError):
            setup.review_decks({"A": 0})
        events = []
        state = initial_review_state(self.db, setup.decks, config=GameConfig(format_name="ordinary"),
                                     review_events=events)
        self.assertEqual([event.references for event in events], [("A40",), ("B40",)])
        self.assertEqual(len(state.cards), 80)

    def test_repair284_setup_Setup_snapshot(self):
        deck = DeckDefinition("Review", [DeckEntry("Lead"), DeckEntry("Spell", 39)], [])
        supplied = {"A": (0,), "B": ()}
        seen = []
        register = activated_companion.register_companion

        def observe(db, semantics, submitted, *args, **kwargs):
            seen.append(submitted.represented_slots)
            return register(db, semantics, submitted, *args, **kwargs)

        with patch.object(activated_companion, "register_companion", side_effect=observe):
            initial_review_state(self.db, dict.fromkeys("AB", deck), represented=supplied,
                                 config=GameConfig(format_name="ordinary"))
        self.assertEqual(seen, [(0,), ()])
        self.assertEqual(deck.represented_slots, ())

    def test_agenda(self):
        plan = replace(self.db.cards["Spell"], name="Plan", oracle_id="plan", type_line="Conspiracy")
        deck = DeckDefinition("Draft", [DeckEntry("Spell", 40), DeckEntry("Plan", 2, "sideboard")], [])
        options = dict(config=GameConfig(format_name="ordinary"),
                       conspiracy_draft={"A": (1, 0), "B": ()}, review_events=[])
        self.db.cards["Plan"] = replace(plan, faces=({"keywords": ["Double agenda"]},))
        with self.assertRaises(ValueError):
            initial_review_state(self.db, dict.fromkeys("AB", deck), **options)
        self.assertEqual(options["review_events"], [])
        self.db.cards["Plan"] = plan
        state = initial_review_state(self.db, dict.fromkeys("AB", deck), **options)
        self.assertEqual(len(state.players["A"].zones["command"]), 2)
        self.assertFalse(state.players["B"].zones["command"])

    def test_giant(self):
        from tests.test_attached_static_characteristics import AttachedQuotedAbilityRuntimeTests

        class Harness(AttachedQuotedAbilityRuntimeTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.tearDownClass)
        pool = MatchPool("giant", ("Forest",) * 80, product_counts=(3, 3))
        groups = dict.fromkeys((("A", "B"), ("C", "D")), (pool, (range(40), range(40, 80))))
        config = GameConfig(format_name="two_headed_giant", seed=284,
                            giant_teams=dict(zip("ABCD", "XXYY")),
                            giant_order=(("B", "A"), ("D", "C")))
        create = CommanderSession.create_private_match
        with self.assertRaises(ValueError):
            create(Harness.db, dict.fromkeys((("A", "C"), ("B", "D")), groups["A", "B"]),
                   config=config)
        game = create(Harness.db, groups, config=config, decision=FirstChoice("A", "C"))
        state = game.state
        self.assertEqual(tuple(state.turn_order), tuple("DCBA"))
        self.assertEqual(OpeningOrder.read(state).blocks, (("D", "C"), ("B", "A")))
        self.assertEqual(state.pending_decision.actors, ["D"])

    def test_keeper(self):
        from tests.test_repair281_team import TeamAuthority
        case = TeamAuthority()
        case.setUp()
        case.state.players["D"].kept_hand = True
        case.manager.issue(kind="mulligan.declare", role="pilot", actors=["C"],
                           allowed_actions=["keep", "mulligan"],
                           continuation=dict(round=2, actors=list("DCBA"), index=1, mulliganers=[]))
        for invalid in (1, "kept"):
            case.state.players["D"].kept_hand = invalid
            with self.assertRaises(GameRuleError):
                case.submit("C", "mulligan")
        case.state.players["D"].kept_hand = True
        self.assertEqual(case.submit("C", "mulligan").capability.actor, "C")
