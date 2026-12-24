"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-24`` (``p2-b2-09``).

Cards covered (3):
1. Hakbal of the Surging Soul (``687e772a-cdfe-41fd-a066-6cb3aee04193``, LCC)
   - Node 0: At the beginning of combat on your turn, each Merfolk creature you control explores.
   - Node 1: Whenever Hakbal attacks, you may put a land card from your hand onto the battlefield.
     If you don't, draw a card.
2. King Narfi's Betrayal (``35c416c6-f522-4b4c-93db-75c4e01843d1``, KHM)
   - Chapter I: Each player mills four cards. Then you may exile a creature or planeswalker card
     from each graveyard.
   - Chapters II, III: Until end of turn, you may cast spells from among cards exiled with this
     Saga, and you may spend mana as though it were mana of any color to cast those spells.
3. Nicanzil, Current Conductor (``4cb86fb6-3e06-4c67-aee0-d5952178f664``, LCI)
   - Node 0: Whenever a creature you control explores a land card, you may put a land card from
     your hand onto the battlefield tapped.
   - Node 1: Whenever a creature you control explores a nonland card, put a +1/+1 counter on
     Nicanzil.
"""

from __future__ import annotations

from tests import p2_session_fixture as p2_session

from collections import UserDict
import copy
from dataclasses import replace
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.common import resolve_pinned_card_db

import _quorune_rules_native
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.explore_action_model import CREATURE_EXPLORE_EVENT
from quorune.impulse_access import expire_temporary_play_permissions
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.opponent_library_exile import opponent_library_exile_spend_context
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.saga_progression import dispatch_saga_chapters, dispatch_saga_entry_chapters
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import (
    bounce_exile_04_runtime,
    default_semantic_handler_registry,
    stack_effect_binding,
)
from quorune.semantic_runtime.bounce_exile_04_runtime import (
    HAKBAL_ATTACK_CAPABILITY,
    HAKBAL_ATTACK_DEPS,
    HAKBAL_ATTACK_OP,
    HAKBAL_ATTACK_TEMPLATE_ID,
    HAKBAL_COMBAT_EXPLORE_CAPABILITY,
    HAKBAL_COMBAT_EXPLORE_DEPS,
    HAKBAL_COMBAT_EXPLORE_OP,
    HAKBAL_COMBAT_EXPLORE_TEMPLATE_ID,
    HAKBAL_ORACLE_ID,
    NARFI_CH1_CAPABILITY,
    NARFI_CH1_DEPS,
    NARFI_CH1_EXILE_OP,
    NARFI_CH1_MILL_OP,
    NARFI_CH1_TEMPLATE_ID,
    NARFI_CH23_CAPABILITY,
    NARFI_CH23_DEPS,
    NARFI_CH23_OP,
    NARFI_CH23_TEMPLATE_ID,
    NARFI_EXILE_SOURCE_KEY,
    NARFI_ORACLE_ID,
    NICANZIL_LAND_CAPABILITY,
    NICANZIL_LAND_DEPS,
    NICANZIL_LAND_OP,
    NICANZIL_LAND_TEMPLATE_ID,
    NICANZIL_NONLAND_CAPABILITY,
    NICANZIL_NONLAND_DEPS,
    NICANZIL_NONLAND_OP,
    NICANZIL_NONLAND_TEMPLATE_ID,
    NICANZIL_ORACLE_ID,
    is_card_exiled_by_narfi,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_24.json"

_TARGET_ORACLE_IDS = (HAKBAL_ORACLE_ID, NARFI_ORACLE_ID, NICANZIL_ORACLE_ID)
_TARGET_OPS = frozenset(
    {
        HAKBAL_COMBAT_EXPLORE_OP,
        HAKBAL_ATTACK_OP,
        NARFI_CH1_MILL_OP,
        NARFI_CH1_EXILE_OP,
        NARFI_CH23_OP,
        NICANZIL_LAND_OP,
        NICANZIL_NONLAND_OP,
    }
)


def _integrated_registry() -> CapabilityRegistry:
    """Use the integrated registry with its real dependencies and evidence."""
    from quorune.rules.capabilities import load_default_capability_registry
    return load_default_capability_registry()


def _is_sb24_program(prog) -> bool:
    return any(hasattr(e, "get") and e.get("op") in _TARGET_OPS for e in (prog.effects or ()))


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB24 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _integrated_registry()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb24_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)

    p2_session.trust_program_keys(engine, target_keys)
    session = CommanderSession._from_opening(db, decks, engine)
    p2_session.finish_declared_mulligans(session)
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb24_seq"):
        engine._p2_sb24_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb24_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb24obj{engine._p2_sb24_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref)


def _clear_zone(engine: CommanderEngine, seat: str, zone: str) -> None:
    ids = list(engine.state.players[seat].zones[zone])
    engine.state.players[seat].zones[zone].clear()
    for oid in ids:
        engine.state.cards.pop(oid, None)


def _push_to_library_top(engine: CommanderEngine, seat: str, card: CardInstance) -> None:
    """Place ``card`` on top of ``seat``'s library (index -1 = top in Quorune)."""
    lib = engine.state.players[seat].zones["library"]
    if card.object_id in lib:
        lib.remove(card.object_id)
    lib.append(card.object_id)
    card.zone = "library"


def _choose_schema(dec, seat: str) -> dict:
    payload = dec.payload_by_actor[seat]
    for action in payload["legal_actions"]:
        if action.get("id") == "choose" or action.get("action") == "choose":
            return action["choice_schema"]
    return payload["legal_actions"][0]["choice_schema"]


def _resolve_all_stack(session: CommanderSession, max_steps: int = 40) -> None:
    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            engine._grant_priority(engine.state.active_player)
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def _dispatch_beginning_combat(engine: CommanderEngine, active_player: str) -> None:
    batch = []
    engine._dispatch_semantic_event(
        "step.begin",
        {"player": active_player, "step": "beginning_combat"},
        trigger_batch=batch,
    )
    if batch:
        from quorune.trigger_processing import enqueue_trigger_batch

        enqueue_trigger_batch(engine, batch)


def _dispatch_attack(engine: CommanderEngine, attacker: CardInstance) -> None:
    batch = []
    engine._dispatch_semantic_event(
        "creature.attacks",
        {"card": attacker.ref, "controller": attacker.controller},
        sources=(attacker,),
        trigger_batch=batch,
    )
    if batch:
        from quorune.trigger_processing import enqueue_trigger_batch

        enqueue_trigger_batch(engine, batch)


def _dispatch_explore_event(
    engine: CommanderEngine,
    explorer: CardInstance,
    *,
    result: str,
    revealed_ref: str | None = None,
) -> None:
    from quorune.trigger_processing import enqueue_trigger_batch

    details = {
        "player": explorer.controller,
        "controller": explorer.controller,
        "card": explorer.ref,
        "explorer": explorer.ref,
        "explorer_logical_object_id": explorer.logical_object_id,
        "result": result,
        "types": ["creature"],
        "reason": "test explore",
    }
    if revealed_ref is not None:
        details["revealed_card"] = revealed_ref
    batch = []
    engine._dispatch_semantic_event(CREATURE_EXPLORE_EVENT, details, trigger_batch=batch)
    if batch:
        enqueue_trigger_batch(engine, batch)


class P2Sb24ContractAndCompileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = load_default_capability_registry()
        cls.trusted_reg = _integrated_registry()

    def test_native_extension_and_registries_wired(self) -> None:
        self.assertIsNotNone(_quorune_rules_native)
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        for op in (NARFI_CH1_MILL_OP, NARFI_CH23_OP, NICANZIL_NONLAND_OP):
            self.assertIsNotNone(hreg.describe(op), op)
        for op in (HAKBAL_COMBAT_EXPLORE_OP, HAKBAL_ATTACK_OP, NARFI_CH1_EXILE_OP, NICANZIL_LAND_OP):
            self.assertIsNotNone(creg.handler_for_operation(op), op)

    def test_compile_bind_and_fragment_contract(self) -> None:
        expected = {
            HAKBAL_ORACLE_ID: (
                2,
                {0: HAKBAL_COMBAT_EXPLORE_TEMPLATE_ID, 1: HAKBAL_ATTACK_TEMPLATE_ID},
            ),
            NARFI_ORACLE_ID: (
                3,
                {0: NARFI_CH1_TEMPLATE_ID, 1: NARFI_CH23_TEMPLATE_ID, 2: NARFI_CH23_TEMPLATE_ID},
            ),
            NICANZIL_ORACLE_ID: (
                2,
                {0: NICANZIL_LAND_TEMPLATE_ID, 1: NICANZIL_NONLAND_TEMPLATE_ID},
            ),
        }
        sem = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        for rec in records:
            ir = compile_oracle_card(rec, capability_registry=self.default_reg, capability_profile="commander_review")
            nodes = ir.faces[0].nodes
            exp_len, exp_tmpls = expected[rec.oracle_id]
            self.assertEqual(len(nodes), exp_len, rec.name)
            for idx, tpl in exp_tmpls.items():
                self.assertEqual(nodes[idx].template_id, tpl, (rec.name, idx))
                self.assertTrue(nodes[idx].lowerable, (rec.name, idx))

        # Check Narfi chapter events explicitly.
        narfi_ir = compile_oracle_card(
            self.db.by_oracle_id(NARFI_ORACLE_ID),
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(
            [n.event for n in narfi_ir.faces[0].nodes],
            ["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"],
        )

        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        bound = 0
        for rec in records:
            for prog in list(sem.programs_for_oracle(rec.oracle_id)):
                if _is_sb24_program(prog):
                    closure = dict(prog.capability_closure or {})
                    closure["trusted"] = True
                    closure["blockers"] = []
                    trusted = replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure)
                    sem.put(trusted)
                    bind_semantic_program_runtime(trusted, capability_registry=self.trusted_reg, profile="commander_review")
                    bound += 1
        self.assertEqual(bound, 7)

        if _FRAGMENT_PATH.exists():
            payload = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(len(payload["capabilities"]), 6)


class P2Sb24HakbalEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_hakbal_combat_explore_multiple_merfolk_with_order_and_land_nonland(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            hakbal = _add_card(engine, HAKBAL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="hakbal-a")
            atlantis = _add_card(engine, "Lord of Atlantis", "A", "battlefield", ref="atlantis-a")
            bear = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="bear-a")

            top_nonland = _add_card(engine, "Lightning Bolt", "A", "library", ref="bolt-top")
            top_land = _add_card(engine, "Forest", "A", "library", ref="forest-top")
            _push_to_library_top(engine, "A", top_nonland)
            _push_to_library_top(engine, "A", top_land)

            _dispatch_beginning_combat(engine, "A")
            _resolve_all_stack(session)

            # Ordering choice must include only the 2 Merfolk, not Grizzly Bears.
            dec = session.state.pending_decision
            self.assertIsNotNone(dec)
            legal_refs = set(_choose_schema(dec, "A")["legal_refs"])
            self.assertEqual(legal_refs, {hakbal.ref, atlantis.ref})
            self.assertNotIn(bear.ref, legal_refs)

            # Choose Hakbal to explore first -> reveals Forest -> goes to hand automatically.
            res = session.act("pilot:A", {"action_id": "choose", "card": hakbal.ref})
            self.assertTrue(res.ok, res)
            _resolve_all_stack(session)
            self.assertEqual(top_land.zone, "hand")

            # Last Merfolk (Lord of Atlantis) explores automatically -> reveals Bolt -> +1/+1 counter + GY/top choice.
            self.assertEqual(atlantis.counters.get("+1/+1", 0), 1)
            dec2 = session.state.pending_decision
            self.assertIsNotNone(dec2)
            res2 = session.act("pilot:A", {"action_id": "choose", "choice": "graveyard"})
            self.assertTrue(res2.ok, res2)
            _resolve_all_stack(session)

            self.assertEqual(top_nonland.zone, "graveyard")
            self.assertEqual(hakbal.counters.get("+1/+1", 0), 0)
            self.assertEqual(atlantis.counters.get("+1/+1", 0), 1)
            self.assertEqual(bear.counters.get("+1/+1", 0), 0)
            h = authoritative_state_hash(engine.state)
            self.assertEqual(len(h), 64)
            # Re-reading authoritative state hash without mutation must be deterministic.
            self.assertEqual(h, authoritative_state_hash(engine.state))
            return (
                top_land.zone,
                top_nonland.zone,
                hakbal.counters.get("+1/+1", 0),
                atlantis.counters.get("+1/+1", 0),
                bear.counters.get("+1/+1", 0),
            )

        self.assertEqual(_run(2401), _run(2401))

    def test_hakbal_ignores_non_merfolk_and_opponent_combat_and_empty_library_counter(self) -> None:
        session, _ = _build_session(self.db, 2402)
        engine = session.engine
        hakbal = _add_card(engine, HAKBAL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="hakbal-a")
        opp_merfolk = _add_card(engine, "Lord of Atlantis", "B", "battlefield", ref="atlantis-b")

        # Opponent B's beginning of combat does NOT trigger A's Hakbal.
        _dispatch_beginning_combat(engine, "B")
        _resolve_all_stack(session)
        self.assertEqual(hakbal.counters.get("+1/+1", 0), 0)
        self.assertEqual(opp_merfolk.counters.get("+1/+1", 0), 0)

        # Empty A's library; A's beginning of combat puts a +1/+1 counter on Hakbal (Scryfall 2023-11-10).
        _clear_zone(engine, "A", "library")
        _dispatch_beginning_combat(engine, "A")
        _resolve_all_stack(session)
        self.assertEqual(hakbal.counters.get("+1/+1", 0), 1)
        self.assertEqual(opp_merfolk.counters.get("+1/+1", 0), 0)

    def test_hakbal_attack_puts_land_untapped_and_declining_or_no_land_draws(self) -> None:
        # (a) Choose a land from hand -> enters battlefield UNTAPPED.
        s1, _ = _build_session(self.db, 2403)
        e1 = s1.engine
        hakbal = _add_card(e1, HAKBAL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="hakbal-a")
        _clear_zone(e1, "A", "hand")
        land = _add_card(e1, "Forest", "A", "hand", ref="forest-hand")
        _dispatch_attack(e1, hakbal)
        _resolve_all_stack(s1)
        res = s1.act("pilot:A", {"action_id": "choose", "cards": [land.ref]})
        self.assertTrue(res.ok, res)
        _resolve_all_stack(s1)
        self.assertEqual(land.zone, "battlefield")
        self.assertFalse(land.tapped)

        # (b) Decline land -> draw 1 card.
        s2, _ = _build_session(self.db, 2404)
        e2 = s2.engine
        hakbal2 = _add_card(e2, HAKBAL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="hakbal-a2")
        _clear_zone(e2, "A", "hand")
        land2 = _add_card(e2, "Forest", "A", "hand", ref="forest-hand2")
        before_hand = len(e2.state.players["A"].zones["hand"])
        _dispatch_attack(e2, hakbal2)
        _resolve_all_stack(s2)
        res2 = s2.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res2.ok, res2)
        _resolve_all_stack(s2)
        self.assertEqual(land2.zone, "hand")
        self.assertEqual(len(e2.state.players["A"].zones["hand"]), before_hand + 1)

        # (c) No land in hand -> auto-draw 1 card without prompting.
        s3, _ = _build_session(self.db, 2405)
        e3 = s3.engine
        hakbal3 = _add_card(e3, HAKBAL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="hakbal-a3")
        _clear_zone(e3, "A", "hand")
        before_hand3 = len(e3.state.players["A"].zones["hand"])
        _dispatch_attack(e3, hakbal3)
        _resolve_all_stack(s3)
        self.assertEqual(len(e3.state.players["A"].zones["hand"]), before_hand3 + 1)

    def test_hakbal_attack_land_choice_is_actor_private_and_skips_land_drop(self) -> None:
        session, _ = _build_session(self.db, 2406)
        engine = session.engine
        hakbal = _add_card(engine, HAKBAL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="hakbal-a")
        _clear_zone(engine, "A", "hand")
        land = _add_card(engine, "Island", "A", "hand", ref="island-secret")
        before_lands_played = engine.state.players["A"].land_plays_remaining

        _dispatch_attack(engine, hakbal)
        _resolve_all_stack(session)

        # Privacy check: opponent B cannot see A's private hand land refs.
        proj_b = session.packet("pilot:B", full=True)
        self.assertNotIn(land.ref, json.dumps(proj_b))
        self.assertFalse(StateProjector(engine.card_db, engine.state)._card_visible(land, "pilot:B"))

        res = session.act("pilot:A", {"action_id": "choose", "cards": [land.ref]})
        self.assertTrue(res.ok, res)
        _resolve_all_stack(session)
        self.assertEqual(land.zone, "battlefield")
        self.assertEqual(engine.state.players["A"].land_plays_remaining, before_lands_played)


class P2Sb24NicanzilEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_nicanzil_explore_land_puts_hand_land_tapped_and_supports_decline(self) -> None:
        session, _ = _build_session(self.db, 2410)
        engine = session.engine
        nicanzil = _add_card(engine, NICANZIL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="nicanzil-a")
        _clear_zone(engine, "A", "hand")
        land = _add_card(engine, "Forest", "A", "hand", ref="forest-secret")
        before_lands_played = engine.state.players["A"].land_plays_remaining

        _dispatch_explore_event(engine, nicanzil, result="land_revealed", revealed_ref=land.ref)
        _resolve_all_stack(session)

        # Opponent B must not see A's hand land refs.
        proj_b = session.packet("pilot:B", full=True)
        self.assertNotIn(land.ref, json.dumps(proj_b))
        self.assertFalse(StateProjector(engine.card_db, engine.state)._card_visible(land, "pilot:B"))

        res = session.act("pilot:A", {"action_id": "choose", "cards": [land.ref]})
        self.assertTrue(res.ok, res)
        _resolve_all_stack(session)

        self.assertEqual(land.zone, "battlefield")
        self.assertTrue(land.tapped)
        self.assertEqual(engine.state.players["A"].land_plays_remaining, before_lands_played)

        # Decline test (isolated session; no draw, land stays in hand).
        s2, _ = _build_session(self.db, 2413)
        e2 = s2.engine
        nicanzil2 = _add_card(e2, NICANZIL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="nicanzil-a2")
        _clear_zone(e2, "A", "hand")
        land2 = _add_card(e2, "Island", "A", "hand", ref="island-hand")
        before_hand = len(e2.state.players["A"].zones["hand"])
        _dispatch_explore_event(e2, nicanzil2, result="land_revealed", revealed_ref=land2.ref)
        _resolve_all_stack(s2)
        dec2 = s2.state.pending_decision
        self.assertIsNotNone(dec2)
        self.assertEqual(dec2.kind, "semantic.choice", dec2)
        res2 = s2.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res2.ok, res2)
        _resolve_all_stack(s2)
        self.assertEqual(land2.zone, "hand")
        self.assertEqual(len(e2.state.players["A"].zones["hand"]), before_hand)

    def test_nicanzil_explore_nonland_puts_counter_for_top_and_graveyard_choices(self) -> None:
        session, _ = _build_session(self.db, 2411)
        engine = session.engine
        nicanzil = _add_card(engine, NICANZIL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="nicanzil-a")
        bear = _add_card(engine, "Grizzly Bears", "A", "battlefield", ref="bear-a")

        _dispatch_explore_event(engine, bear, result="nonland_top_choice")
        _resolve_all_stack(session)
        self.assertEqual(nicanzil.counters.get("+1/+1", 0), 1)

        _dispatch_explore_event(engine, bear, result="nonland_graveyard_choice")
        _resolve_all_stack(session)
        self.assertEqual(nicanzil.counters.get("+1/+1", 0), 2)

        # If Nicanzil leaves the battlefield before resolution, cleanly no-op.
        _dispatch_explore_event(engine, bear, result="nonland_top_choice")
        begin_pending_trigger_batch(engine)
        ZoneTransitionOwner(engine).move_card(
            nicanzil.object_id,
            "graveyard",
            reason="remove nicanzil",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertEqual(nicanzil.zone, "graveyard")

    def test_nicanzil_ignores_empty_library_and_opponent_explore(self) -> None:
        session, _ = _build_session(self.db, 2412)
        engine = session.engine
        nicanzil = _add_card(engine, NICANZIL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="nicanzil-a")
        opp_bear = _add_card(engine, "Grizzly Bears", "B", "battlefield", ref="bear-b")
        _add_card(engine, "Forest", "A", "hand", ref="forest-a")

        _dispatch_explore_event(engine, nicanzil, result="empty_library")
        _resolve_all_stack(session)
        self.assertEqual(nicanzil.counters.get("+1/+1", 0), 0)

        _dispatch_explore_event(engine, opp_bear, result="nonland_top_choice")
        _resolve_all_stack(session)
        self.assertEqual(nicanzil.counters.get("+1/+1", 0), 0)

        _dispatch_explore_event(engine, opp_bear, result="land_revealed")
        _resolve_all_stack(session)
        self.assertEqual(session.state.pending_decision.kind, "priority")


class P2Sb24HakbalNicanzilInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_hakbal_explore_queues_nicanzil_triggers_until_after_all_explores(self) -> None:
        session, _ = _build_session(self.db, 2420)
        engine = session.engine
        hakbal = _add_card(engine, HAKBAL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="hakbal-a")
        nicanzil = _add_card(engine, NICANZIL_ORACLE_ID, "A", "battlefield", by_oid=True, ref="nicanzil-a")
        _clear_zone(engine, "A", "hand")

        bolt = _add_card(engine, "Lightning Bolt", "A", "library", ref="bolt-top")
        forest = _add_card(engine, "Forest", "A", "library", ref="forest-top")
        _push_to_library_top(engine, "A", bolt)
        _push_to_library_top(engine, "A", forest)

        _dispatch_beginning_combat(engine, "A")
        _resolve_all_stack(session)

        # Pick Hakbal first -> reveals Forest (goes to hand), Nicanzil's land trigger is queued (NOT yet resolved!).
        res = session.act("pilot:A", {"action_id": "choose", "card": hakbal.ref})
        self.assertTrue(res.ok, res)
        _resolve_all_stack(session)
        self.assertEqual(forest.zone, "hand")
        self.assertEqual(nicanzil.counters.get("+1/+1", 0), 1)  # Nicanzil's own nonland explore counter

        # Finish Nicanzil's nonland explore choice (top).
        dec_explore = session.state.pending_decision
        self.assertIsNotNone(dec_explore)
        res2 = session.act("pilot:A", {"action_id": "choose", "choice": "top"})
        self.assertTrue(res2.ok, res2)

        # Now Nicanzil's queued triggers resolve: land trigger lets A put the JUST-EXPLORED Forest onto battlefield tapped!
        _resolve_all_stack(session)
        while session.state.pending_decision is not None and session.state.pending_decision.kind != "priority":
            dec = session.state.pending_decision
            if dec.kind == "trigger.order":
                triggers = dec.payload_by_actor["A"]["triggers"]
                order = [item["id"] for item in triggers]
                r = session.act("pilot:A", {"action_id": "order", "order": order})
                self.assertTrue(r.ok, r)
            else:
                schema = _choose_schema(dec, "A")
                if schema.get("field") == "cards":
                    self.assertIn(forest.ref, schema["legal_refs"])
                    r = session.act("pilot:A", {"action_id": "choose", "cards": [forest.ref]})
                    self.assertTrue(r.ok, r)
                else:
                    break
            _resolve_all_stack(session)

        self.assertEqual(forest.zone, "battlefield")
        self.assertTrue(forest.tapped)
        # Nicanzil got +1/+1 from exploring Bolt AND +1/+1 from its own triggered ability.
        self.assertEqual(nicanzil.counters.get("+1/+1", 0), 2)


class NarfiOccurrenceDispatchContractTests(unittest.TestCase):
    @staticmethod
    def _trigger(event: str, **context) -> SimpleNamespace:
        return SimpleNamespace(
            kind="triggered_ability",
            controller="A",
            source_object_id="departed-saga",
            context={"currently_resolving": True, "event": event, **context},
        )

    def test_mill_binds_original_trigger_and_exact_count(self) -> None:
        item = self._trigger("saga.chapter.1")
        for count_fields, expected_count in (({}, 4), ({"count": 2}, 2)):
            with self.subTest(count_fields=count_fields):
                bound_item, effect = stack_effect_binding._bind_original_occurrence_result(
                    object(), item, {"op": "p2_b2_09_narfi_chapter_1_mill", **count_fields}
                )
                self.assertIs(bound_item, item)
                self.assertEqual(effect, {
                    "op": "p2_b2_09_narfi_chapter_1_mill",
                    "p2_b2_09_version": 1,
                    "player": "A",
                    "count": expected_count,
                })

    def test_mill_rejects_malformed_counts_and_checks_event_first(self) -> None:
        count_error = "King Narfi chapter I mill count must be a positive integer"
        event_error = "King Narfi chapter I mill requires a saga.chapter.1 occurrence"
        for event, count, message in (
            ("saga.chapter.1", True, count_error),
            ("saga.chapter.1", 0, count_error),
            ("saga.chapter.1", 4.0, count_error),
            ("saga.chapter.2", True, event_error),
        ):
            with self.subTest(event=event, count=count):
                with self.assertRaises(SemanticNodeError) as raised:
                    stack_effect_binding._bind_original_occurrence_result(
                        object(), self._trigger(event), {"op": "p2_b2_09_narfi_chapter_1_mill", "count": count}
                    )
                self.assertEqual(str(raised.exception), message)
                self.assertIs(type(raised.exception.__cause__), ValueError)
                self.assertEqual(str(raised.exception.__cause__), message)

    def test_exile_resume_copies_empty_continuation_without_state_lookup(self) -> None:
        item = self._trigger("saga.chapter.1")
        raw_effect = {
            "op": "p2_b2_09_narfi_chapter_1_exile",
            "_remaining_owners": [],
            "_source_logical_object_id": "retained-saga-incarnation",
        }
        bound_item, effect = stack_effect_binding._bind_original_occurrence_result(object(), item, raw_effect)
        self.assertIs(bound_item, item)
        self.assertIsNot(effect, raw_effect)
        self.assertEqual(effect, raw_effect)
        self.assertIs(effect["_remaining_owners"], raw_effect["_remaining_owners"])

    def test_exile_resume_checks_event_before_copying(self) -> None:
        item = self._trigger("saga.chapter.2")
        raw_effect = UserDict({"op": "p2_b2_09_narfi_chapter_1_exile", "_remaining_owners": []})
        with patch.object(raw_effect, "keys", side_effect=AssertionError("invalid continuation was copied")):
            with self.assertRaises(SemanticNodeError) as raised:
                stack_effect_binding._bind_original_occurrence_result(object(), item, raw_effect)
        self.assertEqual(str(raised.exception), "King Narfi chapter I exile requires a saga.chapter.1 occurrence")
        self.assertIs(type(raised.exception.__cause__), ValueError)

    def test_permission_uses_retained_logical_identity_after_departure(self) -> None:
        for event in ("saga.chapter.2", "saga.chapter.3"):
            with self.subTest(event=event):
                item = self._trigger(event, source_logical_object_id="retained-saga-incarnation")
                bound_item, effect = stack_effect_binding._bind_original_occurrence_result(
                    object(), item, {"op": "p2_b2_09_narfi_chapter_23_grant_cast"}
                )
                self.assertIs(bound_item, item)
                self.assertEqual(effect, {
                    "op": "p2_b2_09_narfi_chapter_23_grant_cast",
                    "p2_b2_09_version": 1,
                    "player": "A",
                    "_source_object_id": "departed-saga",
                    "_source_logical_object_id": "retained-saga-incarnation",
                })

    def test_miss_reads_and_compares_each_operation_in_order(self) -> None:
        trace = []

        class UnmatchedOperation:
            def __eq__(self, other):
                trace.append(("compare", other))
                return False

        class TracedEffect(dict):
            def get(self, key, default=None):
                trace.append(("get", key))
                return UnmatchedOperation()

        result = bounce_exile_04_runtime._bind_narfi_occurrence(object(), object(), TracedEffect())
        self.assertIsNone(result)
        self.assertEqual(trace, [
            ("get", "op"), ("compare", "p2_b2_09_narfi_chapter_1_mill"),
            ("get", "op"), ("compare", "p2_b2_09_narfi_chapter_1_exile"),
            ("get", "op"), ("compare", "p2_b2_09_narfi_chapter_23_grant_cast"),
        ])

    def test_narfi_miss_falls_through_to_nicanzil(self) -> None:
        item = self._trigger("creature.explores")
        raw_effect = {"op": "p2_b2_09_nicanzil_explore_land_put_tapped"}
        bound_item, effect = stack_effect_binding._bind_original_occurrence_result(object(), item, raw_effect)
        self.assertIs(bound_item, item)
        self.assertEqual(effect, {**raw_effect, "p2_b2_09_version": 1, "player": "A"})

    def test_claimed_none_is_returned_with_the_original_trigger(self) -> None:
        host = object()
        item = self._trigger("saga.chapter.1")
        raw_effect = {"op": "p2_b2_09_narfi_chapter_1_mill"}
        with patch.object(bounce_exile_04_runtime, "bind_narfi_chapter_1_mill", return_value=None) as bind_mill:
            bound_item, effect = stack_effect_binding._bind_original_occurrence_result(host, item, raw_effect)
        bind_mill.assert_called_once_with(host, item, raw_effect)
        self.assertIs(bind_mill.call_args.args[2], raw_effect)
        self.assertIs(bound_item, item)
        self.assertIsNone(effect)

    def test_ordinary_combat_claim_precedes_narfi_dispatch(self) -> None:
        host = object()
        item = self._trigger("saga.chapter.1")
        raw_effect = {"op": "p2_b2_09_narfi_chapter_1_mill"}
        combat_result = (item, object())
        with (
            patch.object(stack_effect_binding, "_bind_combat_occurrence", return_value=combat_result) as combat,
            patch.object(bounce_exile_04_runtime, "_bind_narfi_occurrence") as narfi,
        ):
            result = stack_effect_binding._bind_original_occurrence_result(host, item, raw_effect)
        combat.assert_called_once_with(host, item, raw_effect)
        narfi.assert_not_called()
        self.assertIs(result, combat_result)


class P2Sb24KingNarfiEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _enter_narfi(self, engine: CommanderEngine, seat: str = "A", ref: str = "narfi-a") -> CardInstance:
        narfi = _add_card(engine, NARFI_ORACLE_ID, seat, "battlefield", by_oid=True, ref=ref)
        narfi.counters["lore"] = 1
        batch = []
        dispatch_saga_entry_chapters(engine, narfi, trigger_batch=batch)
        if batch:
            from quorune.trigger_processing import enqueue_trigger_batch

            enqueue_trigger_batch(engine, batch)
        return narfi

    def _advance_narfi_lore(self, engine: CommanderEngine, narfi: CardInstance, new_lore: int) -> None:
        prev = narfi.counters.get("lore", 0)
        narfi.counters["lore"] = new_lore
        batch = []
        dispatch_saga_chapters(engine, narfi, previous_lore=prev, trigger_batch=batch)
        if batch:
            from quorune.trigger_processing import enqueue_trigger_batch

            enqueue_trigger_batch(engine, batch)

    def test_narfi_chapter_1_mills_all_players_and_exiles_linked_creature_or_pw(self) -> None:
        session, _ = _build_session(self.db, 2430)
        engine = session.engine
        narfi = self._enter_narfi(engine, "A", ref="narfi-a")

        # Seed a creature in B's graveyard and a planeswalker in C's graveyard, plus creatures on top of A's library.
        b_bear = _add_card(engine, "Grizzly Bears", "B", "graveyard", ref="b-bear-gy")
        c_pw = _add_card(engine, "Jace Beleren", "C", "graveyard", ref="c-pw-gy")
        a_milled_cr = _add_card(engine, "Llanowar Elves", "A", "library", ref="a-elf-top")
        _push_to_library_top(engine, "A", a_milled_cr)

        before_libs = {s: len(engine.state.players[s].zones["library"]) for s in ("A", "B", "C", "D")}
        _resolve_all_stack(session)

        # Every active player must have milled 4 cards BEFORE exile choices.
        for s in ("A", "B", "C", "D"):
            self.assertEqual(len(engine.state.players[s].zones["library"]), before_libs[s] - 4, s)
        self.assertEqual(a_milled_cr.zone, "graveyard")

        # Answer A's exile choices across graveyards: pick a_milled_cr (A), b_bear (B), c_pw (C).
        chosen = {"A": a_milled_cr.ref, "B": b_bear.ref, "C": c_pw.ref}
        while session.state.pending_decision is not None and session.state.pending_decision.kind != "priority":
            dec = session.state.pending_decision
            owner = dec.payload_by_actor["A"]["graveyard_owner"]
            pick = [chosen[owner]] if owner in chosen else []
            res = session.act("pilot:A", {"action_id": "choose", "cards": pick})
            self.assertTrue(res.ok, res)
            _resolve_all_stack(session)

        for card in (a_milled_cr, b_bear, c_pw):
            self.assertEqual(card.zone, "exile", card.ref)
            self.assertTrue(is_card_exiled_by_narfi(card, narfi.logical_object_id), card.ref)

    def test_narfi_chapter_1_excludes_non_creature_non_pw_and_allows_decline(self) -> None:
        session, _ = _build_session(self.db, 2431)
        engine = session.engine
        for s in ("A", "B", "C", "D"):
            _clear_zone(engine, s, "library")
            _clear_zone(engine, s, "graveyard")
        bolt_b = _add_card(engine, "Lightning Bolt", "B", "graveyard", ref="b-bolt-gy")
        land_c = _add_card(engine, "Plains", "C", "graveyard", ref="c-plains-gy")
        bear_d = _add_card(engine, "Grizzly Bears", "D", "graveyard", ref="d-bear-gy")

        self._enter_narfi(engine, "A", ref="narfi-a")
        _resolve_all_stack(session)

        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        # Only D's graveyard has an eligible creature/planeswalker.
        self.assertEqual(dec.payload_by_actor["A"]["graveyard_owner"], "D")
        legal = _choose_schema(dec, "A")["legal_refs"]
        self.assertEqual(legal, [bear_d.ref])
        self.assertNotIn(bolt_b.ref, legal)
        self.assertNotIn(land_c.ref, legal)

        # Decline -> nothing exiled.
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res)
        _resolve_all_stack(session)
        self.assertEqual(bear_d.zone, "graveyard")

    def test_narfi_chapters_23_grant_any_color_cast_eot_and_isolate_incarnations(self) -> None:
        session, _ = _build_session(self.db, 2432)
        engine = session.engine
        narfi = _add_card(engine, NARFI_ORACLE_ID, "A", "battlefield", by_oid=True, ref="narfi-a")
        narfi.counters["lore"] = 1

        linked = _add_card(engine, "Grizzly Bears", "B", "exile", ref="linked-bear")
        linked.annotations[NARFI_EXILE_SOURCE_KEY] = {
            "schema_version": 1,
            "source_object_id": narfi.object_id,
            "source_logical_object_id": narfi.logical_object_id,
            "exiled_logical_object_id": linked.logical_object_id,
        }
        other_betrayal = _add_card(engine, "Llanowar Elves", "C", "exile", ref="other-elf")
        other_betrayal.annotations[NARFI_EXILE_SOURCE_KEY] = {
            "schema_version": 1,
            "source_object_id": "different-narfi",
            "source_logical_object_id": "different-logical-id",
            "exiled_logical_object_id": other_betrayal.logical_object_id,
        }
        re_exiled = _add_card(engine, "Serra Angel", "D", "exile", ref="re-exiled-angel")
        re_exiled.annotations[NARFI_EXILE_SOURCE_KEY] = {
            "schema_version": 1,
            "source_object_id": narfi.object_id,
            "source_logical_object_id": narfi.logical_object_id,
            "exiled_logical_object_id": "stale-logical-id",
        }

        # Chapter II -> grants cast permission + any-color spend context ONLY to `linked` for player A.
        self._advance_narfi_lore(engine, narfi, 2)
        _resolve_all_stack(session)

        perm_a = engine._temporary_play_permission("A", linked)
        self.assertIsNotNone(perm_a)
        self.assertFalse(perm_a["allow_land"])
        self.assertTrue(perm_a["allow_spell"])
        self.assertFalse(perm_a["without_mana_cost"])
        self.assertIsNone(engine._temporary_play_permission("B", linked))
        self.assertIsNone(engine._temporary_play_permission("A", other_betrayal))
        self.assertIsNone(engine._temporary_play_permission("A", re_exiled))

        from quorune.mana_restrictions import exile_play_mana_mode, spell_mana_spend_context
        from quorune.mana_spending_model import ManaSpendingMode

        base_ctx = spell_mana_spend_context("Creature — Bear")
        spend_ctx = opponent_library_exile_spend_context(engine.state, "A", linked, base_ctx)
        self.assertIs(exile_play_mana_mode(spend_ctx, "A"), ManaSpendingMode.ANY_COLOR)

        # Expires at end of turn!
        expire_temporary_play_permissions(engine.state, active_player="A")
        self.assertIsNone(engine._temporary_play_permission("A", linked))

        # Chapter III triggers even if Narfi leaves battlefield after triggering (ruling 2021-02-05).
        self._advance_narfi_lore(engine, narfi, 3)
        begin_pending_trigger_batch(engine)
        ZoneTransitionOwner(engine).move_card(
            narfi.object_id,
            "graveyard",
            reason="destroy narfi after ch3 triggers",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack(session)
        self.assertIsNotNone(engine._temporary_play_permission("A", linked))


if __name__ == "__main__":
    unittest.main()
