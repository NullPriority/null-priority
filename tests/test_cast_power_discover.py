"""Native evidence for power-qualified Discover from a committed spell."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.discover_capability_shapes import (
    CAST_CREATURE_DISCOVER_CAPABILITY, cast_creature_discover_condition, cast_creature_discover_effect,
)
from scripts.build_test_database import build_fixture_database


CARD = "Monstrous Vortex"
FIXTURE = "cast-power-discover-cards.json"


class CastPowerDiscoverTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "cast-power-discover.sqlite3"
        fixture = Path(os.environ.get("QUORUNE_CAST_POWER_DISCOVER_FIXTURE", ROOT / "tests/fixtures" / FIXTURE))
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Power and committed spell value", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def add_top(self, game, names):
        cards = tuple(self.add(game.engine, name, zone="library", ref=f"cast-discover-top-{position}")
                      for position, name in enumerate(names))
        library = game.state.players["A"].zones["library"]
        for card in cards:
            library.remove(card.object_id)
        library.extend(card.object_id for card in reversed(cards))
        return cards

    def cast_vortex(self, game, source):
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)

    def test_compiler_pins_power_threshold_and_discovers_using_the_committed_mana_value(self):
        card = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        accepted = compile_oracle_card(card, **options)
        self.assertEqual("exact", accepted.status, accepted.material_residuals)
        trigger, = accepted.faces[0].nodes
        self.assertEqual(("spell.cast", "battlefield"), (trigger.event, trigger.active_zone))
        self.assertEqual(cast_creature_discover_condition(5), trigger.event_condition)
        self.assertEqual((cast_creature_discover_effect(),), trigger.effects)
        self.assertIn(CAST_CREATURE_DISCOVER_CAPABILITY, trigger.capability_dependencies)
        other = replace(card, oracle_text=card.oracle_text.replace("power 5", "power 6"))
        self.assertEqual(cast_creature_discover_condition(6), compile_oracle_card(other, **options).faces[0].nodes[0].event_condition)
        for before, after in (("mana value", "power"), ("you cast", "an opponent casts"),
                              ("discover X", "you may discover X")):
            with self.subTest(excluded=after):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        definition = next(row for row in raw["capabilities"] if row["id"] == CAST_CREATURE_DISCOVER_CAPABILITY)
        definition.update(status="blocked", blockers=["Power-qualified Discover capability withdrawn"])
        disabled = CapabilityRegistry(raw)
        disabled.mark_evidence_verified(self.registry.evidence_fingerprint)
        blocked = compile_oracle_card(card, **{**options, "capability_registry": disabled})
        self.assertTrue(blocked.material_residuals)
        with patch("quorune.compiler.cast_power_discover.cast_creature_discover_node", return_value=None):
            self.assertTrue(compile_oracle_card(card, **options).material_residuals)

    def test_native_trigger_keeps_spell_mana_value_after_the_spell_and_source_leave(self):
        game = self.session(65440130)
        source = self.add(game.engine, CARD, zone="hand")
        spell = self.add(game.engine, "Colossal Dreadmaw", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        removal = self.add(game.engine, "Krosan Grip", seat="C", zone="hand")
        for seat, lands in (("B", ("Island", "Island")), ("C", ("Forest", "Forest", "Forest"))):
            for index, name in enumerate(lands):
                self.add(game.engine, name, seat=seat, ref=f"cast-discover-{seat}-mana-{index}")
        secret = self.add(game.engine, "Lightning Bolt", seat="D", zone="hand", ref="cast-discover-private-hand")
        land, too_dear, candidate, hidden = self.add_top(game, ("Forest", "Vizzerdrix", "Craw Wurm", "Opt"))
        self.assert_closed(game, source)
        self.prepare(game, mana={"G": 3, "C": 7})
        self.checkpoint(game)
        self.cast_vortex(game, source)
        self.cast(game, "A", spell)
        original, = (item for item in game.state.stack if item.card_object_id == spell.object_id)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast(game, "B", counter, [original.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.cast(game, "C", removal, [game.state.cards[source.object_id].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            for shown in (land, too_dear, candidate):
                self.assertIn(shown.ref, packet)
            self.assertNotIn(hidden.ref, packet)
        for seat in "ABC":
            self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        hand = {"action_id": "choose", "choice": "decline"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", hand).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        answer = game.act("pilot:A", hand)
        self.assertTrue(answer.ok, answer.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[candidate.object_id].zone)
        self.assertCountEqual((land.object_id, too_dear.object_id), game.state.players["A"].zones["library"][:2])
        self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
        self.assertEqual(6, next(row for row in game.state.events if row.code == "library.discover").details["amount"])
        self.replay(game, load=True)

    def test_native_five_power_delved_creature_discovers_for_seven_and_casts_without_mana(self):
        game = self.session(65440131)
        source = self.add(game.engine, CARD)
        spell = self.add(game.engine, "Gurmag Angler", zone="hand")
        paid = tuple(self.add(game.engine, "Swamp", zone="graveyard", ref=f"cast-discover-delve-{index}")
                     for index in range(6))
        foreign = self.add(game.engine, "Swamp", seat="B", zone="graveyard", ref="cast-discover-foreign-delve")
        tapped = self.add(game.engine, "Forest")
        tapped.tapped = True
        skipped, bear = self.add_top(game, ("Island", "Grizzly Bears"))
        self.assert_closed(game, source)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        option = self.action(game, "A", spell)
        cost = {"action_id": option["id"], "pay": "auto", "delve_cards": [card.ref for card in paid]}
        before = authoritative_state_hash(game.state)
        wrong = {**cost, "delve_cards": [foreign.ref, *cost["delve_cards"][1:]]}
        self.assertFalse(game.act("pilot:A", wrong).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        cast = game.act("pilot:A", cost)
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "exile" for card in paid))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        option, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        command = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"]}}
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", game.state.cards[bear.object_id].zone)
        self.assertEqual("library", game.state.cards[skipped.object_id].zone)
        self.assertEqual(7, next(row for row in game.state.events if row.code == "library.discover").details["amount"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_native_smaller_creature_noncreature_and_opponent_cast_do_not_discover(self):
        game = self.session(65440132)
        source = self.add(game.engine, CARD)
        small = self.add(game.engine, "Air Elemental", zone="hand")
        noncreature = self.add(game.engine, "Tormod's Crypt", zone="hand")
        big = self.add(game.engine, "Colossal Dreadmaw", seat="B", zone="hand")
        for index in range(6):
            land = self.add(game.engine, "Forest", seat="B", ref=f"cast-discover-B-creature-mana-{index}")
            land.acquired_control_turn_count = -1
        hidden, = self.add_top(game, ("Grizzly Bears",))
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 2, "C": 3})
        self.checkpoint(game)
        for spell in (small, noncreature):
            self.cast(game, "A", spell)
            self.assertEqual(0, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.active_player == "B" and current.state.phase == "precombat_main")
        self.cast(game, "B", big)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(row.code == "library.discover" for row in game.state.events))
        self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.replay(game, load=True)
