"""Original ordered and independently optional attachment reassignment witnesses."""
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AttachmentReassignmentWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "attachment-reassignment.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903191", "name": "Workshop Redistribution",
             "type_line": "Instant", "oracle_text": "Split second\nFor each Aura and Equipment you control, you may attach it to a creature you control."},
            {"oracle_id": "00000000-0000-4000-8000-000000904191", "name": "Workshop Mantle",
             "type_line": "Enchantment — Aura", "keywords": ["Enchant"], "oracle_text": "Enchant creature"},
            {"oracle_id": "00000000-0000-4000-8000-000000905191", "name": "Workshop Hammer",
             "type_line": "Artifact — Equipment", "oracle_text": "Equip {1}"},
            {"oracle_id": "00000000-0000-4000-8000-000000906191", "name": "Workshop Guard",
             "type_line": "Creature — Human Soldier", "power": "2", "toughness": "2"},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "attachment-reassignment.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attachment moves", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_distinct_destinations_optional_order_and_replay(self):
        game = self.session(903191)
        spell = self.add(game.engine, "Workshop Redistribution", zone="hand")
        aura = self.add(game.engine, "Workshop Mantle")
        equipment = self.add(game.engine, "Workshop Hammer")
        first = self.add(game.engine, "Workshop Guard", ref="FIRST")
        second = self.add(game.engine, "Workshop Guard", ref="SECOND")
        foreign = self.add(game.engine, "Workshop Guard", seat="B", ref="FOREIGN")
        for attachment in (aura, equipment):
            attach_objects(game.state.cards, attachment, foreign, source_timestamp=attachment.zone_timestamp,
                           players=game.state.players)
        for card in (spell, aura, equipment):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "order": [aura.ref, equipment.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "order": [aura.ref, equipment.ref]})
        self.assertTrue(result.ok, result.summary)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "card": foreign.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "card": first.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(foreign.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual(foreign.object_id, game.state.cards[equipment.object_id].attached_to)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "card": second.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(first.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual(second.object_id, game.state.cards[equipment.object_id].attached_to)
        self.replay(game, load=True)

    def test_closed_shape_rejects_targeted_or_extra_instruction(self):
        game = self.session(904191)
        spell = self.add(game.engine, "Workshop Redistribution", zone="hand")
        self.assert_closed(game, spell)
        program = next(p for p in game.engine.semantics.programs_for_oracle(spell.oracle_id) if p.event == "resolve")
        effect, = program.effects
        for changed in ({**effect, "schema_version": True}, {**effect, "extra": 1}):
            variant = replace(program, effects=(changed,))
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)

    def test_each_attachment_can_remain_where_it_was(self):
        game = self.session(905191)
        spell = self.add(game.engine, "Workshop Redistribution", zone="hand")
        equipment = self.add(game.engine, "Workshop Hammer")
        own = self.add(game.engine, "Workshop Guard", ref="OWN")
        other = self.add(game.engine, "Workshop Guard", seat="B", ref="OTHER")
        attach_objects(game.state.cards, equipment, other, source_timestamp=equipment.zone_timestamp,
                       players=game.state.players)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:A", {"action_id": "choose"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(other.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertNotEqual(own.object_id, game.state.cards[equipment.object_id].attached_to)
        self.replay(game, load=True)
