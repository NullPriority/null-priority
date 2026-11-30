"""Native loyalty return with simultaneous noncopiable color and subtype."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.reanimation_entry_subtype import COLORED_CAPABILITY, COLOR_FIELD
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

NAME = "Liliana, Death's Majesty"
PROFILE = "commander_review"


class LoyaltyReanimationCharacteristicsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "loyalty-reanimation.sqlite3"
        build_fixture_database(ROOT / "tests/fixtures/loyalty-reanimation-characteristics-cards.json", database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Loyalty return", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_colored_return_requires_its_fixed_activating_controller_target_and_price(self):
        record = self.db.lookup(NAME, fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [row for row in semantics.programs_for_oracle(record.oracle_id)
                    if COLORED_CAPABILITY in row.capability_dependencies]
        self.assertEqual("you", program.target_schema["owner_relation"])
        self.assertEqual(-3, program.cost_schema["loyalty_delta"])
        for altered in (
            replace(program, target_schema={**program.target_schema, "owner_relation": "any"}),
            replace(program, effects=({**program.effects[0], COLOR_FIELD: "U"},)),
            replace(program, cost_schema={**program.cost_schema, "loyalty_delta": -2}),
        ):
            result = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)

    def test_omitting_the_complete_colored_return_restores_material_oracle(self):
        card = self.db.lookup(NAME, fuzzy=False)
        with patch("quorune.compiler.activation_paid_sacrifice_results.fixed_loyalty_spell_result",
                   return_value=None):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertTrue(ir.material_residuals)

    def test_actual_loyalty_return_applies_both_layers_before_zombie_entry_and_expires_on_blink(self):
        for prohibited in (False, True):
            with self.subTest(prohibited=prohibited):
                game = self.session(193000 + prohibited)
                walker = self.add(game.engine, NAME)
                walker.counters["loyalty"] = 3
                returning = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="own-bear")
                opponents = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="other-bear")
                witness = self.add(game.engine, "Wayward Servant")
                flicker = self.add(game.engine, "Ephemerate", zone="hand")
                if prohibited:
                    cage = self.add(game.engine, "Grafdigger's Cage", seat="C")
                    self.assert_closed(game, cage)
                game.state.config.semantic_policy = "trusted_only"
                self.assert_closed(game, walker)
                self.assert_closed(game, witness)
                self.prepare(game, mana={"W": 1})
                self.checkpoint(game)
                old_life = {seat: player.life for seat, player in game.state.players.items()}

                ability, = [candidate for candidate in game.engine._activated_abilities(walker)
                            if candidate.loyalty_delta == -3]
                action_id = f"activate:{walker.ref}:{ability.ability_id}"
                self.priority(game, "A")
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertIn(action_id, {option["id"] for option in options})
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:A", {"action_id": action_id, "targets": [opponents.ref], "pay": "auto"})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                paid = game.act("pilot:A", {"action_id": action_id, "targets": [returning.ref], "pay": "auto"})
                self.assertTrue(paid.ok, paid.summary)
                self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                entered = game.state.cards[returning.object_id]
                if prohibited:
                    self.assertEqual("graveyard", entered.zone)
                    self.assertEqual(old_life, {seat: player.life for seat, player in game.state.players.items()})
                else:
                    self.assertEqual(("battlefield", False), (entered.zone, entered.tapped))
                    effective = game.engine._effective_card_data(entered)
                    self.assertEqual({"B", "G"}, set(effective["colors"]))
                    self.assertEqual({"bear", "zombie"}, game.engine._type_parts(effective["type_line"])[1])
                    copiable = game.engine._copyable_characteristics(entered)
                    self.assertEqual({"G"}, set(copiable["colors"]))
                    self.assertEqual({"bear"}, game.engine._type_parts(copiable["type_line"])[1])
                    life = {"A": old_life["A"] + 1, **{seat: old_life[seat] - 1 for seat in ("B", "C", "D")}}
                    self.assertEqual(life, {seat: player.life for seat, player in game.state.players.items()})
                    prior = entered.logical_object_id
                    game = self.replay(game, load=True)
                    self.cast_for(game, "A", flicker, [entered.ref])
                    self.assertIsNone(self.resolve(game))
                    again = game.state.cards[returning.object_id]
                    self.assertNotEqual(prior, again.logical_object_id)
                    self.assertEqual("battlefield", again.zone)
                    effective = game.engine._effective_card_data(again)
                    self.assertEqual({"G"}, set(effective["colors"]))
                    self.assertEqual({"bear"}, game.engine._type_parts(effective["type_line"])[1])
                    self.assertEqual(life, {seat: player.life for seat, player in game.state.players.items()})
                self.replay(game, load=True)
