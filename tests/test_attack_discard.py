import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_to_player
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_public_action_event_bindings import direct_player_attack_binding_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AttackDiscardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "attacker.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "curse-of-verbosity-cards.json",
                                fixtures / "precons-wave4-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attack", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                             DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_closed_attack(self):
        text = self.db.by_oracle_id("a242af4b-5de6-4961-b684-f4bd809977c6").oracle_text.splitlines()[1]
        self.assertIsNotNone(direct_player_attack_binding_spec(text))
        for other in (text.replace("one or more", "two or more"), text.replace("they draw", "you draw"),
                      text.replace("may discard", "discards")):
            self.assertIsNone(direct_player_attack_binding_spec(other))

    def test_attack_choice(self):
        for mode in ("pay", "decline", "walker", "self"):
            with self.subTest(mode=mode):
                session = self.session(941210)
                aura = self.add(session.engine, "Curse of Chaos", seat="A" if mode == "self" else "C")
                attach_to_player(session.state.cards, session.state.players, aura, "B",
                                 source_timestamp=aura.zone_timestamp)
                card = self.add(session.engine, "Generic Bound Plains", zone="hand", ref="private-card")
                attackers = [self.add(session.engine, "Grizzly Bears", ref=f"attacker-{i}") for i in range(2)]
                for creature in attackers:
                    creature.acquired_control_turn_count = -1
                defender = "B"
                if mode == "walker":
                    walker = self.add(session.engine, "Jace Beleren", seat="B")
                    walker.counters["loyalty"] = 3
                    defender = walker.ref
                self.assert_closed(session, aura)
                self.prepare(session)
                self.checkpoint(session)
                self.attack(session, [(creature, defender) for creature in attackers])
                self.assertEqual(int(mode != "walker"), self.trigger_count(session, aura))
                if mode == "walker":
                    continue
                before = len(session.state.players["A"].zones["library"])
                self.resolve(session)
                self.assertEqual(["pilot:A"], session.pending_principals())
                digest = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:C", {"action_id": "choose", "cards": [card.ref]}).ok)
                self.assertEqual(digest, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                pay = mode != "decline"
                result = session.act("pilot:A", {"action_id": "choose", "cards": [card.ref] if pay else []})
                self.assertTrue(result.ok, result.summary)
                self.resolve(session)
                self.assertEqual(before - int(pay), len(session.state.players["A"].zones["library"]))
                self.assertEqual("graveyard" if pay else "hand", session.state.cards[card.object_id].zone)
                self.replay(session, load=True)
