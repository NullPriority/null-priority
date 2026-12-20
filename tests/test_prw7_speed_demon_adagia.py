"""PRW7: The Speed Demon (controller_speed scalar) and Adagia, Windswept Bastion (legendary copy exception v11)."""
from quorune.rules.capabilities import read_capability_registry_document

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
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.player_speed_model import SPEED_CAPABILITY, SPEED_KEY
from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
from quorune.token_copy_recipes import (
    LEGENDARY_COPY_EXCEPTION_VERSION,
    TokenCopyExceptionSpec,
    TokenCopyRecipeError,
)
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
CARDS = [
    {
        "oracle_id": "prw7-speed-demon",
        "name": "The Speed Demon",
        "mana_cost": "{3}{B}{B}",
        "cmc": 5.0,
        "type_line": "Legendary Creature — Demon",
        "oracle_text": (
            "Flying, trample\n"
            "Start your engines! (If you have no speed, it starts at 1. "
            "It increases once on each of your turns when an opponent loses life. Max speed is 4.)\n"
            "At the beginning of your end step, you draw X cards and lose X life, where X is your speed."
        ),
        "power": "5",
        "toughness": "5",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Flying", "Trample", "Start your engines!"],
        "layout": "normal",
        "released_at": "2025-02-14",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw7-adagia",
        "name": "Adagia, Windswept Bastion",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Land — Planet",
        "oracle_text": (
            "This land enters tapped.\n"
            "{T}: Add {W}.\n"
            "Station (Tap another creature you control: Put charge counters equal to its power on this Planet. "
            "Station only as a sorcery.)\n"
            "12+ | {3}{W}, {T}: Create a token that's a copy of target artifact or enchantment you control, "
            "except it's legendary. Activate only as a sorcery."
        ),
        "colors": [],
        "color_identity": ["W"],
        "keywords": ["Station"],
        "layout": "normal",
        "released_at": "2025-08-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw7-plain-artifact",
        "name": "PRW7 Plain Artifact",
        "mana_cost": "{1}",
        "cmc": 1.0,
        "type_line": "Artifact",
        "oracle_text": "",
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "layout": "normal",
        "released_at": "2025-08-01",
        "legalities": {"commander": "legal"},
    },
]


class SpeedDemonAndAdagiaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        tmp = Path(cls.temporary.name)
        fixture_path = tmp / "prw7-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "source": "PRW7 Speed Demon and Adagia", "cards": CARDS}),
            encoding="utf-8",
        )
        db_path = tmp / "prw7.sqlite3"
        build_fixture_database(
            [fixture_path, ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "PRW7 Speed Demon and Adagia",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    def test_prw7_speed_demon_compile_validation_and_end_step_scaling(self):
        record = self.db.lookup("The Speed Demon", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(3, len(programs))
        for program in programs:
            self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])
        end_step = next(p for p in programs if p.event == "step.begin")
        self.assertIn(SPEED_CAPABILITY, end_step.capability_dependencies)

        # Fail-closed when variant.speed.player is demoted.
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == SPEED_CAPABILITY:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        blocked = compile_oracle_card(record, capability_registry=demoted, capability_profile=PROFILE)
        self.assertNotEqual("exact", blocked.status)

        # Scalar descriptor rejects invalid characteristic/history combinations.
        spec = ScalarEffectAmountSpec(ScalarAmountOrigin.CONTROLLER_SPEED)
        self.assertEqual(spec, ScalarEffectAmountSpec.from_dict(spec.to_dict()))
        self.assertIn(SPEED_CAPABILITY, spec.referenced_quantity_capabilities)
        for bad in (
            {"origin": ScalarAmountOrigin.CONTROLLER_SPEED, "characteristic": "power"},
            {"origin": ScalarAmountOrigin.CONTROLLER_SPEED, "history_fact": "cards_drawn"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ScalarEffectAmountSpec(**bad)

        # Runtime end-step scaling via real end_step transition:
        # Start your engines! sets speed to 1 automatically; overriding to 4 scales to 4.
        for preset_speed, expected in ((None, 1), (4, 4)):
            with self.subTest(preset_speed=preset_speed):
                game = self.session(701_000 + (0 if preset_speed is None else preset_speed))
                demon = self.add(game.engine, "The Speed Demon")
                self.assertEqual("battlefield", demon.zone)
                self.prepare(game)
                if preset_speed is not None:
                    game.state.players["A"].stats[SPEED_KEY] = preset_speed
                else:
                    game.state.players["A"].stats.pop(SPEED_KEY, None)
                self.checkpoint(game)
                self.until(game, lambda current: (current.state.phase, current.state.step) == ("ending", "end_step"))
                hand_before = len(game.state.players["A"].zones["hand"])
                life_before = game.state.players["A"].life
                self.assertEqual(expected, game.state.players["A"].stats.get(SPEED_KEY))
                self.resolve(game)
                self.assertEqual(hand_before + expected, len(game.state.players["A"].zones["hand"]))
                self.assertEqual(life_before - expected, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_prw7_adagia_compile_validation_and_legendary_copy_gameplay(self):
        record = self.db.lookup("Adagia, Windswept Bastion", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(5, len(programs))
        for program in programs:
            self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])

        # TokenCopyExceptionSpec v11 round-trips and fails closed on extra fields.
        valid = TokenCopyExceptionSpec(
            schema_version=LEGENDARY_COPY_EXCEPTION_VERSION,
            add_supertypes=("legendary",),
        )
        wire = valid.to_dict()
        self.assertEqual(["legendary"], wire["add_supertypes"])
        self.assertEqual(valid, TokenCopyExceptionSpec.from_dict(wire))
        for bad_kwargs in (
            {"add_supertypes": ()},
            {"add_supertypes": ("snow",)},
            {"add_supertypes": ("legendary", "snow")},
            {"remove_legendary": True},
            {"name": "Other"},
            {"add_card_types": ("creature",)},
            {"add_keywords": ("Haste",)},
            {"add_colors": ("W",)},
            {"power": 1, "toughness": 1},
        ):
            kwargs = {
                "schema_version": LEGENDARY_COPY_EXCEPTION_VERSION,
                "add_supertypes": ("legendary",),
                **bad_kwargs,
            }
            with self.subTest(bad_kwargs=bad_kwargs), self.assertRaises(TokenCopyRecipeError):
                TokenCopyExceptionSpec(**kwargs)
        with self.assertRaises(TokenCopyRecipeError):
            TokenCopyExceptionSpec.from_dict({k: v for k, v in wire.items() if k != "add_supertypes"})

        # Real gameplay: station Adagia to 12+, copy non-legendary artifact as legendary token, replay.
        game = self.session(701_100)
        adagia = self.add(game.engine, "Adagia, Windswept Bastion")
        artifact = self.add(game.engine, "PRW7 Plain Artifact")
        adagia.counters["charge"] = 12
        adagia.tapped = False
        self.prepare(game, mana={"C": 3, "W": 1})
        self.priority(game, "A")
        self.checkpoint(game)
        actions = [
            row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row.get("source") == adagia.ref and row.get("mana_ability") is not True
            and row.get("target_schema") is not None
        ]
        self.assertEqual(1, len(actions), actions)
        result = game.act("pilot:A", {"action_id": actions[0]["id"], "targets": [artifact.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve(game)
        tokens = [
            card for card in game.state.cards.values()
            if card.zone == "battlefield" and card.is_token and card.oracle_id == artifact.oracle_id
        ]
        self.assertEqual(1, len(tokens))
        _types, _subtypes, supertypes = game.engine._effective_type_parts(tokens[0])
        self.assertIn("legendary", supertypes)
        self.assertIn("artifact", _types)
        self.replay(game, load=True)
