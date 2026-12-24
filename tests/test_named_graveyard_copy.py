"""CR 614.12 and 707.9. An optional named copy uses only the entering controller's arrivals."""

import scenario_protocol_fixture as scenario
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from native_database_fixture import native_database_teardown


class NamedGraveyardCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Copy", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_optional_copy_preserves_name_and_adds_legendary_and_subtype(self):
        game = self.session(707242)
        engine = game.engine
        own = self.add(engine, "Elvish Visionary", ref="own")
        other = self.add(engine, "Grizzly Bears", seat="B", ref="other")
        old = self.add(engine, "Grizzly Bears", zone="graveyard", ref="old")
        spells = [self.add(engine, "Murder", zone="hand", ref="kill-" + n) for n in ("one", "two")]
        source = self.add(engine, "Ezri Dax, Newly Joined", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 10, "B": 4, "U": 2, "W": 2})
        for spell, target in zip(spells, (own, other)):
            self.cast(game, "A", spell, [target.ref])
            self.assertIsNone(self.resolve(game))
        self.cast(game, "A", source)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertFalse(any(other.ref in o["id"] or old.ref in o["id"] for o in options))
        option = next(o for o in options if own.ref in o["id"] and not o["id"].startswith("decline:"))
        baseline = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "replacement": option["id"]}).ok)
        self.assertEqual(baseline, authoritative_state_hash(game.state))
        before = len(game.state.players["A"].zones["hand"])
        answer = game.act("pilot:A", {"action_id": "choose", "replacement": option["id"]})
        self.assertTrue(answer.ok, answer.summary)
        self.resolve(game)
        result = engine._effective_card_data(game.state.cards[source.object_id])
        self.assertEqual("Ezri Dax, Newly Joined", result["name"])
        kinds, subtypes, supertypes = engine._type_parts(result["type_line"])
        self.assertIn("legendary", supertypes)
        self.assertTrue({"trill", "elf", "shaman"} <= set(subtypes))
        self.assertIn("creature", kinds)
        self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)
