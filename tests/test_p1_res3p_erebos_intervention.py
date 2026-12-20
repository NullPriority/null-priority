"""P1 slice W18 Wave 2: Erebos's Intervention (twice-X cardinality + closed modal owner)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.announced_x_modal import bind_announced_x_modal_targets
from quorune.rules.announced_x_shrink_graveyard_modal import (
    GRAVEYARD_EXILE_MODE,
    SHRINK_GRAVEYARD_X_MODAL_CAPABILITY,
    SHRINK_MODE,
    validate_shrink_graveyard_x_modal_schema,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.target_cardinality import (
    AnnouncedTargetCardinality,
    TargetCardinalityError,
    bind_announced_target_schema,
)
from scripts.build_test_database import build_fixture_database


CARD = "Erebos's Intervention"
PROFILE = "commander_review"


def _extended_registry(base_registry: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template = next(e for e in raw["capabilities"] if e["id"] == "choice.modal.announced_x_destroy_or_life")
    raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != SHRINK_GRAVEYARD_X_MODAL_CAPABILITY]
    raw["capabilities"].append(dict(template, id=SHRINK_GRAVEYARD_X_MODAL_CAPABILITY, status="trusted"))
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base_registry.evidence_fingerprint)
    return extended


class ErebosInterventionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-res3p-erebos.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-res3p-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry(cls.default_registry)
        cls.deck = DeckDefinition(
            "P1 W18 Erebos's Intervention fixture",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_scaled_target_cardinality_v4_and_historical_shapes(self):
        v1 = AnnouncedTargetCardinality(selection="up_to", parameter="x", schema_version=1)
        self.assertEqual({"schema_version": 1, "parameter": "x", "selection": "up_to"}, v1.to_dict())
        self.assertEqual((0, 3), v1.bounds(3))
        self.assertEqual(v1, AnnouncedTargetCardinality.from_dict(v1.to_dict()))

        v4 = AnnouncedTargetCardinality(selection="up_to", parameter="x", schema_version=4, coefficient=2)
        self.assertEqual(
            {"schema_version": 4, "parameter": "x", "selection": "up_to", "coefficient": 2},
            v4.to_dict(),
        )
        self.assertEqual((0, 0), v4.bounds(0))
        self.assertEqual((0, 4), v4.bounds(2))
        self.assertEqual(v4, AnnouncedTargetCardinality.from_dict(v4.to_dict()))

        v4_exact = AnnouncedTargetCardinality(selection="exact", parameter="x", schema_version=4, coefficient=2)
        self.assertEqual((6, 6), v4_exact.bounds(3))

        bound = bind_announced_target_schema(
            {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "any", "count_parameter": v4.to_dict()},
            3,
        )
        self.assertEqual(6, bound["up_to"])
        self.assertNotIn("count_parameter", bound)

        for bad in (
            dict(selection="up_to", parameter="x", schema_version=1, coefficient=2),
            dict(selection="up_to", parameter="x", schema_version=4, coefficient=1),
            dict(selection="one_or_more", parameter="x", schema_version=4, coefficient=2),
            dict(selection="up_to", parameter="any_number", schema_version=4, coefficient=2),
        ):
            with self.assertRaises(TargetCardinalityError):
                AnnouncedTargetCardinality(**bad)
        with self.assertRaises(TargetCardinalityError):
            AnnouncedTargetCardinality.from_dict(
                {"schema_version": 1, "parameter": "x", "selection": "up_to", "coefficient": 2}
            )
        with self.assertRaises(TargetCardinalityError):
            AnnouncedTargetCardinality.from_dict(
                {"schema_version": 4, "parameter": "x", "selection": "up_to"}
            )

    def test_default_registry_fails_closed_and_extended_compiles_exact(self):
        rec = self.db.lookup(CARD, fuzzy=False)
        registered_ir = compile_oracle_card(rec, capability_registry=self.default_registry, capability_profile=PROFILE)
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != SHRINK_GRAVEYARD_X_MODAL_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        default_ir = compile_oracle_card(rec, capability_registry=stripped, capability_profile=PROFILE)
        self.assertEqual("partial", default_ir.status)
        self.assertEqual(1, len(default_ir.material_residuals))
        self.assertEqual(
            (f"capability:missing:{SHRINK_GRAVEYARD_X_MODAL_CAPABILITY}",),
            default_ir.material_residuals[0].blockers,
        )

        ext_ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ext_ir.status, ext_ir.material_residuals)
        self.assertEqual((), ext_ir.material_residuals)
        node, = ext_ir.faces[0].nodes
        self.assertIn(SHRINK_GRAVEYARD_X_MODAL_CAPABILITY, node.capability_dependencies)
        validate_shrink_graveyard_x_modal_schema(node.target_schema)
        bound_2 = bind_announced_x_modal_targets(node.target_schema, 2)["modes"]
        self.assertEqual(1, bound_2[SHRINK_MODE]["count"])
        self.assertEqual(4, bound_2[GRAVEYARD_EXILE_MODE]["up_to"])

        progs = generated_programs(
            self.db, rec, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(1, len(progs))
        self.assertEqual("trusted", progs[0].trust_level)

    def _cast(self, game, spell, mode, x, targets):
        self.priority(game, "A")
        action = self.action(game, "A", spell)
        return {"action_id": action["id"], "modes": [mode], "x": x, "targets": targets, "pay": "auto"}

    def test_mode_1_shrinks_by_minus_x_and_gains_x_life_and_replays(self):
        game = self.session(18280001)
        spell = self.add(game.engine, CARD, zone="hand")
        target = self.add(game.engine, "Centaur Courser", seat="B")
        self.assert_closed(game, spell)
        self.assert_closed(game, target)
        self.prepare(game, mana={"C": 2, "B": 1})
        start_life = game.state.players["A"].life
        self.checkpoint(game)

        cmd = self._cast(game, spell, SHRINK_MODE, 2, [target.ref])
        res = game.act("pilot:A", cmd)
        self.assertTrue(res.ok, res.summary)
        self.resolve_top(game)

        self.assertEqual(1, game.engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(1, game.engine._numeric_stat(target.object_id, "toughness"))
        self.assertEqual(start_life + 2, game.state.players["A"].life)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_mode_2_exiles_up_to_twice_x_graveyard_cards_and_replays(self):
        game = self.session(18280002)
        spell = self.add(game.engine, CARD, zone="hand")
        g1 = self.add(game.engine, "Plains", seat="A", zone="graveyard")
        g2 = self.add(game.engine, "Swamp", seat="B", zone="graveyard")
        g3 = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        g4 = self.add(game.engine, "Ornithopter", seat="A", zone="graveyard")
        g5 = self.add(game.engine, "Hill Giant", seat="B", zone="graveyard")
        self.assert_closed(game, spell)
        for c in (g3, g4, g5):
            self.assert_closed(game, c)
        self.prepare(game, mana={"C": 2, "B": 1})
        self.checkpoint(game)

        # Reject 5 targets when X=2 (max is 2*2=4).
        cmd = self._cast(game, spell, GRAVEYARD_EXILE_MODE, 2, [g1.ref, g2.ref, g3.ref, g4.ref, g5.ref])
        before = authoritative_state_hash(game.state)
        bad = game.act("pilot:A", cmd)
        self.assertFalse(bad.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Exile 3 targets (<= 4) across two graveyards.
        res = game.act("pilot:A", {**cmd, "targets": [g1.ref, g2.ref, g3.ref]})
        self.assertTrue(res.ok, res.summary)
        self.resolve_top(game)

        for card in (g1, g2, g3):
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        for card in (g4, g5):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_mode_2_zero_x_allows_zero_and_rejects_one(self):
        game = self.session(18280003)
        spell = self.add(game.engine, CARD, zone="hand")
        g1 = self.add(game.engine, "Plains", seat="B", zone="graveyard")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)

        cmd = self._cast(game, spell, GRAVEYARD_EXILE_MODE, 0, [g1.ref])
        before = authoritative_state_hash(game.state)
        bad = game.act("pilot:A", cmd)
        self.assertFalse(bad.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        res = game.act("pilot:A", {**cmd, "targets": []})
        self.assertTrue(res.ok, res.summary)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[g1.object_id].zone)
