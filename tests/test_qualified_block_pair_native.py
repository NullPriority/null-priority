"""CR509.3f/603.7: actual block qualities are captured before responses."""
import scenario_protocol_fixture as scenario
import json,tempfile,unittest
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.tap_state import NEXT_UNTAP_PROHIBITION_ANNOTATION
from scripts.build_test_database import build_fixture_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class QualifiedBlockPairNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'qualified-block-pairs.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/qualified-block-pair-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Qualified block pairs',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',14)],['Isamaru, Hound of Konda'])

    def test_actual_single_blocked_by_triggers_once_per_blocker_and_skips_a_returned_blocker(self):
        s=self.session(509603702);source=self.add(s.engine,'Sylvan Basilisk',ref='actual-single-pair-basilisk')
        first=self.add(s.engine,'Phyrexian Walker',seat='B',ref='single-pair-first-blocker')
        returned=self.add(s.engine,'Phyrexian Walker',seat='B',ref='single-pair-returned-blocker')
        blink=self.add(s.engine,'Cloudshift',seat='B',zone='hand',ref='single-pair-blocker-blink')
        self.add(s.engine,'Plains',seat='B',ref='single-pair-blink-mana')
        self.add(s.engine,'Counterspell',seat='D',zone='hand',ref='single-pair-private-hand')
        source.acquired_control_turn_count=-1;self.assert_closed(s,source)
        self.prepare(s);self.checkpoint(s);self.attack(s,[(source,'B')])
        self.until(s,lambda game:game.state.pending_decision is not None and game.state.pending_decision.kind=='combat.blockers')
        command={'action_id':'block','blocks':{first.ref:source.ref,returned.ref:source.ref}}
        assert_rejected_action_preserves_state_hash(self, s, 'pilot:C', command)
        result=s.act('pilot:B',command);self.assertTrue(result.ok,result.summary)
        self.until(s,lambda game:len(game.state.stack)==2 and not game.state.pending_trigger_batches)
        self.assertEqual('battlefield',s.state.cards[first.object_id].zone)
        original=s.state.cards[returned.object_id].logical_object_id
        self.cast(s,'B',blink,[returned.ref]);self.resolve_top(s)
        self.assertNotEqual(original,s.state.cards[returned.object_id].logical_object_id)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard',s.state.cards[first.object_id].zone)
        self.assertEqual('battlefield',s.state.cards[returned.object_id].zone)
        self.assertEqual(0,s.state.cards[source.object_id].marked_damage)
        self.assertFalse(s.state.delayed_triggers)
        for seat in 'ABC':self.assertNotIn('single-pair-private-hand',json.dumps(s.packet('pilot:'+seat,full=True)))
        self.replay(s,load=True)

    def test_vertigo_spawn_taps_only_the_blocked_attacker_and_keeps_it_in_combat(self):
        session = self.session(509603703)
        first = self.add(session.engine, 'Generic Bound Body', ref='untap-block-first')
        second = self.add(session.engine, 'Generic Bound Body', ref='untap-block-second')
        spawn = [self.add(session.engine, 'Vertigo Spawn', seat='B', ref=f'untap-block-spawn-{i}') for i in range(2)]
        for attacker in (first, second):
            attacker.acquired_control_turn_count = -1
        self.assert_closed(session, spawn[0])
        scenario.prepare_checkpoint(self, session)
        self.attack(session, [(first, 'B'), (second, 'B')])
        self.until(session, lambda game: game.state.pending_decision.kind == 'combat.blockers')
        command = {'action_id': 'block', 'blocks': {blocker.ref: first.ref for blocker in spawn}}
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:C', command)
        result = scenario.accepted_action(self, session.act, 'pilot:B', command)
        self.until(session, lambda game: len(game.state.stack) == 2 and not game.state.pending_trigger_batches)
        self.assertFalse(session.state.cards[first.object_id].tapped)
        for item in session.state.stack:
            self.assertFalse(item.targets)
            self.assertEqual({'reference': first.ref, 'logical_object_id': first.logical_object_id},
                             item.context['block_counterpart_recipient'])

        session = self.replay(session, load=True)
        self.resolve_top(session)
        self.assertTrue(session.state.cards[first.object_id].tapped)
        self.resolve_top(session)
        attacker = session.state.cards[first.object_id]
        self.assertIn(attacker.object_id, session.state.combat.attackers)
        self.assertIs(attacker.annotations[NEXT_UNTAP_PROHIBITION_ANNOTATION], True)
        self.assertFalse(session.state.cards[second.object_id].tapped)
        self.assertNotIn(NEXT_UNTAP_PROHIBITION_ANNOTATION, session.state.cards[second.object_id].annotations)
        self.replay(session, load=True)

    def test_actual_deathgazer_uses_block_time_color_and_old_recipient_after_pending_load(self):
        s=self.session(509603701)
        first=self.add(s.engine,'Phyrexian Walker',ref='qualified-first-attacker')
        returned=self.add(s.engine,'Phyrexian Walker',ref='qualified-returned-attacker')
        black=self.add(s.engine,'Walking Corpse',ref='qualified-black-attacker')
        gazers=[self.add(s.engine,'Deathgazer',seat='B',ref='actual-qualified-gazer-'+str(i)) for i in range(3)]
        self.add(s.engine,'Vedalken Orrery',seat='B',ref='qualified-black-response-timing')
        darkness=self.add(s.engine,'Darkest Hour',seat='B',zone='hand',ref='actual-after-block-black')
        blink=self.add(s.engine,'Cloudshift',zone='hand',ref='actual-qualified-recipient-blink')
        self.add(s.engine,'Plains',ref='qualified-blink-mana');self.add(s.engine,'Swamp',seat='B',ref='qualified-color-mana')
        self.add(s.engine,'Counterspell',seat='D',zone='hand',ref='qualified-block-private-hand')
        for card in (first,returned,black):card.acquired_control_turn_count=-1
        for card in (gazers[0],darkness,blink):self.assert_closed(s,card)
        self.prepare(s);self.checkpoint(s)
        self.attack(s,[(first,'B'),(returned,'B'),(black,'B')])
        self.until(s,lambda game:game.state.pending_decision is not None and game.state.pending_decision.kind=='combat.blockers')
        command={'action_id':'block','blocks':{g.ref:body.ref for g,body in zip(gazers,(first,returned,black))}}
        assert_rejected_action_preserves_state_hash(self, s, 'pilot:C', command)
        result=s.act('pilot:B',command);self.assertTrue(result.ok,result.summary)
        self.until(s,lambda game:len(game.state.delayed_triggers)==2 and not game.state.stack and game.state.pending_decision.kind=='priority')
        for body in (first,returned,black):self.assertEqual('battlefield',s.state.cards[body.object_id].zone)
        self.cast(s,'B',darkness);self.assertIsNone(self.resolve(s))
        self.assertEqual(['B'],s.engine._effective_card_data(s.state.cards[first.object_id])['colors'])
        original=s.state.cards[returned.object_id].logical_object_id
        self.cast(s,'A',blink,[returned.ref]);self.assertIsNone(self.resolve(s))
        self.assertNotEqual(original,s.state.cards[returned.object_id].logical_object_id)
        self.until(s,lambda game:game.state.phase=='combat' and game.state.step=='end_combat' and bool(game.state.stack) and not game.state.pending_trigger_batches)
        self.assertEqual(2,len(s.state.stack));s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard',s.state.cards[first.object_id].zone)
        self.assertEqual('battlefield',s.state.cards[returned.object_id].zone)
        # Walking Corpse and its blocker trade in combat; no qualified delay was made for it.
        self.assertEqual('graveyard',s.state.cards[black.object_id].zone)
        for seat in 'ABC':self.assertNotIn('qualified-block-private-hand',json.dumps(s.packet('pilot:'+seat,full=True)))
        self.replay(s,load=True)

    def _integrant_game(self, seed):
        from common import resolve_pinned_card_db

        if self.db is type(self).db:
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            leader = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("Blocking pairs", [DeckEntry(leader, 1, "commander"),
                                                           DeckEntry("Plains", 30)], [leader])
        return self.session(seed)

    def _grant_count(self, game, body):
        from quorune.ability_fragments import canonical_ability_fragments, granted_triggered_specs_for_event

        live = game.state.cards[body.object_id]
        effective = game.engine._effective_card_data(live)
        fragments = canonical_ability_fragments(effective.get("ability_fragments", ()))
        grants = tuple(granted_triggered_specs_for_event(fragments, "creature.becomes_blocked_by"))
        self.assertEqual(bool(grants), "menace" in game.engine._combat_keywords(live))
        return len(grants)

    def _integrant_attack(self, game, attacker):
        attacker.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")

    def _declare_pair(self, game, attacker, blockers):
        command = {"action_id": "block", "blocks": {card.ref: attacker.ref for card in blockers}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        scenario.accepted_action(self, game.act, "pilot:B", command)

    def test_integrant_live_scope_and_menace(self):
        game = self._integrant_game(50930601)
        source = self.add(game.engine, "Extraction Integrant", zone="hand", ref="grant-source")
        exhibition = self.add(game.engine, "Servo Exhibition", zone="hand", ref="late-artifacts")
        attacker = self.add(game.engine, "Phyrexian Walker", ref="earlier-artifact")
        attacker.acquired_control_turn_count = -1
        body = self.add(game.engine, "Grizzly Bears", ref="nonartifact")
        ring = self.add(game.engine, "Sol Ring", ref="noncreature")
        opposing = self.add(game.engine, "Memnite", seat="B", ref="foreign-artifact")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="other-blocker")
        self.assert_closed(game, source)
        scenario.prepare_checkpoint(self, game, source, exhibition, mana={"C": 2, "B": 1, "W": 1})
        self.assertEqual(0, self._grant_count(game, attacker))
        self.cast_for(game, "A", source, reserve={"C": 1, "W": 1})
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual(0, self._grant_count(game, attacker))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual([1, 1, 0, 0, 0], [self._grant_count(game, c)
                                          for c in (source, attacker, body, ring, opposing)])
        self.cast(game, "A", exhibition)
        self.resolve_top(game)
        servos = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual([1, 1], [self._grant_count(game, c) for c in servos])
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "block", "blocks": {opposing.ref: attacker.ref}})
        self._declare_pair(game, attacker, ())
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        self.replay(game, load=True)

    def test_integrant_pairs_and_departure_replay(self):
        from unittest.mock import patch
        from quorune import block_transition_engine_adapter as transitions

        game = self._integrant_game(50930602)
        provider = self.add(game.engine, "Extraction Integrant", ref="pair-provider")
        attacker = self.add(game.engine, "Phyrexian Walker", ref="pair-recipient")
        first, other = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"bear-{i}") for i in range(2)]
        shift = self.add(game.engine, "Cloudshift", seat="B", zone="hand", ref="save-bear")
        self.add(game.engine, "Plains", seat="B", ref="shift-land")
        bounce = self.add(game.engine, "Unsummon", zone="hand", ref="bounce-walker")
        self.add(game.engine, "Island", ref="bounce-land")
        bolt = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand", ref="remove-provider")
        self.add(game.engine, "Mountain", seat="C", ref="bolt-land")
        secret = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="hidden-counter")
        self._integrant_attack(game, attacker)
        pending = self.replay(game, load=True)
        with patch.object(transitions, "_new_blocker_context", return_value={}) as omitted:
            self._declare_pair(game, attacker, (first, other))
            self.assertTrue(omitted.called)
            self.assertEqual(1, self._grant_count(game, attacker))
            self.assertFalse(game.state.stack)
            self.assertFalse(game.state.pending_trigger_batches)
        game = pending
        self._declare_pair(game, attacker, (first, other))
        self.until(game, lambda g: len(g.state.stack) == 2 and not g.state.pending_trigger_batches)
        self.assertCountEqual(
            [{"reference": b.ref, "logical_object_id": b.logical_object_id} for b in (first, other)],
            [item.context["block_counterpart_recipient"] for item in game.state.stack])
        for item in game.state.stack:
            self.assertEqual(("A", attacker.object_id), (item.controller, item.source_object_id))
            self.assertFalse(item.targets)
        for seat in "ABC":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(secret.ref, packet)
            self.assertNotIn(secret.printed_name, packet)
        game = self.replay(game, load=True)
        old_id = game.state.cards[other.object_id].logical_object_id
        for seat, spell, target in (("B", shift, other), ("C", bolt, provider), ("A", bounce, attacker)):
            self.cast(game, seat, spell, [target.ref])
            self.resolve_top(game)
            self.assertEqual(2, len(game.state.stack))
        self.assertNotEqual(old_id, game.state.cards[other.object_id].logical_object_id)
        self.assertEqual("graveyard", game.state.cards[provider.object_id].zone)
        self.assertEqual("hand", game.state.cards[attacker.object_id].zone)
        self.assertIsNone(self.resolve(game))
        for body, value in ((first, 1), (other, 2)):
            self.assertEqual([value, value], [game.engine._numeric_stat(body.object_id, stat)
                                              for stat in ("power", "toughness")])
        self.replay(game, load=True)

    def test_integrant_overlapping_grants_and_order(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        game = self._integrant_game(50930603)
        for i in range(2):
            self.add(game.engine, "Extraction Integrant", ref=f"provider-{i}")
        attacker = self.add(game.engine, "Phyrexian Walker", ref="double-grant")
        small = self.add(game.engine, "Memnite", seat="B", ref="dies")
        large = self.add(game.engine, "Phyrexian Walker", seat="B", ref="survives")
        self._integrant_attack(game, attacker)
        self.assertEqual(2, self._grant_count(game, attacker))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "block", "blocks": {large.ref: attacker.ref}})
        self._declare_pair(game, attacker, (small, large))
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        group, = game.state.pending_trigger_batches[0].groups
        self.assertEqual("A", group.controller)
        ordered = sorted(group.items, key=lambda i: i.event_facts["block_counterpart_recipient"]["reference"] == small.ref)
        self.assertEqual(4, len({item.ref for item in ordered}))
        self.assertEqual([large.ref] * 2 + [small.ref] * 2,
                         [item.event_facts["block_counterpart_recipient"]["reference"] for item in ordered])
        order = {"action_id": "order", "triggers": [item.ref for item in ordered]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", order)
        scenario.accepted_action(self, game.act, "pilot:A", order)
        self.assertEqual(4, len(game.state.stack))
        seen_small = seen_large = 0
        while game.state.stack:
            ref = game.state.stack[-1].context["block_counterpart_recipient"]["reference"]
            self.resolve_top(game)
            seen_small += int(ref == small.ref)
            seen_large += int(ref == large.ref)
            self.assertEqual("graveyard" if seen_small else "battlefield", game.state.cards[small.object_id].zone)
            self.assertEqual(3 - seen_large, game.engine._numeric_stat(large.object_id, "toughness"))
        self.assertEqual((2, 2), (seen_small, seen_large))
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual(3, game.engine._numeric_stat(large.object_id, "toughness"))
        self.replay(game, load=True)

    def test_integrant_put_blocking_is_not_a_block(self):
        game = self._integrant_game(50930604)
        self.add(game.engine, "Extraction Integrant", ref="token-provider")
        attacker = self.add(game.engine, "Phyrexian Walker", ref="token-attacker")
        king = self.add(game.engine, "Brimaz, King of Oreskos", seat="B", ref="token-producer")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="declared-blocker")
        self._integrant_attack(game, attacker)
        self._declare_pair(game, attacker, (king, other))
        self.until(game, lambda g: len(g.state.stack) == 3 and not g.state.pending_trigger_batches)
        self.assertEqual(["A", "A", "B"], [item.controller for item in game.state.stack])
        self.assertEqual(king.object_id, game.state.stack[-1].source_object_id)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
        self.assertIn(token.object_id, game.state.combat.blockers[attacker.object_id])
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertCountEqual([king.ref, other.ref],
                              [item.context["block_counterpart_recipient"]["reference"] for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([3, 1, 1], [game.engine._numeric_stat(c.object_id, "toughness")
                                     for c in (king, other, token)])
        self.replay(game, load=True)
