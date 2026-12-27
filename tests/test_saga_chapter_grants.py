from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from quorune.ability_fragments import GrantedActivatedAbilitySpec, ability_fragment_to_dict
from quorune.carddb import CardRecord
from quorune.effect_runtime.damage_life_and_turns import _apply_grant_ability_fragment
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry
from quorune.rules.saga_chapter_grants import (
    SAGA_CHAPTER_GRANT_CAPABILITY,
    saga_chapter_grant_effect,
    saga_chapter_grant_runtime_dependencies,
)
from quorune.semantic_runtime.values import resolve_semantic_value
from fixture_db_support import attach_fixture_db_deck
from common import ROOT, minimal_card_record
from quorune.object_query import ObjectQueryResult
from quorune.replacement.immutable import thaw_value
from quorune.rules import saga_chapter_grants as grants
from scripts.compact_ci_dependencies import read_card_fixture
from native_database_fixture import native_database_setup, native_database_teardown


def cohort_record():
    fixture = read_card_fixture(ROOT / "tests/fixtures/pinned-ci-backfill-part-01-cards.json")
    source, = (row for row in fixture["cards"] if row["oracle_id"] == "9fe1f3ef-2c30-4ccc-9a67-5349e98e2502")
    rulings = tuple(row for row in fixture["rulings"] if row["oracle_id"] == source["oracle_id"])
    return minimal_card_record(
        oracle_id=source["oracle_id"], name=source["name"], mana_cost=source["mana_cost"],
        mana_value=source["cmc"], type_line=source["type_line"], oracle_text=source["oracle_text"],
        colors=tuple(source["colors"]), color_identity=tuple(source["color_identity"]),
    ), rulings


def creature_row(ref, seat="A", **flags):
    return ObjectQueryResult(ref, ref, "Body", seat, seat, "battlefield", types=("creature",),
                             logical_object_id=ref + "@1", **flags)


def prepare_cohort(rows, *, fragment=None, actor="A", controller="A"):
    query = SimpleNamespace(active_seats=("A", "B"), objects=lambda **kwargs: rows)
    context = SimpleNamespace(actor=actor, stack_controller=controller, query=query,
                              stack_label="Chapter", source_ref="saga")
    effect = grants.saga_cohort_instruction(fragment, player=actor)
    return grants.SagaCreatureCohortHandler().prepare(effect, context)


def cohort_program(fragment=None, chapter=3):
    from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    effect = grants.saga_cohort_instruction(fragment)
    return SimpleNamespace(
        oracle_id="fixture", ability_id="trigger:front:n2" + (":chapter:2" if chapter == 2 else ""),
        active_zone="battlefield", trigger_limit=None,
        event=f"saga.chapter.{chapter}", target_schema=None, cost_schema=None, event_condition=None, handlers=(),
        destination=None, requires_arbiter=False, effects=(effect,),
        coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "saga_chapter_dispatch", "apnap_trigger_placement"),
        provenance={"face_id": "front", "source_span": {"line": 2, "start": 89, "end": 179},
                    "source_oracle_hash": "oracle", "source_rulings_hash": "rulings",
                    "template_id": f"ordinary-saga-chapter-{chapter}-v1"},
        capability_dependencies=grants.saga_cohort_dependencies(effect),
    )


def cohort_fragment():
    return ability_fragment_to_dict(GrantedActivatedAbilitySpec(
        ability_id="ability:granted:front:n2", semantic_key="fixture:ability:granted:front:n2",
        cost_text="{T}", effect_text="Add one mana of any color.", tap_source=True, mana_ability=True,
        fixed_mana_outputs=tuple(((color, 1),) for color in "WUBRG"),
    ))


def commit_cohort(engine, *, actor="A", mana=False, copy=False, trust_child=True):
    """Isolate stack and registry inputs while exercising the real counter and layer owners."""
    from copy import copy as shallow_copy

    fragment = cohort_fragment() if mana else None
    program = cohort_program(fragment, 1 if mana else 3)
    rows = engine._semantic_choice_object_rows(actor)
    plan = prepare_cohort(rows, fragment=fragment, actor=actor, controller=actor)
    for intent in plan.preparation_intents:
        engine.place_counters_intent(replace(intent, source_ref=None))
    if not plan.auto_continue.prepend_effects:
        return ()
    retained, = plan.auto_continue.prepend_effects
    item = SimpleNamespace(controller=actor, ref="chapter-stack", semantic_key="chapter",
                           kind="triggered_ability_copy" if copy else "triggered_ability",
                           context={"currently_resolving": True})
    effect = {**thaw_value(retained), "_runtime_source": {
        "stack_ref": item.ref, "object_id": "departed", "logical_object_id": "departed@1", "card_ref": "saga",
    }}
    state = shallow_copy(engine.state)
    state.stack = [item]
    child = SimpleNamespace(
        oracle_id="fixture", ability_id="ability:granted:front:n2", event="activate", active_zone="battlefield",
        effects=(), event_condition=None, target_schema=None,
        provenance={**program.provenance, "granted_only": True, "source_span": {"line": 2, "start": 148, "end": 178}},
    )
    host = Mock(wraps=engine, state=state, active_seats=engine.active_seats)
    host.semantics.get.side_effect = {"chapter": program, "fixture:ability:granted:front:n2": child}.get
    host.semantic_program_is_current_trusted.side_effect = lambda p: p is program or (trust_child and p is child)
    return grants.apply_saga_cohort_grant(host, effect, actor=actor, reason="Resolve creature chapter")


class SagaChapterGrantCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.record = CardRecord(
            oracle_id="00000000-0000-4000-8000-000006116001", name="Fixture Saga", mana_cost="{2}",
            mana_value=2, type_line="Enchantment — Saga", oracle_text='I — This Saga gains "{T}: Add {C}."',
            power=None, toughness=None, loyalty=None, defense=None, colors=(), color_identity=(), keywords=(),
            produced_mana=(), layout="normal", released_at="2026-01-01", legalities={"commander": "legal"},
            faces=(), raw={},
        )

    def compile(self, record):
        return compile_oracle_card(record, capability_registry=self.capabilities, capability_profile="commander_review")

    def test_exact_quoted_source_span_and_independent_mana_child(self):
        chapter, child = self.compile(self.record).faces[0].nodes
        self.assertEqual("saga.chapter.1", chapter.event)
        self.assertEqual("granted_mana_ability", child.kind)
        self.assertTrue(child.exact)
        self.assertEqual("{T}: Add {C}.", self.record.oracle_text[child.span.start:child.span.end])
        self.assertEqual("$source.zone_object", chapter.effects[0]["source"])
        self.assertIn(SAGA_CHAPTER_GRANT_CAPABILITY, chapter.capability_dependencies)
        self.assertEqual([{"C": 1}], chapter.effects[0]["fragment"]["value"]["fixed_mana_outputs"])

    def test_source_grant_route_omission_restores_material_residual(self):
        with patch("quorune.compiler.saga_chapter_grants.saga_chapter_grant", return_value=None):
            ir = self.compile(self.record)
        self.assertEqual("unresolved", ir.faces[0].nodes[0].event)
        self.assertEqual(("saga_chapter",), tuple(row.kind for row in ir.material_residuals))

    def test_missing_grant_capability_blocks_chapter_with_exact_child(self):
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != SAGA_CHAPTER_GRANT_CAPABILITY]
        raw["aggregates"] = [
            {**row, "capabilities": [key for key in row["capabilities"] if key != SAGA_CHAPTER_GRANT_CAPABILITY]}
            for row in raw["aggregates"] if set(row["capabilities"]) != {SAGA_CHAPTER_GRANT_CAPABILITY}
        ]
        capabilities = CapabilityRegistry(raw)
        capabilities.mark_evidence_verified(self.capabilities.evidence_fingerprint)
        ir = compile_oracle_card(self.record, capability_registry=capabilities, capability_profile="commander_review")
        chapter, child = ir.faces[0].nodes
        self.assertFalse(chapter.exact)
        self.assertTrue(child.exact)
        self.assertIn(
            f"capability:missing:{SAGA_CHAPTER_GRANT_CAPABILITY}",
            ir.material_residuals[0].blockers,
        )

    def test_missing_source_and_outside_duration_do_not_lower(self):
        for record_index, record in enumerate((
            replace(self.record, type_line="Enchantment"),
            replace(self.record, oracle_text=self.record.oracle_text + " until end of turn."),
        )):
            with self.subTest(record_index=record_index):
                ir = self.compile(record)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(any(node.effects for node in ir.faces[0].nodes))


class SagaChapterGrantTests(unittest.TestCase):
    create_cohort_database = native_database_setup(
        filename="cohort.sqlite3", sources=("bound-effect-program-cards.json", "counter-prohibition-cards.json"),
    )
    tearDownClass = native_database_teardown()

    @classmethod
    def setUpClass(cls):
        cls.create_cohort_database()
        cls.record, cls.rulings = cohort_record()

    def board(self):
        from test_final_saga_chapter_native import FinalSagaChapterNativeTests
        board = FinalSagaChapterNativeTests()
        board.db = self.db
        board.registry = self.registry
        board.start()
        return board, board.add("Generic Bound Body", "recipient")

    def test_sagacohort_counter_replacement_and_observers(self):
        board, card = self.board()
        board.add("Generic Bound Counter Doubler", "doubler")
        card.counters["+1/+1"] = 2
        commit_cohort(board.engine)
        self.assertEqual(4, card.counters["+1/+1"])
        self.assertIn("trample", board.engine._combat_keywords(card))

    def test_sagacohort_prevented_counter_still_grants(self):
        board, card = self.board()
        board.add("Solemnity", "prohibition", seat="B")
        commit_cohort(board.engine)
        self.assertNotIn("+1/+1", card.counters)
        self.assertIn("indestructible", board.engine._combat_keywords(card))

    def test_sagacohort_cleanup_different_lifetimes(self):
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
        board, card = self.board()
        commit_cohort(board.engine, mana=True)
        commit_cohort(board.engine)
        self.assertEqual(1, expire_end_of_turn_continuous_effects(board.session.state))
        self.assertEqual(0, expire_end_of_turn_continuous_effects(board.session.state))
        grant, = board.session.state.continuous_effects
        self.assertEqual("A", grant.expires_on_next_turn_of)
        self.assertEqual(1, card.counters["+1/+1"])
        self.assertNotIn("trample", board.engine._combat_keywords(card))

    def test_sagacohort_independent_keyword_sources(self):
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
        board, card = self.board()
        self.assertIn("vigilance", board.engine._combat_keywords(card))
        commit_cohort(board.engine)
        expire_end_of_turn_continuous_effects(board.session.state)
        self.assertIn("vigilance", board.engine._combat_keywords(card))
        self.assertNotIn("indestructible", board.engine._combat_keywords(card))

    def test_sagacohort_indestructible_limits(self):
        from quorune.destruction import destroy_permanent_refs
        board, card = self.board()
        ordinary = board.add("Generic Bound Body", "ordinary", seat="B")
        commit_cohort(board.engine)
        destroy_permanent_refs(board.engine, (card.ref, ordinary.ref), actor="B", reason="Destroy creatures")
        self.assertEqual(("battlefield", "graveyard"), (card.zone, ordinary.zone))
        board.engine.move_card(card.object_id, "exile", reason="Exile creature")
        self.assertEqual("exile", card.zone)

    def test_sagacohort_controller_and_incarnation(self):
        board, card = self.board()
        commit_cohort(board.engine)
        board.session.state.players["A"].zones["battlefield"].remove(card.object_id)
        board.session.state.players["B"].zones["battlefield"].append(card.object_id)
        card.controller = "B"
        self.assertIn("indestructible", board.engine._combat_keywords(card))
        previous = card.logical_object_id
        board.engine.move_card(card.object_id, "exile", reason="Blink")
        board.engine.move_card(card.object_id, "battlefield", controller="A", reason="Return")
        self.assertNotEqual(previous, card.logical_object_id)
        self.assertNotIn("indestructible", board.engine._combat_keywords(card))

    def test_sagacohort_overlapping_grants(self):
        board, card = self.board()
        commit_cohort(board.engine, mana=True)
        late = board.add("Generic Bound Body", "late")
        commit_cohort(board.engine, mana=True)
        first, second = board.session.state.continuous_effects
        self.assertNotEqual(first.effect_id, second.effect_id)
        self.assertEqual([card.object_id], [subject.object_id for subject in first.locked_objects])
        self.assertCountEqual([card.object_id, late.object_id], [subject.object_id for subject in second.locked_objects])

    def test_sagacohort_independent_expiry_and_departure(self):
        from quorune.continuous_effect_state import expire_next_turn_continuous_effects
        board, card = self.board()
        other = board.add("Generic Bound Body", "other", seat="B")
        commit_cohort(board.engine, mana=True)
        commit_cohort(board.engine, actor="B", mana=True, copy=True)
        expire_next_turn_continuous_effects(board.session.state, "B", departed_turn=True)
        grant, = board.session.state.continuous_effects
        self.assertEqual(("A", card.object_id), (grant.expires_on_next_turn_of, grant.locked_objects[0].object_id))
        self.assertNotEqual(other.object_id, grant.locked_objects[0].object_id)

    def test_sagacohort_foreign_and_stale_commands(self):
        from quorune.record import authoritative_state_hash
        board, card = self.board()
        before = authoritative_state_hash(board.session.state)
        with self.assertRaises(GameRuleError):
            commit_cohort(board.engine, mana=True, trust_child=False)
        self.assertEqual(before, authoritative_state_hash(board.session.state))
        self.assertFalse(card.tapped)

    def test_sagacohort_cast_and_payment_boundaries(self):
        from quorune.util import mana_cost_to_vector, pay_mana_from_pool
        requirements, symbols = mana_cost_to_vector(self.record.mana_cost)
        self.assertFalse(symbols)
        for pool in ({"G": 1}, {"C": 2}, {"R": 1, "U": 1}):
            with self.subTest(pool=pool), self.assertRaises(ValueError):
                pay_mana_from_pool(pool, requirements)
        left, paid = pay_mana_from_pool({"G": 1, "C": 1}, requirements)
        self.assertEqual(0, sum(left.values()))
        self.assertEqual((1, 1), (paid["G"], paid["C"]))

    def test_sagacohort_mana_colors_and_pool(self):
        from quorune.mana_ability_runtime import mana_output_for_ability
        from quorune.mana_activation import complete_mana_activation
        board, card = self.board()
        commit_cohort(board.engine, mana=True)
        ability, = board.engine._activated_abilities(card)
        self.assertTrue(ability.mana_ability and ability.tap_source)
        for bad in ({"C": 1}, {"G": 2}, {"W": 1, "B": 1}):
            with self.assertRaises(GameRuleError):
                mana_output_for_ability(board.engine, "A", card, ability, {"mana_output": bad})
        for color in "WUBRG":
            complete_mana_activation(board.engine, seat="A", source=card, ability=ability,
                                     response={"mana_choice": color}, origin="battlefield",
                                     paid_objects=(), payment_activations=(), source_was_snow=False)
            self.assertEqual(1, board.session.state.players["A"].mana_pool[color])
            self.assertFalse(board.session.state.stack)
        self.assertEqual(0, sum(board.session.state.players["B"].mana_pool.values()))

    def test_sagacohort_payment_window_and_duplicates(self):
        from quorune.mana_activation import available_mana_abilities, pending_mana_ability
        board, card = self.board()
        for _ in range(2):
            commit_cohort(board.engine, mana=True)
        abilities = board.engine._activated_abilities(card)
        first, second = abilities
        self.assertNotEqual(first.ability_id, second.ability_id)
        with pending_mana_ability(board.engine, card, first.ability_id):
            self.assertEqual((second,), available_mana_abilities(board.engine, card, abilities))
            with self.assertRaises(GameRuleError), pending_mana_ability(board.engine, card, first.ability_id):
                self.fail("Duplicate activation entered payment")
        self.assertEqual(abilities, available_mana_abilities(board.engine, card, abilities))

    def test_sagacohort_next_turn_skip_and_extra(self):
        from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec
        board, card = self.board()
        commit_cohort(board.engine, mana=True)
        turns = board.engine.turn_steps
        extra = turns.schedule_extra_turn("A", source="second")
        turns.schedule_extra_turn("B", source="intervening")
        turns.schedule_extra_turn("A", source="first")
        turns.schedule_skip("A", TurnSkipSpec(TurnBoundary.TURN))
        turns.begin_turn(turns.select_next_turn())
        self.assertEqual("B", board.session.state.active_player)
        self.assertEqual(1, len(board.engine._activated_abilities(card)))
        turns.begin_turn(turns.select_next_turn())
        self.assertEqual(extra, board.session.state.current_turn)
        self.assertFalse(board.engine._activated_abilities(card))

    def test_sagacohort_haste_control_and_untap(self):
        from quorune.haste import summoning_sickness_prohibits_tap_or_untap_cost as prohibited
        board, card = self.board()
        card.acquired_control_turn_count = board.session.state.players["A"].turns_begun
        card.tapped = True
        commit_cohort(board.engine, mana=True)
        self.assertTrue(card.tapped)
        card.tapped = False
        self.assertTrue(prohibited(board.engine, card))
        self.assertFalse(prohibited(board.engine, card, as_though_haste=True))
        board.session.state.players["A"].turns_begun += 1
        self.assertFalse(prohibited(board.engine, card))

    def test_sagacohort_privacy_rollback_replay(self):
        from quorune.record import authoritative_state_hash, checkpoint_envelope
        board, card = self.board()
        before = authoritative_state_hash(board.engine.state)
        with self.assertRaises(GameRuleError), board.engine.transaction(), patch(
            "quorune.continuous_effect_state.create_resolution_continuous_effect_components",
            side_effect=ValueError("Interrupted after placement"),
        ):
            commit_cohort(board.engine)
        self.assertEqual(before, authoritative_state_hash(board.engine.state))
        self.assertFalse(board.engine.state.cards[card.object_id].counters)
        commit_cohort(board.engine)
        board.priority()
        board.session.initial_checkpoint = checkpoint_envelope(board.session.state)
        board.session.commands.clear()
        board.session.decisions.clear()
        for viewer in ("pilot:A", "pilot:B", "spectator"):
            self.assertNotIn(grants.COHORT_FIELD, json.dumps(board.session.packet(viewer, full=True)))
        board.pass_priority()
        board.replay()

    def test_sagacohort_vigilance_and_trample(self):
        from quorune.combat_damage_trample import trample_assignment_error
        from quorune.combat_damage_values import CreatureDamageState, DamageAssignment
        board, card = self.board()
        card.tapped = True
        commit_cohort(board.engine)
        self.assertTrue(card.tapped)
        self.assertTrue({"vigilance", "trample"} <= board.engine._combat_keywords(card))
        for amount in (1, 2):
            error = trample_assignment_error(
                attacker_ref=card.ref, spill_target="B", blockers=(("blocker", CreatureDamageState(2, 0)),),
                assignments=(DamageAssignment(card.ref, "blocker", amount), DamageAssignment(card.ref, "B", 3 - amount)),
                attacking_source_refs=frozenset((card.ref,)), deathtouch_source_refs=frozenset(),
            )
            self.assertEqual(amount < 2, bool(error))

    def lower(self, text):
        return compile_oracle_card(replace(self.record, oracle_text=text), capability_registry=self.registry,
                                   capability_profile="commander_review")

    def test_sagacohort_original_binding(self):
        self.assertEqual(8, len(self.rulings))
        self.assertEqual(("Song of Freyalise", "{1}{G}", ("G",), "Enchantment — Saga"),
                         (self.record.name, self.record.mana_cost, self.record.colors, self.record.type_line))
        ir = self.lower(self.record.oracle_text)
        nodes = ir.faces[0].nodes
        chapters = [node for node in nodes if node.event.startswith("saga.chapter.")]
        self.assertEqual(["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"],
                         [node.event for node in chapters], ir.material_residuals)
        self.assertEqual(chapters[0].effects, chapters[1].effects)
        self.assertEqual(["front:n1", "front:n1:chapter:2", "front:n2"], [node.node_id for node in chapters])
        self.assertTrue(all(node.target_schema is None for node in chapters))
        self.assertEqual(grants.saga_cohort_instruction(), thaw_value(chapters[-1].effects[0]))
        self.assertIn("fragment", chapters[0].effects[0])
        self.assertEqual("exact", ir.status, ir.material_residuals)

    def test_grouped_creature_grants_lower_independently_of_card_identity(self):
        record = replace(self.record, name="Creature Chapter Fixture",
                         oracle_id="00000000-0000-4000-8000-000006116003")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        chapters = [node for node in ir.faces[0].nodes if node.event.startswith("saga.chapter.")]
        self.assertEqual(["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"], [node.event for node in chapters])
        self.assertEqual(chapters[0].effects, chapters[1].effects)
        self.assertEqual(["front:n1", "front:n1:chapter:2", "front:n2"], [node.node_id for node in chapters])
        first = thaw_value(chapters[0].effects[0])
        self.assertEqual("until_controller_next_turn", first["duration"])
        self.assertEqual(record.oracle_id + ":ability:granted:front:n2", first["fragment"]["value"]["semantic_key"])
        self.assertEqual(grants.saga_cohort_instruction(), thaw_value(chapters[2].effects[0]))
        for chapter in chapters:
            self.assertTrue(set(grants.saga_cohort_dependencies(chapter.effects[0])) <= set(chapter.capability_dependencies))
            self.assertIsNone(chapter.target_schema)

    def test_sagacohort_printed_neighbors_and_spans(self):
        text = self.record.oracle_text
        nodes = self.lower(text).faces[0].nodes
        child, = (node for node in nodes if node.kind == "granted_mana_ability")
        self.assertEqual("{T}: Add one mana of any color.", text[child.span.start:child.span.end])
        self.assertTrue(child.exact)
        self.assertLess(child.span.end, nodes[-1].span.start)
        for old, new, event in (
            ("I, II —", "I —", "saga.chapter.1"),
            ("{T}", "{1}, {T}", "saga.chapter.1"),
            ("your next turn", "end of turn", "saga.chapter.1"),
            ("creatures you control gain", "creatures gain", "saga.chapter.1"),
            (", trample,", "", "saga.chapter.3"),
            ("end of turn.", "end of turn. Draw a card.", "saga.chapter.3"),
        ):
            with self.subTest(change=new):
                altered = self.lower(text.replace(old, new))
                self.assertFalse(any(node.event == event and effect.get("op") == grants.COHORT_OPERATION
                                     for node in altered.faces[0].nodes for effect in node.effects))

    def test_sagacohort_dependency_withdrawal(self):
        plain = compile_oracle_card(self.record, capability_registry=None)
        self.assertTrue(plain.material_residuals)
        self.assertFalse(any(effect.get("op") == grants.COHORT_OPERATION
                             for node in plain.faces[0].nodes for effect in node.effects))
        ir = self.lower(self.record.oracle_text)
        for node in ir.faces[0].nodes:
            if node.event.startswith("saga.chapter."):
                self.assertTrue(grants.COHORT_CAPABILITY in node.capability_dependencies or
                                any(grants.COHORT_CAPABILITY in blocker for residual in ir.material_residuals
                                    for blocker in residual.blockers))

    def test_sagacohort_quoted_mana_withdrawal_preserves_source_denial(self):
        from capability_evidence_support import build_verified_capability_registry

        capability = "mana.activated.restricted_fixed_output"
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        row, = (entry for entry in raw["capabilities"] if entry["id"] == capability)
        self.assertEqual("trusted", row["status"])
        row.update(status="blocked", blockers=["Withdraw the fixed mana child dependency"])
        denied = build_verified_capability_registry(raw)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                def compile_with(registry):
                    return compile_oracle_card(self.record, capability_registry=registry, capability_profile=profile)

                original = compile_with(self.registry)
                child, = (n for n in original.faces[0].nodes if n.kind == "granted_mana_ability")
                self.assertTrue(child.exact)
                self.assertIn(capability, child.capability_dependencies)
                blocked = compile_with(denied)
                self.assertNotEqual("exact", blocked.status)
                face, = blocked.faces
                chapter, = (n for n in face.nodes if n.node_id == "front:n1")
                self.assertFalse(chapter.exact or chapter.lowerable or chapter.effects or chapter.handlers)
                self.assertFalse(any(n.kind == "granted_mana_ability" or n.event in ("saga.chapter.1", "saga.chapter.2")
                                     for n in face.nodes))
                denial, = (r for r in blocked.material_residuals if r.residual_id in chapter.residual_ids
                           and f"capability:status:{capability}:blocked" in r.blockers)
                self.assertEqual(("dependency_contract", child.span, child.text), (denial.kind, denial.span, denial.text))
                self.assertEqual(len(face.residuals), len({r.residual_id for r in face.residuals}))
                self.assertEqual(original.semantic_hash, compile_with(self.registry).semantic_hash)

    def test_sagacohort_altered_typed_programs(self):
        for program_index, program in enumerate((cohort_program(), cohort_program(cohort_fragment(), 1), cohort_program(cohort_fragment(), 2))):
            self.assertEqual(program.capability_dependencies, saga_chapter_grant_runtime_dependencies(program))
            effect, = program.effects
            for change in ({"duration": "permanent"}, {"player": "$opponent"}, {"keywords": ["Trample"]},
                           {"counter": {}}, {"schema_version": True}, {"query": {"zones": ["graveyard"]}}):
                with self.subTest(change=change, program_index=program_index), self.assertRaises(ValueError):
                    saga_chapter_grant_runtime_dependencies(SimpleNamespace(
                        **{**vars(program), "effects": ({**effect, **change},)}))
            for change in ({"event": "saga.chapter.4"}, {"event_condition": {}}, {"target_schema": {}},
                           {"ability_id": "trigger:front:n4"}, {"provenance": {}},
                           {"cost_schema": {}}, {"effects": ()}, {"handlers": ({"op": "draw"},)}):
                with self.subTest(change=change, program_index=program_index), self.assertRaises(ValueError):
                    saga_chapter_grant_runtime_dependencies(SimpleNamespace(**{**vars(program), **change}))

    def test_sagacohort_positive_resolution(self):
        rows = [creature_row("token", token=True), creature_row("theirs", "B"), creature_row("body"),
                creature_row("phased", phased_out=True), replace(creature_row("land"), types=("land",))]
        plan = prepare_cohort(rows, fragment=cohort_fragment())
        self.assertIsNone(plan.request)
        self.assertEqual((), plan.preparation_intents)
        rows.append(creature_row("late"))
        grant, = plan.auto_continue.prepend_effects
        recipients = grant[grants.COHORT_FIELD]["identities"]
        self.assertEqual(["body@1", "token@1"], [row["logical_object_id"] for row in recipients])
        self.assertFalse(prepare_cohort([], fragment=cohort_fragment()).auto_continue.prepend_effects)

    def test_sagacohort_negative_boundary(self):
        from quorune.semantic_choices.model import SemanticChoiceError
        with self.assertRaises(SemanticChoiceError):
            prepare_cohort([creature_row("creature")], actor="B")
        with self.assertRaises(SemanticChoiceError):
            grants.SagaCreatureCohortHandler().complete(None, {}, None)
        raw = cohort_fragment()
        for change in ({"tap_source": False}, {"mana": {"GENERIC": 1}}, {"fixed_mana_outputs": [{"C": 1}]},
                       {"fixed_mana_outputs": [{"G": 2}]}, {"sorcery_speed": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                grants.saga_cohort_instruction({**raw, "value": {**raw["value"], **change}})

    def test_sagacohort_sibling_route_regressions(self):
        old = self.lower('I — This Saga gains "{T}: Add {C}."')
        self.assertEqual("exact", old.status)
        self.assertEqual(self.effect["op"], old.faces[0].nodes[0].effects[0]["op"])
        self.assertEqual("$source.zone_object", old.faces[0].nodes[0].effects[0]["source"])
        ordinary = self.lower("I, II — You gain 2 life.\nIII — Draw a card.")
        self.assertEqual("exact", ordinary.status)
        self.assertFalse(any(grants.COHORT_CAPABILITY in node.capability_dependencies
                             for node in ordinary.faces[0].nodes))

    def setUp(self):
        self.ability = ability_fragment_to_dict(GrantedActivatedAbilitySpec(
            ability_id="ability:granted:front:n2", semantic_key="fixture:ability:granted:front:n2",
            cost_text="{T}", effect_text="Add {C}.", tap_source=True, mana_ability=True,
            fixed_mana_outputs=((("C", 1),),),
        ))
        self.effect = saga_chapter_grant_effect(self.ability)
        self.source = SimpleNamespace(
            object_id="saga", logical_object_id="saga@1", ref="saga-ref",
            zone="battlefield", phased_out=False, controller="B", printed_name="Fixture Saga", annotations={},
        )
        self.item = SimpleNamespace(
            source_object_id=self.source.object_id, context={"source_logical_object_id": "saga@1"},
        )
        self.host = SimpleNamespace(
            state=SimpleNamespace(cards={self.source.object_id: self.source}),
            _resolve_object=Mock(return_value=self.source), _log=Mock(),
        )

    def resolve(self, effect):
        return _apply_grant_ability_fragment(
            self.host, effect, actor="A", operation="grant_ability_fragment", reason="chapter",
        )

    def test_chapter_grant_resolves_on_same_source_after_control_changes(self):
        effect = resolve_semantic_value(self.host, self.effect, self.item)
        effect["_runtime_source"] = {
            "object_id": self.source.object_id, "logical_object_id": self.source.logical_object_id,
            "card_ref": self.source.ref, "stack_ref": "chapter-stack",
        }
        self.resolve(effect)
        self.host._resolve_object.assert_called_once_with("A", "saga-ref", zones={"battlefield"})
        self.assertEqual([self.ability], self.source.annotations["granted_ability_fragments"])
        self.assertEqual("B", self.source.controller)

    def test_departed_or_phased_source_does_not_receive_grant(self):
        for attributes in (
            {"logical_object_id": "saga@2", "zone": "battlefield", "phased_out": False},
            {"logical_object_id": "saga@1", "zone": "graveyard", "phased_out": False},
            {"logical_object_id": "saga@1", "zone": "battlefield", "phased_out": True},
        ):
            with self.subTest(**attributes):
                vars(self.source).update(attributes)
                resolved = resolve_semantic_value(self.host, self.effect, self.item)
                self.assertIsNone(resolved["source"])
                self.assertIsNone(self.resolve(resolved))
                self.assertEqual({}, self.source.annotations)
        self.host._resolve_object.assert_not_called()
        self.host._log.assert_not_called()

    def test_malformed_grant_is_rejected_even_if_source_departed(self):
        with self.assertRaises(GameRuleError):
            self.resolve({**self.effect, "source": None, "fragment": {"kind": "invalid", "value": {}}})
        self.assertEqual({}, self.source.annotations)
        self.host._log.assert_not_called()

    def test_new_capability_requires_an_original_untargeted_chapter(self):
        fields = dict(effects=(self.effect,), event="saga.chapter.1", active_zone="battlefield",
                      target_schema=None, cost_schema=None, handlers=(), event_condition=None)
        self.assertIn(SAGA_CHAPTER_GRANT_CAPABILITY, saga_chapter_grant_runtime_dependencies(SimpleNamespace(**fields)))
        contradictory = (
            {"event": "resolve"},
            {"target_schema": {"zones": ["battlefield"]}},
            {"effects": ({**self.effect, "source": "$source"},)},
            {"effects": ({"op": "sequence", "effects": [self.effect]},)},
        )
        for change_index, change in enumerate(contradictory):
            with self.subTest(change_index=change_index), self.assertRaises(ValueError):
                saga_chapter_grant_runtime_dependencies(SimpleNamespace(**{**fields, **change}))

    def test_legacy_opcode_preserves_its_existing_behavior(self):
        legacy = {"op": "grant_ability_fragment", "source": "saga-ref", "fragment": self.ability}
        self.resolve(legacy)
        self.host._resolve_object.assert_called_once_with("A", "saga-ref", zones={"battlefield"}, controlled_only=True)
        self.assertEqual([self.ability], self.source.annotations["granted_ability_fragments"])


from inherited_composition_fixture import InheritedNativeFixture


class CreatureSagaCombatLossGrantTests(InheritedNativeFixture, unittest.TestCase):
    SAGA = 'Lanternbound Chronicle'
    LORE = 'Raise the Lantern'
    BOUNCE = 'Reopen the Account'
    WALKER = 'Orrel, Wicks Keeper'
    CHAPTER = ('II — Lantern Verdict — This creature gains "Whenever this creature deals combat damage '
               'to a player, that player loses the game."')
    TEXT = ('Haste\n{0}: This creature deals 1 damage to any target.\nI — You gain 1 life.\n'
            + CHAPTER + '\nIII — Draw a card.')

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from pathlib import Path
        import tempfile
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text,**extra):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{995253+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':None,'toughness':None,'keywords':[],**extra}

        rows = [row(0,cls.SAGA,'Enchantment Creature — Saga Scout',cls.TEXT,power='2',toughness='3',keywords=['Haste']),
                row(1,cls.LORE,'Instant','Put a lore counter on target permanent.'),
                row(2,cls.BOUNCE,'Instant',"Return target creature to its owner's hand."),
                row(3,cls.WALKER,'Legendary Planeswalker — Orrel','',loyalty='5')]
        fixture = folder/'original-creature-saga-combat-grant.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*rows],'rulings':[]}),encoding='utf-8')
        path = folder/'original-creature-saga-combat-grant.sqlite3'
        build_fixture_database([fixture],path)
        attach_fixture_db_deck(cls, path, 'Independent same-incarnation Saga combat grant')

    def test_combat_grant_has_independent_child_and_keeps_v2_activation_shape(self):
        from quorune.rules.saga_chapter_grants import SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION

        record = self.db.lookup(self.SAGA,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':'commander_review'}
        report = compile_oracle_card(record,**options)
        self.assertEqual('exact',report.status,report.material_residuals)
        chapter, = [node for node in report.faces[0].nodes if node.event=='saga.chapter.2']
        child, = [node for node in report.faces[0].nodes if node.kind=='granted_triggered_ability']
        self.assertEqual(SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION,chapter.effects[0]['schema_version'])
        self.assertEqual('damage.dealt.self',child.event)
        self.assertEqual(({'op':'lose_game','player':'$context.target'},),child.effects)
        self.assertIsNone(child.target_schema)
        self.assertEqual(child.text,record.oracle_text[child.span.start:child.span.end])
        for text in (self.TEXT.replace('deals combat damage','deals damage'),self.TEXT.replace('a player','a planeswalker')):
            with self.subTest(text=text):
                changed = compile_oracle_card(replace(record,oracle_text=text),**options)
                self.assertNotEqual('exact',changed.status)
        with patch('quorune.compiler.saga_chapter_grants.native_saga_grant_quote',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**options).status)

    def _grant_case(self, case):
        game = self.session(935253)
        source = self.add(game.engine,self.SAGA,zone='hand',ref='creature-saga-grant-source')
        lore = self.add(game.engine,self.LORE,zone='hand',ref='cross-the-second-chapter')
        bounce = self.add(game.engine,self.BOUNCE,zone='hand',ref='old-chapter-incarnation-bounce')
        walker = self.add(game.engine,self.WALKER,seat='B',ref='combat-grant-other-target-kind')
        walker.counters['loyalty'] = 5
        for card in (source,lore,bounce):
            self.assert_closed(game,card)
        scenario.prepare_checkpoint(self, game, mana={'W':4})
        self.cast(game,'A',source)
        self.assertIsNone(self.resolve(game))
        original = game.state.cards[source.object_id].logical_object_id
        self.cast(game,'A',lore,[source.ref])
        self.assertIsNone(self.resolve(game))
        now = game.state.cards[source.object_id]
        self.assertEqual(2,now.counters['lore'])
        self.assertEqual(1,len(now.annotations.get('granted_ability_fragments',())))
        if case=='reentered':
            self.cast(game,'A',bounce,[source.ref])
            self.assertIsNone(self.resolve(game))
            self.cast(game,'A',game.state.cards[source.object_id])
            self.assertIsNone(self.resolve(game))
            current = game.state.cards[source.object_id]
            self.assertNotEqual(original,current.logical_object_id)
            self.assertFalse(current.annotations.get('granted_ability_fragments'))
        else:
            self.priority(game,'A')
            packet = game.packet('pilot:A',full=True)
            action, = [row for row in packet['decision']['ctx']['legal']['actions'] if row['id'].startswith(f'activate:{source.ref}:')]
            dealt = game.act('pilot:A',{'action_id':action['id'],'targets':['B'],'pay':'auto'})
            self.assertTrue(dealt.ok,dealt.summary)
            self.assertIsNone(self.resolve(game))
            self.assertIn('B',game.engine.active_seats)
        game = self.replay(game,load=True)
        self.attack(game,[(source,walker.ref if case=='walker' else 'B')])
        self.until(game,lambda s:s.state.step=='end_combat' or any(item.context.get('event')=='damage.dealt' for item in s.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(case!='player','B' in game.engine.active_seats)
        if case=='walker':
            self.assertEqual(3,game.state.cards[walker.object_id].counters['loyalty'])
        self.replay(game,load=True)

    def test_only_actual_combat_player_damage_from_the_original_granted_incarnation_causes_loss(self):
        for case in ('player','walker','reentered'):
            with self.subTest(case=case):
                self._grant_case(case)


class SagaLoreRewardNativeTests(InheritedNativeFixture, unittest.TestCase):
    ATTACKER = "Aelis, Keeper of the Bells"
    SAGA = "The Bells of Hallowgate"
    OTHER = "Gatelight Brazier"
    RESPONSE = "Reopen the Drawbridge"
    MATERIAL = (
        "Whenever Aelis attacks, you may remove a lore counter from each of any number of Sagas you control. "
        "Put a +1/+1 counter on Aelis for each lore counter removed this way."
    )

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        plains = "Generic Bound Plains"
        cards = [row for row in base["cards"] if row["name"] in {commander, plains}]

        def row(index, name, kind, text, stats=(None, None)):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{924200 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": text, "mana_cost": "{W}", "cmc": 1,
                    "colors": ["W"], "color_identity": ["W"], "power": stats[0], "toughness": stats[1],
                    "keywords": []}

        cards.extend((
            row(0, cls.ATTACKER, "Legendary Creature — Scout", cls.MATERIAL, ("2", "3")),
            row(1, cls.SAGA, "Enchantment — Saga", "I — You gain 1 life.\nII — Draw a card.\nIII — Draw a card."),
            row(2, cls.OTHER, "Artifact", ""),
            row(3, cls.RESPONSE, "Instant", "Return target creature to its owner's hand."),
        ))
        document = folder / "original-saga-lore-attack-counters.json"
        document.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "original-saga-lore-attack-counters.sqlite3"
        build_fixture_database([document], path)
        attach_fixture_db_deck(
            cls,
            path,
            'Independent Saga reward',
            commander=commander,
            land=plains,
        )

    def test_exact_lore_reward_recognizes_only_original_attack_and_its_committed_quantity(self):
        from _quorune_rules_native import native_saga_lore_reward_count
        from quorune.rules.saga_lore_reward import CAPABILITY, saga_lore_reward_choice

        card = self.db.lookup(self.ATTACKER, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        report = compile_oracle_card(card, **options)
        self.assertEqual("exact", report.status, report.material_residuals)
        node, = report.faces[0].nodes
        self.assertEqual("creature.attacks", node.event)
        self.assertIsNone(node.target_schema)
        self.assertEqual(saga_lore_reward_choice(), node.effects[0])
        self.assertIn(CAPABILITY, node.capability_dependencies)
        with patch("quorune.compiler.saga_lore_reward.native_saga_lore_reward_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
        self.assertEqual(1, native_saga_lore_reward_count([1, 0], True))
        self.assertEqual(0, native_saga_lore_reward_count([1, 1], False))
        with self.assertRaisesRegex(ValueError, "no more than one"):
            native_saga_lore_reward_count([2], True)

    def test_only_selected_controlled_sagas_commit_and_source_departure_replays(self):
        from quorune.record import authoritative_state_hash

        for index, (select, departure, expected) in enumerate((
            (True, False, 2), (False, False, 0), (True, True, 0),
        )):
            with self.subTest(select=select, departure=departure):
                game = self.session(992420 + index)
                attacker = self.add(game.engine, self.ATTACKER, ref="original-lore-consumer")
                first = self.add(game.engine, self.SAGA, ref="real-saga-first")
                second = self.add(game.engine, self.SAGA, ref="real-saga-second")
                empty = self.add(game.engine, self.SAGA, ref="no-lore-saga")
                foreign = self.add(game.engine, self.SAGA, seat="B", ref="foreign-lore-saga")
                wrong = self.add(game.engine, self.OTHER, ref="non-saga-lore-object")
                bounce = self.add(game.engine, self.RESPONSE, seat="B", zone="hand", ref="leave-original-source")
                self.add(game.engine, "Generic Bound Plains", seat="B", ref="white-mana-for-response")
                for saga in (first, second, foreign, wrong):
                    saga.counters["lore"] = 2
                for card in (attacker, first, bounce):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game)
                self.attack(game, [(attacker, "B")])
                if departure:
                    self.cast(game, "B", bounce, [attacker.ref])
                    self.resolve_top(game)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                game = self.replay(game, load=True)
                offer, = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                offered = offer["choice_schema"]
                self.assertEqual({first.ref, second.ref}, set(offered["legal_refs"]))
                self.assertTrue(all(card.ref not in offered["legal_refs"] for card in (foreign, wrong, empty)))
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "objects": [first.ref, second.ref] if select else []}
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertFalse(game.act("pilot:A", {**command, "objects": [first.ref, first.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, game.state.cards[attacker.object_id].counters.get("+1/+1", 0))
                self.assertEqual((1, 1) if select else (2, 2),
                                 tuple(game.state.cards[card.object_id].counters["lore"] for card in (first, second)))
                self.assertEqual(2, game.state.cards[foreign.object_id].counters["lore"])
                self.assertEqual(2, game.state.cards[wrong.object_id].counters["lore"])
                self.replay(game, load=True)
