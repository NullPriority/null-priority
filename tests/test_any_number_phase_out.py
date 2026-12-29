"""Native controller, target-selection and replay proof for any-number phase out."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from common import ROOT
import test_announced_phase_out as controls
from quorune.oracle_ir import compile_oracle_card
from quorune.phasing_model import PHASE_OUT_ANY_NUMBER_SET_CAPABILITY
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests
from native_database_fixture import native_database_teardown, finish_bound_native_database
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class AnyNumberPhaseOutRuntimeTests(unittest.TestCase):
    witness = controls.AnnouncedPhaseOutRuntimeTests
    register_fixture_cards_on_add = True
    session = witness.session
    add = witness.add
    prepare = witness.prepare
    checkpoint = witness.checkpoint
    resolve = witness.resolve
    replay = witness.replay
    binding = witness.binding
    actions = witness.actions
    action = witness.action
    screen = "Hush Lattice"
    guardian = "Threadfold Sentinel"
    creature = "Filament Watch"
    land = "Generic Bound Plains"
    artifact = "Bonesplitter"
    spacecraft = "U.S.S. Defiant, Mirror Migrant"
    cast = witness.cast
    until = InheritedNativeFixture.until
    resolve_top = InheritedNativeFixture.resolve_top
    reject = assert_rejected_action_preserves_state_hash
    _stage_end_step = witness._stage_end_step
    _pass_end_step = witness._pass_end_step

    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        path = Path(cls.temp.name) / "chosen-phase.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json",
            "ability-kind-cost-modifier-cards.json",
            "any-number-phase-out-cards.json",
            "ability-source-counter-cards.json",
            "activation-view-equivalence-cards.json",
        )], path)
        finish_bound_native_database(cls, path, deck_name="Any-number phasing")

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def _registered_spacecraft(self, seed, *, zone="hand", seat="A"):
        from common import resolve_pinned_card_db
        from native_database_fixture import finish_native_database

        # The generic phase-out fixtures use synthetic cards. These scenarios
        # must use the original printing and rulings in each selected catalog.
        if "db" not in vars(self):
            finish_native_database(self, resolve_pinned_card_db(), deck_name="Entry phasing")
            self.addCleanup(self.db.close)
        game = self.session(seed)
        ship = self.add(game.engine, self.spacecraft, zone=zone, seat=seat, ref="spacecraft")
        self.assertEqual("c7c529c4-08eb-480b-a699-0d783215419b", ship.oracle_id)
        return game, ship

    def _entry_choice(self, game, source):
        self.cast(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(1, ctx["target_schema"]["up_to"])
        return set(ctx["target_schema"]["legal_refs"])

    def _announce_entry(self, game, targets):
        command = {"action_id": "choose", "targets": targets}
        self.reject(game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("priority", game.state.pending_decision.kind)
        item = game.state.stack[-1]
        self.assertEqual(targets, list(item.targets))
        source = game.state.cards[item.source_object_id]
        self.assertEqual(source.logical_object_id, item.context["source_logical_object_id"])
        return item.ref

    def test_flash_spacecraft_cast_has_normal_priority(self):
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        game, ship = self._registered_spacecraft(603261)
        registry = SemanticRegistry()
        deck = DeckDefinition("Flash and Station", [DeckEntry(self.spacecraft)], [])
        row, = semantic_preflight(self.db, deck, registry=registry, collect_source_diagnostics=True,
                                  capability_profile="commander_review")["cards"]
        self.assertEqual(("fully_playable", [], True), (row["status"], row["unresolved"], row["source_hash_match"]))
        program = registry.card_program_for_oracle(ship.oracle_id)
        self.assertEqual(program.fingerprint, row["card_program_fingerprint"])
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertCountEqual([
            "static:front:n1:flash", "trigger:front:n2", "ability:ab3",
            "static:front:n4", "static:front:n4:station-symbol-scope",
        ], [a["ability_id"] for a in binding["ability_bindings"]])
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        for i in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"counter-land-{i}")
        scenario.prepare_checkpoint(self, game, active="B", actor="A", mana={"C": 2})
        self.assertIsNone(game.engine._effective_card_data(ship)["power"])
        cast = {"action_id": self.action(game, ship)["id"], "pay": "auto"}
        self.reject(game, "pilot:B", cast)
        scenario.accepted_action(self, game.act, "pilot:A", cast)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        spell, = game.state.stack
        self.assertEqual("spell", spell.kind)
        self.cast(game, "B", counter, [spell.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[ship.object_id].zone)
        self.assertFalse(any(event.code == "permanent.phase_out" for event in game.state.events))
        self.replay(game, load=True)

    def test_entry_phase_has_optional_controlled_target_and_fizzles(self):
        exercised = set()
        for take in (False, True):
            with self.subTest(take=take):
                game, ship = self._registered_spacecraft(603262 + take)
                ally = self.add(game.engine, "Grizzly Bears")
                artifact = self.add(game.engine, "Sol Ring")
                enemy = self.add(game.engine, "Ornithopter", seat="C")
                bounce = self.add(game.engine, "Unsummon", zone="hand")
                scenario.prepare_checkpoint(self, game, active="B", actor="A", mana={"C": 2, "U": 1})
                self.assertEqual({ally.ref}, self._entry_choice(game, ship))
                for targets in ([enemy.ref], [artifact.ref], [ship.ref], [ally.ref, ally.ref], ["absent"]):
                    self.reject(game, "pilot:A", {"action_id": "choose", "targets": targets})
                game = self.replay(game, load=True)
                trigger = self._announce_entry(game, [ally.ref] if take else [])
                if take:
                    self.cast(game, "A", bounce, [ally.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(not take, game.state.cards[ship.object_id].phased_out)
                self.assertFalse(game.state.cards[ally.object_id].phased_out)
                self.assertEqual("hand" if take else "battlefield", game.state.cards[ally.object_id].zone)
                self.assertEqual(take, any(event.code == "stack.counter" and event.details.get("stack") == trigger
                                           for event in game.state.events))
                self.assertEqual(int(not take), sum(e.code == "permanent.phase_out" for e in game.state.events))
                self.replay(game, load=True)
                exercised.add(take)
        self.assertEqual({False, True}, exercised)

    def test_entry_phase_groups_preserve_original_incarnations_and_attachments(self):
        from quorune.attachments import attach_objects

        game, ship = self._registered_spacecraft(603264)
        attacker = self.add(game.engine, "Grizzly Bears")
        attacker.acquired_control_turn_count = -1
        equipment = self.add(game.engine, "Bonesplitter", seat="C")
        attach_objects(game.state.cards, equipment, attacker, source_timestamp=equipment.zone_timestamp,
                       players=game.state.players)
        for i in range(2):
            self.add(game.engine, "Plains", ref=f"flash-land-{i}")
        scenario.prepare_checkpoint(self, game)
        self.until(game, lambda g: g.state.pending_decision is not None
                   and g.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": "attack", "attackers": {attacker.ref: "B"}})
        self.assertIn(attacker.object_id, game.state.combat.attackers)
        self.assertIn(attacker.ref, self._entry_choice(game, ship))
        self._announce_entry(game, [attacker.ref])
        self.assertIsNone(self.resolve(game))
        self.assertNotIn(attacker.object_id, game.state.combat.attackers)
        group, = [e.details["out"] for e in game.state.events if e.code == "permanent.phase_out"]
        self.assertCountEqual([ship.ref, attacker.ref, equipment.ref], group)
        self.assertTrue(game.state.cards[equipment.object_id].phasing_record.indirect)
        self.assertEqual(attacker.logical_object_id,
                         game.state.cards[equipment.object_id].phasing_record.attached_object.logical_object_id)
        self.replay(game, load=True)

        # Return and recast the same physical card before the first trigger
        # resolves. Its second trigger loses its only target to a response.
        game, ship = self._registered_spacecraft(603265)
        ally = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Ornithopter")
        bounce = self.add(game.engine, "Boomerang", zone="hand")
        rescue = self.add(game.engine, "Unsummon", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "U": 3})
        self.assertIn(ally.ref, self._entry_choice(game, ship))
        old = game.state.cards[ship.object_id].logical_object_id
        first = self._announce_entry(game, [ally.ref])
        self.cast(game, "A", bounce, [ship.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[ship.object_id].zone)
        self.assertIn(other.ref, self._entry_choice(game, ship))
        self.assertNotEqual(old, game.state.cards[ship.object_id].logical_object_id)
        self._announce_entry(game, [other.ref])
        self.cast(game, "A", rescue, [other.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(first, game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[ship.object_id].phased_out)
        self.assertTrue(game.state.cards[ally.object_id].phased_out)
        self.assertEqual([[ally.ref]], [e.details["out"] for e in game.state.events if e.code == "permanent.phase_out"])
        self.replay(game, load=True)

    def test_entry_phase_returns_on_untap_without_zone_change(self):
        from quorune.attachments import attach_objects

        game, ship = self._registered_spacecraft(603266)
        ally = self.add(game.engine, "Grizzly Bears")
        ally.acquired_control_turn_count = -1
        ally.tapped = True
        ally.counters["+1/+1"] = 1
        blade = self.add(game.engine, "Bonesplitter", seat="B")
        attach_objects(game.state.cards, blade, ally, source_timestamp=blade.zone_timestamp, players=game.state.players)
        for i in range(2):
            self.add(game.engine, "Plains", ref=f"end-step-land-{i}")
        before = ally.logical_object_id, ally.zone_timestamp, ally.acquired_control_turn_count
        self._stage_end_step(game, "D")
        self.assertIn(ally.ref, self._entry_choice(game, ship))
        self._announce_entry(game, [ally.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        for card in (ally, blade, ship):
            current = game.state.cards[card.object_id]
            self.assertTrue(current.phased_out)
            self.assertEqual("battlefield", current.zone)
        identity = game.state.cards[ship.object_id].logical_object_id
        self.assertTrue(game.state.cards[ally.object_id].tapped)
        self._pass_end_step(game, "A")
        for card in (ally, blade, ship):
            self.assertFalse(game.state.cards[card.object_id].phased_out)
        current = game.state.cards[ally.object_id]
        self.assertEqual(before, (current.logical_object_id, current.zone_timestamp, current.acquired_control_turn_count))
        self.assertFalse(current.tapped)
        self.assertEqual(1, current.counters["+1/+1"])
        self.assertEqual(current.object_id, game.state.cards[blade.object_id].attached_to)
        self.assertEqual(identity, game.state.cards[ship.object_id].logical_object_id)
        self.assertFalse(game.state.stack)
        self.assertEqual(1, sum(e.code == "permanent.phase_out" for e in game.state.events))
        self.until(game, lambda g: g.state.pending_decision is not None
                   and g.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": "attack", "attackers": {current.ref: "B"}})
        self.assertIn(current.object_id, game.state.combat.attackers)
        self.replay(game, load=True)

    def _station(self, game, ship, worker):
        from quorune.station import station_cost_choice

        source = game.state.cards[ship.object_id]
        ability, = [a for a in game.engine._activated_abilities(source) if station_cost_choice(a) is not None]
        key = f"activate:{source.ref}:{ability.ability_id}"
        offer, = [action for action in self.actions(game) if action["id"] == key]
        refs = offer["cost_summary"]["choose_cost"][0]["legal_refs"]
        self.assertIn(worker.ref, refs)
        self.assertNotIn(source.ref, refs)
        command = {"action_id": key, "cost_cards": [worker.ref]}
        self.reject(game, "pilot:B", command)
        self.reject(game, "pilot:A", {**command, "cost_cards": [source.ref]})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        worker = game.state.cards[worker.object_id]
        self.assertTrue(worker.tapped)
        self.assertEqual(worker.logical_object_id, game.state.stack[-1].context["station"]["logical_object_id"])
        self.assertNotIn(key, {row["id"] for row in self.actions(game)})
        self.reject(game, "pilot:A", command)

    def test_station_rechecks_power_and_remains_available_above_threshold(self):
        game, ship = self._registered_spacecraft(603267, zone="battlefield")
        bear = self.add(game.engine, "Grizzly Bears")
        dragon = self.add(game.engine, "Shivan Dragon")
        thopter = self.add(game.engine, "Ornithopter")
        thopter.counters["-1/-1"] = 1
        grow = self.add(game.engine, "Giant Growth", zone="hand")
        kill = self.add(game.engine, "Murder", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"G": 1, "B": 3})
        self.assertEqual(-1, game.engine._numeric_stat(thopter.object_id, "power"))
        self._station(game, ship, bear)
        self.cast(game, "A", grow, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.state.cards[ship.object_id].counters["charge"])
        self._station(game, ship, dragon)
        self.cast(game, "A", kill, [dragon.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[dragon.object_id].zone)
        self.assertEqual(5, game.state.stack[-1].context["station"]["last_known_power"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(10, game.state.cards[ship.object_id].counters["charge"])
        self._station(game, ship, thopter)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(10, game.state.cards[ship.object_id].counters["charge"])
        self.replay(game, load=True)

    def test_station_flying_and_stats_follow_live_counters_and_copy(self):
        game, ship = self._registered_spacecraft(603268, zone="battlefield")
        ship.counters["charge"] = 6
        bear = self.add(game.engine, "Grizzly Bears")
        clear = self.add(game.engine, "Vampire Hexmage")
        animate = self.add(game.engine, "Karn's Touch", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"U": 2})
        self.assertIsNone(game.engine._effective_card_data(ship)["power"])
        self.assertNotIn("creature", game.engine._effective_type_parts(ship)[0])
        self._station(game, ship, bear)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[ship.object_id]
        self.assertEqual(8, current.counters["charge"])
        self.assertTrue({"creature", "artifact"} <= set(game.engine._effective_type_parts(current)[0]))
        self.assertIn("flying", game.engine._combat_keywords(current))
        self.assertEqual((5, 5), tuple(game.engine._numeric_stat(ship.object_id, k) for k in ("power", "toughness")))
        remove, = [a for a in self.actions(game) if a["id"].startswith(f"activate:{clear.ref}:")]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": remove["id"], "targets": [current.ref]})
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[ship.object_id]
        self.assertNotIn("charge", current.counters)
        self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
        self.assertNotIn("flying", game.engine._combat_keywords(current))
        self.assertIsNone(game.engine._effective_card_data(current)["power"])
        self.cast(game, "A", animate, [current.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(ship.object_id, k) for k in ("power", "toughness")))
        self.assertNotIn("flying", game.engine._combat_keywords(game.state.cards[ship.object_id]))
        self.replay(game, load=True)

        # A copy gets the printed trigger and station, not the original's
        # charge counters or creature status. The original belongs to B.
        game, original = self._registered_spacecraft(603269, zone="battlefield", seat="B")
        original.counters["charge"] = 8
        steel = self.add(game.engine, "Sculpting Steel", zone="hand")
        worker = self.add(game.engine, "Grizzly Bears")
        rescue = self.add(game.engine, "Unsummon", zone="hand")
        target = self.add(game.engine, "Ornithopter")
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "C": 3})
        self.cast(game, "A", steel)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice, = [row for row in options if original.ref in row["id"] and not row["id"].startswith("decline:")]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": choice["id"]})
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self._announce_entry(game, [target.ref])
        self.cast(game, "A", rescue, [target.ref])
        self.assertIsNone(self.resolve(game))
        copy = game.state.cards[steel.object_id]
        self.assertFalse(copy.phased_out)
        self.assertNotIn("charge", copy.counters)
        self.assertNotIn("creature", game.engine._effective_type_parts(copy)[0])
        self.assertNotIn("flying", game.engine._combat_keywords(copy))
        self.assertIsNone(game.engine._effective_card_data(copy)["power"])
        self._station(game, copy, worker)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[copy.object_id].counters["charge"])
        self.assertEqual(8, game.state.cards[original.object_id].counters["charge"])
        self.replay(game, load=True)

        # How long the artifact was controlled matters, not how long it
        # was a creature. Qualify both ships during this turn's first main.
        checked = set()
        for established in (False, True):
            with self.subTest(established=established):
                game, ship = self._registered_spacecraft(603271 + established, zone="battlefield")
                ship.counters["charge"] = 6
                ship.acquired_control_turn_count = -1 if established else game.state.players["A"].turns_begun
                worker = self.add(game.engine, "Grizzly Bears")
                escort = self.add(game.engine, "Shivan Dragon")
                escort.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game)
                self._station(game, ship, worker)
                self.assertIsNone(self.resolve(game))
                self.until(game, lambda g: g.state.pending_decision is not None
                           and g.state.pending_decision.kind == "combat.attackers")
                attack = {"action_id": "attack", "attackers": {ship.ref: "B"}}
                if established:
                    scenario.accepted_action(self, game.act, "pilot:A", attack)
                    self.assertIn(ship.object_id, game.state.combat.attackers)
                else:
                    self.reject(game, "pilot:A", attack)
                self.replay(game, load=True)
                checked.add(established)
        self.assertEqual({False, True}, checked)

    def test_entry_phase_rejects_an_unbound_source_or_widened_contract(self):
        from dataclasses import replace
        from types import SimpleNamespace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.phasing_model import (
            SOURCE_ENTRY_PHASE_OUT_CAPABILITY, optional_entry_phase_out_effect, optional_entry_phase_out_schema,
        )
        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantic_runtime.context import SemanticNodeError

        game, ship = self._registered_spacecraft(603270, zone="battlefield")
        program, = [p for p in game.engine.semantics.programs_for_oracle(ship.oracle_id)
                    if p.event == "permanent.enter.self"]
        effect, = program.effects
        schema = program.target_schema

        def binding(changed):
            return bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                 profile="commander_review")

        self.assertTrue(binding(program)["strict"])
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry

        record = self.db.lookup(self.spacecraft, fuzzy=False)
        baseline = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        required = (SOURCE_ENTRY_PHASE_OUT_CAPABILITY, "permanent.phasing.fixed_phase_out",
                    "untap.phasing.keyword", "target.revalidate_resolution",
                    "trigger.event.normalized_zone_change", "trigger.placement.apnap")
        self.assertLessEqual(set(required), set(program.capability_dependencies))
        for out in required:
            with self.subTest(withdrawn=out):
                remaining = [key for key in program.capability_dependencies if key != out]
                closure = self.registry.closure(remaining, profile="commander_review").to_dict()
                failed = binding(replace(program, capability_dependencies=remaining, capability_closure=closure))
                self.assertFalse(failed["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + out, failed["blockers"])

                # Blocking the authority itself must also close the original entry line.
                raw = deepcopy(baseline)
                row, = (r for r in raw["capabilities"] if r["id"] == out)
                row.update(status="blocked", blockers=["Entry phasing control"])
                denied = build_verified_capability_registry(
                    raw, declaration_source=declarations, discovered_test_ids=discovered,
                )
                changed = compile_oracle_card(record, capability_registry=denied,
                                              capability_profile="commander_review")
                entry, = (n for n in changed.faces[0].nodes if n.node_id == "front:n2")
                self.assertFalse(entry.exact)
                blockers = {b for r in changed.material_residuals if r.span.line == 2 for b in r.blockers}
                self.assertIn(f"capability:status:{out}:blocked", blockers)
        for change in (
            {"event": "permanent.leave.self"}, {"active_zone": "stack"},
            {"target_schema": {**schema, "controller_relation": "opponent"}},
            {"target_schema": {**schema, "source_exclusion": True}},
            {"target_schema": {**schema, "up_to": True}},
            {"target_schema": {**schema, "up_to": 2}},
            {"effects": [{**effect, "include_source": 1}]},
            {"effects": [{**effect, "maximum_targets": True}]},
            {"effects": [{**effect, "cards": "$target.0"}]},
            {"effects": [optional_entry_phase_out_effect()], "target_schema": optional_entry_phase_out_schema()},
        ):
            with self.subTest(change=change):
                self.assertFalse(binding(replace(program, **change))["strict"])
        handlers = default_semantic_handler_registry()
        context = SimpleNamespace(source=None, actor="A", default_reason="Entry phasing")
        for cards in ([], ["first", "second"], ["first", "first"]):
            with self.subTest(cards=cards), self.assertRaises(SemanticNodeError):
                handlers.lower({**effect, "cards": cards}, context)
        from quorune.compiler import source_self_effect_templates as compiler
        original = compiler._entry_target_effect
        observed = []

        def omit_entry(body, *, card_name):
            result = original(body, card_name=card_name)
            if result and result[0] == "entry-phase-out-source-and-optional-controlled-creature-v1":
                observed.append(body)
                return None
            return result

        with patch.object(compiler, "_entry_target_effect", omit_entry):
            omitted = compile_oracle_card(record, capability_registry=self.registry,
                                          capability_profile="commander_review")
        self.assertTrue(observed)
        self.assertNotEqual("exact", omitted.status)
        self.assertTrue(any(r.span.line == 2 for r in omitted.material_residuals))
        self.assertEqual({"front:n1:flash", "front:n3", "front:n4", "front:station-symbol-scope"},
                         {n.node_id for n in omitted.faces[0].nodes if n.exact and n.lowerable})
        self.assertTrue(binding(program)["strict"])
        self._check_entry_phase_omissions()

    def _check_entry_phase_omissions(self):
        from quorune import phasing
        from quorune.attachments import attach_objects

        phase = phasing.phase_out_permanents
        children = phasing._attachment_children
        for fault in ("none", "source", "attachment", "restored"):
            game, ship = self._registered_spacecraft(603274)
            ally = self.add(game.engine, "Grizzly Bears", ref="ally")
            blade = self.add(game.engine, "Bonesplitter", seat="C", ref="blade")
            attach_objects(game.state.cards, blade, ally, source_timestamp=blade.zone_timestamp,
                           players=game.state.players)
            scenario.prepare_checkpoint(self, game, active="B", actor="A", mana={"C": 2})
            self.assertEqual({ally.ref}, self._entry_choice(game, ship))
            self._announce_entry(game, [ally.ref])
            expected = {ship.ref, ally.ref, blade.ref}
            removed = set()

            def omit_ship(host, identities, **kwargs):
                self.assertCountEqual([ship.object_id, ally.object_id], [i.object_id for i in identities])
                removed.add(ship.ref)
                return phase(host, tuple(i for i in identities if i.object_id != ship.object_id), **kwargs)

            def omit_attachment(host, battlefield):
                groups = children(host, battlefield)
                if blade.object_id in groups.get(ally.object_id, ()):
                    groups[ally.object_id].remove(blade.object_id)
                    removed.add(blade.ref)
                return groups

            if fault == "source":
                with patch.object(phasing, "phase_out_permanents", omit_ship):
                    self.assertIsNone(self.resolve(game))
                self.assertEqual({ship.ref}, removed)
            elif fault == "attachment":
                with patch.object(phasing, "_attachment_children", omit_attachment):
                    self.assertIsNone(self.resolve(game))
                self.assertEqual({blade.ref}, removed)
            else:
                self.assertIsNone(self.resolve(game))
            self.assertIs(phase, phasing.phase_out_permanents)
            self.assertIs(children, phasing._attachment_children)
            group, = [e.details["out"] for e in game.state.events if e.code == "permanent.phase_out"]
            self.assertCountEqual(expected - removed, group)
            self.assertEqual(expected - removed, {c.ref for c in (ship, ally, blade)
                                                  if game.state.cards[c.object_id].phased_out})

    def test_convoke_phases_only_controlled_nonlands_in_one_batch_and_replays(self):
        session = self.session(702_281)
        spell = self.add(session.engine, self.screen, zone="hand")
        first = self.add(session.engine, self.creature, ref="chosen-convoke-first")
        second = self.add(session.engine, self.creature, ref="chosen-convoke-second")
        artifact = self.add(session.engine, self.artifact, ref="chosen-noncreature")
        invalid = [self.add(session.engine, self.land, ref="chosen-land"),
                   self.add(session.engine, self.creature, seat="B", ref="chosen-opponent")]
        invalid[0].tapped = True
        scenario.prepare_checkpoint(self, session, mana={"C": 2})
        bound = self.binding(session, spell)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        before = authoritative_state_hash(session.state)
        action = self.action(session, spell)
        self.assertEqual(action, self.action(session, spell))
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual({first.ref, second.ref, artifact.ref}, set(action["target_schema"]["legal_refs"]))
        payment = {"action_id": action["id"], "convoke_cards": [first.ref, second.ref], "pay": "auto"}
        for card in invalid:
            rejected = scenario.rejected_action(self, session.act, "pilot:A", {**payment, "targets": [card.ref]})
            self.assertEqual(before, authoritative_state_hash(session.state))
        sent = session.act("pilot:A", {**payment, "targets": [first.ref, second.ref, artifact.ref]})
        self.assertTrue(sent.ok, sent.summary)
        self.assertTrue(all(session.state.cards[c.object_id].tapped for c in (first, second)))
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        effects = [e.details["out"] for e in session.state.events if e.code == "permanent.phase_out"]
        self.assertEqual([{first.ref, second.ref, artifact.ref}], [set(refs) for refs in effects])
        self.assertTrue(all(not session.state.cards[c.object_id].phased_out for c in invalid))
        self.replay(session, load=True)

    def test_flash_entry_choice_excludes_its_source_then_phases_and_replays(self):
        session = self.session(702_282)
        spell = self.add(session.engine, self.guardian, zone="hand", ref="chosen-entry-source")
        first = self.add(session.engine, self.creature, ref="chosen-entry-first")
        second = self.add(session.engine, self.creature, ref="chosen-entry-second")
        artifact = self.add(session.engine, self.artifact, ref="chosen-entry-artifact")
        foreign = self.add(session.engine, self.creature, seat="B", ref="chosen-entry-opponent")
        scenario.prepare_checkpoint(self, session, actor="A", active="B", mana={"C": 1, "W": 2})
        bound = self.binding(session, spell)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        accepted = session.act("pilot:A", {"action_id": self.action(session, spell)["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        pending = self.resolve(session)
        self.assertEqual("semantic.target", pending.kind)
        schema = pending.payload_by_actor["A"]["target_schema"]
        self.assertEqual({first.ref, second.ref}, set(schema["legal_refs"]))
        before = authoritative_state_hash(session.state)
        for actor, target in (("A", spell), ("A", foreign), ("A", artifact), ("B", first)):
            denied = session.act("pilot:" + actor, {"action_id": "choose", "targets": [target.ref]})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [first.ref, second.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[spell.object_id].phased_out)
        self.assertTrue(all(session.state.cards[target.object_id].phased_out for target in (first, second)))
        self.replay(session, load=True)

    def test_any_number_phasing_authority_is_scope_bound_and_withdraws_both(self):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(r for r in raw["capabilities"] if r["id"] == PHASE_OUT_ANY_NUMBER_SET_CAPABILITY)
        row.update(status="blocked", blockers=["Any-number phasing authority withdrawn."])
        withdrawn = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        withdrawn.mark_evidence_verified(validate_capability_evidence_index(index, registry=withdrawn))
        for name in (self.screen, self.guardian):
            with self.subTest(name=name):
                card = self.db.lookup(name)
                exact = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", exact.status, exact.material_residuals)
                changed = compile_oracle_card(card, capability_registry=withdrawn, capability_profile="commander_review")
                self.assertNotEqual("exact", changed.status)
                with patch("quorune.compiler.any_number_target_sets.any_number_target_set_template", return_value=None):
                    omitted = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertNotEqual("exact", omitted.status)

    def _talon_activation_offer(self, session, source):
        for _ in range(8):
            if session.pending_principals() == ["pilot:A"]:
                break
            accepted = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(accepted.ok, accepted.summary)
        else:
            self.fail("The hand source controller did not receive priority")
        context = session.packet("pilot:A", full=True)["decision"]["ctx"]
        return next(row for row in context["legal"]["actions"] if row.get("source") == source.ref
                    and row.get("from") == "hand" and row["id"].startswith("activate:"))

    def _talon_activate(self, session, source):
        action = self._talon_activation_offer(session, source)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        return session.state.stack[-1]

    def _talon_resolve_top(self, session):
        reference = session.state.stack[-1].ref
        for _ in range(12):
            if not any(item.ref == reference for item in session.state.stack):
                return
            self.assertEqual("priority", session.state.pending_decision.kind)
            accepted = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(accepted.ok, accepted.summary)
        self.fail("Top stack item did not resolve")

    def test_talon_hand_offer_reveal_and_optional_entry_targets_use_normal_replay(self):
        for take_target in (False, True):
            with self.subTest(take_target=take_target):
                session = self.session(702_290 + take_target)
                source = self.add(session.engine, "Talon Gates of Madara", zone="hand", ref="talon-source")
                basic = self.add(session.engine, self.land, zone="hand", ref="first-played-land")
                creature = self.add(session.engine, self.creature, seat="B", ref="phase-creature")
                other = self.add(session.engine, "Generic Bound Growth", zone="hand", ref="talon-private")
                artifact = self.add(session.engine, self.artifact, seat="B", ref="unphase-artifact")
                before_incarnation = creature.logical_object_id
                bound = self.binding(session, source)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                scenario.prepare_checkpoint(self, session, mana={"C": 4})
                play = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "play-land:" + basic.ref})
                action = self._talon_activation_offer(session, source)
                self.assertEqual(4, action["cost_summary"]["m"]["GENERIC"])
                packet = session.packet("pilot:B", full=True)
                self.assertNotIn(source.ref, json.dumps(packet))
                self.assertNotIn(other.ref, json.dumps(packet))
                before = authoritative_state_hash(session.state)
                wrong = session.act("pilot:B", {"action_id": action["id"], "pay": "auto"})
                self.assertFalse(wrong.ok, wrong.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
                item = self._talon_activate(session, source)
                self.assertEqual([], item.targets)
                self.assertEqual("hand", session.state.cards[source.object_id].zone)
                self.assertIn("B", session.state.cards[source.object_id].revealed_to)
                after = json.dumps(session.packet("pilot:B", full=True))
                self.assertIn(source.ref, after)
                self.assertNotIn(other.ref, after)
                session = self.replay(session, load=True)
                self.assertEqual("semantic.target", self.resolve(session).kind)
                self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
                offered = session.state.pending_decision.payload_by_actor["A"]["target_schema"]
                self.assertEqual(1, offered["up_to"])
                self.assertIn(creature.ref, offered["legal_refs"])
                self.assertNotIn(artifact.ref, offered["legal_refs"])
                before = authoritative_state_hash(session.state)
                invalid = session.act("pilot:A", {"action_id": "choose", "targets": [artifact.ref]})
                self.assertFalse(invalid.ok, invalid.summary)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose",
                    "targets": [creature.ref] if take_target else []})
                self.assertIsNone(self.resolve(session))
                target = session.state.cards[creature.object_id]
                self.assertEqual((take_target, "battlefield", before_incarnation),
                                 (target.phased_out, target.zone, target.logical_object_id))
                self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
                self.replay(session)

    def test_talon_countered_activation_ends_only_its_stack_reveal(self):
        from test_self_public_zone_casting import SelfPublicZoneRuntimeTests

        session = self.session(702_293)
        source = self.add(session.engine, "Talon Gates of Madara", zone="hand", ref="countered-talon")
        stifle = self.add(session.engine, "Stifle", seat="B", zone="hand")
        prior = tuple(source.revealed_to)
        session.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, session, actor="A", active="B", mana={"C": 4})
        item = self._talon_activate(session, source)
        self.assertIn("B", session.state.cards[source.object_id].revealed_to)
        SelfPublicZoneRuntimeTests.cast(self, session, "B", stifle, [item.ref])
        self.assertIsNone(self.resolve(session))
        physical = session.state.cards[source.object_id]
        self.assertEqual(("hand", prior, source.logical_object_id),
                         (physical.zone, tuple(physical.revealed_to), physical.logical_object_id))
        self.replay(session)

    def test_talon_activation_cannot_move_the_returned_hand_incarnation(self):
        from test_self_public_zone_casting import SelfPublicZoneRuntimeTests

        session = self.session(702_294)
        source = self.add(session.engine, "Talon Gates of Madara", zone="hand", ref="stale-talon")
        bounce = self.add(session.engine, "Boomerang", seat="B", zone="hand")
        self.add(session.engine, self.creature, seat="B", ref="optional-creature")
        original_hand_incarnation = source.logical_object_id
        session.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, session, mana={"C": 8})
        older = self._talon_activate(session, source)
        newer = self._talon_activate(session, source)
        self.assertNotEqual(older.ref, newer.ref)
        self._talon_resolve_top(session)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        empty = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": []})
        while session.state.stack[-1].ref != older.ref:
            self._talon_resolve_top(session)
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        SelfPublicZoneRuntimeTests.cast(self, session, "B", bounce, [source.ref])
        self._talon_resolve_top(session)
        returned = session.state.cards[source.object_id]
        self.assertEqual("hand", returned.zone)
        new_incarnation = returned.logical_object_id
        self.assertNotEqual(original_hand_incarnation, new_incarnation)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[source.object_id]
        self.assertEqual(("hand", new_incarnation), (current.zone, current.logical_object_id))
        self.assertFalse(session.state.stack)
        self.replay(session)

    def test_talon_fixed_optional_phase_and_revealed_land_price_fail_closed(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.phasing_model import OPTIONAL_ENTRY_PHASE_OUT_CAPABILITY
        from quorune.rules.revealed_hand_zone_move import CAPABILITY

        card = self.db.lookup("Talon Gates of Madara")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(card, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        session = self.session(702_295)
        self.add(session.engine, card.name, zone="hand")
        programs = session.engine.semantics.programs_for_oracle(card.oracle_id)
        phase, = (program for program in programs if OPTIONAL_ENTRY_PHASE_OUT_CAPABILITY in program.capability_dependencies)
        land, = (program for program in programs if CAPABILITY in program.capability_dependencies)
        for program in (
            replace(phase, target_schema={**phase.target_schema, "count": 2}),
            replace(phase, event="permanent.leave"),
            replace(land, effects=({**land.effects[0], "revealed_hand_land_entry": True},)),
            replace(land, cost_schema={**land.cost_schema, "text": "{1}"}),
        ):
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(bound["strict"])
        for producer in (
            "quorune.compiler.source_self_effect_templates._entry_target_effect",
            "quorune.compiler.activated_mana_nodes.compile_self_zone_move",
        ):
            with patch(producer, return_value=None):
                omitted = compile_oracle_card(card, **options)
            self.assertNotEqual("exact", omitted.status)
