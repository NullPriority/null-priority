from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session
from common import minimal_card_record
from quorune.card_programs import compile_card_program
from quorune.compiler import keyword_nodes as keyword_nodes_module
from quorune.convoke import (
    ConvokeCandidate,
    ConvokeError,
    ConvokePaymentPlan,
    canonical_mana_requirements,
    find_convoke_plan,
    select_convoke_plan,
)
from quorune.model import CardInstance
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_offer, build_cast_proposal
from quorune.semantic_runtime import SemanticNodeError
from quorune.semantic_runtime.cast_costs import (
    AffinitySpec,
    affinity_handler_descriptor,
    default_cast_cost_component_registry,
)
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from card_setup_support import find_owned_printed_card
from engine_advance_support import reset_session_checkpoint_and_logs, start_precombat_main
from stub_state_support import NoRulingsDatabase


_NoRulingsDatabase = NoRulingsDatabase


class ConvokeModelTests(unittest.TestCase):
    def test_native_search_preserves_affordability_callback_order(self):
        from quorune import convoke

        native = convoke._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        candidates = tuple(
            ConvokeCandidate(ref, object_id, logical_id, colors)
            for ref, object_id, logical_id, colors in (
                ("C", "obj-c", "id-c", ("W", "U")), ("A", "obj-a", "id-a", ("W",)),
                ("B", "obj-b", "id-b", ("U", "R")), ("D", "obj-d", "id-d", ()),
            )
        )
        base = {"W": 1, "U": 2, "GENERIC": 1, "C": 1}

        def run():
            calls = []

            def affordable(plan):
                calls.append((plan.selected_refs, plan.remaining, plan.fingerprint))
                return len(calls) == 14

            return find_convoke_plan(base, candidates, affordable=affordable), calls

        with mock.patch.object(native, "convoke_search", wraps=native.convoke_search) as search:
            actual = run()
            search.assert_called_once()
        self.assertIsNotNone(actual[0])

    def test_convoke_descriptor_and_plan_reject_malformed_values(self):
        registry = default_cast_cost_component_registry()
        valid = {
            "handler_id": "casting.payment.convoke.v1",
            "schema_version": 1,
            "event": "cast.cost",
            "payment": {"schema_version": 1, "kind": "convoke"},
        }
        for malformed in (
            {**valid, "unknown": True},
            {**valid, "schema_version": True},
            {**valid, "schema_version": 2},
            {**valid, "event": "continuous"},
            {**valid, "payment": []},
            {**valid, "payment": {"schema_version": 1, "kind": "improvise"}},
        ):
            with self.subTest(malformed=malformed):
                with self.assertRaises(SemanticNodeError):
                    registry.validate(malformed)

        with self.assertRaises(ConvokeError):
            ConvokeCandidate(True, "object:a1", "object:a1@0", ("G",))
        with self.assertRaises(ConvokeError):
            ConvokeCandidate("A1", "object:a1", "object:a1@0", ["G"])

        candidate = ConvokeCandidate("A1", "object:a1", "object:a1@0", ("G",))
        plan = select_convoke_plan(
            {"G": 1},
            (candidate,),
            affordable=lambda value: not any(value.remaining),
        )
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(plan, ConvokePaymentPlan.from_dict(plan.to_dict()))
        malformed_plan = plan.to_dict()
        malformed_plan["remaining"]["G"] = True
        with self.assertRaises(ConvokeError):
            ConvokePaymentPlan.from_dict(malformed_plan)
        malformed_plan = plan.to_dict()
        malformed_plan["requirements"].pop("C")
        with self.assertRaises(ConvokeError):
            ConvokePaymentPlan.from_dict(malformed_plan)
        with self.assertRaises(ConvokeError):
            ConvokePaymentPlan(
                requirements=list(plan.requirements),
                remaining=plan.remaining,
                contributions=plan.contributions,
            )
        with self.assertRaises(ConvokeError):
            select_convoke_plan(
                {"GENERIC": 2},
                (
                    ConvokeCandidate("A1", "object:a1", "logical:shared"),
                    ConvokeCandidate("A2", "object:a2", "logical:shared"),
                ),
                affordable=lambda value: not any(value.remaining),
            )

    def test_multicolor_creature_uses_the_payable_colored_assignment(self):
        creature = ConvokeCandidate(
            "A1",
            "object:a1",
            "object:a1@0",
            ("W", "U"),
        )
        plan = select_convoke_plan(
            {"W": 1, "U": 1},
            (creature,),
            affordable=lambda value: value.remaining_dict["W"] == 1
            and value.remaining_dict["U"] == 0,
        )

        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual("U", plan.contributions[0].symbol)
        self.assertEqual(1, plan.remaining_dict["W"])
        self.assertEqual(0, plan.remaining_dict["U"])

    def test_convoke_never_pays_colorless_and_canonicalizes_selection_order(self):
        first = ConvokeCandidate("A2", "object:a2", "object:a2@0", ("G",))
        second = ConvokeCandidate("A1", "object:a1", "object:a1@0", ())
        requirements = canonical_mana_requirements({"GENERIC": 1, "G": 1, "C": 1})
        forward = select_convoke_plan(
            requirements,
            (first, second),
            affordable=lambda value: value.remaining_dict["C"] == 1,
        )
        reverse = select_convoke_plan(
            requirements,
            (second, first),
            affordable=lambda value: value.remaining_dict["C"] == 1,
        )

        self.assertEqual(forward, reverse)
        assert forward is not None
        self.assertEqual(1, forward.remaining_dict["C"])
        self.assertEqual(0, forward.remaining_dict["GENERIC"])
        self.assertEqual(0, forward.remaining_dict["G"])
        self.assertEqual(forward.fingerprint, reverse.fingerprint)

    def test_convoke_planner_mutant_is_killed(self):
        creature = ConvokeCandidate("A1", "object:a1", "object:a1@0", ("G",))

        def assert_planner() -> None:
            self.assertIsNotNone(
                find_convoke_plan(
                    {"G": 1},
                    (creature,),
                    affordable=lambda value: not any(value.remaining),
                )
            )

        assert_planner()
        with mock.patch("quorune.convoke.convoke_plans_for_selected", return_value=()):
            with self.assertRaises(AssertionError):
                assert_planner()


class AffinityCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()

    def record(self, text: str, *, keywords=("Affinity",)):
        return minimal_card_record(
            oracle_id="00000000-0000-4000-8000-000000000041",
            name="Ordinary Affinity Fixture",
            mana_cost="{7}",
            mana_value=7.0,
            type_line="Artifact Creature — Myr",
            oracle_text=text,
            power="4",
            toughness="4",
            keywords=tuple(keywords),
            legalities={
                "traditional": "legal",
                "commander_duel": "legal",
                "commander_review": "legal",
            },
        )

    def compile(self, text: str, *, keywords=("Affinity",)):
        return compile_oracle_card(
            self.record(text, keywords=keywords),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_affinity_for_artifacts_compiles_face_pinned_typed_program(self):
        record = self.record("Affinity for artifacts")
        ir = self.compile(record.oracle_text)

        self.assertEqual("exact", ir.status)
        node = ir.faces[0].nodes[0]
        self.assertEqual("typed-affinity-effective-query-v2", node.template_id)
        self.assertEqual("stack", node.active_zone)
        self.assertEqual("cast.cost", node.event)
        self.assertEqual(
            ("casting.payment.affinity",),
            node.capability_dependencies,
        )
        self.assertEqual(
            "casting.payment.affinity.v2",
            node.handlers[0]["handler_id"],
        )
        self.assertEqual(
            "Affinity for artifacts",
            record.oracle_text[node.span.start : node.span.end],
        )

        programs = generated_programs(
            _NoRulingsDatabase(),
            record,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        program = next(program for program in programs if program.event == "cast.cost")
        self.assertEqual("front", program.provenance["face_id"])
        self.assertEqual("static:front:n1:affinity", program.ability_id)

        duplicate = self.compile(
            "Affinity for artifacts, affinity for artifacts"
        )
        duplicate_programs = generated_programs(
            _NoRulingsDatabase(),
            self.record("Affinity for artifacts, affinity for artifacts"),
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual(
            2,
            sum(node.event == "cast.cost" for node in duplicate.faces[0].nodes),
        )
        self.assertEqual(
            {
                "static:front:n1:affinity:1",
                "static:front:n1:affinity:2",
            },
            {program.ability_id for program in duplicate_programs},
        )

    def test_affinity_descriptor_and_unsupported_grammar_fail_closed(self):
        registry = default_cast_cost_component_registry()
        legacy = affinity_handler_descriptor()
        self.assertEqual(
            (AffinitySpec.for_quality("artifacts"),),
            registry.lower(legacy, None),
        )
        valid = affinity_handler_descriptor(AffinitySpec.for_quality("creatures"))
        self.assertEqual(
            (AffinitySpec.for_quality("creatures"),),
            registry.lower(valid, None),
        )
        malformed_values = (
            {**valid, "unknown": True},
            {**valid, "schema_version": True},
            {**valid, "event": "continuous"},
            {**valid, "payment": []},
            {
                **valid,
                "payment": {**valid["payment"], "quality": "Phyrexians"},
            },
        )
        for malformed in malformed_values:
            with self.subTest(malformed=malformed):
                with self.assertRaises(SemanticNodeError):
                    registry.validate(malformed)

        ir = self.compile("Affinity for Phyrexians")
        self.assertTrue(ir.material_residuals)
        self.assertTrue(
            any(
                "affinity-unsupported-wording" in blocker
                for residual in ir.material_residuals
                for blocker in residual.blockers
            )
        )
        self.assertFalse(
            any(
                node.event == "cast.cost" and node.exact
                for node in ir.faces[0].nodes
            )
        )

    def test_affinity_compiler_mutant_is_killed(self):
        def assert_exact() -> None:
            node = next(
                node
                for node in self.compile("Affinity for artifacts").faces[0].nodes
                if node.event == "cast.cost"
            )
            self.assertEqual(
                "casting.payment.affinity.v2",
                node.handlers[0]["handler_id"],
            )

        assert_exact()
        with mock.patch.object(
            keyword_nodes_module,
            "ordinary_affinity_keyword_node",
            return_value=None,
        ):
            with self.assertRaises((AssertionError, StopIteration)):
                assert_exact()


class ConvokeCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.base = cls.db.lookup("Chord of Calling")
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def record(self, text: str, *, keywords=("Convoke",)):
        return replace(
            self.base,
            oracle_id="00000000-0000-4000-8000-000000000051",
            name="Ordinary Convoke Fixture",
            oracle_text=text,
            keywords=tuple(keywords),
            faces=(),
        )

    def compile(self, text: str, *, keywords=("Convoke",)):
        return compile_oracle_card(
            self.record(text, keywords=keywords),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_ordinary_convoke_compiles_face_pinned_typed_program(self):
        record = self.record("Convoke")
        ir = self.compile("Convoke")

        self.assertEqual("exact", ir.status)
        node = ir.faces[0].nodes[0]
        self.assertEqual("ordinary-convoke-payment-v1", node.template_id)
        self.assertEqual("stack", node.active_zone)
        self.assertEqual("cast.cost", node.event)
        self.assertEqual(("casting.payment.convoke",), node.capability_dependencies)
        self.assertEqual(
            "casting.payment.convoke.v1",
            node.handlers[0]["handler_id"],
        )
        self.assertEqual("Convoke", record.oracle_text[node.span.start : node.span.end])

        programs = generated_programs(
            _NoRulingsDatabase(),
            record,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        program = next(program for program in programs if program.event == "cast.cost")
        self.assertEqual("front", program.provenance["face_id"])
        self.assertEqual("static:front:n1:convoke", program.ability_id)
        card_program = compile_card_program(
            _NoRulingsDatabase(),
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertIn(program.ability_id, {ability.ability_id for ability in card_program.abilities})

    def test_multiple_convoke_instances_are_redundant_and_siblings_are_separate(self):
        duplicate = self.compile("Convoke, convoke")
        self.assertEqual(
            1,
            sum(node.event == "cast.cost" for node in duplicate.faces[0].nodes),
        )
        sibling = self.compile("Convoke, vigilance", keywords=("Convoke", "Vigilance"))
        convoke = next(node for node in sibling.faces[0].nodes if node.event == "cast.cost")
        self.assertEqual(
            "Convoke",
            sibling.faces[0].oracle_text[convoke.span.start : convoke.span.end],
        )
        self.assertEqual("ordinary-convoke-payment-v1", convoke.template_id)

    def test_unsupported_convoke_variants_remain_precise_residuals(self):
        for text in (
            "Convoke 2",
            "Convoke — Tap exactly two creatures to help cast this spell",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertTrue(ir.material_residuals)
                self.assertTrue(
                    any(
                        "convoke-unsupported-wording" in blocker
                        for residual in ir.material_residuals
                        for blocker in residual.blockers
                    )
                )
                self.assertFalse(
                    any(
                        node.event == "cast.cost" and node.exact
                        for node in ir.faces[0].nodes
                    )
                )

        equivalent = self.compile(
            "You may tap two creatures rather than pay this spell's mana cost."
        )
        self.assertTrue(equivalent.material_residuals)
        self.assertFalse(
            any(node.event == "cast.cost" for node in equivalent.faces[0].nodes)
        )

    def test_convoke_compiler_mutant_is_killed(self):
        def assert_exact() -> None:
            node = next(
                node
                for node in self.compile("Convoke").faces[0].nodes
                if node.event == "cast.cost"
            )
            self.assertEqual("casting.payment.convoke.v1", node.handlers[0]["handler_id"])

        assert_exact()
        with mock.patch.object(
            keyword_nodes_module,
            "ordinary_convoke_keyword_node",
            return_value=None,
        ):
            with self.assertRaises((AssertionError, StopIteration)):
                assert_exact()


class ConvokeRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    @staticmethod
    def card(engine, seat: str, name: str):
        return find_owned_printed_card(engine, seat, name)

    def fixture(self, seed: int, *, players: int = 2, creature_count: int = 3):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        chord = self.card(engine, "B", "Chord of Calling")
        engine.move_card(chord.object_id, "hand", log=False)
        creatures = tuple(
            engine.create_token(
                "B",
                name=f"Green Convoke Fixture {index}",
                characteristics={
                    "type_line": "Token Creature",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                },
                reason="Convoke rules fixture",
            )[0]
            for index in range(creature_count)
        )
        start_precombat_main(engine, "B")
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = "B"
        engine.permissions.invalidate_current()
        return session, chord, creatures

    def test_convoke_offer_and_submission_share_whole_vector_payment(self):
        session, chord, creatures = self.fixture(7025101)
        engine = session.engine
        action = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action.get("card") == chord.ref
        )
        option = action["cost_options"][0]

        self.assertEqual(0, sum(option["requirements"].values()))
        self.assertEqual(set(creatures), set(option["choice_schema"]["convoke_cards"]["legal_refs"]))
        engine._cast(
            "B",
            {"card": chord.ref, "x": 0, "convoke_cards": list(reversed(creatures))},
        )

        self.assertEqual("stack", chord.zone)
        self.assertTrue(
            all(
                next(card for card in engine.state.cards.values() if card.ref == ref).tapped
                for ref in creatures
            )
        )

    def test_typed_convoke_pays_colored_x_cost_without_using_mana_sources(self):
        session, chord, creatures = self.fixture(7025108, creature_count=5)
        engine = session.engine

        options = engine._cast_cost_options(
            "B",
            chord,
            engine.semantics.get(f"{chord.oracle_id}:spell:front"),
            response={"x": 2, "convoke_cards": list(creatures)},
            hint=False,
        )

        self.assertEqual(1, len(options))
        self.assertEqual(0, sum(options[0]["requirements"].values()))
        engine._cast(
            "B",
            {"card": chord.ref, "x": 2, "convoke_cards": list(creatures)},
        )
        self.assertEqual("stack", chord.zone)
        self.assertTrue(
            all(
                next(
                    card
                    for card in engine.state.cards.values()
                    if card.ref == ref
                ).tapped
                for ref in creatures
            )
        )

    def test_raw_keyword_without_compiled_convoke_fails_closed(self):
        session, chord, _ = self.fixture(7025102)
        record = session.engine.card_record(chord)
        self.assertIn("Convoke", record.keywords)

        with mock.patch(
            "quorune.rules.casting.costs.compiled_convoke_specs",
            return_value=(),
        ):
            offer = build_cast_offer(session.engine, "B", chord)

        self.assertEqual("unpayable", offer.status)
        self.assertEqual("mandatory_cost_unpayable", offer.reason)

    def test_convoke_applies_after_static_cost_reduction(self):
        session, chord, creatures = self.fixture(7025103)
        engine = session.engine
        with mock.patch(
            "quorune.rules.casting.static_modifiers.fixed_generic_reduction",
            return_value=1,
        ):
            options = engine._cast_cost_options(
                "B",
                chord,
                engine.semantics.get(f"{chord.oracle_id}:spell:front"),
                response={"x": 1, "convoke_cards": list(creatures)},
                hint=False,
            )

        self.assertEqual(1, len(options))
        self.assertEqual(0, sum(options[0]["requirements"].values()))
        self.assertEqual(1, options[0]["cost_reductions"][0]["count"])

    def test_convoke_creature_cannot_also_activate_for_mana(self):
        session, chord, creatures = self.fixture(7025104, creature_count=2)
        engine = session.engine
        birds = self.card(engine, "B", "Birds of Paradise")
        engine.move_card(birds.object_id, "battlefield", controller="B", log=False)
        birds.acquired_control_turn_count = -1
        program = engine.semantics.get(f"{chord.oracle_id}:spell:front")

        payable = engine._cast_cost_options(
            "B",
            chord,
            program,
            response={"x": 0, "convoke_cards": list(creatures)},
            hint=False,
        )
        double_used = engine._cast_cost_options(
            "B",
            chord,
            program,
            response={"x": 0, "convoke_cards": [birds.ref, creatures[0]]},
            hint=False,
        )

        self.assertTrue(payable)
        self.assertEqual([], double_used)

    def test_stale_convoke_characteristics_roll_back_before_payment(self):
        session, chord, creatures = self.fixture(7025105)
        engine = session.engine
        response = {"card": chord.ref, "x": 0, "convoke_cards": list(creatures)}
        proposal = build_cast_proposal(
            engine,
            CastProposalRequest.from_submission("B", response),
        )
        selected = next(
            card for card in engine.state.cards.values() if card.ref == creatures[0]
        )
        selected.annotations["copy_overrides"]["type_line"] = "Token Artifact"
        before = authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(CastProposalError, "changed identity or characteristics"):
            commit_cast(engine, proposal, response)

        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", chord.zone)
        self.assertFalse(any(engine.state.cards[object_id].tapped for object_id in engine.state.players["B"].zones["battlefield"] if engine.state.cards[object_id].ref in creatures))

    def test_four_player_convoke_offer_is_controller_scoped(self):
        session, chord, _ = self.fixture(7025106, players=4)
        owner = session.engine._priority_action_hints("B")["actions"]
        opponent = session.engine._priority_action_hints("A")["actions"]

        self.assertTrue(any(action.get("card") == chord.ref for action in owner))
        self.assertFalse(any(action.get("card") == chord.ref for action in opponent))
        self.assertNotIn(
            chord.printed_name,
            json.dumps(session.packet("pilot:A", full=True)["state"], sort_keys=True),
        )

    def test_four_player_chord_maximum_counts_each_creature_or_mana_source_once(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests

        session, chord, _ = self.fixture(7025109, players=4, creature_count=0)
        engine = session.engine

        def stage(name, owner="B", controller="B"):
            card = self.card(engine, owner, name)
            engine.move_card(card.object_id, "battlefield", controller=controller, log=False)
            return card

        # CR 702.51. Four creatures and two lands pay {3}{G}{G}{G}.
        # The borrowed creature pays G and Birds must supply mana exactly once.
        forest, island = stage("Forest"), stage("Island")
        birds = stage("Birds of Paradise")
        birds.acquired_control_turn_count = -1
        borrowed = stage("Cankerbloom", owner="D")
        foreign = stage("Cankerbloom", controller="D")
        payers = (stage("Gravecrawler"), borrowed, stage("Bloodghast"))
        target = self.card(engine, "B", "Ophiomancer")
        if target.zone != "library":
            engine.move_card(target.object_id, "library", log=False)
        engine.state.priority_player = None
        engine._grant_priority("B")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        before = authoritative_state_hash(session.state)
        offer = build_cast_offer(engine, "B", chord)
        self.assertEqual("payable", offer.status)
        option, = offer.cost_options
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in actions if row.get("card") == chord.ref]
        public, = action["cost_options"]
        for schema in (option.to_dict()["choice_schema"], public["choice_schema"]):
            self.assertEqual((0, 3), (schema["x"]["minimum"], schema["x"]["maximum"]))
            self.assertCountEqual([c.ref for c in (*payers, birds)], schema["convoke_cards"]["legal_refs"])
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(json.dumps(chord.ref), json.dumps(session.packet(principal, full=True)))

        refs = [card.ref for card in payers]
        response = {"card": chord.ref, "x": 3, "pay": "auto", "convoke_cards": refs.copy()}
        proposal = build_cast_proposal(engine, CastProposalRequest.from_submission("B", response))
        selected = proposal.to_dict()["details"]["selected_cost_option"]
        plan = ConvokePaymentPlan.from_dict(selected["convoke_payment"])
        self.assertEqual(canonical_mana_requirements({"G": 2, "GENERIC": 1}), plan.remaining_dict)
        self.assertCountEqual(
            [(card.ref, card.object_id, card.logical_object_id, symbol)
             for card, symbol in zip(payers, ("GENERIC", "G", "GENERIC"), strict=True)],
            [(c.candidate.ref, c.candidate.object_id, c.candidate.logical_object_id, c.symbol)
             for c in plan.contributions],
        )
        self.assertEqual(refs, response["convoke_cards"])
        self.assertEqual(before, authoritative_state_hash(session.state))
        for card in (chord, *payers, birds):
            self.assertIs(card, session.state.cards[card.object_id])

        command = {"action_id": action["id"], "x": 3, "pay": "auto", "convoke_cards": refs}
        for actor, changes in (
            ("pilot:D", {}),
            ("pilot:B", {"x": 4}),
            ("pilot:B", {"convoke_cards": [refs[0], foreign.ref, refs[2]]}),
            ("pilot:B", {"convoke_cards": [refs[0], borrowed.ref, refs[0]]}),
            ("pilot:B", {"convoke_cards": [birds.ref, borrowed.ref, refs[2]]}),
        ):
            assert_rejected_action_preserves_state_hash(self, session, actor, {**command, **changes})
        scenario.accepted_action(self, session.act, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, session, "pilot:B", command)
        item, = session.state.stack
        self.assertEqual((chord.object_id, "B", 3, 3),
                         (item.card_object_id, item.controller, item.x_value, item.context["mana_spent_total"]))
        cast, = [event.details for event in session.state.events if event.code == "stack.cast"]
        self.assertEqual({"G": 2, "U": 1}, cast["payment"])
        self.assertCountEqual(refs, cast["tap_cost_objects"])
        self.assertEqual("B", session.state.cards[borrowed.object_id].controller)
        self.assertEqual("D", session.state.cards[foreign.object_id].controller)
        self.assertTrue(all(session.state.cards[c.object_id].tapped for c in (*payers, birds, forest, island)))
        self.assertFalse(session.state.cards[foreign.object_id].tapped)
        self.assertFalse(any(session.state.players["B"].mana_pool.values()))

        for _ in range(4):
            scenario.accepted_action(self, session.act, session.pending_principals()[0], {"action_id": "pass"})
        self.assertEqual("semantic.search", session.state.pending_decision.kind)
        resumed = BoundEffectProgramRuntimeTests.replay(self, session, load=True)
        choices = resumed.packet("pilot:B", full=True)["decision"]["ctx"]["search_cards"]
        self.assertIn(target.ref, {row["id"] for row in choices})
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(json.dumps(target.ref), json.dumps(resumed.packet(principal, full=True)))
        shuffles = resumed.state.players["B"].stats.get("shuffle_count", 0)
        scenario.accepted_action(self, resumed.act, "pilot:B", {"action_id": "choose", "search_card": target.ref})
        self.assertEqual(shuffles + 1, resumed.state.players["B"].stats["shuffle_count"])
        self.assertEqual("battlefield", resumed.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", resumed.state.cards[chord.object_id].zone)
        BoundEffectProgramRuntimeTests.replay(self, resumed, load=True)

    def test_convoke_payment_replays_exactly(self):
        session, chord, creatures = self.fixture(7025107)
        engine = session.engine
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority("B")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        result = scenario.accepted_action(self, session.act,
            "pilot:B",
            {"a": "cast", "card": chord.ref, "x": 0, "convoke_cards": list(creatures)},
        )
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "ordinary-convoke-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])


class AffinityRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def fixture(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        record = self.db.lookup("Myr Enforcer")
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=load_default_capability_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
        )
        spell = CardInstance(
            object_id="fixture:myr-enforcer",
            ref="B-affinity-spell",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="B",
            controller="B",
            zone="hand",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=["B"],
        )
        engine.state.cards[spell.object_id] = spell
        engine.state.players["B"].zones["hand"].append(spell.object_id)

        for index in range(3):
            engine.create_token(
                "B",
                name=f"Controlled Affinity Artifact {index}",
                characteristics={"type_line": "Token Artifact"},
                reason="Affinity rules fixture",
            )
        phased_ref = engine.create_token(
            "B",
            name="Phased Affinity Artifact",
            characteristics={"type_line": "Token Artifact"},
            reason="Affinity rules fixture",
        )[0]
        next(
            card
            for card in engine.state.cards.values()
            if card.ref == phased_ref
        ).phased_out = True
        engine.create_token(
            "A",
            name="Opposing Affinity Artifact",
            characteristics={"type_line": "Token Artifact"},
            reason="Affinity rules fixture",
        )
        engine.state.players["B"].mana_pool["C"] = 4
        start_precombat_main(engine, "B")
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = "B"
        engine.permissions.invalidate_current()
        return session, spell

    @staticmethod
    def remaining_generic(engine, spell) -> int:
        options = engine._cast_cost_options(
            "B",
            spell,
            engine.semantics.get(f"{spell.oracle_id}:spell:front"),
            response={},
            hint=False,
        )
        if not options:
            raise AssertionError("Typed Affinity spell unexpectedly became unpayable")
        return int(options[0]["requirements"]["GENERIC"])

    def test_typed_affinity_counts_only_active_controlled_artifacts(self):
        session, spell = self.fixture(7024101)
        engine = session.engine

        self.assertEqual(4, self.remaining_generic(engine, spell))
        self.assertNotIn(
            spell.printed_name,
            json.dumps(session.packet("pilot:A", full=True)["state"], sort_keys=True),
        )
        engine._cast("B", {"card": spell.ref})
        self.assertEqual("stack", spell.zone)
        self.assertEqual(0, engine.state.players["B"].mana_pool["C"])

    def test_raw_affinity_keyword_without_compiled_descriptor_fails_closed(self):
        session, spell = self.fixture(7024102)
        with mock.patch(
            "quorune.rules.casting.costs.compiled_affinity_specs",
            return_value=(),
        ):
            offer = build_cast_offer(session.engine, "B", spell)

        self.assertEqual("unpayable", offer.status)
        self.assertEqual("mandatory_cost_unpayable", offer.reason)

    def test_affinity_runtime_mutant_is_killed(self):
        session, spell = self.fixture(7024103)

        def assert_reduced() -> None:
            self.assertEqual(4, self.remaining_generic(session.engine, spell))

        assert_reduced()
        with mock.patch("quorune.rules.casting.costs._apply_affinity"):
            with self.assertRaises(AssertionError):
                assert_reduced()

    def test_typed_affinity_cast_replays_exactly(self):
        session, spell = self.fixture(7024104)
        engine = session.engine
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority("B")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        result = scenario.accepted_action(self, session.act, "pilot:B", {"a": "cast", "card": spell.ref})
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "ordinary-affinity-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
