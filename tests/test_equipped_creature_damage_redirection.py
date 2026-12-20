"""A live Equipment redirects damage to the original current recipient."""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.semantic_runtime.damage_replacements import (
    EQUIPPED_CREATURE_REDIRECTION_CAPABILITY, EQUIPPED_CREATURE_REDIRECTION_HANDLER_ID,
    StaticDamageRedirectionHandler,
)
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class EquippedCreatureDamageRedirectionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "equipped-creature-damage-redirection.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "equipped-creature-damage-redirection-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Equipped damage redirection", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def equip_and_lose_control(self, game, shield, equipped, theft):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{shield.ref}:"))
        result = game.act("pilot:A", {"action_id": offer["id"], "targets": [equipped.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.cast_for(game, "B", theft, [equipped.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[equipped.object_id].controller)
        self.assertEqual(equipped.object_id, game.state.cards[shield.object_id].attached_to)

    def test_shield_uses_its_current_equipped_creature_and_stops_after_departure(self):
        game = self.session(60368020)
        shield = self.add(game.engine, "Pariah's Shield")
        creature = self.add(game.engine, "Generic Bound Body")
        theft = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        first = self.add(game.engine, "Shock", seat="B", zone="hand", ref="shield-first-damage")
        second = self.add(game.engine, "Shock", seat="B", zone="hand", ref="shield-second-damage")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, shield)
        self.prepare(game, mana={"C": 3})
        self.add(game.engine, "Island", seat="B")
        game.state.players["B"].mana_pool.update({"C": 3, "R": 7, "U": 1})
        self.checkpoint(game)
        self.equip_and_lose_control(game, shield, creature, theft)
        initial = game.state.players["A"].life
        self.cast_for(game, "B", first, ["A"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(initial, game.state.players["A"].life)
        self.assertEqual(2, game.state.cards[creature.object_id].marked_damage)
        self.cast_for(game, "B", second, ["A"])
        self.cast_for(game, "B", bounce, [creature.ref])
        self.resolve_top(game)
        self.assertIsNone(game.state.cards[shield.object_id].attached_to)
        self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        self.resolve_top(game)
        self.assertEqual(initial - 2, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_shield_and_palisade_use_original_affected_player_order_and_replay(self):
        for first in ("the equipped creature", "this source"):
            with self.subTest(first=first):
                game = self.session(60368021 + (first == "this source"))
                shield = self.add(game.engine, "Pariah's Shield")
                creature = self.add(game.engine, "Generic Bound Body")
                palisade = self.add(game.engine, "Palisade Giant")
                theft = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
                shock = self.add(game.engine, "Shock", seat="B", zone="hand")
                self.assert_closed(game, shield)
                self.prepare(game, mana={"C": 3})
                game.state.players["B"].mana_pool.update({"C": 3, "R": 6})
                self.checkpoint(game)
                self.equip_and_lose_control(game, shield, creature, theft)
                self.cast_for(game, "B", shock, ["A"])
                pending = self.resolve(game)
                self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                option, = (row for row in options if first in row["label"])
                command = {"action_id": "choose", "replacement": option["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                for seat in "BCD":
                    self.assertNotIn(option["id"], json.dumps(game.packet("pilot:" + seat, full=True)))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                wounds = tuple(game.state.cards[card.object_id].marked_damage for card in (creature, palisade))
                self.assertEqual((2, 0) if first == "the equipped creature" else (0, 2), wounds)
                self.assertEqual(40, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_shield_dependency_withdrawal_fails_closed(self):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        owner = next(row for row in raw["capabilities"] if row["id"] == EQUIPPED_CREATURE_REDIRECTION_CAPABILITY)
        for capability in (owner["id"], *owner["dependencies"]):
            with self.subTest(capability=capability):
                changed = deepcopy(raw)
                next(row for row in changed["capabilities"] if row["id"] == capability).update(
                    status="blocked", blockers=["withdrawn equipped destination capability"],
                )
                registry = CapabilityRegistry(changed)
                index = build_index(
                    registry_value=changed,
                    declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
                    discovered_test_ids=set(discover_tests(ROOT).values()),
                )
                registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
                ir = compile_oracle_card(self.db.lookup("Pariah's Shield"), capability_registry=registry,
                                         capability_profile="commander_review")
                blockers = [item for residual in ir.material_residuals for item in residual.blockers]
                self.assertTrue(any("status:" + capability + ":blocked" in item for item in blockers), blockers)

    def test_shield_redirection_withdrawal_mutant_is_killed(self):
        witness = type(self)("test_shield_uses_its_current_equipped_creature_and_stops_after_departure")
        original = StaticDamageRedirectionHandler.lower

        def without_shield(handler, descriptor, context):
            if handler.handler_id == EQUIPPED_CREATURE_REDIRECTION_HANDLER_ID:
                return ()
            return original(handler, descriptor, context)

        result = unittest.TestResult()
        with patch.object(StaticDamageRedirectionHandler, "lower", without_shield):
            witness.run(result)
        self.assertEqual([], result.errors)
        self.assertEqual(1, len(result.failures))
