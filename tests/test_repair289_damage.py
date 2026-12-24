from dataclasses import replace
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from quorune import damage
from quorune.regeneration import create_regeneration_shield


class RoutedDamageTests(DamageReplacementPipelineBase):
    def stage(self):
        host = self.session(289120, players=4).engine
        return host, *(self.add_permanent(host, seat=s, name="Mishra, Eminent One", ref=s+"-hit")
                       for s in "ABC")

    def test_lethal_division(self):
        host, source, target, peer = self.stage()
        hit = self.proposal(host, source=source, target=target, amount=2)
        hit = replace(hit, source=replace(hit.source, keywords=("deathtouch",)))
        ordinary = self.proposal(host, source=peer, target=target, amount=3, event_id="peer")
        dest = damage.recipient_snapshot(host, "D", actor="A")
        first = damage.ExcessRoute(hit.proposal_id, dest, "a", 2)
        last = damage.ExcessRoute("peer", dest, "c", 2)
        before = host.state.players["D"].life
        with self.assertRaisesRegex(damage.DamageError, "deathtouch"):
            damage.resolve_damage_batch(host, (hit, ordinary), excess_route=(last, first))
        self.assertEqual((0, before), (target.marked_damage, host.state.players["D"].life))
        result = damage.resolve_damage_batch(host, (hit, ordinary), excess_route=(
            replace(last, spill_amount=3), replace(first, spill_amount=1)))
        self.assertEqual((1, before - 4), (target.marked_damage, host.state.players["D"].life))
        self.assertTrue(target.deathtouch_damage)
        self.assertEqual([0], [row.amount for row in result.excess])

    def test_departed_enchantment(self):
        def run():
            host, source, target, peer = self.stage()
            dealer = self.add_permanent(host, seat="D", name="Furnace of Rath", ref="dealer")
            hit = self.proposal(host, source=dealer, target=target, amount=3)
            host.move_card(dealer.object_id, "exile", log=False)
            other = self.proposal(host, source=peer, target=target, amount=3, event_id="other")
            with patch.object(host, "_dispatch_semantic_event", wraps=host._dispatch_semantic_event) as send:
                result = damage.resolve_damage_batch(host, (hit, other))
            received = [call.args[1] for call in send.call_args_list if call.args[:1] == ("damage.received",)]
            self.assertEqual([2], [ctx["excess_amount"] for ctx in received])
            self.assertEqual(hit.source.logical_object_id, result.events[0].source_logical_object_id)
            self.assertNotEqual(dealer.logical_object_id, result.events[0].source_logical_object_id)
            return received, [(e.source, e.dealt_amount) for e in result.events]
        self.assertEqual(run(), run())

    def test_mark_lifecycle(self):
        host, source, target, peer = self.stage()
        create_regeneration_shield(host, target.ref, actor="B", reason="shield",
                                   logical_object_id=target.logical_object_id)
        for n, dealer in enumerate((source, peer, source)):
            hit = self.proposal(host, source=dealer, target=target, amount=2, event_id=f"hit-{n}")
            damage.resolve_damage_batch(host, (hit,))
            self.assertEqual((2, 4, 2)[n], target.marked_damage)
            if n == 1:
                host._stabilize()
                self.assertEqual(("battlefield", 0, 0), (target.zone, target.regeneration_shields,
                                                       target.marked_damage))
        host.turn_steps._expire_card_cleanup_state()
        self.assertEqual(0, target.marked_damage)
