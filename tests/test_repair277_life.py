import unittest
from dataclasses import replace
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
import test_damage_prevention_aftermath as aftermath
import test_impl247_05 as bite
import test_time_travel as travel
from inherited_composition_fixture import InheritedNativeFixture
from quorune import damage
from quorune.compiler.resolution_effect_templates import _source_independent_resolution_template
from quorune.damage_modifier_state import DamageSubject
from quorune.damage_results import damage_dealt_by_sources
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash


class LifeTests(DamageReplacementPipelineBase):
    def test_heal_actor_and_marks(self):
        host = self.session(2776901).engine
        card = self.add_permanent(host, seat="B", name="Goblin Engineer", ref="patient")
        for clause, actor in (("All damage dealt to target creature is healed.", "B"),
                              ("Heal all damage dealt to target creature.", "A")):
            card.marked_damage = 1
            card.deathtouch_damage = True
            _, (effect,), _, _ = _source_independent_resolution_template(clause)
            bound = dict(effect, target=card.ref)
            with patch.object(host, "_log", wraps=host._log) as log:
                host.apply_effect(bound, actor="A")
            self.assertEqual([actor], [row.args[0] for row in log.call_args_list
                                       if row.args[1:2] == ("damage.healed",)])
            self.assertEqual(0, card.marked_damage)
            self.assertTrue(card.deathtouch_damage)
        card.marked_damage = 1
        with self.assertRaises(GameRuleError):
            host.apply_effect(dict(bound, passive=1), actor="A")
        self.assertEqual(1, card.marked_damage)

    def test_reflection_before_loss_once(self):
        host = self.session(2770401).engine
        dealer = self.add_permanent(host, seat="A", name="Mishra, Eminent One", ref="original")
        source = self.add_permanent(host, seat="B", name="Goblin Engineer", ref="palm")
        old = source.logical_object_id
        shield = aftermath.DamagePreventionAftermathTests._damage_aftermath_shield(
            self, host, prevention_source=source, subject=DamageSubject(ref="*", kind="any", controller="B"))
        host.state.damage_prevention_shields.append(shield)
        host.move_card(source.object_id, "graveyard", log=False)
        seen = []
        original = damage._discover_dealt

        def observe(engine, occurrence, *args):
            for hit in occurrence.events:
                if hit.was_dealt:
                    seen.append((engine.state.players["A"].life, hit.source_logical_object_id))
            return original(engine, occurrence, *args)

        hit = self.proposal(host, source=dealer, target="B", amount=4)
        with patch.object(damage, "_discover_dealt", observe):
            result = damage.resolve_damage_batch(host, (hit,))
        self.assertEqual([(40, old)], seen)
        self.assertEqual(36, host.state.players["A"].life)
        events = result.nested_damage_results[0].events
        self.assertEqual(4, damage_dealt_by_sources(events, source_logical_object_ids=(old,)))
        self.assertEqual(0, damage_dealt_by_sources(events, source_logical_object_ids=(dealer.logical_object_id,)))


class TravelTests(InheritedNativeFixture, unittest.TestCase):
    scene = travel.TimeTravelTests.scene
    counts = travel.TimeTravelTests.counts

    @classmethod
    def setUpClass(cls):
        travel.TimeTravelTests.setUpClass.__func__(cls)

    def test_decision_replay_rejected(self):
        host = self.scene()
        before = self.counts(host)
        effect = dict(op="time_travel", player="A", revision=host.state.revision,
                      event_sequence=host.state.event_sequence, decisions={"clock": "add", "future": "remove"})
        host.apply_effect(effect, actor="A")
        self.assertEqual((before[0] + 1, before[1] - 1), self.counts(host))
        digest = authoritative_state_hash(host.state)
        with self.assertRaises(GameRuleError):
            host.apply_effect(effect, actor="A")
        self.assertEqual(digest, authoritative_state_hash(host.state))


class DivisionTests(InheritedNativeFixture, unittest.TestCase):
    setup_bite = bite.RoutedBiteTests.setup_bite

    @classmethod
    def setUpClass(cls):
        bite.RoutedBiteTests.setUpClass.__func__(cls)

    def test_exact_shared_division(self):
        game, dealer, target, _ = self.setup_bite(2770402)
        host = game.engine
        other = self.add(host, "Grizzly Bears", seat="C")
        hits = tuple(damage.damage_proposal(
            host, proposal_id=seat, actor=seat, source_ref=source.ref,
            target=target.ref, amount=3, combat=False, reason="split",
        ) for seat, source in (("A", dealer), ("C", other)))
        routes = tuple(damage.ExcessRoute(
            seat, damage.recipient_snapshot(host, "B", actor=seat), spill_amount=2,
        ) for seat in ("A", "C"))
        for amount in (None, 1, 3, True):
            with self.assertRaises(damage.DamageError):
                damage._route_excess(host, hits, (routes[0], replace(routes[1], spill_amount=amount)))
        result = damage.resolve_damage_batch(host, hits, excess_route=routes)
        self.assertEqual([1, 2, 1, 2], [row.dealt_amount for row in result.events])
        self.assertFalse(any(row.amount for row in result.excess))


class WindowTests(unittest.TestCase):
    def test_public_reference_boundary(self):
        from types import SimpleNamespace
        from quorune.damage_prevention_creation import DamageSourceReferences

        refs = DamageSourceReferences(frozenset({"old"}), frozenset(), frozenset(), True)
        card = SimpleNamespace(zone="battlefield", phased_out=False, face_down=False,
                               ref="land", object_id="land-1")
        self.assertTrue(refs.permits(card, "land"))
        card.zone = "graveyard"
        self.assertFalse(refs.permits(card, "land"))
        card.object_id = "old"
        self.assertTrue(refs.permits(card, "land"))
        card.zone = "command"
        card.face_down = True
        self.assertFalse(refs.permits(card, "land"))

    def test_creation_uses_copyable_type(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        from quorune.token_creation import _seal_creation_type_lines
        from quorune.creature_token_definition_replacement import creation_member_is_creature
        from quorune.replacement.operations import ReplaceCreatureTokenDefinition

        host = Mock()
        effect = SimpleNamespace(operations=(Mock(spec=ReplaceCreatureTokenDefinition),))
        for printed, current, expected in (("Creature", "Artifact", True), ("Artifact", "Creature", False)):
            host._copyable_characteristics.return_value = {"type_line": printed}
            host._effective_card_data.return_value = {"type_line": current}
            sealed, _, _ = _seal_creation_type_lines(
                host, "A", ({"copy_of": "source"},), (effect,), set(), set())
            self.assertEqual(expected, creation_member_is_creature(sealed[0]))
        host._effective_card_data.assert_not_called()
