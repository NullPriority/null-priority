"""The player is targeted. That player chooses a qualifying current creature."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.battlefield_mana_value_query import PERMANENT_MANA_VALUE_QUERY_CAPABILITY
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class TargetedManaValueSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "bounded.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/targeted-mana-value-sacrifice-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bounded sacrifice", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_upkeep_trigger_and_spell_remain_independently_exact(self):
        source = self.db.lookup("Exile into Darkness")
        kwargs = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(source, **kwargs)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, upkeep = ir.faces[0].nodes
        self.assertIn(PERMANENT_MANA_VALUE_QUERY_CAPABILITY, spell.capability_dependencies)
        self.assertIn("zone.return.triggered_self_graveyard_hand", upkeep.capability_dependencies)
        self.assertEqual(3, spell.effects[0]["predicate"]["permanent_mana_value_max"])
        for near in ("3 or greater", "X or less", "3 or less unless they pay {1}"):
            with self.subTest(near=near):
                changed = replace(source, oracle_text=source.oracle_text.replace("3 or less", near))
                self.assertNotEqual("exact", compile_oracle_card(changed, **kwargs).status)

    def test_target_chooses_at_the_bound_or_has_no_eligible_creature(self):
        for eligible in (True, False):
            with self.subTest(eligible=eligible):
                game = self.session(60826000 + eligible)
                spell = self.add(game.engine, "Exile into Darkness", zone="graveyard" if eligible else "hand")
                large = self.add(game.engine, "Hill Giant", seat="B")
                foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="foreign")
                if eligible:
                    small = self.add(game.engine, "Grizzly Bears", seat="B", ref="small")
                    boundary = self.add(game.engine, "Trained Armodon", seat="B")
                self.assert_closed(game, spell)
                if eligible:
                    for seat in "BCD":
                        for uid in tuple(game.state.players[seat].zones["hand"])[2:]:
                            game.engine.move_card(uid, "library", log=False)
                    for index in range(5):
                        self.add(game.engine, "Swamp", ref=f"return-land-{index}")
                    self.enter_owner_upkeep(game)
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self.assertEqual(["pilot:A"], list(game.pending_principals()))
                    answer = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
                    self.assertTrue(answer.ok, answer.summary)
                    self.assertIsNone(self.resolve(game))
                    game = self.replay(game, load=True)
                    spell = game.state.cards[spell.object_id]
                    self.assertEqual("hand", spell.zone)
                    self.until(game, lambda current: current.state.phase == "precombat_main")
                else:
                    self.prepare(game, mana={"B": 1, "C": 4})
                    self.checkpoint(game)
                self.cast(game, "A", spell, ["B"])
                decision = self.resolve(game)
                if eligible:
                    self.assertEqual("choice.apnap", decision.kind)
                    game = self.replay(game, load=True)
                    self.assertEqual(["pilot:B"], list(game.pending_principals()))
                    before = authoritative_state_hash(game.state)
                    for pilot, card in (("pilot:A", boundary), ("pilot:B", large), ("pilot:B", foreign)):
                        self.assertFalse(game.act(pilot, {"action_id": "choose", "cards": [card.ref]}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    accepted = game.act("pilot:B", {"action_id": "choose", "cards": [boundary.ref]})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[boundary.object_id].zone)
                    self.assertEqual("battlefield", game.state.cards[small.object_id].zone)
                else:
                    self.assertIsNone(decision)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[large.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)
