"""Focused B12-w3 isolated live-verified tests for CR 700.8d, 701.12e, and 723.3d."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
from types import SimpleNamespace
import unittest

import test_fixed_attachment_actions as fixed
import test_preparation as prep
from quorune.attachments import attach_objects
from quorune.characteristic_evaluation import type_parts
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.model import CardInstance, PlayerState
from quorune.preparation import is_prepare_spell
from quorune.preparation_model import PREPARED_FIELD
from quorune.record import authoritative_state_hash
from quorune.rules.zone_exchange import ZoneExchangePlan
from quorune.self_cast_reductions import PartyRoles, SelfCastReductionError


def _party_host():
    alice = PlayerState("A", "Alice")
    bob = PlayerState("B", "Bob")
    inactive = PlayerState("C", "Carol", in_game=False)
    type_lines: dict[str, str] = {}
    cards: dict[str, CardInstance] = {}

    def add(oid: str, seat: str, type_line: str, *, phased_out: bool = False, zone: str = "battlefield") -> CardInstance:
        card = CardInstance(
            object_id=oid,
            ref=oid.upper(),
            oracle_id=f"oracle:{oid}",
            printed_name=oid,
            owner=seat,
            controller=seat,
            zone=zone,
            phased_out=phased_out,
        )
        card.zone_change_counter = 1
        cards[oid] = card
        type_lines[oid] = type_line
        if zone == "battlefield":
            {"A": alice, "B": bob, "C": inactive}[seat].zones["battlefield"].append(oid)
        return card

    host = SimpleNamespace(
        state=SimpleNamespace(players={"A": alice, "B": bob, "C": inactive}, cards=cards),
        _effective_card_data=lambda card: {"type_line": type_lines[card.object_id]},
        _type_parts=type_parts,
    )
    return host, add


class B12w3PartyChooseTests(unittest.TestCase):
    """CR 700.8d: choosing a party (up to one creature per party type)."""

    def test_b12w3_700_8d_choose_party_validates_roles_and_incarnations(self):
        host, add = _party_host()
        cleric_rogue = add("flex", "A", "Creature — Human Cleric Rogue")
        warrior = add("war", "A", "Creature — Dwarf Warrior")
        wizard = add("wiz", "A", "Creature — Elf Wizard")
        rogue = add("rog", "A", "Creature — Goblin Rogue")
        noncreature = add("banner", "A", "Artifact — Cleric")
        phased = add("phased", "A", "Creature — Human Cleric", phased_out=True)
        opp_cleric = add("opp", "B", "Creature — Human Cleric")

        # Empty party choice is valid when omitting all roles.
        self.assertEqual((), PartyRoles.choose(host, "A", ()))

        # Partial choice omits unfilled roles and returns canonical role order.
        self.assertEqual(
            (cleric_rogue.logical_object_id, wizard.logical_object_id),
            PartyRoles.choose(
                host,
                "A",
                (("wizard", wizard.logical_object_id), ("cleric", cleric_rogue.logical_object_id)),
            ),
        )

        # Full party assignment across multi-typed + single-typed creatures is order-independent.
        full_a = PartyRoles.choose(
            host,
            "A",
            (
                ("wizard", wizard.logical_object_id),
                ("rogue", rogue.logical_object_id),
                ("warrior", warrior.logical_object_id),
                ("cleric", cleric_rogue.logical_object_id),
            ),
        )
        full_b = PartyRoles.choose(
            host,
            "A",
            (
                ("cleric", cleric_rogue.logical_object_id),
                ("warrior", warrior.logical_object_id),
                ("rogue", rogue.logical_object_id),
                ("wizard", wizard.logical_object_id),
            ),
        )
        expected_full = (
            cleric_rogue.logical_object_id,
            rogue.logical_object_id,
            warrior.logical_object_id,
            wizard.logical_object_id,
        )
        self.assertEqual(expected_full, full_a)
        self.assertEqual(expected_full, full_b)

        # Negative cases: duplicate role, reused creature, wrong subtype,
        # non-creature, phased-out, opponent-controlled, malformed pairs, inactive seat.
        invalid_submissions = (
            (("cleric", cleric_rogue.logical_object_id), ("cleric", cleric_rogue.logical_object_id)),
            (("cleric", cleric_rogue.logical_object_id), ("rogue", cleric_rogue.logical_object_id)),
            (("warrior", wizard.logical_object_id),),
            (("cleric", noncreature.logical_object_id),),
            (("cleric", phased.logical_object_id),),
            (("cleric", opp_cleric.logical_object_id),),
            (("cleric", "missing@1"),),
            (("soldier", warrior.logical_object_id),),
            (("cleric",),),
            (
                ("cleric", cleric_rogue.logical_object_id),
                ("rogue", rogue.logical_object_id),
                ("warrior", warrior.logical_object_id),
                ("wizard", wizard.logical_object_id),
                ("cleric", cleric_rogue.logical_object_id),
            ),
        )
        for submission in invalid_submissions:
            with self.subTest(submission=submission):
                with self.assertRaises(SelfCastReductionError):
                    PartyRoles.choose(host, "A", submission)
        with self.assertRaises(SelfCastReductionError):
            PartyRoles.choose(host, "A", [("cleric", cleric_rogue.logical_object_id)])  # type: ignore[arg-type]
        with self.assertRaises(SelfCastReductionError):
            PartyRoles.choose(host, "C", ())
        with self.assertRaises(SelfCastReductionError):
            PartyRoles.choose(host, "Z", ())


class B12w3ZoneExchangeAttachmentTests(unittest.TestCase):
    """CR 701.12e: exchanging a battlefield attached card with a card in hand transfers attachment."""

    @classmethod
    def setUpClass(cls):
        fixed.FixedAttachmentActionRuntimeTests.setUpClass()
        cls.addClassCleanup(fixed.FixedAttachmentActionRuntimeTests.tearDownClass)

    def test_b12w3_701_12e_zone_exchange_transfers_attachment_atomically(self):
        helper = fixed.FixedAttachmentActionRuntimeTests()
        game = helper.session(70112051, players=4)
        engine = game.engine
        bearer = helper._battlefield_creature(engine, "A", "Mishra, Eminent One")
        outgoing = helper.add_card(engine, seat="A", name="Entry Harness Fixture", zone="battlefield", ref="B12W3_EQ_OUT")
        incoming = helper.add_card(engine, seat="A", name="Entry Harness Fixture", zone="hand", ref="B12W3_EQ_IN")
        attach_objects(
            engine.state.cards,
            outgoing,
            bearer,
            source_timestamp=outgoing.zone_timestamp,
            players=engine.state.players,
        )

        self.assertEqual(bearer.object_id, outgoing.attached_to)
        self.assertEqual([outgoing.object_id], bearer.attachments)

        # Positive: exchanging the attached Equipment with an Equipment in hand
        # detaches the outgoing card and attaches the incoming card to the same bearer.
        plan = ZoneExchangePlan.battlefield_pair(
            engine.state,
            "A",
            ContinuousObjectIdentity(outgoing.object_id, outgoing.logical_object_id),
            ContinuousObjectIdentity(incoming.object_id, incoming.logical_object_id),
        )
        self.assertIsNotNone(plan)
        self.assertTrue(plan.commit(engine, reason="b12w3_701_12e"))
        self.assertEqual("hand", outgoing.zone)
        self.assertIsNone(outgoing.attached_to)
        self.assertEqual("battlefield", incoming.zone)
        self.assertEqual(bearer.object_id, incoming.attached_to)
        self.assertEqual([incoming.object_id], bearer.attachments)

        # Negative: re-committing stale plan or swapping with phased-out bearer aborts cleanly.
        before = authoritative_state_hash(engine.state)
        self.assertFalse(plan.commit(engine, reason="b12w3_stale"))
        self.assertEqual(before, authoritative_state_hash(engine.state))

        bearer.phased_out = True
        phased_plan = ZoneExchangePlan.battlefield_pair(
            engine.state,
            "A",
            ContinuousObjectIdentity(incoming.object_id, incoming.logical_object_id),
            ContinuousObjectIdentity(outgoing.object_id, outgoing.logical_object_id),
        )
        before = authoritative_state_hash(engine.state)
        self.assertFalse(phased_plan.commit(engine, reason="b12w3_phased_bearer"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        bearer.phased_out = False

        # Negative: aura_swap rejects non-Aura Equipment atomically.
        bad_aura = ZoneExchangePlan.aura_swap(
            engine.state,
            "A",
            ContinuousObjectIdentity(incoming.object_id, incoming.logical_object_id),
            ContinuousObjectIdentity(outgoing.object_id, outgoing.logical_object_id),
        )
        before = authoritative_state_hash(engine.state)
        self.assertFalse(bad_aura.commit(engine, reason="b12w3_not_aura"))
        self.assertEqual(before, authoritative_state_hash(engine.state))


class B12w3PrepareSpellCopyTests(prep.PreparationRuntimeTests):
    """CR 723.3d: copied prepare spell retains prepare-spell status for downstream queries."""

    def test_b12w3_723_3d_copied_prepare_spell_recognized_by_downstream_query(self):
        session = self.session(723301)
        source = self.cast_prepared_creature(session, "Goblin Glasswright", mana={"R": 1, "C": 1})
        self.assertFalse(is_prepare_spell(session.engine, source))

        copy = self.prepare_copy(session, source)
        self.assertTrue(is_prepare_spell(session.engine, copy))

        twincast = self.add(session.engine, "Twincast", seat="B", zone="hand", ref="b12w3-copy-prepare")
        session.state.players["B"].mana_pool.update({"U": 2})
        self.fund(session, {"R": 1})
        action = next(
            a for a in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if a.get("card") == copy.ref
        )
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})

        original = session.state.stack[-1]
        self.assertTrue(is_prepare_spell(session.engine, original))
        self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)

        result = session.act("pilot:B", {"action_id": "cast:" + twincast.ref, "targets": [original.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        twincast_item = session.state.stack[-1]
        self.assertFalse(is_prepare_spell(session.engine, twincast_item))

        for _ in range(32):
            copied = next((item for item in session.state.stack if item.kind == "spell_copy"), None)
            if copied is not None:
                break
            step = scenario.accepted_action(self, session.act, session.pending_principals()[0], {"action_id": "pass"})
        else:
            self.fail("The prepare spell copy was not created")

        # Downstream query recognizes BOTH the original prepare spell and its stack copy.
        self.assertTrue(is_prepare_spell(session.engine, original))
        self.assertTrue(is_prepare_spell(session.engine, copied))
        self.assertTrue(is_prepare_spell(session.engine, session.state.cards[copied.card_object_id]))
        self.assertNotIn(PREPARED_FIELD, session.state.cards[source.object_id].annotations)

        # Face-down objects never match as prepare spells.
        copied_card = session.state.cards[copied.card_object_id]
        copied_card.face_down = True
        self.assertFalse(is_prepare_spell(session.engine, copied))
        copied_card.face_down = False
        self.assertTrue(is_prepare_spell(session.engine, copied))

        # Both resolve cleanly and produce 2 tokens; replay agrees.
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, len([card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]))
        self.replay(session, load=True)
