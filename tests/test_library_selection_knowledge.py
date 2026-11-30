"""Library reordering preserves identities without exposing hidden positions."""
from pathlib import Path
from dataclasses import replace
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_selection_knowledge_model import remainder_knowledge_viewers
from quorune.model import GameConfig, GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.record_state_provenance import format_state_versions, validate_state_versions
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.hand_or_top_reveal import CAPABILITY, FIELD, reveal_program_dependencies
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as bound_witnesses


class LibrarySelectionKnowledgeOwnerTests(unittest.TestCase):
    def test_hidden_permutations_and_legitimate_singletons_have_distinct_viewers(self):
        for version in (None, 1):
            for public in (False, True):
                for order in ('chosen', 'random'):
                    for count in (0, 1, 3):
                        with self.subTest(version=version, public=public, order=order, count=count):
                            expected = None if public else ('A',)
                            if version == 1 and count > 1:
                                expected = () if order == 'random' else ('A',)
                            self.assertEqual(expected, remainder_knowledge_viewers(
                                version=version, player='A', looked_are_public=public,
                                order=order, count=count))
        good = dict(version=1, player='A', looked_are_public=True, order='random', count=2)
        for field, value in (('version', True), ('version', 0), ('version', 2),
                             ('player', ''), ('looked_are_public', 1), ('order', 'shuffle'),
                             ('count', True), ('count', -1)):
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):remainder_knowledge_viewers(**{**good, field:value})

    def test_current_and_absent_state_versions_require_matching_record_provenance(self):
        state = GameState(game_id='library-knowledge-version', config=GameConfig(), players={}, cards={},
            deck_names={}, commander_oracle_ids={}, turn_order=[], current_turn=None, last_normal_turn_player=None)
        wire = state.to_dict()
        self.assertEqual(1, wire['library_selection_knowledge_version'])
        self.assertEqual(wire, GameState.from_dict(wire).to_dict())
        modern = {'format':format_state_versions(state)}
        validate_state_versions(modern, state)
        old = {key:value for key,value in wire.items() if key != 'library_selection_knowledge_version'}
        legacy = GameState.from_dict(old)
        self.assertIsNone(legacy.library_selection_knowledge_version)
        self.assertEqual(old, legacy.to_dict())
        historical = {'format':format_state_versions(legacy)}
        self.assertNotIn('library_selection_knowledge_version', historical['format'])
        validate_state_versions(historical, legacy)
        for manifest, checkpoint in ((modern, legacy), (historical, state)):
            with self.assertRaises(ValueError):validate_state_versions(manifest, checkpoint)
        for bad in (True, False, 0, 2, '1', {}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):GameState.from_dict({**wire, 'library_selection_knowledge_version':bad})
                with self.assertRaises(ValueError):validate_state_versions(
                    {'format':{**modern['format'], 'library_selection_knowledge_version':bad}}, state)


class LibrarySelectionKnowledgeNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = bound_witnesses.BoundEffectProgramRuntimeTests.session
    add = bound_witnesses.BoundEffectProgramRuntimeTests.add
    checkpoint = bound_witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound_witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = bound_witnesses.BoundEffectProgramRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name)/'library-knowledge.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/library-selection-knowledge-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Library knowledge', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def prepare_cast(self, name, library, *, current=True):
        session = self.session(679001)
        engine = session.engine
        if not current:engine.state.library_selection_knowledge_version = None
        for oid in tuple(session.state.players['A'].zones['library']):
            engine.move_card(oid, 'exile', reason='Prepare short library')
        cards = [self.add(engine, card_name, zone='library', ref='LIBRARY_KNOWLEDGE_CARD_'+str(index))
            for index,card_name in enumerate(library)]
        spell = self.add(engine, name, zone='hand', ref='LIBRARY_KNOWLEDGE_SPELL')
        private = self.add(engine, 'Anticipate', seat='B', zone='hand', ref='UNRELATED_PRIVATE_HAND')
        program = compile_best_available_card_program(self.db, self.db.by_oracle_id(spell.oracle_id),
            semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
        self.assertEqual('capability_closed', binding['trust_basis'])
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = 'A'
        engine.state.started = True
        engine.state.phase = 'precombat_main'
        engine.state.step = 'main'
        engine.state.phase_index = TURN_STEPS.index(('precombat_main', 'main'))
        engine.state.players['A'].mana_pool.update(G=4, U=4, C=4)
        engine._grant_priority('A')
        engine.pump()
        action = next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if row.get('card') == spell.ref)
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id':action['id'], 'targets':[], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        return session, cards, private

    def known_top(self, session, viewer):
        return [row['id'] for row in session.packet('pilot:'+viewer, full=True)['state']['players']['A'].get('known_top', [])]

    def test_original_random_remainder_hides_positions_from_every_player_after_pending_load(self):
        self.random_remainder(current=True)

    def test_historical_absence_retains_old_knowledge_and_replays_without_rewriting_provenance(self):
        self.random_remainder(current=False)

    def random_remainder(self, *, current):
        session, cards, private = self.prepare_cast('Commune with Spirits',
            ['Grizzly Bears', 'Ornithopter', 'Elvish Mystic'], current=current)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        for viewer in 'BCD':
            packet = str(session.packet('pilot:'+viewer, full=True))
            for card in cards:self.assertNotIn(card.ref, packet)
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        for principal, selected in (('pilot:B', []), ('pilot:A', [cards[0].ref]),
                                     ('pilot:A', [cards[0].ref, cards[0].ref])):
            self.assertFalse(session.act(principal, {'action_id':'choose', 'cards':selected}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        shuffle_count = session.state.players['A'].stats.get('shuffle_count', 0)
        if current:
            from quorune.errors import GameRuleError
            with patch('quorune.library_selection_knowledge_model.remainder_knowledge_viewers',
                       side_effect=GameRuleError('Injected failure after partition commit')):
                failed = session.act('pilot:A', {'action_id':'choose', 'cards':[]})
            self.assertFalse(failed.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act('pilot:A', {'action_id':'choose', 'cards':[]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        actual = [session.state.cards[oid].ref for oid in reversed(session.state.players['A'].zones['library'])]
        self.assertCountEqual([card.ref for card in cards], actual)
        self.assertEqual([] if current else actual, self.known_top(session, 'A'))
        for viewer in 'BCD':self.assertEqual([], self.known_top(session, viewer))
        for card in cards:
            live = session.state.cards[card.object_id]
            self.assertEqual([] if current else ['A'], live.known_to)
            self.assertEqual([], live.revealed_to)
        self.assertEqual(shuffle_count, session.state.players['A'].stats.get('shuffle_count', 0))
        self.assertEqual(['B'], session.state.cards[private.object_id].known_to)
        self.assertNotIn(private.ref, str(session.packet('pilot:A', full=True)))
        self.assertEqual(current, 'library_selection_knowledge_version' in session.state.to_dict())
        self.replay(session, load=True)

    def test_original_public_reveal_keeps_chosen_bottom_order_private(self):
        session, cards, _ = self.prepare_cast('Lair Delve', ['Anticipate', 'Commune with Spirits'])
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        for viewer in 'ABCD':self.assertEqual([cards[1].ref, cards[0].ref], self.known_top(session, viewer))
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        bottom = [cards[1].ref, cards[0].ref]
        for principal, ordering in (('pilot:C', bottom), ('pilot:A', [cards[0].ref, cards[0].ref])):
            self.assertFalse(session.act(principal, {'action_id':'choose', 'cards':{'hand':[], 'bottom':ordering}}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act('pilot:A', {'action_id':'choose', 'cards':{'hand':[], 'bottom':bottom}}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(list(reversed(bottom)), self.known_top(session, 'A'))
        for viewer in 'BCD':self.assertEqual([], self.known_top(session, viewer))
        for card in cards:
            self.assertEqual(['A'], session.state.cards[card.object_id].known_to)
            self.assertEqual([], session.state.cards[card.object_id].revealed_to)
        self.replay(session, load=True)

    def test_original_private_chosen_order_retains_unaffected_and_selected_knowledge(self):
        session, cards, _ = self.prepare_cast('Anticipate',
            ['Commune with Spirits', 'Grizzly Bears', 'Ornithopter', 'Elvish Mystic'])
        outside, selected, first, second = cards
        outside.known_to = list('ABCD')
        outside.revealed_to = list('ABCD')
        # Re-checkpoint before resolving: the outside card's prior knowledge is an input fact.
        self.checkpoint(session)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        bottom = [first.ref, second.ref]
        self.assertTrue(session.act('pilot:A', {'action_id':'choose',
            'cards':{'hand':[selected.ref], 'bottom':bottom}}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([outside.ref, *reversed(bottom)], self.known_top(session, 'A'))
        for viewer in 'BCD':self.assertEqual([outside.ref], self.known_top(session, viewer))
        self.assertEqual('hand', session.state.cards[selected.object_id].zone)
        self.assertEqual(['A'], session.state.cards[selected.object_id].known_to)
        self.assertEqual(list('ABCD'), session.state.cards[outside.object_id].known_to)
        self.assertEqual(list('ABCD'), session.state.cards[outside.object_id].revealed_to)
        self.replay(session, load=True)

    def test_original_public_singleton_retains_revealed_identity_and_selected_hand_card(self):
        session, cards, _ = self.prepare_cast('Lair Delve', ['Anticipate', 'Grizzly Bears'])
        self.assertIsNone(self.resolve(session))
        for viewer in 'ABCD':self.assertEqual([cards[0].ref], self.known_top(session, viewer))
        self.assertEqual('hand', session.state.cards[cards[1].object_id].zone)
        self.assertEqual(list('ABCD'), session.state.cards[cards[1].object_id].known_to)
        self.replay(session, load=True)


class HandOrTopRevealTests(InheritedNativeFixture, unittest.TestCase):
    name = "Eladamri, Korvecdal"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "hand-or-top.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/eladamri-korvecdal-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Private reveal", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def act(self, game, seat, **command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, **command):
        prior = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(prior, authoritative_state_hash(game.state))

    def actions(self, game, seat):
        ctx = (game.packet("pilot:" + seat, full=True)["decision"] or {}).get("ctx", {})
        return {row["id"]: row for row in ctx.get("legal", {}).get("actions", ())}

    def known_top(self, game, seat):
        return [row["id"] for row in game.packet("pilot:" + seat, full=True)["state"]["players"]["A"].get("known_top", ())]

    def add_top(self, game, name, ref):
        card = self.add(game.engine, name, zone="library", ref=ref)
        card.known_to = []
        card.revealed_to = []
        return card

    def assert_hidden(self, game, card):
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            payload = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(card.ref, payload)
            self.assertNotIn(card.object_id, payload)
            self.assertNotIn(card.printed_name, payload)

    def scene(self, seed):
        game = self.session(seed)
        eladamri = self.add(game.engine, self.name, ref="eladamri-source")
        eladamri.acquired_control_turn_count = -1
        first = self.add(game.engine, "Grizzly Bears", ref="eladamri-cost-first")
        second = self.add(game.engine, "Grizzly Bears", ref="eladamri-cost-second")
        self.assert_closed(game, eladamri)
        return game, eladamri, first, second

    def pay(self, game, source, first, second):
        action_id, = (action for action in self.actions(game, "A") if action.startswith(f"activate:{source.ref}:"))
        submission = {"action_id": action_id, "cost_cards": [first.ref, second.ref], "pay": "auto"}
        self.act(game, "A", **submission)
        self.assertEqual(("activated_ability", "A"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.assertTrue(all(game.state.cards[card.object_id].tapped for card in (source, first, second)))

    def offer(self, game):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(["pilot:A"], game.pending_principals())
        return {row["id"]: row["label"] for row in ctx["options"]}

    def test_native_live_top_after_source_and_old_top_leave(self):
        game, source, first, second = self.scene(40105071)
        next_top = self.add_top(game, "Dryad Arbor", "eladamri-current-top")
        self.add_top(game, "Plains", "eladamri-milled-filler")
        old_top = self.add_top(game, "Forest", "eladamri-old-top")
        private_hand = self.add(game.engine, "Elvish Visionary", zone="hand", ref="eladamri-private-option")
        response = self.add(game.engine, "Thought Scour", seat="B", zone="hand", ref="eladamri-real-mill")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="eladamri-real-bounce")
        self.prepare(game, mana={"G": 1})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)

        self.assertEqual([old_top.ref], self.known_top(game, "A"))
        self.assertEqual([], self.known_top(game, "B"))
        self.pay(game, source, first, second)
        self.priority(game, "B")
        self.assertEqual([old_top.ref], self.known_top(game, "A"))
        self.cast(game, "B", response, ["A"])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[old_top.object_id].zone)
        self.assertEqual([next_top.ref], self.known_top(game, "A"))
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual([], self.known_top(game, "A"))

        options = self.offer(game)
        self.assertEqual("Reveal the top card of your library", options["top"])
        self.assertIn("Elvish Visionary", options["hand:" + private_hand.ref])
        self.assertNotIn(next_top.printed_name, json.dumps(options))
        self.assert_hidden(game, private_hand)
        self.assert_hidden(game, next_top)
        choice = {"action_id": "choose", "choice": "top"}
        for seat in "BCD":
            self.reject(game, seat, **choice)
        self.reject(game, "A", action_id="choose", choice=old_top.ref)
        game = self.replay(game, load=True)
        self.act(game, "A", **choice)
        entered = game.state.cards[next_top.object_id]
        self.assertEqual(("battlefield", "A", False), (entered.zone, entered.controller, entered.tapped))
        self.assertFalse(game.state.stack)
        self.assert_hidden(game, private_hand)
        for seat in "ABCD":
            self.assertIn(next_top.printed_name, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_native_hand_choices_publicly_reveal_only_the_selected_card(self):
        for choose_creature in (False, True):
            with self.subTest(choose_creature=choose_creature):
                game, source, first, second = self.scene(40105072 + choose_creature)
                spell = self.add(game.engine, "Humble", zone="hand", ref="eladamri-hand-noncreature")
                creature = self.add(game.engine, "Elvish Visionary", zone="hand", ref="eladamri-hand-creature")
                top = self.add_top(game, "Forest", "eladamri-visionary-draw")
                rival = self.add(game.engine, "Thought Scour", seat="B", zone="hand", ref="eladamri-rival-card")
                self.prepare(game, mana={"G": 1})
                self.checkpoint(game)
                self.pay(game, source, first, second)
                options = self.offer(game)
                self.assertTrue({"top", "hand:" + spell.ref, "hand:" + creature.ref} <= options.keys())
                self.assertNotIn("hand:" + rival.ref, options)
                self.reject(game, "A", action_id="choose", choice="decline")
                self.reject(game, "A", action_id="choose", choice="hand:" + rival.ref)
                self.assert_hidden(game, spell)
                self.assert_hidden(game, creature)
                self.assert_hidden(game, top)
                pick, unchosen = (creature, spell) if choose_creature else (spell, creature)
                game = self.replay(game, load=True)
                self.act(game, "A", action_id="choose", choice="hand:" + pick.ref)
                for seat in "ABCD":
                    self.assertIn(pick.printed_name, json.dumps(game.packet("pilot:" + seat, full=True)))
                if choose_creature:
                    self.assertEqual("battlefield", game.state.cards[pick.object_id].zone)
                    trigger, = game.state.stack
                    self.assertEqual(("triggered_ability", pick.object_id), (trigger.kind, trigger.source_object_id))
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[top.object_id].zone)
                else:
                    self.assertEqual("hand", game.state.cards[pick.object_id].zone)
                    self.assertFalse(game.state.stack)
                    self.assertEqual([top.ref], self.known_top(game, "A"))
                self.assert_hidden(game, unchosen)
                self.assert_hidden(game, top)
                self.replay(game, load=True)

    def test_native_cost_controller_turn_and_static_top_cast(self):
        game, source, first, second = self.scene(40105074)
        rival = self.add(game.engine, "Grizzly Bears", seat="B", ref="eladamri-rival-creature")
        own_land = self.add(game.engine, "Forest", ref="eladamri-not-a-creature")
        follow = self.add_top(game, "Dryad Arbor", "eladamri-land-top")
        castable = self.add_top(game, "Grizzly Bears", "eladamri-creature-top")
        self.prepare(game, mana={"G": 2, "C": 1})
        self.checkpoint(game)
        self.assertEqual([castable.ref], self.known_top(game, "A"))
        self.reject(game, "B", action_id="cast:" + castable.ref, pay="auto")
        self.cast(game, "A", castable)
        self.assertEqual("spell", game.state.stack[-1].kind)
        self.assertEqual([follow.ref], self.known_top(game, "A"))
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        self.assertFalse(any(follow.ref in key for key in self.actions(game, "A") if key.startswith(("cast:", "play:"))))
        self.reject(game, "A", action_id="cast:" + follow.ref, pay="auto")
        self.reject(game, "A", action_id="land:" + follow.ref)

        self.until(game, lambda session: session.state.active_player == "A" and session.state.step == "beginning_combat"
                   and session.state.priority_player == "A")
        self.assertEqual([follow.ref], self.known_top(game, "A"))
        self.act(game, "A", action_id="activate:" + own_land.ref + ":intrinsic_forest")
        actions = self.actions(game, "A")
        action_id, = (key for key in actions if key.startswith(f"activate:{source.ref}:"))
        self.assertEqual({"G": 1}, actions[action_id]["cost_summary"]["m"])
        for refs in ((first.ref,), (first.ref, first.ref), (source.ref, first.ref),
                     (first.ref, rival.ref), (first.ref, own_land.ref)):
            self.reject(game, "A", action_id=action_id, cost_cards=list(refs), pay="auto")
        self.reject(game, "B", action_id=action_id, cost_cards=[first.ref, second.ref], pay="auto")
        self.pay(game, source, first, second)
        self.offer(game)
        self.act(game, "A", action_id="choose", choice="top")
        self.replay(game, load=True)

        off, source, first, second = self.scene(40105075)
        self.prepare(off, mana={"G": 1})
        off.engine.permissions.invalidate_current()
        off.state.pending_decision = None
        off.state.active_player = "B"
        off.engine._grant_priority("A")
        off.engine.pump()
        self.checkpoint(off)
        self.assertNotIn(action_id, self.actions(off, "A"))
        self.reject(off, "A", action_id=action_id, cost_cards=[first.ref, second.ref], pay="auto")
        self.replay(off, load=True)

    def test_native_top_adventure_offer_and_empty_or_noncreature_reveal(self):
        game, source, _, _ = self.scene(40105077)
        adventurer = self.add_top(game, "Ondu Knotmaster // Throw a Line", "eladamri-adventure-top")
        self.prepare(game, mana={"W": 4, "B": 4, "C": 4})
        self.checkpoint(game)
        self.assertIn(adventurer.ref, self.known_top(game, "A"))
        rows = [row for row in self.actions(game, "A").values() if row.get("card") == adventurer.ref]
        self.assertTrue(rows)
        self.assertNotIn("Throw a Line", {row.get("face") for row in rows})
        self.reject(game, "A", action_id=rows[0]["id"], face="Throw a Line", pay="auto")
        self.replay(game, load=True)

        for with_top in (False, True):
            with self.subTest(with_top=with_top):
                game, source, first, second = self.scene(40105078 + with_top)
                available = game.state.players["A"].zones
                for object_id in tuple(available["hand"]) + tuple(available["library"]):
                    game.engine.move_card(object_id, "graveyard", log=False, semantic_events=False)
                top = self.add_top(game, "Forest", "eladamri-revealed-noncreature") if with_top else None
                self.prepare(game, mana={"G": 1})
                self.checkpoint(game)
                self.pay(game, source, first, second)
                if with_top:
                    self.assertEqual({"top"}, self.offer(game).keys())
                    self.assert_hidden(game, top)
                    game = self.replay(game, load=True)
                    self.act(game, "A", action_id="choose", choice="top")
                    self.assertEqual("library", game.state.cards[top.object_id].zone)
                    for seat in "ABCD":
                        self.assertIn("Forest", json.dumps(game.packet("pilot:" + seat, full=True)))
                else:
                    self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_original_price_timing_and_result_are_independently_required(self):
        game, source, _, _ = self.scene(40105076)
        record = self.db.by_oracle_id(source.oracle_id)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        originals = [node for node in ir.faces[0].nodes if node.exact]
        self.assertEqual(3, len(originals))
        activation, = (node for node in originals if CAPABILITY in node.capability_dependencies)
        self.assertEqual(activation.text, record.oracle_text[activation.span.start:activation.span.end])
        self.assertEqual({FIELD, "op", "player"}, set(activation.effects[0]))
        for before, after in (
            ("Tap two untapped", "Tap one untapped"),
            ("during your turn", "as a sorcery"),
            ("from your hand or the top card", "from your hand and the top card"),
            ("creature card this way", "nonland card this way"),
        ):
            mutant = replace(record, oracle_text=record.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_oracle_card(mutant, **opts).status)
        with patch("quorune.compiler.hand_or_top_reveal_activation.exact_reveal_activation", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **opts).status)

        program, = [row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if CAPABILITY in row.capability_dependencies]
        self.assertEqual((CAPABILITY,), reveal_program_dependencies(program))
        for changed in (
            replace(program, cost_schema={**program.cost_schema, "choices": ()}),
            replace(program, effects=({**program.effects[0], FIELD: {"schema_version": True}},)),
            replace(program, active_zone="hand"),
        ):
            with self.assertRaises(ValueError):
                reveal_program_dependencies(changed)
        retained = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        mutated = replace(program, capability_dependencies=retained,
                          capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            mutated, capability_registry=self.registry, profile="commander_review",
        )["strict"])
