from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
import test_bound_effect_programs as bound
import test_ordinary_crew as crew_actions
from test_qualified_zone_event_queries import query_record
import test_ring_native_actions as turns
import test_self_public_zone_casting as actions
from quorune.abilities import ActivatedAbility
from quorune.carddb import CardDatabase
from quorune.crew import crew_candidates
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.entry_permanent_results import (
    ENTRY_ANIMATION_OPERATION, ENTRY_PERMANENT_RESULT_CAPABILITY,
    entry_permanent_result_runtime_dependencies,
)
from quorune.saddle import (
    SADDLE_CAPABILITY, SADDLED_ATTACK_CAPABILITY, SADDLE_OPERATION,
    is_saddled, saddle_activation_runtime_dependencies, saddled_attack_condition,
    saddled_attack_runtime_dependencies,
)
from quorune.semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
from quorune.semantic_runtime.context import SemanticNodeError
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown, finish_bound_native_database
from tests.engine_card_fixture_support import bind_witness_methods


ATTACK = "Whenever this creature attacks while saddled, it gets +1/+2 and gains flying until end of turn."
ENTRY_SADDLE = "Whenever a Mount you control enters, it becomes saddled until end of turn."
ENTRY_ANIMATION = "Whenever a Vehicle you control enters, it becomes an artifact creature until end of turn."


class SaddleCompilerTests(unittest.TestCase):
    def compile(self, text, *, keywords=(), registry=None):
        record = replace(query_record(text), type_line="Creature — Bird Mount", keywords=keywords)
        return compile_oracle_card(record, capability_registry=registry or load_default_capability_registry(),
            capability_profile="commander_review")

    def test_fixed_saddle_compiles_closed_catalog_and_activation(self):
        text = "Saddle 3"
        ir = self.compile(text, keywords=("Saddle",))
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((text, 0, len(text)), (node.text, node.span.start, node.span.end))
        self.assertEqual(3, node.cost["saddle"])
        self.assertEqual((SADDLE_CAPABILITY,), node.capability_dependencies)
        descriptor, = node.handlers
        handler = ActivatedAbilityCatalogHandler()
        ability = handler.validate(descriptor)
        self.assertTrue(ability.sorcery_speed)
        self.assertEqual(3, ability.saddle_threshold)
        self.assertEqual(ability, ActivatedAbility.from_dict(ability.to_dict()))
        with self.assertRaises(SemanticNodeError):
            handler.validate({key: value for key, value in descriptor.items()
                if key != "requires_complete_card_program"})
        for change in ({"saddle_threshold": True}, {"sorcery_speed": False}, {"tap_source": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ActivatedAbility.from_dict({**ability.to_dict(), **change})
        program = SimpleNamespace(event="activate", active_zone="battlefield", target_schema=None,
            handlers=node.handlers, effects=node.effects, cost_schema=node.cost)
        self.assertEqual((SADDLE_CAPABILITY,), saddle_activation_runtime_dependencies(program))
        program.effects = ({"op": SADDLE_OPERATION, "card": "$target"},)
        with self.assertRaises(ValueError):
            saddle_activation_runtime_dependencies(program)
        program.handlers = ()
        program.effects = ({"op": "sequence", "effects": list(program.effects)},)
        with self.assertRaises(ValueError):
            saddle_activation_runtime_dependencies(program)
        self.assertNotEqual("exact", self.compile("Saddle X", keywords=("Saddle",)).status)

    def test_attacks_while_saddled_binds_declared_self(self):
        ir = self.compile(ATTACK)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("creature.attacks", node.event)
        self.assertEqual(saddled_attack_condition(), node.event_condition)
        self.assertIn(SADDLED_ATTACK_CAPABILITY, node.capability_dependencies)
        self.assertEqual((SADDLED_ATTACK_CAPABILITY,), saddled_attack_runtime_dependencies(node))
        with self.assertRaises(ValueError):
            saddled_attack_runtime_dependencies(replace(node, event_condition=node.event_condition["all"][1]))
        self.assertNotEqual("exact", self.compile(ATTACK.replace("this creature", "a creature you control")).status)

    def test_saddle_owner_withdrawal_rejects_attack(self):
        from capability_evidence_support import build_verified_capability_registry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        owner = next(row for row in raw["capabilities"] if row["id"] == SADDLE_CAPABILITY)
        owner.update(status="blocked", blockers=["withdrawn for the dependency witness"])
        registry = build_verified_capability_registry(raw)
        self.assertNotEqual("exact", self.compile(ATTACK, registry=registry).status)
        self.assertEqual("exact", self.compile("Flying", registry=registry).status)

    def test_saddle_and_attack_lowering_omissions_are_killed(self):
        with patch("quorune.compiler.keyword_nodes.ordinary_saddle_keyword_node", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_fixed_saddle_compiles_closed_catalog_and_activation()
        with patch("quorune.compiler.fixed_public_event_trigger_bindings._public_attack_spec", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_attacks_while_saddled_binds_declared_self()

    def test_entry_permanent_results_bind_the_closed_occurrence(self):
        for text, operation in ((ENTRY_SADDLE, SADDLE_OPERATION), (ENTRY_ANIMATION, ENTRY_ANIMATION_OPERATION)):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual((text, 0, len(text)), (node.text, node.span.start, node.span.end))
                self.assertIn(ENTRY_PERMANENT_RESULT_CAPABILITY, node.capability_dependencies)
                self.assertIsNone(node.target_schema)
                self.assertEqual("$event.entry_object", node.effects[0]["card"])
                program = SimpleNamespace(event=node.event, active_zone=node.active_zone,
                    target_schema=node.target_schema, coverage=node.mechanics, effects=node.effects,
                    event_condition=node.event_condition)
                self.assertIn(ENTRY_PERMANENT_RESULT_CAPABILITY,
                    entry_permanent_result_runtime_dependencies(program, operation))
                original = program.event_condition
                program.event_condition = original["all"][1]
                with self.assertRaises(ValueError):
                    entry_permanent_result_runtime_dependencies(program, operation)
                program.event_condition = original
                program.effects = ({**node.effects[0], "card": "$source.zone_object"},)
                with self.assertRaises(ValueError):
                    entry_permanent_result_runtime_dependencies(program, operation)
        for invalid in (ENTRY_SADDLE.replace("a Mount you control", "a creature"),
                        ENTRY_ANIMATION.replace("it becomes", "you may have it become")):
            with self.subTest(invalid=invalid):
                self.assertNotEqual("exact", self.compile(invalid).status)

    def test_entry_permanent_results_require_the_normalized_zone_event(self):
        from capability_evidence_support import build_verified_capability_registry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        owner = next(row for row in raw["capabilities"] if row["id"] == "trigger.event.normalized_zone_change")
        owner.update(status="blocked", blockers=["withdrawn for the dependency witness"])
        registry = build_verified_capability_registry(raw)
        for text in (ENTRY_SADDLE, ENTRY_ANIMATION):
            self.assertNotEqual("exact", self.compile(text, registry=registry).status)
        self.assertEqual("exact", self.compile("Flying", registry=registry).status)

    def test_entry_permanent_result_lowering_omission_is_killed(self):
        for text in (ENTRY_SADDLE, ENTRY_ANIMATION):
            with self.subTest(text=text):
                self.assertEqual("exact", self.compile(text).status)
                with patch("quorune.compiler.occurrence_object_results.entry_permanent_result", return_value=None):
                    self.assertNotEqual("exact", self.compile(text).status)


@bind_witness_methods(bound.BoundEffectProgramRuntimeTests, "session", "add", "checkpoint", "resolve", "replay")
class SaddleNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    prepare = actions.SelfPublicZoneRuntimeTests.prepare
    cast = actions.SelfPublicZoneRuntimeTests.cast
    assert_closed = actions.SelfPublicZoneRuntimeTests.assert_closed
    until = turns.RingNativeActionTests.until

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "saddle.sqlite3"
        from fixture_db_support import write_fixture_card_subset

        copier = write_fixture_card_subset(ROOT / "tests/fixtures", path.parent,
                                            "fixed-qualified-stack-copy-cards.json", {"Lithoform Engine"})
        circle = write_fixture_card_subset(ROOT / "tests/fixtures", path.parent,
                                           "verity-circle-cards.json", {"Verity Circle"})
        build_fixture_database([copier, circle, ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/crew-power-bonus-cards.json",
            ROOT / "tests/fixtures/crew-contributor-cards.json",
            ROOT / "tests/fixtures/ordinary-saddle-cards.json"], path)
        finish_bound_native_database(cls, path, deck_name="Saddle")

    tearDownClass = native_database_teardown()

    def offers(self, session, source):
        return [row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row["id"].startswith(f"activate:{source.ref}:")]

    def fixture(self, seed, *, name="Brightfield Glider"):
        session = self.session(seed)
        engine = session.engine
        mount = self.add(engine, name)
        mount.acquired_control_turn_count = -1
        pilot = self.add(engine, "Hotshot Mechanic")
        helpers = [pilot, *(self.add(engine, "Generic Bound Body", ref=f"saddle-helper-{index}") for index in range(3))]
        self.assert_closed(session, mount)
        return session, mount, helpers

    _contributors = (
        ("Gearshift Ace", "dde61c4c-1815-45b3-9e68-3097c28c363c"),
        ("Speedway Fanatic", "5e7e1b23-ac4b-4f95-9388-feb099d6779f"),
        ("Veteran Motorist", "3e6f51ae-7239-4fcc-919f-aa2437e8ef15"),
        ("Canyon Vaulter", "829e121f-d2fa-40ef-afc7-9b2072a949d7"),
        ("Reckless Velocitaur", "367420cb-e77b-4d0c-9a83-0deee28f6d36"),
    )

    def _pay_contributors(self, game, paid, kind, members):
        action, = [a for a in self.offers(game, paid)
                   if any(c["k"] == kind for c in a.get("cost_summary", {}).get("choose_cost", ()))]
        return scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "cost_cards": [member.ref for member in members],
        })

    def test_power_cost_group_grants_only_the_paid_permanent_before_animation_and_expires(self):
        for kind, name in (("crew", "Cultivator's Caravan"), ("saddle", "Brightfield Glider")):
            with self.subTest(kind=kind):
                game = self.session(702122610 + (kind == "saddle"))
                engine = game.engine
                paid = self.add(engine, name)
                other = self.add(engine, name, ref="other-permanent")
                payers = [self.add(engine, title) for title, _ in self._contributors]
                for member, (_, oid) in zip(payers, self._contributors, strict=True):
                    self.assertEqual(oid, member.oracle_id)
                scenario.prepare_checkpoint(self, game, paid, *payers)
                self._pay_contributors(game, paid, kind, payers)
                eligible = payers if kind == "crew" else payers[-2:]
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                game = self.replay(game, load=True)
                engine = game.engine
                triggers = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                self.assertEqual(len(eligible), len(triggers))
                scenario.accepted_action(self, game.act, "pilot:A",
                                         {"action_id": "order", "triggers": [t["id"] for t in triggers]})
                activation, *items = game.state.stack
                self.assertEqual("activated_ability", activation.kind)
                self.assertEqual({m.object_id for m in eligible}, {i.source_object_id for i in items})
                self.assertTrue(all(game.state.cards[m.object_id].tapped for m in payers))
                for item in items:
                    self.assertFalse(item.targets)
                    self.assertEqual(("permanent.tap", kind, item.source_object_id),
                                     (item.context["event"], item.context["power_cost_kind"], item.context["card_object_id"]))
                    self.assertEqual({"reference": paid.ref, "logical_object_id": paid.logical_object_id},
                                     item.context["power_cost_permanent"])
                self.until(game, lambda s: len(s.state.stack) == 1)
                live = game.state.cards[paid.object_id]
                grants = {"flying", "trample"}
                if kind == "crew":
                    grants.update({"first strike", "haste"})
                    self.assertNotIn("creature", engine._type_parts(engine._effective_card_data(live)["type_line"])[0])
                else:
                    self.assertFalse(is_saddled(live))
                self.assertLessEqual(grants, set(engine._combat_keywords(live)))
                self.assertFalse(grants.intersection(engine._combat_keywords(game.state.cards[other.object_id])))
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[paid.object_id]
                self.assertEqual((8, 6) if kind == "crew" else (3, 1),
                                 tuple(engine._numeric_stat(live.object_id, k) for k in ("power", "toughness")))
                self.assertLessEqual(grants, set(engine._combat_keywords(live)))
                self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
                live = game.state.cards[paid.object_id]
                self.assertFalse(grants.intersection(engine._combat_keywords(live)))
                if kind == "saddle":
                    self.assertEqual(1, engine._numeric_stat(live.object_id, "power"))
                    self.assertFalse(is_saddled(live))
                self.replay(game, load=True)

    def test_paid_vehicle_keeps_its_grant_when_the_contributor_leaves(self):
        game = self.session(702122612)
        vehicle = self.add(game.engine, "Cultivator's Caravan")
        pilot = self.add(game.engine, "Veteran Motorist")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        scenario.prepare_checkpoint(self, game, vehicle, pilot, mana={"U": 1})
        self._pay_contributors(game, vehicle, "crew", [pilot])
        self.assertEqual(2, len(game.state.stack))
        self.cast(game, "A", bounce, [pilot.ref])
        self.until(game, lambda s: len(s.state.stack) == 2)
        self.assertEqual("hand", game.state.cards[pilot.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((6, 6), tuple(game.engine._numeric_stat(vehicle.object_id, k)
                                      for k in ("power", "toughness")))
        self.replay(game, load=True)

    def test_countered_crew_retains_only_its_actual_payment_grant(self):
        game = self.session(702122618)
        vehicle = self.add(game.engine, "Cultivator's Caravan")
        pilot = self.add(game.engine, "Canyon Vaulter")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(game)
        self._pay_contributors(game, vehicle, "crew", [pilot])
        activation, grant = game.state.stack
        self.assertEqual(pilot.object_id, grant.source_object_id)
        self.cast(game, "B", stifle, [activation.ref])
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[vehicle.object_id]
        self.assertNotIn("creature", game.engine._type_parts(game.engine._effective_card_data(live)["type_line"])[0])
        self.assertIn("flying", game.engine._combat_keywords(live))
        self.replay(game, load=True)

    def test_copying_crew_is_not_payment_but_copying_the_contribution_repeats_the_grant(self):
        for copy_grant in (False, True):
            with self.subTest(copy_grant=copy_grant):
                game = self.session(702122620 + copy_grant)
                vehicle = self.add(game.engine, "Cultivator's Caravan")
                pilot = self.add(game.engine, "Veteran Motorist")
                copier = self.add(game.engine, "Lithoform Engine")
                scenario.prepare_checkpoint(self, game, vehicle, pilot, copier, mana={"C": 2})
                self._pay_contributors(game, vehicle, "crew", [pilot])
                activation, grant = game.state.stack
                original = grant if copy_grant else activation
                self.until(game, lambda s: s.state.priority_player == "A")
                action, = [a for a in self.offers(game, copier)
                           if original.ref in json.dumps(a.get("target_schema") or {})]
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": action["id"], "targets": [original.ref], "pay": "auto",
                })
                self.until(game, lambda s: s.state.stack[-1].context.get("copied_from_stack") == original.ref)
                copied = game.state.stack[-1]
                self.assertEqual(original.source_object_id, copied.source_object_id)
                if copy_grant:
                    self.assertEqual(grant.context["power_cost_event_id"], copied.context["power_cost_event_id"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, sum(e.code == "cost.crew" for e in game.state.events))
                expected = 7 if copy_grant else 6
                self.assertEqual((expected, expected), tuple(game.engine._numeric_stat(vehicle.object_id, k)
                                                              for k in ("power", "toughness")))
                self.replay(game, load=True)

    def test_paid_trigger_and_opposing_tap_observer_resolve_in_apnap_order(self):
        game = self.session(702122624)
        vehicle = self.add(game.engine, "Cultivator's Caravan")
        pilot = self.add(game.engine, "Canyon Vaulter")
        observer = self.add(game.engine, "Verity Circle", seat="B")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        incarnation = pilot.logical_object_id
        scenario.prepare_checkpoint(self, game, vehicle, pilot, observer, blink, mana={"W": 1})
        self._pay_contributors(game, vehicle, "crew", [pilot])
        self.assertEqual([vehicle.object_id, pilot.object_id, observer.object_id],
                         [item.source_object_id for item in game.state.stack])
        self.cast(game, "A", blink, [pilot.ref])
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (choice.kind, choice.actors))
        self.assertNotEqual(incarnation, game.state.cards[pilot.object_id].logical_object_id)
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[vehicle.object_id]))
        self.replay(game, load=True)

    def test_power_cost_receipts_and_hidden_contributors_stay_out_of_public_views(self):
        for kind, name in (("crew", "Cultivator's Caravan"), ("saddle", "Brightfield Glider")):
            with self.subTest(kind=kind):
                game = self.session(702122790 + (kind == "saddle"))
                paid = self.add(game.engine, name)
                member = self.add(game.engine, "Canyon Vaulter")
                hidden = self.add(game.engine, "Canyon Vaulter", zone="hand", seat="C", ref="hidden-contributor")
                scenario.prepare_checkpoint(self, game, paid, member)
                offered, = [row for row in self.offers(game, paid)
                            if any(x["k"] == kind for x in row["cost_summary"].get("choose_cost", ()))]
                before = authoritative_state_hash(game.state)
                for actor, payer in (("pilot:C", member), ("pilot:A", hidden)):
                    scenario.rejected_action(self, game.act, actor, {
                        "action_id": offered["id"], "cost_cards": [payer.ref],
                    })
                    self.assertEqual(before, authoritative_state_hash(game.state))

                self._pay_contributors(game, paid, kind, [member])
                activation, grant = game.state.stack
                self.assertEqual("activated_ability", activation.kind)
                self.assertEqual(member.object_id, grant.source_object_id)
                receipt, = [row for row in game.state.events
                            if row.event_id == grant.context["power_cost_event_id"]]
                self.assertEqual("cost." + kind, receipt.code)
                self.assertEqual([member.ref], list(receipt.details["objects"]))
                signature, = receipt.details["contributor_receipts"]
                self.assertEqual(64, len(signature))

                def check_viewers(current):
                    for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                        packet = json.dumps(current.packet(viewer, full=True))
                        self.assertEqual(viewer == "pilot:C", hidden.ref in packet, viewer)
                        self.assertFalse("contributor_receipts" in packet or signature in packet, viewer)
                    self.assertTrue(current.state.cards[member.object_id].tapped)
                    self.assertEqual("hand", current.state.cards[hidden.object_id].zone)

                check_viewers(game)
                game = self.replay(game, load=True)
                check_viewers(game)
                self.assertIsNone(self.resolve(game))
                self.assertIn("flying", game.engine._combat_keywords(game.state.cards[paid.object_id]))
                check_viewers(game)
                self.replay(game, load=True)

    def test_power_cost_published_receipt_fault_and_redirected_grant(self):
        from record_event_assertions import assert_standard_event_pages
        from quorune import crew
        from quorune.errors import GameRuleError
        from quorune.projection import StateProjector
        from quorune.rules import crew_capability_shapes as shapes

        for kind, name in (("crew", "Cultivator's Caravan"), ("saddle", "Brightfield Glider")):
            with self.subTest(kind=kind):
                game = self.session(702122791 + (kind == "saddle"))
                paid = self.add(game.engine, name)
                other = self.add(game.engine, name, ref="unpaid-twin")
                pilot = self.add(game.engine, "Canyon Vaulter")
                hidden = self.add(game.engine, "Reckless Velocitaur", zone="hand", seat="C", ref="private-payer")
                scenario.prepare_checkpoint(self, game, pilot, paid)
                action, = [a for a in self.offers(game, paid)
                           if any(c["k"] == kind for c in a.get("cost_summary", {}).get("choose_cost", ()))]
                command = {"action_id": action["id"], "cost_cards": [pilot.ref]}
                publish = crew.PowerTapOccurrence.publish
                partial = []

                def interrupt(occurrence, host):
                    published = publish(occurrence, host)
                    event, = [e for e in host.state.events if e.event_id == published.event_id]
                    receipt, = event.details["contributor_receipts"]
                    partial.append((host.state.cards[pilot.object_id].tapped, event.code, receipt))
                    raise GameRuleError("Fault after payer receipt")

                def views(current):
                    projector = StateProjector(current.engine.card_db, current.state)
                    pages = {}
                    for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                        page = projector.event_page(viewer, newest=True)
                        packet = json.dumps(current.packet(viewer, full=True))
                        self.assertEqual(viewer == "pilot:C", json.dumps(hidden.ref) in packet)
                        self.assertNotIn(json.dumps(hidden.ref), json.dumps(page))
                        for token in ("contributor_receipts", *(row[2] for row in partial)):
                            self.assertNotIn(token, packet)
                            self.assertNotIn(token, json.dumps(page))
                        pages[viewer] = page
                    return pages

                before = authoritative_state_hash(game.state)
                pages = views(game)
                with patch.object(crew.PowerTapOccurrence, "publish", interrupt):
                    scenario.rejected_action(self, game.act, "pilot:A", command)
                (tapped, code, signature), = partial
                self.assertEqual((True, "cost." + kind, 64), (tapped, code, len(signature)))
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual(pages, views(game))
                self.assertFalse(game.state.cards[pilot.object_id].tapped)
                self.assertFalse(game.state.stack)
                self.assertFalse(any(e.code == code for e in game.state.events))
                restored = self.replay(game, load=True)
                assert_standard_event_pages(self, game, restored, views(restored))
                scenario.accepted_action(self, game.act, "pilot:A", command)
                event, = [e for e in game.state.events if e.code == code]
                self.assertEqual([signature], list(event.details["contributor_receipts"]))
                activation, grant = game.state.stack
                self.assertEqual(("activated_ability", pilot.object_id), (activation.kind, grant.source_object_id))
                program = game.engine.semantics.get(grant.semantic_key)
                minimum = shapes.contributor_bonus_runtime_dependencies
                required = minimum(program)

                def check_minimum():
                    self.assertCountEqual(program.capability_dependencies, minimum(program),
                                          "payment supplier missing")

                check_minimum()
                owner = "activation." + kind + ".fixed_power"
                self.assertIn(owner, required)
                derive = shapes.contributor_bonus_dependencies

                def omit(**kwargs):
                    return tuple(key for key in derive(**kwargs) if key != owner)

                with patch.object(shapes, "contributor_bonus_dependencies", omit):
                    self.assertEqual(tuple(key for key in required if key != owner), minimum(program))
                    with self.assertRaisesRegex(AssertionError, "payment supplier missing"):
                        check_minimum()
                self.assertEqual(required, minimum(program))
                mutant = self.replay(game, load=True)
                views(game)
                assert_standard_event_pages(self, game, mutant, views(mutant))

                def grants(current):
                    return tuple("flying" in current.engine._combat_keywords(current.state.cards[c.object_id])
                                 for c in (paid, other))

                def check(current):
                    self.assertTrue(current.state.cards[pilot.object_id].tapped)
                    self.assertEqual((True, False), grants(current), "grant followed unpaid twin")

                self.assertEqual((False, False), grants(game))
                self.assertIsNone(self.resolve(game))
                check(game)
                restored = self.replay(game, load=True)
                check(restored)
                views(game)
                assert_standard_event_pages(self, game, restored, views(restored))
                recipient = crew.validated_power_cost_recipient

                def redirect(host, item):
                    self.assertEqual(paid.ref, recipient(host, item)["reference"])
                    return {"reference": other.ref, "logical_object_id": other.logical_object_id}

                with patch.object(crew, "validated_power_cost_recipient", side_effect=redirect) as redirected:
                    self.assertIsNone(self.resolve(mutant))
                    redirected.assert_called()
                self.assertEqual((False, True), grants(mutant))
                with self.assertRaisesRegex(AssertionError, "grant followed unpaid twin"):
                    check(mutant)

    def test_power_cost_reference_rejects_swapped_permanent_payer_and_unrelated_taps(self):
        from copy import deepcopy
        from quorune.event_counter_reference import POWER_COST_PERMANENT, resolve_sealed_event_object_value
        from quorune.errors import GameRuleError
        from quorune.saddle import SaddlePayment

        for kind, name in (("crew", "Cultivator's Caravan"), ("saddle", "Brightfield Glider")):
            with self.subTest(kind=kind):
                game = self.session(702122622 + (kind == "saddle"))
                paid = self.add(game.engine, name)
                other = self.add(game.engine, name, ref="also-eligible")
                pilot = self.add(game.engine, "Canyon Vaulter")
                bystander = self.add(game.engine, "Generic Bound Body")
                scenario.prepare_checkpoint(self, game, pilot, paid)
                self._pay_contributors(game, paid, kind, [pilot])
                activation, grant = game.state.stack
                context = grant.context
                receipt = next(e for e in game.state.events if e.event_id == context["power_cost_event_id"])
                self.assertEqual("cost." + kind, receipt.code)
                self.assertEqual(1, len(receipt.details["contributor_receipts"]))
                if kind == "saddle":
                    fact, = SaddlePayment.from_event(receipt)
                    self.assertEqual((paid.ref, pilot.ref), (fact.source_ref, fact.payer_ref))
                    for bad in (None, [], [True], ["not-a-receipt"], ["f" * 64, "e" * 64]):
                        with self.assertRaises(GameRuleError):
                            SaddlePayment.from_event(replace(deepcopy(receipt), details={
                                **receipt.details, "contributor_receipts": bad,
                            }))
                def recipient(item):
                    return resolve_sealed_event_object_value(game.engine, item, POWER_COST_PERMANENT)

                self.assertEqual((True, paid.ref), recipient(grant))
                before = authoritative_state_hash(game.state)
                for changes in (
                    {"power_cost_permanent": {"reference": other.ref, "logical_object_id": other.logical_object_id}},
                    {"power_cost_permanent": {"reference": paid.ref, "logical_object_id": other.logical_object_id}},
                    {"card_object_identity": bystander.logical_object_id},
                    {"source_logical_object_id": bystander.logical_object_id},
                    {"card": bystander.ref},
                    {"card_object_id": bystander.object_id},
                    {"power_cost_event_id": True},
                    {"power_cost_event_id": receipt.event_id + 1},
                    {"power_cost_kind": "saddle" if kind == "crew" else "crew"},
                    {"power_cost_kind": "tap"},
                    {"power_cost_actor": "B"},
                    {"controller": "B", "main_phase_power_cost": False},
                    {"main_phase_power_cost": False},
                ):
                    with self.assertRaises(ValueError):
                        recipient(replace(grant, context={**context, **changes}))
                for key in ("power_cost_kind", "card_object_identity", "power_cost_event_id", "power_cost_permanent"):
                    with self.assertRaises(ValueError):
                        recipient(replace(grant, context={k: v for k, v in context.items() if k != key}))
                with self.assertRaises(ValueError):
                    recipient(replace(grant, source_object_id=bystander.object_id, context={
                        **context, "card": bystander.ref, "card_object_id": bystander.object_id,
                        "card_object_identity": bystander.logical_object_id,
                    }))
                with self.assertRaises(ValueError):
                    recipient(replace(activation, context=context, source_object_id=pilot.object_id))
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertIsNone(self.resolve(game))
                self.assertIn("flying", game.engine._combat_keywords(game.state.cards[paid.object_id]))
                self.assertNotIn("flying", game.engine._combat_keywords(game.state.cards[other.object_id]))
                self.replay(game, load=True)

    def test_saddle_grant_cannot_follow_a_returned_mount(self):
        game = self.session(702122613)
        mount = self.add(game.engine, "Brightfield Glider")
        payer = self.add(game.engine, "Reckless Velocitaur")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        old = mount.logical_object_id
        scenario.prepare_checkpoint(self, game, mount, payer, mana={"W": 1})
        self._pay_contributors(game, mount, "saddle", [payer])
        self.assertEqual(2, len(game.state.stack))
        self.cast(game, "A", blink, [mount.ref])
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[mount.object_id]
        self.assertNotEqual(old, returned.logical_object_id)
        self.assertEqual("battlefield", returned.zone)
        self.assertFalse(is_saddled(returned))
        self.assertEqual(1, game.engine._numeric_stat(returned.object_id, "power"))
        self.assertNotIn("trample", game.engine._combat_keywords(returned))
        self.replay(game, load=True)

    def test_untapped_contributor_can_pay_again_without_redirecting_the_first_grant(self):
        game = self.session(702122614)
        first = self.add(game.engine, "Cultivator's Caravan")
        second = self.add(game.engine, "Cultivator's Caravan", ref="other-vehicle")
        payer = self.add(game.engine, "Gearshift Ace")
        helper = self.add(game.engine, "Generic Bound Body")
        growth = self.add(game.engine, "Generic Bound Growth", zone="hand")
        scenario.prepare_checkpoint(self, game, first, payer, mana={"G": 1})
        self._pay_contributors(game, first, "crew", [payer, helper])
        self.cast(game, "A", growth, [payer.ref])
        self.until(game, lambda s: len(s.state.stack) == 2 and s.state.priority_player == "A")
        self.assertFalse(game.state.cards[payer.object_id].tapped)
        self._pay_contributors(game, second, "crew", [payer])
        self.assertEqual(4, len(game.state.stack))
        self.assertEqual([first.ref, second.ref], [row.context["power_cost_permanent"]["reference"]
                         for row in game.state.stack if row.source_object_id == payer.object_id])
        self.until(game, lambda s: len(s.state.stack) == 2)
        self.assertIn("first strike", game.engine._combat_keywords(game.state.cards[second.object_id]))
        self.assertNotIn("first strike", game.engine._combat_keywords(game.state.cards[first.object_id]))
        self.assertIsNone(self.resolve(game))
        self.assertIn("first strike", game.engine._combat_keywords(game.state.cards[first.object_id]))
        self.replay(game, load=True)

    def test_contributor_crew_uses_original_shared_main_phase_and_paid_identity(self):
        from quorune.crew import validated_power_cost_recipient
        from quorune.rules.team_combat import TeamCombat

        for profile, opposing in (("two_headed_giant", "B"), ("archenemy", "D")):
            for active in ("A", opposing):
                with self.subTest(profile=profile, active=active):
                    game = self.session(702122640)
                    engine = game.engine
                    vehicle = self.add(engine, "Cultivator's Caravan", seat="C")
                    pilot = self.add(engine, "Canyon Vaulter", seat="C")
                    game.state.config.format_name = profile
                    if profile == "two_headed_giant":
                        game.state.config.giant_teams = dict(zip("ABCD", "xyxy"))
                    else:
                        game.state.config.archenemy_seat = "D"
                    scenario.prepare_checkpoint(self, game, pilot, vehicle, actor="A", active=active)
                    self.assertIn("C", game.state.pending_decision.actors)
                    self.assertEqual(active == "A", "C" in TeamCombat.turn_members(game.state, active))
                    actions = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer, = [a for a in actions if a["id"].startswith(f"activate:{vehicle.ref}:")
                              and any(c["k"] == "crew" for c in a.get("cost_summary", {}).get("choose_cost", ()))]
                    scenario.accepted_action(self, game.act, "pilot:C", {
                        "action_id": offer["id"], "cost_cards": [pilot.ref],
                    })
                    self.assertTrue(game.state.cards[pilot.object_id].tapped)
                    activation, *grants = game.state.stack
                    self.assertEqual(("C", vehicle.object_id), (activation.controller, activation.source_object_id))
                    self.assertEqual(int(active == "A"), len(grants))
                    if grants:
                        grant, = grants
                        facts = grant.context
                        self.assertEqual(("A", "C", "C", "C", pilot.object_id), (
                            facts["active_player"], facts["power_cost_actor"], facts["controller"],
                            grant.controller, grant.source_object_id,
                        ))
                        self.assertIs(facts["main_phase_power_cost"], True)
                        expected = {"reference": vehicle.ref, "logical_object_id": vehicle.logical_object_id}
                        self.assertEqual(expected, validated_power_cost_recipient(engine, grant))
                        for change in ({"main_phase_power_cost": False}, {"main_phase_power_cost": 1},
                                       {"controller": "A"}, {"power_cost_actor": "A"}):
                            with self.assertRaises(ValueError):
                                validated_power_cost_recipient(engine, replace(grant, context={**facts, **change}))
                        # A copy can outlive the original contributor's controller.
                        # The copy still refers to the original turn and payment.
                        if profile == "archenemy":
                            from copy import deepcopy
                            departed = deepcopy(game.state)
                            departed.players["C"].in_game = False
                            self.assertNotIn("C", TeamCombat.turn_members(departed, "A"))
                            copy = replace(grant, controller="B", kind="triggered_ability_copy",
                                           context={**facts, "copied_from_stack": grant.ref})
                            self.assertEqual(expected, validated_power_cost_recipient(
                                SimpleNamespace(state=departed, semantics=engine.semantics), copy,
                            ))
                    self.assertIsNone(self.resolve(game))
                    live = game.state.cards[vehicle.object_id]
                    self.assertIn("creature", engine._type_parts(engine._effective_card_data(live)["type_line"])[0])
                    self.assertEqual(active == "A", "flying" in engine._combat_keywords(live))

    def test_shared_power_cost_snapshot_uses_current_controller_and_rejects_false_windows(self):
        from quorune.crew import PowerTapOccurrence, _power_cost_main_phase_members, prepare_crew_cost

        game = self.session(702122641)
        vehicle = self.add(game.engine, "Cultivator's Caravan")
        pilot = self.add(game.engine, "Canyon Vaulter")
        plan = prepare_crew_cost(game.engine, seat="A", source=vehicle, threshold=3,
                                 response={"cost_cards": [pilot.ref]})
        state = game.state
        state.config.format_name = "archenemy_commander"
        state.config.archenemy_seat = "D"
        state.active_player = "A"
        for phase in ("precombat_main", "postcombat_main"):
            state.phase = phase
            self.assertEqual(frozenset("ABC"), _power_cost_main_phase_members(state))
        # Isolate the identity projection after tap-driven control synchronization.
        payment = PowerTapOccurrence(plan, vehicle.ref, 1, _power_cost_main_phase_members(state))
        for seat in ("C", "D"):
            current = replace(pilot, controller=seat, tapped=True)
            view = SimpleNamespace(cards={pilot.object_id: current})
            facts = payment.context_for(current, view)
            self.assertEqual("A", facts["power_cost_actor"])
            self.assertIs(facts["main_phase_power_cost"], seat == "C")
        state.players["A"].in_game = False
        self.assertEqual(frozenset("BC"), _power_cost_main_phase_members(state))
        state.phase = "combat"
        self.assertFalse(_power_cost_main_phase_members(state))
        state.phase = "precombat_main"
        for bad in ("unknown", None):
            state.active_player = bad
            self.assertFalse(_power_cost_main_phase_members(state))

    def test_main_phase_contributors_exclude_opposing_turn_and_own_combat(self):
        for window in ("opposing_main", "own_combat", "second_main"):
            with self.subTest(window=window):
                game = self.session(702122615)
                vehicle = self.add(game.engine, "Cultivator's Caravan")
                vaulter = self.add(game.engine, "Canyon Vaulter")
                ordinary = self.add(game.engine, "Speedway Fanatic")
                scenario.prepare_checkpoint(self, game, vehicle, vaulter, ordinary,
                                            active="B" if window == "opposing_main" else "A")
                if window != "opposing_main":
                    phase = "combat" if window == "own_combat" else "postcombat_main"
                    self.until(game, lambda s: s.state.phase == phase and s.state.priority_player == "A"
                               and s.state.pending_decision.kind == "priority")
                self._pay_contributors(game, vehicle, "crew", [vaulter, ordinary])
                if window == "second_main":
                    self.assertEqual("trigger.order", game.state.pending_decision.kind)
                    self.until(game, lambda s: len(s.state.stack) == 3)
                else:
                    self.assertEqual([vehicle.object_id, ordinary.object_id], [i.source_object_id for i in game.state.stack])
                self.assertIsNone(self.resolve(game))
                keywords = game.engine._combat_keywords(game.state.cards[vehicle.object_id])
                self.assertIn("haste", keywords)
                self.assertEqual(window == "second_main", "flying" in keywords)
                self.replay(game, load=True)

    def test_contributor_payment_ignores_an_ordinary_tap_and_wrong_cost_subtype(self):
        from quorune.crew import commit_crew_cost, prepare_crew_cost
        from quorune.tap_state import set_permanent_tapped

        game = self.session(702122616)
        engine = game.engine
        source = self.add(engine, "Generic Bound Body")
        payer = self.add(engine, "Canyon Vaulter")
        scenario.prepare_checkpoint(self, game, payer)
        set_permanent_tapped(engine, payer.ref, actor="A", tapped=True, reason="Crew 3 activation cost")
        self.assertFalse(game.state.pending_trigger_batches)
        set_permanent_tapped(engine, payer.ref, actor="A", tapped=False, reason="untap")
        plan = prepare_crew_cost(engine, seat="A", source=source, threshold=3,
                                 response={"cost_cards": [payer.ref]})
        commit_crew_cost(engine, plan)
        self.assertTrue(game.state.cards[payer.object_id].tapped)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(game.state.stack)

    def test_contributor_authority_and_paid_reference_cannot_be_omitted_or_retargeted(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from scripts.update_capability_evidence import discover_tests
        from quorune.rules.crew_capability_shapes import CONTRIBUTOR_BONUS_CAPABILITY, contributor_bonus_runtime_dependencies

        game = self.session(702122617)
        raw, declarations = getattr(self, "registry_inputs", None) or (
            read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"), None)
        discovered = set(discover_tests(ROOT).values())

        def verified(data):
            return build_verified_capability_registry(
                data, declaration_source=declarations, discovered_test_ids=discovered,
            )

        baseline = verified(raw)
        self.assertEqual((self.registry.fingerprint, self.registry.evidence_fingerprint),
                         (baseline.fingerprint, baseline.evidence_fingerprint))
        mutated = deepcopy(raw)
        matching = [r for r in mutated["capabilities"] if r["id"] == CONTRIBUTOR_BONUS_CAPABILITY]
        self.assertEqual(1, len(matching), "Requires an independently reviewed contributor declaration")
        owner, = matching
        self.assertEqual("trusted", owner["status"])
        owner.update(status="blocked", blockers=["Withheld contributor authority"])
        denied = verified(mutated)
        self.assertNotEqual(denied.fingerprint, baseline.fingerprint)
        self.assertNotEqual(denied.evidence_fingerprint, baseline.evidence_fingerprint)
        for title, oid in self._contributors:
            with self.subTest(oracle_id=oid):
                member = self.add(game.engine, title)
                self.assert_closed(game, member)
                program, = [p for p in game.engine.semantics.programs_for_oracle(oid)
                            if CONTRIBUTOR_BONUS_CAPABILITY in p.capability_dependencies]
                self.assertTrue(bind_semantic_program_runtime(
                    program, capability_registry=baseline, profile="commander_review",
                )["strict"])
                denied_closure = denied.closure(program.capability_dependencies, profile="commander_review").to_dict()
                self.assertIn("status:" + CONTRIBUTOR_BONUS_CAPABILITY + ":blocked", denied_closure["blockers"])
                if program.trust_level == "trusted":
                    with self.assertRaisesRegex(ValueError, "trusted unblocked"):
                        replace(program, capability_closure=denied_closure)
                rebound = replace(program, trust_level="provisional", capability_closure=denied_closure)
                report = bind_semantic_program_runtime(rebound, capability_registry=denied, profile="commander_review")
                self.assertFalse(report["strict"])
                self.assertIn("capability:closure_untrusted", report["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", report["blockers"])
                self.assertEqual(denied_closure, report["capability_closure"])
                effect, = program.effects
                for mutant in (replace(program, event="vehicle.crewed"), replace(program, event_condition=None),
                               replace(program, effects=({**effect, "card": "$source.zone_object"},)),
                               replace(program, effects=({**effect, "power": True},))):
                    with self.assertRaises(ValueError):
                        contributor_bonus_runtime_dependencies(mutant)
                    self.assertFalse(bind_semantic_program_runtime(
                        mutant, capability_registry=self.registry, profile="commander_review",
                    )["strict"])

    def test_shared_saddle_partner_first_main_offer_payment_and_occupied_stack(self):
        from quorune.errors import GameRuleError
        from quorune.rules.activation.availability import _activation_main_phase_timing
        from quorune.rules.activation.proposal import validate_activation_window

        for profile in ("two_headed_giant", "archenemy"):
            with self.subTest(profile=profile):
                game = self.session(702122642)
                engine = game.engine
                mount = self.add(engine, "Brightfield Glider", seat="C")
                pilot = self.add(engine, "Reckless Velocitaur", seat="C")
                spare = self.add(engine, "Canyon Vaulter", seat="C")
                foreign = self.add(engine, "Generic Bound Body", seat="A")
                game.state.config.format_name = profile
                if profile == "two_headed_giant":
                    game.state.config.giant_teams = dict(zip("ABCD", "xyxy"))
                else:
                    game.state.config.archenemy_seat = "D"
                scenario.prepare_checkpoint(self, game, mount, pilot, spare, actor="A", active="A")
                self.assertIn("C", game.state.pending_decision.actors)
                ability, = [a for a in engine._activated_abilities(mount) if a.saddle_threshold is not None]
                self.assertEqual(("precombat_main", "main", "A"),
                                 (game.state.phase, game.state.step, game.state.active_player))
                self.assertEqual("payable", engine._ability_availability("C", mount, ability)[0])
                validate_activation_window(engine, "C", mount, ability)
                self.assertFalse(_activation_main_phase_timing(
                    engine, "C", replace(ability, saddle_threshold=None),
                ))

                def partner_offers():
                    legal = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
                    return [a for a in legal if a["id"].startswith(f"activate:{mount.ref}:")]

                offer, = partner_offers()
                choice, = offer["cost_summary"]["choose_cost"]
                self.assertEqual("saddle", choice["k"])
                self.assertIn(pilot.ref, choice["legal_refs"])
                self.assertNotIn(foreign.ref, choice["legal_refs"])
                command = {"action_id": offer["id"], "cost_cards": [pilot.ref]}
                before = authoritative_state_hash(game.state)
                for principal, response in (("pilot:A", command), ("pilot:C", {**command, "cost_cards": [foreign.ref]})):
                    self.assertFalse(game.act(principal, response).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                scenario.accepted_action(self, game.act, "pilot:C", command)
                activation, grant = game.state.stack
                self.assertEqual(("C", "C", "C", "A", "saddle"), (
                    activation.controller, grant.controller, grant.context["power_cost_actor"],
                    grant.context["active_player"], grant.context["power_cost_kind"],
                ))
                self.assertEqual(mount.logical_object_id, grant.context["power_cost_permanent"]["logical_object_id"])
                self.assertTrue(game.state.cards[pilot.object_id].tapped)
                self.assertFalse(game.state.cards[spare.object_id].tapped)
                self.assertFalse(is_saddled(game.state.cards[mount.object_id]))
                self.assertEqual(("unavailable", "sorcery_timing"),
                                 engine._ability_availability("C", game.state.cards[mount.object_id], ability))
                with self.assertRaises(GameRuleError):
                    validate_activation_window(engine, "C", mount, ability)
                if "C" in game.state.pending_decision.actors:
                    self.assertFalse(partner_offers())
                self.assertIsNone(self.resolve(game))
                live = game.state.cards[mount.object_id]
                self.assertTrue(is_saddled(live))
                self.assertEqual((3, 1), tuple(engine._numeric_stat(live.object_id, k) for k in ("power", "toughness")))
                self.assertIn("trample", engine._combat_keywords(live))

    def test_shared_saddle_partner_refuses_opponent_and_premature_windows(self):
        from quorune.errors import GameRuleError
        from quorune.rules.activation.proposal import validate_activation_window

        for profile, opposing in (("two_headed_giant", "B"), ("archenemy", "D")):
            with self.subTest(profile=profile):
                game = self.session(702122643)
                engine = game.engine
                mount = self.add(engine, "Brightfield Glider", seat="C")
                pilot = self.add(engine, "Reckless Velocitaur", seat="C")
                game.state.config.format_name = profile
                if profile == "two_headed_giant":
                    game.state.config.giant_teams = dict(zip("ABCD", "xyxy"))
                else:
                    game.state.config.archenemy_seat = opposing
                scenario.prepare_checkpoint(self, game, mount, pilot, actor="A", active=opposing)
                self.assertIn("C", game.state.pending_decision.actors)
                ability, = [a for a in engine._activated_abilities(mount) if a.saddle_threshold is not None]
                legal = game.packet("pilot:C", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertFalse(any(a["id"].startswith(f"activate:{mount.ref}:") for a in legal))
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:C", {
                    "action_id": f"activate:{mount.ref}:{ability.ability_id}", "cost_cards": [pilot.ref],
                })
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertFalse(game.state.cards[pilot.object_id].tapped)
                self.assertFalse(game.state.stack)
                for active, phase, step in ((opposing, "precombat_main", "main"),
                                            ("A", "beginning", "draw"), ("A", "combat", "beginning_combat")):
                    game.state.active_player, game.state.phase, game.state.step = active, phase, step
                    self.assertEqual(("unavailable", "sorcery_timing"),
                                     engine._ability_availability("C", mount, ability))
                    with self.assertRaises(GameRuleError):
                        validate_activation_window(engine, "C", mount, ability)
                game.state.phase, game.state.step = "postcombat_main", "main"
                self.assertEqual("payable", engine._ability_availability("C", mount, ability)[0])
                validate_activation_window(engine, "C", mount, ability)

    def test_saddle_is_unavailable_on_an_opponents_main_phase(self):
        session, mount, helpers = self.fixture(70217141)
        scenario.prepare_checkpoint(self, session, active="B")
        self.assertEqual("A", session.state.priority_player)
        self.assertFalse(self.offers(session, mount))
        self.assertFalse(any(card.tapped for card in helpers))
        self.assertFalse(is_saddled(mount))

    def test_saddle_copy_values_exclude_the_resolved_designation(self):
        session, mount, helpers = self.fixture(70217142)
        scenario.prepare_checkpoint(self, session)
        original = session.engine._copyable_characteristics(mount)
        action, = self.offers(session, mount)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": action["id"], "cost_cards": [card.ref for card in helpers[:2]],
        })
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[mount.object_id]
        self.assertTrue(is_saddled(current))
        self.assertEqual(original, session.engine._copyable_characteristics(current))
        restored = self.replay(session, load=True)
        restored_mount = restored.state.cards[mount.object_id]
        self.assertTrue(is_saddled(restored_mount))
        self.assertEqual(original, restored.engine._copyable_characteristics(restored_mount))

    def test_saddle_payment_facts_survive_stifle_without_marking_the_mount(self):
        from quorune.saddle import SaddlePayment

        session, mount, helpers = self.fixture(70217143)
        counter = self.add(session.engine, "Stifle", seat="B", zone="hand")
        private = self.add(session.engine, "Generic Bound Body", seat="C",
                           zone="hand", ref="private-saddle-canary")
        opponent = self.add(session.engine, "Generic Bound Body", seat="D",
                            ref="foreign-saddle-helper")
        helpers[-1].tapped = True
        self.prepare(session)
        session.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(session)
        action, = self.offers(session, mount)
        chosen = [card.ref for card in helpers[:2]]

        def payments(game):
            return tuple(fact for event in game.state.events
                         for fact in SaddlePayment.from_event(event))

        before = authoritative_state_hash(session.state)
        for extra in (helpers[-1], mount, private, opponent):
            rejected = scenario.rejected_action_without_message(self, session.act, "pilot:A", {
                "action_id": action["id"], "cost_cards": [*chosen, extra.ref],
            })
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertEqual((), payments(session))
        accepted = session.act("pilot:A", {"action_id": action["id"], "cost_cards": chosen})
        self.assertTrue(accepted.ok, accepted.summary)
        facts = payments(session)
        self.assertEqual([("A", mount.ref, ref) for ref in chosen],
                         [(fact.actor, fact.source_ref, fact.payer_ref) for fact in facts])
        self.assertEqual(facts[0].event_id, facts[1].event_id)
        self.assertFalse(is_saddled(session.state.cards[mount.object_id]))
        for seat in "ABD":
            self.assertNotIn(private.ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        self.cast(session, "B", counter, (session.state.stack[-1].ref,))
        self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.stack)
        self.assertFalse(is_saddled(session.state.cards[mount.object_id]))
        self.assertTrue(all(session.state.cards[card.object_id].tapped for card in helpers[:2]))
        self.assertEqual(facts, payments(session))
        restored = self.replay(session, load=True)
        self.assertEqual(facts, payments(restored))
        for seat in "ABD":
            for card in helpers[:2]:
                shown = restored.projector._obj(restored.state.cards[card.object_id], f"pilot:{seat}")
                self.assertEqual(1, shown["saddle_payments_this_turn"])
                self.assertNotIn(card.logical_object_id, json.dumps(shown))

    def test_saddle_cost_event_is_the_only_source_of_saddling_occurrences(self):
        from quorune.errors import GameRuleError
        from quorune.model import Event
        from quorune.saddle import SaddlePayment

        cost = Event(event_id=5, revision=1, turn_sequence=1, active_player="A",
                     phase="precombat_main", step="main", actor="A", code="cost.saddle",
                     summary="", details={"source": "mount", "objects": ["z", "a"],
                                          "threshold": 3, "total_power": 3},
                     changed_objects=["one", "two"])
        self.assertEqual((SaddlePayment(5, "A", "mount", "z"), SaddlePayment(5, "A", "mount", "a")),
                         SaddlePayment.from_event(cost))
        from quorune.card_inspection_projection import CardInspectionProjection
        reader = CardInspectionProjection()
        reader.state = SimpleNamespace(turn_sequence=1, events=[cost], players={"A": None})
        payer = SimpleNamespace(object_id="one", ref="z")
        reader._event_visible = lambda event, principal: False
        self.assertEqual(0, reader._public_saddle_payments(payer))
        reader._event_visible = lambda event, principal: principal == "spectator"
        self.assertEqual(1, reader._public_saddle_payments(payer))
        reader.state.events.append(replace(cost, event_id=6))
        self.assertEqual(2, reader._public_saddle_payments(payer))
        reader.state.events.append(replace(cost, event_id=7, code="zone.move"))
        self.assertEqual(0, reader._public_saddle_payments(payer))
        for code in ("cost.crew", "permanent.tap", "permanent.saddled", "stack.counter"):
            with self.subTest(code=code):
                self.assertEqual((), SaddlePayment.from_event(replace(cost, code=code)))
        for invalid in ({"objects": ["z", "z"]}, {"objects": ["mount", "a"]},
                        {"objects": ["z"]}, {"total_power": 2}, {"threshold": True}):
            with self.subTest(invalid=invalid), self.assertRaises(GameRuleError):
                SaddlePayment.from_event(replace(cost, details={**cost.details, **invalid}))

    def test_saddle_stale_late_payer_rejects_the_whole_plan(self):
        from quorune.crew import CrewAbilityError, commit_crew_cost, prepare_crew_cost

        session, mount, helpers = self.fixture(70217144)
        self.prepare(session)
        plan = prepare_crew_cost(session.engine, seat="A", source=mount, threshold=3,
                                 response={"cost_cards": [card.ref for card in helpers[:2]]},
                                 kind="saddle")
        helpers[1].zone_change_counter += 1
        before = authoritative_state_hash(session.state)
        with self.assertRaises(CrewAbilityError):
            commit_crew_cost(session.engine, plan)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(helpers[0].tapped)
        self.assertFalse(any(event.code == "cost.saddle" for event in session.state.events))

    def test_saddle_payment_display_ends_on_payer_departure(self):
        session, mount, helpers = self.fixture(70217145)
        blink = self.add(session.engine, "Cloudshift", zone="hand")
        scenario.prepare_checkpoint(self, session, mana={"W": 1})
        action, = self.offers(session, mount)
        paid = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": action["id"], "cost_cards": [card.ref for card in helpers[:2]],
        })
        self.assertIsNone(self.resolve(session))
        self.assertTrue(is_saddled(session.state.cards[mount.object_id]))

        def counts():
            return [session.projector._obj(session.state.cards[card.object_id], "pilot:D")
                    .get("saddle_payments_this_turn") for card in helpers]

        self.assertEqual([1, 1, None, None], counts())
        original = session.state.cards[helpers[0].object_id].logical_object_id
        self.cast(session, "A", blink, [helpers[0].ref])
        self.assertIsNone(self.resolve(session))
        self.assertNotEqual(original, session.state.cards[helpers[0].object_id].logical_object_id)
        self.assertTrue(is_saddled(session.state.cards[mount.object_id]))
        self.assertEqual([None, 1, None, None], counts())
        self.until(session, lambda game: game.state.active_player == "B" and game.state.step == "upkeep")
        self.assertNotIn("saddle_payments_this_turn", json.dumps(session.packet("pilot:D", full=True)))
        self.replay(session, load=True)

    def test_actual_saddle_pays_signed_power_and_seals_attack_before_cleanup(self):
        session, mount, helpers = self.fixture(70217101)
        engine = session.engine
        unsaddled = self.add(engine, "Dracosaur Auxiliary")
        unsaddled.acquired_control_turn_count = -1
        negative = crew_actions.OrdinaryCrewRuntimeTests.creature(engine, "A", "Negative saddle helper", -2)
        scenario.prepare_checkpoint(self, session, unsaddled)
        action, = self.offers(session, mount)
        self.assertEqual({"k": "saddle", "z": "battlefield", "minimum": 1, "minimum_total_power": 3,
            "legal_refs": [card.ref for card in (*helpers, unsaddled, negative)]}, action["cost_summary"]["choose_cost"][0])
        chosen = [card.ref for card in helpers[:2]]
        before = authoritative_state_hash(session.state)
        for seat, refs in (("D", chosen), ("A", chosen[:1]), ("A", [chosen[0], chosen[0]]),
                           ("A", [mount.ref, chosen[0]]), ("A", [*chosen, negative.ref])):
            rejected = session.act(f"pilot:{seat}", {"action_id": action["id"], "cost_cards": refs})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        accepted = session.act("pilot:A", {"action_id": action["id"], "cost_cards": chosen})
        self.assertTrue(accepted.ok, accepted.summary)
        cost = session.state.stack[-1].context["saddle"]
        self.assertEqual((3, 4, chosen), (cost["threshold"], cost["total_power"],
            [row["object_ref"] for row in cost["saddled_by"]]))
        self.assertTrue(all(engine.state.cards[card.object_id].tapped for card in helpers[:2]))
        self.assertFalse(is_saddled(engine.state.cards[mount.object_id]))
        self.assertFalse(self.offers(session, mount))
        session = self.replay(session, load=True)
        engine = session.engine
        self.assertIsNone(self.resolve(session))
        self.assertTrue(is_saddled(engine.state.cards[mount.object_id]))
        self.assertIn('"saddled": true', json.dumps(session.packet("pilot:D", full=True)))
        self.assertEqual(1, len(self.offers(session, mount)))  # Another payment is legal.
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        result = session.act("pilot:A", {"action_id": "attack", "attackers": {mount.ref: "B", unsaddled.ref: "C"}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        glider = engine.state.cards[mount.object_id]
        printed = self.db.lookup("Brightfield Glider", fuzzy=False)
        self.assertEqual((int(printed.power) + 1, int(printed.toughness) + 2),
            (engine._numeric_stat(glider.object_id, "power"), engine._numeric_stat(glider.object_id, "toughness")))
        self.assertIn("flying", engine._combat_keywords(glider))
        self.until(session, lambda game: game.state.active_player == "B" and game.state.step == "upkeep")
        self.assertFalse(is_saddled(engine.state.cards[mount.object_id]))
        self.assertEqual(int(printed.power), engine._numeric_stat(glider.object_id, "power"))
        self.replay(session, load=True)

    def test_saddle_result_leaves_the_returned_incarnation_unsaddled(self):
        session, mount, helpers = self.fixture(70217102)
        blink = self.add(session.engine, "Cloudshift", zone="hand")
        scenario.prepare_checkpoint(self, session, blink, mana={"W": 1})
        action, = self.offers(session, mount)
        result = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [card.ref for card in helpers[:2]]})
        self.assertTrue(result.ok, result.summary)
        original = mount.logical_object_id
        self.cast(session, "A", blink, [mount.ref])
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[mount.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertFalse(is_saddled(returned))
        self.assertTrue(all(session.state.cards[card.object_id].tapped for card in helpers[:2]))
        self.replay(session, load=True)

    def test_saddled_attack_trigger_uses_declared_fact_after_source_returns(self):
        session, mount, helpers = self.fixture(70217103, name="Dracosaur Auxiliary")
        blink = self.add(session.engine, "Cloudshift", zone="hand")
        self.add(session.engine, "Generic Bound Plains", ref="combat-blink-mana")
        scenario.prepare_checkpoint(self, session)
        action, = self.offers(session, mount)
        result = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [card.ref for card in helpers[:2]]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        result = session.act("pilot:A", {"action_id": "attack", "attackers": {mount.ref: "B"}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        self.assertIsNone(session.packet("pilot:D", full=True)["decision"])
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": ["D"]})
        original = mount.logical_object_id
        life = session.state.players["D"].life
        self.cast(session, "A", blink, [mount.ref])
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[mount.object_id]
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertFalse(is_saddled(returned))
        self.assertEqual(life - 2, session.state.players["D"].life)
        self.replay(session, load=True)

    def test_printed_and_created_pilots_pay_crew_and_saddle(self):
        session = self.session(70217104)
        engine = session.engine
        mount = self.add(engine, "Brightfield Glider")
        vehicle = self.add(engine, "Cultivator's Caravan")
        pilot = self.add(engine, "Deathless Pilot")
        crew_only = self.add(engine, "Hotshot Mechanic")
        roads = self.add(engine, "Country Roads")
        for card in (mount, vehicle, pilot, crew_only, roads):
            self.assert_closed(session, card)

        def contributions(source, kind):
            return {candidate.object_ref: candidate.power
                for candidate in crew_candidates(engine, "A", source, kind=kind)}

        for source, kind, unqualified_type in (
            (mount, "saddle", "Creature — Possum"),
            (vehicle, "crew", "Artifact"),
        ):
            self.assertEqual(4, contributions(source, kind)[pilot.ref])
            source.annotations["copy_overrides"] = {"type_line": unqualified_type}
            self.assertEqual(2, contributions(source, kind)[pilot.ref])
            del source.annotations["copy_overrides"]
        self.assertEqual(2, contributions(mount, "saddle")[crew_only.ref])
        self.assertEqual(4, contributions(vehicle, "crew")[crew_only.ref])
        scenario.prepare_checkpoint(self, session, mana={"C": 1, "W": 1})

        def power_action(source, kind):
            return next(row for row in self.offers(session, source)
                if any(choice["k"] == kind for choice in row.get("cost_summary", {}).get("choose_cost", ())))

        crew = power_action(vehicle, "crew")
        result = session.act("pilot:A", {"action_id": crew["id"], "cost_cards": [pilot.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(4, session.state.stack[-1].context["crew"]["total_power"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, engine._numeric_stat(pilot.object_id, "power"))

        maker = next(ability for ability in engine._activated_abilities(roads) if ability.sacrifice_source)
        offered = next(row for row in self.offers(session, roads) if row["id"] == f"activate:{roads.ref}:{maker.ability_id}")
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertEqual("graveyard", session.state.cards[roads.object_id].zone)
        self.assertIsNone(self.resolve(session))
        token, = [card for card in session.state.cards.values() if card.is_token and card.controller == "A"
            and "pilot" in engine._type_parts(engine._effective_card_data(card)["type_line"])[1]]
        self.assertEqual(1, engine._numeric_stat(token.object_id, "power"))
        self.assertEqual(3, contributions(vehicle, "crew")[token.ref])
        self.assertEqual(3, contributions(mount, "saddle")[token.ref])
        saddle = power_action(mount, "saddle")
        self.assertIsNone(session.packet("pilot:D", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        for seat, rejected_ref in (("D", token.ref), ("A", crew_only.ref), ("A", pilot.ref)):
            result = session.act(f"pilot:{seat}", {"action_id": saddle["id"], "cost_cards": [rejected_ref]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": saddle["id"], "cost_cards": [token.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(3, session.state.stack[-1].context["saddle"]["total_power"])
        self.assertIsNone(self.resolve(session))
        self.assertTrue(is_saddled(session.state.cards[mount.object_id]))
        self.assertEqual(1, engine._numeric_stat(token.object_id, "power"))
        self.replay(session, load=True)

    def test_printed_toughness_pays_only_the_nominated_crew_or_saddle_cost(self):
        for kind, payer_name in (("crew", "Giant Ox"), ("saddle", "Interface Ace")):
            with self.subTest(kind=kind):
                session = self.session(702171400 + len(kind))
                engine = session.engine
                vehicle = self.add(engine, "Cultivator's Caravan")
                mount = self.add(engine, "Brightfield Glider")
                payer = self.add(engine, payer_name)
                other = self.add(engine, "Giant Ox" if payer_name != "Giant Ox" else "Hotshot Mechanic")
                foreign = self.add(engine, "Interface Ace", seat="B", ref="opposite-interface")
                for card in (payer, other, vehicle, mount):
                    self.assert_closed(session, card)
                source = vehicle if kind == "crew" else mount
                actual = engine._numeric_stat(payer.object_id, "power")
                toughness = engine._numeric_stat(payer.object_id, "toughness")
                self.assertNotEqual(actual, toughness)
                candidates = {row.ref: row.power for row in crew_candidates(engine, "A", source, kind=kind)}
                self.assertEqual(toughness, candidates[payer.ref])
                self.assertNotIn(foreign.ref, candidates)
                if kind == "saddle":
                    self.assertEqual(0, candidates[other.ref])
                scenario.prepare_checkpoint(self, session)
                action = next(row for row in self.offers(session, source)
                              if any(item["k"] == kind for item in row.get("cost_summary", {}).get("choose_cost", ())))
                response = {"action_id": action["id"], "cost_cards": [payer.ref]}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:B", response).ok)
                self.assertFalse(session.act("pilot:A", {**response, "cost_cards": [foreign.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = scenario.accepted_action(self, session.act, "pilot:A", response)
                paid, = [item for item in session.state.stack
                         if item.kind == "activated_ability" and item.source_object_id == source.object_id]
                self.assertEqual(toughness, paid.context[kind]["total_power"])
                self.assertTrue(session.state.cards[payer.object_id].tapped)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(actual, engine._numeric_stat(payer.object_id, "power"))
                self.assertEqual(kind != "saddle", session.state.cards[payer.object_id].tapped)
                self.replay(session, load=True)

    def test_native_vehicle_animation_keeps_vehicle_stats_and_target_scope_and_replays(self):
        for index, name in enumerate(("Mech Hangar", "Peacewalker Colossus")):
            with self.subTest(name=name):
                session = self.session(702122420 + index)
                engine = session.engine
                source = self.add(engine, name)
                owner = "B" if name == "Mech Hangar" else "A"
                vehicle = self.add(engine, "Cultivator's Caravan", seat=owner)
                creature = self.add(engine, "Hotshot Mechanic")
                for card in (source, vehicle, creature):
                    self.assert_closed(session, card)
                scenario.prepare_checkpoint(self, session, mana={"C": 3, "W": 1})
                action = next(row for row in self.offers(session, source) if row.get("target_schema"))
                request = {"action_id": action["id"], "targets": [vehicle.ref], "pay": "auto"}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:B", request).ok)
                self.assertFalse(session.act("pilot:A", {**request, "targets": [creature.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertNotIn("creature", engine._type_parts(engine._effective_card_data(vehicle)["type_line"])[0])
                accepted = scenario.accepted_action(self, session.act, "pilot:A", request)
                self.assertIsNone(self.resolve(session))
                kinds, subtypes, _ = engine._type_parts(engine._effective_card_data(vehicle)["type_line"])
                self.assertEqual({"artifact", "creature"}, kinds)
                self.assertIn("vehicle", subtypes)
                self.assertEqual((5, 5), tuple(engine._numeric_stat(vehicle.object_id, stat)
                                               for stat in ("power", "toughness")))
                self.replay(session, load=True)

    def test_new_vehicle_owners_withdraw_exactness_and_reject_forged_bindings(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.crew_capability_shapes import VEHICLE_ANIMATION_CAPABILITY

        session = self.session(702122430)
        interface = self.add(session.engine, "Interface Ace")
        hangar = self.add(session.engine, "Mech Hangar")
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for card, binder in ((interface, "crew_toughness_handler"), (hangar, "targeted_vehicle_animation_template")):
            record = self.db.by_oracle_id(card.oracle_id)
            self.assertEqual("exact", compile_oracle_card(record, **args).status)
            with patch("quorune.compiler.crew_nodes." + binder, return_value=None):
                self.assertNotEqual("exact", compile_oracle_card(record, **args).status)
        for name, owner in (
            ("Ironsoul Enforcer", "quorune.compiler.qualified_attack_batches.controlled_commander_solo_attack_spec"),
            ("Arcum Dagsson", "quorune.compiler.bound_effect_programs._target_controller_search_program"),
        ):
            record = self.db.lookup(name, fuzzy=False)
            self.assertEqual("exact", compile_oracle_card(record, **args).status)
            with patch(owner, return_value=None):
                self.assertNotEqual("exact", compile_oracle_card(record, **args).status)
        lita = self.db.lookup("Lita, Mechanical Engineer", fuzzy=False)
        self.assertEqual("exact", compile_oracle_card(lita, **args).status)
        with patch("quorune.compiler.typed_token_ability_nodes._VEHICLE_TOKEN") as omitted:
            omitted.search.return_value = None
            self.assertNotEqual("exact", compile_oracle_card(lita, **args).status)
        program, = [row for row in session.engine.semantics.programs_for_oracle(hangar.oracle_id)
                    if VEHICLE_ANIMATION_CAPABILITY in row.capability_dependencies]
        wrong = replace(program, target_schema={**program.target_schema, "subtypes_any": ["mount"]})
        self.assertFalse(bind_semantic_program_runtime(
            wrong, capability_registry=self.registry, profile="commander_review",
        )["strict"])

    def test_mobilizer_observes_crew_resolution_after_other_vehicle_animation(self):
        session = self.session(70122321)
        engine = session.engine
        mech = self.add(engine, "Mobilizer Mech")
        animation = self.add(engine, "Mech Hangar")
        pilot = self.add(engine, "Hotshot Mechanic")
        recipient = self.add(engine, "Cultivator's Caravan")
        for card in (mech, animation, pilot, recipient):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 3})
        animate = next(row for row in self.offers(session, animation) if row.get("target_schema"))
        result = session.act("pilot:A", {"action_id": animate["id"], "targets": [mech.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertIn("creature", engine._type_parts(engine._effective_card_data(mech)["type_line"])[0])
        self.assertNotIn("creature", engine._type_parts(engine._effective_card_data(recipient)["type_line"])[0])

        crew = next(row for row in self.offers(session, mech)
                    if any(choice["k"] == "crew" for choice in row.get("cost_summary", {}).get("choose_cost", ())))
        result = session.act("pilot:A", {"action_id": crew["id"], "cost_cards": [pilot.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["activated_ability"], [item.kind for item in session.state.stack])
        choice = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (choice.kind, choice.actors))
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        command = {"action_id": "choose", "targets": [recipient.ref]}
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertFalse(session.act("pilot:A", {**command, "targets": [mech.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        outcome = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertIsNone(self.resolve(session))
        engine = session.engine
        self.assertIn("creature", engine._type_parts(engine._effective_card_data(recipient)["type_line"])[0])
        self.replay(session, load=True)

    def test_reaver_titan_uses_the_inclusive_mana_value_protection_source(self):
        from quorune.protection import ProtectionSource, ProtectionVerdict, protection_verdict

        session = self.session(702164321)
        engine = session.engine
        source = self.add(engine, "Reaver Titan")
        other = self.add(engine, "Cultivator's Caravan")
        cheap = self.add(engine, "Disenchant", seat="B", zone="hand")
        higher = self.add(engine, "Demolish", seat="B", zone="hand")
        for card in (source, other, cheap, higher):
            self.assert_closed(session, card)
        target = engine._effective_card_data(source)
        for value, expected in ((0, ProtectionVerdict.BLOCKED), (3, ProtectionVerdict.BLOCKED),
                                (4, ProtectionVerdict.ALLOWED), (None, ProtectionVerdict.UNRESOLVED)):
            self.assertEqual(expected, protection_verdict(target, ProtectionSource(mana_value=value)))
        scenario.prepare_checkpoint(self, session, actor="B", active="B", mana={"C": 5, "R": 1, "W": 1})
        rows = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in rows if row["id"] == f"cast:{cheap.ref}")
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", {"action_id": action["id"], "targets": [source.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.cast(session, "B", higher, [source.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_ironsoul_returns_an_owned_artifact_for_a_solo_commander_and_not_a_group(self):
        for alone in (True, False):
            with self.subTest(alone=alone):
                session = self.session(50850352 + alone)
                engine = session.engine
                source = self.add(engine, "Ironsoul Enforcer")
                target = self.add(engine, "Cultivator's Caravan", zone="graveyard")
                foreign = self.add(engine, "Cultivator's Caravan", seat="B", zone="graveyard", ref="foreign-artifact")
                commander = next(card for card in session.state.cards.values() if card.is_commander and card.owner == "A")
                engine.move_card(commander.object_id, "battlefield", log=False)
                commander = session.state.cards[commander.object_id]
                commander.acquired_control_turn_count = -1
                source.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, session, source)
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                attackers = {commander.ref: "B"}
                if not alone:
                    attackers[source.ref] = "C"
                accepted = session.act("pilot:A", {"action_id": "attack", "attackers": attackers})
                self.assertTrue(accepted.ok, accepted.summary)
                if alone:
                    decision = session.state.pending_decision
                    self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
                    before = authoritative_state_hash(session.state)
                    invalid = session.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]})
                    self.assertFalse(invalid.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    self.assertTrue(session.act("pilot:A", {"action_id": "choose", "targets": [target.ref]}).ok)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
                else:
                    self.assertFalse(any(item.source_object_id == source.object_id for item in session.state.stack))
                    self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
                self.replay(session, load=True)

    def test_arcum_seals_the_target_controller_for_the_private_artifact_search(self):
        session = self.session(70117408)
        engine = session.engine
        source = self.add(engine, "Arcum Dagsson")
        source.acquired_control_turn_count = -1
        target = self.add(engine, "Phyrexian Walker", seat="B", ref="arcum-artifact-creature")
        wanted = self.add(engine, "Cultivator's Caravan", seat="B", zone="library", ref="arcum-search-artifact")
        excluded = self.add(engine, "Phyrexian Walker", seat="B", zone="library", ref="arcum-search-excluded")
        for card in (source, target, wanted, excluded):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session)
        offer, = self.offers(session, source)
        accepted = session.act("pilot:A", {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        search = self.resolve(session)
        self.assertEqual(("semantic.search", ["B"]), (search.kind, search.actors))
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        before = authoritative_state_hash(session.state)
        foreign = {"action_id": "choose", "search_cards": [wanted.ref]}
        self.assertFalse(session.act("pilot:A", foreign).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertNotIn(wanted.ref, json.dumps(session.packet("pilot:A", full=True)))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", {"action_id": "choose", "search_cards": [excluded.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act("pilot:B", {"action_id": "choose", "search_cards": [wanted.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        moved = session.state.cards[wanted.object_id]
        self.assertEqual(("battlefield", "B"), (moved.zone, moved.controller))
        self.assertEqual("library", session.state.cards[excluded.object_id].zone)
        self.replay(session, load=True)

    def test_swift_reconfiguration_changes_types_and_its_granted_crew_can_pay(self):
        session = self.session(61310405)
        engine = session.engine
        aura = self.add(engine, "Swift Reconfiguration", zone="hand")
        receiver = self.add(engine, "Hotshot Mechanic", ref="swift-original")
        payer = self.add(engine, "Giant Ox", ref="swift-payer")
        for card in (aura, receiver, payer):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"W": 1})
        self.cast(session, "A", aura, [receiver.ref])
        self.assertIsNone(self.resolve(session))
        before_types, before_subtypes, _ = engine._type_parts(engine._effective_card_data(receiver)["type_line"])
        self.assertEqual({"artifact"}, before_types)
        self.assertIn("vehicle", before_subtypes)
        self.assertNotIn("pilot", before_subtypes)

        abilities = engine._activated_abilities(receiver)
        crew, = [value for value in abilities if value.crew_threshold == 5]
        exact = {"action_id": f"activate:{receiver.ref}:{crew.ability_id}", "cost_cards": [payer.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", exact).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", exact)
        self.assertIsNone(self.resolve(session))
        self.assertIn("creature", engine._type_parts(engine._effective_card_data(receiver)["type_line"])[0])
        self.assertEqual(2, engine._numeric_stat(receiver.object_id, "power"))
        self.replay(session, load=True)

    def test_lita_creates_a_crew_vehicle_and_untaps_only_other_artifact_creatures(self):
        session = self.session(111_443_674)
        engine = session.engine
        source = self.add(engine, "Lita, Mechanical Engineer")
        source.acquired_control_turn_count = -1
        pilot = self.add(engine, "Giant Ox")
        allied = self.add(engine, "Phyrexian Walker", ref="lita-allied")
        foreign = self.add(engine, "Phyrexian Walker", seat="B", ref="lita-foreign")
        artifact = self.add(engine, "Cultivator's Caravan", ref="lita-noncreature")
        for card in (source, pilot, allied, foreign, artifact):
            self.assert_closed(session, card)
        for card in (allied, foreign, artifact):
            card.tapped = True
        scenario.prepare_checkpoint(self, session, mana={"C": 3, "W": 1})
        action, = self.offers(session, source)
        outcome = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        zeppelin, = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual("Zeppelin", zeppelin.printed_name)
        kinds, subtypes, _ = engine._type_parts(engine._effective_card_data(zeppelin)["type_line"])
        self.assertEqual({"artifact"}, kinds)
        self.assertIn("vehicle", subtypes)
        crew, = [ability for ability in engine._activated_abilities(zeppelin) if ability.crew_threshold == 3]
        outcome = session.act("pilot:A", {"action_id": f"activate:{zeppelin.ref}:{crew.ability_id}",
                                          "cost_cards": [pilot.ref]})
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual((5, 5), tuple(engine._numeric_stat(zeppelin.object_id, key)
                                       for key in ("power", "toughness")))
        self.assertIn("flying", engine._combat_keywords(zeppelin))
        self.until(session, lambda game: game.state.step == "end_step")
        self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[allied.object_id].tapped)
        for card in (source, pilot, foreign, artifact):
            self.assertTrue(session.state.cards[card.object_id].tapped)
        self.replay(session, load=True)

    def test_nautiloid_keeps_the_actual_linked_creature_for_its_combat_choice(self):
        session = self.session(60720917)
        engine = session.engine
        ship = self.add(engine, "Nautiloid Ship", zone="hand")
        crew = self.add(engine, "Giant Ox")
        haste = self.add(engine, "Fervor")
        linked = self.add(engine, "Hotshot Mechanic", seat="B", zone="graveyard", ref="linked-nautiloid")
        land = self.add(engine, "Generic Bound Plains", seat="B", zone="graveyard", ref="linked-nautiloid-land")
        unlinked = self.add(engine, "Hotshot Mechanic", seat="C", zone="exile", ref="unlinked-nautiloid")
        engine.create_token("B", name="Test Bird", characteristics={
            "type_line": "Token Creature — Bird", "power": "1", "toughness": "1", "keywords": ["Flying"],
        }, reason="Nautiloid combat fixture")
        for card in (ship, crew, haste):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 4})
        self.cast(session, "A", ship)
        decision = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.assertIsNone(self.resolve(session))
        self.assertTrue(all(session.state.cards[c.object_id].zone == "exile" for c in (linked, land, unlinked)))
        ship = session.state.cards[ship.object_id]
        ability, = self.offers(session, ship)
        result = session.act("pilot:A", {"action_id": ability["id"], "cost_cards": [crew.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        result = session.act("pilot:A", {"action_id": "attack", "attackers": {ship.ref: "B"}})
        self.assertTrue(result.ok, result.summary)
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.blockers")
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": "block", "blocks": {}})
        self.until(session, lambda game: game.state.pending_decision.kind == "semantic.choice")
        decision = session.state.pending_decision
        self.assertEqual(["A"], decision.actors)
        choice = {"action_id": "choose", "objects": [session.state.cards[linked.object_id].ref]}
        before = authoritative_state_hash(session.state)
        for principal, candidate in (("B", linked), ("A", unlinked), ("A", land)):
            invalid = {"action_id": "choose", "objects": [session.state.cards[candidate.object_id].ref]}
            self.assertFalse(session.act(f"pilot:{principal}", invalid).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", choice)
        self.assertIsNone(self.resolve(session))
        live = session.state.cards[linked.object_id]
        self.assertEqual(("battlefield", "A", "B"), (live.zone, live.controller, live.owner))
        self.assertEqual(0, live.counters.get("finality", 0))
        self.replay(session, load=True)

    def test_mighty_servant_consumes_its_first_crew_occurrence_before_count_qualification(self):
        for qualifying_first in (False, True):
            with self.subTest(qualifying_first=qualifying_first):
                session = self.session(702_122_501 + qualifying_first)
                engine = session.engine
                source = self.add(engine, "Mighty Servant of Leuk-o")
                source.acquired_control_turn_count = -1
                strong = self.add(engine, "Giant Ox")
                hotshot = self.add(engine, "Hotshot Mechanic")
                spare = self.add(engine, "Phyrexian Walker")
                self.add(engine, "Phyrexian Walker", seat="B", ref="mighty-defender")
                for card in (source, strong, hotshot, spare):
                    self.assert_closed(session, card)
                scenario.prepare_checkpoint(self, session)

                def crew(*payers):
                    offer = next(row for row in self.offers(session, source)
                                 if any(option["k"] == "crew" for option in row.get("cost_summary", {}).get("choose_cost", ())))
                    result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"],
                                                      "cost_cards": [card.ref for card in payers]})
                    self.assertIsNone(self.resolve(session))

                if qualifying_first:
                    crew(hotshot, spare)
                else:
                    crew(strong)
                    crew(hotshot, spare)
                fragments = engine._effective_card_data(source).get("ability_fragments", ())
                self.assertEqual(int(qualifying_first), sum(fragment["kind"] == "granted_triggered" for fragment in fragments))
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                result = session.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}})
                self.assertTrue(result.ok, result.summary)
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.blockers")
                result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": "block", "blocks": {}})
                hand = len(session.state.players["A"].zones["hand"])
                self.until(session, lambda game: game.state.players["B"].life < 40)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(hand + (2 if qualifying_first else 0), len(session.state.players["A"].zones["hand"]))
                self.replay(session, load=True)

    def test_mindlink_keeps_a_prior_payer_after_its_first_crew_was_countered(self):
        session = self.session(702_122_521)
        engine = session.engine
        source = self.add(engine, "Mindlink Mech")
        early = self.add(engine, "Hotshot Mechanic")
        later = self.add(engine, "Giant Ox")
        unpaid = self.add(engine, "Phyrexian Walker")
        counter = self.add(engine, "Stifle", seat="B", zone="hand")
        for card in (source, early, later, unpaid, counter):
            self.assert_closed(session, card)
        self.prepare(session)
        session.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(session)
        action, = self.offers(session, source)
        first = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [early.ref]})
        self.assertTrue(first.ok, first.summary)
        self.cast(session, "B", counter, (session.state.stack[-1].ref,))
        self.assertIsNone(self.resolve(session))
        self.assertNotIn("creature", engine._type_parts(engine._effective_card_data(source)["type_line"])[0])
        self.until(session, lambda game: game.state.priority_player == "A")

        action, = self.offers(session, source)
        second = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [later.ref]})
        self.assertTrue(second.ok, second.summary)
        decision = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        before = authoritative_state_hash(session.state)
        for seat, candidate in (("A", unpaid), ("B", early)):
            result = session.act(f"pilot:{seat}", {"action_id": "choose", "targets": [candidate.ref]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [early.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        engine = session.engine
        copied = engine._effective_card_data(session.state.cards[source.object_id])
        kinds, subtypes, _ = engine._type_parts(copied["type_line"])
        self.assertEqual({"artifact", "creature"}, kinds)
        self.assertTrue({"vehicle", "pilot"} <= subtypes)
        self.assertEqual((4, 3), tuple(engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness")))
        self.assertIn("flying", engine._combat_keywords(session.state.cards[source.object_id]))
        self.replay(session, load=True)

    def test_invoke_justice_reanimates_before_a_nontarget_four_counter_allocation(self):
        for stale_graveyard_target in (False, True):
            with self.subTest(stale_graveyard_target=stale_graveyard_target):
                session = self.session(702_122_540 + stale_graveyard_target)
                engine = session.engine
                justice = self.add(engine, "Invoke Justice", zone="hand")
                grave = self.add(engine, "Phyrexian Walker", zone="graveyard")
                vehicle = self.add(engine, "Cultivator's Caravan")
                own_creature = self.add(engine, "Giant Ox")
                foreign_creature = self.add(engine, "Giant Ox", seat="B", ref="invoke-foreign")
                remove = self.add(engine, "Tormod's Crypt", seat="B")
                for card in (justice, grave, vehicle, own_creature, foreign_creature, remove):
                    self.assert_closed(session, card)
                scenario.prepare_checkpoint(self, session, mana={"W": 4, "C": 1})
                self.cast(session, "A", justice, (
                    {"group": "clause_0", "ref": grave.ref},
                    {"group": "clause_1", "ref": "A"},
                ))
                if stale_graveyard_target:
                    self.until(session, lambda game: game.state.priority_player == "B")
                    offer, = [row for row in session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                              if row["id"].startswith(f"activate:{remove.ref}:")]
                    self.assertTrue(session.act("pilot:B", {"action_id": offer["id"], "targets": ["A"]}).ok)
                decision = self.resolve(session)
                self.assertEqual(["A"], decision.actors)
                self.assertEqual("exile" if stale_graveyard_target else "battlefield", session.state.cards[grave.object_id].zone)
                rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"]
                schema = next(row["choice_schema"] for row in rows if row["id"] == "choose")
                self.assertEqual(4, schema["exact_total"])
                self.assertEqual({vehicle.ref, own_creature.ref} | (set() if stale_graveyard_target else {grave.ref}),
                                 set(schema["legal_refs"]))
                before = authoritative_state_hash(session.state)
                for actor, allocation in (("B", {vehicle.ref: 4}), ("A", {vehicle.ref: 3}),
                                          ("A", {foreign_creature.ref: 4})):
                    result = session.act(f"pilot:{actor}", {"action_id": "choose", "counter_allocation": allocation})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                other_ref = own_creature.ref if stale_graveyard_target else grave.ref
                placed = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose",
                                                  "counter_allocation": {vehicle.ref: 3, other_ref: 1}})
                self.assertEqual(3, session.state.cards[vehicle.object_id].counters["+1/+1"])
                target = own_creature if stale_graveyard_target else grave
                self.assertEqual(1, session.state.cards[target.object_id].counters["+1/+1"])
                self.replay(session, load=True)

    def test_mechtitan_core_exiles_its_exact_components_and_returns_them_tapped(self):
        session = self.session(702_122_560)
        engine = session.engine
        core = self.add(engine, "Mechtitan Core")
        omenkeel = self.add(engine, "Cosima, God of the Voyage // The Omenkeel")
        omenkeel.active_face = "The Omenkeel"
        components = [
            self.add(engine, "Phyrexian Walker"),
            self.add(engine, "Cultivator's Caravan"),
            self.add(engine, "Mobilizer Mech"),
            omenkeel,
        ]
        # A Vehicle can be paid regardless of whether it is a creature.
        ineligible = self.add(engine, "Giant Ox")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        for card in (core, *components, ineligible, bounce):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 5})
        session.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(session)
        offer = next(row for row in self.offers(session, core)
                     if any(option["k"] == "exile_vehicle_components" for option in row.get("cost_summary", {}).get("choose_cost", ())))
        offered = offer["cost_summary"]["choose_cost"][0]
        refs = [card.ref for card in components]
        self.assertEqual(set(refs), set(offered["legal_refs"]))
        schema = offer["choice_schema"]["cost_cards"]
        self.assertEqual((4, 4, True), (schema["minimum"], schema["maximum"], schema["distinct"]))
        self.assertEqual(set(refs), set(schema["legal_refs"]))
        before = authoritative_state_hash(session.state)
        for invalid in ([*refs[:3], ineligible.ref], [*refs[:3], core.ref], [*refs[:3], refs[0]], refs[:3]):
            result = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": invalid})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        paid = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"], "cost_cards": refs})
        self.assertEqual(["exile"] * 5, [session.state.cards[card.object_id].zone for card in (core, *components)])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        token, = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.is_token]
        data = session.engine._effective_card_data(token)
        self.assertEqual({"W", "U", "B", "R", "G"}, set(data["colors"]))
        self.assertEqual({"flying", "vigilance", "trample", "lifelink", "haste"}, set(session.engine._combat_keywords(token)))
        self.assertEqual((10, 10), tuple(session.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")))
        self.until(session, lambda game: game.state.priority_player == "B")
        self.cast(session, "B", bounce, (token.ref,))
        self.assertIsNone(self.resolve(session))
        for component in components:
            returned = session.state.cards[component.object_id]
            self.assertEqual(("battlefield", returned.owner, True), (returned.zone, returned.controller, returned.tapped))
        self.assertEqual("Cosima, God of the Voyage", session.state.cards[omenkeel.object_id].active_face)
        self.assertEqual("exile", session.state.cards[core.object_id].zone)
        self.replay(session, load=True)

    def test_cosima_counts_voyage_on_the_exile_incarnation_then_returns_and_draws(self):
        session = self.session(702_122_580)
        engine = session.engine
        god = self.add(engine, "Cosima, God of the Voyage // The Omenkeel")
        god.active_face = "Cosima, God of the Voyage"
        wilds = self.add(engine, "Evolving Wilds", zone="hand")
        for card in (god, wilds):
            self.assert_closed(session, card)
        previous = session.state.turn_order[session.state.turn_order.index("A") - 1]
        session.state.last_normal_turn_player = previous
        scenario.prepare_checkpoint(self, session, actor=previous, active=previous)

        self.until(session, lambda game: game.state.active_player == "A" and game.state.step == "upkeep")
        decision = self.resolve(session)
        self.assertEqual(["A"], decision.actors)
        departure = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertEqual("exile", session.state.cards[god.object_id].zone)
        original_exile = session.state.cards[god.object_id].logical_object_id
        self.until(session, lambda game: game.state.phase == "precombat_main" and game.state.priority_player == "A")
        played = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{wilds.ref}"})
        decision = self.resolve(session)
        self.assertEqual(["A"], decision.actors)
        session = self.replay(session, load=True)
        counter = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        current = session.state.cards[god.object_id]
        self.assertEqual((original_exile, 1), (current.logical_object_id, current.counters["voyage"]))

        self.until(session, lambda game: game.state.priority_player == "A")
        wilds = session.state.cards[wilds.object_id]
        offer, = self.offers(session, wilds)
        self.assertTrue(session.act("pilot:A", {"action_id": offer["id"]}).ok)
        decision = self.resolve(session)
        self.assertEqual(["A"], decision.actors)
        search_context = session.packet("pilot:A", full=True)["decision"]["ctx"]
        basic_ref = search_context["search_cards"][0]["id"]
        selection_field = "search_card" if decision.kind == "search.fetch" else "search_cards"
        selection = basic_ref if selection_field == "search_card" else [basic_ref]
        found = session.act("pilot:A", {"action_id": "choose", selection_field: selection})
        self.assertTrue(found.ok, found.summary)
        decision = self.resolve(session)
        self.assertEqual(["A"], decision.actors)
        hand = len(session.state.players["A"].zones["hand"])
        returned = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        current = session.state.cards[god.object_id]
        self.assertNotEqual(original_exile, current.logical_object_id)
        self.assertEqual(("battlefield", "Cosima, God of the Voyage", 1, 0),
                         (current.zone, current.active_face, current.counters.get("+1/+1", 0), current.counters.get("voyage", 0)))
        self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
        self.replay(session, load=True)

    def test_omenkeel_uses_actual_vehicle_combat_damage_and_exile_land_permission(self):
        from quorune.opponent_library_exile import current_opponent_library_exile_play_permission

        session = self.session(702_122_590)
        engine = session.engine
        ship = self.add(engine, "Cosima, God of the Voyage // The Omenkeel")
        ship.active_face = "The Omenkeel"
        ship.acquired_control_turn_count = -1
        pilot = self.add(engine, "Hotshot Mechanic")
        unrelated = self.add(engine, "Generic Bound Body", ref="nonvehicle-attacker")
        unrelated.acquired_control_turn_count = -1
        top = [self.add(engine, name, seat="B", zone="library", ref=f"omenkeel-top-{i}")
               for i, name in enumerate(("Plains", "Unsummon", "Plains"))]
        untouched = session.state.players["B"].zones["library"][-4]
        for card in (ship, pilot, unrelated, *top):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"U": 1})
        offer, = self.offers(session, ship)
        paid = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilot.ref]})
        self.assertTrue(paid.ok, paid.summary)
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {ship.ref: "B", unrelated.ref: "B"}})
        self.assertTrue(attacked.ok, attacked.summary)
        self.until(session, lambda game: bool(game.state.stack) and game.state.stack[-1].source_object_id == ship.object_id)
        self.assertIsNone(self.resolve(session))
        session = self.replay(session, load=True)
        for card in top:
            current = session.state.cards[card.object_id]
            self.assertEqual("exile", current.zone)
            permission = current_opponent_library_exile_play_permission(session.state, "A", current)
            self.assertEqual((True, False), (permission["allow_land"], permission["allow_spell"]))
        self.assertEqual("library", session.state.cards[untouched].zone)
        self.until(session, lambda game: game.state.phase == "postcombat_main" and game.state.priority_player == "A")
        legal = {row["id"] for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}
        self.assertIn(f"play-land:{top[0].ref}", legal)
        self.assertNotIn(f"cast:{top[1].ref}", legal)
        played = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{top[0].ref}"})
        current = session.state.cards[top[0].object_id]
        self.assertEqual(("battlefield", "A", "B"), (current.zone, current.controller, current.owner))
        self.assertIsNone(current_opponent_library_exile_play_permission(session.state, "A", current))
        self.replay(session, load=True)

    def test_considering_draw_wipes_snapshot_distinct_qualifying_controllers(self):
        choices = (("Depopulate", "B"), ("Shatter the Sky", "A"))
        for index, (name, recipient) in enumerate(choices):
            with self.subTest(card=name):
                session = self.session(702_125_100 + index)
                engine = session.engine
                wipe = self.add(engine, name, zone="hand")
                bulky = crew_actions.OrdinaryCrewRuntimeTests.creature(engine, "A", "Single-color power witness", 4)
                multicolored = self.add(engine, "Judge's Familiar", seat="B")
                other = self.add(engine, "Phyrexian Walker", seat="C")
                land = self.add(engine, "Plains", seat="D")
                scenario.prepare_checkpoint(self, session, wipe, mana={"W": 2, "C": 2})
                self.cast(session, "A", wipe)
                hands = {seat: len(player.zones["hand"]) for seat, player in session.state.players.items()}
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                for seat, player in session.state.players.items():
                    self.assertEqual(hands[seat] + (seat == recipient), len(player.zones["hand"]))
                self.assertEqual(["outside", "graveyard", "graveyard"], [session.state.cards[card.object_id].zone
                    for card in (bulky, multicolored, other)])
                self.assertEqual("battlefield", session.state.cards[land.object_id].zone)
                self.replay(session, load=True)

    def test_scourglass_requires_its_upkeep_and_excludes_every_artifact_and_land(self):
        session = self.session(702_125_110)
        engine = session.engine
        source = self.add(engine, "Scourglass")
        land = self.add(engine, "Plains", seat="D")
        artifact_creature = self.add(engine, "Phyrexian Walker", seat="C")
        vehicle = self.add(engine, "Cultivator's Caravan", seat="B")
        creature = self.add(engine, "Giant Ox", seat="B")
        self.assert_closed(session, source)
        self.prepare(session)
        self.assertEqual([], self.offers(session, source))
        previous = session.state.turn_order[session.state.turn_order.index("A") - 1]
        session.state.last_normal_turn_player = previous
        scenario.prepare_checkpoint(self, session, actor=previous, active=previous)
        self.until(session, lambda game: game.state.active_player == "A" and game.state.step == "upkeep")
        offer, = self.offers(session, source)
        activation = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[creature.object_id].zone)
        self.assertEqual(["battlefield"] * 3, [session.state.cards[card.object_id].zone
            for card in (land, artifact_creature, vehicle)])
        self.replay(session, load=True)

    def test_colossal_plow_retains_only_the_mana_from_its_attacking_trigger(self):
        session = self.session(702_125_120)
        engine = session.engine
        plow = self.add(engine, "Colossal Plow")
        plow.acquired_control_turn_count = -1
        ox = self.add(engine, "Giant Ox")
        plains = self.add(engine, "Plains")
        scenario.prepare_checkpoint(self, session, plow)
        crew, = self.offers(session, plow)
        paid = session.act("pilot:A", {"action_id": crew["id"], "cost_cards": [ox.ref]})
        self.assertTrue(paid.ok, paid.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(40, session.state.players["A"].life)
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        attack = session.act("pilot:A", {"action_id": "attack", "attackers": {plow.ref: "B"}})
        self.assertTrue(attack.ok, attack.summary)
        self.assertIsNone(self.resolve(session))
        player = session.state.players["A"]
        self.assertEqual((43, 3), (player.life, player.mana_pool["W"]))
        self.until(session, lambda game: game.state.priority_player == "A")
        mana, = self.offers(session, plains)
        self.assertTrue(session.act("pilot:A", {"action_id": mana["id"]}).ok)
        self.assertEqual(4, session.state.players["A"].mana_pool["W"])
        session = self.replay(session, load=True)
        self.until(session, lambda game: game.state.phase == "postcombat_main" and game.state.priority_player == "A")
        self.assertEqual(3, session.state.players["A"].mana_pool.get("W", 0))
        self.replay(session, load=True)

    def test_aerial_surveyor_rechecks_its_actual_defenders_land_advantage(self):
        for changes_at_resolution in (False, True):
            with self.subTest(changes_at_resolution=changes_at_resolution):
                session = self.session(702_125_140 + changes_at_resolution)
                engine = session.engine
                surveyor = self.add(engine, "Aerial Surveyor")
                surveyor.acquired_control_turn_count = -1
                pilot = self.add(engine, "Giant Ox")
                self.add(engine, "Plains", seat="A", ref="surveyor-our-land")
                self.add(engine, "Plains", seat="B", ref="surveyor-defending-land")
                fetch = self.add(engine, "Evolving Wilds", seat="B")
                self.add(engine, "Plains", seat="C", ref="surveyor-foreign-1")
                self.add(engine, "Plains", seat="C", ref="surveyor-foreign-2")
                scenario.prepare_checkpoint(self, session, surveyor)
                offer, = self.offers(session, surveyor)
                crewed = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilot.ref]})
                self.assertTrue(crewed.ok, crewed.summary)
                self.assertIsNone(self.resolve(session))
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {surveyor.ref: "B"}})
                self.assertTrue(attacked.ok, attacked.summary)
                self.assertTrue(session.state.stack)
                if changes_at_resolution:
                    shuffle_count = session.state.players["A"].stats.get("shuffle_count", 0)
                    self.until(session, lambda game: game.state.priority_player == "B")
                    actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offered = next(row["id"] for row in actions if row["id"].startswith(f"activate:{fetch.ref}:"))
                    self.assertTrue(session.act("pilot:B", {"action_id": offered}).ok)
                    decision = self.resolve(session)
                    self.assertEqual(["B"], decision.actors)
                    self.assertTrue(session.act("pilot:B", {"action_id": "choose"}).ok)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(shuffle_count, session.state.players["A"].stats.get("shuffle_count", 0))
                else:
                    decision = self.resolve(session)
                    self.assertEqual(["A"], decision.actors)
                    context = session.packet("pilot:A", full=True)["decision"]["ctx"]
                    selected = context["search_cards"][0]["id"]
                    session = self.replay(session, load=True)
                    field = "search_card" if decision.kind == "search.fetch" else "search_cards"
                    value = selected if field == "search_card" else [selected]
                    result = session.act("pilot:A", {"action_id": "choose", field: value})
                    self.assertTrue(result.ok, result.summary)
                    land = next(card for card in session.state.cards.values() if card.ref == selected)
                    self.assertEqual(("battlefield", "A", True), (land.zone, land.controller, land.tapped))
                self.replay(session, load=True)

    def test_hidden_strings_requires_distinct_targets_and_skips_each_stale_choice(self):
        for first_target_leaves in (False, True):
            with self.subTest(first_target_leaves=first_target_leaves):
                session = self.session(702_125_160 + first_target_leaves)
                engine = session.engine
                strings = self.add(engine, "Hidden Strings", zone="hand")
                first = self.add(engine, "Phyrexian Walker", seat="B")
                second = self.add(engine, "Plains")
                second.tapped = True
                bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
                self.assert_closed(session, strings)
                self.prepare(session, mana={"U": 1, "C": 1})
                session.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(session)

                duplicate = [{"group": "clause_0", "ref": first.ref}, {"group": "clause_1", "ref": first.ref}]
                before = authoritative_state_hash(session.state)
                refused = session.act("pilot:A", {"action_id": f"cast:{strings.ref}", "targets": duplicate})
                self.assertFalse(refused.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.cast(session, "A", strings, (
                    {"group": "clause_0", "ref": first.ref}, {"group": "clause_1", "ref": second.ref},
                ))
                if first_target_leaves:
                    self.cast(session, "B", bounce, (first.ref,))
                decision = self.resolve(session)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                if not first_target_leaves:
                    first_choice = session.act("pilot:A", {"action_id": "choose", "choice": "tap"})
                    self.assertTrue(first_choice.ok, first_choice.summary)
                    self.assertTrue(session.state.cards[first.object_id].tapped)
                    decision = self.resolve(session)
                    self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                session = self.replay(session, load=True)
                second_choice = session.act("pilot:A", {"action_id": "choose", "choice": "untap"})
                self.assertTrue(second_choice.ok, second_choice.summary)
                self.assertFalse(session.state.cards[second.object_id].tapped)
                self.assertEqual("hand" if first_target_leaves else "battlefield", session.state.cards[first.object_id].zone)
                self.assertIsNone(self.resolve(session))
                self.replay(session, load=True)

    def test_rolling_hamsphere_counts_committed_tokens_after_its_ordered_attack_result(self):
        session = self.session(702_125_180)
        engine = session.engine
        sphere = self.add(engine, "Rolling Hamsphere")
        sphere.acquired_control_turn_count = -1
        pilot = self.add(engine, "Giant Ox")
        self.assert_closed(session, sphere)
        stock = {"type_line": "Token Creature — Hamster", "colors": ["R"], "power": "1", "toughness": "1"}
        engine.create_token("A", name="Hamster Token", characteristics=stock, reason="existing controlled Hamster")
        engine.create_token("C", name="Hamster Token", characteristics=stock, reason="uncontrolled Hamster")
        scenario.prepare_checkpoint(self, session)
        offer, = self.offers(session, sphere)
        crewed = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilot.ref]})
        self.assertTrue(crewed.ok, crewed.summary)
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {sphere.ref: "B"}})
        self.assertTrue(attacked.ok, attacked.summary)
        decision = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:C", {"action_id": "choose", "targets": ["B"]})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        chosen = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.assertEqual(40, session.state.players["B"].life)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(36, session.state.players["B"].life)
        tokens = [row for row in session.state.cards.values() if row.is_token and row.zone == "battlefield"]
        self.assertEqual((4, 1), tuple(sum(row.controller == seat for row in tokens) for seat in ("A", "C")))
        self.replay(session, load=True)

    def test_thopter_assembly_ignores_its_own_incarnation_and_foreign_thopters(self):
        for other_controlled in (False, True):
            with self.subTest(other_controlled=other_controlled):
                session = self.session(702_125_200 + other_controlled)
                engine = session.engine
                assembly = self.add(engine, "Thopter Assembly")
                self.assert_closed(session, assembly)
                stock = {"type_line": "Token Artifact Creature — Thopter", "power": "1", "toughness": "1",
                         "colors": [], "keywords": ["Flying"]}
                engine.create_token("C", name="Thopter Token", characteristics=stock, reason="foreign Thopter")
                if other_controlled:
                    engine.create_token("A", name="Thopter Token", characteristics=stock, reason="other controlled Thopter")
                previous = session.state.turn_order[session.state.turn_order.index("A") - 1]
                session.state.last_normal_turn_player = previous
                scenario.prepare_checkpoint(self, session, actor=previous, active=previous)
                self.until(session, lambda game: game.state.active_player == "A" and game.state.step == "upkeep")
                self.assertEqual(not other_controlled, bool(session.state.stack))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[assembly.object_id]
                self.assertEqual("battlefield" if other_controlled else "hand", current.zone)
                ours = [row for row in session.state.cards.values()
                        if row.zone == "battlefield" and row.is_token and row.controller == "A"]
                self.assertEqual(1 if other_controlled else 5, len(ours))
                for token in ours:
                    self.assertIn("flying", session.engine._combat_keywords(token))
                self.replay(session, load=True)

    def test_mu_yanling_creates_a_crewed_vehicle_and_groups_flying_combat_draws(self):
        session = self.session(702_125_220)
        engine = session.engine
        rider = self.add(engine, "Mu Yanling, Wind Rider", zone="hand")
        grounded = self.add(engine, "Generic Bound Body", ref="mu-grounded-attacker")
        grounded.acquired_control_turn_count = -1
        for index in range(2):
            (reference,) = engine.create_token(
                "A", name="Bird Token", characteristics={
                    "type_line": "Token Creature — Bird", "colors": ["U"], "power": "1",
                    "toughness": "1", "keywords": ["Flying"],
                }, reason=f"existing flyer {index}",
            )
            bird = next(card for card in session.state.cards.values() if card.ref == reference)
            bird.acquired_control_turn_count = -1
        flying_refs = [row.ref for row in session.state.cards.values() if row.zone == "battlefield" and row.is_token]
        scenario.prepare_checkpoint(self, session, rider, mana={"U": 8})
        self.cast(session, "A", rider)
        self.assertIsNone(self.resolve(session))
        vehicle, = [row for row in session.state.cards.values() if row.is_token and row.zone == "battlefield"
                    and row.ref not in flying_refs]
        effective = session.engine._effective_card_data(vehicle)
        copied = session.engine._copyable_characteristics(vehicle)
        self.assertEqual((None, None), (effective["power"], effective["toughness"]))
        self.assertEqual(("3", "2"), (copied["power"], copied["toughness"]))
        self.assertIn("vehicle", session.engine._type_parts(effective["type_line"])[1])
        self.assertIn("flying", session.engine._combat_keywords(vehicle))
        self.assertTrue(any(ability.crew_threshold == 1 for ability in session.engine._activated_abilities(vehicle)))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        attack_map = {**dict.fromkeys(flying_refs, "B"), grounded.ref: "C"}
        attacked = session.act("pilot:A", {"action_id": "attack", "attackers": attack_map})
        self.assertTrue(attacked.ok, attacked.summary)
        hand = len(session.state.players["A"].zones["hand"])
        self.until(session, lambda game: bool(game.state.stack))
        self.assertEqual([rider.object_id], [item.source_object_id for item in session.state.stack])
        self.assertLess(session.state.players["C"].life, 40)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
        self.replay(session, load=True)

    def test_kitsune_ace_binds_its_mode_to_the_actual_vehicle_or_original_source(self):
        for mode in ("mode_1", "mode_2"):
            with self.subTest(mode=mode):
                session = self.session(702_125_240 + (mode == "mode_2"))
                engine = session.engine
                ace = self.add(engine, "Kitsune Ace")
                ace.tapped = True
                vehicle = self.add(engine, "Cultivator's Caravan")
                vehicle.acquired_control_turn_count = -1
                pilot = self.add(engine, "Giant Ox")
                other = self.add(engine, "Generic Bound Body", ref="kitsune-non-vehicle")
                other.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, session, ace)
                offer = next(row for row in self.offers(session, vehicle)
                             if any(option["k"] == "crew" for option in row.get("cost_summary", {}).get("choose_cost", ())))
                crewed = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilot.ref]})
                self.assertTrue(crewed.ok, crewed.summary)
                self.assertIsNone(self.resolve(session))
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {vehicle.ref: "B", other.ref: "B"}})
                self.assertTrue(attacked.ok, attacked.summary)
                decision = self.resolve(session)
                self.assertEqual(["A"], decision.actors)
                rejected = session.act("pilot:A", {"action_id": "choose", "modes": ["mode_1", "mode_2"], "targets": []})
                self.assertFalse(rejected.ok)
                session = self.replay(session, load=True)
                selected = session.act("pilot:A", {"action_id": "choose", "modes": [mode], "targets": []})
                self.assertTrue(selected.ok, selected.summary)
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[vehicle.object_id]
                self.assertEqual(mode == "mode_1", "first strike" in session.engine._combat_keywords(current))
                self.assertEqual(mode == "mode_1", session.state.cards[ace.object_id].tapped)
                self.assertNotIn("first strike", session.engine._combat_keywords(session.state.cards[other.object_id]))
                self.replay(session, load=True)

    def test_katsumasa_preserves_vehicle_base_stats_and_sets_other_artifacts_to_one_one(self):
        session = self.session(702_125_260)
        engine = session.engine
        katsumasa = self.add(engine, "Katsumasa, the Animator")
        vehicle = self.add(engine, "Cultivator's Caravan")
        plain = self.add(engine, "Tormod's Crypt")
        opposing = self.add(engine, "Tormod's Crypt", seat="B", ref="katsumasa-opposing-artifact")
        scenario.prepare_checkpoint(self, session, katsumasa, mana={"U": 6})
        for target, expected in ((plain, (1, 1)), (vehicle, (5, 5))):
            with self.subTest(target=target.printed_name):
                self.until(session, lambda game: game.state.priority_player == "A")
                offer, = self.offers(session, katsumasa)
                state = authoritative_state_hash(session.state)
                denied = session.act("pilot:A", {"action_id": offer["id"], "targets": [opposing.ref]})
                self.assertFalse(denied.ok)
                self.assertEqual(state, authoritative_state_hash(session.state))
                activated = session.act("pilot:A", {"action_id": offer["id"], "targets": [target.ref]})
                self.assertTrue(activated.ok, activated.summary)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[target.object_id]
                self.assertTrue({"artifact", "creature"} <= session.engine._effective_type_parts(current)[0])
                self.assertEqual(expected, tuple(session.engine._numeric_stat(target.object_id, m) for m in ("power", "toughness")))
                self.assertIn("flying", session.engine._combat_keywords(current))
        self.assertIn("vehicle", session.engine._effective_type_parts(session.state.cards[vehicle.object_id])[1])
        self.replay(session, load=True)

    def test_workshop_elders_animates_only_after_choice_and_keeps_counters_next_turn(self):
        for choice in ("apply", "decline"):
            with self.subTest(choice=choice):
                session = self.session(702_125_280 + (choice == "decline"))
                engine = session.engine
                elders = self.add(engine, "Workshop Elders")
                artifact = self.add(engine, "Tormod's Crypt")
                scenario.prepare_checkpoint(self, session, elders)
                self.until(session, lambda game: game.state.pending_decision.kind != "priority")
                decision = self.resolve(session)
                self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
                selected = session.act("pilot:A", {"action_id": "choose", "targets": [artifact.ref]})
                self.assertTrue(selected.ok, selected.summary)
                option = self.resolve(session)
                self.assertEqual(("semantic.choice", ["A"]), (option.kind, option.actors))
                session = self.replay(session, load=True)
                applied = session.act("pilot:A", {"action_id": "choose", "choice": choice})
                self.assertTrue(applied.ok, applied.summary)
                self.until(session, lambda game: game.state.active_player != "A")
                current = session.state.cards[artifact.object_id]
                self.assertEqual("battlefield", current.zone)
                types = session.engine._effective_type_parts(current)[0]
                self.assertEqual(choice == "apply", "creature" in types)
                self.assertEqual(4 if choice == "apply" else 0, current.counters.get("+1/+1", 0))
                if choice == "apply":
                    self.assertEqual((4, 4), tuple(session.engine._numeric_stat(artifact.object_id, m)
                                                  for m in ("power", "toughness")))
                self.replay(session, load=True)

    def test_armed_and_armored_animates_vehicles_then_selects_dwarf_and_optional_equipment(self):
        for has_dwarf in (False, True):
            with self.subTest(has_dwarf=has_dwarf):
                session = self.session(702_125_300 + has_dwarf)
                engine = session.engine
                spell = self.add(engine, "Armed and Armored", zone="hand")
                vehicle = self.add(engine, "Cultivator's Caravan")
                foreign_vehicle = self.add(engine, "Cultivator's Caravan", seat="B", ref="armored-foreign-caravan")
                boots = self.add(engine, "Swiftfoot Boots")
                greaves = self.add(engine, "Lightning Greaves")
                foreign_equipment = self.add(engine, "Swiftfoot Boots", seat="B", ref="armored-foreign-boots")
                stock = {"type_line": "Token Creature — Dwarf", "power": "1", "toughness": "1", "colors": ["W"]}
                (foreign_dwarf,) = engine.create_token("B", name="Dwarf Token", characteristics=stock, reason="foreign Dwarf")
                dwarf = None
                if has_dwarf:
                    (dwarf,) = engine.create_token("A", name="Dwarf Token", characteristics=stock, reason="controlled Dwarf")
                scenario.prepare_checkpoint(self, session, spell, mana={"C": 1, "W": 1})
                self.cast(session, "A", spell)
                decision = self.resolve(session)
                current = session.state.cards[vehicle.object_id]
                self.assertEqual({"artifact", "creature"}, session.engine._effective_type_parts(current)[0])
                self.assertNotIn("creature", session.engine._effective_type_parts(session.state.cards[foreign_vehicle.object_id])[0])
                if not has_dwarf:
                    self.assertIsNone(decision)
                    self.assertIsNone(session.state.cards[boots.object_id].attached_to)
                    self.replay(session, load=True)
                    continue
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                context = session.packet("pilot:A", full=True)["decision"]["ctx"]
                dwarf_schema = context["legal_actions"][0]["choice_schema"]
                self.assertEqual([dwarf], dwarf_schema["legal_refs"])
                rejected = session.act("pilot:A", {"action_id": "choose", "cards": [foreign_dwarf]})
                self.assertFalse(rejected.ok)
                picked = session.act("pilot:A", {"action_id": "choose", "cards": [dwarf]})
                self.assertTrue(picked.ok, picked.summary)
                option = self.resolve(session)
                self.assertEqual(("semantic.choice", ["A"]), (option.kind, option.actors))
                context = session.packet("pilot:A", full=True)["decision"]["ctx"]
                equipment_schema = context["legal_actions"][0]["choice_schema"]
                self.assertEqual({boots.ref, greaves.ref}, set(equipment_schema["legal_refs"]))
                self.assertEqual((0, 2), (equipment_schema["minimum"], equipment_schema["maximum"]))
                rejected = session.act("pilot:A", {"action_id": "choose", "cards": [foreign_equipment.ref]})
                self.assertFalse(rejected.ok)
                session = self.replay(session, load=True)
                attached = session.act("pilot:A", {"action_id": "choose", "cards": [boots.ref]})
                self.assertTrue(attached.ok, attached.summary)
                target = next(row for row in session.state.cards.values() if row.ref == dwarf)
                self.assertEqual(target.object_id, session.state.cards[boots.object_id].attached_to)
                self.assertIsNone(session.state.cards[greaves.object_id].attached_to)
                self.replay(session, load=True)

    def test_lady_octopus_counts_only_the_first_two_draws_and_bounds_free_artifact_casts(self):
        session = self.session(702_125_320)
        engine = session.engine
        lady = self.add(engine, "Lady Octopus, Inspired Inventor")
        lady.acquired_control_turn_count = -1
        draw = self.add(engine, "Jace's Ingenuity", zone="hand")
        artifact = self.add(engine, "Swiftfoot Boots", zone="hand")
        too_expensive = self.add(engine, "Cultivator's Caravan", zone="hand")
        wrong_type = self.add(engine, "Unsummon", zone="hand")
        for card in (lady, draw, artifact, too_expensive, wrong_type):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"U": 5})
        self.cast(session, "A", draw)
        order = self.resolve(session)
        if order is not None:
            self.assertEqual(("trigger.order", ["A"]), (order.kind, order.actors))
            context = session.packet("pilot:A", full=True)["decision"]["ctx"]
            triggers = [row["id"] for row in context["triggers"]]
            self.assertEqual(2, len(triggers))
            ordered = session.act("pilot:A", {"action_id": "order", "triggers": triggers})
            self.assertTrue(ordered.ok, ordered.summary)
            self.assertIsNone(self.resolve(session))
        self.assertEqual(2, session.state.cards[lady.object_id].counters["ingenuity"])
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        self.until(session, lambda game: game.state.priority_player == "A")
        activation, = self.offers(session, lady)
        paid = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": activation["id"]})
        self.assertTrue(session.state.cards[lady.object_id].tapped)
        choice = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        context = session.packet("pilot:A", full=True)["decision"]["ctx"]
        options = context["cast_options"]
        option, = [row for row in options if row["card"] == artifact.ref]
        self.assertTrue({too_expensive.ref, wrong_type.ref}.isdisjoint(row["card"] for row in options))
        self.assertEqual(0, sum(option["requirements"].values()))
        session = self.replay(session, load=True)
        cast = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "cast",
                                       "cast": {"card": artifact.ref, "cost_option": option["id"]}})
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[artifact.object_id].zone)
        self.replay(session, load=True)

    def test_valors_flagship_uses_paid_cycling_x_for_typed_pilots_and_keeps_the_draw(self):
        for paid_x in (0, 2):
            with self.subTest(paid_x=paid_x):
                session = self.session(702_125_340 + paid_x)
                engine = session.engine
                flagship = self.add(engine, "Valor's Flagship", zone="hand")
                vehicle = self.add(engine, "Cultivator's Caravan")
                self.assert_closed(session, flagship)
                self.prepare(session, mana={"W": 1, "C": 2 + paid_x})
                self.checkpoint(session)
                hand = len(session.state.players["A"].zones["hand"])
                cycling, = self.offers(session, flagship)
                result = session.act("pilot:A", {"action_id": cycling["id"], "x": paid_x})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", session.state.cards[flagship.object_id].zone)
                self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
                self.assertEqual(["activated_ability", "triggered_ability"],
                                 [item.kind for item in session.state.stack])
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(hand, len(session.state.players["A"].zones["hand"]))
                pilots = [row for row in session.state.cards.values()
                          if row.zone == "battlefield" and row.is_token and row.controller == "A"]
                self.assertEqual(paid_x, len(pilots))
                for pilot in pilots:
                    characteristic = session.engine._effective_card_data(pilot)
                    self.assertIn("pilot", session.engine._effective_type_parts(pilot)[1])
                    (ability,) = characteristic["ability_fragments"]
                    self.assertEqual((2, True), (ability["value"]["amount"], ability["value"]["saddle_mounts"]))
                if pilots:
                    self.until(session, lambda game: game.state.priority_player == "A")
                    vehicle_current = session.state.cards[vehicle.object_id]
                    offer = next(row for row in self.offers(session, vehicle_current)
                                 if any(option["k"] == "crew" for option in row.get("cost_summary", {}).get("choose_cost", ())))
                    crewed = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilots[0].ref]})
                    self.assertTrue(crewed.ok, crewed.summary)
                    self.assertIsNone(self.resolve(session))
                    self.assertIn("creature", session.engine._effective_type_parts(session.state.cards[vehicle.object_id])[0])
                self.replay(session, load=True)

    def test_reckoner_bankbuster_draws_then_creates_its_pilot_and_treasure_at_zero_charge(self):
        for initial in (1, 2):
            with self.subTest(initial_charge=initial):
                session = self.session(702_125_360 + initial)
                engine = session.engine
                bankbuster = self.add(engine, "Reckoner Bankbuster")
                bankbuster.counters["charge"] = initial
                vehicle = self.add(engine, "Cultivator's Caravan")
                scenario.prepare_checkpoint(self, session, bankbuster, mana={"C": 2})
                offer = next(row for row in self.offers(session, bankbuster)
                             if "Draw a card" in row["label"])
                hand = len(session.state.players["A"].zones["hand"])
                acted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
                current = session.state.cards[bankbuster.object_id]
                self.assertTrue(current.tapped)
                self.assertEqual(initial - 1, current.counters.get("charge", 0))
                self.assertEqual(hand, len(session.state.players["A"].zones["hand"]))
                self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in session.state.cards.values()))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
                tokens = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
                if initial == 2:
                    self.assertEqual([], tokens)
                else:
                    self.assertEqual(2, len(tokens))
                    subtypes = {subtype: token for token in tokens for subtype in session.engine._effective_type_parts(token)[1]}
                    self.assertEqual({"pilot", "treasure"}, set(subtypes))
                    pilot = subtypes["pilot"]
                    (ability,) = session.engine._effective_card_data(pilot)["ability_fragments"]
                    self.assertEqual(2, ability["value"]["amount"])
                    self.assertNotIn("saddle_mounts", ability["value"])
                    self.until(session, lambda game: game.state.priority_player == "A")
                    offer = next(row for row in self.offers(session, vehicle)
                                 if any(option["k"] == "crew" for option in row.get("cost_summary", {}).get("choose_cost", ())))
                    crewed = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilot.ref]})
                    self.assertTrue(crewed.ok, crewed.summary)
                    self.assertIsNone(self.resolve(session))
                    self.assertIn("creature", session.engine._effective_type_parts(session.state.cards[vehicle.object_id])[0])
                self.replay(session, load=True)

    def test_anchor_to_reality_searches_the_front_card_and_scries_only_below_paid_value(self):
        for lower in (False, True):
            with self.subTest(lower=lower):
                session = self.session(702_125_380 + lower)
                engine = session.engine
                anchor = self.add(engine, "Anchor to Reality", zone="hand")
                cost = self.add(engine, "Nautiloid Ship" if lower else "Swiftfoot Boots")
                chosen = self.add(engine, "Cultivator's Caravan" if lower else "Lightning Greaves", zone="library")
                back_vehicle = self.add(engine, "Cosima, God of the Voyage // The Omenkeel", zone="library")
                illegal = self.add(engine, "Phyrexian Walker", zone="library")
                scenario.prepare_checkpoint(self, session, anchor, mana={"U": 2, "C": 2})
                cast = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"cast:{anchor.ref}",
                                               "sacrifice_cards": [cost.ref], "pay": "auto"})
                self.assertEqual("graveyard", session.state.cards[cost.object_id].zone)
                decision = self.resolve(session)
                self.assertEqual(["A"], decision.actors)
                self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
                context = session.packet("pilot:A", full=True)["decision"]["ctx"]
                refs = {row["id"] for row in context["search_cards"]}
                self.assertEqual({chosen.ref}, refs)
                self.assertNotIn(back_vehicle.ref, refs)
                self.assertNotIn(illegal.ref, refs)
                self.assertFalse(session.act("pilot:A", {"action_id": "choose", "card": back_vehicle.ref}).ok)
                session = self.replay(session, load=True)
                shuffles = session.state.players["A"].stats.get("shuffle_count", 0)
                found = session.act("pilot:A", {"action_id": "choose", "card": chosen.ref})
                self.assertTrue(found.ok, found.summary)
                self.assertEqual("battlefield", session.state.cards[chosen.object_id].zone)
                self.assertEqual(shuffles + 1, session.state.players["A"].stats.get("shuffle_count", 0))
                decision = self.resolve(session)
                if lower:
                    self.assertEqual(["A"], decision.actors)
                    context = session.packet("pilot:A", full=True)["decision"]["ctx"]
                    schema = context["legal_actions"][0]["choice_schema"]
                    self.assertEqual("ordered_partition", schema["shape"])
                    self.assertEqual(2, len(schema["legal_refs"]))
                    scrubbed = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose",
                        "cards": {"top": list(schema["legal_refs"]), "bottom": []}})
                else:
                    self.assertIsNone(decision)
                self.replay(session, load=True)

    def test_mysterious_limousine_returns_prior_creatures_and_its_last_exile_on_departure(self):
        session = self.session(702_125_420)
        engine = session.engine
        vehicle = self.add(engine, "Mysterious Limousine", zone="hand")
        pilot = self.add(engine, "Giant Ox")
        self.add(engine, "Fervor")
        first = self.add(engine, "Phyrexian Walker", seat="B", ref="first-limousine-rider")
        second = self.add(engine, "Generic Bound Body", seat="B", ref="second-limousine-rider")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        self.add(engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, session, vehicle, mana={"W": 2, "C": 3})

        self.cast(session, "A", vehicle)
        decision = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        refused = session.act("pilot:C", {"action_id": "choose", "targets": [first.ref]})
        self.assertFalse(refused.ok)
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [first.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[first.object_id].zone)

        live = session.state.cards[vehicle.object_id]
        offer, = self.offers(session, live)
        crewed = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilot.ref]})
        self.assertTrue(crewed.ok, crewed.summary)
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        attack = session.act("pilot:A", {"action_id": "attack", "attackers": {live.ref: "B"}})
        self.assertTrue(attack.ok, attack.summary)
        decision = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [second.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        first_return = session.state.cards[first.object_id]
        self.assertEqual(("battlefield", "B"), (first_return.zone, first_return.controller))
        self.assertEqual("exile", session.state.cards[second.object_id].zone)

        self.cast(session, "B", bounce, (live.ref,))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[vehicle.object_id].zone)
        second_return = session.state.cards[second.object_id]
        self.assertEqual(("battlefield", "B"), (second_return.zone, second_return.controller))
        self.assertEqual(first_return.logical_object_id, session.state.cards[first.object_id].logical_object_id)
        self.replay(session, load=True)

    def test_vanish_into_memory_draws_for_pre_exile_power_and_discards_for_returned_toughness(self):
        session = self.session(702_125_440)
        engine = session.engine
        vanish = self.add(engine, "Vanish into Memory", zone="hand")
        target = self.add(engine, "Generic Bound Body", seat="B", ref="vanish-into-memory-target")
        target.counters["+1/+1"] = 2
        self.assert_closed(session, vanish)
        previous = session.state.turn_order[-1]
        session.state.last_normal_turn_player = previous
        scenario.prepare_checkpoint(self, session, actor="A", active=previous, mana={"W": 1, "U": 1, "C": 2})
        hand = session.state.players["A"].zones["hand"]
        before = len(hand)

        self.cast(session, "A", vanish, (target.ref,))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[target.object_id].zone)
        self.assertEqual(before - 1 + 4, len(hand))
        waiting, = [row for row in session.state.delayed_triggers
                    if row.active and row.label == "Return the exiled card and discard for its toughness"]
        self.assertEqual({"player": "A", "step": "upkeep"}, waiting.condition)
        session = self.replay(session, load=True)
        self.until(session, lambda game: game.state.step == "upkeep" and game.state.active_player == "A")
        decision = self.resolve(session)
        self.assertEqual(["A"], decision.actors)
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        returned = session.state.cards[target.object_id]
        self.assertEqual(("battlefield", "B", "B", {}), (returned.zone, returned.controller, returned.owner, returned.counters))
        self.assertEqual(6, session.engine._numeric_stat(returned.object_id, "toughness"))
        all_cards = [session.state.cards[oid].ref for oid in session.state.players["A"].zones["hand"]]
        self.assertGreaterEqual(len(all_cards), 6)
        rejected = session.act("pilot:A", {"action_id": "choose", "cards": all_cards[:5]})
        self.assertFalse(rejected.ok)
        session = self.replay(session, load=True)
        committed = session.act("pilot:A", {"action_id": "choose", "cards": all_cards[:6]})
        self.assertTrue(committed.ok, committed.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(len(all_cards) - 6, len(session.state.players["A"].zones["hand"]))
        self.replay(session, load=True)

    def test_dermotaxi_imprints_one_foreign_creature_as_it_enters_and_copies_only_until_cleanup(self):
        for has_target in (True, False):
            with self.subTest(has_target=has_target):
                session = self.session(702_125_460 + has_target)
                engine = session.engine
                vehicle = self.add(engine, "Dermotaxi", zone="hand")
                first = self.add(engine, "Phyrexian Walker")
                second = self.add(engine, "Giant Ox")
                land = self.add(engine, "Generic Bound Plains", seat="B", zone="graveyard")
                model = self.add(engine, "Generic Bound Body", seat="B",
                                 zone="graveyard" if has_target else "hand", ref="dermotaxi-foreign-model")
                scenario.prepare_checkpoint(self, session, vehicle, mana={"C": 2})
                self.cast(session, "A", vehicle)
                decision = self.resolve(session)
                if has_target:
                    self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
                    self.assertEqual("stack", session.state.cards[vehicle.object_id].zone)
                    ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
                    option, = ctx["options"]
                    self.assertFalse(option.get("decline", False))
                    offered = ctx["object_choices"][option["id"]]
                    self.assertEqual((1, 1, [model.ref]), (offered["minimum"], offered["maximum"], offered["legal_refs"]))
                    for refs in ([], [land.ref]):
                        refused = session.act("pilot:A", {"action_id": "choose", "replacement": option["id"],
                                                         "replacement_objects": refs})
                        self.assertFalse(refused.ok)
                    session = self.replay(session, load=True)
                    chosen = session.act("pilot:A", {"action_id": "choose", "replacement": option["id"],
                                                    "replacement_objects": [model.ref]})
                    self.assertTrue(chosen.ok, chosen.summary)
                    self.assertIsNone(self.resolve(session))
                else:
                    self.assertIsNone(decision)
                live = session.state.cards[vehicle.object_id]
                self.assertEqual("battlefield", live.zone)
                self.assertEqual("exile" if has_target else "hand", session.state.cards[model.object_id].zone)
                self.assertEqual({}, live.counters)
                self.assertEqual("graveyard", session.state.cards[land.object_id].zone)

                offer, = self.offers(session, live)
                refused = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [first.ref]})
                self.assertFalse(refused.ok)
                tapped = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": [first.ref, second.ref]})
                self.assertTrue(tapped.ok, tapped.summary)
                self.assertIsNone(self.resolve(session))
                self.assertTrue(session.state.cards[first.object_id].tapped)
                self.assertTrue(session.state.cards[second.object_id].tapped)
                live = session.state.cards[vehicle.object_id]
                engine = session.engine
                types, subtypes, _ = engine._type_parts(engine._effective_card_data(live)["type_line"])
                self.assertEqual({"artifact", "creature"} if has_target else {"artifact"}, types)
                self.assertIn("vehicle", subtypes)
                if has_target:
                    self.assertEqual("Generic Bound Body", engine.display_name(live.object_id))
                    self.assertEqual((2, 6), tuple(engine._numeric_stat(live.object_id, stat)
                                                   for stat in ("power", "toughness")))
                self.until(session, lambda game: game.state.active_player != "A")
                self.assertEqual("Dermotaxi", engine.display_name(live.object_id))
                self.replay(session, load=True)

    def test_kolodin_entry_results_use_the_entrant_after_the_source_leaves(self):
        session = self.session(70217105)
        engine = session.engine
        kolodin = self.add(engine, "Kolodin, Triumph Caster")
        mount = self.add(engine, "Brightfield Glider", zone="hand")
        vehicle = self.add(engine, "Cultivator's Caravan", zone="hand")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(session, kolodin)
        self.prepare(session, mana={"C": 3, "W": 1})
        session.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(session)

        self.cast(session, "A", mount)
        self.until(session, lambda game: game.state.cards[mount.object_id].zone == "battlefield")
        self.assertFalse(is_saddled(session.state.cards[mount.object_id]))
        self.assertIsNone(self.resolve(session))
        current_mount = session.state.cards[mount.object_id]
        self.assertTrue(is_saddled(current_mount))
        self.assertFalse(current_mount.tapped)
        self.assertFalse(is_saddled(session.state.cards[kolodin.object_id]))

        self.cast(session, "A", vehicle)
        self.until(session, lambda game: game.state.cards[vehicle.object_id].zone == "battlefield")
        current_vehicle = session.state.cards[vehicle.object_id]
        self.assertEqual({"artifact"}, engine._type_parts(engine._effective_card_data(current_vehicle)["type_line"])[0])
        self.assertIn("haste", engine._combat_keywords(current_vehicle))
        pending, = session.state.stack
        self.assertEqual(current_vehicle.logical_object_id, pending.context["card_object_identity"])
        spectator = session.packet("pilot:D", full=True)
        visible, = spectator["state"]["stack"]
        self.assertEqual((pending.ref, "A"), (visible["id"], visible["ctl"]))
        self.assertNotIn("targets", visible)
        self.assertNotIn("card_object_identity", json.dumps(spectator))
        self.assertNotIn(bounce.ref, json.dumps(spectator))
        self.cast(session, "B", bounce, [kolodin.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[kolodin.object_id].zone)
        current_vehicle = session.state.cards[vehicle.object_id]
        types, subtypes, _ = engine._type_parts(engine._effective_card_data(current_vehicle)["type_line"])
        self.assertEqual(({"artifact", "creature"}, {"vehicle"}), (types, subtypes))
        self.assertNotIn("haste", engine._combat_keywords(current_vehicle))
        self.replay(session, load=True)

    def test_fleetwheel_entry_animation_expires_or_skips_the_departed_vehicle(self):
        for removed in (False, True):
            with self.subTest(removed=removed):
                session = self.session(70217106 + removed)
                engine = session.engine
                vehicle = self.add(engine, "Fleetwheel Cruiser", zone="hand")
                removal = self.add(engine, "Disenchant", seat="B", zone="hand")
                self.assert_closed(session, vehicle)
                self.prepare(session, mana={"C": 4})
                session.state.players["B"].mana_pool.update({"C": 1, "W": 1})
                self.checkpoint(session)
                self.cast(session, "A", vehicle)
                self.until(session, lambda game: game.state.cards[vehicle.object_id].zone == "battlefield")
                current = session.state.cards[vehicle.object_id]
                self.assertEqual({"artifact"}, engine._type_parts(engine._effective_card_data(current)["type_line"])[0])
                if removed:
                    self.cast(session, "B", removal, [vehicle.ref])
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual("graveyard", session.state.cards[vehicle.object_id].zone)
                else:
                    self.assertIsNone(self.resolve(session))
                    current = session.state.cards[vehicle.object_id]
                    types, subtypes, _ = engine._type_parts(engine._effective_card_data(current)["type_line"])
                    self.assertEqual(({"artifact", "creature"}, {"vehicle"}), (types, subtypes))
                    self.assertEqual((5, 3), tuple(engine._numeric_stat(current.object_id, stat)
                        for stat in ("power", "toughness")))
                    self.until(session, lambda game: game.state.active_player == "B" and game.state.step == "upkeep")
                    current = session.state.cards[vehicle.object_id]
                    self.assertEqual({"artifact"}, engine._type_parts(engine._effective_card_data(current)["type_line"])[0])
                self.replay(session, load=True)


@bind_witness_methods(
    SaddleNativeTests, "session", "checkpoint", "resolve", "replay", "prepare", "cast", "assert_closed",
    "until", "offers", "_pay_contributors",
)
class ContributorCatalogTests(unittest.TestCase):
    """Repeat the common contribution scenarios against the selected immutable catalog."""
    register_fixture_cards_on_add = True
    _contributors = SaddleNativeTests._contributors

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db

        # Keep the selected shared catalog visible to compact dependency discovery.
        DB_PATH = resolve_pinned_card_db()
        cls.db = CardDatabase(DB_PATH)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Contributors",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    def add(self, engine, name, **kwargs):
        # The bystander needs two power and no Vehicle or Mount subtype.
        # Burst untaps Gearshift Ace and raises its power from two to three.
        support = {"Generic Bound Body": "Grizzly Bears", "Generic Bound Growth": "Burst of Strength"}
        title = support.get(name, name)
        self.assertIs(engine.card_db, self.db)
        record = self.db.lookup(title, fuzzy=False)
        self.assertEqual(title, record.name)
        card = SaddleNativeTests.add(self, engine, title, **kwargs)
        self.assertEqual(record.oracle_id, card.oracle_id)
        return card

    def test_contributor_payments_in_selected_catalog(self):
        from common import resolve_pinned_card_db

        self.assertEqual(resolve_pinned_card_db().resolve(), self.db.path.resolve())
        for name, oid in self._contributors:
            self.assertEqual(name, self.db.by_oracle_id(oid).name)
            self.assertEqual(oid, self.db.lookup(name, fuzzy=False).oracle_id)
        # Verity Circle is absent from compact. Its APNAP case stays in the local fixture suite.
        for witness in (
            SaddleNativeTests.test_contributor_authority_and_paid_reference_cannot_be_omitted_or_retargeted,
            SaddleNativeTests.test_contributor_crew_uses_original_shared_main_phase_and_paid_identity,
            SaddleNativeTests.test_contributor_payment_ignores_an_ordinary_tap_and_wrong_cost_subtype,
            SaddleNativeTests.test_copying_crew_is_not_payment_but_copying_the_contribution_repeats_the_grant,
            SaddleNativeTests.test_countered_crew_retains_only_its_actual_payment_grant,
            SaddleNativeTests.test_main_phase_contributors_exclude_opposing_turn_and_own_combat,
            SaddleNativeTests.test_paid_vehicle_keeps_its_grant_when_the_contributor_leaves,
            SaddleNativeTests.test_power_cost_group_grants_only_the_paid_permanent_before_animation_and_expires,
            SaddleNativeTests.test_power_cost_published_receipt_fault_and_redirected_grant,
            SaddleNativeTests.test_power_cost_receipts_and_hidden_contributors_stay_out_of_public_views,
            SaddleNativeTests.test_power_cost_reference_rejects_swapped_permanent_payer_and_unrelated_taps,
            SaddleNativeTests.test_saddle_grant_cannot_follow_a_returned_mount,
            SaddleNativeTests.test_shared_power_cost_snapshot_uses_current_controller_and_rejects_false_windows,
            SaddleNativeTests.test_shared_saddle_partner_first_main_offer_payment_and_occupied_stack,
            SaddleNativeTests.test_shared_saddle_partner_refuses_opponent_and_premature_windows,
            SaddleNativeTests.test_untapped_contributor_can_pay_again_without_redirecting_the_first_grant,
        ):
            with self.subTest(witness=witness.__name__):
                witness(self)

    def test_gearshift_ace_deals_lethal_damage_before_its_blocker(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(702122810)
        ace = self.add(game.engine, "Gearshift Ace")
        self.assertEqual(self._contributors[0][1], ace.oracle_id)
        ace.acquired_control_turn_count = -1
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, game, ace)
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "attack", "attackers": {ace.ref: "B"}})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        block = {"action_id": "block", "blocks": {bear.ref: ace.ref}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", block)
        scenario.accepted_action(self, game.act, "pilot:B", block)
        game = self.replay(game, load=True)
        self.until(game, lambda g: g.state.cards[bear.object_id].zone == "graveyard")
        self.assertTrue(game.state.combat.first_strike_step)
        self.assertEqual(0, game.state.cards[ace.object_id].marked_damage)
        self.until(game, lambda g: g.state.step == "end_combat")
        self.assertEqual("battlefield", game.state.cards[ace.object_id].zone)
        self.replay(game, load=True)

    def test_speedway_fanatic_can_attack_on_the_turn_it_is_cast(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(702122811)
        fanatic = self.add(game.engine, "Speedway Fanatic", zone="hand")
        self.assertEqual(self._contributors[1][1], fanatic.oracle_id)
        bear = self.add(game.engine, "Grizzly Bears")
        bear.acquired_control_turn_count = game.state.players["A"].turns_begun
        scenario.prepare_checkpoint(self, game, fanatic, mana={"C": 1, "R": 1})
        turn = game.state.turn_sequence
        self.cast(game, "A", fanatic)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
        self.assertEqual((turn, "A"), (game.state.turn_sequence, game.state.active_player))
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual([fanatic.ref], [row["id"] for row in ctx["candidates"]])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "attack", "attackers": {bear.ref: "B", fanatic.ref: "B"},
        })
        before = game.state.players["B"].life
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "attack", "attackers": {fanatic.ref: "B"},
        })
        self.assertTrue(game.state.cards[fanatic.object_id].tapped)
        self.assertFalse(game.state.cards[bear.object_id].tapped)
        self.until(game, lambda g: g.state.step == "end_combat")
        self.assertEqual(before - 2, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_veteran_motorist_entry_scries_two_privately_and_restores_interrupted_order(self):
        from quorune.errors import GameRuleError
        from quorune.projection import StateProjector
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(702122812)
        motorist = self.add(game.engine, "Veteran Motorist", zone="hand")
        self.assertEqual(self._contributors[2][1], motorist.oracle_id)
        second = self.add(game.engine, "Grizzly Bears", zone="library", ref="private-motorist-second")
        first = self.add(game.engine, "Cloudshift", zone="library", ref="private-motorist-first")
        for card in (first, second):
            card.known_to.clear()
            card.revealed_to.clear()
        scenario.prepare_checkpoint(self, game, motorist, mana={"R": 1, "W": 1})
        before = list(game.state.players["A"].zones["library"])
        self.assertEqual([second.object_id, first.object_id], before[-2:])
        after = [first.object_id, *before[:-1]]
        self.cast(game, "A", motorist)
        self.assertEqual("semantic.choice", self.resolve(game).kind)

        def private(current):
            projector = StateProjector(current.engine.card_db, current.state)
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                output = json.dumps([current.packet(viewer, full=True), projector.event_page(viewer, newest=True)])
                for card in (first, second):
                    self.assertNotIn(card.ref, output)

        def pending(current):
            self.assertEqual("battlefield", current.state.cards[motorist.object_id].zone)
            self.assertEqual(before, current.state.players["A"].zones["library"])
            self.assertEqual(["A"], current.state.pending_decision.actors)
            ctx = current.packet("pilot:A", full=True)["decision"]["ctx"]
            self.assertEqual("scry", ctx["operation"])
            self.assertEqual([first.ref, second.ref], [row["id"] for row in ctx["objects"]])
            self.assertFalse(any(e.code == "library.scry" for e in current.state.events))
            private(current)

        pending(game)
        choice = {"action_id": "choose", "cards": {"top": [second.ref], "bottom": [first.ref]}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", choice)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "choose", "cards": {"top": [first.ref], "bottom": [first.ref]},
        })
        dispatch = game.engine._dispatch_semantic_event
        partial = []

        def interrupt(event, context, **kwargs):
            if event == "player.scried":
                partial.append((context["looked_count"], list(game.state.players["A"].zones["library"])))
                raise GameRuleError("Interrupted after scry partition")
            return dispatch(event, context, **kwargs)

        with patch.object(game.engine, "_dispatch_semantic_event", side_effect=interrupt):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", choice)
        self.assertEqual([(2, after)], partial)
        pending(game)
        game = self.replay(game, load=True)
        pending(game)
        scenario.accepted_action(self, game.act, "pilot:A", choice)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(after, game.state.players["A"].zones["library"])
        event, = [e for e in game.state.events if e.code == "library.scry"]
        self.assertEqual(("A", 2, 1), (event.actor, event.details["count"], event.details["bottom_count"]))
        private(game)
        restored = self.replay(game, load=True)
        self.assertEqual(after, restored.state.players["A"].zones["library"])
        private(restored)

    def test_departed_contributors_still_grant_their_keyword_to_the_paid_vehicle(self):
        for index, keyword in enumerate(("first strike", "haste")):
            name, oid = self._contributors[index]
            with self.subTest(oracle_id=oid):
                game = self.session(702122813 + index)
                vehicle = self.add(game.engine, "Cultivator's Caravan")
                payer = self.add(game.engine, name)
                self.assertEqual(oid, payer.oracle_id)
                helper = self.add(game.engine, "Grizzly Bears")
                bounce = self.add(game.engine, "Unsummon", zone="hand")
                scenario.prepare_checkpoint(self, game, vehicle, payer, mana={"U": 1})
                self._pay_contributors(game, vehicle, "crew", [payer, helper])
                activation, grant = game.state.stack
                self.assertEqual((vehicle.object_id, payer.object_id),
                                 (activation.source_object_id, grant.source_object_id))
                initial = payer.logical_object_id
                self.cast(game, "A", bounce, [payer.ref])
                self.until(game, lambda g: len(g.state.stack) == 2)
                self.assertEqual("hand", game.state.cards[payer.object_id].zone)
                self.assertNotEqual(initial, game.state.cards[payer.object_id].logical_object_id)
                game = self.replay(game, load=True)

                def keywords():
                    return game.engine._combat_keywords(game.state.cards[vehicle.object_id])

                self.assertNotIn(keyword, keywords())
                self.until(game, lambda g: len(g.state.stack) == 1)
                self.assertEqual(activation.ref, game.state.stack[-1].ref)
                self.assertIn(keyword, keywords())
                self.assertIsNone(self.resolve(game))
                self.assertIn(keyword, keywords())
                # Unsummon returned the contributor to A's full hand. Discard the
                # offered excess from the other cards before advancing to upkeep.
                self.until(game, lambda g: g.state.pending_decision.kind == "cleanup.discard")
                self.assertEqual(["A"], game.state.pending_decision.actors)
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertGreater(ctx["count"], 0)
                available = [row["id"] for row in ctx["hand"] if row["id"] != payer.ref]
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": "discard", "cards": available[:ctx["count"]],
                })
                self.assertEqual("hand", game.state.cards[payer.object_id].zone)
                self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
                self.assertNotIn(keyword, keywords())
                self.replay(game, load=True)
