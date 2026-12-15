"""A committed Tortoise Mill requires one current own land whenever possible."""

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


TORTOISE = "Blossoming Tortoise"
CAPABILITY = "zone.mill.required_land_from_current_owned_graveyard"


class BlossomingTortoiseTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "blossoming-tortoise-cards.json"]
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
        path = folder / "blossoming-tortoise.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(TORTOISE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_blossoming_tortoise_mills_on_entry_and_attack_before_required_current_graveyard_choice(self):
        for attack in (False, True):
            with self.subTest(attack=attack):
                game = self.session(621080 + int(attack))
                source = self.add(game.engine, TORTOISE, zone="battlefield" if attack else "hand", ref="tortoise-source")
                existing = self.add(game.engine, "Plains", zone="graveyard", ref="tortoise-old-land")
                foreign = self.add(game.engine, "Plains", seat="B", zone="graveyard", ref="tortoise-foreign-land")
                self.assert_closed(game, source)
                if attack:
                    source.acquired_control_turn_count = -1
                self.prepare(game, mana={"C": 2, "G": 2})
                self.checkpoint(game)
                before_library = len(game.state.players["A"].zones["library"])
                if attack:
                    self.attack(game, [(source, "B")])
                else:
                    self.cast_for(game, "A", source)
                    self.resolve_top(game)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                self.assertEqual(before_library - 3, len(game.state.players["A"].zones["library"]))
                public = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                refs = public["legal_refs"]
                self.assertIn(existing.ref, refs)
                self.assertNotIn(foreign.ref, refs)
                self.assertGreaterEqual(len(refs), 4)
                before = authoritative_state_hash(game.state)
                for principal, selection in (("pilot:A", None), ("pilot:A", foreign.ref), ("pilot:B", existing.ref)):
                    result = game.act(principal, {"action_id": "choose", "card": selection})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "card": existing.ref})
                self.assertTrue(result.ok, result.summary)
                live = game.state.cards[existing.object_id]
                self.assertEqual(("battlefield", "A", True), (live.zone, live.controller, live.tapped))
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)

    def test_blossoming_tortoise_kills_wrong_price_optional_choice_and_single_event_mutations(self):
        card = self.db.lookup(TORTOISE, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if CAPABILITY in node.capability_dependencies)
        self.assertEqual(["permanent.enter", "creature.attacks"],
                         [row["event"] for row in trigger.event_condition["event_subscriptions"]])
        self.assertIsNone(trigger.target_schema)
        for old, new in (("mill three", "mill two"), ("then return", "then you may return"),
                         ("enters or attacks", "enters or blocks")):
            mutation = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_card(mutation).status)
        effect, = trigger.effects
        self.assertEqual((), scoped_committed_mill_node_capabilities(({**effect, "count": True},), None, trigger.mechanics))
