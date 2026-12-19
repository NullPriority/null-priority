# Owner-level exchanges, independent of card admission.
import unittest
from unittest.mock import patch

import test_created_entry_aura_attachment as native
import test_impl248_28 as pooled
from test_life_effect_runtime import _Host

from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.effect_runtime.player_life_exchange import resolve_life_redistribution
from quorune.hand_library_redraw_model import HandLibraryArrivalOrder
from quorune.life_gain_permission import LifeGainPermissionSnapshot
from quorune.record import authoritative_state_hash
from quorune.rules.player_life_exchange import redistribution_candidates
from quorune.rules.zone_exchange import ZoneExchangePlan
from quorune.team import TeamLedger


def identity(card):
    return ContinuousObjectIdentity(card.object_id, card.logical_object_id)


class ExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = native.CreatedEntryAuraAttachmentTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def test_attached_pair(self):
        game, old, target = self.runtime.begin(273011)
        new = self.runtime.add(game.engine, "Pacifism", zone="hand", ref="swap-pacifism")
        plan = ZoneExchangePlan.aura_swap(game.state, "A", identity(old), identity(new))
        self.assertNotIn(new.object_id, repr(plan))
        self.assertTrue(plan.commit(game.engine, reason="exchange"))
        self.assertEqual("hand", game.state.cards[old.object_id].zone)
        self.assertEqual(target.object_id, game.state.cards[new.object_id].attached_to)
        self.assertEqual([new.object_id], game.state.cards[target.object_id].attachments)
        self.assertFalse(plan.commit(game.engine, reason="stale"))

    def test_declined_or_illegal(self):
        game, old, target = self.runtime.begin(273012)
        new = self.runtime.add(game.engine, "Wild Growth", zone="hand")
        before = authoritative_state_hash(game.state)
        self.assertIsNone(ZoneExchangePlan.aura_swap(game.state, "A", identity(old), None))
        plan = ZoneExchangePlan.aura_swap(game.state, "A", identity(old), identity(new))
        self.assertFalse(plan.commit(game.engine, reason="illegal"))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([old.object_id], game.state.cards[target.object_id].attachments)

    def test_both_nonempty(self):
        game = self.runtime.session(273013)
        zones = game.state.players["A"].zones
        chosen = tuple(reversed(zones["hand"]))
        original = tuple(zones["library"])
        self.assertGreater(len(chosen), 1)
        self.assertTrue(original)
        plan = ZoneExchangePlan.whole_hand_and_library(game.state, "A")
        order = HandLibraryArrivalOrder("A", "bottom", chosen)
        self.assertTrue(plan.commit(game.engine, reason="whole", library_order=order))
        self.assertEqual(chosen, tuple(zones["library"]))
        self.assertCountEqual(original, zones["hand"])
        for seat in "BCD":
            view = str(game.projector._snapshot("pilot:" + seat))
            for oid in chosen:
                self.assertNotIn(oid, view)

    def test_owned_only(self):
        game = self.runtime.session(273014)
        hand = game.state.players["A"].zones["hand"]
        other = game.state.players["B"].zones["hand"][0]
        game.engine.move_card(other, "exile")
        plan = ZoneExchangePlan.hand_and_exile(game.state, "A", hand[:1], (other,))
        self.assertFalse(plan.commit(game.engine, reason="foreign"))
        plan = ZoneExchangePlan.hand_and_exile(game.state, "A", hand[:1], ())
        self.assertTrue(plan.commit(game.engine, reason="empty"))
        self.assertIsNone(game.state.cards[plan.hand[0].object_id].attached_to)

    def test_pool_filter(self):
        host = pooled.table()
        lives = dict(zip("ABCD", pooled.totals(host)))
        ledger = TeamLedger.read(host.state)
        self.assertEqual(("C", "D"), redistribution_candidates(lives, ("B",), ledger=ledger))
        pair = (("A", "C"), ("C", "A"))
        kwargs = dict(effect={}, actor="A", reason="totals")
        self.assertIsNone(resolve_life_redistribution(host, (*pair, ("B", "B")), **kwargs))
        self.assertEqual((20, 20, 10, 10), pooled.totals(host))
        resolve_life_redistribution(host, pair, **kwargs)
        self.assertEqual((10, 10, 20, 20), pooled.totals(host))

    def test_rotate(self):
        host = _Host(tuple("ABCD"))
        for seat, life in zip("ABCD", (10, 20, 30, 40)):
            host.state.players[seat].life = life
        assignments = tuple(zip("ABCD", "BCAD"))
        kwargs = dict(effect={}, actor="A", reason="totals")
        for denial in (LifeGainPermissionSnapshot(("A",)), LifeGainPermissionSnapshot((), ("C",))):
            with patch("quorune.effect_runtime.player_life_exchange.collect_life_gain_permissions",
                       return_value=denial):
                self.assertIsNone(resolve_life_redistribution(host, assignments, **kwargs))
            self.assertEqual((10, 20, 30, 40), pooled.totals(host))
            self.assertEqual([], host.semantic_events)
        resolve_life_redistribution(host, assignments, **kwargs)
        self.assertEqual((20, 30, 10, 40), pooled.totals(host))
