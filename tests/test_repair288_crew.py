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
        self.prepare(session)
        self.checkpoint(session)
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
        del pilot.annotations["granted_ability_fragments"]
        self.assertIn(pilot.ref, [c.ref for c in payments.crew_candidates(engine, "A", source)])
