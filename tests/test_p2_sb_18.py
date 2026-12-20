"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-03`` (``p2-sb-18``).

Covers:
1. Vault 112: Sadistic Simulation (``480967df-a967-4093-a999-b71f6ee70688``, PIP)
   - Chapters I/II already lowered by saga_chapter_nodes.py
   - Chapter III: pay 0..energy; 0 does nothing; 1+ pays energy, shuffles, exiles top X,
     optionally plays one (land respecting land-play limits, or spell free with X=0,
     no alt costs, timing ignored)
2. Vault 11: Voter's Dilemma (``e2c00aff-696c-4b20-acd4-95b71b5f8b10``, PIP)
   - Chapter I: creates 1/1 white Human Soldier token for each active opponent
   - Chapters II & III: simultaneous hidden-ballot secret vote for up to one creature;
     no leaks before reveal; no votes => each active player draws a card; otherwise
     destroy each creature tied for most votes
3. Counterpoint (``dad4af15-5b26-417d-a41b-29e671e878f4``, MKC)
   - Counters target spell (fizzles if illegal; still allows GY cast if uncounterable)
   - Uses target spell's stack mana value including chosen X
   - Offers free cast from graveyard of creature/instant/sorcery/planeswalker with MV <= target MV
   - Cast X spell from GY forces X=0; no alternative costs; timing restrictions ignored
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

import _quorune_rules_native
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_tokens_counters_04_runtime import (
    COUNTERPOINT_CAPABILITY,
    COUNTERPOINT_DEPS,
    COUNTERPOINT_OP,
    COUNTERPOINT_ORACLE_ID,
    P2_B2_03_OPS,
    VAULT_112_CH3_CAPABILITY,
    VAULT_112_CH3_DEPS,
    VAULT_112_CH3_OP,
    VAULT_112_ORACLE_ID,
    VAULT_11_CH1_CAPABILITY,
    VAULT_11_CH1_DEPS,
    VAULT_11_CH1_OP,
    VAULT_11_ORACLE_ID,
    VAULT_11_REVEAL_EVENT,
    VAULT_11_VOTE_CAPABILITY,
    VAULT_11_VOTE_DEPS,
    VAULT_11_VOTE_OP,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_18.json"
_TARGET_ORACLE_IDS = (VAULT_112_ORACLE_ID, VAULT_11_ORACLE_ID, COUNTERPOINT_ORACLE_ID)


def _cloned_registry_with_sb18_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (VAULT_112_CH3_CAPABILITY, list(VAULT_112_CH3_DEPS)),
        (VAULT_11_CH1_CAPABILITY, list(VAULT_11_CH1_DEPS)),
        (VAULT_11_VOTE_CAPABILITY, list(VAULT_11_VOTE_DEPS)),
        (COUNTERPOINT_CAPABILITY, list(COUNTERPOINT_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb18_program(prog) -> bool:
    return any(
        (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") in P2_B2_03_OPS
        for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 1801) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB18 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb18_trusted()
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
            if _is_sb18_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    engine = CommanderEngine.create(db, decks, first_player="A", config=GameConfig(seed=seed), semantics=sem)
    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "mulligan.declare":
            res = session.act(principals[0], {"action_id": "keep"})
            if not res.ok:
                break
        else:
            break
    return session, trusted_reg


def _clear_library(engine: CommanderEngine, seat: str) -> None:
    lib = engine.state.players[seat].zones["library"]
    for oid in lib:
        engine.state.cards.pop(oid, None)
    lib.clear()


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    tapped: bool = False,
    counters: dict[str, int] | None = None,
    to_top: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb18_seq"):
        engine._p2_sb18_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb18_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb18_seq  # type: ignore[attr-defined]
    oid = f"sb18obj{seq:08d}"
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    ref = f"{seat}-{safe_name}-{seq:04d}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    inst = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=oid,
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        tapped=tapped,
        counters=dict(counters or {}),
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=(
            max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None
        ),
    )
    engine.state.cards[oid] = inst
    if zone in engine.state.players[seat].zones:
        z = engine.state.players[seat].zones[zone]
        if zone == "library" and to_top:
            z.append(oid)
        elif zone == "library":
            z.insert(0, oid)
        else:
            z.append(oid)
    return inst


def _resolve_until_choice_or_idle(session: CommanderSession, max_steps: int = 40) -> None:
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


def _put_spell_on_stack(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    *,
    targets: list[str] | None = None,
    x_value: int = 0,
    semantic_key: str | None = None,
    cant_be_countered: bool = False,
) -> StackItem:
    card = _attach_card(engine, record, seat, "stack")
    sref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", sref),
        ref=sref,
        kind="spell",
        controller=seat,
        label=record.name,
        card_object_id=card.object_id,
        targets=list(targets or ()),
        visibility=list(engine.seats),
        semantic_key=semantic_key,
        x_value=x_value,
        context={"cant_be_countered": True} if cant_be_countered else {},
    )
    if cant_be_countered:
        card.annotations["cant_be_countered"] = True
    engine.state.stack.append(item)
    return item


class P2Sb18RegistrationTests(unittest.TestCase):
    def test_registries_and_optional_fragment_load(self) -> None:
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        self.assertIn(VAULT_11_CH1_OP, {h["operation"] for h in hreg.inventory()})
        self.assertIn(VAULT_112_CH3_OP, creg.operations)
        self.assertIn(VAULT_11_VOTE_OP, creg.operations)
        self.assertIn(COUNTERPOINT_OP, creg.operations)
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment not present: {_FRAGMENT_PATH}")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        cap_ids = {c["id"] for c in frag["capabilities"]}
        self.assertEqual(
            cap_ids,
            {
                VAULT_112_CH3_CAPABILITY,
                VAULT_11_CH1_CAPABILITY,
                VAULT_11_VOTE_CAPABILITY,
                COUNTERPOINT_CAPABILITY,
            },
        )

    def test_vault11_emits_three_saga_chapter_nodes(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        ir = compile_oracle_card(db.by_oracle_id(VAULT_11_ORACLE_ID))
        events = [n.event for n in ir.faces[0].nodes]
        self.assertEqual(events, ["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"])


class P2Sb18Vault112Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _trigger_ch3(self, session: CommanderSession, energy: int) -> CardInstance:
        eng = session.engine
        eng.state.players["A"].energy = energy
        saga = _attach_card(eng, self.db.by_oracle_id(VAULT_112_ORACLE_ID), "A", "battlefield", counters={"lore": 3})
        batch: list[StackItem] = []
        dispatch_saga_chapters(eng, saga, previous_lore=2, trigger_batch=batch)
        enqueue_trigger_batch(eng, batch)
        eng._grant_priority(eng.state.active_player)
        _resolve_until_choice_or_idle(session)
        return saga

    def test_vault112_ch3_zero_energy_auto_continues(self) -> None:
        session, _ = _build_session(self.db, seed=11201)
        lib_before = list(session.engine.state.players["A"].zones["library"])
        self._trigger_ch3(session, energy=0)
        self.assertEqual(session.engine.state.players["A"].energy, 0)
        self.assertEqual(session.engine.state.players["A"].zones["library"], lib_before)
        self.assertEqual(session.engine.state.players["A"].zones["exile"], [])

    def test_vault112_ch3_pay_zero_does_not_shuffle_or_exile(self) -> None:
        session, _ = _build_session(self.db, seed=11202)
        lib_before = list(session.engine.state.players["A"].zones["library"])
        self._trigger_ch3(session, energy=3)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        res = session.act("pilot:A", {"action_id": "choose", "amount": 0})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.engine.state.players["A"].energy, 3)
        self.assertEqual(session.engine.state.players["A"].zones["library"], lib_before)
        self.assertEqual(session.engine.state.players["A"].zones["exile"], [])

    def test_vault112_ch3_rejects_paying_more_than_available_energy(self) -> None:
        session, _ = _build_session(self.db, seed=11203)
        self._trigger_ch3(session, energy=2)
        res = session.act("pilot:A", {"action_id": "choose", "amount": 3})
        self.assertFalse(res.ok)
        self.assertEqual(session.engine.state.players["A"].energy, 2)

    def test_vault112_ch3_pays_energy_shuffles_exiles_and_casts_spell_free(self) -> None:
        session, _ = _build_session(self.db, seed=11204)
        eng = session.engine
        bears = self.db.lookup("Grizzly Bears")
        _clear_library(eng, "A")
        for _ in range(3):
            _attach_card(eng, bears, "A", "library", to_top=True)
        self._trigger_ch3(session, energy=2)
        res = session.act("pilot:A", {"action_id": "choose", "amount": 2})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(eng.state.players["A"].energy, 0)
        self.assertEqual(len(eng.state.players["A"].zones["exile"]), 2)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        schema = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        opts = schema["cast_options"]
        self.assertTrue(opts)
        res2 = session.act("pilot:A", {"action_id": "choose", "choice": "play", "id": opts[0]["id"]})
        self.assertTrue(res2.ok, res2.summary)
        # During chapter III resolution Grizzly Bears is cast onto the stack, and engine.pump()
        # may auto-resolve it onto the battlefield if no player responds.
        self.assertTrue(
            any(i.kind == "spell" and i.label == "Grizzly Bears" for i in eng.state.stack)
            or any(c.zone == "battlefield" and c.controller == "A" and c.printed_name == "Grizzly Bears" for c in eng.state.cards.values())
        )

    def test_vault112_ch3_can_play_exiled_land(self) -> None:
        session, _ = _build_session(self.db, seed=11205)
        eng = session.engine
        plains = self.db.lookup("Plains")
        eng.state.players["A"].land_plays_remaining = 1
        _clear_library(eng, "A")
        _attach_card(eng, plains, "A", "library", to_top=True)
        bf_before = len([c for c in eng.state.cards.values() if c.zone == "battlefield" and c.controller == "A"])
        self._trigger_ch3(session, energy=1)
        res = session.act("pilot:A", {"action_id": "choose", "amount": 1})
        self.assertTrue(res.ok, res.summary)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        opts = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["cast_options"]
        self.assertEqual(opts[0]["kind"], "land")
        res2 = session.act("pilot:A", {"action_id": "choose", "choice": "play", "id": opts[0]["id"]})
        self.assertTrue(res2.ok, res2.summary)
        bf_after = len([c for c in eng.state.cards.values() if c.zone == "battlefield" and c.controller == "A"])
        self.assertEqual(bf_after, bf_before + 1)

    def test_vault112_ch3_decline_leaves_all_exiled(self) -> None:
        session, _ = _build_session(self.db, seed=11206)
        eng = session.engine
        plains = self.db.lookup("Plains")
        eng.state.players["A"].land_plays_remaining = 1
        _clear_library(eng, "A")
        _attach_card(eng, plains, "A", "library", to_top=True)
        self._trigger_ch3(session, energy=1)
        res1 = session.act("pilot:A", {"action_id": "choose", "amount": 1})
        self.assertTrue(res1.ok, res1.summary)
        res2 = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(res2.ok, res2.summary)
        self.assertEqual(len(eng.state.players["A"].zones["exile"]), 1)

    def test_vault112_ch3_pays_energy_shuffles_exile_public_only(self) -> None:
        session, _ = _build_session(self.db, seed=11207)
        self._trigger_ch3(session, energy=2)
        proj = StateProjector(session.engine.card_db, session.engine.state)
        packet_b = proj.packet("pilot:B", ProjectionCursor(), force_full=True)
        self.assertNotIn("amount", json.dumps(packet_b.get("pending_decision") or {}))

    def test_vault112_ch3_replay_determinism(self) -> None:
        snapshots = []
        for _ in range(2):
            session, _ = _build_session(self.db, seed=11299)
            self._trigger_ch3(session, energy=2)
            self.assertTrue(session.act("pilot:A", {"action_id": "choose", "amount": 1}).ok)
            dec = session.state.pending_decision
            if dec is not None and dec.kind == "semantic.choice":
                self.assertTrue(session.act("pilot:A", {"action_id": "choose", "choice": "decline"}).ok)
            reloaded = GameState.from_dict(session.state.to_dict())
            self.assertEqual(authoritative_state_hash(reloaded), authoritative_state_hash(session.state))
            eng = session.engine
            snapshots.append((
                eng.state.players["A"].energy,
                len(eng.state.players["A"].zones["exile"]),
                sorted(eng.state.cards[oid].printed_name for oid in eng.state.players["A"].zones["exile"]),
                [e.code for e in eng.state.events if e.code.startswith(("energy.", "vault112."))],
            ))
        self.assertEqual(snapshots[0], snapshots[1])


class P2Sb18Vault11Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_vault11_ch1_creates_token_per_opponent_in_multiplayer(self) -> None:
        session, _ = _build_session(self.db, seed=1101)
        eng = session.engine
        saga = _attach_card(eng, self.db.by_oracle_id(VAULT_11_ORACLE_ID), "A", "battlefield", counters={"lore": 1})
        batch: list[StackItem] = []
        dispatch_saga_chapters(eng, saga, previous_lore=0, trigger_batch=batch)
        enqueue_trigger_batch(eng, batch)
        eng._grant_priority(eng.state.active_player)
        _resolve_until_choice_or_idle(session)
        tokens = [
            c for c in eng.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.printed_name == "Human Soldier"
        ]
        self.assertEqual(len(tokens), 3)

    def test_vault11_ch1_excludes_eliminated_opponents(self) -> None:
        session, _ = _build_session(self.db, seed=1102)
        eng = session.engine
        eng.state.players["D"].in_game = False
        saga = _attach_card(eng, self.db.by_oracle_id(VAULT_11_ORACLE_ID), "A", "battlefield", counters={"lore": 1})
        batch: list[StackItem] = []
        dispatch_saga_chapters(eng, saga, previous_lore=0, trigger_batch=batch)
        enqueue_trigger_batch(eng, batch)
        eng._grant_priority(eng.state.active_player)
        _resolve_until_choice_or_idle(session)
        tokens = [
            c for c in eng.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.printed_name == "Human Soldier"
        ]
        self.assertEqual(len(tokens), 2)

    def test_vault11_emits_chapters_1_2_and_3(self) -> None:
        ir = compile_oracle_card(self.db.by_oracle_id(VAULT_11_ORACLE_ID))
        self.assertEqual([n.event for n in ir.faces[0].nodes], ["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"])

    def _trigger_ch2(self, session: CommanderSession) -> CardInstance:
        eng = session.engine
        saga = _attach_card(eng, self.db.by_oracle_id(VAULT_11_ORACLE_ID), "A", "battlefield", counters={"lore": 2})
        batch: list[StackItem] = []
        dispatch_saga_chapters(eng, saga, previous_lore=1, trigger_batch=batch)
        enqueue_trigger_batch(eng, batch)
        eng._grant_priority(eng.state.active_player)
        _resolve_until_choice_or_idle(session)
        return saga

    def test_vault11_secret_vote_zero_creatures_auto_draws_all(self) -> None:
        session, _ = _build_session(self.db, seed=1103)
        eng = session.engine
        hands_before = {s: len(eng.state.players[s].zones["hand"]) for s in ("A", "B", "C", "D")}
        self._trigger_ch2(session)
        for s in ("A", "B", "C", "D"):
            self.assertEqual(len(eng.state.players[s].zones["hand"]), hands_before[s] + 1)

    def test_vault11_secret_vote_hides_ballots_until_all_voted(self) -> None:
        session, _ = _build_session(self.db, seed=1104)
        eng = session.engine
        bear = _attach_card(eng, self.db.lookup("Grizzly Bears"), "B", "battlefield")
        self._trigger_ch2(session)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertTrue(dec.simultaneous)
        res_a = session.act("pilot:A", {"action_id": "choose", "creature": [bear.ref]})
        self.assertTrue(res_a.ok, res_a.summary)
        proj = StateProjector(eng.card_db, eng.state)
        packet_b = proj.packet("pilot:B", ProjectionCursor(), force_full=True)
        self.assertNotIn(bear.ref, json.dumps(packet_b.get("events", [])))
        self.assertFalse(any(getattr(e, "code", "") == VAULT_11_REVEAL_EVENT for e in eng.state.events))

    def test_vault11_secret_vote_destroys_most_voted_and_ties(self) -> None:
        session, _ = _build_session(self.db, seed=1105)
        eng = session.engine
        c1 = _attach_card(eng, self.db.lookup("Grizzly Bears"), "B", "battlefield")
        c2 = _attach_card(eng, self.db.lookup("Grizzly Bears"), "C", "battlefield")
        c3 = _attach_card(eng, self.db.lookup("Grizzly Bears"), "D", "battlefield")
        self._trigger_ch2(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "creature": [c1.ref]}).ok)
        self.assertTrue(session.act("pilot:B", {"action_id": "choose", "creature": [c1.ref]}).ok)
        self.assertTrue(session.act("pilot:C", {"action_id": "choose", "creature": [c2.ref]}).ok)
        res_d = session.act("pilot:D", {"action_id": "choose", "creature": [c2.ref]})
        self.assertTrue(res_d.ok, res_d.summary)
        _resolve_until_choice_or_idle(session)
        self.assertEqual(eng.state.cards[c1.object_id].zone, "graveyard")
        self.assertEqual(eng.state.cards[c2.object_id].zone, "graveyard")
        self.assertEqual(eng.state.cards[c3.object_id].zone, "battlefield")

    def test_vault11_secret_vote_no_votes_each_player_draws(self) -> None:
        session, _ = _build_session(self.db, seed=1106)
        eng = session.engine
        _attach_card(eng, self.db.lookup("Grizzly Bears"), "B", "battlefield")
        hands_before = {s: len(eng.state.players[s].zones["hand"]) for s in ("A", "B", "C", "D")}
        self._trigger_ch2(session)
        for s in ("A", "B", "C", "D"):
            res = session.act(f"pilot:{s}", {"action_id": "choose", "creature": []})
            self.assertTrue(res.ok, res.summary)
        _resolve_until_choice_or_idle(session)
        for s in ("A", "B", "C", "D"):
            self.assertEqual(len(eng.state.players[s].zones["hand"]), hands_before[s] + 1)

    def test_vault11_secret_vote_rejects_illegal_target(self) -> None:
        session, _ = _build_session(self.db, seed=1107)
        eng = session.engine
        _attach_card(eng, self.db.lookup("Grizzly Bears"), "B", "battlefield")
        self._trigger_ch2(session)
        res = session.act("pilot:A", {"action_id": "choose", "creature": ["C99999"]})
        self.assertFalse(res.ok)

    def test_vault11_replay_determinism(self) -> None:
        snapshots = []
        for _ in range(2):
            session, _ = _build_session(self.db, seed=1199)
            eng = session.engine
            c1 = _attach_card(eng, self.db.lookup("Grizzly Bears"), "B", "battlefield")
            self._trigger_ch2(session)
            for s in ("A", "B", "C", "D"):
                self.assertTrue(session.act(f"pilot:{s}", {"action_id": "choose", "creature": [c1.ref]}).ok)
            _resolve_until_choice_or_idle(session)
            reloaded = GameState.from_dict(session.state.to_dict())
            self.assertEqual(authoritative_state_hash(reloaded), authoritative_state_hash(session.state))
            reveals = [e.details.get("outcome") for e in eng.state.events if e.code == VAULT_11_REVEAL_EVENT]
            snapshots.append((
                eng.state.cards[c1.object_id].zone,
                reveals,
                {s: len(eng.state.players[s].zones["hand"]) for s in ("A", "B", "C", "D")},
            ))
        self.assertEqual(snapshots[0], snapshots[1])


class P2Sb18CounterpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _cast_counterpoint(
        self,
        session: CommanderSession,
        target_name: str,
        *,
        target_x: int = 0,
        cant_be_countered: bool = False,
    ) -> StackItem:
        eng = session.engine
        target = _put_spell_on_stack(
            eng,
            self.db.lookup(target_name),
            "B",
            x_value=target_x,
            cant_be_countered=cant_be_countered,
        )
        cp_rec = self.db.by_oracle_id(COUNTERPOINT_ORACLE_ID)
        cp_prog = next(
            p for p in eng.semantics.programs_for_oracle(COUNTERPOINT_ORACLE_ID)
            if _is_sb18_program(p)
        )
        _put_spell_on_stack(eng, cp_rec, "A", targets=[target.ref], semantic_key=cp_prog.key)
        eng._grant_priority(eng.state.active_player)
        _resolve_until_choice_or_idle(session)
        return target

    def test_counterpoint_counters_and_free_casts_eligible_gy_spell(self) -> None:
        session, _ = _build_session(self.db, seed=1201)
        eng = session.engine
        gy_card = _attach_card(eng, self.db.lookup("Grizzly Bears"), "A", "graveyard")
        self._cast_counterpoint(session, "Air Elemental")
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        opts = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["cast_options"]
        self.assertTrue(any(o["card"] == gy_card.ref for o in opts))
        chosen = next(o for o in opts if o["card"] == gy_card.ref)
        res = session.act("pilot:A", {"action_id": "choose", "choice": "cast", "id": chosen["id"]})
        self.assertTrue(res.ok, res.summary)
        # During Counterpoint resolution Grizzly Bears is placed on the stack as a spell,
        # and engine.pump() may auto-resolve it onto the battlefield if no player responds.
        self.assertIn(eng.state.cards[gy_card.object_id].zone, {"stack", "battlefield"})
        self.assertTrue(
            any(i.kind == "spell" and i.label == "Grizzly Bears" for i in eng.state.stack)
            or eng.state.cards[gy_card.object_id].zone == "battlefield"
        )

    def test_counterpoint_uses_chosen_x_of_target_spell(self) -> None:
        session, _ = _build_session(self.db, seed=1202)
        eng = session.engine
        gy_big = _attach_card(eng, self.db.lookup("Air Elemental"), "A", "graveyard")  # MV 5
        self._cast_counterpoint(session, "Fireball", target_x=4)  # MV 1 + 4 = 5
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        opts = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["cast_options"]
        self.assertTrue(any(o["card"] == gy_big.ref for o in opts))

    def test_counterpoint_excludes_higher_mv_and_wrong_card_types(self) -> None:
        session, _ = _build_session(self.db, seed=1203)
        eng = session.engine
        _attach_card(eng, self.db.lookup("Air Elemental"), "A", "graveyard")  # MV 5 > 2
        _attach_card(eng, self.db.lookup("Sol Ring"), "A", "graveyard")  # artifact, excluded
        _attach_card(eng, self.db.lookup("Plains"), "A", "graveyard")  # land, excluded
        target = self._cast_counterpoint(session, "Grizzly Bears")  # MV 2
        dec = session.state.pending_decision
        self.assertFalse(dec is not None and dec.kind == "semantic.choice")
        self.assertEqual(eng.state.cards[target.card_object_id].zone, "graveyard")

    def test_counterpoint_decline_only_counters(self) -> None:
        session, _ = _build_session(self.db, seed=1204)
        eng = session.engine
        gy_card = _attach_card(eng, self.db.lookup("Grizzly Bears"), "A", "graveyard")
        target = self._cast_counterpoint(session, "Air Elemental")
        res = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(eng.state.cards[target.card_object_id].zone, "graveyard")
        self.assertEqual(eng.state.cards[gy_card.object_id].zone, "graveyard")

    def test_counterpoint_uncounterable_target_still_grants_gy_cast(self) -> None:
        session, _ = _build_session(self.db, seed=1205)
        eng = session.engine
        gy_card = _attach_card(eng, self.db.lookup("Grizzly Bears"), "A", "graveyard")
        target = self._cast_counterpoint(session, "Air Elemental", cant_be_countered=True)
        self.assertEqual(eng.state.cards[target.card_object_id].zone, "stack")
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        opts = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["cast_options"]
        self.assertTrue(any(o["card"] == gy_card.ref for o in opts))

    def test_counterpoint_x_spell_from_gy_forces_x_zero(self) -> None:
        session, _ = _build_session(self.db, seed=1206)
        eng = session.engine
        gy_x = _attach_card(eng, self.db.lookup("Fireball"), "A", "graveyard")  # MV 1 with X=0
        self._cast_counterpoint(session, "Grizzly Bears")  # MV 2
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        opts = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["cast_options"]
        self.assertTrue(any(o["card"] == gy_x.ref for o in opts))

    def test_counterpoint_replay_determinism(self) -> None:
        snapshots = []
        for _ in range(2):
            session, _ = _build_session(self.db, seed=1299)
            eng = session.engine
            gy_card = _attach_card(eng, self.db.lookup("Grizzly Bears"), "A", "graveyard")
            target = self._cast_counterpoint(session, "Air Elemental")
            self.assertTrue(session.act("pilot:A", {"action_id": "choose", "choice": "decline"}).ok)
            reloaded = GameState.from_dict(session.state.to_dict())
            self.assertEqual(authoritative_state_hash(reloaded), authoritative_state_hash(session.state))
            snapshots.append((
                eng.state.cards[target.card_object_id].zone,
                eng.state.cards[gy_card.object_id].zone,
                len(eng.state.stack),
                [e.code for e in eng.state.events if "counter" in e.code],
            ))
        self.assertEqual(snapshots[0], snapshots[1])


if __name__ == "__main__":
    unittest.main()
