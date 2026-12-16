"""An attack trigger reads the current creature-card graveyard as its attack resolves."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class GraveyardAttackTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "graveyard-scaled-mobilize.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "graveyard-scaled-mobilize-cards.json",
            fixtures / "precons-wave3-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Graveyard Mobilize", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_live_count_and_persistent_wolves(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                game = self.session(60368100 + remove)
                source = self.add(game.engine, "Kessig Cagebreakers")
                source.acquired_control_turn_count = -1
                self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="mobilize-bear-one")
                self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="mobilize-bear-two")
                self.add(game.engine, "Unsummon", zone="graveyard")
                self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-bear")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                if remove:
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action, = (row for row in actions if row["id"].startswith(f"activate:{crypt.ref}:"))
                    result = game.act("pilot:B", {"action_id": action["id"], "targets": ["A"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(game)
                    self.assertFalse(game.state.players["A"].zones["graveyard"])
                game = self.replay(game, load=True)
                pending = self.resolve(game)
                if remove:
                    self.assertIsNone(pending)
                    self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                    refs = schema["legal_refs"]
                    self.assertEqual(2, len(refs))
                    game = self.replay(game, load=True)
                    from quorune.record import authoritative_state_hash
                    before = authoritative_state_hash(game.state)
                    bad = game.act("pilot:A", {"action_id": "choose", "attacking": dict.fromkeys(refs, "A")})
                    self.assertFalse(bad.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = game.act("pilot:A", {"action_id": "choose",
                                                 "attacking": dict(zip(refs, ("B", "C"), strict=True))})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                    wolves = [card for card in game.state.cards.values() if card.is_token]
                    self.assertEqual(2, len(wolves))
                    self.assertTrue(all(card.tapped and card.printed_name == "Wolf Token" for card in wolves))
                    self.assertEqual({"B", "C"}, {game.state.combat.attackers[card.object_id] for card in wolves})
                    self.until(game, lambda session: session.state.step == "end_step")
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(2, sum(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
                self.replay(game, load=True)


    def test_shape(self):
        from quorune.rules.graveyard_attack_tokens import result_for, closure, PUBLIC_QUERY_AMOUNT_CAPABILITY
        body = "Create a 2/2 green Wolf creature token that's tapped and attacking for each creature card in your graveyard."
        self.assertIsNone(result_for(body.replace("your", "each")))
        effect = result_for(body)[1][0]
        self.assertIn(PUBLIC_QUERY_AMOUNT_CAPABILITY, closure(effect)[0])
        with self.assertRaises(ValueError):
            closure({**effect, "tapped": False})
