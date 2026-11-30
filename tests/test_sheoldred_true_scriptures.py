"""Native choices, physical face changes and v3 replay for the original transform Saga."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


NAME = "Sheoldred // The True Scriptures"
BACK = "The True Scriptures"


class SheoldredSagaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "sheoldred-true-scriptures.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/sheoldred-true-scriptures-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Linked Saga witness", [
            DeckEntry("Sliver Hivelord", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Sliver Hivelord"])

    def live(self, game, card):
        return game.state.cards[card.object_id]

    def act(self, game, seat, **command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, **command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def hidden_replay(self, game, hidden):
        for seat in game.engine.active_seats:
            visible = json.dumps(game.packet("pilot:" + seat, full=True))
            if seat != hidden.owner:
                self.assertNotIn(hidden.ref, visible)
                self.assertNotIn(hidden.object_id, visible)
        return self.replay(game, load=True)

    def add_yard(self, game, seat, amount):
        for index in range(amount):
            self.add(game.engine, "Plains", seat=seat, zone="graveyard", ref=f"yard-{seat}-{index}")

    def add_front(self, game, *, seat="A"):
        source = self.add(game.engine, NAME, seat=seat, ref="sheoldred-front")
        source.active_face = "Sheoldred"
        return source

    def activate_front(self, game, source, *, available=True):
        self.priority(game, "A")
        abilities = game.engine._activated_abilities(self.live(game, source))
        ability, = [entry for entry in abilities if entry.cost_text == "{4}{B}"]
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        if not available:
            self.reject(game, "A", action_id=action_id)
            return
        self.reject(game, "D", action_id=action_id)
        self.act(game, "A", action_id=action_id)
        item = game.state.stack[-1]
        self.assertEqual(("activated_ability", "A", source.object_id, []),
                         (item.kind, item.controller, item.source_object_id, item.targets))

    def chapter(self, game, source, number):
        item, = [row for row in game.state.stack if row.source_object_id == source.object_id
                 and row.context.get("event") == f"saga.chapter.{number}"]
        return item

    def proliferate_saga(self, game, plan, source):
        self.cast(game, "A", plan)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("proliferate", game.packet("pilot:A", full=True)["decision"]["ctx"]["operation"])
        self.reject(game, "C", action_id="choose", objects=[source.ref])
        self.act(game, "A", action_id="choose", objects=[source.ref])

    def test_actual_front_sacrifice_is_apnap_nontoken_and_simultaneous(self):
        game = self.session(71403101)
        source = self.add(game.engine, NAME, zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", ref="borrowed-creature")
        walker = self.add(game.engine, "Jace Beleren", ref="borrowed-planeswalker")
        walker.counters["loyalty"] = 4
        for card, seat in ((creature, "B"), (walker, "C")):
            game.engine.change_control(card.object_id, seat, reason="fixture control")
        stays = self.add(game.engine, "Grizzly Bears", ref="own-creature")
        token_walker_ref, = game.engine.create_token("B", name="Jace Token",
            characteristics={"type_line": "Token Planeswalker — Jace", "loyalty": "4"})
        token_walker = game.engine._resolve_object("B", token_walker_ref, zones={"battlefield"})
        token_walker.counters["loyalty"] = 4
        token_creature_ref, = game.engine.create_token("D", name="Bear Token",
            characteristics={"type_line": "Token Creature — Bear", "power": "2", "toughness": "2"})
        token_creature = game.engine._resolve_object("D", token_creature_ref, zones={"battlefield"})
        private = self.add(game.engine, "Humble", seat="D", zone="hand", ref="private-sacrifice-seat")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "B": 2})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertEqual("choice.apnap", self.resolve(game).kind)
        self.assertIn("menace", game.engine._combat_keywords(self.live(game, source)))
        self.assertEqual(["pilot:B"], game.pending_principals())
        self.reject(game, "A", action_id="choose", cards=[creature.ref])
        self.reject(game, "B", action_id="choose", cards=[token_walker.ref])
        self.reject(game, "B", action_id="choose", cards=[stays.ref])
        self.act(game, "B", action_id="choose", cards=[creature.ref])
        self.assertEqual(["pilot:C"], game.pending_principals())
        self.assertEqual([creature.ref], game.packet("pilot:C", full=True)["decision"]["ctx"]["prior_public_choices"]["B"])
        self.assertEqual("battlefield", self.live(game, creature).zone)
        game = self.hidden_replay(game, private)
        self.act(game, "C", action_id="choose", cards=[walker.ref])
        self.assertEqual(("permanent.composition_order", ["pilot:A"]),
                         (game.state.pending_decision.kind, game.pending_principals()))
        self.assertTrue(all(self.live(game, row).zone == "battlefield" for row in (creature, walker)))
        game = self.hidden_replay(game, private)
        self.reject(game, "C", action_id="order", cards=[walker.ref, creature.ref])
        self.act(game, "A", action_id="order", cards=[walker.ref, creature.ref])
        self.assertEqual([walker.object_id, creature.object_id], game.state.players["A"].zones["graveyard"])
        self.assertTrue(all(self.live(game, row).zone == "battlefield" for row in (token_walker, token_creature, stays)))
        self.hidden_replay(game, private)

    def test_actual_activation_checks_one_opponent_once_and_returns_to_the_owner(self):
        game = self.session(71403102)
        source = self.add_front(game, seat="B")
        game.engine.change_control(source.object_id, "A", reason="fixture borrowed Sheoldred")
        self.add_yard(game, "A", 8)
        self.add_yard(game, "B", 4)
        self.add_yard(game, "C", 4)
        sculpt = self.add(game.engine, "Mind Sculpt", zone="hand")
        crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
        interrupt = self.add(game.engine, "Lightning Bolt", zone="hand")
        hidden = self.add(game.engine, "Humble", seat="D", zone="hand", ref="private-transform-entry")
        for row in (source, sculpt, crypt, interrupt):
            self.assert_closed(game, row)
        self.prepare(game, mana={"C": 5, "B": 1, "U": 1, "R": 1})
        self.checkpoint(game)
        self.activate_front(game, source, available=False)
        before = len(game.state.players["B"].zones["graveyard"])
        self.cast(game, "A", sculpt, ["B"])
        self.resolve_top(game)
        self.assertEqual(before + 7, len(game.state.players["B"].zones["graveyard"]))
        self.cast(game, "A", interrupt, ["D"])
        self.activate_front(game, source, available=False)
        self.resolve_top(game)
        original = self.live(game, source).logical_object_id
        self.activate_front(game, source)
        self.priority(game, "B")
        ability = next(entry for entry in game.engine._activated_abilities(self.live(game, crypt)) if entry.sacrifice_source)
        self.act(game, "B", action_id=f"activate:{crypt.ref}:{ability.ability_id}", targets=["B"])
        self.resolve_top(game)
        self.assertFalse(game.state.players["B"].zones["graveyard"])
        game = self.hidden_replay(game, hidden)
        self.resolve_top(game)
        current = self.live(game, source)
        self.assertEqual(("battlefield", BACK, "B", "B", {"lore": 1}),
                         (current.zone, current.active_face, current.owner, current.controller, current.counters))
        self.assertNotEqual(original, current.logical_object_id)
        self.assertEqual("B", self.chapter(game, source, 1).controller)
        self.hidden_replay(game, hidden)

    def test_actual_activated_transform_leaves_a_departed_source_in_hand(self):
        game = self.session(71403103)
        source = self.add_front(game)
        self.add_yard(game, "B", 8)
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.prepare(game, mana={"C": 4, "B": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.activate_front(game, source)
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("hand", self.live(game, source).zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_complete_faces_and_distinct_typed_programs_fail_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.linked_exile_return_shapes import SAGA_GRAVEYARD_CREATURES_RETURN_CAPABILITY as CHAPTER
        from quorune.rules.ordered_opponent_creature_sacrifice import NONTOKEN_CAPABILITY as SACRIFICE
        from test_controller_creature_keyword_absence import register_card

        original = self.db.lookup(NAME, fuzzy=False)
        ir = compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        admitted, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        programs = {program.event: program for program in semantics.programs_for_oracle(original.oracle_id)}
        for event, cap in (("permanent.enter.self", SACRIFICE), ("saga.chapter.3", CHAPTER)):
            program = programs[event]
            deps = [dep for dep in program.capability_dependencies if dep != cap]
            denied = replace(program, capability_dependencies=deps,
                capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            result = bind_semantic_program_runtime(denied, capability_registry=self.registry, profile="commander_review")
            self.assertIn("capability:undeclared_runtime_dependency:" + cap, result["blockers"])
        terminal = programs["saga.chapter.3"]
        edit = replace(terminal, effects=list(reversed(terminal.effects)))
        self.assertFalse(bind_semantic_program_runtime(edit, capability_registry=self.registry, profile="commander_review")["strict"])
        entry = programs["permanent.enter.self"]
        effect, = entry.effects
        edit = replace(entry, effects=[{**effect, "predicate": {**effect["predicate"], "token": True}}])
        self.assertFalse(bind_semantic_program_runtime(edit, capability_registry=self.registry, profile="commander_review")["strict"])

    def test_actual_three_chapters_destroy_discard_mill_and_return_front_in_order(self):
        game = self.session(71403104)
        source = self.add_front(game)
        self.add_yard(game, "B", 8)
        creatures = tuple(self.add(game.engine, "Grizzly Bears", seat=seat, zone="graveyard",
                                   ref=f"creature-in-{seat}-graveyard") for seat in "ACD")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="chapter-one-destroy")
        ignored = self.add(game.engine, "Jace Beleren", seat="C", ref="chapter-one-skip")
        ignored.counters["loyalty"] = 4
        aura = self.add(game.engine, "Rancor", seat="D", zone="graveyard", ref="noncreature-aura")
        plans = tuple(self.add(game.engine, "Contentious Plan", zone="hand", ref=f"lore-proliferate-{n}") for n in (2, 3))
        private = self.add(game.engine, "Humble", seat="B", zone="hand", ref="secret-opponent-discard")
        for object_id in tuple(game.state.players["D"].zones["hand"])[2:]:
            game.engine.move_card(object_id, "library", reason="fixture short hand", log=False)
        for card in (source, *plans):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 6, "B": 1, "U": 2})
        self.checkpoint(game)
        self.activate_front(game, source)
        self.resolve_top(game)
        self.assertEqual(1, self.live(game, source).counters["lore"])
        self.chapter(game, source, 1)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.reject(game, "B", action_id="choose", targets=[target.ref])
        self.act(game, "A", action_id="choose", targets=[target.ref])
        self.resolve_top(game)
        self.assertEqual(("graveyard", "battlefield"), (self.live(game, target).zone, self.live(game, ignored).zone))

        self.proliferate_saga(game, plans[0], source)
        self.chapter(game, source, 2)
        self.assertEqual("choice.apnap", self.resolve(game).kind)
        self.assertEqual(["pilot:B"], game.pending_principals())
        extras = [game.state.cards[oid].ref for oid in game.state.players["B"].zones["hand"] if oid != private.object_id]
        private_b = [private.ref, *extras[:2]]
        self.reject(game, "B", action_id="choose", cards=private_b[:2])
        self.act(game, "B", action_id="choose", cards=private_b)
        self.assertEqual("hand", self.live(game, private).zone)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
        game = self.hidden_replay(game, private)
        before = {seat: len(game.state.players[seat].zones["library"]) for seat in "BCD"}
        self.assertEqual(["pilot:C"], game.pending_principals())
        self.act(game, "C", action_id="choose", cards=[
            game.state.cards[oid].ref for oid in game.state.players["C"].zones["hand"][:3]
        ])
        if game.state.pending_decision.kind == "choice.apnap":
            self.assertEqual(["pilot:D"], game.pending_principals())
            self.act(game, "D", action_id="choose", cards=[
                game.state.cards[oid].ref for oid in game.state.players["D"].zones["hand"]
            ])
        self.assertEqual("graveyard", self.live(game, private).zone)
        for seat in "BCD":
            self.assertEqual(before[seat] - 3, len(game.state.players[seat].zones["library"]))
        self.assertEqual([], game.state.players["D"].zones["hand"])

        original = self.live(game, source).logical_object_id
        self.proliferate_saga(game, plans[1], source)
        self.chapter(game, source, 3)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        current = self.live(game, source)
        self.assertEqual(("battlefield", "Sheoldred", "A", {}), (current.zone, current.active_face, current.controller, current.counters))
        self.assertNotEqual(original, current.logical_object_id)
        self.assertTrue(all((self.live(game, card).zone, self.live(game, card).controller) == ("battlefield", "A")
                            for card in (*creatures, target)))
        self.assertEqual("graveyard", self.live(game, aura).zone)
        entry = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(["permanent.enter"], [row.context["event"] for row in entry])
        self.replay(game, load=True)

    def test_actual_chapter_three_cannot_blink_its_reanimated_new_incarnation(self):
        game = self.session(71403105)
        source = self.add(game.engine, NAME, seat="B")
        self.live(game, source).active_face = BACK
        self.live(game, source).counters["lore"] = 2
        game.engine.change_control(source.object_id, "A", reason="fixture borrowed Saga")
        plan = self.add(game.engine, "Contentious Plan", zone="hand")
        removal = self.add(game.engine, "Disenchant", seat="C", zone="hand")
        other = self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard")
        private = self.add(game.engine, "Humble", seat="D", zone="hand", ref="private-removed-saga")
        self.prepare(game, mana={"C": 1, "U": 1})
        game.state.players["C"].mana_pool.update(C=1, W=1)
        self.checkpoint(game)
        self.proliferate_saga(game, plan, source)
        self.chapter(game, source, 3)
        previous = self.live(game, source).zone_change_counter
        self.cast(game, "C", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.live(game, source).zone)
        game = self.hidden_replay(game, private)
        self.resolve_top(game)
        face = self.live(game, source)
        self.assertEqual(("battlefield", "A", "B", previous + 2),
                         (face.zone, face.controller, face.owner, face.zone_change_counter))
        self.assertEqual("Sheoldred", game.engine.display_name(source.object_id))
        self.assertEqual(("battlefield", "A"), (self.live(game, other).zone, self.live(game, other).controller))
        self.hidden_replay(game, private)

    def test_withdrawing_the_ordered_lowerings_reopens_the_original_clauses(self):
        card = self.db.lookup(NAME, fuzzy=False)
        with patch("quorune.compiler.saga_chapter_nodes._graveyard_creatures_and_front_return_chapter", return_value=None):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual(1, len(ir.material_residuals))
        self.assertIn("front face up", ir.material_residuals[0].text)
        with patch("quorune.compiler.affected_player_sacrifice_templates.ordered_opponent_creature_sacrifice_template",
                   return_value=None):
            changed = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertFalse(any("choice.affected_player.ordered_nontoken_creature_or_planeswalker" in node.capability_dependencies
                             for face in changed.faces for node in face.nodes))
