"""Joined damage planning and finalized trigger regressions."""
from dataclasses import replace
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from quorune import damage
from quorune.damage_prevention import _effective_absorb_instances
from quorune.record import authoritative_state_hash


class JoinedDamageTests(DamageReplacementPipelineBase):
    def stage(self):
        engine = self.session(273120, players=4).engine
        cards = [self.add_permanent(engine, seat=s, name="Mishra, Eminent One", ref=s+"-hit")
                 for s in "ABC"]
        return engine, *cards

    def test_closure273_join_damage_JoinedDamageTests_routes(self):
        engine, source, first, second = self.stage()
        first.marked_damage = 1
        hits = tuple(self.proposal(engine, source=source, target=card, amount=7, event_id=key)
                     for key, card in zip(("one", "two"), (first, second)))
        dest = damage.recipient_snapshot(engine, "D", actor="A")
        routes = tuple(damage.ExcessRoute(hit.proposal_id, dest) for hit in hits)
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(damage.DamageError):
            damage.prepare_damage_batch(engine, hits, excess_route=(
                routes[0], replace(routes[1], spill_id="one:excess")))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        planned = damage.prepare_damage_batch(engine, hits, excess_route=routes)
        self.assertEqual(planned.events, damage.prepare_damage_batch(
            engine, hits, excess_route=routes[::-1]).events)
        result = damage.commit_prepared_damage_batch(engine, planned)
        self.assertEqual([(first.ref, 3), ("D", 4), (second.ref, 4), ("D", 3)],
                         [(e.target, e.dealt_amount) for e in result.events])

    def test_printed(self):
        data = {"keywords": ["Absorb"], "oracle_text": "Flying\nAbsorb 2 (Prevent damage.)"}
        self.assertEqual((2,), _effective_absorb_instances(data))
        self.assertEqual((), _effective_absorb_instances(dict(data, keywords=[])))
        self.assertEqual((), _effective_absorb_instances(dict(data, absorb_instances=[])))
        self.assertEqual((), _effective_absorb_instances(dict(data, oracle_text="Other creatures gain absorb 2.")))
        for locked, expected in ((False, 2), (True, 6)):
            engine, source, target, peer = self.stage()
            read = engine._effective_card_data
            def effective(card, *args, **kwargs):
                row = read(card, *args, **kwargs)
                return {**row, **data, "executable_oracle_text": data["oracle_text"]} if card is target else row
            hits = tuple(self.proposal(engine, source=card, target=target, event_id=card.ref,
                                       unpreventable=locked) for card in (source, peer))
            with patch.object(engine, "_effective_card_data", side_effect=effective):
                prepared = damage.prepare_damage_batch(engine, hits)
                damage.commit_prepared_damage_batch(engine, prepared)
            self.assertEqual(expected, target.marked_damage)

    def test_sources(self):
        engine, source, target, peer = self.stage()
        target.annotations["copy_overrides"] = {"keywords": ["Absorb 2"]}
        hits = tuple(self.proposal(engine, source=card, target=recipient, amount=n, event_id=str(i))
                     for i, (card, recipient, n) in enumerate((
                         (source, target, 4), (peer, "D", 5), (peer, target, 2))))
        with patch.object(damage, "_collect_dealt_damage_triggers") as dispatch:
            damage.resolve_damage_batch(engine, hits)
        self.assertEqual([(2, 2), (5, 5)], [(call.args[1]["amount"], call.args[1]["source_damage_dealt"])
                                           for call in dispatch.call_args_list])
