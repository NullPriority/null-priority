"""CR 115.3 and 608.2b. Omission and losing a target preserve the other clause."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OptionalIndependentTargetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "independent.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/optional-independent-target-pairs.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Optional grouped targets", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_optional_other_preserves_exact_source_exclusion(self):
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        source = self.db.lookup("Mabel's Mettle")
        ir = compile_oracle_card(source, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(source.oracle_text, " ".join(node.text for node in ir.faces[0].nodes))
        program, = generated_programs(self.db, source, **opts, trust_level="trusted")
        self.assertTrue(program.target_schema["globally_distinct"])
        self.assertEqual([(1, 1), (0, 1)], [(g["min"], g["max"]) for g in program.target_schema["groups"]])
        changed = replace(source, oracle_text=source.oracle_text.replace("one other", "two other"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)

    def cast_pair(self, game, spell, first, second, invalid):
        self.priority(game, "A")
        command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
        targets = [{"group": "clause_0", "ref": first.ref}]
        bad = [*targets, {"group": "clause_1", "ref": invalid.ref}]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "targets": bad}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        if second:
            targets.append({"group": "clause_1", "ref": second.ref})
        result = game.act("pilot:A", {**command, "targets": targets})
        self.assertTrue(result.ok, result.summary)

    def test_optional_second_creature_must_be_different(self):
        for include in (False, True):
            with self.subTest(include=include):
                game = self.session(60829000 + include)
                spell = self.add(game.engine, "Mabel's Mettle", zone="hand")
                first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first")
                other = self.add(game.engine, "Grizzly Bears", seat="C", ref="second")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"W": 1, "C": 1})
                self.checkpoint(game)
                self.cast_pair(game, spell, first, other if include else None, first)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                for stat in ("power", "toughness"):
                    self.assertEqual(4, game.engine._numeric_stat(first.object_id, stat))
                    self.assertEqual(2 + include, game.engine._numeric_stat(other.object_id, stat))
                self.replay(game, load=True)

    def test_optional_own_graveyard_target_survives_lost_destruction_target(self):
        for mode in ("both", "omit", "blink"):
            with self.subTest(mode=mode):
                game = self.session(60829100 + len(mode))
                spell = self.add(game.engine, "Lethal Protection", zone="hand")
                first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first")
                own = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="own")
                foreign = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="foreign")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"B": 1, "C": 3})
                self.checkpoint(game)
                self.cast_pair(game, spell, first, None if mode == "omit" else own, foreign)
                if mode == "blink":
                    self.cast(game, "B", blink, [first.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if mode == "blink" else "graveyard", game.state.cards[first.object_id].zone)
                self.assertEqual("graveyard" if mode == "omit" else "hand", game.state.cards[own.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)
