"""Focused regression tests (Core5) for the CR 607.2h allowlist in `quorune.oracle_ir`.

Verifies that `_program_qualifies_for_linked_static_paragraph` uses a strict
allowlist (`_LINKED_STATIC_PARAGRAPH_ALLOWLIST`) rather than a denylist, so
triggers whose runtime events do not emit `context["authorizing_paragraph"]`
(e.g. Modular, Impending, Fading, Persist, Undying, Enlist observer scry,
Exert) never receive `provenance["linked_static_paragraph"]`, while Enlist's
opted-in reflexive growth trigger (`combat.enlist.reflexive` /
`printed-enlist-reflexive-growth-v1`) continues to receive it.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.oracle_ir import (
    _LINKED_STATIC_PARAGRAPH_ALLOWLIST,
    _program_qualifies_for_linked_static_paragraph,
    attach_linked_static_paragraph_provenance,
    compile_oracle_card,
    generated_programs,
    linked_static_paragraphs,
    register_generated_programs,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram, SemanticRegistry
from scripts.build_test_database import build_fixture_database


class RulesCore5CR6072hAllowlistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        db_path = Path(cls.tmp.name) / "core5_607_2h_allowlist.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/scryfall-exact-lists.json",
                ROOT / "tests/fixtures/modular-cards.json",
                ROOT / "tests/fixtures/impending-cards.json",
                ROOT / "tests/fixtures/fading-cards.json",
                ROOT / "tests/fixtures/persist-undying-cards.json",
                ROOT / "tests/fixtures/enlist-cards.json",
                ROOT / "tests/fixtures/enlist-scry-cards.json",
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.tmp.cleanup()

    def _compile_and_collect(self, card_name: str):
        record = self.db.lookup(card_name)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        programs = generated_programs(
            self.db,
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        sem_registry = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem_registry,
            [record],
            capability_registry=self.registry,
            capability_profile="commander_review",
            compiled_oracle_irs={record.oracle_id: (record, ir)},
        )
        registered = sem_registry.programs_for_oracle(record.oracle_id)
        return record, ir, programs, registered

    def test_core5_607_2h_allowlist_exact_membership(self) -> None:
        self.assertEqual(
            frozenset({("combat.enlist.reflexive", "printed-enlist-reflexive-growth-v1")}),
            _LINKED_STATIC_PARAGRAPH_ALLOWLIST,
        )

    def test_core5_607_2h_allowlist_excludes_non_authorizing_keywords_and_keeps_enlist(self) -> None:
        excluded_cards = (
            ("Arcbound Worker", "modular-lki-counter-transfer-v1", True),
            ("Overlord of the Hauntwoods", "impending-time-counter-end-step-v1", True),
            ("Blastoderm", "fading-fixed-upkeep-v1", True),
            ("Putrid Goblin", None, False),
            ("Young Wolf", None, False),
        )
        for card_name, expected_template, expect_same_line_pair in excluded_cards:
            with self.subTest(card=card_name):
                _, ir, programs, registered = self._compile_and_collect(card_name)
                self.assertTrue(programs, f"expected generated programs for {card_name}")
                if expect_same_line_pair:
                    self.assertTrue(
                        linked_static_paragraphs(ir),
                        f"expected same-line static+trigger pair in IR for {card_name}",
                    )
                if expected_template is not None:
                    self.assertTrue(
                        any(p.provenance.get("template_id") == expected_template for p in programs),
                        f"expected template {expected_template} for {card_name}",
                    )
                for program in programs:
                    self.assertNotIn(
                        "linked_static_paragraph",
                        program.provenance,
                        f"{card_name} program {program.key} ({program.event}, "
                        f"{program.provenance.get('template_id')}) must not carry linked_static_paragraph",
                    )
                for program in registered:
                    self.assertNotIn(
                        "linked_static_paragraph",
                        program.provenance,
                        f"{card_name} registered program {program.key} must not carry linked_static_paragraph",
                    )

        # Positive: Enlist reflexive growth trigger receives `linked_static_paragraph`.
        for enlist_card in ("Argivian Cavalier", "Guardian of New Benalia"):
            with self.subTest(card=enlist_card):
                _, ir, programs, registered = self._compile_and_collect(enlist_card)
                self.assertEqual({("front", 1): "front:p1"}, linked_static_paragraphs(ir))
                for collection in (programs, registered):
                    reflexive = next(
                        p
                        for p in collection
                        if p.event == "combat.enlist.reflexive"
                        and p.provenance.get("template_id") == "printed-enlist-reflexive-growth-v1"
                    )
                    self.assertEqual("front:p1", reflexive.provenance.get("linked_static_paragraph"))
                    for other in collection:
                        if other.key == reflexive.key:
                            continue
                        self.assertNotIn(
                            "linked_static_paragraph",
                            other.provenance,
                            f"{enlist_card} non-allowlisted program {other.key} "
                            f"({other.event}, {other.provenance.get('template_id')}) must not carry tag",
                        )

    def test_core5_607_2h_allowlist_rejects_unlisted_event_template_and_malformed_values(self) -> None:
        record = self.db.lookup("Argivian Cavalier")
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual({("front", 1): "front:p1"}, linked_static_paragraphs(ir))

        cases = (
            ("combat.enlist.reflexive", "printed-enlist-reflexive-growth-v1", "oracle-ir-v1", "trigger:front:n1", True),
            ("combat.enlist.reflexive", "other-template-v1", "oracle-ir-v1", "trigger:front:n1", False),
            ("combat.enlist.reflexive", None, "oracle-ir-v1", "trigger:front:n1", False),
            ("combat.enlist.reflexive", 123, "oracle-ir-v1", "trigger:front:n1", False),
            ("combat.enlist", "enlist-source-scry-v1", "oracle-ir-v1", "trigger:front:n2", False),
            ("permanent.graveyard.self", "modular-lki-counter-transfer-v1", "oracle-ir-v1", "trigger:front:n1", False),
            ("permanent.exerted", "printed-enlist-reflexive-growth-v1", "oracle-ir-v1", "trigger:front:n1", False),
            ("step.begin", "fading-fixed-upkeep-v1", "oracle-ir-v1", "trigger:front:n1", False),
            ("step.begin", "impending-time-counter-end-step-v1", "oracle-ir-v1", "trigger:front:n1", False),
            ("combat.enlist.reflexive", "printed-enlist-reflexive-growth-v1", "human-review", "trigger:front:n1", False),
            ("combat.enlist.reflexive", "printed-enlist-reflexive-growth-v1", "oracle-ir-v1", "static:front:n1", False),
        )
        for event, template_id, authored_by, ability_id, expected in cases:
            with self.subTest(
                event=event,
                template_id=template_id,
                authored_by=authored_by,
                ability_id=ability_id,
            ):
                provenance = {
                    "authored_by": authored_by,
                    "face_id": "front",
                    "source_span": {"start": 0, "end": 6, "line": 1},
                }
                if template_id is not None:
                    provenance["template_id"] = template_id
                program = SemanticProgram(
                    key=f"{record.oracle_id}:{ability_id}",
                    label="Synthetic trigger",
                    oracle_id=record.oracle_id,
                    ability_id=ability_id,
                    active_zone="battlefield",
                    event=event,
                    effects=[],
                    provenance=provenance,
                )
                self.assertEqual(expected, _program_qualifies_for_linked_static_paragraph(program))
                attached = attach_linked_static_paragraph_provenance(ir, [program])[0]
                if expected:
                    self.assertEqual("front:p1", attached.provenance.get("linked_static_paragraph"))
                else:
                    self.assertNotIn("linked_static_paragraph", attached.provenance)

    def test_core5_607_2h_allowlist_synthetic_same_line_static_and_death_trigger(self) -> None:
        base = self.db.lookup("Argivian Cavalier")
        synthetic = replace(
            base,
            oracle_id="fixture:core5-607-2h-exert",
            name="Core5 Synthetic Exert",
            type_line="Creature — Human Warrior",
            oracle_text=(
                "You may exert this creature as it attacks. "
                "When you do, it gets +1/+2 until end of turn."
            ),
            keywords=(),
            faces=(),
        )
        ir = compile_oracle_card(
            synthetic,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual({("front", 1): "front:p1"}, linked_static_paragraphs(ir))
        programs = generated_programs(
            self.db,
            synthetic,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        exert_triggers = [p for p in programs if p.event == "permanent.exerted"]
        self.assertTrue(exert_triggers)
        for program in exert_triggers:
            self.assertNotIn("linked_static_paragraph", program.provenance)


if __name__ == "__main__":
    unittest.main()
