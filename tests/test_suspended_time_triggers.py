"""Issued suspend actions, opponent events, independent triggers and real last-counter play."""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.card_programs.validation import rulings_source_hash
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.haste import has_effective_haste
from quorune.oracle_ir import compile_oracle_card
from quorune.preflight import semantic_preflight
from quorune.record import authoritative_state_hash
from quorune.rules import suspended_time_triggers as time
from quorune.rules.capabilities import load_default_capability_registry, read_capability_registry_document
from quorune.suspend import SUSPEND_CAST_SEMANTIC_KEY, SUSPEND_UPKEEP_SEMANTIC_KEY, suspended_card_spec
from test_controller_creature_keyword_absence import register_card
import test_suspend_rules as suspend_cases


PROFILE = "commander_review"
KRAKEN = "Deep-Sea Kraken"
NIHILITH = "Nihilith"
NAMES = (KRAKEN, NIHILITH)
IDS = ("54de4a7f-86f4-4029-80f7-bc25d6509cc8", "c235fda2-1a8d-4ac7-9a23-784529a520f0")
COUNTS = (9, 7)
COSTS = ({"C": 2, "U": 1}, {"C": 1, "B": 1})
EVENTS = ("spell.cast", "card.enter_graveyard")
ORACLE = ("812e9678fdfc70d6ba9825a90d04454848195547cf903d221442fe746aa02858",
          "0de02520f3c04ff8323e5c08a13cfd9b2a39f5b0ebdcc794a0c5b6e75d5ec8be")
RULINGS = ("dc3d591f4d83943ecd18562e7d501b2a9179c0b0b1ce3931e193f529e47c71c0",
           "92585e54c33167247dbd82746c6e55e0d80ad8fb2d415cef161ddad52803ddb2")


class SuspendedTimeTriggerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Public suspension", [DeckEntry(commander, 1, "commander"),
                                                         DeckEntry("Plains", 30)], [commander])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _deny(self, game, seat, cmd):
        before = authoritative_state_hash(game.state)
        journal = len(game.commands), tuple(e.event_id for e in game.state.events)
        scenario.rejected_action(self, game.act, "pilot:" + seat, cmd)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(journal, (len(game.commands), tuple(e.event_id for e in game.state.events)))

    def _act(self, game, seat, **cmd):
        scenario.accepted_action(self, game.act, "pilot:" + seat, cmd)

    def _choice(self, game, choice="apply", actor="A"):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, list(decision.actors)))
        self._act(game, actor, action_id="choose", choice=choice)

    def _time(self, game, card):
        return game.state.cards[card.object_id].counters.get("time", 0)

    def _occurrences(self, game, card):
        return [row for row in game.state.stack if row.source_object_id == card.object_id
                and row.semantic_key == f"{card.oracle_id}:trigger:front:n3"]

    def _check(self, game, card, index, player):
        row, = self._occurrences(game, card)
        self.assertEqual(("triggered_ability", card.owner, [], "exile", card.logical_object_id, EVENTS[index]),
                         (row.kind, row.controller, row.targets, row.context["source_zone"],
                          row.context["source_logical_object_id"], row.context["event"]))
        self.assertEqual(player, row.context["owner" if index else "controller"])
        return row

    def _suspend(self, index, seed, *, denied=False):
        game = self.session(seed)
        card = self.add(game.engine, NAMES[index], zone="hand", ref="suspended-source-probe-19")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, card, mana=COSTS[index])
        action = suspend_cases.SuspendRuntimeTests.suspend_action(game, card)
        cmd = {"action_id": action["id"], "pay": "auto"}
        if denied:
            game.state.players["A"].mana_pool["C"] = 0
            scenario.prepare_checkpoint(self, game)
            self._deny(game, "A", cmd)
            scenario.prepare_checkpoint(self, game, mana=COSTS[index])
            cmd["action_id"] = suspend_cases.SuspendRuntimeTests.suspend_action(game, card)["id"]
            self._deny(game, "B", cmd)
            self._deny(game, "A", {**cmd, "x": 1})
            self.assertNotIn(card.ref, str(game.packet("pilot:B", full=True)))
            self.assertEqual("hand", game.state.cards[card.object_id].zone)
            game = self.replay(game, load=True)
        before = len(game.state.events)
        self._act(game, "A", **cmd)
        current = game.state.cards[card.object_id]
        self.assertEqual(("exile", False, COUNTS[index]), (current.zone, current.face_down, self._time(game, card)))
        self.assertIsNotNone(suspended_card_spec(game.engine, current))
        self.assertFalse(game.state.stack)
        self.assertFalse(any(e.code == "spell.cast" for e in game.state.events[before:]))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        for actor in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertIn(current.ref, str(game.packet(actor, full=True)["state"]))
        self.replay(game, load=True)
        return game, current

    def _cast_and_block(self, index, blocker, *, allowed, strip=False):
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.continuous_effects import (
            ContinuousEffect, ContinuousOperation, Layer, ContinuousEffectDuration,
            ContinuousEffectOrigin, ContinuousObjectIdentity,
        )

        game = self.session(60302400 + index)
        card = self.add(game.engine, NAMES[index], zone="hand", ref="ordinary")
        rival = self.add(game.engine, blocker, seat="B")
        scenario.prepare_checkpoint(self, game, card, mana=({"C": 7, "U": 3}, {"C": 4, "B": 2})[index])
        self.cast_for(game, "A", card)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(card.object_id, game.state.stack[-1].card_object_id)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[card.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertFalse(has_effective_haste(game.engine, current))
        self.replay(game, load=True)
        current.acquired_control_turn_count = -1
        if strip:
            commit_continuous_effect(game.state, ContinuousEffect(
                effect_id="remove-kraken", source_id="rule-check", layer=Layer.ABILITY, sublayer="6",
                timestamp=game.engine._next_zone_timestamp(), operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(ContinuousObjectIdentity(object_id=current.object_id,
                                                        logical_object_id=current.logical_object_id),)))
        attackers = [(current, "B")]
        if not allowed:
            # B must have a real block to choose. Zero power preserves the damage check.
            companion = self.add(game.engine, "Phyrexian Walker", ref="legal-block")
            companion.acquired_control_turn_count = -1
            attackers.append((companion, "B"))
        scenario.prepare_checkpoint(self, game)
        self.attack(game, attackers)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        choices = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertEqual(allowed, current.ref in choices.get(rival.ref, ()))
        if not allowed:
            self.assertIn(companion.ref, choices[rival.ref])
        attempt = {"action_id": "block", "blocks": {rival.ref: current.ref}}
        before = game.state.players["B"].life
        if allowed:
            self._act(game, "B", **attempt)
        else:
            self._deny(game, "B", attempt)
            self._act(game, "B", action_id="block", blocks={})
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(0 if allowed else (6, 4)[index], before - game.state.players["B"].life)
        self.replay(game, load=True)

    def test_kraken_printed_and_normal_cast(self):
        for blocker, strip in (("Grizzly Bears", False), ("Healer's Hawk", False), ("Grizzly Bears", True)):
            with self.subTest(blocker=blocker, strip=strip):
                self._cast_and_block(0, blocker, allowed=strip, strip=strip)

    def test_nihilith_printed_and_normal_cast(self):
        for blocker in ("Grizzly Bears", "Typhoid Rats", "Ornithopter"):
            with self.subTest(blocker=blocker):
                self._cast_and_block(1, blocker, allowed=blocker != "Grizzly Bears")

    def _upkeep(self, index):
        game, card = self._suspend(index, 60302410 + index, denied=True)
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests
        for seat in "BA":
            ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, seat)
            items = [item for item in game.state.stack if item.source_object_id == card.object_id]
            self.assertEqual([SUSPEND_UPKEEP_SEMANTIC_KEY] if seat == "A" else [], [i.semantic_key for i in items])
            self.assertFalse(self._occurrences(game, card))
            self.assertIsNone(self.resolve(game))
            self.assertEqual(COUNTS[index] - int(seat == "A"), self._time(game, card))
            self.replay(game, load=True)

    def test_kraken_suspend_and_upkeep(self):
        self._upkeep(0)

    def test_nihilith_suspend_and_upkeep(self):
        self._upkeep(1)


    def _bolt(self, game, seat="B", *, ref="event-spell"):
        bolt = self.add(game.engine, "Lightning Bolt", seat=seat, zone="hand", ref=ref)
        game.state.players[seat].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, game, bolt)
        self.cast_for(game, seat, bolt, ["D"])
        return bolt

    def _trigger(self, game, card, index):
        bolt = self._bolt(game)
        if index:
            self.assertFalse(self._occurrences(game, card))
            self.resolve_top(game)
            self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        row = self._check(game, card, index, "B")
        self.assertEqual(bolt.ref, row.context["card"])
        self.assertEqual("stack" if index else "hand", row.context["from"])
        return row

    def _opponents(self, index):
        from quorune.rules.variant_spec import Variant, VariantSpec

        for n, caster in enumerate("ABC"):
            with self.subTest(caster=caster):
                game, source = self._suspend(index, 60302420 + n + 4 * index)
                order = tuple(game.state.turn_order)
                variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order, teams=("blue", "blue", "red", "red"))
                game.state.config.multiplayer = variant
                game.state.influence_snapshot = variant.turn_start(order).influence
                self._bolt(game, caster)
                if index:
                    self.resolve_top(game)
                if caster == "C":
                    self._check(game, source, index, caster)
                    if index:
                        self._choice(game)
                else:
                    self.assertFalse(self._occurrences(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(COUNTS[index] - int(caster == "C"), self._time(game, source))
                self.replay(game, load=True)

    def test_kraken_occurrences_and_opponents(self):
        self._opponents(0)
        self._copies_and_activations(0)
        game, source = self._suspend(0, 60302431)
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand", seat="B")
        counter = self.add(game.engine, "Counterspell", zone="hand")
        game.state.players["B"].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, game, mana={"U": 2})
        self.priority(game, "B")
        bad = {"action_id": self.action(game, "B", bolt)["id"], "pay": "auto", "targets": ["missing"]}
        self._deny(game, "B", bad)
        self.assertFalse(self._occurrences(game, source))
        self.cast_for(game, "B", bolt, ["D"])
        original = self._check(game, source, 0, "B")
        spell = game.state.stack[-2]
        self.assertEqual(spell.ref, original.context["stack"])
        self.cast_for(game, "A", counter, [spell.ref])
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((8, 40), (self._time(game, source), game.state.players["D"].life))
        self.replay(game, load=True)

        # An actual cast from exile during resolution is also observed.
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests

        game, source = self._suspend(0, 60302436)
        other = self.add(game.engine, NIHILITH, zone="hand", seat="B", ref="free-suspend")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana=COSTS[1])
        offer = suspend_cases.SuspendRuntimeTests.suspend_action(game, other)
        self._act(game, "B", action_id=offer["id"], pay="auto")
        game.state.cards[other.object_id].counters["time"] = 1
        ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, "B")
        self.assertEqual("selection.exile_cast", self.resolve(game).kind)
        self._act(game, "B", action_id="cast")
        row = self._check(game, source, 0, "B")
        self.assertEqual(("exile", other.ref), (row.context["from"], row.context["card"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((8, "battlefield"), (self._time(game, source), game.state.cards[other.object_id].zone))
        self.replay(game, load=True)

        # Casting a zero-price spell is still an ordinary cast.
        game, source = self._suspend(0, 60302432)
        free = self.add(game.engine, "Memnite", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        self.cast_for(game, "B", free)
        self._check(game, source, 0, "B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual((8, "battlefield"), (self._time(game, source), game.state.cards[free.object_id].zone))
        self.replay(game, load=True)

    def test_nihilith_occurrences_and_opponents(self):
        self._opponents(1)
        self._copies_and_activations(1)
        self._discard()
        game, source = self._suspend(1, 60302433)
        creature = self.add(game.engine, "Grizzly Bears", seat="C")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        kill = self.add(game.engine, "Murder", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 1, "B": 2})
        self.cast_for(game, "A", steal, [creature.ref], reserve={"C": 1, "B": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[creature.object_id].controller)
        self.cast_for(game, "A", kill, [creature.ref])
        self.resolve_top(game)
        row = self._check(game, source, 1, "C")
        self.assertEqual(("A", "battlefield"), (row.context["previous_controller"], row.context["from"]))
        self._choice(game)
        self.assertEqual(6, self._time(game, source))
        self.replay(game, load=True)

        game, source = self._suspend(1, 60302434)
        counter = self.add(game.engine, "Counterspell", zone="hand")
        game.state.players["A"].mana_pool["U"] = 2
        bolt = self._bolt(game)
        self.cast_for(game, "A", counter, [game.state.stack[-1].ref])
        self.resolve_top(game)
        row = self._check(game, source, 1, "B")
        self.assertEqual((bolt.ref, "stack"), (row.context["card"], row.context["from"]))
        self._choice(game, "decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(7, self._time(game, source))
        self.replay(game, load=True)

        game, source = self._suspend(1, 60302435)
        rest = self.add(game.engine, "Rest in Peace")
        mill = self.add(game.engine, "Thought Scour", zone="hand")
        scenario.prepare_checkpoint(self, game, rest, mana={"U": 1})
        self.cast_for(game, "A", mill, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(game.state.players["B"].zones["exile"]))
        self.assertFalse(game.state.players["B"].zones["graveyard"])
        self.assertEqual(7, self._time(game, source))
        self.replay(game, load=True)

    def _order(self, game, count):
        actor, = game.state.pending_decision.actors
        self.assertEqual("A", actor)
        prompt = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("trigger.order", prompt["kind"])
        refs = [row["id"] for row in prompt["ctx"]["triggers"]]
        self.assertEqual(count, len(set(refs)))
        self._deny(game, "B", {"action_id": "order", "triggers": refs})
        self._act(game, actor, action_id="order", triggers=refs)
        return refs

    def test_kraken_batch_and_stack_order(self):
        self._two_owners(0)
        game, first = self._suspend(0, 60302440)
        second = self.add(game.engine, KRAKEN, zone="hand", ref="second-kraken")
        scenario.prepare_checkpoint(self, game, mana=COSTS[0])
        offer = suspend_cases.SuspendRuntimeTests.suspend_action(game, second)
        self._act(game, "A", action_id=offer["id"], pay="auto")
        self._bolt(game)
        if game.state.pending_decision.kind == "trigger.order":
            self._order(game, 2)
        a = self._check(game, first, 0, "B")
        b = self._check(game, second, 0, "B")
        self.assertNotEqual(a.ref, b.ref)
        self.assertEqual(a.context["stack"], b.context["stack"])
        self.assertEqual(3, len(game.state.stack))
        self.assertEqual("spell", game.state.stack[0].kind)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([8, 9], sorted(self._time(game, card) for card in (first, second)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([8, 8], [self._time(game, card) for card in (first, second)])
        self.assertEqual(37, game.state.players["D"].life)
        self.replay(game, load=True)

    def test_nihilith_batch_and_stack_order(self):
        self._two_owners(1)
        game, source = self._suspend(1, 60302441)
        mill = self.add(game.engine, "Thought Scour", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game)
        self.cast_for(game, "B", mill, ["C"])
        self.assertEqual("trigger.order", self.resolve(game).kind)
        game = self.replay(game, load=True)
        self._order(game, 3)
        rows = self._occurrences(game, source)
        self.assertCountEqual([("library", "C"), ("library", "C"), ("stack", "B")],
                              [(r.context["from"], r.context["owner"]) for r in rows])
        self.assertEqual(3, len({r.context["card_object_identity"] for r in rows}))
        for decision, expected in (("apply", 6), ("decline", 6), ("apply", 5)):
            self._choice(game, decision)
            self.assertEqual(expected, self._time(game, source))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)


    def _copies_and_activations(self, index):
        game, source = self._suspend(index, 60302530 + index)
        make = self.add(game.engine, "Raise the Alarm", zone="hand")
        echo = self.add(game.engine, "Twincast", seat="B", zone="hand")
        burn = self.add(game.engine, "Lightning Bolt", zone="hand")
        ring = self.add(game.engine, "Sol Ring", seat="B")
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, make, echo, ring, mana={"C": 1, "W": 1, "R": 1})
        self.priority(game, "B")
        offers = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana, = [row for row in offers if row.get("mana_ability") and ring.ref in row["id"]]
        self._act(game, "B", action_id=mana["id"], pay="auto")
        self.assertFalse(self._occurrences(game, source))
        self.cast_for(game, "A", make, reserve={"R": 1})
        self.cast_for(game, "B", echo, [game.state.stack[-1].ref])
        if index:
            self.resolve_top(game)
            self.assertEqual("stack", self._check(game, source, index, "B").context["from"])
            self._choice(game)
        else:
            self._check(game, source, index, "B")
            self.resolve_top(game)
            self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assertFalse(self._occurrences(game, source))
        self.assertIsNone(self.resolve(game))
        token = next(c for c in game.state.cards.values() if c.controller == "B" and c.is_token)
        self.cast_for(game, "A", burn, [token.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(COUNTS[index] - 1, self._time(game, source))
        self.replay(game, load=True)

    def _two_owners(self, index):
        game, source = self._suspend(index, 60302540 + index)
        other = self.add(game.engine, NAMES[index], seat="C", zone="hand", ref="seat-c-suspension")
        scenario.prepare_checkpoint(self, game, actor="C", active="C", mana=COSTS[index])
        offer = suspend_cases.SuspendRuntimeTests.suspend_action(game, other)
        self._act(game, "C", action_id=offer["id"], pay="auto")
        self._bolt(game)
        if index:
            self.resolve_top(game)
        self.assertEqual(["A", "C"], [row.controller for row in game.state.stack if row.kind == "triggered_ability"])
        self._check(game, game.state.cards[source.object_id], index, "B")
        self._check(game, game.state.cards[other.object_id], index, "B")
        if index:
            self._choice(game, actor="C")
            self._choice(game, "decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual((COUNTS[index] - int(not index), COUNTS[index] - 1),
                         (self._time(game, source), self._time(game, other)))
        self.replay(game, load=True)

    def _discard(self):
        game, source = self._suspend(1, 60302545)
        spell = self.add(game.engine, "Thrill of Possibility", seat="B", zone="hand")
        cost = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"R": 1, "C": 1})
        offer = self.action(game, "B", spell)
        self._act(game, "B", action_id=offer["id"], pay="auto", discard_cards=[cost.ref])
        self.assertEqual(cost.ref, self._check(game, source, 1, "B").context["card"])
        self._choice(game)
        self.resolve_top(game)
        self.assertEqual(spell.ref, self._check(game, source, 1, "B").context["card"])
        self._choice(game)
        self.assertEqual(5, self._time(game, source))
        self.replay(game, load=True)


    @staticmethod
    def _arrange_no_time(source):
        # Seed the intervening state without publishing another last-counter event.
        source.counters.pop("time")
        source.keyword_counter_timestamps.pop("time", None)

    def _intervening(self, index):
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.continuous_effects import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer,
        )

        for n, change in enumerate(("zero", "hand", "reentry", "lost", "extra", "countered")):
            with self.subTest(change=change):
                game, source = self._suspend(index, 60302450 + 10 * index + n)
                stifle = self.add(game.engine, "Stifle", zone="hand")
                game.state.players["A"].mana_pool["U"] = 1
                row = self._trigger(game, source, index)
                before = source.logical_object_id
                if change == "countered":
                    self.cast_for(game, "A", stifle, [row.ref])
                    self.resolve_top(game)
                    self.assertFalse(self._occurrences(game, source))
                    self.assertEqual(COUNTS[index], self._time(game, source))
                    self.assertIsNone(self.resolve(game))
                    self.replay(game, load=True)
                    continue
                if change in ("hand", "reentry"):
                    game.engine.move_card(source.object_id, "hand", reason="Leave before resolving")
                    if change == "reentry":
                        game.engine.move_card(source.object_id, "exile", reason="Different exile object")
                        game.state.cards[source.object_id].counters["time"] = COUNTS[index]
                    self.assertNotEqual(before, game.state.cards[source.object_id].logical_object_id)
                elif change == "lost":
                    commit_continuous_effect(game.state, ContinuousEffect(
                        effect_id="remove-live-suspend", source_id="ability-loss",
                        layer=Layer.ABILITY, sublayer="6", timestamp=game.engine._next_zone_timestamp(),
                        operations=(ContinuousOperation("remove_all_abilities"),),
                        origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                        locked_objects=(ContinuousObjectIdentity(object_id=source.object_id,
                                                                logical_object_id=before),)))
                    self.assertIsNone(suspended_card_spec(game.engine, source))
                elif change == "zero":
                    self._arrange_no_time(source)
                else:
                    source.counters["time"] += 2
                amount = self._time(game, source)
                self.checkpoint(game)
                if change == "extra" and index:
                    self._choice(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(amount - int(change == "extra"), self._time(game, source))
                removed = [e.details["stack"] for e in game.state.events if e.code == "stack.trigger.removed"]
                self.assertEqual(change != "extra", row.ref in removed)
                self.replay(game, load=True)
        for change in ("zero", "hidden"):
            with self.subTest(discovery=change):
                game, source = self._suspend(index, 60302470 + index)
                if change == "hidden":
                    source.face_down = True
                else:
                    self._arrange_no_time(source)
                self._bolt(game)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(self._occurrences(game, source))
                self.assertEqual(0 if change == "zero" else COUNTS[index], self._time(game, source))

    def test_kraken_intervening_and_incarnation(self):
        self._intervening(0)

    def test_nihilith_intervening_and_incarnation(self):
        self._intervening(1)

    def _removal(self, index):
        game, source = self._suspend(index, 60302480 + index)
        pending = self._trigger(game, source, index)
        game = self.replay(game, load=True)
        cmd = {"action_id": "choose", "choice": "apply"}
        if index:
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(["A"], game.state.pending_decision.actors)
            for seat in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                self.assertIsNone(game.packet(seat, full=True)["decision"])
            self._deny(game, "B", cmd)
            self._deny(game, "A", {**cmd, "choice": "invent"})
            self._deny(game, "A", {**cmd, "card": source.ref, "amount": 2})
            game = self.replay(game, load=True)
            stale = self.replay(game, load=True)
            stale.engine.move_card(source.object_id, "hand", reason="Expired offer")
            self._deny(stale, "A", cmd)
            self._act(game, "A", **cmd)
        else:
            self._deny(game, "A", cmd)
            self.resolve_top(game)
        self.assertEqual(COUNTS[index] - 1, self._time(game, source))
        self._deny(game, "A", cmd)
        event, = [e for e in game.state.events if e.code == "effect.suspended_time"]
        self.assertEqual((pending.ref, source.ref, 1),
                         tuple(event.details[k] for k in ("stack", "card", "removed")))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        # Independent negative controls at the live permission and mutation sites.
        for n, control in enumerate(("prohibited", "omitted")):
            with self.subTest(control=control):
                game, source = self._suspend(index, 60302482 + index * 2 + n)
                self._trigger(game, source, index)
                if control == "prohibited":
                    with patch("quorune.semantic_runtime.counter_permissions.removal_prohibited",
                               return_value=True) as blocked:
                        self.assertIsNone(self.resolve(game))
                        self.assertTrue(blocked.called)
                else:
                    with patch.object(time, "remove_one_time_counter", return_value=None) as absent:
                        if index:
                            self._choice(game)
                        self.assertIsNone(self.resolve(game))
                        absent.assert_called_once()
                self.assertEqual(COUNTS[index], self._time(game, source))
                self.assertFalse(any(e.code == "effect.suspended_time" for e in game.state.events))
        self.assertTrue(callable(time.remove_one_time_counter))

    def test_kraken_removal_and_replay(self):
        self._removal(0)

    def test_nihilith_removal_and_replay(self):
        self._removal(1)

    def _last(self, index):
        for n, mode in enumerate(("cast", "decline", "stifle", "blocked", "tax")):
            with self.subTest(mode=mode):
                game, source = self._suspend(index, 60302500 + 10 * index + n)
                if mode == "cast":
                    # Reach one naturally through separately paid opponent events.
                    copies = [self.add(game.engine, "Lightning Bolt", seat="B", zone="hand",
                                       ref=f"prefix-bolt-{i}") for i in range(COUNTS[index] - 1)]
                    game.state.players["B"].mana_pool["R"] = len(copies)
                    scenario.prepare_checkpoint(self, game)
                    for i, spell in enumerate(copies):
                        self.cast_for(game, "B", spell, ["C"])
                        if index:
                            self._choice(game)
                        self.assertIsNone(self.resolve(game))
                        self.assertEqual(COUNTS[index] - 1 - i, self._time(game, source))
                    self.replay(game, load=True)
                else:
                    # Isolate response windows on the same actual exile object.
                    source.counters["time"] = 1
                stifle = self.add(game.engine, "Stifle", zone="hand")
                game.state.players["A"].mana_pool["U"] = 1
                if mode == "blocked":
                    prohibition = self.add(game.engine, "Drannith Magistrate", seat="C")
                    self.assert_closed(game, prohibition)
                if mode == "tax":
                    self.add(game.engine, "Sphere of Resistance", seat="C")
                    game.state.players["B"].mana_pool["C"] = 1
                self._trigger(game, source, index)
                if index:
                    self._choice(game)
                else:
                    self.resolve_top(game)
                self.assertEqual(0, self._time(game, source))
                current = game.state.cards[source.object_id]
                self.assertEqual("exile", current.zone)
                self.assertIsNone(suspended_card_spec(game.engine, current))
                last, = [r for r in game.state.stack if r.semantic_key == SUSPEND_CAST_SEMANTIC_KEY]
                self.assertEqual((source.object_id, "A"), (last.source_object_id, last.controller))
                self.assertEqual(last.ref, game.state.stack[-1].ref)
                self.assertEqual(1 if index else 2, len(game.state.stack))
                game = self.replay(game, load=True)
                if mode == "stifle":
                    self.cast_for(game, "A", stifle, [last.ref])
                elif mode != "blocked":
                    decision = self.resolve(game)
                    self.assertEqual(("selection.exile_cast", ["A"]), (decision.kind, list(decision.actors)))
                    self._deny(game, "B", {"action_id": "cast"})
                    self._deny(game, "A", {"action_id": "cast", "cost_option": "normal"})
                    if mode == "tax":
                        option, = decision.payload_by_actor["A"]["cast_options"]
                        self.assertEqual(1, option["requirements"]["GENERIC"])
                    game = self.replay(game, load=True)
                    self._act(game, "A", action_id="decline" if mode == "decline" else "cast")
                    if mode != "decline":
                        self.assertEqual(source.object_id, game.state.stack[-1].card_object_id)
                        self.assertEqual(0 if mode == "tax" else 1, sum(game.state.players["A"].mana_pool.values()))
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[source.object_id]
                self.assertEqual("battlefield" if mode in ("cast", "tax") else "exile", card.zone)
                self.assertEqual(37, game.state.players["D"].life)
                self.replay(game, load=True)
                if mode in ("cast", "tax"):
                    self.assertTrue(has_effective_haste(game.engine, card))
                    game.engine.change_control(card.object_id, "C", reason="Control changes after suspend cast")
                    self.assertFalse(has_effective_haste(game.engine, card))

    def test_kraken_final_counter(self):
        self._last(0)

    def test_nihilith_final_counter(self):
        self._last(1)


    def _closure(self, index):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        source = self.db.lookup(NAMES[index], fuzzy=False)
        self.assertEqual(IDS[index], source.oracle_id)
        self.assertEqual((("{7}{U}{U}{U}", "6", "6"), ("{4}{B}{B}", "4", "4"))[index],
                         (source.mana_cost, source.power, source.toughness))
        self.assertEqual(ORACLE[index], sha256(source.oracle_text.encode("utf-8")).hexdigest())
        self.assertEqual(14 + index, len(self.db.rulings(source)))
        self.assertEqual(RULINGS[index], rulings_source_hash(self.db, source))

        def compile_with(registry, original=source):
            return compile_oracle_card(original, capability_registry=registry, capability_profile=PROFILE)

        ir = compile_with(self.registry)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        first, suspend, observer = ir.faces[0].nodes
        self.assertEqual(source.oracle_text.splitlines(),
                         [source.oracle_text[n.span.start:n.span.end] for n in (first, suspend, observer)])
        self.assertEqual(("intrinsic-unblockable-v1", "printed-keyword-list-v1")[index], first.template_id)
        self.assertEqual("fixed-public-cast-lifecycle-v1", suspend.template_id)
        self.assertTrue(all(n.exact and n.lowerable for n in ir.faces[0].nodes))
        self.assertEqual((EVENTS[index], "exile", None),
                         (observer.event, observer.active_zone, observer.target_schema))
        self.assertEqual({"field": "suspended_time_intervening", "op": "eq",
                          "value": ("controller", "owner")[index]}, observer.event_condition)
        child = {"op": "remove_counters", "suspended_time_removal": 1,
                 "counter": "time", "amount": 1, "event": EVENTS[index]}
        expected = {"op": "offer_optional_effect", "player": "$controller", "effects": [child]} if index else child
        self.assertEqual([expected], list(observer.effects))
        row, = semantic_preflight(self.db, DeckDefinition("Physical suspend", [DeckEntry(source.name)], []))["cards"]
        self.assertTrue(row["card_program_strict_capability_ready"], row["unresolved"])
        self.assertEqual("fully_playable", row["status"])
        admitted, semantics = register_card(self.db, self.registry, source.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        programs = semantics.programs_for_oracle(source.oracle_id)
        self.assertCountEqual(["static:front:n1", "static:front:n2", "trigger:front:n3"],
                              [p.ability_id for p in programs])
        program, = [p for p in programs if p.ability_id == "trigger:front:n3"]
        required = {
            "trigger.suspended_source.remove_time_counter", "trigger.placement.apnap", "trigger.effect.fixed_event",
            "counter.removal.rule_generated", "casting.lifecycle.fixed_zone_cast", "casting.lifecycle.fixed_public",
        } | ({"trigger.event.normalized_anywhere_graveyard", "effect.choice.optional_fixed"}
             if index else {"trigger.event.normalized_spell_cast"})
        self.assertEqual(required, set(program.capability_dependencies))
        self.assertEqual(required, set(time.runtime_dependencies(program)))
        if not index:
            # Without the exile-source descriptor, ordinary permanent removal must still fail.
            with patch.object(time, "direct_removal_dependencies", return_value=()) as omitted:
                fallback = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
                self.assertTrue(omitted.called)
                self.assertFalse(fallback["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:counter.removal.fixed_effect",
                              fallback["blockers"])
            self.assertEqual((), time.direct_removal_dependencies(dict(child, card="$target.0")))
            self.assertEqual((), time.direct_removal_dependencies(dict(child, amount=True)))
            self.assertEqual((), time.direct_removal_dependencies(dict(child, event=EVENTS[1])))
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])
        changes = [
            {"event": EVENTS[1 - index]}, {"event_condition": None}, {"active_zone": "battlefield"},
            {"event_condition": dict(observer.event_condition, value="previous_controller")},
            {"effects": [child if index else {"op": "offer_optional_effect", "player": "$controller", "effects": [child]}]},
            {"effects": [expected, expected]}, {"cost_schema": {"mana": {"GENERIC": 1}}},
            {"target_schema": {"zones": ["exile"], "count": 1}},
            {"coverage": [m for m in program.coverage if m != "intervening_condition"]},
            {"coverage": [*program.coverage, "one_or_more_event_batch"]},
            {"provenance": dict(program.provenance, template_id="fixed-generic")},
        ]
        for delta in ({"amount": True}, {"amount": 2}, {"counter": "charge"}, {"card": "$target.0"},
                      {"event": EVENTS[1 - index]}, {"suspended_time_removal": True}):
            altered = dict(child, **delta)
            changes.append({"effects": [dict(expected, effects=[altered]) if index else altered]})
        for change in changes:
            with self.subTest(change=change):
                changed = replace(program, **change)
                outcome = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(outcome["strict"])
                self.assertTrue(any("runtime_suspended_time:invalid:" in msg for msg in outcome["blockers"]),
                                outcome["blockers"])
        for old, new in (("if this card is suspended", "if another card is suspended"),
                         ("remove a time counter", "remove two time counters"),
                         ("remove a time counter", "remove a charge counter"),
                         ("from this card." if index else "from it.", "from it. Then draw a card.")):
            changed = replace(source, oracle_text=source.oracle_text.replace(old, new))
            self.assertNotEqual(changed.oracle_text, source.oracle_text)
            self.assertNotEqual("exact", compile_with(self.registry, changed).status)

        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for missing in sorted(required):
            with self.subTest(missing=missing):
                deps = [d for d in program.capability_dependencies if d != missing]
                reduced = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                binding = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(binding["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + missing, binding["blockers"])
                data = deepcopy(raw)
                next(r for r in data["capabilities"] if r["id"] == missing).update(
                    status="blocked", blockers=["Withdraw one supplier of the suspension observer"])
                blocked = build_verified_capability_registry(data, declaration_source=declarations,
                                                             discovered_test_ids=discovered)
                self.assertIn("status:" + missing + ":blocked", blocked.closure((missing,), profile=PROFILE).blockers)
                result = compile_with(blocked)
                self.assertNotEqual("exact", result.status)
                self.assertIn(3, {r.span.line for r in result.material_residuals})
                if missing == time.CAPABILITY:
                    self.assertEqual([1, 2], [n.span.line for n in result.faces[0].nodes if n.exact])
                if missing == "trigger.event.normalized_spell_cast":
                    # Nihilith observes graveyards, but suspend still has to cast the card.
                    other = self.db.lookup(NIHILITH, fuzzy=False)
                    full = compile_with(self.registry, other)
                    self.assertEqual("exact", full.status)
                    peer = full.faces[0].nodes[2]
                    self.assertEqual("card.enter_graveyard", peer.event)
                    self.assertNotIn(missing, peer.capability_dependencies)
                    self.assertIn(missing, peer.capability_closure)
                    held = compile_with(blocked, other)
                    self.assertEqual("partial", held.status)
                    self.assertEqual([1], [n.span.line for n in held.faces[0].nodes if n.exact])
                    self.assertEqual({2, 3}, {r.span.line for r in held.material_residuals
                                              if "capability:status:" + missing + ":blocked" in r.blockers})
                elif missing in {"trigger.event.normalized_anywhere_graveyard", "effect.choice.optional_fixed"}:
                    other = self.db.lookup(NAMES[1 - index], fuzzy=False)
                    self.assertEqual("exact", compile_with(blocked, other).status)
        self.assertNotEqual("exact", compile_with(None).status)
        with patch("quorune.compiler.suspended_time_triggers.suspended_time_trigger_node", return_value=None) as omitted:
            gap = compile_with(self.registry)
            self.assertTrue(omitted.called)
            self.assertEqual({3}, {r.span.line for r in gap.material_residuals})
            self.assertEqual([1, 2], [n.span.line for n in gap.faces[0].nodes if n.exact])
        self.assertEqual("exact", compile_with(self.registry).status)

    def test_kraken_closure_and_omission(self):
        self._closure(0)

    def test_nihilith_closure_and_omission(self):
        self._closure(1)
