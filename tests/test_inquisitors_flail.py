import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.damage_replacements import (
    AttachedCombatDamageDoubleHandler, EQUIPPED_COMBAT_DOUBLE_CAPABILITY, EQUIPPED_COMBAT_DOUBLE_HANDLERS,
)
from scripts.build_test_database import build_fixture_database


class InquisitorsFlailTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "inquisitors-flail.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "inquisitors-flail-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Inquisitor's Flail", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_flail_doubles_both_directions_of_only_combat_damage(self):
        for combat in (False, True):
            with self.subTest(combat=combat):
                game = self.session(6151040 + combat)
                flail = self.add(game.engine, "Inquisitor's Flail")
                attacker = self.add(game.engine, "Leatherback Baloth")
                blocker = self.add(game.engine, "Wall of Swords", seat="B")
                fight = self.add(game.engine, "Prey Upon", zone="hand")
                attacker.acquired_control_turn_count = -1
                attach_objects(game.state.cards, flail, attacker, source_timestamp=flail.zone_timestamp,
                               players=game.state.players)
                self.assert_closed(game, flail)
                self.prepare(game, mana={"G": 1})
                self.checkpoint(game)
                if combat:
                    self.attack(game, [(attacker, "B")])
                    self.until(game, lambda s: s.state.pending_decision is not None
                               and s.state.pending_decision.kind == "combat.blockers")
                    result = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
                    self.assertTrue(result.ok, result.summary)
                    game = self.replay(game, load=True)
                    self.until(game, lambda s: s.state.step == "combat_damage"
                               and s.state.pending_decision is not None and s.state.pending_decision.kind == "priority")
                    self.assertEqual(("graveyard", "graveyard"),
                                     tuple(game.state.cards[c.object_id].zone for c in (attacker, blocker)))
                else:
                    self.cast_for(game, "A", fight, [attacker.ref, blocker.ref])
                    self.resolve_top(game)
                    self.assertEqual((3, 4),
                                     tuple(game.state.cards[c.object_id].marked_damage for c in (attacker, blocker)))
                self.replay(game, load=True)

    def test_flail_requires_its_two_exact_equipped_combat_results(self):
        ir = self.assert_requires_capability(
            "a89ae357-b5aa-4256-beb3-a2e5e7f43200", EQUIPPED_COMBAT_DOUBLE_CAPABILITY,
        )
        self.assertEqual(set(EQUIPPED_COMBAT_DOUBLE_HANDLERS.values()),
                         {handler["handler_id"] for node in ir.faces[0].nodes for handler in node.handlers})

    def test_flail_either_missing_direction_is_detected(self):
        original = AttachedCombatDamageDoubleHandler.lower
        for direction in ("dealt", "received"):
            with self.subTest(direction=direction):
                def drop_one(handler, descriptor, context):
                    if handler.handler_id == EQUIPPED_COMBAT_DOUBLE_HANDLERS[direction]:
                        return ()
                    return original(handler, descriptor, context)

                test = type(self)("test_flail_doubles_both_directions_of_only_combat_damage")
                with patch.object(AttachedCombatDamageDoubleHandler, "lower", drop_one):
                    self.assert_mutation_detected(test)
