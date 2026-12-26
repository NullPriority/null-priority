from __future__ import annotations
from session_fixture_support import teardown_prepared_rules_cls

"""Focused positive and contrary tests for B4 conformance reviews (CR 708.3, 708.5, 708.9)."""

import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT, keep_all, make_session
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import register_generated_programs
from quorune.phasing_model import PhasingRecord
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
import test_morph_rules as morph_fixture
from tests.engine_card_fixture_support import place_zone_card


class B4FaceDownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        db_path = Path(cls.temporary.name) / "b4-face-down.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "morph-rules-cards.json",
                fixtures / "manifest-cards.json",
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B4 Face-Down Fixture",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls, rules_attr="prepared_rules_by_players", cleanup_temporary=True)

    def _session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.deck,
            self.deck,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        return session

    def _add_card(self, session, *, name: str, ref: str, seat: str = "B", zone: str = "hand"):
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=[seat] if zone in {"hand", "library"} else list(engine.seats),
            revealed_to=[] if zone in {"hand", "library"} else list(engine.seats),
        )
        place_zone_card(engine.state, card, seat=seat, strict=True)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.registry,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
        )
        return card

    def _cast_morph_to_stack(self, session, card, *, seat: str = "B"):
        engine = session.engine
        engine.state.players[seat].mana_pool["C"] = 3
        morph_fixture.FixedManaMorphRuntimeTests.prepare_priority(session)
        action = next(
            row
            for row in engine._priority_action_hints(seat)["actions"]
            if row["id"] == f"cast-morph:{card.ref}"
        )
        engine.permissions.invalidate_current()
        engine._cast(seat, action)
        return card

    def test_b4_708_5_visibility_battlefield_phased_out_stack_and_exile(self):
        session = self._session(7080501, players=4)
        engine = session.engine
        card = self._add_card(session, name="Lumithread Field", ref="B4-VIS-MORPH", seat="B", zone="hand")
        exiled = self._add_card(session, name="Zoetic Cavern", ref="B4-VIS-EXILE", seat="B", zone="exile")
        exiled.face_down = True
        exiled.known_to = []
        exiled.revealed_to = []
        exiled.controller = "B"

        self._cast_morph_to_stack(session, card, seat="B")
        self.assertEqual("stack", card.zone)
        self.assertTrue(card.face_down)
        # Controller sees own face-down spell on stack; opponents do not.
        self.assertIn("Lumithread Field", json.dumps(session.packet("pilot:B", full=True)))
        for viewer in "ACD":
            self.assertNotIn("Lumithread Field", json.dumps(session.packet(f"pilot:{viewer}", full=True)))

        # Resolve to battlefield.
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("battlefield", card.zone)
        self.assertTrue(card.face_down)
        self.assertIn("Lumithread Field", json.dumps(session.packet("pilot:B", full=True)))
        for viewer in "ACD":
            self.assertNotIn("Lumithread Field", json.dumps(session.packet(f"pilot:{viewer}", full=True)))

        # Phase out while keeping controller B: CR 708.5 says controller may STILL look.
        card.phased_out = True
        card.phasing_record = PhasingRecord("B")
        self.assertIn("Lumithread Field", json.dumps(session.packet("pilot:B", full=True)))
        for viewer in "ACD":
            self.assertNotIn("Lumithread Field", json.dumps(session.packet(f"pilot:{viewer}", full=True)))

        # Phase back in and change control B -> C: new controller C sees it; old controller B does not.
        card.phased_out = False
        card.phasing_record = None
        engine.change_control(card.object_id, "C", reason="B4 708.5 control transfer")
        self.assertIn("Lumithread Field", json.dumps(session.packet("pilot:C", full=True)))
        for viewer in "ABD":
            self.assertNotIn("Lumithread Field", json.dumps(session.packet(f"pilot:{viewer}", full=True)))

        # Contrary: face-down card in exile with no exile disclosure is hidden from everyone, including controller/owner.
        for viewer in "ABCD":
            self.assertNotIn("Zoetic Cavern", json.dumps(session.packet(f"pilot:{viewer}", full=True)))

    def test_b4_708_9_stack_departure_reveals_face_down_spell_unlike_resolution(self):
        # Contrary branch: resolving from stack to battlefield must NOT reveal.
        resolve_session = self._session(7080901, players=4)
        resolve_card = self._add_card(
            resolve_session, name="Lumithread Field", ref="B4-STACK-RES", seat="B", zone="hand",
        )
        self._cast_morph_to_stack(resolve_session, resolve_card, seat="B")
        before = len(resolve_session.state.events)
        resolve_session.engine.state.priority_player = None
        resolve_session.engine._prepare_stack_resolution()
        self.assertEqual("battlefield", resolve_card.zone)
        self.assertTrue(resolve_card.face_down)
        reveal_events = [
            ev
            for ev in resolve_session.state.events[before:]
            if ev.code == "card.reveal" and ev.details.get("object") == resolve_card.ref
        ]
        self.assertEqual([], reveal_events)
        for viewer in "ACD":
            self.assertNotIn("Lumithread Field", json.dumps(resolve_session.packet(f"pilot:{viewer}", full=True)))

        # Positive branch: face-down spell leaving stack to graveyard MUST reveal to all players.
        leave_session = self._session(7080902, players=4)
        leave_card = self._add_card(
            leave_session, name="Lumithread Field", ref="B4-STACK-GY", seat="B", zone="hand",
        )
        self._cast_morph_to_stack(leave_session, leave_card, seat="B")
        leave_session.initial_checkpoint = checkpoint_envelope(leave_session.state)
        before = len(leave_session.state.events)
        ZoneTransitionOwner(leave_session.engine).move_card(
            leave_card.object_id,
            "graveyard",
            reason="B4 708.9 countered face-down spell",
        )
        self.assertEqual("graveyard", leave_card.zone)
        self.assertFalse(leave_card.face_down)
        reveal_events = [
            ev
            for ev in leave_session.state.events[before:]
            if ev.code == "card.reveal" and ev.details.get("object") == leave_card.ref
        ]
        self.assertEqual(1, len(reveal_events))
        self.assertEqual(
            ("B", "Lumithread Field", "face_down_battlefield_departure"),
            (
                reveal_events[0].details.get("player"),
                reveal_events[0].details.get("card"),
                reveal_events[0].details.get("reason"),
            ),
        )
        for viewer in "ACD":
            self.assertIn("Lumithread Field", json.dumps(leave_session.packet(f"pilot:{viewer}", full=True)))

    def test_b4_708_3_manifest_and_cloak_suppress_static_and_etb_unlike_face_up(self):
        for method in ("manifest", "cloak"):
            with self.subTest(method=method):
                # Face-down entry suppresses both static ability (Lumithread Field) and ETB trigger (Viashino Firstblade).
                session = self._session(7080301 if method == "manifest" else 7080302, players=4)
                engine = session.engine
                witness_ref = engine.create_token(
                    "A",
                    name="B4 Static Witness",
                    characteristics={"type_line": "Token Creature", "power": "1", "toughness": "1"},
                    reason="B4 708.3 static witness",
                )[0]
                witness = engine._resolve_object("A", witness_ref)
                static_card = self._add_card(
                    session, name="Lumithread Field", ref=f"B4-STATIC-{method}", seat="A", zone="library",
                )
                etb_card = self._add_card(
                    session, name="Viashino Firstblade", ref=f"B4-ETB-{method}", seat="A", zone="library",
                )
                kwargs = {"manifest_entry": method == "manifest", "cloak_entry": method == "cloak"}
                ZoneTransitionOwner(engine).move_card(
                    static_card.object_id,
                    "battlefield",
                    controller="A",
                    semantic_events=True,
                    reason=f"B4 708.3 {method} static entry",
                    **kwargs,
                )
                ZoneTransitionOwner(engine).move_card(
                    etb_card.object_id,
                    "battlefield",
                    controller="A",
                    semantic_events=True,
                    reason=f"B4 708.3 {method} ETB entry",
                    **kwargs,
                )
                self.assertTrue(static_card.face_down)
                self.assertTrue(etb_card.face_down)
                self.assertEqual("1", engine._effective_card_data(witness)["toughness"])
                self.assertEqual([], engine.state.stack)
                self.assertEqual([], engine.state.pending_trigger_batches)
                self.assertEqual(
                    (2, 2),
                    (
                        engine._numeric_stat(etb_card.object_id, "power"),
                        engine._numeric_stat(etb_card.object_id, "toughness"),
                    ),
                )
                expected_kw = ["Ward {2}"] if method == "cloak" else []
                self.assertEqual(expected_kw, engine._effective_card_data(etb_card)["keywords"])
                for viewer in "BCD":
                    packet = json.dumps(session.packet(f"pilot:{viewer}", full=True))
                    self.assertNotIn("Lumithread Field", packet)
                    self.assertNotIn("Viashino Firstblade", packet)

        # Contrary control: normal face-up entry activates Lumithread Field's static buff AND Viashino Firstblade's ETB/haste.
        control = self._session(7080303, players=4)
        engine = control.engine
        witness_ref = engine.create_token(
            "A",
            name="B4 Face-Up Witness",
            characteristics={"type_line": "Token Creature", "power": "1", "toughness": "1"},
            reason="B4 708.3 face-up control witness",
        )[0]
        witness = engine._resolve_object("A", witness_ref)
        static_card = self._add_card(
            control, name="Lumithread Field", ref="B4-STATIC-UP", seat="A", zone="library",
        )
        etb_card = self._add_card(
            control, name="Viashino Firstblade", ref="B4-ETB-UP", seat="A", zone="library",
        )
        ZoneTransitionOwner(engine).move_card(
            static_card.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
            reason="B4 708.3 face-up static control",
        )
        ZoneTransitionOwner(engine).move_card(
            etb_card.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
            reason="B4 708.3 face-up ETB control",
        )
        self.assertFalse(static_card.face_down)
        self.assertFalse(etb_card.face_down)
        self.assertEqual("2", engine._effective_card_data(witness)["toughness"])
        self.assertIn("haste", [k.casefold() for k in engine._effective_card_data(etb_card)["keywords"]])
        self.assertTrue(bool(engine.state.stack or engine.state.pending_trigger_batches))
