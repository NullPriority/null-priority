"""Focused conformance tests for CR 702.184a phasing LKI and CR 614 boundaries."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.counter_permission import (
    CounterPermissionSnapshot,
    CounterProhibitionRule,
    FixedCounterProhibitionSpec,
)
from quorune.counter_permission_events import (
    COUNTER_PERMISSIONS_FIELD,
    COUNTER_PROHIBITED_FIELD,
    apply_counter_permissions,
    counter_event_is_prohibited,
)
from quorune.entry_designations import (
    BASIC_LAND_ENTRY_HANDLER_ID,
    BASIC_LAND_ENTRY_LIFE_FIELD,
    BASIC_LAND_ENTRY_PAID_FIELD,
    EntryDesignationKind,
)
from quorune.model import CardInstance
from quorune.phasing import phase_out_permanent, phase_out_permanents
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement.chosen_basic_land_entry import available_basic_land_payments
from quorune.replacement.model import (
    AffectedObject,
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEffectError,
    ReplacementEventBatch,
)
from quorune.replacement.operations import AddAmount, SetField
from quorune.replacement_effects import apply_replacement, replacement_choice
from quorune.rules.capabilities import load_default_capability_registry
from quorune.station import STATION_CONTEXT_KEY, station_resolution_power
from scripts.build_test_database import build_fixture_database
from card_setup_support import place_source_on_battlefield
from engine_advance_support import reset_session_checkpoint_and_logs, set_phase_step


class PhasingStationCib2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        db_path = Path(cls.tmp.name) / "station-cib2.sqlite3"
        warden_text = (
            "Each creature you control with toughness greater than its power "
            "stations permanents using its toughness rather than its power."
        )
        printed = Path(cls.tmp.name) / "station-cib2.json"
        printed.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "rulings": [],
                    "cards": [
                        {
                            "name": "Station Modifier CIB2",
                            "oracle_id": "c1b27184-0000-4000-8000-000000000001",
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

    def _activate_station(self, *, power: int, toughness: int, with_warden: bool = False):
        session = make_session(
            self.db, self.mishra, self.zimone, players=3, seed=702184992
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
            object_id="station-cib2-src",
            ref="STSRC",
            oracle_id=spacecraft_rec.oracle_id,
            printed_name=spacecraft_rec.name,
            owner="A",
            controller="A",
            zone="battlefield",
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        worker = place_source_on_battlefield(
            engine,
            source,
            power=power,
            toughness=toughness,
        )

        warden = None
        if with_warden:
            warden_rec = self.db.lookup("Station Modifier CIB2")
            warden = CardInstance(
                object_id="station-cib2-warden",
                ref="STWRD",
                oracle_id=warden_rec.oracle_id,
                printed_name=warden_rec.name,
                owner="A",
                controller="A",
                zone="battlefield",
                known_to=list(engine.seats),
                revealed_to=list(engine.seats),
            )
            engine.state.cards[warden.object_id] = warden
            engine.state.players["A"].zones["battlefield"].append(warden.object_id)

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        set_phase_step(engine, 'A')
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
        # Reset initial checkpoint and action history right after the programmatic
        # phase_out mutation so replay_record deterministically verifies the full
        # resolution path from the post-phase-out authoritative state.
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        steps = 0
        while engine.state.stack and steps < 30:
            decision = engine.state.pending_decision
            self.assertIsNotNone(decision)
            actor = decision.actors[0]
            res = scenario.accepted_action(self, session.act, f"pilot:{actor}", {"action_id": "pass"})
            steps += 1
        self.assertFalse(engine.state.stack)
        out = Path(self.tmp.name) / f"replay-{label}"
        session.save(out, include_review=False)
        replayed = replay_record(out, self.db, verify=True)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            replayed["final_state_hash"],
        )

    def test_cib2_station_phasing_out_cost_creature_pins_lki_and_replays(self):
        # CR 702.184a: phase_out_permanent pins Station LKI before setting phased_out.
        session, engine, source, worker, _, item = self._activate_station(
            power=3, toughness=4
        )
        self.assertIsNone(item.context[STATION_CONTEXT_KEY]["last_known_power"])

        phased_ref = phase_out_permanent(
            engine,
            ContinuousObjectIdentity(worker.object_id, worker.logical_object_id),
            actor="A",
            reason="cib2 phase out stationed creature",
        )
        self.assertEqual(worker.ref, phased_ref)
        self.assertTrue(worker.phased_out)
        self.assertEqual(3, item.context[STATION_CONTEXT_KEY]["last_known_power"])

        # Post-phase-out mutations must not affect pinned LKI.
        worker.annotations["continuous_power"] = 99
        self.assertEqual(3, station_resolution_power(engine, item))

        self._resolve_stack_and_verify_replay(session, engine, "station-phase-lki")
        self.assertEqual(3, source.counters.get("charge", 0))

    def test_cib2_station_simultaneous_phase_out_with_modifier_pins_greater_lki(self):
        # CR 702.184a,c: simultaneous phase-out evaluates modifier before mutating phased_out.
        session, engine, source, worker, warden, item = self._activate_station(
            power=2, toughness=5, with_warden=True
        )
        assert warden is not None
        phased = phase_out_permanents(
            engine,
            (
                ContinuousObjectIdentity(worker.object_id, worker.logical_object_id),
                ContinuousObjectIdentity(warden.object_id, warden.logical_object_id),
            ),
            actor="A",
            reason="cib2 simultaneous phase out",
        )
        self.assertEqual({worker.ref, warden.ref}, set(phased))
        self.assertTrue(worker.phased_out)
        self.assertTrue(warden.phased_out)
        station_data = item.context[STATION_CONTEXT_KEY]
        self.assertEqual(2, station_data["last_known_power"])
        self.assertEqual(5, station_data["last_known_toughness"])
        self.assertTrue(station_data["use_greater"])
        self.assertEqual(5, station_resolution_power(engine, item))

        self._resolve_stack_and_verify_replay(session, engine, "station-sim-phase")
        self.assertEqual(5, source.counters.get("charge", 0))

    def test_cib2_station_phase_out_when_type_changed_noncreature_pins_zero(self):
        # CR 702.184a, CR 608.2h, CR 208.3, CR 107.2: a tapped permanent that
        # ceased to be a creature before phasing out has no power/toughness, so
        # phase-out succeeds and pins 0 (not its former creature power).
        session, engine, source, worker, _, item = self._activate_station(power=3, toughness=4)
        worker.annotations["type_line"] = "Artifact"
        original_type = engine._effective_card_data

        def patched_effective(card, *args, **kwargs):
            data = dict(original_type(card, *args, **kwargs))
            if card.object_id == worker.object_id:
                data["type_line"] = "Artifact"
            return data

        engine._effective_card_data = patched_effective
        try:
            phased_ref = phase_out_permanent(
                engine,
                ContinuousObjectIdentity(worker.object_id, worker.logical_object_id),
                actor="A",
                reason="cib2 noncreature type change",
            )
            self.assertEqual(worker.ref, phased_ref)
            self.assertTrue(worker.phased_out)
            station_data = item.context[STATION_CONTEXT_KEY]
            self.assertEqual(0, station_data["last_known_power"])
            self.assertIsNone(station_data["last_known_toughness"])
            self.assertFalse(station_data["use_greater"])
            self.assertEqual(0, station_resolution_power(engine, item))
            self._resolve_stack_and_verify_replay(session, engine, "station-noncreature-phase")
            self.assertEqual(0, source.counters.get("charge", 0))
        finally:
            engine._effective_card_data = original_type


class ReplacementCr614Cib2Tests(unittest.TestCase):
    def _counter_event(self, *, amount: int = 2, prohibited: bool = False):
        payload = {
            "target_kind": "permanent",
            "target_zone": "battlefield",
            "target_controller": "A",
            "target_types": ["creature"],
            "counter_name": "+1/+1",
            "amount": 0 if prohibited else amount,
            "requested_amount": amount,
        }
        if prohibited:
            payload[COUNTER_PROHIBITED_FIELD] = True
        return ReplaceableEvent(
            event_id="ev-counter-1",
            kind="counter.place",
            affected_player=None,
            affected_object=AffectedObject("obj-1", "A", "A"),
            payload=payload,
        )

    def test_cib2_cr614_12b_simultaneous_basic_land_entry_life_budget(self):
        # Basic-land-entry payments share committed entry_life_payment per controller,
        # while generic non-basic-land entry effects are unaffected (614.12b remains blocked).
        type_field = EntryDesignationKind.BASIC_LAND_TYPE.event_field
        ev1 = ReplaceableEvent(
            event_id="ev-land-1",
            kind="zone.change",
            affected_player=None,
            affected_object=AffectedObject("l1", "A", "A"),
            payload={
                "object_ref": "L1",
                "destination": "battlefield",
                "destination_controller": "A",
                "entry_life_payment": 2,
                type_field: "Forest",
                BASIC_LAND_ENTRY_LIFE_FIELD: 2,
                BASIC_LAND_ENTRY_PAID_FIELD: True,
            },
        )
        ev2 = ReplaceableEvent(
            event_id="ev-land-2",
            kind="zone.change",
            affected_player=None,
            affected_object=AffectedObject("l2", "A", "A"),
            applied_effects=(f"{BASIC_LAND_ENTRY_HANDLER_ID}:L2:land-entry:Island",),
            payload={
                "object_ref": "L2",
                "destination": "battlefield",
                "destination_controller": "A",
                "entry_life_payment": 0,
                type_field: "Island",
                BASIC_LAND_ENTRY_LIFE_FIELD: 2,
                BASIC_LAND_ENTRY_PAID_FIELD: None,
            },
        )
        batch = ReplacementEventBatch(batch_id="cib2-batch", events=(ev1, ev2), apnap_order=("A", "B"))
        basic_payment = ReplacementEffect(
            effect_id=f"{BASIC_LAND_ENTRY_HANDLER_ID}:L2:pay",
            source_id="L2",
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            optional=True,
            conditions={"object_ref": {"eq": "L2"}, "destination": {"eq": "battlefield"}},
            operations=(AddAmount("entry_life_payment", 2), SetField(BASIC_LAND_ENTRY_PAID_FIELD, True)),
            decline_operations=(SetField("tapped", True), SetField(BASIC_LAND_ENTRY_PAID_FIELD, True)),
            label="Pay 2 life",
            decline_label="Enter tapped",
        )
        generic_shock = ReplacementEffect(
            effect_id="replacement.zone.entry-state.v1:S1:pay",
            source_id="S1",
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            optional=True,
            conditions={"object_ref": {"eq": "S1"}, "destination": {"eq": "battlefield"}},
            operations=(AddAmount("entry_life_payment", 2),),
            decline_operations=(SetField("tapped", True),),
            label="Shock pay 2 life",
            decline_label="Shock enter tapped",
        )
        updated = available_basic_land_payments(batch, (basic_payment, generic_shock))
        # L2 can no longer pay 2 life after L1 committed 2 against a budget of 2.
        self.assertFalse(updated[0].optional)
        self.assertEqual(basic_payment.decline_operations, updated[0].operations)
        # Non-basic-land entry payment is not rewritten by available_basic_land_payments.
        self.assertEqual(generic_shock, updated[1])

        # Payload fields alone do not establish that L2 made the intrinsic choice.
        without_choice = replace(batch, events=(ev1, replace(ev2, applied_effects=())))
        effects = (basic_payment, generic_shock)
        self.assertEqual(effects, available_basic_land_payments(without_choice, effects))

    def test_cib2_cr614_17_prohibited_counter_event_only_allows_self_replacement(self):
        # CR 614.17 / 614.17c: "prohibit" fails closed as a replacement op; prohibited
        # counter events suppress OTHER replacements while permitting SELF_REPLACEMENT.
        with self.assertRaisesRegex(ReplacementEffectError, "Unsupported replacement operation"):
            ReplacementEffect(
                effect_id="bad-prohibit",
                source_id="SRC",
                event_kind="zone.change",
                replacement_class=ReplacementClass.OTHER,
                operations=({"op": "prohibit"},),
            )

        prohibited = self._counter_event(amount=2, prohibited=True)
        other_fx = ReplacementEffect(
            effect_id="other-add",
            source_id="SRC1",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            operations=(AddAmount("amount", 1),),
        )
        self.assertIsNone(replacement_choice(prohibited, (other_fx,)))

        self_fx = ReplacementEffect(
            effect_id="self-set",
            source_id="SRC2",
            event_kind="counter.place",
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            operations=(SetField("amount", 0),),
        )
        choice = replacement_choice(prohibited, (other_fx, self_fx))
        self.assertIsNotNone(choice)
        self.assertEqual(("self-set",), choice.options)
        self.assertEqual(ReplacementClass.SELF_REPLACEMENT, choice.replacement_class)
        applied = apply_replacement(choice, (other_fx, self_fx), "self-set")
        self.assertEqual(("self-set",), applied.applied_effects)

    def test_cib2_cr614_17a_counter_permission_snapshot_gates_only_when_present(self):
        # Empty snapshot allows placement; adding a rule denies it while preserving
        # requested_amount; excluding that source before replacement restores it.
        event = self._counter_event(amount=3, prohibited=False)
        empty = CounterPermissionSnapshot(())
        allowed = apply_counter_permissions(event, empty)
        self.assertFalse(counter_event_is_prohibited(allowed))
        self.assertEqual(3, allowed.payload["amount"])

        rule = CounterProhibitionRule(
            spec=FixedCounterProhibitionSpec(
                target_kind="permanent", relation="any", counter_name="+1/+1", types_any=("creature",)
            ),
            source_object_id="prohibitor-1",
            source_controller="B",
        )
        denied = apply_counter_permissions(event, CounterPermissionSnapshot((rule,)))
        self.assertTrue(counter_event_is_prohibited(denied))
        self.assertEqual(0, denied.payload["amount"])
        self.assertEqual(3, denied.payload["requested_amount"])
        self.assertIn(COUNTER_PERMISSIONS_FIELD, denied.payload)

        restored = apply_counter_permissions(denied, excluded_sources=("prohibitor-1",))
        self.assertFalse(counter_event_is_prohibited(restored))
        self.assertEqual(3, restored.payload["amount"])

        # A non-self replacement recorded on a prohibited event must fail closed.
        bad_event = replace(denied, applied_effects=("other-fx",))
        other_fx = ReplacementEffect(
            effect_id="other-fx",
            source_id="SRC1",
            event_kind="counter.place",
            replacement_class=ReplacementClass.OTHER,
            operations=(AddAmount("amount", 1),),
        )
        with self.assertRaisesRegex(ValueError, "unexpectedly acquired replacements"):
            apply_counter_permissions(bad_event, CounterPermissionSnapshot((rule,)), effects=(other_fx,))


if __name__ == "__main__":
    unittest.main()
