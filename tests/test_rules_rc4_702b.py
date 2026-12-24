"""Rule-Close-4 tests for CR 702 Batch B (702.124n, 702.134c, 702.149c, 702.168e, 702.196a/b)."""

from __future__ import annotations

import unittest
from unittest import mock

from common import add_fixture_permanent, keep_all, load_assets, make_session, pass_current, register_current_fixture_programs
from quorune.ability_fragments import (
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    ability_fragment_to_dict,
)
from quorune.attack_counter_triggers import (
    TRAINING_PLACED_COUNTERS_FIELD,
    TRAINING_RESOLVED_EVENT,
    AttackCounterTriggerOccurrence,
)
from quorune.beam_me_up import (
    BEAM_ME_UP_OPTION_ID,
    CANT_BE_BEAMED_UP_ANNOTATION,
    BeamMeUpError,
    BeamMeUpSpec,
    beam_me_up_cast_allowed,
    beam_me_up_leave_stack_destination,
    build_beam_me_up_option,
    commit_beam_me_up_return,
    compile_beam_me_up,
    creature_can_be_beamed_up,
    eligible_beam_me_up_creatures,
    is_beam_me_up_stack_item,
    mark_beam_me_up_stack_item,
    validate_beam_me_up_commit,
)
from quorune.cast_lifecycles import fixed_cast_lifecycle_resolution_destination
from quorune.commander_pairing import (
    PAIRING_CAPABILITY_BY_KIND,
    CommanderPairingDeclaration,
    CommanderPairingKind,
    PartnerReference,
    effective_partner_effect_matches,
    partner_effect_matches,
)
from quorune.errors import GameRuleError
from quorune.face_up_effect_model import TURN_FACE_UP_EVENT
from quorune.mentor import MENTOR_RESOLVED_EVENT, MentorTriggerOccurrence
from quorune.model import CardInstance, CombatState, StackItem
from quorune.morph import (
    DISGUISE_CAST_METHOD,
    MORPH_CAST_METHOD,
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MORPH_TURN_UP_X_ANNOTATION,
    TURN_UP_ANNOUNCED_X_FIELD,
    VariableXFaceDownMethodSpec,
    current_disguise_turn_up_x,
    current_morph_turn_up_x,
    face_down_characteristics,
    morph_face_down_annotation,
    morph_turn_up_x_annotation,
    public_face_down_status,
)
from quorune.rules import morph_actions
from quorune.rules.casting.additional_tap_costs import reject_unbound_cast_declarations
from quorune.rules.morph_actions import build_turn_face_up_offer, commit_turn_face_up
from quorune.rules.p2_morph_flip_triggers import (
    BANE_OF_THE_LIVING_SPEC,
    MorphFlipTriggerKind,
    collect_morph_flip_triggers,
)
from quorune.stack_counter import counter_stack_item
from quorune.zone_transitions import ZoneTransitionOwner
from native_database_fixture import native_database_teardown


def _combat_session(db, mishra, zimone, seed: int, *, prepared=None):
    session = make_session(
        db,
        mishra,
        zimone,
        players=4,
        seed=seed,
        prepared_rules_by_players=prepared,
        auto_pass_empty=False,
    )
    keep_all(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.state.priority_passes = []
    engine.state.phase_index = 5
    engine.state.phase = "combat"
    engine.state.step = "declare_attackers"
    engine.state.combat = CombatState()
    session.commands.clear()
    session.decisions.clear()
    return session


def _combat_creature(
    engine,
    name: str,
    *,
    power: int,
    toughness: int = 4,
    kinds: tuple[CombatKeywordTriggerKind, ...] = (),
    card_object: bool = False,
):
    fragments = [
        ability_fragment_to_dict(CombatKeywordTriggerSpec(kind=kind, amount=1))
        for kind in kinds
    ]
    ref = engine.create_token(
        "A",
        name=name,
        characteristics={
            "type_line": "Creature — Test",
            "power": str(power),
            "toughness": str(toughness),
            "ability_fragments": fragments,
        },
        temporary_keywords=("Haste",),
    )[0]
    card = engine._resolve_object("A", ref, zones={"battlefield"})
    if card_object:
        card.is_token = False
        card.object_kind = "card"
    return card


def _db_permanent(engine, db, name: str, *, ref: str, seat: str = "A") -> CardInstance:
    record = db.lookup(name)
    register_current_fixture_programs(
        db, engine.semantics, (record,), profile=engine.state.config.review_profile
    )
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
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["battlefield"].append(card.object_id)
    return card


def _order_current_triggers(session) -> None:
    decision = session.state.pending_decision
    if decision is None or decision.kind != "trigger.order":
        return
    refs = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
    result = session.act("pilot:A", {"a": "order", "triggers": refs})
    if not result.ok:
        raise AssertionError(result.summary)


def _resolve_stack(session) -> None:
    while session.state.stack or (
        session.state.pending_decision is not None
        and session.state.pending_decision.kind in {"trigger.order", "semantic.target"}
    ):
        decision = session.state.pending_decision
        if decision is None:
            session.engine._grant_priority(session.state.active_player)
            decision = session.state.pending_decision
        if decision is None:
            break
        if decision.kind == "trigger.order":
            _order_current_triggers(session)
            continue
        if decision.kind == "semantic.target":
            actor = decision.actor
            payload = decision.payload_by_actor.get(actor, {})
            candidates = payload.get("candidates") or payload.get("options") or ()
            if not candidates:
                raise AssertionError(f"Expected target candidate in {payload}")
            first = candidates[0]
            ref = first["id"] if isinstance(first, dict) else first
            result = session.act(f"pilot:{actor}", {"action_id": "choose", "targets": [ref]})
            if not result.ok:
                raise AssertionError(result.summary)
            continue
        if decision.kind == "priority":
            pass_current(session)
            continue
        raise AssertionError(f"Unexpected decision kind {decision.kind}")


class RulesRc4TrainingTests(unittest.TestCase):
    """CR 702.149c — live runtime emission for 'When this creature trains'."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_rc4_training_emits_event_only_when_plus_one_counters_placed(self):
        prepared = {}
        cases = (
            ("normal", None, CombatKeywordTriggerKind.TRAINING, 1, 1),
            ("doubled", "Doubling Season", CombatKeywordTriggerKind.TRAINING, 2, 1),
            ("prevented", "Solemnity", CombatKeywordTriggerKind.TRAINING, 0, 0),
            ("departed", "gone", CombatKeywordTriggerKind.TRAINING, 0, 0),
            ("dethrone", "Dethrone", CombatKeywordTriggerKind.DETHRONE, 1, 0),
        )
        for idx, (label, effect, kind, expected_counters, expected_events) in enumerate(cases):
            with self.subTest(case=label):
                session = _combat_session(self.db, self.mishra, self.zimone, 702149500 + idx, prepared=prepared)
                engine = session.engine
                if effect == "Dethrone":
                    engine.state.players["B"].life = 60
                elif effect and effect != "gone":
                    _db_permanent(engine, self.db, effect, ref=f"rc4-tr-eff-{idx}")
                source = _combat_creature(engine, "Trainee", power=2, kinds=(kind,), card_object=True)
                other = _combat_creature(engine, "Trainer", power=4)
                source_oid = source.object_id
                source_ref = source.ref
                source_logical = source.logical_object_id

                engine._issue_attackers()
                self.assertTrue(
                    session.act("pilot:A", {"a": "attack", "atk": {source.ref: "B", other.ref: "B"}}).ok
                )
                self.assertEqual(1, len(session.state.stack))
                trigger_item = session.state.stack[-1]
                if effect == "gone":
                    engine.move_card(source_oid, "graveyard")

                emitted: list[tuple[str, dict]] = []
                orig_programs = engine.semantics.programs_for_event
                orig_dispatch = engine._dispatch_semantic_event

                def fake_programs(event):
                    if event == TRAINING_RESOLVED_EVENT:
                        return [object()]
                    return orig_programs(event)

                def spy_dispatch(event, context, **kwargs):
                    if event == TRAINING_RESOLVED_EVENT:
                        emitted.append((event, dict(context)))
                        return None
                    return orig_dispatch(event, context, **kwargs)

                with mock.patch.object(engine.semantics, "programs_for_event", side_effect=fake_programs), \
                        mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
                    _resolve_stack(session)

                self.assertNotIn(TRAINING_PLACED_COUNTERS_FIELD, trigger_item.context)
                self.assertEqual(expected_events, len(emitted))
                if expected_events:
                    event_name, payload = emitted[0]
                    self.assertEqual(TRAINING_RESOLVED_EVENT, event_name)
                    self.assertEqual(source_ref, payload["card"])
                    self.assertEqual(source_logical, payload["card_object_identity"])
                    self.assertEqual("A", payload["controller"])
                    self.assertEqual(0, payload["instance_index"])
                    self.assertTrue(payload["occurrence_id"].startswith("training-resolved:"))
                if effect != "gone":
                    self.assertEqual(expected_counters, session.state.cards[source_oid].counters.get("+1/+1", 0))

    def test_rc4_training_countered_and_multi_instance_isolation(self):
        prepared = {}
        # Countered Training trigger must NOT emit TRAINING_RESOLVED_EVENT.
        session = _combat_session(self.db, self.mishra, self.zimone, 702149520, prepared=prepared)
        engine = session.engine
        source = _combat_creature(engine, "Trainee", power=2, kinds=(CombatKeywordTriggerKind.TRAINING,))
        other = _combat_creature(engine, "Trainer", power=4)
        engine._issue_attackers()
        self.assertTrue(
            session.act("pilot:A", {"a": "attack", "atk": {source.ref: "B", other.ref: "B"}}).ok
        )
        emitted: list[dict] = []
        orig_programs = engine.semantics.programs_for_event
        orig_dispatch = engine._dispatch_semantic_event

        def fake_programs(event):
            return [object()] if event == TRAINING_RESOLVED_EVENT else orig_programs(event)

        def spy_dispatch(event, context, **kwargs):
            if event == TRAINING_RESOLVED_EVENT:
                emitted.append(dict(context))
                return None
            return orig_dispatch(event, context, **kwargs)

        with mock.patch.object(engine.semantics, "programs_for_event", side_effect=fake_programs), \
                mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
            counter_stack_item(engine, session.state.stack[-1].ref, countered_by="B")
        self.assertEqual([], emitted)

        # Dual Training instances produce two distinct occurrence_ids.
        session2 = _combat_session(self.db, self.mishra, self.zimone, 702149521, prepared=prepared)
        engine2 = session2.engine
        source2 = _combat_creature(
            engine2,
            "Double Trainee",
            power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING, CombatKeywordTriggerKind.TRAINING),
        )
        other2 = _combat_creature(engine2, "Trainer", power=4)
        engine2._issue_attackers()
        self.assertTrue(
            session2.act("pilot:A", {"a": "attack", "atk": {source2.ref: "B", other2.ref: "B"}}).ok
        )
        _order_current_triggers(session2)
        self.assertEqual(2, len(session2.state.stack))
        emitted2: list[dict] = []
        orig_programs2 = engine2.semantics.programs_for_event
        orig_dispatch2 = engine2._dispatch_semantic_event

        def fake_programs2(event):
            return [object()] if event == TRAINING_RESOLVED_EVENT else orig_programs2(event)

        def spy_dispatch2(event, context, **kwargs):
            if event == TRAINING_RESOLVED_EVENT:
                emitted2.append(dict(context))
                return None
            return orig_dispatch2(event, context, **kwargs)

        with mock.patch.object(engine2.semantics, "programs_for_event", side_effect=fake_programs2), \
                mock.patch.object(engine2, "_dispatch_semantic_event", side_effect=spy_dispatch2):
            _resolve_stack(session2)

        self.assertEqual(2, len(emitted2))
        self.assertEqual({0, 1}, {row["instance_index"] for row in emitted2})
        self.assertEqual(2, len({row["occurrence_id"] for row in emitted2}))
        self.assertEqual(2, session2.state.cards[source2.object_id].counters.get("+1/+1", 0))


class RulesRc4MentorTests(unittest.TestCase):
    """CR 702.134c — live runtime emission for 'whenever a creature mentors another creature'."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _attack_with_mentor(self, seed: int, *, effect: str | None = None, prepared=None):
        session = _combat_session(self.db, self.mishra, self.zimone, seed, prepared=prepared)
        engine = session.engine
        if effect and effect not in {"source_gone", "target_gone", "countered"}:
            _db_permanent(engine, self.db, effect, ref=f"rc4-mn-eff-{seed}")
        mentor = _combat_creature(engine, "Mentor", power=4, kinds=(CombatKeywordTriggerKind.MENTOR,), card_object=True)
        student = _combat_creature(engine, "Student", power=2, card_object=True)
        engine._issue_attackers()
        self.assertTrue(
            session.act("pilot:A", {"a": "attack", "atk": {mentor.ref: "B", student.ref: "B"}}).ok
        )
        self.assertEqual(1, len(session.state.stack))
        item = session.state.stack[-1]
        # Announce the legal student target through the pending semantic.target decision.
        decision = session.state.pending_decision
        if decision is not None and decision.kind == "semantic.target":
            result = session.act("pilot:A", {"action_id": "choose", "targets": [student.ref]})
            self.assertTrue(result.ok, result.summary)
        return session, mentor, student, item

    def test_rc4_mentor_emits_source_target_pair_and_survives_prevention_and_departure(self):
        prepared = {}
        cases = (
            ("normal", None, 1, 1),
            ("prevented_still_triggers", "Solemnity", 0, 1),
            ("source_departed_still_triggers", "source_gone", 1, 1),
            ("target_departed_fizzles", "target_gone", 0, 0),
            ("countered_no_trigger", "countered", 0, 0),
        )
        for idx, (label, effect, expected_counters, expected_events) in enumerate(cases):
            with self.subTest(case=label):
                session, mentor, student, item = self._attack_with_mentor(
                    702134500 + idx, effect=effect, prepared=prepared
                )
                engine = session.engine
                mentor_ref = mentor.ref
                mentor_logical = mentor.logical_object_id
                student_ref = student.ref
                student_oid = student.object_id
                if effect == "source_gone":
                    engine.move_card(mentor.object_id, "graveyard")
                elif effect == "target_gone":
                    engine.move_card(student_oid, "graveyard")

                emitted: list[tuple[str, dict]] = []
                orig_programs = engine.semantics.programs_for_event
                orig_dispatch = engine._dispatch_semantic_event

                def fake_programs(event):
                    return [object()] if event == MENTOR_RESOLVED_EVENT else orig_programs(event)

                def spy_dispatch(event, context, **kwargs):
                    if event == MENTOR_RESOLVED_EVENT:
                        emitted.append((event, dict(context)))
                        return None
                    return orig_dispatch(event, context, **kwargs)

                with mock.patch.object(engine.semantics, "programs_for_event", side_effect=fake_programs), \
                        mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
                    if effect == "countered":
                        counter_stack_item(engine, item.ref, countered_by="B")
                    else:
                        _resolve_stack(session)

                self.assertEqual(expected_events, len(emitted))
                if expected_events:
                    event_name, payload = emitted[0]
                    self.assertEqual(MENTOR_RESOLVED_EVENT, event_name)
                    self.assertEqual(mentor_ref, payload["card"])
                    self.assertEqual(mentor_logical, payload["card_object_identity"])
                    self.assertEqual(student_ref, payload["target"])
                    self.assertEqual("A", payload["controller"])
                    self.assertEqual(item.ref, payload["resolved_ability"])
                if effect != "target_gone":
                    self.assertEqual(expected_counters, session.state.cards[student_oid].counters.get("+1/+1", 0))


class RulesRc4DisguiseXTests(unittest.TestCase):
    """CR 702.168e — Disguise {X} binds X for other abilities on the permanent."""

    def test_rc4_disguise_x_binds_for_other_abilities_and_isolates_methods(self):
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=702168500, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            state = engine.state
            engine.permissions.invalidate_current()
            state.pending_decision = None
            state.stack.clear()

            spec = VariableXFaceDownMethodSpec.from_cost("{X}{X}{U}", method=DISGUISE_CAST_METHOD)
            card = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="rc4-disguise-x")
            state.timestamp_sequence = max(state.timestamp_sequence, card.zone_timestamp)
            card.face_down = True
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(DISGUISE_CAST_METHOD)
            card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)
            self.assertEqual(["Ward {2}"], public_face_down_status(card)[1]["abilities"])
            state.players["A"].mana_pool["U"] = 1
            state.players["A"].mana_pool["C"] = 4

            captured_events: list[dict] = []
            orig_dispatch = engine._dispatch_semantic_event

            def spy_dispatch(event, context, **kwargs):
                if event == TURN_FACE_UP_EVENT:
                    captured_events.append(dict(context))
                return orig_dispatch(event, context, **kwargs)

            with mock.patch.object(morph_actions, "_eligible_spec", return_value=spec), \
                    mock.patch.object(engine, "_dispatch_semantic_event", side_effect=spy_dispatch):
                offer = build_turn_face_up_offer(engine, "A", card, method=DISGUISE_CAST_METHOD, announced_x=2)
                self.assertIsNotNone(offer)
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
            self.assertEqual(2, current_disguise_turn_up_x(card))
            self.assertEqual(2, current_morph_turn_up_x(card))
            self.assertNotIn(MORPH_FACE_DOWN_ANNOTATION, card.annotations)
            self.assertEqual(1, len(captured_events))
            self.assertEqual(2, captured_events[0][TURN_UP_ANNOUNCED_X_FIELD])

            # Another ability referencing X (p2_morph_flip_triggers uses_announced_x=True)
            # reads X=2 from TURN_FACE_UP_EVENT facts AND via fallback to current_morph_turn_up_x.
            with mock.patch(
                "quorune.rules.p2_morph_flip_triggers.match_morph_flip_spec_for_card",
                return_value=BANE_OF_THE_LIVING_SPEC,
            ):
                from_event = collect_morph_flip_triggers(
                    engine,
                    {
                        "object_id": card.object_id,
                        "logical_object_id": card.logical_object_id,
                        "controller": "A",
                        TURN_UP_ANNOUNCED_X_FIELD: 2,
                    },
                )
                from_fallback = collect_morph_flip_triggers(
                    engine,
                    {
                        "object_id": card.object_id,
                        "logical_object_id": card.logical_object_id,
                        "controller": "A",
                    },
                )
            self.assertEqual(2, from_event[0]["binding"]["announced_x"])
            self.assertEqual(2, from_fallback[0]["binding"]["announced_x"])
            self.assertEqual(
                MorphFlipTriggerKind.ALL_CREATURES_MINUS_X.value,
                from_fallback[0]["binding"]["kind"],
            )

            # Morph-turned-up annotation must NOT leak into current_disguise_turn_up_x.
            card.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
                card, method=MORPH_CAST_METHOD, announced_x=3
            )
            self.assertEqual(3, current_morph_turn_up_x(card))
            self.assertIsNone(current_disguise_turn_up_x(card))

            # Zone change clears linked X (CR 400.7).
            ZoneTransitionOwner(engine).move_card(card.object_id, "graveyard", reason="rc4_zone_reset")
            self.assertNotIn(MORPH_TURN_UP_X_ANNOTATION, card.annotations)
            self.assertIsNone(current_disguise_turn_up_x(card))
        finally:
            db.close()


class RulesRc4BeamMeUpTests(unittest.TestCase):
    """CR 702.196a & 702.196b — Beam me up alternative cost, restriction, and exile."""

    def test_rc4_beam_me_up_spec_parse_and_type_zone_gates(self):
        for line, canonical, generic, colors in (
            ("Beam me up {0}", "{0}", 0, {}),
            ("Beam me up {1}{U}.", "{1}{U}", 1, {"U": 1}),
            ("Beam me up {2}{B}{B}", "{2}{B}{B}", 2, {"B": 2}),
        ):
            with self.subTest(line=line):
                spec = compile_beam_me_up(line)
                self.assertIsNotNone(spec)
                self.assertEqual(canonical, spec.cost_text)
                self.assertEqual(generic, spec.generic)
                self.assertEqual(spec, BeamMeUpSpec.from_dict(spec.to_dict()))
                for color in "WUBRGC":
                    self.assertEqual(colors.get(color, 0), spec.requirements[color])

        for bad in (
            "Beam me up {X}{U}",
            "Beam me up {W/U}",
            "Beam me up {U/P}",
            "Beam me up {S}",
            "Beam me up—Pay 2 life.",
            "Beam me up {1} extra",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(compile_beam_me_up(bad))

        self.assertTrue(beam_me_up_cast_allowed("Instant", origin="graveyard"))
        self.assertTrue(beam_me_up_cast_allowed("Legendary Sorcery", origin="graveyard"))
        self.assertFalse(beam_me_up_cast_allowed("Instant", origin="hand"))
        self.assertFalse(beam_me_up_cast_allowed("Instant", origin="exile"))
        self.assertFalse(beam_me_up_cast_allowed("Creature — Human", origin="graveyard"))

    def test_rc4_beam_me_up_return_owner_hand_and_cant_be_beamed_up(self):
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=702196500, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            spec = BeamMeUpSpec.from_cost("{1}{U}")

            spell = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="rc4-bmu-spell")
            ZoneTransitionOwner(engine).move_card(spell.object_id, "graveyard", reason="rc4_setup")

            # Stolen creature: owned by B, controlled by A -> returns to owner B's hand!
            stolen = add_fixture_permanent(engine, db, seat="B", name="Grizzly Bears", ref="rc4-bmu-stolen")
            stolen.controller = "A"
            # Creature that can't be beamed up (CR 702.196b).
            blocked = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="rc4-bmu-blocked")
            blocked.annotations[CANT_BE_BEAMED_UP_ANNOTATION] = True
            # Opponent's creature cannot be used.
            opp = add_fixture_permanent(engine, db, seat="B", name="Grizzly Bears", ref="rc4-bmu-opp")

            self.assertTrue(creature_can_be_beamed_up(stolen))
            self.assertFalse(creature_can_be_beamed_up(blocked))
            eligible_ids = {c.object_id for c in eligible_beam_me_up_creatures(engine, "A")}
            self.assertIn(stolen.object_id, eligible_ids)
            self.assertNotIn(blocked.object_id, eligible_ids)
            self.assertNotIn(opp.object_id, eligible_ids)

            with self.assertRaises(BeamMeUpError):
                build_beam_me_up_option(
                    engine, "A", spell, spec, return_creature_id=blocked.object_id, resulting_type_line="Instant"
                )
            with self.assertRaises(BeamMeUpError):
                commit_beam_me_up_return(engine, "A", blocked)

            option = build_beam_me_up_option(
                engine, "A", spell, spec, return_creature_id=stolen.object_id, resulting_type_line="Instant"
            )
            self.assertEqual(BEAM_ME_UP_OPTION_ID, option["id"])
            validated = validate_beam_me_up_commit(
                engine, "A", spell, spec, option, resulting_type_line="Instant"
            )
            self.assertIs(validated, stolen)

            # Mutating to cant_be_beamed_up before commit fails closed.
            stolen.annotations[CANT_BE_BEAMED_UP_ANNOTATION] = True
            with self.assertRaises(BeamMeUpError):
                validate_beam_me_up_commit(
                    engine, "A", spell, spec, option, resulting_type_line="Instant"
                )
            del stolen.annotations[CANT_BE_BEAMED_UP_ANNOTATION]

            # Paying the return cost returns stolen creature to OWNER B's hand.
            moved = commit_beam_me_up_return(engine, "A", validated)
            self.assertEqual("hand", moved.zone)
            self.assertIn(stolen.object_id, engine.state.players["B"].zones["hand"])
            self.assertNotIn(stolen.object_id, engine.state.players["A"].zones["hand"])

            # Stale receipt fails closed.
            with self.assertRaises(BeamMeUpError):
                validate_beam_me_up_commit(
                    engine, "A", spell, spec, option, resulting_type_line="Instant"
                )
        finally:
            db.close()

    def test_rc4_beam_me_up_exiles_on_resolve_and_on_counter(self):
        db, mishra, zimone = load_assets()
        try:
            session = make_session(db, mishra, zimone, players=4, seed=702196501, auto_pass_empty=False)
            keep_all(session)
            engine = session.engine
            spec = BeamMeUpSpec.from_cost("{U}")

            card = add_fixture_permanent(engine, db, seat="A", name="Grizzly Bears", ref="rc4-bmu-cast")
            engine.state.players["A"].zones["battlefield"].remove(card.object_id)
            card.zone = "stack"
            card.zone_change_counter += 1
            item = StackItem(
                stack_id="stack-rc4-bmu-1",
                ref="S-BMU-1",
                kind="spell",
                controller="A",
                label="Beam Spell",
                source_object_id=card.object_id,
                card_object_id=card.object_id,
                visibility=["A", "B", "C", "D"],
            )
            mark_beam_me_up_stack_item(item, spec)
            self.assertTrue(is_beam_me_up_stack_item(item))
            self.assertEqual("exile", beam_me_up_leave_stack_destination(item, "graveyard"))
            self.assertEqual("exile", beam_me_up_leave_stack_destination(item, "hand"))
            self.assertEqual("exile", fixed_cast_lifecycle_resolution_destination(item, "graveyard"))

            # Countered Beam me up spell (even with a tuck/library counter destination) goes to exile!
            engine.state.stack.append(item)
            counter_stack_item(
                engine,
                item.ref,
                countered_by="B",
                counter_destination="library_top",
            )
            self.assertEqual("exile", engine.state.cards[card.object_id].zone)

            # Unbound Beam me up declarations remain rejected by the casting security guard.
            for unbound in ({"id": "cast+beam_me_up"}, {"payment": "beam_me_up_return"}):
                with self.subTest(unbound=unbound):
                    with self.assertRaisesRegex(ValueError, "Beam me up"):
                        reject_unbound_cast_declarations(unbound)
        finally:
            db.close()


class RulesRc4PartnerReferenceTests(unittest.TestCase):
    """CR 702.124n — exact named vs aggregate partner ability references."""

    def test_rc4_partner_reference_matching_exact_and_aggregate_matrix(self):
        k = CommanderPairingKind
        generic_kinds = {
            k.PARTNER,
            k.PARTNER_WITH,
            k.PARTNER_CHARACTER_SELECT,
            k.PARTNER_FATHER_AND_SON,
            k.PARTNER_FRIENDS_FOREVER,
            k.PARTNER_SURVIVORS,
        }
        for actual in k:
            decl = CommanderPairingDeclaration(
                actual,
                PAIRING_CAPABILITY_BY_KIND[actual],
                f"prog:{actual.value}",
                "Pir, Imaginative Rascal" if actual is k.PARTNER_WITH else None,
            )
            with self.subTest(actual=actual):
                self.assertEqual(
                    actual in generic_kinds,
                    partner_effect_matches(PartnerReference(), decl),
                )
                self.assertTrue(partner_effect_matches(PartnerReference(actual), decl))
                for requested in k:
                    self.assertEqual(
                        actual is requested,
                        partner_effect_matches(PartnerReference(requested), decl),
                    )
        # Named Partner with is case-insensitive and rejects other names.
        pw = CommanderPairingDeclaration(
            k.PARTNER_WITH,
            PAIRING_CAPABILITY_BY_KIND[k.PARTNER_WITH],
            "prog:pw",
            "Pir, Imaginative Rascal",
        )
        self.assertTrue(partner_effect_matches(PartnerReference(k.PARTNER_WITH, "pir, imaginative rascal"), pw))
        self.assertFalse(partner_effect_matches(PartnerReference(k.PARTNER_WITH, "Toothy, Imaginary Friend"), pw))
        # Fail-closed on empty, None, and duplicate keys.
        self.assertFalse(effective_partner_effect_matches(PartnerReference(), ()))
        self.assertFalse(effective_partner_effect_matches(PartnerReference(), None))
        self.assertFalse(effective_partner_effect_matches(PartnerReference(), (pw, pw)))


if __name__ == "__main__":
    unittest.main()
