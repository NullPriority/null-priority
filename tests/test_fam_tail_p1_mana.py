"""P1 mana-loss conversion generalization: Ozai, the Phoenix King (red) and Omnath, Locus of All (black)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_provenance import ManaProvenanceError, add_mana, clear_step_mana, lose_all_unspent_mana, mana_provenance_lots
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.step_mana_retention import (
    BLACK_REPLACEMENT,
    COLORLESS_REPLACEMENT,
    RED_REPLACEMENT,
    RETENTION_CAPABILITY,
    RETENTION_HANDLER,
    current_mana_retention,
    retention_descriptor,
    validate_retention_descriptor,
)
from scripts.build_test_database import build_fixture_database


class FamTailP1ManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-mana.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-mana.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-mana fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_fam_tail_p1_mana_ozai_and_omnath_compile_replacement_exact(self):
        cases = (
            ("Ozai, the Phoenix King", RED_REPLACEMENT),
            ("Omnath, Locus of All", BLACK_REPLACEMENT),
            ("Horizon Stone", COLORLESS_REPLACEMENT),
        )
        for name, expected_mode in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                matched = [
                    node for face in ir.faces for node in face.nodes
                    if node.handlers and node.handlers[0].get("handler_id") == RETENTION_HANDLER
                ]
                self.assertEqual(1, len(matched), f"{name} missing {RETENTION_HANDLER}")
                node = matched[0]
                self.assertTrue(node.exact)
                self.assertEqual((), node.residual_ids)
                self.assertEqual((RETENTION_CAPABILITY,), node.capability_dependencies)
                self.assertEqual(expected_mode, node.handlers[0]["mode"])
                if name in ("Horizon Stone", "Ozai, the Phoenix King"):
                    self.assertEqual("exact", ir.status)
                    self.assertEqual(0, len(ir.material_residuals))
                else:
                    # Remaining single residual is the separate ability on the card (main-phase reveal).
                    self.assertEqual(1, len(ir.material_residuals), ir.material_residuals)

    def test_fam_tail_p1_mana_negative_guards(self):
        for bad in (
            {"handler_id": RETENTION_HANDLER, "schema_version": 1, "event": "mana.step.retention", "mode": "controller_replaces_loss_with_white"},
            {"handler_id": RETENTION_HANDLER, "schema_version": 1, "event": "mana.step.retention", "color": "B"},
            {"handler_id": RETENTION_HANDLER, "schema_version": True, "event": "mana.step.retention", "mode": RED_REPLACEMENT},
        ):
            with self.assertRaises(ValueError):
                validate_retention_descriptor(bad)
        self.assertEqual(RED_REPLACEMENT, validate_retention_descriptor(retention_descriptor(RED_REPLACEMENT)))
        self.assertEqual(BLACK_REPLACEMENT, validate_retention_descriptor(retention_descriptor(BLACK_REPLACEMENT)))

        game = self.session(71300501)
        with self.assertRaises(ManaProvenanceError):
            lose_all_unspent_mana(game.state.players["A"], convert_color="X")
        with self.assertRaises(ManaProvenanceError):
            clear_step_mana(game.state.players["A"], phase="main", step="main", convert_color="X")

    def test_fam_tail_p1_mana_red_and_black_conversion_live_and_conflict_fails_closed(self):
        from dataclasses import replace
        from quorune.carddb import CardRecord
        from quorune.oracle_ir import compile_oracle_card, register_generated_programs
        from quorune.rules.step_mana_retention import current_mana_retention

        for seed, color, card_name, line in (
            (71300502, "R", "Red Pool Witness", "If you would lose unspent mana, that mana becomes red instead."),
            (71300503, "B", "Black Pool Witness", "If you would lose unspent mana, that mana becomes black instead."),
        ):
            with self.subTest(color=color):
                with TemporaryDirectory() as tmp:
                    db_path = Path(tmp) / f"pool-{color}.sqlite3"
                    import json
                    fixture = Path(tmp) / f"pool-{color}.json"
                    payload = json.loads((ROOT / "tests/fixtures/fam-tail-p1-mana.json").read_text(encoding="utf-8"))
                    payload["cards"].append({
                        "oracle_id": f"00000000-0000-0000-0000-00000000050{2 if color == 'R' else 3}",
                        "name": card_name,
                        "mana_cost": "{2}",
                        "cmc": 2.0,
                        "type_line": "Artifact",
                        "oracle_text": line,
                        "power": None, "toughness": None, "loyalty": None, "defense": None,
                        "colors": [], "color_identity": [], "keywords": [], "produced_mana": [],
                        "layout": "normal", "released_at": "2025-01-01",
                        "legalities": {"commander": "legal"},
                    })
                    fixture.write_text(json.dumps(payload), encoding="utf-8")
                    build_fixture_database([fixture], db_path)
                    local_db = CardDatabase(db_path)
                    try:
                        orig_db = self.db
                        self.db = local_db
                        try:
                            game = self.session(seed)
                            game.state.config.semantic_policy = "trusted_only"
                            src = self.add(game.engine, card_name, seat="A", ref=f"src-{color}")
                            self.assert_closed(game, src)

                            # Conflict with Horizon Stone (C vs R/B) fails closed!
                            hs = self.add(game.engine, "Horizon Stone", seat="A", ref=f"hs-{color}")
                            self.assert_closed(game, hs)
                            with self.assertRaisesRegex(ValueError, "CR 616.1"):
                                current_mana_retention(game.engine)
                            game.engine.move_card(hs.object_id, "graveyard", log=False)

                            # Step-boundary conversion preserves snow & restriction provenance, only for controller A.
                            self.prepare(game, actor="A", active="A", mana={"U": 1, "G": 2})
                            restriction = "legendary_spell_uncounterable"
                            add_mana(game.state.players["A"], {"W": 1, "G": 1}, snow=True, restriction=restriction)
                            add_mana(game.state.players["B"], {"U": 1})
                            self.checkpoint(game)
                            self.until(game, lambda s: s.state.phase == "combat")
                            current = game.state.players["A"]
                            self.assertEqual(5, current.mana_pool[color])
                            self.assertEqual(5, sum(current.mana_pool.values()))
                            self.assertFalse(any(game.state.players["B"].mana_pool.values()))
                            lots = mana_provenance_lots(current)
                            self.assertTrue(any(lot.restriction == restriction and lot.snow and lot.bundle == ((color, 2),) for lot in lots))
                            game = self.replay(game, load=True)

                            # Explicit loss via Mana Short also converts to target color for controller A.
                            lost_explicit = lose_all_unspent_mana(
                                game.state.players["A"],
                                convert_color=current_mana_retention(game.engine)[1].get("A"),
                            )
                            self.assertEqual({}, lost_explicit)
                            self.assertEqual(5, game.state.players["A"].mana_pool[color])
                        finally:
                            self.db = orig_db
                    finally:
                        local_db.close()
