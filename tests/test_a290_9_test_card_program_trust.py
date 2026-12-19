from __future__ import annotations
from types import SimpleNamespace
import unittest
from common import DB_PATH
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry


def _bolt() -> CardRecord:
    return CardRecord(
        oracle_id="00000000-0000-4000-8000-00000000b017",
        name="Lightning Bolt",
        mana_cost="{R}",
        mana_value=1.0,
        type_line="Instant",
        oracle_text="Lightning Bolt deals 3 damage to any target.",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("R",),
        color_identity=("R",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="1993-08-05",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class CardProgramTrustTests(unittest.TestCase):
    def test_subgame_text_blocks_strict_binding_and_invalidates_old_source(self):
        from dataclasses import replace
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.validation import program_source_is_current

        profile = "commander_duel"
        registry = SemanticRegistry(include_builtin_packs=False)

        def assess(record):
            program = compile_best_available_card_program(
                self.db, record, semantic_registry=registry,
                capability_registry=self.capabilities, capability_profile=profile,
            )
            binding = bind_card_program_runtime(
                program, capability_registry=self.capabilities, profile=profile,
            )
            return program, binding

        control = _bolt()
        baseline, positive = assess(control)
        self.assertTrue(positive["strict_capability_ready"], positive["blockers"])
        self.assertTrue(baseline.abilities)
        # Keep Oracle identity and rulings fixed. A previously accepted damage
        # clause cannot stand in for the unsupported instruction on a new source.
        catalog = SimpleNamespace(by_oracle_id=lambda key: control, rulings=self.db.rulings)
        ability = baseline.abilities[0]
        self.assertTrue(program_source_is_current(catalog, ability))
        instruction = "Players play a Magic subgame, using their libraries as their decks."
        for text in (instruction, control.oracle_text + "\n" + instruction,
                     instruction + "\n" + control.oracle_text):
            with self.subTest(text=text):
                changed = replace(control, oracle_text=text)
                catalog.by_oracle_id = lambda key, row=changed: row
                self.assertFalse(program_source_is_current(catalog, ability))
                blocked, negative = assess(changed)
                self.assertNotEqual(baseline.oracle_source_hash, blocked.oracle_source_hash)
                self.assertTrue(any(r["material"] and "subgame" in r["text"].casefold()
                                    for r in blocked.residuals))
                self.assertFalse(negative["strict_capability_ready"])
                self.assertTrue(negative["blockers"])
        retry, binding = assess(control)
        self.assertEqual(baseline.semantic_hash, retry.semantic_hash)
        self.assertTrue(binding["strict_capability_ready"])

    def test_shahrazad_cannot_receive_an_executable_strict_binding(self):
        from quorune.card_programs.adapters import compile_best_available_card_program

        record = self.db.lookup("Shahrazad", fuzzy=False)
        self.assertIn("subgame", record.oracle_text.casefold())
        for profile in ("commander_review", "commander_duel"):
            with self.subTest(profile=profile):
                program = compile_best_available_card_program(
                    self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=self.capabilities, capability_profile=profile,
                )
                self.assertTrue(any(r["material"] for r in program.residuals))
                binding = bind_card_program_runtime(
                    program, capability_registry=self.capabilities, profile=profile,
                )
                self.assertFalse(binding["strict_capability_ready"])
                self.assertTrue(binding["blockers"])

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()
        cls.bolt = compile_card_program(
            cls.db,
            _bolt(),
            capability_registry=cls.capabilities,
            capability_profile="commander_duel",
            trust_level="trusted",
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_designated_construction_fragment_binding(self):
        from unittest.mock import Mock

        from quorune.ability_fragments import ability_fragment_to_dict
        from quorune.designated_construction import ConstructionGrant, DesignatedConstructionSpec
        from quorune.semantic_runtime.ability_fragments import default_ability_fragment_registry
        from quorune.semantic_runtime.context import SemanticNodeError

        registry = default_ability_fragment_registry()
        capability = "format.commander.designated_construction"
        handler_id = "deck.construction.designated.v1"
        self.assertEqual(registry.describe(handler_id), {
            "handler_id": handler_id,
            "schema_version": 1,
            "family": "deck.construction.designated",
            "event": "deck.construction",
            "rule_references": ["113.6n", "903.5e"],
            "capability_dependencies": [capability],
        })
        spec = DesignatedConstructionSpec(ConstructionGrant.LAND)
        descriptor = {
            "handler_id": handler_id,
            "schema_version": 1,
            "event": "deck.construction",
            "fragment": ability_fragment_to_dict(spec),
        }
        self.assertEqual(registry.lower(descriptor, None), (spec,))
        for change in (
            {"event": "battlefield"},
            {"schema_version": True},
            {"fragment": None},
            {"extra": True},
        ):
            with self.subTest(change=change), self.assertRaises(SemanticNodeError):
                registry.lower({**descriptor, **change}, None)

        withdrawn = Mock()
        withdrawn.capability.side_effect = lambda key: (
            None if key == capability else self.capabilities.capability(key)
        )
        registry.require_registered_capabilities(self.capabilities)
        with self.assertRaises(SemanticNodeError) as caught:
            registry.require_registered_capabilities(withdrawn)
        self.assertIn(capability, str(caught.exception))
