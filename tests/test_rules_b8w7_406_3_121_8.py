"""Rules B8-w7 end-to-end tests: CR 121.8 leftovers, CR 406.3a, and CR 406.3b."""

from __future__ import annotations

from dataclasses import replace
import json
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session
from quorune import CommanderEngine, CommanderSession, GameConfig
from quorune.drawing.miracle_model import MIRACLE_TRIGGER_EVENT
from quorune.model import GameState
from quorune.morph import FixedManaMorphSpec, MORPH_CAST_METHOD
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash
from quorune.rules.action_proposals import freeze_json, thaw_json
from quorune.rules.casting.commit import (
    FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD,
    PROCESS_DRAW_HOLD_ANNOTATION,
    _revalidate_cast_contracts,
    _revalidate_face_down_exile_quality,
    commit_cast,
    hold_drawn_card_for_active_process,
    process_draw_hold_scope,
    queue_deferred_process_draw_event,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.casting_additional_costs import (
    FixedZoneChangeAdditionalCost,
    fixed_zone_change_cost_candidates,
)
from quorune.rules.symbol_mana_value import mana_value_of_cost
from quorune.zone_object_state import mark_library_card_exiled_face_down


def _make_duel(db, mishra, zimone, seed: int) -> CommanderSession:
    session = CommanderSession.create(
        db,
        {"A": zimone, "B": mishra},
        first_player="A",
        seed=seed,
        config=GameConfig(
            seed=seed,
            profile="commander_duel",
            auto_pass_empty_priority=False,
        ),
    )
    keep_all(session)
    session.engine.permissions.invalidate_current()
    session.engine.state.pending_decision = None
    return session


def _fund_mana_cost(pool: dict[str, int], mana_cost: str) -> None:
    tok = ""
    inside = False
    for ch in mana_cost:
        if ch == "{":
            inside = True
            tok = ""
        elif ch == "}":
            inside = False
            up = tok.upper()
            if up.isdigit():
                pool["C"] = pool.get("C", 0) + int(up)
            elif "/" in up:
                pool[up.split("/")[0]] = pool.get(up.split("/")[0], 0) + 1
            elif up in {"W", "U", "B", "R", "G", "C"}:
                pool[up] = pool.get(up, 0) + 1
        elif inside:
            tok += ch


def _prepare_main_phase_creature_cast(engine, seat: str, *, origin: str = "hand"):
    state = engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    player = state.players[seat]
    chosen = None
    for oid in list(player.zones["hand"]) + list(player.zones["library"]):
        card = state.cards[oid]
        rec = engine.card_record(card)
        tline = (rec.type_line or "").casefold()
        if "land" in tline or "creature" not in tline:
            continue
        if not (rec.mana_cost and "{" in rec.mana_cost and "X" not in rec.mana_cost.upper()):
            continue
        progs = engine.semantics.programs_for_oracle(rec.oracle_id)
        if any(getattr(p, "target_schema", None) for p in progs):
            continue
        chosen = card
        break
    assert chosen is not None, "Expected a non-X creature card"
    if chosen.zone != origin:
        engine._remove_from_zone(chosen)
        chosen.zone = origin
        player.zones[origin].append(chosen.object_id)
    rec = engine.card_record(chosen)
    _fund_mana_cost(player.mana_pool, rec.mana_cost)
    return chosen, rec


def _seal_proposal(proposal, *, details_updates=None, option_updates=None):
    details = dict(thaw_json(proposal.details))
    details.pop("announcement_fingerprint", None)
    if option_updates:
        selected = dict(details["selected_cost_option"])
        selected.update(option_updates)
        details["selected_cost_option"] = selected
    if details_updates:
        details.update(details_updates)
    unsealed = replace(proposal, details=freeze_json(details))
    details["announcement_fingerprint"] = unsealed.fingerprint
    return replace(unsealed, details=freeze_json(details))


def _roundtrip_engine(db, engine: CommanderEngine) -> CommanderEngine:
    payload = json.loads(json.dumps(engine.state.to_dict()))
    restored_state = GameState.from_dict(payload)
    restored = CommanderEngine(db, restored_state, engine.semantics)
    restored.permissions.reissue_pending()
    return restored


def _build_exile_cast_proposal(engine, seat: str, card, *, face_down_constraint=None, during_resolution: bool = True):
    # Temporarily compute a real sealed proposal as if casting from exile (with
    # card temporarily readable by proposal builder, then re-hidden by caller).
    was_fd = card.face_down
    card.face_down = False
    try:
        with mock.patch.object(engine, "_compiled_zone_cast_permission", return_value=True):
            proposal = build_cast_proposal(
                engine,
                CastProposalRequest(
                    actor=seat,
                    card_ref=card.ref,
                    zones=("exile",),
                    authorized_from_zone="exile" if during_resolution else None,
                    during_resolution=during_resolution,
                ),
            )
    finally:
        card.face_down = was_fd
    if face_down_constraint is not None:
        proposal = _seal_proposal(
            proposal,
            option_updates={FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD: face_down_constraint},
        )
    return proposal


class RulesB8W7Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_b8w7_121_8_deferred_source_reveal_and_miracle_events_redispatch_on_completion(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870101)
        engine = session.engine
        card_a = engine.state.cards[engine.state.players["A"].zones["hand"][0]]
        card_b = engine.state.cards[engine.state.players["A"].zones["hand"][1]]

        dispatched: list[tuple[str, dict]] = []
        orig_dispatch = engine._dispatch_semantic_event

        def spy_dispatch(event, context, **kwargs):
            dispatched.append((event, dict(context)))
            return orig_dispatch(event, context, **kwargs)

        src_ctx = {"player": "A", "object": card_a.ref, "source": "P1", "reason": "test"}
        mir_ctx = {"card": card_b.ref, "player": "A", "marker": "miracle"}

        with mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
            with process_draw_hold_scope(engine, process_kind="cast", process_id="cast:b8w7-1"):
                hold_a = hold_drawn_card_for_active_process(
                    engine,
                    "A",
                    card_a,
                    reveal_requested=True,
                    deferred_semantic_events=[("card.draw.revealed_by_source", src_ctx)],
                )
                hold_b = hold_drawn_card_for_active_process(
                    engine,
                    "A",
                    card_b,
                    reveal_requested=True,
                )
                self.assertIsNotNone(hold_a)
                self.assertIsNotNone(hold_b)
                # Mutating caller dict must not alias the queued payload.
                src_ctx["reason"] = "mutated"
                self.assertTrue(
                    queue_deferred_process_draw_event(hold_b, MIRACLE_TRIGGER_EVENT, mir_ctx)
                )
                mir_ctx["marker"] = "mutated"
                # Must NOT dispatch before process completes.
                self.assertEqual([], dispatched)
                self.assertTrue(card_a.face_down)
                self.assertTrue(card_b.face_down)

        self.assertEqual(
            [
                ("card.draw.revealed_by_source", {"player": "A", "object": card_a.ref, "source": "P1", "reason": "test"}),
                (MIRACLE_TRIGGER_EVENT.removesuffix(".self"), {"card": card_b.ref, "player": "A", "marker": "miracle"}),
            ],
            dispatched,
        )
        self.assertFalse(card_a.face_down)
        self.assertFalse(card_b.face_down)
        self.assertEqual(["A", "B"], card_a.revealed_to)
        # Both holds set reveal_requested=True, so releasing them on scope
        # completion discloses both cards without clobbering revealed_to
        # (matching test_rules_b8w6_121_8_close.py:437 and test_miracle_model.py).
        self.assertEqual(["A", "B"], card_b.revealed_to)

    def test_b8w7_121_8_deferred_semantic_events_suppressed_on_reversal_and_incarnation_change(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870102)
        engine = session.engine
        card_rev = engine.state.cards[engine.state.players["A"].zones["hand"][0]]
        dispatched: list[tuple[str, dict]] = []

        with mock.patch.object(
            engine,
            "_dispatch_semantic_event",
            side_effect=lambda ev, ctx, **kw: dispatched.append((ev, dict(ctx))),
        ):
            with self.assertRaises(RuntimeError):
                with process_draw_hold_scope(engine, process_kind="cast", process_id="cast:b8w7-rev"):
                    hold = hold_drawn_card_for_active_process(
                        engine,
                        "A",
                        card_rev,
                        reveal_requested=True,
                        deferred_semantic_events=[
                            ("card.draw.revealed_by_source", {"player": "A", "object": card_rev.ref}),
                            (MIRACLE_TRIGGER_EVENT, {"card": card_rev.ref, "player": "A"}),
                        ],
                    )
                    self.assertIsNotNone(hold)
                    raise RuntimeError("reversed")
        self.assertEqual([], dispatched)
        self.assertEqual([], card_rev.revealed_to)
        self.assertFalse(card_rev.face_down)

        # Incarnation change during payment suppresses stale deferred dispatch on completion.
        card_stale = engine.state.cards[engine.state.players["A"].zones["hand"][1]]
        with mock.patch.object(
            engine,
            "_dispatch_semantic_event",
            side_effect=lambda ev, ctx, **kw: dispatched.append((ev, dict(ctx))),
        ):
            with process_draw_hold_scope(engine, process_kind="cast", process_id="cast:b8w7-stale"):
                hold_drawn_card_for_active_process(
                    engine,
                    "A",
                    card_stale,
                    reveal_requested=True,
                    deferred_semantic_events=[
                        ("card.draw.revealed_by_source", {"player": "A", "object": card_stale.ref}),
                    ],
                )
                engine.move_card(card_stale.object_id, "graveyard", log=False)
        self.assertEqual([], dispatched)

    def test_b8w7_121_8_queue_deferred_process_draw_event_roundtrip_and_guards(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870103)
        engine = session.engine
        card = engine.state.cards[engine.state.players["A"].zones["hand"][0]]

        with process_draw_hold_scope(engine, process_kind="cast", process_id="cast:b8w7-guards"):
            # Deferred event without reveal_requested must fail closed.
            with self.assertRaises(ValueError):
                hold_drawn_card_for_active_process(
                    engine,
                    "A",
                    card,
                    reveal_requested=False,
                    deferred_semantic_events=[("card.draw.revealed_by_source", {"player": "A"})],
                )
            # Unsupported semantic event name must fail closed.
            with self.assertRaises(ValueError):
                hold_drawn_card_for_active_process(
                    engine,
                    "A",
                    card,
                    reveal_requested=True,
                    deferred_semantic_events=[("arbitrary.event", {"player": "A"})],
                )
            hold = hold_drawn_card_for_active_process(engine, "A", card, reveal_requested=False)
            self.assertIsNotNone(hold)
            with self.assertRaises(ValueError):
                queue_deferred_process_draw_event(hold, "card.draw.revealed_by_source", {"player": "A"})

        # Outside scope, queueing returns False cleanly.
        self.assertFalse(
            queue_deferred_process_draw_event(hold, "card.draw.revealed_by_source", {"player": "A"})
        )

    def test_b8w7_121_8_fixed_zone_change_candidates_filter_held_cards_for_characteristic_costs(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870104)
        engine = session.engine
        hand_ids = list(engine.state.players["A"].zones["hand"])
        self.assertGreaterEqual(len(hand_ids), 2)
        held_card = engine.state.cards[hand_ids[0]]

        any_type_cost = FixedZoneChangeAdditionalCost(
            operation="discard_one",
            choice_field="discard_cards",
            predicate=ObjectQuerySpec(
                zones=("hand",),
                owner="$actor",
                known_to_actor=True,
                types_any=("creature", "land", "instant", "sorcery", "artifact", "enchantment", "planeswalker", "battle"),
            ),
        )
        plain_cost = FixedZoneChangeAdditionalCost(
            operation="discard_one",
            choice_field="discard_cards",
            predicate=ObjectQuerySpec(
                zones=("hand",),
                owner="$actor",
                known_to_actor=True,
            ),
        )

        # Before holding: eligible for both.
        self.assertIn(held_card.ref, fixed_zone_change_cost_candidates(engine, actor="A", cost=any_type_cost))
        self.assertIn(held_card.ref, fixed_zone_change_cost_candidates(engine, actor="A", cost=plain_cost))

        with process_draw_hold_scope(engine, process_kind="cast", process_id="cast:b8w7-cand"):
            hold_drawn_card_for_active_process(engine, "A", held_card, reveal_requested=False)
            self.assertIn(PROCESS_DRAW_HOLD_ANNOTATION, held_card.annotations)
            # Excluded from characteristic-requiring candidate offer.
            self.assertNotIn(
                held_card.ref,
                fixed_zone_change_cost_candidates(engine, actor="A", cost=any_type_cost),
            )
            # Still eligible for unrestricted plain discard.
            self.assertIn(
                held_card.ref,
                fixed_zone_change_cost_candidates(engine, actor="A", cost=plain_cost),
            )

        # After hold release: eligible for characteristic cost again.
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, held_card.annotations)
        self.assertIn(held_card.ref, fixed_zone_change_cost_candidates(engine, actor="A", cost=any_type_cost))

    def test_b8w7_406_3b_authorized_cast_validates_resulting_spell_and_replays(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870201)
        engine = session.engine
        card, rec = _prepare_main_phase_creature_cast(engine, "A", origin="exile")
        mv_raw = mana_value_of_cost(rec.mana_cost or "", x_value=0)
        mv = int(mv_raw) if float(mv_raw).is_integer() else mv_raw
        mark_library_card_exiled_face_down(card, viewer="A")
        self.assertTrue(card.face_down)

        constraint = {
            "required_types_any": ["creature"],
            "min_mana_value": mv,
            "max_mana_value": mv,
        }
        proposal = _build_exile_cast_proposal(
            engine, "A", card, face_down_constraint=constraint, during_resolution=True
        )
        replay_engine = _roundtrip_engine(self.db, engine)

        commit_cast(engine, proposal, {})
        commit_cast(replay_engine, proposal, {})

        self.assertEqual("stack", card.zone)
        self.assertFalse(card.face_down)
        self.assertEqual(1, len(engine.state.stack))
        self.assertEqual(
            constraint,
            engine.state.stack[0].context[FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD],
        )
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(replay_engine.state),
        )

    def test_b8w7_406_3b_unauthorized_and_mismatched_quality_fail_closed_without_leak(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870202)
        engine = session.engine
        card, rec = _prepare_main_phase_creature_cast(engine, "A", origin="exile")
        mv_raw = mana_value_of_cost(rec.mana_cost or "", x_value=0)
        mv = int(mv_raw) if float(mv_raw).is_integer() else mv_raw
        mark_library_card_exiled_face_down(card, viewer="A")

        # 1) Authorized viewer A, wrong type -> rejected before reveal, no face-up leak.
        bad_type_prop = _build_exile_cast_proposal(
            engine,
            "A",
            card,
            face_down_constraint={"required_types_any": ["instant"]},
            during_resolution=True,
        )
        with self.assertRaises(CastProposalError) as ctx_type:
            commit_cast(engine, bad_type_prop, {})
        self.assertEqual("face_down_exile_type_mismatch", ctx_type.exception.reason)
        self.assertNotIn(card.printed_name, str(ctx_type.exception))
        self.assertTrue(card.face_down)
        self.assertEqual("exile", card.zone)

        # 2) Authorized viewer A, mana value below minimum -> rejected before reveal.
        bad_mv_prop = _build_exile_cast_proposal(
            engine,
            "A",
            card,
            face_down_constraint={"min_mana_value": mv + 1},
            during_resolution=True,
        )
        with self.assertRaises(CastProposalError) as ctx_mv:
            commit_cast(engine, bad_mv_prop, {})
        self.assertEqual("face_down_exile_mana_value_below_minimum", ctx_mv.exception.reason)
        self.assertTrue(card.face_down)

        # 3) Unauthorized viewer B -> rejected without reading front-face characteristics.
        details_b = dict(thaw_json(bad_type_prop.details))
        details_b.pop("announcement_fingerprint", None)
        selected_b = dict(details_b["selected_cost_option"])
        selected_b[FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD] = {
            "required_types_any": ["creature"],
            "max_mana_value": mv,
        }
        details_b["selected_cost_option"] = selected_b
        prop_b = replace(bad_type_prop, seat="B", details=freeze_json(details_b))
        with mock.patch.object(
            engine,
            "_effective_card_data",
            side_effect=AssertionError("unauthorized viewer must not probe characteristics"),
        ):
            with self.assertRaises(CastProposalError) as ctx_b:
                _revalidate_face_down_exile_quality(engine, prop_b, card, details_b, selected_b)
        self.assertEqual("face_down_exile_unauthorized_viewer", ctx_b.exception.reason)
        self.assertNotIn(card.printed_name, str(ctx_b.exception))
        self.assertTrue(card.face_down)

        # 4) Malformed constraint (min > max, extra field) fails closed.
        with self.assertRaises(CastProposalError) as ctx_bad:
            _revalidate_face_down_exile_quality(
                engine,
                bad_type_prop,
                card,
                {},
                {FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD: {"min_mana_value": 5, "max_mana_value": 2}},
            )
        self.assertEqual("face_down_exile_quality_malformed", ctx_bad.exception.reason)

    def test_b8w7_406_3b_face_down_morph_cast_checks_resulting_creature_mv_zero(self) -> None:
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870203)
        engine = session.engine
        card, _rec = _prepare_main_phase_creature_cast(engine, "A", origin="exile")
        mark_library_card_exiled_face_down(card, viewer="A")
        morph_spec = FixedManaMorphSpec.from_cost("{2}", method=MORPH_CAST_METHOD)
        base_prop = _build_exile_cast_proposal(engine, "A", card, during_resolution=True)
        details = {
            **thaw_json(base_prop.details),
            "cast_method": MORPH_CAST_METHOD,
            "morph": morph_spec.to_dict(),
        }
        # Resulting face-down spell is a Creature with MV 0: accepts creature + max_mv=0.
        ok = _revalidate_face_down_exile_quality(
            engine,
            base_prop,
            card,
            details,
            {
                FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD: {
                    "required_types_any": ["creature"],
                    "max_mana_value": 0,
                }
            },
        )
        self.assertEqual(
            {"required_types_any": ["creature"], "min_mana_value": None, "max_mana_value": 0},
            ok,
        )
        # Rejects min_mana_value=1 even if the hidden front face costs more.
        with self.assertRaises(CastProposalError) as ctx:
            _revalidate_face_down_exile_quality(
                engine,
                base_prop,
                card,
                details,
                {FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD: {"min_mana_value": 1}},
            )
        self.assertEqual("face_down_exile_mana_value_below_minimum", ctx.exception.reason)

    def test_b8w7_406_3b_multiplayer_viewer_isolation_and_projection(self) -> None:
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=870204, auto_pass_empty=False
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        card, _rec = _prepare_main_phase_creature_cast(engine, "A", origin="exile")
        mark_library_card_exiled_face_down(card, viewer="A")

        for opp in ("B", "C", "D"):
            pkt = session.packet(f"pilot:{opp}", full=True)
            dump = json.dumps(pkt)
            self.assertNotIn(card.printed_name, dump)
            opp_exile = pkt["state"]["players"]["A"]["ex"]
            entry = next((row for row in opp_exile if row.get("id") == card.ref), None)
            self.assertEqual({"id": card.ref, "n": "?", "fd": 1}, entry)
            with self.assertRaises(CastProposalError) as ctx:
                _revalidate_face_down_exile_quality(
                    engine,
                    replace(
                        _build_exile_cast_proposal(engine, "A", card, during_resolution=True),
                        seat=opp,
                    ),
                    card,
                    {},
                    {FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD: {"required_types_any": ["creature"]}},
                )
            self.assertEqual("face_down_exile_unauthorized_viewer", ctx.exception.reason)

        # Authorized viewer A sees the card in exile.
        pkt_a = session.packet("pilot:A", full=True)
        self.assertIn(card.ref, json.dumps(pkt_a))

    def test_b8w7_406_3a_pre_announcement_reveal_on_current_and_legacy_paths(self) -> None:
        # 1) Current path (cast_source_placement_version == 1): turns face up before stack placement.
        session = _make_duel(self.db, self.mishra, self.zimone, seed=870301)
        engine = session.engine
        card, _rec = _prepare_main_phase_creature_cast(engine, "A", origin="exile")
        mark_library_card_exiled_face_down(card, viewer="A")
        proposal = _build_exile_cast_proposal(engine, "A", card, during_resolution=True)
        saw_at_placement: dict[str, object] = {}

        orig_create = engine._pay_for_cost

        def spy_pay(*args, **kwargs):
            saw_at_placement["face_down"] = card.face_down
            saw_at_placement["revealed_to"] = list(card.revealed_to)
            saw_at_placement["zone"] = card.zone
            return orig_create(*args, **kwargs)

        with mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay):
            commit_cast(engine, proposal, {})

        self.assertFalse(saw_at_placement["face_down"])
        self.assertEqual("stack", saw_at_placement["zone"])
        self.assertEqual(["A", "B"], saw_at_placement["revealed_to"])

        # 2) Legacy path (cast_source_placement_version != 1): still turns face up before mana payment.
        session_leg = _make_duel(self.db, self.mishra, self.zimone, seed=870302)
        engine_leg = session_leg.engine
        engine_leg.state.cast_source_placement_version = None
        card_leg, _rec_leg = _prepare_main_phase_creature_cast(engine_leg, "A", origin="exile")
        mark_library_card_exiled_face_down(card_leg, viewer="A")
        prop_leg = _build_exile_cast_proposal(engine_leg, "A", card_leg, during_resolution=True)
        saw_legacy: dict[str, object] = {}
        orig_pay_leg = engine_leg._pay_for_cost

        def spy_pay_leg(*args, **kwargs):
            saw_legacy["face_down"] = card_leg.face_down
            saw_legacy["revealed_to"] = list(card_leg.revealed_to)
            saw_legacy["zone"] = card_leg.zone
            return orig_pay_leg(*args, **kwargs)

        with mock.patch.object(engine_leg, "_pay_for_cost", side_effect=spy_pay_leg):
            commit_cast(engine_leg, prop_leg, {})

        self.assertFalse(saw_legacy["face_down"])
        self.assertEqual("exile", saw_legacy["zone"])
        self.assertEqual(["A", "B"], saw_legacy["revealed_to"])

        # 3) CR 708.4 exception: casting face down from exile MUST NOT reveal via _reveal_cast_source.
        session_fd = _make_duel(self.db, self.mishra, self.zimone, seed=870303)
        engine_fd = session_fd.engine
        card_fd, _rec_fd = _prepare_main_phase_creature_cast(engine_fd, "A", origin="exile")
        mark_library_card_exiled_face_down(card_fd, viewer="A")
        morph_spec = FixedManaMorphSpec.from_cost("{2}", method=MORPH_CAST_METHOD)
        from quorune.rules.casting.commit import _reveal_cast_source

        _reveal_cast_source(
            engine_fd,
            card_fd,
            {"cast_method": MORPH_CAST_METHOD, "morph": morph_spec.to_dict()},
        )
        self.assertTrue(card_fd.face_down)
        self.assertEqual([], card_fd.revealed_to)


if __name__ == "__main__":
    unittest.main()
