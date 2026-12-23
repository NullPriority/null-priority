"""Rules B8-w6 end-to-end verification tests for CR 121.8."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from common import keep_all, load_assets
from quorune import CommanderSession, GameConfig
from quorune.abilities import ActivatedAbility
from quorune.drawing import (
    DrawError,
    DrawEventRequest,
    RevealDrawnCard,
    RevealDrawnCardBySource,
    prepare_draw_event,
)
from quorune.drawing.coordinator import PendingProcessDrawHold
from quorune.drawing.miracle_model import FixedMiracleCost, MiracleDrawOpportunity
from quorune.drawing.transaction import commit_prepared_draw_result
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.activation.commit import commit_activation
from quorune.rules.activation.model import ActivationProposalRequest
from quorune.rules.activation.proposal import build_activation_proposal
from quorune.rules.casting.commit import (
    PROCESS_DRAW_HOLD_ANNOTATION,
    _AdditionalCostCommit,
    active_process_draw_hold,
    commit_cast,
    held_draw_characteristics,
    is_card_held_face_down_by_process,
    project_process_draw_for_viewer,
)
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.casting.zone_cost_commit import (
    _resolve_fixed_zone_change_additional_cost,
    commit_card_cost_changes,
)
from quorune.rules.casting_additional_costs import FixedZoneChangeAdditionalCost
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
            if tok.isdigit():
                pool["C"] = pool.get("C", 0) + int(tok)
            elif tok in {"W", "U", "B", "R", "G", "C"}:
                pool[tok] = pool.get(tok, 0) + 1
            elif "/" in tok:
                pool[tok.split("/")[0]] = pool.get(tok.split("/")[0], 0) + 1
        elif inside:
            tok += ch
    proposal = build_cast_proposal(
        engine,
        CastProposalRequest(actor=seat, card_ref=chosen.ref, zones=("hand",)),
    )
    return chosen, proposal


def _sample_activation_setup(engine, seat: str):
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
    ability = ActivatedAbility(
        ability_id="b8w6_test_ability",
        line_index=0,
        oracle_line="{T}: Do nothing.",
        cost_text="{T}",
        effect_text="Do nothing.",
        zones=("battlefield",),
        mana={},
        tap_source=True,
        mana_ability=False,
        fixed_mana_outputs=(),
        builtin_semantic_key="builtin:b8w6-noop",
    )
    return card, ability


def _put_battlefield_source(engine, seat: str):
    player = engine.state.players[seat]
    src = engine.state.cards[player.zones["library"].pop()]
    src.zone = "battlefield"
    src.controller = seat
    src.owner = seat
    src.tapped = False
    src.phased_out = False
    player.zones["battlefield"].append(src.object_id)
    return src


def _prepare_ordinary_draw(engine, seat: str, suffix: str, *, post_draw_actions=()):
    return prepare_draw_event(
        DrawEventRequest(
            event_id=f"draw:b8w6:{suffix}",
            player=seat,
            library_size=len(engine.state.players[seat].zones["library"]),
            reason=f"CR 121.8 {suffix}",
            post_draw_actions=tuple(post_draw_actions),
        ),
        apnap_order=engine.apnap_order(),
    )


def _characteristic_discard_spec() -> dict:
    return {
        "schema_version": 1,
        "kind": "zone_change",
        "operation": "discard_one",
        "count": 1,
        "choice_field": "discard_cards",
        "predicate": ObjectQuerySpec(
            zones=("hand",),
            owner="$actor",
            known_to_actor=True,
            types_any=("creature", "land", "instant", "sorcery", "artifact", "enchantment", "planeswalker", "battle"),
        ).to_dict(),
    }


def _plain_discard_spec() -> dict:
    return {
        "schema_version": 1,
        "kind": "zone_change",
        "operation": "discard_one",
        "count": 1,
        "choice_field": "discard_cards",
        "predicate": ObjectQuerySpec(
            zones=("hand",),
            owner="$actor",
            known_to_actor=True,
        ).to_dict(),
    }


class RulesB8W6CR1218EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_ordinary_draw_during_cast_holds_projects_redacted_and_defers_reveal(self) -> None:
        session = _make_session(self.db, self.mishra, self.zimone, seed=1218101)
        engine = session.engine
        _spell, proposal = _simple_card_proposal(engine, "A")
        reveal_source = _put_battlefield_source(engine, "A")
        top_reveal_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        top_private_card = engine.state.cards[engine.state.players["A"].zones["library"][-2]]
        top_reveal_action_card = engine.state.cards[engine.state.players["A"].zones["library"][-3]]
        cid_reveal = top_reveal_card.oracle_id[:8]
        cid_private = top_private_card.oracle_id[:8]

        dispatched_events: list[str] = []
        orig_dispatch = engine._dispatch_semantic_event
        orig_pay = engine._pay_for_cost
        mid: dict[str, object] = {}

        def spy_dispatch(event, context, **kwargs):
            dispatched_events.append(event)
            return orig_dispatch(event, context, **kwargs)

        def spy_pay(*args, **kwargs):
            # 1) Source-linked reveal draw (CR 121.9) during cast
            src_action = RevealDrawnCardBySource(
                source_object_id=reveal_source.object_id,
                source_ref=reveal_source.ref,
                source_logical_object_id=reveal_source.logical_object_id,
                source_zone_change_counter=reveal_source.zone_change_counter,
            )
            prep_src = _prepare_ordinary_draw(engine, "A", "src-reveal", post_draw_actions=(src_action,))
            res_src = commit_prepared_draw_result(engine, prep_src)
            self.assertEqual("draw", res_src.kind)
            self.assertEqual(top_reveal_card.object_id, res_src.drawn_object_id)

            # 2) Plain private draw during cast
            prep_priv = _prepare_ordinary_draw(engine, "A", "private")
            res_priv = commit_prepared_draw_result(engine, prep_priv)
            self.assertEqual("draw", res_priv.kind)
            self.assertEqual(top_private_card.object_id, res_priv.drawn_object_id)

            # 3) Post-draw RevealDrawnCard during cast
            prep_post = _prepare_ordinary_draw(
                engine,
                "A",
                "post-reveal",
                post_draw_actions=(RevealDrawnCard(),),
            )
            res_post = commit_prepared_draw_result(engine, prep_post)
            self.assertEqual("draw", res_post.kind)
            self.assertEqual(top_reveal_action_card.object_id, res_post.drawn_object_id)

            # All three cards are in hand, face down, annotated, and unrevealed.
            for drawn in (top_reveal_card, top_private_card, top_reveal_action_card):
                self.assertEqual("hand", drawn.zone)
                self.assertTrue(drawn.face_down)
                self.assertEqual([], drawn.revealed_to)
                self.assertTrue(is_card_held_face_down_by_process(drawn))
                self.assertIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn.annotations)

            # Immediate source-linked reveal event must NOT have fired mid-cast.
            mid["dispatched_reveal_event"] = "card.draw.revealed_by_source" in dispatched_events
            mid["mid_reveal_events"] = [
                ev for ev in engine.state.events if ev.code == "card.draw.reveal"
            ]

            # Real projection checks while held face down (owner, opponent, public hand, analyst).
            owner_pkt = session.packet("pilot:A", full=True)
            opp_pkt = session.packet("pilot:B", full=True)
            spec_pkt = session.packet("spectator", full=True)
            analyst_pkt = session.packet("analyst", full=True)
            mid["owner_pkt"] = owner_pkt
            mid["opp_pkt"] = opp_pkt
            mid["spec_pkt"] = spec_pkt
            mid["analyst_pkt"] = analyst_pkt

            with mock.patch.object(
                session.projector,
                "hand_visibility_resolver",
                return_value=True,
            ):
                mid["public_hand_opp_pkt"] = session.packet("pilot:B", full=True)

            # Confirm round-trip replay invariant of the live annotation snapshot.
            raw_hold = top_reveal_card.annotations[PROCESS_DRAW_HOLD_ANNOTATION]
            self.assertEqual(
                PendingProcessDrawHold.from_dict(raw_hold),
                PendingProcessDrawHold.from_dict(json.loads(json.dumps(raw_hold))),
            )
            return orig_pay(*args, **kwargs)

        events_before = len(engine.state.events)
        with (
            mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch),
            mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay),
        ):
            commit_cast(engine, proposal, {})

        self.assertFalse(mid["dispatched_reveal_event"])
        self.assertEqual([], mid["mid_reveal_events"])

        # Owner sees redacted face-down slots without ref/cid/name/defs/event leaks.
        owner_pkt = mid["owner_pkt"]
        owner_hand = owner_pkt["state"]["players"]["A"]["hand"]
        held_owner_rows = [row for row in owner_hand if row.get("fd") == 1]
        self.assertEqual(3, len(held_owner_rows))
        for row in held_owner_rows:
            self.assertEqual("?", row["n"])
            self.assertEqual("cast", row["held_during"])
            self.assertTrue(row["owner_visible_slot"])
            self.assertEqual({}, row["characteristics"])
            self.assertNotIn("id", row)
            self.assertNotIn("cid", row)
        self.assertEqual(2, sum(1 for row in held_owner_rows if row["reveal_deferred"]))
        self.assertEqual(1, sum(1 for row in held_owner_rows if not row["reveal_deferred"]))
        owner_defs = {entry["cid"] for entry in owner_pkt.get("defs", ())}
        self.assertNotIn(cid_reveal, owner_defs)
        self.assertNotIn(cid_private, owner_defs)
        owner_json = json.dumps(owner_pkt)
        self.assertNotIn(top_reveal_card.ref, owner_json)
        self.assertNotIn(top_private_card.ref, owner_json)
        self.assertNotIn(top_reveal_card.printed_name, owner_json)
        self.assertNotIn(top_private_card.printed_name, owner_json)

        # Opponent & spectator do not see any of the held cards at all.
        for pkt in (mid["opp_pkt"], mid["spec_pkt"]):
            opp_a = pkt["state"]["players"]["A"]
            self.assertEqual([], opp_a.get("known_hand", []))
            defs = {entry["cid"] for entry in pkt.get("defs", ())}
            self.assertNotIn(cid_reveal, defs)
            self.assertNotIn(cid_private, defs)
            dump = json.dumps(pkt)
            self.assertNotIn(top_reveal_card.ref, dump)
            self.assertNotIn(top_private_card.ref, dump)

        # Even when hand_visibility_resolver marks the hand public, held slots stay redacted.
        pub_opp_pkt = mid["public_hand_opp_pkt"]
        pub_known = pub_opp_pkt["state"]["players"]["A"]["known_hand"]
        pub_held = [row for row in pub_known if row.get("fd") == 1]
        self.assertEqual(3, len(pub_held))
        for row in pub_held:
            self.assertEqual("?", row["n"])
            self.assertFalse(row["owner_visible_slot"])
            self.assertEqual({}, row["characteristics"])
            self.assertNotIn("id", row)
            self.assertNotIn("cid", row)

        # Analyst retains authoritative visibility.
        analyst_hand = mid["analyst_pkt"]["state"]["players"]["A"]["hand"]
        analyst_ids = {row.get("id") for row in analyst_hand}
        self.assertIn(top_reveal_card.ref, analyst_ids)
        self.assertIn(top_private_card.ref, analyst_ids)

        # After cast completes: holds released, deferred reveals emitted for requested cards only.
        self.assertIsNone(active_process_draw_hold())
        for drawn in (top_reveal_card, top_private_card, top_reveal_action_card):
            self.assertFalse(drawn.face_down)
            self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn.annotations)
        self.assertEqual(["A", "B"], top_reveal_card.revealed_to)
        self.assertEqual(["A", "B"], top_reveal_action_card.revealed_to)
        self.assertEqual([], top_private_card.revealed_to)

        reveal_events = [
            ev for ev in engine.state.events[events_before:] if ev.code == "card.draw.reveal"
        ]
        self.assertEqual(2, len(reveal_events))
        self.assertEqual(
            {top_reveal_card.ref, top_reveal_action_card.ref},
            {ev.details["object"] for ev in reveal_events},
        )
        self.assertTrue(
            all(ev.details["reason"] == "deferred_reveal:cast" for ev in reveal_events)
        )

        # Post-release projection shows revealed cards to opponent and keeps private draw hidden.
        after_opp_pkt = session.packet("pilot:B", full=True)
        after_known_ids = {
            row["id"] for row in after_opp_pkt["state"]["players"]["A"].get("known_hand", [])
        }
        self.assertIn(top_reveal_card.ref, after_known_ids)
        self.assertIn(top_reveal_action_card.ref, after_known_ids)
        self.assertNotIn(top_private_card.ref, after_known_ids)

    def test_miracle_draw_during_cast_defers_reveal_and_suppresses_on_reversal(self) -> None:
        # Completion case: miracle draw defers reveal until cast finishes.
        session = _make_session(self.db, self.mishra, self.zimone, seed=1218102)
        engine = session.engine
        _spell, proposal = _simple_card_proposal(engine, "A")
        top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
        miracle = MiracleDrawOpportunity.capture(
            top_card,
            event_id="draw:b8w6:miracle-complete",
            drawer="A",
            program_key="test:miracle",
            cost=FixedMiracleCost.from_cost_text("{W}"),
            turn_sequence=engine.state.turn_sequence,
            turn_anchor=f"turn:{engine.state.turn_sequence}",
            library_size=len(engine.state.players["A"].zones["library"]),
            draw_ordinal=1,
        )
        dispatched: list[str] = []
        orig_dispatch = engine._dispatch_semantic_event
        orig_pay = engine._pay_for_cost

        def spy_dispatch(event, context, **kwargs):
            dispatched.append(event)
            return orig_dispatch(event, context, **kwargs)

        def spy_pay_complete(*args, **kwargs):
            prep = _prepare_ordinary_draw(engine, "A", "miracle-complete")
            commit_prepared_draw_result(engine, prep, miracle=miracle)
            self.assertTrue(top_card.face_down)
            self.assertEqual([], top_card.revealed_to)
            self.assertFalse(any("miracle" in ev for ev in dispatched))
            return orig_pay(*args, **kwargs)

        events_before = len(engine.state.events)
        with (
            mock.patch(
                "quorune.drawing.miracle_discovery.discover_miracle_draw",
                return_value=miracle,
            ),
            mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch),
            mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay_complete),
        ):
            commit_cast(engine, proposal, {})

        self.assertFalse(top_card.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_card.annotations)
        # Miracle-only deferred reveal clears revealed_to after dispatching
        # (matching test_p1_24_miracle_only_deferred_draw_clears_revealed_to_after_dispatch
        # and test_rules_b8w7_406_3_121_8.py:221; CR 121.9 ongoing disclosure is
        # derived from the miracle trigger's live presence).
        self.assertEqual([], top_card.revealed_to)
        reveal_events = [
            ev for ev in engine.state.events[events_before:] if ev.code == "card.draw.reveal"
        ]
        self.assertEqual(1, len(reveal_events))
        self.assertEqual("deferred_reveal:cast", reveal_events[0].details["reason"])

        # Reversal case: miracle draw reveal is suppressed completely.
        session_rev = _make_session(self.db, self.mishra, self.zimone, seed=1218103)
        engine_rev = session_rev.engine
        _spell_rev, proposal_rev = _simple_card_proposal(engine_rev, "A")
        top_rev = engine_rev.state.cards[engine_rev.state.players["A"].zones["library"][-1]]
        miracle_rev = MiracleDrawOpportunity.capture(
            top_rev,
            event_id="draw:b8w6:miracle-reverse",
            drawer="A",
            program_key="test:miracle",
            cost=FixedMiracleCost.from_cost_text("{W}"),
            turn_sequence=engine_rev.state.turn_sequence,
            turn_anchor=f"turn:{engine_rev.state.turn_sequence}",
            library_size=len(engine_rev.state.players["A"].zones["library"]),
            draw_ordinal=1,
        )
        dispatched_rev: list[str] = []
        orig_dispatch_rev = engine_rev._dispatch_semantic_event

        def spy_dispatch_rev(event, context, **kwargs):
            dispatched_rev.append(event)
            return orig_dispatch_rev(event, context, **kwargs)

        def fail_pay(*_args, **_kwargs):
            prep = _prepare_ordinary_draw(engine_rev, "A", "miracle-reverse")
            commit_prepared_draw_result(engine_rev, prep, miracle=miracle_rev)
            self.assertTrue(top_rev.face_down)
            self.assertEqual([], top_rev.revealed_to)
            raise CastProposalError("Simulated reversal", reason="mana_unpayable")

        rev_events_before = len(engine_rev.state.events)
        with (
            mock.patch(
                "quorune.drawing.miracle_discovery.discover_miracle_draw",
                return_value=miracle_rev,
            ),
            mock.patch.object(engine_rev, "_dispatch_semantic_event", side_effect=spy_dispatch_rev),
            mock.patch.object(engine_rev, "_pay_for_cost", side_effect=fail_pay),
        ):
            with self.assertRaises(CastProposalError):
                commit_cast(engine_rev, proposal_rev, {})

        self.assertIsNone(active_process_draw_hold())
        self.assertFalse(top_rev.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_rev.annotations)
        self.assertEqual([], top_rev.revealed_to)
        self.assertFalse(any("miracle" in ev for ev in dispatched_rev))
        self.assertEqual(
            [],
            [
                ev
                for ev in engine_rev.state.events[rev_events_before:]
                if ev.code == "card.draw.reveal"
            ],
        )

    def test_ordinary_draw_during_activation_holds_and_defers_or_suppresses_reveal(self) -> None:
        session = _make_session(self.db, self.mishra, self.zimone, seed=1218104)
        engine = session.engine
        source, ability = _sample_activation_setup(engine, "A")
        reveal_source = _put_battlefield_source(engine, "A")
        top_card = engine.state.cards[engine.state.players["A"].zones["library"][-1]]

        orig_abilities = engine._activated_abilities
        mid_view: dict[str, object] = {}

        def spy_abilities(card):
            if card.object_id == source.object_id:
                return (ability,)
            return orig_abilities(card)

        from quorune.rules.activation import commit as act_commit

        orig_symbol_commit = act_commit._commit_symbol_costs

        def spy_symbol_commit(host, prop, src, abil):
            src_action = RevealDrawnCardBySource(
                source_object_id=reveal_source.object_id,
                source_ref=reveal_source.ref,
                source_logical_object_id=reveal_source.logical_object_id,
                source_zone_change_counter=reveal_source.zone_change_counter,
            )
            prep = _prepare_ordinary_draw(engine, "A", "act-reveal", post_draw_actions=(src_action,))
            commit_prepared_draw_result(engine, prep)
            self.assertTrue(top_card.face_down)
            self.assertEqual([], top_card.revealed_to)
            mid_view["opp"] = project_process_draw_for_viewer(top_card, viewer="B")
            mid_view["owner"] = project_process_draw_for_viewer(top_card, viewer="A")
            return orig_symbol_commit(host, prop, src, abil)

        events_before = len(engine.state.events)
        with (
            mock.patch.object(engine, "_activated_abilities", side_effect=spy_abilities),
            mock.patch.object(act_commit, "_commit_symbol_costs", side_effect=spy_symbol_commit),
        ):
            proposal = build_activation_proposal(
                engine,
                ActivationProposalRequest(
                    actor="A",
                    source_ref=source.ref,
                    zones=("battlefield",),
                    ability_selector=ability.ability_id,
                ),
            )
            commit_activation(engine, proposal, {})

        self.assertTrue(mid_view["opp"]["face_down"])
        self.assertEqual("activate", mid_view["opp"]["held_during"])
        self.assertTrue(mid_view["opp"]["reveal_deferred"])
        self.assertFalse(mid_view["opp"]["owner_visible_slot"])
        self.assertTrue(mid_view["owner"]["owner_visible_slot"])
        self.assertIsNone(active_process_draw_hold())
        self.assertFalse(top_card.face_down)
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, top_card.annotations)
        self.assertEqual(["A", "B"], top_card.revealed_to)
        reveal_events = [
            ev for ev in engine.state.events[events_before:] if ev.code == "card.draw.reveal"
        ]
        self.assertEqual(1, len(reveal_events))
        self.assertEqual("deferred_reveal:activate", reveal_events[0].details["reason"])

    def test_zone_cost_commit_rejects_held_card_for_characteristic_cost_and_allows_plain_discard(self) -> None:
        session = _make_session(self.db, self.mishra, self.zimone, seed=1218105)
        engine = session.engine
        spell, proposal = _simple_card_proposal(engine, "A")
        drawn = engine.state.cards[engine.state.players["A"].zones["library"][-1]]

        char_spec = _characteristic_discard_spec()
        char_cost = FixedZoneChangeAdditionalCost(
            operation="discard_one",
            choice_field="discard_cards",
            predicate=ObjectQuerySpec.from_dict(char_spec["predicate"]),
        )
        plain_spec = _plain_discard_spec()
        plain_cost = FixedZoneChangeAdditionalCost(
            operation="discard_one",
            choice_field="discard_cards",
            predicate=ObjectQuerySpec.from_dict(plain_spec["predicate"]),
        )

        orig_pay = engine._pay_for_cost
        observations: dict[str, object] = {}

        def spy_pay(*args, **kwargs):
            prep = _prepare_ordinary_draw(engine, "A", "cost-check")
            commit_prepared_draw_result(engine, prep)
            self.assertTrue(is_card_held_face_down_by_process(drawn))
            self.assertEqual({}, dict(held_draw_characteristics(drawn, {"name": drawn.printed_name})))

            # 1) _resolve_fixed_zone_change_additional_cost rejects characteristic cost with held card.
            with self.assertRaises(CastProposalError) as resolve_err:
                _resolve_fixed_zone_change_additional_cost(
                    engine,
                    proposal,
                    {},
                    {"additional_costs": [char_spec]},
                    {"kind": "zone_change", "operation": "discard_one", "cost_position": 0, "card": drawn.ref},
                )
            self.assertEqual("unpayable", resolve_err.exception.status)
            self.assertEqual("zone_change_cost_unpayable", resolve_err.exception.reason)

            # 2) commit_card_cost_changes rejects characteristic cost with held card.
            res_char = _AdditionalCostCommit([], [], {}, {}, [], [])
            with self.assertRaises(CastProposalError) as commit_err:
                commit_card_cost_changes(
                    engine,
                    proposal,
                    spell,
                    res_char,
                    [
                        (
                            drawn,
                            "hand",
                            "A",
                            drawn.logical_object_id,
                            engine._effective_card_data(drawn),
                            [],
                            char_cost,
                            "graveyard",
                            (),
                        )
                    ],
                    required_paid_facts=set(),
                )
            self.assertEqual("unpayable", commit_err.exception.status)
            self.assertEqual("zone_change_cost_unpayable", commit_err.exception.reason)
            self.assertEqual("hand", drawn.zone)

            # 3) Non-characteristic plain discard IS accepted while held face down.
            paid, _, _ = _resolve_fixed_zone_change_additional_cost(
                engine,
                proposal,
                {},
                {"additional_costs": [plain_spec]},
                {"kind": "zone_change", "operation": "discard_one", "cost_position": 0, "card": drawn.ref},
            )
            observations["plain_paid_ref"] = paid[0].ref

            res_plain = _AdditionalCostCommit([], [], {}, {}, [], [])
            commit_card_cost_changes(
                engine,
                proposal,
                spell,
                res_plain,
                [
                    (
                        drawn,
                        "hand",
                        "A",
                        drawn.logical_object_id,
                        engine._effective_card_data(drawn),
                        [],
                        plain_cost,
                        "graveyard",
                        (),
                    )
                ],
                required_paid_facts=set(),
            )
            observations["plain_after_zone"] = drawn.zone
            return orig_pay(*args, **kwargs)

        with mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay):
            commit_cast(engine, proposal, {})

        self.assertEqual(drawn.ref, observations["plain_paid_ref"])
        self.assertEqual("graveyard", observations["plain_after_zone"])
        self.assertIsNone(active_process_draw_hold())
        self.assertNotIn(PROCESS_DRAW_HOLD_ANNOTATION, drawn.annotations)

    def test_source_linked_reveal_still_validates_source_when_deferred(self) -> None:
        session = _make_session(self.db, self.mishra, self.zimone, seed=1218106)
        engine = session.engine
        _spell, proposal = _simple_card_proposal(engine, "A")
        reveal_source = _put_battlefield_source(engine, "A")
        src_action = RevealDrawnCardBySource(
            source_object_id=reveal_source.object_id,
            source_ref=reveal_source.ref,
            source_logical_object_id=reveal_source.logical_object_id,
            source_zone_change_counter=reveal_source.zone_change_counter,
        )
        # Move source off battlefield before commit -> must raise DrawError even while held.
        engine.move_card(reveal_source.object_id, "graveyard", log=False)

        def spy_pay(*_args, **_kwargs):
            prep = _prepare_ordinary_draw(engine, "A", "stale-src", post_draw_actions=(src_action,))
            with self.assertRaises(DrawError):
                commit_prepared_draw_result(engine, prep)
            return None

        orig_pay = engine._pay_for_cost
        with mock.patch.object(engine, "_pay_for_cost", side_effect=lambda *a, **k: (spy_pay(*a, **k), orig_pay(*a, **k))[1]):
            commit_cast(engine, proposal, {})

    def test_replay_determinism_for_cast_draw_hold_and_projection(self) -> None:
        def run_once(seed: int):
            session = _make_session(self.db, self.mishra, self.zimone, seed=seed)
            engine = session.engine
            _spell, proposal = _simple_card_proposal(engine, "A")
            reveal_source = _put_battlefield_source(engine, "A")
            top = engine.state.cards[engine.state.players["A"].zones["library"][-1]]
            snapshots: dict[str, object] = {}
            orig_pay = engine._pay_for_cost

            def spy_pay(*args, **kwargs):
                src_action = RevealDrawnCardBySource(
                    source_object_id=reveal_source.object_id,
                    source_ref=reveal_source.ref,
                    source_logical_object_id=reveal_source.logical_object_id,
                    source_zone_change_counter=reveal_source.zone_change_counter,
                )
                prep = _prepare_ordinary_draw(engine, "A", "replay", post_draw_actions=(src_action,))
                commit_prepared_draw_result(engine, prep)
                raw = dict(top.annotations[PROCESS_DRAW_HOLD_ANNOTATION])
                # Round-trip replay check on the raw snapshot before normalizing session UUIDs.
                self.assertEqual(
                    PendingProcessDrawHold.from_dict(raw),
                    PendingProcessDrawHold.from_dict(json.loads(json.dumps(raw))),
                )
                self.assertTrue(raw["process_id"].startswith("cast:"))
                raw["object_id"] = "<normalized>"
                raw["logical_object_id"] = "<normalized>"
                raw["process_id"] = "cast:<normalized>"
                snapshots["hold_json"] = json.dumps(raw, sort_keys=True)
                snapshots["mid_owner"] = session.packet("pilot:A", full=True)["state"]["players"]["A"]["hand"]
                snapshots["mid_opp"] = session.packet("pilot:B", full=True)["state"]["players"]["A"].get("known_hand", [])
                return orig_pay(*args, **kwargs)

            with mock.patch.object(engine, "_pay_for_cost", side_effect=spy_pay):
                commit_cast(engine, proposal, {})

            snapshots["after_revealed"] = list(top.revealed_to)
            snapshots["after_opp"] = session.packet("pilot:B", full=True)["state"]["players"]["A"].get("known_hand", [])
            return snapshots

        first = run_once(1218107)
        second = run_once(1218107)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
