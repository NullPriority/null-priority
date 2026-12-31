"""CR120/603.7: committed creature damage retains its actual recipient."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import json,tempfile,unittest
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.tap_state import NEXT_UNTAP_PROHIBITION_ANNOTATION
from scripts.build_test_database import build_fixture_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class DealtDamageRecipientNativeTests(InheritedNativeFixture,unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='dealt-damage-recipient.sqlite3',
        sources=('bound-effect-program-cards.json', 'dealt-damage-recipient-cards.json'),
        deck_name='Damaged creatures',
        land='Generic Bound Plains',
        land_count=14,
    )

    def test_actual_combat_retains_damaged_objects_after_source_departure_and_recipient_blink(self):
        s=self.session(120603701)
        viper=self.add(s.engine,'Ohran Viper',ref='actual-combat-only-viper')
        basilisk=self.add(s.engine,'Lowland Basilisk',ref='actual-any-damage-basilisk')
        first=self.add(s.engine,'Wall of Mist',seat='B',ref='actual-original-damaged-wall')
        second=self.add(s.engine,'Wall of Mist',seat='C',ref='actual-returned-damaged-wall')
        spell=self.add(s.engine,'Fall of the Hammer',zone='hand',ref='actual-noncombat-negative')
        source_blink=self.add(s.engine,'Cloudshift',zone='hand',ref='actual-damage-source-blink')
        recipient_blink=self.add(s.engine,'Cloudshift',seat='C',zone='hand',ref='actual-damage-recipient-blink')
        self.add(s.engine,'Plains',ref='source-blink-mana');self.add(s.engine,'Plains',seat='C',ref='recipient-blink-mana')
        self.add(s.engine,'Counterspell',seat='D',zone='hand',ref='dealt-recipient-private-hand')
        for card in (viper,basilisk):card.acquired_control_turn_count=-1
        for card in (viper,basilisk,spell,source_blink):self.assert_closed(s,card)
        self.prepare(s,mana={'C':1,'R':1});self.checkpoint(s)
        self.cast(s,'A',spell,[viper.ref,first.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual(1,s.state.cards[first.object_id].marked_damage)
        self.assertFalse(s.state.delayed_triggers,'Noncombat damage cannot create the combat-only Viper delay')
        self.attack(s,[(viper,'B'),(basilisk,'C')])
        self.until(s,lambda game:game.state.pending_decision is not None and game.state.pending_decision.kind=='combat.blockers')
        command={'action_id':'block','blocks':{first.ref:viper.ref}};before=authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
        result=s.act('pilot:B',command);self.assertTrue(result.ok,result.summary)
        result=s.act('pilot:C',{'action_id':'block','blocks':{second.ref:basilisk.ref}});self.assertTrue(result.ok,result.summary)
        self.until(s,lambda game:len(game.state.delayed_triggers)==2 and not game.state.stack and game.state.pending_decision.kind=='priority')
        self.assertEqual((2,1),(s.state.cards[first.object_id].marked_damage,s.state.cards[second.object_id].marked_damage))
        original_source=s.state.cards[viper.object_id].logical_object_id
        original_recipient=s.state.cards[second.object_id].logical_object_id
        self.cast(s,'A',source_blink,[viper.ref]);self.assertIsNone(self.resolve(s))
        self.cast(s,'C',recipient_blink,[second.ref]);self.assertIsNone(self.resolve(s))
        self.assertNotEqual(original_source,s.state.cards[viper.object_id].logical_object_id)
        self.assertNotEqual(original_recipient,s.state.cards[second.object_id].logical_object_id)
        self.until(s,lambda game:game.state.phase=='combat' and game.state.step=='end_combat'
            and bool(game.state.stack) and not game.state.pending_trigger_batches)
        self.assertEqual(2,len(s.state.stack));self.assertEqual((40,40),(s.state.players['B'].life,s.state.players['C'].life))
        self.assertEqual('battlefield',s.state.cards[first.object_id].zone)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard',s.state.cards[first.object_id].zone)
        self.assertIn(first.object_id,s.state.players['B'].zones['graveyard'])
        for card in (viper,basilisk,second):self.assertEqual('battlefield',s.state.cards[card.object_id].zone)
        self.assertFalse(any(trigger.active for trigger in s.state.delayed_triggers))
        for seat in 'ABC':self.assertNotIn('dealt-recipient-private-hand',json.dumps(s.packet('pilot:'+seat,full=True)))
        self.replay(s,load=True)

    def test_combat_next_untap_uses_the_original_damaged_creature_after_responses(self):
        session = self.session(120603702)
        warrior = self.add(session.engine, 'Kashi-Tribe Warriors', ref='untap-damage-warrior')
        wall = self.add(session.engine, 'Wall of Mist', seat='B', ref='untap-damage-wall')
        noncombat = self.add(session.engine, 'Fall of the Hammer', zone='hand', ref='untap-damage-noncombat')
        source_blink = self.add(session.engine, 'Cloudshift', zone='hand', ref='untap-damage-source-blink')
        recipient_blink = self.add(session.engine, 'Cloudshift', seat='B', zone='hand', ref='untap-damage-recipient-blink')
        self.add(session.engine, 'Plains', ref='untap-damage-source-mana')
        self.add(session.engine, 'Plains', seat='B', ref='untap-damage-recipient-mana')
        warrior.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, session, warrior, mana={'C': 1, 'R': 1})

        self.cast(session, 'A', noncombat, [warrior.ref, wall.ref])
        self.resolve_top(session)
        self.assertGreater(session.state.cards[wall.object_id].marked_damage, 0)
        self.assertFalse(session.state.stack)
        self.assertNotIn(NEXT_UNTAP_PROHIBITION_ANNOTATION, session.state.cards[wall.object_id].annotations)

        self.attack(session, [(warrior, 'B')])
        self.until(session, lambda game: game.state.pending_decision.kind == 'combat.blockers')
        result = session.act('pilot:B', {'action_id': 'block', 'blocks': {wall.ref: warrior.ref}})
        self.assertTrue(result.ok, result.summary)
        self.until(session, lambda game: bool(game.state.stack) and game.state.pending_decision.kind == 'priority')
        item, = session.state.stack
        original_wall = session.state.cards[wall.object_id].logical_object_id
        original_warrior = session.state.cards[warrior.object_id].logical_object_id
        self.assertFalse(item.targets)
        self.assertEqual({'reference': wall.ref, 'logical_object_id': original_wall},
                         item.context['damage_permanent_recipient'])

        returned = self.replay(session, load=True)
        self.cast(session, 'A', source_blink, [warrior.ref])
        self.resolve_top(session)
        self.resolve_top(session)
        self.assertNotEqual(original_warrior, session.state.cards[warrior.object_id].logical_object_id)
        self.assertTrue(session.state.cards[wall.object_id].tapped)
        self.assertIs(session.state.cards[wall.object_id].annotations[NEXT_UNTAP_PROHIBITION_ANNOTATION], True)
        self.assertNotIn(NEXT_UNTAP_PROHIBITION_ANNOTATION, session.state.cards[warrior.object_id].annotations)
        self.until(session, lambda game: game.state.active_player == 'B' and game.state.step == 'upkeep')
        self.assertTrue(session.state.cards[wall.object_id].tapped)
        self.assertNotIn(NEXT_UNTAP_PROHIBITION_ANNOTATION, session.state.cards[wall.object_id].annotations)
        self.replay(session, load=True)

        self.cast(returned, 'B', recipient_blink, [wall.ref])
        self.resolve_top(returned)
        self.resolve_top(returned)
        new_wall = returned.state.cards[wall.object_id]
        self.assertNotEqual(original_wall, new_wall.logical_object_id)
        self.assertFalse(new_wall.tapped)
        self.assertNotIn(NEXT_UNTAP_PROHIBITION_ANNOTATION, new_wall.annotations)
        self.replay(returned, load=True)

    def test_noncombat_next_untap_marks_an_already_tapped_survivor_and_skips_lethal_damage(self):
        for index, (name, survives) in enumerate((('Wind Drake', True), ('Suntail Hawk', False))):
            with self.subTest(recipient=name):
                session = self.session(120603703 + index)
                sniper = self.add(session.engine, 'Matsu-Tribe Sniper', ref='untap-damage-sniper')
                flyer = self.add(session.engine, name, seat='B', ref='untap-damage-flyer')
                sniper.acquired_control_turn_count = -1
                flyer.tapped = True
                original_flyer = flyer.logical_object_id
                scenario.prepare_checkpoint(self, session, sniper)
                offered = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                               if row['id'].startswith('activate:' + sniper.ref + ':'))
                result = session.act('pilot:A', {'action_id': offered['id'], 'targets': [flyer.ref], 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(session)
                item, = session.state.stack
                self.assertFalse(item.targets)
                self.assertEqual({'reference': flyer.ref, 'logical_object_id': original_flyer},
                                 item.context['damage_permanent_recipient'])
                session = self.replay(session, load=True)
                self.resolve_top(session)
                recipient = session.state.cards[flyer.object_id]
                self.assertEqual('battlefield' if survives else 'graveyard', recipient.zone)
                if survives:
                    self.assertTrue(recipient.tapped)
                    self.assertIs(recipient.annotations[NEXT_UNTAP_PROHIBITION_ANNOTATION], True)
                else:
                    self.assertNotIn(NEXT_UNTAP_PROHIBITION_ANNOTATION, recipient.annotations)
                self.replay(session, load=True)

    def test_hunters_insight_draws_actual_player_or_planeswalker_combat_damage(self):
        from quorune.rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD

        for planeswalker in (False, True):
            with self.subTest(planeswalker=planeswalker):
                game = self.session(603070120 + int(planeswalker))
                source = self.add(game.engine, "Hunter's Insight", zone="hand")
                watched = self.add(game.engine, "Boros Swiftblade")
                unrelated = self.add(game.engine, "Grizzly Bears")
                self.assert_closed(game, self.add(game.engine, "Furnace of Rath"))
                walker = self.add(game.engine, "Jace Beleren", seat="B") if planeswalker else None
                if walker is not None:
                    walker.counters["loyalty"] = 5
                    walker.annotations["loyalty_initialized"] = True
                for attacker in (watched, unrelated):
                    attacker.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                for object_id in tuple(game.state.players["A"].zones["hand"]):
                    if object_id != source.object_id:
                        game.engine.move_card(object_id, "library", position="bottom", log=False)
                scenario.prepare_checkpoint(self, game, mana={"C": 2, "G": 1})
                self.cast(game, "A", source, [watched.ref])
                self.assertIsNone(self.resolve(game))
                delayed, = game.state.delayed_triggers
                self.assertEqual(source.object_id, delayed.source_object_id)
                self.assertEqual(watched.logical_object_id, delayed.condition["source_logical_object_id"])
                self.assertEqual((False, game.state.turn_sequence), (delayed.once, delayed.expires_turn_sequence))
                self.assertTrue(delayed.condition[WATCHED_COMBAT_DRAW_FIELD])
                game = self.replay(game, load=True)
                before = set(game.state.players["A"].zones["hand"])
                self.attack(game, [(watched, walker.ref if walker is not None else "B"), (unrelated, "D")])
                self.until(game, lambda value: bool(value.state.stack)
                           and value.state.pending_decision.kind == "priority")
                draw, = game.state.stack
                self.assertEqual(("A", source.object_id), (draw.controller, draw.source_object_id))
                self.assertEqual(2, draw.context["dynamic_effects"][0]["count"])
                game = self.replay(game, load=True)
                self.until(game, lambda value: value.state.step == "end_combat" and not value.state.stack
                           and value.state.pending_decision.kind == "priority")
                drawn = set(game.state.players["A"].zones["hand"]) - before
                self.assertEqual(4, len(drawn))
                self.assertEqual(36, game.state.players["D"].life)
                if walker is not None:
                    self.assertEqual(1, game.state.cards[walker.object_id].counters["loyalty"])
                    self.assertEqual(40, game.state.players["B"].life)
                else:
                    self.assertEqual(36, game.state.players["B"].life)
                for principal in "BCD":
                    packet = json.dumps(game.packet("pilot:" + principal, full=True))
                    for object_id in drawn:
                        self.assertNotIn(game.state.cards[object_id].ref, packet)
                self.until(game, lambda value: value.state.active_player == "B" and value.state.step == "upkeep")
                self.assertFalse(game.state.delayed_triggers[0].active)
                self.replay(game, load=True)

    def test_hunters_insight_skips_damage_to_creatures_and_a_returned_incarnation(self):
        for blinked in (False, True):
            with self.subTest(blinked=blinked):
                game = self.session(603070130 + int(blinked))
                source = self.add(game.engine, "Hunter's Insight", zone="hand")
                watched = self.add(game.engine, "Rakdos Shred-Freak")
                blocker = None if blinked else self.add(game.engine, "Wall of Mist", seat="B")
                blink = self.add(game.engine, "Cloudshift", zone="hand") if blinked else None
                scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "G": 1, "W": 1})
                self.cast_for(game, "A", source, [watched.ref], reserve={"W": 1})
                self.assertIsNone(self.resolve(game))
                if blink is not None:
                    before = watched.logical_object_id
                    self.cast(game, "A", blink, [watched.ref])
                    self.assertIsNone(self.resolve(game))
                    watched = game.state.cards[watched.object_id]
                    self.assertNotEqual(before, watched.logical_object_id)
                hand = list(game.state.players["A"].zones["hand"])
                self.attack(game, [(watched, "B")])
                if blocker is not None:
                    self.until(game, lambda value: value.state.pending_decision.kind == "combat.blockers")
                    accepted = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: watched.ref}})
                    self.assertTrue(accepted.ok, accepted.summary)
                self.until(game, lambda value: value.state.step == "end_combat" and not value.state.stack
                           and value.state.pending_decision.kind == "priority")
                self.assertEqual(hand, game.state.players["A"].zones["hand"])
                if blocker is not None:
                    self.assertEqual(2, game.state.cards[blocker.object_id].marked_damage)
                else:
                    self.assertEqual(38, game.state.players["B"].life)
                self.replay(game, load=True)


class FilteredDamageRecipientTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Damage recipients", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _hammer(self, game, source, recipient, *, ref="hammer"):
        spell = game.state.cards["fixture:" + ref]
        self.cast(game, "A", spell, [source.ref, recipient.ref])
        self.resolve_top(game)

    def _trigger(self, game, source, recipient):
        item, = (row for row in game.state.stack if row.source_object_id == source.object_id)
        self.assertEqual(("triggered_ability", "damage.dealt", []),
                         (item.kind, item.context["event"], item.targets))
        self.assertEqual({"reference": recipient.ref, "logical_object_id": recipient.logical_object_id},
                         item.context["damage_permanent_recipient"])
        return item

    def _arrange(self, name, recipient, *, active="A", answer=None):
        game = self.session(12070400)
        source = self.add(game.engine, name)
        target = self.add(game.engine, recipient, seat="B", ref="damaged")
        spell = self.add(game.engine, "Fall of the Hammer", zone="hand", ref="hammer")
        if answer:
            self.add(game.engine, answer, seat="B", zone="hand", ref="answer")
            self.add(game.engine, "Plains" if answer == "Cloudshift" else "Island", seat="B")
        scenario.prepare_checkpoint(self, game, source, spell, active=active, mana={"C": 1, "R": 1})
        return game, source, target

    def test_filtered_damage_noncombat_subtypes_union_and_wrong_recipient(self):
        for name, recipient, matches in (
            ("Dinosaur Hunter", "Alpha Tyrranax", True),
            ("Vampire Slayer", "Bloodsworn Steward", True),
            ("East-Mark Cavalier", "Goblin Dynamo", True),
            ("East-Mark Cavalier", "Mardu Outrider", True),
            ("Spider-Slayer, Hatred Honed", "Giant Spider", True),
            ("Dinosaur Hunter", "Giant Spider", False),
            ("Vampire Slayer", "Alpha Tyrranax", False),
            ("East-Mark Cavalier", "Wall of Mist", False),
            ("Spider-Slayer, Hatred Honed", "Mardu Outrider", False),
        ):
            with self.subTest(source=name, recipient=recipient):
                game, source, target = self._arrange(name, recipient)
                self._hammer(game, source, target)
                self.assertEqual(2, game.state.cards[target.object_id].marked_damage)
                self.assertEqual(int(matches), self.trigger_count(game, source))
                if matches:
                    self._trigger(game, source, target)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if matches else "battlefield", game.state.cards[target.object_id].zone)
                self.replay(game, load=True)

    def test_filtered_damage_subtype_captured_at_damage_and_identity_checked_at_resolution(self):
        for answer, before, destroyed in (("Gift of Tusks", True, False),
                                          ("Gift of Tusks", False, True), ("Cloudshift", False, False)):
            with self.subTest(answer=answer, before=before):
                game, source, target = self._arrange("Dinosaur Hunter", "Alpha Tyrranax", answer=answer)
                original = target.logical_object_id
                spell = game.state.cards["fixture:answer"]
                if before:
                    self.cast(game, "B", spell, [target.ref])
                    self.resolve_top(game)
                self._hammer(game, source, target)
                self.assertEqual(int(not before), self.trigger_count(game, source))
                if not before:
                    self._trigger(game, source, target)
                    self.cast(game, "B", spell, [target.ref])
                    self.resolve_top(game)
                current = game.state.cards[target.object_id]
                self.assertEqual(answer == "Cloudshift", original != current.logical_object_id)
                if answer == "Gift of Tusks":
                    self.assertIn("Elephant", game.engine._effective_card_data(current)["type_line"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if destroyed else "battlefield", game.state.cards[target.object_id].zone)
                self.replay(game, load=True)

    def test_dinosaur_hunter_enrage_apnap_survives_the_recipient(self):
        for active in ("A", "B"):
            with self.subTest(active=active):
                game, hunter, raptor = self._arrange("Dinosaur Hunter", "Ripjaw Raptor", active=active)
                self.assert_closed(game, raptor)
                self._hammer(game, hunter, raptor)
                self._trigger(game, hunter, raptor)
                expected = [hunter, raptor] if active == "A" else [raptor, hunter]
                self.assertEqual([card.object_id for card in expected],
                                 [row.source_object_id for row in game.state.stack])
                hand = game.state.players["B"].zones["hand"]
                count = len(hand)
                self.resolve_top(game)
                self.assertEqual(count + int(active == "A"), len(game.state.players["B"].zones["hand"]))
                self.assertEqual("battlefield" if active == "A" else "graveyard",
                                 game.state.cards[raptor.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                hand = game.state.players["B"].zones["hand"]
                self.assertEqual(count + 1, len(hand))
                self.assertEqual("graveyard", game.state.cards[raptor.object_id].zone)
                for seat in "ACD":
                    self.assertNotIn(game.state.cards[hand[-1]].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game, load=True)

    def test_cavalier_splits_combat_damage_and_orders_two_destroy_triggers(self):
        game = self.session(12070403)
        source = self.add(game.engine, "East-Mark Cavalier")
        source.acquired_control_turn_count = -1
        blockers = [self.add(game.engine, name, seat="B") for name in ("Goblin Dynamo", "Mardu Outrider")]
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        self.assertFalse(game.state.cards[source.object_id].tapped)
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {card.ref: source.ref for card in blockers},
        })
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.damage")
        command = {"a": "dmg", "assignments": [
            {"source": source.ref, "target": card.ref, "amount": 1} for card in blockers
        ]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.until(game, lambda g: g.state.pending_decision.kind == "trigger.order")
        refs = [row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]]
        self.assertEqual(2, len(set(refs)))
        order = {"action_id": "order", "triggers": refs[::-1]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", order)
        scenario.accepted_action(self, game.act, "pilot:A", order)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(2, self.trigger_count(game, source))
        sealed = [row.context["damage_permanent_recipient"]["reference"] for row in game.state.stack]
        self.assertCountEqual([card.ref for card in blockers], sealed)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        for card in blockers:
            self.assertEqual("graveyard" if card.ref == sealed[-1] else "battlefield",
                             game.state.cards[card.object_id].zone)
        self.resolve_top(game)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in blockers))
        self.replay(game, load=True)

    def test_filtered_damage_fully_prevented_never_creates_a_recipient(self):
        game = self.session(12070404)
        source = self.add(game.engine, "Dinosaur Hunter")
        target = self.add(game.engine, "Alpha Tyrranax", seat="B")
        salve = self.add(game.engine, "Healing Salve", zone="hand")
        self.add(game.engine, "Fall of the Hammer", zone="hand", ref="hammer")
        scenario.prepare_checkpoint(self, game, source, salve, mana={"C": 1, "R": 1, "W": 1})
        offered = self.action(game, "A", salve)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offered["id"], "modes": ["mode_2"], "targets": [target.ref], "pay": "auto",
        })
        self.resolve_top(game)
        self._hammer(game, source, target)
        self.assertFalse(game.state.stack)
        self.assertEqual(0, game.state.cards[target.object_id].marked_damage)
        self.replay(game, load=True)

    def _fangs(self, *, recipient="Wall of Mist", wards=0, other=False):
        game = self.session(12070405)
        bearer = self.add(game.engine, "Grizzly Bears", ref="bearer")
        dealer = self.add(game.engine, "Grizzly Bears", ref="other-dealer") if other else bearer
        target = self.add(game.engine, recipient, seat="B", ref="fangs-target")
        aura = self.add(game.engine, "Venomous Fangs", zone="hand", seat="C")
        for index in range(wards):
            self.add(game.engine, "Death Ward", zone="hand", ref="ward-" + str(index))
        self.add(game.engine, "Fall of the Hammer", zone="hand", ref="hammer")
        self.add(game.engine, "Disenchant", zone="hand", ref="remove-aura")
        self.assert_closed(game, aura)
        self.prepare(game, active="C", actor="C", mana={"C": 2, "G": 1})
        game.state.players["A"].mana_pool.update({"C": 2, "R": 1, "W": 1 + wards})
        self.checkpoint(game)
        self.cast(game, "C", aura, [bearer.ref])
        self.resolve_top(game)
        self.assertEqual(bearer.object_id, game.state.cards[aura.object_id].attached_to)
        return game, aura, dealer, target

    def test_venomous_fangs_uses_enchanted_dealer_and_keeps_aura_controller(self):
        for other in (False, True):
            with self.subTest(other=other):
                game, aura, dealer, target = self._fangs(other=other)
                self._hammer(game, dealer, target)
                self.assertEqual(2, game.state.cards[target.object_id].marked_damage)
                self.assertEqual(int(not other), self.trigger_count(game, aura))
                if not other:
                    item = self._trigger(game, aura, target)
                    self.assertEqual("C", item.controller)
                    self.cast(game, "A", game.state.cards["fixture:remove-aura"], [aura.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if other else "graveyard", game.state.cards[target.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[dealer.object_id].zone)
                self.replay(game, load=True)

    def test_venomous_fangs_separates_lethal_damage_and_effect_destruction(self):
        for shields in (1, 2):
            with self.subTest(shields=shields):
                game, aura, dealer, target = self._fangs(recipient="Grizzly Bears", wards=shields)
                self.cast(game, "A", game.state.cards["fixture:ward-0"], [target.ref])
                self.resolve_top(game)
                self.assertEqual(1, game.state.cards[target.object_id].regeneration_shields)
                self._hammer(game, dealer, target)
                self._trigger(game, aura, target)
                survivor = game.state.cards[target.object_id]
                self.assertEqual(("battlefield", 0, True, 0), (
                    survivor.zone, survivor.marked_damage, survivor.tapped, survivor.regeneration_shields,
                ))
                if shields == 2:
                    self.cast(game, "A", game.state.cards["fixture:ward-1"], [target.ref])
                    self.resolve_top(game)
                    self.assertEqual(1, game.state.cards[target.object_id].regeneration_shields)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                current = game.state.cards[target.object_id]
                self.assertEqual("graveyard" if shields == 1 else "battlefield", current.zone)
                self.assertEqual(0, current.regeneration_shields)
                self.replay(game, load=True)

    def test_venomous_fangs_indestructible_recipient_retains_damage(self):
        game, aura, dealer, target = self._fangs(recipient="Darksteel Myr")
        self._hammer(game, dealer, target)
        self._trigger(game, aura, target)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertEqual(2, game.state.cards[target.object_id].marked_damage)
        self.replay(game, load=True)

    def test_venomous_fangs_requires_another_creature_and_the_current_attachment(self):
        from quorune.trigger_discovery import semantic_event_condition_matches

        game, aura, dealer, target = self._fangs()
        aura = game.state.cards[aura.object_id]
        program, = (p for p in game.engine.semantics.programs_for_oracle(aura.oracle_id)
                    if p.event == "damage.dealt")
        event = {"source": dealer.ref, "source_logical_object_id": dealer.logical_object_id,
                 "source_types": ["creature"], "target": target.ref, "amount": 1,
                 "target_kind": "permanent", "target_types": ["creature"]}

        def matches(**change):
            return semantic_event_condition_matches(game.engine, program.event_condition,
                                                   source=aura, context={**event, **change})

        self.assertTrue(matches())
        self.assertFalse(matches(target=dealer.ref))
        self.assertFalse(matches(source_logical_object_id="old-incarnation"))
        self.assertFalse(matches(source_types=["artifact"]))
        self.assertFalse(matches(target_types=["planeswalker"]))
        self.assertFalse(matches(amount=0))

    def test_spider_slayer_preserves_separate_graveyard_activation(self):
        game = self.session(12070406)
        source = self.add(game.engine, "Spider-Slayer, Hatred Honed", zone="graveyard")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 6})
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = (row for row in rows if row["id"].startswith("activate:" + source.ref + ":"))
        command = {"action_id": ability["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(2, len(tokens))
        for token in tokens:
            self.assertTrue(token.tapped)
            data = game.engine._effective_card_data(token)
            types, subtypes = game.engine._type_parts(data["type_line"])[:2]
            self.assertTrue({"artifact", "creature"} <= set(types))
            self.assertIn("robot", subtypes)
            self.assertFalse(data.get("colors"))
            self.assertIn("flying", game.engine._combat_keywords(token))
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, field)
                                           for field in ("power", "toughness")))
        self.replay(game, load=True)

    def test_filtered_damage_committed_destruction_fault_and_wrong_victim(self):
        from record_event_assertions import assert_standard_event_pages
        from unittest.mock import patch
        from quorune import destruction, event_counter_reference as references
        from quorune.errors import GameRuleError
        from quorune.projection import StateProjector
        from quorune.rules import damage_permanent_recipients as damage

        game, source, target = self._arrange("Dinosaur Hunter", "Alpha Tyrranax", answer="Cloudshift")
        self._hammer(game, source, target)
        item = self._trigger(game, source, target)
        target_id = target.object_id
        original = (target.ref, target.logical_object_id)
        trigger_ref = item.ref
        program = game.engine.semantics.get(item.semantic_key)
        owner = "trigger.placement.apnap"
        required = damage.damage_permanent_runtime_dependencies(program)

        def check_minimum():
            self.assertCountEqual(program.capability_dependencies, damage.damage_permanent_runtime_dependencies(program),
                                  "placement supplier missing")

        check_minimum()
        self.assertIn(owner, required)
        reduced = tuple(key for key in required if key != owner)
        with patch.object(damage, "FILTERED_DAMAGE_TRIGGER_DEPENDENCIES", reduced):
            self.assertEqual(reduced, damage.damage_permanent_runtime_dependencies(program))
            with self.assertRaisesRegex(AssertionError, "placement supplier missing"):
                check_minimum()
        self.assertEqual(required, damage.damage_permanent_runtime_dependencies(program))

        def views(current):
            hidden = current.state.cards["fixture:answer"]
            self.assertEqual("hand", hidden.zone)
            projector = StateProjector(current.engine.card_db, current.state)
            pages = {}
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                packet = json.dumps(current.packet(viewer, full=True))
                self.assertEqual(viewer == "pilot:B", json.dumps(hidden.ref) in packet)
                page = projector.event_page(viewer, newest=True)
                self.assertNotIn(json.dumps(hidden.ref), json.dumps(page))
                pages[viewer] = page
            return pages

        def zones(current):
            return tuple(current.state.cards[c.object_id].zone for c in (source, target))

        destroy = destruction.destroy_permanent_refs
        partial = []

        def interrupt(host, refs, **kwargs):
            destroy(host, refs, **kwargs)
            partial.append((tuple(refs), zones(game), host.state.cards[target_id].logical_object_id))
            raise GameRuleError("Fault after filtered destruction")

        command = {"action_id": "pass"}
        with patch.object(destruction, "destroy_permanent_refs", side_effect=interrupt):
            for _ in range(8):
                self.assertEqual("priority", game.state.pending_decision.kind)
                actor, = game.pending_principals()
                before = authoritative_state_hash(game.state)
                pages = views(game)
                response = game.act(actor, command)
                if not response.ok:
                    break
            else:
                self.fail("Expected a rejected post-destruction pass")
        (refs, transient, departed), = partial
        self.assertEqual(((original[0],), ("battlefield", "graveyard")), (refs, transient))
        self.assertNotEqual(original[1], departed)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(pages, views(game))
        self.assertEqual(("battlefield", "battlefield"), zones(game))
        # A rollback installs a snapshot. The fixture object can still describe the graveyard.
        def check_restored(current):
            live = current.state.cards[target_id]
            self.assertEqual(original, (live.ref, live.logical_object_id))
            self.assertEqual(2, live.marked_damage)
            self.assertEqual(trigger_ref, self._trigger(current, source, live).ref)

        check_restored(game)
        mutant = self.replay(game, load=True)
        check_restored(mutant)
        assert_standard_event_pages(self, game, mutant, views(mutant))

        def check(current):
            self.assertFalse(current.state.stack)
            self.assertEqual(("battlefield", "graveyard"), zones(current), "wrong damaged victim")

        scenario.accepted_action(self, game.act, actor, command)
        check(game)
        restored = self.replay(game, load=True)
        check(restored)
        views(game)
        assert_standard_event_pages(self, game, restored, views(restored))

        resolve = references.resolve_sealed_event_object_value
        diverted = []

        def redirect(host, trigger, value):
            result = resolve(host, trigger, value)
            if value != references.DAMAGE_PERMANENT_OBJECT:
                return result
            self.assertEqual((True, original[0]), result)
            diverted.append(trigger.ref)
            return True, source.ref

        with patch.object(references, "resolve_sealed_event_object_value", redirect):
            scenario.accepted_action(self, mutant.act, actor, command)
        self.assertEqual({trigger_ref}, set(diverted))
        self.assertEqual(("graveyard", "battlefield"), zones(mutant))
        with self.assertRaisesRegex(AssertionError, "wrong damaged victim"):
            check(mutant)

    def test_filtered_damage_closed_supplier_withdrawal(self):
        from dataclasses import replace
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        names = ("Dinosaur Hunter", "Vampire Slayer", "East-Mark Cavalier",
                 "Spider-Slayer, Hatred Honed", "Venomous Fangs")
        suppliers = {
            "trigger.effect.destroy_filtered_damage_recipient": names,
            "trigger.event.damage_permanent_recipient": names,
            "trigger.event.normalized_damage": names,
            "permanent.destroy.effect": names,
            "trigger.effect.fixed_event": names,
            "trigger.placement.apnap": names,
            "attachment.reference.current_or_lki": ("Venomous Fangs",),
        }
        live = {}
        for name in names:
            card = self.db.lookup(name, fuzzy=False)
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = (row for row in ir.faces[0].nodes if row.event == "damage.dealt")
            expected = {owner for owner, users in suppliers.items() if name in users}
            self.assertCountEqual(expected, node.capability_dependencies)
            self.assertIsNone(node.target_schema)
            admission, semantics = register_card(self.db, self.registry, name)
            self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
            program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == node.event)
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
            self.assertTrue(bound["strict"], bound["blockers"])
            self.assertCountEqual(expected, bound["declared_capabilities"])
            self.assertCountEqual(expected, bound["required_registered_capabilities"])
            self.assertFalse(bound["unregistered_legacy_operations"])
            live[name] = card, ir, node, program

        document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for owner, users in suppliers.items():
            rows = [{**row, "status": "blocked", "blockers": ["Withdraw one damage trigger supplier"]}
                    if row["id"] == owner else row for row in document["capabilities"]]
            withdrawn = build_verified_capability_registry(
                {**document, "capabilities": rows}, declaration_source=declarations, discovered_test_ids=known,
            )
            self.assertTrue(withdrawn.evidence_fingerprint)
            self.assertNotEqual(withdrawn.evidence_fingerprint, self.registry.evidence_fingerprint)
            for name in users:
                with self.subTest(name=name, authority=owner):
                    card, ir, original, program = live[name]
                    denied = compile_oracle_card(card, capability_registry=withdrawn, capability_profile=profile)
                    self.assertEqual([(n.node_id, n.text, n.span, n.template_id) for n in ir.faces[0].nodes],
                                     [(n.node_id, n.text, n.span, n.template_id) for n in denied.faces[0].nodes])
                    changed, = (n for n in denied.faces[0].nodes if n.node_id == original.node_id)
                    self.assertFalse(changed.exact)
                    self.assertTrue(all(n.exact for n in denied.faces[0].nodes if n is not changed))
                    self.assertCountEqual(original.capability_dependencies, changed.capability_dependencies)
                    self.assertEqual(original.event_condition, changed.event_condition)
                    self.assertEqual(original.effects, changed.effects)
                    self.assertIsNone(changed.target_schema)
                    issue, = denied.material_residuals
                    self.assertIn(issue.residual_id, changed.residual_ids)
                    self.assertEqual(original.span, issue.span)
                    self.assertCountEqual((f"capability:status:{owner}:blocked",
                                           f"capability:blocker:{owner}:Withdraw one damage trigger supplier"),
                                          issue.blockers)

                    # Reachability through another owner never replaces a direct declaration.
                    kept = [key for key in program.capability_dependencies if key != owner]
                    closure = self.registry.closure(kept, profile=profile).to_dict()
                    self.assertTrue(closure["trusted"], closure)
                    partial = replace(program, capability_dependencies=kept, capability_closure=closure)
                    binding = bind_semantic_program_runtime(partial, capability_registry=self.registry, profile=profile)
                    self.assertFalse(binding["strict"])
                    self.assertEqual(closure, binding["capability_closure"])
                    self.assertEqual(["capability:undeclared_runtime_dependency:" + owner], binding["blockers"])

    def test_filtered_damage_closed_authority_and_runtime_mutations(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.damage_permanent_recipients import (
            FILTERED_DAMAGE_TRIGGER_DEPENDENCIES, damage_permanent_runtime_dependencies,
        )

        game, source, target = self._arrange("Dinosaur Hunter", "Alpha Tyrranax")
        self._hammer(game, source, target)
        item = self._trigger(game, source, target)
        program = game.engine.semantics.get(item.semantic_key)
        self.assertEqual(FILTERED_DAMAGE_TRIGGER_DEPENDENCIES, damage_permanent_runtime_dependencies(program))
        aura_game, aura, _, _ = self._fangs()
        enchanted, = (p for p in aura_game.engine.semantics.programs_for_oracle(aura.oracle_id)
                      if p.event == "damage.dealt")
        for original, owners in ((program, FILTERED_DAMAGE_TRIGGER_DEPENDENCIES),
                                 (enchanted, (*FILTERED_DAMAGE_TRIGGER_DEPENDENCIES, "attachment.reference.current_or_lki"))):
            for owner in owners:
                remaining = tuple(dep for dep in original.capability_dependencies if dep != owner)
                self.assertNotIn(owner, remaining)
                changed = replace(original, capability_dependencies=remaining,
                                  capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
                binding = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                        profile="commander_review")
                self.assertFalse(binding["strict"], owner)
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, binding["blockers"])
            terms = original.event_condition["all"]
            for index in range(len(terms)):
                condition = {"all": [term for j, term in enumerate(terms) if j != index]}
                with self.assertRaises(ValueError):
                    damage_permanent_runtime_dependencies(replace(original, event_condition=condition))
            for mutation in ({"target_schema": {"count": 1}}, {"event": "damage.received"},
                             {"destination": "graveyard"}, {"requires_arbiter": True},
                             {"coverage": tuple(tag for tag in original.coverage
                                                if tag != "fixed-typed-event-effect-trigger")},
                             {"coverage": (*original.coverage, "intervening_condition")},
                             {"coverage": (*original.coverage, "one_or_more_event_batch")},
                             {"effects": ({"op": "destroy", "card": "$source"},)},
                             {"effects": ({**original.effects[0], "regeneration_prohibited": True},)}):
                with self.assertRaises(ValueError):
                    damage_permanent_runtime_dependencies(replace(original, **mutation))


class WatchedCombatDrawCompilerTests(unittest.TestCase):
    def test_watched_combat_draw_requires_the_original_end_of_turn_source_and_recipient(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.watched_combat_draw import watched_combat_draw_amount, watched_combat_draw_effect
        from test_qualified_zone_event_queries import query_record

        text = ("Choose target creature you control. Whenever that creature deals combat damage "
                "to a player or planeswalker this turn, draw that many cards.")

        def compile_text(text):
            return compile_oracle_card(replace(query_record(text), type_line="Instant"),
                                       capability_registry=load_default_capability_registry())

        def witness():
            ir = compile_text(text)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(watched_combat_draw_effect(), node.effects[0])
            self.assertEqual("you", node.target_schema["controller_relation"])

        witness()
        with patch("quorune.compiler.delayed_draw_templates.watched_combat_damage_draw_template", return_value=None):
            with self.assertRaises(AssertionError):
                witness()
        for altered in (
            text.replace("you control", "an opponent controls"),
            text.replace("combat damage", "damage"),
            text.replace("planeswalker", "battle"),
            text.replace("this turn", "next turn"),
        ):
            self.assertNotEqual("exact", compile_text(altered).status)
        base = {"combat": True, "target_kind": "player", "player": "A", "target": "A", "amount": 2}
        self.assertEqual(2, watched_combat_draw_amount(base))
        for altered in ({"player": "B"}, {"combat": False}, {"amount": 0},
                        {"target_kind": "permanent", "target_types": ["creature"]},
                        {"target_kind": "permanent", "target_types": ["battle"]}):
            self.assertIsNone(watched_combat_draw_amount({**base, **altered}))


class KaldraCompleatNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from os import environ

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'kaldra-compleat.sqlite3'
        fixture = Path(environ.get('QUORUNE_KALDRA_TEST_FIXTURE', ROOT / 'tests/fixtures/kaldra-compleat-cards.json'))
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/dealt-damage-recipient-cards.json',
            fixture,
        ], path)
        native_fixture.finish_native_database(cls, path, deck_name='Living weapon', land='Generic Bound Plains')

    def session(self, seed):
        game = super().session(seed)
        game.state.config.semantic_policy = 'trusted_only'
        return game

    def germs(self, game):
        return [card for card in game.state.cards.values()
                if card.is_token and card.zone == 'battlefield' and card.printed_name == 'Phyrexian Germ Token']

    def open_living_weapon(self, game, equipment):
        self.cast(game, 'A', equipment)
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertEqual((equipment.object_id, 'A', 'triggered_ability'),
                         (trigger.source_object_id, trigger.controller, trigger.kind))
        self.assertIsNone(game.state.cards[equipment.object_id].attached_to)
        self.assertFalse(self.germs(game))

    def equip_actions(self, game, equipment, seat):
        decision = game.packet('pilot:' + seat, full=True)['decision']
        prefix = 'activate:' + equipment.ref + ':'
        return [row for row in decision['ctx']['legal']['actions'] if row['id'].startswith(prefix)]

    def block_and_assign(self, game, attacker, blocker, amount, *, defending='B', power=5):
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.blockers')
        command = {'action_id': 'block', 'blocks': {blocker.ref: attacker.ref}}
        assert_rejected_action_preserves_state_hash(self, game, 'pilot:D', command)
        self.assertTrue(game.act('pilot:' + defending, command).ok)
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.damage')
        assignments = [{'source': attacker.ref, 'target': blocker.ref, 'amount': amount},
                       {'source': attacker.ref, 'target': defending, 'amount': power - amount}]
        result = scenario.accepted_action(self, game.act, 'pilot:A', {'a': 'dmg', 'assignments': assignments})

    def test_actual_kaldra_living_weapon_doubles_and_equip_moves_its_grants(self):
        from quorune.ability_fragments import GrantedTriggeredAbilitySpec

        game = self.session(70292010)
        equipment = self.add(game.engine, 'Kaldra Compleat', zone='hand')
        self.add(game.engine, 'Parallel Lives')
        alternate = self.add(game.engine, 'Generic Bound Body')
        opponent = self.add(game.engine, 'Darksteel Sentinel', seat='B')
        scenario.prepare_checkpoint(self, game, equipment, mana={'C': 14})

        self.open_living_weapon(game, equipment)
        self.assertEqual(7, game.state.players['A'].mana_pool['C'])
        decision = self.resolve(game)
        self.assertEqual('semantic.choice', decision.kind)
        first, second = self.germs(game)
        self.assertEqual([0, 0], [game.engine._numeric_stat(card.object_id, 'toughness') for card in (first, second)])
        assert_rejected_action_preserves_state_hash(self, game, 'pilot:B', {'action_id': 'choose', 'objects': [second.ref]})
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, 'pilot:A', {'action_id': 'choose', 'objects': [second.ref]})
        self.assertIsNone(self.resolve(game))
        germ, = self.germs(game)
        self.assertEqual(second.object_id, germ.object_id)
        self.assertEqual(germ.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertEqual([5, 5], [game.engine._numeric_stat(germ.object_id, key) for key in ('power', 'toughness')])
        data = game.engine._effective_card_data(germ)
        self.assertEqual({'first strike', 'trample', 'haste', 'indestructible'},
                         {value.casefold() for value in data['keywords']})
        self.assertEqual(1, sum(isinstance(spec, GrantedTriggeredAbilitySpec)
                                for spec in game.engine._effective_ability_fragments(germ)))

        action, = self.equip_actions(game, equipment, 'A')
        command = {'action_id': action['id'], 'targets': [opponent.ref], 'pay': 'auto'}
        assert_rejected_action_preserves_state_hash(self, game, 'pilot:A', command)
        result = scenario.accepted_action(self, game.act, 'pilot:A', {**command, 'targets': [alternate.ref]})
        self.assertEqual(0, game.state.players['A'].mana_pool.get('C', 0))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(alternate.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertFalse(self.germs(game))
        self.assertEqual([7, 11], [game.engine._numeric_stat(alternate.object_id, key) for key in ('power', 'toughness')])
        self.assertEqual(1, sum(isinstance(spec, GrantedTriggeredAbilitySpec)
                                for spec in game.engine._effective_ability_fragments(game.state.cards[alternate.object_id])))
        self.replay(game, load=True)

    def test_actual_kaldra_first_strike_exiles_the_original_recipient_after_source_loss(self):
        game = self.session(70292011)
        equipment = self.add(game.engine, 'Kaldra Compleat', zone='hand')
        blocker = self.add(game.engine, 'Darksteel Sentinel', seat='B')
        unrelated = self.add(game.engine, 'Generic Bound Body', seat='C')
        bounce = self.add(game.engine, 'Into the Roil', seat='C', zone='hand')
        self.add(game.engine, 'Island', seat='C')
        self.add(game.engine, 'Wastes', seat='C')
        destroy_equipment = self.add(game.engine, 'Disenchant', seat='B', zone='hand')
        destroy_creature = self.add(game.engine, 'Murder', seat='B', zone='hand')
        private = self.add(game.engine, 'Counterspell', seat='D', zone='hand', ref='kaldra-private-fourth-seat-card')
        for card in (equipment, blocker, bounce, destroy_equipment, destroy_creature):
            self.assert_closed(game, card)
        self.prepare(game, mana={'C': 7})
        game.state.players['B'].mana_pool.update({'C': 2, 'W': 1, 'B': 2})
        self.checkpoint(game)

        self.open_living_weapon(game, equipment)
        self.resolve_top(game)
        germ, = self.germs(game)
        self.cast(game, 'B', destroy_equipment, [equipment.ref])
        self.resolve_top(game)
        self.cast(game, 'B', destroy_creature, [germ.ref])
        self.resolve_top(game)
        self.assertEqual(germ.object_id, game.state.cards[equipment.object_id].attached_to)

        self.attack(game, [(germ, 'B')])
        self.assertFalse(self.equip_actions(game, equipment, 'A'))
        self.block_and_assign(game, germ, blocker, 3)
        self.until(game, lambda current: bool(current.state.stack) and current.state.pending_decision.kind == 'priority')
        trigger, = game.state.stack
        self.assertEqual((germ.object_id, 'A', []), (trigger.source_object_id, trigger.controller, trigger.targets))
        self.assertEqual({'reference': blocker.ref, 'logical_object_id': blocker.logical_object_id},
                         trigger.context['damage_permanent_recipient'])
        self.assertEqual(38, game.state.players['B'].life)
        self.assertEqual(0, game.state.cards[germ.object_id].marked_damage)
        self.assertEqual(3, game.state.cards[blocker.object_id].marked_damage)
        for seat in 'ABC':
            self.assertNotIn(private.ref, json.dumps(game.packet('pilot:' + seat, full=True)))
        game = self.replay(game, load=True)
        self.cast(game, 'C', bounce, [equipment.ref])
        self.resolve_top(game)
        self.assertEqual('hand', game.state.cards[equipment.object_id].zone)
        self.assertFalse(self.germs(game))
        self.resolve_top(game)
        self.assertEqual('exile', game.state.cards[blocker.object_id].zone)
        self.assertEqual('battlefield', game.state.cards[unrelated.object_id].zone)
        self.replay(game, load=True)

    def test_actual_kaldra_exile_skips_absent_and_returned_incarnations(self):
        for mode in ('blinked', 'lethal', 'prevented'):
            with self.subTest(mode=mode):
                game = self.session(70292020 + len(mode))
                equipment = self.add(game.engine, 'Kaldra Compleat', zone='hand')
                blocker = self.add(game.engine, 'Grizzly Bears' if mode == 'lethal' else 'Darksteel Sentinel', seat='B')
                blink = self.add(game.engine, 'Cloudshift', seat='B', zone='hand')
                fog = self.add(game.engine, 'Fog', seat='B', zone='hand')
                self.add(game.engine, 'Plains', seat='B')
                self.add(game.engine, 'Forest', seat='B')
                scenario.prepare_checkpoint(self, game, mana={'C': 7})
                self.open_living_weapon(game, equipment)
                self.resolve_top(game)
                germ, = self.germs(game)
                old = blocker.logical_object_id
                self.attack(game, [(germ, 'B')])
                if mode == 'prevented':
                    self.cast(game, 'B', fog)
                    self.resolve_top(game)
                self.block_and_assign(game, germ, blocker, 2 if mode == 'lethal' else 3)
                if mode != 'prevented':
                    self.until(game, lambda current: bool(current.state.stack) and current.state.pending_decision.kind == 'priority')
                    if mode == 'blinked':
                        self.cast(game, 'B', blink, [blocker.ref])
                        self.resolve_top(game)
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                else:
                    self.until(game, lambda current: current.state.step == 'end_combat')
                self.assertEqual('graveyard' if mode == 'lethal' else 'battlefield', game.state.cards[blocker.object_id].zone)
                if mode == 'blinked':
                    self.assertNotEqual(old, game.state.cards[blocker.object_id].logical_object_id)
                elif mode == 'prevented':
                    self.assertFalse(game.state.stack)
                    self.assertEqual(40, game.state.players['B'].life)
                    self.assertEqual(0, game.state.cards[blocker.object_id].marked_damage)
                self.replay(game, load=True)

    def test_actual_kaldra_noncombat_and_noncreature_damage_never_trigger_exile(self):
        game = self.session(70292025)
        equipment = self.add(game.engine, 'Kaldra Compleat', zone='hand')
        damage = self.add(game.engine, 'Fall of the Hammer', zone='hand')
        blocker = self.add(game.engine, 'Generic Bound Body', seat='B')
        walker = self.add(game.engine, 'Jace Beleren', seat='C')
        walker.counters['loyalty'] = 7
        walker.annotations['loyalty_initialized'] = True
        scenario.prepare_checkpoint(self, game, mana={'C': 8, 'R': 1})
        self.open_living_weapon(game, equipment)
        self.resolve_top(game)
        germ, = self.germs(game)
        self.cast(game, 'A', damage, [germ.ref, blocker.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual(5, game.state.cards[blocker.object_id].marked_damage)

        self.attack(game, [(germ, walker.ref)])
        self.until(game, lambda current: current.state.step == 'end_combat' and not current.state.stack)
        self.assertEqual(2, game.state.cards[walker.object_id].counters['loyalty'])
        self.assertEqual(40, game.state.players['C'].life)
        self.assertEqual('battlefield', game.state.cards[blocker.object_id].zone)
        self.assertFalse(any(event.code == 'permanent.exiled' for event in game.state.events))
        self.replay(game, load=True)

    def test_actual_kaldra_living_weapon_with_departed_equipment_leaves_no_surviving_germ(self):
        game = self.session(70292026)
        equipment = self.add(game.engine, 'Kaldra Compleat', zone='hand')
        bounce = self.add(game.engine, 'Into the Roil', seat='B', zone='hand')
        self.prepare(game, mana={'C': 7})
        game.state.players['B'].mana_pool.update({'C': 1, 'U': 1})
        self.checkpoint(game)
        self.open_living_weapon(game, equipment)
        self.cast(game, 'B', bounce, [equipment.ref])
        self.resolve_top(game)
        self.assertEqual('hand', game.state.cards[equipment.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertFalse(self.germs(game))
        self.assertEqual('hand', game.state.cards[equipment.object_id].zone)
        # The 0/0 existed before state-based actions; its own entry is public.
        self.assertTrue(any(event.code == 'token.create' and event.details.get('base_name') == 'Phyrexian Germ Token'
                            for event in game.state.events))
        self.replay(game, load=True)

    def test_actual_kaldra_grant_uses_creature_controller_and_only_commander_owner_chooses(self):
        from quorune.attachments import attach_objects

        game = self.session(70292028)
        equipment = self.add(game.engine, 'Kaldra Compleat', seat='B')
        bearer = self.add(game.engine, 'Generic Bound Body', seat='B')
        plate = self.add(game.engine, 'Darksteel Plate', seat='C')
        steal = self.add(game.engine, 'Act of Treason', zone='hand')
        commander, = (card for card in game.state.cards.values() if card.owner == 'C' and card.is_commander)
        game.engine.move_card(commander.object_id, 'battlefield', log=False)
        attach_objects(game.state.cards, plate, commander, source_timestamp=plate.zone_timestamp, players=game.state.players)
        attach_objects(game.state.cards, equipment, bearer, source_timestamp=equipment.zone_timestamp, players=game.state.players)
        for card in (equipment, plate, steal):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={'C': 2, 'R': 1})
        self.cast(game, 'A', steal, [bearer.ref])
        self.resolve_top(game)
        self.assertEqual('A', game.state.cards[bearer.object_id].controller)
        self.assertEqual('B', game.state.cards[equipment.object_id].controller)
        self.attack(game, [(bearer, 'C')])
        self.block_and_assign(game, bearer, commander, 2, defending='C', power=7)
        self.until(game, lambda current: bool(current.state.stack) and current.state.pending_decision.kind == 'priority')
        trigger, = game.state.stack
        self.assertEqual((bearer.object_id, 'A'), (trigger.source_object_id, trigger.controller))
        self.resolve_top(game)
        self.assertEqual('exile', game.state.cards[commander.object_id].zone)
        self.assertEqual('state.commander_zone', game.state.pending_decision.kind)
        self.assertEqual(['pilot:C'], list(game.pending_principals()))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        for seat in 'ABD':
            self.assertFalse(game.act('pilot:' + seat, {'action_id': 'command'}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, 'pilot:C', {'action_id': 'command'})
        self.assertEqual('command', game.state.cards[commander.object_id].zone)
        self.assertEqual('battlefield', game.state.cards[plate.object_id].zone)
        self.assertIsNone(game.state.cards[plate.object_id].attached_to)
        self.replay(game, load=True)
