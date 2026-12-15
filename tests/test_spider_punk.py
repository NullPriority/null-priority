"""Spider-Punk grants separate Riot entries to its controller's other Spiders."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import canonical_ability_fragments
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.haste import has_effective_haste
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.riot import GrantedRiotSpec, RIOT_GRANTED_COMPONENT_PREFIX, SPIDER_RIOT_GRANT_CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


PUNK = "Spider-Punk"


class SpiderPunkTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
            "fixed-created-token-haste-cards.json": {"Cackling Counterpart"},
        }
        files = [ROOT / "tests" / "fixtures" / "spider-punk-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "spider-punk.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(PUNK, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _grants(self, game, card):
        effective = game.engine._effective_card_data(game.state.cards[card.object_id])
        return tuple(fragment for fragment in canonical_ability_fragments(effective.get("ability_fragments", ()))
                     if isinstance(fragment, GrantedRiotSpec))

    def _accept_riot(self, game, *, counter):
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        offer, = (row["id"] for row in options if RIOT_GRANTED_COMPONENT_PREFIX in row["id"]
                  and not row["id"].startswith("decline:"))
        action = {"action_id": "choose", "choices": {"replacement": offer if counter else "decline:" + offer}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", action).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", action)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        return game

    def test_spider_punk_separates_own_source_opponents_nonspiders_and_rioting_token_copies(self):
        game = self.session(712041)
        punk = self.add(game.engine, PUNK, ref="punk-source")
        spider = self.add(game.engine, "Giant Spider", zone="hand", ref="punk-own-spider")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand", ref="punk-own-bear")
        rival = self.add(game.engine, "Giant Spider", seat="C", ref="punk-opposing-spider")
        copy = self.add(game.engine, "Cackling Counterpart", zone="hand", ref="punk-spider-copy")
        self.assert_closed(game, punk)
        self.prepare(game, mana={"C": 5, "G": 2, "U": 2})
        self.checkpoint(game)
        self.assertFalse(self._grants(game, punk))
        self.assertFalse(self._grants(game, rival))

        self.cast_for(game, "A", bear)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._grants(game, bear))
        self.cast_for(game, "A", spider, reserve={"U": 2})
        game = self._accept_riot(game, counter=True)
        self.assertEqual(1, game.state.cards[spider.object_id].counters.get("+1/+1"))
        self.assertTrue(self._grants(game, spider)[0].other_spider)

        self.cast_for(game, "A", copy, [game.state.cards[spider.object_id].ref])
        game = self._accept_riot(game, counter=False)
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual("A", token.controller)
        self.assertFalse(token.counters)
        self.assertTrue(has_effective_haste(game.engine, token))
        self.assertEqual(1, len(self._grants(game, token)))
        self.replay(game, load=True)

    def test_spider_punk_kills_recipient_mutations_and_preserves_legacy_marker_wire(self):
        card = self.db.lookup(PUNK, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        grant, = (node for node in ir.faces[0].nodes if SPIDER_RIOT_GRANT_CAPABILITY in node.capability_dependencies)
        self.assertIn("Other Spiders you control have riot", grant.text)
        for new in ("Spiders you control have riot.", "Other creatures you control have riot.",
                    "Other Spiders have riot."):
            mutation = replace(card, oracle_text=card.oracle_text.replace("Other Spiders you control have riot.", new))
            self.assertNotEqual("exact", compile_card(mutation).status)
        for spider in (False, True):
            marker = GrantedRiotSpec("provider:component", other_spider=spider)
            self.assertEqual(2 if spider else 1, marker.to_dict()["schema_version"])
            self.assertEqual(marker, GrantedRiotSpec.from_dict(marker.to_dict()))
        with self.assertRaisesRegex(ValueError, "fragment fields"):
            GrantedRiotSpec.from_dict({"schema_version": True, "instance_id": "provider:component"})
