"""CR 400.7d: Hired Hexblade and Jaded Sell-Sword read sealed Treasure-paid entry facts."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_token_production import gold_token_effect, treasure_token_effect
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.mana_pool_payment import PoolManaUnit
from quorune.source_entry_cast_information import (
    PAID_TREASURE_CONDITION_MECHANIC,
    SOURCE_ENTRY_CAST_CAPABILITY,
    source_entry_cast_condition,
    validate_source_entry_cast_condition,
)
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
TREASURE_R = PoolManaUnit("R", treasure=True).key
TREASURE_B = PoolManaUnit("B", treasure=True).key
TREASURE_CAP = "trigger.condition.cast_paid_with_treasure_mana"

CARDS = [
    {
        "oracle_id": "prw4-hired-hexblade",
        "name": "Hired Hexblade",
        "mana_cost": "{1}{B}",
        "cmc": 2.0,
        "type_line": "Creature — Elf Warlock",
        "oracle_text": (
            "When this creature enters, if mana from a Treasure was spent to cast it, "
            "you draw a card and you lose 1 life."
        ),
        "power": "2",
        "toughness": "2",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "layout": "normal",
        "released_at": "2021-07-23",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "prw4-jaded-sell-sword",
        "name": "Jaded Sell-Sword",
        "mana_cost": "{3}{R}",
        "cmc": 4.0,
        "type_line": "Creature — Dragon Warrior",
        "oracle_text": (
            "When this creature enters, if mana from a Treasure was spent to cast it, "
            "it gains first strike and haste until end of turn."
        ),
        "power": "4",
        "toughness": "3",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "layout": "normal",
        "released_at": "2021-07-23",
        "legalities": {"commander": "legal"},
    },
]


class TreasureEntryCardTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        tmp = Path(cls.temporary.name)
        fixture_path = tmp / "prw4-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "source": "PRW4 Treasure entry cards", "cards": CARDS}),
            encoding="utf-8",
        )
        database = tmp / "prw4.sqlite3"
        build_fixture_database(
            [
                fixture_path,
                ROOT / "tests/fixtures/rain-of-riches-cards.json",
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "PRW4 Treasure Entry",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _token(self, game, *, seat="A", gold=False):
        effect = gold_token_effect() if gold else treasure_token_effect(1)
        ref, = game.engine.create_token(seat, name=effect["name"], characteristics=effect["characteristics"])
        return game.engine._resolve_object(seat, ref, zones={"battlefield"})

    def _produce(self, game, source, color, *, seat="A"):
        self.priority(game, seat)
        action, = [
            row for row in game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row.get("source") == source.ref and row.get("mana_ability") is True
        ]
        result = game.act(f"pilot:{seat}", {"action_id": action["id"], "mana_output": {color: 1}})
        self.assertTrue(result.ok, result.summary)

    def _pay(self, game, card, pool, *, seat="A"):
        self.priority(game, seat)
        offer = self.action(game, seat, card)
        allocation = {PoolManaUnit(key).key if len(key) == 1 else key: count for key, count in pool.items()}
        result = game.act(f"pilot:{seat}", {"action_id": offer["id"], "pay": "manual", "mana_pool_payment": allocation})
        self.assertTrue(result.ok, result.summary)

    def test_prw4_exact_compilation_admission_and_fail_closed_boundaries(self):
        for name in ("Hired Hexblade", "Jaded Sell-Sword"):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(
                    self.db, record, capability_registry=self.registry,
                    capability_profile=PROFILE, trust_level="trusted",
                )
                self.assertEqual(1, len(programs))
                program = programs[0]
                self.assertIn(TREASURE_CAP, program.capability_dependencies)
                self.assertIn(SOURCE_ENTRY_CAST_CAPABILITY, program.capability_dependencies)
                self.assertIn(PAID_TREASURE_CONDITION_MECHANIC, program.coverage)

                # Fail-closed when required capabilities are demoted or undeclared.
                for cap in (TREASURE_CAP, SOURCE_ENTRY_CAST_CAPABILITY):
                    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                    for entry in raw["capabilities"]:
                        if entry["id"] == cap:
                            entry["status"] = "implemented"
                    demoted = CapabilityRegistry(raw)
                    demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
                    blocked = compile_oracle_card(record, capability_registry=demoted, capability_profile=PROFILE)
                    self.assertNotEqual("exact", blocked.status)

                stripped = replace(
                    program,
                    coverage=tuple(c for c in program.coverage if c != PAID_TREASURE_CONDITION_MECHANIC),
                )
                bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(bound["strict"])

        # Condition validation rejects malformed combinations.
        valid = source_entry_cast_condition(any_caster=True, paid_treasure=True)
        validate_source_entry_cast_condition(valid)
        for bad in (
            {**valid, "paid_treasure": False},
            {**valid, "paid_treasure": 1},
            {k: v for k, v in valid.items() if k != "caster"},
            {**valid, "spent_color": "R"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_source_entry_cast_condition(bad)

    def test_prw4_hired_hexblade_draws_and_loses_life_only_for_treasure_mana(self):
        game = self.session(9004101)
        treasure = self._token(game)
        gold = self._token(game, gold=True)
        paid = self.add(game.engine, "Hired Hexblade", seat="A", zone="hand", ref="hex-paid")
        unpaid = self.add(game.engine, "Hired Hexblade", seat="A", zone="hand", ref="hex-unpaid")
        self.add(game.engine, "Generic Bound Plains", seat="A", zone="library", ref="hex-lib-1")
        self.assert_closed(game, paid)
        self.prepare(game, actor="A", active="A", mana={"B": 2, "C": 1})
        self.checkpoint(game)

        # Positive: Treasure mana triggers draw 1 + lose 1 life.
        hand_before = len(game.state.players["A"].zones["hand"])
        self._produce(game, treasure, "B")
        self._pay(game, paid, {TREASURE_B: 1, "C": 1})
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[paid.object_id].zone)
        self.assertEqual(39, game.state.players["A"].life)
        self.assertEqual(hand_before, len(game.state.players["A"].zones["hand"]))  # -1 cast +1 draw

        # Negative: Gold mana does NOT trigger draw or life loss.
        self._produce(game, gold, "B")
        self._pay(game, unpaid, {"B": 2})
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[unpaid.object_id].zone)
        self.assertEqual(39, game.state.players["A"].life)
        self.assertEqual(hand_before - 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_prw4_jaded_sell_sword_gains_keywords_only_for_treasure_mana(self):
        game = self.session(9004102)
        treasure = self._token(game)
        paid = self.add(game.engine, "Jaded Sell-Sword", seat="A", zone="hand", ref="sell-paid")
        unpaid = self.add(game.engine, "Jaded Sell-Sword", seat="A", zone="hand", ref="sell-unpaid")
        self.assert_closed(game, paid)
        self.prepare(game, actor="A", active="A", mana={"R": 1, "C": 6})
        self.checkpoint(game)

        # Positive: Treasure mana grants First Strike and Haste until EOT.
        self._produce(game, treasure, "R")
        self._pay(game, paid, {TREASURE_R: 1, "C": 3})
        self.resolve(game)
        paid_kws = {k.casefold() for k in game.engine._effective_card_data(game.state.cards[paid.object_id])["keywords"]}
        self.assertTrue({"first strike", "haste"}.issubset(paid_kws), paid_kws)

        # Negative: Ordinary mana grants neither keyword.
        self._pay(game, unpaid, {"R": 1, "C": 3})
        self.resolve(game)
        unpaid_kws = {k.casefold() for k in game.engine._effective_card_data(game.state.cards[unpaid.object_id])["keywords"]}
        self.assertFalse(unpaid_kws & {"first strike", "haste"}, unpaid_kws)
        self.replay(game, load=True)
