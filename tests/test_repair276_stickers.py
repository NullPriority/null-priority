from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace
import unittest

import test_source_name_sticker as fixture
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_inspection_projection import _project_permanent_designations
from quorune.carddb import FrameDescription, PrintingReference
from quorune.compiler.case_context_nodes import SolvedChild, case_scope
from quorune.errors import GameRuleError
from quorune.model import CardInstance, PlayerState
from quorune.permanent_designations import current_solved
from quorune.record import authoritative_state_hash
from quorune.rules.name_stickers import (
    ACCESS, PLACEMENTS, Marker, MarkerKind, MarkerPlacement, StickerInstruction, StickerMove,
    access, characteristic_effects, limited_registration, placement_view, registration,
    resolve_sticker, sheet_slots, stickered, unused_slots,
)
from test_qualified_zone_event_queries import query_record

SHEET = fixture.HOT_DOG_SLOT.split(":")[0]


class StickerTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixture.SourceNameStickerTests.setUpClass.__func__)
    make_deck = staticmethod(fixture.SourceNameStickerTests.make_deck)

    def test_unsupported_slot_drift(self):
        original = self.db.by_oracle_id(SHEET)
        self.assertIn(SHEET + ":ability:0", {marker.key for marker in sheet_slots(SHEET)})
        self.assertNotIn(SHEET + ":ability:99", {marker.key for marker in sheet_slots(SHEET)})
        registration(self.db, self.deck, seed=32, seat="A")
        for first in ("{TK} — Afflict 2", original.oracle_text.splitlines()[0].replace("Afflict 2", "Afflict 3")):
            changed = replace(original, oracle_text=first + "\n" + original.oracle_text.split("\n", 1)[1])
            db = SimpleNamespace(lookup=lambda name, fuzzy: changed if name == original.name
                                 else self.db.lookup(name, fuzzy=fuzzy))
            with self.assertRaisesRegex(GameRuleError, "Printed sticker"):
                registration(db, self.deck, seed=32, seat="A")

    def test_revalidate_repeated_insert(self):
        private = fixture.MYR_SLOT.split(":")[0]
        opened = (SHEET, private, SHEET)
        player = SimpleNamespace(stats={ACCESS: limited_registration(opened=opened, chosen=(SHEET, SHEET))})
        self.assertNotIn(private, str(access(player, opened=opened)))
        with self.assertRaises(ValueError):
            access(player, opened=(SHEET, private))
        with self.assertRaises(GameRuleError):
            limited_registration(opened=(SHEET,) * 4, chosen=(SHEET,) * 4)

    def test_borrowed_target_and_move(self):
        game = self.session(74234698)
        first = self.add(game.engine, fixture.SOURCE, ref="first")
        next_card = self.add(game.engine, fixture.SOURCE, ref="next")
        first.controller = "B"
        game.state.players["A"].zones["battlefield"].remove(first.object_id)
        game.state.players["B"].zones["battlefield"].append(first.object_id)
        owner = game.state.players["A"]
        owner.stats[ACCESS] = limited_registration(opened=[SHEET], chosen=[SHEET])
        owner.counters["ticket"] = 2
        flying = Marker(SHEET, MarkerKind.ABILITY, 1)
        command = StickerInstruction("A", first.object_id, first.logical_object_id, flying)
        before = authoritative_state_hash(game.state)
        self.assertIsNone(resolve_sticker(game.engine, replace(command, owner="B")))
        with self.assertRaisesRegex(GameRuleError, "Insufficient"):
            resolve_sticker(game.engine, command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game.state.players["A"].counters["ticket"] = 3
        placed = resolve_sticker(game.engine, command)
        move = StickerInstruction("A", next_card.object_id, next_card.logical_object_id, flying,
                                  StickerMove(first.object_id, first.logical_object_id, placed.timestamp))
        moved = resolve_sticker(game.engine, move)
        self.assertGreater(moved.timestamp, placed.timestamp)
        self.assertFalse(stickered(game.state.cards[first.object_id]))
        self.assertNotIn(flying, unused_slots(game.state, "A"))
        self.assertNotIn("ticket", game.state.players["A"].counters)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            resolve_sticker(game.engine, move)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_public_printed_references(self):
        card = CardInstance("p1", "r1", "o1", "Bearer", "A", "B", "battlefield")
        art = Marker(SHEET, MarkerKind.ART, 0)
        grant = Marker(SHEET, MarkerKind.ABILITY, 1)
        stats = Marker(SHEET, MarkerKind.STATS, 0)

        def project(visible):
            obj = {"stickers": placement_view(card)}
            _project_permanent_designations(obj, card, visible=visible, cards={}, is_public=lambda c: True)
            return obj.get("printed_markers", [])

        card.annotations[PLACEMENTS] = [MarkerPlacement(art, 1).to_dict()]
        self.assertEqual((), characteristic_effects(card))
        self.assertEqual([{"sticker": art.key, "kind": "art"}], project(True))
        card.annotations[PLACEMENTS].extend([MarkerPlacement(stats, 3).to_dict(), MarkerPlacement(grant, 2).to_dict()])
        self.assertEqual([], project(False))
        self.assertEqual([{"sticker": art.key, "kind": "art"},
                          {"sticker": grant.key, "kind": "ability", "abilities": ["Flying"]},
                          {"sticker": stats.key, "kind": "stats", "power": 1, "toughness": 4}], project(True))
        self.assertEqual([2, 3], [effect.timestamp for effect in characteristic_effects(card)])
        card.annotations.clear()
        self.assertEqual([], project(True))


class CaseTests(unittest.TestCase):
    def test_cited_geometry(self):
        source = b"synthetic geometry only"
        base = query_record("")
        row = replace(base, type_line="Enchantment — Case", raw={"id": "A", "oracle_id": base.oracle_id})
        ref = PrintingReference("A", base.oracle_id, sha256(source).hexdigest())
        frame = FrameDescription(ref, "Case", "vertical-left", "bottom")
        frame.verify(row, source)
        for changed in (replace(frame, type_position="top"), replace(frame, art="vertical-right")):
            with self.assertRaises(ValueError):
                changed.verify(row, source)

    def test_face_down_pending_and_child(self):
        players = {s: PlayerState(s, s, life=20) for s in "AB"}
        for child in SolvedChild:
            scope = case_scope("To solve — You have 20 or more life.\nSolved — " + child.value)
            with self.assertRaises(ValueError):
                replace(scope, child_span=scope.condition_span)
            card = CardInstance("p1", "r1", "o1", "Case", "A", "A", "battlefield")
            pending = scope.end_step(card, "A", players=players)
            card.face_down = True
            self.assertIsNone(scope.end_step(card, "A", players=players))
            self.assertTrue(pending.resolve(card, players=players))
            self.assertTrue(current_solved(card))
            self.assertIsNone(scope.available_child(card))
            card.face_down = False
            self.assertEqual(child, scope.available_child(card))
            card.zone_change_counter += 1
            self.assertFalse(current_solved(card))
            self.assertIsNone(scope.available_child(card))
