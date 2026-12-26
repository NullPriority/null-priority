"""CR 603.4, 701.14, 701.40 and 708.8 through public commands."""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from quorune.carddb import CardDatabase
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.creature_power_damage_model import occurrence_power_damage_in
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import turned_face_up_fight as fight
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry

SHAMAN = "Temur War Shaman"
ORACLE = "fb683e18-50b8-4821-9a1a-86c6dea63ac9"
PROFILE = "commander_review"


class TurnedFaceUpFightTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        leader = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Turned-up fighters", [
            DeckEntry(leader, 1, "commander"), DeckEntry("Plains", 30),
        ], [leader])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _top(self, game, name):
        card = self.add(game.engine, name, ref="private-top", zone="library")
        self.assertEqual(card.object_id, game.state.players["A"].zones["library"][-1])
        return card

    def _manifest(self, game, body, *, reserve=None):
        source = self.add(game.engine, SHAMAN, ref="watcher")
        spell = self.add(game.engine, "Soul Summons", zone="hand", ref="summons")
        fighter = self._top(game, body)
        self.assert_closed(game, source)
        mana = dict(reserve if reserve is not None else {"G": 1, "C": 1})
        scenario.prepare_checkpoint(self, game, spell, mana={**mana, "C": mana.get("C", 0) + 1,
                                                             "W": mana.get("W", 0) + 1})
        self.cast_for(game, "A", spell, reserve=mana)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[fighter.object_id].face_down)
        self.assertFalse(game.state.stack)
        return source, fighter

    def _turn(self, game, fighter):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (a for a in actions if a["id"] == f"turn-face-up:{fighter.ref}:manifest")
        command = {"action_id": offer["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertFalse(game.state.cards[fighter.object_id].face_down)

    def _choose(self, game, *, accept):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["A"], game.state.pending_decision.actors)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "choice": "apply" if accept else "decline"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "choice": "arbitrary"})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.settle(game)
        return game

    def test_bound_turn_up_fight_and_supplier_withdrawal(self):
        from quorune.rules.creature_power_damage_capability_shapes import occurrence_power_damage_runtime_dependencies

        record = self.db.by_oracle_id(ORACLE)
        self.assertEqual((SHAMAN, "{4}{G}{G}", "4", "5"),
                         (record.name, record.mana_cost, record.power, record.toughness))

        def compile_card(card=record):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_card()
        self.assertEqual("exact", ir.status, ir.material_residuals)
        manifest, trigger = ir.faces[0].nodes
        self.assertTrue(manifest.exact and manifest.lowerable and trigger.exact and trigger.lowerable)
        self.assertEqual((1, 2), (manifest.span.line, trigger.span.line))
        self.assertEqual("manifest-controller-top-v1", manifest.template_id)
        self.assertEqual(({"op": "manifest_card", "mode": "top", "player": "$controller"},), manifest.effects)
        self.assertEqual(("permanent.turned_face_up", "battlefield", fight.condition(), fight.target()),
                         (trigger.event, trigger.active_zone, trigger.event_condition, trigger.target_schema))
        self.assertEqual((fight.optional_fight(),), trigger.effects)
        self.assertTrue(set(fight.REQUIREMENTS) <= set(trigger.capability_dependencies))
        self.assertNotIn(fight.CAPABILITY, manifest.capability_dependencies)
        for old, changed in (("may have it fight", "may have it fight twice"),
                             ("target creature you don't control", "each creature you don't control"),
                             ("if it's a creature", "if it's a creature with exactly two abilities")):
            with self.subTest(changed=changed):
                altered = replace(record, oracle_text=record.oracle_text.replace(old, changed))
                self.assertNotEqual(record.oracle_text, altered.oracle_text)
                self.assertNotEqual("exact", compile_card(altered).status)
        with patch.object(fight, "result", return_value=(None, (), None, ())) as omitted:
            missing = compile_card()
            self.assertTrue(omitted.called)
            self.assertNotEqual("exact", missing.status)
            self.assertEqual(manifest.template_id, missing.faces[0].nodes[0].template_id)
        self.assertEqual(trigger.effects, compile_card().faces[0].nodes[1].effects)

        card = compile_best_available_card_program(
            self.db, record, semantic_registry=SemanticRegistry(), capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        report = bind_card_program_runtime(card, capability_registry=self.registry, profile=PROFILE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual(2, len(card.abilities))
        program, = (p for p in card.abilities if p.event == "permanent.turned_face_up")
        self.assertTrue(fight.runtime_requirements(program, tuple(occurrence_power_damage_in(program.effects))))
        for cap in ("keyword_action.manifest.card", *fight.REQUIREMENTS):
            with self.subTest(withdrawn=cap):
                self.assert_shared_capability_required(ORACLE, cap)
                if cap == "keyword_action.manifest.card":
                    continue
                deps = [dep for dep in program.capability_dependencies if dep != cap]
                changed = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(bound["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, bound["blockers"])

        leaf, = occurrence_power_damage_in(program.effects)
        for change in ({"effects": [leaf]}, {"effects": []}, {"event": "permanent.enter"},
                       {"target_schema": {**program.target_schema, "count": True}},
                       {"coverage": [v for v in program.coverage if v != "intervening_condition"]},
                       {"event_condition": fight.condition()["all"][0]},
                       {"effects": [{**fight.optional_fight(), "effects": [{**leaf, "source": "$source"}]}]}):
            with self.subTest(changed=list(change)), self.assertRaises(ValueError):
                occurrence_power_damage_runtime_dependencies(replace(program, **change))
        self.assertTrue(bind_card_program_runtime(card, capability_registry=self.registry,
                                                profile=PROFILE)["strict_capability_ready"])

    def test_paid_shaman_manifest_and_private_turn_up(self):
        game = self.session(70881401)
        source = self.add(game.engine, SHAMAN, zone="hand", ref="paid-watcher")
        fighter = self._top(game, "Grizzly Bears")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 5, "G": 3})
        self.cast_for(game, "A", source, reserve={"C": 1, "G": 1})
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual(2, sum(game.state.players["A"].mana_pool.values()))
        self.resolve_top(game)
        entry, = game.state.stack
        self.assertEqual(source.object_id, entry.source_object_id)
        self.assertEqual("library", game.state.cards[fighter.object_id].zone)
        self.resolve_top(game)
        current = game.state.cards[fighter.object_id]
        self.assertEqual(("A", "A", "battlefield", True),
                         (current.owner, current.controller, current.zone, current.face_down))
        self.assertEqual([2, 2], [game.engine._numeric_stat(fighter.object_id, stat)
                                  for stat in ("power", "toughness")])
        for viewer in "BCD":
            state = json.dumps(game.packet("pilot:" + viewer, full=True))
            self.assertNotIn(fighter.printed_name, state)
            self.assertNotIn(fighter.oracle_id, state)
        identity = current.logical_object_id
        game = self.replay(game, load=True)
        self._turn(game, fighter)
        self.assertEqual(identity, game.state.cards[fighter.object_id].logical_object_id)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertFalse(game.state.stack, "No opposing creature is a legal target")
        self.assertIn(fighter.printed_name, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_self_and_other_controlled_turn_up_events(self):
        game = self.session(70881402)
        spell = self.add(game.engine, "Soul Summons", ref="manifest-source", zone="hand")
        target = self.add(game.engine, "Hill Giant", ref="legal-giant", seat="C")
        source = self._top(game, SHAMAN)
        self.assert_closed(game, source)
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 5, "G": 2, "W": 1})
        self.cast_for(game, "A", spell, reserve={"C": 4, "G": 2})
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self._turn(game, source)
        self.target(game, "A", [target.ref])
        only, = game.state.stack
        self.assertEqual((source.object_id, source.ref), (only.source_object_id, only.context["card"]))
        self.assertEqual("permanent.turned_face_up", only.context["event"])
        game = self._choose(game, accept=True)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual(3, game.state.cards[source.object_id].marked_damage)
        self.replay(game, load=True)

        # Break Open turns up another player's land. Control matches, creature status fails.
        game = self.session(70881403)
        self.add(game.engine, "Hill Giant", ref="otherwise-legal", seat="B")
        turn = self.add(game.engine, "Break Open", seat="B", zone="hand", ref="open-land")
        self.add(game.engine, "Mountain", seat="B")
        self.add(game.engine, "Plains", seat="B", ref="pay-generic")
        _, land = self._manifest(game, "Zoetic Cavern", reserve={})
        self.cast(game, "B", turn, [land.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.cards[land.object_id].face_down)
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        self.replay(game, load=True)

    def test_turn_up_fight_target_before_optional_choice(self):
        game = self.session(70881404)
        bear = self.add(game.engine, "Grizzly Bears", seat="C", ref="their-bear")
        giant = self.add(game.engine, "Hill Giant", seat="B", ref="their-giant")
        shaman, body = self._manifest(game, "Grizzly Bears")
        self._turn(game, body)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertEqual({bear.ref, giant.ref}, set(offered))
        for targets in ([], [body.ref], [shaman.ref], [bear.ref, giant.ref]):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {"action_id": "choose", "targets": targets})
        game = self.replay(game, load=True)
        self.target(game, "A", [bear.ref])
        trigger, = game.state.stack
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual(shaman.object_id, trigger.source_object_id)
        self.assertEqual(game.state.cards[body.object_id].logical_object_id, trigger.context["card_object_identity"])
        self.assertEqual([bear.ref], list(trigger.targets))
        game = self._choose(game, accept=False)
        for card in (body, bear, giant, shaman):
            self.assertEqual(0, game.state.cards[card.object_id].marked_damage)
        self.replay(game, load=True)

    def test_turn_up_fight_recheck_incarnations_and_control(self):
        for index, mode in enumerate(("fighter", "target", "watcher")):
            with self.subTest(mode=mode):
                game = self.session(70881410 + index)
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="their-body")
                reply = self.add(game.engine, "Unsummon" if mode == "watcher" else "Cloudshift",
                                 zone="hand", seat="B" if mode == "target" else "A", ref="reply")
                if mode == "target":
                    self.add(game.engine, "Plains", seat="B", ref="opponent-mana")
                reserve = {"C": 1, "G": 1, **({"W": 1} if mode == "fighter" else {"U": 1} if mode == "watcher" else {})}
                shaman, fighter = self._manifest(game, "Grizzly Bears", reserve=reserve)
                self._turn(game, fighter)
                self.target(game, "A", [target.ref])
                subject = {"watcher": shaman, "fighter": fighter, "target": target}[mode]
                original = game.state.cards[subject.object_id].logical_object_id
                self.cast(game, "B" if mode == "target" else "A", reply, [subject.ref])
                self.resolve_top(game)
                self.assertNotEqual(original, game.state.cards[subject.object_id].logical_object_id)
                game = self.replay(game, load=True)
                if mode == "watcher":
                    self.assertEqual("hand", game.state.cards[shaman.object_id].zone)
                    game = self._choose(game, accept=True)
                    for body in (target, fighter):
                        self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
                else:
                    self.assertIsNone(self.resolve(game))
                    for body in (target, fighter):
                        self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
                        self.assertEqual(0, game.state.cards[body.object_id].marked_damage)
                self.replay(game, load=True)

    def test_turn_up_fight_current_power_damage_and_replay(self):
        for index, mode in enumerate(("growth", "prevent", "zero")):
            with self.subTest(mode=mode):
                game = self.session(70881420 + index)
                name = {"growth": "Hill Giant", "prevent": "Samite Healer", "zero": "Wall of Omens"}[mode]
                target = self.add(game.engine, name, seat="B", ref="opposing-body")
                target.acquired_control_turn_count = -1
                if mode == "growth":
                    growth = self.add(game.engine, "Giant Growth", zone="hand", ref="pump")
                shaman, body = self._manifest(game, "Grizzly Bears", reserve={"C": 1, "G": 2})
                self._turn(game, body)
                self.target(game, "A", [target.ref])
                if mode == "growth":
                    self.cast(game, "A", growth, [body.ref])
                    self.resolve_top(game)
                elif mode == "prevent":
                    self.priority(game, "B")
                    offers = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer, = (a for a in offers if a["id"].startswith("activate:" + target.ref + ":"))
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": offer["id"], "targets": [body.ref], "pay": "auto"})
                    self.resolve_top(game)
                game = self._choose(game, accept=True)
                self.assertEqual(0, game.state.cards[shaman.object_id].marked_damage)
                self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
                self.assertEqual(3 if mode == "growth" else 0, game.state.cards[body.object_id].marked_damage)
                self.assertEqual("battlefield" if mode == "zero" else "graveyard",
                                 game.state.cards[target.object_id].zone)
                if mode == "zero":
                    self.assertEqual(2, game.state.cards[target.object_id].marked_damage)
                self.replay(game, load=True)

    def test_turn_up_fight_apnap_and_omission(self):
        game = self.session(70881430)
        actor_trigger = self.add(game.engine, "Growing Dread", seat="B", ref="actor")
        foreign = self.add(game.engine, SHAMAN, seat="B", ref="foreign")
        turn = self.add(game.engine, "Break Open", seat="B", zone="hand", ref="turn-their-body")
        self.add(game.engine, "Mountain", seat="B")
        self.add(game.engine, "Plains", seat="B", ref="generic")
        target = self.add(game.engine, "Hill Giant", seat="C", ref="target")
        watcher, body = self._manifest(game, "Grizzly Bears", reserve={})
        self.cast(game, "B", turn, [body.ref])
        baseline = self.replay(game, load=True)
        # A broken recheck must kill the real fight while leaving the other player's trigger intact.
        self.resolve_top(game)
        self.target(game, "A", [target.ref])
        self.assertEqual(["A", "B"], [item.controller for item in game.state.stack])
        self.assertEqual([watcher.object_id, actor_trigger.object_id], [item.source_object_id for item in game.state.stack])
        self.assertFalse(any(item.source_object_id == foreign.object_id for item in game.state.stack))
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[body.object_id].counters.get("+1/+1"))
        with patch.object(fight, "still_a_creature", return_value=False) as missing:
            self.assertIsNone(self.resolve(game))
            self.assertTrue(missing.called)
        self.assertEqual(0, game.state.cards[target.object_id].marked_damage)
        game = baseline
        self.resolve_top(game)
        self.target(game, "A", [target.ref])
        self.resolve_top(game)
        game = self._choose(game, accept=True)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
        self.replay(game, load=True)
