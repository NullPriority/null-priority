from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.attachments import attach_objects, attach_to_player, attached_player_seat
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from inherited_composition_fixture import InheritedNativeFixture


class ControlledAttachmentBatchNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "attachment-set.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "controlled-attachment-batch-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Controlled attachment set witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def attach_fixture(self, session, card, target):
        attach_objects(session.state.cards, card, target, source_timestamp=session.engine._next_zone_timestamp(),
                       players=session.state.players)

    def enter_combat(self, session, source, target):
        self.prepare(session)
        self.assert_closed(session, source)
        self.checkpoint(session)
        for _ in range(8):
            decision = session.state.pending_decision
            if decision.kind == "semantic.target":
                break
            self.assertEqual("priority", decision.kind)
            self.assertTrue(session.act(session.pending_principals()[0], {"action_id": "pass"}).ok)
        else:
            self.fail("The original beginning-of-combat trigger did not request its target")
        self.assertEqual(["pilot:A"], list(session.pending_principals()))
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [target]})
        self.assertTrue(chosen.ok, chosen.summary)

    def choose(self, session, cards, seat="A"):
        return session.act("pilot:" + seat, {"action_id": "choose", "cards": [card.ref for card in cards]})

    def test_original_moves_aura_and_equipment_to_opposing_creature_together(self):
        session = self.session(618451)
        engine = session.engine
        ardenn = self.add(engine, "Ardenn, Intrepid Archaeologist")
        former = self.add(engine, "Generic Bound Body", ref="former-host")
        target = self.add(engine, "Generic Bound Body", seat="B", ref="opposing-recipient")
        other_host = self.add(engine, "Generic Bound Body", seat="C", ref="other-host")
        armor = self.add(engine, "Bonesplitter", ref="controlled-equipment")
        aura = self.add(engine, "Pacifism", ref="controlled-aura")
        foreign = self.add(engine, "Bonesplitter", seat="C", ref="foreign-equipment")
        hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="unrelated-hidden-card")
        for attachment, recipient in ((armor, former), (aura, former), (foreign, other_host)):
            self.attach_fixture(session, attachment, recipient)
        self.enter_combat(session, ardenn, target.ref)
        self.resolve(session)
        self.assertEqual(["pilot:A"], list(session.pending_principals()))
        self.assertEqual(former.object_id, session.state.cards[armor.object_id].attached_to)
        self.assertNotIn(hidden.ref, json.dumps(session.packet("pilot:A", full=True)))
        resumed = self.replay(session, load=True)
        before = authoritative_state_hash(resumed.state)
        for cards, seat in (((armor,), "B"), ((foreign,), "A"), ((aura, aura), "A")):
            self.assertFalse(self.choose(resumed, cards, seat).ok)
            self.assertEqual(before, authoritative_state_hash(resumed.state))
        outcome = self.choose(resumed, (aura, armor))
        self.assertTrue(outcome.ok, outcome.summary)
        aura_now, armor_now, foreign_now = (resumed.state.cards[card.object_id] for card in (aura, armor, foreign))
        self.assertEqual((target.object_id, target.object_id, other_host.object_id),
                         (aura_now.attached_to, armor_now.attached_to, foreign_now.attached_to))
        self.assertEqual(("A", "A"), (aura_now.controller, armor_now.controller))
        self.assertLess(aura_now.zone_timestamp, armor_now.zone_timestamp)
        self.replay(resumed, load=True)

    def test_original_moves_player_aura_and_can_choose_no_attachments(self):
        for do_move in (True, False):
            with self.subTest(do_move=do_move):
                session = self.session(618452 + do_move)
                engine = session.engine
                ardenn = self.add(engine, "Ardenn, Intrepid Archaeologist")
                curse = self.add(engine, "Curse of the Pierced Heart")
                equipment = self.add(engine, "Bonesplitter")
                attach_to_player(session.state.cards, session.state.players, curse, "B",
                                 source_timestamp=engine._next_zone_timestamp())
                self.enter_combat(session, ardenn, "C")
                self.resolve(session)
                before = authoritative_state_hash(session.state)
                self.assertFalse(self.choose(session, (equipment,)).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                changed = self.choose(session, (curse,) if do_move else ())
                self.assertTrue(changed.ok, changed.summary)
                self.assertEqual("C" if do_move else "B", attached_player_seat(session.state.cards[curse.object_id]))
                self.assertEqual("A", session.state.cards[curse.object_id].controller)
                self.replay(session, load=True)

    def test_original_can_attach_land_aura_to_an_opposing_noncreature_permanent(self):
        session = self.session(618454)
        engine = session.engine
        ardenn = self.add(engine, "Ardenn, Intrepid Archaeologist")
        former = self.add(engine, "Generic Bound Plains", ref="first-land")
        target = self.add(engine, "Generic Bound Plains", seat="D", ref="opposing-land")
        growth = self.add(engine, "Wild Growth")
        self.attach_fixture(session, growth, former)
        self.enter_combat(session, ardenn, target.ref)
        self.resolve(session)
        changed = self.choose(session, (growth,))
        self.assertTrue(changed.ok, changed.summary)
        self.assertEqual(target.object_id, session.state.cards[growth.object_id].attached_to)
        self.replay(session, load=True)

    def test_original_does_not_offer_a_choice_after_target_leaves(self):
        session = self.session(618455)
        engine = session.engine
        ardenn = self.add(engine, "Ardenn, Intrepid Archaeologist")
        former = self.add(engine, "Generic Bound Body", ref="former-host")
        target = self.add(engine, "Generic Bound Body", seat="B", ref="opposing-recipient")
        equipment = self.add(engine, "Bonesplitter")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        self.add(engine, "Island", seat="B")
        self.attach_fixture(session, equipment, former)
        self.enter_combat(session, ardenn, target.ref)
        self.cast(session, "B", bounce, (target.ref,))
        self.resolve(session)
        self.assertEqual("hand", session.state.cards[target.object_id].zone)
        self.assertEqual(former.object_id, session.state.cards[equipment.object_id].attached_to)
        self.assertEqual("priority", session.state.pending_decision.kind)
        self.replay(session, load=True)

    def test_exact_trigger_needs_the_owned_attach_set(self):
        card = self.db.lookup("Ardenn, Intrepid Archaeologist", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **profile).status)
        with patch("quorune.rules.controlled_attachment_batch.controlled_attachment_set_trigger_result", return_value=None):
            mutated = compile_oracle_card(card, **profile)
        self.assertTrue(mutated.material_residuals)
