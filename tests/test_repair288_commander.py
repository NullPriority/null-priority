import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.command_sources import Ability
from quorune.commander_pairing import CommanderPairingKind
from quorune.deck import CommanderColorDeclaration, DeckDefinition, DeckEntry
from quorune.designated_construction import IdentitySnapshot
from quorune.draft import CommanderBuild, Product
from quorune.rules.variant_setup import prepare_draft
from quorune.session import CommanderSession, SemanticRegistry
from quorune.variant_setup import Profile
from tests import test_repair278_host as fixtures
from fake_runtime_support import make_prismatic_piper_fixture_host
from tests.test_draft import SEATS, finish
from tests import test_closure273_added_hidden as hidden


class Routes(unittest.TestCase):
    def test_repair288_commander_Routes_link(self):
        f = hidden.DraftCommandTests()
        f.setUp()
        f.start()
        def current(key="linked", name="Opt"):
            return [s.slot for s in f.table.sources(
                Ability.STATIC, linked_ability=key, chosen_name=name,
            )]
        self.assertEqual(current(), [])
        f.state.priority_player = "B"
        f.table.reveal("B", 1)
        self.assertEqual(current(), [1])
        self.assertEqual(current("other"), [])
        self.assertEqual(current(name="Island"), [])
        f.state.players["B"].in_game = False
        self.assertEqual(current(), [])

    def test_repair288_commander_Routes_disclosure(self):
        f = hidden.DraftCommandTests()
        f.setUp()
        f.start()
        f.state.players["A"].in_game = False
        self.assertNotIn("Unexpected Potential", str(f.table.view()))
        f.state.players["B"].in_game = False
        for viewer in (None, "C", "D"):
            self.assertIn("Unexpected Potential", str(f.table.view(viewer)))
        f.state.game_over = True
        self.assertTrue(f.table.view()["ended"])
        self.assertFalse(f.table.sources(Ability.TRIGGERED))

    def test_repair288_commander_Routes_priority(self):
        from tests.test_activated_companion import ActivatedCompanionTests
        from quorune.rules.activated_companion_action import companion_action_offer
        class Fixture(ActivatedCompanionTests):
            pass
        Fixture.setUpClass()
        self.addCleanup(Fixture.temporary.cleanup)
        self.addCleanup(Fixture.db.close)
        f = Fixture()
        game = f.game(920210)
        f.prepare(game, mana={"C": 3})
        f.priority(game, "A")
        self.assertIsNotNone(companion_action_offer(game.engine, "A"))
        game.state.priority_player = "B"
        self.assertIsNone(companion_action_offer(game.engine, "A"))
        self.assertEqual(game.state.players["A"].mana_pool["C"], 3)

    def test_seal(self):
        piper = make_prismatic_piper_fixture_host(fixtures, include_session_starter=True)
        name, builds, data, start = piper.name, piper.builds, piper.data, piper.start
        game = start(data)
        for session in (game, start(game.private_draft_checkpoint())):
            a, b = session.state._draft_colors[:2]
            card = session.state.cards[a.object_id]
            card.zone = "exile"
            card.zone_change_counter += 1
            self.assertEqual(session.draft_color_for(a.object_id), "U")
            self.assertEqual(session.draft_color_for(b.object_id), "R")
            session.state._draft_colors += (a,)
            with self.assertRaises(ValueError):
                session.draft_color_for(a.object_id)
        builds[0].deck.commander_pairing = CommanderPairingKind.PARTNER
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            start(data)
        builds[0].deck.commander_pairing = None
        builds = (replace(builds[0], additions=(name,) * 3), *builds[1:])
        with self.assertRaises(ValueError):
            start(data, builds_override=builds)
