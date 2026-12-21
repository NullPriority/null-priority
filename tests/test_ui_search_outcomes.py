"""NP-FX-005: optional search and mandatory quantity search through GameService."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune import CardDatabase, CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


PRIVATE_BASIC = "private-search-basic"
PRIVATE_OTHER = "private-search-other"


class SearchOutcomeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "search-outcomes.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "library-search-dispatch-cards.json",
            "external-entry-tapped-cards.json", "counted-library-search-cards.json",
        )], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Search outcomes", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 14),
        ], ["Isamaru, Hound of Konda"])

    def scene(self, *, quantity=False, empty=False):
        game = self.session(70123007)
        engine = game.engine
        searcher = "A" if quantity else "C"
        source = self.add(engine, "Demonic Tutor" if quantity else "Path to Exile", zone="hand")
        self.assert_closed(game, source)
        targets = []
        if not quantity:
            target = self.add(engine, "Generic Bound Body", seat="B", ref="removed-body")
            engine.change_control(target.object_id, searcher)
            targets.append(target.ref)
        if empty or quantity:
            for oid in list(game.state.players[searcher].zones["library"]):
                engine.move_card(oid, "graveyard", log=False)
        if not empty:
            self.add(engine, "Wastes", seat=searcher, zone="library", ref=PRIVATE_BASIC)
            if not quantity:
                self.add(engine, "Terramorphic Expanse", seat=searcher, zone="library", ref=PRIVATE_OTHER)
        engine.shuffle_library(searcher, reason="Prepare a hidden library")
        self.prepare(game, mana={"B": 1, "C": 1} if quantity else {"W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source, targets)
        self.resolve(game)
        return game

    def answer(self, service, actor, *, reject=False, **choices):
        self.sequence = getattr(self, "sequence", 0) + 1
        principal = "pilot:" + actor
        packet = service.observe(principal, full=True)
        decision = packet["decision"]
        action, = decision["legal_actions"]
        self.assertEqual("choose", action["id"])
        game = service.session
        command = CommandEnvelope.from_mapping({
            "protocol_version": PROTOCOL_VERSION, "game_id": game.state.game_id,
            "command_id": f"ui-search-{packet['view_revision']}-{self.sequence}",
            "decision_id": decision["id"], "action_id": action["id"],
            "capability": decision["cap"], "expected_view_revision": packet["view_revision"],
            "choices": choices,
        })

        before = authoritative_state_hash(game.state)
        count = len(game.commands)
        if actor == "C":
            # Neither spell controller nor owner of the removed creature is
            # allowed to exercise the affected controller's choice.
            for intruder in ("pilot:A", "pilot:B", "spectator"):
                self.assertFalse(service.command(command, principal=intruder).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
        receipt = service.command(command, principal="pilot:" + actor)
        if reject:
            self.assertFalse(receipt.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(count, len(game.commands))
            return
        self.assertTrue(receipt.ok, receipt.summary)
        committed = authoritative_state_hash(game.state)
        duplicate = service.command(command, principal="pilot:" + actor)
        self.assertTrue(duplicate.ok and duplicate.replayed)
        self.assertEqual(receipt.event_ids, duplicate.event_ids)
        self.assertEqual(committed, authoritative_state_hash(game.state))
        self.assertEqual(count + 1, len(game.commands))

    def assert_private(self, service, cursor, *, authorized=None):
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            if viewer == authorized:
                continue
            packet = service.observe(viewer, full=True)
            history = service.event_page(viewer, after=cursor)
            text = json.dumps([packet, history])
            for marker in (PRIVATE_BASIC, PRIVATE_OTHER, "library.search.private"):
                self.assertFalse(marker in text, f"Unexpected private library material for {viewer}")

    def public_events(self, service, cursor):
        rows = service.event_page("spectator", after=cursor)["events"]
        events = [row for row in rows if row["code"] in {"library.search", "library.shuffle"}]
        for row in events:
            self.assertNotIn("details", row)
            self.assertNotIn("cards", row)
        return events

    def test_path_decline_find_none_and_empty_library(self):
        for apply, empty in ((False, False), (True, False), (True, True)):
            with self.subTest(search=apply, empty=empty):
                game = self.scene(empty=empty)
                self.assertEqual(["pilot:C"], game.pending_principals())
                self.assertEqual("exile", game.state.cards["fixture:removed-body"].zone)
                service = GameService(game)
                cursor = game.state.event_sequence
                player = game.state.players["C"]
                initial = list(player.zones["library"])
                shuffles = player.stats.get("shuffle_count", 0)
                self.assert_private(service, cursor)
                self.assertEqual("semantic.choice", service.observe("pilot:C", full=True)["decision"]["kind"])
                self.answer(service, "C", choice="apply" if apply else "decline")
                if apply:
                    game = self.replay(game, load=True)
                    service = GameService(game)
                    self.assert_private(service, cursor, authorized="pilot:C")
                    search = service.observe("pilot:C", full=True)["decision"]
                    self.assertEqual("semantic.search", search["kind"])
                    field, = search["legal_actions"][0]["form"]["fields"]
                    self.assertEqual(("refs", 0, 0 if empty else 1),
                                     (field["control"], field["minimum"], field["maximum"]))
                    offered = [option["value"] for option in field["options"]]
                    if empty:
                        self.assertEqual([], offered)
                    else:
                        self.assertIn(PRIVATE_BASIC, offered)
                        self.assertNotIn(PRIVATE_OTHER, offered)
                        self.answer(service, "C", reject=True, search_cards=[PRIVATE_OTHER])
                    self.assertEqual([], self.public_events(service, cursor))
                    self.answer(service, "C", search_cards=[])
                self.assertFalse(game.state.stack)
                self.assertNotEqual("semantic.search", game.state.pending_decision.kind)
                self.assert_private(service, cursor, authorized="pilot:C" if apply else None)
                player = game.state.players["C"]
                self.assertCountEqual(initial, player.zones["library"])
                if not apply:
                    self.assertEqual(initial, player.zones["library"])
                self.assertEqual(shuffles + int(apply), player.stats.get("shuffle_count", 0))
                events = self.public_events(service, cursor)
                self.assertEqual(["library.search", "library.shuffle"] if apply else [], [row["code"] for row in events])
                if apply:
                    self.assertIn("found 0", events[0]["summary"])
                    self.assertEqual(["C", "C"], [row["actor"] for row in events])
                restored = GameService(self.replay(game, load=True))
                recovered = self.public_events(restored, cursor)
                for key in ("id", "actor", "code"):
                    self.assertEqual([row[key] for row in events], [row[key] for row in recovered])
                if apply:
                    self.assertIn("found 0", recovered[0]["summary"])
                    self.assertIn("shuffled", recovered[1]["summary"])
                self.assert_private(restored, cursor, authorized="pilot:C" if apply else None)

    def test_pure_quantity_must_take_the_only_available_card(self):
        game = self.scene(quantity=True)
        service = GameService(game)
        cursor = game.state.event_sequence
        self.assert_private(service, cursor, authorized="pilot:A")
        decision = service.observe("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.search", decision["kind"])
        action, = decision["legal_actions"]
        self.assertFalse(action["choice_schema"]["rules_may_fail_to_find"])
        field, = action["form"]["fields"]
        self.assertEqual((1, 1), (field["minimum"], field["maximum"]))
        self.assertEqual([PRIVATE_BASIC], [option["value"] for option in field["options"]])
        self.answer(service, "A", reject=True, search_cards=[])
        self.assertEqual([], self.public_events(service, cursor))
        self.answer(service, "A", search_cards=[PRIVATE_BASIC])
        restored = GameService(self.replay(game, load=True))
        self.assert_private(restored, cursor, authorized="pilot:A")
        self.assertEqual("hand", restored.session.state.cards["fixture:" + PRIVATE_BASIC].zone)
        events = self.public_events(restored, cursor)
        self.assertEqual(["library.search", "library.shuffle"], [row["code"] for row in events])
        self.assertIn("found 1", events[0]["summary"])


def build_search_scene(stack, name):
    class SearchScene(SearchOutcomeTests):
        """Keep the catalog available for this browser game."""

    SearchScene.setUpClass()
    stack.callback(SearchScene.tearDownClass)
    return SearchScene().scene(quantity=name == "search-one", empty=name == "search-empty")
