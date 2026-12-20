"""Native Endure for the original entrant with the original source's counters."""
from quorune.rules.capabilities import read_capability_registry_document

import json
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
from quorune.rules import entrant_endure
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class EntrantEndureTests(InheritedNativeFixture, unittest.TestCase):
    card_name = "Warden of the Grove"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "entrant-endure.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/entrant-endure-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Endure from the original entrant", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed, *, source_zone="battlefield"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.card_name, zone=source_zone, ref="original-warden")
        self.assert_closed(game, source)
        return game, source

    def start(self, game, *cards, mana, opponents=None):
        for card in cards:
            self.assert_closed(game, card)
        self.prepare(game, mana=mana)
        for seat, pool in (opponents or {}).items():
            game.state.players[seat].mana_pool.update(pool)
        self.checkpoint(game)

    def receive(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        rejected = game.act("pilot:" + actor, command)
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def enter(self, game, source, entrant, *, reserve=None):
        self.cast_for(game, "A", entrant, reserve=reserve or {})
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        item = game.state.stack[-1]
        self.assertEqual(("creature.enter", entrant.ref), (item.context["event"], item.context["card"]))
        return item

    def quote(self, game, actor, amount):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        projection = game.packet("pilot:" + actor, full=True)["decision"]
        self.assertIn(f"Put {amount} +1/+1 counters", projection["ctx"]["prompt"],
                      "all counter kinds must contribute to Endure")
        return projection

    def spirits(self, game, actor):
        return [value for value in game.state.cards.values()
                if value.is_token and value.zone == "battlefield" and value.controller == actor
                and "spirit" in game.engine._effective_type_parts(value)[1]]

    def assert_spirit(self, game, actor, size):
        spirit, = self.spirits(game, actor)
        data = game.engine._effective_card_data(spirit)
        self.assertEqual((["W"], str(size), str(size)), (data["colors"], str(data["power"]), str(data["toughness"])))

    def test_current_all_counter_kinds_and_responsive_placement_endure_on_the_entrant(self):
        game, source = self.scene(70163001)
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand", ref="bear-which-endures")
        veil = self.add(game.engine, "Snakeskin Veil", zone="hand")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="unrelated-D-hidden-card")
        source.counters.update({"flying": 2, "+1/+1": 1})
        self.start(game, entrant, veil, mana={"C": 1, "G": 2})
        self.enter(game, source, entrant, reserve={"G": 1})
        self.cast_for(game, "A", veil, [source.ref])
        self.resolve_top(game)
        self.assertEqual({"+1/+1": 2, "flying": 2}, game.state.cards[source.object_id].counters)
        self.quote(game, "A", 4)
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            if principal != "pilot:D":
                self.assertNotIn(hidden.ref, json.dumps(packet))
        self.assertIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        choose = {"action_id": "choose", "choice": "counters"}
        self.reject(game, "D", choose)
        game = self.replay(game, load=True)
        self.receive(game, "A", choose)
        self.assertEqual(4, game.state.cards[entrant.object_id].counters["+1/+1"])
        self.assertEqual(2, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertFalse(self.spirits(game, "A"))
        self.replay(game)

    def test_blinked_source_uses_its_old_counters_while_spirit_leaves_the_entrant_unmodified(self):
        game, source = self.scene(70163002)
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand", ref="entrant-before-warden-blink")
        blink = self.add(game.engine, "Ephemerate", zone="hand")
        source.counters.update({"+1/+1": 1, "reach": 2})
        self.start(game, entrant, blink, mana={"C": 1, "G": 1, "W": 1})
        source_id = source.logical_object_id
        self.enter(game, source, entrant, reserve={"W": 1})
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertNotEqual(source_id, current.logical_object_id)
        self.assertEqual({}, current.counters)
        self.quote(game, "A", 3)
        game = self.replay(game, load=True)
        self.receive(game, "A", {"action_id": "choose", "choice": "spirit"})
        self.assert_spirit(game, "A", 3)
        self.assertEqual({}, game.state.cards[entrant.object_id].counters)
        self.replay(game)

    def test_current_entrant_controller_chooses_and_departed_entrant_uses_that_controller(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                game, source = self.scene(70163003 + leaves)
                source.counters.update({"shield": 2})
                entrant = self.add(game.engine, "Grizzly Bears", zone="hand")
                seize = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
                response = self.add(game.engine, "Unsummon", seat="C", zone="hand") if leaves else None
                support = (response,) if response is not None else ()
                self.start(game, entrant, seize, *support, mana={"C": 1, "G": 1},
                           opponents={"B": {"C": 3, "R": 2}, **({"C": {"U": 1}} if leaves else {})})
                self.enter(game, source, entrant)
                self.cast_for(game, "B", seize, [entrant.ref])
                self.resolve_top(game)
                self.assertEqual("B", game.state.cards[entrant.object_id].controller)
                if response is not None:
                    self.cast_for(game, "C", response, [entrant.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                if leaves:
                    self.assertIsNone(self.resolve(game))
                    self.assert_spirit(game, "B", 2)
                    self.assertFalse(self.spirits(game, "A"))
                else:
                    self.quote(game, "B", 2)
                    command = {"action_id": "choose", "choice": "counters"}
                    self.reject(game, "A", command)
                    self.receive(game, "B", command)
                    self.assertEqual(2, game.state.cards[entrant.object_id].counters["+1/+1"])
                self.replay(game)

    def test_zero_endurance_and_token_foreign_and_self_entry_controls(self):
        game, source = self.scene(70163005, source_zone="hand")
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand")
        tokens = self.add(game.engine, "Raise the Alarm", zone="hand")
        other = self.add(game.engine, "Ashcoat Bear", seat="B", zone="hand")
        self.start(game, source, entrant, tokens, other, mana={"C": 4, "G": 2, "W": 1},
                   opponents={"B": {"C": 1, "G": 1}})
        self.cast_for(game, "A", source, reserve={"W": 1, "G": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast_for(game, "A", tokens, reserve={"G": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast_for(game, "B", other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.trigger_count(game, source))
        self.enter(game, source, entrant)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({}, game.state.cards[entrant.object_id].counters)
        self.assertFalse(self.spirits(game, "A"))
        self.until(game, lambda current: current.state.step == "end_step" and self.trigger_count(current, source) == 1)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 1}, game.state.cards[source.object_id].counters)
        self.replay(game)

    def test_dropping_nonstat_counters_is_killed_by_the_native_live_count_witness(self):
        with patch.object(entrant_endure, "permanent_counter_total", side_effect=lambda counters: counters.get("+1/+1", 0)):
            with self.assertRaisesRegex(AssertionError, "all counter kinds must contribute"):
                self.test_current_all_counter_kinds_and_responsive_placement_endure_on_the_entrant()

    def test_withdrawing_entrant_endure_authority_preserves_the_end_step(self):
        card = self.db.lookup(self.card_name, fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual([True, True], [node.exact for node in ir.faces[0].nodes])
        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        record = next(row for row in data["capabilities"] if row["id"] == entrant_endure.CAPABILITY)
        record.update(status="blocked", blockers=["withheld original-entrant Endure authority"])
        registry = CapabilityRegistry(data)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=data, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile=profile)
        self.assertEqual([True, False], [node.exact for node in partial.faces[0].nodes])
