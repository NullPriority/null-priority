from __future__ import annotations

from copy import deepcopy
import gzip
import json
import tempfile
from math import comb
from pathlib import Path
import unittest
from unittest.mock import patch

from common import DB_PATH
from quorune.carddb import CardDatabase, CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.compiler.unlock_frontier import (
    BASE_RESIDUAL_FAMILIES,
    MAX_BUNDLE_FAMILIES,
    build_card_unlock_frontier,
    canonical_card_data_snapshot,
    canonical_residual_families,
    render_card_unlock_frontier_markdown,
    validate_card_unlock_frontier,
)
from quorune.mechanic_contracts import load_mechanic_contracts
from quorune.rules.capabilities import (
    load_default_capability_registry,
)
from quorune.semantics import SemanticRegistry
from scripts.update_card_unlock_frontier import _canonical_gzip
from quorune.frontier_storage import pack_frontier_document, unpack_frontier_document


ROOT = Path(__file__).resolve().parents[1]


def _contracts() -> list[dict]:
    manifest = json.loads(
        (ROOT / "rules" / "manifest.json").read_text(encoding="utf-8")
    )
    rules = json.loads(
        (ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8")
    )
    return load_mechanic_contracts(
        ROOT,
        expected_effective_date=manifest["effective_date"],
        expected_source_sha256=manifest["source_sha256"],
        known_rule_ids={row["rule_id"] for row in rules["rules"]},
    )


def _trigger_diagnostic_record(text):
    return CardRecord(
        oracle_id='00000000-0000-4000-8000-00000000d603',name='Trigger Diagnostic Witness',
        mana_cost='{2}{W}',mana_value=3.0,type_line='Creature — Wizard',oracle_text=text,
        power='2',toughness='2',loyalty=None,defense=None,colors=('W',),color_identity=('W',),
        keywords=(),produced_mana=(),layout='normal',released_at='2026-08-07',
        legalities={'commander':'legal'},faces=(),raw={},
    )


class ResidualClassifierTests(unittest.TestCase):
    def test_partial_or_event_prefix_does_not_claim_the_whole_event_is_bound(self):
        ir=compile_oracle_card(_trigger_diagnostic_record(
            'Whenever another creature dies, or a creature card leaves your graveyard, draw a card.'),
            capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        self.assertNotEqual('exact',ir.status)
        residual,=ir.material_residuals
        self.assertEqual('trigger',residual.kind)
        self.assertTrue(any(family.startswith('event_binding:') for family in canonical_residual_families(residual)))

    def test_known_nonself_event_keeps_its_binding_when_only_the_result_is_unknown(self):
        ir=compile_oracle_card(_trigger_diagnostic_record(
            'Whenever you cast an instant or sorcery spell, return the sun to your pocket.'),
            capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        node=ir.faces[0].nodes[0]
        self.assertEqual('spell.cast',node.event)
        self.assertFalse(node.exact)
        self.assertFalse(node.lowerable)
        residual,=ir.material_residuals
        self.assertEqual('trigger_effect',residual.kind)
        self.assertIn('effect_clause:return',canonical_residual_families(residual))
        self.assertFalse(any(family.startswith('event_binding:') for family in canonical_residual_families(residual)))

    def test_known_trigger_event_reports_result_blockers_without_admitting_body(self):
        text=("When this creature enters, you may exile target creature if it attacked or blocked this turn. "
              "Return that card to the battlefield under its owner's control at the beginning of the next end step.")
        ir=compile_oracle_card(_trigger_diagnostic_record(text),
            capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        node=ir.faces[0].nodes[0]
        self.assertEqual('permanent.enter.self',node.event)
        self.assertFalse(node.exact)
        self.assertFalse(node.lowerable)
        self.assertNotEqual('exact',ir.status)
        residual,=ir.material_residuals
        self.assertEqual('trigger_effect',residual.kind)
        self.assertEqual(text,residual.text)
        self.assertEqual(text,text[residual.span.start:residual.span.end])
        families=canonical_residual_families(residual)
        self.assertIn('effect_clause:exile',families)
        self.assertIn('effect_clause:return',families)
        self.assertIn('effect_clause:ordered-effect-composition',families)
        self.assertFalse(any(family.startswith('event_binding:') for family in families),families)

    def test_unknown_event_keeps_event_blockers_and_exact_trigger_stays_exact(self):
        registry=load_default_capability_registry()
        unknown=compile_oracle_card(_trigger_diagnostic_record(
            'Whenever this creature conquers an unexplored star, draw a card.'),
            capability_registry=registry,capability_profile='commander_review')
        self.assertNotEqual('exact',unknown.status)
        residual,=unknown.material_residuals
        self.assertEqual('trigger',residual.kind)
        self.assertTrue(any(family.startswith('event_binding:')
            for family in canonical_residual_families(residual)))
        exact=compile_oracle_card(_trigger_diagnostic_record('When this creature enters, draw a card.'),
            capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',exact.status)
        self.assertFalse(exact.material_residuals)
        self.assertEqual('permanent.enter.self',exact.faces[0].nodes[0].event)

    def test_fixed_mana_flashback_cost_literals_share_one_grammar_family(self):
        families = {
            canonical_residual_families(
                {
                    "kind": "spell_effect",
                    "reason": "spell effect has no exact generic template",
                    "blockers": [],
                    "text": (
                        f"Flashback {cost} (You may cast this card from your "
                        "graveyard for its flashback cost. Then exile it.)"
                    ),
                }
            )
            for cost in ("{U}", "{2}{R}", "{6}{G}{G}", "{R}{W}")
        }
        families.add(
            canonical_residual_families(
                {
                    "kind": "spell_effect",
                    "reason": "spell effect has no exact generic template",
                    "blockers": [],
                    "text": (
                        "Flashback—{1}{U}, Pay 3 life. (You may cast this card "
                        "from your graveyard for its flashback cost. Then exile it.)"
                    ),
                }
            )
        )
        self.assertEqual(
            {("effect_clause:unparsed-flashback-fixed-cost",)},
            families,
        )

    def test_residual_classifier_uses_dependency_sized_canonical_families(self):
        keyword = canonical_residual_families(
            {
                "kind": "dependency_contract",
                "reason": "recognized keyword lacks a trusted contract",
                "blockers": ["mechanic:flying"],
            }
        )
        capability = canonical_residual_families(
            {
                "kind": "dependency_contract",
                "reason": "capability closure failed",
                "blockers": [
                    "capability:status:damage.result.toxic:implemented"
                ],
            }
        )
        trigger = canonical_residual_families(
            {
                "kind": "trigger",
                "reason": "trigger condition/event binding is not exact",
                "blockers": ["normalized event binding"],
            }
        )

        self.assertEqual(("keyword_dependency:flying",), keyword)
        self.assertEqual(
            ("capability_dependency:damage.result.toxic",), capability
        )
        self.assertEqual(
            ("event_binding:normalized-event-binding",), trigger
        )

        compound = canonical_residual_families(
            {
                "kind": "spell_effect",
                "reason": "spell effect has no exact generic template",
                "blockers": [],
                "text": (
                    "Destroy target creature with power 4 or greater. "
                    "Its controller creates a 3/3 green Beast creature token."
                ),
            }
        )
        self.assertEqual(
            (
                "effect_clause:create-token",
                "effect_clause:destroy-target",
                "effect_clause:ordered-effect-composition",
                "reference_binding:linked-result-reference",
                "target_or_choice:target-predicate",
            ),
            compound,
        )

    def test_residual_classifier_separates_damage_grammar_families(self):
        examples = (
            (
                (
                    "Creatures you control gain first strike until end of turn. "
                    "(They deal combat damage before creatures without first "
                    "strike.)"
                ),
                (
                    "duration:until-end-of-turn",
                    "effect_clause:unparsed-creatures-you-control",
                ),
            ),
            (
                "Prevent all damage that creatures would deal this turn.",
                ("replacement:damage-prevention",),
            ),
            (
                "Fixture deals 3 damage to any target and you gain 3 life.",
                (
                    "effect_clause:deal-damage",
                    "effect_clause:life-change",
                    "effect_clause:ordered-effect-composition",
                ),
            ),
            (
                "Fixture deals 2 damage to any target. Scry 2.",
                (
                    "effect_clause:deal-damage",
                    "effect_clause:ordered-effect-composition",
                    "effect_clause:scry",
                ),
            ),
            (
                (
                    "Fixture deals 3 damage divided as you choose among one, "
                    "two, or three targets."
                ),
                (
                    "effect_clause:deal-damage",
                    "target_or_choice:divided-damage-allocation",
                    "target_or_choice:multiple-targets",
                ),
            ),
            (
                "Fixture deals 2 damage to each creature without flying.",
                (
                    "effect_clause:deal-damage",
                    "target_or_choice:target-predicate",
                ),
            ),
            (
                (
                    "Fixture deals 6 damage to target creature and 2 damage "
                    "to up to one other target creature token."
                ),
                (
                    "effect_clause:deal-damage",
                    "effect_clause:ordered-effect-composition",
                    "target_or_choice:multiple-damage-recipients",
                    "target_or_choice:multiple-targets",
                    "target_or_choice:target-predicate",
                ),
            ),
            (
                "Fixture deals 4 damage to target white or blue creature.",
                (
                    "effect_clause:deal-damage",
                    "target_or_choice:target-predicate",
                ),
            ),
            (
                "Fixture deals 4 damage to any target and 2 damage to you.",
                (
                    "effect_clause:deal-damage",
                    "effect_clause:ordered-effect-composition",
                    "target_or_choice:multiple-damage-recipients",
                ),
            ),
            (
                (
                    "Until end of turn, creatures you control gain "
                    '"{T}: This creature deals 1 damage to any target."'
                ),
                (
                    "continuous_layer:granted-ability",
                    "duration:until-end-of-turn",
                ),
            ),
        )
        for text, expected in examples:
            with self.subTest(text=text):
                self.assertEqual(
                    expected,
                    canonical_residual_families(
                        {
                            "kind": "spell_effect",
                            "reason": (
                                "spell effect has no exact generic template"
                            ),
                            "blockers": [],
                            "text": text,
                        }
                    ),
                )


class CardUnlockFrontierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()
        cls.report = build_card_unlock_frontier(
            cls.db,
            registry=SemanticRegistry(),
            capabilities=cls.capabilities,
            mechanic_contracts=_contracts(),
            limit=20,
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_limited_frontier_accounts_for_every_card_and_material_ability(self):
        report = self.report
        validate_card_unlock_frontier(report)

        self.assertEqual(20, report["cards_considered"])
        self.assertEqual(20, len(report["cards"]))
        self.assertEqual(
            sorted(BASE_RESIDUAL_FAMILIES),
            report["base_residual_families"],
        )
        self.assertFalse(report["complete_snapshot_claimed"])
        self.assertEqual(
            {
                "blockers": {},
                "lowerable": False,
                "residuals": [],
                "template_id": None,
            },
            report["ability_field_defaults"],
        )
        for card in report["cards"]:
            self.assertEqual(
                sorted(card["minimum_known_blocker_set"]),
                card["minimum_known_blocker_set"],
            )
            for ability in card["abilities"]:
                self.assertIn(
                    ability["status"],
                    {"exact", "lowerable_untrusted", "unresolved"},
                )
                blockers = ability.get("blockers", {})
                self.assertEqual(
                    blockers.get("canonical_family_ids", []),
                    sorted(blockers.get("canonical_family_ids", [])),
                )
                self.assertNotIn("exact", ability)
                self.assertNotIn("source_text_sha256", ability)
                self.assertNotEqual(False, ability.get("lowerable"))
                if "template_id" in ability:
                    self.assertIsNotNone(ability["template_id"])

    def test_frontier_compiles_original_ir_once_per_card_before_program_lowering(self):
        from quorune.compiler import unlock_frontier

        with patch.object(unlock_frontier, "compile_oracle_card", wraps=unlock_frontier.compile_oracle_card) as compiler, patch(
            "quorune.card_programs.adapters.compile_oracle_card", side_effect=AssertionError("frontier reparsed record")
        ):
            report = build_card_unlock_frontier(self.db, registry=SemanticRegistry(),
                capabilities=self.capabilities, mechanic_contracts=_contracts(), limit=20)
        self.assertEqual(20, compiler.call_count)
        self.assertEqual(self.report, report)
        validate_card_unlock_frontier(report)

    def test_offline_bundle_shares_one_compilation_across_all_five_reports(self):
        from itertools import islice

        from quorune.compiler import unlock_frontier
        from scripts import update_compiler_corpus_coverage as census

        records = tuple(islice(self.db.iter_cards(commander_legal_only=True), 4))
        self.assertEqual(4, len(records))

        class FixtureSlice(CardDatabase):
            def iter_cards(self, *, commander_legal_only=False, limit=None):
                yield from records[:limit]

        with patch.object(census, "CardDatabase", FixtureSlice):
            expected_coverage = census._generate(DB_PATH)
            with (
                patch.object(census, "compile_oracle_card", wraps=census.compile_oracle_card) as compiler,
                patch.object(unlock_frontier, "compile_oracle_card", side_effect=AssertionError("duplicated compile")),
            ):
                actual = census._generate(DB_PATH, include_frontier=True)
                self.assertEqual(4, compiler.call_count)
        with FixtureSlice(DB_PATH) as database:
            expected_frontier = build_card_unlock_frontier(
                database, registry=SemanticRegistry(), capabilities=self.capabilities,
                mechanic_contracts=_contracts(),
            )
        self.assertEqual(expected_frontier, actual.pop("frontier"))
        self.assertEqual(expected_coverage, actual)

    def test_frontier_snapshot_excludes_environment_specific_database_provenance(self):
        metadata = {
            **self.db.metadata(),
            "bulk_manifest_url": "https://example.invalid/bulk-data",
            "oracle_source": r"C:\\local\\oracle.jsonl.gz",
            "rulings_source": "/cloud/rulings.jsonl.gz",
        }

        snapshot = canonical_card_data_snapshot(metadata)

        self.assertEqual(self.report["card_data_snapshot"], snapshot)
        self.assertNotIn("bulk_manifest_url", snapshot)
        self.assertNotIn("oracle_source", snapshot)
        self.assertNotIn("rulings_source", snapshot)

    def test_frontier_fingerprint_and_markdown_fail_closed(self):
        markdown = render_card_unlock_frontier_markdown(self.report)
        self.assertIn("not a claim of complete", markdown)
        self.assertIn("Highest-leverage bounded bundles", markdown)

        tampered = deepcopy(self.report)
        tampered["cards"][0]["card_name"] = "Tampered"
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            validate_card_unlock_frontier(tampered)

        malformed = deepcopy(self.report)
        malformed["cards"][0]["abilities"][0]["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "ability fields"):
            validate_card_unlock_frontier(malformed)

        malformed = deepcopy(self.report)
        malformed["cards"][0]["minimum_known_blocker_set"] = [
            "effect_clause:not-a-real-observed-blocker"
        ]
        with self.assertRaisesRegex(ValueError, "minimum blocker"):
            validate_card_unlock_frontier(malformed)

    def test_bundle_evaluation_is_bounded_and_optimizes_full_cards(self):
        evaluation = self.report["bundle_evaluation"]
        self.assertEqual(3, evaluation["maximum_size"])
        family_count = min(
            len(self.report["family_candidates"]),
            MAX_BUNDLE_FAMILIES,
        )
        expected_evaluations = sum(
            comb(family_count, size)
            for size in range(1, min(3, family_count) + 1)
        )
        self.assertEqual(
            expected_evaluations,
            evaluation["evaluated_bundle_count"],
        )
        expected_order = sorted(
            evaluation["top_bundles"],
            key=lambda row: (
                -row["expected_exact_card_gain"],
                -row["expected_exact_ability_gain"],
                row["size"],
                row["family_ids"],
            ),
        )
        self.assertEqual(expected_order, evaluation["top_bundles"])

    def test_tracked_gzip_is_deterministic_and_round_trips(self):
        payload = b'{"frontier":"complete machine-readable rows"}\n'
        encoded = _canonical_gzip(payload)

        self.assertEqual(encoded, _canonical_gzip(payload))
        self.assertEqual(b"\x00\x00\x00\x00", encoded[4:8])
        self.assertEqual(payload, gzip.decompress(encoded))


class FrontierStorageTests(unittest.TestCase):
    def document(self):
        return {"fingerprint": "unchanged semantic identity", "cards": [
            {"oracle_id": "first", "abilities": [{"blockers": {
                "runtime_component_ids": ["owner.z", "owner.a", "owner.z"]}}]},
            {"oracle_id": "second", "abilities": [{"blockers": {
                "runtime_component_ids": ["owner.a"]}}]}],
            "metadata": {"unicode": "Æther", "false": False, "nothing": None}}

    def test_lossless_storage_keeps_every_field_order_and_semantic_fingerprint(self):
        source = self.document()
        before = deepcopy(source)
        packed = pack_frontier_document(source)
        self.assertEqual(before, source)
        self.assertEqual(["owner.a", "owner.z"], packed["runtime_components"])
        restored = unpack_frontier_document(json.loads(json.dumps(packed)))
        self.assertEqual(source, restored)
        self.assertEqual(pack_frontier_document(restored), packed)
        restored["cards"][0]["abilities"][0]["blockers"]["runtime_component_ids"].append("local edit")
        self.assertEqual(["owner.a"], restored["cards"][1]["abilities"][0]["blockers"]["runtime_component_ids"])
        self.assertEqual(packed, pack_frontier_document(before))

    def test_historical_expanded_documents_remain_readable(self):
        source = self.document()
        self.assertEqual(source, unpack_frontier_document(source))
        self.assertEqual({"fingerprint": "empty"}, unpack_frontier_document(
            pack_frontier_document({"fingerprint": "empty"})))

    def test_invalid_versions_tables_and_ambiguous_envelopes_fail_closed(self):
        good = pack_frontier_document(self.document())
        variants = [{**good, "frontier_storage_version": version} for version in (True, 0, 2, "1")]
        variants += [{**good, "unexpected": 1}, {**good, "document": []}]
        variants += [{**good, "runtime_components": table} for table in
                     (None, ["owner.z", "owner.a"], ["owner.a", "owner.a"], [1])]
        for value in variants:
            with self.subTest(value=value), self.assertRaises(ValueError):
                unpack_frontier_document(value)

    def test_invalid_component_references_and_unused_table_entries_fail_closed(self):
        good = pack_frontier_document(self.document())
        for refs in ([True], [-1], [2], ["0"], None):
            value = deepcopy(good)
            value["document"]["cards"][0]["abilities"][0]["blockers"]["runtime_component_refs"] = refs
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                unpack_frontier_document(value)
        value = deepcopy(good)
        value["runtime_components"].append("owner.zz")
        with self.assertRaisesRegex(ValueError, "unused"):
            unpack_frontier_document(value)
        value = deepcopy(good)
        value["document"]["cards"][0]["abilities"][0]["blockers"]["runtime_component_ids"] = []
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            unpack_frontier_document(value)

    def test_encoder_rejects_already_packed_or_ambiguous_input(self):
        for value in ([], {"runtime_component_refs": []}, {"runtime_component_ids": [False]},
                      {"frontier_storage_version": 1}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                pack_frontier_document(value)

    def test_harvest_reader_preserves_historical_and_packed_semantic_receipts(self):
        from scripts.harvest_outcome_history import _json_object
        source = self.document()
        legacy = _canonical_gzip(json.dumps(source).encode())
        packed = _canonical_gzip(json.dumps(pack_frontier_document(source)).encode())
        self.assertEqual(source, _json_object(legacy, "legacy frontier", compressed=True))
        self.assertEqual(source, _json_object(packed, "packed frontier", compressed=True))

    def test_repository_consumers_expand_current_and_historical_documents(self):
        from quorune.reusable_pieces.generation import load_json
        from quorune.work_selection_evidence import _read_gzip_json
        from scripts.update_work_selection_cohort_measurements import _decode_frontier
        source = self.document()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"frontier.json.gz"
            for document in (source, pack_frontier_document(source)):
                raw = _canonical_gzip(json.dumps(document).encode())
                path.write_bytes(raw)
                self.assertEqual(source, load_json(path))
                self.assertEqual(source, _read_gzip_json(path))
                self.assertEqual(source, _decode_frontier(raw, label="frontier"))

    def test_repack_rejects_stale_snapshot_before_any_output_write(self):
        import scripts.update_card_unlock_frontier as owner
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"frontier.gz"
            path.write_bytes(b"unchanged output")
            with patch.object(owner, "_load_tracked", return_value=(self.document(), b"new", "new")), \
                    patch.object(owner, "_snapshot_freshness", side_effect=ValueError("stale census")), \
                    patch.object(owner, "JSON_GZIP_OUTPUT", path), \
                    patch("sys.argv", ["update_card_unlock_frontier.py", "--repack"]):
                with self.assertRaisesRegex(ValueError, "stale census"):
                    owner.main()
            self.assertEqual(b"unchanged output", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
