"""Native ordered rewards from a retained combat-damaged player."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_damaged_player_metrics import CAPABILITY, OBSERVATION, DamagedPlayerMetrics
from scripts.build_test_database import build_fixture_database


ANGELS = "Battle Angels of Tyr"


class CombatDamagedPlayerMetricsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "combat-damaged-player-metrics.sqlite3"
        fixture = path.with_suffix(".json")
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{
            "oracle_id": "4c2c8cc6-bb90-468a-867b-db56f4eb7e59", "name": "Planet Killer",
            "type_line": "Artifact Creature â€” Construct", "power": "9", "toughness": "9",
            "mana_cost": "{8}", "cmc": 8, "colors": [], "color_identity": [], "layout": "normal",
            "keywords": ["Flying", "Indestructible"], "legalities": {"commander": "legal"},
            "oracle_text": "Flying, indestructible\nThis creature attacks each combat if able.\n"
                           "Whenever this creature deals combat damage to a player, put a +1/+1 counter "
                           "on it for each land that player controls.",
        }]}), encoding="utf8")
        build_fixture_database([ROOT / "tests/fixtures/combat-damaged-player-metric-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Actual damaged-player comparisons", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 35),
        ], [commander])

    def source(self, game, *, zone="battlefield"):
        source = self.add(game.engine, ANGELS, zone=zone)
        if zone == "battlefield":
            source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        return source

    def hands(self, game, seat):
        return {game.state.cards[identity].ref for identity in game.state.players[seat].zones["hand"]}

    def treasure_count(self, game):
        return sum(card.is_token and card.printed_name == "Treasure Token" and card.zone == "battlefield"
                   and card.controller == "A" for card in game.state.cards.values())

    def sample(self, game):
        return len(self.hands(game, "A")), self.treasure_count(game), game.state.players["A"].life

    def delta(self, before, after):
        return tuple(new - old for old, new in zip(before, after, strict=True))

    def start(self, game, *, mana=None):
        self.prepare(game, mana=mana or {})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)

    def add_lands(self, game, seat, count, name="Plains"):
        for number in range(count):
            self.add(game.engine, name, seat=seat, ref=f"{seat}-test-land-{number}")

    def choose_myriad(self, game, seats):
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        selection = {"action_id": "choose", "attacking": {
            f"myriad:{seat}": "create" if seat in seats else "decline" for seat in "CD"
        }}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", selection).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", selection)
        self.assertTrue(result.ok, result.summary)
        if seats:
            result = game.act("pilot:A", {"action_id": "choose", "attacking": {
                f"myriad:{seat}:0": seat for seat in seats
            }})
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def assert_private(self, game, before):
        drawn, = self.hands(game, "A") - before
        self.assertIn(drawn, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(drawn, json.dumps(game.packet(principal, full=True)))

    def test_actual_myriad_copies_keep_separate_damage_subjects_and_ordered_rewards(self):
        game = self.session(510_116_001)
        source = self.source(game, zone="hand")
        haste = self.add(game.engine, "Fervor")
        self.assert_closed(game, haste)
        study = self.add(game.engine, "Quick Study", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="C", zone="hand", ref="tied-private-card")
        self.add_lands(game, "B", 3, name="Island")
        self.add_lands(game, "C", 5)
        self.add_lands(game, "D", 2)
        game.state.players["B"].life = 55
        self.start(game, mana={"W": 2, "C": 2})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, [(source, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.choose_myriad(game, "CD")
        copies = [card for card in game.state.cards.values() if card.is_token and card.oracle_id == source.oracle_id]
        self.assertEqual({"C", "D"}, {card.attacking for card in copies})
        self.assertEqual(2, len(copies))
        self.assertTrue(all(card.tapped and "flying" in game.engine._combat_keywords(card) for card in copies))
        self.assertFalse(game.state.stack)
        self.until(game, lambda current: current.state.pending_decision.kind == "trigger.order")
        order = game.state.pending_decision.payload_by_actor["A"]["triggers"]
        result = game.act("pilot:A", {"action_id": "order", "triggers": [entry["id"] for entry in order]})
        self.assertTrue(result.ok, result.summary)
        subjects = {item.source_object_id: item.context[OBSERVATION]["player"] for item in game.state.stack}
        self.assertEqual("B", subjects[source.object_id])
        self.assertEqual({card.object_id: card.attacking for card in copies},
                         {key: seat for key, seat in subjects.items() if key != source.object_id})
        self.assertEqual(len(self.hands(game, "B")), len(self.hands(game, "C")))
        self.cast_for(game, "B", study)
        self.resolve_top(game)
        self.assertGreater(len(self.hands(game, "B")), len(self.hands(game, "C")))
        private_before = self.hands(game, "A")
        game = self.replay(game, load=True)
        expected = {"B": (1, 0, 3), "C": (0, 1, 0), "D": (0, 0, 0)}
        while game.state.stack:
            player = game.state.stack[-1].context[OBSERVATION]["player"]
            before = self.sample(game)
            self.resolve_top(game)
            self.assertEqual(expected.pop(player), self.delta(before, self.sample(game)), player)
        self.assertFalse(expected)
        self.assert_private(game, private_before)
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertTrue(all(game.state.cards[card.object_id].zone == "outside" for card in copies))
        self.replay(game, load=True)

    def test_planet_killer_forced_combat_and_damaged_player_lands(self):
        from quorune.preflight import semantic_preflight

        report = semantic_preflight(self.db, DeckDefinition("Damage", [DeckEntry("Planet Killer", 1)], []))
        self.assertEqual(1, report["fully_playable_cards"], report["cards"])
        row, = report["cards"]
        self.assertTrue(report["card_rules_ready"], report["strict_binding_blockers"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertEqual("exact", row["oracle_ir"]["status"])
        self.assertEqual(0, row["oracle_ir"]["material_residual_count"])
        blockers = report["strict_binding_blockers"]
        if blockers:
            self.assertEqual(["format_profile:capability_inventory_incomplete:commander_review"], blockers)
            self.assertFalse(report["trusted_only_ready"])
        for count, life in ((0, 40), (2, 40), (3, 9)):
            with self.subTest(lands=count, life=life):
                game = self.session(510_116_020 + count)
                source = self.add(game.engine, "Planet Killer", zone="hand")
                self.assert_closed(game, source)
                self.add(game.engine, "Fervor")
                self.add_lands(game, "B", count)
                self.add_lands(game, "C", 5)
                self.add(game.engine, "Island", seat="B", zone="hand", ref="hidden-land")
                game.state.players["B"].life = life
                self.start(game, mana={"C": 8})
                self.cast(game, "A", source)
                self.assertIsNone(self.resolve(game))
                source = game.state.cards[source.object_id]
                self.assertTrue({"flying", "indestructible"} <= set(game.engine._combat_keywords(source)))
                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "combat.attackers")
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "attack", "attackers": {}}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.attack(game, [(source, "B")])
                self.until(game, lambda s: bool(s.state.stack))
                trigger, = game.state.stack
                self.assertEqual("B", trigger.context[OBSERVATION]["player"])
                self.assertEqual(life - 9, game.state.players["B"].life)
                if life > 9:
                    for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                        self.assertNotIn("hidden-land", json.dumps(game.packet(principal, full=True)))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(count, game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def lethal_witness(self):
        game = self.session(510_116_011)
        source = self.source(game)
        self.add_lands(game, "B", 4)
        for number in range(3):
            self.add(game.engine, "Plains", seat="B", zone="hand", ref=f"departed-private-{number}")
        game.state.players["B"].life = 4
        self.start(game)
        self.attack(game, [(source, "B")])
        self.choose_myriad(game, "")
        self.until(game, lambda current: bool(current.state.stack))
        trigger, = game.state.stack
        observation = DamagedPlayerMetrics.from_dict(trigger.context[OBSERVATION])
        self.assertFalse(game.state.players["B"].in_game)
        self.assertEqual(("B", 10, 4, 0), (observation.player, *observation.departed))
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            projected = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn("departed-private-", projected)
        private = self.hands(game, "A")
        before = self.sample(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1, 0), self.delta(before, self.sample(game)), "departure uses last public facts")
        self.assert_private(game, private)
        self.replay(game, load=True)

    def test_lethal_combat_uses_departure_counts_without_reattaching_hidden_cards(self):
        self.lethal_witness()

    def test_tied_leaders_fail_each_comparison_independently(self):
        game = self.session(510_116_016)
        source = self.source(game)
        self.add_lands(game, "B", 1)
        self.add_lands(game, "C", 1)
        game.state.players["B"].life = 44
        self.start(game)
        self.attack(game, [(source, "B")])
        self.choose_myriad(game, "")
        self.until(game, lambda current: bool(current.state.stack))
        trigger, = game.state.stack
        self.assertEqual("B", trigger.context[OBSERVATION]["player"])
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(len(self.hands(game, "A")), len(self.hands(game, "B")))
        before = self.sample(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, self.sample(game))
        self.replay(game, load=True)

    def test_zero_combat_damage_never_supplies_a_damaged_player(self):
        game = self.session(510_116_021)
        source = self.source(game)
        fog = self.add(game.engine, "Fog", seat="C", zone="hand")
        self.add_lands(game, "C", 1, name="Forest")
        self.start(game)
        baseline = self.sample(game)
        self.attack(game, [(source, "B")])
        self.choose_myriad(game, "CD")
        self.cast_for(game, "C", fog)
        self.resolve_top(game)
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(baseline, self.sample(game))
        self.assertEqual([40, 40, 40], [game.state.players[seat].life for seat in "BCD"])
        self.replay(game, load=True)

    def test_compiler_and_runtime_reject_mismatched_subjects_and_result_order(self):
        game = self.session(510_116_031)
        source = self.source(game)
        record = self.db.lookup(ANGELS)
        program, = [item for item in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if CAPABILITY in item.capability_dependencies]
        for oracle in (
            record.oracle_text.replace("than each other player", "than an opponent"),
            record.oracle_text.replace("deals combat damage to a player", "deals damage to a player"),
            record.oracle_text.replace("gain 3 life", "gain 2 life"),
        ):
            ir = compile_oracle_card(replace(record, oracle_text=oracle), capability_registry=self.registry)
            self.assertTrue(ir.material_residuals)
        dependencies = tuple(key for key in program.capability_dependencies if key != CAPABILITY)
        missing_scope = replace(program, capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        false_privacy = ({**program.effects[0], "private": 1}, *program.effects[1:])
        for forged in (
            missing_scope,
            replace(program, effects=false_privacy),
            replace(program, effects=tuple(reversed(program.effects))),
            replace(program, event_condition=None),
            replace(program, coverage=(*program.coverage, "intervening_condition")),
        ):
            self.assertFalse(bind_semantic_program_runtime(forged, capability_registry=self.registry,
                                                            profile="commander_review")["strict"])

    def test_native_mutation_that_grants_all_three_results_is_killed(self):
        from quorune.rules import combat_damaged_player_metrics as metrics

        def ignore_comparison(host, item, effect):
            if effect is None or metrics.FIELD not in effect:
                return effect
            return metrics._ordinary_effect(effect[metrics.FIELD]["metric"])

        with patch.object(metrics, "bind_combat_damaged_player_metric", side_effect=ignore_comparison):
            with self.assertRaisesRegex(AssertionError, "departure uses last public facts"):
                self.lethal_witness()
