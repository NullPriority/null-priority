"""Source-qualified replacement witnesses using original independent subjects."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SourceQualifiedDamageDoubleWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "damage-qualification.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903122", "name": "Glassworks Booster",
             "type_line": "Enchantment",
             "oracle_text": "If a creature you control that entered the battlefield this turn would deal damage, it deals double that damage instead."},
            {"oracle_id": "00000000-0000-4000-8000-000000903190", "name": "Hearthglass Chorus",
             "type_line": "Enchantment",
             "oracle_text": "As this enchantment enters, choose a creature type.\nDouble all damage that sources you control of the chosen type would deal."},
            {"oracle_id": "00000000-0000-4000-8000-000000904122", "name": "Wick Tender",
             "type_line": "Creature — Gnome", "power": "1", "toughness": "3",
             "oracle_text": "{1}: This creature deals 1 damage to target player."},
            {"oracle_id": "00000000-0000-4000-8000-000000904190", "name": "Apprentices' Starlight",
             "type_line": "Kindred Instant — Gnome",
             "oracle_text": "Apprentices' Starlight deals 2 damage to target player."},
            {"oracle_id": "00000000-0000-4000-8000-000000905190", "name": "Grove Spark",
             "type_line": "Kindred Instant — Elf", "oracle_text": "Grove Spark deals 2 damage to target player."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "damage-qualification.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Glassworks Witness", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @staticmethod
    def _life(game):
        return game.state.players["D"].life

    def _activation(self, game, actor, source):
        self.priority(game, actor)
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        result = game.act("pilot:" + actor, {"action_id": offer["id"], "targets": ["D"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def _entry_scene(self, seed):
        game = self.session(seed)
        booster = self.add(game.engine, "Glassworks Booster")
        existing = self.add(game.engine, "Wick Tender", ref="EXISTING")
        recent = self.add(game.engine, "Wick Tender", seat="B", zone="graveyard", ref="BORROWED")
        their_recent = self.add(game.engine, "Wick Tender", seat="C", zone="graveyard", ref="FOREIGN")
        self.prepare(game, mana={"C": 3})
        game.state.players["C"].mana_pool["C"] = 1
        for token in (recent, their_recent):
            game.engine.move_card(token.object_id, "battlefield", semantic_events=True, reason="Admit the original public arrival")
        game.engine.change_control(recent.object_id, "A", reason="Distinguish entry controller from damage controller")
        for card in (booster, existing, recent, their_recent):
            self.assert_closed(game, card)
        self.checkpoint(game)
        return game, booster, existing, recent, their_recent

    def test_actual_current_entry_identity_and_current_controller_are_independent(self):
        game, _, old, original, foreign = self._entry_scene(903122)
        starting = self._life(game)
        self._activation(game, "A", old)
        self.assertEqual(starting - 1, self._life(game))
        self._activation(game, "A", original)
        self.assertEqual(starting - 3, self._life(game))
        self._activation(game, "C", foreign)
        self.assertEqual(starting - 4, self._life(game))
        self.replay(game, load=True)

    def test_withholding_committed_entry_information_kills_the_double_mutant(self):
        with patch("quorune.rules.source_qualified_damage_double.current_committed_entry_incarnations", return_value=()):
            with self.assertRaises(AssertionError):
                self.test_actual_current_entry_identity_and_current_controller_are_independent()

    def test_chosen_type_includes_a_noncreature_source_and_rejects_wrong_type(self):
        game = self.session(903190)
        owner = self.add(game.engine, "Hearthglass Chorus")
        right = self.add(game.engine, "Apprentices' Starlight", zone="hand")
        wrong = self.add(game.engine, "Grove Spark", zone="hand")
        foreign = self.add(game.engine, "Apprentices' Starlight", seat="B", zone="hand", ref="FOREIGN-STARLIGHT")
        owner.annotations["chosen_creature_type"] = "gnome"
        for card in (owner, right, wrong, foreign):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2})
        game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)
        start = self._life(game)
        for actor, card, damage in (("A", right, 4), ("A", wrong, 2), ("B", foreign, 2)):
            self.priority(game, actor)
            result = game.act("pilot:" + actor, {"action_id": f"cast:{card.ref}", "targets": ["D"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            start -= damage
            self.assertEqual(start, self._life(game))
        self.replay(game, load=True)

    def test_wrong_factor_choice_scope_and_unknown_field_fail_admission(self):
        game, booster, *_ = self._entry_scene(904122)
        program = next(row for row in game.engine.semantics.programs_for_oracle(booster.oracle_id)
                       if row.event == "damage")
        raw, = program.handlers
        for changed in ({**raw, "condition": {"scope": "everything"}},
                        {**raw, "modification": {"multiplier": 3, "additional": 0}},
                        {**raw, "migration_flag": True}):
            with self.assertRaisesRegex(ValueError, "closed descriptor and multiplier"):
                replace(program, handlers=(changed,))
