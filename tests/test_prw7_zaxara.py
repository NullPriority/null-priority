"""PRW7: Zaxara, the Exemplary (committed_cast_spell_x_value LKI scalar on spell.cast triggers)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
CARDS = [
    {
        "oracle_id": "prw7-zaxara",
        "name": "Zaxara, the Exemplary",
        "mana_cost": "{1}{B}{G}{U}",
        "cmc": 4.0,
        "type_line": "Legendary Creature — Nightmare Hydra",
        "oracle_text": (
            "Deathtouch\n"
            "{T}: Add two mana of any one color.\n"
            "Whenever you cast a spell with {X} in its mana cost, "
            "create a 0/0 green Hydra creature token, then put X +1/+1 counters on it."
        ),
        "power": "2",
        "toughness": "3",
        "colors": ["B", "G", "U"],
        "color_identity": ["B", "G", "U"],
        "keywords": ["Deathtouch"],
        "layout": "normal",
        "released_at": "2020-04-17",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw7-x-spell",
        "name": "PRW7 X Life Spell",
        "mana_cost": "{X}{G}",
        "cmc": 1.0,
        "type_line": "Sorcery",
        "oracle_text": "You gain X life.",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "layout": "normal",
        "released_at": "2020-04-17",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw7-non-x-spell",
        "name": "PRW7 Non-X Life Spell",
        "mana_cost": "{G}",
        "cmc": 1.0,
        "type_line": "Sorcery",
        "oracle_text": "You gain 1 life.",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "layout": "normal",
        "released_at": "2020-04-17",
        "legalities": {"commander": "legal"},
    },
]


class ZaxaraTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        tmp = Path(cls.temporary.name)
        fixture_path = tmp / "prw7-zaxara.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "source": "PRW7 Zaxara", "cards": CARDS}),
            encoding="utf-8",
        )
        db_path = tmp / "prw7-zaxara.sqlite3"
        build_fixture_database(
            [fixture_path, ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "PRW7 Zaxara",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    def test_prw7_zaxara_compile_validation_and_cast_x_gameplay(self):
        record = self.db.lookup("Zaxara, the Exemplary", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(3, len(programs))
        for program in programs:
            self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])
        trigger = next(p for p in programs if p.event == "spell.cast")
        self.assertIn("trigger.event.normalized_spell_cast", trigger.capability_dependencies)
        self.assertIn("quantity_expression.scalar_effect_amount", trigger.capability_dependencies)

        # Scalar descriptor round-trips and fails closed on invalid fields.
        spec = ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_X_VALUE)
        self.assertEqual(spec, ScalarEffectAmountSpec.from_dict(spec.to_dict()))
        self.assertIn("trigger.event.normalized_spell_cast", spec.referenced_quantity_capabilities)
        for bad in (
            {"origin": ScalarAmountOrigin.CAST_SPELL_X_VALUE, "characteristic": "mana_value"},
            {"origin": ScalarAmountOrigin.CAST_SPELL_X_VALUE, "history_fact": "spells_cast"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ScalarEffectAmountSpec(**bad)

        # X = 3 creates a 3/3 Hydra token; X = 0 creates a 0/0 Hydra that dies to SBAs; non-X does not trigger.
        for label, spell_name, x_value, expected_hydras in (
            ("x3", "PRW7 X Life Spell", 3, 1),
            ("x0", "PRW7 X Life Spell", 0, 0),
            ("non_x", "PRW7 Non-X Life Spell", None, 0),
        ):
            with self.subTest(case=label):
                game = self.session(702_000 + (0 if x_value is None else x_value + 1))
                self.add(game.engine, "Zaxara, the Exemplary")
                spell = self.add(game.engine, spell_name, zone="hand")
                self.prepare(game, mana={"G": 1, "C": 3})
                self.priority(game, "A")
                self.checkpoint(game)
                action = self.action(game, "A", spell)
                payload = {"action_id": action["id"], "pay": "auto"}
                if x_value is not None:
                    payload["x"] = x_value
                result = game.act("pilot:A", payload)
                self.assertTrue(result.ok, result.summary)
                if label == "x3":
                    # Verify LKI: committed_cast_spell_x_value is sealed on the trigger stack item.
                    trig = next(item for item in game.state.stack if item.kind == "triggered_ability")
                    self.assertEqual(3, trig.context.get("committed_cast_spell_x_value"))
                self.resolve(game)
                hydras = [
                    card for card in game.state.cards.values()
                    if card.zone == "battlefield" and card.is_token and "Hydra" in str(game.engine._effective_card_data(card).get("type_line") or "")
                ]
                self.assertEqual(expected_hydras, len(hydras))
                if expected_hydras:
                    self.assertEqual(3, hydras[0].counters.get("+1/+1", 0))
                    self.assertEqual(3, game.engine._numeric_stat(hydras[0].object_id, "power"))
                    self.assertEqual(3, game.engine._numeric_stat(hydras[0].object_id, "toughness"))
                self.replay(game, load=True)
