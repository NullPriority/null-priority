"""Physical card counts (709.2, 716.2c) and independent half legality (709.3a)."""

import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.proposal import build_cast_offer
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as bound


class PhysicalCardTests(unittest.TestCase):
    session = bound.BoundEffectProgramRuntimeTests.session
    add = bound.BoundEffectProgramRuntimeTests.add
    ready = bound.BoundEffectProgramRuntimeTests.ready
    checkpoint = bound.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound.BoundEffectProgramRuntimeTests.resolve
    replay = bound.BoundEffectProgramRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        fixtures = ROOT / "tests/fixtures"

        def row(file, name):
            cards = json.loads((fixtures / file).read_text(encoding="utf-8"))["cards"]
            return next(card for card in cards if card.get("name") == name)

        adventure = row("ability-source-counter-cards.json", "Emerald Dragon // Dissonant Wave")
        # Vary only timing on the generic draw witness, keeping the instant second.
        mixed = row("aftermath-cards.json", "Generic Split Draw")
        mixed.update(name="Mixed Speed Draw", oracle_id="fixture:mixed-speed-draw",
                     type_line="Sorcery // Instant")
        mixed["card_faces"][0]["name"] = "Slow Draw"
        mixed["card_faces"][1].update(name="Fast Draw", type_line="Instant")
        extra = Path(directory.name) / "extra.json"
        extra.write_text(json.dumps({"schema_version": 1, "cards": [mixed, adventure]}),
                         encoding="utf-8")
        path = Path(directory.name) / "cards.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "aftermath-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Physical cards", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def check_counts(self, name, count):
        s = self.session(260040 + count)
        e = s.engine
        player = s.state.players["A"]
        hand = list(player.zones["hand"])
        library = list(player.zones["library"])
        turn = str(s.state.turn_sequence)
        before = player.stats.get("cards_drawn_by_turn", {}).get(turn, 0)
        player.max_hand_size = len(hand)
        cards = [self.add(e, name, zone="library", ref=f"hidden-physical-{i}")
                 for i in range(count)]
        ids = [card.object_id for card in cards]
        refs = [card.ref for card in cards]
        source = self.add(e, "Generic Split Draw", zone="hand", ref="draw-instruction")
        self.ready(s, source, {"W": 1, "U": 1, "C": 3})
        face = "First Draw" if count == 1 else "Second Draw"
        action = next(a for a in self.offers(s, source) if a["face"] == face)
        self.checkpoint(s)
        result = s.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(s))
        player = s.state.players["A"]
        self.assertEqual(before + count, player.stats["cards_drawn_by_turn"][turn])
        self.assertEqual(library, player.zones["library"])
        self.assertCountEqual(hand + ids, player.zones["hand"])
        self.replay(s)

        e.permissions.invalidate_current()
        s.state.pending_decision = None
        s.state.priority_passes = []
        s.state.priority_player = None
        s.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        e._enter_step()
        decision = s.state.pending_decision
        self.assertEqual("cleanup.discard", decision.kind)
        context = decision.payload_by_actor["A"]
        self.assertEqual(count, context["count"])
        available = [entry["id"] for entry in context["hand"]]
        for ref in refs:
            self.assertEqual(1, available.count(ref))
        for seat in "BCD":
            packet = s.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            for ref in refs:
                self.assertNotIn(ref, json.dumps(packet))
        self.checkpoint(s)
        prior = authoritative_state_hash(s.state)
        for actor, choices in [("pilot:B", refs), ("pilot:A", [refs[0], refs[0]])]:
            rejected = s.act(actor, {"a": "discard", "cards": choices})
            self.assertFalse(rejected.ok)
            self.assertEqual(prior, authoritative_state_hash(s.state))
        result = s.act("pilot:A", {"a": "discard", "cards": refs})
        self.assertTrue(result.ok, result.summary)
        zones = s.state.players["A"].zones
        self.assertCountEqual(hand, zones["hand"])
        self.assertCountEqual([source.object_id, *ids], zones["graveyard"])
        self.assertEqual(1, len({s.state.cards[oid].zone_timestamp for oid in ids}))
        self.replay(s, load=True)

    def test_adventurer_draw_and_cleanup_once_per_card(self):
        for count in (1, 2):
            with self.subTest(count=count):
                self.check_counts("Emerald Dragon // Dissonant Wave", count)

    def test_split_draw_and_cleanup_once_per_card(self):
        for count in (1, 2):
            with self.subTest(count=count):
                self.check_counts("Claim // Fame", count)

    @staticmethod
    def offers(s, source):
        actions = s.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [a for a in actions if a.get("card") == source.ref]

    def test_only_instant_half_at_end_step(self):
        s = self.session(260043)
        e = s.engine
        source = self.add(e, "Mixed Speed Draw", zone="hand")
        self.ready(s, source, {"W": 1, "C": 3, "U": 1})
        self.assertCountEqual(["Slow Draw", "Fast Draw"],
                              [a["face"] for a in self.offers(s, source)])
        e.permissions.invalidate_current()
        s.state.pending_decision = None
        s.state.priority_player = None
        s.state.priority_passes = []
        s.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        e._enter_step()
        e.pump()
        offers = self.offers(s, source)
        self.assertEqual(["Fast Draw"], [a["face"] for a in offers])
        self.checkpoint(s)
        before = authoritative_state_hash(s.state)
        result = s.act("pilot:A", {"action_id": offers[0]["id"], "face": "Slow Draw",
                                   "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        result = s.act("pilot:A", {"action_id": offers[0]["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("Fast Draw", s.state.stack[-1].label)
        data = e._effective_card_data(s.state.cards[source.object_id])
        self.assertEqual("Instant", data["type_line"])
        self.assertEqual(4, data["mana_value"])
        self.assertIsNone(self.resolve(s))
        self.replay(s, load=True)

    def test_other_half_target_cannot_cross_zone_permission(self):
        for zone, allowed, forbidden in (("hand", "Claim", "Fame"),
                                         ("graveyard", "Fame", "Claim")):
            with self.subTest(zone=zone):
                s = self.session(260044)
                e = s.engine
                source = self.add(e, "Claim // Fame", zone=zone)
                live = self.add(e, "Generic Bound Body", ref="live-body")
                dead = self.add(e, "Generic Bound Body", ref="dead-body", zone="graveyard")
                valid, invalid = (dead, live) if zone == "hand" else (live, dead)
                action = self.ready(s, source, {"B": 1, "R": 1, "C": 1})
                self.assertEqual([allowed], [a["face"] for a in self.offers(s, source)])
                self.assertIn(valid.ref, action["target_schema"]["legal_refs"])
                self.assertNotIn(invalid.ref, action["target_schema"]["legal_refs"])
                self.checkpoint(s)
                before = authoritative_state_hash(s.state)
                from quorune.turn_priority_owner import inspection_telemetry_scope
                with inspection_telemetry_scope(e.state):
                    for face in (forbidden, allowed, forbidden):
                        offer = build_cast_offer(e, "A", source, face_name=face)
                        self.assertEqual(face == allowed, offer.offer is not None)
                self.assertEqual(before, authoritative_state_hash(s.state))
                request = {"action_id": action["id"], "pay": "auto"}
                rejected = s.act("pilot:A", {**request, "targets": [invalid.ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
                accepted = s.act("pilot:A", {**request, "targets": [valid.ref]})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(allowed, s.state.stack[-1].label)
                self.assertIsNone(self.resolve(s))
                self.replay(s, load=True)
