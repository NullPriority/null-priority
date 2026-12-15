"""CR 608.2b/c and 701. The chosen player exiles their own current matching set."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import PublicZoneMoveSetSpec, TARGET_PLAYER_GRAVEYARD_EXILE_VERSION
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class TargetPlayerGraveyardExileTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "graveyard-exile.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/target-player-graveyard-exile-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Exile actor", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_closed_target_seat_and_own_graveyard(self):
        source = self.db.lookup("Mudhole")
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(source, **kwargs)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        descriptor = ir.faces[0].nodes[0].effects[0]["set"]
        self.assertEqual(TARGET_PLAYER_GRAVEYARD_EXILE_VERSION, descriptor["schema_version"])
        self.assertEqual("$target.0", descriptor["target_seat"])
        for fields in ({"destination": "hand"}, {"seat_relation": "any", "target_seat": None},
                       {"query": {**descriptor["query"], "types_all": []}}):
            with self.assertRaises(ValueError):
                PublicZoneMoveSetSpec.from_dict({**descriptor, **fields})
        changed = replace(source, oracle_text=source.oracle_text.replace("their graveyard", "your graveyard"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **kwargs).status)

    def test_target_exiles_only_own_lands_in_one_batch_and_empty_set_is_legal(self):
        for count in (0, 2):
            with self.subTest(count=count):
                game = self.session(60830000 + count)
                spell = self.add(game.engine, "Mudhole", zone="hand")
                other = self.add(game.engine, "Plains", zone="graveyard", seat="D")
                creature = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B")
                lands = [self.add(game.engine, name, zone="graveyard", seat="B")
                         for name in ("Island", "Forest")[:count]]
                self.assert_closed(game, spell)
                self.prepare(game, mana={"R": 1, "C": 2})
                self.checkpoint(game)
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": "cast:" + spell.ref,
                                             "targets": [creature.ref], "pay": "auto"})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast(game, "A", spell, ["B"])
                game = self.replay(game, load=True)
                start = len(game.state.events)
                self.assertIsNone(self.resolve(game))
                for land in lands:
                    self.assertEqual("exile", game.state.cards[land.object_id].zone)
                for untouched in (other, creature, spell):
                    self.assertEqual("graveyard", game.state.cards[untouched.object_id].zone)
                event, = [row for row in game.state.events[start:] if row.code == "effect.public_zone_move_set"]
                self.assertEqual(("B", count), (event.actor, event.details["affected_count"]))
                self.replay(game, load=True)
