"""CR 201.2 and 608.2b. A single target anchors a simultaneous typed set."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.qualified_destruction import SameNameAnchoredDestructionSetSpec
from scripts.build_test_database import build_fixture_database


class TypedSameNameDestructionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "same-name.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/fixed-basic-type-setting-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/typed-same-name-destruction-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Typed names", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_legacy_and_typed_selections_have_disjoint_exact_fields(self):
        raw = SameNameAnchoredDestructionSetSpec("$target.0", "$stack").to_dict()
        self.assertEqual(1, raw["schema_version"])
        self.assertNotIn("permanent_type", raw)
        typed = {**raw, "schema_version": 2, "permanent_type": "artifact"}
        self.assertEqual(typed, SameNameAnchoredDestructionSetSpec.from_dict(typed).to_dict())
        for invalid in ({**raw, "schema_version": 2}, {**typed, "schema_version": 1},
                        {**typed, "permanent_type": "planeswalker"}, {**typed, "permanent_type": None}):
            with self.assertRaises(ValueError):
                SameNameAnchoredDestructionSetSpec.from_dict(invalid)
        card = self.db.lookup("Echoing Ruin")
        changed = replace(card, oracle_text=card.oracle_text.replace("other artifacts", "other creatures"))
        ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    def test_artifact_lands_and_enchantments_use_current_type_and_name(self):
        for name, color, kind, target, wrong in (
            ("Echoing Ruin", "R", "artifact", "Great Furnace", "Glorious Anthem"),
            ("Echoing Calm", "W", "enchantment", "Glorious Anthem", "Great Furnace"),
        ):
            with self.subTest(spell=name):
                game = self.session(20122000 + len(kind))
                spell = self.add(game.engine, name, zone="hand")
                anchor = self.add(game.engine, target, seat="B", ref="anchor")
                peer = self.add(game.engine, target, seat="C", ref="peer")
                changed = self.add(game.engine, target, seat="D", ref="forest")
                invalid = self.add(game.engine, wrong, seat="B", ref="wrong-type")
                song = self.add(game.engine, "Song of the Dryads", seat="D")
                attach_objects(game.state.cards, song, changed, source_timestamp=game.engine._next_zone_timestamp())
                self.assertNotIn(kind, game.engine._public_object_query_result(changed).types)
                self.assert_closed(game, spell)
                program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
                effect, = program.effects
                self.assertEqual(kind, effect["set"]["permanent_type"])
                mutation = replace(program, effects=({**effect, "set": {
                    **effect["set"], "permanent_type": "artifact" if color == "W" else "enchantment",
                }},))
                self.assertFalse(bind_semantic_program_runtime(
                    mutation, capability_registry=self.registry, profile="commander_review",
                )["strict"])
                self.prepare(game, mana={"C": 1, color: 1})
                self.checkpoint(game)
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:A", {"action_id": "cast:" + spell.ref,
                                               "targets": [invalid.ref], "pay": "auto"})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast(game, "A", spell, [anchor.ref])
                game = self.replay(game, load=True)
                start = len(game.state.events)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(["graveyard", "graveyard", "battlefield", "battlefield"], [
                    game.state.cards[card.object_id].zone for card in (anchor, peer, changed, invalid)
                ])
                event, = [e for e in game.state.events[start:] if e.code == "effect.permanent.destroy_set"]
                self.assertEqual((2, 2), (event.details["affected_count"], event.details["destroyed_count"]))
                self.replay(game, load=True)

    def test_lost_anchor_cancels_the_set(self):
        game = self.session(20122012)
        spell = self.add(game.engine, "Echoing Ruin", zone="hand")
        anchor = self.add(game.engine, "Great Furnace", seat="B", ref="anchor")
        peer = self.add(game.engine, "Great Furnace", seat="C", ref="peer")
        response = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        self.prepare(game, mana={"R": 1, "C": 1})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast(game, "A", spell, [anchor.ref])
        self.cast(game, "B", response, [anchor.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[anchor.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[peer.object_id].zone)
        self.replay(game, load=True)
