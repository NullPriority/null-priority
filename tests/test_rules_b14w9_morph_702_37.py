"""Focused Rules B14-w9 end-to-end tests for CR 702.37a/c/e/f variable-{X} Morph.

Verifies the full live CommanderEngine lifecycle for Warbreak Trumpeter
(Morph {X}{X}{R}) across the merged B5-w4, B4-w6, and B8-w5 boundaries:
  1. build_cast_offer / build_cast_proposal / commit_cast face-down for {3}
     (uses real zone_object_state.mark_card_face_down_for_morph schema-4 path).
  2. Stack privacy (708.5) and current_face_down_spell_is_trusted validation.
  3. Resolution onto the battlefield face down (still anonymous 2/2).
  4. Turn-face-up special action via build_turn_face_up_offer(s) and
     commit_turn_face_up with explicit X (no stack object, priority retained,
     mana spent, announced_x bound & dispatched & logged, privacy lifted).
  5. Negative/rollback cases: missing X, tampered X, unaffordable X,
     stale variable-X descriptor on commit, copy-override exclusion,
     opponent/phased-out rejection, ability-removal rejection.
  6. Manifested variable-X Morph card offers both manifest mana cost (no X)
     and morph variable-X costs (with explicit max_x).
  7. End-to-end checkpoint serialization and state-hash round-trip.

Note: `casting.morph.variable_x` is not yet registered in
`quorune/rules/capability-registry.json`, so these live engine tests inject
only the compiled Warbreak Trumpeter semantic program descriptor (with NO
mock on `compiled_morph`, `morph_actions`, `casting.proposal`,
`casting.commit`, or `zone_object_state`).
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace as dc_replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session, ROOT
from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameState
from quorune.compiled_morph import (
    compiled_fixed_mana_face_down_method_spec,
    compiled_fixed_mana_morph_spec,
    current_face_down_spell_is_trusted,
)
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.morph import (
    current_morph_turn_up_x,
    DISGUISE_CAST_METHOD,
    MEGAMORPH_CAST_METHOD,
    MORPH_CAST_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MORPH_TURN_UP_X_ANNOTATION,
    TURN_UP_ANNOUNCED_X_FIELD,
    VARIABLE_X_MORPH_CAPABILITY_ID,
    VARIABLE_X_MORPH_HANDLER_ID,
    VariableXFaceDownMethodSpec,
    face_down_method_handler_descriptor,
    public_face_down_status,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.action_proposals import thaw_json
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_offer, build_cast_proposal
from quorune.rules.morph_actions import (
    build_turn_face_up_offer,
    build_turn_face_up_offers,
    commit_turn_face_up,
)
from quorune.zone_object_state import mark_card_manifested
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


FIXTURE_PATH = ROOT / "tests" / "fixtures" / "morph-rules-cards.json"
WARBREAK_ORACLE_ID = "40e5c7fe-4d7a-41c0-8b90-ea0b46a01c9d"


def _warbreak_descriptor(capabilities, record):
    ir = compile_oracle_card(
        record,
        capability_registry=capabilities,
        capability_profile="commander_review",
    )
    node = next(n for n in ir.faces[0].nodes if "morph" in n.mechanics)
    assert node.lowerable and not node.exact
    assert node.template_id == "morph-variable-x-face-down-special-action-v1"
    assert node.capability_dependencies == (VARIABLE_X_MORPH_CAPABILITY_ID,)
    descriptor = node.handlers[0]
    assert descriptor["handler_id"] == VARIABLE_X_MORPH_HANDLER_ID
    return descriptor


@contextmanager
def _inject_variable_x_morph_program(engine, record, descriptor, *, inject_program: bool = True):
    """Inject only the trusted runtime program for Warbreak Trumpeter.

    Leaves compiled_morph, casting.proposal, casting.commit,
    zone_object_state, and morph_actions completely unmocked.
    """
    program = SimpleNamespace(handlers=(descriptor,))
    orig_runtime_programs = engine.semantics.runtime_handler_programs_for_oracle
    orig_trusted = engine.semantic_program_is_current_trusted
    orig_card_record = engine.card_record
    orig_by_oracle_id = engine.card_db.by_oracle_id
    orig_require_oracle_id = engine.card_db.require_oracle_id

    def fake_runtime_programs(oid, active_zone=None, event=None):
        if inject_program and oid == record.oracle_id and event == "morph.action" and active_zone == "all":
            return (program,)
        return orig_runtime_programs(oid, active_zone=active_zone, event=event)

    def fake_trusted(prog):
        if prog is program:
            return True
        return orig_trusted(prog)

    def fake_card_record(card):
        if isinstance(card, str):
            resolved = engine.state.cards.get(card)
            if resolved is not None and resolved.oracle_id == record.oracle_id:
                return record
            return orig_card_record(card)
        if getattr(card, "oracle_id", None) == record.oracle_id:
            return record
        return orig_card_record(card)

    with mock.patch.object(
        engine, "card_record", side_effect=fake_card_record
    ), mock.patch.object(
        engine.card_db,
        "by_oracle_id",
        side_effect=lambda oid: record if oid == record.oracle_id else orig_by_oracle_id(oid),
    ), mock.patch.object(
        engine.card_db,
        "require_oracle_id",
        side_effect=lambda oid: record if oid == record.oracle_id else orig_require_oracle_id(oid),
    ), mock.patch.object(
        engine.semantics,
        "runtime_handler_programs_for_oracle",
        side_effect=fake_runtime_programs,
    ), mock.patch.object(
        engine,
        "semantic_program_is_current_trusted",
        side_effect=fake_trusted,
    ), mock.patch(
        "quorune.compiled_morph.program_has_complete_card_program_admission",
        return_value=True,
    ):
        yield program


def _add_fixture_card(engine, fixture_db, *, seat: str, name: str, zone: str, ref: str) -> CardInstance:
    record = fixture_db.lookup(name)
    state = engine.state
    timestamp = max(state.timestamp_sequence, state.event_sequence) + 1
    state.timestamp_sequence = timestamp
    card = CardInstance(
        object_id=f"fixture:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=timestamp,
        acquired_control_turn_count=-1,
        known_to=[seat] if zone in {"hand", "library"} else list(engine.seats),
        revealed_to=[] if zone in {"hand", "library"} else list(engine.seats),
    )
    state.cards[card.object_id] = card
    state.players[seat].zones[zone].append(card.object_id)
    return card


def _prepare_main_phase_priority(session, seat: str = "A") -> None:
    engine = session.engine
    state = engine.state
    state.active_player = seat
    state.started = True
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    state.priority_passes = []
    state.pending_decision = None
    state.priority_player = None
    engine.permissions.invalidate_current()
    engine._grant_priority(seat)


def _clear_pending_decision(engine) -> None:
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None


def _resolve_top_with_passes(session, card) -> None:
    engine = session.engine
    engine.state.priority_passes = []
    engine._grant_priority(engine.state.active_player)
    engine.pump()
    for _ in range(12):
        if card.zone != "stack":
            return
        principals = session.pending_principals()
        assert principals, f"No pending principal while resolving {card.ref}"
        result = session.act(principals[0], {"action_id": "pass"})
        assert result.ok, f"pass failed for {principals[0]}: {result.summary}"
    raise AssertionError(f"Card {card.ref} did not resolve onto battlefield; zone={card.zone}")


class RulesB14w9Morph70237Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()
        cls.temporary = tempfile.TemporaryDirectory()
        db_path = Path(cls.temporary.name) / "b14w9-morph.sqlite3"
        build_fixture_database([FIXTURE_PATH], db_path)
        cls.fixture_db = CardDatabase(db_path)
        cls.warbreak_record = cls.fixture_db.by_oracle_id(WARBREAK_ORACLE_ID)
        cls.warbreak_descriptor = _warbreak_descriptor(cls.capabilities, cls.warbreak_record)
        cls.warbreak_spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fixture_db.close()
        cls.temporary.cleanup()

    def test_b14w9_warbreak_cast_face_down_resolve_turn_up_privacy_and_checkpoint(self):
        """CR 702.37a/c/e/f, 708.5, 400.7 — Full live cast for {3}, resolve, turn up with X=2, checkpoint round-trip."""
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=140901, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            _prepare_main_phase_priority(session, seat="A")

            card = _add_fixture_card(
                engine,
                self.fixture_db,
                seat="A",
                name="Warbreak Trumpeter",
                zone="hand",
                ref="b14w9-wt-full",
            )
            # Mana for face-down cast {3} plus turn-up X=2 cost {4}{R}.
            state.players["A"].mana_pool.update({"C": 7, "R": 1})

            dispatched: list[tuple[str, dict, int | None]] = []
            orig_dispatch = engine._dispatch_semantic_event

            def spy_dispatch(event, context, **kwargs):
                if event == TURN_FACE_UP_EVENT:
                    dispatched.append((event, dict(context), current_morph_turn_up_x(card)))
                return orig_dispatch(event, context, **kwargs)

            with _inject_variable_x_morph_program(engine, self.warbreak_record, self.warbreak_descriptor), \
                    mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
                # 1. Cast offer advertises face-down Morph cast for {3}.
                offer_res = build_cast_offer(
                    engine, "A", card, cast_method=MORPH_CAST_METHOD
                )
                self.assertEqual("payable", offer_res.status)
                self.assertIsNotNone(offer_res.offer)
                self.assertEqual("{3}", offer_res.offer.to_dict()["cost"])
                self.assertEqual(MORPH_CAST_METHOD, offer_res.offer.to_dict()["cast_method"])

                # 2. Proposal carries schema-4 variable-X descriptor.
                proposal = build_cast_proposal(
                    engine,
                    CastProposalRequest(
                        actor="A",
                        card_ref=card.ref,
                        zones=("hand",),
                        cast_method=MORPH_CAST_METHOD,
                    ),
                )
                proposal_details = thaw_json(proposal.details)
                self.assertEqual(4, proposal_details["morph"]["schema_version"])
                self.assertEqual(2, proposal_details["morph"]["x_symbols"])

                # 3. Live commit_cast marks card face down via real zone_object_state.py:667.
                commit_cast(engine, proposal, {})
                self.assertEqual("stack", card.zone)
                self.assertTrue(card.face_down)
                self.assertEqual(4, state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(1, state.players["A"].mana_pool.get("R", 0))

                # 4. Stack item validates through real current_face_down_spell_is_trusted.
                stack_item = state.stack[-1]
                self.assertEqual("builtin:morph-face-down", stack_item.semantic_key)
                self.assertTrue(current_face_down_spell_is_trusted(engine, stack_item, card))

                # 5. Stack privacy (CR 708.5): opponent sees anonymous 2/2, owner sees card name.
                effective_stack = engine._effective_card_data(card)
                self.assertEqual("", effective_stack["name"])
                self.assertEqual("", effective_stack["mana_cost"])
                self.assertEqual(0, effective_stack["mana_value"])
                self.assertEqual("Creature", effective_stack["type_line"])
                self.assertEqual("2", effective_stack["power"])
                self.assertEqual("2", effective_stack["toughness"])
                self.assertEqual([], effective_stack["keywords"])

                opp_stack = json.dumps(session.packet("pilot:B", full=True), sort_keys=True)
                own_stack = json.dumps(session.packet("pilot:A", full=True)["state"], sort_keys=True)
                self.assertNotIn("Warbreak Trumpeter", opp_stack)
                self.assertIn("Face-down spell", opp_stack)
                self.assertIn("Warbreak Trumpeter", own_stack)

                # 6. Resolve face-down spell onto the battlefield.
                _resolve_top_with_passes(session, card)
                _clear_pending_decision(engine)
                self.assertEqual("battlefield", card.zone)
                self.assertTrue(card.face_down)
                self.assertEqual("morph", public_face_down_status(card)[0])
                opp_bf = json.dumps(session.packet("pilot:B", full=True), sort_keys=True)
                self.assertNotIn("Warbreak Trumpeter", opp_bf)

                # 7. Turn-face-up requires explicit X; max_x=2 enumerates X=0,1,2.
                self.assertIsNone(build_turn_face_up_offer(engine, "A", card))
                self.assertEqual((), build_turn_face_up_offers(engine, "A", card))
                offers = build_turn_face_up_offers(engine, "A", card, max_x=2)
                self.assertEqual([0, 1, 2], [o.to_dict()["x"] for o in offers])
                self.assertEqual(
                    [0, 2, 4],
                    [o.to_dict()["requirements"]["GENERIC"] for o in offers],
                )

                offer_x2 = build_turn_face_up_offer(engine, "A", card, announced_x=2)
                self.assertIsNotNone(offer_x2)
                before_ts = card.zone_timestamp
                before_lid = card.logical_object_id

                # Missing X and tampered X fail closed without modifying state.
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(engine, seat="A", response={"card": card.ref})
                with self.assertRaises(GameRuleError):
                    commit_turn_face_up(
                        engine,
                        seat="A",
                        response={
                            "card": card.ref,
                            "x": 1,
                            "expiry_revision": offer_x2.expiry_revision,
                            "proposal_fingerprint": offer_x2.fingerprint,
                        },
                    )
                self.assertTrue(card.face_down)
                self.assertIsNone(current_morph_turn_up_x(card))

                # Valid turn-up with X=2 pays {4}{R} stacklessly and binds X.
                commit_turn_face_up(
                    engine,
                    seat="A",
                    response={
                        "card": card.ref,
                        "x": 2,
                        "expiry_revision": offer_x2.expiry_revision,
                        "proposal_fingerprint": offer_x2.fingerprint,
                    },
                )
                self.assertFalse(card.face_down)
                self.assertEqual([], list(state.stack))
                self.assertEqual("A", state.priority_player)
                self.assertEqual(before_lid, card.logical_object_id)
                self.assertGreater(card.zone_timestamp, before_ts)
                self.assertEqual(0, state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(0, state.players["A"].mana_pool.get("R", 0))
                self.assertEqual(2, current_morph_turn_up_x(card))
                self.assertNotIn(MORPH_FACE_DOWN_ANNOTATION, card.annotations)
                self.assertNotIn(MORPH_METHOD_ANNOTATION, card.annotations)
                self.assertEqual(1, len(dispatched))
                self.assertEqual(2, dispatched[0][1][TURN_UP_ANNOUNCED_X_FIELD])
                self.assertEqual(2, dispatched[0][2])

                # Public visibility restored after turn-up.
                opp_after = json.dumps(session.packet("pilot:B", full=True)["state"], sort_keys=True)
                self.assertIn("Warbreak Trumpeter", opp_after)

                # Turn-up log records announced_x=2.
                turn_logs = [
                    ev for ev in state.events
                    if ev.code == "permanent.turn_face_up"
                    and ev.details.get("object") == card.ref
                ]
                self.assertEqual(1, len(turn_logs))
                self.assertEqual(2, turn_logs[0].details[TURN_UP_ANNOUNCED_X_FIELD])
                self.assertEqual(MORPH_CAST_METHOD, turn_logs[0].details["method"])

                # 8. Checkpoint round-trip preserves exact state hash and bound X.
                expected_hash = authoritative_state_hash(state)
                envelope = checkpoint_envelope(state)
                restored_payload = json.loads(json.dumps(envelope))
                self.assertEqual(expected_hash, authoritative_state_hash(restored_payload["state"]))
                restored_state = GameState.from_dict(restored_payload["state"])
                self.assertEqual(expected_hash, authoritative_state_hash(restored_state))
                restored_card = restored_state.cards[card.object_id]
                self.assertEqual(2, current_morph_turn_up_x(restored_card))

                # 9. CR 400.7 — Leaving battlefield drops bound X annotation.
                ZoneTransitionOwner(engine).move_card(card.object_id, "graveyard", reason="b14w9_zone_reset")
                self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)
                self.assertIsNone(current_morph_turn_up_x(card))
        finally:
            db.close()

    def test_b14w9_stale_variable_x_contract_and_negative_gates_fail_closed(self):
        """CR 702.37c/d/e/f — Stale descriptor on commit, missing admission, and copy overrides fail closed."""
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=140902, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            _prepare_main_phase_priority(session, seat="A")

            card = _add_fixture_card(
                engine,
                self.fixture_db,
                seat="A",
                name="Warbreak Trumpeter",
                zone="hand",
                ref="b14w9-wt-neg",
            )
            state.players["A"].mana_pool.update({"C": 3})

            # Without trusted program, face-down cast offer is unavailable (CR 702.37d).
            with _inject_variable_x_morph_program(
                engine, self.warbreak_record, self.warbreak_descriptor, inject_program=False
            ):
                untrusted_offer = build_cast_offer(engine, "A", card, cast_method=MORPH_CAST_METHOD)
                self.assertIsNone(untrusted_offer.offer)
                self.assertEqual("morph_contract_unavailable", untrusted_offer.reason)

            # With trusted program, build proposal then swap descriptor before commit -> rollback.
            with _inject_variable_x_morph_program(engine, self.warbreak_record, self.warbreak_descriptor):
                proposal = build_cast_proposal(
                    engine,
                    CastProposalRequest(
                        actor="A",
                        card_ref=card.ref,
                        zones=("hand",),
                        cast_method=MORPH_CAST_METHOD,
                    ),
                )
            alt_descriptor = face_down_method_handler_descriptor(
                VariableXFaceDownMethodSpec.from_cost("{X}{R}", method=MORPH_CAST_METHOD)
            )
            with _inject_variable_x_morph_program(engine, self.warbreak_record, alt_descriptor):
                with self.assertRaises(CastProposalError) as ctx:
                    commit_cast(engine, proposal, {})
                self.assertEqual("stale_morph_contract", ctx.exception.reason)
            self.assertEqual("hand", card.zone)
            self.assertFalse(card.face_down)
            self.assertEqual(3, state.players["A"].mana_pool.get("C", 0))

            # Copy override blocks compiled_morph lookup on printed query boundary.
            with _inject_variable_x_morph_program(engine, self.warbreak_record, self.warbreak_descriptor):
                self.assertEqual(self.warbreak_spec, compiled_fixed_mana_morph_spec(engine, card))
                card.annotations["copy_overrides"] = {"oracle_id": "other-oid"}
                self.assertIsNone(
                    compiled_fixed_mana_face_down_method_spec(
                        engine, card, method=MORPH_CAST_METHOD, use_copiable_source=False
                    )
                )
                card.annotations.pop("copy_overrides", None)
        finally:
            db.close()

    def test_b14w9_manifested_warbreak_offers_manifest_and_variable_x_morph_paths(self):
        """CR 702.37e/f, 701.40b — Manifested Warbreak Trumpeter offers manifest cost and morph {X}{X}{R}."""
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=140903, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            _prepare_main_phase_priority(session, seat="A")

            card = _add_fixture_card(
                engine,
                self.fixture_db,
                seat="A",
                name="Warbreak Trumpeter",
                zone="battlefield",
                ref="b14w9-wt-man",
            )
            state.timestamp_sequence = max(state.timestamp_sequence, card.zone_timestamp)
            mark_card_manifested(card, controller="A", cloaked=False)
            state.players["A"].mana_pool.update({"R": 1, "C": 2})

            with _inject_variable_x_morph_program(engine, self.warbreak_record, self.warbreak_descriptor):
                # Without max_x: variable-X morph omits offers until max_x is supplied;
                # manifest cost also stays fail-closed until full card-program capability readiness.
                self.assertEqual((), build_turn_face_up_offers(engine, "A", card))

                # With max_x=2: offers affordable morph X=0 ({R}) and X=1 ({2}{R});
                # X=2 ({4}{R}) is unaffordable with only {2}{R}.
                all_offers = build_turn_face_up_offers(engine, "A", card, max_x=2)
                methods_and_x = [
                    (o.to_dict()["method"], o.to_dict().get("x"))
                    for o in all_offers
                ]
                self.assertEqual(
                    [("morph", 0), ("morph", 1)],
                    methods_and_x,
                )

                # With a ready manifest spec, both manifest ({R}) and morph variable-X are offered together.
                from quorune.manifest import ManifestTurnUpSpec
                fake_manifest = ManifestTurnUpSpec(
                    "{R}", {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}, "manifest", (), "{R}"
                )
                with mock.patch("quorune.manifest.manifest_turn_up_spec", return_value=fake_manifest):
                    both_offers = build_turn_face_up_offers(engine, "A", card, max_x=2)
                    self.assertEqual(
                        [("manifest", None), ("morph", 0), ("morph", 1)],
                        [(o.to_dict()["method"], o.to_dict().get("x")) for o in both_offers],
                    )

                # Turn up via morph X=1 -> pays {2}{R}, binds X=1.
                offer_x1 = build_turn_face_up_offer(
                    engine, "A", card, method=MORPH_CAST_METHOD, announced_x=1
                )
                self.assertIsNotNone(offer_x1)
                commit_turn_face_up(
                    engine,
                    seat="A",
                    response={
                        "card": card.ref,
                        "method": MORPH_CAST_METHOD,
                        "x": 1,
                        "expiry_revision": offer_x1.expiry_revision,
                        "proposal_fingerprint": offer_x1.fingerprint,
                    },
                )
                self.assertFalse(card.face_down)
                self.assertEqual(0, state.players["A"].mana_pool.get("R", 0))
                self.assertEqual(0, state.players["A"].mana_pool.get("C", 0))
                self.assertEqual(1, current_morph_turn_up_x(card))
        finally:
            db.close()

    def test_b14w9_variable_x_megamorph_and_disguise_cast_and_turn_up_round_trip(self):
        """CR 702.37b/f, 702.168d/e — Schema-4 Megamorph & Disguise cast commit and turn-up X binding."""
        db, mishra, zimone = load_assets()
        try:
            for method, cost, mana_needed in (
                (MEGAMORPH_CAST_METHOD, "{X}{G}", {"C": 4, "G": 1}),
                (DISGUISE_CAST_METHOD, "{X}{U}", {"C": 4, "U": 1}),
            ):
                with self.subTest(method=method):
                    session = make_session(db, mishra, zimone, players=2, seed=140904, auto_pass_empty=False)
                    keep_all(session)
                    engine = session.engine
                    state = engine.state
                    _prepare_main_phase_priority(session, seat="A")

                    spec = VariableXFaceDownMethodSpec.from_cost(cost, method=method)
                    descriptor = face_down_method_handler_descriptor(spec)
                    record = dc_replace(
                        self.warbreak_record,
                        keywords=(method.title(),),
                        oracle_text=f"{method.title()} {cost}",
                    )
                    card = _add_fixture_card(
                        engine,
                        self.fixture_db,
                        seat="A",
                        name="Warbreak Trumpeter",
                        zone="hand",
                        ref=f"b14w9-{method}",
                    )
                    state.players["A"].mana_pool.update(mana_needed)
                    program = SimpleNamespace(handlers=(descriptor,))
                    event_name = f"{method}.action"
                    orig_rt = engine.semantics.runtime_handler_programs_for_oracle
                    orig_tr = engine.semantic_program_is_current_trusted
                    orig_cr = engine.card_record
                    orig_by = engine.card_db.by_oracle_id
                    orig_req = engine.card_db.require_oracle_id

                    def fake_cr(target):
                        if isinstance(target, str):
                            resolved = engine.state.cards.get(target)
                            if resolved is not None and resolved.oracle_id == record.oracle_id:
                                return record
                            return orig_cr(target)
                        if getattr(target, "oracle_id", None) == record.oracle_id:
                            return record
                        return orig_cr(target)

                    with mock.patch.object(
                        engine, "card_record", side_effect=fake_cr,
                    ), mock.patch.object(
                        engine.card_db, "by_oracle_id",
                        side_effect=lambda oid: record if oid == record.oracle_id else orig_by(oid),
                    ), mock.patch.object(
                        engine.card_db, "require_oracle_id",
                        side_effect=lambda oid: record if oid == record.oracle_id else orig_req(oid),
                    ), mock.patch.object(
                        engine.semantics, "runtime_handler_programs_for_oracle",
                        side_effect=lambda oid, active_zone=None, event=None: (
                            (program,) if oid == record.oracle_id and event == event_name and active_zone == "all"
                            else orig_rt(oid, active_zone=active_zone, event=event)
                        ),
                    ), mock.patch.object(
                        engine, "semantic_program_is_current_trusted",
                        side_effect=lambda prog: True if prog is program else orig_tr(prog),
                    ), mock.patch(
                        "quorune.compiled_morph.program_has_complete_card_program_admission",
                        return_value=True,
                    ):
                        proposal = build_cast_proposal(
                            engine,
                            CastProposalRequest(
                                actor="A",
                                card_ref=card.ref,
                                zones=("hand",),
                                cast_method=method,
                            ),
                        )
                        commit_cast(engine, proposal, {})
                        self.assertEqual("stack", card.zone)
                        self.assertTrue(card.face_down)
                        self.assertTrue(current_face_down_spell_is_trusted(engine, state.stack[-1], card))

                        _resolve_top_with_passes(session, card)
                        _clear_pending_decision(engine)
                        self.assertEqual("battlefield", card.zone)
                        self.assertEqual(method, public_face_down_status(card)[0])

                        offer = build_turn_face_up_offer(
                            engine, "A", card, method=method, announced_x=1
                        )
                        self.assertIsNotNone(offer)
                        commit_turn_face_up(
                            engine,
                            seat="A",
                            response={
                                "card": card.ref,
                                "method": method,
                                "x": 1,
                                "expiry_revision": offer.expiry_revision,
                                "proposal_fingerprint": offer.fingerprint,
                            },
                        )
                        self.assertFalse(card.face_down)
                        self.assertEqual(1, current_morph_turn_up_x(card))
                        if method == MEGAMORPH_CAST_METHOD:
                            self.assertEqual(1, card.counters.get("+1/+1", 0))
                        else:
                            self.assertEqual(0, card.counters.get("+1/+1", 0))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
