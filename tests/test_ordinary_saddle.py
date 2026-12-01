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
        components = [
            self.add(engine, "Phyrexian Walker"),
            self.add(engine, "Cultivator's Caravan"),
            self.add(engine, "Mobilizer Mech"),
            self.add(engine, "Reaver Titan"),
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
