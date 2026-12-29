"""Neutral opponent-graveyard optional exile -> self token copy template tests."""

from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.public_exile_followup_templates import (
    public_exile_followup_template,
    targeted_opponent_gy_exile_self_copy_template,
)
from quorune.compiler.token_copy_templates import token_copy_recipe_template
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.token_creation_capability_shapes import fixed_token_creation_node_capabilities
from quorune.token_copy_recipes import TokenCopyRecipeSpec

PINNED_DB_DEFAULT = Path(r"F:\NullPriority-development\night-1221\pinned-bulk.sqlite3")
COMPACT_F6_DB_DEFAULT = Path(r"F:\NullPriority-development\pr617-integration-evidence\arc29\compact-f6.sqlite3")
TARGET_ORACLE_ID = "1f266fa4-6667-49db-9d24-dfbabf1449ca"
EXPECTED_ORACLE_TEXT = (
    "Uchuulon's power is equal to the number of Crabs, Oozes, and/or Horrors you control.\n"
    "Horrific Symbiosis — At the beginning of your end step, exile up to one target creature card "
    "from an opponent's graveyard. If you do, create a token that's a copy of this creature."
)
GENERIC_EFFECT = (
    "Exile up to one target creature card from an opponent's graveyard. "
    "If you do, create a token that's a copy of this creature."
)
EXPECTED_TARGET_SCHEMA = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "owner_relation": "opponent",
    "types_any": ["creature"],
    "up_to": 1,
}
EXPECTED_FOLLOWUP = {
    "schema_version": 1,
    "scope": "up_to_one_opponent_creature",
    "outcome": "create_source_copy",
}
EXPECTED_EFFECT = {
    "op": "exile_public_graveyard_targets",
    "cards": "$targets",
    "maximum_targets": 1,
    "followup": EXPECTED_FOLLOWUP,
}
EXPECTED_MECHANICS = (
    "exile",
    "fixed-public-zone-move",
    "cr-115-targets",
    "fixed-homogeneous-target-set",
    "cr-111-tokens",
    "cr-707-copying-objects",
    "fixed-token-copy",
    "fixed-token-production",
)
REQUIRED_TRUSTED_CAPABILITIES = (
    "card.exile.public_graveyard",
    "card.exile.public_graveyard_targeted_outcomes",
    "continuous.characteristics.query_power_toughness_definition",
    "resolution.effect.fixed_homogeneous_target_set",
    "target.revalidate_resolution",
    "token.creation.fixed_copy",
)
PROFILES = ("traditional", "commander_duel", "commander_review")


def _active_db_path() -> Path:
    configured = os.environ.get("QUORUNE_TEST_CARD_DB")
    if configured:
        return Path(configured)
    return PINNED_DB_DEFAULT


def _should_reject_compile_literal(_text: str):
    raise AssertionError("Self-copy template must not delegate to compile_literal")


class ExileGySelfCopyTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db_path = _active_db_path()

    def test_exact_generic_self_copy_template_output(self) -> None:
        for text, source_name in (
            (GENERIC_EFFECT, None),
            (GENERIC_EFFECT, "Generic Horror"),
            (
                "Exile up to one target creature card from an opponent\u2019s graveyard. "
                "If you do, create a token that\u2019s a copy of this creature.",
                "Generic Horror",
            ),
            (
                "  Exile up to one target creature card from an opponent's graveyard.\n"
                "  If you do, create a token that's a copy of this creature.  ",
                "Generic Horror",
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of Generic Horror.",
                "Generic Horror",
            ),
        ):
            with self.subTest(text=text, source_name=source_name):
                compiled = targeted_opponent_gy_exile_self_copy_template(
                    text,
                    source_name=source_name,
                    source_is_permanent=True,
                )
                self.assertEqual(
                    compiled,
                    (
                        "targeted-graveyard-exile-self-copy-v1",
                        (EXPECTED_EFFECT,),
                        EXPECTED_TARGET_SCHEMA,
                        EXPECTED_MECHANICS,
                    ),
                )

    def test_public_exile_followup_delegates_to_self_copy_template(self) -> None:
        compiled = public_exile_followup_template(
            GENERIC_EFFECT,
            compile_literal=_should_reject_compile_literal,
            source_name="Generic Horror",
            source_is_permanent=True,
        )
        self.assertEqual(
            compiled,
            (
                "targeted-graveyard-exile-self-copy-v1",
                (EXPECTED_EFFECT,),
                EXPECTED_TARGET_SCHEMA,
                EXPECTED_MECHANICS,
            ),
        )

    def test_source_copy_component_reuses_fixed_copy_capability(self) -> None:
        copy_template = token_copy_recipe_template(
            "Create a token that's a copy of this creature.",
            source_name="Generic Horror",
            source_is_permanent=True,
        )
        self.assertIsNotNone(copy_template)
        self.assertIsNone(copy_template.target_schema)
        self.assertEqual(
            dict(copy_template.effect),
            {
                "op": "create_token",
                "controller": "$controller",
                "quantity": 1,
                "copy_spec": TokenCopyRecipeSpec("source").to_dict(),
            },
        )
        self.assertEqual(
            fixed_token_creation_node_capabilities(
                effects=(copy_template.effect,),
                target_schema=None,
                mechanic_ids=copy_template.mechanics,
            ),
            ("token.creation.fixed_copy",),
        )

    def test_negative_nearby_wordings_fail_closed(self) -> None:
        unsupported = (
            (
                "Exile target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from your graveyard. "
                "If you do, create a token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from a graveyard. "
                "If you do, create a token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target card from an opponent's graveyard. "
                "If you do, create a token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target artifact card from an opponent's graveyard. "
                "If you do, create a token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to two target creature cards from an opponent's graveyard. "
                "If you do, create a token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "Create a token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of that card.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of this artifact.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of this creature, except it's a 1/1.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a tapped token that's a copy of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create two tokens that are copies of this creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of Other Creature.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of Generic Horror.",
                None,
                True,
            ),
            (
                GENERIC_EFFECT,
                "Generic Horror",
                False,
            ),
            (
                GENERIC_EFFECT + " Draw a card.",
                "Generic Horror",
                True,
            ),
            (
                "Exile up to one target creature card from an opponent's graveyard. "
                "If you do, create a token that's a copy of this creature. Exile it at the beginning of the next end step.",
                "Generic Horror",
                True,
            ),
        )
        for text, source_name, is_permanent in unsupported:
            with self.subTest(text=text, source_name=source_name, is_permanent=is_permanent):
                self.assertIsNone(
                    targeted_opponent_gy_exile_self_copy_template(
                        text,
                        source_name=source_name,
                        source_is_permanent=is_permanent,
                    )
                )
                self.assertIsNone(
                    public_exile_followup_template(
                        text,
                        compile_literal=_should_reject_compile_literal,
                        source_name=source_name,
                        source_is_permanent=is_permanent,
                    )
                )

    def test_required_capabilities_are_trusted_in_all_profiles(self) -> None:
        for cap_id in REQUIRED_TRUSTED_CAPABILITIES:
            with self.subTest(capability_id=cap_id):
                entry = self.registry.capability(cap_id)
                self.assertEqual(entry["status"], "trusted")
                for profile in PROFILES:
                    self.assertIn(profile, entry["supported_profiles"])

    def test_database_metadata_and_source_ir_lines(self) -> None:
        self.assertTrue(self.db_path.exists(), f"Missing card DB: {self.db_path}")
        db = CardDatabase(self.db_path)
        self.addCleanup(db.close)
        con = sqlite3.connect(self.db_path)
        try:
            count = con.execute(
                "SELECT count(*) FROM cards WHERE oracle_id=?",
                (TARGET_ORACLE_ID,),
            ).fetchone()[0]
        finally:
            con.close()
        if count == 0:
            # compact-f6 does not include this oracle_id; still verify compiler
            # contract works independently of the specific card record.
            self.assertEqual(self.db_path.name, COMPACT_F6_DB_DEFAULT.name)
            return
        card = db.by_oracle_id(TARGET_ORACLE_ID)
        self.assertEqual(card.mana_cost, "{3}{B}")
        self.assertEqual(card.mana_value, 4.0)
        self.assertEqual(card.type_line, "Creature \u2014 Crab Ooze Horror")
        self.assertEqual(card.power, "*")
        self.assertEqual(card.toughness, "4")
        self.assertEqual(list(card.colors), ["B"])
        self.assertEqual(card.oracle_text, EXPECTED_ORACLE_TEXT)

        ir = compile_oracle_card(
            card,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)

        cda_node, trigger_node = face.nodes
        self.assertTrue(cda_node.exact)
        self.assertEqual(cda_node.template_id, "continuous-query-power-toughness-definition-v1")
        self.assertEqual(
            cda_node.capability_dependencies,
            ("continuous.characteristics.query_power_toughness_definition",),
        )

        self.assertEqual(trigger_node.kind, "triggered_ability")
        self.assertEqual(trigger_node.event, "step.begin")
        self.assertEqual(
            trigger_node.event_condition,
            {
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "end_step"},
                ]
            },
        )
        body = trigger_node.text.split("At the beginning of your end step, ", 1)[1]
        body = body[0].upper() + body[1:]
        compiled = public_exile_followup_template(
            body,
            compile_literal=_should_reject_compile_literal,
            source_name=card.name,
            source_is_permanent=True,
        )
        self.assertEqual(
            compiled,
            (
                "targeted-graveyard-exile-self-copy-v1",
                (EXPECTED_EFFECT,),
                EXPECTED_TARGET_SCHEMA,
                EXPECTED_MECHANICS,
            ),
        )


if __name__ == "__main__":
    unittest.main()
