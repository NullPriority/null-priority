"""Normal initiative and upkeep witnesses for a bounded non-targeted untap."""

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
from quorune.dungeon_catalog import DungeonId
from quorune.dungeon_progress import DungeonJourney
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.upkeep_dungeon_creature_untap import CAPABILITY, FIELD, upkeep_dungeon_untap_node_capabilities
from scripts.build_test_database import build_fixture_database


ADVENTURER = "White Plume Adventurer"


class WhitePlumeAdventurerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "white-plume-adventurer-cards.json"]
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
        path = folder / "white-plume.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ADVENTURER, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_white_plume_enters_and_takes_initiative_through_the_existing_trigger(self):
        game = self.session(612923)
        source = self.add(game.engine, ADVENTURER, zone="hand", ref="plume-spell")
        lands = [self.add(game.engine, "Plains", ref=f"plume-payment-{i}") for i in range(3)]
        scenario.prepare_checkpoint(self, game, source)
        for land in lands:
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            mana, = (row for row in actions if row.get("mana_ability") and land.ref in row["id"])
            result = game.act("pilot:A", {"action_id": mana["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        trigger, = tuple(game.state.stack)
        self.assertEqual((source.object_id, "A"), (trigger.source_object_id, trigger.controller))
        self.resolve_top(game)
        self.assertEqual("A", game.state.initiative)
        self.replay(game, load=True)

    def test_white_plume_opponent_upkeep_resolves_exactly_one_or_all_current_controlled_creatures(self):
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests

        for completed in (False, True):
            with self.subTest(completed=completed):
                game = self.session(612924 + int(completed))
                source = self.add(game.engine, ADVENTURER, ref="plume-source")
                tapped = self.add(game.engine, "Grizzly Bears", ref="plume-tapped")
                ready = self.add(game.engine, "Grizzly Bears", ref="plume-ready")
                enemy = self.add(game.engine, "Grizzly Bears", seat="D", ref="plume-enemy")
                land = self.add(game.engine, "Plains", ref="plume-land")
                source.tapped = tapped.tapped = enemy.tapped = land.tapped = True
                if completed:
                    game.state.players["A"].dungeon_journey = DungeonJourney(
                        completed=1, completed_by_dungeon=((DungeonId.LOST_MINE, 1),),
                    )
                self.assert_closed(game, source)
                ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, "C")
                trigger, = tuple(game.state.stack)
                self.assertEqual(("A", "C", ()), (trigger.controller, trigger.context["player"], tuple(trigger.targets)))
                game = self.replay(game, load=True)
                decision = self.resolve(game)
                if completed:
                    self.assertIsNone(decision)
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                    self.assertFalse(game.state.cards[tapped.object_id].tapped)
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                    public = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                    self.assertEqual({source.ref, tapped.ref, ready.ref}, set(public["legal_refs"]))
                    before = authoritative_state_hash(game.state)
                    for pilot, refs in (("A", []), ("A", [enemy.ref]), ("C", [tapped.ref])):
                        self.assertFalse(game.act(f"pilot:{pilot}", {"action_id": "choose", "objects": refs}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose", "objects": [tapped.ref]})
                    self.assertTrue(result.ok, result.summary)
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                    self.assertFalse(game.state.cards[tapped.object_id].tapped)
                self.assertTrue(game.state.cards[enemy.object_id].tapped)
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.replay(game, load=True)

    def test_white_plume_does_not_trigger_at_own_upkeep_and_kills_altered_branch_mutations(self):
        game = self.session(612926)
        source = self.add(game.engine, ADVENTURER, ref="plume-mutation-source")
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests

        ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, "A")
        self.assertEqual(0, self.trigger_count(game, source))

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        card = self.db.lookup(ADVENTURER, fuzzy=False)
        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        for old, new in (("untap a creature", "untap up to one creature"),
                         ("If you've completed a dungeon", "If an opponent has completed a dungeon")):
            self.assertNotEqual("exact", compile_card(replace(card, oracle_text=card.oracle_text.replace(old, new))).status)
        effect, = trigger.effects
        for mutated in ({**effect, FIELD: True}, {**effect, "player": "$context.player"}):
            self.assertEqual((), upkeep_dungeon_untap_node_capabilities((mutated,), None, trigger.mechanics))
