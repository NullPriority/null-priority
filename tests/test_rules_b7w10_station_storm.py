from __future__ import annotations

"""B7-w10 live conformance tests for CR 702.184 (Station) and CR 702.40 (Storm)."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.errors import StateInvariantError
from quorune.model import CardInstance, StackItem
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.station import (
    STATION_CONTEXT_KEY,
    StationAbilityError,
    StationPowerReference,
    StationValues,
    pin_station_departures,
    station_cost_choice,
    station_resolution_power,
)
from quorune.storm import (
    STORM_SEMANTIC_KEY,
    storm_trigger_items,
    validated_storm_trigger,
)
from scripts.build_test_database import build_fixture_database


WARDEN_STATIC = (
    "Each creature you control with toughness greater than its power "
    "stations permanents using its toughness rather than its power."
)


def _station_db(directory: str) -> CardDatabase:
    database = Path(directory) / "b7w10-station.sqlite3"
    printed = Path(directory) / "b7w10-warden.json"
    printed.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "cards": [
                    {
                        "name": "B7w10 Station Modifier Fixture",
                        "oracle_id": "702184c0-0000-4000-8000-000000000010",
                        "oracle_text": WARDEN_STATIC,
                        "type_line": "Artifact Creature — Robot",
                        "mana_cost": "{3}",
                        "cmc": 3.0,
                        "layout": "normal",
                        "keywords": [],
                        "colors": [],
                        "color_identity": [],
                        "legalities": {},
                        "produced_mana": [],
                        "power": "2",
                        "toughness": "5",
                        "released_at": "2025-08-01",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT / "tests" / "fixtures" / "fixed-counter-keyword-activations.json",
            ROOT / "tests" / "fixtures" / "station-rules-cards.json",
            printed,
        ],
        database,
    )
    return CardDatabase(database)


def _storm_db(directory: str) -> CardDatabase:
    database = Path(directory) / "b7w10-storm.sqlite3"
    double_storm = Path(directory) / "b7w10-double-storm.json"
    double_storm.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "cards": [
                    {
                        "name": "B7w10 Double Storm Fixture",
                        "oracle_id": "70240b00-0000-4000-8000-000000000040",
                        "oracle_text": "You gain 3 life.\nStorm, storm",
                        "type_line": "Instant",
                        "mana_cost": "{1}{G}",
                        "cmc": 2.0,
                        "layout": "normal",
                        "keywords": ["Storm"],
                        "colors": ["G"],
                        "color_identity": ["G"],
                        "legalities": {},
                        "produced_mana": [],
                        "released_at": "2025-08-01",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "prowess-cards.json",
            ROOT / "tests" / "fixtures" / "storm-cards.json",
            ROOT / "tests" / "fixtures" / "partial-copy-targets-cards.json",
            double_storm,
        ],
        database,
    )
    return CardDatabase(database)


class B7w10StationRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _station_db(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        session.engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def _add_card(
        self,
        session,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str = "battlefield",
        register: bool = True,
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        public = zone not in {"hand", "library"}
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
            known_to=list(engine.seats) if public else [seat],
            revealed_to=list(engine.seats) if public else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        if register:
            register_generated_programs(
                self.db,
                engine.semantics,
                (record,),
                trust_level="provisional",
                capability_registry=self.capabilities,
                capability_profile=engine.state.config.review_profile,
                promote_exact_runtime_handlers=True,
                promote_exact_effect_programs=True,
            )
        return card

    @staticmethod
    def _creature(engine, seat: str, name: str, power: int, toughness: int):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Robot",
                "power": str(power),
                "toughness": str(toughness),
            },
            reason="B7w10 Station fixture",
        )[0]
        return engine._resolve_object(seat, ref)

    @staticmethod
    def _add_warden(engine, seat: str):
        ref = engine.create_token(
            seat,
            name="B7w10 Warden",
            characteristics={
                "type_line": "Token Artifact Creature — Robot Soldier",
                "power": "3",
                "toughness": "4",
                "oracle_text": WARDEN_STATIC,
                "executable_oracle_text": WARDEN_STATIC,
            },
            reason="B7w10 Station modifier fixture",
        )[0]
        return engine._resolve_object(seat, ref)

    @staticmethod
    def _prepare_priority(session, seat: str = "A") -> None:
        engine = session.engine
        engine.state.active_player = seat
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority(seat)
        engine.pump()

    def _prepare(self, session, *, power: int, toughness: int):
        source = self._add_card(
            session,
            seat="A",
            name="Wedgelight Rammer",
            ref=f"A-b7w10-station-{session.engine.state.config.seed}",
        )
        worker = self._creature(
            session.engine,
            "A",
            f"B7w10 Worker {session.engine.state.config.seed}",
            power,
            toughness,
        )
        self._prepare_priority(session)
        abilities = [
            ability
            for ability in session.engine._activated_abilities(source)
            if station_cost_choice(ability) is not None
        ]
        self.assertEqual(1, len(abilities))
        return source, worker, f"activate:{source.ref}:{abilities[0].ability_id}"

    @staticmethod
    def _pass_until(session, predicate, *, limit: int = 48) -> None:
        for _ in range(limit):
            if predicate():
                return
            principals = session.pending_principals()
            if not principals:
                raise AssertionError("Station resolution stopped without a decision")
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Station resolution did not converge")

    def test_b7w10_station_values_validation_rejects_bad_types(self) -> None:
        self.assertEqual(0, StationValues(-3, -1, use_greater=True).quantity())
        self.assertEqual(5, StationValues(2, 5, use_greater=True).quantity())
        self.assertEqual(2, StationValues(2, 5, use_greater=False).quantity())
        for args in (
            (True, 4, False),
            (2, False, True),
            (2, None, True),
            (2, 4, 1),
        ):
            with self.subTest(args=args), self.assertRaises(StationAbilityError):
                StationValues(*args)  # type: ignore[arg-type]

    def test_b7w10_station_modifier_phased_out_source_ignored(self) -> None:
        session = self._session(70218430)
        engine = session.engine
        source, worker, action = self._prepare(session, power=2, toughness=5)
        modifier = self._add_warden(engine, "A")
        self._prepare_priority(session)
        result = session.act("pilot:A", {"action_id": action, "cost_cards": [worker.ref]})
        self.assertTrue(result.ok, result.summary)
        item = engine.state.stack[-1]
        self.assertEqual(5, station_resolution_power(engine, item))
        modifier.phased_out = True
        self.assertEqual(2, station_resolution_power(engine, item))
        self._pass_until(session, lambda: not engine.state.stack)
        self.assertEqual({"charge": 2}, source.counters)

    def test_b7w10_station_modifier_negative_stats_clamp_to_zero(self) -> None:
        session = self._session(70218431)
        engine = session.engine
        source, worker, action = self._prepare(session, power=-3, toughness=1)
        self._add_warden(engine, "A")
        self._prepare_priority(session)
        result = session.act("pilot:A", {"action_id": action, "cost_cards": [worker.ref]})
        self.assertTrue(result.ok, result.summary)
        item = engine.state.stack[-1]
        # With active modifier and (-3, 1), toughness (1) is used.
        self.assertEqual(1, station_resolution_power(engine, item))
        # When both power and toughness are negative before resolution, clamp to 0.
        worker.annotations["continuous_power"] = -3
        worker.annotations["continuous_toughness"] = -1
        self.assertEqual(0, station_resolution_power(engine, item))
        self.assertEqual(0, source.counters.get("charge", 0))

    def test_b7w10_station_modifier_with_counter_doubling_and_replay(self) -> None:
        session = self._session(70218432, players=3)
        engine = session.engine
        source, worker, action = self._prepare(session, power=2, toughness=5)
        self._add_warden(engine, "A")
        self._add_card(session, seat="A", name="Doubling Season", ref="A-b7w10-doubling")
        self._prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act("pilot:A", {"action_id": action, "cost_cards": [worker.ref]})
        self.assertTrue(result.ok, result.summary)
        self._pass_until(session, lambda: not engine.state.stack)
        self.assertEqual({"charge": 10}, source.counters)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "b7w10-station-doubled"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_b7w10_station_cost_creature_phasing_uses_pinned_lki_or_fails_closed(self) -> None:
        session = self._session(70218433)
        engine = session.engine
        _source, worker, action = self._prepare(session, power=2, toughness=5)
        self._add_warden(engine, "A")
        self._prepare_priority(session)
        result = session.act("pilot:A", {"action_id": action, "cost_cards": [worker.ref]})
        self.assertTrue(result.ok, result.summary)
        item = engine.state.stack[-1]

        # Without pinned LKI, phasing out still fails closed.
        worker.phased_out = True
        with self.assertRaisesRegex(StationAbilityError, "phasing"):
            station_resolution_power(engine, item)

        # With pinned v2 LKI (including use_greater), resolution uses the pinned value.
        self.assertEqual(
            1,
            pin_station_departures(
                [item],
                [(worker.object_id, worker.logical_object_id, StationValues(2, 5, True))],
            ),
        )
        self.assertEqual(5, station_resolution_power(engine, item))

    def test_b7w10_station_modifier_follows_cost_creature_control_change(self) -> None:
        session = self._session(70218434, players=2)
        engine = session.engine
        _source, worker, action = self._prepare(session, power=2, toughness=5)
        self._add_warden(engine, "B")
        self._prepare_priority(session)
        result = session.act("pilot:A", {"action_id": action, "cost_cards": [worker.ref]})
        self.assertTrue(result.ok, result.summary)
        item = engine.state.stack[-1]
        self.assertEqual(2, station_resolution_power(engine, item))
        # Transferring control of the tapped creature to B lets B's modifier apply.
        worker.controller = "B"
        self.assertEqual(5, station_resolution_power(engine, item))


class B7w10StormRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _storm_db(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _register_record(self, engine, record) -> None:
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
            promote_exact_effect_programs=True,
        )

    @staticmethod
    def _record_prior_spell(engine, seat: str, ordinal: int) -> None:
        engine._log(
            seat,
            "stack.cast",
            f"Prior spell {ordinal}.",
            {"stack": f"b7w10-prior-{ordinal}"},
        )
        engine._record_turn_history(
            "spell_cast",
            actor=seat,
            object_incarnation=f"b7w10:prior:{ordinal}",
            types=("instant",),
        )

    @staticmethod
    def _resolve_without_choice(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        if engine.state.pending_decision is not None:
            raise AssertionError(f"Unexpected decision: {engine.state.pending_decision.kind}")

    def test_b7w10_storm_multiple_printed_instances_create_separate_triggers(self) -> None:
        session = self._session(7024040)
        engine = session.engine
        double_storm = self.db.lookup("B7w10 Double Storm Fixture")
        self._register_record(engine, double_storm)
        card = CardInstance(
            object_id="fixture:b7w10-double-storm",
            ref="b7w10-double-storm",
            oracle_id=double_storm.oracle_id,
            printed_name=double_storm.name,
            owner="A",
            controller="A",
            zone="hand",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=["A"],
            revealed_to=[],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players["A"].zones["hand"].append(card.object_id)

        self._record_prior_spell(engine, "B", 1)
        self._record_prior_spell(engine, "C", 2)

        spell = StackItem(
            stack_id="stack:b7w10-double-spell",
            ref="S-b7w10-double",
            kind="spell",
            controller="A",
            label=double_storm.name,
            card_object_id=card.object_id,
            semantic_key=f"{double_storm.oracle_id}:spell:front",
            visibility=list(engine.seats),
        )
        # Verify the helper itself produces two distinct ordered triggers directly.
        program = engine.semantics.get(spell.semantic_key)
        triggers = storm_trigger_items(
            engine,
            spell=spell,
            card=card,
            program=program,
            prior_spell_count=2,
        )
        self.assertEqual(2, len(triggers))
        self.assertEqual([1, 2], [t.context["storm_instance"] for t in triggers])
        self.assertEqual([2, 2], [t.context["copy_count"] for t in triggers])
        self.assertEqual(2, len({t.stack_id for t in triggers}))
        self.assertEqual(2, len({t.ref for t in triggers}))

    def test_b7w10_storm_copies_preserve_x_and_modes_and_ignore_copy_cast_count(self) -> None:
        session = self._session(7024041)
        engine = session.engine
        base = self.db.lookup("Weather the Storm")
        self._register_record(engine, base)
        card = CardInstance(
            object_id="fixture:b7w10-xm-storm",
            ref="b7w10-xm-storm",
            oracle_id=base.oracle_id,
            printed_name=base.name,
            owner="A",
            controller="A",
            zone="stack",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card

        spell = StackItem(
            stack_id="stack:b7w10-xm-spell",
            ref="S-b7w10-xm",
            kind="spell",
            controller="A",
            label=base.name,
            card_object_id=card.object_id,
            semantic_key=f"{base.oracle_id}:spell:front",
            modes=["mode_b"],
            x_value=4,
            visibility=list(engine.seats),
        )
        engine.state.stack.append(spell)
        triggers = storm_trigger_items(
            engine,
            spell=spell,
            card=card,
            program=engine.semantics.get(spell.semantic_key),
            prior_spell_count=2,
        )
        self.assertEqual(1, len(triggers))
        trigger = triggers[0]
        engine.state.stack.append(trigger)

        before_casts = len(engine._current_turn_history("spell_cast"))
        self._resolve_without_choice(engine)
        copies = [item for item in engine.state.stack if item.kind == "spell_copy"]
        self.assertEqual(2, len(copies))
        for copy_item in copies:
            self.assertEqual(["mode_b"], copy_item.modes)
            self.assertEqual(4, copy_item.x_value)
        self.assertEqual(before_casts, len(engine._current_turn_history("spell_cast")))

    def test_b7w10_storm_multiple_instances_survive_source_counter(self) -> None:
        session = self._session(7024042)
        engine = session.engine
        double_storm = self.db.lookup("B7w10 Double Storm Fixture")
        self._register_record(engine, double_storm)
        card = CardInstance(
            object_id="fixture:b7w10-counter-storm",
            ref="b7w10-counter-storm",
            oracle_id=double_storm.oracle_id,
            printed_name=double_storm.name,
            owner="A",
            controller="A",
            zone="stack",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card

        spell = StackItem(
            stack_id="stack:b7w10-counter-spell",
            ref="S-b7w10-counter",
            kind="spell",
            controller="A",
            label=double_storm.name,
            card_object_id=card.object_id,
            semantic_key=f"{double_storm.oracle_id}:spell:front",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(spell)
        triggers = storm_trigger_items(
            engine,
            spell=spell,
            card=card,
            program=engine.semantics.get(spell.semantic_key),
            prior_spell_count=1,
        )
        self.assertEqual(2, len(triggers))
        engine.state.stack.extend(triggers)

        engine._counter_stack_item(
            spell.ref,
            reason="B7w10 counter original",
            as_rule=False,
            countered_by="B",
        )
        self.assertEqual("graveyard", card.zone)
        self.assertTrue(all(t in engine.state.stack for t in triggers))

        self._resolve_without_choice(engine)
        self.assertEqual(1, sum(item.kind == "spell_copy" for item in engine.state.stack))
        # Drain the first copy, then resolve the second Storm trigger.
        self._resolve_without_choice(engine)
        self._resolve_without_choice(engine)
        self.assertEqual(1, sum(item.kind == "spell_copy" for item in engine.state.stack))

    def test_b7w10_storm_validation_rejects_malformed_spec_and_instance(self) -> None:
        valid_item = StackItem(
            stack_id="stack:b7w10-val",
            ref="S-b7w10-val",
            kind="triggered_ability",
            controller="A",
            label="Test — Storm",
            semantic_key=STORM_SEMANTIC_KEY,
            context={"copy_count": 2, "copy_template": {"label": "Test"}},
        )
        count, template = validated_storm_trigger(valid_item)
        self.assertEqual(2, count)
        self.assertEqual({"label": "Test"}, template)

        for bad in (
            replace(valid_item, semantic_key="builtin:other"),
            replace(valid_item, context={"copy_count": -1, "copy_template": {}}),
            replace(valid_item, context={"copy_count": True, "copy_template": {}}),
            replace(valid_item, context={"copy_count": 1, "copy_template": "bad"}),
            replace(valid_item, context={"copy_count": 1, "copy_template": {}, "storm_instance": 1}),
            replace(valid_item, context={"copy_count": 1, "copy_template": {}, "storm_spec": {}}),
            replace(
                valid_item,
                context={
                    "copy_count": 1,
                    "copy_template": {},
                    "storm_spec": {"kind": "storm", "schema_version": 1},
                    "storm_instance": 0,
                },
            ),
            replace(
                valid_item,
                context={
                    "copy_count": 1,
                    "copy_template": {},
                    "storm_spec": {"kind": "prowess", "schema_version": 1},
                    "storm_instance": 1,
                },
            ),
        ):
            with self.subTest(bad=bad.context), self.assertRaises(StateInvariantError):
                validated_storm_trigger(bad)


if __name__ == "__main__":
    unittest.main()
