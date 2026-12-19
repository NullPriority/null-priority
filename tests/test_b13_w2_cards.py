"""Focused tests for Batch 13 Wave 2 plural-name self-ETB 'enter' unlock."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.oracle_ir import _source_self_zone_trigger_match, compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch13Wave2CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def _compile_and_bind_strict(self, name: str, expected_programs: int):
        record = self.db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", f"{name}: {[r.text for f in ir.faces for r in f.residuals]}")
        for face in ir.faces:
            self.assertEqual(face.residuals, ())
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), expected_programs)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], f"{name}: {bound}")
            self.assertEqual(bound["blockers"], [])
        return record, ir, programs

    def test_b13w2_plural_self_etb_unlocks_four_cards_exact_and_strict(self) -> None:
        for name, expected_programs in (
            ("The Immortal Weapons", 2),
            ("Culber and Stamets, Star-Crossed", 1),
            ("Gert and Old Lace, Runaways", 2),
            ("The Sackville-Bagginses", 2),
        ):
            with self.subTest(card=name):
                _record, ir, programs = self._compile_and_bind_strict(name, expected_programs)
                self.assertTrue(
                    any(n.event == "permanent.enter.self" for f in ir.faces for n in f.nodes),
                    f"{name} missing permanent.enter.self node",
                )
                self.assertTrue(any(p.event == "permanent.enter.self" for p in programs))

    def test_b13w2_lo_and_li_twin_tutors_drops_to_one_residual(self) -> None:
        rec = self.db.lookup("Lo and Li, Twin Tutors", fuzzy=False)
        ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        res = [r for f in ir.faces for r in f.residuals]
        self.assertEqual(len(res), 1)
        self.assertTrue(any(n.event == "permanent.enter.self" for f in ir.faces for n in f.nodes))

    def test_b13w2_plural_enter_rejects_singular_this_subject_and_foreign_names(self) -> None:
        self.assertIsNone(
            _source_self_zone_trigger_match(
                "When this creature enter, draw a card.",
                card_name="The Immortal Weapons",
            )
        )
        self.assertIsNone(
            _source_self_zone_trigger_match(
                "When Other Weapons enter, draw a card.",
                card_name="The Immortal Weapons",
            )
        )
        match = _source_self_zone_trigger_match(
            "When The Immortal Weapons enter, draw a card.",
            card_name="The Immortal Weapons",
        )
        self.assertIsNotNone(match)
        self.assertEqual(match.group("event").casefold(), "enter")

        # Negative compiler mutation.
        record = self.db.lookup("The Immortal Weapons", fuzzy=False)
        mut = replace(record, oracle_text=record.oracle_text.replace("When The Immortal Weapons enter,", "When Other Weapons enter,"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
