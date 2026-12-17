"""Zone-transition regressions against the physical entry and shuffle owners."""
import unittest
from unittest.mock import patch

import test_assurance260_05 as occurrence
import test_casting_payment_keywords as payment
import test_intrinsic_entry_counters as counters
import test_manifest as manifest
import test_self_graveyard_reveal_and_owner_shuffle as shuffles
from inherited_composition_fixture import InheritedNativeFixture
from quorune import zone_transitions as zones
from quorune.continuous_effect_model import ContinuousEffectOrigin
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.control_effects import (
    end_player_control_effects, gain_control_of_stack_spell, synchronize_control_effects,
)
from quorune.model import GameState
from quorune.rules.entry_subtype_grants import EntrySubtypeGrant


class Shuffle(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(shuffles.SelfGraveyardRevealAndOwnerShuffleTests.setUpClass.__func__)

    def test_fixed_ends(self):
        for reverse in (False, True):
            game = self.session(273704)
            engine = game.engine
            redirect = self.add(engine, "Darksteel Colossus", zone="hand")
            top = self.add(engine, "Millstone", zone="hand")
            bottom = self.add(engine, "Legacy Weapon", zone="hand")
            moves = [(top.object_id, "library"), (bottom.object_id, "library"),
                     (redirect.object_id, "graveyard")]
            if reverse:
                moves.reverse()
            owner = zones.ZoneTransitionOwner(engine)
            player = engine.state.players["A"]
            count = player.stats.get("shuffle_count", 0)
            owner.move_cards_simultaneously(moves, reason="fixed ends",
                                            library_positions={bottom.object_id: "bottom"})
            library = player.zones["library"]
            self.assertEqual(count + 1, player.stats["shuffle_count"])
            self.assertEqual((bottom.object_id, top.object_id), (library[0], library[-1]))
            self.assertIn(redirect.object_id, library[1:-1])
            self.assertEqual(["A"], top.known_to)
            self.assertEqual([], redirect.known_to)
            owner.shuffle_library("A")
            self.assertEqual([], top.known_to)
            self.assertEqual([], bottom.known_to)


class Custody(unittest.TestCase):
    fixture = occurrence.EntryOccurrenceTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)

    def test_acquisitions(self):
        helper = payment.CastingPaymentKeywordRuntimeTests
        game = helper.session(self, 273701)
        engine = game.engine
        card, _ = helper.add_real_card(self, game, "Walker of the Grove")
        engine.state.players["B"].mana_pool.update({"C": 6, "G": 2})
        engine._cast("B", {"card": card.ref})
        spell, = engine.state.stack
        for seat in ("C", "D"):
            gain_control_of_stack_spell(engine, stack_ref=spell.ref, actor=seat,
                                        source=ResolutionEffectSource("S903"), reason="acquisition")
        engine.state.pending_decision = engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(("D", "battlefield"), (card.controller, card.zone))
        for departing, expected in (("D", "C"), ("C", "B")):
            self.assertEqual(1, end_player_control_effects(engine.state, departing))
            synchronize_control_effects(engine, reason="departure")
            self.assertEqual(expected, card.controller)
            self.assertIn(card.object_id, engine.state.players[expected].zones["battlefield"])
        engine.move_card(card.object_id, "hand", reason="bounce")
        self.assertFalse(any(card.object_id == row.source_id for row in engine.state.continuous_effects))


class Mask(unittest.TestCase):
    fixture = counters.IntrinsicEntryCounterTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)

    def test_manifest_loyalty(self):
        for down in (False, True):
            game = self.fixture.session(self, 273702)
            engine = game.engine
            card = self.fixture.add_entry_card(self, engine, seat="A", ref="walker",
                                               type_line="Legendary Planeswalker — Test",
                                               zone="library", loyalty="4")
            library = engine.state.players["A"].zones["library"]
            library.remove(card.object_id)
            library.append(card.object_id)
            zones.ZoneTransitionOwner(engine).move_card(card.object_id, "battlefield",
                                                         controller="A", manifest_entry=down)
            self.assertEqual(0 if down else 4, card.counters.get("loyalty", 0))


class Entry(InheritedNativeFixture, unittest.TestCase):
    fixture = manifest.ManifestEntryOwnerTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    session = fixture.session
    add = fixture.add

    def test_zombie(self):
        for simultaneous in (False, True):
            game = self.session(273703)
            engine = game.engine
            card = self.add(engine, "Viashino Firstblade", zone="exile")
            grant = EntrySubtypeGrant("S917", "zombie", origin=ContinuousEffectOrigin.RESOLUTION)
            with patch.object(zones, "prepare_entry_replacement_for_move",
                              wraps=zones.prepare_entry_replacement_for_move) as prepare:
                zones.ZoneTransitionOwner(engine).move_card(
                    card.object_id, "battlefield", controller="A",
                    resolution_entry_subtype=grant if simultaneous else None,
                )
            line = prepare.call_args.kwargs["entry_characteristics"]["type_line"]
            self.assertEqual(simultaneous, "Zombie" in line)
            self.assertEqual(simultaneous, "Zombie" in engine._effective_card_data(card)["type_line"])
            effects = [row for row in engine.state.continuous_effects if row.source_id == "S917"]
            self.assertEqual(int(simultaneous), len(effects))
            if simultaneous:
                self.assertGreater(effects[0].timestamp, card.zone_timestamp)
                engine.move_card(card.object_id, "hand", reason="expire entry grant")
                self.assertFalse(any(row.source_id == "S917" for row in engine.state.continuous_effects))

    def test_mask(self):
        for down in (False, True):
            game = self.session(273705)
            engine = game.engine
            card = self.add(engine, "Viashino Firstblade", zone="library")
            library = engine.state.players["A"].zones["library"]
            library.remove(card.object_id)
            library.append(card.object_id)
            zones.ZoneTransitionOwner(engine).move_card(card.object_id, "battlefield", controller="A",
                                                         semantic_events=True, manifest_entry=down)
            items = payment.CastingPaymentKeywordRuntimeTests.pending_or_stacked_trigger_items(engine)
            self.assertEqual(not down, any(item.source_object_id == card.object_id for item in items))
            restored = GameState.from_dict(engine.state.to_dict()).cards[card.object_id]
            self.assertEqual((down, card.zone_timestamp), (restored.face_down, restored.zone_timestamp))
