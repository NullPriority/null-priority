"""Time travel choices are independent, with a single simultaneous commit."""
from quorune.rules.capabilities import read_capability_registry_document
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import test_nonmodal_face_mana_value as rooms
from quorune.carddb import CardDatabase
from quorune.compiler.time_travel import time_travel_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.time_travel import CAPABILITY, time_subjects
from quorune.suspend import record_cast_suspension, SUSPEND_CAST_SEMANTIC_KEY
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests

SPELL = "Wibbly-wobbly, Timey-wimey"


class TimeTravelTests(unittest.TestCase):
    Room = rooms.NonmodalFaceManaValueRuntimeTests
    register_fixture_cards_on_add = True
    session = Room.session
    add = Room.add
    prepare = Room.prepare
    checkpoint = Room.checkpoint
    cast = Room.cast
    assert_closed = Room.assert_closed
    resolve = Room.resolve
    reject = Room.reject
    replay = Room.replay
    until = Room.until

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        path = Path(temp.name) / "time.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json", rooms.FIXTURE,
            ROOT / "tests/fixtures/precons-wave2-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Time", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def _start(self, name=SPELL):
        game = self.session(2026121518)
        spell = self.add(game.engine, name, zone="hand")
        self.assert_closed(game, spell)
        own = self.add(game.engine, "Grizzly Bears", ref="time-bear-a")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="time-bear-b")
        self.assertNotEqual(own.ref, other.ref)
        self.assertNotEqual(own.object_id, other.object_id)
        suspended = self.add(game.engine, "Generic Bound Growth", zone="exile")
        record_cast_suspension(game.engine, suspended)
        for card in (own, other, suspended):
            card.counters["time"] = 1
        self.prepare(game, mana={"C": 2, "U": 2})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.resolve(game)
        return game, own, other, suspended

    def test_time_normal_action(self):
        game, own, other, suspended = self._start()
        hidden = game.state.players["D"].zones["library"][-1]
        self.assertNotIn('"' + game.state.cards[hidden].ref + '"', json.dumps(game.packet("pilot:A", full=True)))
        before = len(game.state.players["A"].zones["hand"])
        result = game.act("pilot:A", {"action_id": "choose", "decisions": {
            own.ref: "add", suspended.ref: "remove",
        }})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([2, 1, 0], [game.state.cards[c.object_id].counters.get("time", 0)
                                     for c in (own, other, suspended)])
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(SUSPEND_CAST_SEMANTIC_KEY, game.state.stack[-1].semantic_key)
        self.replay(game, load=True)

    def test_time_rejection(self):
        game, own, other, suspended = self._start()
        for decisions in ({own.ref: "add"}, {own.ref: "keep", other.ref: "remove"},
                          {own.ref: "double", suspended.ref: "keep"}):
            self.reject(game, "choose", decisions=decisions)
        self.assertIsNone(time_travel_template("Time travel twice."))
        self.assertIsNone(time_travel_template("Time travel. Draw two cards."))

    def test_time_rollback_replay(self):
        game, own, other, suspended = self._start()
        decisions = {own.ref: "remove", suspended.ref: "add"}
        self.reject(game, "choose", "B", decisions=decisions)
        self.reject(game, "choose", decisions={**decisions, other.ref: "add"})
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "decisions": decisions})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.cards[suspended.object_id].counters["time"])
        self.assertNotIn("time", game.state.cards[own.object_id].counters)
        self.replay(game, load=True)

    def test_time_storm(self):
        game, own, _, suspended = self._start("All of History, All at Once")
        self.until(game, lambda g: g.state.pending_decision is not None
                   and g.state.pending_decision.kind.startswith("semantic."))
        result = game.act("pilot:A", {"action_id": "choose", "decisions": {
            own.ref: "keep", suspended.ref: "keep",
        }})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([1, 1], [game.state.cards[c.object_id].counters["time"] for c in (own, suspended)])
        self.replay(game, load=True)

    def test_time_native_parity(self):
        game, own, _, suspended = self._start()
        self.assertEqual({own.ref, suspended.ref}, {row[0] for row in time_subjects(game.engine, "A")})
        self.assertEqual([2], native.time_travel("A", [
            ("exile", "A", "A", False, True, 0), ("exile", "B", "A", False, True, 1),
            ("battlefield", "B", "A", False, False, 2), ("exile", "A", "A", False, False, 1),
        ]))

    def test_time_partial_slots(self):
        for name in ("The Wedding of River Song", "Coward // Killer"):
            text = self.db.lookup(name).oracle_text
            line = next(line for line in text.splitlines() if line.startswith("Time travel"))
            self.assertEqual(({"op": "time_travel"},), time_travel_template(line)[1])
            self.assertIsNone(time_travel_template(line + " twice."))

    def test_time_mutation(self):
        game, own, _, suspended = self._start()
        with patch.object(native, "time_travel", return_value=[]):
            self.reject(game, "choose", decisions={own.ref: "add", suspended.ref: "remove"})

    def test_time_wedding_private_replay(self):
        game = self.session(2026121521)
        spell = self.add(game.engine, "The Wedding of River Song", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", zone="hand", ref="wedding-own")
        other = self.add(game.engine, "Grizzly Bears", zone="hand", seat="B", ref="wedding-other")
        land = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="wedding-land")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"W": 1, "C": 2})
        self.checkpoint(game)
        self.reject(game, "cast:" + spell.ref, targets=["A"], pay="auto")
        self.cast(game, "A", spell, ["B"])
        before = [len(game.state.players[s].zones["hand"]) for s in "AB"]
        self.resolve(game)
        self.assertEqual(before[0] + 2, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(before[1], len(game.state.players["B"].zones["hand"]))
        self.assertNotIn(own.ref, json.dumps(game.packet("pilot:C", full=True)))
        self.reject(game, "choose", card=land.ref)
        self.reject(game, "choose", "B", card=other.ref)
        game = self.replay(game, load=True)
        for actor, card in (("A", own), ("B", other)):
            if actor == "B":
                self.assertEqual(before[1] + 2, len(game.state.players["B"].zones["hand"]))
                self.assertNotIn(other.ref, json.dumps(game.packet("pilot:A", full=True)))
            result = game.act("pilot:" + actor, {"action_id": "choose", "card": card.ref})
            self.assertTrue(result.ok, result.summary)
            current = game.state.cards[card.object_id]
            self.assertEqual(("exile", 2), (current.zone, current.counters["time"]))
            self.assertIn(current.ref, {entry[0] for entry in time_subjects(game.engine, actor)})
        saved = game.state.cards[own.object_id].ref
        result = game.act("pilot:A", {"action_id": "choose", "decisions": {saved: "remove"}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([1, 2], [game.state.cards[c.object_id].counters["time"] for c in (own, other)])
        self.replay(game, load=True)

    def _time_face(self, face):
        game = self.session(2026121522)
        spell = self.add(game.engine, "Coward // Killer", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="first-bear")
        peer = self.add(game.engine, "Grizzly Bears", seat="C", ref="second-bear")
        unrelated = self.add(game.engine, "Generic Bound Plains", seat="D", ref="other-land")
        target.counters["time"] = 1
        peer.counters["time"] = 1
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 2, "R": 2})
        self.checkpoint(game)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row["id"] for row in rows if row.get("card") == spell.ref and row.get("face") == face)
        self.reject(game, action, targets=[unrelated.ref], pay="auto")
        accepted = game.act("pilot:A", {"action_id": action, "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(game)
        return game, target, peer, unrelated

    def test_time_coward_replay(self):
        game, target, peer, _ = self._time_face("Coward")
        for card, expected in ((target, True), (peer, False)):
            data = game.engine._effective_card_data(game.state.cards[card.object_id])
            self.assertIn("Bear", data["type_line"])
            self.assertEqual(expected, "Coward" in data["type_line"])
        self.assertTrue(any(event.code == "combat.declaration_restriction" for event in game.state.events))
        self.replay(game, load=True)

    def test_time_killer_replay(self):
        game, target, peer, land = self._time_face("Killer")
        self.assertEqual(["graveyard", "graveyard", "battlefield"],
                         [game.state.cards[c.object_id].zone for c in (target, peer, land)])
        self.replay(game, load=True)

    def test_time_targeted_mutation(self):
        from quorune.compiler.time_travel import targeted_time_template
        from quorune.rules.targeted_time import targeted_dependencies
        for name in ("The Wedding of River Song", "Coward // Killer"):
            card = self.db.lookup(name)
            for face in card.faces or ({"oracle_text": card.oracle_text, "name": card.name},):
                line = face["oracle_text"].splitlines()[0]
                _, effects, schema, mechanics = targeted_time_template(line, face["name"])
                self.assertTrue(targeted_dependencies(effects, schema, mechanics))
                self.assertFalse(targeted_dependencies(effects, {**schema, "count": 2}, mechanics))
                self.assertFalse(targeted_dependencies(effects[:-1], schema, mechanics))
                self.assertIsNone(targeted_time_template(line + " Twice.", face["name"]))
        self.assertEqual([0, 2], native.shared_type_recipients([["Bear"], [], ["Bear", "Elf"]]))

    def test_time_targeted_withdrawal(self):
        from quorune.rules.targeted_time import HAND_CAP, DAMAGE_CAP
        for cap, name in ((HAND_CAP, "The Wedding of River Song"), (DAMAGE_CAP, "Coward // Killer"),
                          (CAPABILITY, "Coward // Killer"), (CAPABILITY, "The Wedding of River Song")):
            self._time_withdraw(cap, (name,))

    def test_time_withdrawal(self):
        self._time_withdraw(CAPABILITY, (SPELL, "All of History, All at Once"))

    def _time_withdraw(self, capability, names):
        value = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in value["capabilities"] if row["id"] == capability).update(
            status="blocked", blockers=["withdrawn time travel"], dependency_fail_closed_status="not_run",
        )
        registry = CapabilityRegistry(value)
        index = build_index(
            registry_value=value,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        for name in names:
            ir = compile_oracle_card(self.db.lookup(name), capability_registry=registry,
                                     capability_profile="commander_review")
            blockers = [item for residual in ir.material_residuals for item in residual.blockers]
            self.assertTrue(any("status:" + capability + ":blocked" in item for item in blockers), blockers)
