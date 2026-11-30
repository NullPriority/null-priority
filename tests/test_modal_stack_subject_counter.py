"""Verify stock Choose one branches with a current stack spell target."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.zone_result_runtime_requirements import stack_spell_target_counter_runtime_dependencies
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.stack_spell_targeting import CURRENT_TARGET_COUNTER_CAPABILITIES, StackSpellTargetPredicate
from scripts.build_test_database import build_fixture_database


class ModalStackSubjectCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "modal-stack-subject-counter.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/modal-stack-subject-counter-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Modal stack subject counter", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        charm = self.add(game.engine, "Dawn Charm", zone="hand", ref="dawn-mode-spell")
        self.assert_closed(game, charm)
        return game, charm

    def start(self, game, *cards, active="A", pools=None):
        for card in cards:
            self.assert_closed(game, card)
        mana_by_seat = dict(pools or {})
        mana_by_seat["A"] = {**mana_by_seat.get("A", {}), "C": 1, "W": 1}
        self.prepare(game, actor=active, active=active, mana=mana_by_seat.pop(active, {}))
        if active != "A":
            game.state.current_turn = replace(game.state.current_turn, player=active)
            game.state.last_normal_turn_player = active
        for seat, mana in mana_by_seat.items():
            game.state.players[seat].mana_pool.update(mana)
        self.checkpoint(game)

    def receive(self, game, seat, command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act(f"pilot:{seat}", command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def cast_offer(self, game, seat, card):
        self.priority(game, seat)
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"] == f"cast:{card.ref}")
        return offer

    def mode_command(self, offer, mode, targets=()):
        return {"action_id": offer["id"], "modes": [mode], "targets": list(targets), "pay": "auto"}

    def on_stack(self, game, card):
        item, = (item for item in game.state.stack if item.card_object_id == card.object_id)
        return item

    def test_original_counter_mode_accepts_a_spell_with_multiple_targets_including_you(self):
        game, charm = self.scene(700260101)
        bolt = self.add(game.engine, "Electrolyze", seat="B", zone="hand")
        hidden = self.add(game.engine, "Shunt", seat="D", zone="hand", ref="dawn-private-D")
        self.start(game, bolt, pools={"B": {"C": 1, "U": 1, "R": 1}})
        offer = self.cast_offer(game, "B", bolt)
        self.receive(game, "B", {"action_id": offer["id"], "targets": ["C", "A"],
                                 "damage_allocation": {"C": 1, "A": 1}, "pay": "auto"})
        original = self.on_stack(game, bolt)
        self.assertEqual(["C", "A"], original.targets)
        charm_offer = self.cast_offer(game, "A", charm)
        schema = charm_offer["target_schema"]
        self.assertIn("mode_3", schema["legal_modes"])
        group, = schema["mode_schemas"]["mode_3"]["groups"]
        self.assertEqual([original.ref], group["legal_refs"])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            view = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(charm_offer["id"], view)
            if principal != "pilot:D":
                self.assertNotIn(hidden.ref, view)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))

        command = self.mode_command(charm_offer, "mode_3", [original.ref])
        self.reject(game, "D", command)
        self.reject(game, "A", self.mode_command(charm_offer, "mode_3"))
        self.reject(game, "A", {**command, "modes": ["mode_1", "mode_3"]})
        game = self.replay(game, load=True)
        self.receive(game, "A", command)
        self.assertEqual(["mode_3"], self.on_stack(game, charm).modes)
        self.assertEqual([original.ref], self.on_stack(game, charm).targets)
        hand = len(game.state.players["B"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 40, hand), (game.state.players["A"].life, game.state.players["C"].life,
                                         len(game.state.players["B"].zones["hand"])))
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[charm.object_id].zone)
        self.assertTrue(any(event.code == "stack.counter" for event in game.state.events))
        self.replay(game)

    def test_original_counter_mode_rejects_other_seats_and_revalidates_a_retargeted_spell(self):
        game, charm = self.scene(700260102)
        wrong = self.add(game.engine, "Shock", seat="B", zone="hand", ref="dawn-wrong-shock")
        right = self.add(game.engine, "Shock", seat="B", zone="hand", ref="dawn-original-shock")
        shunt = self.add(game.engine, "Shunt", seat="C", zone="hand")
        self.start(game, right, shunt, pools={"B": {"R": 2}, "C": {"C": 1, "R": 2}})
        self.cast_for(game, "B", wrong, ["C"])
        wrong_ref = self.on_stack(game, wrong).ref
        offer = self.cast_offer(game, "A", charm)
        self.assertNotIn("mode_3", offer["target_schema"]["legal_modes"])
        self.reject(game, "A", self.mode_command(offer, "mode_3", [wrong_ref]))
        self.cast_for(game, "B", right, ["A"])
        right_ref = self.on_stack(game, right).ref
        offer = self.cast_offer(game, "A", charm)
        group, = offer["target_schema"]["mode_schemas"]["mode_3"]["groups"]
        self.assertEqual([right_ref], group["legal_refs"])
        self.reject(game, "A", self.mode_command(offer, "mode_3", [wrong_ref]))
        self.receive(game, "A", self.mode_command(offer, "mode_3", [right_ref]))
        charm_ref = self.on_stack(game, charm).ref
        self.cast_for(game, "C", shunt, [right_ref])
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (choice.kind, choice.actors))
        command = {"action_id": "choose", "targets": ["D"]}
        self.reject(game, "A", command)
        game = self.replay(game, load=True)
        self.receive(game, "C", command)
        self.assertEqual(["D"], self.on_stack(game, right).targets)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 40, 38, 38), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.assertTrue(any(event.code == "target.illegal" and event.details["stack"] == charm_ref
                            and event.details["target"] == right_ref for event in game.state.events))
        self.assertFalse(any(event.code == "stack.counter" and event.details["stack"] == right_ref
                             for event in game.state.events))
        self.replay(game)

    def test_counter_mode_can_choose_the_casters_own_spell_targeting_them(self):
        game, charm = self.scene(700260106)
        shock = self.add(game.engine, "Shock", zone="hand")
        self.start(game, shock, pools={"A": {"R": 1}})
        self.cast_for(game, "A", shock, ["A"])
        attacked = self.on_stack(game, shock).ref
        offer = self.cast_offer(game, "A", charm)
        self.receive(game, "A", self.mode_command(offer, "mode_3", [attacked]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertTrue(any(event.code == "stack.counter" and event.details["stack"] == attacked
                            for event in game.state.events))
        self.replay(game)

    def test_regeneration_mode_uses_another_players_creature_and_one_native_destruction_shield(self):
        game, charm = self.scene(700260103)
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        land = self.add(game.engine, "Plains", seat="B", ref="dawn-plain-land-not-creature")
        murder = self.add(game.engine, "Murder", seat="C", zone="hand")
        second = self.add(game.engine, "Murder", seat="D", zone="hand", ref="dawn-second-destruction")
        self.start(game, bear, murder, second, pools={"C": {"C": 1, "B": 2}, "D": {"C": 1, "B": 2}})
        self.cast_for(game, "C", murder, [bear.ref])
        offer = self.cast_offer(game, "A", charm)
        target = self.on_stack(game, murder)
        self.assertNotIn("mode_3", offer["target_schema"]["legal_modes"])
        self.reject(game, "A", self.mode_command(offer, "mode_3", [target.ref]))
        self.reject(game, "A", self.mode_command(offer, "mode_2", [land.ref]))
        self.receive(game, "A", self.mode_command(offer, "mode_2", [bear.ref]))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[bear.object_id].regeneration_shields)
        self.assertIsNone(self.resolve(game))
        regenerated = game.state.cards[bear.object_id]
        self.assertEqual(("battlefield", "B", True, 0),
                         (regenerated.zone, regenerated.controller, regenerated.tapped, regenerated.regeneration_shields))
        self.cast_for(game, "D", second, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game)

    def combat(self, game, seat, attackers):
        self.until(game, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "combat.attackers"
                   and state.state.active_player == seat)
        self.receive(game, seat, {"action_id": "attack", "attackers": attackers})
        self.until(game, lambda state: state.state.phase == "postcombat_main")

    def test_prevention_mode_spans_other_players_combat_and_expires_for_the_next_turn(self):
        game, charm = self.scene(700260104)
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="dawn-B-attacker")
        second = self.add(game.engine, "Savannah Lions", seat="B", ref="dawn-second-B-attacker")
        next_turn = self.add(game.engine, "Grizzly Bears", seat="C", ref="dawn-next-combat-attacker")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        for card in (first, second, next_turn):
            card.acquired_control_turn_count = -1
        self.start(game, first, second, next_turn, shock, active="B", pools={"B": {"R": 1}})
        offer = self.cast_offer(game, "A", charm)
        self.assertNotIn("mode_3", offer["target_schema"]["legal_modes"])
        self.reject(game, "A", self.mode_command(offer, "mode_1", [first.ref]))
        self.receive(game, "A", self.mode_command(offer, "mode_1"))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "B", shock, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["D"].life)
        self.combat(game, "B", {first.ref: "C", second.ref: "D"})
        self.assertEqual((40, 38), (game.state.players["C"].life, game.state.players["D"].life))
        game = self.replay(game, load=True)
        self.combat(game, "C", {next_turn.ref: "A"})
        self.assertEqual(38, game.state.players["A"].life)
        self.replay(game)

    def test_nested_stack_subject_authority_rejects_wrong_timing_and_malformed_branches(self):
        game, charm = self.scene(700260105)
        program, = game.engine.semantics.programs_for_oracle(charm.oracle_id)
        self.assertEqual(CURRENT_TARGET_COUNTER_CAPABILITIES, stack_spell_target_counter_runtime_dependencies(program))
        for changes in ({"event": "activate", "active_zone": "battlefield"},
                        {"effects": ({"op": "draw", "player": "$controller", "count": 1},)}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                stack_spell_target_counter_runtime_dependencies(replace(program, **changes))
        for field, value in (("count", True), ("predicate", StackSpellTargetPredicate.SOURCE.value),
                             ("effects", [{"op": "draw", "player": "$controller", "count": 1}])):
            schema = program.to_dict()["target_schema"]
            schema["modes"]["mode_3"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                stack_spell_target_counter_runtime_dependencies(replace(program, target_schema=schema))
