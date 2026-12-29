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


ACOLYTE = "Acolyte of the Inferno"
DRAKE = "Flailing Drake"
VIGILANTE = "Somberwald Vigilante"


def block_damage_fixture():
    def legalities(formats):
        keys = (
            "alchemy brawl commander competitivebrawl duel future gladiator historic legacy modern "
            "oathbreaker oldschool pauper paupercommander penny pioneer predh premodern standard "
            "standardbrawl timeless tlr vintage"
        )
        return {key: "legal" if key in formats.split() else "not_legal" for key in keys.split()}

    shared = {"loyalty": None, "defense": None, "produced_mana": [], "faces": [], "layout": "normal"}
    cards = [
        {
            **shared, "oracle_id": "35bf67e0-8141-4664-b762-2c613353e1eb", "name": ACOLYTE,
            "mana_cost": "{2}{R}", "cmc": 3, "type_line": "Creature — Human Monk",
            "colors": ["R"], "color_identity": ["R"], "keywords": ["Renown"],
            "power": "3", "toughness": "1", "released_at": "2015-07-17",
            "legalities": legalities("commander duel legacy modern oathbreaker pioneer tlr vintage"),
            "oracle_text": (
                "Renown 1 (When this creature deals combat damage to a player, if it isn't renowned, put a +1/+1 counter on it and it becomes renowned.)\n"
                "Whenever this creature becomes blocked by a creature, it deals 2 damage to that creature."
            ),
        },
        {
            **shared, "oracle_id": "93b6a170-a816-4556-aa27-a729231715e7", "name": DRAKE,
            "mana_cost": "{3}{G}", "cmc": 4, "type_line": "Creature — Drake",
            "colors": ["G"], "color_identity": ["G"], "keywords": ["Flying"],
            "power": "2", "toughness": "3", "released_at": "1997-10-14",
            "legalities": legalities("commander duel legacy oathbreaker penny predh premodern vintage"),
            "oracle_text": (
                "Flying\n"
                "Whenever this creature blocks or becomes blocked by a creature, that creature gets +1/+1 until end of turn."
            ),
        },
        {
            **shared, "oracle_id": "31c77036-8627-476a-996b-2a6b005c9e12", "name": VIGILANTE,
            "mana_cost": "{R}", "cmc": 1, "type_line": "Creature — Human Warrior",
            "colors": ["R"], "color_identity": ["R"], "keywords": [],
            "power": "1", "toughness": "1", "released_at": "2013-09-06",
            "legalities": legalities("commander duel legacy modern oathbreaker pauper paupercommander penny tlr vintage"),
            "oracle_text": (
                "Whenever this creature becomes blocked by a creature, this creature deals 1 damage to that creature."
            ),
        },
    ]
    comments = (
        (cards[0]["oracle_id"], "2015-06-22", (
            "Acolyte of the Inferno's last ability triggers and resolves before combat damage is dealt. If that causes each creature blocking Acolyte of the Inferno to be destroyed, Acolyte of the Inferno will remain blocked and neither deal nor be dealt combat damage.",
            "Acolyte of the Inferno's last ability will trigger once for each creature that blocks it. Each of those creatures will be dealt 2 damage.",
            "If a creature with renown deals combat damage to its controller because that damage was redirected, renown will trigger.",
            "If a renown ability triggers, but the creature leaves the battlefield before that ability resolves, the creature doesn't become renowned. Any ability that triggers \"whenever a creature becomes renowned\" won't trigger.",
            "Renown won't trigger when a creature deals combat damage to a planeswalker or another creature. It also won't trigger when a creature deals noncombat damage to a player.",
        )),
        (cards[2]["oracle_id"], "2012-05-01", (
            "Somberwald Vigilante’s ability will trigger for each creature it becomes blocked by.",
            "The ability resolves before combat damage is dealt, so it could cause blocking creatures to be destroyed and thus not deal combat damage.",
        )),
    )
    return {
        "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
        "cards": cards,
        "rulings": [
            {"oracle_id": oid, "published_at": date, "source": "wotc", "comment": comment}
            for oid, date, notes in comments for comment in notes
        ],
    }


class BlockerDamageNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from native_database_fixture import finish_bound_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = folder / "block-damage.json"
        source.write_text(json.dumps(block_damage_fixture()), encoding="utf-8")
        path = folder / "block-damage.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "qualified-block-pair-cards.json", source,
        ], path)
        finish_bound_native_database(cls, path, deck_name="Blocker damage")

    def test_whole_cards_bind_one_opposite_incarnation_and_reject_unrelated_pronouns(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from test_controller_creature_keyword_absence import register_card

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        for name, amount in ((ACOLYTE, 2), (VIGILANTE, 1)):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_card(card)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                pair, = (n for n in ir.faces[0].nodes if n.event == "creature.becomes_blocked_by")
                self.assertEqual(card.oracle_text.splitlines()[-1], card.oracle_text[pair.span.start:pair.span.end])
                self.assertIsNone(pair.target_schema)
                self.assertEqual(({
                    "op": "damage", "source": "$source", "target": "$event.block_counterpart", "amount": amount,
                },), pair.effects)
                self.assertTrue({"trigger.event.block_pair_counterpart", "damage.source.stack_current_or_lki"}
                                <= set(pair.capability_dependencies))
                if name == ACOLYTE:
                    renown, = (n for n in ir.faces[0].nodes if n.event == "damage.dealt.self")
                    self.assertEqual(1, renown.effects[0]["amount"])
                    self.assertIn("intervening_condition", renown.runtime_coverage)
                    self.assertIn("counter.producer.renown", renown.capability_dependencies)
                binding, _ = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])

        drake = compile_card(self.db.lookup(DRAKE, fuzzy=False))
        self.assertEqual(["trigger_effect"], [r.kind for r in drake.material_residuals])
        original = self.db.lookup(ACOLYTE, fuzzy=False)
        text = original.oracle_text
        renamed = compile_card(replace(original, name="Generic Block Observer", oracle_text=text.replace("deals 2", "deals 4")))
        self.assertEqual("exact", renamed.status, renamed.material_residuals)
        paired, = (n for n in renamed.faces[0].nodes if n.event == "creature.becomes_blocked_by")
        self.assertEqual(4, paired.effects[0]["amount"])
        for changed in (
            text.replace("becomes blocked by a creature", "becomes blocked"),
            text.replace("becomes blocked by a creature", "blocks a creature"),
            text.replace("it deals 2", "it deals X"), text.replace("it deals 2", "it deals 0"),
            text.replace("it deals", "that creature deals"), text + " Rewrite history.",
        ):
            self.assertTrue(compile_card(replace(original, oracle_text=changed)).material_residuals, changed)

    def declare_blocks(self, game, assignments):
        for attacker, _ in assignments:
            attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, *(attacker for attacker, _ in assignments))
        self.attack(game, [(attacker, "B") for attacker, _ in assignments])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        command = {"action_id": "block", "blocks": {
            b.ref: attacker.ref for attacker, blockers in assignments for b in blockers
        }}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        scenario.accepted_action(self, game.act, "pilot:B", command)

    def test_ordered_damage_pairs_keep_both_attackers_and_each_blocker_distinct(self):
        game = self.session(50930611)
        first = self.add(game.engine, ACOLYTE)
        second = self.add(game.engine, VIGILANTE)
        blockers = [self.add(game.engine, "Phyrexian Walker", seat="B", ref=f"walker-{i}") for i in range(4)]
        secret = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="private-counter")
        self.declare_blocks(game, [(first, blockers[:2]), (second, blockers[2:])])
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        group, = game.state.pending_trigger_batches[0].groups
        self.assertEqual("A", group.controller)
        refs = [item.ref for item in group.items]
        self.assertEqual(4, len(set(refs)))
        order = {"action_id": "order", "triggers": refs[::-1]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", order)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**order, "triggers": refs[:1] * 4})
        scenario.accepted_action(self, game.act, "pilot:A", order)
        self.assertCountEqual(
            [(attacker.object_id, blocker.ref, blocker.logical_object_id)
             for attacker, group in ((first, blockers[:2]), (second, blockers[2:])) for blocker in group],
            [(item.source_object_id, item.context["block_counterpart_recipient"]["reference"],
              item.context["block_counterpart_recipient"]["logical_object_id"]) for item in game.state.stack],
        )
        game = self.replay(game, load=True)
        marked = {b.ref: 0 for b in blockers}
        while game.state.stack:
            item = game.state.stack[-1]
            self.assertFalse(item.targets)
            self.assertEqual("A", item.controller)
            recipient = item.context["block_counterpart_recipient"]["reference"]
            marked[recipient] = 2 if item.source_object_id == first.object_id else 1
            self.resolve_top(game)
            self.assertEqual(marked, {b.ref: game.state.cards[b.object_id].marked_damage for b in blockers})
        self.assertEqual([2, 2, 1, 1], [marked[b.ref] for b in blockers])
        self.assertFalse(game.state.cards[first.object_id].renowned)
        self.assertEqual(40, game.state.players["B"].life)
        for seat in "ABC":
            self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_acolyte_remains_blocked_after_every_blocker_dies_before_combat_damage(self):
        game = self.session(50930612)
        source = self.add(game.engine, ACOLYTE)
        blockers = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"bear-{i}") for i in range(2)]
        self.declare_blocks(game, [(source, blockers)])
        self.until(game, lambda g: len(g.state.stack) == 2 and not g.state.pending_trigger_batches)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[b.object_id].zone == "graveyard" for b in blockers))
        self.assertEqual([], game.state.combat.blockers[source.object_id])
        game = self.replay(game, load=True)
        self.until(game, lambda g: g.state.phase == "postcombat_main" and g.state.pending_decision.kind == "priority")
        attacker = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", 0, False), (attacker.zone, attacker.marked_damage, attacker.renowned))
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_damage_uses_departed_source_but_skips_a_returned_blocker(self):
        game = self.session(50930613)
        source = self.add(game.engine, ACOLYTE)
        first, other = [self.add(game.engine, "Phyrexian Walker", seat="B", ref=f"guard-{i}") for i in range(2)]
        shifts = {}
        for seat in "AB":
            self.add(game.engine, "Plains", seat=seat, ref=f"plains-{seat}")
            shifts[seat] = self.add(game.engine, "Cloudshift", seat=seat, zone="hand", ref=f"shift-{seat}")
        self.declare_blocks(game, [(source, [first, other])])
        self.until(game, lambda g: len(g.state.stack) == 2 and not g.state.pending_trigger_batches)
        for seat, card in (("B", first), ("A", source)):
            original = game.state.cards[card.object_id].logical_object_id
            self.cast(game, seat, shifts[seat], [card.ref])
            self.resolve_top(game)
            self.assertNotEqual(original, game.state.cards[card.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([0, 2, 0], [game.state.cards[c.object_id].marked_damage for c in (first, other, source)])
        self.replay(game, load=True)

    def test_acolyte_player_damage_grants_renown_only_to_the_original_attacker(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(50930614 + blink)
                source = self.add(game.engine, ACOLYTE)
                self.add(game.engine, "Plains")
                shift = self.add(game.engine, "Cloudshift", zone="hand")
                source.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game, source, shift)
                self.attack(game, [(source, "B")])
                self.until(game, lambda g: self.trigger_count(g, source) == 1 and not g.state.pending_trigger_batches)
                self.assertEqual(37, game.state.players["B"].life)
                self.assertFalse(game.state.cards[source.object_id].renowned)
                game = self.replay(game, load=True)
                if blink:
                    self.cast(game, "A", shift, [source.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[source.object_id]
                self.assertEqual(not blink, current.renowned)
                self.assertEqual(0 if blink else 1, current.counters.get("+1/+1", 0))
                self.replay(game, load=True)
