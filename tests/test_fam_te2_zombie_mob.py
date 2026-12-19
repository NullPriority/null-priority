"""Focused compiler, guard, behavioral, and replay tests for Zombie Mob (fam_trigger_effect Wave 2)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.public_zone_move_templates import _graveyard_set_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import PublicZoneSeatRelation
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave2ZombieMobTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te2-zombie-mob.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_fam_te2_zombie_mob_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Zombie Mob", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "permanent.enter.self")
        self.assertEqual(1, len(node.effects))
        effect = node.effects[0]
        self.assertEqual("move_public_zone_set", effect["op"])
        spec = effect["set"]
        self.assertEqual("graveyard", spec["origin"])
        self.assertEqual("exile", spec["destination"])
        self.assertEqual("owner", spec["relation_axis"])
        self.assertEqual("actor", spec["seat_relation"])
        self.assertEqual(["creature"], spec["query"]["types_all"])
        self.assertIs(False, spec["query"]["token"])

        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_fam_te2_zombie_mob_graveyard_set_guards_fail_closed(self):
        tpl = _graveyard_set_template("Exile all creature cards from your graveyard.")
        self.assertIsNotNone(tpl)
        self.assertIs(PublicZoneSeatRelation.ACTOR, tpl.spec.seat_relation)
        self.assertIsNone(tpl.target_schema)
        self.assertEqual(("creature",), tpl.spec.query.types_all)
        self.assertIs(False, tpl.spec.query.token)
        # Unrecognized variants must remain rejected.
        for bad in (
            "Exile all noncreature cards from your graveyard.",
            "Exile all creature cards from your opponent's graveyard.",
            "Exile all creature cards from your hand.",
        ):
            with self.subTest(text=bad):
                self.assertIsNone(_graveyard_set_template(bad))

    def test_fam_te2_zombie_mob_exiles_only_own_graveyard_creatures_and_replays(self):
        record = self.pinned_db.lookup("Zombie Mob", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        node = next(n for n in ir.faces[0].nodes if n.event == "permanent.enter.self")
        effect = dict(node.effects[0])

        game = self.session(20261541)
        engine = game.engine
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="ZMOB")
        own_cr = self.add(engine, "Generic Bound Body", seat="A", zone="graveyard", ref="OWN-CR")
        own_land = self.add(engine, "Generic Bound Plains", seat="A", zone="graveyard", ref="OWN-LAND")
        opp_cr = self.add(engine, "Generic Bound Body", seat="B", zone="graveyard", ref="OPP-CR")

        engine.apply_effect({**effect, "source": src.ref}, actor="A")

        self.assertEqual("exile", own_cr.zone)
        self.assertEqual("graveyard", own_land.zone)
        self.assertEqual("graveyard", opp_cr.zone)
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
