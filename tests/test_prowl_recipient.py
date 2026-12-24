"""CR 702.76a consumes actual damage to a player, including redirected damage."""

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import tempfile
import unittest

from quorune.characteristic_evaluation import type_parts

import test_fixed_public_alternative_costs as fixtures
from quorune.public_alternative_costs import (
    COMBAT_DAMAGE_HISTORY_MARKER,
    FixedPublicAlternativeCondition,
    FixedPublicAlternativeConditionKind,
    fixed_public_alternative_condition_met,
)
from quorune.record import authoritative_state_hash
from quorune.turn_history_model import TurnHistoryEvent


class ProwlRecipientTests(unittest.TestCase):
    def test_prowl_accepts_any_recorded_player_but_rejects_unknown_recipients(self):
        for recipient, eligible in (("A", True), ("B", True), ("D", True), (None, False), ("Z", False)):
            with self.subTest(recipient=recipient):
                event = TurnHistoryEvent(
                    "player_damaged", actor="A", target=recipient, amount=1,
                    types=("creature", "rogue", "assassin", COMBAT_DAMAGE_HISTORY_MARKER),
                )
                host, card = fixtures.FixedPublicAlternativeCostConditionTests.host((event,))
                host.active_seats = ("A", "B", "C")
                host.state.players["D"].in_game = False
                for kind, expected in (
                    (FixedPublicAlternativeConditionKind.PROWL, eligible),
                    (FixedPublicAlternativeConditionKind.FREERUNNING, eligible),
                ):
                    condition = FixedPublicAlternativeCondition(kind=kind)
                    self.assertEqual(
                        expected,
                        fixed_public_alternative_condition_met(host, "A", card, condition.to_dict()),
                    )

    def test_prowl_matches_one_controller_and_combat_snapshot_against_current_creature_types(self):
        def hit(actor, subtype, combat=True):
            markers = (COMBAT_DAMAGE_HISTORY_MARKER,) if combat else ()
            return TurnHistoryEvent(
                "player_damaged", actor=actor, target="C", amount=1,
                types=("artifact", "creature", "equipment", subtype, *markers),
            )

        host, card = fixtures.FixedPublicAlternativeCostConditionTests.host((
            hit("C", "rogue"), hit("A", "rogue", False), hit("A", "warrior"),
        ))
        host._type_parts = type_parts
        condition = FixedPublicAlternativeCondition(
            kind=FixedPublicAlternativeConditionKind.PROWL
        ).to_dict()
        for line, expected in (
            ("Artifact Creature — Equipment Rogue", False),
            ("Kindred Instant — Warrior", True),
            ("Creature — Rogue", False),
        ):
            with self.subTest(line=line):
                host._effective_card_data = lambda current, value=line: {"type_line": value}
                self.assertEqual(
                    expected, fixed_public_alternative_condition_met(host, "A", card, condition)
                )

    def test_prowl_self_damage_denial_privacy_source_departure_and_replay(self):
        cls = fixtures.FixedPublicAlternativeCostRuntimeTests
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        fixture = cls()
        session = fixture.session(70276092, players=4)
        engine = session.engine
        spell = fixture.add_card(session, name="Prowl Rogue", ref="PROWL-PRIVATE-70276")
        rogue = fixture.add_card(session, name="Prowl Rogue", ref="HIT", zone="battlefield")
        engine.state.players["A"].mana_pool.update({"U": 4, "B": 4})
        fixture.prepare_main(session)
        option = "prowl-alternative-ab1"
        action = fixture.cast_action(engine, spell)
        self.assertNotIn(option, fixture.options(action))
        command = {
            "action_id": action["id"], "cost_option": option,
            "pay": "manual", "payment": {"U": 1},
        }
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        # Model the damage recipient after redirection, independent of attack legality.
        rogue = engine.state.cards[rogue.object_id]
        spell = engine.state.cards[spell.object_id]
        for combat in (False, True):
            fixtures.resolve_damage_batch(
                engine,
                (
                    fixtures.DamageProposal(
                        proposal_id=f"prowl-recipient-{combat}",
                        source=fixtures.source_snapshot(engine, rogue.ref, controller="A"),
                        recipient=fixtures.recipient_snapshot(engine, "A", actor="A"),
                        amount=1, combat=combat, reason="Prowl recipient history",
                    ),
                ),
            )
            action = fixture.cast_action(engine, spell)
            self.assertEqual(combat, option in fixture.options(action))
        engine.move_card(rogue.object_id, "graveyard", log=False)
        fixture.prepare_main(session)
        action = fixture.cast_action(engine, spell)
        self.assertEqual(1, fixture.options(action)[option]["requirements"]["U"])
        for principal in ("pilot:B", "pilot:C", "pilot:D"):
            packet = json.dumps(session.packet(principal, full=True))
            self.assertNotIn(spell.ref, packet)
        session.initial_checkpoint = fixtures.checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = scenario.accepted_action(self, session.act, "pilot:A", {**command, "action_id": action["id"]})
        self.assertEqual("stack", engine.state.cards[spell.object_id].zone)
        self.assertEqual(3, engine.state.players["A"].mana_pool["U"])

        expected = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "prowl-history"
            session.save(path)
            replay = fixtures.replay_record(path, fixture.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])

    def test_prowl_rechecks_withdrawn_history_and_preserves_normal_price(self):
        cls = fixtures.FixedPublicAlternativeCostRuntimeTests
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        fixture = cls()
        session = fixture.session(70276093, players=4)
        engine = session.engine
        spell = fixture.add_card(session, name="Prowl Rogue", ref="EXPIRED")
        engine.state.players["A"].mana_pool.update({"U": 4, "B": 4})
        engine._record_turn_history(
            "player_damaged", actor="A", target="B", target_kind="player",
            amount=1, types=("creature", "rogue", COMBAT_DAMAGE_HISTORY_MARKER),
        )
        fixture.prepare_main(session)
        action = fixture.cast_action(engine, spell)
        option = "prowl-alternative-ab1"
        self.assertIn(option, fixture.options(action))
        # Isolate an empty history while preserving the same card,
        # priority and enough mana for both prices.
        engine.state.turn_history.events.clear()
        fixture.prepare_main(session)
        fresh = fixture.cast_action(engine, spell)
        self.assertEqual({"normal"}, set(fixture.options(fresh)))
        before = authoritative_state_hash(engine.state)
        result = scenario.rejected_action_without_message(self, session.act, "pilot:A", {
            "action_id": fresh["id"], "cost_option": option, "pay": "auto",
        })
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", engine.state.cards[spell.object_id].zone)
        result = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": fresh["id"], "cost_option": "normal", "pay": "auto",
        })
        self.assertEqual("stack", engine.state.cards[spell.object_id].zone)
