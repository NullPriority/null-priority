"""Live CommanderSession E2E tests for P1-15: Ashling, the Limitless and Unbound Flourishing."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import keep_all
from quorune import CommanderSession, GameConfig
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.evoke import EVOKE_PAYMENT_FIELD, validate_evoke_payment_marker
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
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


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _make_five_color_deck(name: str) -> DeckDefinition:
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
        ],
        ["Kenrith, the Returned King"],
    )


def _make_session(db: CardDatabase, seed: int) -> CommanderSession:
    deck_a = _make_five_color_deck("P115-A")
    deck_b = _make_five_color_deck("P115-B")
    session = CommanderSession.create(
        db,
        {"A": deck_a, "B": deck_b},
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
        self.assertFalse(ash_ir.faces[0].nodes[1].lowerable)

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
        self.assertFalse(uf_ir.faces[0].nodes[0].lowerable)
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
        engine.state.players["A"].mana_pool = {"C": 4}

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
        engine.state.players["A"].mana_pool = {"C": 4}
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
