"""Receiving-damage subscriptions observe one simultaneous recipient event."""
from pathlib import Path
from dataclasses import replace
import tempfile
import unittest

from common import ROOT
import inherited_composition_fixture as actions
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ReceivedDamageNativeTests(actions.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'received-damage.sqlite3'
        build_fixture_database([
            ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/received-damage-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Received damage', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def receiving_items(self, session, source):
        stacked = [item for item in session.state.stack if item.kind == 'triggered_ability'
                   and item.source_object_id == source.object_id]
        pending = [item for batch in session.state.pending_trigger_batches for item in batch.items
                   if item.get('source_object_id') == source.object_id]
        return [*stacked, *pending]

    def test_received_damage_uses_the_recipient_and_actual_quantity(self):
        from quorune.attachments import attach_objects

        for i, (name, result) in enumerate((
                ("Sun Droplet", "charge"), ("Living Artifact", "vitality"),
                ("Darien, King of Kjeldor", "soldier"), ("Kazarov, Sengir Pureblood", "+1/+1"))):
            for applies in (True, False):
                with self.subTest(card=name, qualifies=applies):
                    game = self.session(613654610 + 2 * i + applies)
                    source = self.add(game.engine, name)
                    if result == "vitality":
                        bearer = self.add(game.engine, "Memnite")
                        attach_objects(game.state.cards, source, bearer, source_timestamp=source.zone_timestamp,
                                       players=game.state.players)
                    if result == "+1/+1":
                        target = self.add(game.engine, "Grizzly Bears", seat="B" if applies else "A").ref
                    else:
                        target = "A" if applies else "B"
                    damage = self.add(game.engine, "Shock", zone="hand")
                    self.assert_closed(game, source)
                    self.prepare(game, mana={"R": 1})
                    self.checkpoint(game)
                    self.cast_for(game, "A", damage, [target])
                    self.resolve_top(game)
                    self.assertEqual(int(applies), len(self.receiving_items(game, source)))
                    game = self.replay(game, load=True)
                    pending = self.resolve(game)
                    if result == "soldier" and applies:
                        self.assertEqual(["A"], pending.actors)
                        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                        answer = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
                        self.assertTrue(answer.ok, answer.summary)
                        pending = self.resolve(game)
                    self.assertIsNone(pending)
                    if result == "soldier":
                        tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                        self.assertEqual(2 if applies else 0, len(tokens))
                        self.assertTrue(all(t.controller == "A" and "Soldier" in t.printed_name for t in tokens))
                    else:
                        expected = (1 if result == "+1/+1" else 2) if applies else 0
                        self.assertEqual(expected, game.state.cards[source.object_id].counters.get(result, 0))
                    self.replay(game, load=True)

    def test_only_combat_damage_received_by_the_controller_requires_sacrifice(self):
        game = self.session(613654622)
        source = self.add(game.engine, "Swarmborn Giant", seat="B")
        attacker = self.add(game.engine, "Air Elemental")
        attacker.acquired_control_turn_count = -1
        hit = self.add(game.engine, "Shock", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", hit, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda s: self.trigger_count(s, source) == 1)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(34, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_controlled_source_damage_only_allows_the_first_self_hit_each_turn(self):
        game = self.session(613654630)
        source = self.add(game.engine, "Stick, Fearless Mentor")
        burns = [self.add(game.engine, "Shock", zone="hand", seat=actor, ref=f"HIT{i}")
                 for i, actor in enumerate("BAAA")]
        top = game.state.players["A"].zones["library"][-1]
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 3})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        for index, (actor, recipient, spell) in enumerate(zip("BAAA", "ABAA", burns)):
            self.cast_for(game, actor, spell, [recipient])
            self.resolve_top(game)
            self.assertEqual(int(index == 2), len(self.receiving_items(game, source)))
            self.assertIsNone(self.resolve(game))
        self.assertEqual([top], game.state.players["A"].zones["exile"])
        self.replay(game, load=True)

    def test_entry_attack_and_combat_damage_use_their_own_event_subscriptions(self):
        for index, (name, mana, token) in enumerate((
            ("Ivora, Insatiable Heir", {"C": 1, "R": 1}, "Blood"),
            ("Kathari Bomber", {"C": 1, "B": 1, "R": 1}, "Goblin"),
            ("Aetherwind Basker", {"C": 4, "G": 3}, None),
        )):
            for entering in (True, False):
                with self.subTest(source=name, entering=entering):
                    game = self.session(613655230 + 2 * index + entering)
                    source = self.add(game.engine, name, zone="hand" if entering else "battlefield")
                    source.acquired_control_turn_count = -1
                    self.add(game.engine, "Grizzly Bears")
                    self.add(game.engine, "Grizzly Bears", seat="C", ref="FOREIGN")
                    self.assert_closed(game, source)
                    self.prepare(game, mana=mana)
                    self.checkpoint(game)
                    if entering:
                        self.cast_for(game, "A", source)
                        self.resolve_top(game)
                        self.assertEqual(int(index != 1), self.trigger_count(game, source))
                    else:
                        self.attack(game, [(source, "B")])
                        self.until(game, lambda s: self.trigger_count(s, source) == 1)
                        self.assertEqual(40 if index == 2 else 40 - game.engine._numeric_stat(source.object_id, "power"),
                                         game.state.players["B"].life)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    if token is None:
                        self.assertEqual(2, game.state.players["A"].energy)
                    else:
                        made = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                        self.assertEqual(1 if index == 0 else 0 if entering else 2, len(made))
                        self.assertTrue(all(token in c.printed_name and c.controller == "A" for c in made))
                    self.assertEqual("graveyard" if not entering and index == 1 else "battlefield",
                                     game.state.cards[source.object_id].zone)
                    self.replay(game, load=True)

    def test_crewed_source_sacrifices_and_creates_treasure_from_actual_combat_damage(self):
        for bounce in (False, True):
            with self.subTest(returned=bounce):
                game = self.session(613655250 + bounce)
                ship = self.add(game.engine, "RMS Titanic")
                ship.acquired_control_turn_count = -1
                crew = self.add(game.engine, "Air Elemental")
                reply = self.add(game.engine, "Unsummon", zone="hand", seat="B")
                self.add(game.engine, "Island", seat="B")
                self.assert_closed(game, ship)
                self.prepare(game)
                self.checkpoint(game)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                ability, = [o for o in options if o["id"].startswith(f"activate:{ship.ref}:")]
                accepted = game.act("pilot:A", {"action_id": ability["id"], "cost_cards": [crew.ref]})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                self.attack(game, [(ship, "B")])
                self.until(game, lambda s: self.trigger_count(s, ship) == 1)
                amount = 40 - game.state.players["B"].life
                self.assertGreater(amount, 0)
                if bounce:
                    self.cast_for(game, "B", reply, [ship.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if bounce else "graveyard", game.state.cards[ship.object_id].zone)
                treasure = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                self.assertEqual(amount, len(treasure))
                self.assertTrue(all("Treasure" in c.printed_name and c.controller == "A" for c in treasure))
                self.replay(game, load=True)

    def test_enduring_story_characteristics_follow_a_real_threshold_and_stay_with_the_controller(self):
        from quorune.rules.enduring_story import has_story

        for index, (name, keyword) in enumerate((
                ("Fíli the Pathfinder", None), ("Óin the Brave", "haste"),
                ("Ori, Keeper of Songs", "vigilance"), ("Thorin Oakenshield", "ward"))):
            for enough in (False, True):
                with self.subTest(name=name, enough=enough):
                    game = self.session(611246020 + 2 * index + enough)
                    source = self.add(game.engine, name, zone="hand")
                    ally = self.add(game.engine, "Memnite", ref="FIRST")
                    if enough:
                        self.add(game.engine, "Memnite", ref="SECOND")
                    other = self.add(game.engine, "Memnite", ref="OTHER", seat="B")
                    self.assert_closed(game, source)
                    self.prepare(game, mana={"C": 3, "W": 1, "R": 1})
                    self.checkpoint(game)
                    self.cast_for(game, "A", source)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(enough, has_story(game.state.players["A"]))
                    self.assertFalse(has_story(game.state.players["B"]))
                    self.assertEqual(1, game.engine._numeric_stat(other.object_id, "power"))
                    self.assertEqual(1 + int(keyword is None and enough), game.engine._numeric_stat(ally.object_id, "power"))
                    if keyword:
                        card = ally if keyword == "ward" else source
                        data = game.engine._effective_card_data(game.state.cards[card.object_id])
                        self.assertEqual(enough, any(k.casefold().startswith(keyword) for k in data["keywords"]))
                    if keyword in ("haste", "vigilance"):
                        self.assertEqual(int(self.db.lookup(name).power) + int(enough),
                                         game.engine._numeric_stat(source.object_id, "power"))
                    self.replay(game, load=True)

    def test_enduring_story_unlocks_only_the_source_untap(self):
        from quorune.rules.enduring_story import has_story

        for enough in (False, True):
            with self.subTest(story=enough):
                game = self.session(611246045 + enough)
                for player in game.state.players.values():
                    for oid in tuple(player.zones["hand"][3:]):
                        game.engine.move_card(oid, "library", log=False)
                source = self.add(game.engine, "Bombur, Gentle Dreamer")
                ally = self.add(game.engine, "Memnite", ref="ALLY")
                source.tapped = ally.tapped = True
                third = self.add(game.engine, "Memnite", ref="THIRD", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                if enough:
                    self.cast_for(game, "A", third)
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(enough, has_story(game.state.players["A"]))
                for seat in "BCDA":
                    self.until(game, lambda s: s.state.active_player == seat)
                self.assertEqual(not enough, game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.cards[ally.object_id].tapped)
                self.replay(game, load=True)

    def test_damage_places_one_counter_only_on_a_surviving_controlled_recipient(self):
        for i, (seat, extra, triggers) in enumerate((("A", 1, 1), ("A", 0, 1), ("B", 1, 0))):
            with self.subTest(seat=seat, extra=extra):
                game = self.session(613654100 + i)
                source = self.add(game.engine, "Rite of Passage")
                body = self.add(game.engine, "Grizzly Bears", seat=seat)
                if extra:
                    body.counters["+1/+1"] = extra
                hit = self.add(game.engine, "Shock", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"R": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", hit, [body.ref])
                self.resolve_top(game)
                self.assertEqual(triggers, len(self.receiving_items(game, source)))
                game = self.replay(game, load=True)
                self.settle(game)
                current = game.state.cards[body.object_id]
                self.assertEqual("battlefield" if extra else "graveyard", current.zone)
                self.assertEqual(extra + triggers if extra else 0, current.counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_actual_ripjaw_multiple_blockers_create_one_receiving_trigger_and_one_private_draw(self):
        session = self.session(613654001)
        source = self.add(session.engine, 'Ripjaw Raptor')
        blockers = [self.add(session.engine, 'Grizzly Bears', seat='B', ref='received-blocker-' + str(i))
                    for i in range(2)]
        self.add(session.engine, 'Divination', zone='hand', ref='private-received-hand')
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        self.multiblock(session, source, blockers)
        self.assertEqual(4, session.state.cards[source.object_id].marked_damage)
        self.assertEqual(1, len(self.receiving_items(session, source)))
        hand = len(session.state.players['A'].zones['hand'])
        session = self.replay(session, load=True)
        self.settle(session)
        self.assertEqual(hand + 1, len(session.state.players['A'].zones['hand']))
        for seat in 'BCD':
            self.assertNotIn('private-received-hand', str(session.packet('pilot:' + seat, full=True)))
        self.replay(session, load=True)

    def multiblock(self, session, source, blockers):
        self.attack(session, [(source, 'B')])
        self.until(session, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == 'combat.blockers')
        result = session.act('pilot:B', {
            'action_id': 'block', 'blocks': {card.ref: source.ref for card in blockers},
        })
        self.assertTrue(result.ok, result.summary)
        for _ in range(60):
            session.engine.pump()
            if self.receiving_items(session, source):
                break
            decision = session.state.pending_decision
            self.assertIsNotNone(decision)
            if decision.kind == 'priority':
                command = {'action_id': 'pass'}
            elif 'damage' in decision.kind:
                power = session.engine._numeric_stat(source.object_id, 'power')
                command = {'a': 'dmg', 'assignments': [
                    {'source': source.ref, 'target': blocker.ref, 'amount': amount}
                    for blocker, amount in zip(blockers, (2, power - 2), strict=True)
                ]}
            else:
                self.fail('Unexpected receiving-damage fixture decision: ' + decision.kind)
            before = authoritative_state_hash(session.state)
            principal = session.pending_principals()[0]
            foreign = next('pilot:' + seat for seat in 'ABCD'
                           if 'pilot:' + seat not in session.pending_principals())
            self.assertFalse(session.act(foreign, command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            result = session.act(principal, command)
            self.assertTrue(result.ok, result.summary)
        else:
            self.fail('Combat did not produce a receiving occurrence')
        return session

    def test_actual_receiver_prevention_and_separate_noncombat_transactions_do_not_merge(self):
        session = self.session(613654010)
        source = self.add(session.engine, 'Ripjaw Raptor')
        salve = self.add(session.engine, 'Healing Salve', zone='hand')
        damage = [self.add(session.engine, name, zone='hand', ref='received-hit-' + str(i))
                  for i, name in enumerate(('Shock', 'Lightning Bolt', 'Shock'))]
        self.add(session.engine, 'Divination', zone='hand', ref='private-received-hand')
        self.assert_closed(session, source)
        self.prepare(session, mana={'W': 1, 'R': 3})
        self.checkpoint(session)
        offered = self.action(session, 'A', salve)
        result = session.act('pilot:A', {
            'action_id': offered['id'], 'modes': ['mode_2'], 'targets': [source.ref], 'pay': 'auto',
        })
        self.assertTrue(result.ok, result.summary)
        self.settle(session)
        for spell, marked, draws in zip(damage, (0, 2, 4), (0, 1, 1), strict=True):
            hand = len(session.state.players['A'].zones['hand'])
            self.cast(session, 'A', spell, [source.ref])
            self.resolve_top(session)
            self.assertEqual(draws, len(self.receiving_items(session, source)))
            self.assertEqual(marked, session.state.cards[source.object_id].marked_damage)
            session = self.replay(session, load=True)
            self.settle(session)
            self.assertEqual(hand - 1 + draws, len(session.state.players['A'].zones['hand']))
        for seat in 'BCD':
            self.assertNotIn('private-received-hand', str(session.packet('pilot:' + seat, full=True)))
        self.replay(session, load=True)

    def test_binding_agony_uses_only_committed_damage_and_keeps_the_dead_creatures_controller(self):
        session = self.session(60877401)
        aura = self.add(session.engine, 'Binding Agony', zone='hand')
        creature = self.add(session.engine, 'Grizzly Bears', seat='B')
        salve = self.add(session.engine, 'Healing Salve', zone='hand')
        shock = self.add(session.engine, 'Shock', zone='hand')
        bolt = self.add(session.engine, 'Lightning Bolt', zone='hand')
        self.assert_closed(session, aura)
        self.prepare(session, mana={'C': 1, 'B': 1, 'W': 1, 'R': 3})
        self.checkpoint(session)
        self.cast(session, 'A', aura, [creature.ref])
        self.resolve_top(session)
        offered = self.action(session, 'A', salve)
        result = session.act('pilot:A', {
            'action_id': offered['id'], 'modes': ['mode_2'], 'targets': [creature.ref], 'pay': 'auto',
        })
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(session)
        self.cast(session, 'A', shock, [creature.ref])
        self.resolve_top(session)
        self.assertEqual([], self.receiving_items(session, aura))
        self.assertEqual(0, session.state.cards[creature.object_id].marked_damage)

        identity = session.state.cards[creature.object_id].logical_object_id
        life = {seat: player.life for seat, player in session.state.players.items()}
        self.cast(session, 'A', bolt, [creature.ref])
        self.resolve_top(session)
        item, = self.receiving_items(session, aura)
        self.assertEqual([], item.targets)
        self.assertEqual(2, item.context['amount'])
        self.assertEqual(identity, item.context['occurrence_controller_information_lki']['logical_object_id'])
        for card in (creature, aura):
            self.assertEqual('graveyard', session.state.cards[card.object_id].zone)
        session = self.replay(session, load=True)
        self.resolve_top(session)
        self.assertEqual({**life, 'B': life['B'] - 2}, {s: p.life for s, p in session.state.players.items()})
        self.replay(session, load=True)

    def test_repercussion_uses_the_damaged_creatures_current_controller_after_flash_control(self):
        session = self.session(60877402)
        enchantment = self.add(session.engine, 'Repercussion', seat='D')
        creature = self.add(session.engine, 'Air Elemental', seat='B')
        bolt = self.add(session.engine, 'Lightning Bolt', zone='hand')
        theft = self.add(session.engine, 'Turn Against', seat='C', zone='hand')
        self.assert_closed(session, enchantment)
        self.prepare(session, mana={'R': 1})
        session.state.players['C'].mana_pool.update({'C': 4, 'R': 1})
        self.checkpoint(session)
        self.cast(session, 'A', bolt, [creature.ref])
        self.resolve_top(session)
        item, = self.receiving_items(session, enchantment)
        self.assertEqual(('B', 3, creature.object_id), (
            item.context['target_controller'], item.context['amount'], item.context['card_object_id'],
        ))
        self.cast_for(session, 'C', theft, [creature.ref])
        self.resolve_top(session)
        self.assertEqual('C', session.state.cards[creature.object_id].controller)
        life = {seat: player.life for seat, player in session.state.players.items()}
        session = self.replay(session, load=True)
        self.resolve_top(session)
        self.assertEqual({**life, 'C': life['C'] - 3}, {s: p.life for s, p in session.state.players.items()})
        self.replay(session, load=True)

    def test_receiving_damage_controller_program_requires_its_amount_event_and_runtime_dependencies(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.received_damage_model import RECEIVED_DAMAGE_CAPABILITY
        from quorune.scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY
        from quorune.semantics import SemanticRegistry
        from quorune.target_controller_information import TARGET_CONTROLLER_INFORMATION_CAPABILITY

        source = self.db.lookup('Repercussion', fuzzy=False)
        semantics = SemanticRegistry()
        profile = 'commander_review'
        register_generated_programs(self.db, semantics, (source,), capability_registry=self.registry,
            capability_profile=profile, promote_exact_trigger_programs=True)
        program, = semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual('trusted', program.trust_level)

        def bind(value):
            return bind_semantic_program_runtime(value, capability_registry=self.registry, profile=profile)

        self.assertTrue(bind(program)['strict'])
        for removed in (RECEIVED_DAMAGE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, TARGET_CONTROLLER_INFORMATION_CAPABILITY):
            dependencies = tuple(cap for cap in program.capability_dependencies if cap != removed)
            altered = replace(program, capability_dependencies=dependencies, coverage=(),
                capability_closure=self.registry.closure(dependencies, profile=profile).to_dict())
            self.assertIn(f'capability:undeclared_runtime_dependency:{removed}', bind(altered)['blockers'])
        effect, = program.effects
        malformed = replace(program, effects=[{**effect, 'amount': {**effect['amount'], 'coefficient': 2}}])
        for altered in (malformed, replace(program, event='damage.dealt'), replace(program, event_condition=None)):
            self.assertFalse(bind(altered)['strict'])

    def test_actual_receiving_groups_keep_apnap_and_lethal_recipient_identity(self):
        session = self.session(613654020)
        source = self.add(session.engine, 'Ripjaw Raptor')
        first = self.add(session.engine, 'Grizzly Bears', seat='B')
        other_receiver = self.add(session.engine, 'Fungusaur', seat='B')
        self.assert_closed(session, source)
        self.assert_closed(session, other_receiver)
        self.prepare(session)
        self.checkpoint(session)
        self.multiblock(session, source, [first, other_receiver])
        self.assertEqual(1, len(self.receiving_items(session, source)))
        self.assertEqual(1, len(self.receiving_items(session, other_receiver)))
        self.assertEqual([source.object_id, other_receiver.object_id], [
            item.source_object_id for item in session.state.stack if item.kind == 'triggered_ability'
        ])
        self.assertEqual('graveyard', session.state.cards[other_receiver.object_id].zone)
        hand = len(session.state.players['A'].zones['hand'])
        session = self.replay(session, load=True)
        self.settle(session)
        self.assertEqual(hand + 1, len(session.state.players['A'].zones['hand']))
        self.assertEqual(0, session.state.cards[other_receiver.object_id].counters.get('+1/+1', 0))
        self.replay(session, load=True)

    def test_actual_received_total_uses_lethal_sources_own_damage_identity(self):
        session = self.session(613654030)
        source = self.add(session.engine, 'Boros Reckoner')
        blockers = [self.add(session.engine, 'Grizzly Bears', seat='B', ref='reckoner-blocker-' + str(i))
                    for i in range(2)]
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        self.multiblock(session, source, blockers)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual(1, len(self.receiving_items(session, source)))
        self.target(session, 'A', ['C'])
        session = self.replay(session, load=True)
        self.settle(session)
        self.assertEqual((36, 40), (session.state.players['C'].life, session.state.players['D'].life))
        self.replay(session, load=True)

    def test_legacy_receiving_packet_subscription_retains_original_two_packet_replay(self):
        import json
        from quorune.semantics import SemanticProgram
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session = self.session(613654040)
        source = self.add(session.engine, 'Ripjaw Raptor')
        blockers = [self.add(session.engine, 'Grizzly Bears', seat='B', ref='legacy-blocker-' + str(i))
                    for i in range(2)]
        current = session.engine.semantics.programs_for_oracle(source.oracle_id)[0]
        # The published v653 descriptor shape, independently captured before the fix.
        dependencies = ('trigger.effect.fixed_event', 'trigger.event.normalized_damage',
                        'trigger.placement.apnap', 'zone.draw.library_to_hand')
        legacy = replace(current, event='damage.dealt',
            event_condition={'field': 'target', 'op': 'eq', 'value': '$source.ref'},
            effects=({'op': 'draw', 'player': '$controller', 'count': 1, 'private': True},),
            coverage=['generated_oracle_ir', 'triggered_ability', 'current_ability_fragment_required',
                      'cr-603-handling-triggered-abilities', 'fixed-typed-event-effect-trigger',
                      'trigger-event-normalized-damage', 'cr-121-drawing-a-card'],
            capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict(),
            provenance={**current.provenance, 'authored_by': 'oracle-ir-v653',
                        'template_id': 'fixed-typed-effect-source-dealt-damage-trigger-v1'})
        legacy = SemanticProgram.from_dict(json.loads(json.dumps(legacy.to_dict())))
        self.assertTrue(bind_semantic_program_runtime(legacy, capability_registry=self.registry,
                        profile='commander_review')['strict'])
        session.engine.semantics.put(legacy)
        self.assertTrue(session.engine.semantic_program_is_current_trusted(legacy))
        self.prepare(session)
        self.checkpoint(session)
        self.multiblock(session, source, blockers)
        self.assertEqual(2, len(self.receiving_items(session, source)))
        hand = len(session.state.players['A'].zones['hand'])
        session = self.replay(session, load=True)
        self.settle(session)
        self.assertEqual(hand + 2, len(session.state.players['A'].zones['hand']))
        self.replay(session, load=True)
