"""Native fixed pairs, separate mana-spending contexts and Game Record v3."""

from dataclasses import replace
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_mana_abilities import (
    PAID_DISTINCT_PLANESWALKER_MANA_CAPABILITY as CAPABILITY,
    PLANESWALKER_CAST_MANA_RESTRICTION as RESTRICTION,
    distinct_color_pair_modes, supports_paid_distinct_planeswalker_mana,
)
from quorune.mana_ability_runtime import typed_mana_modes_for_abilities
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.activated_abilities import paid_distinct_planeswalker_mana_runtime_dependencies
from scripts.build_test_database import build_fixture_database


BEACON = "Interplanar Beacon"
GRIST = "Grist, the Hunger Tide"


class DistinctPlaneswalkerManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        selection = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "paid-commander-lifelink-cards.json": {GRIST},
            "priced-mana-source-cards.json": {"Fetid Heath"},
            "hand-library-redraw-cards.json": {"Naturalize", "Sol Ring"},
            "ability-source-counter-cards.json": {"Counterspell"},
            "classified-interaction-assurance-cards.json": {"Tibalt, the Fiend-Blooded"},
        }
        cards, rulings = [], []
        for name, names in selection.items():
            data = json.loads((fixtures / name).read_bytes())
            rows = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in rows} == names
            oracle_ids = {row["oracle_id"] for row in rows}
            cards.extend(rows)
            rulings.extend(row for row in data["rulings"] if row["oracle_id"] in oracle_ids)
        support = local / "existing-support.json"
        support.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": rulings}), encoding="utf-8")
        db = local / "planeswalker-mana.sqlite3"
        build_fixture_database([support, fixtures / "distinct-planeswalker-mana-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Distinct planeswalker mana", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def source(self, game):
        source = self.add(game.engine, BEACON)
        self.assert_closed(game, source)
        return source

    @staticmethod
    def card(game, card):
        return game.state.cards[card.object_id]

    def paid(self, game, source):
        ability, = [ability for ability in game.engine._activated_abilities(source) if ability.mana["GENERIC"] == 1]
        self.assertTrue(supports_paid_distinct_planeswalker_mana(ability))
        return ability

    def actions(self, game, actor="A"):
        self.priority(game, actor)
        return {row["id"]: row for row in game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]}

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + actor, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def spendable(self, game):
        return {key: value for key, value in game.state.players["A"].mana_pool.items() if value}

    def restricted(self, game):
        return {key: value for key, value in game.engine._restricted_mana("A").get(RESTRICTION, {}).items() if value}

    def trigger_life(self, game, source, walker):
        spell, trigger = game.state.stack
        self.assertEqual(walker.object_id, spell.card_object_id)
        self.assertEqual(("triggered_ability", "A", source.object_id),
                         (trigger.kind, trigger.controller, trigger.source_object_id))
        before = game.state.players["A"].life
        self.resolve_top(game)
        self.assertEqual(before + 1, game.state.players["A"].life)
        self.assertEqual([spell.ref], [item.ref for item in game.state.stack])
        return spell

    def test_paid_pair_projection_preserves_separate_colorless_and_rejects_bad_output(self):
        game = self.session(178101)
        source = self.source(game)
        walker = self.add(game.engine, GRIST, zone="hand")
        naturalize = self.add(game.engine, "Naturalize", zone="hand")
        target = self.add(game.engine, "Sol Ring", seat="B")
        filter_land = self.add(game.engine, "Fetid Heath")
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        ability = self.paid(game, source)
        actions = self.actions(game)
        action = f"activate:{source.ref}:{ability.ability_id}"
        expected = {frozenset(pair) for pair in combinations("WUBRG", 2)}
        rows = actions[action]["choice_schema"]["mana_output"]["options"]
        values = [row["value"] for row in rows]
        self.assertEqual(10, len(values))
        self.assertEqual(expected, {frozenset(row) for row in values})
        self.assertTrue(all(set(row.values()) == {1} for row in values))
        free, = [row for key, row in actions.items() if key.startswith(f"activate:{source.ref}:") and key != action]
        direct = self.replay(game, load=True)
        self.accept(direct, "A", {"action_id": free["id"]})
        self.assertEqual({"C": 3}, self.spendable(direct))
        self.assertEqual({}, self.restricted(direct))
        self.replay(direct, load=True)

        command = {"action_id": action, "mana_output": {"B": 1, "G": 1}, "pay": "auto"}
        for output in ({}, {"B": 2}, {"G": 1, "C": 1}, {"G": 1}, {"U": 1, "B": 1, "G": 1},
                       {"B": True, "G": 1}, {"B": "1", "G": 1}):
            self.reject(game, "A", {**command, "mana_output": output})
        self.reject(game, "B", command)
        self.accept(game, "A", command)
        self.assertTrue(self.card(game, source).tapped)
        self.assertEqual({"C": 1, "B": 1, "G": 1}, self.spendable(game))
        self.assertEqual({"B": 1, "G": 1}, self.restricted(game))
        self.assertFalse(game.state.stack)
        self.assertNotIn(f"cast:{naturalize.ref}", self.actions(game))
        self.reject(game, "A", {"action_id": f"cast:{naturalize.ref}", "targets": [target.ref],
                                "pay": "manual", "payment": {"G": 1, "C": 1}})
        filter_ability, = [ability for ability in game.engine._activated_abilities(filter_land)
                           if ability.mana_cost_options]
        black, = [option for option in filter_ability.mana_cost_options if option.requirements["B"]]
        self.reject(game, "A", {"action_id": f"activate:{filter_land.ref}:{filter_ability.ability_id}",
                                "cost_option": black.option_id, "mana_output": {"B": 2},
                                "pay": "manual", "payment": {"B": 1}})
        game = self.replay(game, load=True)
        self.accept(game, "A", {"action_id": f"cast:{walker.ref}", "pay": "manual",
                                "payment": {"C": 1, "B": 1, "G": 1}})
        self.assertEqual({}, self.spendable(game))
        self.trigger_life(game, source, walker)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.card(game, walker).zone)
        self.replay(game, load=True)

    def test_inline_funding_uses_its_activation_price_before_the_spell_payment(self):
        game = self.session(178102)
        source = self.source(game)
        walker = self.add(game.engine, GRIST, zone="hand")
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        ability = self.paid(game, source)
        mode = next(mode for mode in typed_mana_modes_for_abilities(game.engine, "A", source, (ability,))
                    if mode.bundle["B"] == mode.bundle["G"] == 1)
        option = mode.price.option
        self.assertEqual(1, option.requirements["GENERIC"])
        mana_step = {"source": source.ref, "bundle": {"B": 1, "G": 1}, "input": {
            "ability_id": ability.ability_id, "cost_option": option.option_id, "payment": {"C": 1},
        }}
        action = f"cast:{walker.ref}"
        manual = self.replay(game, load=True)
        command = {"action_id": action, "pay": "manual", "payment": {"C": 1, "B": 1, "G": 1}}
        self.assertIn(action, self.actions(manual))
        self.reject(manual, "A", {**command, "mana": [{**mana_step, "bundle": {"G": 2}}]})
        self.reject(manual, "A", {**command, "mana": [{**mana_step, "input": {**mana_step["input"], "payment": {"B": 1}}}]})
        for current, accepted in ((manual, {**command, "mana": [mana_step]}),
                                  (game, {"action_id": action, "pay": "auto"})):
            self.accept(current, "A", accepted)
            self.assertTrue(self.card(current, source).tapped)
            self.assertEqual({}, self.spendable(current))
            self.assertEqual([source.ref], [event.details["source"] for event in current.state.events if event.code == "mana.produce"])
            self.trigger_life(current, source, walker)
            self.assertIsNone(self.resolve(current))
            self.replay(current, load=True)

    def test_unfunded_beacon_cannot_seed_its_own_tap(self):
        game = self.session(178103)
        source = self.source(game)
        walker = self.add(game.engine, GRIST, zone="hand")
        self.prepare(game)
        self.checkpoint(game)
        ability = self.paid(game, source)
        action = f"activate:{source.ref}:{ability.ability_id}"
        options = self.actions(game)
        self.assertNotIn(action, options)
        self.assertNotIn(f"cast:{walker.ref}", options)
        self.reject(game, "A", {"action_id": action, "mana_output": {"B": 1, "G": 1}, "pay": "auto"})
        self.assertFalse(self.card(game, source).tapped)
        self.replay(game, load=True)

    def test_split_pair_funds_two_walkers_and_life_survives_a_counter(self):
        game = self.session(178104)
        source = self.source(game)
        first = self.add(game.engine, GRIST, zone="hand")
        second = self.add(game.engine, "Tibalt, the Fiend-Blooded", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.prepare(game, mana={"C": 2, "G": 1, "R": 1})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        ability = self.paid(game, source)
        self.accept(game, "A", {"action_id": f"activate:{source.ref}:{ability.ability_id}",
                                "mana_output": {"B": 1, "R": 1}, "pay": "manual", "payment": {"C": 1}})
        self.accept(game, "A", {"action_id": f"cast:{first.ref}", "pay": "manual",
                                "payment": {"C": 1, "B": 1, "G": 1}})
        self.assertEqual({"R": 1}, self.restricted(game))
        spell, trigger = game.state.stack
        self.cast_for(game, "B", counter, [spell.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.card(game, first).zone)
        self.assertEqual([trigger.ref], [row.ref for row in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(41, game.state.players["A"].life)
        self.priority(game, "A")
        self.accept(game, "A", {"action_id": f"cast:{second.ref}", "pay": "manual", "payment": {"R": 2}})
        self.assertEqual({}, self.restricted(game))
        self.trigger_life(game, source, second)
        self.assertEqual(42, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_changed_pairs_price_and_spend_rule_fail_closed(self):
        game = self.session(178105)
        source = self.source(game)
        ability = self.paid(game, source)
        self.assertFalse(supports_paid_distinct_planeswalker_mana(replace(ability, fixed_mana_outputs=distinct_color_pair_modes()[:-1])))
        self.assertFalse(supports_paid_distinct_planeswalker_mana(replace(ability, mana_spend_restriction=None)))
        program, = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if CAPABILITY in program.capability_dependencies]
        self.assertEqual((CAPABILITY,), paid_distinct_planeswalker_mana_runtime_dependencies(program))
        with self.assertRaises(ValueError):
            paid_distinct_planeswalker_mana_runtime_dependencies(replace(program, handlers=()))

class TapOnlyDistinctColorManaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        raw = folder / "original-tap-distinct-mana.json"
        cards = (
            ("Prism Foundry", "Artifact", "{0}", "{T}: Add two mana of different colors."),
            ("Daybreak Cipher", "Instant", "{W}{U}", "You gain 1 life."),
        )
        raw.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data",
            "source": "Original tap-only distinct mana witnesses", "rulings": [],
            "cards": [dict(oracle_id=f"00000000-aaaa-4000-8000-{357600 + i:012d}", name=name,
                type_line=kind, oracle_text=text, mana_cost=cost, cmc=0 if i == 0 else 2,
                layout="normal", released_at="2026-01-01", legalities={"commander": "legal"})
                for i, (name, kind, cost, text) in enumerate(cards)],
        }), encoding="utf8")
        path = folder / "original-tap-distinct-mana.sqlite3"
        build_fixture_database(raw, path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        registry = load_default_capability_registry()
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(cls.db, cls.semantics, tuple(cls.db.iter_cards()),
            trust_level="provisional", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
            capability_registry=registry, capability_profile="commander_review")

    def _game(self):
        from quorune.engine import CommanderEngine, TURN_STEPS
        from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
        from quorune.projection import StateProjector
        from quorune.record import checkpoint_envelope
        from quorune.session import CommanderSession
        from quorune.turn_history_model import TurnHistory

        seats = ["A", "B"]
        state = GameState(game_id="original-tap-distinct-mana",
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={},
            commander_oracle_ids={}, turn_order=seats, current_turn=TurnEntry("mana-turn", "A", False),
            last_normal_turn_player="A", turn_sequence=1, turn_history=TurnHistory(turn_sequence=1),
            started=True, active_player="A", phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")))
        engine = CommanderEngine(self.db, state, self.semantics)
        for name, zone, ref in (("Prism Foundry", "battlefield", "foundry"), ("Daybreak Cipher", "hand", "cipher")):
            data = self.db.lookup(name, fuzzy=False)
            card = CardInstance(object_id=ref + "-physical", ref=ref, oracle_id=data.oracle_id,
                printed_name=data.name, owner="A", controller="A", zone=zone, acquired_control_turn_count=-1,
                zone_timestamp=engine._next_zone_timestamp(), known_to=seats[:] if zone == "battlefield" else ["A"])
            state.cards[card.object_id] = card
            state.players["A"].zones[zone].append(card.object_id)
        engine._grant_priority("A")
        engine.pump()
        return CommanderSession(self.db, engine, StateProjector(self.db, state),
                                initial_checkpoint=checkpoint_envelope(state))

    def test_tap_only_pair_advertises_pays_rejects_and_replays_without_a_spend_restriction(self):
        from quorune.fixed_mana_abilities import supports_tap_only_distinct_color_mana
        from quorune.record import replay_record

        game = self._game()
        source = game.state.cards["foundry-physical"]
        ability, = game.engine._activated_abilities(source)
        self.assertTrue(supports_tap_only_distinct_color_mana(ability))
        program, = self.semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual(("mana.activated.fixed_output",), paid_distinct_planeswalker_mana_runtime_dependencies(program))
        with self.assertRaises(ValueError):
            paid_distinct_planeswalker_mana_runtime_dependencies(replace(program, handlers=program.handlers[1:]))
        with self.assertRaises(ValueError):
            paid_distinct_planeswalker_mana_runtime_dependencies(
                replace(program, capability_dependencies=(*program.capability_dependencies, CAPABILITY)))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (item for item in actions if item["id"] == f"activate:foundry:{ability.ability_id}")
        bundles = [option["value"] for option in offer["choice_schema"]["mana_output"]["options"]]
        self.assertEqual(10, len(bundles))
        self.assertEqual({frozenset(pair) for pair in combinations("WUBRG", 2)}, {frozenset(v) for v in bundles})
        self.assertTrue(all(set(bundle.values()) == {1} for bundle in bundles))
        request = {"action_id": offer["id"], "pay": "auto"}

        def deny(seat, fields):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + seat, fields).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

        deny("A", request)
        for invalid in ({"W": 2}, {"W": 1, "C": 1}, {"W": True, "U": 1}, {"W": 1, "U": "1"}):
            with self.subTest(invalid=invalid):
                deny("A", {**request, "mana_output": invalid})
        valid = {**request, "mana_output": {"W": 1, "U": 1}}
        deny("B", valid)
        result = game.act("pilot:A", valid)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual({"W": 1, "U": 1}, {key: count for key, count in game.state.players["A"].mana_pool.items() if count})
        self.assertFalse(game.engine._restricted_mana("A"))
        deny("A", valid)

        cast = game.act("pilot:A", {"action_id": "cast:cipher", "pay": "manual", "payment": {"W": 1, "U": 1}})
        self.assertTrue(cast.ok, cast.summary)
        count = 0
        while game.state.stack and count < 8:
            pending = game.state.pending_decision
            self.assertEqual("priority", pending.kind)
            passed = game.act("pilot:" + pending.actors[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
            count += 1
        self.assertFalse(game.state.stack)
        self.assertEqual(41, game.state.players["A"].life)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        saved = Path(self.temporary.name) / "tap-only-pair"
        game.save(saved)
        replay = replay_record(saved, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])
