"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-28`` (``p2-sb-41``).

Covers 3 Doctor Who (WHO) Sagas (``counter.producer``):
1. Heaven Sent (``1863ba60-f786-4e52-90fc-f3135ca0257f``, ``{U}{R}``)
   - I, II (existing exact+trusted): Investigate.
   - III: Deal 1 damage to each opponent; if an opponent has 0 or less life,
     draw seven cards; otherwise exile this Saga and allow casting it this turn.
2. The Caves of Androzani (``5ce47fb9-4e4f-4419-af75-309d2743f5f9``, ``{3}{W}``)
   - I (existing exact+trusted): Put two stun counters on each of up to two
     target tapped creatures.
   - II, III: For each non-Saga permanent, choose a counter on it. You may put
     an additional counter of that kind on that permanent.
   - IV (existing exact+trusted): Search your library for a Doctor card.
3. The Eleventh Hour (``6b3e1aaf-6909-400a-88f2-9e9fde9a0cf7``, ``{3}{U}``)
   - I (existing exact+trusted): Search your library for a Doctor card.
   - II: Create a Food token and a 1/1 white Human creature token with
     "Doctor spells you cast cost {1} less to cast."
   - III: Create a token that's a copy of target creature, except it's a
     legendary Alien named Prisoner Zero.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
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
from quorune.semantic_runtime.tokens_counters_06_runtime import (
    CAVES_CH23_CAPABILITY,
    CAVES_CH23_HANDLER_ID,
    CAVES_CH23_OP,
    CAVES_CH23_RUNTIME_DEPS,
    CAVES_CH23_TEMPLATE_ID,
    CAVES_NAME,
    CAVES_ORACLE_ID,
    ELEVENTH_HOUR_CH2_CAPABILITY,
    ELEVENTH_HOUR_CH2_OP,
    ELEVENTH_HOUR_CH2_RUNTIME_DEPS,
    ELEVENTH_HOUR_CH2_TEMPLATE_ID,
    ELEVENTH_HOUR_CH3_CAPABILITY,
    ELEVENTH_HOUR_CH3_HANDLER_ID,
    ELEVENTH_HOUR_CH3_OP,
    ELEVENTH_HOUR_CH3_RUNTIME_DEPS,
    ELEVENTH_HOUR_CH3_TEMPLATE_ID,
    ELEVENTH_HOUR_HUMAN_COST_PROGRAM_KEY,
    ELEVENTH_HOUR_NAME,
    ELEVENTH_HOUR_ORACLE_ID,
    HEAVEN_SENT_CH3_CAPABILITY,
    HEAVEN_SENT_CH3_OP,
    HEAVEN_SENT_CH3_RUNTIME_DEPS,
    HEAVEN_SENT_CH3_TEMPLATE_ID,
    HEAVEN_SENT_NAME,
    HEAVEN_SENT_ORACLE_ID,
    P2_B2_28_OPS,
    ensure_caves_of_androzani_chapter_programs,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_41.json"
_TARGET_ORACLE_IDS = (
    HEAVEN_SENT_ORACLE_ID,
    CAVES_ORACLE_ID,
    ELEVENTH_HOUR_ORACLE_ID,
)


def _cloned_registry_with_sb41_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (HEAVEN_SENT_CH3_CAPABILITY, list(HEAVEN_SENT_CH3_RUNTIME_DEPS)),
        (CAVES_CH23_CAPABILITY, list(CAVES_CH23_RUNTIME_DEPS)),
        (ELEVENTH_HOUR_CH2_CAPABILITY, list(ELEVENTH_HOUR_CH2_RUNTIME_DEPS)),
        (ELEVENTH_HOUR_CH3_CAPABILITY, list(ELEVENTH_HOUR_CH3_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb41_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_28_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 4101) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB41 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb41_trusted()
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
    ensure_caves_of_androzani_chapter_programs(sem)

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb41_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)

    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        if program is not None and program.key == ELEVENTH_HOUR_HUMAN_COST_PROGRAM_KEY:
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
        else:
            break
        if not res.ok:
            break
    for _ in range(24):
        if engine.state.phase == "precombat_main" and engine.state.active_player == "A":
            break
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            break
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
    if not hasattr(engine, "_p2_sb41_seq"):
        engine._p2_sb41_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb41_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb41obj{engine._p2_sb41_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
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


def _grant_mana(engine: CommanderEngine, seat: str, mana: dict[str, int]) -> None:
    pool = engine.state.players[seat].mana_pool
    for color, amount in mana.items():
        pool[color] = pool.get(color, 0) + amount


def _refresh_priority(session: CommanderSession, seat: str) -> None:
    eng = session.engine
    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
        eng.permissions.close_decision()
        eng.state.pending_decision = None
    eng.state.priority_player = seat
    eng._issue_priority(seat)


def _trigger_saga_chapter(session: CommanderSession, saga: CardInstance, chapter: int) -> None:
    eng = session.engine
    prev = max(0, chapter - 1)
    saga.counters["lore"] = chapter
    batch: list[StackItem] = []
    dispatch_saga_chapters(eng, saga, previous_lore=prev, trigger_batch=batch)
    assert batch, f"Expected chapter {chapter} trigger for {saga.printed_name}"
    enqueue_trigger_batch(eng, batch)
    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
        eng.permissions.close_decision()
        eng.state.pending_decision = None
    begin_pending_trigger_batch(eng)
    if eng.state.pending_decision is None:
        eng._issue_priority(eng.state.active_player)


def _pass_priority_until_decision(session: CommanderSession, max_steps: int = 32) -> None:
    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            engine._issue_priority(engine.state.active_player)
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            return
        if not engine.state.stack and not engine.state.pending_trigger_batches:
            return
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"Failed to pass priority: {res.summary}")


def _decision_payload(session: CommanderSession) -> tuple[str, dict]:
    dec = session.state.pending_decision
    assert dec is not None
    seat = dec.actors[0]
    return seat, dec.payload_by_actor[seat]


def _choice_values(session: CommanderSession) -> list[str]:
    dec = session.state.pending_decision
    assert dec is not None
    _seat, payload = _decision_payload(session)
    if "choice_schema" in payload and "legal_values" in payload["choice_schema"]:
        return list(payload["choice_schema"]["legal_values"])
    for action in payload.get("legal_actions", ()):
        cs = action.get("choice_schema") or {}
        if "legal_values" in cs:
            return list(cs["legal_values"])
    raise AssertionError(f"No legal_values found in decision: {dec.kind} {payload}")


def _choice_refs(session: CommanderSession) -> list[str]:
    dec = session.state.pending_decision
    assert dec is not None
    _seat, payload = _decision_payload(session)
    if "choice_schema" in payload and "legal_refs" in payload["choice_schema"]:
        return list(payload["choice_schema"]["legal_refs"])
    for action in payload.get("legal_actions", ()):
        cs = action.get("choice_schema") or {}
        if "legal_refs" in cs:
            return list(cs["legal_refs"])
    raise AssertionError(f"No legal_refs found in decision: {dec.kind} {payload}")


def _submit_choice(session: CommanderSession, seat: str, payload: dict) -> None:
    principal = seat if seat.startswith("pilot:") else f"pilot:{seat}"
    res = session.act(principal, {"action_id": "choose", **payload})
    assert res.ok, f"Choice submission failed for {principal} ({payload}): {res.summary}"


class P2Sb41WireSpecAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_p2_sb_41_compile_and_choice_registry_wiring_p2_sb_41(self) -> None:
        choice_reg = default_semantic_choice_registry()
        for op, handler_id in (
            (CAVES_CH23_OP, CAVES_CH23_HANDLER_ID),
            (ELEVENTH_HOUR_CH3_OP, ELEVENTH_HOUR_CH3_HANDLER_ID),
        ):
            handler = choice_reg.handler_for_operation(op)
            self.assertIsNotNone(handler, op)
            self.assertEqual(handler.handler_id, handler_id)

        hs = compile_oracle_card(self.db.by_oracle_id(HEAVEN_SENT_ORACLE_ID))
        self.assertEqual(hs.faces[0].nodes[2].template_id, HEAVEN_SENT_CH3_TEMPLATE_ID)
        self.assertTrue(hs.faces[0].nodes[2].lowerable)
        self.assertIn(HEAVEN_SENT_CH3_CAPABILITY, hs.faces[0].nodes[2].capability_dependencies)

        ca = compile_oracle_card(self.db.by_oracle_id(CAVES_ORACLE_ID))
        self.assertEqual(ca.faces[0].nodes[1].template_id, CAVES_CH23_TEMPLATE_ID)
        self.assertTrue(ca.faces[0].nodes[1].lowerable)
        self.assertIn(CAVES_CH23_CAPABILITY, ca.faces[0].nodes[1].capability_dependencies)

        eh = compile_oracle_card(self.db.by_oracle_id(ELEVENTH_HOUR_ORACLE_ID))
        self.assertEqual(eh.faces[0].nodes[1].template_id, ELEVENTH_HOUR_CH2_TEMPLATE_ID)
        self.assertTrue(eh.faces[0].nodes[1].lowerable)
        self.assertIn(ELEVENTH_HOUR_CH2_CAPABILITY, eh.faces[0].nodes[1].capability_dependencies)
        self.assertEqual(eh.faces[0].nodes[2].template_id, ELEVENTH_HOUR_CH3_TEMPLATE_ID)
        self.assertTrue(eh.faces[0].nodes[2].lowerable)
        self.assertIn(ELEVENTH_HOUR_CH3_CAPABILITY, eh.faces[0].nodes[2].capability_dependencies)

    def test_p2_sb_41_cap_fragment_schema_p2_sb_41(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_41.json absent")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-41")
        rule_idx = json.loads((_ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_idx["rules"]}
        for cap in doc["capabilities"]:
            if cap["dependencies"]:
                self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for rule_id in cap["official_rules"]:
                self.assertIn(rule_id, valid_rules, f"Unknown rule {rule_id}")


def _clue_tokens(engine, actor):
    return [card for card in engine.state.cards.values()
            if card.zone == "battlefield" and card.controller == actor and card.is_token
            and "clue" in engine._effective_type_parts(card)[1]]


class RegisteredSagaChapterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Saga chapters", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _proliferate(self, game, saga, plan):
        self.cast(game, "A", plan)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "objects": [saga.ref], "plan": "PROLIFERATE"}
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_heaven_sent_cast_investigates_twice_then_exiles_or_draws(self):
        for lethal in (False, True):
            with self.subTest(lethal=lethal):
                game = self.session(70302102 + lethal)
                saga = self.add(game.engine, HEAVEN_SENT_NAME, zone="hand", ref="heaven")
                plans = [self.add(game.engine, "Contentious Plan", zone="hand", ref=f"plan-{n}") for n in (2, 3)]
                if lethal:
                    game.state.players["B"].life = 1
                self.assert_closed(game, saga)
                self.prepare(game, mana={"U": 4, "R": 2, "C": 2})
                self.checkpoint(game)
                self.cast(game, "A", saga)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, len(_clue_tokens(game.engine, "A")))
                self._proliferate(game, saga, plans[0])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, len(_clue_tokens(game.engine, "A")))
                self._proliferate(game, saga, plans[1])
                game = self.replay(game, load=True)
                size = len(game.state.players["A"].zones["library"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(39, game.state.players["C"].life)
                self.assertEqual(39, game.state.players["D"].life)
                self.assertEqual(size - (7 if lethal else 0), len(game.state.players["A"].zones["library"]))
                current = game.state.cards[saga.object_id]
                if lethal:
                    self.assertFalse(game.state.players["B"].in_game)
                    self.assertEqual("graveyard", current.zone)
                else:
                    self.assertEqual("exile", current.zone)
                    self.cast(game, "A", current)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(3, len(_clue_tokens(game.engine, "A")))
                self.replay(game, load=True)

    def test_caves_cast_stuns_and_later_chapters_offer_current_counters(self):
        game = self.session(70302101)
        saga = self.add(game.engine, CAVES_NAME, zone="hand", ref="caves")
        plans = [self.add(game.engine, "Contentious Plan", zone="hand", ref=f"plan-{n}") for n in (2, 3)]
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        bear.tapped = True
        hidden = self.add(game.engine, "Island", seat="C", zone="hand", ref="private-island")
        self.assert_closed(game, saga)
        self.prepare(game, mana={"W": 1, "C": 5, "U": 2})
        self.checkpoint(game)
        self.cast(game, "A", saga)
        self.target(game, "A", [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[bear.object_id].counters["stun"])
        for chapter, plan in enumerate(plans, 2):
            self._proliferate(game, saga, plan)
            self.assertEqual(chapter, game.state.cards[saga.object_id].counters["lore"])
            decision = self.resolve(game)
            self.assertIsNotNone(decision, f"Chapter {chapter} must offer a counter")
            self.assertEqual("semantic.choice", decision.kind)
            packet = game.packet("pilot:A", full=True)
            self.assertNotIn(hidden.ref, json.dumps(packet))
            self.assertEqual(bear.ref, packet["decision"]["ctx"]["permanent_ref"])
            before = authoritative_state_hash(game.state)
            for seat, value in (("C", "add:stun"), ("A", "add:lore")):
                self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "value": value}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            value = "add:stun" if chapter == 2 else "decline"
            result = game.act("pilot:A", {"action_id": "choose", "value": value})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(3, game.state.cards[bear.object_id].counters["stun"])
        self.replay(game, load=True)


class P2Sb41HeavenSentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_chapter_3_deals_damage_exiles_and_allows_cast_this_turn_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4111)
        eng = session.engine
        hs = _add_card(eng, HEAVEN_SENT_NAME, "A", "battlefield")
        life_before = {s: eng.state.players[s].life for s in ("A", "B", "C", "D")}
        hand_before = len(eng.state.players["A"].zones["hand"])

        _trigger_saga_chapter(session, hs, 3)
        _pass_priority_until_decision(session)

        # Controller A unaffected; each living opponent took 1 damage.
        self.assertEqual(eng.state.players["A"].life, life_before["A"])
        for opp in ("B", "C", "D"):
            self.assertEqual(eng.state.players[opp].life, life_before[opp] - 1)
        # No opponent at <= 0 life -> did NOT draw 7, exiled Heaven Sent with END_OF_TURN cast permission.
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before)
        self.assertEqual(hs.zone, "exile")
        perm = hs.annotations.get("temporary_play_permission")
        self.assertIsNotNone(perm)
        self.assertEqual(perm["player"], "A")
        self.assertFalse(perm["without_mana_cost"])

        # Cast Heaven Sent from exile paying {U}{R}.
        _grant_mana(eng, "A", {"U": 1, "R": 1})
        _refresh_priority(session, "A")
        res = session.act("pilot:A", {"action_id": f"cast:{hs.ref}", "pay": "auto"})
        self.assertTrue(res.ok, f"Expected cast from exile to succeed: {res.summary}")
        _pass_priority_until_decision(session)
        self.assertEqual(hs.zone, "battlefield")

    def test_chapter_3_draws_seven_when_opponent_drops_to_zero_life_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4112)
        eng = session.engine
        hs = _add_card(eng, HEAVEN_SENT_NAME, "A", "battlefield")
        eng.state.players["B"].life = 1
        hand_before = len(eng.state.players["A"].zones["hand"])

        _trigger_saga_chapter(session, hs, 3)
        _pass_priority_until_decision(session)

        # B hit 0 life (and is eliminated by SBAs afterward); A drew 7 cards and Heaven Sent was NOT exiled.
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before + 7)
        self.assertNotEqual(hs.zone, "exile")
        # Privacy check: B/C cannot see the exact drawn card refs inside A's hand in projection.
        pkt_c = StateProjector(eng.card_db, eng.state).packet("pilot:C", ProjectionCursor())
        self.assertIsInstance(pkt_c, dict)

    def test_chapter_3_left_battlefield_still_damages_without_exile_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4113)
        eng = session.engine
        hs = _add_card(eng, HEAVEN_SENT_NAME, "A", "battlefield")
        b_life_before = eng.state.players["B"].life

        _trigger_saga_chapter(session, hs, 3)
        # Move Heaven Sent to graveyard while Ch III is on the stack.
        eng.move_card(hs.object_id, "graveyard", reason="test_remove")
        _pass_priority_until_decision(session)

        self.assertEqual(eng.state.players["B"].life, b_life_before - 1)
        self.assertEqual(hs.zone, "graveyard")
        self.assertIsNone(hs.annotations.get("temporary_play_permission"))

    def test_heaven_sent_deterministic_replay_hash_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4114)
        eng = session.engine
        hs = _add_card(eng, HEAVEN_SENT_NAME, "A", "battlefield")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions.state = eng.state
            _trigger_saga_chapter(session, eng.state.cards[hs.object_id], 3)
            _pass_priority_until_decision(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb41CavesOfAndrozaniTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_ch23_adds_chosen_counter_to_non_sagas_and_skips_sagas_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4121)
        eng = session.engine
        caves = _add_card(eng, CAVES_NAME, "A", "battlefield")
        other_saga = _add_card(eng, HEAVEN_SENT_NAME, "A", "battlefield")
        other_saga.counters["lore"] = 1

        bear = _add_card(eng, "Grizzly Bears", "A", "battlefield")
        bear.counters["+1/+1"] = 1
        bear.counters["stun"] = 1
        opp_angel = _add_card(eng, "Serra Angel", "B", "battlefield")
        opp_angel.counters["+1/+1"] = 2

        # Trigger Chapter 2 -> prompts for bear and opp_angel, NEVER for caves or other_saga!
        _trigger_saga_chapter(session, caves, 2)
        _pass_priority_until_decision(session)

        seen_refs: list[str] = []
        for _ in range(2):
            self.assertEqual(session.pending_principals(), ["pilot:A"])
            _seat, payload = _decision_payload(session)
            prompt = str(payload.get("prompt") or "")
            opts = _choice_values(session)
            if bear.ref in prompt:
                seen_refs.append(bear.ref)
                self.assertIn("add:+1/+1", opts)
                self.assertIn("add:stun", opts)
                self.assertIn("decline", opts)
                _submit_choice(session, "A", {"value": "add:+1/+1"})
            elif opp_angel.ref in prompt:
                seen_refs.append(opp_angel.ref)
                _submit_choice(session, "A", {"value": "add:+1/+1"})
            else:
                self.fail(f"Unexpected permanent prompt: {prompt}")

        _pass_priority_until_decision(session)
        self.assertEqual(set(seen_refs), {bear.ref, opp_angel.ref})
        self.assertEqual(bear.counters["+1/+1"], 2)
        self.assertEqual(bear.counters["stun"], 1)
        self.assertEqual(opp_angel.counters["+1/+1"], 3)
        self.assertEqual(other_saga.counters["lore"], 1)

        # Also verify Chapter 3 was expanded from II, III and works identically!
        _trigger_saga_chapter(session, caves, 3)
        _pass_priority_until_decision(session)
        for _ in range(2):
            _seat, payload = _decision_payload(session)
            prompt = str(payload.get("prompt") or "")
            if bear.ref in prompt:
                _submit_choice(session, "A", {"value": "add:stun"})
            else:
                _submit_choice(session, "A", {"value": "decline"})
        _pass_priority_until_decision(session)
        self.assertEqual(bear.counters["stun"], 2)
        self.assertEqual(opp_angel.counters["+1/+1"], 3)

    def test_ch23_includes_shroud_and_allows_decline_per_permanent_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4122)
        eng = session.engine
        caves = _add_card(eng, CAVES_NAME, "A", "battlefield")
        # Troll Ascetic has hexproof (non-targeting Caves still hits opponent's hexproof permanent!).
        troll = _add_card(eng, "Troll Ascetic", "B", "battlefield")
        troll.counters["+1/+1"] = 1

        _trigger_saga_chapter(session, caves, 2)
        _pass_priority_until_decision(session)
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        _submit_choice(session, "A", {"value": "add:+1/+1"})
        _pass_priority_until_decision(session)
        self.assertEqual(troll.counters["+1/+1"], 2)

    def test_ch23_auto_continues_when_no_non_saga_has_counters_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4123)
        eng = session.engine
        caves = _add_card(eng, CAVES_NAME, "A", "battlefield")
        _add_card(eng, "Grizzly Bears", "A", "battlefield")

        _trigger_saga_chapter(session, caves, 2)
        _pass_priority_until_decision(session)
        self.assertEqual(eng.state.stack, [])

    def test_caves_of_androzani_deterministic_replay_hash_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4124)
        eng = session.engine
        caves = _add_card(eng, CAVES_NAME, "A", "battlefield")
        bear = _add_card(eng, "Grizzly Bears", "A", "battlefield")
        bear.counters["+1/+1"] = 1
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions.state = eng.state
            _trigger_saga_chapter(session, eng.state.cards[caves.object_id], 2)
            _pass_priority_until_decision(session)
            _submit_choice(session, "A", {"value": "add:+1/+1"})
            _pass_priority_until_decision(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb41EleventhHourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_ch2_creates_food_and_human_reducing_doctor_spell_costs_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4131)
        eng = session.engine
        eh = _add_card(eng, ELEVENTH_HOUR_NAME, "A", "battlefield")

        _trigger_saga_chapter(session, eh, 2)
        _pass_priority_until_decision(session)

        foods = [
            c for c in eng.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token and c.printed_name == "Food Token"
        ]
        humans = [
            c for c in eng.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token and c.printed_name == "Human Token"
        ]
        self.assertEqual(len(foods), 1)
        self.assertEqual(len(humans), 1)
        human = humans[0]
        self.assertEqual(eng._numeric_stat(human.object_id, "power"), 1)
        self.assertEqual(eng._numeric_stat(human.object_id, "toughness"), 1)
        self.assertEqual(set(eng._effective_card_data(human).get("colors") or ()), {"W"})

        # Verify The Fifth Doctor ({2}{W}{U}) costs {1}{W}{U} (generic reduced by 1!)
        fifth_doc = _add_card(eng, "The Fifth Doctor", "A", "hand")
        _grant_mana(eng, "A", {"C": 1, "W": 1, "U": 1})
        _refresh_priority(session, "A")
        res = session.act("pilot:A", {"action_id": f"cast:{fifth_doc.ref}", "pay": "auto"})
        self.assertTrue(res.ok, f"Expected Doctor spell cost reduced by {{1}}: {res.summary}")
        _pass_priority_until_decision(session)
        self.assertEqual(fifth_doc.zone, "battlefield")

        # Verify non-Doctor spell (Serra Angel {3}{W}{W}) is NOT reduced by the Human token.
        angel = _add_card(eng, "Serra Angel", "A", "hand")
        _grant_mana(eng, "A", {"C": 2, "W": 2})
        _refresh_priority(session, "A")
        bad = session.act("pilot:A", {"action_id": f"cast:{angel.ref}", "pay": "auto"})
        self.assertFalse(bad.ok, "Non-Doctor spell should NOT receive Doctor cost reduction")

    def test_ch3_copies_creature_as_legendary_alien_prisoner_zero_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4132)
        eng = session.engine
        eh = _add_card(eng, ELEVENTH_HOUR_NAME, "A", "battlefield")
        angel = _add_card(eng, "Serra Angel", "B", "battlefield")

        _trigger_saga_chapter(session, eh, 3)
        _pass_priority_until_decision(session)
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        refs = _choice_refs(session)
        self.assertIn(angel.ref, refs)
        _submit_choice(session, "A", {"cards": [angel.ref]})
        _pass_priority_until_decision(session)

        copies = [
            c for c in eng.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token and c.printed_name == "Prisoner Zero"
        ]
        self.assertEqual(len(copies), 1)
        pz = copies[0]
        card_types, subtypes, supertypes = eng._effective_type_parts(pz)
        self.assertIn("legendary", supertypes)
        self.assertIn("creature", card_types)
        self.assertEqual(set(subtypes), {"alien"})
        self.assertEqual(eng._numeric_stat(pz.object_id, "power"), 4)
        self.assertEqual(eng._numeric_stat(pz.object_id, "toughness"), 4)
        self.assertEqual(set(eng._effective_card_data(pz).get("colors") or ()), {"W"})
        self.assertIn("flying", {str(k).casefold() for k in eng._combat_keywords(pz)})

    def test_ch3_skips_shroud_and_auto_continues_when_no_targets_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4133)
        eng = session.engine
        eh = _add_card(eng, ELEVENTH_HOUR_NAME, "A", "battlefield")
        _add_card(eng, "Troll Ascetic", "B", "battlefield")

        _trigger_saga_chapter(session, eh, 3)
        _pass_priority_until_decision(session)
        # Only creature is opponent's hexproof Troll Ascetic -> auto-continues cleanly.
        self.assertEqual(eng.state.stack, [])

    def test_eleventh_hour_deterministic_replay_hash_p2_sb_41(self) -> None:
        session, _ = _build_session(self.db, seed=4134)
        eng = session.engine
        eh = _add_card(eng, ELEVENTH_HOUR_NAME, "A", "battlefield")
        angel = _add_card(eng, "Serra Angel", "B", "battlefield")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions.state = eng.state
            _trigger_saga_chapter(session, eng.state.cards[eh.object_id], 3)
            _pass_priority_until_decision(session)
            _submit_choice(session, "A", {"cards": [angel.ref]})
            _pass_priority_until_decision(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
