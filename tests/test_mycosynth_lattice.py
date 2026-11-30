"""Native global color, artifact layers and exact multi-seat mana payment."""

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_provenance import mana_provenance_lots
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.global_color_setting import GLOBAL_COLORLESS_CAPABILITY
from quorune.semantic_runtime.mana_spending import SHARED_ANY_COLOR_SPENDING_CAPABILITY
from scripts.build_test_database import build_fixture_database


LATTICE = "Mycosynth Lattice"
PROFILE = "commander_review"


class MycosynthLatticeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "mycosynth-lattice.sqlite3"
        fixture = Path(os.environ.get("QUORUNE_LATTICE_TEST_FIXTURE",
                                      ROOT / "tests/fixtures/mycosynth-lattice-cards.json"))
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Global colors and spending",
                                  [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
                                  [commander])

    def command(self, game, seat, spell, payment, targets=(), *, accepted=True):
        self.priority(game, seat)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "cast:" + spell.ref, "pay": "manual",
                                            "payment": payment, "targets": list(targets)})
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def ready(self, game, *strict, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        for source in strict:
            self.assert_closed(game, source)
        self.prepare(game, mana=mana or {"C": 0})
        self.checkpoint(game)

    def data(self, game, card):
        return game.engine._effective_card_data(game.state.cards[card.object_id])

    def spell(self, game, card):
        item, = [item for item in game.state.stack if item.card_object_id == card.object_id]
        return item

    def test_both_clauses_require_their_independent_capability(self):
        row = self.db.lookup(LATTICE)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        complete = compile_oracle_card(row, **options)
        self.assertEqual("exact", complete.status, complete.material_residuals)
        clauses = (
            ("are colorless", "are all colors", GLOBAL_COLORLESS_CAPABILITY),
            ("any color", "any type", SHARED_ANY_COLOR_SPENDING_CAPABILITY),
        )
        game = self.session(190000)
        lattice = self.add(game.engine, LATTICE)
        self.assert_closed(game, lattice)
        programs = game.engine.semantics.programs_for_oracle(lattice.oracle_id)
        for old, new, authority in clauses:
            altered = replace(row, oracle_text=row.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
            program, = [program for program in programs if authority in program.capability_dependencies]
            deps = ("mana.spending.as_though",)
            withheld = replace(program, capability_dependencies=deps,
                               capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            runtime = bind_semantic_program_runtime(withheld, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(runtime["strict"], runtime)
            self.assertIn("capability:undeclared_runtime_dependency:" + authority, runtime["blockers"])

    def test_layers_apply_to_every_zone_and_restore_existing_spell_copies_when_source_leaves(self):
        game = self.session(190001)
        lattice = self.add(game.engine, LATTICE)
        creature = self.add(game.engine, "Raging Goblin", zone="hand")
        original = self.add(game.engine, "Lightning Bolt", zone="hand")
        copy = self.add(game.engine, "Reverberate", zone="hand", seat="B")
        destroy = self.add(game.engine, "Disenchant", zone="hand", seat="C")
        private = self.add(game.engine, "Unsummon", zone="library", seat="B", ref="hidden-color-receiver")
        grave = self.add(game.engine, "Elite Vanguard", zone="graveyard", seat="D")
        game.state.players["B"].mana_pool["C"] = 2
        game.state.players["C"].mana_pool["C"] = 2
        self.ready(game, lattice, creature, original, copy, destroy, mana={"R": 2})
        for card in (creature, private, grave):
            data = self.data(game, card)
            self.assertEqual([], data["colors"])
            self.assertNotIn("Artifact", data["type_line"])
        for viewer in "ACD":
            visible = json.dumps(game.packet("pilot:" + viewer, full=True))
            self.assertNotIn(private.ref, visible)
            self.assertNotIn("Unsummon", visible)
        self.command(game, "A", creature, {"R": 1})
        data = self.data(game, creature)
        self.assertEqual([], data["colors"])
        self.assertNotIn("Artifact", data["type_line"])
        self.assertEqual("{R}", data["mana_cost"])
        self.assertIsNone(self.resolve(game))
        self.assertIn("Artifact Creature", self.data(game, creature)["type_line"])

        self.command(game, "A", original, {"R": 1}, ("D",))
        self.command(game, "B", copy, {"C": 2}, (self.spell(game, original).ref,))
        self.assertEqual(2, self.spell(game, copy).mana_spent_counts.count_for(game.state.cards[copy.object_id], "C"))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        choice = game.act("pilot:B", {"action_id": "choose"})
        self.assertTrue(choice.ok, choice.summary)
        copy_item, = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual(set(), set(game.engine._source_colors_for_ref(copy_item.ref)))
        self.assertEqual(set(), set(game.engine._source_colors_for_ref(self.spell(game, original).ref)))
        self.command(game, "C", destroy, {"C": 2}, (lattice.ref,))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[lattice.object_id].zone)
        self.assertEqual({"R"}, set(game.engine._source_colors_for_ref(copy_item.ref)))
        self.assertEqual({"R"}, set(game.engine._source_colors_for_ref(self.spell(game, original).ref)))
        self.assertEqual(["U"], self.data(game, private)["colors"])
        self.assertEqual(["W"], self.data(game, grave)["colors"])
        self.assertNotIn("Artifact", self.data(game, creature)["type_line"])
        self.assertEqual(["R"], self.data(game, creature)["colors"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(34, game.state.players["D"].life)
        self.replay(game, load=True)

    def test_as_though_keeps_exact_colorless_requirements_and_artifact_restrictions(self):
        game = self.session(190002)
        lattice = self.add(game.engine, LATTICE, seat="B")
        engineer = self.add(game.engine, "Vedalken Engineer")
        engineer.acquired_control_turn_count = -1
        specimen = self.add(game.engine, "Grizzly Bears", seat="B")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        contortion = self.add(game.engine, "Spatial Contortion", zone="hand")
        artifact = self.add(game.engine, "Sol Ring", zone="hand")
        self.ready(game, lattice, engineer, bolt, contortion, artifact, mana={"G": 2})
        activations = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        red = next(ability for ability in activations if ability["id"].startswith("activate:" + engineer.ref + ":"))
        pay = game.act("pilot:A", {"action_id": red["id"], "pay": "auto", "mana_output": {"R": 2}})
        self.assertTrue(pay.ok, pay.summary)
        pool = game.state.players["A"]
        self.assertEqual(2, pool.mana_pool["R"])
        lot, = mana_provenance_lots(pool)
        self.assertEqual("artifact_spell_or_ability", lot.restriction)
        self.command(game, "A", bolt, {"R": 1}, ("B",), accepted=False)
        self.command(game, "A", contortion, {"G": 2}, (specimen.ref,), accepted=False)
        self.command(game, "A", artifact, {"R": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.replay(game, load=True)
