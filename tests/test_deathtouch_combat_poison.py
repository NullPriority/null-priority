from dataclasses import replace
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
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_player_result_shapes import DEATHTOUCH_COMBAT_POISON_CAPABILITY
from scripts.build_test_database import build_fixture_database


class DeathtouchCombatPoisonTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "deathtouch-combat-poison.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/deathtouch-combat-poison-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Deathtouch combat", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_pinned_deathtouch_combat_binding_is_exact_and_fail_closed(self):
        record = self.db.lookup("Fynn, the Fangbearer", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}

                def exact():
                    ir = compile_oracle_card(record, **options)
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    trigger, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt")
                    self.assertIn(DEATHTOUCH_COMBAT_POISON_CAPABILITY, trigger.capability_dependencies)
                    self.assertIsNone(trigger.target_schema)

                exact()
                for old, new in (("with deathtouch", "with lifelink"), ("deals combat damage", "deals damage"),
                                 ("two poison counters", "three poison counters")):
                    altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
                    self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
                with patch.object(native, "DamageEventBindings", wraps=native.DamageEventBindings) as owner:
                    owner.is_controlled_deathtouch_combat_poison_text.return_value = False
                    with self.assertRaises(AssertionError):
                        exact()

    def test_actual_combat_binds_the_deathtouch_dealer_and_damaged_player_after_source_leaves(self):
        game = self.session(31190014)
        source = self.add(game.engine, "Fynn, the Fangbearer")
        rats = self.add(game.engine, "Typhoid Rats")
        bears = self.add(game.engine, "Grizzly Bears")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        for attacker in (rats, bears):
            attacker.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(rats, "B"), (bears, "C")])
        self.until(game, lambda current: self.trigger_count(current, source) > 0)
        trigger, = (item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual("B", trigger.context["target"])
        self.assertEqual(f"{rats.logical_object_id}|battlefield", trigger.context["source_identity_key"])
        self.assertFalse(trigger.targets)
        self.assertEqual((39, 38, 40), tuple(game.state.players[seat].life for seat in "BCD"))
        self.cast(game, "B", bounce, [source.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual((0, 0, 0), tuple(game.state.players[seat].poison for seat in "BCD"))
        self.resolve_top(game)
        self.assertEqual((2, 0, 0), tuple(game.state.players[seat].poison for seat in "BCD"))
        self.replay(game, load=True)
