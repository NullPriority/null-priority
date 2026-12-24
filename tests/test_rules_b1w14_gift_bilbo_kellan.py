"""Live E2E tests for B1w14: CR 702.174b Gift stack->battlefield retention, Bilbo, and Kellan."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

from common import keep_all, resolve_pinned_card_db
from quorune import CommanderEngine, CommanderSession, GameConfig
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.gift_card_model import (
    GIFT_CARD_PROMISE_FIELD,
    GiftCardPromise,
)
from quorune.model import CardInstance, GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.action_proposals import freeze_json, thaw_json
from quorune.rules.bilbo_thief_in_the_night import (
    SOURCE_NAME as BILBO_NAME,
    build_bilbo_cast_option_marker,
)
from quorune.rules.cast_grant_riders import CAST_GRANT_RIDER_FIELD, CastGrantRiderBinding
from quorune.rules.casting.commit import (
    _AdditionalCostCommit,
    _create_spell_item,
    commit_cast,
)
from quorune.rules.casting.model import CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.kellan_the_kid import (
    OPERATION as KELLAN_OPERATION,
    SOURCE_NAME as KELLAN_NAME,
    collect_kellan_nonhand_cast_triggers,
    KellanTriggerBinding,
    project_kellan_choice_options,
)
from quorune.stack_resolution import complete_stack_resolution
from quorune.zone_trigger_processing import _committed_entry_context as real_committed_entry_context

PINNED_DB = resolve_pinned_card_db()


def _install_pinned_db_lookup(engine: CommanderEngine, db: CardDatabase) -> None:
    orig_db = engine.card_db
    orig_record = engine.card_record

    def _by_oracle_id(oracle_id: str):
        try:
            return orig_db.by_oracle_id(oracle_id)
        except KeyError:
            return db.by_oracle_id(oracle_id)

    def _require_oracle_id(oracle_id: str):
        try:
            return orig_db.require_oracle_id(oracle_id)
        except KeyError:
            return db.require_oracle_id(oracle_id)

    def _record(card):
        try:
            return orig_record(card)
        except KeyError:
            return db.by_oracle_id(card.oracle_id)

    class _CompositeCardDb:
        def __getattr__(self, name: str):
            return getattr(orig_db, name)

        by_oracle_id = staticmethod(_by_oracle_id)
        require_oracle_id = staticmethod(_require_oracle_id)

    engine.card_db = _CompositeCardDb()
    engine.card_record = _record


def _make_deck(name: str, *, include_kellan=True) -> DeckDefinition:
    return DeckDefinition(
        name,
        [
            DeckEntry("Kenrith, the Returned King", 1, "commander"),
            DeckEntry(BILBO_NAME, 1),
            *([DeckEntry(KELLAN_NAME, 1)] if include_kellan else []),
            DeckEntry("Octomancer", 1),
            DeckEntry("Grizzly Bears", 1),
            DeckEntry("Lightning Bolt", 1),
            DeckEntry("Ponder", 1),
            DeckEntry("Sol Ring", 1),
            DeckEntry("Forest", 15),
            DeckEntry("Island", 15),
            DeckEntry("Mountain", 15),
            DeckEntry("Plains", 15 if include_kellan else 16),
            DeckEntry("Swamp", 15),
        ],
        ["Kenrith, the Returned King"],
    )


def _make_session(db: CardDatabase, seed: int, *, include_kellan=True) -> CommanderSession:
    session = CommanderSession.create(
        db,
        {seat: _make_deck("B1w14-" + seat, include_kellan=include_kellan) for seat in "AB"},
        first_player="A",
        seed=seed,
        config=GameConfig(
            seed=seed,
            profile="commander_duel",
            auto_pass_empty_priority=False,
        ),
    )
    keep_all(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.active_player = "A"
    engine.state.priority_player = "A"
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine.state.stack.clear()
    _install_pinned_db_lookup(engine, db)
    return session


def _place_card(
    engine: CommanderEngine,
    db: CardDatabase,
    name: str,
    *,
    seat: str,
    zone: str,
    ref: str,
    phased_out: bool = False,
    face_down: bool = False,
) -> CardInstance:
    rec = db.lookup(name, fuzzy=False)
    assert rec is not None, f"Card not found in pinned DB: {name}"
    oid = f"b1w14:{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=engine._next_zone_timestamp(),
        phased_out=phased_out,
        face_down=face_down,
        known_to=list(engine.seats) if zone in {"battlefield", "graveyard", "exile"} and not face_down else [seat],
        revealed_to=list(engine.seats) if zone == "battlefield" and not face_down else [],
    )
    engine.state.cards[oid] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(oid)
    return card


def _empty_costs() -> _AdditionalCostCommit:
    return _AdditionalCostCommit([], [], {}, {}, [], [])


def _enqueued_triggers(engine: CommanderEngine, semantic_key: str) -> list[dict]:
    found: list[dict] = []
    for item in engine.state.stack:
        if item.semantic_key == semantic_key:
            found.append(item.to_dict())
    for batch in getattr(engine.state, "pending_trigger_batches", ()):
        for group in getattr(batch, "groups", ()):
            for row in getattr(group, "items", ()):
                tpl = thaw_json(getattr(row, "payload", None) or getattr(row, "stack_template", None) or {})
                if tpl.get("semantic_key") == semantic_key:
                    found.append(tpl)
    return found


class B1w14GiftBilboKellanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pinned_db = CardDatabase(PINNED_DB)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.pinned_db.close()

    # --- CR 702.174b: stack -> battlefield retains GIFT_CARD_PROMISE_FIELD ---

    def test_b1w14_702_174b_stack_to_battlefield_retains_promise_and_populates_etb_context(self) -> None:
        session = _make_session(self.pinned_db, 70217414)
        engine = session.engine

        octo = _place_card(engine, self.pinned_db, "Octomancer", seat="A", zone="stack", ref="OCT1")

        spell_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S_OCT1"),
            ref="S_OCT1",
            kind="spell",
            controller="A",
            label="Octomancer",
            card_object_id=octo.object_id,
            default_destination="battlefield",
            context={
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise("B").to_dict(),
                "targets_revalidated": True,
            },
        )
        engine.state.stack.append(spell_item)

        captured_contexts: list[dict] = []

        def _spy_entry_context(host, context, card, occurrence):
            result = real_committed_entry_context(host, context, card, occurrence)
            if card.object_id == octo.object_id:
                captured_contexts.append(dict(result))
            return result

        with mock.patch("quorune.zone_trigger_processing._committed_entry_context", side_effect=_spy_entry_context):
            complete_stack_resolution(
                engine, item=spell_item, destination="battlefield", prepared_replacement=None
            )

        self.assertEqual(octo.zone, "battlefield")
        self.assertEqual(
            octo.annotations.get(GIFT_CARD_PROMISE_FIELD),
            GiftCardPromise("B").to_dict(),
        )
        self.assertTrue(captured_contexts, "Expected real _committed_entry_context to run on stack->battlefield")
        self.assertIs(captured_contexts[0].get("gift_cost_paid"), True)
        self.assertEqual(captured_contexts[0].get("gift_recipient"), "B")

        # CR 400.7: leaving the battlefield for the graveyard clears the promise annotation.
        engine.move_card(octo.object_id, "graveyard", reason="b1w14 leave battlefield", log=False)
        self.assertEqual(octo.zone, "graveyard")
        self.assertNotIn(GIFT_CARD_PROMISE_FIELD, octo.annotations)

        # Negative: unpromised gift (recipient=None) does NOT retain or emit gift fields.
        octo_unp = _place_card(engine, self.pinned_db, "Octomancer", seat="A", zone="stack", ref="OCT2")
        unp_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S_OCT2"),
            ref="S_OCT2",
            kind="spell",
            controller="A",
            label="Octomancer",
            card_object_id=octo_unp.object_id,
            default_destination="battlefield",
            context={
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise(None).to_dict(),
                "targets_revalidated": True,
            },
        )
        engine.state.stack.append(unp_item)
        unp_contexts: list[dict] = []

        def _spy_unp(host, context, card, occurrence):
            result = real_committed_entry_context(host, context, card, occurrence)
            if card.object_id == octo_unp.object_id:
                unp_contexts.append(dict(result))
            return result

        with mock.patch("quorune.zone_trigger_processing._committed_entry_context", side_effect=_spy_unp):
            complete_stack_resolution(
                engine, item=unp_item, destination="battlefield", prepared_replacement=None
            )

        self.assertEqual(octo_unp.zone, "battlefield")
        self.assertNotIn(GIFT_CARD_PROMISE_FIELD, octo_unp.annotations)
        self.assertTrue(unp_contexts)
        self.assertNotIn("gift_cost_paid", unp_contexts[0])
        self.assertNotIn("gift_recipient", unp_contexts[0])

        # Negative: redirected stack->exile does NOT retain the promise annotation.
        octo_ex = _place_card(engine, self.pinned_db, "Octomancer", seat="A", zone="stack", ref="OCT3")
        ex_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S_OCT3"),
            ref="S_OCT3",
            kind="spell",
            controller="A",
            label="Octomancer",
            card_object_id=octo_ex.object_id,
            default_destination="battlefield",
            context={
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise("B").to_dict(),
                "targets_revalidated": True,
            },
        )
        engine.state.stack.append(ex_item)
        complete_stack_resolution(
            engine, item=ex_item, destination="exile", prepared_replacement=None
        )
        self.assertEqual(octo_ex.zone, "exile")
        self.assertNotIn(GIFT_CARD_PROMISE_FIELD, octo_ex.annotations)

    def test_b1w14_702_174b_stack_to_battlefield_replay_determinism(self) -> None:
        base_session = _make_session(self.pinned_db, 70217415)
        base_engine = base_session.engine
        octo = _place_card(base_engine, self.pinned_db, "Octomancer", seat="A", zone="stack", ref="OCT_R")
        spell_item = StackItem(
            stack_id=base_engine._stable_runtime_id("stack", "S_OCT_R"),
            ref="S_OCT_R",
            kind="spell",
            controller="A",
            label="Octomancer",
            card_object_id=octo.object_id,
            default_destination="battlefield",
            context={
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise("B").to_dict(),
                "targets_revalidated": True,
            },
        )
        base_engine.state.stack.append(spell_item)
        snapshot_json = json.dumps(base_engine.state.to_dict())

        def _run():
            engine = CommanderEngine(
                self.pinned_db,
                GameState.from_dict(json.loads(snapshot_json)),
                base_engine.semantics,
            )
            item = next(it for it in engine.state.stack if it.ref == "S_OCT_R")
            captured: list[dict] = []

            def _spy(host, context, card, occurrence):
                res = real_committed_entry_context(host, context, card, occurrence)
                if card.object_id == octo.object_id:
                    captured.append(dict(res))
                return res

            with mock.patch("quorune.zone_trigger_processing._committed_entry_context", side_effect=_spy):
                complete_stack_resolution(
                    engine, item=item, destination="battlefield", prepared_replacement=None
                )
            card = engine.state.cards[octo.object_id]
            return (
                card.zone,
                card.annotations.get(GIFT_CARD_PROMISE_FIELD),
                captured[0].get("gift_cost_paid"),
                captured[0].get("gift_recipient"),
                authoritative_state_hash(engine.state),
            )

        self.assertEqual(_run(), _run())

    # --- Bilbo, Thief in the Night: live commit.py hook ---

    def test_b1w14_bilbo_live_create_spell_item_exiles_instant_and_sorcery(self) -> None:
        session = _make_session(self.pinned_db, 20261401)
        engine = session.engine
        bilbo = _place_card(engine, self.pinned_db, BILBO_NAME, seat="A", zone="battlefield", ref="BB1")

        for name, ref, card_types in (
            ("Lightning Bolt", "LB_B1", ("instant",)),
            ("Ponder", "PD_B1", ("sorcery",)),
        ):
            with self.subTest(spell=name):
                spell = _place_card(engine, self.pinned_db, name, seat="A", zone="graveyard", ref=ref)
                gy_incarnation = spell.logical_object_id
                record = engine.card_record(spell)
                proposal = SimpleNamespace(
                    seat="A",
                    origin="graveyard",
                    face=record.name,
                    type_line=record.type_line,
                    semantic_key=None,
                    targets=(),
                    target_groups=(),
                    target_snapshots=(),
                    cost_option_id="bilbo-gy",
                    requirements={},
                    tap_cost_refs=(),
                    details=freeze_json({}),
                )
                selected_option = build_bilbo_cast_option_marker(
                    controller="A",
                    source_ref=bilbo.ref,
                    logical_object_id=gy_incarnation,
                    card_ref=spell.ref,
                    card_types=card_types,
                )
                item = _create_spell_item(
                    engine,
                    proposal,
                    spell,
                    record,
                    None,
                    selected_option,
                    {},
                    {},
                    _empty_costs(),
                )
                # CR 400.7: stack incarnation is distinct from graveyard incarnation.
                self.assertEqual(spell.zone, "stack")
                self.assertNotEqual(spell.logical_object_id, gy_incarnation)
                self.assertIn(CAST_GRANT_RIDER_FIELD, spell.annotations)
                binding = CastGrantRiderBinding.from_dict(spell.annotations[CAST_GRANT_RIDER_FIELD])
                self.assertEqual(binding.rider, "graveyard_exile")
                self.assertEqual(binding.logical_object_id, spell.logical_object_id)
                self.assertEqual(binding.caster, "A")
                self.assertEqual(binding.owner, "A")
                self.assertEqual(binding.source_ref, bilbo.ref)

                # Resolving stack -> graveyard must redirect to exile via zone_replacements.
                engine.state.stack.append(item)
                complete_stack_resolution(
                    engine, item=item, destination="graveyard", prepared_replacement=None
                )
                self.assertEqual(spell.zone, "exile")

    def test_b1w14_bilbo_live_create_spell_item_artifact_goes_to_graveyard(self) -> None:
        session = _make_session(self.pinned_db, 20261402)
        engine = session.engine
        bilbo = _place_card(engine, self.pinned_db, BILBO_NAME, seat="A", zone="battlefield", ref="BB2")
        ring = _place_card(engine, self.pinned_db, "Sol Ring", seat="A", zone="graveyard", ref="SR_B1")
        record = engine.card_record(ring)
        proposal = SimpleNamespace(
            seat="A",
            origin="graveyard",
            face=record.name,
            type_line=record.type_line,
            semantic_key=None,
            targets=(),
            target_groups=(),
            target_snapshots=(),
            cost_option_id="bilbo-gy-art",
            requirements={},
            tap_cost_refs=(),
            details=freeze_json({}),
        )
        selected_option = build_bilbo_cast_option_marker(
            controller="A",
            source_ref=bilbo.ref,
            logical_object_id=ring.logical_object_id,
            card_ref=ring.ref,
            card_types=("artifact",),
        )
        _create_spell_item(
            engine, proposal, ring, record, None, selected_option, {}, {}, _empty_costs()
        )
        self.assertEqual(ring.zone, "stack")
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, ring.annotations)
        engine.move_card(ring.object_id, "graveyard", reason="countered", semantic_events=True, log=False)
        self.assertEqual(ring.zone, "graveyard")

    def test_b1w14_bilbo_live_create_spell_item_fail_closed_negatives(self) -> None:
        session = _make_session(self.pinned_db, 20261403)
        engine = session.engine
        bilbo = _place_card(engine, self.pinned_db, BILBO_NAME, seat="A", zone="battlefield", ref="BB3")

        cases = (
            ("wrong_origin", "A", "graveyard", "hand", {}),
            ("not_in_graveyard", "A", "hand", "graveyard", {}),
            ("opponent_owner", "B", "graveyard", "graveyard", {}),
            ("stale_incarnation", "A", "graveyard", "graveyard", {"logical_object_id": "log:stale"}),
            ("mismatched_controller", "A", "graveyard", "graveyard", {"controller": "B"}),
        )
        for label, owner, zone, prop_origin, patch in cases:
            with self.subTest(case=label):
                card = _place_card(
                    engine, self.pinned_db, "Lightning Bolt", seat=owner, zone=zone, ref=f"LB_{label}"
                )
                record = engine.card_record(card)
                proposal = SimpleNamespace(
                    seat="A",
                    origin=prop_origin,
                    face=record.name,
                    type_line=record.type_line,
                    semantic_key=None,
                    targets=(),
                    target_groups=(),
                    target_snapshots=(),
                    cost_option_id="bilbo-bad",
                    requirements={},
                    tap_cost_refs=(),
                    details=freeze_json({}),
                )
                option = build_bilbo_cast_option_marker(
                    controller=patch.get("controller", "A"),
                    source_ref=bilbo.ref,
                    logical_object_id=patch.get("logical_object_id", card.logical_object_id),
                    card_ref=card.ref,
                    card_types=("instant",),
                )
                with self.assertRaises(GameRuleError):
                    _create_spell_item(
                        engine, proposal, card, record, None, option, {}, {}, _empty_costs()
                    )
                self.assertEqual(card.zone, zone)
                self.assertNotIn(CAST_GRANT_RIDER_FIELD, card.annotations)

        # Malformed payload fails closed with GameRuleError.
        malformed_card = _place_card(
            engine, self.pinned_db, "Lightning Bolt", seat="A", zone="graveyard", ref="LB_MAL"
        )
        malformed_rec = engine.card_record(malformed_card)
        malformed_prop = SimpleNamespace(
            seat="A",
            origin="graveyard",
            face=malformed_rec.name,
            type_line=malformed_rec.type_line,
            semantic_key=None,
            targets=(),
            target_groups=(),
            target_snapshots=(),
            cost_option_id="bilbo-mal",
            requirements={},
            tap_cost_refs=(),
            details=freeze_json({}),
        )
        with self.assertRaises(GameRuleError):
            _create_spell_item(
                engine,
                malformed_prop,
                malformed_card,
                malformed_rec,
                None,
                {"bilbo_graveyard_cast": {"bad": True}},
                {},
                {},
                _empty_costs(),
            )
        self.assertEqual(malformed_card.zone, "graveyard")

        # Normal graveyard cast without Bilbo option has NO exile rider.
        plain = _place_card(
            engine, self.pinned_db, "Lightning Bolt", seat="A", zone="graveyard", ref="LB_PLAIN"
        )
        plain_rec = engine.card_record(plain)
        plain_prop = SimpleNamespace(
            seat="A",
            origin="graveyard",
            face=plain_rec.name,
            type_line=plain_rec.type_line,
            semantic_key=None,
            targets=(),
            target_groups=(),
            target_snapshots=(),
            cost_option_id="plain",
            requirements={},
            tap_cost_refs=(),
            details=freeze_json({}),
        )
        _create_spell_item(
            engine, plain_prop, plain, plain_rec, None, {}, {}, {}, _empty_costs()
        )
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, plain.annotations)

    def test_b1w14_bilbo_live_commit_replay_determinism(self) -> None:
        base_session = _make_session(self.pinned_db, 20261404)
        base_engine = base_session.engine
        bilbo = _place_card(base_engine, self.pinned_db, BILBO_NAME, seat="A", zone="battlefield", ref="BB_R")
        bolt = _place_card(base_engine, self.pinned_db, "Lightning Bolt", seat="A", zone="graveyard", ref="LB_R")
        snapshot_json = json.dumps(base_engine.state.to_dict())

        def _run():
            engine = CommanderEngine(
                self.pinned_db,
                GameState.from_dict(json.loads(snapshot_json)),
                base_engine.semantics,
            )
            card = engine.state.cards[bolt.object_id]
            record = engine.card_record(card)
            proposal = SimpleNamespace(
                seat="A",
                origin="graveyard",
                face=record.name,
                type_line=record.type_line,
                semantic_key=None,
                targets=(),
                target_groups=(),
                target_snapshots=(),
                cost_option_id="bilbo-replay",
                requirements={},
                tap_cost_refs=(),
                details=freeze_json({}),
            )
            option = build_bilbo_cast_option_marker(
                controller="A",
                source_ref=bilbo.ref,
                logical_object_id=card.logical_object_id,
                card_ref=card.ref,
                card_types=("instant",),
            )
            _create_spell_item(
                engine, proposal, card, record, None, option, {}, {}, _empty_costs()
            )
            binding = CastGrantRiderBinding.from_dict(card.annotations[CAST_GRANT_RIDER_FIELD])
            engine.move_card(card.object_id, "graveyard", reason="spell resolved", semantic_events=True, log=False)
            return card.zone, binding.logical_object_id, authoritative_state_hash(engine.state)

        self.assertEqual(_run(), _run())

    # Keep the registered evidence identities. Actual ability resolution and
    # replay are exercised by NonhandPermanentCastTests with source admission.
    def _legacy_descriptors(self, engine, card):
        spell, = (item for item in engine.state.stack
                  if item.kind == "spell" and item.card_object_id == card.object_id)
        event = SimpleNamespace(
            controller=spell.controller, origin=spell.context["cast_origin"], stack_ref=spell.ref,
            mana_value=engine._effective_card_data(card)["mana_value"],
        )
        before = authoritative_state_hash(engine.state)
        descriptors = collect_kellan_nonhand_cast_triggers(engine, event)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual([], _enqueued_triggers(engine, f"{KELLAN_OPERATION}:nonhand_cast"))
        return descriptors


    def test_b1w14_kellan_live_commit_nonhand_cast_enqueues_and_resolves_trigger(self) -> None:
        session = _make_session(self.pinned_db, 20261410)
        engine = session.engine
        kellan = _place_card(engine, self.pinned_db, KELLAN_NAME, seat="A", zone="battlefield", ref="KL1")
        land = _place_card(engine, self.pinned_db, "Plains", seat="A", zone="hand", ref="KL_LAND")
        commander_id = engine.state.players["A"].zones["command"][0]
        commander = engine.state.cards[commander_id]
        engine.state.players["A"].mana_pool = {"W": 1, "C": 4}

        proposal = build_cast_proposal(
            engine,
            CastProposalRequest(actor="A", card_ref=commander.ref, zones=("command",)),
        )
        commit_cast(engine, proposal, {})

        program, = engine.semantics.programs_for_oracle(kellan.oracle_id, event="spell.cast")
        self.assertTrue(engine.semantic_program_is_current_trusted(program))
        trigger, = _enqueued_triggers(engine, program.key)
        self.assertEqual(kellan.object_id, trigger["source_object_id"])
        self.assertEqual("A", trigger["controller"])
        descriptor, = self._legacy_descriptors(engine, commander)
        self.assertEqual("A", descriptor["controller"])
        binding = KellanTriggerBinding.from_dict(descriptor["binding"])
        spell_item = next(
            it for it in engine.state.stack if it.kind == "spell" and it.card_object_id == commander.object_id
        )
        self.assertEqual(binding.triggering_origin, "command")
        self.assertEqual(binding.triggering_stack_ref, spell_item.ref)
        self.assertEqual(binding.triggering_mana_value, 5)
        self.assertEqual(binding.source_ref, kellan.ref)

        # Privacy check for opponent view.
        opp_view = project_kellan_choice_options(engine, binding, viewer_seat="B")
        self.assertTrue(opp_view["redacted"])
        self.assertEqual(opp_view["put_land_refs"], ())

        self.assertEqual("hand", land.zone)
        self.assertIn(land.object_id, engine.state.players["A"].zones["hand"])

    def test_b1w14_kellan_live_commit_requires_registered_source(self):
        engine = _make_session(self.pinned_db, 20261410, include_kellan=False).engine
        source = _place_card(engine, self.pinned_db, KELLAN_NAME, seat="A", zone="battlefield", ref="KL1")
        self.assertFalse(engine.semantics.programs_for_oracle(source.oracle_id))
        commander = engine.state.cards[engine.state.players["A"].zones["command"][0]]
        engine.state.players["A"].mana_pool = {"W": 1, "C": 4}
        proposal = build_cast_proposal(
            engine, CastProposalRequest(actor="A", card_ref=commander.ref, zones=("command",)),
        )
        commit_cast(engine, proposal, {})
        self.assertFalse(engine.state.pending_trigger_batches)
        self.assertEqual([commander.object_id], [item.card_object_id for item in engine.state.stack])
        descriptor, = self._legacy_descriptors(engine, commander)
        self.assertEqual(source.ref, descriptor["binding"]["source_ref"])

    def test_b1w14_kellan_live_commit_exclusions(self) -> None:
        # Hand cast does NOT trigger Kellan.
        session = _make_session(self.pinned_db, 20261411)
        engine = session.engine
        kellan = _place_card(engine, self.pinned_db, KELLAN_NAME, seat="A", zone="battlefield", ref="KL_EX")
        bears = _place_card(engine, self.pinned_db, "Grizzly Bears", seat="A", zone="hand", ref="GB_KL")
        engine.state.players["A"].mana_pool = {"G": 1, "C": 1}
        hand_prop = build_cast_proposal(
            engine,
            CastProposalRequest(actor="A", card_ref=bears.ref, zones=("hand",)),
        )
        commit_cast(engine, hand_prop, {})
        self.assertEqual((), self._legacy_descriptors(engine, bears))

        # Phased-out Kellan does NOT trigger on non-hand cast.
        engine.state.stack.clear()
        kellan.phased_out = True
        commander = engine.state.cards[engine.state.players["A"].zones["command"][0]]
        engine.state.players["A"].mana_pool = {"W": 1, "C": 4}
        cmd_prop = build_cast_proposal(
            engine,
            CastProposalRequest(actor="A", card_ref=commander.ref, zones=("command",)),
        )
        commit_cast(engine, cmd_prop, {})
        self.assertEqual((), self._legacy_descriptors(engine, commander))

        # Opponent-controlled, face-down, and graveyard Kellan do NOT trigger.
        session2 = _make_session(self.pinned_db, 20261412)
        eng2 = session2.engine
        _place_card(eng2, self.pinned_db, KELLAN_NAME, seat="B", zone="battlefield", ref="KL_OPP")
        _place_card(eng2, self.pinned_db, KELLAN_NAME, seat="A", zone="battlefield", ref="KL_FD", face_down=True)
        _place_card(eng2, self.pinned_db, KELLAN_NAME, seat="A", zone="graveyard", ref="KL_GY")
        cmd2 = eng2.state.cards[eng2.state.players["A"].zones["command"][0]]
        eng2.state.players["A"].mana_pool = {"W": 1, "C": 4}
        cmd2_prop = build_cast_proposal(
            eng2,
            CastProposalRequest(actor="A", card_ref=cmd2.ref, zones=("command",)),
        )
        commit_cast(eng2, cmd2_prop, {})
        self.assertEqual((), self._legacy_descriptors(eng2, cmd2))

    def test_b1w14_kellan_live_commit_replay_determinism(self) -> None:
        base_session = _make_session(self.pinned_db, 20261413)
        base_engine = base_session.engine
        _place_card(base_engine, self.pinned_db, KELLAN_NAME, seat="A", zone="battlefield", ref="KL_R")
        cmd = base_engine.state.cards[base_engine.state.players["A"].zones["command"][0]]
        base_engine.state.players["A"].mana_pool = {"W": 1, "C": 4}
        snapshot_json = json.dumps(base_engine.state.to_dict())

        def _run():
            engine = CommanderEngine(
                self.pinned_db,
                GameState.from_dict(json.loads(snapshot_json)),
                base_engine.semantics,
            )
            engine.permissions.reissue_pending()
            prop = build_cast_proposal(
                engine,
                CastProposalRequest(actor="A", card_ref=cmd.ref, zones=("command",)),
            )
            commit_cast(engine, prop, {})
            descriptor, = self._legacy_descriptors(engine, engine.state.cards[cmd.object_id])
            return descriptor["binding"], authoritative_state_hash(engine.state)

        self.assertEqual(_run(), _run())


if __name__ == "__main__":
    unittest.main()
