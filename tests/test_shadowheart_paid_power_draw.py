import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Shadowheart, Dark Justiciar"


class ShadowheartPaidPowerDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "shadowheart-paid-power.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/shadowheart-paid-power-draw-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Paid creature power draw", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_activation_keeps_the_paid_power_descriptor(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                if profile == "traditional":
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(any("format.commander.pairing.choose_background" in blocker
                                        for residual in ir.material_residuals for blocker in residual.blockers))
                else:
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                ability, = (node for node in ir.faces[0].nodes if node.event == "activate")
                self.assertTrue(ability.exact)
                draw, = ability.effects
                self.assertEqual("draw", draw["op"])
                self.assertEqual("power", draw["count"]["characteristic"])
                with patch.object(native, "PaidSacrificeAmountCompiler", wraps=native.PaidSacrificeAmountCompiler) as owner:
                    owner.is_activation_power_draw_text.return_value = False
                    mutated = compile_oracle_card(record, **options)
                    self.assertFalse(any(node.event == "activate" and node.exact for node in mutated.faces[0].nodes))

    def test_normal_sacrifice_draws_original_power_even_after_the_ability_source_leaves(self):
        for power in (0, 5):
            with self.subTest(power=power):
                game = self.session(33470010 + power)
                source = self.add(game.engine, CARD)
                paid = self.add(game.engine, "Grizzly Bears" if power else "Darksteel Myr", ref="shadowheart-paid-creature")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="shadowheart-foreign-creature")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                top = self.add(game.engine, "Generic Bound Plains", zone="library", ref="shadowheart-draw-private")
                if power:
                    paid.counters["+1/+1"] = 3
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "B": 1})
                self.checkpoint(game)

                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
                base = authoritative_state_hash(game.state)
                for invalid in (source.ref, foreign.ref):
                    result = game.act("pilot:A", {"action_id": action["id"], "cost_objects": [invalid], "pay": "auto"})
                    self.assertFalse(result.ok)
                    self.assertEqual(base, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": action["id"], "cost_objects": [paid.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.cast_for(game, "B", bounce, [source.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                before = len(game.state.players["A"].zones["hand"])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(before + power, len(game.state.players["A"].zones["hand"]))
                self.assertEqual("hand" if power else "library", game.state.cards[top.object_id].zone)
                for seat in "BCD":
                    self.assertNotIn(top.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
                self.replay(game, load=True)
