from __future__ import annotations

"""B4-w12 live CommanderEngine verification sweep for remaining CR 701.* keyword actions."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, load_assets, make_session
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import (
    AttachmentRelationError,
    attach_objects,
    commit_fortify_attachment,
    fortify_abilities_from_lines,
    fortify_attachment_allowed,
)
from quorune.carddb import CardDatabase
from quorune.compiler.explore_templates import (
    ExploreExplorerEntry,
    SimultaneousExploreCoordinator,
    multi_explore_effect_template,
)
from quorune.compiler.self_counter_keyword_actions import (
    compound_self_counter_keyword_action_template,
    fixed_self_counter_keyword_action_template,
    variable_self_counter_keyword_action_template,
    zero_adapt_effect_template,
    zero_monstrosity_effect_template,
)
from quorune.compiler.surveil_templates import (
    optional_surveil_effect_template,
    targeted_surveil_effect_template,
)
from quorune.counter_placement import CounterPlacementRequest, place_counters
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.object_query import ObjectQueryResult
from quorune.permanent_designations import (
    BecomeMonstrousRequest,
    PermanentDesignationError,
    become_monstrous,
    current_monstrosity_x,
    monstrosity_x,
    permanent_numeric_designations,
)
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap, thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_surveillance import (
    SurveilArrangement,
    SurveilError,
    SurveilObjectIdentity,
    commit_surveil_arrangement,
)
from quorune.rules.proliferate_team_poison import (
    SHARED_POISON_CHOICE_FIELD,
    SHARED_POISON_PENDING_TEAMS,
    SHARED_POISON_RECIPIENTS,
    dedupe_team_poison_subjects,
    shared_poison_conflicts,
    validate_no_duplicate_team_poison_subjects,
)
from quorune.semantic_choices.context import (
    ChoiceStackView,
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.semantic_choices.public_selection import ProliferateChoiceHandler
from quorune.semantic_choices.scry import LibraryPartitionRound
from quorune.semantic_choices.self_counter_keyword_actions import (
    FixedSelfCounterKeywordActionHandler,
)
from quorune.semantic_choices.surveil import (
    SurveilChoiceHandler,
    can_decline_optional_surveil,
    validate_targeted_surveil_actor,
)
from quorune.semantic_runtime import (
    BecomeMonstrousIntent,
    PlaceCountersIntent,
    ProliferateIntent,
    ProliferateSubject,
)
from quorune.semantics import SemanticProgram
from quorune.team import TeamLedger
from scripts.build_test_database import build_fixture_database


def _make_object_row(
    card: CardInstance,
    *,
    types: tuple[str, ...] = ("creature",),
    counters: dict[str, int] | None = None,
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        ref=card.ref,
        printed_name=card.printed_name,
        owner=card.owner,
        controller=card.controller,
        zone=card.zone,
        types=types,
        counters=FrozenMap(dict(card.counters if counters is None else counters)),
        phased_out=card.phased_out,
        monstrous_value=card.monstrous_value,
    )


def _make_choice_context(
    *,
    actor: str,
    stack_ref: str = "S1",
    source_ref: str | None = None,
    source_logical_object_id: str | None = None,
    seat_order: tuple[str, ...] = ("A", "B"),
    active_order: tuple[str, ...] | None = None,
    object_rows: tuple[ObjectQueryResult, ...] = (),
    libraries_by_seat: dict[str, tuple[str, ...]] | None = None,
    counters_by_seat: dict[str, dict[str, int]] | None = None,
    shared_poison_groups: tuple[tuple[str, ...], ...] = (),
    team_groups: tuple[tuple[str, ...], ...] = (),
    label: str = "B4w12 fixture",
) -> SemanticChoiceContext:
    active = seat_order if active_order is None else active_order
    libs = {seat: () for seat in seat_order} if libraries_by_seat is None else libraries_by_seat
    ctrs = {
        seat: FrozenMap((counters_by_seat or {}).get(seat, {}))
        for seat in seat_order
    }
    return SemanticChoiceContext(
        actor=actor,
        stack_ref=stack_ref,
        stack_controller=actor,
        stack_label=label,
        source_ref=source_ref,
        card_ref=None,
        semantic_program_id="fixture:b4w12",
        semantic_program_version=1,
        query=SnapshotSemanticChoiceQuery(
            seat_order=seat_order,
            active_order=active,
            object_rows=object_rows,
            libraries_by_seat=FrozenMap(libs),
            counters_by_seat=FrozenMap(ctrs),
            stack_rows=(
                ChoiceStackView(
                    ref=stack_ref,
                    controller=actor,
                    label=label,
                    semantic_key="fixture:b4w12",
                    targets=(),
                    modes=(),
                ),
            ),
            shared_poison_groups=shared_poison_groups,
            team_groups=team_groups,
        ),
        source_logical_object_id=source_logical_object_id,
    )


def _continuation(
    context: SemanticChoiceContext,
    operation: str,
    effect: dict,
) -> SemanticChoiceContinuation:
    return SemanticChoiceContinuation(
        handler_id=f"choice.counter.{operation}.v1",
        handler_version=1,
        stack_ref=context.stack_ref,
        effect=FrozenMap(effect),
        remaining=(),
        destination=None,
        note="b4w12",
        semantic_frame=SemanticChoiceFrame(
            controller=context.actor,
            stack_object=context.stack_ref,
            semantic_program_id=context.semantic_program_id,
            semantic_program_version=context.semantic_program_version,
            instruction_pointer=0,
            schema_version=2,
            pending_choice_id="choice-1",
            locals=FrozenMap(),
        ),
    )


class RulesB4w12Cr701SweepTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b4w12_rules.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "fixed-attachment-actions-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Rules B4-w12",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _session4(self, seed: int):
        session = make_session(
            self.db,
            self.deck,
            self.deck,
            players=4,
            seed=seed,
        )
        keep_all(session)
        return session

    def _configure_2hg(self, engine):
        engine.state.config = replace(
            engine.state.config,
            format_name="two_headed_giant",
            giant_teams={"A": "T1", "B": "T1", "C": "T2", "D": "T2"},
            giant_order=(("A", "B"), ("C", "D")),
            starting_life=30,
            poison_to_lose=15,
        )
        for seat in ("A", "B", "C", "D"):
            engine.state.players[seat].life = 30
            engine.state.players[seat].poison = 0

    def test_b4w12_701_37a_monstrosity_live_positive_zero_already_and_replay(self):
        game = self.session(7013712)
        engine = game.engine
        body = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-mon")
        handler = FixedSelfCounterKeywordActionHandler()

        # Positive fixed Monstrosity 3
        fixed = fixed_self_counter_keyword_action_template("Monstrosity 3.")
        self.assertIsNotNone(fixed)
        assert fixed is not None
        _, effects, _, _ = fixed.compiled()
        ctx = _make_choice_context(
            actor="A",
            source_ref=body.ref,
            source_logical_object_id=body.logical_object_id,
            object_rows=(_make_object_row(body),),
        )
        prep = handler.prepare({**effects[0], "source": body.ref}, ctx)
        self.assertEqual(
            (PlaceCountersIntent, BecomeMonstrousIntent),
            tuple(type(intent) for intent in prep.preparation_intents),
        )
        before_replay = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(RuntimeError, "rewind"):
            with engine.transaction():
                place_counters(
                    engine,
                    (CounterPlacementRequest("permanent", body.object_id, "+1/+1", 3, "A", body.ref),),
                    reason="b4w12_monstrosity_3",
                )
                become_monstrous(
                    engine,
                    BecomeMonstrousRequest(body.object_id, body.ref, body.logical_object_id, 3, "A", "b4w12_monstrosity_3"),
                )
                expected_hash = authoritative_state_hash(engine.state)
                raise RuntimeError("rewind")
        self.assertEqual(before_replay, authoritative_state_hash(engine.state))
        body = engine.state.cards[body.object_id]
        place_counters(
            engine,
            (CounterPlacementRequest("permanent", body.object_id, "+1/+1", 3, "A", body.ref),),
            reason="b4w12_monstrosity_3",
        )
        become_monstrous(
            engine,
            BecomeMonstrousRequest(body.object_id, body.ref, body.logical_object_id, 3, "A", "b4w12_monstrosity_3"),
        )
        self.assertEqual(expected_hash, authoritative_state_hash(engine.state))
        self.assertEqual(3, body.counters.get("+1/+1"))
        self.assertEqual(3, body.monstrous_value)

        # Negative: already monstrous -> no-op even with larger N
        ctx_after = _make_choice_context(
            actor="A",
            source_ref=body.ref,
            source_logical_object_id=body.logical_object_id,
            object_rows=(_make_object_row(body),),
        )
        again = handler.prepare({**effects[0], "amount": 7, "source": body.ref}, ctx_after)
        self.assertEqual((), again.preparation_intents)
        self.assertIn("already monstrous", again.auto_continue.reason)

        # Zero Monstrosity 0 on a fresh permanent sets designation to 0 with no counter intent
        zero_body = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-mon0")
        zero_compiled = zero_monstrosity_effect_template("Monstrosity 0.")
        self.assertIsNotNone(zero_compiled)
        assert zero_compiled is not None
        zero_ctx = _make_choice_context(
            actor="A",
            source_ref=zero_body.ref,
            source_logical_object_id=zero_body.logical_object_id,
            object_rows=(_make_object_row(zero_body),),
        )
        zero_prep = handler.prepare({**zero_compiled[1][0], "source": zero_body.ref}, zero_ctx)
        self.assertEqual((BecomeMonstrousIntent,), tuple(type(i) for i in zero_prep.preparation_intents))
        self.assertEqual(0, zero_prep.preparation_intents[0].value)

        # Variable and compound forms lower cleanly
        var_m = variable_self_counter_keyword_action_template("Monstrosity X.", resolved_x=4)
        self.assertIsNotNone(var_m)
        self.assertEqual(4, var_m[1][0]["amount"])
        comp_m = compound_self_counter_keyword_action_template("Monstrosity 2, then draw a card.")
        self.assertIsNotNone(comp_m)
        self.assertEqual(2, len(comp_m[1]))

        # Interaction: zone change clears monstrous designation for new incarnation
        old_logical = body.logical_object_id
        engine.move_card(body.object_id, "graveyard", log=False)
        engine.move_card(body.object_id, "battlefield", log=False)
        self.assertNotEqual(old_logical, body.logical_object_id)
        self.assertIsNone(body.monstrous_value)

    def test_b4w12_701_37c_monstrosity_x_tracks_initial_value_not_current_counters(self):
        game = self.session(7013732)
        engine = game.engine
        zero_card = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-mx0")
        four_card = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-mx4")

        res0 = become_monstrous(
            engine,
            BecomeMonstrousRequest(zero_card.object_id, zero_card.ref, zero_card.logical_object_id, 0, "A", "b4w12_mx0"),
        )
        self.assertTrue(res0.changed)
        zero_card.counters["+1/+1"] = 6
        self.assertEqual(0, monstrosity_x(zero_card))
        self.assertEqual(0, current_monstrosity_x(zero_card, zero_card.logical_object_id))
        self.assertEqual(0, permanent_numeric_designations(zero_card)["monstrosity_x"])

        res4 = become_monstrous(
            engine,
            BecomeMonstrousRequest(four_card.object_id, four_card.ref, four_card.logical_object_id, 4, "A", "b4w12_mx4"),
        )
        self.assertTrue(res4.changed)
        ignored = become_monstrous(
            engine,
            BecomeMonstrousRequest(four_card.object_id, four_card.ref, four_card.logical_object_id, 9, "A", "b4w12_mx9"),
        )
        self.assertFalse(ignored.changed)
        four_card.counters.clear()
        self.assertEqual(4, current_monstrosity_x(four_card, four_card.logical_object_id))
        self.assertIsNone(current_monstrosity_x(four_card, "logical:stale"))

        four_card.phased_out = True
        self.assertIsNone(current_monstrosity_x(four_card, four_card.logical_object_id))
        four_card.phased_out = False
        engine.move_card(four_card.object_id, "graveyard", log=False)
        self.assertIsNone(current_monstrosity_x(four_card, four_card.logical_object_id))

        four_card.monstrous_value = -2
        with self.assertRaises(PermanentDesignationError):
            monstrosity_x(four_card)

    def test_b4w12_701_46a_adapt_live_non_plus_one_zero_variable_and_noop(self):
        game = self.session(7014612)
        engine = game.engine
        body = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-adapt")
        handler = FixedSelfCounterKeywordActionHandler()
        fixed = fixed_self_counter_keyword_action_template("Adapt 2.")
        self.assertIsNotNone(fixed)
        assert fixed is not None
        effect = {**fixed.compiled()[1][0], "source": body.ref}

        # Interaction: non-"+1/+1" counters do NOT prevent Adapt
        body.counters["shield"] = 1
        body.counters["flying"] = 1
        ctx_other = _make_choice_context(
            actor="A",
            source_ref=body.ref,
            source_logical_object_id=body.logical_object_id,
            object_rows=(_make_object_row(body),),
        )
        prep_other = handler.prepare(effect, ctx_other)
        self.assertEqual((PlaceCountersIntent,), tuple(type(i) for i in prep_other.preparation_intents))
        self.assertEqual(2, prep_other.preparation_intents[0].amount)

        # Live commit & replay
        place_counters(
            engine,
            (CounterPlacementRequest("permanent", body.object_id, "+1/+1", 2, "A", body.ref),),
            reason="b4w12_adapt_2",
        )
        self.assertEqual(2, body.counters.get("+1/+1"))
        self.assertEqual(1, body.counters.get("shield"))

        # Negative: once it has a +1/+1 counter, Adapt is a no-op
        ctx_blocked = _make_choice_context(
            actor="A",
            source_ref=body.ref,
            source_logical_object_id=body.logical_object_id,
            object_rows=(_make_object_row(body),),
        )
        prep_blocked = handler.prepare(effect, ctx_blocked)
        self.assertEqual((), prep_blocked.preparation_intents)
        self.assertIn("already has", prep_blocked.auto_continue.reason)

        # Zero / variable / compound lowerings
        zero = zero_adapt_effect_template("Adapt 0.")
        self.assertIsNotNone(zero)
        fresh = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-adapt0")
        prep_zero = handler.prepare(
            {**zero[1][0], "source": fresh.ref},
            _make_choice_context(
                actor="A",
                source_ref=fresh.ref,
                source_logical_object_id=fresh.logical_object_id,
                object_rows=(_make_object_row(fresh),),
            ),
        )
        self.assertEqual((), prep_zero.preparation_intents)
        self.assertIsNotNone(variable_self_counter_keyword_action_template("Adapt X.", resolved_x=3))
        self.assertIsNotNone(compound_self_counter_keyword_action_template("Adapt 2, then draw a card."))
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {**effect, "amount": -1},
                _make_choice_context(
                    actor="A",
                    source_ref=fresh.ref,
                    source_logical_object_id=fresh.logical_object_id,
                    object_rows=(_make_object_row(fresh),),
                ),
            )

    def test_b4w12_701_22c_simultaneous_scry_apnap_privacy_and_replay(self):
        engine = self._session4(7012212).engine
        order = tuple(engine.apnap_order())
        before = {seat: list(engine.state.players[seat].zones["library"]) for seat in order}

        # Simultaneous look before any decision; spectator sees nothing
        rnd = LibraryPartitionRound.scry(engine, tuple(reversed(order)), 2)
        self.assertEqual((), rnd.project(engine, "spectator"))
        views = {seat: rnd.project(engine, seat) for seat in order}
        for seat in order:
            self.assertEqual(2, len(views[seat]))
            self.assertEqual(
                tuple(
                    (engine.state.cards[oid].ref, engine.state.cards[oid].printed_name)
                    for oid in reversed(before[seat][-2:])
                ),
                views[seat],
            )

        # Out-of-order decision rejected
        last = order[-1]
        last_a, last_b = (ref for ref, _ in views[last])
        with self.assertRaises(SemanticChoiceError):
            rnd.choose(engine, last, {"cards": {"top": [last_b], "bottom": [last_a]}})

        # Collect in strict APNAP order with no premature state mutation
        digest = authoritative_state_hash(engine.state)
        for seat in order:
            self.assertEqual(seat, rnd.pending)
            a_ref, b_ref = (ref for ref, _ in views[seat])
            rnd.choose(engine, seat, {"cards": {"top": [b_ref], "bottom": [a_ref]}})
            self.assertEqual(digest, authoritative_state_hash(engine.state))

        # Checkpoint round-trip + rollback replay determinism
        saved = json.loads(json.dumps(rnd.private_checkpoint(engine)))
        resumed = LibraryPartitionRound.scry(engine, order, 2)
        resumed.restore(engine, saved)
        expected_libs = {seat: [ids[-1], *ids[:-2], ids[-2]] for seat, ids in before.items()}
        observed: list[str] = []

        def observe(event, context):
            self.assertEqual("player.scried", event)
            observed.append(context["player"])
            for seat in order:
                self.assertEqual(expected_libs[seat], engine.state.players[seat].zones["library"])

        with self.assertRaisesRegex(RuntimeError, "rewind"):
            with engine.transaction():
                with patch.object(type(engine), "_dispatch_semantic_event", side_effect=observe):
                    rnd.commit(engine)
                expected_hash = authoritative_state_hash(engine.state)
                raise RuntimeError("rewind")
        self.assertEqual(list(order), observed)
        resumed.commit(engine)
        self.assertEqual(expected_hash, authoritative_state_hash(engine.state))

        # begin_instruction recognizes "Each player scries 2."
        item = StackItem(
            stack_id="S-scry-all",
            ref="S-scry-all",
            kind="spell",
            controller=order[0],
            label="Each player scries 2",
            context={"currently_resolving": True},
        )
        engine.state.pending_decision = None
        engine.state.stack.append(item)
        frame = SemanticChoiceFrame(
            controller=order[0],
            stack_object=item.stack_id,
            semantic_program_id="fixture:scry-all",
            semantic_program_version=1,
            instruction_pointer=0,
            schema_version=2,
            pending_choice_id="scry-all-1",
            locals=FrozenMap(),
        )
        with patch.object(engine, "_validate_semantic_frame", return_value=None):
            parsed = LibraryPartitionRound.begin_instruction(engine, "Each player scries 2.", frame)
            self.assertEqual(order[0], parsed.pending)

    def test_b4w12_701_34b_thg_proliferate_shared_poison_recipient_choice_live(self):
        engine = self._session4(7013412).engine
        self._configure_2hg(engine)
        ledger = TeamLedger.read(engine.state)
        self.assertEqual((("A", "B"), ("C", "D")), ledger.pairs)

        # Team (C, D) shares 2 poison counters; C also has 1 energy counter.
        engine.state.players["C"].poison = 2
        engine.state.players["D"].poison = 2
        engine.state.players["C"].energy = 1
        engine.state.players["D"].energy = 0

        handler = ProliferateChoiceHandler()
        shared_groups = ledger.pairs
        counters_by_seat = {
            "A": {},
            "B": {},
            "C": {"energy": 1, "poison": 2},
            "D": {"poison": 2},
        }
        ctx = _make_choice_context(
            actor="A",
            seat_order=("A", "B", "C", "D"),
            counters_by_seat=counters_by_seat,
            shared_poison_groups=shared_groups,
            team_groups=ledger.opposition_groups(("A", "B", "C", "D")),
            label="B4w12 THG proliferate",
        )
        prep = handler.prepare({"op": "proliferate", "proliferate_order_version": 1}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(("C", "D"), prep.request.choice.legal_refs)

        # Direct bypass attempting to poison both C and D fails closed.
        dup_subjects = (
            ProliferateSubject("player", "C", "C", ("energy", "poison")),
            ProliferateSubject("player", "D", "D", ("poison",)),
        )
        self.assertEqual((("C", "D"),), shared_poison_conflicts(dup_subjects, shared_groups))
        with self.assertRaises(ValueError):
            validate_no_duplicate_team_poison_subjects(dup_subjects, ledger)
        with self.assertRaises(GameRuleError):
            engine.proliferate_intent(ProliferateIntent("A", dup_subjects, "bypass"))

        # Selecting BOTH C and D triggers CR 701.34b recipient prompt.
        first_cont = _continuation(ctx, "proliferate", dict(prep.continuation_effect))
        step1 = handler.complete(first_cont, {"objects": ["C", "D"]}, ctx.query)
        self.assertIsNotNone(step1.repeat_effect)
        self.assertEqual((), step1.intents)
        self.assertIn(SHARED_POISON_PENDING_TEAMS, step1.repeat_effect)

        # Checkpoint JSON round-trip of repeat_effect works deterministically.
        repeat_payload = json.loads(json.dumps(thaw_value(step1.repeat_effect)))
        step2_prep = handler.prepare(repeat_payload, ctx)
        self.assertIsNotNone(step2_prep.request)
        self.assertEqual(("C", "D"), step2_prep.request.choice.legal_values)

        step2_cont = _continuation(ctx, "proliferate", dict(step2_prep.continuation_effect))
        # Negative: invalid recipient rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(step2_cont, {SHARED_POISON_CHOICE_FIELD: "A"}, ctx.query)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(step2_cont, {SHARED_POISON_CHOICE_FIELD: "spectator"}, ctx.query)

        # Choose D as poison recipient: C retains energy ONLY, D gets poison; team poison goes 2 -> 3 (NOT 4!)
        done_d = handler.complete(step2_cont, {SHARED_POISON_CHOICE_FIELD: "D"}, ctx.query)
        self.assertEqual(1, len(done_d.intents))
        intent_d = done_d.intents[0]
        self.assertEqual(
            [("C", ("energy",)), ("D", ("poison",))],
            [(s.subject_id, s.counter_names) for s in intent_d.subjects],
        )

        # Verify rollback + replay determinism on live commit
        before_hash = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(RuntimeError, "rewind"):
            with engine.transaction():
                engine.proliferate_intent(intent_d)
                expected_hash = authoritative_state_hash(engine.state)
                raise RuntimeError("rewind")
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        engine.proliferate_intent(intent_d)
        self.assertEqual(expected_hash, authoritative_state_hash(engine.state))
        self.assertEqual(3, engine.state.players["C"].poison)
        self.assertEqual(3, engine.state.players["D"].poison)
        self.assertEqual(2, engine.state.players["C"].energy)
        self.assertEqual(0, engine.state.players["D"].energy)

        # Also verify choosing C strips D completely and increments team poison by 1 (3 -> 4).
        done_c = handler.complete(step2_cont, {SHARED_POISON_CHOICE_FIELD: "C"}, ctx.query)
        intent_c = done_c.intents[0]
        self.assertEqual(
            [("C", ("energy", "poison"))],
            [(s.subject_id, s.counter_names) for s in intent_c.subjects],
        )
        engine.proliferate_intent(intent_c)
        self.assertEqual(4, engine.state.players["C"].poison)
        self.assertEqual(4, engine.state.players["D"].poison)
        self.assertEqual(3, engine.state.players["C"].energy)

        # Verify dedupe helper fails closed on missing/extra recipient maps
        with self.assertRaises(ValueError):
            dedupe_team_poison_subjects(dup_subjects, shared_groups, {})
        with self.assertRaises(ValueError):
            dedupe_team_poison_subjects(
                (ProliferateSubject("player", "C", "C", ("poison",)),),
                shared_groups,
                {"C|D": "C"},
            )

    def test_b4w12_701_25a_surveil_live_partition_empty_zero_and_variants(self):
        engine = self.session(7012512).engine
        lib = engine.state.players["A"].zones["library"]
        c0 = engine.state.cards[lib[-1]]
        c1 = engine.state.cards[lib[-2]]
        c2 = engine.state.cards[lib[-3]]
        c0_id, c1_id, c2_id = c0.object_id, c1.object_id, c2.object_id
        c1_ref = c1.ref
        expected_remaining = list(lib[:-3])

        ids = tuple(
            SurveilObjectIdentity(c.object_id, c.logical_object_id, c.ref)
            for c in (c0, c1, c2)
        )
        # Put c1 in graveyard, keep (c2, c0) on top in that order.
        arrangement = SurveilArrangement(
            looked=ids,
            top_top_first=(c2.ref, c0.ref),
            graveyard_refs=(c1.ref,),
        )
        before_hash = authoritative_state_hash(engine.state)
        events: list[tuple[str, dict]] = []
        with self.assertRaisesRegex(RuntimeError, "rewind"):
            with engine.transaction():
                with patch.object(type(engine), "_dispatch_semantic_event", side_effect=lambda e, c, **kw: events.append((e, dict(c)))):
                    commit_surveil_arrangement(
                        engine, actor="A", player="A", arrangement=arrangement, requested_count=3, reason="b4w12_surveil"
                    )
                expected_hash = authoritative_state_hash(engine.state)
                raise RuntimeError("rewind")
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        result = commit_surveil_arrangement(
            engine, actor="A", player="A", arrangement=arrangement, requested_count=3, reason="b4w12_surveil"
        )
        self.assertEqual(expected_hash, authoritative_state_hash(engine.state))
        self.assertEqual(1, len(result.cards))
        self.assertEqual(c1_ref, result.cards[0].identity.ref)
        self.assertEqual("graveyard", engine.state.cards[c1_id].zone)
        self.assertEqual([*expected_remaining, c0_id, c2_id], engine.state.players["A"].zones["library"])
        self.assertEqual(["card.enter_graveyard", "player.surveilled"], [name for name, _ in events])
        self.assertEqual(
            {"player": "A", "count": 3, "looked_count": 3, "graveyard_count": 1, "first_this_turn": True},
            events[-1][1],
        )

        # Negative: stale/invalid arrangement fails closed
        with self.assertRaises((SurveilError, GameRuleError)):
            commit_surveil_arrangement(
                engine, actor="A", player="A", arrangement=arrangement, requested_count=3, reason="b4w12_stale"
            )

        # Zero count emits no event or choice
        handler = SurveilChoiceHandler()
        zero_prep = handler.prepare(
            {"op": "surveil", "player": "A", "count": 0},
            _make_choice_context(actor="A"),
        )
        self.assertEqual((), zero_prep.preparation_intents)
        self.assertIsNone(zero_prep.request)

        # Isolated optional/targeted helpers
        opt = optional_surveil_effect_template("You may surveil 2.")
        self.assertIsNotNone(opt)
        self.assertTrue(can_decline_optional_surveil(opt.effect))
        tgt = targeted_surveil_effect_template("Target opponent surveils 2.")
        self.assertIsNotNone(tgt)
        validate_targeted_surveil_actor(tgt.effect, chooser="B", target_player="B")
        with self.assertRaises(SemanticChoiceError):
            validate_targeted_surveil_actor(tgt.effect, chooser="A", target_player="B")

    def test_b4w12_701_3a_attach_movement_and_fortify_legality(self):
        engine = self.session(7010312).engine
        equip = self.add(engine, "Entry Harness Fixture", seat="A", ref="b4w12-eq")
        c1 = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-c1")
        c2 = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-c2")
        land_a = self.add(engine, "Generic Bound Plains", seat="A", ref="b4w12-la")
        land_b = self.add(engine, "Generic Bound Plains", seat="B", ref="b4w12-lb")

        # Move Equipment reciprocally from c1 to c2
        t1 = attach_objects(engine.state.cards, equip, c1, source_timestamp=10)
        self.assertTrue(t1.changed)
        self.assertEqual(c1.object_id, equip.attached_to)
        self.assertIn(equip.object_id, c1.attachments)
        t2 = attach_objects(engine.state.cards, equip, c2, source_timestamp=11)
        self.assertTrue(t2.changed)
        self.assertEqual(c2.object_id, equip.attached_to)
        self.assertNotIn(equip.object_id, c1.attachments)
        self.assertIn(equip.object_id, c2.attachments)

        # Fortification legality and atomic commit (CR 701.3a / 301.6 / 702.67a)
        abilities = fortify_abilities_from_lines(("Fortify {3}",))
        self.assertEqual(1, len(abilities))
        self.assertEqual("{3}", abilities[0].cost_text)
        fort = self.add(engine, "Generic Bound Body", seat="A", ref="b4w12-fort")
        self.assertTrue(
            fortify_attachment_allowed(
                {"artifact"}, {"fortification"}, {"land"}, source_controller="A", target_controller="A"
            )
        )
        self.assertFalse(
            fortify_attachment_allowed(
                {"artifact"}, {"fortification"}, {"creature"}, source_controller="A", target_controller="A"
            )
        )
        self.assertFalse(
            fortify_attachment_allowed(
                {"artifact"}, {"fortification"}, {"land"}, source_controller="A", target_controller="B"
            )
        )
        self.assertFalse(
            fortify_attachment_allowed(
                {"artifact", "creature"}, {"fortification"}, {"land"}, source_controller="A", target_controller="A"
            )
        )
        with self.assertRaises(AttachmentRelationError):
            commit_fortify_attachment(
                engine.state.cards, fort, land_b,
                source_types={"artifact"}, source_subtypes={"fortification"}, target_types={"land"},
                actor="A", source_timestamp=12,
            )
        ft = commit_fortify_attachment(
            engine.state.cards, fort, land_a,
            source_types={"artifact"}, source_subtypes={"fortification"}, target_types={"land"},
            actor="A", source_timestamp=13,
        )
        self.assertTrue(ft.changed)
        self.assertEqual(land_a.object_id, fort.attached_to)

    def test_b4w12_701_44d_simultaneous_explore_coordinator_and_templates(self):
        t_ctrl = multi_explore_effect_template("Each creature you control explores.")
        t_all = multi_explore_effect_template("Each permanent explores.")
        t_two = multi_explore_effect_template("Up to two target creatures you control explore.")
        self.assertIsNotNone(t_ctrl)
        self.assertIsNotNone(t_all)
        self.assertIsNotNone(t_two)
        self.assertTrue(t_ctrl.effects[0]["simultaneous"])
        self.assertEqual("apnap", t_ctrl.effects[0]["order"])

        e_c = ExploreExplorerEntry("o-c", "l-c", "C-1", "C")
        e_a1 = ExploreExplorerEntry("o-a1", "l-a1", "A-1", "A")
        e_a2 = ExploreExplorerEntry("o-a2", "l-a2", "A-2", "A")
        e_lki = ExploreExplorerEntry("o-b-gone", "l-b-gone", "B-lki", "B")
        coord = SimultaneousExploreCoordinator(
            apnap_order=("A", "B", "C", "D"),
            remaining=(e_c, e_a1, e_a2, e_lki),
        )
        self.assertEqual("A", coord.current_chooser())
        self.assertEqual(("A-1", "A-2"), tuple(e.ref for e in coord.legal_choices()))

        # Out-of-order / illegal choices fail closed
        with self.assertRaises(ValueError):
            coord.choose_next("B", "B-lki")
        with self.assertRaises(ValueError):
            coord.choose_next("A", "C-1")

        # Complete in APNAP order with checkpoint JSON round-trip mid-sequence
        coord, picked1 = coord.choose_next("A", "A-2")
        self.assertEqual("A-2", picked1.ref)
        reloaded = SimultaneousExploreCoordinator.from_dict(json.loads(json.dumps(coord.to_dict())))
        self.assertEqual("A", reloaded.current_chooser())
        reloaded, _ = reloaded.choose_next("A", "A-1")
        self.assertEqual("B", reloaded.current_chooser())
        reloaded, picked_b = reloaded.choose_next("B", "B-lki")
        self.assertEqual("B-lki", picked_b.ref)
        self.assertEqual("C", reloaded.current_chooser())
        reloaded, picked_c = reloaded.choose_next("C", "C-1")
        self.assertEqual("C-1", picked_c.ref)
        self.assertTrue(reloaded.done)
        self.assertIsNone(reloaded.current_chooser())


if __name__ == "__main__":
    unittest.main()
