"""Exact one-per-player combat damage totals for the original Trample token."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.controlled_subtype_damage_batch import TRAMPLE_CAPABILITY, TRAMPLE_EVENT
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


NAME = "Quartzwood Crasher"
FIXTURE = ROOT / "tests/fixtures/grouped-trample-damage-cards.json"


class TrampleDamageBatchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "trample-damage-batch.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Grouped Trample damage", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add_attacker(game, NAME, ref="crasher")
        self.assertIn("trample", game.engine._combat_keywords(source))
        self.assert_closed(game, source)
        return game, source

    def add_attacker(self, game, name, *, ref):
        card = self.add(game.engine, name, ref=ref)
        card.acquired_control_turn_count = -1
        return card

    def act(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def triggers(self, game, source):
        return [item for item in game.state.stack if item.context.get("event") == TRAMPLE_EVENT
                and item.source_object_id == source.object_id]

    def token_sizes(self, game):
        sizes = []
        for card in game.state.cards.values():
            if card.zone != "battlefield" or not card.is_token or card.printed_name != "Dinosaur Beast Token":
                continue
            data = game.engine._effective_card_data(card)
            power, toughness = int(data["power"]), int(data["toughness"])
            self.assertEqual(power, toughness)
            self.assertEqual("A", card.controller)
            self.assertEqual(["G"], list(data["colors"]))
            self.assertTrue({"dinosaur", "beast"} <= game.engine._type_parts(data["type_line"])[1])
            self.assertIn("trample", game.engine._combat_keywords(card))
            sizes.append(power)
        return sorted(sizes)

    def test_actual_multi_defender_combat_uses_final_damage_and_seals_both_tokens(self):
        game, source = self.world(51020080)
        smaller = self.add_attacker(game, "Stampeding Rhino", ref="small-trample")
        large = self.add_attacker(game, "Colossal Dreadmaw", ref="partly-prevented-trample")
        ordinary = self.add_attacker(game, "Craw Wurm", ref="nontrample")
        into_walker = self.add_attacker(game, "Stampeding Rhino", ref="walker-trample")
        walker = self.add(game.engine, "Elspeth, Sun's Champion", seat="D", ref="elspeth")
        walker.annotations["loyalty_initialized"] = True
        walker.counters["loyalty"] = 4
        prevent = self.add(game.engine, "Mending Hands", seat="C", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        secret = self.add(game.engine, "Island", seat="D", zone="hand", ref="crasher-private-hand")
        for card in (smaller, large, ordinary, into_walker, walker, prevent, bounce):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["C"].mana_pool["W"] = 1
        self.add(game.engine, "Island", seat="D", ref="crasher-response-island")
        self.checkpoint(game)
        self.cast_for(game, "C", prevent, ["C"])
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(source, "B"), (smaller, "B"), (ordinary, "B"), (large, "C"), (into_walker, walker.ref)])
        self.until(game, lambda current: len(self.triggers(current, source)) == 2)
        triggers = self.triggers(game, source)
        self.assertEqual({"B": 10, "C": 2}, {item.context["target"]: item.context["amount"] for item in triggers})
        self.assertTrue(all(item.controller == "A" and not item.targets for item in triggers))
        self.assertEqual([40, 24, 38, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual(0, game.state.cards[walker.object_id].counters.get("loyalty", 0))
        game = self.replay(game, load=True)
        self.cast_for(game, "D", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([2, 10], self.token_sizes(game))
        self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(secret.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_actual_double_strike_creates_one_token_in_each_damage_step(self):
        game, source = self.world(51020081)
        strobe = self.add(game.engine, "Assault Strobe", zone="hand")
        self.assert_closed(game, strobe)
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", strobe, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(source, "B")])
        self.until(game, lambda current: bool(self.triggers(current, source)))
        first, = self.triggers(game, source)
        self.assertEqual(("B", 6), (first.context["target"], first.context["amount"]))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([6], self.token_sizes(game))
        self.until(game, lambda current: bool(self.triggers(current, source)))
        second, = self.triggers(game, source)
        self.assertNotEqual(first.context["event_id"], second.context["event_id"])
        self.assertEqual(("B", 6), (second.context["target"], second.context["amount"]))
        self.resolve_top(game)
        self.assertEqual([6, 6], self.token_sizes(game))
        self.assertEqual(28, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_actual_noncombat_dealer_and_fully_prevented_combat_create_no_token(self):
        game, source = self.world(51020082)
        damage = self.add(game.engine, "Soul's Fire", zone="hand")
        fog = self.add(game.engine, "Fog", seat="C", zone="hand")
        self.assert_closed(game, damage)
        self.assert_closed(game, fog)
        self.prepare(game, mana={"C": 2, "R": 1})
        game.state.players["C"].mana_pool["G"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", damage, [source.ref, "B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(34, game.state.players["B"].life)
        self.assertFalse(self.triggers(game, source))
        self.cast_for(game, "C", fog)
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(source, "C")])
        self.until(game, lambda current: current.state.step == "end_combat" or bool(self.triggers(current, source)))
        self.assertFalse(self.triggers(game, source))
        self.assertEqual(40, game.state.players["C"].life)
        self.assertEqual([], self.token_sizes(game))
        self.replay(game, load=True)

    def test_withdrawn_grouped_damage_authority_keeps_printed_trample(self):
        card = self.db.lookup(NAME)
        original = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual([True, True], [node.exact for node in original.faces[0].nodes])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] == TRAMPLE_CAPABILITY:
                row.update(status="blocked", blockers=["withheld grouped damage authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual([True, False], [node.exact for node in partial.faces[0].nodes])

    def test_counting_nontrample_damage_is_killed_by_native_totals(self):
        from quorune.rules import controlled_subtype_damage_batch as owner
        original = owner.controlled_trample_combat_occurrences

        def with_nontrample(events, **scope):
            return original(tuple(replace(event, source_keywords=("trample",))
                                  if "trample" not in event.source_keywords else event for event in events), **scope)

        with patch.object(owner, "controlled_trample_combat_occurrences", side_effect=with_nontrample):
            with self.assertRaisesRegex(AssertionError, r"'B': 16"):
                self.test_actual_multi_defender_combat_uses_final_damage_and_seals_both_tokens()
