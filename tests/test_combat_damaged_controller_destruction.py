"""Native source-incarnation damage and current nonland destruction witnesses."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.damage_turn_history import players_dealt_combat_damage_by_this_turn
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS, predefined_token_identity
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.qualified_destruction import (
    COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY, CombatDamagedControllerDestructionSpec,
)
from scripts.build_test_database import build_fixture_database


class CombatDamagedControllerDestructionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "combat-damaged-controller.sqlite3"
        fixture = ROOT / "tests/fixtures/combat-damaged-controller-destruction-cards.json"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat damage history", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Steel Hellkite")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.assertIn("flying", game.engine._combat_keywords(source))
        return game, source

    def activate(self, game, source, *, seat="A", x=None, targets=()):
        self.priority(game, seat)
        rows = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        actions = [row for row in rows if row["id"].startswith(f"activate:{source.ref}:")]
        if x is not None:
            actions = [row for row in actions if row.get("cost_summary", {}).get("announced_x_symbols") == 1]
        elif targets:
            actions = [row for row in actions if row.get("target_schema")]
        action, = actions
        command = {"action_id": action["id"], "pay": "auto", "targets": list(targets)}
        if x is not None:
            self.assertIsNone(action.get("target_schema"))
            command["x"] = x
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)
        if x is not None:
            self.assertEqual((x, []), (game.state.stack[-1].x_value, game.state.stack[-1].targets))
        return action["id"]

    def combat(self, game, attackers):
        self.attack(game, attackers)
        for _ in range(48):
            decision = game.state.pending_decision
            if game.state.phase == "postcombat_main" and decision.kind == "priority":
                return
            if decision.kind == "combat.blockers":
                command = {"action_id": "block", "blocks": {}}
            else:
                self.assertEqual("priority", decision.kind)
                command = {"action_id": "pass"}
            result = game.act(game.pending_principals()[0], command)
            self.assertTrue(result.ok, result.summary)
        self.fail("The actual combat did not finish")

    def treasure(self, game, seat):
        name, characteristics = predefined_token_identity("Treasure", TREASURE_TOKEN_CHARACTERISTICS)
        ref, = game.engine.create_token(seat, name=name, characteristics=characteristics)
        return next(card for card in game.state.cards.values() if card.ref == ref)

    def test_hellkite_unites_combat_steps_and_players_for_one_x_zero_destruction(self):
        game, source = self.position(85921501)
        assault = self.add(game.engine, "Aggravated Assault")
        unrelated = self.add(game.engine, "Grizzly Bears")
        unrelated.acquired_control_turn_count = -1
        for index in range(5):
            self.add(game.engine, "Mountain", ref=f"additional-combat-payment-{index}")
        hollow = self.add(game.engine, "Yavimaya Hollow", seat="B")
        forest = self.add(game.engine, "Forest", seat="B")
        shielded = self.add(game.engine, "Ornithopter", seat="B")
        shielded.counters["shield"] = 1
        ring = self.add(game.engine, "Sol Ring", seat="B")
        tokens = {seat:self.treasure(game, seat) for seat in "ABCD"}
        private = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        self.assert_closed(game, assault)
        self.assert_closed(game, hollow)
        self.prepare(game)
        self.checkpoint(game)
        self.combat(game, [(source, "B"), (unrelated, "D")])
        self.assertEqual([40, 35, 40, 38], [game.state.players[s].life for s in "ABCD"])
        self.activate(game, assault)
        self.resolve_top(game)
        self.combat(game, [(source, "C")])
        self.assertEqual([40, 35, 35, 38], [game.state.players[s].life for s in "ABCD"])
        self.assertEqual(("B", "C"), players_dealt_combat_damage_by_this_turn(game.state, source.logical_object_id))
        self.activate(game, source, x=0)
        self.activate(game, hollow, seat="B", targets=(shielded.ref,))
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[shielded.object_id].regeneration_shields)
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (decision.kind, decision.actors))
        self.assertIsNone(game.packet("pilot:A", full=True)["decision"])
        self.assertNotIn(private, json.dumps(game.packet("pilot:B", full=True)))
        self.assertEqual("battlefield", game.state.cards[tokens["C"].object_id].zone)
        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        choice, = (row["id"] for row in options if row["id"].endswith(":shield"))
        result = game.act("pilot:B", {"action_id": "choose", "replacement": choice})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        for seat in "BC":
            self.assertNotIn(tokens[seat].object_id, game.state.players[seat].zones["battlefield"])
        destroyed, = (event for event in game.state.events if event.code == "effect.permanent.destroy_set")
        self.assertEqual((3, 2, 1), tuple(destroyed.details[field]
                                         for field in ("affected_count", "destroyed_count", "shielded_count")))
        for card in (tokens["A"], tokens["D"], ring, forest, shielded):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertFalse(game.state.cards[shielded.object_id].counters.get("shield", 0))
        game = self.replay(game, load=True)
        self.assertEqual(("B", "C"), players_dealt_combat_damage_by_this_turn(game.state, source.logical_object_id))

    def test_hellkite_original_ability_survives_a_blink_and_uses_current_controller_at_x_two(self):
        game, source = self.position(85921502)
        donate = self.add(game.engine, "Donate", zone="hand")
        blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
        gift = self.add(game.engine, "Grizzly Bears", ref="current-controller-gift")
        opposing = self.add(game.engine, "Grizzly Bears", seat="B", ref="already-opposing-bear")
        unaffected = self.add(game.engine, "Grizzly Bears", seat="C", ref="undamaged-controller-bear")
        self.add(game.engine, "Island")
        for index in range(6):
            self.add(game.engine, "Wastes", ref=f"postcombat-payment-{index}")
        self.add(game.engine, "Plains", seat="B", ref="blink-white")
        self.add(game.engine, "Wastes", seat="B", ref="blink-generic")
        self.assert_closed(game, donate)
        self.assert_closed(game, blink)
        self.prepare(game)
        self.checkpoint(game)
        self.combat(game, [(source, "B")])
        self.cast_for(game, "A", donate, ["B", gift.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[gift.object_id].controller)
        original = source.logical_object_id
        action = self.activate(game, source, x=2)
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": action, "x": 2, "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        self.cast_for(game, "B", blink, [source.ref])
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual((), players_dealt_combat_damage_by_this_turn(game.state, returned.logical_object_id))
        self.activate(game, returned, x=2)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[opposing.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[gift.object_id].zone)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[opposing.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[gift.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[unaffected.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_hellkite_allows_an_empty_activation_and_excludes_prevented_and_noncombat_damage(self):
        game, source = self.position(85921503)
        ignition = self.add(game.engine, "Chandra's Ignition", zone="hand")
        holy = self.add(game.engine, "Holy Day", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B", ref="holy-day-mana")
        wanted = {seat:self.treasure(game, seat) for seat in "BCD"}
        self.assert_closed(game, ignition)
        self.assert_closed(game, holy)
        self.prepare(game, mana={"C": 3, "R": 2})
        self.checkpoint(game)
        empty = self.replay(game, load=True)
        action = self.activate(empty, source, x=0)
        self.resolve_top(empty)
        self.assertTrue(all(card.object_id in empty.state.cards for card in wanted.values()))
        self.priority(empty, "A")
        before = authoritative_state_hash(empty.state)
        self.assertFalse(empty.act("pilot:A", {"action_id": action, "x": 0, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(empty.state))
        self.activate(empty, source)
        self.resolve_top(empty)
        self.assertEqual(6, empty.engine._numeric_stat(source.object_id, "power"))
        self.replay(empty, load=True)

        self.cast_for(game, "A", ignition, [source.ref])
        self.resolve_top(game)
        self.assertEqual([40, 35, 35, 35], [game.state.players[s].life for s in "ABCD"])
        noncombat = game.engine._current_turn_history("player_damaged")
        self.assertEqual({source.logical_object_id}, {row.object_incarnation for row in noncombat})
        self.cast_for(game, "B", holy)
        self.resolve_top(game)
        self.combat(game, [(source, "B")])
        self.assertEqual([40, 35, 35, 35], [game.state.players[s].life for s in "ABCD"])
        self.assertEqual((), players_dealt_combat_damage_by_this_turn(game.state, source.logical_object_id))
        self.activate(game, source, x=0)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertTrue(all(card.object_id in game.state.cards for card in wanted.values()))
        self.replay(game, load=True)

    def test_combat_damaged_set_requires_unbound_original_activation_and_exact_wire_shape(self):
        game, source = self.position(85921504)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY in program.capability_dependencies)
        effect, = thaw_value(program.effects)
        spec = CombatDamagedControllerDestructionSpec.from_dict(effect["set"])
        self.assertIsNone(spec.controllers)
        bound = CombatDamagedControllerDestructionSpec(0, ("B", "D"))
        self.assertEqual(bound, CombatDamagedControllerDestructionSpec.from_dict(bound.to_dict()))
        for malformed in (
            {**bound.to_dict(), "controllers": ["D", "B"]},
            {**bound.to_dict(), "controllers": ["B", "B"]},
            {**bound.to_dict(), "schema_version": True},
        ):
            with self.assertRaises(ValueError):
                CombatDamagedControllerDestructionSpec.from_dict(malformed)
        deps = tuple(cap for cap in program.capability_dependencies if cap != COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review").to_dict()
        for invalid in (
            replace(program, capability_dependencies=deps, capability_closure=closure),
            replace(program, effects=({**effect, "set": bound.to_dict()},)),
            replace(program, cost_schema={**program.cost_schema, "activation_limit": "once_per_object"}),
        ):
            runtime = bind_semantic_program_runtime(invalid, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(runtime["strict"], runtime)
        with patch("quorune.compiler.mana_value_destruction.combat_damaged_controller_destruction_template", return_value=None):
            ir = compile_oracle_card(self.db.lookup(source.printed_name), capability_registry=self.registry)
            self.assertEqual(1, len(ir.material_residuals))
