"""The original nonland target keeps its owner through shuffle and draw."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.target_controller_information import target_owner_reference
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


ORIGINAL = "Oblation"


class TargetOwnerShuffleAndDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "target-owner-shuffle-and-draw.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/target-owner-shuffle-and-draw-cards.json",
            ROOT / "tests/fixtures/spell-artifact-enchantment-shuffle.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Target owner shuffle and draw", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_original_keeps_exact_nonland_target_and_two_owner_draws(self):
        binding, semantics = register_card(self.db, self.registry, ORIGINAL)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        record = self.db.lookup(ORIGINAL, fuzzy=False)
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual(("resolve", "stack"), (program.event, program.active_zone))
        expected = direct_permanent_target_spec("target nonland permanent").to_target_schema()
        self.assertEqual(expected, program.target_schema)
        shuffle, draw = program.effects
        self.assertEqual({"op": "shuffle_into_library", "card": "$target.0"}, shuffle)
        self.assertEqual(("draw", target_owner_reference(), 2), (draw["op"], draw["player"], draw["count"]))
        self.assertLessEqual({"resolution.target_owner_information", "target.revalidate_resolution",
                              "zone.draw.library_to_hand"}, set(program.capability_dependencies))
        for parts in (
            {"effects": [shuffle, {**draw, "count": 3}]},
            {"effects": [shuffle, {**draw, "player": "$controller"}]},
            {"effects": [shuffle]},
            {"target_schema": direct_permanent_target_spec("target permanent").to_target_schema()},
        ):
            with self.subTest(parts=parts):
                result = bind_semantic_program_runtime(
                    replace(program, **parts), capability_registry=self.registry, profile="commander_review",
                )
                self.assertFalse(result["strict"], result)
        for text in (
            record.oracle_text.replace("owner", "controller"),
            record.oracle_text.replace("nonland permanent", "permanent"),
            record.oracle_text.replace("two cards", "three cards"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(record, oracle_text=text), capability_registry=self.registry,
            ).status)

    def shuffle_count(self, game, seat):
        return game.state.players[seat].stats.get("shuffle_count", 0)

    def test_standalone_shuffle_requires_the_exact_permanent_filter_and_no_draw(self):
        binding, semantics = register_card(self.db, self.registry, "Deglamer")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        card = self.db.lookup("Deglamer", fuzzy=False)
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(["artifact", "enchantment"], list(program.target_schema["types_any"]))
        self.assertEqual([{"op": "shuffle_into_library", "card": "$target.0"}], list(program.effects))
        for change in ({"target_schema": direct_permanent_target_spec("target nonland permanent").to_target_schema()},
                       {"target_schema": {**program.target_schema, "count": True}},
                       {"event": "permanent.enter.self", "active_zone": "battlefield"}):
            result = bind_semantic_program_runtime(replace(program, **change),
                capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        wrong = replace(card, oracle_text=card.oracle_text.replace("Its owner", "Its controller"))
        self.assertNotEqual("exact", compile_oracle_card(wrong, capability_registry=self.registry).status)

    def test_actual_artifact_or_enchantment_shuffles_only_its_owners_library(self):
        for name, subject in (("Deglamer", "Ornithopter"), ("Unravel the Aether", "Fervor")):
            with self.subTest(name=name):
                game = self.session(70124224)
                source = self.add(game.engine, name, zone="hand")
                target = self.add(game.engine, subject, seat="B")
                invalid = self.add(game.engine, "Runeclaw Bear", seat="C")
                game.engine.change_control(target.object_id, "C")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "G": 1})
                self.checkpoint(game)
                offer = self.action(game, "A", source)
                self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
                self.assertNotIn(invalid.ref, offer["target_schema"]["legal_refs"])
                before = authoritative_state_hash(game.state)
                denied = game.act("pilot:A", {"action_id": offer["id"], "targets": [invalid.ref], "pay": "auto"})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast_for(game, "A", source, [target.ref])
                game = self.replay(game, load=True)
                shuffles = {seat: self.shuffle_count(game, seat) for seat in "ABC"}
                hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABC"}
                self.assertIsNone(self.resolve(game))
                self.assertIn(target.object_id, game.state.players["B"].zones["library"])
                shuffles["B"] += 1
                self.assertEqual(shuffles, {seat: self.shuffle_count(game, seat) for seat in "ABC"})
                self.assertEqual(hands, {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABC"})
                self.replay(game, load=True)

    def test_actual_aether_illegal_target_prevents_the_shuffle(self):
        game = self.session(70124225)
        source = self.add(game.engine, "Unravel the Aether", zone="hand")
        target = self.add(game.engine, "Ornithopter", seat="B")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.prepare(game, mana={"C": 1, "G": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source, [target.ref])
        self.cast_for(game, "B", removal, [target.ref])
        self.resolve_top(game)
        before = self.shuffle_count(game, "B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual(before, self.shuffle_count(game, "B"))
        self.replay(game, load=True)

    def test_actual_aether_shuffles_even_when_the_token_ceases_to_exist(self):
        game = self.session(70124226)
        source = self.add(game.engine, "Unravel the Aether", zone="hand")
        producer = self.add(game.engine, "Servo Exhibition", zone="hand")
        self.assert_closed(game, producer)
        self.prepare(game, mana={"C": 2, "W": 1, "G": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", producer, reserve={"C": 1, "G": 1})
        self.resolve_top(game)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        before = self.shuffle_count(game, "A")
        self.cast_for(game, "A", source, [tokens[0].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, self.shuffle_count(game, "A"))
        self.assertNotIn(tokens[0].object_id, game.state.players["A"].zones["library"])
        self.assertEqual("battlefield", game.state.cards[tokens[1].object_id].zone)
        self.replay(game, load=True)

    def test_actual_stolen_permanent_is_shuffled_before_its_owner_draws_from_the_short_library(self):
        game = self.session(70124221)
        source = self.add(game.engine, ORIGINAL, zone="hand")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        target = self.add(game.engine, "Runeclaw Bear", seat="B", ref="oblation-stolen-target")
        land = self.add(game.engine, "Island", seat="B", ref="oblation-excluded-land")
        for object_id in tuple(game.state.players["B"].zones["library"][:-1]):
            game.engine.move_card(object_id, "exile", log=False, semantic_events=False)
        for card in (source, steal):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 4, "R": 1, "W": 1})
        self.checkpoint(game)

        self.cast_for(game, "A", steal, [target.ref], reserve={"C": 2, "W": 1})
        self.resolve_top(game)
        live = game.state.cards[target.object_id]
        self.assertEqual(("B", "A"), (live.owner, live.controller))
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        self.assertNotIn(land.ref, offer["target_schema"]["legal_refs"])
        command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [land.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        a_hand, b_hand = (len(game.state.players[seat].zones["hand"]) for seat in ("A", "B"))
        a_shuffle, b_shuffle = (self.shuffle_count(game, seat) for seat in ("A", "B"))
        self.assertEqual(1, len(game.state.players["B"].zones["library"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertIn(target.object_id, game.state.players["B"].zones["hand"])
        self.assertEqual((a_hand, b_hand + 2),
                         tuple(len(game.state.players[seat].zones["hand"]) for seat in ("A", "B")))
        self.assertEqual((a_shuffle, b_shuffle + 1), tuple(self.shuffle_count(game, seat) for seat in ("A", "B")))
        self.assertEqual([], game.state.players["B"].zones["library"])
        self.replay(game, load=True)

    def test_actual_commander_replacement_preserves_the_owners_shuffle_and_draw_after_load(self):
        game = self.session(70124222)
        source = self.add(game.engine, ORIGINAL, zone="hand")
        commander_id, = game.state.players["B"].zones["command"]
        commander = game.state.cards[commander_id]
        self.assert_closed(game, source)
        self.prepare(game, active="B", actor="B", mana={"W": 1})
        game.state.players["A"].mana_pool.update({"C": 2, "W": 1})
        self.checkpoint(game)
        self.cast(game, "B", commander)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[commander_id].zone)
        self.cast_for(game, "A", source, [commander.ref])

        before_hand = len(game.state.players["B"].zones["hand"])
        before_library = len(game.state.players["B"].zones["library"])
        before_shuffle = self.shuffle_count(game, "B")
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual(before_shuffle, self.shuffle_count(game, "B"))
        self.assertEqual(before_hand, len(game.state.players["B"].zones["hand"]))
        rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        option, = [row["id"] for row in rows
                    if "commander" in (row["id"] + row.get("label", "")).casefold()
                    and not row["id"].startswith("decline:")]
        command = {"action_id": "choose", "replacement": option}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("command", game.state.cards[commander_id].zone)
        self.assertEqual(before_shuffle + 1, self.shuffle_count(game, "B"))
        self.assertEqual(before_hand + 2, len(game.state.players["B"].zones["hand"]))
        self.assertEqual(before_library - 2, len(game.state.players["B"].zones["library"]))
        self.replay(game, load=True)

    def test_actual_bounce_of_the_only_target_prevents_both_shuffle_and_draw(self):
        game = self.session(70124223)
        source = self.add(game.engine, ORIGINAL, zone="hand")
        target = self.add(game.engine, "Runeclaw Bear", seat="B")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        for card in (source, removal):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "W": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source, [target.ref])
        self.cast_for(game, "B", removal, [target.ref])
        self.resolve_top(game)

        before = {seat: (tuple(game.state.players[seat].zones["library"]), self.shuffle_count(game, seat),
                         len(game.state.players[seat].zones["hand"])) for seat in ("A", "B")}
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual(before, {seat: (tuple(game.state.players[seat].zones["library"]),
                                       self.shuffle_count(game, seat),
                                       len(game.state.players[seat].zones["hand"])) for seat in ("A", "B")})
        self.replay(game, load=True)
