"""A complete landfall trigger with an ordered mana and second-resolution reveal."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from unittest.mock import patch
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup, native_database_teardown
from quorune.ability_resolution_ordinal import (
    ABILITY_RESOLVED_HISTORY, FIRST_LAND_ENTRY_REVEAL_CAPABILITY,
    SECOND_LAND_ENTRY_REVEAL_CAPABILITY, validate_second_ability_reveal,
)
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap, thaw_value
from quorune.resolution_mana_model import ResolutionManaChoiceSpec
from quorune.rules.ability_resolution_ordinal_shapes import second_ability_reveal_runtime_dependencies
from quorune.rules.evidence import _capability_validation_snapshot
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject
from test_controller_creature_keyword_absence import register_card


NISSA = "Nissa, Resurgent Animist"
PROFILE = "commander_review"


class SecondLandfallRevealUntilSubtypeMatchTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="second-landfall-reveal.sqlite3",
        sources=("second-landfall-reveal-until-subtype-match-cards.json",),
        deck_name="Second landfall reveal",
    )

    def setup_library(self, game, names):
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "exile", reason="Arrange the initial focused library")
        return [self.add(game.engine, name, zone="library", ref=f"second-landfall-library-{i}")
                for i, name in enumerate(names)]

    def start(self, game, *cards, **kwargs):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, **kwargs)
        self.checkpoint(game)

    def act_ok(self, game, seat, request):
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, request)

    def play_land(self, game, land, seat="A"):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = (action for action in actions if action["id"] == "play-land:" + land.ref)
        self.act_ok(game, seat, {"action_id": offered["id"]})

    def copy_trigger(self, game, resonator):
        trigger, = game.state.stack
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = (action for action in actions if action["id"].startswith("activate:" + resonator.ref + ":"))
        self.act_ok(game, "A", {"action_id": offered["id"], "targets": [trigger.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual(2, len(game.state.stack))

    def resolution_events(self, game, source):
        return [event for event in game.state.turn_history.events
                if event.kind == ABILITY_RESOLVED_HISTORY and event.object_incarnation == source.logical_object_id]

    def open_mana_offer(self, game):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        action, = (action for action in pending.payload_by_actor["A"]["legal_actions"] if action["id"] == "choose")
        self.assertEqual(list("WUBRG"), list(action["choice_schema"]["legal_values"]))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])

    def choose_color(self, game, color):
        pool = game.state.players["A"].mana_pool
        prior = pool.get(color, 0)
        self.act_ok(game, "A", {"action_id": "choose", "choice": color})
        self.assertEqual(prior + 1, game.state.players["A"].mana_pool.get(color, 0))

    def test_actual_copy_counts_and_second_reveal_preserves_the_unrevealed_suffix(self):
        for seed, match in (
            (61317601, "Nameless Inversion"), (61317602, "Llanowar Elves"), (61317603, "Fire Elemental"),
        ):
            with self.subTest(stopping_card=match):
                game = self.session(seed)
                source = self.add(game.engine, NISSA)
                resonator = self.add(game.engine, "Strionic Resonator")
                exploration = self.add(game.engine, "Exploration")
                forest = self.add(game.engine, "Forest", zone="hand")
                mountain = self.add(game.engine, "Mountain", zone="hand")
                suffix, hit, skip_a, skip_b = self.setup_library(game, [
                    "Llanowar Elves", match, "Plains", "Island",
                ])
                self.start(game, source, resonator, exploration, mana={"C": 2})
                self.play_land(game, forest)
                self.copy_trigger(game, resonator)
                self.assertEqual([], self.resolution_events(game, source))
                self.open_mana_offer(game)
                self.choose_color(game, "W")
                self.assertEqual("library", game.state.cards[hit.object_id].zone)

                self.open_mana_offer(game)
                for seat in "BCD":
                    prospective = game.packet("pilot:" + seat, full=True)
                    self.assertNotIn(hit.ref, json.dumps(prospective))
                    self.assertNotIn(suffix.ref, json.dumps(prospective))
                game = self.replay(game, load=True)
                before = authoritative_state_hash(game.state)
                denied = scenario.rejected_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "G"})
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.choose_color(game, "G")

                found = game.state.cards[hit.object_id]
                self.assertEqual(("hand", list("ABCD")), (found.zone, found.known_to))
                library = game.state.players["A"].zones["library"]
                self.assertEqual(suffix.object_id, library[-1])
                self.assertEqual({skip_a.object_id, skip_b.object_id}, set(library[:-1]))
                for seat in "BCD":
                    self.assertNotIn(suffix.ref, json.dumps(game.packet("pilot:" + seat, full=True)))

                self.play_land(game, mountain)
                self.open_mana_offer(game)
                self.choose_color(game, "U")
                self.assertEqual("library", game.state.cards[suffix.object_id].zone)
                self.assertEqual(3, len(self.resolution_events(game, source)))
                self.replay(game, load=True)

    def test_actual_no_match_random_bottom_keeps_every_card_and_no_shuffle(self):
        game = self.session(61317604)
        source = self.add(game.engine, NISSA)
        resonator = self.add(game.engine, "Strionic Resonator")
        forest = self.add(game.engine, "Forest", zone="hand")
        cards = self.setup_library(game, ["Plains", "Island", "Mountain"])
        self.start(game, source, resonator, mana={"C": 2})
        hand = set(game.state.players["A"].zones["hand"]) - {forest.object_id}
        shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
        self.play_land(game, forest)
        self.copy_trigger(game, resonator)
        for color in ("W", "U"):
            self.open_mana_offer(game)
            self.choose_color(game, color)
        self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
        self.assertEqual({card.object_id for card in cards}, set(game.state.players["A"].zones["library"]))
        self.assertEqual(shuffles, game.state.players["A"].stats.get("shuffle_count", 0))
        for card in cards:
            current = game.state.cards[card.object_id]
            self.assertEqual(([], []), (current.known_to, current.revealed_to))
        for seat in "ABCD":
            self.assertFalse(game.packet("pilot:" + seat, full=True)["state"]["players"]["A"].get("known_top"))
        self.assertEqual(2, len(self.resolution_events(game, source)))
        self.replay(game, load=True)

    def test_actual_countered_landfall_does_not_advance_the_resolution_ordinal(self):
        game = self.session(61317605)
        source = self.add(game.engine, NISSA)
        exploration = self.add(game.engine, "Exploration")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        land_a = self.add(game.engine, "Forest", zone="hand")
        land_b = self.add(game.engine, "Plains", zone="hand")
        hit, = self.setup_library(game, ["Llanowar Elves"])
        self.start(game, source, exploration, stifle)
        self.play_land(game, land_a)
        trigger, = game.state.stack
        self.cast(game, "B", stifle, [trigger.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual([], self.resolution_events(game, source))
        self.play_land(game, land_b)
        self.open_mana_offer(game)
        self.choose_color(game, "B")
        self.assertEqual("library", game.state.cards[hit.object_id].zone)
        self.assertEqual(1, len(self.resolution_events(game, source)))
        self.replay(game, load=True)

    def test_closed_original_requires_both_instructions_and_the_runtime_scope(self):
        card = self.db.lookup(NISSA, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Nissa, Resurgent Animist")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        prefix, wrapper = program.effects
        self.assertEqual(("land.enter", "battlefield", None), (program.event, program.active_zone, program.target_schema))
        self.assertEqual(ResolutionManaChoiceSpec("one_color", 1), ResolutionManaChoiceSpec.from_effect(prefix))
        child, = validate_second_ability_reveal(wrapper)
        self.assertEqual("random", child["remainder_order"])
        self.assertIn(SECOND_LAND_ENTRY_REVEAL_CAPABILITY, second_ability_reveal_runtime_dependencies(program))
        forged = thaw_value(FrozenMap(wrapper))
        forged["effects"][0]["remainder_order"] = "chosen"
        for changes in ({"event": "creature.enter"}, {"effects": (prefix, forged)}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                second_ability_reveal_runtime_dependencies(replace(program, **changes))
        deps = tuple(cap for cap in program.capability_dependencies if cap != SECOND_LAND_ENTRY_REVEAL_CAPABILITY)
        absent = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(absent, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{SECOND_LAND_ENTRY_REVEAL_CAPABILITY}", bound["blockers"])
        for old, new in (
            ("a land you control", "a creature you control"),
            ("the second time", "the third time"),
            ("an Elf or Elemental", "an Elf or Goblin"),
            ("in a random order.", "in any order."),
            ("in a random order.", "in a random order. Draw a card."),
        ):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile=PROFILE,
                ).status)
        with patch("quorune.compiler.resolution_condition_templates.second_ability_reveal_trigger_result", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                card, capability_registry=self.registry, capability_profile=PROFILE,
            ).status)


class FirstLandfallCreatureRevealTests(InheritedNativeFixture, unittest.TestCase):
    """Two printed abilities, normal gameplay and the live first-resolution boundary."""

    name = "Nissa, Leyline Tamer"
    oracle_id = "6067b8d0-5b00-402c-967d-e35a1304fafc"
    start = SecondLandfallRevealUntilSubtypeMatchTests.start
    act_ok = SecondLandfallRevealUntilSubtypeMatchTests.act_ok
    play_land = SecondLandfallRevealUntilSubtypeMatchTests.play_land
    copy_trigger = SecondLandfallRevealUntilSubtypeMatchTests.copy_trigger

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Landfall and ordered reveal", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _world(self, seed, names, *, cast=False):
        game = self.session(seed)
        for zone in ("hand", "library"):
            for object_id in tuple(game.state.players["A"].zones[zone]):
                game.engine.move_card(object_id, "exile", semantic_events=False, reason="Arrange focused library")
        source = self.add(game.engine, self.name, ref="landfall-source", zone="hand" if cast else "battlefield")
        cards = [self.add(game.engine, name, zone="library", ref=f"first-landfall-card-{index}")
                 for index, name in enumerate(reversed(names))][::-1]
        for card in cards:
            card.known_to.clear()
            card.revealed_to.clear()
        land = self.add(game.engine, "Forest", zone="hand", ref="first-landfall-play")
        return game, source, land, cards

    @staticmethod
    def _live(game, card):
        return game.state.cards[card.object_id]

    @staticmethod
    def _events(game, code):
        return [event for event in game.state.events if event.code == code]

    def _assert_landfall_prefix(self, game, expected, *, replaced_draw=()):
        # Fixed public selection logs the ordered library.look identities.
        # Abundance explicitly announces its own library.reveal before that.
        events = [row for row in game.state.events if row.code in {"library.look", "library.reveal"}]
        codes = (["library.reveal"] if replaced_draw else []) + (["library.look"] if expected else [])
        self.assertEqual(codes, [row.code for row in events])
        for row in events:
            self.assertEqual(("A", "A"), (row.actor, row.details["player"]))
            self.assertTrue({*game.state.players, "spectator"}.issubset(row.visibility))
        if replaced_draw:
            self.assertEqual([c.ref for c in replaced_draw], [c["ref"] for c in events[0].details["cards"]])
        if expected:
            looked = events[-1]
            self.assertEqual(len(expected), looked.details["count"])
            self.assertEqual([c.object_id for c in expected], list(looked.changed_objects))
            self.assertEqual([c.ref for c in expected], [game.state.cards[oid].ref for oid in looked.changed_objects])

    def _completed(self, game, source, *, identity=None):
        original = identity or self._live(game, source).logical_object_id
        return [row for row in game.state.turn_history.events
                if row.kind == ABILITY_RESOLVED_HISTORY and row.object_incarnation == original
                and row.target == f"{self.oracle_id}:trigger:front:n2"]

    def _order(self, game):
        decision = game.state.pending_decision
        if decision is not None and decision.kind == "trigger.order":
            self.assertEqual(["A"], list(decision.actors))
            options = decision.payload_by_actor["A"]["triggers"]
            self.assertEqual(2, len(options))
            request = {"action_id": "order", "triggers": [row["id"] for row in options]}
            reject(self, game, "pilot:B", request)
            self.act_ok(game, "A", request)

    def _assert_hidden(self, game, *cards):
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            for card in cards:
                self.assertNotIn(card.ref, packet)

    def _assert_trigger(self, game, source):
        item = game.state.stack[-1]
        self.assertEqual(("A", source.object_id, self._live(game, source).logical_object_id),
                         (item.controller, item.source_object_id, item.context["source_logical_object_id"]))
        self.assertEqual(("land.enter", f"{self.oracle_id}:trigger:front:n2"),
                         (item.context["event"], item.semantic_key))
        self.assertFalse(item.targets)
        return item

    def _assert_pending_first(self, game, source):
        item = self._assert_trigger(game, source)
        self.assertEqual([item.ref, self._live(game, source).logical_object_id, item.semantic_key,
                          game.state.turn_sequence, 1], item.context["pending_resolution_ordinal"])
        self.assertFalse(self._completed(game, source))

    @_capability_validation_snapshot()
    def test_printed_keywords_and_controlled_land_entry(self):
        record = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual((self.name, "{3}{W}{U}{B}{R}", "Legendary Creature — Elf Wizard", "5", "5"),
                         (record.name, record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertFalse(self.db.rulings(record))
        self.assertEqual(
            "Deathtouch, vigilance\nLandfall — Whenever a land you control enters, draw a card. "
            "Then if this is the first time this ability has resolved this turn, reveal cards from the top of "
            "your library until you reveal a creature card. Put that card onto the battlefield and the rest on "
            "the bottom of your library in a random order.", record.oracle_text,
        )
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        keywords, landfall = ir.faces[0].nodes
        self.assertEqual(("printed-keyword-list-v1", "fixed-typed-effect-controlled-land-entry-trigger-v1"),
                         (keywords.template_id, landfall.template_id))
        for index, node in enumerate((keywords, landfall), 1):
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual(index, node.span.line)
            self.assertEqual(record.oracle_text.splitlines()[index - 1], record.oracle_text[node.span.start:node.span.end])
        self.assertEqual({"deathtouch", "vigilance"}, set(keywords.mechanics))
        game, source, land, cards = self._world(820_001, ["Island", "Grizzly Bears", "Mountain"], cast=True)
        other = self.add(game.engine, self.name, seat="B", ref="opposing-landfall")
        self.start(game, source, mana={"C": 3, "W": 1, "U": 1, "B": 1, "R": 1})
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertTrue({"deathtouch", "vigilance"} <= game.engine._combat_keywords(self._live(game, source)))
        self.play_land(game, land)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(0, self.trigger_count(game, other))
        self._assert_trigger(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["hand", "battlefield", "library"], [self._live(game, card).zone for card in cards])
        self._assert_hidden(game, cards[0], cards[2])
        self.replay(game, load=True)

        game, source, _, _ = self._world(820_002, ["Island"])
        source.acquired_control_turn_count = -1
        blocker = self.add(game.engine, "Ornithopter", seat="B")
        blocker.counters["+1/+1"] = 4
        self.start(game, source)
        self.assertEqual(6, game.engine._numeric_stat(blocker.object_id, "toughness"))
        self.attack(game, [(source, "B")])
        self.assertFalse(self._live(game, source).tapped)
        self.until(game, lambda g: g.state.pending_decision is not None
                   and g.state.pending_decision.kind == "combat.blockers")
        self.act_ok(game, "B", {"action_id": "block", "blocks": {blocker.ref: source.ref}})
        self.until(game, lambda g: g.state.phase_index >= 9)
        self.assertEqual("graveyard", self._live(game, blocker).zone)
        self.assertEqual("battlefield", self._live(game, source).zone)
        self.assertFalse(self._live(game, source).tapped)
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_draw_then_only_first_resolution(self):
        from random import Random

        seed = 820_003
        game, source, _, cards = self._world(seed, [
            "Grizzly Bears", "Island", "Sol Ring", "Plains", "Llanowar Elves", "Hill Giant", "Swamp",
        ])
        drawn, one, two, three, hit, next_draw, hidden = cards
        other = self.add(game.engine, self.name, seat="B", ref="other-landfall")
        spell = self.add(game.engine, "Awaken the Woods", zone="hand")
        self.start(game, source, spell, mana={"G": 2, "C": 2})
        identifier = "cast:" + spell.ref
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(identifier, [action["id"] for action in actions])
        request = {"action_id": identifier, "x": 2, "targets": [], "pay": "auto"}
        reject(self, game, "pilot:C", request)
        self.act_ok(game, "A", request)
        self.assertFalse(self.trigger_count(game, source))
        self.resolve_top(game)
        self._order(game)
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertEqual(0, self.trigger_count(game, other))
        self.assertEqual(2, len({item.ref for item in game.state.stack}))
        self.assertFalse(self._completed(game, source))
        self._assert_hidden(game, drawn, one, two, three, hit, next_draw, hidden)
        top = self._assert_trigger(game, source)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(1, len(self._completed(game, source)))
        self.assertEqual("hand", self._live(game, drawn).zone)
        self.assertEqual(("battlefield", "A", False), (self._live(game, hit).zone,
                         self._live(game, hit).controller, self._live(game, hit).tapped))
        self.assertEqual(1, self.trigger_count(game, source))
        prefix = (one, two, three, hit)
        self._assert_landfall_prefix(game, prefix)
        partition, = self._events(game, "library.selection")
        self.assertEqual([c.ref for c in prefix], list(partition.details["objects"]))
        self.assertEqual((4, 1, 3), tuple(partition.details[k] for k in ("looked_count", "selected_count", "remainder_count")))
        bottom = [card.object_id for card in (one, two, three)]
        Random(f"{seed}|A|library-battlefield-selection|{partition.event_id - 1}|{top.ref}").shuffle(bottom)
        self.assertEqual([*bottom, hidden.object_id, next_draw.object_id], game.state.players["A"].zones["library"])
        for seat in "BCD":
            self.assertIn(hit.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self._assert_hidden(game, drawn, next_draw, hidden)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._completed(game, source)))
        self.assertEqual("hand", self._live(game, next_draw).zone)
        self.assertEqual([*bottom, hidden.object_id], game.state.players["A"].zones["library"])
        self._assert_landfall_prefix(game, prefix)
        self.assertFalse(self._events(game, "library.shuffle"))
        self._assert_hidden(game, drawn, next_draw, hidden)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

        game, source, land, cards = self._world(820_004, ["Island", "Dryad Arbor", "Grizzly Bears", "Mountain"])
        self.start(game, source)
        self.play_land(game, land)
        self.resolve_top(game)
        self.assertEqual("battlefield", self._live(game, cards[1]).zone)
        self._assert_trigger(game, source)
        self.assertEqual(1, len(self._completed(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["hand", "battlefield", "hand", "library"], [self._live(game, c).zone for c in cards])
        self.assertEqual(2, len(self._completed(game, source)))
        self._assert_landfall_prefix(game, cards[1:2])
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_countered_copy_and_new_source_history(self):
        game, source, first, cards = self._world(820_005, [
            "Swamp", "Llanowar Elves", "Hill Giant", "Plains", "Grizzly Bears", "Island",
            "Mountain", "Centaur Courser", "Forest",
        ])
        self.add(game.engine, "Exploration")
        self.add(game.engine, "Exploration", ref="third-land-permission")
        lands = [self.add(game.engine, name, zone="hand", ref=f"land-play-{i}")
                 for i, name in enumerate(("Plains", "Island", "Mountain"))]
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B", ref="stifle-payment")
        resonator = self.add(game.engine, "Strionic Resonator")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self.start(game, source, stifle, resonator, blink, mana={"C": 2, "W": 1})
        original = source.logical_object_id
        self.play_land(game, first)
        trigger = self._assert_trigger(game, source)
        self.cast_for(game, "B", stifle, [trigger.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._completed(game, source))
        self._assert_landfall_prefix(game, ())
        self.assertEqual("library", self._live(game, cards[0]).zone)
        self.play_land(game, lands[0])
        self.copy_trigger(game, resonator)
        self.assertTrue(self._live(game, resonator).tapped)
        self.assertFalse(self._completed(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(1, len(self._completed(game, source)))
        self.assertEqual("battlefield", self._live(game, cards[1]).zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", self._live(game, cards[2]).zone)
        self.assertEqual(2, len(self._completed(game, source)))
        self._assert_landfall_prefix(game, cards[1:2])
        self.cast_for(game, "A", blink, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(original, self._live(game, source).logical_object_id)
        self.assertFalse(self._completed(game, source))
        self.play_land(game, lands[1])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._completed(game, source, identity=original)))
        self.assertEqual(1, len(self._completed(game, source)))
        self.assertEqual("battlefield", self._live(game, cards[4]).zone)
        turn = game.state.turn_sequence

        def next_main(current):
            state = current.state
            return (state.turn_sequence > turn and state.active_player == "A"
                    and state.phase == "precombat_main" and state.priority_player == "A")

        def next_main_or_discard(current):
            decision = current.state.pending_decision
            return next_main(current) or (decision is not None and decision.kind == "cleanup.discard")

        for _ in range(len(game.state.turn_order) + 1):
            self.until(game, next_main_or_discard)
            if next_main(game):
                break
            seat, = game.state.pending_decision.actors
            self.assertEqual(game.state.active_player, seat)
            ctx = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
            selected = [row["id"] for row in ctx["hand"][:ctx["count"]]]
            self.assertGreater(ctx["count"], 0)
            self.assertEqual(ctx["count"], len(selected))
            self.act_ok(game, seat, {"action_id": "discard", "cards": selected})
        else:
            self.fail("Did not reach A's next precombat main phase after cleanup")
        self.assertFalse(self._completed(game, source))
        self.assertEqual("hand", self._live(game, cards[5]).zone)
        self.play_land(game, lands[2])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["hand", "battlefield", "library"], [self._live(game, c).zone for c in cards[6:]])
        self.assertEqual(1, len(self._completed(game, source)))
        self.replay(game, load=True)

        game, source, land, cards = self._world(820_006, ["Forest", "Grizzly Bears", "Island", "Llanowar Elves"])
        box = self.add(game.engine, "Mirror Box")
        peer = self.add(game.engine, self.name, ref="second-landfall-source")
        self.start(game, source, box, peer)
        self.play_land(game, land)
        self._order(game)
        self.assertEqual({source.object_id, peer.object_id}, {item.source_object_id for item in game.state.stack})
        self.assertIsNone(self.resolve(game))
        self.assertEqual([1, 1], [len(self._completed(game, s)) for s in (source, peer)])
        self.assertEqual(["hand", "battlefield", "hand", "battlefield"], [self._live(game, c).zone for c in cards])
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_short_library_and_hidden_suffix(self):
        for n, names in enumerate((["Forest"], ["Island", "Forest", "Mountain", "Sol Ring"],
                                   ["Mountain", "Grizzly Bears", "Island", "Plains"])):
            with self.subTest(names=names):
                game, source, land, cards = self._world(820_010 + n, names)
                self.start(game, source)
                self.play_land(game, land)
                self._assert_hidden(game, *cards)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, len(self._completed(game, source)))
                self.assertEqual("hand", self._live(game, cards[0]).zone)
                self._assert_hidden(game, cards[0])
                library = game.state.players["A"].zones["library"]
                if n == 0:
                    self.assertFalse(library)
                    self._assert_landfall_prefix(game, ())
                elif n == 1:
                    self.assertCountEqual([c.object_id for c in cards[1:]], library)
                    self._assert_landfall_prefix(game, cards[1:])
                    for card in cards[1:]:
                        self.assertFalse(self._live(game, card).known_to)
                        self.assertFalse(self._live(game, card).revealed_to)
                else:
                    self.assertEqual("battlefield", self._live(game, cards[1]).zone)
                    self._assert_landfall_prefix(game, cards[1:2])
                    self.assertEqual([cards[3].object_id, cards[2].object_id], library)
                    self._assert_hidden(game, *cards[2:])
                self.assertFalse(self._events(game, "library.shuffle"))
                self.replay(game, load=True)

    @staticmethod
    def _draws(game):
        history = game.state.players["A"].stats.get("cards_drawn_by_turn", {})
        return history.get(str(game.state.turn_sequence), 0)

    @_capability_validation_snapshot()
    def test_draw_replacement_and_entry_resume(self):
        game, source, land, cards = self._world(820_020, [
            "Grizzly Bears", "Sol Ring", "Island", "Forest", "Mirror Image", "Plains",
        ])
        first, second, taken, skipped, image, hidden = cards
        abundance = self.add(game.engine, "Abundance")
        model = self.add(game.engine, "Grizzly Bears", ref="entry-model")
        self.start(game, source, abundance)
        self.play_land(game, land)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        self._assert_pending_first(game, source)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        pick, = [row["id"] for row in options if row["id"] != "draw"]
        request = {"action_id": "choose", "choice": pick}
        reject(self, game, "pilot:D", request)
        reject(self, game, "pilot:A", {**request, "choice": "stale"})
        self.act_ok(game, "A", request)
        self.assertEqual("draw.library_kind", game.state.pending_decision.kind)
        self._assert_hidden(game, *cards)
        self.act_ok(game, "A", {"action_id": "choose", "category": "land"})
        self.assertEqual("draw.library_bottom", game.state.pending_decision.kind)
        self.assertEqual("hand", self._live(game, taken).zone)
        self.assertEqual(0, self._draws(game))
        self._assert_pending_first(game, source)
        game = self.replay(game, load=True)
        reject(self, game, "pilot:A", {"action_id": "order", "order": [hidden.ref, first.ref]})
        self.act_ok(game, "A", {"action_id": "order", "order": [first.ref, second.ref]})
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self._assert_pending_first(game, source)
        self.assertEqual("library", self._live(game, image).zone)
        self._assert_landfall_prefix(game, (skipped, image), replaced_draw=(first, second, taken))
        game = self.replay(game, load=True)
        self._assert_pending_first(game, source)
        self._assert_hidden(game, hidden)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice = next(row["id"] for row in options if model.ref in row["id"] and not row["id"].startswith("decline:"))
        request = {"action_id": "choose", "replacement": choice}
        reject(self, game, "pilot:B", request)
        reject(self, game, "pilot:A", {**request, "replacement": "stale"})
        self.act_ok(game, "A", request)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self._live(game, image).zone)
        self.assertEqual("Grizzly Bears", game.engine.display_name(image.object_id))
        self.assertEqual(0, self._draws(game))
        self.assertEqual(1, len(self._completed(game, source)))
        self._assert_landfall_prefix(game, (skipped, image), replaced_draw=(first, second, taken))
        self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
        self._assert_hidden(game, hidden)
        self.replay(game, load=True)

        game, source, land, cards = self._world(820_021, ["Island", "Llanowar Elves", "Forest"])
        restriction = self.add(game.engine, "Spirit of the Labyrinth", seat="C")
        cantrip = self.add(game.engine, "Reach Through Mists", zone="hand")
        self.start(game, source, restriction, cantrip, mana={"U": 1})
        self.cast_for(game, "A", cantrip)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, self._draws(game))
        self.play_land(game, land)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, self._draws(game))
        self.assertEqual(["hand", "battlefield", "library"], [self._live(game, c).zone for c in cards])
        self.assertEqual(1, len(self._completed(game, source)))
        self._assert_hidden(game, cards[0], cards[2])
        self.replay(game, load=True)

    def _original(self):
        report, semantic = register_card(self.db, self.registry, self.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        programs = semantic.programs_for_oracle(self.oracle_id)
        self.assertCountEqual(["static:front:n1", "trigger:front:n2"], [p.ability_id for p in programs])
        trigger, = [p for p in programs if p.event == "land.enter"]
        return trigger

    def _malformed(self, program, changes):
        from copy import deepcopy
        from quorune.rules.ability_resolution_ordinal_shapes import first_ability_reveal_runtime_dependencies

        mutated = deepcopy(program)
        for name, value in changes.items():
            setattr(mutated, name, value)
        with self.assertRaises(ValueError):
            first_ability_reveal_runtime_dependencies(mutated)
        check = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(check["strict"], check)
        self.assertTrue(any(b.startswith("runtime_same_target_replacement:invalid:") for b in check["blockers"]))

    def _withdraw(self, program, original, owner):
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        from quorune.rules.evidence import (
            DEFAULT_CAPABILITY_EVIDENCE, capability_evidence_fingerprint, validate_capability_evidence_index,
        )
        from quorune.rules.evidence_storage import read_evidence_document

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == owner).update(
            status="blocked", blockers=["Landfall dependency withdrawn"],
        )
        blocked = CapabilityRegistry(raw)
        proof = read_evidence_document(DEFAULT_CAPABILITY_EVIDENCE)
        proof["registry_fingerprint"] = blocked.fingerprint
        proof["fingerprint"] = capability_evidence_fingerprint(proof)
        blocked.mark_evidence_verified(validate_capability_evidence_index(proof, registry=blocked))
        self.assertFalse(blocked.closure((owner,), profile=PROFILE).trusted)
        ir = compile_oracle_card(original, capability_registry=blocked, capability_profile=PROFILE)
        self.assertNotEqual("exact", ir.status)
        self.assertFalse(next(node for node in ir.faces[0].nodes if node.node_id == "front:n2").exact)
        checked = bind_semantic_program_runtime(program, capability_registry=blocked, profile=PROFILE)
        self.assertFalse(checked["strict"])
        self.assertTrue(self.registry.closure((owner,), profile=PROFILE).trusted)
        if owner != "zone.draw.library_to_hand":
            control = compile_oracle_card(self.db.lookup("Reach Through Mists"), capability_registry=blocked,
                                          capability_profile=PROFILE)
            self.assertEqual("exact", control.status, control.material_residuals)
        if owner == FIRST_LAND_ENTRY_REVEAL_CAPABILITY:
            self.assertEqual("exact", compile_oracle_card(
                self.db.lookup(NISSA), capability_registry=blocked, capability_profile=PROFILE,
            ).status)

    @_capability_validation_snapshot()
    def test_ordinal_shape_denials_and_authority(self):
        from copy import deepcopy
        from quorune.ability_resolution_ordinal import validate_first_ability_reveal
        from quorune.rules.ability_resolution_ordinal_shapes import first_ability_reveal_runtime_dependencies

        original = self.db.by_oracle_id(self.oracle_id)
        program = self._original()
        draw, wrapper = program.effects
        self.assertEqual({"op": "draw", "count": 1, "player": "$controller", "private": True}, draw)
        self.assertEqual(1, wrapper["condition"]["ordinal"])
        self.assertIsNone(wrapper["resolution_ordinal"])
        child, = validate_first_ability_reveal(wrapper)
        self.assertEqual(("matching", 1, "battlefield", False, "library_bottom", "random"),
                         tuple(child[k] for k in ("selection", "stop_count", "selected_destination", "entry_tapped",
                                                  "remainder_destination", "remainder_order")))
        for key, value in (("count", True), ("count", 2), ("private", 1), ("private", False), ("player", "$opponent")):
            with self.subTest(prefix=key, value=value):
                self._malformed(program, {"effects": [{**draw, key: value}, wrapper]})
        for key, value in (("schema_version", True), ("stop_count", True), ("stop_count", 2), ("entry_tapped", 0),
                           ("selection", "optional"), ("selected_destination", "hand"), ("player", "$target.0"),
                           ("remainder_order", "chosen"), ("remainder_destination", "graveyard")):
            with self.subTest(child=key, value=value):
                forged = {**wrapper, "effects": [{**child, key: value}]}
                self._malformed(program, {"effects": [draw, forged]})
        nested = deepcopy(child)
        nested["predicate_groups"][0][0]["types_any"] = ["land"]
        for changed in ({"condition": {**wrapper["condition"], "ordinal": True}},
                        {"condition": {**wrapper["condition"], "ordinal": 2}},
                        {"condition": {**wrapper["condition"], "schema_version": True}},
                        {"resolution_ordinal": 1}, {"effects": [nested]}, {"effects": [child, child]}):
            self._malformed(program, {"effects": [draw, {**wrapper, **changed}]})
        for changed in ({"event": "permanent.enter"}, {"event_condition": None}, {"active_zone": "graveyard"},
                        {"effects": [wrapper]}, {"effects": [wrapper, draw]}, {"effects": [draw]},
                        {"effects": [{"op": "offer_optional_effect", "player": "$controller", "effects": [wrapper]}]},
                        {"target_schema": {"count": 1, "zones": ["player"]}}, {"cost_schema": {"text": "{T}"}}):
            self._malformed(program, changed)
        bound = {**wrapper, "player": "A", "resolution_ordinal": 1, "effects": [{**child, "player": "A"}]}
        self.assertEqual("A", validate_first_ability_reveal(bound, bound=True)[0]["player"])
        for ordinal in (None, True, 0, -1, "1"):
            with self.assertRaises(ValueError):
                validate_first_ability_reveal({**bound, "resolution_ordinal": ordinal}, bound=True)
        for old, new in (("a land you control", "a land an opponent controls"), ("draw a card", "draw two cards"),
                         ("the first time", "the third time"), ("a creature card", "a nonland card"),
                         ("Put that card", "You may put that card"), ("onto the battlefield", "into your hand"),
                         ("in a random order", "in any order")):
            with self.subTest(neighbor=new):
                altered = replace(original, oracle_text=original.oracle_text.replace(old, new))
                ir = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(any(FIRST_LAND_ENTRY_REVEAL_CAPABILITY in node.capability_dependencies
                                     for node in ir.faces[0].nodes))
        required = set(first_ability_reveal_runtime_dependencies(program))
        self.assertIn(FIRST_LAND_ENTRY_REVEAL_CAPABILITY, required)
        self.assertNotIn("library.reveal.announced_permanent_set", program.capability_closure["reachable"])
        self.assertTrue(required <= set(program.capability_dependencies))
        self.assertEqual(2, self.registry.capability(FIRST_LAND_ENTRY_REVEAL_CAPABILITY)["version"])
        self._withdraw(program, original, "zone.change.destination_replacement")
        for owner in sorted(required):
            with self.subTest(withdrawn=owner):
                self._withdraw(program, original, owner)
                deps = sorted(set(program.capability_dependencies) - {owner})
                omitted = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                check = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(check["strict"])
                self.assertIn(f"capability:undeclared_runtime_dependency:{owner}", check["blockers"])
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])

    @_capability_validation_snapshot()
    def test_reveal_owner_omission_and_restore(self):
        from quorune.semantic_choices import reveal_until_library_selection as owner

        original = self.db.by_oracle_id(self.oracle_id)
        with patch("quorune.compiler.resolution_condition_templates.first_ability_reveal_trigger_result",
                   return_value=None) as missing:
            ir = compile_oracle_card(original, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertTrue(missing.called)
            self.assertNotEqual("exact", ir.status)
            self.assertTrue(ir.faces[0].nodes[0].exact)
        self._original()
        for omit in (False, True, False):
            game, source, land, cards = self._world(820_025, ["Island", "Plains", "Grizzly Bears", "Forest"])
            self.start(game, source)
            self.play_land(game, land)
            self._assert_trigger(game, source)
            if omit:
                with patch.object(owner, "reveal_until_partition", return_value=(None, None)) as missing:
                    self.assertIsNone(self.resolve(game))
                    missing.assert_called_once()
            else:
                self.assertIsNone(self.resolve(game))
            self.assertEqual("hand", self._live(game, cards[0]).zone)
            self.assertEqual(1, len(self._completed(game, source)))
            self.assertEqual("library" if omit else "battlefield", self._live(game, cards[2]).zone)
            self._assert_landfall_prefix(game, () if omit else cards[1:3])
            self.assertEqual(0 if omit else 1, len(self._events(game, "library.selection")))
            self._assert_hidden(game, cards[0], cards[3])
            if not omit:
                self.replay(game, load=True)
