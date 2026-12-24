"""Focused Rules B4-w6 tests for CR 702.1a–c and CR 702.168e (Disguise {X})."""

from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest import mock

from common import add_fixture_permanent, keep_all, load_assets, make_session, ROOT  # noqa: F401
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.keyword_nodes import fixed_mana_morph_keyword_node
from quorune.cycling_abilities import CyclingActivation, compile_ordinary_cycling_ability
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.morph import (
    compile_variable_x_disguise,
    compile_variable_x_morph,
    current_disguise_turn_up_x,
    current_morph_turn_up_x,
    DISGUISE_CAST_METHOD,
    face_down_characteristics,
    face_down_method_handler_descriptor,
    MEGAMORPH_CAST_METHOD,
    MORPH_CAST_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MORPH_TURN_UP_X_ANNOTATION,
    morph_face_down_annotation,
    morph_turn_up_x_annotation,
    MorphError,
    parse_morph_turn_up_x,
    public_face_down_status,
    TURN_UP_ANNOUNCED_X_FIELD,
    validate_morph_face_down_state,
    VARIABLE_X_DISGUISE_CAPABILITY_ID,
    VARIABLE_X_DISGUISE_HANDLER_ID,
    VariableXFaceDownMethodSpec,
)
from quorune.rules import morph_actions
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_keyword_share import shared_creature_keywords
from quorune.rules.keyword_meta import (
    cycling_variable_cost_from_activation,
    evaluate_granted_keyword_variable,
    extract_keyword_variable_cost,
    GrantedKeywordVariableSpec,
    KeywordMetaError,
    parse_keyword_variable_cost,
    parse_same_is_true_for_list,
    propagate_same_is_true_for_clause,
    propagate_same_is_true_for_keywords,
    reevaluate_granted_keyword_instance,
)
from quorune.rules.morph_actions import (
    build_turn_face_up_offer,
    build_turn_face_up_offers,
    commit_turn_face_up,
)
from quorune.rules.ward_experience import ward_price_on_resolution
from quorune.semantic_runtime.morph import default_variable_x_morph_registry
from quorune.trigger_participation import WardSpec
from quorune.zone_transitions import ZoneTransitionOwner


def _mark_disguise_face_down(card, spec: VariableXFaceDownMethodSpec) -> None:
    card.face_down = True
    card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(spec.method)
    card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)


class RulesB4w6DisguiseXTests(unittest.TestCase):
    """CR 702.168e — Variable-{X} Disguise costs and linked X on turn-up."""

    def test_compile_variable_x_disguise_accepts_valid_and_rejects_other_methods(self):
        cases = (
            ("Disguise {X}", 1, 0, {}, "{X}"),
            ("Disguise {X}{U}", 1, 0, {"U": 1}, "{X}{U}"),
            ("Disguise {X}{X}{U}.", 2, 0, {"U": 1}, "{X}{X}{U}"),
            ("Disguise {2}{x}{R}", 1, 2, {"R": 1}, "{2}{X}{R}"),
        )
        for line, x_symbols, generic, colors, canonical in cases:
            with self.subTest(line=line):
                spec = compile_variable_x_disguise(line)
                self.assertIsNotNone(spec)
                self.assertIsInstance(spec, VariableXFaceDownMethodSpec)
                self.assertEqual(DISGUISE_CAST_METHOD, spec.method)
                self.assertEqual(4, spec.schema_version)
                self.assertEqual(x_symbols, spec.x_symbols)
                self.assertEqual(generic, spec.requirements_dict["GENERIC"])
                for color in "WUBRGC":
                    self.assertEqual(colors.get(color, 0), spec.requirements_dict[color])
                self.assertEqual(canonical, spec.cost_text)
                self.assertIsNone(compile_variable_x_morph(line))
                self.assertEqual(spec, VariableXFaceDownMethodSpec.from_dict(spec.to_dict()))

        for rejected in (
            "Morph {X}{R}",
            "Megamorph {X}{G}",
            "Disguise {3}",
            "Disguise {1}{U}",
            "Disguise {X}{U/P}",
            "Disguise {X}{W/U}",
            "Disguise {X}{S}",
            "Disguise—Pay X life.",
            "Disguise {X} extra",
        ):
            with self.subTest(rejected=rejected):
                self.assertIsNone(compile_variable_x_disguise(rejected))

    def test_disguise_compiler_and_registry_emit_ward_and_closed_descriptor(self):
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] == VARIABLE_X_DISGUISE_CAPABILITY_ID:
                row["status"] = "blocked"
                row["blockers"] = ["withheld for variable-X disguise fail-closed check"]
        registry_caps = CapabilityRegistry(raw)
        registry_caps.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
        residuals = []
        line = "Disguise {X}{X}{U}."
        node = fixed_mana_morph_keyword_node(
            node_id="front:d1",
            line=line,
            material_line=line,
            span=SourceSpan(start=0, end=len(line), line=1),
            mechanics=(DISGUISE_CAST_METHOD,),
            capability_registry=registry_caps,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        self.assertTrue(node.lowerable)
        self.assertFalse(node.exact)
        self.assertEqual("disguise-variable-x-face-down-special-action-v1", node.template_id)
        self.assertEqual((VARIABLE_X_DISGUISE_CAPABILITY_ID,), node.capability_dependencies)
        self.assertIn("face_down_ward", node.runtime_coverage)

        spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{U}", method=DISGUISE_CAST_METHOD)
        descriptor = face_down_method_handler_descriptor(spec)
        self.assertEqual(VARIABLE_X_DISGUISE_HANDLER_ID, descriptor["handler_id"])
        self.assertIn("face_down_method", descriptor)
        runtime_registry = default_variable_x_morph_registry()
        self.assertEqual((spec,), runtime_registry.lower(descriptor, None))
        self.assertEqual(
            [VARIABLE_X_DISGUISE_CAPABILITY_ID],
            runtime_registry.describe(VARIABLE_X_DISGUISE_HANDLER_ID)["capability_dependencies"],
        )

    def test_current_disguise_turn_up_x_distinguishes_method_and_incarnation(self):
        disguise_spec = VariableXFaceDownMethodSpec.from_cost("{X}{U}", method=DISGUISE_CAST_METHOD)
        morph_spec = VariableXFaceDownMethodSpec.from_cost("{X}{R}", method=MORPH_CAST_METHOD)
        card = SimpleNamespace(
            zone="battlefield",
            face_down=False,
            logical_object_id="obj-1@1",
            zone_timestamp=10,
            annotations={},
        )
        card.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
            card, method=DISGUISE_CAST_METHOD, announced_x=4
        )
        self.assertEqual(4, current_disguise_turn_up_x(card))
        self.assertEqual(4, current_morph_turn_up_x(card))

        # Morph-turned-up card must NOT satisfy Disguise-specific query.
        card.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
            card, method=MORPH_CAST_METHOD, announced_x=4
        )
        self.assertEqual(4, current_morph_turn_up_x(card))
        self.assertIsNone(current_disguise_turn_up_x(card))

        # Face-down Disguise state hides X (only fingerprint stored).
        fd_card = SimpleNamespace(zone="battlefield", face_down=True, annotations={})
        _mark_disguise_face_down(fd_card, disguise_spec)
        validate_morph_face_down_state(fd_card, disguise_spec)
        self.assertEqual("disguise", public_face_down_status(fd_card)[0])
        self.assertEqual(["Ward {2}"], public_face_down_status(fd_card)[1]["abilities"])
        self.assertNotIn("x", fd_card.annotations[MORPH_METHOD_ANNOTATION])
        self.assertNotIn(TURN_UP_ANNOUNCED_X_FIELD, fd_card.annotations[MORPH_METHOD_ANNOTATION])
        with self.assertRaises(MorphError):
            validate_morph_face_down_state(fd_card, morph_spec)
        for bad in ({}, {"x": -1}, {"x": True}, {"x": 1, "x_value": 2}):
            with self.subTest(bad=bad), self.assertRaises(MorphError):
                parse_morph_turn_up_x(bad)

    def test_real_engine_disguise_x_turn_up_logs_binds_clears_ward_and_resets_zone(self):
        """CR 702.168d, 702.168e, 400.7 — Live GameEngine Disguise {X}{X}{U} turn-up."""
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=702168, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            engine.permissions.invalidate_current()
            state.pending_decision = None
            state.stack.clear()

            spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{U}", method=DISGUISE_CAST_METHOD)
            card = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="b4w6-disguise-x")
            state.timestamp_sequence = max(state.timestamp_sequence, card.zone_timestamp)
            _mark_disguise_face_down(card, spec)
            self.assertEqual(["Ward {2}"], public_face_down_status(card)[1]["abilities"])
            state.players["A"].mana_pool["U"] = 1
            state.players["A"].mana_pool["C"] = 4

            dispatched: list[tuple[str, dict, int | None]] = []
            orig_dispatch = engine._dispatch_semantic_event

            def spy_dispatch(event, context, **kwargs):
                if event == TURN_FACE_UP_EVENT:
                    dispatched.append((event, dict(context), current_disguise_turn_up_x(card)))
                return orig_dispatch(event, context, **kwargs)

            with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec), \
                    mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
                # Without max_x, bulk offer enumeration omits variable-X Disguise.
                self.assertEqual((), build_turn_face_up_offers(engine, "A", card))
                # With max_x=2, X=0, 1, 2 are all affordable with {4}{U} in pool.
                offers = build_turn_face_up_offers(engine, "A", card, max_x=2)
                self.assertEqual([0, 1, 2], [o.to_dict()["x"] for o in offers])
                offer = build_turn_face_up_offer(engine, "A", card, method=DISGUISE_CAST_METHOD, announced_x=2)
                self.assertIsNotNone(offer)
                self.assertEqual(4, offer.to_dict()["requirements"]["GENERIC"])
                self.assertEqual(1, offer.to_dict()["requirements"]["U"])
                commit_turn_face_up(
                    engine,
                    seat="A",
                    response={
                        "card": card.ref,
                        "method": DISGUISE_CAST_METHOD,
                        "x": 2,
                        "expiry_revision": offer.expiry_revision,
                        "proposal_fingerprint": offer.fingerprint,
                    },
                )

            self.assertFalse(card.face_down)
            self.assertEqual([], list(state.stack))
            self.assertEqual(0, state.players["A"].mana_pool.get("U", 0))
            self.assertEqual(0, state.players["A"].mana_pool.get("C", 0))
            self.assertEqual(2, current_disguise_turn_up_x(card))
            self.assertEqual(2, current_morph_turn_up_x(card))
            self.assertNotIn(MORPH_FACE_DOWN_ANNOTATION, card.annotations)
            self.assertEqual(1, len(dispatched))
            self.assertEqual(2, dispatched[0][1][TURN_UP_ANNOUNCED_X_FIELD])
            self.assertEqual(2, dispatched[0][2])

            turn_up_entries = [
                entry for entry in state.events
                if getattr(entry, "code", None) == "permanent.turn_face_up"
                and entry.details.get("object") == card.ref
            ]
            self.assertEqual(1, len(turn_up_entries))
            self.assertEqual(DISGUISE_CAST_METHOD, turn_up_entries[0].details["method"])
            self.assertEqual(2, turn_up_entries[0].details[TURN_UP_ANNOUNCED_X_FIELD])

            # Check show_disguise_cost event if mode 1 is active.
            show_entries = [
                entry for entry in state.events
                if getattr(entry, "code", None) == "permanent.show_disguise_cost"
                and entry.details.get("object") == card.ref
            ]
            if show_entries:
                self.assertEqual(2, show_entries[0].details[TURN_UP_ANNOUNCED_X_FIELD])
                self.assertEqual("{X}{X}{U}", show_entries[0].details["cost"])

            # CR 400.7 — Zone change clears linked X.
            ZoneTransitionOwner(engine).move_card(card.object_id, "graveyard", reason="b4w6_zone_reset")
            self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)
            self.assertIsNone(current_disguise_turn_up_x(card))

            # X=0 edge case: pays only {U}, binds X=0.
            card0 = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="b4w6-disguise-x0")
            state.timestamp_sequence = max(state.timestamp_sequence, card0.zone_timestamp)
            _mark_disguise_face_down(card0, spec)
            state.players["A"].mana_pool["U"] = 1
            with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec):
                offer0 = build_turn_face_up_offer(engine, "A", card0, method=DISGUISE_CAST_METHOD, announced_x=0)
                self.assertIsNotNone(offer0)
                self.assertEqual(0, offer0.to_dict()["requirements"]["GENERIC"])
                commit_turn_face_up(
                    engine,
                    seat="A",
                    response={
                        "card": card0.ref,
                        "method": DISGUISE_CAST_METHOD,
                        "x": 0,
                        "expiry_revision": offer0.expiry_revision,
                        "proposal_fingerprint": offer0.fingerprint,
                    },
                )
            self.assertFalse(card0.face_down)
            self.assertEqual(0, current_disguise_turn_up_x(card0))

            # Payment failure leaves Disguise permanent face down with Ward {2} and no X bound.
            card_fail = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="b4w6-disguise-fail")
            state.timestamp_sequence = max(state.timestamp_sequence, card_fail.zone_timestamp)
            _mark_disguise_face_down(card_fail, spec)
            state.players["A"].mana_pool.clear()
            with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec):
                self.assertIsNone(
                    build_turn_face_up_offer(engine, "A", card_fail, method=DISGUISE_CAST_METHOD, announced_x=2)
                )
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(
                        engine,
                        seat="A",
                        response={"card": card_fail.ref, "method": DISGUISE_CAST_METHOD, "x": 2},
                    )
            self.assertTrue(card_fail.face_down)
            self.assertEqual(["Ward {2}"], public_face_down_status(card_fail)[1]["abilities"])
            self.assertIsNone(current_disguise_turn_up_x(card_fail))
        finally:
            db.close()


class RulesB4w6KeywordMetaTests(unittest.TestCase):
    """CR 702.1a, 702.1b, 702.1c — Cross-keyword cost, live variable, and share helpers."""

    def test_702_1a_variable_only_keyword_cost_excludes_fixed_costs(self):
        # Varolz-style scavenge cost.
        scavenge = parse_keyword_variable_cost("Scavenge {2}{B}")
        self.assertEqual("scavenge", scavenge.keyword)
        self.assertEqual("{2}{B}", scavenge.variable_cost)
        self.assertEqual(("exile this card from your graveyard",), scavenge.fixed_costs)

        reinforce = parse_keyword_variable_cost("Reinforce 2—{1}{W}")
        self.assertEqual("reinforce", reinforce.keyword)
        self.assertEqual("{1}{W}", reinforce.variable_cost)
        self.assertEqual(("discard this card",), reinforce.fixed_costs)

        # Bridge with existing CyclingActivation contract.
        spec = compile_ordinary_cycling_ability(
            material_line="Cycling {X}{1}{U}",
            oracle_line="Cycling {X}{1}{U}",
            line_index=0,
        )
        activation = CyclingActivation(spec)
        cycling_cost = cycling_variable_cost_from_activation(activation)
        self.assertEqual("cycling", cycling_cost.keyword)
        self.assertEqual("{X}{1}{U}", cycling_cost.variable_cost)
        self.assertEqual(("discard this card",), cycling_cost.fixed_costs)

        # Fail closed when a fixed activation cost leaks into the variable cost.
        for bad_line in (
            "Cycling {X}{1}{U}, Discard this card",
            "Scavenge {2}{B}, Exile this card from your graveyard",
            "Transfigure {1}{B}{B}, Sacrifice this permanent",
            "Embalm {3}{W}, Exile this card from your graveyard",
        ):
            with self.subTest(bad_line=bad_line), self.assertRaises(KeywordMetaError):
                parse_keyword_variable_cost(bad_line)
        with self.assertRaises(KeywordMetaError):
            extract_keyword_variable_cost("scavenge", variable_cost="{2}{B}, exile this card from your graveyard")

    def test_702_1b_granted_keyword_variable_reevaluates_live(self):
        # Volcano Hellion example: echo {X}, where X is your life total.
        state = {"life": 10, "zone": "graveyard", "chosen_face": None}
        echo_spec = GrantedKeywordVariableSpec(
            keyword="Echo",
            grant_id="volcano-hellion:echo",
            evaluator=lambda s: s["life"],
            formatter=lambda n: f"{{{n}}}",
            require_nonnegative_int=True,
        )
        self.assertEqual(10, evaluate_granted_keyword_variable(echo_spec, state))
        self.assertEqual("Echo {10}", reevaluate_granted_keyword_instance(echo_spec, state))
        state["life"] = 5
        self.assertEqual(5, evaluate_granted_keyword_variable(echo_spec, state))
        self.assertEqual("Echo {5}", reevaluate_granted_keyword_instance(echo_spec, state))

        # Past in Flames + Fire // Ice split card example.
        flashback_spec = GrantedKeywordVariableSpec(
            keyword="Flashback",
            grant_id="past-in-flames:fire-ice",
            evaluator=lambda s: "{1}{R}" if s["chosen_face"] == "Fire" else "{2}{U}{R}",
        )
        self.assertEqual("Flashback {2}{U}{R}", reevaluate_granted_keyword_instance(flashback_spec, state))
        state["chosen_face"] = "Fire"
        self.assertEqual("Flashback {1}{R}", reevaluate_granted_keyword_instance(flashback_spec, state))

        # Live parity with existing ward_price_on_resolution.
        players = {"A": SimpleNamespace(counters={"experience": 2})}
        live_ward = WardSpec(experience_cost=True)
        trigger = SimpleNamespace(controller="A", context={"ward_spec": live_ward.to_dict()})
        for count in (2, 5, 0):
            players["A"].counters["experience"] = count
            self.assertEqual(
                WardSpec(generic_cost=count).to_dict(),
                ward_price_on_resolution(players, trigger),
            )
        self.assertEqual(live_ward.to_dict(), trigger.context["ward_spec"])

        # Reject invalid evaluator outputs.
        for bad_val in (None, -1, True):
            bad_spec = GrantedKeywordVariableSpec(
                keyword="Echo",
                grant_id="bad",
                evaluator=lambda _s, v=bad_val: v,
                require_nonnegative_int=True,
            )
            with self.subTest(bad_val=bad_val), self.assertRaises(KeywordMetaError):
                evaluate_granted_keyword_variable(bad_spec, state)

    def test_702_1c_same_is_true_for_preserves_variants_and_variables(self):
        # Concerted Effort example.
        clause = (
            "The same is true for fear, first strike, double strike, "
            "landwalk, protection, trample, and vigilance."
        )
        self.assertEqual(
            ("fear", "first strike", "double strike", "landwalk", "protection", "trample", "vigilance"),
            parse_same_is_true_for_list(clause),
        )
        propagated = propagate_same_is_true_for_clause(
            "flying",
            clause,
            [
                ["Flying", "Protection from red", "Islandwalk"],
                ["Protection from artifacts", "Nonbasic landwalk", "Vigilance", "Deathtouch"],
            ],
        )
        self.assertEqual(
            (
                "Flying",
                "Islandwalk",
                "Nonbasic landwalk",
                "Protection from artifacts",
                "Protection from red",
                "Vigilance",
            ),
            propagated,
        )
        # Never synthesizes bare 'Protection' or 'Landwalk', and omits unlisted 'Deathtouch'.
        self.assertNotIn("Protection", propagated)
        self.assertNotIn("Landwalk", propagated)
        self.assertNotIn("Deathtouch", propagated)

        # Distinct Ward costs and variables survive intact.
        ward_propagated = propagate_same_is_true_for_keywords(
            "flying",
            ("ward", "hexproof"),
            [["Ward {2}", "Ward—Pay 2 life", "Hexproof from black", "Hexproof from white"]],
        )
        self.assertEqual(
            ("Hexproof from black", "Hexproof from white", "Ward {2}", "Ward—Pay 2 life"),
            ward_propagated,
        )

        # Parity with existing combat_keyword_share.shared_creature_keywords.
        host = SimpleNamespace(_effective_card_data=lambda labels, **kw: {"keywords": labels})
        donors = (("Hexproof from white", "Flying", "Shroud"), ("Hexproof from black",))
        expected = tuple(k.casefold() for k in shared_creature_keywords(host, donors))
        actual = tuple(
            k.casefold()
            for k in propagate_same_is_true_for_keywords(
                "flying", ("hexproof", "first strike"), donors
            )
        )
        self.assertEqual(expected, actual)

        # Reject malformed clauses.
        for bad_clause in (
            "Creatures gain flying.",
            "The same is true for flying, haste, vigilance.",
            "The same is true for flying, flying, and haste.",
            "The same is true for ",
        ):
            with self.subTest(bad_clause=bad_clause), self.assertRaises(KeywordMetaError):
                parse_same_is_true_for_list(bad_clause)


if __name__ == "__main__":
    unittest.main()
