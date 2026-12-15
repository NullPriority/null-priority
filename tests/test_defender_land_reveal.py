"""An attacker finds the current library top of its original defender (CR 508.5, 608.2c, 701.20)."""

from dataclasses import replace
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
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.defender_land_reveal import CAPABILITY, native, program_dependencies, reveal_dependencies
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


class DefenderLandRevealTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "defending-reveal.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/defending-land-reveal-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Defending reveal", [DeckEntry(commander, 1, "commander"),
                                                        DeckEntry("Plains", 30)], [commander])

    def begin(self, *, top="Island", walker=False, empty=False, bounce=False):
        game = self.session(883001)
        attacker = self.add(game.engine, "Goblin Guide")
        other = self.add(game.engine, "Grizzly Bears")
        other.acquired_control_turn_count = -1
        defended = "B"
        if walker:
            target = self.add(game.engine, "Jace Beleren", seat="B")
            target.counters["loyalty"] = 3
            target.annotations["loyalty_initialized"] = True
            defended = target.ref
        if empty:
            for oid in tuple(game.state.players["B"].zones["library"]):
                game.engine.move_card(oid, "graveyard", reason="Empty the defending library")
        else:
            self.add(game.engine, top, seat="B", zone="library", ref="actual-defending-top")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand") if bounce else None
        if response:
            self.add(game.engine, "Island", seat="B")
            self.assert_closed(game, response)
        self.assert_closed(game, attacker)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(attacker, defended), (other, "C")])
        self.assertEqual(1, self.trigger_count(game, attacker))
        self.assertEqual("B", game.state.stack[-1].context["defending_player"])
        return game, attacker, response

    def test_attacking_a_player_or_walker_reveals_only_the_defenders_land(self):
        for walker in (False, True):
            with self.subTest(walker=walker):
                game, _, _ = self.begin(walker=walker)
                before = {s: tuple(game.state.players[s].zones["library"]) for s in "ABCD"}
                top = before["B"][-1]
                self.assertNotIn("actual-defending-top", str(game.packet("pilot:C", full=True)["state"]))
                event = len(game.state.events)
                self.resolve_top(game)
                events = game.state.events[event:]
                log, = [e for e in events if e.code == "library.top.reveal"]
                self.assertEqual(("B", "Island"), (log.details["player"], log.details["card"]))
                self.assertFalse(any(e.code == "card.draw" for e in events))
                self.assertEqual({**before, "B": before["B"][:-1]},
                                 {s: tuple(game.state.players[s].zones["library"]) for s in "ABCD"})
                self.assertIn(top, game.state.players["B"].zones["hand"])
                self.assertTrue(set("ABCD") <= set(game.state.cards[top].known_to))
                for viewer in ("pilot:A", "pilot:C", "spectator"):
                    player = game.packet(viewer, full=True)["state"]["players"]["B"]
                    self.assertNotIn("hand", player)
                    if viewer == "spectator":
                        # The public log carries the reveal. Spectators never
                        # receive remembered identities via a private hand.
                        self.assertNotIn("known_hand", player)
                        self.assertIn("spectator", log.visibility)
                    else:
                        self.assertEqual(["Island"], [row["n"] for row in player["known_hand"]])
                self.replay(game, load=True)

    def test_nonland_stays_known_on_top_and_empty_library_never_draws(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                game, _, _ = self.begin(top="Grizzly Bears", empty=empty)
                before = tuple(game.state.players["B"].zones["library"])
                start = len(game.state.events)
                self.resolve_top(game)
                self.assertEqual(before, tuple(game.state.players["B"].zones["library"]))
                events = game.state.events[start:]
                reveals = [e.details["card"] for e in events if e.code == "library.top.reveal"]
                self.assertEqual([] if empty else ["Grizzly Bears"], reveals)
                self.assertFalse(any(e.code == "card.draw" for e in events))
                self.assertTrue(game.state.players["B"].in_game)
                if not empty:
                    row = game.packet("pilot:D", full=True)["state"]["players"]["B"]
                    self.assertEqual(["Grizzly Bears"], [card["n"] for card in row["known_top"]])
                self.replay(game, load=True)

    def test_withdrawing_the_land_movement_loses_the_known_hand_arrival(self):
        original = native.defending_land_intents
        def reveal_only(*args):
            return original(*args)[:1]

        game, _, _ = self.begin()
        top = game.state.players["B"].zones["library"][-1]
        with patch.object(native, "defending_land_intents", side_effect=reveal_only):
            self.resolve_top(game)
        self.assertTrue(any(e.code == "library.top.reveal" for e in game.state.events))
        self.assertEqual(top, game.state.players["B"].zones["library"][-1])
        self.assertNotIn(top, game.state.players["B"].zones["hand"])

    def test_removing_attacker_in_response_does_not_cancel_the_reveal(self):
        game, attacker, response = self.begin(bounce=True)
        card_id = game.state.players["B"].zones["library"][-1]
        self.cast(game, "B", response, [attacker.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[attacker.object_id].zone)
        self.assertEqual(1, len(game.state.stack))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertIn(card_id, game.state.players["B"].zones["hand"])
        self.replay(game, load=True)

    def test_departed_defender_never_redirects_to_another_library(self):
        game, _, _ = self.begin()
        self.priority(game, "B")
        result = game.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        before = {s: tuple(game.state.players[s].zones["library"]) for s in "ACD"}
        self.resolve_top(game)
        self.assertEqual(before, {s: tuple(game.state.players[s].zones["library"]) for s in "ACD"})
        self.assertFalse(any(e.code == "library.top.reveal" for e in game.state.events))
        self.replay(game, load=True)

    def test_defending_reveal_requires_its_original_untargeted_attack_and_exact_text(self):
        report, semantics = register_card(self.db, self.registry, "Goblin Guide")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [p for p in semantics.programs_for_oracle(report["oracle_id"]) if CAPABILITY in p.capability_dependencies]
        deps = tuple(k for k in program.capability_dependencies if k != CAPABILITY)
        missing = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, bound["blockers"])
        for kwargs in ({"event": "step.begin"}, {"event_condition": {}}, {"active_zone": "hand"}):
            with self.assertRaises(ValueError):
                program_dependencies(replace(program, **kwargs))
        effect, = program.effects
        for changed in ({"player": "B"}, {"schema_version": 62.0}, {"optional": True}, {"count": 2}):
            with self.assertRaises((TypeError, ValueError)):
                reveal_dependencies({**effect, **changed})
        card = self.db.lookup("Goblin Guide", fuzzy=False)
        for old, new in (("defending player", "each opponent"), ("land card", "nonland card"),
                         ("puts it", "may put it"), ("their hand.", "their hand. Then draw a card.")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
