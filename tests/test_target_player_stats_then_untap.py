"""Native evidence for one player target and one shared creature snapshot."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as native_turns
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


GUARDIAN = "Great Oak Guardian"


class TargetPlayerStatsThenUntapTests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "target-player-stats-then-untap.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/target-player-stats-then-untap-cards.json",
            ROOT / "tests/fixtures/changeling-characteristics-cards.json",
            ROOT / "tests/fixtures/scryfall-exact-lists.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Target player stats and untap", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def keywords(self, game, card):
        current = game.state.cards[card.object_id]
        return {keyword.casefold() for keyword in game.engine._effective_card_data(current)["keywords"]}

    def enter(self, game, card):
        self.cast_for(game, "A", card)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertIn("reach", self.keywords(game, card))

    def test_actual_flash_targets_the_player_and_buffs_current_shrouded_creatures_before_untap_triggers(self):
        game = self.playing(61127280)
        guardian = self.add(game.engine, GUARDIAN, zone="hand")
        own = self.add(game.engine, "Grizzly Bears")
        shrouded = self.add(game.engine, "Wall of Denial", seat="B")
        watcher = self.add(game.engine, "Wake Thrasher", seat="B")
        land = self.add(game.engine, "Plains", seat="B")
        late = self.add(game.engine, "Ornithopter", seat="B", zone="hand")
        shield = self.add(game.engine, "Aegis of the Gods", seat="C")
        for card in (guardian, own, shrouded, watcher, late, shield):
            self.assert_closed(game, card)
        own.tapped = True
        shrouded.tapped = True
        land.tapped = True
        self.prepare(game, actor="A", active="B", mana={"C": 5, "G": 1})
        self.checkpoint(game)
        self.assertEqual("B", game.state.active_player)
        self.enter(game, guardian)
        self.assertIn("shroud", self.keywords(game, shrouded))
        before = authoritative_state_hash(game.state)
        for invalid in ("C", shrouded.ref):
            denied = game.act("pilot:A", {"action_id": "choose", "targets": [invalid]})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", ["B"])
        game = self.replay(game, load=True)
        cursor = len(game.state.events)
        self.resolve_top(game)
        events = game.state.events[cursor:]
        stats = next(event for event in events if event.code == "effect.mass_modify")
        untapped = next(event for event in events if event.code == "permanent.untap"
                        and event.details.get("object") == shrouded.ref)
        self.assertLess(stats.event_id, untapped.event_id)
        self.assertEqual({shrouded.ref, watcher.ref}, set(stats.details["objects"]))

        self.assertEqual((2, 10), self.stats(game, shrouded))
        self.assertFalse(game.state.cards[shrouded.object_id].tapped)
        self.assertEqual((3, 3), self.stats(game, watcher))
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertTrue(game.state.cards[own.object_id].tapped)
        self.assertEqual((2, 2), self.stats(game, own))
        self.assertEqual([watcher.object_id], [item.source_object_id for item in game.state.stack])
        self.assertEqual("B", game.state.stack[-1].controller)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 4), self.stats(game, watcher))
        self.cast_for(game, "B", late)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 2), self.stats(game, late))
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        self.assertEqual((0, 8), self.stats(game, shrouded))
        self.assertEqual((1, 1), self.stats(game, watcher))
        self.replay(game, load=True)

    def test_actual_player_target_without_creatures_is_legal_and_changes_no_other_set(self):
        game = self.playing(61127281)
        guardian = self.add(game.engine, GUARDIAN, zone="hand")
        own = self.add(game.engine, "Grizzly Bears")
        self.assert_closed(game, guardian)
        own.tapped = True
        self.prepare(game, actor="A", active="A", mana={"C": 5, "G": 1})
        self.checkpoint(game)
        self.enter(game, guardian)
        self.target(game, "A", ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[own.object_id].tapped)
        self.assertEqual((2, 2), self.stats(game, own))
        self.assertEqual((4, 5), self.stats(game, guardian))
        self.replay(game, load=True)

    def test_actual_valley_flashes_noncreature_and_buffs_one_controlled_subtype_snapshot(self):
        game = self.playing(61127300)
        source = self.add(game.engine, "Valley Floodcaller", zone="hand")
        creature = self.add(game.engine, "Birds of Paradise", ref="valley-own-bird")
        other_controller = self.add(game.engine, "Birds of Paradise", seat="B", ref="valley-other-bird")
        shapeshifter = self.add(game.engine, "Universal Automaton", ref="valley-changeling")
        wrong_subtype = self.add(game.engine, "Grizzly Bears")
        own_spell = self.add(game.engine, "Sol Ring", zone="hand", ref="valley-own-spell")
        other_spell = self.add(game.engine, "Sol Ring", seat="B", zone="hand", ref="valley-other-spell")
        for card in (source, creature, other_controller, shapeshifter, wrong_subtype, own_spell, other_spell):
            self.assert_closed(game, card)
        for card in (creature, other_controller, shapeshifter, wrong_subtype):
            card.tapped = True
        self.prepare(game, actor="A", active="B", mana={"C": 3, "U": 1})
        game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("B", game.state.active_player)
        self.cast_for(game, "B", other_spell)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)

        self.cast_for(game, "A", own_spell)
        self.assertEqual(1, self.trigger_count(game, source))
        item = game.state.stack[-1]
        self.assertEqual(("A", []), (item.controller, item.targets))
        game = self.replay(game, load=True)
        cursor = len(game.state.events)
        self.resolve_top(game)
        events = game.state.events[cursor:]
        modified = next(event for event in events if event.code == "effect.mass_modify")
        untapped = next(event for event in events
                        if event.code == "permanent.untap" and event.details.get("object") == creature.ref)
        self.assertLess(modified.event_id, untapped.event_id)
        self.assertEqual({source.ref, creature.ref, shapeshifter.ref}, set(modified.details["objects"]))
        self.assertEqual((1, 2), self.stats(game, creature))
        self.assertEqual((2, 2), self.stats(game, shapeshifter))
        self.assertFalse(game.state.cards[creature.object_id].tapped)
        self.assertFalse(game.state.cards[shapeshifter.object_id].tapped)
        self.assertTrue(game.state.cards[other_controller.object_id].tapped)
        self.assertTrue(game.state.cards[wrong_subtype.object_id].tapped)
        self.assertEqual((0, 1), self.stats(game, other_controller))
        self.assertEqual((2, 2), self.stats(game, wrong_subtype))
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_valley_uplift_requires_the_complete_noncreature_cast_and_untap(self):
        from quorune.rules.target_player_stat_untap import CONTROLLER_SUBTYPE_STAT_UNTAP_CAPABILITY

        record = self.db.lookup("Valley Floodcaller", fuzzy=False)

        def compile_card(candidate):
            return compile_oracle_card(candidate, capability_registry=self.registry,
                                       capability_profile="commander_review")

        exact = compile_card(record)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        trigger, = (node for node in exact.faces[0].nodes if node.event == "spell.cast")
        self.assertIn(CONTROLLER_SUBTYPE_STAT_UNTAP_CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        for old, new in (
            ("Whenever you cast a noncreature spell", "Whenever you cast a creature spell"),
            ("you control get", "your opponents control get"),
            ("Untap them.", "Tap them."),
        ):
            with self.subTest(new=new):
                self.assertNotEqual("exact", compile_card(
                    replace(record, oracle_text=record.oracle_text.replace(old, new)),
                ).status)
        with patch("quorune.compiler.fixed_public_characteristic_sets.controller_subtype_stat_untap_template",
                   return_value=None):
            self.assertNotEqual("exact", compile_card(record).status)

    def test_whole_source_requires_both_results_and_exact_target_player(self):
        original = self.db.lookup(GUARDIAN, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Great Oak Guardian")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        trigger, = (p for p in semantics.programs_for_oracle(original.oracle_id)
                    if p.ability_id.startswith("trigger:"))
        self.assertEqual(["player"], list(trigger.target_schema["categories"]))
        for old, new in (("Untap them.", "Tap them."), ("target player", "each opponent"),
                         ("until end of turn", "until your next turn")):
            with self.subTest(new=new):
                changed = replace(original, oracle_text=original.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                ).status)


class ControllerCreatureStatUntapNativeTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Quayward Muster"
    SIGNAL = "Midday Signal"
    BODY = "Quayway Runner"

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        names = (
            (cls.SOURCE, "Enchantment", "Whenever you cast a noncreature spell, creatures you control "
                                        "get +2/+1 until end of turn. Untap those creatures."),
            (cls.SIGNAL, "Instant", "You gain 1 life."),
            (cls.BODY, "Creature — Scout", ""),
        )
        fixture = directory / "controlled-stat-untap.json"
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [
            {
                "oracle_id": f"00000000-0000-4000-8000-{number:012d}", "name": name,
                "type_line": type_line, "mana_cost": "{0}", "cmc": 0, "oracle_text": text,
                **({"power": "2", "toughness": "2"} if type_line.startswith("Creature ") else {}),
                "keywords": [], "colors": [], "color_identity": [],
                "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
            }
            for number, (name, type_line, text) in enumerate(names, 34250)
        ]}), encoding="utf-8")
        database = directory / "controlled-stat-untap.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/rally-creature-stat-untap.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original locked stat set", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_controller_stat_spells_include_untapped_creatures_and_exclude_later_entrants(self):
        # CR 611.2c. Resolution fixes one set for both instructions.
        for index, (name, cost, toughness) in enumerate((
            ("Rallying Roar", 2, 3), ("Rally to Battle", 3, 5),
        )):
            with self.subTest(name=name):
                game = self.session(342504 + index)
                spell = self.add(game.engine, name, zone="hand")
                early = self.add(game.engine, self.BODY, ref="early")
                ready = self.add(game.engine, self.BODY, ref="ready")
                foreign = self.add(game.engine, self.BODY, ref="foreign", seat="B")
                late = self.add(game.engine, self.BODY, ref="late", zone="hand")
                foreign.tapped = early.tapped = True
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": cost, "W": 1})
                self.checkpoint(game)
                self.cast(game, "A", spell)
                self.assertIsNone(self.resolve(game))
                self.cast(game, "A", late)
                self.assertIsNone(self.resolve(game))
                for card in (early, ready, foreign, late):
                    self.assertEqual(card is foreign, game.state.cards[card.object_id].tapped)
                    stats = tuple(game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness"))
                    self.assertEqual((3, toughness) if card is early or card is ready else (2, 2), stats)
                self.replay(game, load=True)

    def test_controller_cast_updates_and_untaps_only_the_same_creature_incarnations(self):
        game = self.session(342501)
        source = self.add(game.engine, self.SOURCE)
        creature = self.add(game.engine, self.BODY, ref="muster-present")
        opponent = self.add(game.engine, self.BODY, seat="B", ref="muster-opponent")
        land = self.add(game.engine, "Generic Bound Plains", ref="muster-land")
        later = self.add(game.engine, self.BODY, zone="hand", ref="muster-late")
        your_spell = self.add(game.engine, self.SIGNAL, zone="hand", ref="muster-signal")
        their_spell = self.add(game.engine, self.SIGNAL, seat="B", zone="hand", ref="opponent-signal")
        for card in (creature, opponent, land):
            card.tapped = True
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.cast(game, "B", their_spell)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(creature.tapped)
        self.cast(game, "A", your_spell)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[creature.object_id].tapped)
        self.assertTrue(game.state.cards[opponent.object_id].tapped)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertEqual((4, 3), tuple(game.engine._numeric_stat(creature.object_id, stat)
                                         for stat in ("power", "toughness")))
        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(opponent.object_id, stat)
                                         for stat in ("power", "toughness")))
        self.cast(game, "A", later)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(later.object_id, stat)
                                         for stat in ("power", "toughness")))
        self.replay(game, load=True)

    def test_controller_creature_scope_requires_its_own_cast_and_compiler_owner(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.target_player_stat_untap import CONTROLLER_CREATURE_STAT_UNTAP_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup(self.SOURCE)
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        original = compile_oracle_card(record, **args)
        self.assertEqual("exact", original.status, original.material_residuals)
        with patch("quorune.compiler.fixed_public_characteristic_sets.controller_subtype_stat_untap_template",
                   return_value=None):
            changed = compile_oracle_card(record, **args)
        self.assertFalse(any(
            CONTROLLER_CREATURE_STAT_UNTAP_CAPABILITY in node.capability_dependencies
            for face in changed.faces for node in face.nodes
        ))
        report, registry = register_card(self.db, self.registry, self.SOURCE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        (program,) = registry.programs_for_oracle(record.oracle_id, event="spell.cast")
        self.assertIn(CONTROLLER_CREATURE_STAT_UNTAP_CAPABILITY, program.capability_dependencies)
        declared = tuple(c for c in program.capability_dependencies if c != CONTROLLER_CREATURE_STAT_UNTAP_CAPABILITY)
        for mutant in (
            replace(program, event_condition=None),
            replace(program, effects=({**program.effects[0], "subtypes": ["scout"]},)),
            replace(program, capability_dependencies=declared,
                    capability_closure=self.registry.closure(declared, profile="commander_review").to_dict()),
        ):
            binding = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)
