"""CR 905 profile safeguards only. No draft gameplay is exercised here."""
from copy import deepcopy
from dataclasses import replace
import unittest

from quorune.commander import validate_commander_configuration
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import GameConfig
from quorune.record_state_provenance import format_configuration, validate_configuration
from scripts import nightly_rules as gate


class ConspiracyBoundaryTests(unittest.TestCase):
    def test_agreeing_legacy_record_claims_cannot_select_draft(self):
        for count in (3, 4, 6):
            base = GameConfig(review_profile="traditional", starting_life=20,
                              opening_hand_size=7, opening_draw_step_version=None, seed=905)
            for config, error in (
                (base, None),
                (replace(base, profile="conspiracy_draft"), "Unsupported Commander format profile"),
                (replace(base, format_name="Conspiracy Draft"), "Unsupported Commander format name"),
                (replace(base, review_profile="conspiracy_draft"), "Unsupported review profile"),
            ):
                with self.subTest(count=count, error=error):
                    manifest = {"format": format_configuration(config, count), "player_count": count,
                                "trace_level": config.trace_level, "seed": config.seed}
                    before = deepcopy((manifest, config))
                    if error:
                        with self.assertRaisesRegex(ValueError, error):
                            validate_configuration(manifest, config, count)
                    else:
                        validate_configuration(manifest, config, count)
                    self.assertEqual(before, (manifest, config))

    def test_strict_setup_blocks_reserves_without_disclosing_hidden_agenda(self):
        base = DeckDefinition("Seat", [DeckEntry("Island", 99),
                                      DeckEntry("Azami, Lady of Scrolls", board="commander")],
                              ["Azami, Lady of Scrolls"])
        seats = dict.fromkeys("ABCD", base)
        config = GameConfig(semantic_policy="trusted_only", seed=905)
        self.assertEqual("commander_multiplayer", validate_commander_configuration(config, seats))
        for names in (["Double Stroke"], ["Double Stroke", "Backup Plan"]):
            for seat in seats:
                reserve = [DeckEntry(name, board=" SideBoard ") for name in names]
                deck = DeckDefinition.from_dict(replace(base, entries=base.entries + reserve).to_dict())
                request = {**seats, seat: deck}
                with self.subTest(seat=seat, names=names):
                    self.assertEqual(100, deck.total_cards())
                    self.assertEqual(100 + len(names), deck.total_cards(include_sideboard=True))
                    before = deepcopy((request, config))
                    with self.assertRaisesRegex(ValueError, "^Commander decks cannot use a sideboard$"):
                        validate_commander_configuration(config, request)
                    self.assertEqual(before, (request, config))

    def test_exclusions_reject_even_resolved_bindings_and_dependencies(self):
        root = gate.ROOT / "rules"
        index = gate.read(root / "rule-index.json")
        rules = gate.indexed([r for r in index["rules"] if r["section"]["id"] == "905"], "rule_id")
        document = gate.read(root / "profile-applicability.json")
        rows = gate.indexed([r for r in document["entries"] if r["rule_id"] in rules], "rule_id")
        self.assertEqual(15, len(rules))
        self.assertEqual(set(rules), set(rows))
        caps = {"draft_probe": {"rules": list(rules), "closure_blockers": []}}
        for key, row in rows.items():
            dependency = "905.1" if key == "905" else "905"
            for mutation in ({"capabilities": ["draft_probe"]}, {"dependencies": [dependency]}):
                with self.subTest(rule=key, mutation=mutation):
                    entries = [*rows.values()]
                    entries[entries.index(row)] = {**row, **mutation}
                    result = gate.applicability(rules, {**document, "entries": entries},
                                                caps, index["source_sha256"])
                    self.assertEqual(14, result["reviewed"])
                    self.assertEqual([], result["roots"])
                    self.assertEqual({key}, set(result["gaps"]))
                    issues = result["gaps"][key]
                    self.assertIn("invalid_exclusion", issues)
                    self.assertIn("independent_review_required", issues)
                    self.assertNotIn("invalid_binding:draft_probe", issues)
                    if "dependencies" in mutation:
                        self.assertIn("excluded_dependency", issues)
