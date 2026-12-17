"""Live grant loss at attack, destruction, targeting and attachment boundaries."""
import unittest

import test_702_protection as protection
import test_controller_player_and_permanent_hexproof as grants
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec
from quorune.attachments import attach_objects
from quorune.compiler.keyword_templates import keyword_mechanics
from quorune.target_protection import TargetProtectionSnapshot, target_protection_verdict
from quorune.haste import is_summoning_sick, summoning_sickness_prohibits_tap_or_untap_cost
from quorune.record import authoritative_state_hash
from quorune.target_protection import TargetProtectionVerdict as Verdict
from quorune.target_protection_engine_adapter import target_protection_verdict_for_row
from quorune.target_source import TargetingSource


class DuplicateVariantsTests(unittest.TestCase):
    def test_duplicate_red_restricts_only_matching_opponents(self):
        grants = keyword_mechanics("Hexproof from red and from red", ("Hexproof",))
        self.assertEqual(("hexproof from red",) * 2, grants)
        for is_player in (False, True):
            for n in (2, 1, 0):
                for actor, color in (("A", "R"), ("B", "R"), ("C", "U")):
                    with self.subTest(player=is_player, remaining=n, actor=actor, color=color):
                        source = TargetingSource("spell", colors=frozenset(color), source_controller=actor)
                        snapshot = TargetProtectionSnapshot(
                            acting_controller=actor, protected_controller="A", target_is_player=is_player,
                            target_keywords=frozenset(grants[:n]), source_qualities=source,
                        )
                        blocked = actor == "B" and n > 0
                        self.assertIs(Verdict.HEXPROOF if blocked else Verdict.ALLOWED,
                                      target_protection_verdict(snapshot))


class LiveKeywordTests(unittest.TestCase):
    setUpClass = classmethod(protection.ProtectionEngineTests.setUpClass.__func__)
    tearDownClass = classmethod(protection.ProtectionEngineTests.tearDownClass.__func__)
    session = protection.ProtectionEngineTests.session
    creature = staticmethod(protection.ProtectionEngineTests.creature)
    grant_until_cleanup = protection.ProtectionEngineTests.grant_until_cleanup

    def test_borrowed_creature_loses_only_last_haste_exception(self):
        engine = self.session(2681901, players=4).engine
        body = self.creature(engine, "C", "Borrowed")
        engine.change_control(body.object_id, "A")
        self.assertEqual(("C", "A", False), (body.owner, body.controller, body.tapped))
        body.temporary_keywords.extend(("Haste", "haste"))
        for count in (2, 1, 0):
            with self.subTest(remaining=count):
                self.assertTrue(is_summoning_sick(engine, body))
                self.assertEqual(
                    None if count else f"{body.ref} is summoning sick",
                    engine._attack_declaration_error(body, "A"),
                )
                self.assertEqual(count == 0, summoning_sickness_prohibits_tap_or_untap_cost(engine, body))
                if count:
                    body.temporary_keywords.pop()

    def test_lethal_mark_stays_through_one_of_two_indestructible_losses(self):
        engine = self.session(2681902, players=4).engine
        body = self.creature(engine, "C", "Survivor")
        body.temporary_keywords.extend(("Indestructible", "indestructible"))
        body.marked_damage = 2
        for count in (2, 1):
            with self.subTest(remaining=count):
                engine._stabilize()
                self.assertEqual(("battlefield", 2), (body.zone, body.marked_damage))
                self.assertFalse(engine.state.stack)
                body.temporary_keywords.pop()
        engine._stabilize()
        self.assertEqual("outside", body.zone)
        self.assertEqual([body.ref], [
            event.details["object"] for event in engine.state.events
            if event.code == "permanent.destroyed" and event.details["object"] == body.ref
        ])

    def test_everything_displaces_colorless_equipment_and_fortification(self):
        engine = self.session(2681903).engine
        for subtype, kind in (("Equipment", "Creature"), ("Fortification", "Land")):
            with self.subTest(subtype=subtype):
                body = self.creature(engine, "A", kind, type_line="Token " + kind)
                item = self.creature(engine, "A", subtype, type_line="Token Artifact — " + subtype)
                attach_objects(engine.state.cards, item, body, source_timestamp=engine._next_zone_timestamp())
                engine._stabilize()
                self.assertEqual(body.object_id, item.attached_to)
                self.grant_until_cleanup(engine, body, ProtectionSpec(ProtectionQualityKind.EVERYTHING))
                engine._stabilize()
                self.assertEqual(("battlefield", None), (item.zone, item.attached_to))
                self.assertEqual("battlefield", body.zone)


class OverlappingHexproofTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(grants.ControllerPlayerAndPermanentHexproofTests.setUpClass.__func__)

    def test_shalai_sigarda_overlap_on_player_and_human(self):
        game = self.session(2681904)
        engine = game.engine
        shalai = self.add(engine, grants.SHALAI)
        sigarda = self.add(engine, grants.SIGARDA)
        human = self.add(engine, "Elite Vanguard")
        bear = self.add(engine, "Grizzly Bears")
        self.assert_closed(game, shalai)
        self.assert_closed(game, sigarda)
        self.prepare(game, mana={})
        for remaining in (2, 1, 0):
            before = authoritative_state_hash(game.state)
            for actor in "ABCD":
                for kind in ("spell", "ability"):
                    source = TargetingSource(kind, colors=frozenset("R"), source_controller=actor)
                    for card, guarded in ((None, remaining > 0), (human, remaining > 0), (bear, remaining == 2)):
                        row = {"category": "player", "ref": "A"} if card is None else {
                            "category": "permanent", "card": card, "ref": card.ref,
                            "zone": "battlefield", "controller": "A", "types": ("creature",),
                        }
                        with self.subTest(actor=actor, kind=kind, remaining=remaining, target=row["ref"]):
                            actual = target_protection_verdict_for_row(
                                engine, acting_controller=actor, source_ref=None, acting_source=source, row=row,
                            )
                            self.assertIs(Verdict.HEXPROOF if guarded and actor != "A" else Verdict.ALLOWED, actual)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertFalse(game.state.stack)
            if remaining:
                engine.move_card((shalai if remaining == 2 else sigarda).object_id, "hand")
