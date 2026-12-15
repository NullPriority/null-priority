"""Deadbridge chooses one currently eligible physical graveyard card at resolution."""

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
from quorune.rules.random_graveyard_returns import CREATURE_BRANCH_CAPABILITY, random_graveyard_return_node_capabilities
from scripts.build_test_database import build_fixture_database


CHANT = "Deadbridge Chant"


class DeadbridgeChantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "deadbridge-chant-cards.json"]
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
        path = folder / "deadbridge-chant.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CHANT, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_deadbridge_reselects_after_opponents_response_and_resolves_both_current_graveyard_branches(self):
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests

        cases = (("Grizzly Bears", "battlefield"), ("Plains", "hand"), (None, None))
        for index, (name, destination) in enumerate(cases):
            with self.subTest(destination=destination):
                game = self.session(701200 + index)
                source = self.add(game.engine, CHANT, ref="deadbridge-source")
                foreign = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="deadbridge-foreign")
                survivor = self.add(game.engine, name, zone="graveyard", ref="deadbridge-stays") if name else None
                expelled = self.add(game.engine, "Plains", zone="graveyard", ref="deadbridge-remove")
                spell = self.add(game.engine, "Cremate", seat="B", zone="hand", ref="deadbridge-response")
                for card in (source, spell):
                    self.assert_closed(game, card)
                land = self.add(game.engine, "Swamp", seat="B", ref="deadbridge-response-land")
                ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, "A")
                trigger, = tuple(game.state.stack)
                self.assertEqual((source.object_id, ()), (trigger.source_object_id, tuple(trigger.targets)))

                self.priority(game, "B")
                actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                mana, = (row for row in actions if row.get("mana_ability") and land.ref in row["id"])
                result = game.act("pilot:B", {"action_id": mana["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.cast_for(game, "B", spell, [expelled.ref])
                self.resolve_top(game)
                self.assertEqual("exile", game.state.cards[expelled.object_id].zone)
                self.assertEqual((trigger.ref,), tuple(item.ref for item in game.state.stack))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                if survivor is not None:
                    live = game.state.cards[survivor.object_id]
                    self.assertEqual((destination, "A", False), (live.zone, live.controller, live.tapped))
                else:
                    self.assertFalse(game.state.players["A"].zones["graveyard"])
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)

    def test_deadbridge_kills_prefiltered_and_inverted_branch_mutations(self):
        card = self.db.lookup(CHANT, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertIn(CREATURE_BRANCH_CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        for old, new in (("a card at random", "a creature card at random"),
                         ("If it's a creature card", "If it's a noncreature card")):
            mutation = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_card(mutation).status)
        effect, = trigger.effects
        for selection in ({**effect["selection"], "subject": "creature card"},
                          {**effect["selection"], "schema_version": False}):
            self.assertEqual((), random_graveyard_return_node_capabilities(
                effects=({**effect, "selection": selection},), target_schema=None, mechanic_ids=trigger.mechanics,
            ))
