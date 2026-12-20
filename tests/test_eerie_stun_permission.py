"""Paid Eerie triggers and current stun-counter permissions."""
from quorune.rules.capabilities import read_capability_registry_document
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import test_nonmodal_face_mana_value as rooms
from test_granted_skulk import record
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


NAME = "Fear of Sleep Paralysis"
CAP = "counter.removal.prohibition.static"


class EerieStunTests(unittest.TestCase):
    Room = rooms.NonmodalFaceManaValueRuntimeTests
    register_fixture_cards_on_add = True
    session = Room.session
    add = Room.add
    prepare = Room.prepare
    checkpoint = Room.checkpoint
    cast = Room.cast
    assert_closed = Room.assert_closed
    resolve = Room.resolve
    resolve_room_abilities = Room.resolve_room_abilities
    room_unlock_offer = Room.room_unlock_offer
    reject = Room.reject
    replay = Room.replay
    until = Room.until

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        path = Path(cls.temp.name) / "eerie-stun.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            rooms.FIXTURE,
            ROOT / "tests/fixtures/priority23-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Eerie", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_eerie_tap_and_stun_share_one_optional_target(self):
        text = self.db.lookup(NAME).oracle_text.splitlines()[1]

        def compile_line(line):
            return compile_oracle_card(
                record(line, "Enchantment Creature — Nightmare"), capability_registry=self.registry,
            )

        ir = compile_line(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual(1, node.target_schema["up_to"])
        self.assertEqual(("creature",), tuple(node.target_schema["types_any"]))
        self.assertEqual(("tap_targets", "place_counters_on_targets"), tuple(e["op"] for e in node.effects))
        self.assertEqual(("$targets", "$targets"), tuple(e["cards"] for e in node.effects))
        self.assertEqual(("stun", 1), (node.effects[1]["counter"], node.effects[1]["amount"]))
        self.assertIn("resolution.target_set.ordered_results", node.capability_dependencies)
        self.assertIn("trigger.subscription.fixed_multi_event", node.capability_dependencies)
        for changed in (text.replace("on it.", "on another creature."), text.replace("fully unlock", "partly unlock")):
            self.assertNotEqual("exact", compile_line(changed).status)

    def _paid_upkeep(self):
        game = self.session(2026121513)
        source = self.add(game.engine, NAME, zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 5, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.reject(game, "choose", targets=[private.ref])
        self.reject(game, "choose", targets=[bear.ref, source.ref])
        game = self.replay(game, load=True)
        self.resolve_room_abilities(game, "pilot:A", target=bear)
        current = game.state.cards[bear.object_id]
        self.assertTrue(current.tapped)
        self.assertEqual(1, current.counters.get("stun"))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        return game, game.state.cards[bear.object_id]

    def test_paid_eerie_stun_survives_opponent_untap(self):
        game, bear = self._paid_upkeep()
        self.assertTrue(bear.tapped)
        self.assertEqual(1, bear.counters.get("stun"))
        self.replay(game, load=True)

    def test_omitted_stun_permission_is_detected(self):
        with patch("quorune.semantic_runtime.counter_permissions.removal_prohibited", return_value=False) as omitted:
            game, bear = self._paid_upkeep()
            omitted.assert_called()
            self.assertTrue(bear.tapped)
            self.assertNotIn("stun", bear.counters)
            with self.assertRaises(AssertionError):
                self.assertEqual(1, bear.counters.get("stun"))

    def test_eerie_room_decline_then_unlock_stuns_tapped_creature(self):
        game = self.session(2026121514)
        source = self.add(game.engine, NAME)
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        bear.tapped = True
        room = self.add(game.engine, "Bottomless Pool // Locker Room", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "U": 2})
        self.checkpoint(game)
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in offers if row.get("card") == room.ref and row.get("face") == "Bottomless Pool")
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto", "reserve": {"C": 4, "U": 1}})
        self.assertTrue(result.ok, result.summary)
        self.resolve_room_abilities(game, "pilot:A")
        self.assertNotIn("stun", game.state.cards[bear.object_id].counters)
        offer = self.room_unlock_offer(game, room, "Locker Room")
        self.reject(game, offer["id"], "C", pay="auto")
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_room_abilities(game, "pilot:A", target=bear)
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        self.assertEqual(1, game.state.cards[bear.object_id].counters.get("stun"))
        self.replay(game, load=True)

    def test_eerie_stun_withdrawal_blocks_the_whole_card(self):
        value = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in value["capabilities"] if row["id"] == CAP).update(
            status="blocked", blockers=["withdrawn stun protection"], dependency_fail_closed_status="not_run",
        )
        registry = CapabilityRegistry(value)
        index = build_index(
            registry_value=value,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        ir = compile_oracle_card(self.db.lookup(NAME), capability_registry=registry, capability_profile="commander_review")
        blockers = [item for residual in ir.material_residuals for item in residual.blockers]
        self.assertTrue(any("status:" + CAP + ":blocked" in item for item in blockers), blockers)
        self.assertFalse(any("evidence_index:unverified" in item for item in blockers), blockers)
