"""CR 701.56a and 702.62b, host resolution without adding a card permission."""

from dataclasses import replace
import json

import scenario_protocol_fixture as scenario
import test_cast_spell_suspend as suspension
from common import ROOT, resolve_pinned_card_db
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.cast_spell_suspend import current_cast_suspended_exile
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject

import native_database_fixture as native_fixture
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.counter_placement import CounterPlacementError
from quorune.engine import CommanderEngine
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.time_travel import TimeTravelChoice
from quorune.suspend import SUSPEND_CAST_SEMANTIC_KEY, record_cast_suspension
from quorune.trigger_processing import begin_pending_trigger_batch


class ControllerAttackLibrarySuspendTests(InheritedNativeFixture, unittest.TestCase):
    """One declared attack, then movement, placement and the independent suspension lifecycle."""

    NAME = "The Tenth Doctor"
    OID = "23af0a0a-1d12-47c7-b191-2bd3f84eea93"
    ORACLE = "abb89135cf1dd12b7cf9bfd676ac9a241a8e0dd4a5b106d2618224ab9ea1ab95"
    RULINGS = "991f3299f36bb0bc5dd38cddae3e809bb89d0f81248cfe7811f33de7e99c5a9e"
    CAP = "trigger.attack.exile_until_nonland_suspend_three"
    PROFILE = "commander_review"
    REQUIRED = (
        CAP, "trigger.effect.fixed_event", "trigger.placement.apnap", "casting.lifecycle.fixed_zone_cast",
        "casting.permission.one_shot_exile_without_mana", "counter.placement.quantity_replacement",
        "zone.change.destination_replacement", "trigger.event.normalized_public_action",
    )
    SCAN = {"op": "exile", "cast_spell_suspend_version": 5, "until": "nonland", "then_time_counters": 3}
    VIEWERS = ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(
            cls, resolve_pinned_card_db(), "Declared attack",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_fixture.native_database_teardown(temporary_attribute=None)
    _assert_suspended = suspension.CastSpellSuspendTests._assert_suspended
    _next_upkeep = suspension.CastSpellSuspendTests._next_upkeep
    _replacement = suspension.CastSpellSuspendTests._replacement
    _check_external_counter_receipt = suspension.CastSpellSuspendTests._check_external_counter_receipt

    def _scene(self, seed, names=("Grizzly Bears",), *, empty=False, hand=False, team=False):
        from quorune.rules.variant_spec import Variant, VariantSpec

        game = self.session(seed)
        if team:
            order = tuple(game.state.turn_order)
            variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order,
                                          teams=tuple("blue" if seat in "AB" else "red" for seat in order))
            game.state.config.multiplayer = variant
            game.state.influence_snapshot = variant.turn_start(order).influence
        for seat in "ABCD":
            for oid in tuple(game.state.players[seat].zones["hand"]):
                game.engine.move_card(oid, "library", log=False)
        if empty:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "graveyard", semantic_events=False, log=False)
        source = self.add(game.engine, self.NAME, zone="hand" if hand else "battlefield", ref="time-traveler")
        attacker = self.add(game.engine, "Grizzly Bears", ref="first-attacker")
        attacker.acquired_control_turn_count = -1
        cards = [self.add(game.engine, name, zone="library", ref=f"unseen-scan-{index}")
                 for index, name in reversed(tuple(enumerate(names)))]
        for card in cards:
            card.known_to = []
            card.revealed_to = []
        self.assert_closed(game, source)
        return game, source, attacker, list(reversed(cards))

    def _mana(self, game, seat, name, count):
        return [self.add(game.engine, name, seat=seat, ref=f"{seat}-{name}-{i}") for i in range(count)]

    def _declare(self, game, source, attacker, *, defender="C"):
        self.attack(game, [(attacker, defender)])
        self.assertEqual(1, self.trigger_count(game, source))
        trigger, = game.state.stack
        self.assertEqual(("A", "creature.attacks", 1),
                         (trigger.controller, trigger.context["event"], trigger.context["attacker_count"]))
        self.assertFalse(trigger.targets)
        self.assertEqual("priority", game.state.pending_decision.kind)
        return trigger

    def _programs(self, db, registry):
        from test_controller_creature_keyword_absence import register_card

        admitted, semantics = register_card(db, registry, self.NAME)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        self.assertEqual("capability_closed", admitted["trust_basis"])
        programs = {p.ability_id: p for p in semantics.programs_for_oracle(self.OID)}
        self.assertEqual({"trigger:front:n1", "ability:ab2"}, set(programs))
        return programs["trigger:front:n1"], programs["ability:ab2"]

    def _compile(self, card, registry):
        return compile_oracle_card(card, capability_registry=registry, capability_profile=self.PROFILE)

    def _bind(self, program):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        return bind_semantic_program_runtime(program, capability_registry=self.registry, profile=self.PROFILE)

    def _catalog(self, db):
        from hashlib import sha256
        from quorune.card_programs.validation import program_source_is_current, rulings_source_hash
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        card = db.lookup(self.NAME, fuzzy=False)
        self.assertEqual((self.OID, "{3}{U}{R}", "Legendary Creature — Time Lord Doctor", "3", "5"),
                         (card.oracle_id, card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertEqual(self.ORACLE, sha256(card.oracle_text.encode("utf-8")).hexdigest())
        self.assertEqual(19, len(db.rulings(card)))
        self.assertEqual(self.RULINGS, rulings_source_hash(db, card))
        ir = self._compile(card, self.registry)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        attack, travel = ir.faces[0].nodes
        self.assertEqual(("fixed-typed-effect-public-attack-trigger-v1", "time-travel-3-v1"),
                         (attack.template_id, travel.template_id))
        for node, line in zip((attack, travel), card.oracle_text.splitlines(), strict=True):
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual(line, card.oracle_text[node.span.start:node.span.end])
        trigger, activation = self._programs(db, self.registry)
        for program, node in ((trigger, attack), (activation, travel)):
            self.assertTrue(self._bind(program)["strict"])
            self.assertTrue(program_source_is_current(db, program))
            self.assertEqual("battlefield", program.active_zone)
            self.assertIn("generated_oracle_ir", program.coverage)
            for key, value in (("template_id", node.template_id), ("source_oracle_hash", self.ORACLE),
                               ("source_rulings_hash", self.RULINGS)):
                self.assertEqual(value, program.provenance[key])
            span = program.provenance["source_span"]
            self.assertEqual((node.span.start, node.span.end), (span["start"], span["end"]))
        self.assertEqual("creature.attacks", trigger.event)
        self.assertEqual({"field": "controller", "op": "eq", "value": "$source.controller"},
                         trigger.event_condition)
        self.assertTrue({"current_ability_fragment_required", "one_or_more_event_batch"} <= set(trigger.coverage))
        self.assertNotIn("fixed_multi_event_subscription", trigger.coverage)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual([self.SCAN], list(trigger.effects))
        self.assertTrue(set(self.REQUIRED) <= set(trigger.capability_dependencies))
        self.assertNotIn("casting.suspend.external_grant", trigger.capability_dependencies)
        self.assertEqual("activate", activation.event)
        self.assertEqual([{"op": "time_travel"}] * 3, list(activation.effects))
        ability = activation.handlers[0]["ability"]
        self.assertEqual(("{7}", 7, True), (ability["cost_text"], ability["mana"]["GENERIC"], ability["sorcery_speed"]))
        self.assertNotIn(self.CAP, activation.capability_dependencies)
        row, = semantic_preflight(db, DeckDefinition("Suspension", [DeckEntry(self.NAME)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        return card

    def test_suspendattack_contract(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase
        from quorune.compiler.p2_face_registry import discover_p2_face_handlers
        from scripts.build_test_database import build_fixture_database

        original = self._catalog(self.db)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "suspend.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/pinned-ci-backfill-part-02-cards.json"], path)
            with CardDatabase(path) as compact:
                other = self._catalog(compact)
                for key in ("mana_value", "layout", "color_identity", "colors", "legalities", "keywords",
                            "released_at", "defense", "produced_mana", "loyalty", "faces"):
                    self.assertEqual(getattr(original, key), getattr(other, key), key)
        faces = [name for handler in discover_p2_face_handlers() for name in handler.face_names]
        self.assertNotIn(self.NAME, faces)
        self.assertEqual(len(faces), len(set(faces)))
        for name in ("Jhoira of the Ghitu", "The Face of Boe"):
            self.assertIn(name, faces)
            node = self._compile(self.db.lookup(name), self.registry).faces[0].nodes
            self.assertTrue(any(not n.exact and not n.lowerable and
                                "casting.suspend.external_grant" in n.capability_dependencies for n in node))

    def _blocked_attack(self, record, registry):
        ir = self._compile(record, registry)
        self.assertNotEqual("exact", ir.status)
        first, second = ir.faces[0].nodes
        self.assertFalse(first.exact)
        self.assertTrue(ir.material_residuals)
        self.assertEqual(record.oracle_text.splitlines()[0], record.oracle_text[first.span.start:first.span.end])
        return first, second

    def test_suspendattack_withdrawal(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        trigger, sibling = self._programs(self.db, self.registry)
        record = self.db.lookup(self.NAME)
        self._blocked_attack(record, None)
        source = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        travel_required = (
            "keyword_action.time_travel", "counter.producer.time_travel", "counter.placement.quantity_replacement",
            "casting.lifecycle.fixed_zone_cast", "trigger.placement.apnap",
        )
        for omitted in dict.fromkeys((*self.REQUIRED, *travel_required)):
            with self.subTest(omitted=omitted):
                for current, required in ((trigger, self.REQUIRED), (sibling, travel_required)):
                    if omitted in required:
                        self.assertIn(omitted, current.capability_dependencies)
                        remaining = tuple(key for key in current.capability_dependencies if key != omitted)
                        closure = self.registry.closure(remaining, profile=self.PROFILE)
                        reduced = replace(current, capability_dependencies=remaining, capability_closure=closure.to_dict())
                        denial = self._bind(reduced)
                        self.assertFalse(denial["strict"])
                        self.assertIn("capability:undeclared_runtime_dependency:" + omitted, denial["blockers"])
                rows = deepcopy(source)
                next(row for row in rows["capabilities"] if row["id"] == omitted).update(
                    status="blocked", blockers=["Withdraw one attack suspension supplier"])
                registry = build_verified_capability_registry(
                    rows, declaration_source=declarations, discovered_test_ids=discovered,
                )
                closure = registry.closure((omitted,), profile=self.PROFILE)
                self.assertFalse(closure.trusted)
                self.assertIn("status:" + omitted + ":blocked", closure.blockers)
                self.assertFalse(any("unverified" in reason for reason in closure.blockers))
                ir = self._compile(record, registry)
                self.assertNotEqual("exact", ir.status)
                first, travel = ir.faces[0].nodes
                if omitted in self.REQUIRED:
                    self._blocked_attack(record, registry)
                else:
                    self.assertTrue(first.exact and first.lowerable)
                if omitted in travel_required:
                    self.assertFalse(travel.exact)
                    self.assertEqual(record.oracle_text.splitlines()[1],
                                     record.oracle_text[travel.span.start:travel.span.end])
                elif omitted == self.CAP:
                    self.assertTrue(travel.exact and travel.lowerable)
                blockers = [value for residual in ir.material_residuals for value in residual.blockers]
                self.assertTrue(any(f"status:{omitted}:blocked" in value for value in blockers), blockers)
                failed, _ = register_card(self.db, registry, self.NAME)
                self.assertFalse(failed["strict_capability_ready"])
                independent, _ = register_card(self.db, registry, "Grizzly Bears")
                self.assertTrue(independent["strict_capability_ready"], independent)
        for old, new in (("Whenever you attack", "Whenever this creature attacks"),
                         ("three time counters", "two time counters"), ("a nonland card", "an artifact card"),
                         ("it gains suspend", "it gains haste"), ("it gains suspend.", "it gains suspend. Draw a card.")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual(record.oracle_text, changed.oracle_text)
            self.assertTrue(self._blocked_attack(changed, self.registry)[1].exact)
        with patch("quorune.compiler.cast_spell_suspend_templates.external_suspension_template",
                   return_value=None) as missing:
            self.assertTrue(self._blocked_attack(record, self.registry)[1].exact)
            missing.assert_called()
        self.assertEqual("exact", self._compile(record, self.registry).status)
        self.assertTrue(self._bind(trigger)["strict"])
        self.assertTrue(self._bind(sibling)["strict"])

    def test_suspendattack_attack(self):
        game, source, attacker, cards = self._scene(508623101, ("Sol Ring", "Grizzly Bears"), hand=True)
        second = self.add(game.engine, "Grizzly Bears", ref="second-attacker")
        second.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 1, "R": 1})
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.attack(game, [(attacker, "C"), (second, "D")])
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertEqual(2, trigger.context["attacker_count"])
        self.assertFalse(trigger.targets)
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, cards[0], count=3)
        self.assertEqual("library", game.state.cards[cards[1].object_id].zone)
        self.replay(game, load=True)

        game, source, attacker, cards = self._scene(508623102, ("Grizzly Bears", "Sol Ring"))
        assault = self.add(game.engine, "Relentless Assault", zone="hand")
        self._mana(game, "A", "Mountain", 4)
        scenario.prepare_checkpoint(self, game)
        first = self._declare(game, source, attacker)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.cast_for(game, "A", assault)
        self.resolve_top(game)
        extra = self._declare(game, source, attacker, defender="D")
        self.assertNotEqual(first.context["event_id"], extra.context["event_id"])
        self.assertIsNone(self.resolve(game))
        for card in cards:
            self._assert_suspended(game, card, count=3)
        self.replay(game, load=True)

        for index, mode in enumerate(("none", "opponent", "teammate", "created")):
            with self.subTest(mode=mode):
                game, source, attacker, cards = self._scene(
                    508623103 + index, team=mode == "teammate", hand=mode == "created",
                )
                if mode in ("opponent", "teammate"):
                    other = self.add(game.engine, "Grizzly Bears", ref="other-attacker", seat="B")
                    other.acquired_control_turn_count = -1
                    scenario.prepare_checkpoint(self, game, actor="B", active="B")
                    self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": "attack", "attackers": {other.ref: "C"}})
                elif mode == "created":
                    boar = self.add(game.engine, "Ilharg, the Raze-Boar")
                    boar.acquired_control_turn_count = -1
                    scenario.prepare_checkpoint(self, game)
                    self.attack(game, [(boar, "D")])
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": source.ref})
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "C"})
                    self.assertEqual("C", game.state.combat.attackers[source.object_id])
                else:
                    scenario.prepare_checkpoint(self, game)
                    self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
                    reject(self, game, "pilot:A", {"action_id": "attack", "attackers": {attacker.ref: "A"}})
                    self.attack(game, [])
                self.assertFalse(self.trigger_count(game, source))
                self.assertEqual("library", game.state.cards[cards[0].object_id].zone)
                self.replay(game, load=True)
        for index, response in enumerate(("Stifle", "Act of Treason", "Murder", "Return the Favor")):
            with self.subTest(response=response):
                self._attack_response(508623110 + index, response)

    def _attack_response(self, seed, response):
        game, source, attacker, (own,) = self._scene(seed)
        foreign = self.add(game.engine, "Sol Ring", zone="library", seat="B", ref="copier-top")
        spell = self.add(game.engine, response, seat="B", zone="hand")
        if response == "Act of Treason":
            self.add(game.engine, "Vedalken Orrery", seat="B")
        land = {"Murder": "Swamp", "Stifle": "Island"}.get(response, "Mountain")
        self._mana(game, "B", land, 3)
        scenario.prepare_checkpoint(self, game, spell)
        trigger = self._declare(game, source, attacker)
        if response == "Return the Favor":
            self.priority(game, "B")
            scenario.accepted_action(self, game.act, "pilot:B", {
                "action_id": "cast:" + spell.ref, "targets": [trigger.ref], "modes": ["mode_1"], "pay": "auto",
            })
        else:
            self.cast_for(game, "B", spell, [trigger.ref if response == "Stifle" else source.ref])
        self.resolve_top(game)
        if response == "Return the Favor":
            copy = game.state.stack[-1]
            self.assertEqual(("B", trigger.ref), (copy.controller, copy.context["copied_from_stack"]))
            self.assertEqual(trigger.context["attack_transition"], copy.context["attack_transition"])
            self.assertEqual("A", copy.context["controller"])
            self.resolve_top(game)
            self._assert_suspended(game, foreign, count=3)
            self.assertEqual("library", game.state.cards[own.object_id].zone)
        elif response == "Act of Treason":
            self.assertEqual("B", game.state.cards[source.object_id].controller)
        elif response == "Murder":
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        else:
            self.assertFalse(game.state.stack)
        self.assertIsNone(self.resolve(game))
        if response == "Stifle":
            self.assertEqual("library", game.state.cards[own.object_id].zone)
            self.assertFalse(game.state.players["A"].zones["exile"])
        else:
            self._assert_suspended(game, own, count=3)
        if response != "Return the Favor":
            self.assertEqual("library", game.state.cards[foreign.object_id].zone)
        self.replay(game, load=True)

    def _hidden(self, game, cards):
        for principal in self.VIEWERS:
            packet = json.dumps(game.packet(principal, full=True))
            for card in cards:
                self.assertNotIn(card.ref, packet, principal)

    def test_suspendattack_prefix(self):
        from quorune.semantic_runtime import zone_replacements

        for index, (names, count, hit) in enumerate((
            ((), 0, False), (("Island", "Forest"), 2, False), (("Sol Ring", "Island"), 1, True),
            (("Plains", "Island", "Grizzly Bears", "Swamp", "Forest"), 3, True),
        )):
            with self.subTest(names=names):
                game, source, attacker, cards = self._scene(508623120 + index, names, empty=True)
                before = {card.object_id: card.logical_object_id for card in cards}
                scenario.prepare_checkpoint(self, game)
                self._declare(game, source, attacker)
                self._hidden(game, cards)
                observed = []
                dispatch = game.engine._dispatch_zone_change_events

                def observe(card, *args, **kwargs):
                    if kwargs["destination"] == "exile":
                        observed.append((card.object_id, card.logical_object_id, card.counters.get("time", 0),
                                         current_cast_suspended_exile(card)))
                    return dispatch(card, *args, **kwargs)

                with patch.object(game.engine, "_dispatch_zone_change_events", side_effect=observe):
                    self.assertIsNone(self.resolve(game))
                zones = game.state.players["A"].zones
                self.assertEqual([card.object_id for card in cards[:count]], zones["exile"])
                self.assertEqual([card.object_id for card in reversed(cards[count:])], zones["library"])
                self._hidden(game, cards[count:])
                self.assertEqual(count, len(observed))
                for n, card in enumerate(cards):
                    live = game.state.cards[card.object_id]
                    if n >= count:
                        self.assertEqual(before[card.object_id], live.logical_object_id)
                        continue
                    self.assertNotEqual(before[card.object_id], live.logical_object_id)
                    self.assertFalse(live.face_down)
                    self.assertEqual((live.object_id, live.logical_object_id, 0, None), observed[n])
                    self.assertIn(live.ref, json.dumps(game.packet("spectator", full=True)))
                    if hit and n == count - 1:
                        self._assert_suspended(game, live, count=3)
                    else:
                        self.assertFalse(live.counters)
                        self.assertIsNone(current_cast_suspended_exile(live))
                self.replay(game, load=True)

        game, source, attacker, cards = self._scene(
            508623124, ("Forest", "Sol Ring", "Island", "Grizzly Bears", "Plains"),
        )
        scenario.prepare_checkpoint(self, game)
        self._declare(game, source, attacker)
        redirect = replace(self._replacement(destination="graveyard"), conditions={
            "origin": {"eq": "library"}, "destination": {"eq": "exile"}, "object_ref": {"eq": cards[1].ref},
        })
        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", return_value=(redirect,)):
            self.assertIsNone(self.resolve(game))
            self.assertEqual("graveyard", game.state.cards[cards[1].object_id].zone)
            self.assertEqual([cards[i].object_id for i in (0, 2, 3)], game.state.players["A"].zones["exile"])
            for card in cards[:3]:
                live = game.state.cards[card.object_id]
                self.assertFalse(live.counters)
                self.assertIsNone(current_cast_suspended_exile(live))
            self._assert_suspended(game, cards[3], count=3)
            self._hidden(game, cards[4:])
            self.replay(game, load=True)

        game, source, attacker, (target,) = self._scene(508623125)
        scenario.prepare_checkpoint(self, game)
        self._declare(game, source, attacker)
        with patch("quorune.counter_placement.collect_counter_placement_replacement_effects",
                   return_value=(self._replacement(amount=0),)):
            self.assertIsNone(self.resolve(game))
            self._assert_suspended(game, target, count=0)
            self.replay(game, load=True)

    def _last_time(self, game, card):
        from quorune.counter_removal import (
            CounterRemoval, commit_counter_removal_effect, plan_counter_removal_effect,
        )

        current = self._assert_suspended(game, card, count=3, printed=card.printed_name == "Lotus Bloom")
        for amount, expected in ((2, 1), (1, 0)):
            removal = CounterRemoval(current.object_id, "time", amount, expected_zone="exile",
                                     expected_logical_object_id=current.logical_object_id)
            commit_counter_removal_effect(game.engine, plan_counter_removal_effect(game.engine, removal))
            self.assertEqual(expected, game.state.cards[current.object_id].counters.get("time", 0))
            if expected:
                self.assertFalse(game.state.pending_trigger_batches)
        suspension.CastSpellSuspendTests.place_trigger_batch(self, game)
        trigger, = game.state.stack
        self.assertEqual((SUSPEND_CAST_SEMANTIC_KEY, current.logical_object_id),
                         (trigger.semantic_key, trigger.context["source_logical_object_id"]))
        self.checkpoint(game)

    def test_suspendattack_lifecycle(self):
        from quorune.haste import has_effective_haste
        from quorune.suspend import SUSPEND_UPKEEP_SEMANTIC_KEY

        for index, name in enumerate(("Grizzly Bears", "Lotus Bloom")):
            with self.subTest(name=name):
                game, source, attacker, (card,) = self._scene(508623130 + index, (name,))
                scenario.prepare_checkpoint(self, game)
                self._declare(game, source, attacker)
                self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                for count in (3, 2, 1):
                    self._assert_suspended(game, card, count=count, printed=index == 1)
                    self._next_upkeep(game, card)
                self._assert_suspended(game, card, count=0, printed=index == 1)
                self.assertEqual([SUSPEND_CAST_SEMANTIC_KEY], [item.semantic_key for item in game.state.stack])
                self.assertEqual("selection.exile_cast", self.resolve(game).kind)
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast"})
                self.assertEqual(card.object_id, game.state.stack[-1].card_object_id)
                self.assertIsNone(self.resolve(game))
                arrived = game.state.cards[card.object_id]
                self.assertEqual("battlefield", arrived.zone)
                self.assertIsNone(current_cast_suspended_exile(arrived))
                self.assertEqual(index == 0, has_effective_haste(game.engine, arrived))
                changed = self.replay(game, load=True)
                if index == 0:
                    changed.engine.change_control(arrived.object_id, "B", reason="Control change after suspension")
                    self.assertFalse(has_effective_haste(changed.engine, changed.state.cards[arrived.object_id]))

        game, source, attacker, (card,) = self._scene(508623132)
        stifle = self.add(game.engine, "Stifle", ref="counter-upkeep", seat="B", zone="hand")
        last = self.add(game.engine, "Stifle", ref="counter-cast", seat="B", zone="hand")
        self._mana(game, "B", "Island", 2)
        scenario.prepare_checkpoint(self, game)
        self._declare(game, source, attacker)
        self.assertIsNone(self.resolve(game))
        for seat in "BCDA":
            self.until(game, lambda g: g.state.step == "upkeep" and g.state.active_player == seat)
            if seat != "A":
                self.assertFalse(any(item.semantic_key == SUSPEND_UPKEEP_SEMANTIC_KEY
                                     and item.source_object_id == card.object_id for item in game.state.stack))
        upkeep, = game.state.stack
        self.assertEqual(SUSPEND_UPKEEP_SEMANTIC_KEY, upkeep.semantic_key)
        self.cast_for(game, "B", stifle, [upkeep.ref])
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, card, count=3)
        self.replay(game, load=True)
        self._last_time(game, card)
        stale = self.replay(game, load=True)
        identity = stale.state.cards[card.object_id].logical_object_id
        stale.engine.move_card(card.object_id, "hand", log=False)
        stale.engine.move_card(card.object_id, "exile", log=False)
        self.assertNotEqual(identity, stale.state.cards[card.object_id].logical_object_id)
        self.assertIsNone(current_cast_suspended_exile(stale.state.cards[card.object_id]))
        self.assertIsNone(self.resolve(stale))
        self.assertEqual("exile", stale.state.cards[card.object_id].zone)
        self.cast_for(game, "B", last, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self._assert_suspended(game, card, count=0)
        self.replay(game, load=True)
        for index, mode in enumerate(("decline", "tax", "unpayable", "sacrifice", "target", "x")):
            with self.subTest(mode=mode):
                self._cast_option(508623133 + index, mode)

    def _cast_option(self, seed, mode):
        name = {"sacrifice": "Village Rites", "target": "Lightning Bolt", "x": "Blaze"}.get(mode, "Sol Ring")
        game, source, attacker, (card,) = self._scene(seed, (name,))
        if mode in ("tax", "unpayable"):
            self.add(game.engine, "Sphere of Resistance", seat="C")
        if mode == "tax":
            land = self.add(game.engine, "Wastes")
        scenario.prepare_checkpoint(self, game)
        self._declare(game, source, attacker)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)
        self._last_time(game, card)
        decision = self.resolve(game)
        if mode == "unpayable":
            self.assertIsNone(decision)
            self._assert_suspended(game, card, count=0)
            self.replay(game, load=True)
            return
        self.assertEqual(("selection.exile_cast", ["A"]), (decision.kind, list(decision.actors)))
        for principal in self.VIEWERS[1:]:
            self.assertIsNone(game.packet(principal, full=True)["decision"])
        game = self.replay(game, load=True)
        command = {"action_id": "cast"}
        reject(self, game, "pilot:A", {**command, "cost_option": "normal"})
        life = game.state.players["D"].life
        if mode == "decline":
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "decline"})
            self._assert_suspended(game, card, count=0)
            self.assertFalse(game.state.stack)
            reject(self, game, "pilot:A", command)
            self.replay(game, load=True)
            return
        if mode in ("target", "x"):
            reject(self, game, "pilot:A", {**command, "targets": ["missing"]})
            command["targets"] = ["D"]
            if mode == "x":
                reject(self, game, "pilot:A", {**command, "x": 2})
                command["x"] = 0
        if mode == "sacrifice":
            reject(self, game, "pilot:A", {**command, "sacrifice_cards": [card.ref]})
            command["sacrifice_cards"] = [attacker.ref]
        reject(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(card.object_id, game.state.stack[-1].card_object_id)
        if mode == "tax":
            self.assertTrue(game.state.cards[land.object_id].tapped)
        if mode == "sacrifice":
            self.assertEqual("graveyard", game.state.cards[attacker.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - (3 if mode == "target" else 0), game.state.players["D"].life)
        if mode == "sacrifice":
            self.assertEqual(2, len(game.state.players["A"].zones["hand"]))
        self.assertIsNone(current_cast_suspended_exile(game.state.cards[card.object_id]))
        self.replay(game, load=True)

    def _time_command(self, game, source, *, allowed):
        self.priority(game, "A")
        key = "activate:" + game.state.cards[source.object_id].ref + ":ab2"
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertEqual(allowed, any(action["id"] == key for action in actions))
        command = {"action_id": key, "pay": "auto"}
        if allowed:
            reject(self, game, "pilot:B", command)
            scenario.accepted_action(self, game.act, "pilot:A", command)
        else:
            reject(self, game, "pilot:A", command)

    def test_suspendattack_time(self):
        from quorune import counter_state

        for index, reason in enumerate(("six", "opponent", "stack", "combat")):
            with self.subTest(reason=reason):
                game, source, attacker, _ = self._scene(508623140 + index)
                self._mana(game, "A", "Wastes", 6 if reason == "six" else 7)
                if reason == "stack":
                    spell = self.add(game.engine, "Sol Ring", zone="hand")
                scenario.prepare_checkpoint(self, game, active="B" if reason == "opponent" else "A",
                                            mana={"C": 1} if reason == "stack" else None)
                if reason == "stack":
                    self.cast_for(game, "A", spell)
                    self.assertTrue(game.state.stack)
                if reason == "combat":
                    self._declare(game, source, attacker)
                    self.assertIsNone(self.resolve(game))
                self._time_command(game, source, allowed=False)

        game, source, attacker, (hit,) = self._scene(508623145, team=True)
        lands = self._mana(game, "A", "Wastes", 7)
        control = self.add(game.engine, "Grizzly Bears", ref="controlled")
        ally = self.add(game.engine, "Grizzly Bears", seat="B", ref="teammate")
        lore = self.add(game.engine, "Grizzly Bears", ref="lore-only")
        lore.counters["lore"] = 2
        first = self.add(game.engine, "Lotus Bloom", zone="exile", ref="last-counter")
        other = self.add(game.engine, "Sol Ring", seat="B", zone="exile", ref="other-owner")
        plain = self.add(game.engine, "Sol Ring", zone="exile", ref="no-suspend")
        for card in (control, first, other, plain, ally):
            card.counters["time"] = 1
            card.known_to = list(game.engine.seats)
            card.revealed_to = list(game.engine.seats)
        record_cast_suspension(game.engine, other)
        scenario.prepare_checkpoint(self, game)
        self._declare(game, source, attacker)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self._time_command(game, source, allowed=True)
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        activation, = game.state.stack
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        rounds = (
            ({first.ref: "remove", hit.ref: "add", control.ref: "add"}, (0, 4, 2)),
            ({hit.ref: "remove", control.ref: "keep"}, (0, 3, 2)),
            ({hit.ref: "keep", control.ref: "remove"}, (0, 3, 1)),
        )
        for index, (choices, expected) in enumerate(rounds):
            game = self.replay(game, load=True)
            self.assertEqual([activation.ref], [item.ref for item in game.state.stack])
            ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
            self.assertEqual("time_travel", ctx["operation"])
            self.assertEqual(set(choices), set(ctx["options"]))
            for principal in self.VIEWERS[1:]:
                self.assertIsNone(game.packet(principal, full=True)["decision"])
            command = {"action_id": "choose", "decisions": choices}
            reject(self, game, "pilot:B", command)
            for invalid in ({}, {**choices, other.ref: "remove"}, {**choices, hit.ref: "twice"}):
                reject(self, game, "pilot:A", {"action_id": "choose", "decisions": invalid})
            if index:
                reject(self, game, "pilot:A", {"action_id": "choose", "decisions": rounds[0][0]})
            with patch.object(counter_state, "commit_counter_changes", wraps=counter_state.commit_counter_changes) as commit:
                scenario.accepted_action(self, game.act, "pilot:A", command)
                plans = [call.args[1] for call in commit.call_args_list if call.args[1].transitions]
                self.assertEqual([3 if index == 0 else 1], [len(plan.transitions) for plan in plans])
            self.assertEqual(expected, tuple(game.state.cards[card.object_id].counters.get("time", 0)
                                             for card in (first, hit, control)))
        self.assertEqual([SUSPEND_CAST_SEMANTIC_KEY], [item.semantic_key for item in game.state.stack])
        self.assertEqual(first.object_id, game.state.stack[-1].source_object_id)
        for card in (ally, other, plain):
            self.assertEqual(1, game.state.cards[card.object_id].counters["time"])
        self.assertEqual({"lore": 2}, game.state.cards[lore.object_id].counters)
        reject(self, game, "pilot:A", command)
        self.assertEqual("selection.exile_cast", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "decline"})
        self._assert_suspended(game, hit, count=3)
        self.replay(game, load=True)

    def test_suspendattack_replay(self):
        game, source, attacker, cards = self._scene(
            508623151, ("Plains", "Island", "Sol Ring", "Grizzly Bears"), hand=True, team=True,
        )
        private = self.add(game.engine, "Murder", seat="D", zone="hand", ref="private-reply")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 1, "R": 1})
        cast = {"action_id": self.action(game, "A", source)["id"], "pay": "auto"}
        reject(self, game, "pilot:B", cast)
        scenario.accepted_action(self, game.act, "pilot:A", cast)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        game = self.replay(game, load=True)
        original = [game.state.cards[c.object_id].logical_object_id for c in cards]
        trigger = self._declare(game, source, attacker)
        self._hidden(game, cards)
        replacements = tuple(replace(self._replacement(amount=amount), conditions={
            "counter_name": {"eq": "time"}, "amount": {"eq": 3},
        }) for amount in (4, 6))
        with patch("quorune.counter_placement.collect_counter_placement_replacement_effects",
                   return_value=replacements):
            self.assertEqual("replacement.order", self.resolve(game).kind)
            self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
            self.assertFalse(game.state.players["A"].zones["exile"])
            self.assertEqual(original, [game.state.cards[c.object_id].logical_object_id for c in cards])
            for card in cards:
                self.assertEqual("library", game.state.cards[card.object_id].zone)
            self.assertFalse(game.state.cards[cards[2].object_id].counters)
            game = self.replay(game, load=True)
            saved, = game.state.pending_decision.continuation["replacement_batch"]["events"]
            self.assertEqual(3, saved["payload"]["requested_amount"])
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            choice, = [row["id"] for row in options if "external-amount-6" in row["id"]]
            self.assertTrue(any("external-amount-4" in row["id"] for row in options))
            for principal in self.VIEWERS[1:]:
                view = game.packet(principal, full=True)
                self.assertIsNone(view["decision"])
                self.assertNotIn(choice, json.dumps(view))
                self.assertNotIn(cards[-1].ref, json.dumps(view))
            for principal in self.VIEWERS:
                # Only D and teammate C may inspect D's hand. Neither owns A's replacement.
                packet = game.packet(principal, full=True)
                self.assertEqual(principal in ("pilot:C", "pilot:D"), private.ref in json.dumps(packet), principal)
            command = {"action_id": "choose", "replacement": choice}
            reject(self, game, "pilot:B", command)
            reject(self, game, "pilot:C", command)
            reject(self, game, "pilot:A", {**command, "replacement": choice + "-stale"})
            expected = self._check_external_counter_receipt(game, cards[2], command, "library")
            with patch("quorune.effect_runtime.cast_spell_suspend.bind_suspension_counter_choice",
                       return_value=None) as lost:
                reject(self, game, "pilot:A", command)
                lost.assert_called()
            self.assertEqual(original, [game.state.cards[c.object_id].logical_object_id for c in cards])
            decision_id = game.state.pending_decision.decision_id
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertIsNone(self.resolve(game))
            actual = self._assert_suspended(game, cards[2], count=6)
            self.assertEqual(expected, actual.logical_object_id)
            self.assertEqual([c.object_id for c in cards[:3]], game.state.players["A"].zones["exile"])
            self.assertEqual(original[-1], game.state.cards[cards[-1].object_id].logical_object_id)
            self._hidden(game, cards[-1:])
            reject(self, game, "pilot:A", command)
            digest = authoritative_state_hash(game.state)
            # The pending checkpoint already has a standard trace. Only the new
            # private replacement response is omitted on this second save.
            self.assertEqual("standard", game.state.config.trace_level)
            response, = [row for row in game.state.events if row.code == "decision.response"]
            self.assertEqual(("A", decision_id, "choose"),
                             (response.actor, response.details["decision"], response.details["action"]))
            self.assertEqual({"A", "analyst"}, set(response.visibility))

            def history(session):
                return tuple((row.event_id, row.code, row.actor, tuple(row.visibility))
                             for row in session.state.events)

            live = history(game)
            persisted = tuple(row for row in live if row[0] != response.event_id)
            self.assertEqual(len(live) - 1, len(persisted))
            loaded = self.replay(game, load=True)
            self.assertEqual(live, history(game))
            self.assertEqual(persisted, history(loaded))
            self._hidden(loaded, cards[-1:])
            self.assertEqual(digest, authoritative_state_hash(game.state))
            self.assertEqual(digest, authoritative_state_hash(loaded.state))

    def _deny_unbound_source(self, game):
        from quorune.effect_runtime.cast_spell_suspend import apply_cast_spell_suspend
        from quorune.errors import GameRuleError
        from quorune.semantic_runtime.context import semantic_source_context

        item, = game.state.stack
        bound = semantic_source_context(item, game.state.cards).to_dict()
        for key in ("stack_ref", "object_id", "logical_object_id", "card_ref"):
            with self.subTest(mutated_source=key):
                # Only the fault injection runs inside this temporary resolution context.
                with patch.dict(item.context, currently_resolving=True):
                    digest = authoritative_state_hash(game.state)
                    effect = {**self.SCAN, "_runtime_source": {**bound, key: "foreign-object"}}
                    with self.assertRaises(GameRuleError):
                        apply_cast_spell_suspend(game.engine, effect, actor="A", reason="Invalid source")
                    self.assertEqual(digest, authoritative_state_hash(game.state))

    def test_suspendattack_sibling(self):
        from quorune.characteristic_evaluation import type_parts
        from quorune.rules.cast_spell_suspend import cast_spell_suspend_runtime_dependencies

        self.assertEqual(({"creature"}, {"time lord", "doctor"}, {"legendary"}),
                         type_parts(self.db.lookup(self.NAME).type_line))
        game, source, attacker, (hit,) = self._scene(508623160)
        scenario.prepare_checkpoint(self, game)
        self._declare(game, source, attacker)
        self._deny_unbound_source(game)
        trigger, _ = self._programs(self.db, self.registry)
        for method, zone, time, marked in (
            ("_move_for_suspension", "library", 0, False),
            ("_place_exile_time_counters", "exile", 0, True),
            ("record_cast_suspension", "exile", 3, False),
        ):
            with self.subTest(method=method):
                broken = self.replay(game, load=True)
                with patch("quorune.effect_runtime.cast_spell_suspend." + method, return_value=None) as missing:
                    self.assertIsNone(self.resolve(broken))
                    missing.assert_called_once()
                    card = broken.state.cards[hit.object_id]
                    self.assertEqual((zone, time, marked),
                                     (card.zone, card.counters.get("time", 0),
                                      current_cast_suspended_exile(card) is not None))
                    with self.assertRaises(AssertionError):
                        self._assert_suspended(broken, hit, count=3)
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, hit, count=3)
        self.replay(game, load=True)

        game, _, attacker, _ = self._scene(508623161, (), hand=True)
        platform = self.add(game.engine, suspension.PLATFORM)
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="platform-card")
        scenario.prepare_checkpoint(self, game, platform)
        self.attack(game, [(attacker, "B")])
        self.target(game, "A", [target.ref])
        self.assertEqual(1, self.trigger_count(game, platform))
        aimed = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        self.assertEqual(2, aimed.effects[0]["with_time_counters"])
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, target, count=2)

        game, _, _, (top,) = self._scene(508623162, ("Grizzly Bears",), hand=True)
        kang = self.add(game.engine, suspension.KANG, zone="hand")
        suspension.CastSpellSuspendTests._enter_and_scan(self, game, kang)
        entry = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        self.assertEqual(2, entry.effects[0]["then_time_counters"])
        self.assertIsNone(self.resolve(game))
        self._assert_suspended(game, top, count=2)
        self.replay(game, load=True)
        self.assertFalse(self._bind(replace(entry, effects=[self.SCAN]))["strict"])
        self.assertFalse(self._bind(replace(aimed, effects=[self.SCAN]))["strict"])

        stripped = tuple(key for key in trigger.capability_dependencies if key != self.CAP)
        reduced = replace(trigger, capability_dependencies=stripped,
                          capability_closure=self.registry.closure(stripped, profile=self.PROFILE).to_dict())
        missing = {key: value for key, value in self.SCAN.items() if key != "cast_spell_suspend_version"}
        malformed = (
            {"event": "spell.cast"}, {"event_condition": None}, {"active_zone": "exile"},
            {"event_condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            {"target_schema": aimed.target_schema},
            {"coverage": (*trigger.coverage, "invented-mechanic")},
            {"coverage": (*trigger.coverage, "fixed_multi_event_subscription")},
            *({"coverage": tuple(key for key in trigger.coverage if key != dropped)}
              for dropped in ("current_ability_fragment_required", "one_or_more_event_batch")),
            *({"effects": [{**self.SCAN, "then_time_counters": value}]} for value in (True, 2, 3.0, 4)),
            {"effects": [{**self.SCAN, "cast_spell_suspend_version": 5.0}]},
            {"effects": [missing]}, {"effects": [{**self.SCAN, "until": "creature"}]},
            {"effects": [{"op": "exile", "cast_spell_suspend_version": 5, "with_time_counters": 3}]},
            {"effects": [{"op": "exile", "result": self.SCAN}]},
            {"effects": [self.SCAN, {"op": "time_travel"}]},
            {"effects": entry.effects}, {"effects": aimed.effects},
        )
        for fields in malformed:
            with self.subTest(change=fields):
                program = replace(reduced, **fields)
                with self.assertRaises(ValueError):
                    cast_spell_suspend_runtime_dependencies(program)
                self.assertFalse(self._bind(program)["strict"])


class TimeTravelTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='time-travel.sqlite3',
        sources=('bound-effect-program-cards.json', 'suspend-cards.json'),
        deck_name='Time travel',
    )

    def scene(self):
        host = self.session(7015601).engine
        for ref, seat, zone, count in (
            ("clock", "A", "battlefield", 2),
            ("zero", "A", "battlefield", 0),
            ("opponent", "B", "battlefield", 1),
            ("future", "A", "exile", 2),
            ("other", "C", "exile", 1),
            ("ordinary", "A", "exile", 1),
            ("empty", "A", "exile", 0),
        ):
            card = self.add(host, "Grizzly Bears", ref=ref, seat=seat, zone=zone)
            card.known_to = list(host.seats)
            card.revealed_to = list(host.seats)
            if count:
                card.counters["time"] = count
            if zone == "exile" and ref != "ordinary":
                record_cast_suspension(host, card)
        return host

    def choice(self, host):
        return TimeTravelChoice.prepare(
            host, "A", {"op": "time_travel", "player": "A"}, source_ref=None,
        )

    def counts(self, host):
        return tuple(host.state.cards["fixture:" + ref].counters.get("time", 0)
                     for ref in ("clock", "future"))

    def test_mixed_signs_private_offer_and_committed_replay(self):
        host = self.scene()
        before = authoritative_state_hash(host.state)
        choice = self.choice(host)
        offer = choice.request_for("A")
        schema = offer["legal_actions"][0]["choice_schema"]
        self.assertEqual(["clock", "future"], schema["legal_refs"])
        self.assertEqual(["add", "remove"], schema["legal_values"])
        self.assertEqual(0, schema["required"])
        for viewer in "BCD":
            self.assertIsNone(choice.request_for(viewer))
        self.assertNotIn("fixture:", str(offer))
        self.assertEqual(before, authoritative_state_hash(host.state))
        checkpoint = host.state.transaction_snapshot()
        choice.commit(host, "A", {"future": "remove", "clock": "add"})
        self.assertEqual((3, 1), self.counts(host))
        event = host.state.events[-1]
        self.assertEqual("keyword_action.time_travel.chosen", event.code)
        signs = dict(event.details["decisions"])
        self.assertEqual({"clock": "add", "future": "remove"}, signs)
        self.assertEqual(["clock", "future"], list(signs))
        replay = CommanderEngine(host.card_db, checkpoint, host.semantics)
        self.assertEqual(before, authoritative_state_hash(replay.state))
        self.choice(replay).commit(replay, "A", signs)
        self.assertEqual(authoritative_state_hash(host.state), authoritative_state_hash(replay.state))
        with self.assertRaises(SemanticChoiceError):
            choice.commit(host, "A", signs)
        self.assertEqual((3, 1), self.counts(host))

    def test_reverse_signs_empty_and_subset(self):
        host = self.scene()
        choice = self.choice(host)
        choice.commit(host, "A", {})
        self.assertEqual((2, 2), self.counts(host))
        with self.assertRaises(SemanticChoiceError):
            choice.commit(host, "A", {})
        self.choice(host).commit(host, "A", {"clock": "remove", "future": "add"})
        self.assertEqual((1, 3), self.counts(host))
        self.choice(host).commit(host, "A", {"clock": "remove"})
        self.assertEqual((0, 3), self.counts(host))
        self.assertEqual(["future"], [row.ref for row in self.choice(host).subjects])

    def test_illegal_map_and_wrong_player_are_atomic(self):
        host = self.scene()
        choice = self.choice(host)
        before = authoritative_state_hash(host.state)
        for ref in ("zero", "opponent", "other", "ordinary", "empty", "unknown"):
            with self.subTest(ref=ref), self.assertRaises(SemanticChoiceError):
                choice.commit(host, "A", {"clock": "add", ref: "remove"})
        for bad in (True, 1, "+1", "", None, ["add", "remove"]):
            with self.subTest(value=bad), self.assertRaises(SemanticChoiceError):
                choice.commit(host, "A", {"clock": "add", "future": bad})
        with self.assertRaises(SemanticChoiceError):
            choice.commit(host, "C", {"clock": "remove"})
        with self.assertRaises(SemanticChoiceError):
            TimeTravelChoice.prepare(host, "A", {"op": "time_travel", "player": "B"}, source_ref=None)
        self.assertEqual(before, authoritative_state_hash(host.state))

    def test_control_and_ownership_use_different_seats(self):
        host = self.scene()
        host.state.cards["fixture:clock"].controller = "B"
        host.state.cards["fixture:future"].controller = "C"
        self.assertEqual(["future"], [row.ref for row in self.choice(host).subjects])
        other = TimeTravelChoice.prepare(
            host, "B", {"op": "time_travel", "player": "B"}, source_ref=None,
        )
        self.assertEqual(["clock", "opponent"], [row.ref for row in other.subjects])
        host.state.cards["fixture:future"].face_down = True
        self.assertIsNone(self.choice(host).request_for("A"))

    def test_stale_incarnation_count_or_control_rejects_whole_map(self):
        for field, value in (("zone_change_counter", 7), ("controller", "B"),
                             ("phased_out", True), ("counters", {"time": 5})):
            with self.subTest(field=field):
                host = self.scene()
                choice = self.choice(host)
                setattr(host.state.cards["fixture:clock"], field, value)
                before = authoritative_state_hash(host.state)
                with self.assertRaisesRegex(SemanticChoiceError, "Stale"):
                    choice.commit(host, "A", {"future": "remove", "clock": "add"})
                self.assertEqual(before, authoritative_state_hash(host.state))

    def test_suspension_does_not_follow_a_reentered_card(self):
        host = self.scene()
        choice = self.choice(host)
        future = host.state.cards["fixture:future"]
        future.zone_change_counter += 1
        before = authoritative_state_hash(host.state)
        with self.assertRaisesRegex(SemanticChoiceError, "Stale"):
            choice.commit(host, "A", {"clock": "add", "future": "remove"})
        self.assertEqual(["clock"], [row.ref for row in self.choice(host).subjects])
        self.assertEqual(before, authoritative_state_hash(host.state))

    def test_unused_replacement_choice_prevents_both_changes(self):
        host = self.scene()
        before = authoritative_state_hash(host.state)
        choice = self.choice(host)
        with self.assertRaisesRegex(CounterPlacementError, "without an applicable"):
            choice.commit(host, "A", {"clock": "add", "future": "remove"},
                          selections=("nonexistent",))
        self.assertEqual((2, 2), self.counts(host))
        self.assertEqual(before, authoritative_state_hash(host.state))
        choice.commit(host, "A", {"clock": "add", "future": "remove"})
        self.assertEqual((3, 1), self.counts(host))

    def test_rollback_after_both_counter_writes(self):
        host = self.scene()
        choice = self.choice(host)
        before = authoritative_state_hash(host.state)

        def fail_after_writes(*args, **kwargs):
            self.assertEqual((3, 1), self.counts(host))
            raise RuntimeError("publication failed")

        with patch("quorune.semantic_choices.time_travel.finish_counter_placement_commit",
                   side_effect=fail_after_writes):
            with self.assertRaisesRegex(RuntimeError, "publication failed"):
                choice.commit(host, "A", {"clock": "add", "future": "remove"})
        self.assertEqual((2, 2), self.counts(host))
        self.assertEqual(before, authoritative_state_hash(host.state))

    def test_printed_suspend_without_a_grant_triggers_once(self):
        host = self.scene()
        printed = self.add(host, "Suspend Creature Fixture", ref="printed", zone="exile")
        printed.known_to = list(host.seats)
        printed.revealed_to = list(host.seats)
        printed.counters["time"] = 1
        choice = self.choice(host)
        self.assertEqual(["clock", "future", "printed"], [row.ref for row in choice.subjects])
        choice.commit(host, "A", {"printed": "remove", "future": "add"})
        self.assertEqual((2, 3), self.counts(host))
        self.assertEqual(0, printed.counters.get("time", 0))
        self.assertFalse(begin_pending_trigger_batch(host))
        self.assertEqual([(SUSPEND_CAST_SEMANTIC_KEY, printed.object_id, "A")],
                         [(item.semantic_key, item.source_object_id, item.controller)
                          for item in host.state.stack])

    def test_last_counter_creates_one_suspend_trigger(self):
        host = self.scene()
        host.state.cards["fixture:future"].counters["time"] = 1
        self.choice(host).commit(host, "A", {"future": "remove"})
        self.assertEqual((2, 0), self.counts(host))
        self.assertFalse(begin_pending_trigger_batch(host))
        self.assertEqual([(SUSPEND_CAST_SEMANTIC_KEY, "fixture:future", "A")],
                         [(item.semantic_key, item.source_object_id, item.controller)
                          for item in host.state.stack])
        self.assertEqual(["clock"], [row.ref for row in self.choice(host).subjects])

    def test_apply_time_travel_dispatch_privacy_and_mutation_guards(self):
        import json

        from quorune.effect_runtime.damage_life_and_turns import _apply_time_travel
        from quorune.errors import GameRuleError

        host = self.scene()
        base = {
            "op": "time_travel",
            "player": "A",
            "revision": host.state.revision,
            "event_sequence": host.state.event_sequence,
            "decisions": {"clock": "add", "future": "remove"},
        }
        for bad in (
            {**base, "revision": host.state.revision + 1},
            {**base, "event_sequence": host.state.event_sequence + 1},
            {**base, "player": "B"},
            {**base, "extra": True},
        ):
            before = authoritative_state_hash(host.state)
            with self.subTest(bad=bad), self.assertRaises(GameRuleError):
                _apply_time_travel(host, bad, actor="A", operation="time_travel", reason="bad")
            self.assertEqual(before, authoritative_state_hash(host.state))

        checkpoint = host.state.transaction_snapshot()
        replay = CommanderEngine(host.card_db, checkpoint, host.semantics)
        for current in (host, replay):
            _apply_time_travel(current, base, actor="A", operation="time_travel", reason="dispatch")
            self.assertEqual((3, 1), self.counts(current))
            event = current.state.events[-1]
            self.assertEqual("keyword_action.time_travel.chosen", event.code)
            serialized = json.dumps(event.details)
            self.assertNotIn("fixture:", serialized)
            self.assertNotIn("logical_object_id", serialized)
        self.assertEqual(authoritative_state_hash(host.state), authoritative_state_hash(replay.state))

        from quorune.semantic_choices import time_travel as tt_mod
        host2 = self.scene()
        with patch.object(tt_mod.suspend, "suspended_card_spec", return_value=object()):
            refs = [row.ref for row in tt_mod._eligible(host2, "A")]
            with self.assertRaises(AssertionError):
                self.assertNotIn("ordinary", refs)
