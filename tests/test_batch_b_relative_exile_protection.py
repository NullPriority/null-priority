"""Original relative-power and exiled-color entry witnesses for the pending family."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import protection_specs
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class GreaterPowerExileProtectionWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "greater-power-protection.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903168", "name": "Tidewatch Oathkeeper",
             "type_line": "Legendary Creature — Human Knight", "power": "3", "toughness": "4",
             "oracle_text": "Haste\nWhen Tidewatch Oathkeeper enters, exile target creature an opponent controls with greater power. Legendary creatures you control gain protection from each of that creature's colors until end of turn."},
            {"oracle_id": "00000000-0000-4000-8000-000000904168", "name": "Crimson Azure Giant",
             "type_line": "Creature — Giant", "power": "5", "toughness": "5", "colors": ["U", "R"], "color_identity": ["U", "R"]},
            {"oracle_id": "00000000-0000-4000-8000-000000905168", "name": "Small Granite Guard",
             "type_line": "Creature — Golem", "power": "2", "toughness": "2"},
            {"oracle_id": "00000000-0000-4000-8000-000000906168", "name": "Tidewatch Captain",
             "type_line": "Legendary Creature — Human Soldier", "power": "2", "toughness": "2"},
            {"oracle_id": "00000000-0000-4000-8000-000000907168", "name": "Verdant Change",
             "type_line": "Instant", "oracle_text": "Target creature becomes green until end of turn."},
            {"oracle_id": "00000000-0000-4000-8000-000000908168", "name": "Colorless Colossus",
             "type_line": "Artifact Creature — Golem", "power": "6", "toughness": "6"},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "greater-power-protection.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Last battlefield colors", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @staticmethod
    def _protection(game, card):
        return {spec.quality for spec in protection_specs(game.engine._effective_ability_fragments(game.state.cards[card.object_id]))}

    def test_only_a_larger_opponent_creature_is_legal_and_colors_reach_current_legends(self):
        game = self.session(903168)
        source = self.add(game.engine, "Tidewatch Oathkeeper", zone="hand")
        legend = self.add(game.engine, "Tidewatch Captain")
        ordinary = self.add(game.engine, "Small Granite Guard", ref="OWN-NONLEGEND")
        target = self.add(game.engine, "Crimson Azure Giant", seat="B")
        too_small = self.add(game.engine, "Small Granite Guard", seat="C")
        own_big = self.add(game.engine, "Crimson Azure Giant", ref="OWN-BIG")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.until(game, lambda session: session.state.pending_decision.kind == "semantic.target")
        before = authoritative_state_hash(game.state)
        for invalid in (too_small, own_big):
            result = game.act("pilot:A", {"action_id": "choose", "targets": [invalid.ref]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        for card in (source, legend):
            self.assertTrue({"R", "U"}.issubset(self._protection(game, card)))
        self.assertFalse(self._protection(game, ordinary))
        self.replay(game, load=True)

    def test_target_revalidation_uses_source_power_immediately_before_departure(self):
        game = self.session(904168)
        source = self.add(game.engine, "Tidewatch Oathkeeper", zone="hand")
        target = self.add(game.engine, "Crimson Azure Giant", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.until(game, lambda session: session.state.pending_decision.kind == "semantic.target")
        self.target(game, "A", [target.ref])
        game.state.cards[source.object_id].counters["+1/+1"] = 3
        game.engine.move_card(source.object_id, "graveyard", reason="Retain the source's larger last-known power")
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.replay(game, load=True)

    def test_relative_predicate_and_complete_two_part_result_are_required(self):
        game = self.session(905168)
        source = self.add(game.engine, "Tidewatch Oathkeeper")
        self.assert_closed(game, source)
        program = next(p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                       if p.event.startswith("permanent.enter"))
        first, second = program.effects
        variants = (
            replace(program, target_schema={**program.target_schema, "predicate": "power_less_than_source"}),
            replace(program, effects=({**first, "schema_version": True}, second)),
            replace(program, effects=(first,)),
            replace(program, coverage=tuple(value for value in program.coverage
                                           if value != "current_ability_fragment_required")),
        )
        for variant in variants:
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)

    def test_current_battlefield_colors_not_printed_exile_colors_drive_protection(self):
        game = self.session(906168)
        source = self.add(game.engine, "Tidewatch Oathkeeper", zone="hand")
        change = self.add(game.engine, "Verdant Change", zone="hand")
        target = self.add(game.engine, "Crimson Azure Giant", seat="B")
        self.assert_closed(game, source)
        self.assert_closed(game, change)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.until(game, lambda session: session.state.pending_decision.kind == "semantic.target")
        self.target(game, "A", [target.ref])
        self.cast(game, "A", change, [target.ref])
        self.assertIsNone(self.resolve_top(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.assertEqual({"G"}, self._protection(game, source))
        self.replay(game, load=True)

    def test_colorless_target_does_not_grant_a_protection_quality(self):
        game = self.session(907168)
        source = self.add(game.engine, "Tidewatch Oathkeeper", zone="hand")
        target = self.add(game.engine, "Colorless Colossus", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.until(game, lambda session: session.state.pending_decision.kind == "semantic.target")
        self.target(game, "A", [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.assertFalse(self._protection(game, source))
        self.replay(game, load=True)
