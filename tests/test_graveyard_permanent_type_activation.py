"""The original Matzalantli activation and its independent reverse-face mana."""
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from pathlib import Path
import json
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
from quorune.rules.activation.conditions import GRAVEYARD_PERMANENT_TYPES_CAPABILITY
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


NAME = "Matzalantli, the Great Door // The Core"
FIXTURE = ROOT / "tests/fixtures/graveyard-permanent-type-activation-cards.json"


class PermanentTypeActivationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "permanent-type-activation.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Permanent types", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def source(self, game):
        source = self.add(game.engine, NAME, ref="matzalantli")
        source.active_face = "Matzalantli, the Great Door"
        self.assert_closed(game, source)
        return source

    def offered(self, game, source, seat="A"):
        self.priority(game, seat)
        packet = game.packet("pilot:" + seat, full=True)
        return [row for row in packet["decision"]["legal_actions"]
                if row["id"].startswith("activate:" + source.ref + ":")]

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def enter_public_types(self, game):
        for name in ("Ornithopter", "Bitterblossom", "Tarfire"):
            self.add(game.engine, name, zone="graveyard")
        self.add(game.engine, "Island", seat="C", zone="graveyard", ref="foreign-type-land")

    def start(self, game):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 5, "W": 1})
        self.checkpoint(game)

    def announce(self, game, row, **details):
        result = game.act("pilot:A", {"action_id": row["id"], **details})
        self.assertTrue(result.ok, result.summary)

    def test_production_preflight_requires_the_cores_own_mana_program(self):
        from dataclasses import replace
        from quorune.preflight import card_semantic_status, semantic_preflight
        from quorune.semantics import SemanticRegistry

        card = self.db.lookup(NAME, fuzzy=False)
        registry = SemanticRegistry()
        report = semantic_preflight(
            self.db, DeckDefinition("Face-local mana", [DeckEntry(NAME)], []),
            registry=registry, collect_source_diagnostics=True, capability_profile="commander_review",
        )
        row, = report["cards"]
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]))
        front, back = card.faces
        activations = registry.programs_for_oracle(card.oracle_id, event="activate")
        mana, = [p for p in activations if p.provenance["face_id"] == back["name"]]
        self.assertEqual(2, mana.provenance["source_span"]["line"])
        self.assertTrue(any(p.provenance["face_id"] == front["name"]
                            and p.provenance["source_span"]["line"] == 2 for p in activations))

        def unresolved():
            return card_semantic_status(card, registry, db=self.db, capability_registry=self.registry)["unresolved"]

        registry.remove(mana.key)
        self.assertIn("mana_ability", unresolved())
        # Neither the flattened deck ID nor a program for another face proves the printed cost.
        for altered in (replace(mana, ability_id="ability:ab5"),
                        replace(mana, provenance={**mana.provenance, "face_id": front["name"]}),
                        replace(mana, trust_level="provisional")):
            registry.put(altered)
            self.assertIn("mana_ability", unresolved())
            registry.remove(altered.key)
        registry.put(mana)
        self.assertEqual([], unresolved())

    def test_native_loot_unlocks_transform_once_and_back_mana_counts_cards(self):
        game = self.session(11046201)
        source = self.source(game)
        self.enter_public_types(game)
        land = self.add(game.engine, "Island", zone="hand", ref="matzalantli-private-discard")
        key = self.add(game.engine, "Voltaic Key")
        untap = self.add(game.engine, "Burst of Energy", zone="hand")
        cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
        self.add(game.engine, "Swamp", seat="B")
        for card in (key, untap, cremate):
            self.assert_closed(game, card)
        source.counters["charge"] = 1
        self.start(game)
        original = source.logical_object_id, source.zone_timestamp
        loot, = self.offered(game, source)
        self.assertFalse(loot.get("mana_ability"))
        hand = len(game.state.players["A"].zones["hand"])
        self.announce(game, loot)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(["A"], pending.actors)
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertIn(land.ref, json.dumps(game.packet("pilot:A", full=True)["decision"]))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(land.ref, json.dumps(game.packet(principal, full=True)))
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": [land.ref]}
        self.reject(game, "D", command)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertIn(land.ref, json.dumps(game.packet("pilot:C", full=True)))
        self.assertFalse(self.offered(game, source))

        wake, = self.offered(game, key)
        self.announce(game, wake, targets=[source.ref], pay="manual", payment={"C": 1})
        self.assertIsNone(self.resolve(game))
        transform, = [row for row in self.offered(game, source) if row["id"] != loot["id"]]
        self.reject(game, "A", {"action_id": transform["id"], "pay": "manual", "payment": {"C": 3}})
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.announce(game, transform, pay="manual", payment={"C": 4})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, len(game.state.stack))
        self.cast_for(game, "B", cremate, [land.ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[land.object_id].zone)
        self.assertEqual(1, len(game.state.stack))
        game = self.replay(game, load=True)

        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(("The Core", 1, True, 1), (
            current.active_face, current.transform_count, current.tapped, current.counters["charge"],
        ))
        self.assertEqual(original[0], current.logical_object_id)
        self.assertGreater(current.zone_timestamp, original[1])
        self.cast_for(game, "A", untap, [source.ref])
        self.assertIsNone(self.resolve(game))
        mana, = self.offered(game, source)
        # 2023-11-10 rulings. The Core counts permanent cards, not types, and
        # produces mana immediately without passing priority to a responder.
        self.assertTrue(mana["mana_ability"])
        self.assertEqual(2, mana["choice_schema"]["mana_output"]["total"])
        self.assertEqual(set("WUBRG"), set(mana["choice_schema"]["mana_output"]["allowed_colors"]))
        self.reject(game, "A", {"action_id": transform["id"], "pay": "auto"})
        self.reject(game, "A", {"action_id": mana["id"], "mana_choice": "C"})
        priority_before = game.state.priority_player
        self.announce(game, mana, mana_choice="U")
        self.assertEqual(priority_before, game.state.priority_player)
        self.assertEqual(2, game.state.players["A"].mana_pool.get("U"))
        self.assertFalse(game.state.stack)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)

    def test_countered_transform_keeps_the_paid_front_and_tapped_source(self):
        game = self.session(11046202)
        source = self.source(game)
        self.enter_public_types(game)
        self.add(game.engine, "Island", zone="graveyard", ref="own-type-land")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, stifle)
        self.start(game)
        transform, = [row for row in self.offered(game, source)
                      if "Transform Matzalantli" in row["label"]]
        self.reject(game, "D", {"action_id": transform["id"], "pay": "auto"})
        self.announce(game, transform, pay="manual", payment={"C": 4})
        item, = game.state.stack
        self.cast_for(game, "B", stifle, [item.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(("Matzalantli, the Great Door", 0, True), (
            current.active_face, current.transform_count, current.tapped,
        ))
        self.assertEqual(1, game.state.players["A"].mana_pool.get("C"))
        self.replay(game, load=True)

    def test_treating_kindred_as_permanent_kills_native_threshold(self):
        from quorune.rules.activation import conditions
        def witness(seed):
            game = self.session(seed)
            source = self.source(game)
            self.enter_public_types(game)
            self.add(game.engine, "Ornithopter", zone="graveyard", ref="duplicate-type-ornithopter")
            self.start(game)
            offers = self.offered(game, source)
            self.assertEqual(1, len(offers), offers)
            self.assertFalse(offers[0].get("mana_ability"))

        witness(11046203)
        with patch.object(conditions, "PERMANENT_CARD_TYPES", conditions.PERMANENT_CARD_TYPES | {"kindred"}):
            with self.assertRaises(AssertionError):
                witness(11046204)

    def test_withdrawn_permanent_type_authority_keeps_independent_siblings(self):
        card = self.db.lookup(NAME)
        exact = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status)
        self.assertIn(GRAVEYARD_PERMANENT_TYPES_CAPABILITY, exact.faces[0].nodes[1].capability_dependencies)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        blocked = deepcopy(raw)
        capability = next(row for row in blocked["capabilities"] if row["id"] == GRAVEYARD_PERMANENT_TYPES_CAPABILITY)
        capability.update(status="blocked", blockers=["withdrawn in the closed authority test"])
        registry = CapabilityRegistry(blocked)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=blocked, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("partial", partial.status)
        self.assertTrue(partial.faces[0].nodes[0].exact)
        self.assertFalse(partial.faces[0].nodes[1].exact)
        self.assertTrue(partial.faces[1].nodes[0].exact)
