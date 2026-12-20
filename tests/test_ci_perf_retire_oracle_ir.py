from __future__ import annotations

import hashlib
import json
import unittest
from unittest.mock import patch

from common import DB_PATH
from quorune import oracle_ir
from quorune.card_programs.reviewed_overlay import (
    _has_complete_entry_choice_program,
    retire_reviewed_programs,
)
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry


def _registry_digest(registry: SemanticRegistry) -> str:
    payload = json.dumps(
        sorted(
            ((program.key, program.to_dict()) for program in registry.programs()),
            key=lambda item: item[0],
        ),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _reviewed_records(db: CardDatabase, registry: SemanticRegistry) -> list:
    reviewed_oracle_ids = sorted({program.oracle_id for program in registry.programs()})
    records = []
    seen = set()
    for oracle_id in reviewed_oracle_ids:
        try:
            record = db.by_oracle_id(oracle_id)
        except Exception:
            continue
        if record is not None and record.oracle_id not in seen:
            records.append(record)
            seen.add(record.oracle_id)
    return records


class RetireReviewedOracleIrPerfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()
        baseline_registry = SemanticRegistry()
        cls.records = _reviewed_records(cls.db, baseline_registry)
        if not cls.records:
            raise AssertionError("Expected reviewed oracle records in test card database")

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_perf_retire_register_generated_programs_reuses_compiled_oracle_ir(self):
        registry = SemanticRegistry()
        compiled_irs = {}
        call_count = 0
        original_compile = oracle_ir.compile_oracle_card

        def counting_compile(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            return original_compile(*args, **kwargs)

        with patch.object(oracle_ir, "compile_oracle_card", side_effect=counting_compile):
            summary = register_generated_programs(
                self.db,
                registry,
                self.records,
                trust_level="provisional",
                capability_registry=self.capabilities,
                capability_profile="commander_duel",
                promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
                compiled_oracle_irs=compiled_irs,
            )

        self.assertEqual(summary["cards_considered"], call_count)
        self.assertEqual(len(compiled_irs), summary["cards_considered"])

    def test_perf_retire_matches_fallback_across_reviewed_overlay_helpers(self):
        # First collect the runtime-generated programs per card once.
        generated_registry = SemanticRegistry()
        compiled_irs = {}
        register_generated_programs(
            self.db,
            generated_registry,
            self.records,
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile="commander_duel",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
            compiled_oracle_irs=compiled_irs,
        )

        # Now replay retire_reviewed_programs with and without precompiled oracle_ir.
        with_ir_registry = SemanticRegistry()
        without_ir_registry = SemanticRegistry()
        original_compile = oracle_ir.compile_oracle_card
        with_ir_calls = 0
        without_ir_calls = 0

        def count_with_ir(*args, **kwargs):
            nonlocal with_ir_calls
            with_ir_calls += 1
            return original_compile(*args, **kwargs)

        def count_without_ir(*args, **kwargs):
            nonlocal without_ir_calls
            without_ir_calls += 1
            return original_compile(*args, **kwargs)

        retired_with_ir = {}
        retired_without_ir = {}
        with patch.object(oracle_ir, "compile_oracle_card", side_effect=count_with_ir):
            for oracle_id, (record, ir) in sorted(compiled_irs.items()):
                candidates = tuple(generated_registry.programs_for_oracle(oracle_id))
                retired_with_ir[oracle_id] = sorted(
                    retire_reviewed_programs(
                        record,
                        candidates,
                        with_ir_registry,
                        capability_registry=self.capabilities,
                        capability_profile="commander_duel",
                        oracle_ir=ir,
                    )
                )

        with patch.object(oracle_ir, "compile_oracle_card", side_effect=count_without_ir):
            for oracle_id, (record, _ir) in sorted(compiled_irs.items()):
                candidates = tuple(generated_registry.programs_for_oracle(oracle_id))
                retired_without_ir[oracle_id] = sorted(
                    retire_reviewed_programs(
                        record,
                        candidates,
                        without_ir_registry,
                        capability_registry=self.capabilities,
                        capability_profile="commander_duel",
                    )
                )

        self.assertEqual(0, with_ir_calls)
        self.assertGreater(without_ir_calls, 0)
        self.assertEqual(retired_without_ir, retired_with_ir)
        self.assertEqual(_registry_digest(without_ir_registry), _registry_digest(with_ir_registry))

    def test_perf_retire_forwards_none_when_trusted_mechanics_skips_shared_ir(self):
        registry = SemanticRegistry()
        seen_oracle_ir = []
        original_retire = retire_reviewed_programs

        def spy_retire(*args, **kwargs):
            seen_oracle_ir.append(kwargs.get("oracle_ir"))
            return original_retire(*args, **kwargs)

        record = self.records[0]
        with patch(
            "quorune.compiler.program_generation.retire_reviewed_programs",
            side_effect=spy_retire,
        ):
            register_generated_programs(
                self.db,
                registry,
                [record],
                trust_level="provisional",
                trusted_mechanics=("unused_custom_mechanic",),
                capability_registry=self.capabilities,
                capability_profile="commander_duel",
            )

        self.assertEqual([None], seen_oracle_ir)

    def test_perf_retire_entry_choice_helper_skips_compile_when_oracle_ir_supplied(self):
        record = self.records[0]
        ir = oracle_ir.compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_duel",
        )
        with patch.object(oracle_ir, "compile_oracle_card") as mock_compile:
            supplied_result = _has_complete_entry_choice_program(
                record, (), self.capabilities, "commander_duel", ir
            )
            mock_compile.assert_not_called()

        fallback_result = _has_complete_entry_choice_program(
            record, (), self.capabilities, "commander_duel", None
        )
        self.assertEqual(fallback_result, supplied_result)


if __name__ == "__main__":
    unittest.main()
