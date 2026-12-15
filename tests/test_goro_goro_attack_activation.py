"""Goro-Goro's Dragon requires the same controlled creature to attack while modified."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Goro-Goro, Disciple of Ryusei"


class GoroGoroAttackActivationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "goro-goro-attack-activation.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/goro-goro-attack-activation-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Modified attacker", [DeckEntry(commander, 1, "commander"),
                                                       DeckEntry("Plains", 30)], [commander])

    def test_exact_native_activation_restriction_uses_both_public_states(self):
        record = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        token_node, = [node for node in ir.faces[0].nodes if "token.creation.fixed_definition" in node.capability_dependencies]
        self.assertIn("activation.condition.fixed_public_state", token_node.capability_dependencies)
        with patch("quorune.native_rules.native.native_controls_attacking_modified_creature", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_dragon_activation_requires_one_controlled_modified_attacker_and_replays(self):
        for qualifies in (False, True):
            with self.subTest(qualifies=qualifies):
                game = self.session(62947100 + int(qualifies))
                source = self.add(game.engine, CARD, ref="goro-modified-source")
                attacker = self.add(game.engine, "Grizzly Bears", ref="goro-declared-attacker")
                modified_nonattacker = self.add(game.engine, "Grizzly Bears", ref="goro-modified-nonattacker")
                modified_nonattacker.counters["+1/+1"] = 1
                if qualifies:
                    attacker.counters["+1/+1"] = 1
                attacker.acquired_control_turn_count = -1
                for index in range(5):
                    self.add(game.engine, "Mountain", ref=f"goro-modified-mana-{index}")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)

                ability, = [row for row in game.engine._activated_abilities(game.state.cards[source.object_id])
                            if row.activation_conditions]
                action_id = f"activate:{source.ref}:{ability.ability_id}"
                command = {"action_id": action_id, "pay": "auto"}

                def offered():
                    self.priority(game, "A")
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    return any(row["id"] == action_id for row in rows)

                self.assertFalse(offered())
                self.attack(game, [(attacker, "C")])
                self.assertEqual(qualifies, offered())
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if not qualifies:
                    self.assertFalse(game.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.replay(game, load=True)
                    continue
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                dragon, = [card for card in game.state.cards.values()
                           if card.is_token and card.controller == "A" and card.zone == "battlefield"]
                self.assertEqual((5, 5), tuple(game.engine._numeric_stat(dragon.object_id, field)
                                              for field in ("power", "toughness")))
                self.assertIn("flying", game.engine._combat_keywords(dragon))
                self.replay(game, load=True)
