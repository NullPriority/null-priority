from __future__ import annotations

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
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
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
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        owner = next(row for row in raw["capabilities"] if row["id"] == SADDLE_CAPABILITY)
        owner.update(status="blocked", blockers=["withdrawn for the dependency witness"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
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
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        owner = next(row for row in raw["capabilities"] if row["id"] == "trigger.event.normalized_zone_change")
        owner.update(status="blocked", blockers=["withdrawn for the dependency witness"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        for text in (ENTRY_SADDLE, ENTRY_ANIMATION):
            self.assertNotEqual("exact", self.compile(text, registry=registry).status)
        self.assertEqual("exact", self.compile("Flying", registry=registry).status)

    def test_entry_permanent_result_lowering_omission_is_killed(self):
        for text in (ENTRY_SADDLE, ENTRY_ANIMATION):
            with self.subTest(text=text):
                self.assertEqual("exact", self.compile(text).status)
                with patch("quorune.compiler.occurrence_object_results.entry_permanent_result", return_value=None):
                    self.assertNotEqual("exact", self.compile(text).status)


class SaddleNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = bound.BoundEffectProgramRuntimeTests.session
    add = bound.BoundEffectProgramRuntimeTests.add
    checkpoint = bound.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound.BoundEffectProgramRuntimeTests.resolve
    replay = bound.BoundEffectProgramRuntimeTests.replay
    prepare = actions.SelfPublicZoneRuntimeTests.prepare
    cast = actions.SelfPublicZoneRuntimeTests.cast
    assert_closed = actions.SelfPublicZoneRuntimeTests.assert_closed
    until = turns.RingNativeActionTests.until

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "saddle.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/crew-power-bonus-cards.json",
            ROOT / "tests/fixtures/ordinary-saddle-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Saddle", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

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

    def test_actual_saddle_pays_signed_power_and_seals_attack_before_cleanup(self):
        session, mount, helpers = self.fixture(70217101)
        engine = session.engine
        unsaddled = self.add(engine, "Dracosaur Auxiliary")
        unsaddled.acquired_control_turn_count = -1
        negative = crew_actions.OrdinaryCrewRuntimeTests.creature(engine, "A", "Negative saddle helper", -2)
        self.assert_closed(session, unsaddled)
        self.prepare(session)
        self.checkpoint(session)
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
        self.assert_closed(session, blink)
        self.prepare(session, mana={"W": 1})
        self.checkpoint(session)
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
        self.prepare(session)
        self.checkpoint(session)
        action, = self.offers(session, mount)
        result = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [card.ref for card in helpers[:2]]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        result = session.act("pilot:A", {"action_id": "attack", "attackers": {mount.ref: "B"}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        self.assertIsNone(session.packet("pilot:D", full=True)["decision"])
        result = session.act("pilot:A", {"action_id": "choose", "targets": ["D"]})
        self.assertTrue(result.ok, result.summary)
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
        self.prepare(session, mana={"C": 1, "W": 1})
        self.checkpoint(session)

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
        result = session.act("pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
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
                self.prepare(session)
                self.checkpoint(session)
                action = next(row for row in self.offers(session, source)
                              if any(item["k"] == kind for item in row.get("cost_summary", {}).get("choose_cost", ())))
                response = {"action_id": action["id"], "cost_cards": [payer.ref]}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:B", response).ok)
                self.assertFalse(session.act("pilot:A", {**response, "cost_cards": [foreign.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", response)
                self.assertTrue(accepted.ok, accepted.summary)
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
                self.prepare(session, mana={"C": 3, "W": 1})
                self.checkpoint(session)
                action = next(row for row in self.offers(session, source) if row.get("target_schema"))
                request = {"action_id": action["id"], "targets": [vehicle.ref], "pay": "auto"}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:B", request).ok)
                self.assertFalse(session.act("pilot:A", {**request, "targets": [creature.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertNotIn("creature", engine._type_parts(engine._effective_card_data(vehicle)["type_line"])[0])
                accepted = session.act("pilot:A", request)
                self.assertTrue(accepted.ok, accepted.summary)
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
        self.prepare(session, mana={"C": 3})
        self.checkpoint(session)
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
        outcome = session.act("pilot:A", command)
        self.assertTrue(outcome.ok, outcome.summary)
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
        self.prepare(session, actor="B", active="B", mana={"C": 5, "R": 1, "W": 1})
        self.checkpoint(session)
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
                self.assert_closed(session, source)
                self.prepare(session)
                self.checkpoint(session)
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
        self.prepare(session)
        self.checkpoint(session)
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
        self.prepare(session, mana={"W": 1})
        self.checkpoint(session)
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
        result = session.act("pilot:A", exact)
        self.assertTrue(result.ok, result.summary)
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
        self.prepare(session, mana={"C": 3, "W": 1})
        self.checkpoint(session)
        action, = self.offers(session, source)
        outcome = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(outcome.ok, outcome.summary)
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
        self.prepare(session, mana={"C": 4})
        self.checkpoint(session)
        self.cast(session, "A", ship)
        decision = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        result = session.act("pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.assertTrue(result.ok, result.summary)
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
        result = session.act("pilot:B", {"action_id": "block", "blocks": {}})
        self.assertTrue(result.ok, result.summary)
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
        result = session.act("pilot:A", choice)
        self.assertTrue(result.ok, result.summary)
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
                self.prepare(session)
                self.checkpoint(session)

                def crew(*payers):
                    offer = next(row for row in self.offers(session, source)
                                 if any(option["k"] == "crew" for option in row.get("cost_summary", {}).get("choose_cost", ())))
                    result = session.act("pilot:A", {"action_id": offer["id"],
                                                      "cost_cards": [card.ref for card in payers]})
                    self.assertTrue(result.ok, result.summary)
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
                result = session.act("pilot:B", {"action_id": "block", "blocks": {}})
                self.assertTrue(result.ok, result.summary)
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
                self.prepare(session, mana={"W": 4, "C": 1})
                self.checkpoint(session)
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
                placed = session.act("pilot:A", {"action_id": "choose",
                                                  "counter_allocation": {vehicle.ref: 3, other_ref: 1}})
                self.assertTrue(placed.ok, placed.summary)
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
        paid = session.act("pilot:A", {"action_id": offer["id"], "cost_cards": refs})
        self.assertTrue(paid.ok, paid.summary)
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
        self.prepare(session, actor=previous, active=previous)
        self.checkpoint(session)

        self.until(session, lambda game: game.state.active_player == "A" and game.state.step == "upkeep")
        decision = self.resolve(session)
        self.assertEqual(["A"], decision.actors)
        departure = session.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(departure.ok, departure.summary)
        self.assertEqual("exile", session.state.cards[god.object_id].zone)
        original_exile = session.state.cards[god.object_id].logical_object_id
        self.until(session, lambda game: game.state.phase == "precombat_main" and game.state.priority_player == "A")
        played = session.act("pilot:A", {"action_id": f"play-land:{wilds.ref}"})
        self.assertTrue(played.ok, played.summary)
        decision = self.resolve(session)
        self.assertEqual(["A"], decision.actors)
        session = self.replay(session, load=True)
        counter = session.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(counter.ok, counter.summary)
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
        returned = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(returned.ok, returned.summary)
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
        self.prepare(session, mana={"U": 1})
        self.checkpoint(session)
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
        played = session.act("pilot:A", {"action_id": f"play-land:{top[0].ref}"})
        self.assertTrue(played.ok, played.summary)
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
                self.assert_closed(session, wipe)
                self.prepare(session, mana={"W": 2, "C": 2})
                self.checkpoint(session)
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
        self.prepare(session, actor=previous, active=previous)
        self.checkpoint(session)
        self.until(session, lambda game: game.state.active_player == "A" and game.state.step == "upkeep")
        offer, = self.offers(session, source)
        activation = session.act("pilot:A", {"action_id": offer["id"]})
        self.assertTrue(activation.ok, activation.summary)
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
        self.assert_closed(session, plow)
        self.prepare(session)
        self.checkpoint(session)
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
                self.assert_closed(session, surveyor)
                self.prepare(session)
                self.checkpoint(session)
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
        self.prepare(session)
        self.checkpoint(session)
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
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.assertTrue(chosen.ok, chosen.summary)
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
                self.prepare(session, actor=previous, active=previous)
                self.checkpoint(session)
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
        self.assert_closed(session, rider)
        self.prepare(session, mana={"U": 8})
        self.checkpoint(session)
        self.cast(session, "A", rider)
        self.assertIsNone(self.resolve(session))
        vehicle, = [row for row in session.state.cards.values() if row.is_token and row.zone == "battlefield"
                    and row.ref not in flying_refs]
        effective = session.engine._effective_card_data(vehicle)
        self.assertEqual(("3", "2"), (effective["power"], effective["toughness"]))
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
                self.assert_closed(session, ace)
                self.prepare(session)
                self.checkpoint(session)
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
        self.assert_closed(session, katsumasa)
        self.prepare(session, mana={"U": 6})
        self.checkpoint(session)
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
                self.assert_closed(session, elders)
                self.prepare(session)
                self.checkpoint(session)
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
                self.assert_closed(session, spell)
                self.prepare(session, mana={"C": 1, "W": 1})
                self.checkpoint(session)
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
        self.prepare(session, mana={"U": 5})
        self.checkpoint(session)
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
        paid = session.act("pilot:A", {"action_id": activation["id"]})
        self.assertTrue(paid.ok, paid.summary)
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
        cast = session.act("pilot:A", {"action_id": "choose", "choice": "cast",
                                       "cast": {"card": artifact.ref, "cost_option": option["id"]}})
        self.assertTrue(cast.ok, cast.summary)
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
                self.assert_closed(session, bankbuster)
                self.prepare(session, mana={"C": 2})
                self.checkpoint(session)
                offer = next(row for row in self.offers(session, bankbuster)
                             if "Draw a card" in row["label"])
                hand = len(session.state.players["A"].zones["hand"])
                acted = session.act("pilot:A", {"action_id": offer["id"]})
                self.assertTrue(acted.ok, acted.summary)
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
                self.assert_closed(session, anchor)
                self.prepare(session, mana={"U": 2, "C": 2})
                self.checkpoint(session)
                cast = session.act("pilot:A", {"action_id": f"cast:{anchor.ref}",
                                               "sacrifice_cards": [cost.ref], "pay": "auto"})
                self.assertTrue(cast.ok, cast.summary)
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
                    scrubbed = session.act("pilot:A", {"action_id": "choose",
                        "cards": {"top": list(schema["legal_refs"]), "bottom": []}})
                    self.assertTrue(scrubbed.ok, scrubbed.summary)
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
        self.assert_closed(session, vehicle)
        self.prepare(session, mana={"W": 2, "C": 3})
        self.checkpoint(session)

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
        self.prepare(session, actor="A", active=previous, mana={"W": 1, "U": 1, "C": 2})
        self.checkpoint(session)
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
                self.assert_closed(session, vehicle)
                self.prepare(session, mana={"C": 2})
                self.checkpoint(session)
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

    def test_captured_counter_keyword_grants_only_the_selected_creature_tokens(self):
        session = self.session(608_002_641)
        engine = session.engine
        salvager = self.add(engine, "Sandstorm Salvager")
        salvager.acquired_control_turn_count = -1
        self.add(engine, "Solemnity", seat="C")
        unchanged = self.add(engine, "Phyrexian Walker")
        token_data = {"type_line": "Token Creature — Soldier", "power": "1", "toughness": "1"}
        engine.create_token("A", name="Controlled Soldier", characteristics=token_data)
        engine.create_token("B", name="Foreign Soldier", characteristics=token_data)
        allied, = [card for card in session.state.cards.values() if card.is_token and card.controller == "A"]
        foreign, = [card for card in session.state.cards.values() if card.is_token and card.controller == "B"]
        self.assert_closed(session, salvager)
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)

        offer, = self.offers(session, salvager)
        activated = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(activated.ok, activated.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        for original in (allied, foreign, unchanged):
            live = session.state.cards[original.object_id]
            self.assertEqual(0, live.counters.get("+1/+1", 0))
            self.assertEqual(original is allied, "trample" in session.engine._combat_keywords(live))
        self.until(session, lambda game: game.state.active_player != "A")
        self.assertNotIn("trample", session.engine._combat_keywords(session.state.cards[allied.object_id]))
        self.replay(session, load=True)

    def test_captured_counter_keyword_excludes_the_entering_and_attacking_source(self):
        session = self.session(608_002_642)
        engine = session.engine
        source = self.add(engine, "Spider-Man, Miles Morales", zone="hand")
        self.add(engine, "Fervor")
        allied = self.add(engine, "Generic Bound Body")
        foreign = self.add(engine, "Generic Bound Body", seat="B", ref="foreign-counter-cohort")
        self.assert_closed(session, source)
        self.prepare(session, mana={"W": 3, "U": 3, "B": 3, "R": 3, "G": 3, "C": 5})
        self.checkpoint(session)

        self.cast(session, "A", source)
        self.assertIsNone(self.resolve(session))
        for original in (source, allied, foreign):
            live = session.state.cards[original.object_id]
            self.assertEqual(int(original is allied), live.counters.get("+1/+1", 0))
            self.assertEqual(original is not foreign, "trample" in engine._combat_keywords(live))
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        live = session.state.cards[source.object_id]
        attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {live.ref: "B"}})
        self.assertTrue(attacked.ok, attacked.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, session.state.cards[allied.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, session.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.replay(session, load=True)

    def test_captured_counter_keyword_uses_the_printed_loyalty_price_and_counter_amount(self):
        for name, delta, amount, keyword in (
            ("Ajani Goldmane", -1, 1, "vigilance"),
            ("Domri, City Smasher", -8, 3, "trample"),
        ):
            with self.subTest(name=name):
                session = self.session(608_002_643 - delta)
                engine = session.engine
                walker = self.add(engine, name)
                walker.counters["loyalty"] = 10
                allied = self.add(engine, "Phyrexian Walker")
                foreign = self.add(engine, "Phyrexian Walker", seat="D", ref="foreign-loyalty-cohort")
                self.assert_closed(session, walker)
                self.prepare(session)
                self.checkpoint(session)
                ability, = [ability for ability in engine._activated_abilities(walker) if ability.loyalty_delta == delta]
                activated = session.act("pilot:A", {"action_id": f"activate:{walker.ref}:{ability.ability_id}"})
                self.assertTrue(activated.ok, activated.summary)
                self.assertEqual(10 + delta, session.state.cards[walker.object_id].counters["loyalty"])
                self.assertIsNone(self.resolve(session))

                live = session.state.cards[allied.object_id]
                self.assertEqual(amount, live.counters.get("+1/+1", 0))
                self.assertIn(keyword, engine._combat_keywords(live))
                other = session.state.cards[foreign.object_id]
                self.assertEqual(0, other.counters.get("+1/+1", 0))
                self.assertNotIn(keyword, engine._combat_keywords(other))
                self.replay(session, load=True)


    def test_captured_counter_keyword_finishes_before_the_ring_bearer_choice(self):
        session = self.session(608_002_656)
        engine = session.engine
        spell = self.add(engine, "Now for Wrath, Now for Ruin!", zone="hand")
        allied = self.add(engine, "Phyrexian Walker")
        foreign = self.add(engine, "Phyrexian Walker", seat="B", ref="foreign-ring-cohort")
        self.assert_closed(session, spell)
        self.prepare(session, mana={"C": 3, "W": 1})
        self.checkpoint(session)
        self.cast(session, "A", spell)
        decision = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(1, session.state.cards[allied.object_id].counters.get("+1/+1", 0))
        self.assertIn("vigilance", engine._combat_keywords(session.state.cards[allied.object_id]))
        self.assertEqual(0, session.state.cards[foreign.object_id].counters.get("+1/+1", 0))
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "objects": [allied.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.replay(session, load=True)



    def test_life_defined_avatar_declares_its_current_player_value(self):
        session = self.session(608_002_657)
        engine = session.engine
        walker = self.add(engine, "Ajani Goldmane")
        walker.counters["loyalty"] = 10
        session.state.players["A"].life = 17
        self.assert_closed(session, walker)
        self.prepare(session)
        self.checkpoint(session)
        ability, = [ability for ability in engine._activated_abilities(walker) if ability.loyalty_delta == -6]
        activated = session.act("pilot:A", {"action_id": f"activate:{walker.ref}:{ability.ability_id}"})
        self.assertTrue(activated.ok, activated.summary)
        self.assertIsNone(self.resolve(session))
        avatar, = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual("Avatar Token", engine.display_name(avatar.object_id))
        self.assertEqual((17, 17), tuple(engine._numeric_stat(avatar.object_id, stat) for stat in ("power", "toughness")))
        self.replay(session, load=True)

    def test_committed_mill_observers_use_separate_creature_groups_and_one_nonland_trigger(self):
        session = self.session(603_702_889)
        engine = session.engine
        queen = self.add(engine, "Mirelurk Queen")
        zellix = self.add(engine, "Zellix, Sanity Flayer")
        raul = self.add(engine, "Raul, Trouble Shooter")
        raul.acquired_control_turn_count = -1
        repeat = self.add(engine, "Mind Sculpt", zone="hand")
        self.add(engine, "Grizzly Bears", seat="C", zone="library", ref="mill-second-c")
        for seat, name in zip("ABCD", ("Phyrexian Walker", "Grizzly Bears", "Lightning Bolt", "Plains"), strict=True):
            card = self.add(engine, name, seat=seat, zone="library", ref="mill-observer-first-" + seat)
            card.known_to = []
            card.revealed_to = []
        for card in (queen, zellix, raul, repeat):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 1, "U": 1})
        self.checkpoint(session)

        before = len(session.state.players["A"].zones["hand"])
        offer, = self.offers(session, raul)
        activated = session.act("pilot:A", {"action_id": offer["id"]})
        self.assertTrue(activated.ok, activated.summary)
        pending = self.resolve(session)
        self.assertEqual(("trigger.order", ["A"]), (pending.kind, pending.actors))
        triggers = [item for batch in session.state.pending_trigger_batches for item in batch.items]
        creature_mill = [item for item in triggers if item.source_object_id == zellix.object_id]
        self.assertEqual({"A", "B"}, {item.event_facts["player"] for item in creature_mill})
        self.assertEqual(2, len(creature_mill))
        self.assertEqual(1, sum(item.source_object_id == queen.object_id for item in triggers))
        session = self.replay(session, load=True)

        def settled(game):
            state = game.state
            return not state.stack and not state.pending_trigger_batches and state.pending_decision.kind == "priority"

        self.until(session, settled)
        tokens = [card for card in session.state.cards.values() if card.is_token and card.controller == "A"]
        self.assertEqual(2, len(tokens))
        self.assertEqual(before + 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(1, session.state.cards[queen.object_id].counters.get("+1/+1"))

        self.cast(session, "A", repeat, ("C",))
        self.until(session, settled)
        tokens = [card for card in session.state.cards.values() if card.is_token and card.controller == "A"]
        self.assertEqual(3, len(tokens))
        self.assertEqual(before, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(1, session.state.cards[queen.object_id].counters.get("+1/+1"))
        self.replay(session, load=True)

    def test_qualified_mill_hand_uses_the_attackers_artifact_creature_or_vehicle_subset(self):
        session = self.session(701_017_440)
        engine = session.engine
        source = self.add(engine, "Szarekh, the Silent King")
        source.acquired_control_turn_count = -1
        vehicle = self.add(engine, "Cultivator's Caravan", zone="library")
        artifact_creature = self.add(engine, "Phyrexian Walker", zone="library")
        artifact = self.add(engine, "Sol Ring", zone="library")
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)

        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}})
        self.assertTrue(attacked.ok, attacked.summary)
        decision = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({vehicle.ref, artifact_creature.ref}, {row["id"] for row in rows})
        self.assertEqual("graveyard", session.state.cards[artifact.object_id].zone)
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        for actor, cards in (("B", [vehicle.ref]), ("A", [artifact.ref]), ("A", [vehicle.ref, artifact_creature.ref])):
            denied = session.act(f"pilot:{actor}", {"action_id": "choose", "cards": cards})
            self.assertFalse(denied.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        chosen = session.act("pilot:A", {"action_id": "choose", "cards": [vehicle.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[vehicle.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[artifact_creature.object_id].zone)
        self.replay(session, load=True)

    def test_qualified_mill_hand_uses_the_replaced_public_count_before_ordered_life_gain(self):
        session = self.session(701_017_441)
        engine = session.engine
        spell = self.add(engine, "Seed of Hope", zone="hand")
        bruvac = self.add(engine, "Bruvac the Grandiloquent", seat="B")
        permanent = [self.add(engine, name, zone="library", ref=f"seed-permanent-{index}")
                     for index, name in enumerate(("Generic Bound Body", "Phyrexian Walker", "Plains"))]
        instant = self.add(engine, "Lightning Bolt", zone="library")
        self.assert_closed(session, bruvac)
        self.assert_closed(session, spell)
        self.prepare(session, mana={"G": 1})
        self.checkpoint(session)

        self.cast(session, "A", spell)
        pending = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({card.ref for card in permanent}, {row["id"] for row in rows})
        self.assertEqual("graveyard", session.state.cards[instant.object_id].zone)
        self.assertEqual(40, session.state.players["A"].life)
        session = self.replay(session, load=True)
        skipped = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(skipped.ok, skipped.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(42, session.state.players["A"].life)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "graveyard" for card in permanent))
        self.replay(session, load=True)

    def test_qualified_mill_hand_entry_keeps_only_its_printed_types_and_original_result(self):
        session = self.session(701_017_442)
        engine = session.engine
        source = self.add(engine, "Dredger's Insight", zone="hand")
        foreign = self.add(engine, "Sol Ring", seat="B", zone="graveyard", ref="unlinked-mill-artifact")
        eligible = [self.add(engine, name, zone="library", ref=f"dredger-card-{index}")
                    for index, name in enumerate(("Sol Ring", "Generic Bound Body", "Plains"))]
        self.add(engine, "Lightning Bolt", zone="library")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 5, "B": 4, "G": 4, "U": 4})
        self.checkpoint(session)

        self.cast(session, "A", source)
        pending = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({card.ref for card in eligible}, {row["id"] for row in rows})
        denied = session.act("pilot:A", {"action_id": "choose", "cards": [foreign.ref]})
        self.assertFalse(denied.ok)
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "cards": [eligible[0].ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[eligible[0].object_id].zone)
        self.replay(session, load=True)

    def test_qualified_mill_hand_activation_resolves_after_sacrificing_its_source(self):
        session = self.session(701_017_443)
        engine = session.engine
        source = self.add(engine, "Eerie Gravestone")
        creature = self.add(engine, "Generic Bound Body", zone="library")
        others = [self.add(engine, name, zone="library", ref=f"gravestone-mill-{index}")
                  for index, name in enumerate(("Lightning Bolt", "Sol Ring", "Plains"))]
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 1, "B": 1})
        self.checkpoint(session)

        offer, = self.offers(session, source)
        activated = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(activated.ok, activated.summary)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        pending = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({creature.ref}, {row["id"] for row in rows})
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "cards": [creature.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[creature.object_id].zone)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "graveyard" for card in others))
        self.replay(session, load=True)

    def test_mill_hand_fallback_places_the_source_counter_only_when_the_player_declines(self):
        for take_card in (False, True):
            with self.subTest(take_card=take_card):
                session = self.session(701_017_450 + take_card)
                engine = session.engine
                source = self.add(engine, "Blanchwood Prowler", zone="hand")
                creature = self.add(engine, "Generic Bound Body", zone="library")
                land = self.add(engine, "Plains", zone="library")
                self.add(engine, "Lightning Bolt", zone="library")
                self.assert_closed(session, source)
                self.prepare(session, mana={"G": 2, "C": 4})
                self.checkpoint(session)
                self.cast(session, "A", source)
                pending = self.resolve(session)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                choice = session.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual({land.ref}, {entry["id"] for entry in choice["objects"]})
                refused = session.act("pilot:A", {"action_id": "choose", "cards": [creature.ref]})
                self.assertFalse(refused.ok)
                session = self.replay(session, load=True)
                chosen = session.act("pilot:A", {"action_id": "choose", "cards": [land.ref] if take_card else []})
                self.assertTrue(chosen.ok, chosen.summary)
                self.assertIsNone(self.resolve(session))
                live = session.state.cards[source.object_id]
                self.assertEqual(int(not take_card), live.counters.get("+1/+1", 0))
                self.assertEqual("hand" if take_card else "graveyard", session.state.cards[land.object_id].zone)
                self.replay(session, load=True)

    def test_mill_hand_fallback_uses_both_plains_and_the_printed_creature_mana_value(self):
        session = self.session(701_017_452)
        engine = session.engine
        source = self.add(engine, "Airlift Chaplain", zone="hand")
        plains = self.add(engine, "Plains", zone="library")
        cheap = self.add(engine, "Generic Bound Body", zone="library")
        expensive = self.add(engine, "Mirelurk Queen", zone="library")
        self.assert_closed(session, source)
        self.prepare(session, mana={"W": 4, "C": 6})
        self.checkpoint(session)
        self.cast(session, "A", source)
        pending = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        choice = session.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({plains.ref, cheap.ref}, {entry["id"] for entry in choice["objects"]})
        rejected = session.act("pilot:A", {"action_id": "choose", "cards": [expensive.ref]})
        self.assertFalse(rejected.ok)
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "cards": [cheap.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[cheap.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[expensive.object_id].zone)
        self.assertEqual(0, session.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.replay(session, load=True)

    def test_mill_hand_fallback_requires_the_eligible_land_and_makes_treasure_when_absent(self):
        for has_land in (False, True):
            with self.subTest(has_land=has_land):
                session = self.session(701_017_453 + has_land)
                engine = session.engine
                source = self.add(engine, "Patient Naturalist", zone="hand")
                model = self.add(engine, "Plains" if has_land else "Sol Ring", zone="library")
                self.add(engine, "Generic Bound Body", zone="library")
                self.add(engine, "Lightning Bolt", zone="library")
                self.assert_closed(session, source)
                self.prepare(session, mana={"G": 4, "C": 6})
                self.checkpoint(session)
                self.cast(session, "A", source)
                pending = self.resolve(session)
                if has_land:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    choice = session.packet("pilot:A", full=True)["decision"]["ctx"]
                    self.assertEqual({model.ref}, {entry["id"] for entry in choice["objects"]})
                    refused = session.act("pilot:A", {"action_id": "choose", "cards": []})
                    self.assertFalse(refused.ok)
                    session = self.replay(session, load=True)
                    chosen = session.act("pilot:A", {"action_id": "choose", "cards": [model.ref]})
                    self.assertTrue(chosen.ok, chosen.summary)
                    self.assertIsNone(self.resolve(session))
                else:
                    self.assertIsNone(pending)
                treasures = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"
                             and card.controller == "A" and card.printed_name == "Treasure Token"]
                self.assertEqual(int(not has_land), len(treasures))
                self.assertEqual("hand" if has_land else "graveyard", session.state.cards[model.object_id].zone)
                self.replay(session, load=True)

    def test_optional_subtype_modifier_samples_only_current_controlled_allies(self):
        session = self.session(611_603_118)
        engine = session.engine
        source = self.add(engine, "Seascape Aerialist", zone="hand")
        ally = self.add(engine, "Expedition Envoy", ref="existing-rally-ally")
        incoming = self.add(engine, "Expedition Envoy", zone="hand", ref="later-rally-ally")
        foreign = self.add(engine, "Expedition Envoy", seat="B", ref="foreign-rally-ally")
        bystander = self.add(engine, "Generic Bound Body", ref="non-ally-rally-bystander")
        self.assert_closed(session, source)
        self.prepare(session, mana={"W": 2, "U": 2, "C": 8})
        self.checkpoint(session)

        self.cast(session, "A", source)
        pending = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        refused = session.act("pilot:B", {"action_id": "choose", "choice": "apply"})
        self.assertFalse(refused.ok)
        session = self.replay(session, load=True)
        applied = session.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(applied.ok, applied.summary)
        self.assertIsNone(self.resolve(session))

        def flying(card):
            return "flying" in session.engine._combat_keywords(session.state.cards[card.object_id])

        self.assertTrue(flying(ally))
        self.assertTrue(flying(source))
        self.assertFalse(flying(foreign))
        self.assertFalse(flying(bystander))
        self.cast(session, "A", incoming)
        pending = self.resolve(session)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertFalse(flying(incoming))
        declined = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(declined.ok, declined.summary)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(flying(incoming))
        self.assertTrue(flying(ally))
        self.until(session, lambda game: game.state.active_player != "A")
        self.assertFalse(flying(source))
        self.assertFalse(flying(ally))
        self.replay(session, load=True)

    def test_optional_subtype_modifier_applies_the_printed_power_adjustment_only_to_allies(self):
        session = self.session(611_603_119)
        engine = session.engine
        source = self.add(engine, "Akoum Battlesinger", zone="hand")
        ally = self.add(engine, "Expedition Envoy")
        bystander = self.add(engine, "Generic Bound Body")
        self.assert_closed(session, source)
        self.prepare(session, mana={"R": 2, "C": 3})
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        before = {card.object_id: tuple(engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))
                  for card in (source, ally, bystander)}
        accepted = session.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        for card in (source, ally, bystander):
            power, toughness = before[card.object_id]
            self.assertEqual((power + int(card is not bystander), toughness),
                             tuple(engine._numeric_stat(card.object_id, field) for field in ("power", "toughness")))
        self.replay(session, load=True)

    def test_first_graveyard_land_arrival_uses_turn_history_before_the_source_enters(self):
        for initially_present in (False, True):
            with self.subTest(initially_present=initially_present):
                session = self.session(603_006_910 + initially_present)
                engine = session.engine
                source = self.add(engine, "Crawling Sensation",
                                  zone="battlefield" if initially_present else "hand")
                first = self.add(engine, "Tome Scour", zone="hand", ref="first-history-land-mill")
                second = self.add(engine, "Tome Scour", zone="hand", ref="later-history-land-mill")
                for index in range(10):
                    self.add(engine, "Plains", zone="library", ref=f"history-land-{index}")
                self.assert_closed(session, source)
                self.assert_closed(session, first)
                self.prepare(session, mana={"U": 2, "G": 1, "C": 3})
                self.checkpoint(session)

                def tokens():
                    return [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"
                            and card.controller == "A" and card.printed_name == "Insect Token"]

                self.cast(session, "A", first, ("A",))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(int(initially_present), len(tokens()))
                session = self.replay(session, load=True)
                if not initially_present:
                    self.cast(session, "A", source)
                    self.assertIsNone(self.resolve(session))
                self.cast(session, "A", second, ("A",))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(int(initially_present), len(tokens()))
                self.replay(session, load=True)

    def test_grouped_graveyard_arrival_creates_one_token_with_all_three_printed_colors(self):
        session = self.session(603_006_913)
        engine = session.engine
        source = self.add(engine, "Sand Scout")
        spell = self.add(engine, "Tome Scour", zone="hand", ref="own-three-color-mill")
        foreign = self.add(engine, "Tome Scour", zone="hand", ref="foreign-three-color-mill")
        for seat in "AB":
            for index in range(5):
                self.add(engine, "Plains", seat=seat, zone="library", ref=f"scout-milled-{seat}-{index}")
        self.assert_closed(session, source)
        self.prepare(session, mana={"U": 2})
        self.checkpoint(session)

        self.cast(session, "A", foreign, ("B",))
        self.assertIsNone(self.resolve(session))
        self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in session.state.cards.values()))
        session = self.replay(session, load=True)
        self.cast(session, "A", spell, ("A",))
        self.assertIsNone(self.resolve(session))
        token, = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual("A", token.controller)
        visible = session.engine._effective_card_data(token)
        self.assertEqual({"W", "R", "G"}, set(visible["colors"]))
        self.assertEqual({"sand", "warrior"}, session.engine._type_parts(visible["type_line"])[1])
        self.assertEqual((1, 1), tuple(session.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")))
        self.replay(session, load=True)

    def test_first_attack_combat_untaps_godo_and_controlled_samurai_once(self):
        session = self.session(500_005_610)
        engine = session.engine
        source = self.add(engine, "Godo, Bandit Warlord")
        source.acquired_control_turn_count = -1
        samurai = self.add(engine, "Devoted Retainer", ref="godo-controlled-samurai")
        foreign = self.add(engine, "Devoted Retainer", seat="B", ref="godo-foreign-samurai")
        bystander = self.add(engine, "Generic Bound Body", ref="godo-controlled-non-samurai")
        for card in (samurai, foreign, bystander):
            card.tapped = True
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)

        def attack():
            self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
            decision = session.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}})
            self.assertTrue(decision.ok, decision.summary)

        attack()
        self.assertTrue(session.state.cards[source.object_id].tapped)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertFalse(session.state.cards[samurai.object_id].tapped)
        self.assertTrue(session.state.cards[foreign.object_id].tapped)
        self.assertTrue(session.state.cards[bystander.object_id].tapped)
        self.assertEqual(1, session.state.extra_combat_phases)
        attack()
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(0, session.state.extra_combat_phases)
        self.replay(session, load=True)

    def test_first_attack_combat_rechecks_delirium_before_the_legal_untap(self):
        scenarios = ("resolves", "graveyard_exiled", "source_leaves", "ineligible_at_attack")
        for index, scenario in enumerate(scenarios):
            with self.subTest(scenario=scenario):
                session = self.session(500_005_612 + index)
                engine = session.engine
                source = self.add(engine, "Fear of Missing Out")
                source.acquired_control_turn_count = -1
                creature = self.add(engine, "Generic Bound Body", ref="delirium-untap-target")
                creature.tapped = True
                crypt = self.add(engine, "Tormod's Crypt", seat="B")
                bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
                types = ("Plains", "Generic Bound Body", "Lightning Bolt", "Sol Ring")
                available = types[:-1] if scenario == "ineligible_at_attack" else types
                for count, name in enumerate(available):
                    self.add(engine, name, zone="graveyard", ref=f"fear-type-{count}")
                self.assert_closed(session, source)
                self.assert_closed(session, crypt)
                if scenario == "source_leaves":
                    self.add(engine, "Island", seat="B", ref="delirium-bounce-payment")
                self.prepare(session)
                self.checkpoint(session)

                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                attacked = session.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}})
                self.assertTrue(attacked.ok, attacked.summary)
                pending = self.resolve(session)
                if scenario == "ineligible_at_attack":
                    self.assertIsNone(pending)
                    self.assertTrue(session.state.cards[creature.object_id].tapped)
                    self.assertEqual(0, session.state.extra_combat_phases)
                    self.replay(session, load=True)
                    continue
                self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
                session = self.replay(session, load=True)
                chosen = session.act("pilot:A", {"action_id": "choose", "targets": [creature.ref]})
                self.assertTrue(chosen.ok, chosen.summary)
                if scenario == "graveyard_exiled":
                    self.until(session, lambda game: game.state.priority_player == "B")
                    actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer, = [action for action in actions if action["id"].startswith(f"activate:{crypt.ref}:")]
                    disabled = session.act("pilot:B", {"action_id": offer["id"], "targets": ["A"]})
                    self.assertTrue(disabled.ok, disabled.summary)
                elif scenario == "source_leaves":
                    self.until(session, lambda game: game.state.priority_player == "B")
                    self.cast(session, "B", bounce, (source.ref,))
                self.assertIsNone(self.resolve(session))
                resolved = scenario != "graveyard_exiled"
                self.assertEqual(not resolved, session.state.cards[creature.object_id].tapped)
                self.assertEqual(int(resolved), session.state.extra_combat_phases)
                if scenario == "source_leaves":
                    self.assertEqual("hand", session.state.cards[source.object_id].zone)
                self.replay(session, load=True)

    def test_first_actual_combat_groups_controller_attackers_and_expires_first_strike(self):
        session = self.session(500_005_620)
        host = session.engine
        source = self.add(host, "Karlach, Fury of Avernus")
        attackers = tuple(self.add(host, "Devoted Retainer", ref=f"first-phase-attacker-{index}") for index in range(2))
        for card in attackers:
            card.acquired_control_turn_count = -1
        bystander = self.add(host, "Devoted Retainer", ref="first-phase-bystander")
        bystander.tapped = True
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        self.assertEqual(1, session.state.turn_history.combat_phases_started)
        result = session.act("pilot:A", {"action_id": "attack", "attackers": {
            attackers[0].ref: "B", attackers[1].ref: "C",
        }})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, sum(item.source_object_id == source.object_id for item in session.state.stack))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        for attacker in attackers:
            card = session.state.cards[attacker.object_id]
            self.assertFalse(card.tapped)
            self.assertIn("first strike", session.engine._combat_keywords(card))
        self.assertTrue(session.state.cards[bystander.object_id].tapped)
        self.assertNotIn("first strike", session.engine._combat_keywords(session.state.cards[bystander.object_id]))
        self.assertEqual(1, session.state.extra_combat_phases)
        self.until(session, lambda game: game.state.active_player == "B" and game.state.step == "upkeep")
        for attacker in attackers:
            self.assertNotIn("first strike", session.engine._combat_keywords(session.state.cards[attacker.object_id]))
        self.replay(session, load=True)

    def test_first_actual_combat_counts_empty_phases_and_ignores_skips(self):
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec

        for skipped in (False, True):
            with self.subTest(skipped=skipped):
                session = self.session(500_005_621 + skipped)
                host = session.engine
                source = self.add(host, "Karlach, Fury of Avernus")
                extra = self.add(host, "Relentless Assault", zone="hand")
                attacker = self.add(host, "Devoted Retainer", ref="first-actual-chronology-attacker")
                attacker.acquired_control_turn_count = -1
                self.assert_closed(session, source)
                self.assert_closed(session, extra)
                self.prepare(session, mana={"R": 2, "C": 2})
                if skipped:
                    host.turn_steps.schedule_skip("A", TurnSkipSpec(TurnBoundary.COMBAT))
                self.checkpoint(session)
                self.cast(session, "A", extra)
                self.assertIsNone(self.resolve(session))
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                self.assertEqual(1, session.state.turn_history.combat_phases_started)
                if not skipped:
                    no_attack = session.act("pilot:A", {"action_id": "attack", "attackers": {}})
                    self.assertTrue(no_attack.ok, no_attack.summary)
                    self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                    self.assertEqual(2, session.state.turn_history.combat_phases_started)
                session = self.replay(session, load=True)
                result = session.act("pilot:A", {"action_id": "attack", "attackers": {attacker.ref: "B"}})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(int(skipped), session.state.extra_combat_phases)
                self.assertEqual(not skipped, session.state.cards[attacker.object_id].tapped)
                self.replay(session, load=True)

    def test_first_actual_equipment_combat_uses_original_attack_and_correct_untap_scope(self):
        for index, name in enumerate(("Genji Glove", "Hexplate Wallbreaker")):
            with self.subTest(name=name):
                session = self.session(500_005_624 + index)
                host = session.engine
                equipment = self.add(host, name)
                wearer = self.add(host, "Devoted Retainer", ref="first-phase-equipped-attacker")
                other = self.add(host, "Devoted Retainer", ref="first-phase-other-attacker")
                for attacker in (wearer, other):
                    attacker.acquired_control_turn_count = -1
                equipment.attached_to = wearer.object_id
                wearer.attachments.append(equipment.object_id)
                bounce = self.add(host, "Disperse", seat="B", zone="hand")
                for index in range(2):
                    self.add(host, "Island", seat="B", ref=f"first-phase-bounce-island-{index}")
                self.assert_closed(session, equipment)
                self.prepare(session)
                self.checkpoint(session)
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                result = session.act("pilot:A", {"action_id": "attack", "attackers": {wearer.ref: "B", other.ref: "C"}})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(1, sum(item.source_object_id == equipment.object_id for item in session.state.stack))
                self.until(session, lambda game: game.state.priority_player == "B")
                self.cast(session, "B", bounce, (equipment.ref,))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("hand", session.state.cards[equipment.object_id].zone)
                self.assertFalse(session.state.cards[wearer.object_id].tapped)
                self.assertEqual(name == "Genji Glove", session.state.cards[other.object_id].tapped)
                self.assertEqual(1, session.state.extra_combat_phases)
                self.replay(session, load=True)

    def test_event_power_counters_use_current_entrant_and_skip_departed_entrant(self):
        responses = (("Giant Growth", "G", "battlefield", False, 4),
                     ("Unsummon", "U", "hand", False, 0),
                     ("Slip Out the Back", "U", "battlefield", True, 1))
        for index, (name, color, zone, phased, counters) in enumerate(responses):
            with self.subTest(response=name):
                session = self.session(500_005_630 + index)
                host = session.engine
                source = self.add(host, "Railway Brawler")
                entrant = self.add(host, "Devoted Retainer", zone="hand", ref="measured-power-entrant")
                response = self.add(host, name, seat="B", zone="hand")
                self.assert_closed(session, source)
                self.prepare(session, mana={"W": 1})
                session.state.players["B"].mana_pool[color] = 1
                self.checkpoint(session)

                self.cast(session, "A", entrant)
                self.until(session, lambda active: active.state.cards[entrant.object_id].zone == "battlefield")
                self.until(session, lambda active: active.state.priority_player == "B")
                self.cast(session, "B", response, (entrant.ref,))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                result = session.state.cards[entrant.object_id]
                self.assertEqual((zone, phased, counters),
                                 (result.zone, result.phased_out, result.counters.get("+1/+1", 0)))
                self.replay(session, load=True)

    def test_event_power_counters_use_dead_creatures_last_known_power_on_separate_target(self):
        session = self.session(500_005_632)
        host = session.engine
        source = self.add(host, "Death's Presence")
        dying = self.add(host, "Devoted Retainer", ref="counter-power-departing-creature")
        recipient = self.add(host, "Generic Bound Body", ref="counter-power-independent-target")
        grow = self.add(host, "Giant Growth", zone="hand")
        kill = self.add(host, "Murder", seat="B", zone="hand")
        self.assert_closed(session, source)
        self.prepare(session, mana={"G": 1})
        session.state.players["B"].mana_pool.update({"B": 2, "C": 1})
        self.checkpoint(session)

        self.cast(session, "A", grow, (dying.ref,))
        self.assertIsNone(self.resolve(session))
        self.cast(session, "B", kill, (dying.ref,))
        pending = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("graveyard", session.state.cards[dying.object_id].zone)
        session = self.replay(session, load=True)
        result = session.act("pilot:A", {"action_id": "choose", "targets": [recipient.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(4, session.state.cards[recipient.object_id].counters["+1/+1"])
        self.replay(session, load=True)

    def test_recipient_toughness_counters_snapshot_other_controlled_creatures_and_replace_atomically(self):
        session = self.session(500_005_635)
        host = session.engine
        source = self.add(host, "Canopy Gargantuan")
        scales = self.add(host, "Hardened Scales")
        season = self.add(host, "Doubling Season")
        small = self.add(host, "Devoted Retainer", ref="small-measured-counter-recipient")
        large = self.add(host, "Generic Bound Body", ref="large-measured-counter-recipient")
        large.counters["+1/+1"] = 1
        foreign = self.add(host, "Generic Bound Body", seat="C", ref="foreign-measured-counter-bystander")
        self.assert_closed(session, source)
        self.assert_closed(session, scales)
        self.assert_closed(session, season)
        previous = session.state.turn_order[session.state.turn_order.index("A") - 1]
        session.state.last_normal_turn_player = previous
        self.prepare(session, actor=previous, active=previous)
        self.checkpoint(session)
        self.until(session, lambda game: game.state.active_player == "A" and game.state.step == "upkeep")
        pending = self.resolve(session)
        self.assertEqual("replacement.order", pending.kind)
        session = self.replay(session, load=True)

        for _ in range(2):
            self.assertEqual((0, 1), tuple(session.state.cards[card.object_id].counters.get("+1/+1", 0)
                                          for card in (small, large)))
            self.assertEqual(["pilot:A"], session.pending_principals())
            options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            first, = [value["id"] for value in options if value.get("source") == scales.ref]
            chosen = session.act("pilot:A", {"action_id": "choose", "replacement": first})
            self.assertTrue(chosen.ok, chosen.summary)
            pending = self.resolve(session)
        self.assertIsNone(pending)
        self.assertEqual((4, 17, 0, 0), tuple(session.state.cards[card.object_id].counters.get("+1/+1", 0)
                                             for card in (small, large, source, foreign)))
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
