from __future__ import annotations

import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.compiler.damage_templates import FixedDamageRecipient, fixed_damage_effect_template
from quorune.compiler.library_search_templates import private_search_random_discard_effect_template
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_search_capability_shapes import fixed_library_search_node_capabilities
from quorune.rules.search_random_discard import (
    private_search_random_discard_effects,
    private_search_random_discard_node_capabilities,
    search_shuffle_then_random_discard_effects,
    search_shuffle_then_random_discard_node_capabilities,
)
from quorune.rules.source_references import source_self_permanent_type


PINNED_DB = Path(r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3")


class CoolButRudeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB) if PINNED_DB.exists() else None

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.db is not None:
            cls.db.close()

    def test_this_class_source_reference_and_fixed_damage_template(self):
        self.assertEqual("enchantment", source_self_permanent_type("this Class"))
        parsed = fixed_damage_effect_template(
            "this Class deals 2 damage to each opponent.", card_name="Cool but Rude",
        )
        self.assertIsNotNone(parsed)
        self.assertEqual(2, parsed.amount)
        self.assertEqual(FixedDamageRecipient.EACH_OPPONENT, parsed.recipient)
        self.assertEqual("class", parsed.source_kind)
        self.assertIsNone(
            fixed_damage_effect_template(
                "this bogus deals 2 damage to each opponent.", card_name="Cool but Rude",
            )
        )

    def test_search_shuffle_then_random_discard_preserves_gamble_boundary(self):
        result = private_search_random_discard_effect_template(
            "search your library for a card, put it into your hand, shuffle, then discard a card at random."
        )
        self.assertIsNotNone(result)
        template_id, effects, schema, mechanics = result
        self.assertEqual("private-library-search-shuffle-then-random-discard-v1", template_id)
        self.assertIsNone(schema)
        self.assertEqual(search_shuffle_then_random_discard_effects(), effects)
        self.assertTrue(effects[0]["shuffle_after"])
        self.assertFalse(effects[0]["reveal"])
        self.assertEqual(
            ("library.search.fixed_counted", "zone.discard.fixed_random"),
            fixed_library_search_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics,
            ),
        )
        # Reversed order, reveal=True, or non-empty target_schema must fail closed.
        self.assertEqual(
            (),
            search_shuffle_then_random_discard_node_capabilities(
                effects=(effects[1], effects[0]), target_schema=None, mechanic_ids=mechanics,
            ),
        )
        self.assertEqual(
            (),
            search_shuffle_then_random_discard_node_capabilities(
                effects=({**effects[0], "reveal": True}, effects[1]),
                target_schema=None,
                mechanic_ids=mechanics,
            ),
        )
        self.assertEqual(
            (),
            search_shuffle_then_random_discard_node_capabilities(
                effects=effects,
                target_schema={"count": 1},
                mechanic_ids=mechanics,
            ),
        )
        # Gamble's 3-step private_search_before_random_discard remains strictly intact.
        gamble = private_search_random_discard_effect_template(
            "search your library for a card, put that card into your hand, discard a card at random, then shuffle."
        )
        self.assertEqual("private-library-search-random-discard-v1", gamble[0])
        self.assertEqual(private_search_random_discard_effects(), gamble[1])
        self.assertTrue(
            private_search_random_discard_node_capabilities(
                effects=gamble[1], target_schema=None, mechanic_ids=gamble[3],
            )
        )

    def test_cool_but_rude_compiles_exact_and_preserves_class_triggers(self):
        if self.db is None:
            self.skipTest("Pinned candidate287 DB unavailable")
        record = self.db.lookup("Cool but Rude", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual([], list(ir.material_residuals))
        by_event = {node.event: node for node in ir.faces[0].nodes if node.kind == "triggered_ability"}
        self.assertIn("creature.attacks", by_event)
        self.assertIn("card.discarded", by_event)
        self.assertIn("permanent.class_level_changed.self", by_event)
        self.assertTrue(all(node.exact for node in by_event.values()))
        self.assertEqual(
            ({"op": "damage_each_opponent", "source": "$source", "amount": 2},),
            by_event["card.discarded"].effects,
        )
        self.assertEqual(
            search_shuffle_then_random_discard_effects(),
            by_event["permanent.class_level_changed.self"].effects,
        )
        self.assertIn("permanent.class.fixed_lifecycle", by_event["card.discarded"].capability_dependencies)
        self.assertIn("library.search.fixed_counted", by_event["permanent.class_level_changed.self"].capability_dependencies)
        self.assertIn("zone.discard.fixed_random", by_event["permanent.class_level_changed.self"].capability_dependencies)
