"""CR120/603.7: committed creature damage retains its actual recipient."""
import json,tempfile,unittest
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.tap_state import NEXT_UNTAP_PROHIBITION_ANNOTATION
from scripts.build_test_database import build_fixture_database


class DealtDamageRecipientNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'dealt-damage-recipient.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/dealt-damage-recipient-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Damaged creatures',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),
            DeckEntry('Generic Bound Plains',14)],['Isamaru, Hound of Konda'])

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
        self.assert_closed(session, warrior)
        self.prepare(session, mana={'C': 1, 'R': 1})
        self.checkpoint(session)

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
                self.assert_closed(session, sniper)
                self.prepare(session)
                self.checkpoint(session)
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
                self.prepare(game, mana={"C": 2, "G": 1})
                self.checkpoint(game)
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
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 2, "G": 1, "W": 1})
                self.checkpoint(game)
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
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Living weapon', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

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
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:D', command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act('pilot:' + defending, command).ok)
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.damage')
        assignments = [{'source': attacker.ref, 'target': blocker.ref, 'amount': amount},
                       {'source': attacker.ref, 'target': defending, 'amount': power - amount}]
        result = game.act('pilot:A', {'a': 'dmg', 'assignments': assignments})
        self.assertTrue(result.ok, result.summary)

    def test_actual_kaldra_living_weapon_doubles_and_equip_moves_its_grants(self):
        from quorune.ability_fragments import GrantedTriggeredAbilitySpec

        game = self.session(70292010)
        equipment = self.add(game.engine, 'Kaldra Compleat', zone='hand')
        self.add(game.engine, 'Parallel Lives')
        alternate = self.add(game.engine, 'Generic Bound Body')
        opponent = self.add(game.engine, 'Darksteel Sentinel', seat='B')
        self.assert_closed(game, equipment)
        self.prepare(game, mana={'C': 14})
        self.checkpoint(game)

        self.open_living_weapon(game, equipment)
        self.assertEqual(7, game.state.players['A'].mana_pool['C'])
        decision = self.resolve(game)
        self.assertEqual('semantic.choice', decision.kind)
        first, second = self.germs(game)
        self.assertEqual([0, 0], [game.engine._numeric_stat(card.object_id, 'toughness') for card in (first, second)])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B', {'action_id': 'choose', 'objects': [second.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act('pilot:A', {'action_id': 'choose', 'objects': [second.ref]})
        self.assertTrue(result.ok, result.summary)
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
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A', command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act('pilot:A', {**command, 'targets': [alternate.ref]})
        self.assertTrue(result.ok, result.summary)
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
                self.prepare(game, mana={'C': 7})
                self.checkpoint(game)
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
        self.prepare(game, mana={'C': 8, 'R': 1})
        self.checkpoint(game)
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
        self.prepare(game, mana={'C': 2, 'R': 1})
        self.checkpoint(game)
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
        result = game.act('pilot:C', {'action_id': 'command'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('command', game.state.cards[commander.object_id].zone)
        self.assertEqual('battlefield', game.state.cards[plate.object_id].zone)
        self.assertIsNone(game.state.cards[plate.object_id].attached_to)
        self.replay(game, load=True)


class SyntheticCombatRecipientDestructionNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "synthetic-immediate-recipient.sqlite3"
        fixture = path.with_suffix(".json")
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000794286", "name": "Synthetic Crag Watcher",
             "mana_cost": "{G}", "cmc": 1, "type_line": "Creature — Elk", "power": "1", "toughness": "4",
             "oracle_text": "When this creature deals combat damage to a creature, destroy that creature.",
             "colors": ["G"], "color_identity": ["G"]},
            {"oracle_id": "00000000-0000-4000-8000-000000794287", "name": "Synthetic Marsh Guard",
             "mana_cost": "{W}", "cmc": 1, "type_line": "Creature — Frog", "power": "2", "toughness": "6",
             "oracle_text": "Flash", "keywords": ["Flash"], "colors": ["W"], "color_identity": ["W"]},
            {"oracle_id": "00000000-0000-4000-8000-000000794288", "name": "Synthetic Brief Withdrawal",
             "mana_cost": "{W}", "cmc": 1, "type_line": "Instant", "colors": ["W"], "color_identity": ["W"],
             "oracle_text": "Return target creature to its owner's hand. You gain 1 life."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            {**card, "layout": "normal", "legalities": {"commander": "legal"}} for card in cards
        ]}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Synthetic committed recipient", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_native_immediate_destruction_keeps_the_sealed_victim_through_replay(self):
        game = self.session(794286)
        source = self.add(game.engine, "Synthetic Crag Watcher")
        blocker = self.add(game.engine, "Synthetic Marsh Guard", seat="C", zone="hand")
        game.engine.move_card(blocker.object_id, "battlefield", controller="B", log=False)
        bystander = self.add(game.engine, "Generic Bound Body", seat="B", ref="crag-bystander")
        response = self.add(game.engine, "Synthetic Brief Withdrawal", seat="B", zone="hand")
        for card in (source, blocker, response):
            self.assert_closed(game, card)
        source.acquired_control_turn_count = -1
        game.state.config.semantic_policy = "trusted_only"
        for seat in ("B", "C"):
            self.add(game.engine, "Generic Bound Plains", seat=seat, ref=f"crag-response-mana-{seat}")
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.until(game, lambda session: session.state.pending_decision.kind == "combat.blockers")
        accepted = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: source.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.until(game, lambda session: bool(session.state.stack) and session.state.pending_decision.kind == "priority")
        item, = game.state.stack
        victim = game.state.cards[blocker.object_id]
        self.assertEqual(("B", "C"), (victim.controller, victim.owner))
        self.assertEqual(("A", source.object_id, []), (item.controller, item.source_object_id, item.targets))
        self.assertEqual({"reference": victim.ref, "logical_object_id": victim.logical_object_id},
                         item.context["damage_permanent_recipient"])
        stale = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIn(blocker.object_id, game.state.players["C"].zones["graveyard"])
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bystander.object_id].zone)
        self.replay(game, load=True)

        self.cast(stale, "B", response, [blocker.ref])
        self.resolve_top(stale)
        self.assertEqual("hand", stale.state.cards[blocker.object_id].zone)
        self.cast(stale, "C", stale.state.cards[blocker.object_id])
        self.resolve_top(stale)
        new_blocker = stale.state.cards[blocker.object_id]
        self.assertEqual(victim.ref, new_blocker.ref)
        self.assertNotEqual(victim.logical_object_id, new_blocker.logical_object_id)
        self.assertIsNone(self.resolve(stale))
        self.assertEqual("battlefield", stale.state.cards[blocker.object_id].zone)
        self.assertEqual("battlefield", stale.state.cards[bystander.object_id].zone)
        self.replay(stale, load=True)
