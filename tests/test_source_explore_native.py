"""Actual source-bound combat Explore and current/LKI controller behavior."""
import json
import unittest
import source_explore_fixture as fixtures
import scenario_protocol_fixture as scenario
from inherited_composition_fixture import SelectedCatalogFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class SourceExploreNativeTests(fixtures.SourceExploreFixture, SelectedCatalogFixture, unittest.TestCase):
    def test_ordered_entry_explores_read_the_live_top_and_complete_before_priority(self):
        self.use_selected_catalog()
        for index, (mode, first, second, counters) in enumerate((
            ("keep", "Sol Ring", "Forest", 2),
            ("mill", "Sol Ring", "Forest", 1),
            ("replace_top", "Sol Ring", "Grizzly Bears", 2),
            ("land", "Forest", "Sol Ring", 1),
            ("empty", None, None, 2),
            ("depart", "Sol Ring", "Forest", 0),
            ("noncreature", "Sol Ring", "Forest", 1),
        )):
            with self.subTest(mode=mode):
                game = self.session(613658160 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Jadelight Ranger", zone="hand")
                self.assert_closed(game, source)
                self.empty_library(game)
                if first:
                    hidden = self.add(game.engine, "Divination", zone="library", ref="unseen-third-card")
                    below = self.add(game.engine, second, zone="library", ref="second-explore-card")
                    top = self.add(game.engine, first, zone="library", ref="first-explore-card")
                removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"U": 1})
                if mode in ("depart", "noncreature"):
                    watcher = self.add(game.engine, "Wildgrowth Walker")
                    self.assert_closed(game, watcher)
                if mode == "noncreature":
                    self.add(game.engine, "Vedalken Orrery", seat="B")
                    song = self.add(game.engine, "Song of the Dryads", seat="B", zone="hand")
                    game.state.players["B"].mana_pool.update({"G": 1, "C": 2})
                self.ready(game, {"G": 2, "C": 1})
                self.cast(game, "A", source)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual(0, self.trigger_count(game, source))
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual(1, len(game.state.stack))
                item, = game.state.stack
                self.assertEqual(("A", source.object_id, []), (item.controller, item.source_object_id, item.targets))
                bound = game.engine.semantics.get(item.semantic_key)
                self.assertIn("keyword_action.explore.ordered_source_pair", bound.capability_dependencies)
                self.assertEqual(2, len(bound.effects))
                incarnation = game.state.cards[source.object_id].logical_object_id
                if mode in ("depart", "noncreature"):
                    self.cast_for(game, "B", removal if mode == "depart" else song, [source.ref])
                    self.resolve_top(game)
                    current = game.state.cards[source.object_id]
                    if mode == "depart":
                        self.assertEqual("hand", current.zone)
                        self.assertNotEqual(incarnation, current.logical_object_id)
                    else:
                        self.assertNotIn("creature", game.engine._type_parts(
                            game.engine._effective_card_data(current)["type_line"])[0])
                self.assertFalse(any(e.code == "explore.complete" for e in game.state.events))
                game = self.replay(game, load=True)
                decision = self.resolve(game)
                if first:
                    self.assertEqual("semantic.choice", decision.kind)
                    revealed = below if mode == "land" else top
                    self.assertEqual(int(mode != "depart"), game.state.cards[source.object_id].counters.get("+1/+1", 0))
                    self.assertEqual(int(mode == "land"), sum(e.code == "explore.complete" for e in game.state.events))
                    for seat in "BCD":
                        packet = json.dumps(game.packet("pilot:" + seat, full=True))
                        self.assertIn(revealed.ref, packet)
                        self.assertNotIn(hidden.ref, packet)
                        self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                        if mode != "land":
                            self.assertNotIn(below.ref, packet)
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:B",
                        {"action_id": "cast:" + removal.ref, "targets": [source.ref], "pay": "auto"})
                    if mode in ("keep", "replace_top"):
                        game = self.explore_choice(game, "A", "top" if mode == "keep" else "graveyard")
                        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                        self.assertEqual(["A"], game.state.pending_decision.actors)
                        self.private(game)
                        self.assertEqual(1, sum(e.code == "explore.complete" for e in game.state.events))
                        if mode == "replace_top":
                            self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
                            revealed = below
                        self.assertEqual(revealed.object_id, game.state.players["A"].zones["library"][-1])
                        for seat in "BCD":
                            packet = json.dumps(game.packet("pilot:" + seat, full=True))
                            self.assertIn(revealed.ref, packet)
                            self.assertNotIn(hidden.ref, packet)
                        self.assertEqual(2, game.state.cards[source.object_id].counters["+1/+1"])
                    game = self.explore_choice(game, "A", "graveyard")
                else:
                    self.assertIsNone(decision)
                if game.state.pending_decision.kind == "trigger.order":
                    choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": "order", "triggers": [c["id"] for c in choices]})
                self.assertIsNone(self.resolve(game))
                completed = [e.details for e in game.state.events if e.code == "explore.complete"]
                self.assertEqual([(source.ref, incarnation, "A")] * 2, [
                    (e["explorer"], e["explorer_logical_object_id"], e["player"]) for e in completed])
                self.assertEqual(counters, game.state.cards[source.object_id].counters.get("+1/+1", 0))
                if first:
                    self.assertEqual([top.ref, top.ref if mode == "keep" else below.ref],
                                     [e["revealed_card"] for e in completed])
                    self.assertEqual("graveyard", game.state.cards[revealed.object_id].zone)
                    if mode == "replace_top":
                        self.assertEqual([top.object_id, below.object_id], game.state.players["A"].zones["graveyard"][-2:])
                    else:
                        land = top if mode == "land" else below
                        self.assertEqual("library" if mode == "keep" else "hand", game.state.cards[land.object_id].zone)
                    for seat in "BCD":
                        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                if mode in ("depart", "noncreature"):
                    triggers = 2 if mode == "depart" else 0
                    self.assertEqual(triggers, game.state.cards[watcher.object_id].counters.get("+1/+1", 0))
                    self.assertEqual(40 + 3 * triggers, game.state.players["A"].life)
                self.private(game)
                self.replay(game, load=True)

    def test_actual_vanguard_combat_explores_land_nonland_and_empty_library(self):
        for scene in ('land', 'nonland', 'empty'):
            with self.subTest(scene=scene):
                s = self.session(613658100 + len(scene))
                source = self.add(s.engine, "Emperor's Vanguard", zone='hand')
                self.add(s.engine, 'Fervor')
                self.empty_library(s)
                hidden = self.add(s.engine, 'Divination', zone='library', ref='explore-hidden-library') if scene != 'empty' else None
                top = self.add(s.engine, 'Forest' if scene == 'land' else 'Sol Ring', zone='library', ref='explore-revealed-top') if scene != 'empty' else None
                self.assert_closed(s, source)
                self.ready(s, {'C': 3, 'G': 1})
                self.cast(s, 'A', source)
                self.settle(s)
                hand = len(s.state.players['A'].zones['hand'])
                life = s.state.players['B'].life
                self.attack(s, [(source, 'B')])
                self.until(s, lambda s: self.trigger_count(s, source) == 1)
                self.assertEqual(life - 4, s.state.players['B'].life)
                decision = self.resolve(s)
                if scene == 'nonland':
                    self.assertEqual('semantic.choice', decision.kind)
                    self.assertEqual(1, s.state.cards[source.object_id].counters.get('+1/+1', 0))
                    for seat in 'BCD':
                        packet = json.dumps(s.packet('pilot:' + seat, full=True))
                        self.assertIn(top.ref, packet)
                        self.assertNotIn(hidden.ref, packet)
                    s = self.explore_choice(s, 'A', 'graveyard')
                else:
                    self.assertIsNone(decision)
                self.settle(s)
                self.assertEqual(0 if scene == 'land' else 1, s.state.cards[source.object_id].counters.get('+1/+1', 0))
                self.assertEqual(hand + (scene == 'land'), len(s.state.players['A'].zones['hand']))
                if top is not None:
                    self.assertEqual('hand' if scene == 'land' else 'graveyard', s.state.cards[top.object_id].zone)
                self.assertEqual(1, sum(e.code == 'explore.complete' for e in s.state.events))
                self.private(s)
                self.replay(s, load=True)

    def test_actual_jenny_double_strike_creates_two_separate_explores_and_first_counter_changes_later_damage(self):
        s = self.session(613658120)
        source = self.add(s.engine, 'Jenny, Generated Anomaly', zone='hand')
        self.add(s.engine, 'Fervor')
        top = self.add(s.engine, 'Sol Ring', zone='library', ref='jenny-revealed-top')
        self.assert_closed(s, source)
        self.ready(s, {'C': 2, 'R': 1, 'W': 1})
        self.cast(s, 'A', source)
        self.settle(s)
        life = s.state.players['B'].life
        self.attack(s, [(source, 'B')])
        self.until(s, lambda s: self.trigger_count(s, source) == 1)
        self.assertEqual(life - 2, s.state.players['B'].life)
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        self.assertEqual(1, s.state.cards[source.object_id].counters.get('+1/+1'))
        s = self.explore_choice(s, 'A', 'top')
        self.settle(s)
        self.assertEqual(1, sum(e.code == 'explore.complete' for e in s.state.events))
        self.until(s, lambda s: self.trigger_count(s, source) == 1)
        self.assertEqual(life - 5, s.state.players['B'].life)
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        self.assertEqual(2, s.state.cards[source.object_id].counters.get('+1/+1'))
        s = self.explore_choice(s, 'A', 'graveyard')
        self.settle(s)
        self.assertEqual('graveyard', s.state.cards[top.object_id].zone)
        self.assertEqual((4, 5), tuple(s.engine._numeric_stat(source.object_id, k) for k in ('power', 'toughness')))
        self.assertEqual(2, sum(e.code == 'explore.complete' for e in s.state.events))
        self.replay(s, load=True)

    def test_actual_vanguard_uses_current_or_departure_controller_and_never_counters_returned_incarnation(self):
        for scene in ('current', 'departed', 'returned'):
            with self.subTest(scene=scene):
                s = self.session(613658140 + len(scene))
                source = self.add(s.engine, "Emperor's Vanguard", zone='hand')
                theft = self.add(s.engine, 'Act of Treason', seat='B', zone='hand')
                bounce = self.add(s.engine, 'Unsummon', zone='hand')
                self.add(s.engine, 'Fervor')
                self.add(s.engine, 'Vedalken Orrery', ref='explore-A-orrery')
                self.add(s.engine, 'Vedalken Orrery', seat='B', ref='explore-B-orrery')
                for i in range(3):
                    self.add(s.engine, 'Mountain', seat='B', ref='explore-B-mana-' + str(i))
                for i in range(4):
                    self.add(s.engine, 'Forest', ref='explore-recast-mana-' + str(i))
                self.add(s.engine, 'Island')
                top = self.add(s.engine, 'Sol Ring', seat='B', zone='library', ref='explore-B-revealed-top')
                private = self.add(s.engine, 'Divination', seat='B', zone='hand', ref='explore-B-private-hand')
                self.assert_closed(s, source)
                self.assert_closed(s, theft)
                self.ready(s, {'C': 3, 'G': 1})
                self.cast(s, 'A', source)
                self.settle(s)
                self.attack(s, [(source, 'B')])
                self.until(s, lambda s: self.trigger_count(s, source) == 1)
                old_identity = s.state.cards[source.object_id].logical_object_id
                self.cast(s, 'B', theft, [source.ref])
                self.resolve_top(s)
                self.assertEqual('B', s.state.cards[source.object_id].controller)
                if scene != 'current':
                    self.cast(s, 'A', bounce, [source.ref])
                    self.resolve_top(s)
                    self.assertEqual('hand', s.state.cards[source.object_id].zone)
                    if scene == 'returned':
                        self.cast(s, 'A', source)
                        self.resolve_top(s)
                        self.assertNotEqual(old_identity, s.state.cards[source.object_id].logical_object_id)
                self.assertEqual('semantic.choice', self.resolve(s).kind)
                self.assertEqual(['B'], s.state.pending_decision.actors)
                self.assertEqual(1 if scene == 'current' else 0, s.state.cards[source.object_id].counters.get('+1/+1', 0))
                for seat in 'ACD':
                    self.assertNotIn(private.ref, json.dumps(s.packet('pilot:' + seat, full=True)))
                s = self.explore_choice(s, 'B', 'graveyard')
                self.settle(s)
                self.assertEqual('graveyard', s.state.cards[top.object_id].zone)
                self.assertEqual(1, sum(e.code == 'explore.complete' for e in s.state.events))
                self.replay(s, load=True)
