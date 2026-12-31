"""Exact scheduled keyword sharing, resolution snapshots and saved replay."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.rules.combat_keyword_share import (
    CAPABILITY, CHOICE_CAPABILITY, CONDITION, VERSION, combat_keyword_share_effect,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap, thaw_value
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
from scripts.build_test_database import build_fixture_database
from tests.engine_card_fixture_support import bind_witness_methods


CARD = "Odric, Lunarch Marshal"
SKIRMISHER = "Angelic Skirmisher"
PROFILE = "commander_review"


@bind_witness_methods(OptionalResultFollowupFixture, "finish_turn")
class CombatKeywordShareTests(InheritedNativeFixture, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        supports = {
            "distinct-turn-trigger-mode-cards.json": {"Strionic Resonator"},
            "activation-public-state-cards.json": {"Isamaru, Hound of Konda", "Grizzly Bears"},
            "ability-label-composition-cards.json": {"Plains", "Island", "Unsummon"},
            "activated-self-transform-cards.json": {"Swamp", "Mountain", "Word of Seizing"},
            "additional-combat-and-main-cards.json": {"Relentless Assault"},
            "attacking-player-quantity-cards.json": {"Giant Spider", "Wind Drake"},
            "activation-paid-creature-subtype-cards.json": {"Cloudshift"},
            "activation-view-equivalence-cards.json": {"Stifle"},
            "qualified-hexproof-cards.json": {"Knight of Grace", "Knight of Malice", "Murder"},
            "opponent-keyword-prohibition-cards.json": {"Leap"},
            "graveyard-mixed-target-cards.json": {"Spectral Sailor"},
        }
        fixture_paths = [fixtures / "combat-keyword-share-cards.json"]
        for filename, names in supports.items():
            data = json.loads((fixtures / filename).read_bytes())
            data["cards"] = [card for card in data["cards"] if card["name"] in names]
            assert {card["name"] for card in data["cards"]} == names
            # Keep the reviewed source pin for the copy activation.
            data["rulings"] = (
                [row for row in data["rulings"] if row["oracle_id"] == data["cards"][0]["oracle_id"]]
                if names == {"Strionic Resonator"} else []
            )
            prepared = root / filename
            prepared.write_text(json.dumps(data), encoding="utf-8")
            fixture_paths.append(prepared)
        db_path = root / "combat-keyword-share.sqlite3"
        build_fixture_database(fixture_paths, db_path)
        native_fixture.finish_native_database(cls, db_path, deck_name='Combat keyword share')

    def test_closed_schedule_and_result_reject_mutations_and_withdrawn_authority(self):
        record = self.db.lookup(CARD, fuzzy=False)
        compiler_options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **compiler_options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(CONDITION, FrozenMap(node.event_condition))
        self.assertEqual((combat_keyword_share_effect(),), tuple(node.effects))
        for old, new in (("each combat", "combat on your turn"), ("first strike", "menace"),
                         ("and vigilance.", "and ward."), ("until end of turn", "until your next turn")):
            with self.subTest(fragment=old):
                mutant = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
                self.assertNotEqual("exact", compile_oracle_card(mutant, **compiler_options).status)
        game = self.session(8440400)
        source = self.add(game.engine, CARD)
        self.assert_closed(game, source)
        program, = (item for item in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if any(VERSION in effect for effect in item.effects))
        self.assertIn("target.protection.hexproof_qualified", program.capability_dependencies)
        for change in (
            {"event_condition": {"all": [{"field": "step", "op": "eq", "value": "end_step"}]}},
            {"effects": (FrozenMap({**combat_keyword_share_effect(), VERSION: True}),)},
        ):
            with self.subTest(field=tuple(change)):
                result = bind_semantic_program_runtime(replace(program, **change), capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)
        deps = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        without = replace(program, capability_dependencies=deps, capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(without, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])

    def keywords(self, game, card):
        return set(game.engine._combat_keywords(game.state.cards[card.object_id]))

    def _combat_scene(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, SKIRMISHER)
        bear = self.add(game.engine, "Grizzly Bears")
        source.acquired_control_turn_count = bear.acquired_control_turn_count = -1
        return game, source, bear

    def _queue(self, game, source, *, active="A"):
        scenario.prepare_checkpoint(self, game, source, actor=active, active=active)
        self.assertFalse(game.state.stack)
        self.until(game, lambda s: s.state.step == "beginning_combat")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("priority", game.state.pending_decision.kind)
        item = game.state.stack[-1]
        self.assertEqual(("A", []), (item.controller, item.targets))
        self.assertEqual(active, game.state.active_player)
        return item

    def _pending_keyword(self, game):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("beginning_combat", game.state.step)
        self.assertEqual(["pilot:A"], game.pending_principals())
        action, = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"]
        self.assertEqual("choose", action["id"])
        self.assertEqual(["First Strike", "Vigilance", "Lifelink"], list(action["choice_schema"]["legal_values"]))

    def _choose_keyword(self, game, word):
        self._pending_keyword(game)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": word})
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual("beginning_combat", game.state.step)

    def _deny(self, game, principal, command):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, principal, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _theft(self, game):
        for index in range(5):
            self.add(game.engine, "Mountain", seat="B", ref=f"theft-mountain-{index}")
        return self.add(game.engine, "Word of Seizing", seat="B", zone="hand")

    def test_timing_controller_and_stack(self):
        # CR 603.3a, 608.2d and ruling 13268. The source can change hands
        # with the trigger on the stack. Its original controller still chooses.
        game, source, bear = self._combat_scene(8440410)
        theft = self._theft(game)
        self._queue(game, source, active="B")
        self.assertEqual(set(), self.keywords(game, bear))
        self._deny(game, "pilot:B", {"action_id": "choose", "choice": "Vigilance"})
        self.cast(game, "B", theft, [source.ref])
        self.assertEqual(2, len(game.state.stack))
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual("A", game.state.stack[-1].controller)
        self._choose_keyword(game, "First Strike")
        self.assertEqual({"first strike"}, self.keywords(game, bear))
        self.assertNotIn("first strike", self.keywords(game, source))
        self.replay(game, load=True)

        for index, reply in enumerate(("Unsummon", "Stifle")):
            with self.subTest(response=reply):
                game, source, bear = self._combat_scene(8440411 + index)
                response = self.add(game.engine, reply, seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                trigger = self._queue(game, source)
                self.cast(game, "B", response, [source.ref if reply == "Unsummon" else trigger.ref])
                self.resolve_top(game)
                if reply == "Stifle":
                    self.assertFalse(game.state.stack)
                    self.assertEqual(set(), self.keywords(game, bear))
                else:
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self._choose_keyword(game, "Lifelink")
                    self.assertEqual({"lifelink"}, self.keywords(game, bear))
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                self.replay(game, load=True)

    def test_own_opposing_and_extra_combat(self):
        for index, active in enumerate("ABCD"):
            with self.subTest(active=active):
                game, source, bear = self._combat_scene(8440420 + index)
                if active == "A":
                    extra = self.add(game.engine, "Relentless Assault", zone="hand")
                    for n in range(4):
                        self.add(game.engine, "Mountain", ref=f"assault-mountain-{n}")
                else:
                    # Without a legal attacker the engine declares an empty attack automatically.
                    attacker = self.add(game.engine, "Grizzly Bears", seat=active, ref="active-attacker")
                    attacker.acquired_control_turn_count = -1
                self._queue(game, source, active=active)
                sequence = game.state.combat.damage_sequence_id
                self._choose_keyword(game, "Vigilance")
                self.assertEqual({"vigilance"}, self.keywords(game, bear))
                if active != "A":
                    self.assertEqual(set(), self.keywords(game, attacker))
                self.assertFalse(game.state.stack)
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                self.assertEqual([active], game.state.pending_decision.actors)
                self.assertEqual(sequence, game.state.combat.damage_sequence_id)
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertFalse(game.state.stack)
                if active == "A":
                    turn = game.state.turn_sequence
                    self.cast(game, "A", extra)
                    self.assertIsNone(self.resolve(game))
                    self.until(game, lambda s: s.state.step == "beginning_combat")
                    self.assertEqual(turn, game.state.turn_sequence)
                    self.assertNotEqual(sequence, game.state.combat.damage_sequence_id)
                    self.assertEqual(1, self.trigger_count(game, source))
                    self._choose_keyword(game, "Lifelink")
                    self.assertEqual({"vigilance", "lifelink"}, self.keywords(game, bear))
                    self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                    self.assertEqual(["A"], game.state.pending_decision.actors)
                    self.assertEqual(turn, game.state.turn_sequence)
                    self.assertFalse(game.state.stack)
                self.replay(game, load=True)

        game, source, bear = self._combat_scene(8440424)
        self.prepare(game)
        game.engine.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.COMBAT))
        self.checkpoint(game)
        self.until(game, lambda s: s.state.phase in {"combat", "postcombat_main"})
        self.assertEqual("postcombat_main", game.state.phase)
        self.assertFalse(game.state.stack)
        self.assertEqual(set(), self.keywords(game, bear))
        self.replay(game, load=True)

    def test_multiple_sources_and_absence(self):
        from quorune.phasing_model import PhasingRecord

        game, source, bear = self._combat_scene(8440430)
        second = self.add(game.engine, SKIRMISHER, ref="second-angel")
        scenario.prepare_checkpoint(self, game, source, second)
        self.until(game, lambda s: len(s.state.stack) == 2)
        for card in (source, second):
            self.assertEqual(1, self.trigger_count(game, card))
        self._choose_keyword(game, "Vigilance")
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual({"vigilance"}, self.keywords(game, bear))
        self._choose_keyword(game, "First Strike")
        self.assertFalse(game.state.stack)
        self.assertEqual({"vigilance", "first strike"}, self.keywords(game, bear))
        self.replay(game, load=True)

        game = self.session(8440431)
        phased = self.add(game.engine, SKIRMISHER)
        phased.phased_out = True
        phased.phasing_record = PhasingRecord("A")
        self.add(game.engine, SKIRMISHER, zone="hand", ref="unplayed")
        self.add(game.engine, SKIRMISHER, zone="graveyard", ref="departed")
        attacker = self.add(game.engine, "Grizzly Bears", seat="B")
        attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        self.until(game, lambda s: s.state.step == "beginning_combat")
        self.assertFalse(game.state.stack)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        self.assertEqual(["B"], game.state.pending_decision.actors)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_resolution_cohort_and_incarnations(self):
        # Ruling 13267 and CR 611.2c fix the affected objects on resolution.
        game, source, bear = self._combat_scene(8440440)
        theft = self._theft(game)
        early = self.add(game.engine, "Spectral Sailor", zone="hand", ref="before-resolution")
        late = self.add(game.engine, "Spectral Sailor", zone="hand", ref="after-resolution")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-bear")
        land = self.add(game.engine, "Plains")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        for i in range(2):
            self.add(game.engine, "Island", ref=f"sailor-island-{i}")
        self._queue(game, source)
        self.cast(game, "A", early)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[early.object_id].zone)
        self._choose_keyword(game, "Lifelink")
        self.assertEqual({"flying", "lifelink"}, self.keywords(game, source))
        self.assertEqual({"flash", "flying", "lifelink"}, self.keywords(game, early))
        self.assertEqual({"lifelink"}, self.keywords(game, bear))
        for card in (land, foreign):
            self.assertNotIn("lifelink", self.keywords(game, card))
        self.cast(game, "A", late)
        self.resolve_top(game)
        self.assertEqual({"flash", "flying"}, self.keywords(game, late))
        self.cast(game, "B", theft, [bear.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[bear.object_id].controller)
        self.assertIn("lifelink", self.keywords(game, bear))
        original = game.state.cards[early.object_id].logical_object_id
        self.cast(game, "A", blink, [game.state.cards[early.object_id].ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[early.object_id].logical_object_id)
        self.assertEqual({"flash", "flying"}, self.keywords(game, early))
        self.assertIn("lifelink", self.keywords(game, source))
        self.replay(game, load=True)

    def test_flying_and_blockers(self):
        game, source, _ = self._combat_scene(8440450)
        ground = self.add(game.engine, "Grizzly Bears", seat="B", ref="ground")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        flying = self.add(game.engine, "Wind Drake", seat="B")
        self._queue(game, source)
        self.assertEqual({"flying"}, self.keywords(game, source))
        self._choose_keyword(game, "Lifelink")
        self.attack(game, [(source, "B")])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(source.ref, legal.get(ground.ref, ()))
        for blocker in (reach, flying):
            self.assertIn(source.ref, legal[blocker.ref])
        self._deny(game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {reach.ref: source.ref}})
        self.assertEqual([reach.object_id], game.state.combat.blockers[source.object_id])
        self.finish_turn(game)
        self.assertEqual({"flying"}, self.keywords(game, source))
        self.replay(game, load=True)

    def test_first_strike_damage(self):
        game, source, bear = self._combat_scene(8440451)
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="ordinary-blocker")
        self._queue(game, source)
        self._choose_keyword(game, "First Strike")
        self.attack(game, [(bear, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {blocker.ref: bear.ref}})
        self.until(game, lambda s: s.state.cards[blocker.object_id].zone == "graveyard")
        self.assertTrue(game.state.combat.first_strike_step)
        self.assertEqual(0, game.state.cards[bear.object_id].marked_damage)
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_vigilance_attack(self):
        game, source, bear = self._combat_scene(8440452)
        self._queue(game, source)
        self._choose_keyword(game, "Vigilance")
        self.assertEqual({"vigilance"}, self.keywords(game, bear))
        self.attack(game, [(bear, "B"), (source, "C")])
        for card in (bear, source):
            self.assertIn(card.object_id, game.state.combat.attackers)
            self.assertFalse(game.state.cards[card.object_id].tapped)
        self.replay(game, load=True)

    def test_lifelink_damage(self):
        game, source, bear = self._combat_scene(8440453)
        self._queue(game, source)
        self._choose_keyword(game, "Lifelink")
        self.assertEqual({"lifelink"}, self.keywords(game, bear))
        before = {seat: game.state.players[seat].life for seat in "AB"}
        self.attack(game, [(bear, "B")])
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual(before["A"] + 2, game.state.players["A"].life)
        self.assertEqual(before["B"] - 2, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_copied_trigger_chooses_independently_and_both_grants_expire(self):
        game, source, bear = self._combat_scene(8440455)
        resonator = self.add(game.engine, "Strionic Resonator")
        self.assert_closed(game, resonator)
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
        for index in range(2):
            self.add(game.engine, "Plains", ref=f"resonator-mana-{index}")

        def assert_visible(grants):
            self.assertEqual(grants, self.keywords(game, bear))
            self.assertEqual(grants | {"flying"}, self.keywords(game, source))
            self.assertEqual(set(), self.keywords(game, foreign))
            for principal in ("pilot:B", "spectator"):
                battlefield = game.packet(principal, full=True)["state"]["players"]["A"]["bf"]
                visible = next(row for row in battlefield if row["id"] == bear.ref)
                self.assertEqual(grants, {word.casefold() for word in visible.get("k", ())})

        original = self._queue(game, source)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in actions if row["id"].startswith(f"activate:{resonator.ref}:")]
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "targets": [original.ref], "pay": "auto",
        })
        self.assertTrue(game.state.cards[resonator.object_id].tapped)
        self.resolve_top(game)
        pending, clone = game.state.stack
        self.assertEqual(original.ref, pending.ref)
        # The copy preserves the original kind and carries explicit stack provenance.
        self.assertEqual(("triggered_ability", "triggered_ability"), (pending.kind, clone.kind))
        self.assertNotIn("copied_from_stack", pending.context)
        self.assertEqual((source.object_id, "A"), (clone.source_object_id, clone.controller))
        self.assertEqual(original.ref, clone.context["copied_from_stack"])
        self.assertNotEqual(original.ref, clone.ref)
        self.assertFalse(clone.targets or clone.modes)
        assert_visible(set())

        self._choose_keyword(game, "Vigilance")
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        assert_visible({"vigilance"})
        game = self.replay(game, load=True)
        self._pending_keyword(game)
        self._deny(game, "pilot:B", {"action_id": "choose", "choice": "First Strike"})
        assert_visible({"vigilance"})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "Lifelink"})
        self.assertFalse(game.state.stack)
        assert_visible({"vigilance", "lifelink"})

        self.finish_turn(game)
        assert_visible(set())
        self.replay(game, load=True)

    def test_stacked_grants_and_cleanup(self):
        game, source, bear = self._combat_scene(8440454)
        second = self.add(game.engine, SKIRMISHER, ref="other-angel")
        knight = self.add(game.engine, "Knight of Grace")
        bear.counters["trample"] = 1
        scenario.prepare_checkpoint(self, game, source, second)
        self.until(game, lambda s: len(s.state.stack) == 2)
        self._choose_keyword(game, "First Strike")
        self._choose_keyword(game, "Lifelink")
        self.assertEqual({"first strike", "lifelink", "trample"}, self.keywords(game, bear))
        self.assertEqual({"first strike", "lifelink", "flying"}, self.keywords(game, source))
        self.assertIn("lifelink", self.keywords(game, knight))
        self.finish_turn(game)
        self.assertEqual({"trample"}, self.keywords(game, bear))
        self.assertEqual({"flying"}, self.keywords(game, source))
        self.assertIn("first strike", self.keywords(game, knight))
        self.assertNotIn("lifelink", self.keywords(game, knight))
        self.replay(game, load=True)

    def test_authority_rollback_and_replay(self):
        game, source, bear = self._combat_scene(8440460)
        private = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="concealed-response")
        self._queue(game, source)
        game = self.replay(game, load=True)
        self._pending_keyword(game)
        command = {"action_id": "choose", "choice": "Vigilance"}
        # Corrupt a separate, loaded continuation so the ordinary replay remains exact.
        tampered = self.replay(game, load=True)
        saved = deepcopy(tampered.state.pending_decision.continuation)
        branches = saved["effect"]["then_by_choice"]
        branches["Vigilance"] = branches["Lifelink"]
        tampered.state.pending_decision.continuation = saved
        self._deny(tampered, "pilot:A", command)
        self.assertEqual(set(), self.keywords(tampered, bear))
        game = self.replay(game, load=True)
        self._deny(game, "pilot:B", command)
        self._deny(game, "spectator", command)
        for malformed in ({"choice": "Flying"}, {"choice": ["Vigilance", "Vigilance"]},
                          {"choice": ""}, {"choice": "Vigilance", "option": "Lifelink"}):
            with self.subTest(malformed=malformed):
                self._deny(game, "pilot:A", {"action_id": "choose", **malformed})
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            if principal != "pilot:C":
                self.assertNotIn(private.ref, json.dumps(packet))
            if principal != "pilot:A":
                decision = packet.get("decision") or {}
                for data in (decision, decision.get("ctx") or {}):
                    self.assertNotIn("choose", [row["id"] for row in data.get("legal_actions", ())])
                self.assertNotIn("then_by_choice", json.dumps(packet))
        self.assertEqual(set(), self.keywords(game, bear))
        token = game.engine.permissions.capability_for("pilot:A").token
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual({"vigilance"}, self.keywords(game, bear))
        self._deny(game, "pilot:A", command)
        before = authoritative_state_hash(game.state)
        stale = game.engine.try_submit(
            principal="pilot:A", token=token, action="choose", payload={"choice": "Lifelink"},
        )
        self.assertFalse(stale.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.assertEqual({"vigilance"}, self.keywords(game, bear))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))

    def test_source_and_dependency_controls(self):
        record = self.db.lookup(SKIRMISHER, fuzzy=False)
        self.assertEqual("29e07d57-0f05-441c-844f-cf1d71102b2d", record.oracle_id)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        flying, trigger = ir.faces[0].nodes
        self.assertEqual("Flying", flying.text)
        self.assertEqual((7, len(record.oracle_text), 2), (trigger.span.start, trigger.span.end, trigger.span.line))
        self.assertEqual(record.oracle_text[7:], trigger.text)
        self.assertEqual(CONDITION, FrozenMap(trigger.event_condition))
        self.assertIsNone(trigger.target_schema)
        for old, new in (("each combat", "combat on your turn"), ("first strike", "double strike"),
                         ("vigilance", "lifelink"), ("Creatures you control", "Other creatures you control"),
                         ("until end of turn", "until your next turn")):
            with self.subTest(replacement=new):
                mutant = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
                self.assertNotEqual("exact", compile_oracle_card(mutant, **options).status)
        game, source, _ = self._combat_scene(8440461)
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "step.begin")
        self.assertNotIn(CAPABILITY, program.capability_dependencies)
        for owner in (CHOICE_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
                      "combat.damage.participation.strike_steps", "combat.attack.vigilance", "damage.result.lifelink"):
            with self.subTest(withdrawn=owner):
                self.assert_shared_capability_required(record.oracle_id, owner)
                self.assertIn(owner, program.capability_dependencies)
                deps = tuple(key for key in program.capability_dependencies if key != owner)
                stripped = replace(program, capability_dependencies=deps,
                                   capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                binding = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=PROFILE)
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, binding["blockers"])
        choice, = deepcopy(thaw_value(program.effects))
        missing = deepcopy(choice)
        missing["options"].pop()
        swapped = deepcopy(choice)
        swapped["then_by_choice"]["Vigilance"] = swapped["then_by_choice"]["Lifelink"]
        wrong_duration = deepcopy(choice)
        wrong_duration["then_by_choice"]["First Strike"][0]["op"] = "modify_all_matching_permanents"
        for label, change in (
            (None, {"event_condition": {"all": [{"field": "step", "op": "eq", "value": "upkeep"}]}}),
            (None, {"provenance": {**program.provenance, "source_span": {"start": 7, "end": 7, "line": 2}}}),
            ("missing_option", {"effects": (FrozenMap(missing),)}),
            ("vigilance_grants_lifelink", {"effects": (FrozenMap(swapped),)}),
            ("wrong_duration", {"effects": (FrozenMap(wrong_duration),)}),
        ):
            with self.subTest(mutation=change if label is None else label):
                binding = bind_semantic_program_runtime(replace(program, **change), capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(binding["strict"], binding)

    def start_queued_combat(self, game, source):
        self.until(game, lambda item: item.state.step == "beginning_combat" and self.trigger_count(item, source) == 1)
        self.assertEqual("B", game.state.active_player)
        self.assertEqual("A", game.state.stack[-1].controller)

    def test_opponent_combat_snapshots_live_grants_and_exact_variants_then_expires(self):
        game = self.session(8440401)
        source = self.add(game.engine, CARD)
        knight = self.add(game.engine, "Knight of Grace")
        recipient = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Knight of Malice", seat="B")
        leap = self.add(game.engine, "Leap", zone="hand")
        late = self.add(game.engine, "Spectral Sailor", zone="hand")
        removal = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        for idx in range(2):
            self.add(game.engine, "Island", ref=f"odric-island-{idx}")
        self.add(game.engine, "Island", seat="C")
        for idx in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"odric-swamp-{idx}")
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        self.start_queued_combat(game, source)
        self.assertEqual(set(), self.keywords(game, recipient))
        foreign_keywords = self.keywords(game, foreign)
        self.assertIn("hexproof from white", foreign_keywords)
        self.cast(game, "A", leap, [recipient.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual({"flying"}, self.keywords(game, recipient))
        self.resolve_top(game)
        shared = {"first strike", "flying", "hexproof from black"}
        self.assertEqual(shared, self.keywords(game, source))
        self.assertEqual(shared, self.keywords(game, recipient))
        self.assertEqual(foreign_keywords, self.keywords(game, foreign))
        for principal in ("pilot:C", "spectator"):
            view = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(late.ref, view)
            self.assertNotIn(murder.ref, view)
        self.priority(game, "B")
        hash_before = authoritative_state_hash(game.state)
        result = game.act("pilot:B", {"action_id": "cast:" + murder.ref, "targets": [recipient.ref], "pay": "auto"})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(hash_before, authoritative_state_hash(game.state))
        self.cast(game, "A", late)
        self.resolve_top(game)
        self.assertEqual({"flash", "flying"}, self.keywords(game, late))
        self.cast(game, "C", removal, [knight.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[knight.object_id].zone)
        self.assertEqual(shared, self.keywords(game, recipient))
        current_turn = game.state.turn_sequence
        self.finish_turn(game)
        self.assertGreater(game.state.turn_sequence, current_turn)
        self.assertEqual(set(), self.keywords(game, recipient))
        self.assertEqual({"flash", "flying"}, self.keywords(game, late))
        self.replay(game, load=True)

    def test_empty_controlled_keywords_still_trigger_and_only_current_donors_count(self):
        game = self.session(8440402)
        source = self.add(game.engine, CARD)
        recipient = self.add(game.engine, "Grizzly Bears")
        flying = self.add(game.engine, "Spectral Sailor", seat="B")
        donor = self.add(game.engine, "Knight of Grace")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        self.start_queued_combat(game, source)
        self.cast(game, "B", removal, [donor.ref])
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[donor.object_id].zone)
        self.assertEqual(set(), self.keywords(game, recipient))
        self.assertEqual({"flash", "flying"}, self.keywords(game, flying))
        self.replay(game, load=True)

    def test_dual_hexproof_donors_share_exact_counter_abilities_once_and_replay(self):
        game = self.session(8440403)
        source = self.add(game.engine, CARD)
        donor = self.add(game.engine, "Knight of Grace")
        donor.counters.update({"hexproof from white": 2, "hexproof from black": 1, "shadow": 1})
        recipient = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Spectral Sailor", seat="C")
        other.counters["hexproof from red"] = 1
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        for idx in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"dual-swamp-{idx}")
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        self.start_queued_combat(game, source)
        shared = {"first strike", "hexproof from black", "hexproof from white"}
        self.assertEqual(shared | {"shadow"}, self.keywords(game, donor))
        self.assertEqual(set(), self.keywords(game, recipient))
        self.resolve_top(game)
        self.assertEqual(shared, self.keywords(game, recipient))
        self.assertEqual(shared, self.keywords(game, source))
        self.assertFalse(game.state.cards[recipient.object_id].counters)
        self.assertEqual({"flash", "flying", "hexproof from red"}, self.keywords(game, other))
        self.priority(game, "B")
        before = authoritative_state_hash(game.state)
        rejected = scenario.rejected_action(self, game.act, "pilot:B", {
            "action_id": "cast:" + murder.ref, "targets": [recipient.ref], "pay": "auto",
        })
        self.assertEqual(before, authoritative_state_hash(game.state))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        game = self.replay(game, load=True)
        self.assertEqual(shared, self.keywords(game, recipient))
        self.finish_turn(game)
        self.assertEqual(set(), self.keywords(game, recipient))
        self.assertEqual(shared | {"shadow"}, self.keywords(game, donor))
        self.replay(game, load=True)
