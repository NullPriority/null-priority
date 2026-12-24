import scenario_protocol_fixture as scenario
import tempfile
import unittest
from types import SimpleNamespace as Row

import test_station_rules as station
import test_impl241_37 as payments
from quorune.compiler.keyword_templates import keyword_mechanics
from quorune.compiler.fixed_public_action_event_bindings import fixed_public_action_event_binding_spec
from quorune.rules import creature_ability_activation as events
from quorune.trigger_discovery import semantic_event_condition_matches


class CompilerRoutes(unittest.TestCase):
    def test_station_static_without_metadata(self):
        from quorune.station import StationModifier
        with tempfile.TemporaryDirectory() as directory:
            db = station.focused_card_database(directory)
            try:
                ir = station.compile_oracle_card(
                    db.lookup("Station Modifier Fixture"),
                    capability_registry=station.load_default_capability_registry(),
                    capability_profile="commander_review",
                )
            finally:
                db.close()
        node, = ir.faces[0].nodes
        self.assertEqual(StationModifier.GREATER_CHARACTERISTIC.value, node.template_id)
        self.assertTrue(node.residual_ids)
        self.assertFalse(node.lowerable)
        self.assertIsNone(keyword_mechanics(station.WARDEN_STATIC.replace("greater", "less"), ()))

    def test_paid_boast_only(self):
        from quorune.boast import keyword_activation_restrictions
        from quorune.rules.trigger_limits import TriggerLimitSpec
        binding = fixed_public_action_event_binding_spec("Whenever a creature you control boasts, draw a card.")
        self.assertIn(events.BOAST_OBSERVER_CAPABILITY, binding.capabilities)
        program = Row(event=binding.event, event_condition=binding.condition, active_zone="battlefield",
                      capability_dependencies=binding.capabilities, target_schema=None, handlers=(),
                      cost_schema=None, trigger_limit=TriggerLimitSpec().to_dict(),
                      effects=({"op": "draw", "player": "$controller", "count": 1, "private": True},))
        self.assertEqual(binding.capabilities, events.creature_ability_activation_runtime_dependencies(program, None))
        program.capability_dependencies = binding.capabilities[:1]
        with self.assertRaises(ValueError):
            events.creature_ability_activation_runtime_dependencies(program, None)
        observer = Row(controller="A", owner="A", object_id="o", ref="o")
        host = Row(state=Row(active_player="A"), _semantic_event_sources=lambda **kw: [observer])

        def dispatch(event, context, *, sources):
            self.assertEqual(binding.event, event)
            return semantic_event_condition_matches(host, binding.condition, source=sources[0], context=context)

        host._dispatch_semantic_event = dispatch
        limit, conditions, _ = keyword_activation_restrictions("boast", "", ())
        for actor, marker, expected in (("A", True, True), ("A", False, False), ("B", True, False)):
            ability = Row(zones=("battlefield",), mana_ability=False, activation_limit=limit,
                          activation_conditions=conditions, boast=marker)
            self.assertEqual(expected, events.publish_creature_ability_activation(
                host, events.CreatureAbilityActivation(actor, "p", "p@1"), ability=ability))


class CrewRoutes(unittest.TestCase):
    fixture = payments.CrewPaymentTests
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add = fixture.add
    prepare = fixture.prepare
    offers = fixture.offers
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    resolve = fixture.resolve
    action = fixture.action
    activate = fixture.activate
    creature = staticmethod(fixture.creature)

    def test_compiled_restriction_and_loss(self):
        from quorune.compiler.crew_nodes import crew_prohibition_handler
        from quorune.semantic_runtime.ability_fragments import CrewProhibitionHandler
        _, descriptor, _ = crew_prohibition_handler("This creature can't crew Vehicles.")
        fragment, = CrewProhibitionHandler().lower(descriptor, None)
        session = self.session(702122288)
        engine = session.engine
        source = self.add(engine, "Reaver Titan")
        pilot = self.creature(engine, "A", "Pilot", 8)
        alternate = self.creature(engine, "A", "Alternate", 4)
        pilot.annotations["granted_ability_fragments"] = [payments.ability_fragment_to_dict(fragment)]
        scenario.prepare_checkpoint(self, session)
        before = payments.authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": self.action(session, source), "cost_cards": [pilot.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, payments.authoritative_state_hash(session.state))
        self.activate(session, source, alternate)
        self.assertIsNone(self.resolve(session))
        restored = self.replay(session, load=True)
        engine = restored.engine
        source = restored.state.cards[source.object_id]
        pilot = restored.state.cards[pilot.object_id]
        self.assertNotIn(pilot.ref, [c.ref for c in payments.crew_candidates(engine, "A", source)])
        for seat in "BCD":
            packet = payments.json.dumps(restored.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(restored.state.players["A"].zones["library"][-1], packet)
            self.assertNotIn(pilot.object_id, packet)
        del pilot.annotations["granted_ability_fragments"]
        self.assertIn(pilot.ref, [c.ref for c in payments.crew_candidates(engine, "A", source)])

    def test_crew_prohibition_mutation_and_non_vehicle_boundary(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.compiler.crew_nodes import crew_prohibition_handler
        from quorune.semantic_runtime.ability_fragments import CrewProhibitionHandler
        from quorune.semantic_runtime.context import SemanticNodeError

        for unsupported in (
            "Creatures you control can't crew Vehicles.",
            "This creature can't crew Vehicles or saddle Mounts.",
            "This creature can't crew Vehicles this turn.",
        ):
            self.assertIsNone(crew_prohibition_handler(unsupported), unsupported)

        _, descriptor, capability = crew_prohibition_handler("This creature can't crew Vehicles.")
        self.assertEqual("activation.crew.prohibition", capability)
        handler = CrewProhibitionHandler()
        for bad in (
            {**descriptor, "schema_version": 2},
            {**descriptor, "event": "continuous"},
            {**descriptor, "extra": True},
        ):
            with self.assertRaises(SemanticNodeError):
                handler.lower(bad, None)

        fragment, = handler.lower(descriptor, None)
        session = self.session(702122289)
        engine = session.engine
        vehicle = self.add(engine, "Reaver Titan")
        pilot = self.creature(engine, "A", "Restricted Pilot", 8)
        pilot.annotations["granted_ability_fragments"] = [payments.ability_fragment_to_dict(fragment)]
        self.prepare(session)

        # CR 702.122d: prohibition applies to Vehicles, not non-Vehicle sources.
        non_vehicle = replace(vehicle, object_id="non-vehicle", ref="non-vehicle")
        original_effective = engine._effective_card_data

        def non_vehicle_data(card, **options):
            data = original_effective(card, **options)
            if card.object_id == "non-vehicle":
                return {**data, "type_line": "Artifact"}
            return data

        with patch.object(engine, "_effective_card_data", side_effect=non_vehicle_data):
            self.assertIn(pilot.ref, [c.ref for c in payments.crew_candidates(engine, "A", non_vehicle)])
        self.assertNotIn(pilot.ref, [c.ref for c in payments.crew_candidates(engine, "A", vehicle)])
        cost = {"seat": "A", "source": vehicle, "threshold": 4, "response": {"cost_cards": [pilot.ref]}}
        with self.assertRaises(payments.CrewAbilityError):
            payments.prepare_crew_cost(engine, **cost)

        # Mutation guard: disabling crew_contribution_allowed breaks the prohibition contract.
        with patch("quorune.crew.crew_contribution_allowed", return_value=True):
            self.assertIn(pilot.ref, [c.ref for c in payments.crew_candidates(engine, "A", vehicle)])
            self.assertEqual(8, payments.prepare_crew_cost(engine, **cost).total_power)
        self.assertNotIn(pilot.ref, [c.ref for c in payments.crew_candidates(engine, "A", vehicle)])
