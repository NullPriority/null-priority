from dataclasses import replace

from damage_replacement_support import DamageReplacementPipelineBase
from quorune import damage, life_change as life
from quorune.life_gain_permission import LifeGainPermissionSnapshot


class DamageTests(DamageReplacementPipelineBase):
    def stage(self):
        host = self.session(286120, players=4).engine
        cards = [self.add_permanent(host, seat=s, name="Mishra, Eminent One", ref=s+"-hit")
                 for s in "AB"]
        return host, *cards

    def test_divide(self):
        host, source, target = self.stage()
        hit = self.proposal(host, source=source, target=target, amount=8)
        c, d = (damage.ExcessRoute(hit.proposal_id, damage.recipient_snapshot(host, seat, actor="A"),
                                   "spill-"+seat, n) for seat, n in (("C", 1), ("D", 3)))
        for bad in (replace(d, spill_amount=2), replace(d, spill_amount=4),
                    replace(d, spill_id=c.spill_id), replace(d, destination=c.destination)):
            with self.assertRaises(damage.DamageError):
                damage.resolve_damage_batch(host, (hit,), excess_route=(c, bad))
            self.assertEqual(0, target.marked_damage)
        result = damage.resolve_damage_batch(host, (hit,), excess_route=(d, c))
        self.assertEqual([(target.ref, 4), ("C", 1), ("D", 3)],
                         [(e.target, e.dealt_amount) for e in result.events])
        self.assertEqual(4, target.marked_damage)
        self.assertEqual([0], [row.amount for row in result.excess])

    def test_reentry(self):
        host, source, target = self.stage()
        hit = self.proposal(host, source=source, target=target, amount=2)
        host.move_card(source.object_id, "exile", log=False)
        host.move_card(source.object_id, "battlefield", controller="A", log=False)
        fresh = self.proposal(host, source=source, target=target, amount=3, event_id="fresh")
        self.assertNotEqual(hit.source.logical_object_id, fresh.source.logical_object_id)
        result = damage.resolve_damage_batch(host, (hit, fresh))
        self.assertEqual([hit.source.logical_object_id, fresh.source.logical_object_id],
                         [e.source_logical_object_id for e in result.events])
        self.assertEqual(5, target.marked_damage)
        self.assertEqual(1, len(result.excess))

    def test_repair286_damage_DamageTests_permissions(self):
        host, *_ = self.stage()
        req = life.LifeChangeRequest
        with self.assertRaises(life.LifeChangeError):
            life.prepare_life_change_batch(host, (req("fake", "B", -2, cause=life.RADIATION_CAUSE),))
        plan = life.prepare_life_change_batch(
            host, (req("up", "A", 3), req("down", "B", -2), req("ok", "C", -1)),
            gain_permissions=LifeGainPermissionSnapshot(("A",), ("B",)))
        self.assertEqual({"A": 0, "B": 0, "C": -1}, {r.player: r.delta for r in plan.records})
        first, *rest = plan.requested_events
        forged = replace(first, payload={**first.payload, "amount": 1})
        with self.assertRaises(life.LifeChangeError):
            life.commit_life_change_batch(host, replace(plan, requested_events=(forged, *rest)))
        life.commit_life_change_batch(host, plan)
