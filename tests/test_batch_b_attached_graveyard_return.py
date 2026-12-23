"""Original owned graveyard attachment-set and exact Aura source witnesses."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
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


class AttachedGraveyardReturnWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "attached-return.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": ["W"], "color_identity": ["W"], "mana_cost": "{W}", "cmc": 1}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000902128", "name": "Satchel of the Guild",
             "type_line": "Enchantment — Aura", "keywords": ["Enchant"],
             "oracle_text": (
                 "Enchant creature you control\n"
                 "When this Aura enters, return any number of target Aura and/or Equipment cards that could be attached "
                 "to enchanted creature from your graveyard to the battlefield attached to enchanted creature.\n"
                 "Enchanted creature gets +1/+1 for each Aura and Equipment attached to it."
             )},
            {"oracle_id": "00000000-0000-4000-8000-000000903128", "name": "Spare Guild Ribbon",
             "type_line": "Enchantment — Aura", "keywords": ["Enchant"], "oracle_text": "Enchant creature you control"},
            {"oracle_id": "00000000-0000-4000-8000-000000904128", "name": "Stile Token Harness",
             "type_line": "Artifact — Equipment", "oracle_text": ""},
            {"oracle_id": "00000000-0000-4000-8000-000000905128", "name": "Inscribed Boundary",
             "type_line": "Enchantment — Aura", "keywords": ["Enchant"], "oracle_text": "Enchant land"},
            {"oracle_id": "00000000-0000-4000-8000-000000906128", "name": "Saltbridge Courier",
             "type_line": "Creature — Scout", "power": "1", "toughness": "5", "oracle_text": ""},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "attached-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Guild Satchel", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _first(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Satchel of the Guild", zone="hand")
        courier = self.add(game.engine, "Saltbridge Courier", ref="CARRIER")
        second = self.add(game.engine, "Saltbridge Courier", ref="NEXT-CARRIER")
        aura = self.add(game.engine, "Spare Guild Ribbon", zone="graveyard", ref="RIBBON")
        tools = self.add(game.engine, "Stile Token Harness", zone="graveyard", ref="HARNESS")
        land_aura = self.add(game.engine, "Inscribed Boundary", zone="graveyard", ref="LAND-AURA")
        foreign = self.add(game.engine, "Stile Token Harness", zone="graveyard", seat="B", ref="FOREIGN")
        for subject in (source, courier, aura, tools, land_aura, foreign):
            self.assert_closed(game, subject)
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        result = game.act("pilot:A", {"action_id": f"cast:{source.ref}", "targets": [courier.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        return game, source, courier, second, aura, tools, land_aura, foreign

    def _finish(self, game, recipient, aura, equipment):
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[recipient.object_id]
        self.assertTrue({aura.object_id, equipment.object_id} <= set(current.attachments))
        for original in (aura, equipment):
            updated = game.state.cards[original.object_id]
            self.assertEqual(("battlefield", current.object_id), (updated.zone, updated.attached_to))

    def test_own_legal_aura_and_equipment_enter_attached_in_one_group_and_replay(self):
        game, source, courier, _, aura, tools, land_aura, foreign = self._first(902128)
        self.assertEqual(courier.object_id, game.state.cards[source.object_id].attached_to)
        before = authoritative_state_hash(game.state)
        for bad in (land_aura, foreign):
            wrong = game.act("pilot:A", {"action_id": "choose", "targets": [tools.ref, bad.ref]})
            self.assertFalse(wrong.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [aura.ref, tools.ref])
        game = self.replay(game, load=True)
        self._finish(game, courier, aura, tools)
        self.assertEqual(4, game.engine._numeric_stat(courier.object_id, "power"))
        self.replay(game, load=True)

    def test_departure_uses_last_attachment_instead_of_first_recipient(self):
        game, source, prior, latest, aura, tools, _, _ = self._first(903128)
        self.target(game, "A", [aura.ref, tools.ref])
        attach_objects(game.state.cards, game.state.cards[source.object_id], game.state.cards[latest.object_id],
                       source_timestamp=game.engine._next_zone_timestamp(), players=game.state.players)
        game.engine.move_card(source.object_id, "graveyard", reason="Leave from the second exact attachment")
        self.checkpoint(game)
        self._finish(game, latest, aura, tools)
        self.assertNotIn(tools.object_id, game.state.cards[prior.object_id].attachments)
        self.replay(game, load=True)

    def test_removing_atomic_equipment_commit_changes_observation_and_raw_scope_denies(self):
        game, source, courier, _, aura, tools, _, _ = self._first(904128)
        program = next(row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                       if row.event == "permanent.enter.self")
        changed = replace(program, target_schema={key: value for key, value in program.target_schema.items()
                                                 if key != "graveyard_attachment_entry"})
        bind = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bind["strict"], bind)
        self.target(game, "A", [aura.ref, tools.ref])
        with patch("quorune.rules.graveyard_attached_return.commit_equipment_entry_attachments"):
            with self.assertRaises(AssertionError):
                self._finish(game, courier, aura, tools)
