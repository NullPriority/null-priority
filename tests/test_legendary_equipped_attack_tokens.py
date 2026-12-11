"""An equipped attack creates original Spirits with the attacker's live or last-known legendary status."""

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
from quorune.rules.event_damage_sources import LEGENDARY_ATTACK_TOKEN_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "And\u00faril, Flame of the West"


class LegendaryEquippedAttackTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "legendary-equipped-attack-tokens.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/legendary-equipped-attack-tokens-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Legendary attacking tokens", [DeckEntry(commander, 1, "commander"),
                                                                 DeckEntry("Plains", 30)], [commander])

    def test_exact_native_equipped_attack_closes_under_each_supported_profile(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                if profile != "commander_review":
                    self.assertNotEqual("exact", ir.status)
                    continue
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = [node for node in ir.faces[0].nodes if node.kind == "triggered_ability"]
                self.assertIn(LEGENDARY_ATTACK_TOKEN_CAPABILITY, trigger.capability_dependencies)
                with patch("quorune.native_rules.native.native_equipped_legendary_spirit_results_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_equipped_attack_creates_tapped_spirits_and_legendary_departure_retains_attacking_result(self):
        for legendary in (False, True):
            with self.subTest(legendary=legendary):
                game = self.session(62948300 + int(legendary))
                source = self.add(game.engine, CARD, ref="anduril-equipment")
                bearer = self.add(game.engine, "Yargle, Glutton of Urborg" if legendary else "Grizzly Bears",
                                  ref="anduril-original-attacker")
                companion = self.add(game.engine, "Grizzly Bears", ref="anduril-other-attacker")
                for card in (bearer, companion):
                    card.acquired_control_turn_count = -1
                removal = self.add(game.engine, "Murder", seat="B", zone="hand", ref="anduril-murder")
                for index in range(3):
                    self.add(game.engine, "Swamp", seat="B", ref=f"anduril-response-mana-{index}")
                self.assert_closed(game, source)
                self.assert_closed(game, removal)
                self.prepare(game, mana={"C": 2})
                self.checkpoint(game)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                equip, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
                outcome = game.act("pilot:A", {"action_id": equip["id"], "targets": [bearer.ref], "pay": "auto"})
                self.assertTrue(outcome.ok, outcome.summary)
                self.resolve_top(game)
                self.assertEqual(bearer.object_id, game.state.cards[source.object_id].attached_to)
                self.attack(game, [(bearer, "B"), (companion, "D")])
                if legendary:
                    self.cast_for(game, "B", removal, [bearer.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[bearer.object_id].zone)
                pending = self.resolve(game)
                if legendary:
                    self.assertIsNotNone(pending)
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    context = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    refs = context["legal_actions"][0]["choice_schema"]["legal_refs"]
                    self.assertEqual(2, len(refs))
                    command = {"action_id": "choose", "attacking": dict(zip(refs, ("B", "C"), strict=True))}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.assertIsNone(pending)
                spirits = [card for card in game.state.cards.values() if card.is_token
                           and card.controller == "A" and card.printed_name == "Spirit Token"]
                self.assertEqual(2, len(spirits))
                self.assertTrue(all(card.tapped and "flying" in game.engine._combat_keywords(card) for card in spirits))
                defenders = {game.state.combat.attackers.get(card.object_id) for card in spirits}
                self.assertEqual({"B", "C"} if legendary else {None}, defenders)
                self.replay(game, load=True)
