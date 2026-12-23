"""Original unique-name copy and committed Aura aftercare tests."""

import scenario_protocol_fixture as scenario
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CommittedAuraCopyWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "auracopy.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000902125", "name": "Lantern Glasswright",
             "type_line": "Creature — Gnome", "power": "2", "toughness": "4",
             "oracle_text": "{2}, {T}: Choose target enchantment you control that doesn't have the same name as another permanent you control. Create a token that's a copy of it, except it isn't legendary. If the token is an Aura, untap Lantern Glasswright, then scry 1. Activate only as a sorcery."},
            {"oracle_id": "00000000-0000-4000-8000-000000903125", "name": "Vault of Cedar",
             "type_line": "Enchantment", "oracle_text": ""},
            {"oracle_id": "00000000-0000-4000-8000-000000904125", "name": "Braided Glass Charm",
             "type_line": "Legendary Enchantment — Aura", "keywords": ["Enchant"], "oracle_text": "Enchant creature"},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "auracopy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Glasswright Copy Lab", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _scene(self, seed, *, duplicate=True):
        game = self.session(seed)
        source = self.add(game.engine, "Lantern Glasswright")
        source.acquired_control_turn_count = -1
        enchantment = self.add(game.engine, "Vault of Cedar", ref="CEDAR")
        other = self.add(game.engine, "Vault of Cedar", seat="A" if duplicate else "B", ref="OTHER")
        aura = self.add(game.engine, "Braided Glass Charm", ref="CHARM")
        attach_objects(game.state.cards, aura, source, source_timestamp=aura.zone_timestamp, players=game.state.players)
        for card in (source, enchantment, aura, other):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 2})
        ability = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                       if row["id"].startswith(f"activate:{source.ref}:"))
        return game, source, enchantment, aura, other, ability

    def test_own_duplicate_is_ineligible_and_foreign_duplicate_has_no_effect(self):
        game, source, enchantment, aura, _, offer = self._scene(902125)
        self.assertEqual([aura.ref], offer["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        action = {"action_id": offer["id"], "targets": [enchantment.ref], "pay": "auto"}
        self.assertFalse(game.act("pilot:A", action).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        legal, source, enchantment, _, _, offer = self._scene(903125, duplicate=False)
        self.assertIn(enchantment.ref, offer["target_schema"]["legal_refs"])
        action = {"action_id": offer["id"], "targets": [enchantment.ref], "pay": "auto"}
        self.assertTrue(legal.act("pilot:A", action).ok)
        self.assertIsNone(self.resolve(legal))
        self.assertTrue(legal.state.cards[source.object_id].tapped)
        self.replay(legal, load=True)

    def test_committed_aura_is_attached_untaps_original_and_scries_once(self):
        game, source, _, aura, _, offer = self._scene(904125)
        self.assertTrue(game.act("pilot:A", {"action_id": offer["id"], "targets": [aura.ref], "pay": "auto"}).ok)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        choice = self.resolve(game)
        self.assertEqual(("aura.entry", ["A"]), (choice.kind, choice.actors))
        game = self.replay(game, load=True)
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "aura_target": source.ref}).ok)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        token, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(source.object_id, token.attached_to)
        actual = game.engine._effective_card_data(token)
        self.assertNotIn("legendary", game.engine._type_parts(actual["type_line"])[2])
        scry = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["A"]), (scry.kind, scry.actors))
        refs = scry.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(1, len(refs))
        scry_count = sum(event.code == "library.scry" for event in game.state.events)
        result = game.act("pilot:A", {"action_id": "choose", "cards": {"top": refs, "bottom": []}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(scry_count + 1, sum(event.code == "library.scry" for event in game.state.events))
        self.replay(game, load=True)

    def test_unsupported_name_or_untap_scope_does_not_admit_and_mutant_exposes_duplicate(self):
        game, source, enchantment, _, _, _ = self._scene(905125)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        altered = replace(program, target_schema={key: value for key, value in program.target_schema.items()
                                                  if key != "unique_controlled_rules_name"})
        result = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(result["strict"], result)
        with patch("quorune.rules.unique_enchantment_copy.unique_controlled_public_name", return_value=True):
            _, _, enchantment, _, _, offer = self._scene(906125)
            self.assertIn(enchantment.ref, offer["target_schema"]["legal_refs"])
