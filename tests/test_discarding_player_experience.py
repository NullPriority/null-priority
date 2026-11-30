"""A source attack counts committed distinct discarding players."""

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
from quorune.rules.experience_results import EXPERIENCE_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Azula, Ruthless Firebender"
FIXTURE = ROOT / "tests/fixtures/discarding-player-experience-cards.json"


class DiscardingPlayerExperienceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        work = Path(cls.temp.name)
        root = ROOT / "tests/fixtures"
        base = root / "bound-effect-program-cards.json"
        main = {row["name"] for row in json.loads(base.read_bytes())["cards"]}
        neighbors = []
        for name, file in (("Mind Rot", "additional-conditional-modifier-cards.json"),
                           ("Swamp", "activation-restriction-material-cards.json"),
                           ("Mountain", "activation-result-views-cards.json")):
            if name not in main:
                card, = (row for row in json.loads((root / file).read_bytes())["cards"] if row["name"] == name)
                neighbors.append(card)
        subset = work / "neighbors.json"
        subset.write_text(json.dumps({"schema_version": 1, "cards": neighbors, "rulings": []}), encoding="utf8")
        db = work / "experience.sqlite3"
        build_fixture_database([base, FIXTURE, subset], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cmd = "Generic Bound Commander"
        cls.deck = DeckDefinition("Discard and experience", [DeckEntry(cmd, 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], [cmd])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_exact_experience_results_require_distinct_discarders_and_original_power_shape(self):
        record = self.db.lookup(CARD, fuzzy=False)

        def compile(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

        result = compile(record)
        self.assertEqual("exact", result.status, result.material_residuals)
        self.assertEqual(2, sum(EXPERIENCE_CAPABILITY in node.capability_dependencies for node in result.faces[0].nodes))
        for before, after in (("each player who discarded", "each card you discarded"),
                              ("experience counter you have", "experience counter an opponent of your choice has"),
                              ("gains menace", "gains trample")):
            changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
            with self.subTest(after=after):
                self.assertNotEqual("exact", compile(changed).status)

    def choose(self, game, seat, **values):
        response = {"action_id": "choose", **values}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", response).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, response)
        self.assertTrue(result.ok, result.summary)

    def test_native_attack_counts_each_discarder_once_and_activation_uses_experience(self):
        for accepted, expected in ((True, 2), (False, 1)):
            with self.subTest(accepted=accepted):
                game = self.session(701900100 + int(accepted))
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, CARD)
                rot = self.add(game.engine, "Mind Rot", zone="hand")
                self.add(game.engine, "Swamp")
                self.add(game.engine, "Mountain")
                for card in (source, rot):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"B": 1, "C": 2})
                self.checkpoint(game)
                self.cast_for(game, "A", rot, ["B"])
                pending = self.resolve(game)
                self.assertEqual(("choice.apnap", ["B"]), (pending.kind, pending.actors))
                viewed = game.packet("pilot:B", full=True)["decision"]["ctx"]
                self.choose(game, "B", cards=viewed["options"][:2])
                self.assertIsNone(self.resolve(game))
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                attack = game.act("pilot:A", {"action_id": "attack", "attacks": {source.ref: "B"}})
                self.assertTrue(attack.ok, attack.summary)
                if game.state.pending_decision.kind == "trigger.order":
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                    ordered = game.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in rows]})
                    self.assertTrue(ordered.ok, ordered.summary)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                self.choose(game, "A", choice="apply" if accepted else "decline")
                if accepted:
                    pending = self.resolve(game)
                    self.assertEqual(("choice.apnap", ["A"]), (pending.kind, pending.actors))
                    viewed = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    for viewer in ("B", "C", "D"):
                        audience = json.dumps(game.packet("pilot:" + viewer, full=True))
                        self.assertNotIn(viewed["options"][0], audience)
                    self.choose(game, "A", cards=viewed["options"][:1])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, game.state.players["A"].counters.get("experience", 0))
                self.priority(game, "A")
                action = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                              if row["id"].startswith("activate:" + source.ref + ":"))
                activated = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(activated.ok, activated.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertIn("menace", game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.assertEqual((3 + expected, 3 + expected), tuple(
                    game.engine._numeric_stat(source.object_id, key) for key in ("power", "toughness")
                ))
                self.replay(game, load=True)


MEREN = "Meren of Clan Nel Toth"


class ExperienceGraveyardReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "experience-graveyard-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/meren-clan-nel-toth-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Meren Commander", [DeckEntry(MEREN, 1, "commander"), DeckEntry("Swamp", 30)], [MEREN])

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def cast_commander(self, game):
        source_id, = game.state.players["A"].zones["command"]
        source = game.state.cards[source_id]
        self.assert_closed(game, source)
        self.prepare(game, active="A", actor="A", mana={"B": 1, "G": 1, "C": 2})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source_id]
        self.assertEqual(("battlefield", True), (current.zone, current.is_commander))
        self.assertEqual(1, game.state.players["A"].commander_casts[source.oracle_id])
        return current

    def target_request(self, game):
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        decision = game.state.pending_decision
        self.assertEqual(["A"], decision.actors)
        self.assertEqual(("A", "end_step"), (game.state.active_player, game.state.step))
        for seat in "BCD":
            self.assertIsNone(game.packet(f"pilot:{seat}", full=True)["decision"])

    def select(self, game, card, *, seat="A", valid=True):
        self.send(game, seat, {"action_id": "choose", "targets": [card.ref]}, valid=valid)

    def experience(self, game, seat="A"):
        return game.state.players[seat].counters.get("experience", 0)

    def test_actual_commander_uses_resolution_time_experience_from_death_and_proliferate(self):
        game = self.session(1487001)
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        other = self.add(game.engine, "Runeclaw Bear")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        progress = self.add(game.engine, "Steady Progress", zone="hand")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="meren-enemy-yard")
        noncreature = self.add(game.engine, "Swamp", zone="graveyard", ref="meren-land")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="meren-hidden")
        self.add(game.engine, "Mountain", seat="B")
        for index in range(3):
            self.add(game.engine, "Island", ref=f"meren-island-{index}")
        for card in (shock, progress):
            self.assert_closed(game, card)
        source = self.cast_commander(game)

        self.target_request(game)
        game = self.replay(game, load=True)
        self.select(game, target, seat="C", valid=False)
        self.select(game, foreign, valid=False)
        self.select(game, noncreature, valid=False)
        self.send(game, "A", {"action_id": "choose", "targets": []}, valid=False)
        self.assertEqual(0, self.experience(game))
        self.select(game, target)
        (original,) = game.state.stack
        self.assertEqual((source.object_id, "A", [target.ref]),
                         (original.source_object_id, original.controller, list(original.targets)))

        self.cast_for(game, "B", shock, [other.ref])
        self.resolve_top(game)
        (return_trigger, death_trigger) = game.state.stack
        self.assertEqual(original.ref, return_trigger.ref)
        self.assertEqual("creature.dies", death_trigger.context["event"])
        self.resolve_top(game)
        self.assertEqual(1, self.experience(game))
        self.cast_for(game, "A", progress)
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        game = self.replay(game, load=True)
        self.send(game, "B", {"action_id": "choose", "objects": ["A"]}, valid=False)
        self.send(game, "A", {"action_id": "choose", "objects": ["A"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, self.experience(game))
        self.assertEqual([0, 0, 0], [self.experience(game, seat) for seat in "BCD"])
        moved = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "A", False), (moved.zone, moved.controller, moved.tapped))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_actual_simultaneous_death_keeps_each_other_creature_and_commander_return(self):
        game = self.session(1487002)
        own = self.add(game.engine, "Grizzly Bears")
        borrowed = self.add(game.engine, "Runeclaw Bear", seat="C")
        enemy = self.add(game.engine, "Llanowar Elves", seat="B")
        game.engine.change_control(borrowed.object_id, "A", reason="Controlled death fixture")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        for index in range(4):
            self.add(game.engine, "Plains", ref=f"meren-white-{index}")
        self.assert_closed(game, wrath)
        source = self.cast_commander(game)
        self.cast_for(game, "A", wrath)
        choice = self.resolve(game)
        self.assertEqual(("state.commander_zone", ["A"]), (choice.kind, choice.actors))
        self.assertEqual(["graveyard"] * 4, [game.state.cards[card.object_id].zone
                                             for card in (source, own, borrowed, enemy)])
        game = self.replay(game, load=True)
        self.send(game, "B", {"action_id": "command"}, valid=False)
        self.send(game, "A", {"action_id": "command"})
        choice = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (choice.kind, choice.actors))
        group = game.state.pending_trigger_batches[0].groups[0]
        self.assertEqual({own.ref, borrowed.ref}, {part["context"]["card"] for part in group.items})
        order = [part.ref for part in group.items]
        game = self.replay(game, load=True)
        self.send(game, "A", {"action_id": "order", "triggers": order})
        self.assertIsNone(self.resolve(game))
        self.assertEqual([2, 0, 0, 0], [self.experience(game, seat) for seat in "ABCD"])
        self.assertEqual("command", game.state.cards[source.object_id].zone)
        self.assertEqual("C", game.state.cards[borrowed.object_id].owner)
        self.replay(game, load=True)

    def test_actual_graveyard_x_zero_hand_fallback_and_removed_target(self):
        for index, outcome in enumerate(("zero_x", "hand", "removed")):
            with self.subTest(outcome=outcome):
                game = self.session(1487003 + index)
                target = self.add(game.engine, "Endless One" if outcome == "zero_x" else "Grizzly Bears", zone="graveyard")
                remove = self.add(game.engine, "Cremate", seat="C", zone="hand")
                self.add(game.engine, "Swamp", seat="C", ref="meren-exile-mana")
                self.assert_closed(game, remove)
                self.assert_closed(game, target)
                self.cast_commander(game)
                self.target_request(game)
                self.select(game, target)
                game = self.replay(game, load=True)
                if outcome == "removed":
                    self.cast_for(game, "C", remove, [target.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[target.object_id]
                if outcome == "zero_x":
                    self.assertEqual("graveyard", card.zone)
                    self.assertTrue(any(event.code == "zone.move" and event.details.get("object") == target.ref
                                        and event.details.get("to") == "battlefield" for event in game.state.events))
                    self.assertEqual(1, self.experience(game))
                else:
                    self.assertEqual("hand" if outcome == "hand" else "exile", card.zone)
                    self.assertEqual(0, self.experience(game))
                self.replay(game, load=True)

    def test_both_original_clauses_are_exact_and_return_scope_fails_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.experience_results import (
            EXPERIENCE_GRAVEYARD_CAPABILITY, experience_graveyard_effect, experience_graveyard_target_schema,
        )
        from test_controller_creature_keyword_absence import register_card

        row = self.db.lookup(MEREN, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        original = compile_oracle_card(row, **options)
        self.assertEqual("exact", original.status, original.material_residuals)
        death, return_node = original.faces[0].nodes
        (counter,) = death.effects
        self.assertEqual(("creature.dies", "experience", 1), (death.event, counter["counter"], counter["amount"]))
        self.assertEqual(("step.begin", (experience_graveyard_effect(),), experience_graveyard_target_schema()),
                         (return_node.event, return_node.effects, return_node.target_schema))
        self.assertIn(EXPERIENCE_GRAVEYARD_CAPABILITY, return_node.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, MEREN)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        (program,) = semantics.programs_for_oracle(row.oracle_id, event="step.begin")
        caps = tuple(cap for cap in program.capability_dependencies if cap != EXPERIENCE_GRAVEYARD_CAPABILITY)
        missing = replace(program, capability_dependencies=caps,
                          capability_closure=self.registry.closure(caps, profile="commander_review").to_dict())
        for changed in (missing, replace(program, target_schema={**program.target_schema, "owner_relation": "any"}),
                        replace(program, effects=({**program.effects[0], "tapped": 0},)),
                        replace(program, event_condition=None)):
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        for before, after in (("your end step", "each end step"), ("your graveyard", "a graveyard"),
                              ("less than or equal to", "greater than"), ("experience counters", "poison counters"),
                              ("put it into your hand", "exile it")):
            changed_row = replace(row, oracle_text=row.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_oracle_card(changed_row, **options).status)
        with patch("quorune.compiler.experience_results.experience_graveyard_return_template", return_value=None):
            self.assertEqual(1, len(compile_oracle_card(row, **options).material_residuals))
