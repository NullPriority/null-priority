"""Actual Boast target, private library-top commitment and exact V3 replay."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.opponent_library_exile import current_opponent_library_exile_play_permission
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.targeted_search_round import TARGET_PLAYER_CAPABILITY, target_player_search_schema
from scripts.build_test_database import build_fixture_database


VARRAGOTH = "Varragoth, Bloodsky Sire"


class TargetPlayerPrivateTutorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        selection = {
            "bargain-cards.json": {"Isamaru, Hound of Konda", "Plains", "Grizzly Bears", "Opposition Agent"},
            "activation-restriction-material-cards.json": {"Murder", "Swamp"},
            "library-search-rules-cards.json": {"Mindlock Orb", "Aven Mindcensor"},
        }
        cards, rulings = [], []
        for fixture, names in selection.items():
            data = json.loads((fixtures / fixture).read_bytes())
            rows = [card for card in data["cards"] if card["name"] in names]
            assert {card["name"] for card in rows} == names
            ids = {card["oracle_id"] for card in rows}
            cards.extend(rows)
            rulings.extend(row for row in data.get("rulings", []) if row["oracle_id"] in ids)
        support = folder / "existing-support.json"
        support.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": rulings}), encoding="utf-8")
        database = folder / "private-top.sqlite3"
        build_fixture_database([support, fixtures / "target-player-private-tutor-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Target-player private tutor", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def scene(self, seed, *, markers="ABCD"):
        game = self.session(seed)
        source = self.add(game.engine, VARRAGOTH)
        source.acquired_control_turn_count = -1
        found = {
            seat: self.add(game.engine, "Grizzly Bears", zone="library", seat=seat, ref=f"varragoth-private-{seat}")
            for seat in markers
        }
        swamps = tuple(self.add(game.engine, "Swamp", ref=f"varragoth-boast-mana-{index}") for index in range(4))
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.assertIn("deathtouch", game.engine._combat_keywords(source))
        return game, source, found, swamps

    def accepts(self, game, seat, command):
        response = game.act("pilot:" + seat, command)
        self.assertTrue(response.ok, response.summary)

    def rejects(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def activates(self, game, source, seat):
        self.priority(game, "A")
        ability, = [ability for ability in game.engine._activated_abilities(source) if ability.boast]
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "targets": [seat], "pay": "auto"}
        self.accepts(game, "A", command)
        item, = game.state.stack
        self.assertEqual(("activated_ability", source.object_id, [seat]), (item.kind, item.source_object_id, item.targets))
        return command

    def snapshot(self, game):
        return {
            seat: (tuple(game.state.players[seat].zones["library"]), game.state.players[seat].stats.get("shuffle_count", 0))
            for seat in "ABCD"
        }

    def looks(self, game, chooser, seat):
        self.assertEqual(("semantic.search", [seat]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        shown = game.packet("pilot:" + chooser, full=True)["decision"]
        return shown["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"]

    def chooses(self, game, seat, refs):
        self.accepts(game, seat, {"action_id": "choose", "search_cards": list(refs)})

    def check_top(self, game, seat, marker, *, prior_logical_identity):
        card = game.state.cards[marker.object_id]
        self.assertEqual((prior_logical_identity, "library", [seat], []),
                         (card.logical_object_id, card.zone, card.known_to, card.revealed_to))
        self.assertEqual(card.object_id, game.state.players[seat].zones["library"][-1])
        for other in set("ABCD") - {seat}:
            self.assertNotIn(card.ref, json.dumps(game.packet("pilot:" + other, full=True)))

    def test_paid_boast_targets_a_different_player_and_survives_source_removal(self):
        game, source, found, mana = self.scene(186101)
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        for index in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"varragoth-removal-mana-{index}")
        self.prepare(game)
        self.checkpoint(game)
        ability, = [ability for ability in game.engine._activated_abilities(source) if ability.boast]
        cmd = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "targets": ["C"], "pay": "auto"}
        self.rejects(game, "A", cmd)
        self.assertFalse(any(card.tapped for card in mana))
        self.attack(game, [(source, "B")])
        self.priority(game, "A")
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        row, = [row for row in offered if row["id"] == cmd["action_id"]]
        self.assertEqual(set("ABCD"), set(row["target_schema"]["legal_refs"]))
        old = self.snapshot(game)
        self.activates(game, source, "C")
        self.assertEqual(2, sum(game.state.cards[card.object_id].tapped for card in mana))
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNotNone(self.resolve(game))
        original = found["C"].logical_object_id
        self.assertIn(found["C"].ref, self.looks(game, "C", "C"))
        for observer in "ABD":
            packet = game.packet("pilot:" + observer, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(found["C"].ref, json.dumps(packet))
        self.rejects(game, "A", {"action_id": "choose", "search_cards": [found["C"].ref]})
        for invalid in ([], [found["A"].ref], [found["C"].ref, found["C"].ref]):
            self.rejects(game, "C", {"action_id": "choose", "search_cards": invalid})
        self.assertEqual(old, self.snapshot(game))
        game = self.replay(game, load=True)
        self.chooses(game, "C", [found["C"].ref])
        self.check_top(game, "C", found["C"], prior_logical_identity=original)
        new = self.snapshot(game)
        self.assertEqual(old["C"][1] + 1, new["C"][1])
        self.assertEqual([old[seat] for seat in "ABD"], [new[seat] for seat in "ABD"])
        game = self.replay(game, load=True)
        self.check_top(game, "C", found["C"], prior_logical_identity=original)

    def test_self_target_resolves_and_the_original_boast_cannot_repeat(self):
        game, source, found, mana = self.scene(186102)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        command = self.activates(game, source, "A")
        self.assertIsNotNone(self.resolve(game))
        original = found["A"].logical_object_id
        self.chooses(game, "A", [found["A"].ref])
        self.check_top(game, "A", found["A"], prior_logical_identity=original)
        self.priority(game, "A")
        self.assertEqual(2, sum(not game.state.cards[card.object_id].tapped for card in mana))
        self.rejects(game, "A", command)
        self.replay(game, load=True)

    def test_departed_target_never_searches_or_shuffles(self):
        game, source, _, _ = self.scene(186103)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.activates(game, source, "C")
        self.priority(game, "C")
        self.accepts(game, "C", {"action_id": "concede", "confirm_concede": True})
        before = self.snapshot(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.players["C"].in_game)
        self.assertEqual(before, self.snapshot(game))
        self.replay(game, load=True)

    def test_empty_prohibited_and_limited_searches_keep_only_the_printed_shuffle(self):
        for index, scenario in enumerate(("empty", "prohibited", "limited")):
            with self.subTest(scenario=scenario):
                game, source, found, _ = self.scene(186110 + index)
                if scenario == "empty":
                    for oid in tuple(game.state.players["C"].zones["library"]):
                        game.engine.move_card(oid, "graveyard", log=False)
                else:
                    static = self.add(game.engine, "Mindlock Orb" if scenario == "prohibited" else "Aven Mindcensor", seat="D")
                    self.assert_closed(game, static)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "B")])
                self.activates(game, source, "C")
                before = self.snapshot(game)
                pending = self.resolve(game)
                if scenario == "prohibited":
                    self.assertIsNone(pending)
                else:
                    self.assertIsNotNone(pending)
                    refs = self.looks(game, "C", "C")
                    if scenario == "empty":
                        self.assertEqual([], refs)
                        self.chooses(game, "C", [])
                    else:
                        expected = {game.state.cards[oid].ref for oid in before["C"][0][-4:]}
                        self.assertEqual(expected, set(refs))
                        self.assertIn(found["C"].ref, refs)
                        self.chooses(game, "C", [found["C"].ref])
                after = self.snapshot(game)
                self.assertEqual(before["C"][1] + 1, after["C"][1])
                self.assertEqual([before[seat] for seat in "ABD"], [after[seat] for seat in "ABD"])
                self.replay(game, load=True)

    def test_competing_search_controllers_exile_the_real_find_instead_of_placing_it_on_top(self):
        game, source, found, _ = self.scene(186120)
        agents = [self.add(game.engine, "Opposition Agent", seat=seat, ref=f"varragoth-agent-{seat}") for seat in "BD"]
        for agent in agents:
            self.assert_closed(game, agent)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.activates(game, source, "C")
        before = self.snapshot(game)
        self.assertIsNotNone(self.resolve(game))
        controller, = game.pending_principals()
        controller = controller.removeprefix("pilot:")
        self.assertIn(controller, "BD")
        marker = found["C"]
        self.assertIn(marker.ref, self.looks(game, controller, "C"))
        self.rejects(game, "C", {"action_id": "choose", "search_cards": [marker.ref]})
        self.chooses(game, controller, [marker.ref])
        self.assertEqual("search.exile_replacement", game.state.pending_decision.kind)
        self.assertEqual(before, self.snapshot(game))
        game = self.replay(game, load=True)
        self.accepts(game, controller, {"action_id": "choose", "choice": agents[0].ref})
        actual = game.state.cards[marker.object_id]
        self.assertEqual(("exile", "C"), (actual.zone, actual.owner))
        self.assertIsNotNone(current_opponent_library_exile_play_permission(game.state, "B", actual))
        self.assertNotIn(marker.object_id, game.state.players["C"].zones["library"])
        self.assertEqual(before["C"][1] + 1, self.snapshot(game)["C"][1])
        self.replay(game, load=True)

    def test_exact_original_and_withdrawn_private_search_capability(self):
        record = self.db.lookup(VARRAGOTH, fuzzy=False)
        context = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **context)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [node for face in ir.faces for node in face.nodes if TARGET_PLAYER_CAPABILITY in node.capability_dependencies]
        self.assertEqual(target_player_search_schema(), node.target_schema)
        for old, new in (("Target player", "Target opponent"), ("for a card", "for a land card"),
                         ("then shuffles", "then reveals it and shuffles")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **context).status)
        game, source, _, _ = self.scene(186130)
        program, = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if TARGET_PLAYER_CAPABILITY in program.capability_dependencies]
        deps = tuple(key for key in program.capability_dependencies if key != TARGET_PLAYER_CAPABILITY)
        mutant = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + TARGET_PLAYER_CAPABILITY, binding["blockers"])
