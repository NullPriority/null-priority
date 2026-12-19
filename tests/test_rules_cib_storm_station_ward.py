"""Focused conformance tests for CR 702.40 (Storm), CR 702.184 (Station), and CR 702.21 (Ward)."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import (
    CardInstance,
    GameConfig,
    GameState,
    PlayerState,
    TurnEntry,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.station import (
    StationAbilityError,
    StationModifier,
    pin_host_station_departures,
    station_resolution_power,
)
from quorune.storm import STORM_SEMANTIC_KEY
from quorune.trigger_participation import (
    WARD_EXPERIENCE_CAPABILITY,
    WardSpec,
)
from scripts.build_test_database import build_fixture_database


class StormCibTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        double_storm_fixture = Path(cls.tmp.name) / "double-storm.json"
        double_storm_fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "rulings": [],
                    "cards": [
                        {
                            "oracle_id": "c1b07024-0000-4000-8000-000000000001",
                            "name": "Double Weather Test",
                            "type_line": "Instant",
                            "oracle_text": "You gain 3 life.\nStorm, storm",
                            "keywords": ["Storm"],
                            "colors": ["G"],
                            "color_identity": ["G"],
                            "mana_cost": "{1}{G}",
                            "cmc": 2.0,
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                        {
                            "oracle_id": "c1b07024-0000-4000-8000-000000000002",
                            "name": "Storm Span Test",
                            "type_line": "Instant",
                            "oracle_text": "You gain 3 life.\nStorm",
                            "keywords": ["Storm"],
                            "colors": ["G"],
                            "color_identity": ["G"],
                            "mana_cost": "{1}{G}",
                            "cmc": 2.0,
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        db_path = Path(cls.tmp.name) / "storm-cib.sqlite3"
        build_fixture_database([double_storm_fixture], db_path)
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.capabilities = load_default_capability_registry()

    def _make_engine_session(self, card_name: str, *, seed: str = "cib-storm"):
        record = self.db.lookup(card_name)
        programs = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            programs,
            (record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="provisional",
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
            promote_exact_effect_programs=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "ABCD"}
        players["A"].mana_pool.update({"C": 10, "G": 10})
        card = CardInstance(
            object_id="storm-card-1",
            ref="ST1",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="hand",
            known_to=["A"],
        )
        players["A"].zones["hand"].append(card.object_id)
        state = GameState(
            game_id=seed,
            config=GameConfig(
                auto_draw=False,
                auto_pass_empty_priority=False,
                semantic_policy="trusted_only",
                review_profile="commander_review",
            ),
            players=players,
            cards={card.object_id: card},
            deck_names={},
            commander_oracle_ids={},
            turn_order=["A", "B", "C", "D"],
            current_turn=TurnEntry("turn-1", "A", False),
            active_player="A",
            last_normal_turn_player="A",
            turn_sequence=1,
            started=True,
            phase="precombat_main",
            step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(self.db, state, programs)
        engine._grant_priority("A")
        engine.pump()
        session = CommanderSession(
            self.db,
            engine,
            StateProjector(self.db, state),
            initial_checkpoint=checkpoint_envelope(state),
        )
        return session, engine, card

    def _record_prior_spells(self, engine: CommanderEngine, count: int) -> None:
        for ordinal in range(1, count + 1):
            engine._log(
                "A",
                "stack.cast",
                f"Prior spell {ordinal}.",
                {"stack": f"prior-{ordinal}"},
            )
            engine._record_turn_history(
                "spell_cast",
                actor="A",
                object_incarnation=f"prior:{ordinal}",
                types=("instant",),
            )

    def test_cib_multiple_storm_instances_trigger_and_resolve_separately(self):
        # CR 702.40b: If a spell has multiple instances of storm, each triggers separately.
        record = self.db.lookup("Double Weather Test")
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        storm_nodes = [
            node
            for face in ir.faces
            for node in face.nodes
            if node.template_id == "storm-stack-cast-trigger-v1"
        ]
        self.assertEqual(2, len(storm_nodes))
        self.assertEqual(
            2,
            len({(node.span.start, node.span.end) for node in storm_nodes}),
        )
        for node in storm_nodes:
            self.assertEqual(
                "storm",
                record.oracle_text[node.span.start : node.span.end].casefold(),
            )

        session, engine, card = self._make_engine_session(
            "Double Weather Test", seed="cib-storm-double"
        )
        self._record_prior_spells(engine, 2)
        starting_life = engine.state.players["A"].life
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        result = session.act(
            "pilot:A",
            {"action_id": f"cast:{card.ref}", "pay": "auto"},
        )
        self.assertTrue(result.ok, result.summary)

        # Two simultaneous Storm triggers from the same controller require trigger ordering before stacking.
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("trigger.order", decision.kind)
        order_ids = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
        self.assertEqual(2, len(order_ids))
        order_res = session.act(
            "pilot:A",
            {"action_id": "order", "order": order_ids},
        )
        self.assertTrue(order_res.ok, order_res.summary)

        storm_triggers = [
            item
            for item in engine.state.stack
            if item.semantic_key == STORM_SEMANTIC_KEY
        ]
        self.assertEqual(2, len(storm_triggers), f"stack={engine.state.stack}, decision={engine.state.pending_decision}, batches={engine.state.pending_trigger_batches}")
        self.assertEqual(
            {1, 2},
            {item.context["storm_instance"] for item in storm_triggers},
        )
        self.assertEqual(
            [2, 2],
            [item.context["copy_count"] for item in storm_triggers],
        )
        self.assertEqual(2, len({item.stack_id for item in storm_triggers}))
        self.assertEqual(2, len({item.ref for item in storm_triggers}))

        # Resolve both Storm triggers and all 4 copies plus the original spell (5 * 3 = 15 life).
        steps = 0
        while engine.state.stack and steps < 200:
            if engine.state.pending_decision is not None:
                actor = engine.state.pending_decision.actors[0]
                act_res = session.act(f"pilot:{actor}", {"action_id": "pass"})
                self.assertTrue(act_res.ok, act_res.summary)
            else:
                engine.permissions.invalidate_current()
                engine.state.priority_player = None
                engine._prepare_stack_resolution()
            steps += 1
        self.assertFalse(engine.state.stack)
        self.assertEqual(starting_life + 15, engine.state.players["A"].life)

        out = Path(self.tmp.name) / "double-storm-replay"
        session.save(out, include_review=False)
        replayed = replay_record(out, self.db, verify=True)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            replayed["final_state_hash"],
        )

    def test_cib_storm_locks_prior_count_and_excludes_self_and_copies(self):
        # CR 702.40a: counts only spells cast before it this turn; copies do not increment count.
        session, engine, card = self._make_engine_session(
            "Storm Span Test", seed="cib-storm-lock"
        )
        self._record_prior_spells(engine, 1)
        result = session.act(
            "pilot:A",
            {"action_id": f"cast:{card.ref}", "pay": "auto"},
        )
        self.assertTrue(result.ok, result.summary)
        storm_triggers = [
            item
            for item in engine.state.stack
            if item.semantic_key == STORM_SEMANTIC_KEY
        ]
        self.assertEqual(1, len(storm_triggers))
        # Only the 1 prior spell counts; the Storm spell itself does not.
        self.assertEqual(1, storm_triggers[0].context["copy_count"])
        # Additional spells cast later do not alter the locked trigger count.
        self._record_prior_spells(engine, 3)
        self.assertEqual(1, storm_triggers[0].context["copy_count"])


class StationCibTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        db_path = Path(cls.tmp.name) / "station-cib.sqlite3"
        warden_text = (
            "Each creature you control with toughness greater than its power "
            "stations permanents using its toughness rather than its power."
        )
        printed = Path(cls.tmp.name) / "station-cib.json"
        printed.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "rulings": [],
                    "cards": [
                        {
                            "name": "Station Modifier CIB",
                            "oracle_id": "c1b07184-0000-4000-8000-000000000001",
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
        cls.warden_text = warden_text

    def _activate_station(self, *, power: int, toughness: int, with_warden: bool = False):
        session = make_session(
            self.db, self.mishra, self.zimone, players=3, seed=70218499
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
            object_id="station-src-1",
            ref="STSRC",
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
            warden_rec = self.db.lookup("Station Modifier CIB")
            warden = CardInstance(
                object_id="station-warden-1",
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
        res = session.act("pilot:A", {"action_id": action, "cost_cards": [worker.ref]})
        self.assertTrue(res.ok, res.summary)
        return session, engine, source, worker, warden, engine.state.stack[-1]

    def test_cib_station_phased_out_cost_creature_uses_pinned_lki_or_fails_closed(self):
        # CR 702.184a: phased-out cost creature uses pinned LKI if captured, else fails closed.
        _, engine, _, worker, _, item = self._activate_station(power=3, toughness=4)
        worker.phased_out = True
        with self.assertRaisesRegex(StationAbilityError, "phasing"):
            station_resolution_power(engine, item)

        # With pinned LKI (e.g. captured prior to phasing out), resolution uses LKI.
        worker.phased_out = False
        self.assertEqual(1, pin_host_station_departures(engine, (worker,)))
        worker.phased_out = True
        worker.annotations["continuous_power"] = 99
        self.assertEqual(3, station_resolution_power(engine, item))

    def test_cib_station_modifier_phased_out_and_lki_with_toughness(self):
        # CR 702.184c: Tapestry Warden modifier uses toughness when active, ignored when phased out.
        self.assertIs(
            StationModifier.GREATER_CHARACTERISTIC,
            StationModifier.bind(self.warden_text),
        )
        self.assertIsNone(StationModifier.bind("Creatures station using mana value."))

        _, engine, _, worker, warden, item = self._activate_station(
            power=2, toughness=5, with_warden=True
        )
        self.assertEqual(5, station_resolution_power(engine, item))

        # Phased-out modifier permanent does not apply.
        warden.phased_out = True
        self.assertEqual(2, station_resolution_power(engine, item))

        # Pin LKI while modifier is active, then phase out both; LKI preserves 5.
        warden.phased_out = False
        self.assertEqual(1, pin_host_station_departures(engine, (worker,)))
        warden.phased_out = True
        worker.phased_out = True
        self.assertEqual(5, station_resolution_power(engine, item))


class WardCibTests(unittest.TestCase):
    ward_x_body = "Ward {X}, where X is the number of experience counters you have."

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        rows = [
            {
                "oracle_id": "c1b07021-0000-4000-8000-000000000001",
                "name": "CIB Generic Ward Target",
                "type_line": "Creature — Bear",
                "oracle_text": "Ward {2}",
                "keywords": ["Ward"],
                "colors": [],
                "color_identity": [],
                "mana_cost": "{1}{G}",
                "cmc": 2.0,
                "layout": "normal",
                "legalities": {"commander": "legal"},
                "power": "2",
                "toughness": "2",
            },
            {
                "oracle_id": "c1b07021-0000-4000-8000-000000000002",
                "name": "CIB Experience Ward Target",
                "type_line": "Creature — Construct",
                "oracle_text": cls.ward_x_body,
                "keywords": ["Ward"],
                "colors": [],
                "color_identity": [],
                "mana_cost": "{3}",
                "cmc": 3.0,
                "layout": "normal",
                "legalities": {"commander": "legal"},
                "power": "2",
                "toughness": "3",
            },
            {
                "oracle_id": "c1b07021-0000-4000-8000-000000000003",
                "name": "CIB Removal Spell",
                "type_line": "Instant",
                "oracle_text": "Destroy target creature.",
                "keywords": [],
                "colors": ["B"],
                "color_identity": ["B"],
                "mana_cost": "{0}",
                "cmc": 0.0,
                "layout": "normal",
                "legalities": {"commander": "legal"},
            },
        ]
        fixture = Path(cls.tmp.name) / "ward-cib.json"
        fixture.write_text(
            json.dumps({"schema_version": 1, "rulings": [], "cards": rows}),
            encoding="utf-8",
        )
        db_path = Path(cls.tmp.name) / "ward-cib.sqlite3"
        build_fixture_database(fixture, db_path)
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()

    def _setup_game(self, target_name: str, *, caster: str = "A", owner: str = "B", mana: int = 5):
        target_rec = self.db.lookup(target_name)
        spell_rec = self.db.lookup("CIB Removal Spell")
        programs = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            programs,
            (target_rec, spell_rec),
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="provisional",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        players[caster].mana_pool["C"] = mana
        target = CardInstance("warded", "R1", target_rec.oracle_id, target_rec.name, owner, owner, "battlefield")
        spell = CardInstance("spell", "R2", spell_rec.oracle_id, spell_rec.name, caster, caster, "hand")
        players[owner].zones["battlefield"].append("warded")
        players[caster].zones["hand"].append("spell")
        state = GameState(
            game_id=f"cib-ward-{target_name}-{caster}",
            config=GameConfig(
                auto_draw=False,
                auto_pass_empty_priority=False,
                semantic_policy="trusted_only",
                review_profile="commander_review",
            ),
            players=players,
            cards={"warded": target, "spell": spell},
            deck_names={},
            commander_oracle_ids={},
            turn_order=list(players),
            current_turn=TurnEntry("t1", caster, False),
            active_player=caster,
            last_normal_turn_player=caster,
            turn_sequence=1,
            started=True,
            phase="precombat_main",
            step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(self.db, state, programs)
        engine._grant_priority(caster)
        engine.pump()
        session = CommanderSession(
            self.db,
            engine,
            StateProjector(self.db, state),
            initial_checkpoint=checkpoint_envelope(state),
        )
        return session, engine

    def _advance(self, session: CommanderSession, predicate):
        for _ in range(40):
            if predicate(session.state):
                return
            actors = list(session.pending_principals())
            self.assertTrue(actors, f"No pending actor while advancing: {session.state.stack}")
            res = session.act(actors[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Did not reach target state while advancing")

    def test_cib_ward_generic_triggers_for_opponent_only(self):
        # CR 702.21a: opponent targeting triggers Ward; controller targeting does not.
        own_session, own_engine = self._setup_game("CIB Generic Ward Target", caster="B", owner="B")
        res = own_session.act("pilot:B", {"action_id": "cast:R2", "pay": "auto", "targets": ["R1"]})
        self.assertTrue(res.ok, res.summary)
        self.assertFalse(any(item.semantic_key == "builtin:ward" for item in own_engine.state.stack))

        # Opponent targeting triggers Ward; declining counters the spell.
        opp_session, opp_engine = self._setup_game("CIB Generic Ward Target", caster="A", owner="B")
        res = opp_session.act("pilot:A", {"action_id": "cast:R2", "pay": "auto", "targets": ["R1"]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(2, len(opp_engine.state.stack))
        self.assertEqual("builtin:ward", opp_engine.state.stack[-1].semantic_key)
        self._advance(opp_session, lambda s: s.pending_decision.kind == "semantic.choice")
        res = opp_session.act("pilot:A", {"action_id": "choose", "pay": False})
        self.assertTrue(res.ok, res.summary)
        self._advance(opp_session, lambda s: not s.stack)
        self.assertEqual("battlefield", opp_engine.state.cards["warded"].zone)
        self.assertEqual("graveyard", opp_engine.state.cards["spell"].zone)

    def test_cib_experience_ward_determines_x_at_resolution_not_trigger(self):
        # CR 702.21b: X in a ward cost is determined when the ability resolves, not when it triggers.
        session, engine = self._setup_game("CIB Experience Ward Target", caster="A", owner="B", mana=5)
        engine.state.players["B"].counters["experience"] = 1
        res = session.act("pilot:A", {"action_id": "cast:R2", "pay": "auto", "targets": ["R1"]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(2, len(engine.state.stack))
        trigger = engine.state.stack[-1]
        self.assertEqual("builtin:ward", trigger.semantic_key)
        self.assertTrue(WardSpec.from_dict(trigger.context["ward_spec"]).experience_cost)

        # Increase controller's experience counters AFTER triggering, BEFORE resolution.
        engine.state.players["B"].counters["experience"] = 3
        self._advance(session, lambda s: s.pending_decision.kind == "semantic.choice")
        quote = engine.state.pending_decision.payload_by_actor["A"]["cost"]
        self.assertEqual({"GENERIC": 3}, quote)

        # Paying 3 lets the removal spell resolve and leaves 2 mana.
        res = session.act("pilot:A", {"action_id": "choose", "pay": True, "plan": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._advance(session, lambda s: not s.stack)
        self.assertEqual("graveyard", engine.state.cards["warded"].zone)
        self.assertEqual(2, engine.state.players["A"].mana_pool.get("C", 0))


if __name__ == "__main__":
    unittest.main()
