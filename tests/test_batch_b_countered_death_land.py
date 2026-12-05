"""Original death-LKI and private land-entry witnesses for the pending family."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CounteredDeathLandWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "countered-death-land.json"
        common = {"layout": "normal", "released_at": "2026-01-01",
                  "legalities": {"commander": "legal"}, "colors": [], "color_identity": [],
                  "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903153", "name": "Marshyard Cultivator",
             "type_line": "Artifact Creature — Scarecrow", "power": "2", "toughness": "4",
             "oracle_text": "Whenever a creature with a -1/-1 counter on it dies, you may put a land card from your hand or graveyard onto the battlefield tapped."},
            {"oracle_id": "00000000-0000-4000-8000-000000904153", "name": "Marshyard Beast",
             "type_line": "Creature — Beast", "power": "3", "toughness": "3"},
            {"oracle_id": "00000000-0000-4000-8000-000000905153", "name": "Mistbound Field",
             "type_line": "Land", "mana_cost": "", "cmc": 0},
            {"oracle_id": "00000000-0000-4000-8000-000000906153", "name": "Marshyard Removal",
             "type_line": "Instant", "oracle_text": "Destroy target creature."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "countered-death-land.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Death LKI", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_other_players_countered_death_offers_private_hand_land_and_replays(self):
        game = self.session(903153)
        source = self.add(game.engine, "Marshyard Cultivator")
        dying = self.add(game.engine, "Marshyard Beast", seat="B")
        hand_land = self.add(game.engine, "Mistbound Field", zone="hand", ref="PRIVATE-LAND")
        grave_land = self.add(game.engine, "Mistbound Field", zone="graveyard", ref="PUBLIC-LAND")
        foreign = self.add(game.engine, "Mistbound Field", seat="B", zone="graveyard", ref="FOREIGN-LAND")
        nonland = self.add(game.engine, "Marshyard Beast", zone="hand", ref="PRIVATE-NONLAND")
        dying.counters["-1/-1"] = 1
        self.assert_closed(game, source)
        removal = self.add(game.engine, "Marshyard Removal", zone="hand")
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self.cast(game, "A", removal, [dying.ref])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(hand_land.ref, packet)
            self.assertNotIn(nonland.ref, packet)
        before = authoritative_state_hash(game.state)
        for card in (foreign, nonland):
            result = game.act("pilot:A", {"action_id": "choose", "card": card.ref})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "card": hand_land.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("battlefield", True),
                         (game.state.cards[hand_land.object_id].zone, game.state.cards[hand_land.object_id].tapped))
        self.assertEqual("graveyard", game.state.cards[grave_land.object_id].zone)
        self.replay(game, load=True)

    def test_counter_qualification_and_choice_instruction_are_required_for_admission(self):
        game = self.session(904153)
        source = self.add(game.engine, "Marshyard Cultivator")
        self.assert_closed(game, source)
        program = next(p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                       if p.event == "creature.dies")
        effect, = program.effects
        for variant in (replace(program, event_condition=None),
                        replace(program, effects=({**effect, "schema_version": True},)),
                        replace(program, effects=({**effect, "player": "$context.owner"},)),
                        replace(program, coverage=tuple(value for value in program.coverage
                                                        if value != "current_ability_fragment_required"))):
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry,
                                                   profile="commander_review")
            self.assertFalse(binding["strict"], binding)

    def test_dying_source_uses_its_last_known_counter_and_can_choose_graveyard_land(self):
        game = self.session(905153)
        source = self.add(game.engine, "Marshyard Cultivator")
        land = self.add(game.engine, "Mistbound Field", zone="graveyard", ref="OWN-GRAVE-LAND")
        source.counters["-1/-1"] = 1
        self.assert_closed(game, source)
        removal = self.add(game.engine, "Marshyard Removal", zone="hand")
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self.cast(game, "A", removal, [source.ref])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "card": land.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("battlefield", True),
                         (game.state.cards[land.object_id].zone, game.state.cards[land.object_id].tapped))
        self.replay(game, load=True)

    def test_uncountered_death_produces_no_land_choice(self):
        game = self.session(906153)
        source = self.add(game.engine, "Marshyard Cultivator")
        dying = self.add(game.engine, "Marshyard Beast", seat="B")
        land = self.add(game.engine, "Mistbound Field", zone="hand", ref="PRIVATE-LAND")
        self.assert_closed(game, source)
        removal = self.add(game.engine, "Marshyard Removal", zone="hand")
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self.cast(game, "A", removal, [dying.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual("hand", game.state.cards[land.object_id].zone)
