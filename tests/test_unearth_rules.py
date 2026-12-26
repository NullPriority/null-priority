from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, load_fixture_decks, prepare_fixture_main_phase
from quorune.carddb import CardDatabase
from quorune.compiler import unearth_nodes as unearth_nodes_module
from quorune.haste import has_effective_haste, summoning_sickness_prohibits_attack
from quorune.model import CardInstance, DecisionGroup
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticSourceContext
from quorune.semantic_runtime.unearth import (
    default_ordinary_unearth_ability_registry,
    UnearthEffectHandler,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.unearth import (
    ENERGY_UNEARTH_CAPABILITY, ENERGY_UNEARTH_DEPENDENCIES, ENERGY_UNEARTH_HANDLER_ID,
    ENERGY_UNEARTH_TEMPLATE, EnergyUnearthAbilitySpec,
    compile_ordinary_unearth_ability,
    OrdinaryUnearthAbilitySpec,
    ordinary_unearth_handler_descriptor,
    resolve_unearth_intent,
    UNEARTH_ABILITY_HANDLER_ID,
    UNEARTH_CAPABILITY_ID,
    UnearthError,
    UnearthIntent,
)
from fixture_db_support import attach_fixture_db_deck, build_fixture_card_database
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from common import assert_saved_fixture_replay
from stack_item_support import make_rules_fixture_session
from engine_advance_support import (
    clear_engine_priority,
    reset_session_checkpoint_and_logs,
)


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "unearth-rules-cards.json"
PARTIAL_FIXTURE_PATH = (
    ROOT / "tests" / "fixtures" / "unearth-partial-card.json"
)


def focused_card_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "unearth-rules.sqlite3", ('scryfall-exact-lists.json', 'bound-effect-program-cards.json', FIXTURE_PATH, PARTIAL_FIXTURE_PATH))


class OrdinaryUnearthModelTests(unittest.TestCase):
    def test_unearth_descriptor_and_effect_handler_are_strict(self):
        spec = compile_ordinary_unearth_ability(
            material_line="Unearth {2}{B}.",
            oracle_line="Unearth {2}{B}.",
            line_index=1,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual("ab2", spec.ability_id)
        self.assertEqual(
            {
                "GENERIC": 2,
                "W": 0,
                "U": 0,
                "B": 1,
                "R": 0,
                "G": 0,
                "C": 0,
            },
            dict(spec.to_dict()["mana_cost"]),
        )
        self.assertEqual(spec, OrdinaryUnearthAbilitySpec.from_dict(spec.to_dict()))
        self.assertEqual(
            (spec,),
            default_ordinary_unearth_ability_registry().lower(
                ordinary_unearth_handler_descriptor(spec),
                None,
            ),
        )
        ability = spec.to_activated_ability()
        self.assertEqual(("graveyard",), ability.zones)
        self.assertTrue(ability.sorcery_speed)

        malformed = spec.to_dict()
        malformed["unknown"] = True
        with self.assertRaisesRegex(UnearthError, "unknown"):
            OrdinaryUnearthAbilitySpec.from_dict(malformed)
        self.assertIsNone(
            compile_ordinary_unearth_ability(
                material_line="Unearth {X}{B}",
                oracle_line="Unearth {X}{B}",
                line_index=0,
            )
        )

        context = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="Unearth model test",
            seats=("A", "B"),
            active_seats=("A", "B"),
            apnap_order=("A", "B"),
            source=SemanticSourceContext(
                stack_ref="S1",
                object_id="object:1",
                logical_object_id="object:1@0",
                card_ref="C1",
            ),
        )
        plan = UnearthEffectHandler().lower(
            {"op": "unearth", "action": "return"},
            context,
        )
        self.assertEqual(
            UnearthIntent(
                action="return",
                actor="A",
                stack_ref="S1",
                object_id="object:1",
                card_ref="C1",
                logical_object_id="object:1@0",
            ),
            plan.intents[0],
        )
        with self.assertRaisesRegex(ValueError, "invalid shape"):
            UnearthEffectHandler().lower(
                {"op": "unearth", "action": "return", "unknown": True},
                context,
            )


class OrdinaryUnearthCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.record = cls.db.lookup("Dregscape Zombie")
        cls.capabilities = load_default_capability_registry()
        cls.registry_value = read_capability_registry_document(REGISTRY_PATH)

    tearDownClass = native_database_teardown()

    def compile(self, record=None, *, capabilities=None):
        return compile_oracle_card(
            record or self.record,
            capability_registry=capabilities or self.capabilities,
            capability_profile="commander_review",
        )

    def node(self, record=None, *, capabilities=None):
        ir = self.compile(record, capabilities=capabilities)
        return ir, next(
            node
            for node in ir.faces[0].nodes
            if "unearth" in node.mechanics
        )

    def test_fixed_mana_unearth_compiles_source_spanned_typed_program(self):
        ir, node = self.node()
        self.assertTrue(node.exact, ir.material_residuals)
        self.assertEqual("activated_ability", node.kind)
        self.assertEqual("graveyard", node.active_zone)
        self.assertEqual("activate", node.event)
        self.assertEqual("ordinary-fixed-mana-unearth-v1", node.template_id)
        self.assertEqual((UNEARTH_CAPABILITY_ID,), node.capability_dependencies)
        self.assertEqual(UNEARTH_ABILITY_HANDLER_ID, node.handlers[0]["handler_id"])
        self.assertEqual(
            self.record.oracle_text[node.span.start : node.span.end],
            node.text,
        )
        self.assertEqual({"op": "unearth", "action": "return"}, node.effects[0])

        registry = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            registry,
            (self.record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        card_program = registry.card_program_for_oracle(self.record.oracle_id)
        self.assertIsNotNone(card_program)
        assert card_program is not None
        self.assertTrue(card_program.trust_closure["trusted"])
        program = next(
            program
            for program in registry.programs_for_oracle(self.record.oracle_id)
            if program.event == "activate"
        )
        self.assertEqual("trusted", program.trust_level)
        self.assertEqual(
            {
                "schema_version": 1,
                "oracle_ir_status": "exact",
                "material_residual_count": 0,
            },
            program.provenance["card_program_admission"],
        )

    def test_nonordinary_unearth_costs_remain_residual(self):
        variable = replace(
            self.record,
            oracle_text="Unearth {X}{B}",
            keywords=("Unearth",),
        )
        ir, node = self.node(variable)
        self.assertFalse(node.exact)
        self.assertFalse(node.lowerable)
        self.assertEqual("ordinary-unearth-residual-v1", node.template_id)
        self.assertTrue(ir.material_residuals)

    def test_unearth_dependency_and_compiler_mutations_fail_closed(self):
        capability = next(
            row
            for row in self.registry_value["capabilities"]
            if row["id"] == UNEARTH_CAPABILITY_ID
        )
        for blocked in (UNEARTH_CAPABILITY_ID, *capability["dependencies"]):
            with self.subTest(blocked=blocked):
                value = deepcopy(self.registry_value)
                row = next(
                    item for item in value["capabilities"] if item["id"] == blocked
                )
                row["status"] = "blocked"
                row["blockers"] = ["focused Unearth dependency mutation"]
                _ir, node = self.node(
                    capabilities=CapabilityRegistry(value)
                )
                self.assertFalse(node.exact)
                self.assertTrue(node.residual_ids)

        def assert_exact() -> None:
            _ir, node = self.node()
            self.assertTrue(node.exact)
            self.assertEqual(UNEARTH_ABILITY_HANDLER_ID, node.handlers[0]["handler_id"])

        assert_exact()
        with mock.patch.object(
            unearth_nodes_module,
            "compile_ordinary_unearth_ability",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()


class OrdinaryUnearthRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 4):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed,
            priority_player=None, clear_passes=True, clear_logs=True,
        )

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        seat: str = "B",
        zone: str = "graveyard",
        controller: str | None = None,
    ):
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=controller or seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        return card

    @staticmethod
    def prepare_main(session, seat: str = "B") -> None:
        prepare_fixture_main_phase(session, seat)

    @staticmethod
    def resolve_stack_with_passes(session) -> DecisionGroup | None:
        for _ in range(12):
            decision = session.state.pending_decision
            if decision is not None and decision.kind != "priority":
                return decision
            if not session.engine.state.stack:
                return None
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Unearth activation did not resolve")

    @staticmethod
    def direct_unearth(session, card) -> None:
        engine = session.engine
        action = next(
            action
            for action in engine._priority_action_hints(card.owner)["actions"]
            if action.get("source") == card.ref
            and action.get("ability") == "ab1"
        )
        engine.permissions.invalidate_current()
        engine._activate(card.owner, action)
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    @staticmethod
    def resolve_delayed_end_step(engine) -> None:
        triggers = engine._matching_delayed_triggers(
            "step.begin",
            {"phase": "ending", "step": "end_step", "player": "B"},
        )
        if not triggers:
            raise AssertionError("Unearth delayed trigger was not available")
        clear_engine_priority(engine)
        engine._start_trigger_batch(triggers, after="grant_priority")
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def test_return_requires_actors_graveyard_even_with_current_identity(self):
        session = self.session(70284011, players=4)
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE11")
        intent = UnearthIntent(
            action="return", actor="A", stack_ref="S11",
            object_id=card.object_id, card_ref=card.ref,
            logical_object_id=card.logical_object_id,
        )
        before = authoritative_state_hash(session.state)
        self.assertIsNone(resolve_unearth_intent(session.engine, intent))
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertIn(card.object_id, session.state.players["B"].zones["graveyard"])

    def test_replaced_entry_control_preserves_haste_and_delayed_exile(self):
        session = self.session(70284012, players=4)
        engine = session.engine
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE12")
        engine.state.players["B"].mana_pool["B"] = 1
        self.prepare_main(session)
        move = engine.move_card

        def redirect_control(object_id, destination, **kwargs):
            if object_id == card.object_id and destination == "battlefield":
                self.assertEqual("B", kwargs["controller"])
                kwargs["controller"] = "C"
            return move(object_id, destination, **kwargs)

        with mock.patch.object(engine, "move_card", side_effect=redirect_control):
            self.direct_unearth(session, card)
        self.assertEqual("C", card.controller)
        self.assertTrue(card.unearthed)
        self.assertTrue(has_effective_haste(engine, card))
        trigger, = [
            item for item in engine.state.delayed_triggers
            if item.active and item.source_object_id == card.object_id
        ]
        self.assertEqual("B", trigger.controller)
        self.assertEqual(card.logical_object_id, trigger.source_logical_object_id)
        self.resolve_delayed_end_step(engine)
        self.assertIn(card.object_id, engine.state.players["B"].zones["exile"])
        self.assertFalse(card.unearthed)

    def test_paid_activation_cannot_be_repeated_in_response(self):
        session = self.session(70284013, players=4)
        engine = session.engine
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE13")
        engine.state.players["B"].mana_pool["B"] = 2
        self.prepare_main(session)
        action, = [
            row for row in engine._priority_action_hints("B")["actions"]
            if row.get("source") == card.ref and row.get("ability") == "ab1"
        ]
        command = {"action_id": action["id"], "pay": "auto"}
        result = scenario.accepted_action(self, session.act, "pilot:B", dict(command))
        self.assertEqual("B", session.state.priority_player)
        self.assertEqual(1, session.state.players["B"].mana_pool["B"])
        self.assertEqual("graveyard", card.zone)
        self.assertEqual(1, len(session.state.stack))
        offers = session.packet("pilot:B", full=True)["decision"]["legal_actions"]
        self.assertNotIn(action["id"], [row["id"] for row in offers])
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", dict(command)).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.resolve_stack_with_passes(session)
        returned = session.state.cards[card.object_id]
        self.assertTrue(returned.unearthed)
        session.engine.move_card(returned.object_id, "hand", reason="Bounce")
        self.assertEqual("exile", returned.zone)
        self.assertFalse(returned.unearthed)

    def test_unearth_offer_resolution_haste_and_delayed_exile_replay(self):
        session = self.session(70284001, players=4)
        engine = session.engine
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE1")
        engine.state.players["B"].mana_pool["B"] = 1
        self.prepare_main(session)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        owner_actions = engine._priority_action_hints("B")["actions"]
        action = next(
            row
            for row in owner_actions
            if row.get("source") == card.ref and row.get("ability") == "ab1"
        )
        self.assertFalse(
            any(
                row.get("source") == card.ref
                for row in engine._priority_action_hints("A")["actions"]
            )
        )
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": action["id"]})
        self.assertEqual("graveyard", card.zone)
        self.assertEqual(1, len(engine.state.stack))
        self.resolve_stack_with_passes(session)

        self.assertEqual("battlefield", card.zone)
        self.assertTrue(card.unearthed)
        self.assertTrue(has_effective_haste(engine, card))
        self.assertFalse(summoning_sickness_prohibits_attack(engine, card))
        self.assertTrue(
            any(
                trigger.active and trigger.source_object_id == card.object_id
                for trigger in engine.state.delayed_triggers
            )
        )
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            packet = json.dumps(session.packet(principal, full=True), sort_keys=True)
            self.assertIn('"unearthed": true', packet)
            self.assertNotIn(card.object_id, packet)
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "unearth-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

        self.resolve_delayed_end_step(engine)
        self.assertEqual("exile", card.zone)
        self.assertFalse(card.unearthed)
        self.assertFalse(engine.state.stack)

    def test_unearthed_leave_replacement_precedes_competing_destination(self):
        session = self.session(70284002, players=4)
        session.state.unearth_leave_replacement_version = None
        engine = session.engine
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE2")
        voidwalker = self.add_card(
            session,
            name="Dauthi Voidwalker",
            ref="UNE-VOIDWALKER",
            seat="A",
            zone="battlefield",
        )
        engine.state.players["B"].mana_pool["B"] = 1
        self.prepare_main(session)
        self.direct_unearth(session, card)
        before_events = len(engine.state.events)

        engine.move_card(
            card.object_id,
            "graveyard",
            reason="Unearth competing replacement fixture",
        )

        self.assertEqual("exile", card.zone)
        self.assertFalse(card.unearthed)
        applied = [
            event
            for event in engine.state.events[before_events:]
            if event.code == "replacement.apply"
        ]
        self.assertEqual([card.ref], [event.details["source"] for event in applied])
        self.assertFalse(
            any(event.details.get("source") == voidwalker.ref for event in applied)
        )

        session = self.session(70284003, players=4)
        session.state.unearth_leave_replacement_version = None
        engine = session.engine
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE3")
        self.add_card(
            session,
            name="Dauthi Voidwalker",
            ref="UNE-VOIDWALKER-2",
            seat="A",
            zone="battlefield",
        )
        engine.state.players["B"].mana_pool["B"] = 1
        self.prepare_main(session)
        self.direct_unearth(session, card)
        with mock.patch(
            "quorune.semantic_runtime.zone_replacements.unearthed_leave_replacement",
            return_value=None,
        ):
            engine.move_card(card.object_id, "graveyard", reason="mutant")
        replacement = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "replacement.apply"
        )
        self.assertNotEqual(card.ref, replacement.details["source"])

    def test_current_unearthed_leave_offers_both_destination_replacements(self):
        session = self.session(70284009)
        engine = session.engine
        zombie = self.add_card(session, name="Dregscape Zombie", ref="unearthed-zombie")
        voidwalker = self.add_card(session, name="Dauthi Voidwalker", ref="opposing-voidwalker",
                                  seat="A", zone="battlefield")
        murder = self.add_card(session, name="Murder", ref="destroy-unearthed-zombie", zone="hand")
        engine.state.players["B"].mana_pool.update({"B": 3, "C": 1})
        self.prepare_main(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)

        actions = session.packet("pilot:B", full=True)["decision"]["legal_actions"]
        unearth, = [action for action in actions if action["id"].startswith(f"activate:{zombie.ref}:")]
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": unearth["id"], "pay": "auto"})
        self.assertIsNone(self.resolve_stack_with_passes(session))
        self.assertEqual(("battlefield", True), (zombie.zone, zombie.unearthed))

        actions = session.packet("pilot:B", full=True)["decision"]["legal_actions"]
        cast, = [action for action in actions if action["id"] == f"cast:{murder.ref}"]
        result = session.act("pilot:B", {"action_id": cast["id"], "pay": "auto", "targets": [zombie.ref]})
        self.assertTrue(result.ok, result.summary)
        decision = self.resolve_stack_with_passes(session)
        self.assertIsNotNone(decision)
        self.assertEqual("replacement.order", decision.kind)
        self.assertIsNone(session.packet("pilot:A", full=True)["decision"])
        options = session.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        self.assertEqual(1, sum(option["id"].startswith("rule:unearth:") for option in options))
        pending_hash = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "replacement": options[0]["id"]}).ok)
        self.assertFalse(session.act("pilot:B", {"action_id": "choose", "replacement": "unoffered"}).ok)
        self.assertEqual(pending_hash, authoritative_state_hash(session.state))

        with tempfile.TemporaryDirectory() as directory:
            pending = Path(directory) / "pending-departure"
            session.save(pending)
            for index, option in enumerate(options):
                with self.subTest(option=option["id"]):
                    resumed = CommanderSession.load(self.db, pending)
                    self.assertEqual(1, resumed.state.unearth_leave_replacement_version)
                    self.assertEqual(pending_hash, authoritative_state_hash(resumed.state))
                    result = resumed.act("pilot:B", {"action_id": "choose", "replacement": option["id"]})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve_stack_with_passes(resumed))
                    departed = resumed.state.cards[zombie.object_id]
                    chose_unearth = option["id"].startswith("rule:unearth:")
                    self.assertEqual(("exile", False, 0 if chose_unearth else 1),
                                     (departed.zone, departed.unearthed, departed.counters.get("void", 0)))
                    applied = [event.details["source"] for event in resumed.state.events
                               if event.code == "replacement.apply" and event.details["object"] == zombie.ref]
                    self.assertEqual([zombie.ref if chose_unearth else voidwalker.ref], applied)
                    record = Path(directory) / f"chosen-{index}"
                    resumed.save(record)
                    replay = replay_record(record, self.db, verify=True)
                    self.assertTrue(replay["ok"], replay)
                    self.assertEqual(authoritative_state_hash(resumed.state), replay["final_state_hash"])

    def test_countered_or_stale_unearth_activation_leaves_card_in_graveyard(self):
        session = self.session(70284004, players=2)
        engine = session.engine
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE4")
        engine.state.players["B"].mana_pool["B"] = 1
        self.prepare_main(session)
        action = next(
            row
            for row in engine._priority_action_hints("B")["actions"]
            if row.get("source") == card.ref
        )
        engine.permissions.invalidate_current()
        engine._activate("B", action)
        engine._counter_stack_item(engine.state.stack[-1].ref, reason="Unearth test")
        self.assertEqual("graveyard", card.zone)
        self.assertFalse(card.unearthed)

        engine.state.players["B"].mana_pool["B"] = 1
        self.prepare_main(session)
        action = next(
            row
            for row in engine._priority_action_hints("B")["actions"]
            if row.get("source") == card.ref
        )
        engine.permissions.invalidate_current()
        engine._activate("B", action)
        engine.move_card(card.object_id, "exile", log=False)
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("exile", card.zone)
        self.assertFalse(card.unearthed)

    def test_complete_card_program_admission_hides_partial_unearth_card(self):
        session = self.session(70284005, players=2)
        engine = session.engine
        complete = self.add_card(
            session,
            name="Dregscape Zombie",
            ref="UNE5",
        )
        partial = self.add_card(
            session,
            name="Anathemancer",
            ref="UNE-PARTIAL",
        )
        engine.state.players["B"].mana_pool.update({"B": 6, "R": 1})
        self.prepare_main(session)
        actions = engine._priority_action_hints("B")["actions"]

        self.assertTrue(any(row.get("source") == complete.ref for row in actions))
        self.assertFalse(any(row.get("source") == partial.ref for row in actions))
        card_program = engine.semantics.card_program_for_oracle(partial.oracle_id)
        self.assertIsNotNone(card_program)
        assert card_program is not None
        self.assertTrue(card_program.trust_closure["trusted"])
        unearth_program = next(
            program
            for program in engine.semantics.programs_for_oracle(
                partial.oracle_id,
                event="activate",
            )
            if any(
                descriptor.get("handler_id") == UNEARTH_ABILITY_HANDLER_ID
                for descriptor in program.handlers
            )
        )
        self.assertEqual(
            {
                "schema_version": 1,
                "oracle_ir_status": "partial",
                "material_residual_count": 1,
            },
            unearth_program.provenance["card_program_admission"],
        )

    def test_control_change_phasing_and_returned_incarnation_are_isolated(self):
        session = self.session(70284006, players=4)
        engine = session.engine
        card = self.add_card(session, name="Dregscape Zombie", ref="UNE6")
        engine.state.players["B"].mana_pool["B"] = 1
        self.prepare_main(session)
        self.direct_unearth(session, card)
        returned_identity = card.logical_object_id
        engine.change_control(card.object_id, "A", reason="Unearth fixture")
        card.phased_out = True

        self.resolve_delayed_end_step(engine)

        self.assertEqual("battlefield", card.zone)
        self.assertEqual("A", card.controller)
        self.assertTrue(card.unearthed)
        card.phased_out = False
        engine.move_card(card.object_id, "graveyard", reason="Unearth departure")
        self.assertEqual("exile", card.zone)
        self.assertNotEqual(returned_identity, card.logical_object_id)
        engine.move_card(card.object_id, "graveyard", log=False)
        engine.move_card(card.object_id, "battlefield", controller="B", log=False)
        self.assertFalse(card.unearthed)
        self.assertFalse(has_effective_haste(engine, card))


SALVATION_COLOSSUS_ID = "8b5c6754-36bd-44ac-b0c0-5a3cd2d9f2c3"


class EnergyUnearthNativeTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Salvation Colossus"
    ID = SALVATION_COLOSSUS_ID

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH

        attach_fixture_db_deck(
            cls, DB_PATH, "Graveyard energy activation",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, *, zone="graveyard", amount=8):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.NAME, zone=zone, ref="energy-colossus")
        self.assertEqual(self.ID, source.oracle_id)
        self.assert_closed(game, source)
        game.state.players["A"].energy = amount
        return game, source

    def _offers(self, game, source, seat="A"):
        legal = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in legal if row["id"].startswith(f"activate:{source.ref}:")]

    def _activate(self, game, source):
        offer, = self._offers(game, source)
        self.assertEqual(8, offer["cost_summary"]["energy"])
        self.assertFalse(offer.get("target_schema"))
        before = game.state.players["A"].energy
        incarnation = game.state.cards[source.object_id].logical_object_id
        cursor = len(game.state.events)
        command = {"action_id": offer["id"], "pay": "auto"}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        top, = game.state.stack
        self.assertEqual(("activated_ability", "A", source.object_id), (top.kind, top.controller, top.source_object_id))
        current = game.state.cards[source.object_id]
        self.assertEqual(("graveyard", incarnation, False), (current.zone, current.logical_object_id, current.unearthed))
        self.assertFalse(current.tapped)
        self.assertEqual(before - 8, game.state.players["A"].energy)
        events = game.state.events[cursor:]
        paid, = [e for e in events if e.code == "stack.activate"]
        self.assertEqual((8, "graveyard", {}, [], []), (paid.details["energy_paid"], paid.details["from"],
                         paid.details["payment"], paid.details["cost_objects"], paid.details["targets"]))
        self.assertFalse(any(e.code in {"stack.cast", "spell.cast"} for e in events))
        return command

    def _returned(self, game, source):
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", "A", True), (current.zone, current.controller, current.unearthed))
        self.assertTrue(has_effective_haste(game.engine, current))
        self.assertFalse(summoning_sickness_prohibits_attack(game.engine, current))
        self.assertEqual(1, sum(t.active and t.source_object_id == current.object_id
                                for t in game.state.delayed_triggers))
        return current

    def _delay(self, game):
        self.until(game, lambda g: g.state.step == "end_step" and bool(g.state.stack))
        item, = game.state.stack
        self.assertTrue(item.context.get("delayed_trigger_ref"))
        return item

    def test_colossus_eight_energy_graveyard_offer_and_atomicity(self):
        game, source = self._scene(70284901)
        private = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="unearth-private-card")
        game.state.players["B"].energy = 12
        scenario.prepare_checkpoint(self, game, mana={})
        offer, = self._offers(game, source)
        command = {"action_id": offer["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": ["B"]})
        from quorune.errors import GameRuleError
        from quorune.rules.activation import commit

        pay_resources = commit._commit_resource_costs
        charged = []

        def fail_after_charge(host, *args, **kwargs):
            pay_resources(host, *args, **kwargs)
            charged.append((host.state.players["A"].energy, host.state.players["B"].energy))
            raise GameRuleError("Injected failure after real energy payment")

        with mock.patch.object(commit, "_commit_resource_costs", side_effect=fail_after_charge):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.assertEqual([(0, 12)], charged)
        self.assertEqual((8, 12), (game.state.players["A"].energy, game.state.players["B"].energy))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.cards[source.object_id].unearthed)
        self.assertFalse(game.state.stack)
        self._activate(game, source)
        self.assertEqual((0, 12), (game.state.players["A"].energy, game.state.players["B"].energy))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn(private.ref, packet)
            self.assertNotIn(source.object_id, packet)
        game = self.replay(game, load=True)
        self._returned(game, source)
        for viewer in ("pilot:A", "pilot:B", "spectator"):
            visible = game.packet(viewer, full=True)["state"]["players"]["A"]["bf"]
            self.assertTrue(next(row for row in visible if row["id"] == source.ref)["unearthed"])
        self.replay(game, load=True)

        for index, (amount, actor, active) in enumerate(((7, "A", "A"), (8, "B", "B"), (8, "A", "B"))):
            with self.subTest(amount=amount, actor=actor, active=active):
                game, source = self._scene(70284902 + index, amount=amount)
                game.state.players["B"].energy = 12
                scenario.prepare_checkpoint(self, game, actor=actor, active=active, mana={"C": 20})
                self.assertFalse(self._offers(game, source, actor))
                assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)
                self.assertEqual((amount, 12), (game.state.players["A"].energy, game.state.players["B"].energy))

        # The tap earns one energy through the ordinary player-counter replacement path.
        for index, (name, seat, gained) in enumerate((
            ("Solemnity", "B", 0), ("Vorinclex, Monstrous Raider", "A", 2),
            ("Vorinclex, Monstrous Raider", "B", 0),
        )):
            with self.subTest(replacement=name, controller=seat):
                game, source = self._scene(70284905 + index)
                self.add(game.engine, name, seat=seat)
                turret = self.add(game.engine, "Consulate Turret")
                scenario.prepare_checkpoint(self, game, turret, mana={})
                earn, = [row for row in self._offers(game, turret) if not row["cost_summary"].get("energy")]
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": earn["id"], "pay": "auto"})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(8 + gained, game.state.players["A"].energy)
                self._activate(game, source)
                self.assertEqual(gained, game.state.players["A"].energy)
                self._returned(game, source)
                self.replay(game, load=True)

    def test_colossus_source_leaves_or_ability_countered(self):
        game, source = self._scene(70284911)
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.prepare(game, mana={})
        game.state.players["B"].mana_pool.update({"U": 3})
        self.checkpoint(game)
        self._activate(game, source)
        self.priority(game, "B")
        target = game.state.stack[-1].ref
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B",
            {"action_id": "cast:" + counter.ref, "targets": [target], "pay": "auto"})
        self.cast_for(game, "B", stifle, [target])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertFalse(any(t.source_object_id == source.object_id for t in game.state.delayed_triggers))
        self.replay(game, load=True)

        game, source = self._scene(70284912)
        reclaim = self.add(game.engine, "Reclaim", zone="hand")
        scour = self.add(game.engine, "Thought Scour", zone="hand")
        scenario.prepare_checkpoint(self, game, reclaim, scour, mana={"G": 1, "U": 1})
        original = source.logical_object_id
        self._activate(game, source)
        self.cast_for(game, "A", reclaim, [source.ref])
        self.resolve_top(game)
        self.assertEqual("library", game.state.cards[source.object_id].zone)
        self.cast_for(game, "A", scour, ["A"])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        returned = game.state.cards[source.object_id]
        self.assertEqual("graveyard", returned.zone)
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.cards[source.object_id].unearthed)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertFalse(any(t.source_object_id == source.object_id for t in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_colossus_keywords_and_declare_attack(self):
        game, source = self._scene(70284921)
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        flying = self.add(game.engine, "Wind Drake", seat="B")
        scenario.prepare_checkpoint(self, game, mana={})
        self._activate(game, source)
        attacker = self._returned(game, source)
        self.assertLessEqual({"flying", "vigilance", "trample", "haste"}, set(game.engine._combat_keywords(attacker)))
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        self.assertFalse(game.state.cards[source.object_id].tapped)
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(source.ref, legal.get(ground.ref, []))
        self.assertIn(source.ref, legal[flying.ref])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B",
            {"action_id": "block", "blocks": {ground.ref: source.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {flying.ref: source.ref}})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.damage")
        def assign(amount):
            return {"a": "dmg", "assignments": [
                {"source": source.ref, "target": flying.ref, "amount": amount},
                {"source": source.ref, "target": "B", "amount": 9 - amount},
            ]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", assign(1))
        scenario.accepted_action(self, game.act, "pilot:A", assign(2))
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual("graveyard", game.state.cards[flying.object_id].zone)
        self.assertEqual(33, game.state.players["B"].life)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)

    def test_colossus_attack_excludes_itself_and_rechecks_recipients(self):
        for countered in (False, True):
            with self.subTest(countered=countered):
                game, source = self._scene(70284930 + int(countered), zone="battlefield")
                lead = self.add(game.engine, "Grizzly Bears")
                second = self.add(game.engine, "Runeclaw Bear")
                for attacker in (lead, second):
                    attacker.acquired_control_turn_count = -1
                friend = self.add(game.engine, "Grizzly Bears", ref="colossus-friend")
                enemy = self.add(game.engine, "Grizzly Bears", seat="D", ref="colossus-opponent")
                early = self.add(game.engine, "Ashcoat Bear", zone="hand", ref="colossus-before")
                late = self.add(game.engine, "Ashcoat Bear", zone="hand", ref="colossus-after")
                stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
                for index in range(4):
                    self.add(game.engine, "Forest", ref=f"colossus-forest-{index}")
                self.add(game.engine, "Island", seat="B")
                scenario.prepare_checkpoint(self, game, early, stifle)
                self.attack(game, [(lead, "B"), (second, "C")])
                self.assertEqual(1, self.trigger_count(game, source))
                trigger, = game.state.stack
                self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
                self.assertFalse(game.state.cards[source.object_id].tapped)
                self.cast_for(game, "A", early)
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[early.object_id].zone)
                game = self.replay(game, load=True)
                if countered:
                    self.cast_for(game, "B", stifle, [trigger.ref])
                self.assertIsNone(self.resolve(game))
                self.cast_for(game, "A", late)
                self.assertIsNone(self.resolve(game))

                def check(card, stats, protected):
                    current = game.state.cards[card.object_id]
                    self.assertEqual((stats, stats), tuple(game.engine._numeric_stat(card.object_id, field)
                                                          for field in ("power", "toughness")))
                    self.assertEqual(protected, "indestructible" in game.engine._combat_keywords(current))

                for creature in (lead, second, friend, early):
                    check(creature, 2 if countered else 4, not countered)
                check(source, 9, False)
                for unmodified in (late, enemy):
                    check(unmodified, 2, False)
                turn = game.state.turn_sequence
                self.until(game, lambda g: g.state.turn_sequence > turn)
                for creature in (lead, second, friend, early):
                    check(creature, 2, False)
                self.replay(game, load=True)

    def test_colossus_end_step_exile_and_leave_replacement(self):
        for index, case in enumerate(("ordinary", "ability-loss", "stifled", "blink")):
            with self.subTest(case=case):
                game, source = self._scene(70284940 + index)
                if case == "ability-loss":
                    aura = self.add(game.engine, "Frogify", zone="hand")
                if case == "stifled":
                    stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
                    bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                    for slot in range(2):
                        self.add(game.engine, "Island", seat="B", ref=f"colossus-island-{slot}")
                if case == "blink":
                    blink = self.add(game.engine, "Cloudshift", zone="hand")
                scenario.prepare_checkpoint(self, game, mana={"U": 2, "W": 1})
                self._activate(game, source)
                active = self._returned(game, source)
                original = active.logical_object_id
                if case == "ability-loss":
                    self.cast_for(game, "A", aura, [active.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertNotIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
                if case == "blink":
                    self.cast_for(game, "A", blink, [active.ref])
                    self.assertIsNone(self.resolve(game))
                    fresh = game.state.cards[source.object_id]
                    self.assertEqual("battlefield", fresh.zone)
                    self.assertNotEqual(original, fresh.logical_object_id)
                    self.assertFalse(fresh.unearthed)
                    self.assertFalse(has_effective_haste(game.engine, fresh))
                    turn = game.state.turn_sequence
                    self.until(game, lambda g: g.state.turn_sequence > turn)
                    self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                else:
                    delayed = self._delay(game)
                    game = self.replay(game, load=True)
                    if case == "stifled":
                        self.cast_for(game, "B", stifle, [delayed.ref])
                        self.assertIsNone(self.resolve(game))
                        remaining = game.state.cards[source.object_id]
                        self.assertEqual(("battlefield", original, True),
                                         (remaining.zone, remaining.logical_object_id, remaining.unearthed))
                        self.assertFalse(any(t.active and t.source_object_id == source.object_id
                                             for t in game.state.delayed_triggers))
                        self.cast_for(game, "B", bounce, [remaining.ref])
                    self.assertIsNone(self.resolve(game))
                    exiled = game.state.cards[source.object_id]
                    self.assertEqual(("exile", False), (exiled.zone, exiled.unearthed))
                self.replay(game, load=True)

        game, source = self._scene(70284945)
        self.add(game.engine, "Dauthi Voidwalker", seat="B")
        murder = self.add(game.engine, "Murder", zone="hand")
        scenario.prepare_checkpoint(self, game, murder, mana={"B": 3})
        self._activate(game, source)
        self._returned(game, source)
        self.cast_for(game, "A", murder, [source.ref])
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        self.assertEqual(1, sum(o["id"].startswith("rule:unearth:") for o in options))
        for option in options:
            with self.subTest(replacement=option["id"]):
                resumed = self.replay(game, load=True)
                command = {"action_id": "choose", "replacement": option["id"]}
                assert_rejected_action_preserves_state_hash(self, resumed, "pilot:B", command)
                scenario.accepted_action(self, resumed.act, "pilot:A", command)
                self.assertIsNone(self.resolve(resumed))
                exiled = resumed.state.cards[source.object_id]
                expected = 0 if option["id"].startswith("rule:unearth:") else 1
                self.assertEqual(("exile", False, expected), (exiled.zone, exiled.unearthed, exiled.counters.get("void", 0)))
                self.replay(resumed, load=True)

    def test_colossus_price_and_lifecycle_withdrawal(self):
        from hashlib import sha256
        from quorune import unearth
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiled_activated_abilities import compiled_activated_abilities
        from quorune.rules.activation import commit
        from quorune.semantic_runtime.unearth import energy_unearth_program_dependencies

        game, source = self._scene(70284950)
        record = self.db.by_oracle_id(SALVATION_COLOSSUS_ID)
        self.assertEqual(("{6}{W}{W}", "9", "9"), (record.mana_cost, str(record.power), str(record.toughness)))
        rulings = sorted((row.published_at, row.source, row.comment) for row in self.db.rulings(record))
        self.assertEqual(14, len(rulings))
        self.assertEqual("cd74eb5ddf9ea90bc4f6c6e02a1f839fd3dbbc65a0c0d957475f5dccaaa785a8",
                         sha256("\n".join("|".join(row) for row in rulings).encode()).hexdigest())
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        face, = ir.faces
        self.assertEqual(["printed-keyword-list-v1", "fixed-typed-effect-public-attack-trigger-v1", ENERGY_UNEARTH_TEMPLATE],
                         [n.template_id for n in face.nodes])
        for n in face.nodes:
            self.assertEqual(n.text, record.oracle_text[n.span.start:n.span.end])
        node = face.nodes[-1]
        self.assertEqual(("activate", "graveyard"), (node.event, node.active_zone))
        self.assertTrue(node.exact and node.lowerable)
        self.assertEqual(set(ENERGY_UNEARTH_DEPENDENCIES), set(node.capability_dependencies))
        programs = game.engine.semantics.programs_for_oracle(self.ID)
        self.assertCountEqual(["static:front:n1", "trigger:front:n2", "ability:ab3"], [p.ability_id for p in programs])
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
        program, = [p for p in programs if p.event == "activate"]
        self.assertEqual(ENERGY_UNEARTH_DEPENDENCIES, energy_unearth_program_dependencies(program))
        printed, catalog = program.handlers
        self.assertEqual((ENERGY_UNEARTH_HANDLER_ID, 2), (printed["handler_id"], printed["schema_version"]))
        self.assertEqual([{"op": "unearth", "action": "return"}], list(program.effects))
        spec = EnergyUnearthAbilitySpec.from_dict(printed["ability"])
        self.assertEqual(("Pay eight {E}", 8, 2), (spec.cost_text, spec.energy_payment, spec.line_index))
        ability, = compiled_activated_abilities(game.engine, source)
        self.assertEqual(("ab3", ("graveyard",), 8, True), (ability.ability_id, ability.zones,
                                                       ability.energy_payment, ability.sorcery_speed))
        self.assertFalse(any(ability.mana.values()) or ability.tap_source or ability.sacrifice_source)
        self.assertEqual(program.key, ability.builtin_semantic_key)
        for supplier in (*ENERGY_UNEARTH_DEPENDENCIES, "combat.attack.haste", "trigger.placement.apnap",
                         "continuous.resolution.fixed_keyword_zone_object", "zone.change.destination_replacement"):
            with self.subTest(withdrawn=supplier):
                self.assert_shared_capability_required(self.ID, supplier)
        for altered in ("Unearth-Pay eight {E}.", "Unearth Pay eight {E}.", "Unearth—Pay seven {E}.",
                        "Unearth—Pay X {E}.", "Unearth—Pay eight {E}, {1}.", "Unearth—Pay eight {E}"):
            with self.subTest(printed=altered):
                candidate = replace(record, oracle_text="\n".join((*record.oracle_text.splitlines()[:2], altered)))
                other = compile_oracle_card(candidate, **opts)
                self.assertNotEqual("exact", other.status)
                self.assertNotIn(ENERGY_UNEARTH_TEMPLATE, {n.template_id for f in other.faces for n in f.nodes})
        for change in ({"energy_payment": True}, {"energy_payment": 8.0}, {"energy_payment": 7},
                       {"cost_text": "{8}"}, {"schema_version": 1}, {"line_index": 3},
                       {"mana_cost": {"GENERIC": 1}}, {"oracle_line": "Unearth {8}"}):
            with self.subTest(spec=change), self.assertRaises(UnearthError):
                EnergyUnearthAbilitySpec.from_dict({**spec.to_dict(), **change})
        with self.assertRaises(UnearthError):
            EnergyUnearthAbilitySpec.from_dict({k: v for k, v in spec.to_dict().items() if k != "energy_payment"})
        forged = deepcopy(catalog)
        forged["ability"]["energy_payment"] = 7
        for change in ({"cost_schema": None}, {"cost_schema": {**program.cost_schema, "energy_payment": 0}},
                       {"cost_schema": {**program.cost_schema, "mana": {"GENERIC": 1}}},
                       {"active_zone": "battlefield"}, {"handlers": [printed, catalog, catalog]},
                       {"handlers": [printed, forged]}, {"handlers": [catalog]}, {"effects": []},
                       {"effects": [{"op": "unearth", "action": "exile"}]}):
            with self.subTest(fields=tuple(change)):
                altered = replace(program, **change)
                with self.assertRaises(ValueError):
                    energy_unearth_program_dependencies(altered)
                binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(binding["strict"], binding)

        scenario.prepare_checkpoint(self, game, mana={})
        unpaid = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        offer, = self._offers(unpaid, source)
        with mock.patch.object(commit, "_commit_resource_costs", return_value=None) as skipped:
            scenario.accepted_action(self, unpaid.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        skipped.assert_called_once()
        self.assertEqual(8, unpaid.state.players["A"].energy)
        self.assertEqual("graveyard", unpaid.state.cards[source.object_id].zone)
        self._activate(game, source)
        missing = self.replay(game, load=True)
        with mock.patch.object(unearth, "_resolve_unearth_return", return_value=None) as skipped:
            self.assertIsNone(self.resolve(missing))
        skipped.assert_called_once()
        self.assertEqual(0, missing.state.players["A"].energy)
        self.assertEqual("graveyard", missing.state.cards[source.object_id].zone)
        self.assertFalse(missing.state.cards[source.object_id].unearthed)
        self.assertFalse(any(t.source_object_id == source.object_id for t in missing.state.delayed_triggers))
        self._returned(game, source)
        self._activate(restored, source)
        self._returned(restored, source)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)


if __name__ == "__main__":
    unittest.main()
