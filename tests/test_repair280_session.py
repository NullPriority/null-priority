import json
import unittest
from dataclasses import replace

from quorune.commander_cast_counts import command_zone_tax, physical_cast_count
from quorune.errors import GameRuleError
from tests import test_repair276_integrated_commander as physical
from tests.common import keep_all


class Session(unittest.TestCase):
    def setUp(self):
        self.fixture = physical.PhysicalDraft()
        self.fixture.setUp()

    def test_consult(self):
        game = self.fixture.open_table()
        state = game.state
        state.config.format_name = "two_headed_giant"
        state.config.giant_teams = dict(zip("ABCD", "xxyy"))
        game.consult("pilot:B", "A", "Keep this hand?")
        self.assertEqual(game.take_consultations("pilot:C"), ())
        with self.assertRaises(GameRuleError):
            game.take_consultations("arbiter")
        with self.assertRaises(GameRuleError):
            game.consult("pilot:A", "D", "blocked")
        self.assertEqual(game.take_consultations("pilot:A"), (("B", "Keep this hand?"),))
        self.assertEqual(game.take_consultations("pilot:A"), ())
        game.consult("pilot:B", "A", "private")
        state.players["B"].in_game = False
        self.assertEqual(game.take_consultations("pilot:A"), ())
        self.assertFalse(game.commands)
        self.assertNotIn("Keep this hand?", str(state.to_dict()))

    def test_repair280_session_Session_alias(self):
        name = "The Prismatic Piper"
        f = self.fixture
        f.db.cards[name] = replace(f.db.cards["Lead"], name=name)
        builds = (replace(f.builds[0], additions=(name,)), *f.builds[1:])
        with self.assertRaisesRegex(ValueError, "Noncanonical"):
            f.draft.prepare_commander(f.db, builds)

    def test_journal(self):
        from unittest.mock import patch
        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.session import CommanderSession, _compile_session_rules, _state_projector

        cards = self.fixture.db.cards
        cards["Lead"] = replace(cards["Lead"], mana_cost="{0}", toughness="0")
        cards["Wastes"] = replace(cards["Wastes"], oracle_text="{T}: Add {C}{C}.",
                                  produced_mana=("C",))
        self.fixture.db.lookup = lambda name, fuzzy=False: cards[name]
        self.fixture.db.rulings = lambda _record: ()
        registry = _compile_session_rules(
            self.fixture.db, (("Wastes",),), load_default_capability_registry(), "commander_review",
        )
        with patch("quorune.session._compile_session_rules", return_value=registry):
            game = CommanderSession.create_private_commander_draft(
                self.fixture.db, self.fixture.draft, self.fixture.builds,
            )
        snapshot = json.loads(json.dumps(game.state.to_dict()))
        keep_all(game)

        def act(**payload):
            result = game.act(game.pending_principals()[0], payload)
            self.assertTrue(result.ok, result.summary)

        def advance(until):
            for _ in range(32):
                if until():
                    return
                act(action="pass")
            self.fail("Priority failed to advance")

        advance(lambda: game.state.phase == "precombat_main")
        seat = game.state.active_player
        first, other = game.state.players[seat].zones["command"]

        def card(key):
            return game.state.cards[key]

        def cast(key):
            act(action="cast", card=card(key).ref, pay="auto")
            advance(lambda: game.state.pending_decision.kind == "state.commander_zone")
            act(action_id="command")
            self.assertEqual(card(key).zone, "command")

        cast(first)
        self.assertEqual([command_zone_tax(game.state, seat, card(k)) for k in (first, other)], [2, 0])
        n = len(game.commands)
        self.assertFalse(game.act("pilot:" + seat, {
            "action": "cast", "card": card(first).ref, "pay": "auto",
        }).ok)
        self.assertEqual(len(game.commands), n)
        cast(other)
        land = next(k for k in game.state.players[seat].zones["hand"] if card(k).oracle_id == "wastes")
        act(action="play_land", card=card(land).ref)
        cast(first)
        self.assertTrue(card(land).tapped)
        self.assertEqual([physical_cast_count(game.state, seat, card(k)) for k in (first, other)], [2, 1])

        replay_engine = CommanderEngine(self.fixture.db, GameState.from_dict(snapshot), registry)
        replay = CommanderSession(self.fixture.db, replay_engine, _state_projector(self.fixture.db, replay_engine))
        for row in json.loads(json.dumps(list(game.commands))):
            result = replay.act(row["principal"], {"action": row["action"], **row["normalized_payload"]})
            self.assertTrue(result.ok, result.summary)
            for key in ("before_state_hash", "after_state_hash"):
                self.assertEqual(row[key], replay.commands[-1][key])
        self.assertEqual(len(game.commands), len(replay.commands))
