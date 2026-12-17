"""CR 303.1, 304.1, 304.5, 306.1 and 307.5. Four-seat timing boundaries."""

import tempfile
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace

from common import ROOT
import test_temporary_cast_restrictions as restrictions
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase
from quorune.cast_timing import (
    ActionWindow,
    CastTimingPermission,
    cast_timing_is_legal,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.temporary_cast_restrictions import active_temporary_cast_restrictions
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database


class ActionWindowTests(unittest.TestCase):
    def test_priority_and_phase_are_independent_of_spell_permission(self):
        # No cards, players or casting prohibitions are available to the window query.
        for priority, active, phase, occupied in product(
            ("A", "B", None), "AB", ("precombat_main", "postcombat_main", "combat"), (False, True)
        ):
            with self.subTest(priority=priority, active=active, phase=phase, occupied=occupied):
                state = SimpleNamespace(
                    priority_player=priority, active_player=active, phase=phase,
                    stack=["other"] if occupied else [], config=SimpleNamespace(strict_timing=True),
                )
                main = active == "A" and phase != "combat" and not occupied
                snapshot = ActionWindow.capture(state, "A")
                self.assertEqual(priority == "A", snapshot.has_priority)
                self.assertEqual(main and priority == "A", snapshot.as_sorcery)
                # The face gate is also called from permission probes before priority.
                for card_type in ("Enchantment", "Planeswalker", "Artifact", "Creature", "Sorcery"):
                    self.assertEqual(main, cast_timing_is_legal(state, "A", card_type))
                    self.assertTrue(cast_timing_is_legal(state, "A", card_type, (CastTimingPermission(),)))
                self.assertTrue(cast_timing_is_legal(state, "A", "Instant"))
                state.config.strict_timing = False
                self.assertTrue(cast_timing_is_legal(state, "A", "Enchantment"))
                self.assertFalse(cast_timing_is_legal(state, "A", "Artifact Land", (CastTimingPermission(),)))
                state.stack.append("new spell")
                state.priority_player = None
                self.assertEqual(main and priority == "A", snapshot.as_sorcery)


class HandTimingTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = restrictions.TemporaryCastRestrictionTests.session
    add = restrictions.TemporaryCastRestrictionTests.add
    prepare = restrictions.TemporaryCastRestrictionTests.prepare
    checkpoint = restrictions.TemporaryCastRestrictionTests.checkpoint
    resolve = restrictions.TemporaryCastRestrictionTests.resolve
    replay = restrictions.TemporaryCastRestrictionTests.replay
    private_replay = restrictions.TemporaryCastRestrictionTests.private_replay
    priority = restrictions.TemporaryCastRestrictionTests.priority
    offered = restrictions.TemporaryCastRestrictionTests.offered

    def cast(self, game, seat, source, targets=(), payment=None):
        self.priority(game, seat)
        self.assertIn("cast:" + source.ref, {row["id"] for row in self.offered(game, seat)})
        result = game.act("pilot:" + seat, {
            "action_id": "cast:" + source.ref, "targets": list(targets),
            "pay": "manual", "payment": payment,
        })
        self.assertTrue(result.ok, result.summary)

    blocked = restrictions.TemporaryCastRestrictionTests.blocked

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        path = Path(folder.name) / "hand-timing.sqlite3"
        build_fixture_database([
            ROOT / f"tests/fixtures/{family}-cards.json"
            for family in ("bound-effect-program", "attached-protection", "temporary-cast-restriction",
                           "archangel-elspeth", "ability-source-counter", "classic-flash")
        ], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Hand timing", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def assert_spell(self, game, source, seat):
        item = game.state.stack[-1]
        self.assertEqual(("spell", source.object_id, seat), (item.kind, item.card_object_id, item.controller))
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertNotIn(source.object_id, game.state.players[seat].zones["hand"])

    def test_enchantment_waits_for_empty_main(self):
        game = self.session(2481601)
        body = self.add(game.engine, "Grizzly Bears")
        aura = self.add(game.engine, "Black Ward", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        self.prepare(game, mana={"W": 1, "R": 1})
        self.checkpoint(game)
        self.cast(game, "A", bolt, ["B"], {"R": 1})
        self.assert_spell(game, bolt, "A")
        self.blocked(game, "A", aura, {"targets": [body.ref], "pay": "manual", "payment": {"W": 1}})
        self.assertEqual("hand", game.state.cards[aura.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", aura, [body.ref], {"W": 1})
        self.assert_spell(game, aura, "A")
        self.private_replay(game, private)

    def test_instant_in_opponent_upkeep_needs_priority(self):
        game = self.session(2481602)
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        state = game.state
        state.started = True
        state.active_player = "A"
        state.phase, state.step = "beginning", "upkeep"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        state.players["B"].mana_pool.update({"R": 2})
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        self.reject(game, "B", {"action_id": "cast:" + bolt.ref, "targets": ["A"],
                                "pay": "manual", "payment": {"R": 1}})
        self.assertEqual("hand", state.cards[bolt.object_id].zone)
        self.cast(game, "B", bolt, ["A"], {"R": 1})
        self.assertEqual(("A", "upkeep"), (game.state.active_player, game.state.step))
        self.assert_spell(game, bolt, "B")
        self.assertIsNone(self.resolve(game))
        self.priority(game, "B")
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        self.assertEqual(1, game.state.players["B"].mana_pool["R"])
        self.blocked(game, "B", bolt, {"targets": ["A"], "pay": "manual", "payment": {"R": 1}})
        self.private_replay(game, private)

    def test_planeswalker_requires_own_main(self):
        for active in "AB":
            with self.subTest(active=active):
                game = self.session(2481603)
                walker = self.add(game.engine, "Archangel Elspeth", zone="hand")
                private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
                payment = {"W": 2, "C": 2}
                self.prepare(game, active=active, mana=payment)
                self.checkpoint(game)
                if active == "A":
                    self.cast(game, "A", walker, payment=payment)
                    self.assert_spell(game, walker, "A")
                else:
                    self.blocked(game, "A", walker, {"pay": "manual", "payment": payment})
                    self.assertEqual("hand", game.state.cards[walker.object_id].zone)
                self.private_replay(game, private)

    def test_resolution_cast_outside_priority_does_not_choose_intrinsic_flash(self):
        game = self.session(2481605)
        cascade = self.add(game.engine, "Violent Outburst", zone="hand")
        aura = self.add(game.engine, "Lightning Reflexes", zone="hand")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears")
        game.engine.move_card(aura.object_id, "library", position="top", log=False)
        mana = {"G": 1, "R": 1, "C": 1}
        self.prepare(game, mana=mana)
        self.checkpoint(game)
        self.assertTrue(ActionWindow.capture(game.state, "A").as_sorcery)
        self.cast(game, "A", cascade, payment=mana)
        decision = self.resolve(game)
        self.assertEqual("selection.exile_cast", decision.kind)
        window = ActionWindow.capture(game.state, "A")
        self.assertFalse(window.as_sorcery)
        result = game.act("pilot:A", {"action_id": "cast", "targets": [creature.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assert_spell(game, aura, "A")
        self.assertFalse(game.state.delayed_triggers)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[aura.object_id].zone)
        self.assertFalse(game.state.delayed_triggers)
        self.private_replay(game, private)

    def test_priority_activation_and_sorcery_activation_under_silence(self):
        game = self.session(2481604)
        # The active player starts without any cards. B casts Silence, then
        # another instant to create an occupied stack under the prohibition.
        for oid in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(oid, "library", log=False)
        silence = self.add(game.engine, "Silence", seat="B", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        speaker = self.add(game.engine, "Llanowar Loamspeaker")
        speaker.acquired_control_turn_count = -1
        land = self.add(game.engine, "Plains")
        pinger = self.add(game.engine, "Prodigal Pyromancer")
        pinger.acquired_control_turn_count = -1
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        self.prepare(game, actor="B", active="A", mana={"W": 1, "R": 1})
        self.checkpoint(game)
        self.cast(game, "B", silence, payment={"W": 1})
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        self.assertFalse(game.state.players["A"].zones["hand"])
        restriction, = active_temporary_cast_restrictions(game.engine, "A")
        self.assertEqual("any", restriction.restriction.spell_kind)
        actions = self.offered(game, "A")
        animate, = (row["id"] for row in actions
                    if row["id"].startswith("activate:" + speaker.ref + ":") and row.get("target_schema"))
        damage, = (row["id"] for row in actions if row["id"].startswith("activate:" + pinger.ref + ":"))
        instant_command = {"action_id": damage, "targets": ["D"], "pay": "auto"}
        sorcery_command = {"action_id": animate, "targets": [land.ref], "pay": "auto"}
        self.priority(game, "B")
        self.reject(game, "A", instant_command)
        self.reject(game, "A", sorcery_command)
        self.cast(game, "B", bolt, ["D"], {"R": 1})
        self.priority(game, "A")
        options = {row["id"] for row in self.offered(game, "A")}
        self.assertNotIn(animate, options)
        self.reject(game, "A", sorcery_command)
        # The explicit instruction is also a priority window, even though
        # casting an instant would be prohibited and there is none in hand.
        for speed, expected in (("an instant", ("payable", None)), ("a sorcery", ("unavailable", "sorcery_timing"))):
            ability, = parse_activated_abilities(
                card_name="Window witness", oracle_text=f"{{0}}: Draw a card. Activate only as {speed}.",
            )
            self.assertEqual(expected, game.engine._ability_availability("A", pinger, ability))
        self.assertIn(damage, options)
        result = game.act("pilot:A", instant_command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[pinger.object_id].tapped)
        self.assertEqual(2, len(game.state.stack))
        self.assertEqual(pinger.object_id, game.state.stack[-1].source_object_id)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        self.assertEqual(36, game.state.players["D"].life)
        self.assertFalse(game.state.players["A"].zones["hand"])
        self.assertTrue(active_temporary_cast_restrictions(game.engine, "A"))
        self.assertIn(animate, {row["id"] for row in self.offered(game, "A")})
        result = game.act("pilot:A", sorcery_command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[speaker.object_id].tapped)
        self.assertEqual(speaker.object_id, game.state.stack[-1].source_object_id)
        self.private_replay(game, private)
