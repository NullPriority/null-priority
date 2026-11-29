"""Native directional loyalty, attack declaration, and retained Wall and draw."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.next_turn_attack_restriction_model import (
    DIRECTIONAL_ATTACK_CAPABILITY, ResolvedDirectionalAttackRestriction,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


SOURCE = "Teyo, Geometric Tactician"
PROFILE = "commander_review"


class DirectionalAttackRestrictionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "directional-attacks.sqlite3"
        build_fixture_database([ROOT/"tests/fixtures/directional-attack-restriction-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Directional attacks", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def act(self, game, actor, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:"+actor, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def ready(self, game, source, *, mana=None):
        for player in game.state.players.values():
            plains = [oid for oid in player.zones["hand"] if game.state.cards[oid].printed_name == "Plains"]
            for oid in plains[3:]:
                game.engine.move_card(oid, "library", log=False)
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.prepare(game, mana=mana or {"C": 0})
        self.checkpoint(game)

    def activate(self, game, actor, source, *, delta=None, targets=()):
        self.priority(game, actor)
        current = game.state.cards[source.object_id]
        actions = game.packet("pilot:"+actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        matching = [row for row in actions if row["id"].startswith(f"activate:{current.ref}:")]
        if delta is not None:
            ability, = [ability for ability in game.engine._activated_abilities(current)
                        if ability.loyalty_delta == delta]
            matching = [row for row in matching if row["id"] == f"activate:{current.ref}:{ability.ability_id}"]
        action, = matching
        self.act(game, actor, {"action_id": action["id"], "targets": list(targets), "pay": "auto"})

    def choose_direction(self, game, actor, direction):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        self.act(game, actor, {"action_id": "choose", "choice": "clockwise"}, accepted=False)
        self.act(game, "D" if actor != "D" else "C", {"action_id": "choose", "choice": direction}, accepted=False)
        self.act(game, actor, {"action_id": "choose", "choice": direction})

    def journal(self, game):
        return [effect for effect in game.state.continuous_effects
                if isinstance(effect, ResolvedDirectionalAttackRestriction)]

    def combat_offer(self, game, seat):
        self.until(game, lambda s: s.state.active_player == seat and s.state.pending_decision.kind == "combat.attackers")
        return game.packet("pilot:"+seat, full=True)["decision"]["ctx"]

    def test_exact_directional_shape_keeps_the_other_abilities_and_rejects_changed_text(self):
        row = self.db.lookup(SOURCE)
        def compile_row(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        ir = compile_row(row)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for before, after in (("left or right", "left or forward"),
                              ("until your next turn", "until end of turn"),
                              ("and planeswalkers controlled by that opponent", "and battles protected by that opponent")):
            mutated = replace(row, oracle_text=row.oracle_text.replace(before, after, 1)
                .replace(before.capitalize(),after.capitalize(),1))
            self.assertNotEqual("exact", compile_row(mutated).status)
        with patch("quorune.rules.next_turn_attack_restrictions.directional_attack_template", return_value=None):
            self.assertNotEqual("exact", compile_row(row).status)
        game = self.session(175001)
        source = self.add(game.engine, SOURCE)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if DIRECTIONAL_ATTACK_CAPABILITY in p.capability_dependencies]
        dependencies = tuple(c for c in program.capability_dependencies if c != DIRECTIONAL_ATTACK_CAPABILITY)
        broken = replace(program, capability_dependencies=dependencies,
                         capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(broken, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"], result)

    def test_actual_cast_retains_wall_then_plus_one_draws_for_controller_and_opponent(self):
        game = self.session(175002)
        source = self.add(game.engine, SOURCE, zone="hand")
        self.ready(game, source, mana={"C": 2, "W": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        wall, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(("Wall Token", "A"), (wall.printed_name, wall.controller))
        self.assertEqual((0, 4), tuple(game.engine._numeric_stat(wall.object_id, stat) for stat in ("power","toughness")))
        self.assertTrue({"defender", "flying"}.issubset(game.engine._combat_keywords(wall)))
        hand = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABC"}
        self.activate(game, "A", source, delta=1, targets=["B"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((hand["A"]+1, hand["B"]+1, hand["C"]),
                         tuple(len(game.state.players[seat].zones["hand"]) for seat in "ABC"))
        self.replay(game, load=True)

    def test_actual_direction_survives_departure_skips_eliminated_seat_and_expires(self):
        game = self.session(175010)
        source = self.add(game.engine, SOURCE, ref="departing-teyo")
        source.counters["loyalty"] = 4
        attacker = self.add(game.engine, "Grizzly Bears", ref="directional-attacker")
        attacker.acquired_control_turn_count = -1
        walker = self.add(game.engine, SOURCE, seat="C", ref="nearest-walker")
        walker.counters["loyalty"] = 4
        foreign = self.add(game.engine, SOURCE, seat="B", ref="other-walker")
        foreign.counters["loyalty"] = 4
        battle = self.add(game.engine, "Invasion of Zendikar", seat="B", ref="other-destination")
        battle.battle_protector = "C"
        battle.counters["defense"] = 3
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 2})
        self.ready(game, source)
        self.assertIn(battle.ref, [row["id"] for row in game.engine._attackable_battles("A")])
        self.activate(game, "A", source, delta=-2)
        self.assertEqual(2, game.state.cards[source.object_id].counters["loyalty"])
        self.cast(game, "B", bounce, [source.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        self.choose_direction(game, "A", "right")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        effect, = self.journal(game)
        self.assertEqual(("A","right"), (effect.controller,effect.direction))
        self.assertEqual(effect, ResolvedDirectionalAttackRestriction.from_dict(effect.to_dict()))
        self.priority(game, "D")
        self.act(game, "D", {"action_id": "concede", "choices": {"confirm_concede": True}})
        game = self.replay(game, load=True)
        context = self.combat_offer(game, "A")
        self.assertEqual({"C", walker.ref}, set(context["defenders"]))
        self.assertEqual([], context["battle_defenders"])
        for wrong in ("B", foreign.ref, battle.ref):
            self.act(game, "A", {"action_id": "attack", "attackers": {attacker.ref: wrong}}, accepted=False)
        turn = game.state.turn_sequence
        self.act(game, "A", {"action_id": "attack", "attackers": {attacker.ref: walker.ref}})
        self.until(game, lambda s:s.state.active_player == "A" and s.state.turn_sequence > turn
                   and s.state.pending_decision.kind == "priority")
        self.assertFalse(self.journal(game))
        self.replay(game, load=True)

    def test_copy_updates_only_its_original_incarnation_and_separate_directions_intersect(self):
        game = self.session(175011)
        source = self.add(game.engine, SOURCE, ref="first-teyo")
        source.counters["loyalty"] = 4
        other = self.add(game.engine, SOURCE, seat="B", ref="other-teyo")
        other.counters["loyalty"] = 4
        copy = self.add(game.engine, "Lithoform Engine")
        attacker = self.add(game.engine, "Grizzly Bears", seat="B", ref="conflicted-attacker")
        attacker.acquired_control_turn_count = -1
        self.ready(game, source, mana={"C": 2})
        self.activate(game, "A", source, delta=-2)
        self.activate(game, "A", copy, targets=[game.state.stack[-1].ref])
        self.choose_direction(game, "A", "left")
        self.assertEqual(["left"], [effect.direction for effect in self.journal(game)])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        self.choose_direction(game, "A", "right")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["right","right"], [effect.direction for effect in self.journal(game)])
        self.assertEqual(2, game.state.cards[source.object_id].counters["loyalty"])
        self.until(game, lambda s:s.state.active_player == "B" and s.state.phase == "precombat_main"
                   and s.state.pending_decision.kind == "priority")
        self.activate(game, "B", other, delta=-2)
        self.choose_direction(game, "B", "left")
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"left","right"}, {effect.direction for effect in self.journal(game)})
        self.until(game, lambda s:s.state.active_player == "B" and s.state.step == "declare_attackers"
                   and s.state.combat.attackers_declared and s.state.pending_decision.kind == "priority")
        self.assertFalse(game.state.combat.attackers)
        from quorune.rules.next_turn_attack_restrictions import attack_declaration_targets

        engine = game.engine
        self.assertEqual([], attack_declaration_targets(
            engine, "B", engine._attackable_planeswalkers("B"), engine._attackable_battles("B"),
        ))
        self.act(game, "B", {"action_id": "attack", "attackers": {attacker.ref: "A"}}, accepted=False)
        self.replay(game, load=True)
