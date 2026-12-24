"""Each committed creature hit produces its own quest placement and draw check."""

import scenario_protocol_fixture as scenario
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
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.level_up_granted_attack import FIELD, QUEST_CAPABILITY, node_capabilities
from scripts.build_test_database import build_fixture_database


ASCENSION = "Waterbender Ascension"


class WaterbenderAscensionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "waterbender-ascension-cards.json"]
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
        path = folder / "waterbender-ascension.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ASCENSION, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_waterbender_ascension_new_counter_enables_its_own_draw_and_two_hits_stay_separate(self):
        game = self.session(608226)
        source = self.add(game.engine, ASCENSION, ref="waterbender-source")
        source.counters["quest"] = 2
        attackers = [self.add(game.engine, "Grizzly Bears", ref=f"waterbender-attacker-{index}") for index in range(2)]
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(attacker, "B") for attacker in attackers])
        self.until(game, lambda current: self.trigger_count(current, source) == 2)
        self.assertEqual(36, game.state.players["B"].life)
        self.assertEqual(2, game.state.cards[source.object_id].counters["quest"])
        old_hand = len(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual(3, game.state.cards[source.object_id].counters["quest"])
        self.assertEqual(old_hand, len(game.state.players["A"].zones["hand"]))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(4, game.state.cards[source.object_id].counters["quest"])
        self.assertEqual(old_hand + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_waterbender_ascension_kills_grouping_threshold_and_order_mutations(self):
        card = self.db.lookup(ASCENSION, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if QUEST_CAPABILITY in node.capability_dependencies)
        for old, new in (("a creature you control deals", "one or more creatures you control deal"),
                         ("four or more", "three or more"), ("quest counter on", "charge counter on")):
            changed = compile_card(replace(card, oracle_text=card.oracle_text.replace(old, new)))
            self.assertFalse(any(QUEST_CAPABILITY in node.capability_dependencies for face in changed.faces for node in face.nodes))
        first, draw = trigger.effects
        self.assertEqual((), node_capabilities((draw, first), None, trigger.mechanics))
        altered = {**draw, FIELD: {**draw[FIELD], "threshold": 3}}
        self.assertEqual((), node_capabilities((first, altered), None, trigger.mechanics))
