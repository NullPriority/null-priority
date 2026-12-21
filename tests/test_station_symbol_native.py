"""Original Station cards cross thresholds through real Station activations."""
from pathlib import Path
import tempfile
import unittest
import station_symbol_fixture as station_fixtures
from common import ROOT
import optional_result_followup_fixture as actions
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.station import station_cost_choice
from scripts.build_test_database import build_fixture_database


class StationSymbolNativeTests(station_fixtures.StationSymbolFixture, unittest.TestCase):

    def test_dawnsire_crosses_attack_threshold_and_allows_zero_or_one_recipient(self):
        for outcome in ("below", "skip", "damage"):
            with self.subTest(outcome=outcome):
                game = self.session(721661300 + len(outcome))
                source = self.add(game.engine, "Dawnsire, Sunstar Dreadnought")
                worker_name = "Llanowar Elves" if outcome == "below" else "Grizzly Bears"
                worker = self.add(game.engine, worker_name, ref="dawnsire-station-worker")
                first = self.add(game.engine, "Grizzly Bears", ref="dawnsire-first-attacker")
                second = self.add(game.engine, "Grizzly Bears", ref="dawnsire-second-attacker")
                victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="dawnsire-recipient")
                artifact = self.add(game.engine, "Ornithopter", seat="C", ref="dawnsire-unrelated-creature")
                source.counters["charge"] = 8
                self.assert_closed(game, source)
                self.ready(game, {})
                self.station(game, source, worker)
                spacecraft = game.state.cards[source.object_id]
                self.assertEqual(9 if outcome == "below" else 10, spacecraft.counters["charge"])
                self.assertNotIn("creature", game.engine._effective_card_data(spacecraft)["type_line"].casefold())
                self.attack(game, [(first, "B"), (second, "C")])
                if outcome == "below":
                    self.assertEqual(0, self.trigger_count(game, source))
                    self.assertNotEqual("semantic.target", game.state.pending_decision.kind)
                else:
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    before = authoritative_state_hash(game.state)
                    for invalid in (["B"], [victim.ref, artifact.ref]):
                        rejected = game.act("pilot:A", {"action_id": "choose", "targets": invalid})
                        self.assertFalse(rejected.ok, rejected.summary)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    self.choose(game, targets=[victim.ref] if outcome == "damage" else [])
                    self.assertEqual(1, self.trigger_count(game, source))
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if outcome == "damage" else "battlefield",
                                 game.state.cards[victim.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
                self.assertEqual([100] if outcome == "damage" else [],
                                 [event.details["amount"] for event in game.state.events if event.code == "effect.damage"])
                self.replay(game, load=True)

    def test_dawnsire_exact_optional_targets_exclude_players_and_unbounded_counts(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.damage_capability_shapes import optional_creature_or_planeswalker_damage_schema

        source = self.db.lookup("Dawnsire, Sunstar Dreadnought", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for face in ir.faces for node in face.nodes if node.event == "creature.attacks")
        self.assertEqual(optional_creature_or_planeswalker_damage_schema(), trigger.target_schema)
        self.assertEqual(({"op": "damage", "source": "$source", "target": "$target.0", "amount": 100},),
                         tuple(trigger.effects))
        for edit in ("up to two target creatures or planeswalkers", "up to one target player or planeswalker"):
            with self.subTest(edit=edit):
                changed = replace(source, oracle_text=source.oracle_text.replace(
                    "up to one target creature or planeswalker", edit,
                ))
                self.assertNotEqual("exact", compile_oracle_card(changed, **profile).status)

    def test_actual_lumen_cumulative_anthem_animation_counter_loss_and_pending_replay(self):
        s = self.session(721661100)
        source = self.add(s.engine, 'Lumen-Class Frigate', zone='hand')
        first = self.add(s.engine, 'Llanowar Elves', ref='first-charge-worker')
        second = self.add(s.engine, 'Llanowar Elves', ref='second-charge-worker')
        dragon = self.add(s.engine, 'Shivan Dragon')
        bear = self.add(s.engine, 'Grizzly Bears')
        thopter = self.add(s.engine, 'Ornithopter')
        clear = self.add(s.engine, 'Vampire Hexmage')
        self.assert_closed(s, source)
        self.assert_closed(s, clear)
        self.ready(s, {'C': 1, 'W': 1})
        self.assertIsNone(s.engine._effective_card_data(source)['power'])
        self.cast(s, 'A', source)
        self.settle(s)
        self.assertNotIn('creature', str(s.engine._effective_card_data(source)['type_line']).casefold())
        self.assertIsNone(s.engine._effective_card_data(source)['power'])
        self.assertEqual(2, s.engine._numeric_stat(bear.object_id, 'power'))
        self.station(s, source, first)
        self.assertEqual(1, s.state.cards[source.object_id].counters['charge'])
        self.assertEqual(2, s.engine._numeric_stat(bear.object_id, 'power'))
        self.station(s, source, second)
        self.assertEqual(2, s.state.cards[source.object_id].counters['charge'])
        self.assertEqual(3, s.engine._numeric_stat(bear.object_id, 'power'))
        self.station(s, source, dragon)
        self.assertEqual(8, s.state.cards[source.object_id].counters['charge'])
        self.station(s, source, bear)
        self.assertEqual(11, s.state.cards[source.object_id].counters['charge'])
        self.assertNotIn('flying', s.engine._combat_keywords(s.state.cards[source.object_id]))
        self.assertIsNone(s.engine._effective_card_data(source)['power'])
        self.station(s, source, thopter, pending=True)
        s = self.replay(s, load=True)
        self.assertEqual(11, s.state.cards[source.object_id].counters['charge'])
        self.settle(s)
        self.assertEqual(12, s.state.cards[source.object_id].counters['charge'])
        data = s.engine._effective_card_data(s.state.cards[source.object_id])
        self.assertIn('artifact', data['type_line'].casefold())
        self.assertIn('creature', data['type_line'].casefold())
        self.assertIn('spacecraft', data['type_line'].casefold())
        self.assertEqual((3, 5), tuple(s.engine._numeric_stat(source.object_id, stat) for stat in ('power', 'toughness')))
        self.assertTrue({'flying', 'lifelink'} <= s.engine._combat_keywords(s.state.cards[source.object_id]))
        self.assertEqual(3, s.engine._numeric_stat(bear.object_id, 'power'))
        self.activate(s, 'A', clear, [source.ref])
        self.settle(s)
        self.assertEqual({}, s.state.cards[source.object_id].counters)
        self.assertNotIn('creature', s.engine._effective_card_data(s.state.cards[source.object_id])['type_line'].casefold())
        self.assertIsNone(s.engine._effective_card_data(s.state.cards[source.object_id])['power'])
        self.assertNotIn('flying', s.engine._combat_keywords(s.state.cards[source.object_id]))
        self.assertEqual(2, s.engine._numeric_stat(bear.object_id, 'power'))
        self.private(s)
        self.replay(s, load=True)

    def test_actual_sawship_attack_legality_changes_at_exact_station_threshold_on_cast_turn(self):
        for count in (2, 3):
            with self.subTest(charge=count):
                s = self.session(721661200 + count)
                source = self.add(s.engine, 'Galvanizing Sawship', zone='hand')
                worker = self.add(s.engine, 'Grizzly Bears' if count == 2 else 'Centaur Courser')
                other = self.add(s.engine, 'Grizzly Bears', ref='independent-combat-attacker')
                other.acquired_control_turn_count = -1
                self.assert_closed(s, source)
                self.ready(s, {'C': 5, 'R': 1})
                self.cast(s, 'A', source)
                self.settle(s)
                self.station(s, source, worker)
                self.assertEqual(count, s.state.cards[source.object_id].counters['charge'])
                self.assertEqual(count == 3, 'flying' in s.engine._combat_keywords(s.state.cards[source.object_id]))
                self.assertEqual(count == 3, 'haste' in s.engine._combat_keywords(s.state.cards[source.object_id]))
                self.until(s, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == 'combat.attackers')
                if count == 2:
                    before = authoritative_state_hash(s.state)
                    self.assertFalse(s.act('pilot:A', {'action_id': 'attack', 'attackers': {source.ref: 'B'}}).ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
                    self.attack(s, [])
                else:
                    self.attack(s, [(source, 'B')])
                    self.until(s, lambda s: s.state.players['B'].life == 34)
                    self.assertEqual((6, 5), tuple(s.engine._numeric_stat(source.object_id, stat) for stat in ('power', 'toughness')))
                self.private(s)
                self.replay(s, load=True)

class SpacecraftFlightTests(station_fixtures.StationSymbolFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "spacecraft.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/spacecraft-flight-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Flight", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99)
        ], ["Isamaru, Hound of Konda"])

    def _reject(self, game, targets):
        before = authoritative_state_hash(game.state)
        response = game.act("pilot:A", {"action_id": "choose", "targets": targets})
        self.assertFalse(response.ok, response.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _flying(self, game, card):
        return "flying" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def test_battle_cruiser_entry_and_attack_grant_to_controlled_klingons_or_warriors(self):
        for enter in (True, False):
            with self.subTest(enter=enter):
                game = self.session(121224 + enter)
                game.state.config.semantic_policy = "trusted_only"
                ship = self.add(game.engine, "K't'inga-Class Battle Cruiser",
                                zone="hand" if enter else "battlefield", ref="cruiser")
                pilot = self.add(game.engine, "Warship Flight Crew", ref="pilot")
                warrior = self.add(game.engine, "Oreskos Swiftclaw", ref="warrior")
                enemy = self.add(game.engine, "Oreskos Swiftclaw", seat="B", ref="enemy")
                worker = self.add(game.engine, "Colossal Dreadmaw", ref="worker")
                self.assert_closed(game, ship)
                self.prepare(game, mana={"C": 3} if enter else {})
                self.checkpoint(game)
                if enter:
                    self.cast(game, "A", ship)
                    self.assertEqual("semantic.target", self.resolve(game).kind)
                else:
                    self.animate(game, ship, [worker], 4, (5, 5))
                    self.attack(game, [(ship, "B")])
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                for invalid in ([], [enemy.ref], [worker.ref], [pilot.ref, pilot.ref],
                                [pilot.ref, warrior.ref, enemy.ref]):
                    self._reject(game, invalid)
                game = self.replay(game, load=True)
                targets = [pilot.ref, warrior.ref] if enter else [warrior.ref]
                self.choose(game, targets=targets)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(enter, self._flying(game, pilot))
                self.assertTrue(self._flying(game, warrior))
                self.assertFalse(self._flying(game, enemy))
                self.finish_turn(game)
                self.assertFalse(self._flying(game, warrior))
                self.replay(game)

    def test_galileo_landfall_and_seven_attacking_creatures(self):
        game = self.session(121230)
        game.state.config.semantic_policy = "trusted_only"
        ship = self.add(game.engine, "Shuttlecraft Galileo", ref="galileo")
        worker = self.add(game.engine, "Colossal Dreadmaw", ref="worker")
        land = self.add(game.engine, "Plains", zone="hand", ref="land")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="removal")
        self.add(game.engine, "Island", seat="B", ref="island")
        crew = [self.add(game.engine, "Grizzly Bears", ref=f"bear-{i}") for i in range(8)]
        self.assert_closed(game, ship)
        self.prepare(game)
        self.checkpoint(game)
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        play = next(r for r in legal if r["action"] == "play_land" and land.ref in r["id"])
        response = game.act("pilot:A", {"action_id": play["id"]})
        self.assertTrue(response.ok, response.summary)
        self.assertIsNone(self.resolve(game))
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(1, len(tokens))
        self.assertIn("Officer", game.engine._effective_card_data(tokens[0])["type_line"])
        self.animate(game, ship, [worker], 6, (3, 3))
        self.attack(game, [(c, "B") for c in [ship, *crew]])
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        for invalid in ([worker.ref], [c.ref for c in crew], [crew[0].ref] * 2):
            self._reject(game, invalid)
        skipped = self.replay(game, load=True)
        self.choose(skipped, targets=[])
        self.assertIsNone(self.resolve(skipped))
        self.assertFalse(any(self._flying(skipped, c) for c in crew))
        self.replay(skipped)
        self.choose(game, targets=[c.ref for c in crew[:7]])
        partial = self.replay(game, load=True)
        self.priority(partial, "B")
        legal = partial.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana = next(r for r in legal if r.get("source") == "island" and r.get("mana_ability"))
        paid = partial.act("pilot:B", {"action_id": mana["id"], "mana_output": {"U": 1}})
        self.assertTrue(paid.ok, paid.summary)
        response = partial.act("pilot:B", {"action_id": "cast:" + removal.ref,
                                          "targets": [crew[0].ref], "pay": "auto"})
        self.assertTrue(response.ok, response.summary)
        self.assertIsNone(self.resolve(partial))
        self.assertEqual("hand", partial.state.cards[crew[0].object_id].zone)
        self.assertTrue(all(self._flying(partial, c) for c in crew[1:7]))
        self.assertFalse(self._flying(partial, crew[7]))
        self.replay(partial)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(self._flying(game, c) for c in crew[:7]))
        self.assertFalse(self._flying(game, crew[7]))
        self.replay(game)
