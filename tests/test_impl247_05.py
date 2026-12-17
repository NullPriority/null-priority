"""CR 120.4a and 120.10 use distinct stages of the same damage transaction."""

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_trample_bite as bite
from quorune import damage
from quorune.creature_power_damage import _trample_bite_proposals
from quorune.creature_power_damage_model import trample_bite_effect
from quorune.excess_damage import committed_recipient_excess
from quorune.record import authoritative_state_hash


class RoutedBiteTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bite.TrampleBiteTests.setUpClass.__func__(cls)

    def setup_bite(self, seed):
        game = self.session(seed)
        dealer = self.add(game.engine, "Colossal Dreadmaw")
        target = self.add(game.engine, "Darksteel Myr", seat="B")
        target.counters["+1/+1"] = 2
        target.marked_damage = 1
        effect = {**trample_bite_effect(), "source": dealer.ref, "target": target.ref}
        return game, dealer, target, effect

    def test_producer_uses_initial_route_and_preserves_split_receipts(self):
        game, dealer, target, effect = self.setup_bite(2470501)
        host = game.engine
        prefix = f"damage.creature-power:{host.state.revision}:{host.state.event_sequence + 1}:trample"
        before = authoritative_state_hash(game.state)
        with patch.object(damage, "_route_excess", wraps=damage._route_excess) as route:
            hits = _trample_bite_proposals(host, effect, actor="A", reason="bite")
            route.assert_called_once()
            original, = route.call_args.args[1]
            self.assertEqual((target.ref, 6), (original.recipient.ref, original.amount))
        self.assertEqual([(prefix + ":0", target.ref, 2), (prefix + ":1", "B", 4)],
                         [(hit.proposal_id, hit.recipient.ref, hit.amount) for hit in hits])
        self.assertEqual({dealer.logical_object_id}, {hit.source.logical_object_id for hit in hits})
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_replayed_receipts_cannot_swap_roles_or_mix_batches(self):
        from quorune.creature_power_damage import CreaturePowerDamageError, resolve_creature_power_damage

        game, _, _, effect = self.setup_bite(2470507)
        before = authoritative_state_hash(game.state)
        ids = ["damage.creature-power:12:34:trample:0", "damage.creature-power:12:34:trample:1"]
        with patch("quorune.creature_power_damage.resolve_damage_batch") as resolve:
            resolve.return_value.events = ()
            for bad in (ids[::-1], [ids[0], ids[0]], [ids[0], ids[1].replace(":34:", ":35:")],
                        [1, 2], [ids[0]], [], None):
                with self.subTest(ids=bad), self.assertRaises(CreaturePowerDamageError):
                    resolve_creature_power_damage(
                        game.engine, {**effect, "_replacement_event_ids": bad}, actor="A", reason="bite",
                    )
            resolve.assert_not_called()
            resolve_creature_power_damage(
                game.engine, {**effect, "_replacement_event_ids": ids}, actor="A", reason="bite",
            )
            self.assertEqual(ids, [p.proposal_id for p in resolve.call_args.args[1]])
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_full_overflow_keeps_second_event_identity(self):
        game, _, target, effect = self.setup_bite(2470502)
        target.marked_damage = 3
        hit, = _trample_bite_proposals(game.engine, effect, actor="A", reason="bite")
        self.assertEqual(("B", 6), (hit.recipient.ref, hit.amount))
        self.assertTrue(hit.proposal_id.endswith(":trample:1"))

    def test_stale_recipient_rejected_before_damage(self):
        game, _, target, effect = self.setup_bite(2470503)
        original, spill = _trample_bite_proposals(game.engine, effect, actor="A", reason="bite")
        stale = replace(original, recipient=replace(original.recipient, logical_object_id="earlier"))
        before = authoritative_state_hash(game.state)
        with self.assertRaises(damage.DamageError):
            damage.prepare_damage_batch(
                game.engine, (stale,), excess_route=damage.ExcessRoute(stale.proposal_id, spill.recipient),
            )
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_shield_does_not_reassign_spill_on_replay(self):
        game, dealer, target, _ = self.setup_bite(2470504)
        spell = self.add(game.engine, bite.CARD, zone="hand")
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-bite")
        target.counters["shield"] = 1
        bite.TrampleBiteTests.setup_spell(self, game, spell, dealer)
        before = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.cast(game, "A", spell, [dealer.ref, target.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({**before, "B": before["B"] - 4},
                         {seat: game.state.players[seat].life for seat in "ABCD"})
        self.assertEqual(1, game.state.cards[target.object_id].marked_damage)
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_simultaneous_peer_changes_initial_amount_only_once(self):
        game, _, target, effect = self.setup_bite(2470505)
        host = game.engine
        retained, spill = _trample_bite_proposals(host, effect, actor="A", reason="bite")
        other = self.add(host, "Grizzly Bears", seat="C")
        peer = damage.damage_proposal(
            host, proposal_id="peer", actor="C", source_ref=other.ref,
            target=target.ref, amount=1, combat=False, reason="peer",
        )
        initial = replace(retained, amount=6)
        route = damage.ExcessRoute(initial.proposal_id, spill.recipient)
        for group in ((initial, peer), (peer, initial)):
            routed = damage._route_excess(host, group, route)
            self.assertEqual({peer.proposal_id: 1, initial.proposal_id: 1,
                              initial.proposal_id + ":excess": 5},
                             {hit.proposal_id: hit.amount for hit in routed})

    def test_default_commit_dispatches_one_final_excess_for_two_dealers(self):
        game, dealer, target, _ = self.setup_bite(2470506)
        host = game.engine
        other = self.add(host, "Grizzly Bears", seat="C")
        self.prepare(game, mana={})
        proposals = tuple(damage.damage_proposal(
            host, proposal_id=f"hit-{actor}", actor=actor, source_ref=source.ref,
            target=target.ref, amount=amount, combat=False, reason="simultaneous",
        ) for actor, source, amount in (("A", dealer, 2), ("C", other, 5)))
        with patch.object(host, "_dispatch_semantic_event", wraps=host._dispatch_semantic_event) as spy:
            result = damage.resolve_damage_batch(host, proposals)
        contexts = [call.args[1] for call in spy.call_args_list
                    if len(call.args) >= 2 and call.args[0] == "damage.received"]
        context, = contexts
        self.assertEqual((7, 5, target.logical_object_id, result.event_batch_id),
                         (context["amount"], context["excess_amount"],
                          context["target_logical_object_id"], context["event_id"]))
        dealt = [call.args[1] for call in spy.call_args_list
                 if len(call.args) >= 2 and call.args[0] == "damage.dealt"]
        self.assertEqual({dealer.logical_object_id: 2, other.logical_object_id: 5},
                         {row["source_logical_object_id"]: row["amount"] for row in dealt})
        self.assertTrue(all("excess_amount" not in row for row in dealt))


class ExcessOccurrenceTests(unittest.TestCase):
    def setUp(self):
        self.card = SimpleNamespace(
            object_id="x", logical_object_id="x@2", zone="battlefield",
            counters={"loyalty": 4, "defense": 2},
        )
        self.host = SimpleNamespace(
            state=SimpleNamespace(cards={"x": self.card}),
            _effective_card_data=lambda _: {"type_line": "Planeswalker Battle"},
            _type_parts=lambda _: ({"planeswalker", "battle"}, set(), set()),
        )

    def hit(self, amount):
        return SimpleNamespace(
            target_kind="permanent", target_object_id="x", target_logical_object_id="x@2",
            dealt_amount=amount, source_keywords=(), target="ref", target_controller="B",
            target_types=("battle", "planeswalker"), target_subtypes=(), combat=False,
        )

    def test_invalid_negative_threshold_rejected_before_followup(self):
        self.card.counters["defense"] = -1
        with self.assertRaises(ValueError):
            committed_recipient_excess(self.host, (self.hit(3),))

    def test_multitype_before_counters_and_after_prevention(self):
        from quorune.damage_received_events import dispatch_received_damage_events

        for prevented, expected in ((0, 4), (2, 2), (4, None)):
            with self.subTest(prevented=prevented):
                self.card.counters.update(loyalty=4, defense=2)
                hits = (self.hit(2), self.hit(4 - prevented))
                result = SimpleNamespace(
                    events=hits, event_batch_id="damage-1",
                    excess=committed_recipient_excess(self.host, hits),
                )
                self.card.counters.clear()
                contexts = []
                self.host._semantic_pause_annotation = lambda: None
                self.host._dispatch_semantic_event = lambda event, context, **_: contexts.append(context)
                with patch("quorune.trigger_processing.collect_controlled_combat_token_triggers"), patch(
                    "quorune.trigger_processing.collect_received_damage_watch_items", return_value=(),
                ):
                    dispatch_received_damage_events(
                        self.host, result, sources=(), source_zones={}, trigger_batch=[],
                    )
                context, = contexts
                self.assertEqual(6 - prevented, context["amount"])
                self.assertEqual(expected, context.get("excess_amount"))

    def test_threshold_parity_across_multitype_and_large_exact_amounts(self):
        from quorune.creature_power_damage_model import split_trample_bite_damage

        # Explicit oracles include a negative toughness and a defense of zero.
        for total, toughness, marked, touch, loyalty, defense, expected in (
            (5, 3, 1, False, None, None, (2, 3)),
            (5, 3, 1, True, 2, 4, (1, 4)),
            (6, 8, 2, False, 4, 2, (2, 4)),
            (6, 8, 2, False, 2, 4, (2, 4)),
            (1, -1, 0, True, None, None, (0, 1)),
            (3, 3, 0, False, None, 0, (0, 3)),
            (2**80, 5, 1, False, None, None, (4, 2**80 - 4)),
        ):
            with self.subTest(expected=expected, loyalty=loyalty, defense=defense):
                self.assertEqual(expected, split_trample_bite_damage(
                    total, toughness=toughness, marked=marked, deathtouch=touch,
                    loyalty=loyalty, defense=defense,
                ))

    def test_excess_follows_the_incarnation_and_never_a_combat_subset(self):
        from quorune.damage_received_events import dispatch_received_damage_events

        # Two logical identities sharing a physical card cannot exchange facts.
        hit, old = self.hit(6), self.hit(1)
        hit.combat = True
        old.target_logical_object_id = "x@1"
        result = SimpleNamespace(
            events=(old, hit), event_batch_id="damage-2",
            excess=committed_recipient_excess(self.host, (hit,)),
        )
        contexts = []
        self.host._semantic_pause_annotation = lambda: None
        self.host._dispatch_semantic_event = lambda event, context, **_: contexts.append((
            event, context["target_logical_object_id"], context.get("excess_amount"),
        ))
        with patch("quorune.trigger_processing.collect_controlled_combat_token_triggers"), patch(
            "quorune.trigger_processing.collect_received_damage_watch_items", return_value=(),
        ):
            dispatch_received_damage_events(
                self.host, result, sources=(), source_zones={}, trigger_batch=[],
            )
        self.assertEqual([
            ("damage.received", "x@1", None),
            ("damage.received", "x@2", 4),
            ("combat.damage.received", "x@2", None),
        ], contexts)
