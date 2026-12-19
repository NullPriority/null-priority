"""Focused Rules B4-w4 tests for isolated variable-{X} morph support (CR 702.37f)."""

from __future__ import annotations

import copy
from types import SimpleNamespace
import unittest
from unittest import mock

from common import add_fixture_permanent, keep_all, load_assets, make_session
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.morph import (
    compile_fixed_mana_face_down_method,
    compile_fixed_mana_morph,
    compile_variable_x_face_down_method,
    compile_variable_x_morph,
    current_morph_turn_up_x,
    DISGUISE_CAST_METHOD,
    EFFECT_FACE_DOWN_ANNOTATION,
    face_down_characteristics,
    face_down_method_handler_descriptor,
    FixedManaFaceDownMethodSpec,
    MEGAMORPH_CAST_METHOD,
    MORPH_CAST_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MORPH_TURN_UP_X_ANNOTATION,
    MorphError,
    morph_face_down_annotation,
    morph_turn_up_x_annotation,
    parse_morph_turn_up_x,
    TURN_UP_ANNOUNCED_X_FIELD,
    validate_morph_face_down_state,
    VARIABLE_X_DISGUISE_CAPABILITY_ID,
    VARIABLE_X_DISGUISE_HANDLER_ID,
    VARIABLE_X_MEGAMORPH_CAPABILITY_ID,
    VARIABLE_X_MEGAMORPH_HANDLER_ID,
    VARIABLE_X_MORPH_CAPABILITY_ID,
    VARIABLE_X_MORPH_HANDLER_ID,
    VariableXFaceDownMethodSpec,
    VariableXMorphSpec,
)
from quorune.rules import morph_actions
from quorune.rules.morph_actions import (
    build_turn_face_up_offer,
    build_turn_face_up_offers,
    commit_turn_face_up,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.morph import (
    default_fixed_mana_morph_registry,
    default_variable_x_morph_registry,
    FixedManaMorphHandler,
)
from quorune.zone_transitions import ZoneTransitionOwner


def _mark_face_down(card, spec) -> None:
    card.face_down = True
    card.annotations[MORPH_FACE_DOWN_ANNOTATION] = copy.deepcopy(
        face_down_characteristics(spec.method)
    )
    card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)


class _UnitHost:
    def __init__(self, card, *, affordable_generic: int = 10, color_pool: dict[str, int] | None = None):
        self.seats = ("A", "B", "C", "D")
        self.state = SimpleNamespace(
            revision=7,
            cards={card.object_id: card},
            players={seat: SimpleNamespace(life=40, stats={}) for seat in self.seats},
        )
        self.card = card
        self.affordable_generic = affordable_generic
        self.color_pool = dict(color_pool or {"W": 5, "U": 5, "B": 5, "R": 5, "G": 5, "C": 5})
        self.logs: list[tuple[str | None, str, str, dict]] = []
        self.dispatched: list[tuple[str, dict, int | None]] = []
        self.completed: list[str] = []
        self.turn_priority = SimpleNamespace(
            complete_special_action=lambda seat: self.completed.append(seat)
        )
        self.paid: list[dict[str, int]] = []
        self.fail_payment = False
        self.mutate_subject_during_payment = False

    def _check_priority(self, seat: str) -> None:
        return None

    def _resolve_object(self, actor: str, ref: str, *, zones: set[str], controlled_only: bool = False):
        if ref != self.card.ref or self.card.zone not in zones:
            raise GameRuleError("Object not found")
        if controlled_only and self.card.controller != actor:
            raise GameRuleError("Not controlled")
        return self.card

    def _effective_card_data(self, card, *, ignore_face_down: bool = False):
        return {"type_line": "Creature — Goblin", "colors": ["R"]}

    def _effective_type_parts(self, card):
        return ({"creature"}, {"goblin"})

    def _type_parts(self, type_line: str):
        return ({"creature"}, {"goblin"})

    def _cost_is_affordable(self, seat: str, requirements, *, spend_context=None, snow_required: int = 0) -> bool:
        if requirements["GENERIC"] > self.affordable_generic:
            return False
        return all(requirements[c] <= self.color_pool.get(c, 0) for c in "WUBRGC")

    def _pay_for_cost(self, seat: str, requirements, response, *, spend_context=None, snow_required: int = 0):
        if self.fail_payment:
            raise GameRuleError("Insufficient mana")
        if self.mutate_subject_during_payment:
            self.card.logical_object_id = "mutated-logical-id"
        if not self._cost_is_affordable(seat, requirements):
            raise GameRuleError("Cannot afford cost")
        self.paid.append(dict(requirements))
        return SimpleNamespace(spent=dict(requirements), activations=[])

    def _log(self, actor, code, summary, details=None, **kwargs):
        self.logs.append((actor, code, summary, dict(details or {})))

    def _semantic_event_sources(self, *, zones=None):
        return ()

    def _dispatch_semantic_event(self, event: str, context, **kwargs):
        self.dispatched.append((event, dict(context), current_morph_turn_up_x(self.card)))
        return []


def _fake_card(spec, *, ref="VAR-1", oid="obj-var-1", logical_id="log-var-1", timestamp=3):
    card = SimpleNamespace(
        ref=ref,
        object_id=oid,
        logical_object_id=logical_id,
        oracle_id="oid-warbreak",
        printed_name="Warbreak Trumpeter",
        zone="battlefield",
        zone_timestamp=timestamp,
        controller="A",
        owner="A",
        active_face=None,
        permanent_composition=None,
        transform_count=0,
        shared_type_doors=None,
        phased_out=False,
        is_token=False,
        object_kind="card",
        face_down=False,
        known_to=["A"],
        revealed_to=[],
        annotations={},
        counters={},
    )
    _mark_face_down(card, spec)
    return card


class _FakeZoneTransitionOwner:
    def __init__(self, host):
        self.host = host

    def turn_face_up(self, card, *, viewers=(), copy_selections=()):
        if not card.face_down:
            return False
        card.face_down = False
        card.annotations.pop(MORPH_FACE_DOWN_ANNOTATION, None)
        card.annotations.pop(MORPH_METHOD_ANNOTATION, None)
        card.annotations.pop(EFFECT_FACE_DOWN_ANNOTATION, None)
        card.zone_timestamp += 1
        card.known_to = list(viewers)
        card.revealed_to = list(viewers)
        return True


class RulesB4w4VariableXMorphTests(unittest.TestCase):
    def test_b4w4_variable_x_spec_parses_and_rejects_invalid(self):
        """CR 702.37f — Schema-4 variable-{X} spec parses valid costs and rejects malformed ones."""
        cases = (
            ("Morph {X}", MORPH_CAST_METHOD, 1, 0, {}, "{X}"),
            ("Morph {X}{R}", MORPH_CAST_METHOD, 1, 0, {"R": 1}, "{X}{R}"),
            ("Morph {X}{X}{R}.", MORPH_CAST_METHOD, 2, 0, {"R": 1}, "{X}{X}{R}"),
            ("Morph {2}{X}{U}", MORPH_CAST_METHOD, 1, 2, {"U": 1}, "{2}{X}{U}"),
            ("Morph {0}{X}", MORPH_CAST_METHOD, 1, 0, {}, "{X}"),
            ("Megamorph {X}{G}", MEGAMORPH_CAST_METHOD, 1, 0, {"G": 1}, "{X}{G}"),
            ("Disguise {2}{x}{U}.", DISGUISE_CAST_METHOD, 1, 2, {"U": 1}, "{2}{X}{U}"),
        )
        for line, method, x_count, generic, colors, canonical in cases:
            with self.subTest(line=line):
                spec = compile_variable_x_face_down_method(line)
                self.assertIsNotNone(spec)
                self.assertIsInstance(spec, VariableXFaceDownMethodSpec)
                self.assertIs(VariableXMorphSpec, VariableXFaceDownMethodSpec)
                self.assertEqual(4, spec.schema_version)
                self.assertEqual(method, spec.method)
                self.assertEqual(x_count, spec.x_symbols)
                self.assertEqual(generic, spec.requirements_dict["GENERIC"])
                for color in "WUBRGC":
                    self.assertEqual(colors.get(color, 0), spec.requirements_dict[color])
                self.assertEqual(canonical, spec.cost_text)
                self.assertEqual(spec, VariableXFaceDownMethodSpec.from_dict(spec.to_dict()))
                self.assertEqual(spec.fingerprint, VariableXFaceDownMethodSpec.from_dict(spec.to_dict()).fingerprint)
                if method == MORPH_CAST_METHOD:
                    self.assertEqual(spec, compile_variable_x_morph(line))
                    self.assertNotIn("method", spec.to_dict())
                else:
                    self.assertIsNone(compile_variable_x_morph(line))
                    self.assertEqual(method, spec.to_dict()["method"])

        # Resolution of {X}{X}{R} for X=0, 1, 3.
        trumpeter = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}")
        self.assertEqual(
            {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0},
            trumpeter.resolve_requirements(0),
        )
        self.assertEqual("{R}", trumpeter.resolved_cost_text(0))
        self.assertEqual(
            {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0},
            trumpeter.resolve_requirements(1),
        )
        self.assertEqual("{2}{R}", trumpeter.resolved_cost_text(1))
        self.assertEqual(
            {"GENERIC": 6, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0},
            trumpeter.resolve_requirements(3),
        )
        self.assertEqual("{6}{R}", trumpeter.resolved_cost_text(3))
        for bad_x in (-1, True, False, 1.0, "2", None):
            with self.subTest(bad_x=bad_x), self.assertRaises(MorphError):
                trumpeter.resolve_requirements(bad_x)

        # Invalid/non-variable/unsupported lines return None.
        for bad_line in (
            "Morph {3}",
            "Morph {0}",
            "Morph {2}{G}",
            "Morph {X}{W/P}",
            "Morph {X}{S}",
            "Morph {X}{W/U}",
            "Morph—Pay X life.",
            "Morph {X} extra",
        ):
            with self.subTest(bad_line=bad_line):
                self.assertIsNone(compile_variable_x_face_down_method(bad_line))

        # Closed dict validation.
        base = trumpeter.to_dict()
        for mutated in (
            {**base, "schema_version": 1},
            {**base, "schema_version": True},
            {**base, "x_symbols": 0},
            {**base, "x_symbols": -2},
            {**base, "x_symbols": True},
            {**base, "announced_x": 2},
            {**base, "x": 2},
            {**base, "hybrid_symbols": ["W/U"]},
            {**base, "requirements": {**base["requirements"], "GENERIC": True}},
            {**base, "requirements": {**base["requirements"], "R": -1}},
            {**base, "method": "cloak"},
        ):
            with self.subTest(mutated=mutated), self.assertRaises(MorphError):
                VariableXFaceDownMethodSpec.from_dict(mutated)

    def test_b4w4_fixed_mana_contracts_remain_closed_for_variable_x(self):
        """CR 702.37f — Fixed-mana compilers, specs, and handlers still reject variable {X}."""
        for line in ("Morph {X}", "Morph {X}{R}", "Morph {X}{X}{R}", "Megamorph {X}{G}", "Disguise {X}{U}"):
            with self.subTest(line=line):
                self.assertIsNone(compile_fixed_mana_morph(line))
                self.assertIsNone(compile_fixed_mana_face_down_method(line))
        var_spec = VariableXFaceDownMethodSpec.from_cost("{X}{R}")
        with self.assertRaises(MorphError):
            FixedManaFaceDownMethodSpec.from_dict(var_spec.to_dict())
        descriptor = face_down_method_handler_descriptor(var_spec)
        with self.assertRaises(SemanticNodeError):
            FixedManaMorphHandler().validate(descriptor)
        with self.assertRaises(SemanticNodeError):
            default_fixed_mana_morph_registry().lower(descriptor, None)

    def test_b4w4_variable_x_registry_validates_and_isolates_methods(self):
        """CR 702.37f — Variable-{X} runtime registry is isolated and strictly typed."""
        registry = default_variable_x_morph_registry()
        for cost, method, handler_id, capability_id, payload_field in (
            ("{X}{X}{R}", MORPH_CAST_METHOD, VARIABLE_X_MORPH_HANDLER_ID, VARIABLE_X_MORPH_CAPABILITY_ID, "morph"),
            ("{X}{G}", MEGAMORPH_CAST_METHOD, VARIABLE_X_MEGAMORPH_HANDLER_ID, VARIABLE_X_MEGAMORPH_CAPABILITY_ID, "face_down_method"),
            ("{2}{X}{U}", DISGUISE_CAST_METHOD, VARIABLE_X_DISGUISE_HANDLER_ID, VARIABLE_X_DISGUISE_CAPABILITY_ID, "face_down_method"),
        ):
            with self.subTest(method=method):
                spec = VariableXFaceDownMethodSpec.from_cost(cost, method=method)
                descriptor = face_down_method_handler_descriptor(spec)
                self.assertEqual(handler_id, descriptor["handler_id"])
                self.assertIn(payload_field, descriptor)
                self.assertEqual((spec,), registry.lower(descriptor, None))
                self.assertEqual([capability_id], registry.describe(handler_id)["capability_dependencies"])

                # Face-down state validation succeeds for exact marker and rejects extra x field.
                card = _fake_card(spec)
                validate_morph_face_down_state(card, spec)
                card.annotations[MORPH_METHOD_ANNOTATION] = {
                    **card.annotations[MORPH_METHOD_ANNOTATION],
                    "x": 2,
                }
                with self.assertRaises(MorphError):
                    validate_morph_face_down_state(card, spec)

                # Reject descriptor tampering.
                for bad in (
                    {**descriptor, "schema_version": True},
                    {**descriptor, "schema_version": 2},
                    {**descriptor, "event": "other.event"},
                    {**descriptor, "requires_complete_card_program": False},
                    {**descriptor, "extra": 1},
                ):
                    with self.assertRaises(SemanticNodeError):
                        registry.validate(bad)

        # Cross-method mismatch rejected.
        morph_desc = face_down_method_handler_descriptor(
            VariableXFaceDownMethodSpec.from_cost("{X}{R}", method=MORPH_CAST_METHOD)
        )
        with self.assertRaises(SemanticNodeError):
            registry.validate({**morph_desc, "handler_id": VARIABLE_X_MEGAMORPH_HANDLER_ID})

    def test_b4w4_parse_morph_turn_up_x_is_strict_and_unambiguous(self):
        """CR 107.3a, 702.37f — Missing, invalid, bool, negative, or conflicting X fails closed."""
        self.assertEqual(0, parse_morph_turn_up_x({"x": 0}))
        self.assertEqual(3, parse_morph_turn_up_x({"x": 3}))
        self.assertEqual(2, parse_morph_turn_up_x({"x_value": 2}))
        self.assertEqual(2, parse_morph_turn_up_x({"x": 2, "x_value": 2}))
        for bad in (
            {},
            {"x": True},
            {"x": False},
            {"x": -1},
            {"x": 1.0},
            {"x": "2"},
            {"x": None},
            {"x_value": -1},
            {"x": 2, "x_value": 3},
            {"x": 1, "x_value": True},
        ):
            with self.subTest(bad=bad), self.assertRaises(MorphError):
                parse_morph_turn_up_x(bad)

    def test_b4w4_turn_up_x_annotation_binds_to_incarnation_and_expires(self):
        """CR 400.7, 702.37f — Bound X applies only while face up on the same incarnation."""
        spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}")
        card = _fake_card(spec, logical_id="log-1", timestamp=5)
        card.face_down = False
        card.annotations.clear()
        card.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
            card, method=MORPH_CAST_METHOD, announced_x=3
        )
        self.assertEqual(3, current_morph_turn_up_x(card))

        # Face-down again or effect face-down marker clears visibility.
        card.face_down = True
        self.assertIsNone(current_morph_turn_up_x(card))
        card.face_down = False
        card.annotations[EFFECT_FACE_DOWN_ANNOTATION] = {"schema_version": 1}
        self.assertIsNone(current_morph_turn_up_x(card))
        del card.annotations[EFFECT_FACE_DOWN_ANNOTATION]
        self.assertEqual(3, current_morph_turn_up_x(card))

        # Zone timestamp change (re-flip) or logical_object_id change (CR 400.7) expires binding.
        card.zone_timestamp = 6
        self.assertIsNone(current_morph_turn_up_x(card))
        card.zone_timestamp = 5
        card.logical_object_id = "log-2"
        self.assertIsNone(current_morph_turn_up_x(card))
        card.logical_object_id = "log-1"
        card.zone = "graveyard"
        self.assertIsNone(current_morph_turn_up_x(card))

    def test_b4w4_variable_x_offer_and_commit_binds_x_and_dispatches_event(self):
        """CR 702.37f — Offer quotes resolved cost for explicit X; commit binds X before triggers."""
        spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}")
        card = _fake_card(spec)
        host = _UnitHost(card, affordable_generic=4)

        with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec), \
                mock.patch.object(morph_actions, "ZoneTransitionOwner", _FakeZoneTransitionOwner):
            # Missing X never defaults to 0.
            self.assertIsNone(build_turn_face_up_offer(host, "A", card))
            self.assertEqual((), build_turn_face_up_offers(host, "A", card))

            # Explicit max_x enumerates affordable X values with unique IDs and resolved costs.
            offers = build_turn_face_up_offers(host, "A", card, max_x=3)
            self.assertEqual(3, len(offers))  # X=0 ({R}), X=1 ({2}{R}), X=2 ({4}{R}); X=3 needs 6
            self.assertEqual(3, len({offer.action_id for offer in offers}))
            self.assertEqual(
                [(0, 0), (1, 2), (2, 4)],
                [(o.to_dict()["x"], o.to_dict()["requirements"]["GENERIC"]) for o in offers],
            )

            offer_x1 = build_turn_face_up_offer(host, "A", card, announced_x=1)
            offer_x2 = build_turn_face_up_offer(host, "A", card, announced_x=2)
            self.assertIsNotNone(offer_x1)
            self.assertIsNotNone(offer_x2)

            # Missing X rejected on commit.
            with self.assertRaises(GameRuleError):
                commit_turn_face_up(host, seat="A", response={"card": card.ref})

            # Tampered X against quoted fingerprint rejected as stale.
            with self.assertRaises(GameRuleError):
                commit_turn_face_up(
                    host,
                    seat="A",
                    response={
                        "card": card.ref,
                        "x": 2,
                        "expiry_revision": offer_x1.expiry_revision,
                        "proposal_fingerprint": offer_x1.fingerprint,
                    },
                )
            self.assertTrue(card.face_down)
            self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)

            # Valid commit with quoted X=2 pays {4}{R}, binds X before dispatch, and logs X.
            commit_turn_face_up(
                host,
                seat="A",
                response={
                    "card": card.ref,
                    "x": 2,
                    "expiry_revision": offer_x2.expiry_revision,
                    "proposal_fingerprint": offer_x2.fingerprint,
                },
            )
            self.assertFalse(card.face_down)
            self.assertEqual(4, host.paid[0]["GENERIC"])
            self.assertEqual(1, host.paid[0]["R"])
            self.assertEqual(2, current_morph_turn_up_x(card))
            self.assertEqual(["A"], host.completed)
            self.assertEqual(1, len(host.dispatched))
            event_name, facts, observed_x = host.dispatched[0]
            self.assertEqual(TURN_FACE_UP_EVENT, event_name)
            self.assertEqual(2, facts[TURN_UP_ANNOUNCED_X_FIELD])
            self.assertEqual(2, observed_x)
            turn_log = next(entry for entry in host.logs if entry[1] == "permanent.turn_face_up")
            self.assertEqual(2, turn_log[3][TURN_UP_ANNOUNCED_X_FIELD])

        # Explicit X=0 also works when affordable.
        card0 = _fake_card(spec, ref="VAR-0", oid="obj-var-0", logical_id="log-var-0")
        host0 = _UnitHost(card0, affordable_generic=0)
        with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec), \
                mock.patch.object(morph_actions, "ZoneTransitionOwner", _FakeZoneTransitionOwner):
            commit_turn_face_up(host0, seat="A", response={"card": card0.ref, "x": 0})
        self.assertFalse(card0.face_down)
        self.assertEqual(0, host0.paid[0]["GENERIC"])
        self.assertEqual(1, host0.paid[0]["R"])
        self.assertEqual(0, current_morph_turn_up_x(card0))
        self.assertEqual(0, host0.dispatched[0][1][TURN_UP_ANNOUNCED_X_FIELD])

    def test_b4w4_variable_x_megamorph_places_counter_before_dispatch(self):
        """CR 702.37b, 702.37f — Megamorph {X}{G} places +1/+1 counter and binds X before triggers."""
        spec = VariableXFaceDownMethodSpec.from_cost("{X}{G}", method=MEGAMORPH_CAST_METHOD)
        card = _fake_card(spec, ref="MMX-1", oid="obj-mmx-1", logical_id="log-mmx-1")
        host = _UnitHost(card, affordable_generic=3)
        call_order: list[str] = []

        def fake_prepare(h, requests, *, selections=(), event_ids=()):
            call_order.append("prepare_counter")
            return requests

        def fake_commit(h, prepared, *, reason=""):
            call_order.append("commit_counter")
            card.counters["+1/+1"] = card.counters.get("+1/+1", 0) + 1

        orig_dispatch = host._dispatch_semantic_event

        def tracked_dispatch(event, context, **kwargs):
            call_order.append("dispatch")
            return orig_dispatch(event, context, **kwargs)

        host._dispatch_semantic_event = tracked_dispatch
        with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec), \
                mock.patch.object(morph_actions, "ZoneTransitionOwner", _FakeZoneTransitionOwner), \
                mock.patch.object(morph_actions, "prepare_counter_placements", side_effect=fake_prepare), \
                mock.patch.object(morph_actions, "commit_prepared_counter_placements", side_effect=fake_commit):
            commit_turn_face_up(host, seat="A", response={"card": card.ref, "x": 2})

        self.assertEqual(["prepare_counter", "commit_counter", "dispatch"], call_order)
        self.assertEqual(1, card.counters["+1/+1"])
        self.assertEqual(2, current_morph_turn_up_x(card))
        self.assertEqual(2, host.dispatched[0][1][TURN_UP_ANNOUNCED_X_FIELD])
        self.assertEqual(2, host.dispatched[0][2])

    def test_b4w4_variable_x_commit_does_not_leak_x_on_failure(self):
        """CR 702.37f — Payment failure or mid-payment change leaves card face down with no bound X."""
        spec = VariableXFaceDownMethodSpec.from_cost("{X}{R}")
        for attr in ("fail_payment", "mutate_subject_during_payment"):
            with self.subTest(failure=attr):
                card = _fake_card(spec, ref=f"FAIL-{attr}", oid=f"oid-{attr}", logical_id=f"log-{attr}")
                host = _UnitHost(card)
                setattr(host, attr, True)
                with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec), \
                        mock.patch.object(morph_actions, "ZoneTransitionOwner", _FakeZoneTransitionOwner):
                    with self.assertRaises(GameRuleError):
                        commit_turn_face_up(host, seat="A", response={"card": card.ref, "x": 2})
                self.assertTrue(card.face_down)
                self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)
                self.assertEqual([], host.dispatched)
                self.assertEqual([], host.completed)

    def test_b4w4_fixed_morph_and_missing_ref_still_reject_x(self):
        """CR 107.3d — Fixed turn-face-up special actions and missing refs reject X."""
        fixed_spec = FixedManaFaceDownMethodSpec.from_cost("{2}{G}")
        card = _fake_card(fixed_spec, ref="FIX-1", oid="oid-fix-1", logical_id="log-fix-1")
        host = _UnitHost(card)
        with self.assertRaisesRegex(GameRuleError, "no X choice"):
            commit_turn_face_up(host, seat="A", response={"x": 2})
        with mock.patch.object(morph_actions, "_eligible_spec", return_value=fixed_spec):
            with self.assertRaisesRegex(GameRuleError, "no X choice"):
                commit_turn_face_up(host, seat="A", response={"card": card.ref, "x": 2})
        self.assertTrue(card.face_down)
        self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)

    def test_b4w4_real_engine_variable_x_turn_up_no_stack_and_zone_reset(self):
        """CR 702.37f, 400.7 — Real engine pays {X}{X}{R} stacklessly, binds X, and clears it on departure."""
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=702376, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            engine.permissions.invalidate_current()
            state.pending_decision = None
            state.stack.clear()

            spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}")
            card = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="b4w4-x-bear")
            state.timestamp_sequence = max(state.timestamp_sequence, card.zone_timestamp)
            _mark_face_down(card, spec)
            state.players["A"].mana_pool["R"] = 1
            state.players["A"].mana_pool["C"] = 4

            active = state.priority_player
            self.assertEqual("A", active)
            dispatched: list[tuple[str, dict, int | None]] = []
            orig_dispatch = engine._dispatch_semantic_event

            def spy_dispatch(event, context, **kwargs):
                if event == TURN_FACE_UP_EVENT:
                    dispatched.append((event, dict(context), current_morph_turn_up_x(card)))
                return orig_dispatch(event, context, **kwargs)

            with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec), \
                    mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
                offer = build_turn_face_up_offer(engine, "A", card, announced_x=2)
                self.assertIsNotNone(offer)
                self.assertEqual(4, offer.to_dict()["requirements"]["GENERIC"])
                self.assertEqual(1, offer.to_dict()["requirements"]["R"])
                commit_turn_face_up(
                    engine,
                    seat="A",
                    response={
                        "card": card.ref,
                        "x": 2,
                        "expiry_revision": offer.expiry_revision,
                        "proposal_fingerprint": offer.fingerprint,
                    },
                )

            self.assertFalse(card.face_down)
            self.assertEqual([], list(state.stack))
            self.assertEqual(0, state.players["A"].mana_pool.get("R", 0))
            self.assertEqual(0, state.players["A"].mana_pool.get("C", 0))
            self.assertEqual(2, current_morph_turn_up_x(card))
            self.assertEqual(1, len(dispatched))
            self.assertEqual(2, dispatched[0][1][TURN_UP_ANNOUNCED_X_FIELD])
            self.assertEqual(2, dispatched[0][2])

            # CR 400.7 — Leaving the battlefield drops the bound X annotation.
            ZoneTransitionOwner(engine).move_card(card.object_id, "graveyard", reason="b4w4_zone_reset")
            self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)
            self.assertIsNone(current_morph_turn_up_x(card))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
