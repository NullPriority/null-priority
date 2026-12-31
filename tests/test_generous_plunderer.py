"""Exercise the original card through native decisions and exact four-seat replay."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.crime import crime_count_this_turn
from quorune.rules.defending_artifact_damage import CAPABILITY as ATTACK, FIELD as ATTACK_FIELD
from quorune.rules.token_creation_reflexive import (
    UPKEEP_TREASURE_REFLEXIVE_CAPABILITY as UPKEEP, optional_treasure_reflexive_parts,
)
from quorune.reflexive_trigger_model import TOKEN_CREATION_REFLEXIVE_FIELD
from test_controller_creature_keyword_absence import register_card


CARD = "Generous Plunderer"
PROFILE = "commander_review"


class GenerousPlundererTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="generous-plunderer.sqlite3",
        sources=("generous-plunderer-cards.json", "precons-finish-cards.json", "fixed-direct-phasing-cards.json"),
        deck_name="Generous Plunderer native Commander",
        commander="Sliver Hivelord",
    )

    def assert_rejected(self, session, seat, command):
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def private_replay(self, session, hidden):
        for seat in session.engine.active_seats:
            packet = json.dumps(session.packet("pilot:" + seat, full=True))
            if seat == hidden.owner:
                self.assertIn(hidden.ref, packet)
            else:
                self.assertNotIn(hidden.ref, packet)
                self.assertNotIn(hidden.object_id, packet)
                self.assertNotIn(hidden.printed_name, packet)
        return self.replay(session, load=True)

    def treasures(self, session, seat):
        return [card for card in session.state.cards.values() if card.zone == "battlefield"
                and card.controller == seat and card.is_token and card.printed_name == "Treasure Token"]

    def upkeep(self, seed, *, doubled=False, bounce=False):
        game = self.session(seed)
        source = self.add(game.engine, CARD)
        basic = game.state.players["D"].zones["hand"][0]
        game.engine.move_card(basic, "library", log=False, reason="fixture setup")
        hidden = self.add(game.engine, "Humble", seat="D", zone="hand", ref="private-plunderer-choice")
        if doubled:
            self.add(game.engine, "Parallel Lives")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand") if bounce else None
        if removal:
            self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, active="D", actor="D")
        game.state.current_turn = replace(game.state.current_turn, player="D")
        game.state.last_normal_turn_player = "D"
        game.state.phase, game.state.step = "ending", "end_step"
        self.checkpoint(game)
        self.until(game, lambda session: self.trigger_count(session, source) == 1)
        parent, = game.state.stack
        self.assertEqual(("A", "upkeep", []), (parent.controller, game.state.step, parent.targets))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual(0, crime_count_this_turn(game.state, "A"))
        self.assertFalse(self.treasures(game, "A"))
        if removal:
            self.cast(game, "B", removal, [source.ref])
            self.resolve_top(game)
            self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        return game, source, parent, hidden

    def accept(self, game):
        command = {"action_id": "choose", "choice": "apply"}
        self.assert_rejected(game, "B", command)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        return game.state.stack[-1]

    def concede(self, game, seat):
        self.priority(game, seat)
        result = game.act("pilot:" + seat, {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn(seat, game.engine.active_seats)

    def test_actual_optional_treasure_child_targets_once_and_alone_creates_tapped_treasure(self):
        game, source, parent, hidden = self.upkeep(60312081, doubled=True, bounce=True)
        game = self.private_replay(game, hidden)
        child = self.accept(game)
        self.assertEqual((parent.ref, source.object_id, "A", []),
            (child.context["reflexive_parent"], child.source_object_id, child.controller, child.targets))
        self.assertNotIn(parent.ref, [item.ref for item in game.state.stack])
        self.assertEqual(0, crime_count_this_turn(game.state, "A"))
        own = self.treasures(game, "A")
        self.assertEqual(2, len(own))
        self.assertTrue(all(not token.tapped for token in own))
        self.assertTrue(all(not self.treasures(game, seat) for seat in "BCD"))
        game = self.private_replay(game, hidden)
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertEqual({"B", "C", "D"}, set(legal))
        self.assert_rejected(game, "C", {"action_id": "choose", "targets": ["B"]})
        self.assert_rejected(game, "A", {"action_id": "choose", "targets": ["A"]})
        self.assert_rejected(game, "A", {"action_id": "choose", "targets": ["B", "C"]})
        self.target(game, "A", ["B"])
        self.assertEqual(1, crime_count_this_turn(game.state, "A"))
        self.assertFalse(self.treasures(game, "B"))
        self.resolve_top(game)
        token, = self.treasures(game, "B")
        self.assertEqual(("B", True), (token.owner, token.tapped))
        self.assertTrue(all(not self.treasures(game, seat) for seat in "CD"))
        self.private_replay(game, hidden)

    def test_actual_decline_and_child_participant_departures_preserve_independence(self):
        for outcome in ("decline", "B", "A"):
            with self.subTest(outcome=outcome):
                game, source, parent, hidden = self.upkeep(60312090 + len(outcome))
                if outcome == "decline":
                    result = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(0, crime_count_this_turn(game.state, "A"))
                    self.assertFalse(self.treasures(game, "A"))
                else:
                    self.accept(game)
                    self.target(game, "A", ["B"])
                    self.concede(game, outcome)
                    game = self.private_replay(game, hidden)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(int(outcome != "A"), len(self.treasures(game, "A")))
                self.assertFalse(game.state.stack)
                self.assertTrue(all(not self.treasures(game, seat) for seat in "BCD"))
                self.private_replay(game, hidden)

    def combat(self, seed, mode, *, empty=False):
        game = self.session(seed)
        source = self.add(game.engine, CARD, zone="hand")
        self.add(game.engine, "Fervor")
        self.add(game.engine, "Sol Ring", seat="D", ref="nontarget-artifact")
        self.add(game.engine, "Ornithopter", seat="D", ref="second-nontarget-artifact")
        self.add(game.engine, "Plains", seat="B")
        artifact = None
        if not empty:
            artifact = self.add(game.engine, "Sol Ring", seat="B")
            self.add(game.engine, "Ornithopter", seat="B")
        attacked = None
        if mode == "walker":
            attacked = self.add(game.engine, "Jace Beleren", seat="B")
            attacked.counters["loyalty"] = 4
        if mode == "battle":
            attacked = self.add(game.engine, "Invasion of Zendikar", seat="C")
            attacked.counters["defense"] = 6
            attacked.battle_protector = "B"
        response = {name: self.add(game.engine, name, seat="C", zone="hand") for name in ("Unsummon", "Disenchant")}
        for index, name in enumerate(("Island", "Plains", "Plains")):
            self.add(game.engine, name, seat="C", ref="plunderer-response-land-" + str(index))
        hidden = self.add(game.engine, "Humble", seat="D", zone="hand", ref="plunderer-attack-private")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "R": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        source = game.state.cards[source.object_id]
        self.assertIn("menace", game.engine._combat_keywords(source))
        self.attack(game, [(source, attacked.ref if attacked is not None else "B")])
        ability, = game.state.stack
        self.assertEqual(("B", "A", [], source.object_id),
            (ability.context["defending_player"], ability.controller, ability.targets, ability.source_object_id))
        self.assertEqual(0, crime_count_this_turn(game.state, "A"))
        return game, source, attacked, artifact, response, hidden

    def test_actual_player_walker_and_battle_use_live_artifacts_of_one_defender(self):
        for index, mode in enumerate(("player", "walker", "battle")):
            with self.subTest(mode=mode):
                game, source, attacked, artifact, response, hidden = self.combat(50850090 + index, mode)
                if mode == "battle":
                    self.cast(game, "C", response["Disenchant"], [artifact.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
                if mode == "walker":
                    self.cast(game, "C", response["Unsummon"], [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                game = self.private_replay(game, hidden)
                self.resolve_top(game)
                self.assertEqual(39 if mode == "battle" else 38, game.state.players["B"].life)
                self.assertTrue(all(game.state.players[seat].life == 40 for seat in "ACD"))
                if attacked:
                    counter = "defense" if mode == "battle" else "loyalty"
                    self.assertEqual(6 if mode == "battle" else 4, game.state.cards[attacked.object_id].counters[counter])
                self.private_replay(game, hidden)

    def test_reselected_defender_after_source_leaves_combat(self):
        for index, removal in enumerate(("Cloudshift", "Reality Ripple", "Unsummon")):
            with self.subTest(removal=removal):
                game = self.session(50850700 + index)
                source = self.add(game.engine, CARD)
                source.acquired_control_turn_count = -1
                original = source.logical_object_id
                signpost = self.add(game.engine, "Misleading Signpost", seat="B", zone="hand")
                response = self.add(game.engine, removal, seat="A", zone="hand")
                self.add(game.engine, "Sol Ring", seat="C")
                self.add(game.engine, "Ornithopter", seat="C")
                self.add(game.engine, "Plains", seat="A")
                self.add(game.engine, "Island", seat="A", ref="plunderer-blue")
                for n in range(3):
                    self.add(game.engine, "Island", seat="B", ref=f"signpost-blue-{n}")
                scenario.prepare_checkpoint(self, game, source, signpost, response)
                self.attack(game, [(source, "B")])
                self.cast(game, "B", signpost)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "choose", "targets": [source.ref],
                })
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "C"})
                self.assertEqual("C", game.state.combat.attackers[source.object_id])
                self.cast(game, "A", response, [source.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                current = game.state.cards[source.object_id]
                self.assertNotIn(source.object_id, game.state.combat.attackers)
                self.assertEqual("hand" if removal == "Unsummon" else "battlefield", current.zone)
                self.assertEqual(removal == "Reality Ripple", current.phased_out)
                if removal == "Cloudshift":
                    self.assertNotEqual(original, current.logical_object_id)
                last = game.state.combat.last_attacks[source.object_id]
                self.assertEqual((original, "C"), (last["attacker"], last["defending_player"]))
                trigger, = game.state.stack
                self.assertEqual("B", trigger.context["defending_player"])
                self.resolve_top(game)
                self.assertEqual([40, 40, 38, 40], [game.state.players[s].life for s in "ABCD"])
                self.replay(game, load=True)

    def test_actual_zero_count_and_departed_defender_do_not_deal_damage(self):
        for departed in (False, True):
            with self.subTest(departed=departed):
                game, _, _, _, _, hidden = self.combat(50850102 + departed, "player", empty=not departed)
                if departed:
                    self.concede(game, "B")
                self.resolve_top(game)
                self.assertTrue(all(game.state.players[seat].life == 40 for seat in "ABCD"))
                self.private_replay(game, hidden)

    def test_original_clauses_and_runtime_declarations_fail_closed(self):
        card = self.db.lookup(CARD, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        admitted, semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        programs = {program.event: program for program in semantics.programs_for_oracle(card.oracle_id)}
        upkeep, attack = programs["step.begin"], programs["creature.attacks"]
        self.assertIsNone(upkeep.target_schema)
        self.assertIsNone(attack.target_schema)
        wrapper, = upkeep.effects
        creation, child = optional_treasure_reflexive_parts(wrapper)
        self.assertTrue(child.effects[0]["tapped"])
        for program, cap in ((upkeep, UPKEEP), (attack, ATTACK)):
            with self.subTest(event=program.event):
                self.assertIn(cap, program.capability_dependencies)
                deps = [dep for dep in program.capability_dependencies if dep != cap]
                changed = replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, result["blockers"])
        bad_child = child.to_dict()
        bad_child["effects"][0]["tapped"] = False
        bad_parent = {**thaw_value(wrapper), "effects": [
            {**thaw_value(creation), TOKEN_CREATION_REFLEXIVE_FIELD: bad_child},
        ]}
        for changed in (replace(upkeep, event_condition=None), replace(upkeep, effects=[bad_parent]),
                replace(upkeep, target_schema=bad_child["target_schema"]), replace(attack, event="permanent.enter.self"),
                replace(attack, effects=[{**attack.effects[0], ATTACK_FIELD: True}])):
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)
        for original, substitute in (("your upkeep", "each upkeep"), ("tapped Treasure", "Treasure"),
                ("target opponent", "target player"), ("this creature attacks", "another creature attacks"),
                ("artifacts they control", "creatures they control")):
            with self.subTest(printed_change=substitute):
                mutated = replace(card, oracle_text=card.oracle_text.replace(original, substitute))
                self.assertNotEqual("exact", compile_oracle_card(
                    mutated, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)

    def test_withdrawing_each_typed_behavior_breaks_the_original_witness(self):
        with patch("quorune.rules.reflexive_triggers.enqueue_token_creation_reflexive", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_actual_optional_treasure_child_targets_once_and_alone_creates_tapped_treasure()
        with patch("quorune.rules.event_player_result_shapes.current_artifact_count", return_value=0):
            game, _, _, _, _, _ = self.combat(50850111, "player")
            self.resolve_top(game)
            with self.assertRaises(AssertionError):
                self.assertEqual(38, game.state.players["B"].life)
