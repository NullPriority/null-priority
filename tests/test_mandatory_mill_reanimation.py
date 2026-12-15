"""CR 608.2c. Each spell copy mills before choosing in its controller's graveyard."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_return_choices import GraveyardReturnSelection, MANDATORY_CREATURE_BATTLEFIELD_RETURN_VERSION
from scripts.build_test_database import build_fixture_database


class MandatoryMillReanimationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "mandatory.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/mandatory-mill-reanimation-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Mandatory reanimation", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def choose(self, game, actor, **fields):
        command = {"action_id": "choose", **fields}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def test_selection_requires_one_current_creature_and_no_numeric_ceiling(self):
        source = self.db.lookup("Incarnation Technique")
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(source, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [node for node in ir.faces[0].nodes if node.kind == "spell_ability"]
        self.assertIsNone(node.target_schema)
        raw = node.effects[-1]["selection"]
        self.assertEqual(MANDATORY_CREATURE_BATTLEFIELD_RETURN_VERSION, raw["schema_version"])
        self.assertTrue(GraveyardReturnSelection.from_dict(raw).required)
        for mutation in ({"types_any": ["land"]}, {"mana_value_max": 2}, {"schema_version": True}):
            with self.assertRaises(ValueError):
                GraveyardReturnSelection.from_dict({**raw, **mutation})
        changed = replace(source, oracle_text=source.oracle_text.replace("your graveyard", "an opponent's graveyard"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)

    def test_newly_milled_or_preexisting_creature_and_no_eligible_card(self):
        for mode in ("new", "old", "empty"):
            with self.subTest(mode=mode):
                game = self.session(60837000 + len(mode))
                spell = self.add(game.engine, "Incarnation Technique", zone="hand")
                foreign = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B", ref="foreign")
                if mode != "empty":
                    old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="old")
                    for uid in list(game.state.players["A"].zones["library"]):
                        game.engine.move_card(uid, "exile", reason="Short library")
                    new = self.add(game.engine, "Grizzly Bears", zone="library", ref="new")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"B": 1, "C": 4})
                self.checkpoint(game)
                self.cast(game, "A", spell)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.choose(game, "A", choice="decline")
                pending = self.resolve(game)
                if mode == "empty":
                    self.assertIsNone(pending)
                else:
                    self.assertEqual("semantic.choice", pending.kind)
                    self.assertEqual("graveyard", game.state.cards[new.object_id].zone)
                    game = self.replay(game, load=True)
                    before = authoritative_state_hash(game.state)
                    for invalid in (None, foreign.ref):
                        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "card": invalid}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    selected, other = (new, old) if mode == "new" else (old, new)
                    self.choose(game, "A", card=selected.ref)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", game.state.cards[selected.object_id].zone)
                    self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)

    def test_demonstrate_copy_selects_from_its_own_controllers_graveyard(self):
        game = self.session(60837020)
        spell = self.add(game.engine, "Incarnation Technique", zone="hand")
        cards = [self.add(game.engine, "Grizzly Bears", zone="graveyard", seat=seat, ref=f"bear-{i}")
                 for i, seat in enumerate("BAA")]
        self.prepare(game, mana={"B": 1, "C": 4})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose(game, "A", choice="copy")
        self.choose(game, "A", choice="B")
        self.assertEqual(["A", "A", "B"], [item.controller for item in game.state.stack])
        for seat, card in zip("BAA", cards):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            game = self.replay(game, load=True)
            self.choose(game, seat, card=card.ref)
        self.assertIsNone(self.resolve(game))
        for seat, card in zip("BAA", cards):
            current = game.state.cards[card.object_id]
            self.assertEqual(("battlefield", seat), (current.zone, current.controller))
        self.replay(game, load=True)
