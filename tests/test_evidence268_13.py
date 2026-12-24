"""CR 701 boundary checks using the existing four-seat fixtures."""

import unittest
from unittest.mock import patch

import test_manifest as manifest
from inherited_composition_fixture import InheritedNativeFixture
from quorune.dungeon_catalog import DungeonId, VentureMode
from quorune.dungeon_progress import (
    DungeonJourney, DungeonRoomRef, DungeonVisit, accept_venture, prepare_venture,
)
from quorune.manifest import is_manifested
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION
from quorune.record import authoritative_state_hash
from quorune.tap_state import TapStateError, exert_permanent, expire_exert_untap_restrictions
from quorune.zone_transitions import ZoneTransitionOwner


class ManifestSequenceTests(InheritedNativeFixture, unittest.TestCase):
    fixture = manifest.ManifestEntryOwnerTests
    session = fixture.session
    add = fixture.add
    register_fixture_cards_on_add = True
    ready = fixture.ready
    checkpoint = fixture.checkpoint
    resolve = fixture.resolve
    replay = fixture.replay

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_ambush_first_commit_precedes_second_arrival(self):
        game = self.session(2681301)
        spell = self.add(game.engine, "Ethereal Ambush", zone="hand")
        lower = self.add(game.engine, "Viashino Firstblade", zone="library", ref="ambush-lower")
        upper = self.add(game.engine, "Lightning Bolt", zone="library", ref="ambush-upper")
        library = game.state.players["A"].zones["library"]
        for card in (lower, upper):
            library.remove(card.object_id)
            library.append(card.object_id)
        cast = self.ready(game, spell, {"G": 1, "U": 1, "C": 3})
        self.checkpoint(game)
        accepted = game.act("pilot:A", {"action_id": cast["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        attempts = []
        move = ZoneTransitionOwner.move_card

        def observe(owner, object_id, destination, **kwargs):
            if kwargs.get("manifest_entry"):
                first, second = (owner.state.cards[c.object_id] for c in (upper, lower))
                attempts.append((object_id, owner.state.players["A"].zones["library"][-1],
                                 first.zone, is_manifested(first), second.zone, second.face_down))
            return move(owner, object_id, destination, **kwargs)

        with patch.object(ZoneTransitionOwner, "move_card", observe):
            self.assertIsNone(self.resolve(game))
        self.assertEqual([
            (upper.object_id, upper.object_id, "library", False, "library", False),
            (lower.object_id, lower.object_id, "battlefield", True, "library", False),
        ], attempts)
        for current in (game, self.replay(game, load=True)):
            for card in (lower, upper):
                self.assertTrue(is_manifested(current.state.cards[card.object_id]))
                mask = current.state.cards[card.object_id].annotations[MORPH_FACE_DOWN_ANNOTATION]
                self.assertEqual(("", "", "", [], [], ["Creature"], 2, 2), tuple(
                    mask[key] for key in ("name", "text", "mana_cost", "subtypes", "abilities",
                                          "card_types", "power", "toughness")
                ))
                for seat in "BCD":
                    self.assertNotIn(card.printed_name, str(current.packet("pilot:" + seat, full=True)))

    def test_exert_requires_presence_but_neither_tap_nor_first_use(self):
        game = self.session(2681302)
        engine = game.engine
        for zone in ("hand", "library", "graveyard", "exile"):
            with self.subTest(zone=zone):
                card = self.add(engine, "Viashino Firstblade", zone=zone, ref="absent-" + zone)
                before = authoritative_state_hash(game.state)
                with self.assertRaises(TapStateError):
                    exert_permanent(engine, card, actor="A", linked_program=None, trigger_batch=None)
                self.assertEqual(before, authoritative_state_hash(game.state))
        card = self.add(engine, "Viashino Firstblade", ref="present")
        for count in (1, 2):
            exert_permanent(engine, card, actor="A", linked_program=None, trigger_batch=None)
            self.assertFalse(card.tapped)
            self.assertEqual(count, sum(e.code == "permanent.exerted" for e in game.state.events))
        self.assertFalse(expire_exert_untap_restrictions(engine, "B"))
        self.assertEqual({card.object_id}, expire_exert_untap_restrictions(engine, "A"))
        self.assertFalse(expire_exert_untap_restrictions(engine, "A"))


class ManifestAdmissionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest.CreatureCardEntryAdmissionTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_cage_checks_prospective_creature_without_changing_printed_instant(self):
        for denied in (False, True):
            with self.subTest(denied=denied):
                game = self.session(2681303)
                if denied:
                    self.assert_closed(game, self.add(game.engine, "Grafdigger's Cage"))
                card = self.add(game.engine, "Lightning Bolt", zone="library", ref="manifest-cage")
                self.add(game.engine, "Grizzly Bears", zone="library", ref="neighbor")
                before = authoritative_state_hash(game.state)
                ZoneTransitionOwner(game.engine).move_card(
                    card.object_id, "battlefield", controller="A", manifest_entry=True,
                )
                current = game.state.cards[card.object_id]
                if denied:
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertEqual("library", current.zone)
                    self.assertFalse(current.face_down)
                    self.assertFalse(is_manifested(current))
                else:
                    self.assertEqual("battlefield", current.zone)
                    self.assertTrue(is_manifested(current))


class QualifiedVentureTests(unittest.TestCase):
    def test_quality_applies_only_after_retiring_the_last_room(self):
        mine = DungeonId.LOST_MINE
        entrance = DungeonRoomRef(DungeonId.UNDERCITY, 0)
        journey = DungeonJourney(DungeonVisit(DungeonRoomRef(mine, 4), 1))
        offer, completed = prepare_venture("D", journey, VentureMode.UNDERCITY)
        self.assertIsNone(completed)
        temple = DungeonRoomRef(mine, 6)
        self.assertEqual((temple,), offer.destinations)
        with self.assertRaisesRegex(ValueError, "not offered"):
            accept_venture("D", journey, offer, entrance)
        last = accept_venture("D", journey, offer, temple)
        fresh, completed = prepare_venture("D", last, VentureMode.UNDERCITY)
        self.assertEqual(DungeonVisit(temple, 1), completed)
        self.assertEqual((entrance,), fresh.destinations)
        self.assertIsNone(fresh.journey.active)
        with self.assertRaisesRegex(ValueError, "not offered"):
            accept_venture("D", fresh.journey, fresh, DungeonRoomRef(mine, 0))
        with self.assertRaisesRegex(ValueError, "owner and dungeon position"):
            accept_venture("D", last, fresh, entrance)
        entered = accept_venture("D", fresh.journey, fresh, entrance)
        self.assertEqual(((mine, 1),), entered.completed_by_dungeon)
        self.assertEqual(DungeonVisit(entrance, 2), entered.active)
