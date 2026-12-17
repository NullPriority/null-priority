import unittest
from dataclasses import replace

from quorune.commander import LimitedSheets, initial_review_state, OpponentShuffle
from quorune.deck import DeckEntry, DeckLoader, MatchPool
from quorune.model import GameConfig
from quorune.opening_hand_model import OpeningOrder
from quorune.rules.name_stickers import NAME_STICKER_SHEETS, access
from quorune.rules.variant_spec import Variant, VariantSpec
from quorune.session import CommanderSession
from tests import test_closure273_join_start as fixture


class Match(unittest.TestCase):
    setUp = fixture.StartTests.setUp

    def test_repair276_match_Match_pool(self):
        from tests.test_attached_static_characteristics import AttachedQuotedAbilityRuntimeTests

        class Harness(AttachedQuotedAbilityRuntimeTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.tearDownClass)
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, tuple("ABCD"), teams=tuple("XXYY"))
        config = GameConfig(format_name="ordinary", seed=276, multiplayer=spec)
        pool = MatchPool("team", ("Forest",) * 82, (0, 1) * 41, (3, 3))
        mains = (tuple(range(0, 80, 2)), tuple(range(1, 80, 2)))
        groups = dict.fromkeys(spec.groups, (pool, mains))
        create = CommanderSession.create_private_match
        with self.assertRaises(ValueError):
            create(Harness.db, groups, config=config, operations=(OpponentShuffle("A", "B"),))
        hidden, shown = tuple(NAME_STICKER_SHEETS)[:2]
        sheets = dict.fromkeys(spec.seats, LimitedSheets((hidden, shown), (shown,)))
        game = create(Harness.db, groups, config=config, limited_sheets=sheets)
        self.assertEqual(game.state.turn_order[0], spec.first_by_lot(276))
        self.assertEqual(access(game.state.players["A"])["registered"], [shown])
        self.assertNotIn(hidden, str(game.packet("spectator", full=True)))
        before = game.match_setup
        self.assertEqual(before.boards[0].sides, ((80,), (81,)))
        game.state.game_over = True
        for bad, first in ((pool, 81), (pool, 1), (replace(pool, owners=(False, 1) * 41), 80),
                           (replace(pool, owners=(0, 1) * 40 + (1, 0)), 81)):
            trial = {**groups, spec.groups[0]: (bad, ((first, *mains[0][1:]), mains[1]))}
            with self.assertRaises(ValueError):
                create(Harness.db, trial, previous=game, config=config)
        groups[spec.groups[0]] = (pool, ((80, *mains[0][1:]), mains[1]))
        nxt = create(Harness.db, groups, previous=game, config=config)
        self.assertEqual(nxt.match_setup.boards[0].sides, ((0,), (81,)))
        self.assertEqual(before.boards[0].sides, ((80,), (81,)))

    def test_start(self):
        config = GameConfig(format_name="two_headed_giant", seed=5,
                            giant_teams=dict(zip("ABCD", "XXYY")))
        state = initial_review_state(self.db, dict.fromkeys("ABCD", self.plain),
                                     config=config, first_player="B")
        self.assertEqual(OpeningOrder.read(state).blocks[0], ("B", "A"))
        from quorune.rules.team_combat import TeamCombat
        self.assertEqual(TeamCombat.turn_members(state, "B"), ("B", "A"))

    def test_substitute(self):
        self.db.cards["Spell"] = replace(self.db.cards["Spell"], layout="transform")
        pool = MatchPool("limited", ("Spell",) * 40 + ("Lead",), product_counts=(3, 3),
                         represented=(0,))
        loader = DeckLoader(self.db)
        groups = {(s,): (pool, (range(40),)) for s in "AB"}
        setup = loader.prepare_match(groups)
        self.assertEqual(setup.decks["A"].total_cards(), 40)
        self.assertEqual(setup.boards[0].sides, ((40,),))
        for slots in ((0, 0), (40,), (41,), (True,)):
            with self.assertRaises(ValueError):
                loader.validate_match(replace(pool, represented=slots), (range(40),))

    def test_repair276_match_Match_draft(self):
        self.db.cards["Plan"] = replace(self.db.cards["Lead"], name="Plan",
                                         oracle_id="plan", type_line="Conspiracy")
        self.plain.entries.extend([DeckEntry("Plan", 2, "sideboard"), DeckEntry("Lead", 1, "sideboard")])
        shown = next(iter(NAME_STICKER_SHEETS))

        def start(selected):
            return initial_review_state(
                self.db, dict.fromkeys("AB", self.plain), config=GameConfig(format_name="ordinary", seed=4),
                limited_sheets=dict.fromkeys("AB", LimitedSheets((shown,), (shown,))),
                conspiracy_draft={"A": selected, "B": ()},
            )

        state = start((1, 0))
        self.assertEqual(len(state.players["A"].zones["command"]), 2)
        self.assertFalse(state.players["B"].zones["command"])
        self.assertEqual(len(state.players["A"].zones["library"]), 60)
        for bad in ((0, 0), (2,), (True,), (-1,)):
            with self.assertRaises(ValueError):
                start(bad)
        self.db.cards["Plan"] = replace(self.db.cards["Plan"], oracle_text="Hidden agenda")
        with self.assertRaises(ValueError):
            start((0,))

    def test_repair276_match_Match_reveal(self):
        from tests.test_source_name_sticker import SourceNameStickerTests

        class Harness(SourceNameStickerTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.tearDownClass)
        scene = Harness().session(74234101)
        events = [e for e in scene.state.events if e.actor == "A" and e.code.startswith("sticker.")]
        self.assertEqual([e.code for e in events[:2]], ["sticker.registered", "sticker.sheets"])
        self.assertEqual(len(events[0].details["registered"]), 10)
        self.assertNotIn("chosen", events[0].details)
        self.assertEqual(len(events[1].details["chosen"]), 3)

    def test_companion(self):
        from tests.test_activated_companion import ActivatedCompanionTests
        from quorune.rules.activated_companion import ROLE_FIELD, validate_role

        class Harness(ActivatedCompanionTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.tearDownClass)
        game = Harness().game(920200)
        state = game.state
        card = state.cards[state.players["A"].stats[ROLE_FIELD]["object_id"]]
        self.assertEqual((card.owner, card.zone), ("A", "outside"))
        self.assertEqual(set(card.revealed_to), set(state.players))
        deck = Harness.deck(role="companion")
        with self.assertRaisesRegex(ValueError, "no represented"):
            validate_role(Harness.db, None, deck)
        deck.entries.append(deck.entries[-1])
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate_role(Harness.db, None, deck)
