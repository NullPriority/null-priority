"""Choose one permanent for each committed opposing damage occurrence."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as native_turns
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_damage_source_sacrifice import opponent_damage_source_player_set
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


MICHIKO = "Michiko Konda, Truth Seeker"


class OpponentDamageSourceSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "opponent-damage-source-sacrifice.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/opponent-damage-source-sacrifice-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Committed damage source", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def zone(self, game, card):
        return game.state.cards[card.object_id].zone

    def sacrifice(self, game, card, *, seat="B", accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "choose", "cards": [card.ref]})
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_actual_departed_spell_uses_its_original_opposing_controller_and_one_permanent(self):
        game = self.playing(61127296)
        source = self.add(game.engine, MICHIKO)
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        self_damage = self.add(game.engine, "Shock", zone="hand")
        first = self.add(game.engine, "Sol Ring", seat="B")
        second = self.add(game.engine, "Wall of Denial", seat="B")
        foreign = self.add(game.engine, "Plains", seat="C")
        for card in (source, bolt, self_damage, first, second):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"R": 1})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        life_before = game.state.players["A"].life
        self.cast_for(game, "A", self_damage, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life_before - 2, game.state.players["A"].life)
        self.assertEqual([], game.state.stack)

        self.cast_for(game, "B", bolt, ["A"])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.zone(game, bolt))
        self.assertEqual(life_before - 5, game.state.players["A"].life)
        trigger, = game.state.stack
        self.assertEqual((source.object_id, "A", []), (trigger.source_object_id, trigger.controller, list(trigger.targets)))
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("choice.apnap", ["B"]), (pending.kind, pending.actors))
        self.sacrifice(game, second, seat="C", accepted=False)
        self.sacrifice(game, foreign, accepted=False)
        self.sacrifice(game, second)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.zone(game, second))
        self.assertEqual("battlefield", self.zone(game, first))
        self.assertEqual("battlefield", self.zone(game, foreign))
        self.replay(game, load=True)

    def test_actual_double_strike_binds_two_independent_sacrifice_choices(self):
        game = self.playing(61127297)
        source = self.add(game.engine, MICHIKO)
        attacker = self.add(game.engine, "Fencing Ace", seat="B")
        first = self.add(game.engine, "Sol Ring", seat="B")
        second = self.add(game.engine, "Plains", seat="B")
        for card in (source, attacker, first):
            self.assert_closed(game, card)
        attacker.acquired_control_turn_count = -1
        self.prepare(game, actor="B", active="B")
        game.state.current_turn = replace(game.state.current_turn, player="B")
        game.state.last_normal_turn_player = "B"
        self.checkpoint(game)
        initial_life = game.state.players["A"].life
        self.until(game, lambda item: item.state.pending_decision.kind == "combat.attackers")
        attack = game.act("pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "A"}})
        self.assertTrue(attack.ok, attack.summary)
        steps = []
        for damage, card in enumerate((first, second), start=1):
            self.until(game, lambda item: item.state.pending_decision.kind == "choice.apnap")
            self.assertEqual(["B"], game.state.pending_decision.actors)
            self.assertEqual(initial_life - damage, game.state.players["A"].life)
            steps.append(game.state.combat.damage_step_index)
            self.sacrifice(game, card)
            self.assertEqual("graveyard", self.zone(game, card))
        self.assertEqual([0, 1], steps)
        self.assertEqual("battlefield", self.zone(game, attacker))
        self.replay(game, load=True)

    def test_actual_opponent_without_a_permanent_finishes_the_trigger_without_a_choice(self):
        game = self.playing(61127298)
        source = self.add(game.engine, MICHIKO)
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, actor="A", active="A")
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "B", bolt, ["A"])
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.zone(game, bolt))
        self.replay(game, load=True)

    def test_complete_original_requires_an_opposing_damage_source_and_a_single_sacrifice(self):
        original = self.db.lookup(MICHIKO, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Michiko Konda, Truth Seeker")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        trigger, = (program for program in semantics.programs_for_oracle(original.oracle_id)
                    if program.ability_id.startswith("trigger:"))
        self.assertIsNone(trigger.target_schema)
        effect, = trigger.effects
        self.assertEqual(("damage.dealt", "sacrifice", 1), (trigger.event, effect["then"], effect["count"]))
        self.assertEqual(opponent_damage_source_player_set(), effect["players"])
        for old, new in (("an opponent controls", "you control"),
                         ("a permanent of their choice", "two permanents of their choice")):
            with self.subTest(new=new):
                changed = replace(original, oracle_text=original.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                ).status)


OBLITERATOR = "Phyrexian Obliterator"


class CountedDamageSourceSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "counted-damage-source-sacrifice.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/phyrexian-obliterator-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Each committed damage dealer", [
            DeckEntry("Sliver Hivelord", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Sliver Hivelord"])

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def sacrifice(self, game, seat, cards, *, valid=True):
        self.send(game, seat, {"action_id": "choose", "cards": [card.ref for card in cards]}, valid=valid)

    def assert_choice(self, game, seat, count, expected):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("choice.apnap", [seat]), (decision.kind, decision.actors))
        projected = game.packet(f"pilot:{seat}", full=True)["decision"]
        self.assertEqual(count, projected["ctx"]["count"])
        self.assertEqual(set(expected), set(projected["ctx"]["options"]))
        for observer in set("ABCD") - {seat}:
            self.assertIsNone(game.packet(f"pilot:{observer}", full=True)["decision"])

    def zone(self, game, card):
        return game.state.cards[card.object_id].zone

    def test_actual_self_and_opponent_spells_route_exact_and_short_sacrifices(self):
        game = self.session(1454001)
        source = self.add(game.engine, OBLITERATOR)
        shock = self.add(game.engine, "Shock", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        ring = self.add(game.engine, "Sol Ring", ref="obliterator-own-ring")
        land = self.add(game.engine, "Plains", ref="obliterator-own-land")
        only = self.add(game.engine, "Sol Ring", seat="B", ref="obliterator-opposing-ring")
        foreign = self.add(game.engine, "Plains", seat="C", ref="obliterator-foreign")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="obliterator-private-card")
        for card in (source, shock, bolt):
            self.assert_closed(game, card)
        self.assertIn("trample", game.engine._combat_keywords(source))
        self.prepare(game, active="A", actor="A", mana={"R": 1})
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)

        self.cast_for(game, "A", shock, [source.ref])
        self.resolve_top(game)
        (trigger,) = game.state.stack
        self.assertEqual(("A", "A", 2, []), (trigger.controller, trigger.context["source_controller"],
                                             trigger.context["amount"], list(trigger.targets)))
        self.assert_choice(game, "A", 2, (card.ref for card in (source, ring, land)))
        game = self.replay(game, load=True)
        self.sacrifice(game, "C", [ring, land], valid=False)
        self.sacrifice(game, "A", [ring], valid=False)
        self.sacrifice(game, "A", [ring, foreign], valid=False)
        self.sacrifice(game, "A", [ring, ring], valid=False)
        self.sacrifice(game, "A", [ring, land])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["graveyard", "graveyard"], [self.zone(game, card) for card in (ring, land)])
        self.assertEqual(2, game.state.cards[source.object_id].marked_damage)

        self.cast_for(game, "B", bolt, [source.ref])
        self.resolve_top(game)
        (trigger,) = game.state.stack
        self.assertEqual(("A", "B", 3, bolt.object_id),
                         (trigger.controller, trigger.context["source_controller"], trigger.context["amount"],
                          trigger.context["card_object_id"]))
        self.assertEqual("B", trigger.context["occurrence_controller_information_lki"]["information"]["controller"])
        self.assertEqual(["graveyard", "graveyard"], [self.zone(game, card) for card in (source, bolt)])
        self.assert_choice(game, "B", 1, (only.ref,))
        game = self.replay(game, load=True)
        self.sacrifice(game, "B", [only])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.zone(game, only))
        self.assertEqual("battlefield", self.zone(game, foreign))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_actual_two_simultaneous_dealers_keep_lethal_lki_and_use_live_control(self):
        game = self.session(1454002)
        source = self.add(game.engine, OBLITERATOR)
        source.acquired_control_turn_count = -1
        dead = self.add(game.engine, "Giant Spider", seat="B")
        live = self.add(game.engine, "Centaur Courser", seat="B")
        seize = self.add(game.engine, "Word of Seizing", seat="C", zone="hand")
        hands = self.add(game.engine, "Sol Ring", seat="D", zone="hand", ref="obliterator-combat-private")
        b_land = tuple(self.add(game.engine, "Plains", seat="B", ref=f"obliterator-b-{index}") for index in range(3))
        c_land = tuple(self.add(game.engine, "Mountain", seat="C", ref=f"obliterator-c-{index}") for index in range(5))
        for card in (source, seize):
            self.assert_closed(game, card)
        self.prepare(game, active="A", actor="A")
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self.send(game, "A", {"action_id": "attack", "attackers": {source.ref: "B"}})
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
        self.send(game, "B", {"action_id": "block", "blocks": {dead.ref: [source.ref], live.ref: [source.ref]}})
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.damage")
        self.send(game, "A", {"action_id": "assign_damage", "assignments": [
            {"source": source.ref, "target": dead.ref, "amount": 4},
            {"source": source.ref, "target": live.ref, "amount": 1},
        ]})
        self.until(game, lambda current: current.state.pending_decision.kind == "trigger.order")
        self.assertEqual(["graveyard", "graveyard", "battlefield"],
                         [self.zone(game, card) for card in (source, dead, live)])
        game = self.replay(game, load=True)
        group = game.state.pending_trigger_batches[0].groups[0]
        self.assertEqual("A", group.controller)
        by_dealer = {item["context"]["card_object_id"]: item for item in group.items}
        self.assertEqual({dead.object_id: 2, live.object_id: 3},
                         {obj: item["context"]["amount"] for obj, item in by_dealer.items()})
        self.assertEqual(1, len({item["context"]["event_id"] for item in group.items}))
        order = [by_dealer[dead.object_id].ref, by_dealer[live.object_id].ref]
        self.send(game, "B", {"action_id": "order", "triggers": order}, valid=False)
        self.send(game, "A", {"action_id": "order", "triggers": order})
        self.cast_for(game, "C", seize, [live.ref])
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[live.object_id].controller)
        self.assert_choice(game, "C", 3, (card.ref for card in (live, *c_land)))
        game = self.replay(game, load=True)
        self.sacrifice(game, "C", [live, *c_land[:2]])
        self.assert_choice(game, "B", 2, (card.ref for card in b_land))
        self.sacrifice(game, "B", b_land[:2])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["graveyard", "graveyard", "battlefield"], [self.zone(game, card) for card in b_land])
        self.assertEqual(["graveyard"] * 3 + ["battlefield"] * 3,
                         [self.zone(game, card) for card in (live, *c_land)])
        for seat in "ABC":
            self.assertNotIn(hands.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_actual_full_prevention_creates_no_damage_trigger(self):
        game = self.session(1454003)
        source = self.add(game.engine, OBLITERATOR)
        wanderer = self.add(game.engine, "The Wanderer")
        wanderer.counters["loyalty"] = 5
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        ring = self.add(game.engine, "Sol Ring", seat="B")
        for card in (source, wanderer, bolt):
            self.assert_closed(game, card)
        self.prepare(game, active="A", actor="A")
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "B", bolt, [source.ref])
        self.resolve_top(game)
        self.assertEqual(0, game.state.cards[source.object_id].marked_damage)
        self.assertEqual([], game.state.stack)
        self.assertEqual("battlefield", self.zone(game, ring))
        self.replay(game, load=True)

    def test_original_dealer_clause_and_runtime_dependency_fail_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.opponent_damage_source_sacrifice import (
            COUNTED_DAMAGE_SOURCE_SACRIFICE_CAPABILITY, counted_damage_source_sacrifice_condition,
            counted_damage_source_sacrifice_effect,
        )

        original = self.db.lookup(OBLITERATOR, fuzzy=False)
        settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(original, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        (node,) = [member for member in ir.faces[0].nodes if member.event == "damage.dealt"]
        self.assertEqual(counted_damage_source_sacrifice_condition(), node.event_condition)
        self.assertEqual((counted_damage_source_sacrifice_effect(),), node.effects)
        self.assertIn(COUNTED_DAMAGE_SOURCE_SACRIFICE_CAPABILITY, node.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, OBLITERATOR)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        (program,) = semantics.programs_for_oracle(original.oracle_id, event="damage.dealt")
        capabilities = tuple(dep for dep in program.capability_dependencies
                             if dep != COUNTED_DAMAGE_SOURCE_SACRIFICE_CAPABILITY)
        missing = replace(program, capability_dependencies=capabilities,
                          capability_closure=self.registry.closure(capabilities, profile="commander_review").to_dict())
        result = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(result["strict"], result)
        self.assertIn("capability:undeclared_runtime_dependency:" + COUNTED_DAMAGE_SOURCE_SACRIFICE_CAPABILITY,
                      result["blockers"])
        for altered in (replace(program, event_condition=None),
                        replace(program, effects=({**program.effects[0], "count": 3},))):
            result = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        for old, new in (("a source deals", "an opponent's source deals"), ("this creature", "target creature"),
                         ("that many permanents", "a permanent"), ("that source's controller", "that player")):
            changed = replace(original, oracle_text=original.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **settings).status)
        with patch("quorune.compiler.damage_permanent_event_bindings._counted_damage_source_sacrifice_binding_spec",
                   return_value=None):
            self.assertEqual(1, len(compile_oracle_card(original, **settings).material_residuals))
