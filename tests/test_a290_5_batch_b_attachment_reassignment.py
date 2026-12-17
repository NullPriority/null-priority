"""Recovered regression cases from test_batch_b_attachment_reassignment."""
from tests.test_batch_b_attachment_reassignment import (
    CardDatabase,
    DeckDefinition,
    DeckEntry,
    InheritedNativeFixture,
    Path,
    ROOT,
    TemporaryDirectory,
    authoritative_state_hash,
    build_fixture_database,
    json,
    load_default_capability_registry,
    unittest,
)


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

    def test_equipment_cast_then_equip_cross_seat_guards_and_replay(self):
        game = self.session(906191)
        equipment = self.add(game.engine, "Workshop Hammer", zone="hand")
        own = self.add(game.engine, "Workshop Guard", ref="OWN")
        foreign = self.add(game.engine, "Workshop Guard", seat="B", ref="FOREIGN")
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.cast(game, "A", equipment)
        self.assertEqual("stack", game.state.cards[equipment.object_id].zone)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        live = game.state.cards[equipment.object_id]
        self.assertEqual(("battlefield", "A", None), (live.zone, live.controller, live.attached_to))
        self.assertEqual([], game.state.cards[own.object_id].attachments)
        ability, = [row for row in game.engine._activated_abilities(live)
                    if row.builtin_semantic_key == "builtin:equip"]
        command = {"action_id": "activate:" + live.ref + ":" + ability.ability_id,
                   "targets": [own.ref], "pay": "auto"}
        for seat, ref in (("B", own.ref), ("A", foreign.ref), ("A", live.ref)):
            before = authoritative_state_hash(game.state)
            denied = game.act("pilot:" + seat, {**command, "targets": [ref]})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(game.state.cards[equipment.object_id].attached_to)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(own.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertEqual([equipment.object_id], game.state.cards[own.object_id].attachments)
        self.assertEqual([], game.state.cards[foreign.object_id].attachments)
        self.replay(game, load=True)
