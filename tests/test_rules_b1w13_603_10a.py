"""B1-w13 live conformance tests for CR 603.10a plus CR 603.1a/603.1b runtime hooks.

Every test method uses a globally unique `test_b1w13_*` name.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from common import keep_all, load_assets, make_session
from quorune.compiler.trigger_event_vocabulary import FixedCounterTriggerEvent
from quorune.gift_card_model import GIFT_CARD_PROMISE_FIELD, GiftCardPromise
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import register_generated_programs
from quorune.record import checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram
from quorune.stack_counter import counter_stack_item, stack_item_can_be_countered
from quorune.trigger_discovery import dispatch_semantic_event
from quorune.turn_history import all_event_kinds_occurred_this_turn
from quorune.turn_history_model import TurnHistory, TurnHistoryEvent
from quorune.zone_object_state import mark_card_manifested
from quorune.zone_trigger_events import (
    VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
    ZoneTransitionKind,
    ZoneTriggerEventError,
    normalized_zone_trigger_events,
)
from quorune.zone_trigger_processing import _committed_entry_context
from quorune.zone_transition_model import DepartureTriggerSnapshot, ZoneDepartureSnapshot
from tests.test_zone_trigger_events import occurrence


class B1w13LookbackAndTriggerHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _add_card(
        self,
        session,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str,
        controller: str | None = None,
        public: bool = False,
        face_down: bool = False,
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        viewers = list(engine.seats) if public and not face_down else []
        card = CardInstance(
            object_id=f"b1w13:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=controller or seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=viewers,
            revealed_to=list(viewers),
            face_down=face_down,
        )
        engine.state.cards[card.object_id] = card
        if zone != "stack":
            engine.state.players[seat if zone != "battlefield" else (controller or seat)].zones[zone].append(
                card.object_id
            )
        if face_down and zone == "battlefield":
            mark_card_manifested(card, controller=controller or seat, cloaked=False)
        if not any(
            p.trust_level == "trusted"
            for p in engine.semantics.programs_for_oracle(record.oracle_id)
        ):
            register_generated_programs(
                self.db,
                engine.semantics,
                (record,),
                trust_level="provisional",
                capability_registry=self.capabilities,
                capability_profile=engine.state.config.review_profile,
                promote_exact_runtime_handlers=True,
                promote_exact_capability_declarations=True,
            )
        return card

    @staticmethod
    def _register_trigger(
        engine,
        card: CardInstance,
        *,
        suffix: str,
        active_zone: str,
        event: str,
        provenance: dict | None = None,
        event_condition: dict | None = None,
    ) -> str:
        key = f"{card.oracle_id}:b1w13:{suffix}"
        engine.semantics.put(
            SemanticProgram(
                key=key,
                label=key,
                oracle_id=card.oracle_id,
                ability_id=f"b1w13:{suffix}",
                active_zone=active_zone,
                event=event,
                event_condition=event_condition,
                effects=[],
                provenance=provenance or {},
            )
        )
        return key

    @staticmethod
    def _queued_triggers(engine, label: str):
        return [
            item
            for batch in engine.state.pending_trigger_batches
            for item in batch.items
            if item.label == label
        ]

    # --- CR 603.10a: Pure model, vocabulary, and fingerprint preservation ---

    def test_b1w13_603_10a_model_all_four_clauses_and_fingerprint_preservation(self) -> None:
        self.assertEqual(
            VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
            FixedCounterTriggerEvent.VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY.value,
        )

        # Omitted origin_visible_to_all stays absent from serialized form.
        default_occ = occurrence(origin="exile", destination="hand")
        self.assertNotIn("origin_visible_to_all", default_occ.to_dict())
        self.assertNotIn(
            VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
            {e.kind for e in normalized_zone_trigger_events(default_occ)},
        )

        # Non-boolean value fails closed.
        with self.assertRaises(ZoneTriggerEventError):
            occurrence(origin="exile", destination="hand", origin_visible_to_all="yes")  # type: ignore[arg-type]

        # All 4 CR 603.10a look-back clauses emit source_timing="before" with pre-move facts.
        cases = (
            (
                "ltb",
                occurrence(
                    origin="battlefield",
                    destination="exile",
                    previous_controller="B",
                    current_controller="A",
                ),
                "permanent.leave",
            ),
            (
                "sacrifice",
                occurrence(
                    origin="battlefield",
                    destination="graveyard",
                    previous_controller="B",
                    current_controller="A",
                    transition_kind=ZoneTransitionKind.SACRIFICE,
                ),
                "permanent.sacrificed",
            ),
            (
                "leave_graveyard",
                occurrence(
                    origin="graveyard",
                    destination="exile",
                    previous_controller="B",
                    current_controller="A",
                ),
                "card.leave_graveyard",
            ),
            (
                "visible_to_hand",
                occurrence(
                    origin="exile",
                    destination="hand",
                    previous_controller="B",
                    current_controller="A",
                    origin_visible_to_all=True,
                ),
                VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
            ),
            (
                "visible_to_library",
                occurrence(
                    origin="command",
                    destination="library",
                    previous_controller="B",
                    current_controller="A",
                    origin_visible_to_all=True,
                ),
                VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
            ),
        )
        for name, occ, expected_kind in cases:
            with self.subTest(clause=name):
                events = {e.kind: e for e in normalized_zone_trigger_events(occ)}
                self.assertIn(expected_kind, events)
                event = events[expected_kind]
                self.assertEqual("before", event.source_timing)
                self.assertEqual("B", event.context["previous_controller"])
                self.assertEqual("B", event.context["controller"])
                self.assertEqual(occ.previous_logical_object_id, event.context["card_object_identity"])
                self.assertNotIn("library_position", event.context)

        # Negative: origin_visible_to_all=False suppresses visible-to-hand/library event.
        for dest in ("hand", "library"):
            hidden = occurrence(origin="exile", destination=dest, origin_visible_to_all=False)
            self.assertNotIn(
                VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
                {e.kind for e in normalized_zone_trigger_events(hidden)},
            )

    # --- CR 603.10a: Live engine across all public origins + interaction ---

    def test_b1w13_603_10a_live_public_origins_to_hand_and_library(self) -> None:
        session = self._session(60310001, players=2)
        engine = session.engine

        watcher = self._add_card(
            session, seat="A", name="Sol Ring", ref="b1w13-watcher", zone="battlefield", public=True
        )
        visible_label = self._register_trigger(
            engine,
            watcher,
            suffix="vis-hl",
            active_zone="battlefield",
            event=VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
        )
        leave_gy_label = self._register_trigger(
            engine,
            watcher,
            suffix="leave-gy",
            active_zone="battlefield",
            event="card.leave_graveyard",
        )
        sac_label = self._register_trigger(
            engine,
            watcher,
            suffix="sac",
            active_zone="battlefield",
            event="permanent.sacrificed",
        )

        # 1. Battlefield (owned by A, controlled by B) -> hand and library.
        for index, dest in enumerate(("hand", "library"), start=1):
            perm = self._add_card(
                session,
                seat="A",
                controller="B",
                name="Mountain",
                ref=f"b1w13-bf-{dest}-{index}",
                zone="battlefield",
                public=True,
            )
            prior_id = perm.logical_object_id
            engine.move_card(perm.object_id, dest, controller="A", semantic_events=True)
            items = [
                item for item in self._queued_triggers(engine, visible_label)
                if item["context"]["card"] == perm.ref
            ]
            self.assertEqual(1, len(items), f"battlefield->{dest} should trigger look-back")
            ctx = items[0]["context"]
            self.assertEqual("battlefield", ctx["from"])
            self.assertEqual(dest, ctx["to"])
            self.assertEqual("A", ctx["owner"])
            self.assertEqual("B", ctx["previous_controller"])
            self.assertEqual(prior_id, ctx["card_object_identity"])
            self.assertNotIn("library_position", ctx)

        # 2. Exile (face-up) -> hand and library.
        for dest in ("hand", "library"):
            exiled = self._add_card(
                session,
                seat="A",
                controller="B",
                name="Mountain",
                ref=f"b1w13-ex-{dest}",
                zone="exile",
                public=True,
            )
            prior_id = exiled.logical_object_id
            engine.move_card(exiled.object_id, dest, controller="A", semantic_events=True)
            items = [
                item for item in self._queued_triggers(engine, visible_label)
                if item["context"]["card"] == exiled.ref
            ]
            self.assertEqual(1, len(items), f"exile->{dest} should trigger look-back")
            self.assertEqual("exile", items[0]["context"]["from"])
            self.assertEqual(dest, items[0]["context"]["to"])
            self.assertEqual(prior_id, items[0]["context"]["card_object_identity"])

        # 3. Command (face-up) -> hand and library.
        for dest in ("hand", "library"):
            cmd = self._add_card(
                session,
                seat="A",
                controller="A",
                name="Mountain",
                ref=f"b1w13-cmd-{dest}",
                zone="command",
                public=True,
            )
            prior_id = cmd.logical_object_id
            engine.move_card(cmd.object_id, dest, controller="A", semantic_events=True)
            items = [
                item for item in self._queued_triggers(engine, visible_label)
                if item["context"]["card"] == cmd.ref
            ]
            self.assertEqual(1, len(items), f"command->{dest} should trigger look-back")
            self.assertEqual("command", items[0]["context"]["from"])
            self.assertEqual(dest, items[0]["context"]["to"])
            self.assertEqual(prior_id, items[0]["context"]["card_object_identity"])

        # 4. Graveyard -> hand emits BOTH card.leave_graveyard AND object.put_into_hand_or_library.
        gy_card = self._add_card(
            session, seat="A", name="Mountain", ref="b1w13-gy-hand", zone="graveyard", public=True
        )
        gy_prior_id = gy_card.logical_object_id
        engine.move_card(gy_card.object_id, "hand", controller="A", semantic_events=True)
        self.assertEqual(
            [gy_prior_id],
            [
                item["context"]["card_object_identity"]
                for item in self._queued_triggers(engine, leave_gy_label)
                if item["context"]["card"] == gy_card.ref
            ],
        )
        self.assertEqual(
            [gy_prior_id],
            [
                item["context"]["card_object_identity"]
                for item in self._queued_triggers(engine, visible_label)
                if item["context"]["card"] == gy_card.ref
            ],
        )

        # 5. Stack (face-up) -> hand triggers look-back.
        stack_card = self._add_card(
            session, seat="A", controller="B", name="Mountain", ref="b1w13-stack-hand", zone="stack", public=True
        )
        stack_item = StackItem(
            stack_id="b1w13:stack-1",
            ref="S901",
            kind="spell",
            controller="B",
            label=stack_card.printed_name,
            card_object_id=stack_card.object_id,
            visibility=list(engine.seats),
        )
        engine.state.stack.append(stack_item)
        stack_prior_id = stack_card.logical_object_id
        engine.move_card(stack_card.object_id, "hand", controller="A", semantic_events=True)
        stack_items = [
            item for item in self._queued_triggers(engine, visible_label)
            if item["context"]["card"] == stack_card.ref
        ]
        self.assertEqual(1, len(stack_items))
        self.assertEqual("stack", stack_items[0]["context"]["from"])
        self.assertEqual("hand", stack_items[0]["context"]["to"])
        self.assertEqual("B", stack_items[0]["context"]["previous_controller"])
        self.assertEqual(stack_prior_id, stack_items[0]["context"]["card_object_identity"])

        # 6. Sacrifice clause live check with pre-move controller.
        sac_perm = self._add_card(
            session,
            seat="A",
            controller="B",
            name="Mountain",
            ref="b1w13-sac-perm",
            zone="battlefield",
            public=True,
        )
        sac_prior_id = sac_perm.logical_object_id
        engine.move_card(
            sac_perm.object_id,
            "graveyard",
            controller="A",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sac_items = self._queued_triggers(engine, sac_label)
        self.assertEqual(1, len(sac_items))
        self.assertEqual("B", sac_items[0]["context"]["previous_controller"])
        self.assertEqual(sac_prior_id, sac_items[0]["context"]["card_object_identity"])

    def test_b1w13_603_10a_self_trigger_leaving_exile_preserves_previous_controller(self) -> None:
        session = self._session(60310002, players=2)
        engine = session.engine

        self_card = self._add_card(
            session,
            seat="A",
            controller="B",
            name="Sensei's Divining Top",
            ref="b1w13-self-exile",
            zone="exile",
            public=True,
        )
        self_label = self._register_trigger(
            engine,
            self_card,
            suffix="self-vis-hl",
            active_zone="exile",
            event=f"{VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT}.self",
        )
        prior_id = self_card.logical_object_id
        engine.move_card(self_card.object_id, "hand", controller="A", semantic_events=True)
        items = self._queued_triggers(engine, self_label)
        self.assertEqual(1, len(items))
        self.assertEqual("B", items[0].controller)
        self.assertEqual(prior_id, items[0]["context"]["card_object_identity"])

    # --- CR 603.10a: Hidden-zone and face-down privacy negatives ---

    def test_b1w13_603_10a_face_down_and_hidden_origins_do_not_trigger_or_leak(self) -> None:
        session = self._session(60310003, players=2)
        engine = session.engine

        watcher = self._add_card(
            session, seat="A", name="Sol Ring", ref="b1w13-priv-watcher", zone="battlefield", public=True
        )
        visible_label = self._register_trigger(
            engine,
            watcher,
            suffix="priv-vis-hl",
            active_zone="battlefield",
            event=VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
        )

        # Face-down battlefield -> hand / library must NOT trigger.
        for dest in ("hand", "library"):
            fd_bf = self._add_card(
                session,
                seat="B",
                name="Mountain",
                ref=f"b1w13-fd-bf-{dest}",
                zone="battlefield",
                face_down=True,
            )
            engine.move_card(fd_bf.object_id, dest, controller="B", semantic_events=True)

        # Face-down exile -> hand / library must NOT trigger or leak ref to A.
        fd_exile = self._add_card(
            session,
            seat="B",
            name="Mountain",
            ref="b1w13-fd-exile-secret",
            zone="exile",
            face_down=True,
        )
        engine.move_card(fd_exile.object_id, "hand", controller="B", semantic_events=True)

        # Hidden hand -> library and library -> hand must NOT trigger or leak ref to A.
        hand_secret = self._add_card(
            session, seat="B", name="Sol Ring", ref="b1w13-hand-secret", zone="hand"
        )
        engine.move_card(hand_secret.object_id, "library", controller="B", semantic_events=True)

        lib_secret = self._add_card(
            session, seat="B", name="Sol Ring", ref="b1w13-lib-secret", zone="library"
        )
        engine.move_card(lib_secret.object_id, "hand", controller="B", semantic_events=True)

        self.assertEqual([], self._queued_triggers(engine, visible_label))

        opponent_packet = json.dumps(session.packet("pilot:A", full=True), sort_keys=True)
        for secret_ref in (fd_exile.ref, hand_secret.ref, lib_secret.ref):
            self.assertNotIn(secret_ref, opponent_packet)

    # --- CR 603.10a: Deterministic replay verification ---

    def test_b1w13_603_10a_replay_roundtrip_with_visible_lookback_move(self) -> None:
        session = self._session(60310004, players=2)
        engine = session.engine

        watcher = self._add_card(
            session, seat="A", name="Sol Ring", ref="b1w13-rep-watcher", zone="battlefield", public=True
        )
        visible_label = self._register_trigger(
            engine,
            watcher,
            suffix="rep-vis-hl",
            active_zone="battlefield",
            event=VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
        )
        perm = self._add_card(
            session,
            seat="A",
            controller="B",
            name="Sensei's Divining Top",
            ref="b1w13-rep-perm",
            zone="battlefield",
            public=True,
        )
        otawara = self._add_card(
            session,
            seat="A",
            name="Otawara, Soaring City",
            ref="b1w13-rep-otawara",
            zone="hand",
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.started = True
        engine.state.players["A"].mana_pool.update({"U": 1, "C": 3})
        engine._grant_priority("A")
        engine.pump()

        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        otawara_action = next(
            row["id"] for row in actions
            if row["id"].startswith(f"activate:{otawara.ref}:")
        )
        act_res = session.act(
            "pilot:A",
            {"action_id": otawara_action, "targets": [perm.ref], "pay": "auto"},
        )
        self.assertTrue(act_res.ok, act_res.summary)
        for _ in range(10):
            if engine.state.cards[perm.object_id].zone == "hand":
                break
            actor = engine.state.priority_player
            if actor is None:
                break
            res = session.act(f"pilot:{actor}", {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)

        self.assertEqual("hand", engine.state.cards[perm.object_id].zone)
        observed = [
            item
            for item in (
                *engine.state.stack,
                *[queued for batch in engine.state.pending_trigger_batches for queued in batch.items],
            )
            if item.label == visible_label
        ]
        self.assertEqual(
            [perm.ref],
            [item.context["card"] for item in observed],
        )

        # Verify authoritative checkpoint envelope roundtrip + deterministic replay.
        saved_envelope = checkpoint_envelope(session.state)
        self.assertIsNotNone(saved_envelope)
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "b1w13-603-10a-replay"
            session.save(rec)
            result = replay_record(rec, self.db, verify=True)
            self.assertTrue(result["ok"], result)

    # --- CR 702.174b: Permanent Gift ETB promise propagation hook ---

    def test_b1w13_702_174b_gift_entry_context(self) -> None:
        session = self._session(70217402, players=2)
        engine = session.engine

        # Verify the _committed_entry_context hook surfaces gift_cost_paid and
        # gift_recipient when GIFT_CARD_PROMISE_FIELD is present on the entering
        # permanent (note: zone_object_state.reset_card_after_zone_change must
        # retain GIFT_CARD_PROMISE_FIELD across stack->battlefield for full live
        # promotion of CR 702.174b).
        promised = self._add_card(
            session, seat="A", name="Mountain", ref="b1w13-gift-promised", zone="battlefield", public=True
        )
        promised.annotations[GIFT_CARD_PROMISE_FIELD] = GiftCardPromise(recipient="B").to_dict()
        promised_dep = ZoneDepartureSnapshot(
            origin="stack",
            controller="A",
            logical_object_id=promised.logical_object_id,
            characteristics={"type_line": "Land — Mountain"},
            attachments=(),
            attached_to=None,
            trigger_sources=DepartureTriggerSnapshot(),
        )
        promised_occ = occurrence(
            object_id=promised.object_id,
            card_ref=promised.ref,
            owner="A",
            origin="stack",
            destination="battlefield",
            previous_controller="A",
            current_controller="A",
            previous_logical_object_id=promised.logical_object_id,
            current_logical_object_id=promised.logical_object_id,
            zone_change_counter=promised.zone_change_counter,
        )
        promised_ctx = _committed_entry_context(engine, {"card": promised.ref}, promised, promised_occ)
        self.assertIs(promised_ctx.get("gift_cost_paid"), True)
        self.assertEqual("B", promised_ctx.get("gift_recipient"))
        self.assertEqual("stack", promised_dep.origin)

        # Unpromised gift (recipient=None) must NOT surface either field.
        unpromised = self._add_card(
            session, seat="A", name="Mountain", ref="b1w13-gift-unpromised", zone="battlefield", public=True
        )
        unpromised.annotations[GIFT_CARD_PROMISE_FIELD] = GiftCardPromise(recipient=None).to_dict()
        unpromised_occ = occurrence(
            object_id=unpromised.object_id,
            card_ref=unpromised.ref,
            owner="A",
            origin="stack",
            destination="battlefield",
            previous_controller="A",
            current_controller="A",
            previous_logical_object_id=unpromised.logical_object_id,
            current_logical_object_id=unpromised.logical_object_id,
            zone_change_counter=unpromised.zone_change_counter,
        )
        unpromised_ctx = _committed_entry_context(engine, {"card": unpromised.ref}, unpromised, unpromised_occ)
        self.assertNotIn("gift_cost_paid", unpromised_ctx)
        self.assertNotIn("gift_recipient", unpromised_ctx)

    # --- CR 603.1a: Triggered ability cant_be_countered propagation ---

    def test_b1w13_603_1a_triggered_ability_cant_be_countered_runtime_hook(self) -> None:
        session = self._session(60301101, players=2)
        engine = session.engine

        source = self._add_card(
            session, seat="A", name="Sol Ring", ref="b1w13-uncounterable-src", zone="battlefield", public=True
        )
        unc_key = self._register_trigger(
            engine,
            source,
            suffix="unc",
            active_zone="battlefield",
            event="custom.test.event",
            provenance={"cant_be_countered": True},
        )
        bad_key = self._register_trigger(
            engine,
            source,
            suffix="bad-unc",
            active_zone="battlefield",
            event="custom.test.event",
            provenance={"cant_be_countered": "yes"},
        )
        plain_key = self._register_trigger(
            engine,
            source,
            suffix="plain",
            active_zone="battlefield",
            event="custom.test.event",
        )

        batch: list[StackItem] = []
        dispatch_semantic_event(engine, "custom.test.event", {"card": source.ref}, trigger_batch=batch)
        by_key = {item.semantic_key: item for item in batch}
        self.assertEqual({unc_key, bad_key, plain_key}, set(by_key))

        unc_item = by_key[unc_key]
        bad_item = by_key[bad_key]
        plain_item = by_key[plain_key]
        self.assertIs(unc_item.context.get("cant_be_countered"), True)
        self.assertNotIn("cant_be_countered", bad_item.context)
        self.assertNotIn("cant_be_countered", plain_item.context)

        for item in batch:
            engine.state.stack.append(item)

        self.assertFalse(stack_item_can_be_countered(engine, unc_item))
        self.assertTrue(stack_item_can_be_countered(engine, bad_item))
        self.assertTrue(stack_item_can_be_countered(engine, plain_item))

        # Effect countering fails and leaves the uncounterable trigger on the stack.
        counter_stack_item(engine, unc_item.ref, countered_by="B", reason="stifle")
        self.assertIn(unc_item, engine.state.stack)

        # Direct StackItem without context flag still honors program provenance.
        direct = StackItem(
            stack_id="b1w13:direct-unc",
            ref="S990",
            kind="triggered_ability",
            controller="A",
            label="direct",
            source_object_id=source.object_id,
            semantic_key=unc_key,
            visibility=list(engine.seats),
            context={},
        )
        engine.state.stack.append(direct)
        self.assertFalse(stack_item_can_be_countered(engine, direct))

        # Rules-based removal (as_rule=True) still removes the trigger.
        counter_stack_item(engine, unc_item.ref, as_rule=True, reason="rules")
        self.assertNotIn(unc_item, engine.state.stack)

        # Ordinary triggered ability is counterable by effect.
        counter_stack_item(engine, plain_item.ref, countered_by="B", reason="stifle")
        self.assertNotIn(plain_item, engine.state.stack)

    # --- CR 603.1b: Period-scoped multi-condition query helper ---

    def test_b1w13_603_1b_all_event_kinds_occurred_this_turn_helper(self) -> None:
        self.assertIsNone(
            all_event_kinds_occurred_this_turn(
                None, turn_sequence=1, required_kinds=("spell_cast", "creature_attacked")
            )
        )
        with self.assertRaises(ValueError):
            all_event_kinds_occurred_this_turn(
                TurnHistory(turn_sequence=1), turn_sequence=1, required_kinds=()
            )

        history = TurnHistory(
            turn_sequence=3,
            events=[
                TurnHistoryEvent("spell_cast", actor="A", object_incarnation="c1@1"),
                TurnHistoryEvent("creature_attacked", actor="B", object_incarnation="c2@1"),
            ],
        )
        # Misaligned turn returns None instead of inventing facts.
        self.assertIsNone(
            all_event_kinds_occurred_this_turn(
                history, turn_sequence=4, required_kinds=("spell_cast",)
            )
        )
        self.assertTrue(
            all_event_kinds_occurred_this_turn(
                history, turn_sequence=3, required_kinds=("spell_cast", "creature_attacked")
            )
        )
        self.assertFalse(
            all_event_kinds_occurred_this_turn(
                history, turn_sequence=3, required_kinds=("spell_cast", "land_played")
            )
        )
        # Actor scoping requires the same player to satisfy every condition.
        self.assertFalse(
            all_event_kinds_occurred_this_turn(
                history,
                turn_sequence=3,
                required_kinds=("spell_cast", "creature_attacked"),
                actor="A",
            )
        )
        self.assertTrue(
            all_event_kinds_occurred_this_turn(
                history, turn_sequence=3, required_kinds=("spell_cast",), actor="A"
            )
        )


if __name__ == "__main__":
    unittest.main()
