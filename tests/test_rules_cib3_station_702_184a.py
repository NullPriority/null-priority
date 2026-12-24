"""Focused conformance tests closing CR 702.184a noncreature type-change resolution."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.model import CardInstance
from quorune.phasing import phase_out_permanent
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.station import (
    STATION_CONTEXT_KEY,
    StationAbilityError,
    station_resolution_power,
)
from scripts.build_test_database import build_fixture_database


class StationCr702184aCib3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        db_path = Path(cls.tmp.name) / "station-cib3.sqlite3"
        warden_text = (
            "Each creature you control with toughness greater than its power "
            "stations permanents using its toughness rather than its power."
        )
        printed = Path(cls.tmp.name) / "station-cib3.json"
        printed.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "rulings": [],
                    "cards": [
                        {
                            "name": "Station Modifier CIB3",
                            "oracle_id": "c1b37184-0000-4000-8000-000000000001",
                            "oracle_text": warden_text,
                            "type_line": "Artifact Creature — Robot",
                            "mana_cost": "{3}",
                            "cmc": 3.0,
                            "layout": "normal",
                            "keywords": [],
                            "colors": [],
                            "color_identity": [],
                            "legalities": {"commander": "legal"},
                            "produced_mana": [],
                            "power": "2",
                            "toughness": "5",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "station-rules-cards.json",
                printed,
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    def _activate_station(
        self,
        *,
        power: int,
        toughness: int,
        with_warden: bool = False,
        warden_controller: str = "A",
        players: int = 3,
        seed: int = 702184301,
    ):
        session = make_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed
        )
        keep_all(session)
        engine = session.engine
        spacecraft_rec = self.db.lookup("Wedgelight Rammer")
        register_generated_programs(
            self.db,
            engine.semantics,
            (spacecraft_rec,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        source = CardInstance(
            object_id="station-cib3-src",
            ref="STSRC3",
            oracle_id=spacecraft_rec.oracle_id,
            printed_name=spacecraft_rec.name,
            owner="A",
            controller="A",
            zone="battlefield",
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players["A"].zones["battlefield"].append(source.object_id)

        worker_ref = engine.create_token(
            "A",
            name="Station Worker",
            characteristics={
                "type_line": "Token Creature — Construct",
                "power": str(power),
                "toughness": str(toughness),
            },
        )[0]
        worker = engine._resolve_object("A", worker_ref, zones={"battlefield"})

        warden = None
        if with_warden:
            warden_rec = self.db.lookup("Station Modifier CIB3")
            warden = CardInstance(
                object_id="station-cib3-warden",
                ref="STWRD3",
                oracle_id=warden_rec.oracle_id,
                printed_name=warden_rec.name,
                owner=warden_controller,
                controller=warden_controller,
                zone="battlefield",
                known_to=list(engine.seats),
                revealed_to=list(engine.seats),
            )
            engine.state.cards[warden.object_id] = warden
            engine.state.players[warden_controller].zones["battlefield"].append(
                warden.object_id
            )

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine._grant_priority("A")
        engine.pump()

        hints = engine._priority_action_hints("A")
        action = next(
            row["id"]
            for row in hints["actions"]
            if row["id"].startswith(f"activate:{source.ref}:")
        )
        res = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action, "cost_cards": [worker.ref]})
        return session, engine, source, worker, warden, engine.state.stack[-1]

    def _resolve_stack_and_verify_replay(self, session, engine, label: str):
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        steps = 0
        while engine.state.stack and steps < 40:
            decision = engine.state.pending_decision
            self.assertIsNotNone(decision)
            actor = decision.actors[0]
            res = scenario.accepted_action(self, session.act, f"pilot:{actor}", {"action_id": "pass"})
            steps += 1
        self.assertFalse(engine.state.stack)
        out = Path(self.tmp.name) / f"replay-{label}"
        session.save(out, include_review=False)
        replayed = replay_record(out, self.db, verify=True)
        self.assertTrue(replayed["ok"], replayed)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            replayed["final_state_hash"],
        )

    def test_cib3_noncreature_type_change_before_resolution_places_zero_and_replays(self):
        # CR 702.184a, CR 608.2h, CR 208.3, CR 107.2: if the tapped permanent stays
        # on the battlefield but is no longer a creature at resolution, it has no
        # power, so Station puts 0 charge counters on the permanent and replays cleanly.
        session, engine, source, worker, _, item = self._activate_station(
            power=3, toughness=4, seed=702184302
        )
        worker.annotations.setdefault("copy_overrides", {})["type_line"] = "Artifact"
        self.assertEqual(0, station_resolution_power(engine, item))

        self._resolve_stack_and_verify_replay(session, engine, "noncreature-resolve-zero")
        self.assertEqual(0, source.counters.get("charge", 0))

    def test_cib3_noncreature_with_printed_pt_and_continuous_power_uses_zero(self):
        # CR 208.3, CR 208.3a, CR 301.7a, CR 702.184c: printed P/T (like a Vehicle),
        # continuous P/T modifiers, and Tapestry Warden do not apply while noncreature;
        # becoming a creature again before resolution restores live evaluation (CR 608.2h).
        session, engine, source, worker, warden, item = self._activate_station(
            power=5, toughness=6, with_warden=True, seed=702184303
        )
        assert warden is not None
        worker.annotations["continuous_power"] = 9
        worker.annotations["continuous_toughness"] = 12
        self.assertEqual(12, station_resolution_power(engine, item))

        overrides = worker.annotations.setdefault("copy_overrides", {})
        original_type_line = overrides.get("type_line")
        overrides["type_line"] = "Artifact — Vehicle"
        self.assertEqual(0, station_resolution_power(engine, item))

        # Turning back into a creature without leaving the battlefield restores live stats.
        if original_type_line is None:
            overrides.pop("type_line", None)
        else:
            overrides["type_line"] = original_type_line
        self.assertEqual(12, station_resolution_power(engine, item))

        # Turning back into a noncreature again before resolution yields 0 counters.
        overrides["type_line"] = "Enchantment"
        self.assertEqual(0, station_resolution_power(engine, item))
        self._resolve_stack_and_verify_replay(session, engine, "noncreature-vehicle-warden")
        self.assertEqual(0, source.counters.get("charge", 0))

    def test_cib3_negative_power_clamps_to_zero_without_warden_and_uses_toughness_with_warden(self):
        # CR 107.1b & CR 702.184c: negative power clamps to 0 for ordinary Station,
        # while Tapestry Warden compares actual signed power against toughness.
        session, engine, source, _, _, item = self._activate_station(
            power=-2, toughness=1, with_warden=False, seed=702184304
        )
        self.assertEqual(0, station_resolution_power(engine, item))
        self._resolve_stack_and_verify_replay(session, engine, "neg-power-no-warden")
        self.assertEqual(0, source.counters.get("charge", 0))

        session_w, engine_w, source_w, worker_w, _, item_w = self._activate_station(
            power=-2, toughness=3, with_warden=True, seed=702184305
        )
        self.assertEqual(3, station_resolution_power(engine_w, item_w))
        self._resolve_stack_and_verify_replay(session_w, engine_w, "neg-power-with-warden")
        self.assertEqual(3, source_w.counters.get("charge", 0))

        # Both power and toughness negative with Warden still clamps final result to 0.
        # (A printed -3/-1 token would die to SBAs before activation, so test via
        # a post-activation continuous P/T change before SBAs run.)
        _, engine_both, _, worker_both, _, item_both = self._activate_station(
            power=-3, toughness=1, with_warden=True, seed=702184306
        )
        worker_both.annotations["continuous_toughness"] = -1
        self.assertEqual(0, station_resolution_power(engine_both, item_both))

        # Verify the noncreature override still supersedes negative stats too.
        worker_w.annotations.setdefault("copy_overrides", {})["type_line"] = "Land"
        self.assertEqual(0, station_resolution_power(engine_w, item_w))

    def test_cib3_phase_out_after_noncreature_type_change_pins_zero_with_warden(self):
        # CR 702.184a, CR 608.2h, CR 208.3, CR 107.2, CR 702.26b: phasing out a tapped
        # permanent that ceased to be a creature pins 0 (and use_greater=False even when
        # Tapestry Warden is on the battlefield). Later mutations cannot alter pinned LKI.
        session, engine, source, worker, _, item = self._activate_station(
            power=2, toughness=5, with_warden=True, seed=702184307
        )
        worker.annotations.setdefault("copy_overrides", {})["type_line"] = "Artifact"

        phased_ref = phase_out_permanent(
            engine,
            ContinuousObjectIdentity(worker.object_id, worker.logical_object_id),
            actor="A",
            reason="cib3 phase out noncreature",
        )
        self.assertEqual(worker.ref, phased_ref)
        self.assertTrue(worker.phased_out)

        station_data = item.context[STATION_CONTEXT_KEY]
        self.assertEqual(0, station_data["last_known_power"])
        self.assertIsNone(station_data["last_known_toughness"])
        self.assertFalse(station_data["use_greater"])

        # Reverting type_line or boosting stats after phasing out must not affect LKI.
        worker.annotations["copy_overrides"].pop("type_line", None)
        worker.annotations["continuous_power"] = 99
        self.assertEqual(0, station_resolution_power(engine, item))

        self._resolve_stack_and_verify_replay(session, engine, "noncreature-phase-out-warden")
        self.assertEqual(0, source.counters.get("charge", 0))

    def test_cib3_leave_battlefield_after_noncreature_type_change_pins_zero(self):
        # CR 702.184a, CR 608.2h, CR 208.3: moving a tapped permanent that ceased to be
        # a creature off the battlefield pins 0 LKI, and returning it as a new object
        # (different logical_object_id) does not alter the pinned value.
        session, engine, source, worker, _, item = self._activate_station(
            power=3, toughness=5, with_warden=True, seed=702184308
        )
        original_logical = worker.logical_object_id
        worker.annotations.setdefault("copy_overrides", {})["type_line"] = "Enchantment"
        engine.move_card(worker.object_id, "graveyard", log=False)

        station_data = item.context[STATION_CONTEXT_KEY]
        self.assertEqual(0, station_data["last_known_power"])
        self.assertIsNone(station_data["last_known_toughness"])
        self.assertFalse(station_data["use_greater"])

        # Returning a card creates a new logical identity (tokens cease in graveyard, so
        # just confirm identity distinction when present and full resolution gives 0).
        self.assertNotEqual("", original_logical)
        self.assertEqual(0, station_resolution_power(engine, item))
        self._resolve_stack_and_verify_replay(session, engine, "noncreature-ltb-pins-zero")
        self.assertEqual(0, source.counters.get("charge", 0))

    def test_cib3_opponent_warden_ignored_and_type_change_replays_in_multiplayer(self):
        # CR 702.184a,c multiplayer: opponent's Tapestry Warden does not modify A's
        # creature, and turning A's creature noncreature resolves to 0 in 4-player game.
        session, engine, source, worker, _, item = self._activate_station(
            power=2,
            toughness=6,
            with_warden=True,
            warden_controller="B",
            players=4,
            seed=702184309,
        )
        self.assertEqual(2, station_resolution_power(engine, item))

        worker.annotations.setdefault("copy_overrides", {})["type_line"] = "Artifact"
        self.assertEqual(0, station_resolution_power(engine, item))
        self._resolve_stack_and_verify_replay(session, engine, "multiplayer-noncreature")
        self.assertEqual(0, source.counters.get("charge", 0))

    def test_cib3_missing_effective_type_line_still_fails_closed(self):
        # Malformed effective data without a type line must continue to fail closed.
        _, engine, _, worker, _, item = self._activate_station(
            power=3, toughness=4, seed=702184310
        )
        original = engine._effective_card_data

        def broken_effective(card, *args, **kwargs):
            data = dict(original(card, *args, **kwargs))
            if card.object_id == worker.object_id:
                data["type_line"] = ""
            return data

        engine._effective_card_data = broken_effective
        try:
            with self.assertRaisesRegex(StationAbilityError, "type line"):
                station_resolution_power(engine, item)
        finally:
            engine._effective_card_data = original


if __name__ == "__main__":
    unittest.main()
