from __future__ import annotations

from dataclasses import replace
import unittest

from common import DB_PATH
from common import minimal_card_record
from quorune.card_programs.adapters import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.zone_templates import (
    static_zone_destination_replacement_handler,
)
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown


ORACLE_TEXT = (
    "If a card would be put into an opponent's graveyard from anywhere, "
    "instead exile it with a void counter on it."
)


def _replacement_fixture(text: str = ORACLE_TEXT) -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000400600",
        name="Generic Destination Replacement Fixture",
        mana_cost="{1}{B}",
        mana_value=2.0,
        type_line="Enchantment",
        oracle_text=text,
        colors=("B",),
        color_identity=("B",),
    )


class ZoneReplacementCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_direct_exile_result_snapshots_its_source_and_uses_current_coverage(self):
        from types import SimpleNamespace
        from quorune.compiler.runtime_templates import CURRENT_ABILITY_FRAGMENT_COVERAGE, _zone_destination_template
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.graveyard_exile_model import DIRECT_TOKEN_DEPENDENCIES, direct_token_descriptor
        from quorune.semantic_runtime.zone_replacement_inputs import source_zone_replacement_context

        descriptor = direct_token_descriptor()
        compiled = ("qualified-graveyard-exile-create-token-v1", descriptor, DIRECT_TOKEN_DEPENDENCIES)
        self.assertEqual((CURRENT_ABILITY_FRAGMENT_COVERAGE,), _zone_destination_template(compiled).runtime_coverage)
        source = SimpleNamespace(object_id="source", logical_object_id="source@2")
        original = source_zone_replacement_context(None, source, descriptor)
        source.logical_object_id = "source@3"
        self.assertEqual(ContinuousObjectIdentity("source", "source@2"), original)
        self.assertNotEqual(original, source_zone_replacement_context(None, source, descriptor))

    def test_replacement_token_payment_preserves_nested_event_and_rejects_cross_object_replay(self):
        from quorune.replacement.model import ReplacementEffectError
        from quorune.replacement.replay import _decode_typed_selection, _validate_replacement_journal
        from quorune.semantic_runtime.graveyard_exile import split_direct_token_selections
        from quorune.semantic_runtime.zone_life_followup import zone_result_cost_selections

        parent = "token.create.zone:" + "3" * 24 + ":paid-card"
        row = {"effect_id": "choice", "event_id": parent, "token_event_id": "zone.change:1:3:token"}
        journal = {parent: [row]}
        self.assertEqual(row, dict(_decode_typed_selection(row)))
        self.assertEqual((), zone_result_cost_selections(journal, "another-card"))
        choices = zone_result_cost_selections(journal, "paid-card")
        self.assertEqual((("original",), ((parent, row),)), split_direct_token_selections(("original", *choices)))
        for identity in ("zone.change:1:3:paid-card", "token.create.zone:forged:paid-card", None):
            with self.subTest(identity=identity), self.assertRaises(ReplacementEffectError):
                _decode_typed_selection({**row, "event_id": identity})
        with self.assertRaises(ReplacementEffectError):
            _validate_replacement_journal(
                {"_mana_replacement_selections": {parent: [{**row, "event_id": parent + "X"}]}},
                event_ids={parent}, typed_event_ids={parent},
            )

    def test_closed_family_lowers_to_capability_closed_card_program(self):
        compiled = static_zone_destination_replacement_handler(ORACLE_TEXT)
        self.assertEqual(
            (
                "zone-opponent-card-graveyard-to-exile-with-counter-v1",
                {
                    "handler_id": "replacement.zone.destination.v1",
                    "schema_version": 1,
                    "event": "zone.change",
                    "condition": {
                        "destination": "graveyard",
                        "object_kind": "card",
                        "owner_relation": "opponent",
                    },
                    "destination": "exile",
                    "counters": {"void": 1},
                },
                "zone.change.destination_replacement",
            ),
            compiled,
        )

        program = compile_card_program(
            self.db,
            _replacement_fixture(),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="trusted",
        )

        self.assertEqual(
            ("zone.change.destination_replacement",),
            program.capability_dependencies,
        )
        self.assertTrue(program.trust_closure["trusted"])
        self.assertEqual([], program.to_dict()["residuals"])
        ability = program.to_dict()["abilities"][0]
        self.assertEqual("static", ability["kind"])
        self.assertEqual(
            {"line": 1, "start": 0, "end": len(ORACLE_TEXT)},
            ability["source_span"],
        )
        self.assertEqual(
            ["replacement.zone.destination.v1"],
            [row["handler_id"] for row in ability["runtime"]["handlers"]],
        )

    def test_unrepresented_destination_variants_remain_residual(self):
        variants = (
            "If a token would be put into an opponent's graveyard from anywhere, instead exile it with a void counter on it.",
            "If a card would be put into your graveyard from anywhere, instead exile it with a void counter on it.",
            "If a card would be put into an opponent's graveyard from the battlefield, instead exile it with a void counter on it.",
            "If a card would be put into an opponent's graveyard from anywhere, you may exile it with a void counter on it instead.",
            "If a card would be put into an opponent's graveyard from anywhere, instead exile it.",
            "If a card would be put into an opponent's graveyard from anywhere, instead put it into its owner's library.",
        )
        for index, text in enumerate(variants, start=1):
            with self.subTest(text=text):
                self.assertIsNone(
                    static_zone_destination_replacement_handler(text)
                )
                program = compile_card_program(
                    self.db,
                    replace(
                        _replacement_fixture(text),
                        oracle_id=(
                            f"00000000-0000-4000-8000-{400600 + index:012d}"
                        ),
                    ),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                    trust_level="provisional",
                )
                self.assertFalse(program.trust_closure["trusted"])
                self.assertTrue(program.to_dict()["residuals"])


if __name__ == "__main__":
    unittest.main()
