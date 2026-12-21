"""Live CommanderSession E2E tests for P1-15: Ashling, the Limitless and Unbound Flourishing."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import keep_all, pass_current, resolve_pinned_card_db
from quorune import CommanderSession, GameConfig
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.evoke import EVOKE_PAYMENT_FIELD, validate_evoke_payment_marker
from quorune.model import CardInstance, GameState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.action_proposals import freeze_json, thaw_json
from quorune.rules.activation.commit import _dispatch_completed_activation_triggers
from quorune.rules.ashling_the_limitless import (
    ASHLING_NAME,
    END_STEP_PAYMENT_HANDLER_ID,
    END_STEP_PAYMENT_OPERATION,
    GRANTED_EVOKE_OPTION_ID,
    GRANTED_EVOKE_REQUIREMENTS,
    GRANTED_EVOKE_SOURCE_FIELD,
)
from quorune.rules.casting.commit import _revalidate_cast_contracts, commit_cast
from quorune.rules.casting.costs import _initial_options
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.unbound_flourishing import (
    COPY_MARKER_FIELD,
    COPY_X_HANDLER_ID,
    COPY_X_OPERATION,
    DOUBLE_MARKER_FIELD,
    DOUBLE_X_OPERATION,
    MECHANIC as UNBOUND_MECHANIC,
    UNBOUND_NAME,
)
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame


PINNED_DB = resolve_pinned_card_db()


def _make_five_color_deck(name: str, extra_cards: tuple[str, ...] = ()) -> DeckDefinition:
    return DeckDefinition(
        name,
        [
            DeckEntry("Kenrith, the Returned King", 1, "commander"),
            DeckEntry("Ashling, the Limitless", 1),
            DeckEntry("Unbound Flourishing", 1),
            DeckEntry("Flamekin Harbinger", 1),
            DeckEntry("Mulldrifter", 1),
            DeckEntry("Ashling's Command", 1),
            DeckEntry("Cinder Elemental", 1),
            DeckEntry("Endless One", 1),
            DeckEntry("Blaze", 1),
            DeckEntry("Grizzly Bears", 1),
            DeckEntry("Forest", 10),
            DeckEntry("Island", 10),
            DeckEntry("Mountain", 10),
            DeckEntry("Plains", 10),
            DeckEntry("Swamp", 10),
            *(DeckEntry(card, 1) for card in extra_cards),
        ],
        ["Kenrith, the Returned King"],
    )


def _make_session(
    db: CardDatabase, seed: int, *, seats: str = "AB", extra_cards: tuple[str, ...] = (),
) -> CommanderSession:
    session = CommanderSession.create(
        db,
        {seat: _make_five_color_deck(f"P115-{seat}", extra_cards) for seat in seats},
        first_player="A",
        seed=seed,
        config=GameConfig(
            seed=seed,
            **({"profile": "commander_duel"} if len(seats) == 2 else {}),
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
    return session


def _place_card(
    engine,
    db: CardDatabase,
    name: str,
    *,
    seat: str,
    zone: str,
    ref: str,
    phased_out: bool = False,
) -> CardInstance:
    rec = db.lookup(name, fuzzy=False)
    assert rec is not None, f"Card not found in pinned DB: {name}"
    oid = f"p115:{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        owner=seat,
        controller=seat,
        zone=zone,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        active_face=(rec.faces[0]["name"] if rec.faces else None),
        zone_timestamp=engine._next_zone_timestamp(),
        phased_out=phased_out,
        known_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
        revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones[zone].append(oid)
    return card


def _move_card_zone(engine, card: CardInstance, new_zone: str) -> None:
    player = engine.state.players[card.controller]
    if card.object_id in player.zones.get(card.zone, []):
        player.zones[card.zone].remove(card.object_id)
    card.zone = new_zone
    player.zones.setdefault(new_zone, []).append(card.object_id)


def _spell_program(engine, card: CardInstance):
    rec = engine.card_record(card)
    if rec is None:
        return None
    for prog in engine.semantics.programs_for_oracle(rec.oracle_id):
        if hasattr(prog, "cost_schema") and getattr(prog, "event", None) is None:
            return prog
    return None


def _quote_cast_options(engine, seat: str, card: CardInstance, *, submission=None):
    rec = engine.card_record(card)
    prog = _spell_program(engine, card)
    effective = engine._effective_card_data(card)
    cast_type_line = str((effective.get("type_line") if isinstance(effective, dict) else "") or getattr(rec, "type_line", "") or "")
    initial = _initial_options(
        engine,
        seat,
        card,
        prog,
        dict(submission or {}),
        hint=True,
        force_without_mana_cost=False,
        alternative_base=None,
        cast_type_line=cast_type_line,
        suppress_source_costs=False,
        resolving_paid_zone=None,
    )
    if initial is None:
        return []
    return list(initial[0])


def _enqueued_triggers(engine, semantic_key: str) -> list[dict]:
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


def _all_enqueued_unbound_triggers(engine) -> list[dict]:
    found: list[dict] = []
    for item in engine.state.stack:
        if str(item.semantic_key or "").startswith(UNBOUND_MECHANIC):
            found.append(item.to_dict())
    for batch in getattr(engine.state, "pending_trigger_batches", ()):
        for group in getattr(batch, "groups", ()):
            for row in getattr(group, "items", ()):
                tpl = thaw_json(getattr(row, "payload", None) or getattr(row, "stack_template", None) or {})
                if str(tpl.get("semantic_key") or "").startswith(UNBOUND_MECHANIC):
                    found.append(tpl)
    return found


def _make_continuation(handler, eff):
    return SemanticChoiceContinuation(
        handler_id=handler.handler_id,
        handler_version=1,
        stack_ref="S:P115",
        effect=eff,
        remaining=(),
        destination=None,
        note="P1-15",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="prog:p115",
            semantic_program_version=1,
            stack_object="S:P115",
            instruction_pointer=0,
            controller="A",
        ),
    )


def _make_context(*, actor: str = "A"):
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S:P115",
        stack_controller=actor,
        stack_label="P1-15",
        source_ref="C:SRC",
        card_ref="C:SRC",
        semantic_program_id="prog:p115",
        semantic_program_version=1,
        query=SimpleNamespace(),
    )


class TestP1W2AshlingUnboundE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(str(PINNED_DB))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    # ------------------------------------------------------------------
    # Compiler & semantic choice registration
    # ------------------------------------------------------------------

    def test_p1_w2_e2e_compiler_finalization_registers_ashling_and_unbound(self):
        ash_rec = self.db.lookup(ASHLING_NAME, fuzzy=False)
        uf_rec = self.db.lookup(UNBOUND_NAME, fuzzy=False)
        self.assertIsNotNone(ash_rec)
        self.assertIsNotNone(uf_rec)

        ash_ir = compile_oracle_card(ash_rec)
        self.assertEqual(len(ash_ir.faces), 1)
        self.assertEqual(
            [n.template_id for n in ash_ir.faces[0].nodes],
            [
                "ashling-the-limitless-evoke-grant-v1",
                "ashling-the-limitless-sacrifice-copy-v1",
            ],
        )
        # node 0 (static grant) stays lowerable; node 1 waits until its effect op is registered.
        self.assertTrue(ash_ir.faces[0].nodes[0].lowerable)
        self.assertTrue(ash_ir.faces[0].nodes[1].lowerable)

        uf_ir = compile_oracle_card(uf_rec)
        self.assertEqual(len(uf_ir.faces), 1)
        self.assertEqual(
            [n.template_id for n in uf_ir.faces[0].nodes],
            [
                "unbound-flourishing-double-x-v1",
                "unbound-flourishing-copy-x-v1",
            ],
        )
        # node 1 (copy X) stays lowerable via UnboundFlourishingRetargetChoiceHandler;
        # node 0 (double X) waits until its effect op is registered.
        self.assertTrue(uf_ir.faces[0].nodes[0].lowerable)
        self.assertTrue(uf_ir.faces[0].nodes[1].lowerable)

    def test_p1_w2_e2e_default_choice_registry_contains_ashling_and_unbound(self):
        registry = default_semantic_choice_registry()
        ash_handler = registry.handler_for_operation(END_STEP_PAYMENT_OPERATION)
        uf_handler = registry.handler_for_operation(COPY_X_OPERATION)
        self.assertIsNotNone(ash_handler)
        self.assertIsNotNone(uf_handler)
        self.assertEqual(ash_handler.handler_id, END_STEP_PAYMENT_HANDLER_ID)
        self.assertEqual(uf_handler.handler_id, COPY_X_HANDLER_ID)

        ctx = _make_context(actor="A")
        ash_prep = ash_handler.prepare(
            {"player": "A", "token_ref": "C:TOK1", "token_name": "Mulldrifter"},
            ctx,
        )
        self.assertIsNotNone(ash_prep.request)
        ash_done = ash_handler.complete(
            _make_continuation(ash_handler, ash_prep.continuation_effect),
            {"decision": "pay"},
            ctx.query,
        )
        self.assertTrue(ash_done.prepend_effects[0]["accept_pay"])

        uf_prep = uf_handler.prepare(
            {
                "player": "A",
                "copied_item_id": "S:BLAZE",
                "copied_kind": "spell",
                "x_value": 4,
                "existing_targets": ("B",),
            },
            ctx,
        )
        self.assertIsNotNone(uf_prep.request)
        uf_done = uf_handler.complete(
            _make_continuation(uf_handler, uf_prep.continuation_effect),
            {"decision": "choose_new_targets"},
            ctx.query,
        )
        self.assertTrue(uf_done.prepend_effects[0]["retarget"])

    # ------------------------------------------------------------------
    # Ashling, the Limitless live offer, cast commit & revalidation
    # ------------------------------------------------------------------

    def test_p1_w2_e2e_ashling_offers_evoke_4_only_for_eligible_elementals_from_hand(self):
        session = _make_session(self.db, 20261501)
        engine = session.engine

        ashling = _place_card(engine, self.db, ASHLING_NAME, seat="A", zone="battlefield", ref="ASH1")
        harbinger = _place_card(engine, self.db, "Flamekin Harbinger", seat="A", zone="hand", ref="FH1")
        mulldrifter = _place_card(engine, self.db, "Mulldrifter", seat="A", zone="hand", ref="MD1")
        gy_elem = _place_card(engine, self.db, "Flamekin Harbinger", seat="A", zone="graveyard", ref="FH_GY")
        kindred_inst = _place_card(engine, self.db, "Ashling's Command", seat="A", zone="hand", ref="AC1")
        bear = _place_card(engine, self.db, "Grizzly Bears", seat="A", zone="hand", ref="GB1")
        opp_elem = _place_card(engine, self.db, "Flamekin Harbinger", seat="B", zone="hand", ref="FH_OPP")

        # Eligible Elemental from hand gains ashling-evoke-4
        fh_opts = _quote_cast_options(engine, "A", harbinger)
        ash_opts = [o for o in fh_opts if o.get("id") == GRANTED_EVOKE_OPTION_ID]
        self.assertEqual(len(ash_opts), 1)
        self.assertEqual(ash_opts[0][GRANTED_EVOKE_SOURCE_FIELD], ashling.ref)
        self.assertEqual(ash_opts[0]["requirements"].get("GENERIC"), 4)
        self.assertTrue(validate_evoke_payment_marker(ash_opts[0][EVOKE_PAYMENT_FIELD]))

        # Elemental with printed evoke keeps both printed evoke and granted ashling-evoke-4
        md_opts = _quote_cast_options(engine, "A", mulldrifter)
        md_ids = {o.get("id") for o in md_opts}
        self.assertIn("evoke", md_ids)
        self.assertIn(GRANTED_EVOKE_OPTION_ID, md_ids)

        # Ineligible: graveyard Elemental, Kindred Instant — Elemental, non-Elemental, opponent's Elemental
        for seat, card in (
            ("A", gy_elem),
            ("A", kindred_inst),
            ("A", bear),
            ("B", opp_elem),
        ):
            opts = _quote_cast_options(engine, seat, card)
            self.assertFalse(
                any(o.get("id") == GRANTED_EVOKE_OPTION_ID for o in opts),
                f"Unexpected Ashling evoke grant for {card.printed_name} ({card.zone}, seat={seat})",
            )

    def test_p1_w2_e2e_ashling_live_cast_commit_and_stale_revalidation(self):
        session = _make_session(self.db, 20261502)
        engine = session.engine

        ashling = _place_card(engine, self.db, ASHLING_NAME, seat="A", zone="battlefield", ref="ASH2")
        harbinger = _place_card(engine, self.db, "Flamekin Harbinger", seat="A", zone="hand", ref="FH2")
        engine.state.players["A"].mana_pool.update({"C": 4})

        req = CastProposalRequest(
            actor="A",
            card_ref=harbinger.ref,
            zones=("hand",),
            cost_option_id=GRANTED_EVOKE_OPTION_ID,
            submission=freeze_json({"cost_option": GRANTED_EVOKE_OPTION_ID}),
        )
        proposal = build_cast_proposal(engine, req)
        self.assertEqual(proposal.cost_option_id, GRANTED_EVOKE_OPTION_ID)
        selected = dict(thaw_json(proposal.details)["selected_cost_option"])
        self.assertEqual(selected[GRANTED_EVOKE_SOURCE_FIELD], ashling.ref)
        self.assertEqual(selected["requirements"].get("GENERIC"), 4)

        # Commit cast succeeds and preserves EVOKE_PAYMENT_FIELD on the stack item
        commit_cast(engine, proposal, {"cost_option": GRANTED_EVOKE_OPTION_ID})
        self.assertEqual(len(engine.state.stack), 1)
        spell_item = engine.state.stack[0]
        self.assertEqual(spell_item.card_object_id, harbinger.object_id)
        self.assertTrue(validate_evoke_payment_marker(spell_item.context.get(EVOKE_PAYMENT_FIELD)))
        self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 0)

        # Revalidation fails closed when Ashling leaves the battlefield
        engine.state.stack.clear()
        prog = _spell_program(engine, harbinger)
        harbinger2 = _place_card(engine, self.db, "Flamekin Harbinger", seat="A", zone="hand", ref="FH2B")
        engine.state.players["A"].mana_pool.update({"C": 4})
        prop2 = build_cast_proposal(
            engine,
            CastProposalRequest(
                actor="A",
                card_ref=harbinger2.ref,
                zones=("hand",),
                cost_option_id=GRANTED_EVOKE_OPTION_ID,
                submission=freeze_json({"cost_option": GRANTED_EVOKE_OPTION_ID}),
            ),
        )
        self.assertEqual(prop2.cost_option_id, GRANTED_EVOKE_OPTION_ID)

        # Tamper requirements (must fail closed)
        tampered_details = copy.deepcopy(dict(thaw_json(prop2.details)))
        tampered_opt = dict(tampered_details["selected_cost_option"])
        tampered_opt["requirements"] = {**dict(tampered_opt["requirements"]), "GENERIC": 3}
        tampered_details["selected_cost_option"] = tampered_opt
        with self.assertRaises(CastProposalError) as ctx_tamper:
            _revalidate_cast_contracts(
                engine,
                prop2,
                harbinger2,
                engine.card_record(harbinger2),
                prog,
                tampered_details,
                {"cost_option": GRANTED_EVOKE_OPTION_ID},
            )
        self.assertEqual(ctx_tamper.exception.reason, "stale_evoke_contract")

        # Remove Ashling before commit (must fail closed)
        _move_card_zone(engine, ashling, "graveyard")
        with self.assertRaises(CastProposalError) as ctx_gone:
            _revalidate_cast_contracts(
                engine,
                prop2,
                harbinger2,
                engine.card_record(harbinger2),
                prog,
                dict(thaw_json(prop2.details)),
                {"cost_option": GRANTED_EVOKE_OPTION_ID},
            )
        self.assertEqual(ctx_gone.exception.reason, "stale_evoke_contract")

    def _play_granted_evoke(self, *, blink: bool = False, ability_loss: bool = False):
        session = _make_session(
            self.db, 20261510 + blink + 2 * ability_loss, seats="ABCD",
            extra_cards=("Fire Elemental", "Unsummon", "Cloudshift", "Dress Down"),
        )
        engine = session.engine
        ashling = _place_card(engine, self.db, ASHLING_NAME, seat="A", zone="battlefield", ref="ASH-GRANT")
        creature = _place_card(engine, self.db, "Fire Elemental", seat="A", zone="hand", ref="GRANT-CREATURE")
        other = _place_card(engine, self.db, "Fire Elemental", seat="A", zone="hand", ref="NO-GRANT")
        bounce = _place_card(engine, self.db, "Unsummon", seat="B", zone="hand", ref="BOUNCE-ASH")
        flicker = _place_card(engine, self.db, "Cloudshift", seat="A", zone="hand", ref="BLINK-ENTRY")
        dress_down = _place_card(engine, self.db, "Dress Down", seat="B", zone="hand", ref="LOSE-ABILITIES")
        engine.state.players["A"].mana_pool.update({"C": 8, "W": 1, "R": 2})
        engine.state.players["B"].mana_pool.update({"U": 2, "C": 1})
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine.pump()
        session.commands.clear()
        session.decisions.clear()

        def pass_until(predicate):
            for _ in range(len(engine.seats) * 4):
                if predicate():
                    return
                pass_current(session)
            self.assertTrue(predicate(), "The expected priority window did not open")

        def cast(seat, card, **choices):
            result = session.act(f"pilot:{seat}", {"a": "cast", "card": card.ref, **choices})
            self.assertTrue(result.ok, result.summary)

        before_packets = authoritative_state_hash(engine.state)
        for seat in "BCD":
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True), sort_keys=True)
            self.assertNotIn(creature.ref, packet)
            self.assertNotIn(other.ref, packet)
        self.assertEqual(before_packets, authoritative_state_hash(engine.state))
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        encoded = json.dumps(session.initial_checkpoint["state"])
        restored = CommanderEngine(self.db, GameState.from_dict(json.loads(encoded)), engine.semantics)
        restored.permissions.reissue_pending()
        self.assertEqual(
            session.initial_checkpoint["state_hash"], authoritative_state_hash(restored.state),
        )
        cast("A", creature, cost_option=GRANTED_EVOKE_OPTION_ID)
        self.assertEqual("stack", creature.zone)
        pass_until(lambda: "pilot:B" in session.pending_principals())
        cast("B", bounce, targets=[ashling.ref])
        pass_until(lambda: ashling.zone == "hand")
        self.assertEqual("stack", creature.zone)
        self.assertIn("pilot:A", session.pending_principals())

        before_denial = authoritative_state_hash(engine.state)
        denied = session.act("pilot:A", {
            "a": "cast", "card": other.ref, "cost_option": GRANTED_EVOKE_OPTION_ID,
        })
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before_denial, authoritative_state_hash(engine.state))
        self.assertEqual("hand", engine.state.cards[other.object_id].zone)
        creature = engine.state.cards[creature.object_id]

        if ability_loss:
            pass_until(lambda: "pilot:B" in session.pending_principals())
            cast("B", dress_down)
        pass_until(lambda: creature.zone == "battlefield")
        entered_identity = creature.logical_object_id
        triggers = _enqueued_triggers(engine, "builtin:sacrifice-source")
        if ability_loss:
            self.assertEqual([], triggers)
            self.assertEqual("battlefield", engine.state.cards[dress_down.object_id].zone)
        else:
            trigger, = triggers
            self.assertEqual("A", trigger["controller"])
            self.assertEqual(creature.object_id, trigger["source_object_id"])
            self.assertEqual(entered_identity, trigger["context"]["source_logical_object_id"])
            self.assertEqual(set(engine.seats), set(trigger["visibility"]))

        if blink:
            cast("A", flicker, targets=[creature.ref])
            pass_until(lambda: creature.logical_object_id != entered_identity)
            self.assertEqual("battlefield", creature.zone)
        pass_until(lambda: not _enqueued_triggers(engine, "builtin:sacrifice-source"))
        self.assertEqual("battlefield" if blink or ability_loss else "graveyard", creature.zone)
        self.assertNotIn("evoked", creature.annotations)

        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "granted-evoke"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_granted_evoke_survives_ashling_departure(self):
        self._play_granted_evoke()

    def test_granted_evoke_cannot_sacrifice_returned_incarnation(self):
        self._play_granted_evoke(blink=True)

    def test_granted_evoke_respects_ability_loss_before_entry(self):
        self._play_granted_evoke(ability_loss=True)

    def test_granted_evoke_copies_fire_elemental_and_settles_at_end_step(self):
        for outcome in ("pay", "decline", "missing"):
            with self.subTest(outcome=outcome):
                self._play_ashling_copy(outcome)

    def test_ashling_parallel_lives_copies_share_one_end_step_payment(self):
        for outcome in ("pay", "decline", "missing"):
            with self.subTest(outcome=outcome):
                self._play_ashling_copy(outcome, doubled=True)

    def _play_ashling_copy(self, outcome, *, doubled=False):
        session = _make_session(self.db, 20261516, seats="ABCD", extra_cards=("Fire Elemental", "Unsummon", "Parallel Lives"))
        engine = session.engine

        def place(name, ref, zone="battlefield"):
            return _place_card(engine, self.db, name, seat="A", zone=zone, ref=ref)

        if doubled:
            place("Parallel Lives", "DOUBLE-COPY")
        ashling = place(ASHLING_NAME, "ASH-COPY")
        creature = place("Fire Elemental", "FIRE-ORIGINAL", "hand")
        bounce = place("Unsummon", "REMOVE-COPY", "hand") if outcome == "missing" else None
        lands = [
            place(name, f"MANA-{name}")
            for name in ("Plains", "Island", "Swamp", "Mountain", "Forest")
            if outcome == "pay" or name == "Island" and outcome == "missing"
        ]
        engine.state.players["A"].mana_pool.update({"C": 4})
        if bounce is not None:
            hand = engine.state.players["A"].zones["hand"]
            while len(hand) > 7:
                spare = next(oid for oid in hand if oid not in {creature.object_id, bounce.object_id})
                _move_card_zone(engine, engine.state.cards[spare], "library")
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine.pump()
        session.commands.clear()
        session.decisions.clear()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        restored = GameState.from_dict(json.loads(json.dumps(session.initial_checkpoint["state"])))
        self.assertEqual(session.initial_checkpoint["state_hash"], authoritative_state_hash(restored))

        def act(seat, action):
            result = session.act(f"pilot:{seat}", action)
            self.assertTrue(result.ok, result.summary)

        def pass_stack():
            for _ in range(24):
                if not engine.state.stack:
                    return
                self.assertEqual("priority", engine.state.pending_decision.kind)
                pass_current(session)
            self.fail("The cast and triggered abilities did not resolve")

        act("A", {"a": "cast", "card": creature.ref, "cost_option": GRANTED_EVOKE_OPTION_ID})
        pass_stack()
        self.assertEqual("battlefield", engine.state.cards[ashling.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[creature.object_id].zone)
        tokens = [card for card in engine.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2 if doubled else 1, len(tokens))
        for token in tokens:
            self.assertEqual("Fire Elemental", token.printed_name)
            self.assertEqual(creature.oracle_id, token.oracle_id)
            self.assertIn("haste", engine._combat_keywords(token))
        delayed, = engine.state.delayed_triggers
        self.assertEqual("A", delayed.controller)
        self.assertEqual({"step": "end_step", "player": "A"}, delayed.condition)
        if bounce is not None:
            act("A", {"a": "cast", "card": bounce.ref, "targets": [token.ref]})
            pass_stack()

        for _ in range(100):
            decision = engine.state.pending_decision
            if decision.kind == "semantic.choice" or engine.state.active_player != "A":
                break
            if decision.kind == "combat.attackers":
                seat = session.pending_principals()[0].split(":")[-1]
                act(seat, {"action_id": "attack", "attackers": {}})
            else:
                self.assertEqual("priority", decision.kind)
                pass_current(session)
        else:
            self.fail("The delayed trigger did not settle")

        if outcome == "missing" and not doubled:
            self.assertEqual("B", engine.state.active_player)
        else:
            self.assertEqual("end_step", engine.state.step)
            self.assertEqual(["pilot:A"], list(session.pending_principals()))
            before_denial = authoritative_state_hash(engine.state)
            for principal, choice in (("pilot:B", False), ("pilot:A", "yes")):
                denied = session.act(principal, {"action_id": "choose", "pay": choice})
                self.assertFalse(denied.ok, denied.summary)
                self.assertEqual(before_denial, authoritative_state_hash(engine.state))
            if outcome == "decline":
                denied = session.act("pilot:A", {"action_id": "choose", "pay": True})
                self.assertFalse(denied.ok, denied.summary)
                self.assertEqual(before_denial, authoritative_state_hash(engine.state))
            act("A", {"action_id": "choose", "pay": outcome == "pay"})
            if outcome == "pay":
                self.assertTrue(all(engine.state.cards[land.object_id].tapped for land in lands))

        self.assertFalse(any(delay.active for delay in engine.state.delayed_triggers))
        live_tokens = [card for card in engine.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertCountEqual(
            [token.object_id for token in tokens] if outcome == "pay" else [],
            [card.object_id for card in live_tokens],
        )
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "ashling-copy"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_ashling_copies_cloudthresher_etb_and_waits_for_its_controllers_end_step(self):
        self._play_ashling_cloudthresher(respond_after_entry=False)

    def test_ashling_granted_evoke_allows_a_response_after_cloudthresher_etb(self):
        self._play_ashling_cloudthresher(respond_after_entry=True)

    def _play_ashling_cloudthresher(self, *, respond_after_entry):
        extras = ("Cloudthresher", "Unsummon") if respond_after_entry else ("Cloudthresher",)
        session = _make_session(self.db, 20261517, extra_cards=extras)
        engine = session.engine
        _place_card(engine, self.db, ASHLING_NAME, seat="A", zone="battlefield", ref="ASH-CLOUD")
        cloud = _place_card(engine, self.db, "Cloudthresher", seat="A", zone="hand", ref="CLOUD")
        hand = engine.state.players["B"].zones["hand"]
        while len(hand) > 7:
            _move_card_zone(engine, engine.state.cards[hand[-1]], "library")
        if respond_after_entry:
            bounce = _place_card(engine, self.db, "Unsummon", seat="B", zone="hand", ref="CLOUD-BOUNCE")
            engine.state.players["B"].mana_pool.update({"U": 1})
        engine.state.active_player = "B"
        engine.state.players["A"].mana_pool.update({"C": 4})
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine.pump()
        session.commands.clear()
        session.decisions.clear()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        restored = GameState.from_dict(json.loads(json.dumps(session.initial_checkpoint["state"])))
        self.assertEqual(session.initial_checkpoint["state_hash"], authoritative_state_hash(restored))
        initial_life = {seat: engine.state.players[seat].life for seat in engine.seats}

        def act(principal, action):
            result = session.act(principal, action)
            self.assertTrue(result.ok, result.summary)

        def advance():
            decision = engine.state.pending_decision
            principal = session.pending_principals()[0]
            if decision.kind == "combat.attackers":
                act(principal, {"action_id": "attack", "attackers": {}})
            elif decision.kind == "cleanup.discard":
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                act(principal, {"a": "discard", "cards": [row["id"] for row in ctx["hand"][:ctx["count"]]]})
            else:
                self.assertEqual("priority", decision.kind)
                pass_current(session)

        def until(predicate):
            for _ in range(100):
                if predicate():
                    return
                advance()
            self.fail("The expected trigger or priority window did not open")

        act("pilot:A", {"a": "cast", "card": cloud.ref, "cost_option": GRANTED_EVOKE_OPTION_ID})
        until(lambda: engine.state.pending_decision.kind == "trigger.order")
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        self.assertEqual(2, len(rows))
        evoke = next(row["id"] for row in rows if "evoke sacrifice" in row["label"])
        damage = next(row["id"] for row in rows if row["id"] != evoke)
        order = [evoke, damage] if respond_after_entry else [damage, evoke]
        act("pilot:A", {"action_id": "order", "order": order})
        if respond_after_entry:
            until(lambda: len(engine.state.stack) == 1 and "pilot:B" in session.pending_principals())
            self.assertEqual("battlefield", engine.state.cards[cloud.object_id].zone)
            self.assertEqual({seat: life - 2 for seat, life in initial_life.items()},
                             {seat: engine.state.players[seat].life for seat in engine.seats})
            act("pilot:B", {"a": "cast", "card": bounce.ref, "targets": [cloud.ref]})
            until(lambda: not engine.state.stack)
            self.assertEqual("hand", engine.state.cards[cloud.object_id].zone)
            self.assertFalse(any(card.is_token for card in engine.state.cards.values()))
            self.assertFalse(any(delay.active for delay in engine.state.delayed_triggers))
            return
        until(lambda: engine.state.cards[cloud.object_id].zone == "graveyard")
        self.assertEqual(initial_life, {seat: engine.state.players[seat].life for seat in engine.seats})
        until(lambda: not engine.state.stack)
        token, = [card for card in engine.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual("Cloudthresher", token.printed_name)
        self.assertEqual({seat: life - 4 for seat, life in initial_life.items()},
                         {seat: engine.state.players[seat].life for seat in engine.seats})
        self.assertIn("haste", engine._combat_keywords(token))

        until(lambda: engine.state.step == "end_step")
        self.assertEqual("B", engine.state.active_player)
        self.assertTrue(any(delay.active for delay in engine.state.delayed_triggers))
        until(lambda: engine.state.active_player == "A")
        self.assertEqual("battlefield", engine.state.cards[token.object_id].zone)
        self.assertNotIn("haste", engine._combat_keywords(engine.state.cards[token.object_id]))
        until(lambda: engine.state.pending_decision.kind == "semantic.choice")
        self.assertEqual(("A", "end_step"), (engine.state.active_player, engine.state.step))
        act("pilot:A", {"action_id": "choose", "pay": False})
        self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in engine.state.cards.values()))

    def test_ashling_copies_batch_sacrifices_using_predeparture_subtypes_and_controller(self):
        session = _make_session(
            self.db, 20261518, seats="ABCD",
            extra_cards=("Barter in Blood", "Fire Elemental", "Maskwood Nexus", "Rest in Peace"),
        )
        engine = session.engine

        def place(name, ref, seat="A", zone="battlefield"):
            return _place_card(engine, self.db, name, seat=seat, zone=zone, ref=ref)

        ashling = place(ASHLING_NAME, "ASH-BATCH")
        bear = place("Grizzly Bears", "ELEMENTAL-BEAR")
        opponent_elemental = place("Fire Elemental", "BATCH-OPPONENT", "B")
        opponent_bear = place("Grizzly Bears", "BATCH-OTHER", "B")
        place("Maskwood Nexus", "TYPE-GRANT")
        place("Rest in Peace", "EXILE-REPLACEMENT", "B")
        barter = place("Barter in Blood", "SACRIFICE-BATCH", zone="hand")
        engine.state.players["A"].mana_pool.update({"B": 2, "C": 2})
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine.pump()

        def act(seat, action):
            result = session.act(f"pilot:{seat}", action)
            self.assertTrue(result.ok, result.summary)

        act("A", {"a": "cast", "card": barter.ref})
        for _ in range(32):
            decision = engine.state.pending_decision
            if not engine.state.stack and decision.kind == "priority":
                break
            principal = session.pending_principals()[0]
            seat = principal.split(":")[-1]
            if decision.kind == "priority":
                pass_current(session)
            elif decision.kind == "choice.apnap":
                choices = {"A": (ashling, bear), "B": (opponent_elemental, opponent_bear)}
                act(seat, {"action_id": "choose", "cards": [card.ref for card in choices.get(seat, ())]})
            elif decision.kind == "trigger.order":
                self.assertEqual("A", seat)
                rows = session.packet(principal, full=True)["decision"]["ctx"]["triggers"]
                self.assertEqual(2, len(rows))
                act(seat, {"action_id": "order", "order": [row["id"] for row in rows]})
            else:
                self.fail(f"Unexpected decision during Barter in Blood: {decision.kind}")
        else:
            self.fail("The sacrifice batch and copy triggers did not resolve")

        for departed in (ashling, bear, opponent_elemental, opponent_bear):
            self.assertEqual("exile", engine.state.cards[departed.object_id].zone)
        tokens = [card for card in engine.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertCountEqual([ASHLING_NAME, "Grizzly Bears"], [token.printed_name for token in tokens])
        copied_bear = next(token for token in tokens if token.printed_name == "Grizzly Bears")
        self.assertEqual("Creature \u2014 Bear", engine._copyable_characteristics(copied_bear)["type_line"])

    # ------------------------------------------------------------------
    # Unbound Flourishing live cast & activation triggers
    # ------------------------------------------------------------------

    def test_p1_w2_e2e_unbound_cast_permanent_x_enqueues_double_x_trigger(self):
        session = _make_session(self.db, 20261503)
        engine = session.engine

        uf = _place_card(engine, self.db, UNBOUND_NAME, seat="A", zone="battlefield", ref="UF1")
        endless = _place_card(engine, self.db, "Endless One", seat="A", zone="hand", ref="EO1")
        engine.state.players["A"].mana_pool = {"C": 3}

        proposal = build_cast_proposal(
            engine,
            CastProposalRequest(
                actor="A",
                card_ref=endless.ref,
                zones=("hand",),
                x_value=3,
                submission=freeze_json({"x": 3}),
            ),
        )
        self.assertEqual(proposal.object_id, endless.object_id)
        commit_cast(engine, proposal, {"x": 3})

        uf_items = _enqueued_triggers(engine, f"{UNBOUND_MECHANIC}:double_x")
        self.assertEqual(len(uf_items), 1)
        trig = uf_items[0]
        self.assertEqual(trig["controller"], "A")
        self.assertEqual(trig["source_object_id"], uf.object_id)
        self.assertEqual(trig["context"].get(DOUBLE_MARKER_FIELD), 1)
        self.assertEqual(trig["context"].get("op"), DOUBLE_X_OPERATION)
        desc = trig["context"]["unbound_flourishing_descriptor"]
        self.assertEqual(desc["x_value"], 3)
        self.assertEqual(desc["factor"], 2)
        self.assertEqual(desc["source_ref"], uf.ref)

    def test_p1_w2_e2e_unbound_cast_sorcery_x_enqueues_copy_trigger(self):
        session = _make_session(self.db, 20261504)
        engine = session.engine

        uf = _place_card(engine, self.db, UNBOUND_NAME, seat="A", zone="battlefield", ref="UF2")
        blaze = _place_card(engine, self.db, "Blaze", seat="A", zone="hand", ref="BLZ1")
        engine.state.players["A"].mana_pool = {"R": 1, "C": 4}

        proposal = build_cast_proposal(
            engine,
            CastProposalRequest(
                actor="A",
                card_ref=blaze.ref,
                zones=("hand",),
                x_value=4,
                targets=freeze_json(["B"]),
                submission=freeze_json({"x": 4, "targets": ["B"]}),
            ),
        )
        self.assertEqual(proposal.object_id, blaze.object_id)
        commit_cast(engine, proposal, {"x": 4, "targets": ["B"]})

        uf_items = _enqueued_triggers(engine, f"{UNBOUND_MECHANIC}:copy_spell")
        self.assertEqual(len(uf_items), 1)
        trig = uf_items[0]
        self.assertEqual(trig["controller"], "A")
        self.assertEqual(trig["source_object_id"], uf.object_id)
        self.assertEqual(trig["context"].get(COPY_MARKER_FIELD), 1)
        self.assertEqual(trig["context"].get("op"), COPY_X_OPERATION)
        desc = trig["context"]["unbound_flourishing_descriptor"]
        self.assertEqual(desc["copied_kind"], "spell")
        self.assertEqual(desc["x_value"], 4)
        self.assertEqual(desc["existing_targets"], ["B"])
        self.assertTrue(desc["may_choose_new_targets"])

    def test_p1_w2_e2e_unbound_ignores_non_x_and_opponent_spells(self):
        session = _make_session(self.db, 20261505)
        engine = session.engine

        _place_card(engine, self.db, UNBOUND_NAME, seat="A", zone="battlefield", ref="UF3")
        bear = _place_card(engine, self.db, "Grizzly Bears", seat="A", zone="hand", ref="GB3")
        engine.state.players["A"].mana_pool = {"G": 1, "C": 1}

        bear_prop = build_cast_proposal(
            engine,
            CastProposalRequest(
                actor="A",
                card_ref=bear.ref,
                zones=("hand",),
            ),
        )
        self.assertEqual(bear_prop.object_id, bear.object_id)
        commit_cast(engine, bear_prop, {})
        self.assertEqual(_all_enqueued_unbound_triggers(engine), [])

        # Opponent casting an {X} spell must not trigger A's Unbound Flourishing
        engine.state.stack.clear()
        engine.state.active_player = "B"
        engine.state.priority_player = "B"
        opp_endless = _place_card(engine, self.db, "Endless One", seat="B", zone="hand", ref="EO_OPP")
        engine.state.players["B"].mana_pool = {"C": 2}
        opp_prop = build_cast_proposal(
            engine,
            CastProposalRequest(
                actor="B",
                card_ref=opp_endless.ref,
                zones=("hand",),
                x_value=2,
                submission=freeze_json({"x": 2}),
            ),
        )
        self.assertEqual(opp_prop.object_id, opp_endless.object_id)
        commit_cast(engine, opp_prop, {"x": 2})
        self.assertEqual(_all_enqueued_unbound_triggers(engine), [])

    def test_p1_w2_e2e_unbound_activation_x_enqueues_copy_ability_triggers(self):
        session = _make_session(self.db, 20261506)
        engine = session.engine

        uf1 = _place_card(engine, self.db, UNBOUND_NAME, seat="A", zone="battlefield", ref="UF4A")
        uf2 = _place_card(engine, self.db, UNBOUND_NAME, seat="A", zone="battlefield", ref="UF4B")
        cinder = _place_card(engine, self.db, "Cinder Elemental", seat="A", zone="battlefield", ref="CE1")

        cinder_rec = self.db.lookup("Cinder Elemental", fuzzy=False)
        pyre_rec = self.db.lookup("Pyre Charger", fuzzy=False)
        x_abilities = parse_activated_abilities(card_name=cinder_rec.name, oracle_text=cinder_rec.oracle_text, keywords=cinder_rec.keywords)
        non_x_abilities = parse_activated_abilities(card_name=pyre_rec.name, oracle_text=pyre_rec.oracle_text, keywords=pyre_rec.keywords)
        self.assertTrue(x_abilities, "Expected parsed {X} activated ability on Cinder Elemental")
        self.assertTrue(non_x_abilities, "Expected parsed non-{X} activated ability on Pyre Charger")
        x_ability = x_abilities[0]
        non_x_ability = non_x_abilities[0]
        item = StackItem(
            stack_id="stack:p115-act-x",
            ref="S:ACTX",
            kind="activated_ability",
            controller="A",
            label="Cinder Elemental ability",
            source_object_id=cinder.object_id,
            targets=["B"],
            x_value=3,
            visibility=list(engine.seats),
        )
        proposal = SimpleNamespace(seat="A")

        # Non-X activation produces no Unbound Flourishing trigger
        _dispatch_completed_activation_triggers(
            engine, proposal, item, None, non_x_ability, None, None
        )
        self.assertEqual(_all_enqueued_unbound_triggers(engine), [])

        # X activation with 2 Unbound Flourishing permanents produces 2 copy_ability triggers
        _dispatch_completed_activation_triggers(
            engine, proposal, item, None, x_ability, None, None
        )
        uf_items = _enqueued_triggers(engine, f"{UNBOUND_MECHANIC}:copy_ability")
        self.assertEqual(len(uf_items), 2)
        self.assertEqual(
            {si["source_object_id"] for si in uf_items},
            {uf1.object_id, uf2.object_id},
        )
        for trig in uf_items:
            self.assertEqual(trig["controller"], "A")
            self.assertEqual(trig["context"].get(COPY_MARKER_FIELD), 1)
            self.assertEqual(trig["context"].get("op"), COPY_X_OPERATION)
            desc = trig["context"]["unbound_flourishing_descriptor"]
            self.assertEqual(desc["copied_kind"], "activated_ability")
            self.assertEqual(desc["x_value"], 3)
            self.assertEqual(list(desc["existing_targets"]), ["B"])
            self.assertTrue(desc["may_choose_new_targets"])


if __name__ == "__main__":
    unittest.main()
