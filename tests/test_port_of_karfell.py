"""A sacrificed land mills before a mandatory current-graveyard creature choice."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.scoped_committed_mill import scoped_committed_mill_node_capabilities
from scripts.build_test_database import build_fixture_database


PORT = "Port of Karfell"
CAPABILITY = "zone.mill.required_creature_from_current_owned_graveyard"


class PortOfKarfellTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "precons-wave5-cards.json"]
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
        path = folder / "port.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(PORT, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_port_mills_before_required_choice(self):
        for new in (False, True):
            game = self.session(83398 + int(new))
            source = self.add(game.engine, PORT, zone="battlefield", ref="port")
            old = self.add(game.engine, "Isamaru, Hound of Konda", zone="graveyard", ref="old")
            fresh = self.add(game.engine, "Isamaru, Hound of Konda", zone="library", ref="fresh")
            fresh.known_to = fresh.revealed_to = []
            foreign = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", zone="graveyard", ref="foreign")
            self.assert_closed(game, source)
            source.tapped = False
            self.prepare(game, mana={"C": 3, "U": 1, "B": 2})
            self.checkpoint(game)
            before = len(game.state.players["A"].zones["library"])
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action = next(a for a in actions if a["id"].startswith("activate:" + source.ref + ":")
                          and not a.get("mana_ability"))
            result = game.act("pilot:A", {"action_id": action["id"], "targets": [], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(before - 4, len(game.state.players["A"].zones["library"]))
            refs = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"]
            self.assertCountEqual(refs, [game.state.cards[c.object_id].ref for c in (old, fresh)])
            chosen = game.state.cards[(fresh if new else old).object_id]
            digest = authoritative_state_hash(game.state)
            for seat, ref in (("A", None), ("A", foreign.ref), ("B", chosen.ref)):
                self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "card": ref}).ok)
                self.assertEqual(digest, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            result = game.act("pilot:A", {"action_id": "choose", "card": chosen.ref})
            self.assertTrue(result.ok, result.summary)
            live = game.state.cards[chosen.object_id]
            self.assertEqual(("battlefield", "A", True), (live.zone, live.controller, live.tapped))
            self.replay(game, load=True)

    def test_port_exact_and_wrong_count(self):
        card = self.db.lookup(PORT, fuzzy=False)
        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        node, = (n for n in ir.faces[0].nodes if CAPABILITY in n.capability_dependencies)
        self.assertIsNone(node.target_schema)
        effect, = node.effects
        self.assertEqual((), scoped_committed_mill_node_capabilities(({**effect, "count": 3},), None, node.mechanics))
        mutation = replace(card, oracle_text=card.oracle_text.replace("Mill four", "Mill three"))
        self.assertNotEqual("exact", compile_card(mutation).status)

    def test_port_capability_withdrawal(self):
        self.assert_requires_capability("f500a8a4-6135-448c-9116-bd2695a72229", CAPABILITY)

    def test_port_untapped_mutation(self):
        from unittest.mock import patch
        from quorune.rules import scoped_committed_mill as owner

        complete = owner.complete_owned_land_mill_choice

        def untapped(*args):
            result = complete(*args)
            return replace(result, prepend_effects=tuple(
                {**effect, "tapped": False} for effect in result.prepend_effects
            ))

        with patch.object(owner, "complete_owned_land_mill_choice", side_effect=untapped) as mutant:
            self.assert_mutation_detected(type(self)("test_port_mills_before_required_choice"))
            self.assertTrue(mutant.called)
