"""Rules B8-w5 live verification tests: schema-4 variable-X morph cast commit & CR 121.8 draw holds."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
import unittest
from unittest import mock

from common import keep_all, load_assets
from quorune import CommanderSession, GameConfig
from quorune.abilities import ActivatedAbility
from quorune.drawing.coordinator import PendingProcessDrawHold
from quorune.morph import (
    DISGUISE_CAST_METHOD,
    FixedManaMorphSpec,
    MEGAMORPH_CAST_METHOD,
    MORPH_CAST_METHOD,
    VariableXFaceDownMethodSpec,
)
from quorune.rules.activation.commit import commit_activation
from quorune.rules.activation.model import ActivationProposalRequest
from quorune.rules.activation.proposal import build_activation_proposal
from quorune.rules.casting.commit import (
    PROCESS_DRAW_HOLD_ANNOTATION,
    _face_down_method_spec_from_details,
    _revalidate_cast_contracts,
    active_process_draw_hold,
    can_pay_cost_with_process_draw,
    commit_cast,
    held_draw_characteristics,
    hold_drawn_card_for_active_process,
    is_card_held_face_down_by_process,
    process_draw_hold_scope,
    project_process_draw_for_viewer,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.zone_object_state import ZoneObjectStateError, mark_card_face_down_for_morph
from native_database_fixture import native_database_teardown


def _make_session(db, mishra, zimone, seed: int) -> CommanderSession:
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


def _simple_card_proposal(engine, seat: str):
    """Find a playable non-targeted cheap card in seat's hand, or pick one and put it in hand."""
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
        if rec.mana_cost and "{" in rec.mana_cost and "X" not in rec.mana_cost.upper():
            chosen = card
            break
    assert chosen is not None, "Expected a creature card in deck"
    if chosen.zone != "hand":
        engine._remove_from_zone(chosen)
        chosen.zone = "hand"
        player.zones["hand"].append(chosen.object_id)
    rec = engine.card_record(chosen)
    pool = player.mana_pool
    tok = ""
    inside = False
    for ch in rec.mana_cost:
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
            elif up in "WUBRGC":
                pool[up] = pool.get(up, 0) + 1
        elif inside:
            tok += ch
    proposal = build_cast_proposal(
        engine,
        CastProposalRequest(actor=seat, card_ref=chosen.ref, zones=("hand",)),
    )
    return chosen, proposal


def _sample_activation_setup(engine, seat: str, *, mana_ability: bool = False):
    state = engine.state
    state.active_player = seat
    state.phase = "precombat_main"
    state.step = "main"
    state.stack.clear()
    player = state.players[seat]
    card = None
    for oid in list(player.zones["library"]):
        c = state.cards[oid]
        rec = engine.card_record(c)
        if "land" in (rec.type_line or "").casefold():
            card = c
            break
    assert card is not None, "Expected a land in library"
    engine._remove_from_zone(card)
    card.zone = "battlefield"
    card.controller = seat
    card.tapped = False
    player.zones["battlefield"].append(card.object_id)
    from quorune.fixed_mana_abilities import FixedManaMode

    ability = ActivatedAbility(
        ability_id="b8w5_test_ability",
        line_index=0,
        oracle_line="{T}: Add {C}." if mana_ability else "{T}: Do nothing.",
        cost_text="{T}",
        effect_text="Add {C}." if mana_ability else "Do nothing.",
        zones=("battlefield",),
        mana={},
        tap_source=True,
        mana_ability=mana_ability,
        fixed_mana_outputs=(FixedManaMode(colorless=1),) if mana_ability else (),
        builtin_semantic_key=None if mana_ability else "builtin:b8w5-noop",
    )
    return card, ability


def _build_real_activation_proposal(engine, seat: str, source, ability):
    return build_activation_proposal(
        engine,
        ActivationProposalRequest(
            actor=seat,
            source_ref=source.ref,
            zones=("battlefield",),
            ability_selector=ability.ability_id,
        ),
    )


def _library_card_for_draw(engine, seat: str):
    player = engine.state.players[seat]
    oid = player.zones["library"][-1]
    return engine.state.cards[oid]


class RulesB8W5Schema4MorphCastCommitTests(unittest.TestCase):
    """Schema-4 VariableXFaceDownMethodSpec dispatch in quorune.rules.casting.commit."""

    def test_face_down_method_spec_from_details_dispatches_schema_4_for_all_methods(self):
        cases = (
            (MORPH_CAST_METHOD, "{X}{X}{R}", "morph"),
            (MEGAMORPH_CAST_METHOD, "{X}{G}", "face_down_method"),
            (DISGUISE_CAST_METHOD, "{2}{X}{U}", "face_down_method"),
        )
        for method, cost, field_name in cases:
            with self.subTest(method=method):
                spec = VariableXFaceDownMethodSpec.from_cost(cost, method=method)
                details = {"cast_method": method, field_name: spec.to_dict()}
                decoded = _face_down_method_spec_from_details(details)
                self.assertIsInstance(decoded, VariableXFaceDownMethodSpec)
                self.assertEqual(spec, decoded)
                self.assertEqual(method, decoded.method)

    def test_face_down_method_spec_from_details_rejects_mismatch_and_malformed_schema_4(self):
        morph_spec = VariableXFaceDownMethodSpec.from_cost("{X}{R}", method=MORPH_CAST_METHOD)
        disguise_spec = VariableXFaceDownMethodSpec.from_cost("{X}{U}", method=DISGUISE_CAST_METHOD)

        # Method mismatch between cast_method and descriptor.
        with self.assertRaises(CastProposalError) as ctx:
            _face_down_method_spec_from_details(
                {"cast_method": MORPH_CAST_METHOD, "morph": disguise_spec.to_dict()}
            )
        self.assertEqual("morph_contract_malformed", ctx.exception.reason)

        with self.assertRaises(CastProposalError) as ctx:
            _face_down_method_spec_from_details(
                {"cast_method": DISGUISE_CAST_METHOD, "face_down_method": morph_spec.to_dict()}
            )
        self.assertEqual("face_down_method_contract_malformed", ctx.exception.reason)

        # Malformed schema-4 payload (missing x_symbols / extra field / non-int schema_version).
        bad_missing_x = morph_spec.to_dict()
        bad_missing_x.pop("x_symbols")
        bad_extra = {**morph_spec.to_dict(), "extra": 1}
        bad_float_ver = {**morph_spec.to_dict(), "schema_version": 4.0}
        bad_bool_ver = {**morph_spec.to_dict(), "schema_version": True}
        for payload in (bad_missing_x, bad_extra, bad_float_ver, bad_bool_ver):
            with self.subTest(payload=payload):
                with self.assertRaises(CastProposalError) as ctx:
                    _face_down_method_spec_from_details(
                        {"cast_method": MORPH_CAST_METHOD, "morph": payload}
                    )
                self.assertEqual("morph_contract_malformed", ctx.exception.reason)

    def test_face_down_method_spec_preserves_fixed_mana_schema_1(self):
        spec = FixedManaMorphSpec.from_cost("{2}{R}", method=MORPH_CAST_METHOD)
        decoded = _face_down_method_spec_from_details(
            {"cast_method": MORPH_CAST_METHOD, "morph": spec.to_dict()}
        )
        self.assertIsInstance(decoded, FixedManaMorphSpec)
        self.assertEqual(spec, decoded)
        self.assertIsNone(_face_down_method_spec_from_details({"cast_method": None}))

    def test_revalidate_cast_contracts_accepts_matching_schema_4_and_rejects_stale(self):
        spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}", method=MORPH_CAST_METHOD)
        other = VariableXFaceDownMethodSpec.from_cost("{X}{R}", method=MORPH_CAST_METHOD)
        details = {
            "cast_method": MORPH_CAST_METHOD,
            "morph": spec.to_dict(),
            "selected_cost_option": {"id": "morph", "kind": "alternate"},
        }
        host = SimpleNamespace(
            state=SimpleNamespace(),
            semantics=SimpleNamespace(),
            card_record=lambda _card: SimpleNamespace(
                oracle_id="oid-wt",
                name="Warbreak Trumpeter",
                layout="normal",
                faces=(),
            ),
        )
        proposal = SimpleNamespace(
            seat="A",
            origin="hand",
            face=None,
            type_line="Creature",
            cost_option_id="morph",
            targets=(),
            tap_cost_refs=(),
        )
        card = SimpleNamespace(oracle_id="oid-wt", annotations={})
        record = SimpleNamespace(oracle_id="oid-wt")

        with mock.patch(
            "quorune.rules.casting.commit.compiled_fixed_mana_face_down_method_spec",
            return_value=spec,
        ), mock.patch(
            "quorune.rules.casting.commit._revalidate_fixed_lifecycle_contract"
        ), mock.patch(
            "quorune.rules.casting.commit.validate_flashback_commit"
        ), mock.patch(
            "quorune.rules.casting.commit.validate_kicker_commit"
        ), mock.patch(
            "quorune.rules.casting.commit.validate_multikicker_commit"
        ), mock.patch(
            "quorune.rules.casting.commit.validate_replicate_commit"
        ), mock.patch(
            "quorune.rules.casting.commit.validate_paid_entry_copy_commit"
        ), mock.patch(
            "quorune.rules.casting.commit.conspire_tap_cards", return_value=()
        ), mock.patch(
            "quorune.rules.casting.commit.revalidate_convoke_payment", return_value=None
        ), mock.patch(
            "quorune.rules.casting.commit.revalidate_delve_payment"
        ), mock.patch(
            "quorune.rules.casting.disturb_costs.cast_view_zone_permission", return_value=True
        ), mock.patch(
            "quorune.rules.casting.harmonize_costs.validate_harmonize_cast"
        ), mock.patch(
            "quorune.rules.casting.blitz.validate_granted_blitz_option"
        ), mock.patch(
            "quorune.rules.casting.additional_tap_costs.validate_fixed_tap_payment", return_value=()
        ), mock.patch(
            "quorune.rules.casting.waterbend_costs.validate_cast_waterbend", return_value=()
        ), mock.patch(
            "quorune.rules.casting.target_count_costs.validate_target_count_cost_commit"
        ), mock.patch(
            "quorune.rules.casting.kicked_targets.revalidate_kicked_target_contract"
        ), mock.patch(
            "quorune.rules.casting.target_cardinality.validate_multikicker_target_commit"
        ), mock.patch(
            "quorune.rules.casting.gift_card_costs.validate_gift_commit"
        ), mock.patch(
            "quorune.rules.casting.fixed_text_variant_costs.validate_text_variant_commit"
        ):
            out = _revalidate_cast_contracts(host, proposal, card, record, None, details, {})
            self.assertEqual("morph", out["id"])

        with mock.patch(
            "quorune.rules.casting.commit.compiled_fixed_mana_face_down_method_spec",
            return_value=other,
        ):
            with self.assertRaises(CastProposalError) as ctx:
                _revalidate_cast_contracts(host, proposal, card, record, None, details, {})
            self.assertEqual("stale_morph_contract", ctx.exception.reason)

    def test_zone_object_state_accepts_variable_x_spec(self):
        """Confirm zone_object_state.py:667 now accepts VariableXFaceDownMethodSpec."""
        from quorune.model import CardInstance
        from quorune.morph import morph_face_down_annotation
        from quorune.zone_object_state import MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION

        spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{R}", method=MORPH_CAST_METHOD)
        card = CardInstance(
            object_id="obj-wt",
            ref="wt-1",
            oracle_id="oid-wt",
            printed_name="Warbreak Trumpeter",
            owner="A",
            controller="A",
            zone="stack",
            zone_change_counter=1,
        )
        mark_card_face_down_for_morph(card, controller="A", spec=spec)
        self.assertTrue(card.face_down)
        self.assertEqual(morph_face_down_annotation(spec), card.annotations[MORPH_METHOD_ANNOTATION])
        self.assertEqual(2, card.annotations[MORPH_FACE_DOWN_ANNOTATION]["power"])
        self.assertEqual(2, card.annotations[MORPH_FACE_DOWN_ANNOTATION]["toughness"])
        self.assertEqual(["A"], card.known_to)
        self.assertEqual([], card.revealed_to)
        with self.assertRaises(ZoneObjectStateError):
            mark_card_face_down_for_morph(card, controller="A", spec="invalid")


class RulesB8W5ProcessDrawHold1218Tests(unittest.TestCase):
    """CR 121.8 PendingProcessDrawHold wired into cast & activation commits."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_live_cast_holds_drawn_card_face_down_until_completion_and_defers_reveal(self):
        session = _make_session(self.db, self.mishra, self.zimone, seed=121801)
        engine = session.engine
        _spell, proposal = _simple_card_proposal(engine, "A")
        drawn_reveal = _library_card_for_draw(engine, "A")
        drawn_private = engine.state.cards[engine.state.players["A"].zones["library"][-2]]
        underlying = {"name": drawn_reveal.printed_name, "types": ("Card",)}
        mid_cast_observations: dict[str, object] = {}

        orig_pay = engine._pay_for_cost

        def spy_pay(*args, **kwargs):
            frame = active_process_draw_hold()
            self.assertIsNotNone(frame)
            self.assertEqual("cast", frame.process_kind)
            hold_rev = hold_drawn_card_for_active_process(
                engine, "A", drawn_reveal, reveal_requested=True
            )
            hold_priv = hold_drawn_card_for_active_process(
                engine, "A", drawn_private, reveal_requested=False
            )
            self.assertIsNotNone(hold_rev)
            self.assertIsNotNone(hold_priv)
            # Round-trip replay check on PendingProcessDrawHold.
            self.assertEqual(
                hold_rev,
                PendingProcessDrawHold.from_dict(json.loads(json.dumps(hold_rev.to_dict()))),
            )
            mid_cast_observations["face_down"] = (drawn_reveal.face_down, drawn_private.face_down)
            mid_cast_observations["is_held"] = is_card_held_face_down_by_process(drawn_reveal)
            mid_cast_observations["chars"] = dict(held_draw_characteristics(drawn_reveal, underlying))
            mid_cast_observations["can_pay_char"] = can_pay_cost_with_process_draw(
                drawn_reveal, requires_characteristics=True
            )
            mid_cast_observations["can_pay_plain"] = can_pay_cost_with_process_draw(
                drawn_reveal, requires_characteristics=False
            )
            mid_cast_observations["opp_view"] = project_process_draw_for_viewer(
                drawn_reveal, viewer="B", underlying=underlying
            )
            mid_cast_observations["own_view"] = project_process_draw_for_viewer(
                drawn_reveal, viewer="A", underlying=underlying
            )
            mid_cast_observations["revealed_to"] = list(drawn_reveal.revealed_to)
            return orig_pay(*args, **kwargs)

        events_before = len(engine.state.events)
        with mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay):
            commit_cast(engine, proposal, {})

        # While mid-cast: held face down, zero characteristics, reveal deferred.
        self.assertEqual((True, True), mid_cast_observations["face_down"])
        self.assertTrue(mid_cast_observations["is_held"])
        self.assertEqual({}, mid_cast_observations["chars"])
        self.assertFalse(mid_cast_observations["can_pay_char"])
        self.assertTrue(mid_cast_observations["can_pay_plain"])
        self.assertEqual([], mid_cast_observations["revealed_to"])
        self.assertTrue(mid_cast_observations["opp_view"]["face_down"])
        self.assertTrue(mid_cast_observations["opp_view"]["reveal_deferred"])
        self.assertNotIn("ref", mid_cast_observations["opp_view"])
        self.assertEqual({}, mid_cast_observations["own_view"]["characteristics"])

        # After cast completes: both released face up, annotation cleared,
        # deferred reveal executed for reveal_requested=True only.
        self.assertIsNone(active_process_draw_hold())
        self.assertFalse(drawn_reveal.face_down)
        self.assertFalse(drawn_private.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn_reveal.annotations)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn_private.annotations)
        self.assertEqual(sorted(engine.state.players), drawn_reveal.revealed_to)
        self.assertEqual([], drawn_private.revealed_to)
        self.assertEqual(underlying, dict(held_draw_characteristics(drawn_reveal, underlying)))
        reveal_events = [
            ev for ev in engine.state.events[events_before:] if ev.code == "card.draw.reveal"
        ]
        self.assertEqual(1, len(reveal_events))
        self.assertEqual(drawn_reveal.ref, reveal_events[0].details["object"])
        self.assertEqual("deferred_reveal:cast", reveal_events[0].details["reason"])

    def test_live_cast_reversal_suppresses_deferred_reveal_and_clears_hold(self):
        session = _make_session(self.db, self.mishra, self.zimone, seed=121802)
        engine = session.engine
        _spell, proposal = _simple_card_proposal(engine, "A")
        drawn = _library_card_for_draw(engine, "A")

        def fail_pay(*_args, **_kwargs):
            hold_drawn_card_for_active_process(engine, "A", drawn, reveal_requested=True)
            self.assertTrue(drawn.face_down)
            self.assertTrue(is_card_held_face_down_by_process(drawn))
            raise CastProposalError("Simulated illegal payment", reason="mana_unpayable")

        events_before = len(engine.state.events)
        with mock.patch.object(engine, "_pay_for_cost", side_effect=fail_pay):
            with self.assertRaises(CastProposalError):
                commit_cast(engine, proposal, {})

        self.assertIsNone(active_process_draw_hold())
        self.assertFalse(drawn.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn.annotations)
        self.assertEqual([], drawn.revealed_to)
        reveal_events = [
            ev for ev in engine.state.events[events_before:] if ev.code == "card.draw.reveal"
        ]
        self.assertEqual([], reveal_events)

    def test_live_activation_completion_and_reversal_and_nested_mana_ability_scope(self):
        session = _make_session(self.db, self.mishra, self.zimone, seed=121803)
        engine = session.engine
        source, ability = _sample_activation_setup(engine, "A", mana_ability=False)
        drawn_act = _library_card_for_draw(engine, "A")
        drawn_rev = engine.state.cards[engine.state.players["A"].zones["library"][-2]]

        orig_abilities = engine._activated_abilities

        def fake_abilities(card):
            if card.object_id == source.object_id:
                return (ability,)
            return orig_abilities(card)

        from quorune.rules.activation import commit as act_commit

        orig_symbol_commit = act_commit._commit_symbol_costs

        def hold_on_tap(host, prop, src, abil):
            hold = hold_drawn_card_for_active_process(host, "A", drawn_act, reveal_requested=True)
            self.assertIsNotNone(hold)
            self.assertEqual("activate", hold.process_kind)
            return orig_symbol_commit(host, prop, src, abil)

        events_before = len(engine.state.events)
        with mock.patch.object(engine, "_activated_abilities", side_effect=fake_abilities), mock.patch.object(
            act_commit, "_commit_symbol_costs", side_effect=hold_on_tap
        ):
            proposal = _build_real_activation_proposal(engine, "A", source, ability)
            commit_activation(engine, proposal, {})

        self.assertFalse(drawn_act.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn_act.annotations)
        self.assertEqual(sorted(engine.state.players), drawn_act.revealed_to)
        reveal_events = [
            ev for ev in engine.state.events[events_before:] if ev.code == "card.draw.reveal"
        ]
        self.assertEqual(1, len(reveal_events))
        self.assertEqual("deferred_reveal:activate", reveal_events[0].details["reason"])

        # Reversal during activation suppresses deferred reveal.
        source.tapped = False
        def fail_on_tap(host, prop, src, abil):
            hold_drawn_card_for_active_process(host, "A", drawn_rev, reveal_requested=True)
            raise RuntimeError("activation reversed")

        events_before_rev = len(engine.state.events)
        with mock.patch.object(engine, "_activated_abilities", side_effect=fake_abilities), mock.patch.object(
            act_commit, "_commit_symbol_costs", side_effect=fail_on_tap
        ):
            rev_proposal = _build_real_activation_proposal(engine, "A", source, ability)
            with self.assertRaises(RuntimeError):
                commit_activation(engine, rev_proposal, {})

        self.assertFalse(drawn_rev.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn_rev.annotations)
        self.assertEqual([], drawn_rev.revealed_to)
        self.assertEqual(
            [],
            [ev for ev in engine.state.events[events_before_rev:] if ev.code == "card.draw.reveal"],
        )

        # Nested mana ability during an enclosing cast attaches to the outer "cast" frame
        # and stays face down until the enclosing cast completes (CR 121.8 / 601.2i).
        mana_source, mana_ability = _sample_activation_setup(engine, "A", mana_ability=True)
        drawn_mana = engine.state.cards[engine.state.players["A"].zones["library"][-3]]

        def fake_mana_abilities(card):
            if card.object_id == mana_source.object_id:
                return (mana_ability,)
            return orig_abilities(card)

        def hold_on_mana_tap(host, prop, src, abil):
            hold = hold_drawn_card_for_active_process(host, "A", drawn_mana, reveal_requested=True)
            self.assertEqual("cast", hold.process_kind)
            self.assertEqual("cast:outer-1", hold.process_id)
            return orig_symbol_commit(host, prop, src, abil)

        with process_draw_hold_scope(engine, process_kind="cast", process_id="cast:outer-1"):
            with mock.patch.object(
                engine, "_activated_abilities", side_effect=fake_mana_abilities
            ), mock.patch.object(act_commit, "_commit_symbol_costs", side_effect=hold_on_mana_tap):
                mana_proposal = _build_real_activation_proposal(engine, "A", mana_source, mana_ability)
                commit_activation(engine, mana_proposal, {})
            # Mana ability finished, but enclosing cast has NOT completed yet!
            self.assertTrue(drawn_mana.face_down)
            self.assertTrue(is_card_held_face_down_by_process(drawn_mana))
            self.assertEqual([], drawn_mana.revealed_to)

        # Once outer cast completes, hold releases and deferred reveal executes.
        self.assertFalse(drawn_mana.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn_mana.annotations)
        self.assertEqual(sorted(engine.state.players), drawn_mana.revealed_to)

    def test_release_ignores_changed_logical_object_incarnation(self):
        session = _make_session(self.db, self.mishra, self.zimone, seed=121804)
        engine = session.engine
        card = _library_card_for_draw(engine, "A")
        original_lid = card.logical_object_id

        with process_draw_hold_scope(engine, process_kind="cast", process_id="cast:incarnation"):
            hold_drawn_card_for_active_process(engine, "A", card, reveal_requested=True)
            self.assertTrue(card.face_down)
            # Simulate card changing zone / incarnation mid-process.
            card.zone_change_counter += 1
            self.assertNotEqual(original_lid, card.logical_object_id)
            card.face_down = True
            card.revealed_to = []

        # New incarnation must not be touched by the old hold's release.
        self.assertTrue(card.face_down)
        self.assertEqual([], card.revealed_to)


if __name__ == "__main__":
    unittest.main()
