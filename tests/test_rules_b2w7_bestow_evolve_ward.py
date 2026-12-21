from __future__ import annotations

"""B2-w7 live conformance tests for CR 702.103a (Bestow), 702.100d (Evolve), and 702.21b (Ward)."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, load_assets, load_fixture_decks, make_session
from runtime_card_fixture import RuntimeCardFixture
from quorune.bestow import (
    BESTOW_CAPABILITY_ID,
    BestowError,
    VARIABLE_BESTOW_CAPABILITY_ID,
    VariableManaBestowSpec,
    compile_variable_mana_bestow,
)
from quorune.card_programs import compile_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.bestow_nodes import (
    VARIABLE_BESTOW_TEMPLATE_ID,
    fixed_mana_bestow_keyword_node,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.errors import GameRuleError
from quorune.evolve import EVOLVED_EVENT
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, generated_programs, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


def _bestow_db(directory: str) -> CardDatabase:
    path = Path(directory) / "b2w7-bestow.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "bestow-cards.json",
        ],
        path,
    )
    return CardDatabase(path)


def _evolve_db(directory: str) -> CardDatabase:
    path = Path(directory) / "b2w7-evolve.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT / "tests" / "fixtures" / "evolve-cards.json",
        ],
        path,
    )
    return CardDatabase(path)


class B2W7VariableBestowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _bestow_db(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int, *records):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        registration = register_generated_programs(
            self.db,
            session.engine.semantics,
            records or (self.db.lookup("Nyxborn Hydra"),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        self.assertGreaterEqual(registration["programs_generated"], 1)
        return session

    @staticmethod
    def _add_card(engine, name: str, *, seat: str = "B", zone: str = "hand") -> CardInstance:
        record = engine.card_db.lookup(name)
        card = CardInstance(
            object_id=f"b2w7-bestow-{len(engine.state.cards) + 1}",
            ref=f"B2W7B-{len(engine.state.cards) + 1}",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=[seat] if zone == "hand" else list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    @staticmethod
    def _add_target(engine, *, seat: str = "B") -> CardInstance:
        ref = engine.create_token(
            seat,
            name="B2W7 Bestow Host",
            characteristics={
                "type_line": "Token Creature — Bear",
                "power": "2",
                "toughness": "2",
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def _prepare_main(engine, seat: str = "B") -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_player = seat

    @staticmethod
    def _resolve_top(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def test_b2w7_702_103a_variable_bestow_compiles_exact_and_rejects_malformed_specs(self) -> None:
        hydra = self.db.lookup("Nyxborn Hydra")
        ir = compile_oracle_card(
            hydra,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = next(
            n for n in ir.faces[0].nodes if n.template_id == VARIABLE_BESTOW_TEMPLATE_ID
        )
        self.assertTrue(node.lowerable)
        self.assertTrue(node.exact)
        self.assertEqual((VARIABLE_BESTOW_CAPABILITY_ID,), node.capability_dependencies)
        spec = VariableManaBestowSpec.from_dict(node.handlers[0]["bestow"])
        self.assertEqual("{X}{G}{G}", spec.cost_text)
        self.assertEqual(1, spec.x_symbols)
        self.assertEqual(
            {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 2, "C": 0},
            dict(spec.mana_cost),
        )
        program = compile_card_program(
            self.db,
            hydra,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual((), program.residuals)
        self.assertEqual("capability_closed", program.trust_closure["trust_basis"])

        # Negative: malformed VariableManaBestowSpec descriptors fail closed.
        raw = spec.to_dict()
        for mutation in (
            {"schema_version": 1},
            {"x_symbols": 2},
            {"x_symbols": 0},
            {"ability_id": "ab2"},
            {"cost_text": "{3}{G}"},
            {"mana_cost": {**raw["mana_cost"], "G": 1}},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(BestowError):
                    VariableManaBestowSpec.from_dict({**raw, **mutation})

        # Negative: fixed ordinary-mana and hybrid/snow costs do not compile as variable Bestow.
        self.assertIsNone(
            compile_variable_mana_bestow(
                material_line="Bestow {3}{G}",
                oracle_line="Bestow {3}{G}",
                line_index=0,
            )
        )
        self.assertIsNone(
            compile_variable_mana_bestow(
                material_line="Bestow {X}{G/W}{G}",
                oracle_line="Bestow {X}{G/W}{G}",
                line_index=0,
            )
        )
        residuals = []
        unsupported_node = fixed_mana_bestow_keyword_node(
            node_id="front:n1",
            line="Bestow {S}{G}",
            material_line="Bestow {S}{G}",
            span=SourceSpan(start=0, end=13, line=1),
            mechanics=("bestow",),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(unsupported_node)
        self.assertFalse(unsupported_node.lowerable)
        self.assertEqual((BESTOW_CAPABILITY_ID,), unsupported_node.capability_dependencies)
        self.assertEqual(1, len(residuals))

    def test_b2w7_702_103a_variable_bestow_live_cast_attaches_with_x_counters_and_replays(self) -> None:
        session = self._session(702103901)
        engine = session.engine
        hydra = self._add_card(engine, "Nyxborn Hydra")
        target = self._add_target(engine)
        self._prepare_main(engine)
        engine.state.players["B"].mana_pool.update({"C": 2, "G": 2})

        hints = engine._priority_action_hints("B")
        action = next(row for row in hints["actions"] if row["id"] == f"cast:{hydra.ref}")
        options = {option["id"]: option for option in action["cost_options"]}
        self.assertIn("bestow", options)
        bestow_option = options["bestow"]
        self.assertEqual("bestow", bestow_option["id"])
        self.assertIn("{X}{G}{G}", bestow_option["label"])

        # Negative: noncreature target rejected atomically with no rules-state change.
        def _rules_state():
            data = engine.state.to_dict()
            for player in data["players"].values():
                player["stats"].pop("decision_optimization", None)
            return data

        before = _rules_state()
        with self.assertRaises(GameRuleError):
            engine._cast(
                "B",
                {
                    "card": hydra.ref,
                    "cost_option": "bestow",
                    "x": 2,
                    "targets": ["A"],
                    "pay": "manual",
                    "payment": {"C": 2, "G": 2},
                },
            )
        self.assertEqual(before, _rules_state())
        self.assertEqual("hand", hydra.zone)

        # Positive: cast Nyxborn Hydra for Bestow with X=2 paying {2}{G}{G}.
        engine._cast(
            "B",
            {
                "card": hydra.ref,
                "cost_option": "bestow",
                "x": 2,
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 2, "G": 2},
            },
        )
        stack_item = engine.state.stack[-1]
        self.assertEqual("bestow", stack_item.context.get("cost_option"))
        self.assertEqual(2, stack_item.x_value)
        stack_types, stack_subtypes, _ = engine._type_parts(
            engine._effective_card_data(hydra)["type_line"]
        )
        self.assertIn("enchantment", stack_types)
        self.assertIn("aura", stack_subtypes)
        self.assertNotIn("creature", stack_types)

        self._resolve_top(engine)
        self.assertEqual(target.object_id, hydra.attached_to)
        self.assertEqual(2, hydra.counters.get("+1/+1", 0))
        self.assertEqual(4, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(4, engine._numeric_stat(target.object_id, "toughness"))
        granted_keywords = {
            value.casefold() for value in engine._effective_card_data(target)["keywords"]
        }
        self.assertTrue({"reach", "trample"} <= granted_keywords)

        # Exact replay check.
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.started = True
        engine._grant_priority("D")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act(
            "pilot:D",
            {
                "action_id": "concede",
                "choices": {"confirm_concede": True},
                "plan": "B2W7_VARIABLE_BESTOW_REPLAY",
                "reason": "Verify attached variable Bestow state replay.",
            },
        )
        self.assertTrue(result.ok, result.summary)
        with tempfile.TemporaryDirectory() as tmp:
            record_dir = Path(tmp) / "variable-bestow-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)


class B2W7RepeatedEvolveReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = _evolve_db(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return session

    def _register_double_evolve(self, engine, source: CardInstance):
        self.db = RuntimeCardFixture.fork(self, self.db)
        base = self.db.by_oracle_id(source.oracle_id)
        double_record = replace(
            base,
            oracle_id="00000000-0000-4000-8000-000070210099",
            name="B2W7 Double Evolve Fixture",
            oracle_text="Evolve, evolve",
            keywords=("Evolve",),
        )
        double_record = self.db.add_record(double_record)
        source.oracle_id = double_record.oracle_id
        source.printed_name = double_record.name
        engine.card_db = self.db
        for program in tuple(engine.semantics.programs_for_oracle(source.oracle_id)):
            if program.event == "creature.enter":
                engine.semantics.remove(program.key)
        programs = [
            program
            for program in generated_programs(
                self.db,
                double_record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
            if program.provenance.get("template_id")
            == "evolve-creature-enter-counter-v1"
        ]
        self.assertEqual(2, len(programs))
        for program in programs:
            engine.semantics.put(program)

    def _add_card(self, engine, *, seat: str, name: str, ref: str, zone: str) -> CardInstance:
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=ref,
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    @staticmethod
    def _observe_evolutions(engine) -> list[dict]:
        observed: list[dict] = []
        original_dispatch = engine._dispatch_semantic_event

        def _capture(event_name, context, *args, **kwargs):
            if event_name == EVOLVED_EVENT:
                observed.append(dict(context))
            return original_dispatch(event_name, context, *args, **kwargs)

        engine._dispatch_semantic_event = _capture
        return observed

    def test_b2w7_702_100d_repeated_evolve_instances_trigger_resolve_and_replay_independently(self) -> None:
        session = self._session(702100901)
        engine = session.engine
        source = self._add_card(
            engine,
            seat="A",
            name="Cloudfin Raptor",
            ref="b2w7-double-evolve-source",
            zone="battlefield",
        )
        entered = self._add_card(
            engine,
            seat="A",
            name="Evolve Test Beast",
            ref="b2w7-double-evolve-entrant",
            zone="hand",
        )
        self._register_double_evolve(engine, source)
        observed = self._observe_evolutions(engine)

        # Enter one larger creature; both Evolve instances on the same permanent must trigger separately.
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.move_card(
            entered.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
            reason="B2W7 double evolve entry",
        )
        self.assertTrue(engine._stabilize())
        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        trigger_refs = [
            item.ref for item in engine.state.pending_trigger_batches[0].items
        ]
        self.assertEqual(2, len(trigger_refs))
        self.assertEqual(2, len(set(trigger_refs)))
        accepted = session.act("pilot:A", {"action_id": "order", "triggers": trigger_refs})
        self.assertTrue(accepted.ok, accepted.summary)

        triggers = [item.ref for item in reversed(engine.state.stack)]
        self.assertEqual(2, len(triggers))
        self.assertEqual(2, len(set(triggers)))
        self.assertEqual(
            2,
            len({item.semantic_key for item in engine.state.stack}),
            "Each repeated Evolve instance must carry its own ability identity",
        )

        # Checkpoint right before resolving both triggers for deterministic replay verification.
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for expected_count, trigger_ref in enumerate(triggers, start=1):
            self.assertEqual(trigger_ref, engine.state.stack[-1].ref)
            for seat in engine.seats:
                result = session.act(f"pilot:{seat}", {"action_id": "pass"})
                self.assertTrue(result.ok, result.summary)
            self.assertEqual(
                expected_count,
                engine.state.cards[source.object_id].counters["+1/+1"],
            )
            self.assertEqual(triggers[:expected_count], [e["trigger"] for e in observed])

        self.assertFalse(engine.state.stack)
        self.assertEqual(2, source.counters["+1/+1"])
        self.assertEqual(2, len(observed))
        expected_hash = authoritative_state_hash(engine.state)
        self.assertEqual(
            [
                {
                    "event_id": f"evolve:{trigger}",
                    "trigger": trigger,
                    "card": source.ref,
                    "card_zone_change_counter": source.zone_change_counter,
                    "controller": "A",
                    "amount": 1,
                }
                for trigger in triggers
            ],
            observed,
        )

        with tempfile.TemporaryDirectory() as tmp:
            record_dir = Path(tmp) / "b2w7-double-evolve-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_b2w7_702_100d_repeated_evolve_second_trigger_equalizes_without_second_event(self) -> None:
        session = self._session(702100902)
        engine = session.engine
        source = self._add_card(
            engine,
            seat="A",
            name="Cloudfin Raptor",
            ref="b2w7-eq-evolve-source",
            zone="battlefield",
        )
        # 1/2 entrant equalizes Cloudfin Raptor (0/1) after its first +1/+1 counter.
        entered_ref = engine.create_token(
            "A",
            name="Equalizing Entrant",
            characteristics={
                "type_line": "Token Creature — Fish",
                "power": "1",
                "toughness": "2",
            },
        )[0]
        # Register double evolve before removing/re-entering isn't needed; move the token out & back or register first.
        engine.move_card(
            engine._resolve_object("A", entered_ref, zones={"battlefield"}).object_id,
            "exile",
            log=False,
        )
        self._register_double_evolve(engine, source)
        observed = self._observe_evolutions(engine)

        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        engine.state.priority_player = None
        token = engine.create_token(
            "A",
            name="Equalizing Entrant",
            characteristics={
                "type_line": "Token Creature — Fish",
                "power": "1",
                "toughness": "2",
            },
        )[0]
        self.assertTrue(token)
        self.assertTrue(engine._stabilize())
        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        trigger_refs = [
            item.ref for item in engine.state.pending_trigger_batches[0].items
        ]
        self.assertEqual(2, len(trigger_refs))
        accepted = session.act("pilot:A", {"action_id": "order", "triggers": trigger_refs})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(2, len(engine.state.stack))

        # First trigger resolves -> +1/+1 counter (0/1 -> 1/2).
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(1, source.counters.get("+1/+1", 0))
        self.assertEqual(1, len(observed))

        # Second trigger resolves -> intervening-if now fails (1/2 is not larger than 1/2).
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(1, source.counters.get("+1/+1", 0))
        self.assertEqual(1, len(observed))
        self.assertFalse(engine.state.stack)


class B2W7MultipleWardInstancesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return session

    def _add_card(self, engine, seat: str, name: str, ref: str, *, zone: str = "battlefield") -> CardInstance:
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=ref,
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def test_b2w7_702_21b_printed_and_granted_ward_instances_trigger_independently(self) -> None:
        from quorune.ability_fragments import ability_fragment_to_dict
        from quorune.continuous_effect_model import (
            ContinuousEffect,
            ContinuousEffectDuration,
            ContinuousEffectOrigin,
            ContinuousObjectIdentity,
            ContinuousOperation,
            Layer,
            ObjectQuerySpec,
        )
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.model import StackItem
        from quorune.trigger_participation import WardSpec
        from quorune.trigger_processing import collect_ward_occurrences

        session = self._session(702210901)
        engine = session.engine
        throne = self._add_card(engine, seat="A", name="Roaming Throne", ref="b2w7-ward-throne")
        register_generated_programs(
            self.db,
            engine.semantics,
            (self.db.lookup("Roaming Throne"),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        identity = ContinuousObjectIdentity(
            object_id=throne.object_id,
            logical_object_id=throne.logical_object_id,
        )
        # Grant two additional distinct Ward instances onto the same permanent.
        for idx, ward_spec in enumerate((WardSpec(generic_cost=3), WardSpec(life_payment=2)), start=1):
            commit_continuous_effect(
                engine.state,
                ContinuousEffect(
                    effect_id=f"b2w7:grant-ward-{idx}",
                    source_id=f"b2w7:ward-source-{idx}",
                    layer=Layer.ABILITY,
                    sublayer="6",
                    timestamp=engine._next_zone_timestamp(),
                    operations=(
                        ContinuousOperation(
                            "add_ability_fragment",
                            ability_fragment_to_dict(ward_spec),
                        ),
                    ),
                    origin=ContinuousEffectOrigin.RESOLUTION,
                    duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                    applies=ObjectQuerySpec(zones=("battlefield",)),
                    locked_objects=(identity,),
                ),
            )
        targeted = StackItem(
            stack_id="b2w7-ward-spell",
            ref="b2w7-ward-spell",
            kind="spell",
            controller="B",
            label="Test Removal",
            targets=[throne.ref],
            context={},
        )
        engine.state.stack.append(targeted)

        refs = collect_ward_occurrences(engine, targeted)
        self.assertEqual(3, len(refs))
        items = engine.state.pending_trigger_batches[0].items
        self.assertEqual({"A"}, {item.controller for item in items})
        self.assertEqual(
            sorted(
                [("generic", 2), ("generic", 3), ("life", 2)],
                key=str,
            ),
            sorted(
                [
                    ("generic", item.event_facts["cost"]["GENERIC"])
                    if item.event_facts["cost"].get("GENERIC", 0) > 0
                    else ("life", item.event_facts["ward_spec"]["life_payment"])
                    for item in items
                ],
                key=str,
            ),
        )

        # Negative: controller's own spell never triggers any of the 3 Ward instances.
        engine.state.pending_trigger_batches.clear()
        own_spell = StackItem(
            stack_id="b2w7-ward-own-spell",
            ref="b2w7-ward-own-spell",
            kind="spell",
            controller="A",
            label="Own Spell",
            targets=[throne.ref],
            context={},
        )
        self.assertEqual([], collect_ward_occurrences(engine, own_spell))


if __name__ == "__main__":
    unittest.main()
