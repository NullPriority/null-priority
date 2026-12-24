from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from quorune import damage
from quorune.life_gain_permission import LifeGainPermissionSnapshot
from quorune.life_state import LifeStateError, pay_life_costs
from quorune.model import GameConfig
from quorune.rules.player_life_exchange import plan_player_life_exchange, redistribution_candidates
from quorune.team import TeamLedger


class DamageSequenceTests(DamageReplacementPipelineBase):
    def stage(self):
        engine = self.session(276120, players=4).engine
        cards = [self.add_permanent(engine, seat=s, name="Mishra, Eminent One", ref=s+"-hit")
                 for s in "ABC"]
        return engine, *cards

    def test_repair276_damage_DamageSequenceTests_threshold(self):
        engine, source, target, peer = self.stage()
        hits = tuple(self.proposal(engine, source=source, target=target, event_id=k)
                     for k in ("one", "two"))
        dest = damage.recipient_snapshot(engine, "D", actor="A")
        routes = tuple(damage.ExcessRoute(hit.proposal_id, dest) for hit in hits)
        planned = damage.prepare_damage_batch(engine, hits, excess_route=routes)
        self.assertEqual(planned.events, damage.prepare_damage_batch(
            engine, hits, excess_route=routes[::-1]).events)
        with self.assertRaises(damage.DamageError):
            damage.prepare_damage_batch(engine, hits, excess_route=routes[:1]*2)
        result = damage.commit_prepared_damage_batch(engine, planned)
        self.assertEqual([(target.ref, 3), (target.ref, 1), ("D", 2)],
                         [(e.target, e.dealt_amount) for e in result.events])

    def test_discovery(self):
        engine, source, target, peer = self.stage()
        hits = tuple(self.proposal(engine, source=card, target=target, amount=n, event_id=str(i))
                     for i, (card, n) in enumerate(((source, 2), (peer, 4), (source, 1))))
        dispatch = engine._dispatch_semantic_event
        observations = []
        extras = []

        def observe(event, context, **kwargs):
            if event == "damage.dealt":
                observations.append((target.marked_damage, context["source_damage_dealt"]))
            if "excess_amount" in context:
                extras.append((target.marked_damage, context["excess_amount"]))
            return dispatch(event, context, **kwargs)

        with patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
            damage.resolve_damage_batch(engine, hits)
        self.assertEqual([(0, 3), (0, 4), (0, 3)], observations)
        self.assertEqual([(0, 3)], extras)
        self.assertEqual(7, target.marked_damage)

    def test_departed(self):
        engine, source, target, peer = self.stage()
        hit = self.proposal(engine, source=source, target="D")
        engine.move_card(source.object_id, "exile")
        result = damage.resolve_damage_batch(engine, (hit,))
        self.assertEqual(3, result.dealt_amount)
        self.assertEqual(hit.source.logical_object_id, result.events[0].source_logical_object_id)

    def test_repair276_damage_DamageSequenceTests_pool(self):
        engine, *_ = self.stage()
        engine.state.config = GameConfig(format_name="two_headed_giant",
                                         giant_teams={"A": "1", "B": "1", "C": "2", "D": "2"})
        ledger = TeamLedger.read(engine.state)
        for seat, life in zip("ABCD", (5, 5, 10, 10)):
            engine.state.players[seat].life = life
        with self.assertRaises(LifeStateError):
            pay_life_costs(engine, (("A", 3), ("B", 3)))
        lives = {s: engine.state.players[s].life for s in "ABCD"}
        self.assertEqual(("C", "D"), redistribution_candidates(lives, ("A",), ledger=ledger))
        for denied in (LifeGainPermissionSnapshot(("A",)), LifeGainPermissionSnapshot((), ("D",))):
            self.assertIsNone(plan_player_life_exchange("B", "C", lives, denied, ledger=ledger))
        lives["A"] += 1
        with self.assertRaises(ValueError):
            redistribution_candidates(lives, ("B",), ledger=ledger)
        with self.assertRaises(ValueError):
            plan_player_life_exchange("B", "C", lives, LifeGainPermissionSnapshot(), ledger=ledger)
        pay_life_costs(engine, (("A", 2), ("B", 3)))
        self.assertEqual([0, 0], [engine.state.players[s].life for s in "AB"])

    def test_repair276_damage_DamageSequenceTests_mask(self):
        from quorune.damage_prevention_creation import DamageSourceReferences
        from quorune.manifest import MANIFEST_MARKER
        from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics

        engine, source, *_ = self.stage()
        source.face_down = True
        source.annotations[MANIFEST_MARKER] = {"schema_version": 1}
        source.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        refs = DamageSourceReferences(frozenset(), frozenset(), frozenset(), True)
        self.assertTrue(refs.permits(source, source.ref))
        source.annotations[MANIFEST_MARKER] = {"schema_version": True}
        self.assertFalse(refs.permits(source, source.ref))
