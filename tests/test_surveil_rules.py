from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import unittest
import uuid
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from common import minimal_card_record
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.library_surveillance import SurveilError
from quorune.rules.surveil_capability_shapes import (
    fixed_surveil_node_capabilities,
)
from quorune.semantic_runtime import SurveilLibraryIntent
from quorune.semantics import SemanticProgram, SemanticRegistry
from common import assert_saved_fixture_replay
from card_setup_support import register_fixture_card
from engine_advance_support import keep_all_and_clear_pending, reset_session_checkpoint_and_logs
from session_fixture_support import teardown_prepared_rules_cls
from tests.engine_card_fixture_support import place_zone_card


SURVEIL_CAPABILITY = "library.surveil.fixed_controller"
REGISTRY_PATH = Path(__file__).parents[1] / "quorune" / "rules" / "capability-registry.json"


def base_surveil_record() -> CardRecord:
    return minimal_card_record(
        oracle_id="fixture:fixed-surveil-base",
        name="Fixed Surveil Base",
        mana_cost="{1}{U}",
        mana_value=2.0,
        type_line="Sorcery",
        oracle_text="Surveil 2.",
        colors=("U",),
        color_identity=("U",),
        keywords=("Surveil",),
    )


class FixedSurveilCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()
        cls.base = base_surveil_record()

    def record(self, name: str, text: str, type_line: str) -> CardRecord:
        return replace(
            self.base,
            oracle_id=f"fixture:{name.casefold().replace(' ', '-')}",
            name=name,
            oracle_text=text,
            type_line=type_line,
        )

    def compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_fixed_surveil_compiles_across_spell_trigger_activation_and_sequence(self):
        fixtures = (
            self.record("Fixed Surveil Spell", "Surveil 2.", "Sorcery"),
            self.record(
                "Fixed Surveil Trigger",
                "When this artifact enters, surveil 2.",
                "Artifact",
            ),
            self.record(
                "Fixed Surveil Upkeep Trigger",
                "At the beginning of your upkeep, surveil 2.",
                "Enchantment",
            ),
            self.record(
                "Fixed Surveil Activation",
                "{2}, {T}: Surveil 1.",
                "Artifact",
            ),
            self.record(
                "Fixed Surveil Sequence",
                "Surveil 2. Draw a card.",
                "Sorcery",
            ),
        )
        for record in fixtures:
            with self.subTest(card=record.name):
                ir = self.compile(record)
                self.assertEqual("exact", ir.status)
                nodes = [node for face in ir.faces for node in face.nodes]
                self.assertTrue(nodes)
                surveil_effects = [
                    effect
                    for node in nodes
                    for effect in node.effects
                    if effect.get("op") == "surveil"
                ]
                self.assertEqual(1, len(surveil_effects))
                self.assertEqual("$controller", surveil_effects[0]["player"])
                self.assertGreater(surveil_effects[0]["count"], 0)
                self.assertTrue(
                    any(
                        SURVEIL_CAPABILITY in node.capability_dependencies
                        for node in nodes
                    )
                )

    def test_dynamic_targeted_linked_and_event_consumer_surveil_remain_residual(self):
        variants = (
            "Surveil 0.",
            "Surveil X.",
            "Target player surveils 2.",
            "Surveil 2, then draw a card for each card put into your graveyard this way.",
            "Whenever you surveil, draw a card for each card put into your graveyard this way.",
        )
        for index, text in enumerate(variants):
            with self.subTest(text=text):
                record = replace(
                    self.base,
                    oracle_id=f"fixture:unsupported-surveil-{index}",
                    oracle_text=text,
                    type_line=(
                        "Enchantment"
                        if text.casefold().startswith(("whenever", "at "))
                        else "Sorcery"
                    ),
                )
                ir = self.compile(record)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
        supported = replace(self.base, oracle_id="fixture:represented-surveil-observer",
            oracle_text="Whenever you surveil, draw a card.", type_line="Enchantment")
        self.assertEqual("exact", self.compile(supported).status)

    def test_surveil_shape_dependency_and_compiler_mutants_fail_closed(self):
        valid = ({"op": "surveil", "player": "$controller", "count": 2},)
        self.assertEqual(
            (SURVEIL_CAPABILITY,),
            fixed_surveil_node_capabilities(
                effects=valid,
                target_schema=None,
                mechanic_ids=("surveil",),
            ),
        )
        for effects, target, mechanics in (
            (({**valid[0], "count": True},), None, ("surveil",)),
            (({**valid[0], "count": 0},), None, ("surveil",)),
            (({**valid[0], "player": "$target.0"},), None, ("surveil",)),
            (({**valid[0], "extra": 1},), None, ("surveil",)),
            (valid, {"zones": ["player"]}, ("surveil",)),
            (valid, None, ()),
        ):
            with self.subTest(effects=effects, target=target, mechanics=mechanics):
                self.assertEqual(
                    (),
                    fixed_surveil_node_capabilities(
                        effects=effects,
                        target_schema=target,
                        mechanic_ids=mechanics,
                    ),
                )
        for dependency_id in (
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        ):
            value = read_capability_registry_document(REGISTRY_PATH)
            dependency = next(
                row
                for row in value["capabilities"]
                if row["id"] == dependency_id
            )
            dependency["status"] = "blocked"
            dependency["blockers"] = ["test mutation"]
            ir = compile_oracle_card(
                self.base,
                capability_registry=CapabilityRegistry(value),
                capability_profile="commander_review",
            )
            self.assertNotEqual("exact", ir.status)
        with patch(
            "quorune.oracle_ir.fixed_surveil_effect_template",
            return_value=None,
        ):
            ir = self.compile(self.base)
        self.assertNotEqual("exact", ir.status)


class FixedSurveilRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls) -> None:
        teardown_prepared_rules_cls(cls)

    def session(self, seed: int, *, players: int = 4, auto_pass_empty: bool = True):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=auto_pass_empty,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        engine = keep_all_and_clear_pending(session, keep_all_fn=keep_all)
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def begin_surveil(
        self,
        session,
        *,
        seat: str = "A",
        count: int = 3,
        expect_decision: bool = True,
        tail_effects: tuple[dict[str, object], ...] = (),
    ) -> tuple[str, ...]:
        engine = session.engine
        expected = tuple(
            engine.state.cards[object_id].ref
            for object_id in reversed(
                engine.state.players[seat].zones["library"][-count:]
            )
        )
        card = next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and card.is_card_object
            and card.zone not in {"command", "outside", "library"}
        )
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = seat
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        key = f"test:surveil:{seat}:{count}"
        program = SemanticProgram(
            key=key,
            label=f"Surveil {count}",
            effects=[
                {"op": "surveil", "player": seat, "count": count},
                *tail_effects,
            ],
            destination="graveyard",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id=uuid.uuid4().hex,
            ref=f"S-surveil-{seat}-{count}",
            kind="spell",
            controller=seat,
            label=program.label,
            card_object_id=card.object_id,
            semantic_key=key,
            default_destination="graveyard",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine._begin_resolve_item(
            item,
            program.effects,
            program.destination,
            note="typed Surveil regression",
        )
        if expect_decision:
            self.assertEqual(
                "semantic.choice",
                engine.state.pending_decision.kind,
            )
        return expected

    def register(self, engine, *records) -> None:
        register_fixture_card(
            self, engine, *records, register_fn=register_generated_programs
        )

    def add_card(self, engine, *, seat: str, name: str, ref: str):
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
        )
        return place_zone_card(engine.state, card, seat=seat, strict=True)

    def test_typed_dual_entry_surveys_one_privately_then_each_intrinsic_mana_option(self):
        from capability_registry_support import add_fixture_card
        from common import add_fixture_permanent, assert_fixture_replays, register_current_fixture_programs
        from engine_advance_support import enter_main_grant_and_reset_checkpoint
        from runtime_assertion_support import (
            advance_journey_until, assert_rejected_action_preserves_state_hash, pass_all_priority,
        )

        # Each printed land type gives a separate action, independent of reminder text.
        cases = (
            ("9ea747cf-5d04-4aa7-bdc3-8145860cd1ba", "Elegant Parlor", {"mountain": "R", "plains": "W"}),
            ("840119bf-e60f-4ff7-9c9b-d420d09df545", "Underground Mortuary", {"swamp": "B", "forest": "G"}),
            ("d2bcff58-7a8a-46ef-b6b3-39501d4c8e6e", "Thundering Falls", {"island": "U", "mountain": "R"}),
            ("216a2a92-9ca3-4ca3-8af7-686c13b04290", "Shadowy Backstreet", {"plains": "W", "swamp": "B"}),
            ("04e5e84f-8fd4-43ab-8f9d-5b24646f7ae5", "Raucous Theater", {"swamp": "B", "mountain": "R"}),
        )
        exercised = set()
        for oracle_id, name, colors in cases:
            record = self.db.lookup(name, fuzzy=False)
            self.assertEqual(oracle_id, record.oracle_id)
            first, second = colors
            for mode, subtype in (("top", first), ("graveyard", second), ("depart", None), ("empty", None)):
                with self.subTest(oracle_id=oracle_id, land=name, mode=mode, subtype=subtype):
                    session = self.session(305614, players=2, auto_pass_empty=False)
                    engine = session.engine
                    land = add_fixture_card(
                        self.db, session, self.capabilities, record, seat="A", zone="hand", ref="Dual",
                        register_programs=register_current_fixture_programs, card_cls=CardInstance,
                    )
                    programs = engine.semantics.programs_for_oracle(oracle_id)
                    self.assertCountEqual(
                        ["zone.change", "permanent.enter.self", "intrinsic_ability", "intrinsic_ability"],
                        [program.event for program in programs],
                    )
                    trigger, = (program for program in programs if program.event == "permanent.enter.self")
                    self.assertIn(SURVEIL_CAPABILITY, trigger.capability_dependencies)
                    self.assertTrue(engine.semantic_program_is_current_trusted(trigger))
                    if mode == "depart":
                        mine = add_fixture_permanent(engine, self.db, seat="B", name="Strip Mine", ref="Mine")
                    if mode == "empty":
                        for oid in list(session.state.players["A"].zones["library"]):
                            engine.move_card(oid, "graveyard", log=False)
                    session.state.players["A"].land_plays_remaining = 1
                    enter_main_grant_and_reset_checkpoint(session, checkpoint_fn=checkpoint_envelope)
                    decision = session.packet("pilot:A", full=True)["decision"]
                    play, = (a for a in decision["legal_actions"] if a["id"] == f"play-land:{land.ref}")
                    scenario.accepted_action(self, session.act, "pilot:A", {"action_id": play["id"]})
                    land = session.state.cards[land.object_id]
                    self.assertEqual(("battlefield", "A", True), (land.zone, land.controller, land.tapped))
                    types, subtypes, supertypes = engine._effective_type_parts(land)
                    self.assertEqual({"land"}, set(types))
                    self.assertEqual(set(colors), set(subtypes))
                    self.assertNotIn("basic", supertypes)
                    item, = session.state.stack
                    self.assertEqual(("triggered_ability", "A", trigger.key, land.object_id),
                                     (item.kind, item.controller, item.semantic_key, item.source_object_id))
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
                    self.assertFalse([a for a in actions if a.get("source") == land.ref])
                    for unavailable in colors:
                        assert_rejected_action_preserves_state_hash(
                            self, session, "pilot:A", {"action_id": f"activate:{land.ref}:intrinsic_{unavailable}"},
                        )
                    if mode == "depart":
                        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "pass"})
                        legal = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                        destroy, = (a for a in legal if a["id"].startswith(f"activate:{mine.ref}:")
                                    and a.get("target_schema"))
                        scenario.accepted_action(self, session.act, "pilot:B",
                                                 {"action_id": destroy["id"], "targets": [land.ref]})
                        pass_all_priority(session, stop_stack_len=1)
                        self.assertEqual("graveyard", session.state.cards[land.object_id].zone)
                        self.assertEqual([trigger.key], [entry.semantic_key for entry in session.state.stack])

                    self._resolve_dual_land_surveil(session, mode)
                    if subtype is not None:
                        turn = session.state.turn_sequence
                        advance_journey_until(
                            self, session, lambda s: s.state.turn_sequence > turn and s.state.active_player == "A"
                            and s.state.phase == "precombat_main", decision_principal="pilot:A",
                        )
                        self.assertFalse(session.state.cards[land.object_id].tapped)
                        actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
                        offers = [a for a in actions if a.get("source") == land.ref]
                        self.assertCountEqual([f"intrinsic_{t}" for t in colors], [a["ability"] for a in offers])
                        for action in offers:
                            self.assertEqual("activate", action["action"])
                            self.assertTrue(action["mana_ability"])
                        chosen, = (a for a in offers if a["ability"] == f"intrinsic_{subtype}")
                        other, = (a for a in offers if a["id"] != chosen["id"])
                        assert_rejected_action_preserves_state_hash(
                            self, session, "pilot:B", {"action_id": chosen["id"]},
                        )
                        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
                        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": chosen["id"]})
                        self.assertTrue(session.state.cards[land.object_id].tapped)
                        self.assertFalse(session.state.stack)
                        pool = session.state.players["A"].mana_pool
                        self.assertEqual({colors[subtype]: 1}, {k: v for k, v in pool.items() if v})
                        actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
                        self.assertEqual(
                            [(f"undo-mana:{land.ref}", "undo_mana", land.ref)],
                            [(a["id"], a["action"], a["source"]) for a in actions if a.get("source") == land.ref],
                        )
                        assert_rejected_action_preserves_state_hash(
                            self, session, "pilot:A", {"action_id": other["id"]},
                        )
                    assert_fixture_replays(self, session, self.db, "surveil-dual")
                    exercised.add((land.oracle_id, mode, colors.get(subtype)))
        self.assertEqual(20, len(exercised))
        self.assertEqual({
            (oid, mode, color) for oid, _, colors in cases
            for mode, color in zip(("top", "graveyard", "depart", "empty"), (*colors.values(), None, None))
        }, exercised)

    def _resolve_dual_land_surveil(self, session, mode):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash, pass_all_priority

        library = list(session.state.players["A"].zones["library"])
        graveyard = list(session.state.players["A"].zones["graveyard"])
        self.assertFalse(any(e.code == "library.surveil" for e in session.state.events))
        pass_all_priority(session)
        buried = []
        if mode == "empty":
            self.assertFalse(library)
            self.assertEqual("priority", session.state.pending_decision.kind)
        else:
            top = session.state.cards[library[-1]]
            unseen = session.state.cards[library[-2]]
            decision = session.state.pending_decision
            self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
            choice = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
            self.assertEqual("ordered_partition", choice["shape"])
            self.assertEqual([top.ref], choice["legal_refs"])
            self.assertEqual({"top": "top_to_bottom", "graveyard": "graveyard_top_to_bottom"},
                             {key: value["order"] for key, value in choice["partitions"].items()})
            self.assertTrue(choice["complete"] and choice["distinct"])
            opponent = session.packet("pilot:B", full=True)
            self.assertIsNone(opponent["decision"])
            self.assertNotIn(top.ref, json.dumps(opponent))
            self.assertNotIn(unseen.ref, json.dumps(opponent))
            if mode == "graveyard":
                buried = [top.ref]
            answer = {"action_id": "choose", "cards": {"top": [] if buried else [top.ref], "graveyard": buried}}
            assert_rejected_action_preserves_state_hash(self, session, "pilot:B", answer)
            for invalid in ({"top": [], "graveyard": []}, {"top": [unseen.ref], "graveyard": []},
                            {"top": [top.ref], "graveyard": [top.ref]}):
                assert_rejected_action_preserves_state_hash(
                    self, session, "pilot:A", {"action_id": "choose", "cards": invalid},
                )
            # Invalidate the issued top, then restore the checkpoint order for a legal retry and replay.
            session.state.players["A"].zones["library"][-2:] = reversed(library[-2:])
            assert_rejected_action_preserves_state_hash(self, session, "pilot:A", answer)
            session.state.players["A"].zones["library"][:] = library
            scenario.accepted_action(self, session.act, "pilot:A", answer)
            if buried:
                graveyard.append(library.pop())
            view = json.dumps(StateProjector(self.db, session.state)._snapshot("pilot:B"))
            self.assertEqual(bool(buried), top.ref in view)
            self.assertNotIn(unseen.ref, view)
        self.assertFalse(session.state.stack)
        self.assertEqual(library, session.state.players["A"].zones["library"])
        self.assertEqual(graveyard, session.state.players["A"].zones["graveyard"])
        event, = (e for e in session.state.events if e.code == "library.surveil")
        self.assertEqual(("A", len(buried)), (event.details["player"], event.details["graveyard_count"]))
        self.assertEqual((1, 0 if mode == "empty" else 1, buried),
                         (event.details["count"], event.details["looked_count"], event.details["objects"]))

    def test_modified_surveil_invalid_amount_and_zero(self):
        from unittest.mock import Mock

        from quorune.semantic_choices.context import SemanticChoiceContext
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_choices.surveil import SurveilChoiceHandler

        query = Mock()
        context = SemanticChoiceContext(
            actor="A", stack_ref="S1", stack_controller="A",
            stack_label="Surveil", source_ref=None, card_ref=None,
            semantic_program_id="surveil", semantic_program_version=None,
            query=query,
        )
        handler = SurveilChoiceHandler()
        effect = {"op": "surveil", "player": "A", "count": 0}
        result = handler.prepare(effect, context)
        self.assertIsNone(result.request)
        self.assertFalse(result.preparation_intents)
        query.additional_surveil_looks.assert_not_called()
        for invalid in (-1, True, 1.0, "2", None):
            with self.subTest(invalid=invalid):
                query.additional_surveil_looks.return_value = invalid
                with self.assertRaisesRegex(SemanticChoiceError, "additional Surveil"):
                    handler.prepare({**effect, "count": 1}, context)
        query.library_refs.assert_not_called()

    def _modified_window(self, session, *, count=3):
        from quorune.semantic_choices.context import SnapshotSemanticChoiceQuery

        engine = session.engine
        library = engine.state.players["A"].zones["library"]
        refs = tuple(engine.state.cards[key].ref for key in reversed(library))
        with patch.object(
            SnapshotSemanticChoiceQuery, "additional_surveil_looks",
            create=True, return_value=1,
        ) as modifier:
            self.begin_surveil(session, count=count)
            modifier.assert_called_once_with("A")
        schema = engine.state.pending_decision.payload_by_actor["A"][
            "legal_actions"
        ][0]["choice_schema"]
        self.assertEqual(refs[:count + 1], tuple(schema["legal_refs"]))
        return refs

    def test_modified_surveil_both_destinations_private_replay(self):
        for bury_extra in (False, True):
            with self.subTest(bury_extra=bury_extra):
                session = self.session(7012521)
                engine = session.engine
                refs = self._modified_window(session)
                first, second, third, extra = refs[:4]
                top = [third if bury_extra else extra, first]
                buried = [extra if bury_extra else third, second]
                self.assertEqual(4, len(engine.seats))
                for seat in engine.seats:
                    pending = json.dumps(
                        StateProjector(self.db, engine.state)._snapshot(f"pilot:{seat}")
                    )
                    if seat != "A":
                        for ref in refs[:4]:
                            self.assertNotIn(ref, pending)
                reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
                result = scenario.accepted_action(self, session.act, "pilot:A", {
                    "action_id": "choose",
                    "cards": {"top": top, "graveyard": buried},
                })
                zones = engine.state.players["A"].zones
                self.assertEqual(
                    tuple(top) + refs[4:],
                    tuple(engine.state.cards[key].ref for key in reversed(zones["library"])),
                )
                self.assertEqual(
                    buried,
                    [engine.state.cards[key].ref for key in reversed(zones["graveyard"])
                     if engine.state.cards[key].ref in refs[:4]],
                )
                event = next(e for e in reversed(engine.state.events)
                             if e.code == "library.surveil")
                self.assertEqual((3, 4), (event.details["count"], event.details["looked_count"]))
                self.assertEqual(buried, event.details["objects"])
                for seat in engine.seats:
                    view = json.dumps(
                        StateProjector(self.db, engine.state)._snapshot(f"pilot:{seat}")
                    )
                    for ref in buried:
                        self.assertIn(ref, view)
                    if seat != "A":
                        for ref in top:
                            self.assertNotIn(ref, view)
                replay = assert_saved_fixture_replay(self, session, "modified-surveil")
                self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_modified_surveil_rejects_unseen_duplicate_and_stale(self):
        session = self.session(7012522)
        engine = session.engine
        first, second, third, extra, unseen = self._modified_window(session)[:5]

        def reject(last):
            before = authoritative_state_hash(engine.state)
            result = scenario.rejected_action_without_message(self, session.act, "pilot:A", {
                "action_id": "choose",
                "cards": {"top": [second, first], "graveyard": [third, last]},
            })
            self.assertEqual(before, authoritative_state_hash(engine.state))

        reject(unseen)
        reject(first)
        library = engine.state.players["A"].zones["library"]
        old_order = library[:]
        key = library[-4]
        old_identity = engine.state.cards[key].logical_object_id
        engine.move_card(key, "hand", log=False)
        engine.move_card(key, "library", position="top", log=False)
        engine.state.players["A"].zones["library"][:] = old_order
        self.assertNotEqual(old_identity, engine.state.cards[key].logical_object_id)
        reject(extra)

    def test_modified_surveil_rolls_back_after_graveyard_move(self):
        from quorune.rules.library_partition import LibraryPartitionError

        session = self.session(7012524)
        engine = session.engine
        first, second, third, extra = self._modified_window(session)[:4]
        before = authoritative_state_hash(engine.state)
        answer = {
            "action_id": "choose",
            "cards": {"top": [third, first], "graveyard": [extra, second]},
        }
        with patch(
            "quorune.rules.library_surveillance.commit_ordered_library_partition",
            side_effect=LibraryPartitionError("injected failure after zone transitions"),
        ) as commit:
            rejected = session.act("pilot:A", answer)
            commit.assert_called_once()
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", answer)
        events = [e for e in engine.state.events if e.code == "library.surveil"]
        self.assertEqual([[extra, second]], [e.details["objects"] for e in events])

    def test_modified_surveil_replacement_is_private_until_arrival(self):
        session = self.session(7012525)
        engine = session.engine
        self.register(engine, self.db.lookup("Dauthi Voidwalker"))
        source = self.add_card(
            engine, seat="B", name="Dauthi Voidwalker", ref="extra-voidwalker",
        )
        engine.create_token(
            "B", name="", copy_of=source.ref, reason="Surveil replacement witness",
        )
        first, extra, unseen = self._modified_window(session, count=1)[:3]
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": "choose",
            "cards": {"top": [first], "graveyard": [extra]},
        })
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertFalse(any(e.code == "library.surveil" for e in engine.state.events))
        projector = StateProjector(self.db, engine.state)
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
            view = json.dumps(projector._snapshot(f"pilot:{seat}"))
            for ref in (first, extra, unseen):
                self.assertNotIn(ref, view)
        choice = projector._decision("pilot:A")["ctx"]["options"][0]["id"]
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": "choose", "choices": {"replacement": choice},
        })
        moved = next(card for card in engine.state.cards.values() if card.ref == extra)
        self.assertEqual(("exile", 1), (moved.zone, moved.counters["void"]))
        library = engine.state.players["A"].zones["library"]
        self.assertEqual(
            [first, unseen],
            [engine.state.cards[key].ref for key in reversed(library[-2:])],
        )
        event, = [e for e in engine.state.events if e.code == "library.surveil"]
        self.assertEqual((1, 2), (event.details["count"], event.details["looked_count"]))
        self.assertEqual([extra], event.details["objects"])

    def test_modified_surveil_rejects_top_drift_and_allows_retry(self):
        session = self.session(7012526)
        engine = session.engine
        first, second, extra = self._modified_window(session, count=2)[:3]
        answer = {
            "action_id": "choose",
            "cards": {"top": [extra, first], "graveyard": [second]},
        }
        library = engine.state.players["A"].zones["library"]
        original = library[:]
        library[-1], library[-3] = library[-3], library[-1]
        before = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act, "pilot:A", answer)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.players["A"].zones["library"][:] = original
        accepted = scenario.accepted_action(self, session.act, "pilot:A", answer)
        library = engine.state.players["A"].zones["library"]
        self.assertEqual(
            [extra, first],
            [engine.state.cards[key].ref for key in reversed(library[-2:])],
        )

    def test_modified_surveil_all_extra_cards_can_move_together(self):
        session = self.session(7012527)
        engine = session.engine
        first, extra, unseen = self._modified_window(session, count=1)[:3]
        result = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": "choose",
            "cards": {"top": [], "graveyard": [extra, first]},
        })
        zones = engine.state.players["A"].zones
        self.assertEqual(unseen, engine.state.cards[zones["library"][-1]].ref)
        self.assertEqual(
            [extra, first],
            [engine.state.cards[key].ref for key in reversed(zones["graveyard"])
             if engine.state.cards[key].ref in (first, extra)],
        )
        event, = [e for e in engine.state.events if e.code == "library.surveil"]
        self.assertEqual([extra, first], event.details["objects"])
        self.assertEqual(1, event.details["count"])
        self.assertEqual(2, event.details["graveyard_count"])

    def test_modified_surveil_short_library(self):
        session = self.session(7012523)
        engine = session.engine
        for key in engine.state.players["A"].zones["library"][:-2]:
            engine.move_card(key, "graveyard", log=False)
        first, second = self._modified_window(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": "choose",
            "cards": {"top": [second], "graveyard": [first]},
        })
        event = next(e for e in reversed(engine.state.events) if e.code == "library.surveil")
        self.assertEqual((3, 2), (event.details["count"], event.details["looked_count"]))
        self.assertEqual([first], event.details["objects"])
        self.assertEqual(
            [second],
            [engine.state.cards[key].ref for key in engine.state.players["A"].zones["library"]],
        )

    def test_surveil_orders_top_and_graveyard_and_replays_exactly(self):
        session = self.session(7012501)
        engine = session.engine
        expected = self.begin_surveil(session)
        schema = engine.state.pending_decision.payload_by_actor["A"][
            "legal_actions"
        ][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        self.assertEqual({"top", "graveyard"}, set(schema["partitions"]))
        self.assertNotIn("destination", schema)
        looked_cards = [
            next(card for card in engine.state.cards.values() if card.ref == ref)
            for ref in expected
        ]
        for seat in engine.seats:
            pending = json.dumps(
                StateProjector(self.db, engine.state)._snapshot(
                    f"pilot:{seat}"
                ),
                sort_keys=True,
            )
            self.assertTrue(
                all(card.object_id not in pending for card in looked_cards)
            )
            if seat != "A":
                self.assertTrue(all(ref not in pending for ref in expected))
        top = (expected[2],)
        graveyard = (expected[0], expected[1])
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {
                    "top": list(top),
                    "graveyard": list(graveyard),
                },
            },
        )
        self.assertEqual(
            list(top),
            [
                engine.state.cards[object_id].ref
                for object_id in reversed(
                    engine.state.players["A"].zones["library"][-len(top) :]
                )
            ],
        )
        self.assertEqual(
            list(graveyard),
            [
                engine.state.cards[object_id].ref
                for object_id in reversed(
                    engine.state.players["A"].zones["graveyard"]
                )
                if engine.state.cards[object_id].ref in graveyard
            ],
        )
        event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "library.surveil"
        )
        self.assertEqual(3, event.details["count"])
        self.assertEqual(3, event.details["looked_count"])
        self.assertEqual(list(graveyard), event.details["objects"])
        for seat in engine.seats:
            snapshot = StateProjector(self.db, engine.state)._snapshot(
                f"pilot:{seat}"
            )
            serialized = json.dumps(snapshot, sort_keys=True)
            self.assertTrue(
                all(
                    engine.state.cards[object_id].object_id not in serialized
                    for object_id in engine.state.players["A"].zones["graveyard"]
                )
            )
            if seat != "A":
                self.assertNotIn(top[0], serialized)
            self.assertTrue(all(ref in serialized for ref in graveyard))
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "surveil")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_surveil_short_and_empty_library_emit_exact_events(self):
        short = self.session(7012502)
        engine = short.engine
        library = engine.state.players["A"].zones["library"]
        for object_id in list(library[:-2]):
            engine.move_card(object_id, "graveyard", log=False)
        expected = self.begin_surveil(short, count=5)
        self.assertEqual(2, len(expected))
        accepted = scenario.accepted_action(self, short.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": list(expected), "graveyard": []},
            },
        )
        event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "library.surveil"
        )
        self.assertEqual(5, event.details["count"])
        self.assertEqual(2, event.details["looked_count"])

        empty = self.session(7012503)
        empty_engine = empty.engine
        for object_id in list(empty_engine.state.players["A"].zones["library"]):
            empty_engine.move_card(object_id, "graveyard", log=False)
        self.begin_surveil(empty, count=3, expect_decision=False)
        self.assertIsNone(empty_engine.state.pending_decision)
        event = next(
            event
            for event in reversed(empty_engine.state.events)
            if event.code == "library.surveil"
        )
        self.assertEqual(3, event.details["count"])
        self.assertEqual(0, event.details["looked_count"])

    def test_stale_identity_and_malformed_surveil_fail_before_mutation(self):
        session = self.session(7012504)
        engine = session.engine
        expected = self.begin_surveil(session)
        top = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        engine.move_card(top.object_id, "hand", log=False)
        engine.move_card(top.object_id, "library", position="top", log=False)
        before = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": list(expected), "graveyard": []},
            },
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with self.assertRaises((SurveilError, TypeError, ValueError)):
            SurveilLibraryIntent(
                actor="A",
                player="A",
                arrangement=None,
                requested_count=0,
                reason="malformed Surveil",
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_surveil_destination_replacement_resumes_before_public_commit(self):
        session = self.session(7012505)
        engine = session.engine
        self.register(engine, self.db.lookup("Dauthi Voidwalker"))
        voidwalker = self.add_card(
            engine,
            seat="B",
            name="Dauthi Voidwalker",
            ref="surveil-voidwalker",
        )
        engine.create_token(
            "B",
            name="",
            copy_of=voidwalker.ref,
            reason="Surveil replacement-order witness",
        )
        expected = self.begin_surveil(session, count=1)
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": [], "graveyard": list(expected)},
            },
        )
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        selected = next(
            card for card in engine.state.cards.values() if card.ref == expected[0]
        )
        self.assertEqual("library", selected.zone)
        self.assertIsNone(StateProjector(self.db, engine.state)._decision("pilot:B"))
        packet = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:B"),
            sort_keys=True,
        )
        self.assertNotIn(selected.ref, packet)
        projected = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertNotIn(selected.object_id, json.dumps(projected, sort_keys=True))
        replacement = projected["ctx"]["options"][0]["id"]
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choices": {"replacement": replacement},
            },
        )
        self.assertEqual("exile", selected.zone)
        self.assertEqual(1, selected.counters["void"])

    def test_surveil_then_draw_sequence_resumes_in_printed_order(self):
        session = self.session(7012508)
        engine = session.engine
        expected = self.begin_surveil(
            session,
            count=2,
            tail_effects=(
                {
                    "op": "draw",
                    "player": "A",
                    "count": 1,
                    "private": True,
                },
            ),
        )
        hand_before = len(engine.state.players["A"].zones["hand"])
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {
                    "top": [expected[1]],
                    "graveyard": [expected[0]],
                },
            },
        )
        self.assertEqual("graveyard", next(
            card for card in engine.state.cards.values() if card.ref == expected[0]
        ).zone)
        self.assertEqual("hand", next(
            card for card in engine.state.cards.values() if card.ref == expected[1]
        ).zone)
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["A"].zones["hand"]),
        )

    def test_residual_surveil_pairs_remain_fail_closed_at_cardprogram_boundary(self):
        variants = (
            (
                "unsupported-condition",
                "Surveil 2.\nIf you control a creature of the chosen type, draw a card.",
            ),
            (
                "multiple-targets",
                "Surveil 2.\nUp to two target players each draw a card.",
            ),
            (
                "linked-event-consumer",
                "Surveil 2.\nWhenever you surveil, draw a card for each card put into your graveyard this way.",
            ),
        )
        base = base_surveil_record()
        for index, (label, text) in enumerate(variants):
            with self.subTest(label=label):
                record = replace(
                    base,
                    oracle_id=f"fixture:residual-surveil-{index}",
                    name=f"Residual Surveil {label}",
                    oracle_text=text,
                    type_line="Sorcery",
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertTrue(
                    any(
                        SURVEIL_CAPABILITY in node.capability_dependencies
                        for face in ir.faces
                        for node in face.nodes
                    )
                )
                program = compile_best_available_card_program(
                    self.db,
                    record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual(
                    "unresolved",
                    program.trust_closure["trust_basis"],
                )
                self.assertTrue(program.residuals)
                self.assertTrue(
                    all(
                        ability.effects
                        and all(
                            effect.get("op") == "surveil"
                            for effect in ability.effects
                        )
                        for ability in program.abilities
                    )
                )

    def test_promoted_surveil_conditional_pair_is_capability_closed(self):
        record = replace(base_surveil_record(),
            oracle_id="fixture:promoted-surveil-public-condition",
            name="Promoted Surveil Public Condition",
            oracle_text="Surveil 2.\nIf you control an artifact, draw a card.")
        ir = compile_oracle_card(record, capability_registry=self.capabilities,
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program = compile_best_available_card_program(self.db, record,
            semantic_registry=SemanticRegistry(), capability_registry=self.capabilities,
            capability_profile="commander_review")
        self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
        self.assertFalse(program.residuals)
        operations = [effect["op"] for ability in program.abilities for effect in ability.effects]
        self.assertEqual(["surveil", "apply_if_public_condition"], operations)

    def test_promoted_surveil_event_consumer_pair_is_capability_closed(self):
        from quorune.card_programs import bind_card_program_runtime

        record = replace(base_surveil_record(),
            oracle_id="fixture:promoted-surveil-event-consumer",
            name="Promoted Surveil Event Consumer",
            oracle_text="Surveil 2.\nWhenever you surveil, draw a card.")
        ir = compile_oracle_card(record, capability_registry=self.capabilities,
            capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program = compile_best_available_card_program(self.db, record,
            semantic_registry=SemanticRegistry(), capability_registry=self.capabilities,
            capability_profile="commander_review")
        self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
        self.assertFalse(program.residuals)
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.capabilities,
            profile="commander_review")["strict_capability_ready"])
        observer = next(ability for ability in program.abilities if ability.event == "player.surveilled")
        self.assertEqual("$controller", observer.effects[0]["player"])
        self.assertEqual("draw", observer.effects[0]["op"])
        self.assertEqual(1, observer.effects[0]["count"])

    def test_surveil_runtime_validation_mutant_is_killed(self):
        def stale_rejection(seed: int) -> None:
            session = self.session(seed)
            engine = session.engine
            expected = self.begin_surveil(session, count=1)
            top = engine.state.cards[
                engine.state.players["A"].zones["library"][-1]
            ]
            engine.move_card(top.object_id, "hand", log=False)
            engine.move_card(top.object_id, "library", position="top", log=False)
            before = authoritative_state_hash(engine.state)
            result = scenario.rejected_action_without_message(self, session.act,
                "pilot:A",
                {
                    "action_id": "choose",
                    "cards": {"top": list(expected), "graveyard": []},
                },
            )
            self.assertEqual(before, authoritative_state_hash(engine.state))

        stale_rejection(7012506)
        from quorune.rules.library_surveillance import (
            SurveilArrangement,
            SurveilError,
            SurveilObjectIdentity,
            commit_surveil_arrangement,
        )

        def direct_stale_rejection(seed: int) -> None:
            session = self.session(seed)
            engine = session.engine
            expected = self.begin_surveil(session, count=1)
            raw = engine.state.pending_decision.continuation["effect"]["_looked_objects"]
            looked = tuple(SurveilObjectIdentity.from_dict(value) for value in raw)
            arrangement = SurveilArrangement(
                looked=looked,
                top_top_first=tuple(expected),
                graveyard_refs=(),
            )
            top = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
            engine.move_card(top.object_id, "hand", log=False)
            engine.move_card(top.object_id, "library", position="top", log=False)
            with self.assertRaises(SurveilError):
                commit_surveil_arrangement(
                    engine,
                    actor="A",
                    player="A",
                    arrangement=arrangement,
                    requested_count=1,
                    reason="Surveil mutant check",
                )

        direct_stale_rejection(7012507)
        with patch(
            "quorune.rules.library_surveillance._validated_looked_ids",
            side_effect=lambda host, actor, player, arrangement: {
                identity.ref: identity.object_id
                for identity in arrangement.looked
            },
        ):
            with self.assertRaises(AssertionError):
                direct_stale_rejection(7012508)


if __name__ == "__main__":
    unittest.main()
