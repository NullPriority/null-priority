"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-13`` (``p2-sb-28``).

Covers 3 Doctor Who (WHO) villainous-choice sorceries (CR 701.55):
1. Ensnared by the Mara (``16090270-0ac5-404c-b0c8-a6c8a4b508a4``, ``{2}{R}{R}``)
   - Each opponent in APNAP order faces a villainous choice; full action of each
     choice executes before the next opponent chooses (Scryfall 2023-10-13):
       A) Exile cards from top of library until a nonland card is exiled (lands stay
          in exile), then spell controller may cast it without paying its mana cost.
       B) Exile top four cards and Ensnared by the Mara deals damage equal to their
          total mana value to that player.
2. Great Intelligence's Plan (``cb9abc41-07f8-4a06-b7b9-9dd6be526e42``, ``{4}{U}{B}``)
   - Draw three cards, then target opponent faces a villainous choice:
       A) Discard three cards (actor-private selection when hand > 3; auto-discard
          when hand <= 3; fires ``ZoneTransitionKind.DISCARD``).
       B) Spell controller may cast a spell from hand without paying its mana cost
          (actor-private selection).
   - Target legality / fizzle per CR 608.2b.
3. Hunted by The Family (``7d178f1c-faf7-4efd-87a6-201a40c55ec8``, ``{5}{U}{U}``)
   - Choose up to four target creatures you don't control. For each in APNAP order
     of its controller, that controller faces a villainous choice:
       A) Becomes a 1/1 white Human creature and loses all abilities (Layers 4, 5, 6, 7b;
          ``ZONE_OBJECT`` duration persists across turns).
       B) Spell controller creates a token copy of it (CR 707.2 copiable values only).
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_damage_removal_01_runtime import (
    ENSNARED_MARA_CAPABILITY,
    ENSNARED_MARA_CAST_HANDLER_ID,
    ENSNARED_MARA_CAST_OP,
    ENSNARED_MARA_CHOICE_HANDLER_ID,
    ENSNARED_MARA_CHOICE_OP,
    ENSNARED_MARA_NAME,
    ENSNARED_MARA_ORACLE_ID,
    ENSNARED_MARA_RUNTIME_DEPS,
    ENSNARED_MARA_TEMPLATE_ID,
    GREAT_INTELLIGENCE_CAPABILITY,
    GREAT_INTELLIGENCE_CHOICE_HANDLER_ID,
    GREAT_INTELLIGENCE_CHOICE_OP,
    GREAT_INTELLIGENCE_DISCARD_HANDLER_ID,
    GREAT_INTELLIGENCE_DISCARD_OP,
    GREAT_INTELLIGENCE_HAND_CAST_HANDLER_ID,
    GREAT_INTELLIGENCE_HAND_CAST_OP,
    GREAT_INTELLIGENCE_NAME,
    GREAT_INTELLIGENCE_ORACLE_ID,
    GREAT_INTELLIGENCE_RUNTIME_DEPS,
    GREAT_INTELLIGENCE_TEMPLATE_ID,
    HUNTED_FAMILY_CAPABILITY,
    HUNTED_FAMILY_CHOICE_HANDLER_ID,
    HUNTED_FAMILY_CHOICE_OP,
    HUNTED_FAMILY_NAME,
    HUNTED_FAMILY_ORACLE_ID,
    HUNTED_FAMILY_RUNTIME_DEPS,
    HUNTED_FAMILY_TEMPLATE_ID,
    P2_B2_13_OPS,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_TARGET_ORACLE_IDS = (
    ENSNARED_MARA_ORACLE_ID,
    GREAT_INTELLIGENCE_ORACLE_ID,
    HUNTED_FAMILY_ORACLE_ID,
)


def _cloned_registry_with_sb28_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (ENSNARED_MARA_CAPABILITY, list(ENSNARED_MARA_RUNTIME_DEPS)),
        (GREAT_INTELLIGENCE_CAPABILITY, list(GREAT_INTELLIGENCE_RUNTIME_DEPS)),
        (HUNTED_FAMILY_CAPABILITY, list(HUNTED_FAMILY_RUNTIME_DEPS)),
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


def _is_sb28_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_13_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 2801) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB28 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb28_trusted()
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
            if _is_sb28_program(prog):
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
    # Advance to A's precombat main phase so sorcery-speed casts are legal.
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
    if not hasattr(engine, "_p2_sb28_seq"):
        engine._p2_sb28_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb28_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb28obj{engine._p2_sb28_seq:08d}"  # type: ignore[attr-defined]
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


def _clear_zone(engine: CommanderEngine, seat: str, zone: str) -> None:
    for oid in list(engine.state.players[seat].zones[zone]):
        engine.state.cards.pop(oid, None)
    engine.state.players[seat].zones[zone].clear()


def _set_library_top(engine: CommanderEngine, seat: str, names_top_first: list[str]) -> list[CardInstance]:
    """Place cards on top of ``seat``'s library in top-to-bottom order."""
    # Zones store bottom at index 0, top at index -1.
    added = []
    for name in reversed(names_top_first):
        card = _add_card(engine, name, seat, "library")
        added.append(card)
    added.reverse()
    return added


def _grant_mana(engine: CommanderEngine, seat: str, mana: dict[str, int]) -> None:
    pool = engine.state.players[seat].mana_pool
    for color, amount in mana.items():
        pool[color] = pool.get(color, 0) + amount


def _pass_priority_until_decision(session: CommanderSession, max_steps: int = 32) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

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
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return list(payload["choice"]["legal_refs"])
    raise AssertionError(f"No legal_refs found in decision: {dec.kind} {payload}")


def _submit_choice(session: CommanderSession, seat: str, payload: dict) -> None:
    principal = seat if seat.startswith("pilot:") else f"pilot:{seat}"
    body = {"action_id": "choose", **payload}
    res = session.act(principal, body)
    assert res.ok, f"Choice submission failed for {principal} ({body}): {res.summary}"


def _refresh_priority(session: CommanderSession, seat: str) -> None:
    eng = session.engine
    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
        eng.permissions.close_decision()
        eng.state.pending_decision = None
    eng.state.priority_player = seat
    eng._issue_priority(seat)


def _cast_spell(
    session: CommanderSession,
    seat: str,
    card: CardInstance,
    *,
    targets: list[str] | None = None,
    priority_window_holds: dict | None = None,
) -> None:
    _refresh_priority(session, seat)
    principal = seat if seat.startswith("pilot:") else f"pilot:{seat}"
    payload: dict = {"action_id": f"cast:{card.ref}", "pay": "auto"}
    if targets is not None:
        payload["targets"] = targets
    res = session.act(principal, payload, priority_window_holds=priority_window_holds)
    assert res.ok, f"Failed to cast {card.printed_name}: {res.summary}"


class P2Sb28WireSpecAndRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_p2_sb_28_compile_and_choice_registry_wiring(self) -> None:
        choice_reg = default_semantic_choice_registry()
        for op, handler_id in (
            (ENSNARED_MARA_CHOICE_OP, ENSNARED_MARA_CHOICE_HANDLER_ID),
            (ENSNARED_MARA_CAST_OP, ENSNARED_MARA_CAST_HANDLER_ID),
            (GREAT_INTELLIGENCE_CHOICE_OP, GREAT_INTELLIGENCE_CHOICE_HANDLER_ID),
            (GREAT_INTELLIGENCE_DISCARD_OP, GREAT_INTELLIGENCE_DISCARD_HANDLER_ID),
            (GREAT_INTELLIGENCE_HAND_CAST_OP, GREAT_INTELLIGENCE_HAND_CAST_HANDLER_ID),
            (HUNTED_FAMILY_CHOICE_OP, HUNTED_FAMILY_CHOICE_HANDLER_ID),
        ):
            handler = choice_reg.handler_for_operation(op)
            self.assertIsNotNone(handler, op)
            self.assertEqual(handler.handler_id, handler_id)

        expected = (
            (ENSNARED_MARA_ORACLE_ID, ENSNARED_MARA_TEMPLATE_ID, ENSNARED_MARA_CAPABILITY),
            (GREAT_INTELLIGENCE_ORACLE_ID, GREAT_INTELLIGENCE_TEMPLATE_ID, GREAT_INTELLIGENCE_CAPABILITY),
            (HUNTED_FAMILY_ORACLE_ID, HUNTED_FAMILY_TEMPLATE_ID, HUNTED_FAMILY_CAPABILITY),
        )
        for oid, tmpl_id, cap_id in expected:
            rec = self.db.by_oracle_id(oid)
            compiled = compile_oracle_card(rec)
            self.assertEqual(len(compiled.faces), 1)
            node = compiled.faces[0].nodes[0]
            self.assertEqual(node.template_id, tmpl_id)
            self.assertTrue(node.lowerable)
            self.assertIn(cap_id, node.capability_dependencies)


class P2Sb28EnsnaredByTheMaraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_option_a_exile_until_nonland_and_free_cast_vs_option_b_damage_in_apnap(self) -> None:
        session, _ = _build_session(self.db, seed=2811)
        eng = session.engine

        # Opponent B: top is Plains, Plains, Grizzly Bears (Option A -> lands stay exiled, A casts Bears)
        _set_library_top(eng, "B", ["Plains", "Plains", "Grizzly Bears"])
        # Opponent C: top 4 are Plains (0), Serra Angel (5), Grizzly Bears (2), Sol Ring (1) -> total MV 8
        _set_library_top(eng, "C", ["Plains", "Serra Angel", "Grizzly Bears", "Sol Ring"])
        # Opponent D: empty library -> Option B deals 0 damage cleanly
        _clear_zone(eng, "D", "library")

        mara = _add_card(eng, ENSNARED_MARA_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 2, "R": 2})
        c_life_before = eng.state.players["C"].life
        d_life_before = eng.state.players["D"].life

        _cast_spell(session, "A", mara)
        _pass_priority_until_decision(session)

        # Opponent B chooses first (APNAP: active A, opponents B, C, D)
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        b_opts = _choice_values(session)
        self.assertTrue(b_opts[0].startswith("A."))
        _submit_choice(session, "B", {"value": b_opts[0]})

        # Before C chooses, A decides whether to cast B's exiled Grizzly Bears
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        cast_opts = _choice_values(session)
        cast_choice = next(v for v in cast_opts if v.startswith("cast:"))
        _submit_choice(session, "A", {"value": cast_choice})

        # Now B's two Plains are in exile and Grizzly Bears is on stack under A's control
        b_owned_exile = [
            c.printed_name
            for c in eng.state.cards.values()
            if c.zone == "exile" and c.owner == "B"
        ]
        self.assertEqual(b_owned_exile.count("Plains"), 2)
        self.assertTrue(any(item.controller == "A" and "Grizzly Bears" in item.label for item in eng.state.stack))

        # Opponent C chooses Option B (top 4 exiled, total MV 8 damage)
        self.assertEqual(session.pending_principals(), ["pilot:C"])
        c_opts = _choice_values(session)
        _submit_choice(session, "C", {"value": c_opts[1]})
        self.assertEqual(eng.state.players["C"].life, c_life_before - 8)

        # Opponent D (empty library) chooses Option B (0 damage, no crash)
        self.assertEqual(session.pending_principals(), ["pilot:D"])
        d_opts = _choice_values(session)
        _submit_choice(session, "D", {"value": d_opts[1]})
        self.assertEqual(eng.state.players["D"].life, d_life_before)

        _pass_priority_until_decision(session)
        # Grizzly Bears resolves onto A's battlefield
        self.assertTrue(
            any(
                c.zone == "battlefield" and c.controller == "A" and c.printed_name == "Grizzly Bears"
                for c in eng.state.cards.values()
            )
        )

    def test_option_a_decline_and_all_land_library(self) -> None:
        session, _ = _build_session(self.db, seed=2812)
        eng = session.engine

        _set_library_top(eng, "B", ["Grizzly Bears"])
        _clear_zone(eng, "C", "library")
        _add_card(eng, "Plains", "C", "library")
        _clear_zone(eng, "D", "library")

        mara = _add_card(eng, ENSNARED_MARA_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 2, "R": 2})
        _cast_spell(session, "A", mara)
        _pass_priority_until_decision(session)

        # B chooses A, then A declines -> Grizzly Bears remains in exile
        _submit_choice(session, "B", {"value": _choice_values(session)[0]})
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        _submit_choice(session, "A", {"value": "decline"})
        self.assertTrue(
            any(c.zone == "exile" and c.printed_name == "Grizzly Bears" for c in eng.state.cards.values())
        )

        # C has only a land left -> chooses A, auto-continues cleanly to D
        self.assertEqual(session.pending_principals(), ["pilot:C"])
        _submit_choice(session, "C", {"value": _choice_values(session)[0]})
        self.assertEqual(session.pending_principals(), ["pilot:D"])
        _submit_choice(session, "D", {"value": _choice_values(session)[0]})
        _pass_priority_until_decision(session)

    def test_option_b_deterministic_replay_hash(self) -> None:
        session, _ = _build_session(self.db, seed=2813)
        eng = session.engine
        for seat in ("B", "C", "D"):
            _clear_zone(eng, seat, "library")
            _set_library_top(eng, seat, ["Sol Ring", "Plains"])
        mara = _add_card(eng, ENSNARED_MARA_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 2, "R": 2})
        _refresh_priority(session, "A")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions.state = eng.state
            _cast_spell(session, "A", eng.state.cards[mara.object_id])
            _pass_priority_until_decision(session)
            for seat in ("B", "C", "D"):
                _submit_choice(session, seat, {"value": _choice_values(session)[1]})
            _pass_priority_until_decision(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb28GreatIntelligencesPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_draw_three_then_opponent_discards_three_private(self) -> None:
        session, _ = _build_session(self.db, seed=2821)
        eng = session.engine
        _clear_zone(eng, "B", "hand")
        b_cards = [_add_card(eng, "Plains", "B", "hand") for _ in range(4)]
        a_hand_before = len(eng.state.players["A"].zones["hand"])

        gip = _add_card(eng, GREAT_INTELLIGENCE_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 4, "U": 1, "B": 1})
        _cast_spell(session, "A", gip, targets=["B"])
        _pass_priority_until_decision(session)

        # A drew 3 cards before B chooses
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), a_hand_before + 3)
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        _submit_choice(session, "B", {"value": _choice_values(session)[0]})

        # B has 4 cards -> actor-private ObjectChoice to discard exactly 3
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        pkt_c = StateProjector(eng.card_db, eng.state).packet("pilot:C", ProjectionCursor())
        self.assertNotIn(b_cards[0].ref, str(pkt_c.get("pending_decision") or ""))
        legal_refs = _choice_refs(session)
        self.assertEqual(len(legal_refs), 4)
        _submit_choice(session, "B", {"cards": legal_refs[:3]})
        _pass_priority_until_decision(session)
        self.assertEqual(len(eng.state.players["B"].zones["hand"]), 1)
        self.assertEqual(len(eng.state.players["B"].zones["graveyard"]), 3)

    def test_option_a_auto_discards_when_hand_at_most_three(self) -> None:
        session, _ = _build_session(self.db, seed=2822)
        eng = session.engine
        _clear_zone(eng, "B", "hand")
        _add_card(eng, "Plains", "B", "hand")
        _add_card(eng, "Plains", "B", "hand")

        gip = _add_card(eng, GREAT_INTELLIGENCE_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 4, "U": 1, "B": 1})
        _cast_spell(session, "A", gip, targets=["B"])
        _pass_priority_until_decision(session)

        _submit_choice(session, "B", {"value": _choice_values(session)[0]})
        _pass_priority_until_decision(session)
        self.assertEqual(len(eng.state.players["B"].zones["hand"]), 0)
        self.assertEqual(len(eng.state.players["B"].zones["graveyard"]), 2)

    def test_option_b_free_hand_cast_private_and_decline(self) -> None:
        session, _ = _build_session(self.db, seed=2823)
        eng = session.engine
        _clear_zone(eng, "A", "hand")
        angel = _add_card(eng, "Serra Angel", "A", "hand")
        gip = _add_card(eng, GREAT_INTELLIGENCE_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 4, "U": 1, "B": 1})
        _cast_spell(session, "A", gip, targets=["B"])
        _pass_priority_until_decision(session)

        _submit_choice(session, "B", {"value": _choice_values(session)[1]})
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        # Verify B cannot see A's private hand choice refs
        pkt_b = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn(angel.ref, str(pkt_b.get("pending_decision") or ""))
        legal_refs = _choice_refs(session)
        self.assertIn(angel.ref, legal_refs)
        _submit_choice(session, "A", {"cards": [angel.ref]})
        _pass_priority_until_decision(session)
        self.assertTrue(
            any(
                c.zone == "battlefield" and c.controller == "A" and c.printed_name == "Serra Angel"
                for c in eng.state.cards.values()
            )
        )

    def test_fizzles_when_target_opponent_leaves_before_resolution(self) -> None:
        from quorune.turn_priority_model import PriorityWindowHolds

        session, _ = _build_session(self.db, seed=2824)
        eng = session.engine
        a_hand_before = len(eng.state.players["A"].zones["hand"])
        gip = _add_card(eng, GREAT_INTELLIGENCE_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 4, "U": 1, "B": 1})
        _cast_spell(
            session,
            "A",
            gip,
            targets=["B"],
            priority_window_holds={"A": PriorityWindowHolds(steps=(), preserve_empty=True)},
        )
        self.assertEqual(eng.state.stack[-1].targets, ["B"])
        self.assertFalse(eng.state.stack[-1].context.get("targets_revalidated"))
        eng._eliminate_players(["B"], reason="test_elimination")
        _pass_priority_until_decision(session)
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), a_hand_before)
        self.assertEqual(eng.state.cards[gip.object_id].zone, "graveyard")
        self.assertEqual(eng.state.stack, [])


class P2Sb28HuntedByTheFamilyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_option_a_becomes_1_1_white_human_loses_abilities_and_option_b_copies_in_apnap(self) -> None:
        session, _ = _build_session(self.db, seed=2831)
        eng = session.engine

        b_angel = _add_card(eng, "Serra Angel", "B", "battlefield")
        c_dragon = _add_card(eng, "Shivan Dragon", "C", "battlefield")
        hunted = _add_card(eng, HUNTED_FAMILY_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 5, "U": 2})

        # Pass targets in reverse order (C before B) to verify APNAP ordering picks B first!
        _cast_spell(session, "A", hunted, targets=[c_dragon.ref, b_angel.ref])
        _pass_priority_until_decision(session)

        # B must choose before C (APNAP: active A -> B -> C -> D)
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        b_opts = _choice_values(session)
        _submit_choice(session, "B", {"value": b_opts[0]})

        # Verify Serra Angel is now a 1/1 white Human creature with no abilities
        data = eng._effective_card_data(b_angel)
        card_types, subtypes, _ = eng._effective_type_parts(b_angel)
        self.assertEqual(set(card_types), {"creature"})
        self.assertEqual(set(subtypes), {"human"})
        self.assertEqual(set(data.get("colors") or ()), {"W"})
        self.assertEqual(eng._numeric_stat(b_angel.object_id, "power"), 1)
        self.assertEqual(eng._numeric_stat(b_angel.object_id, "toughness"), 1)
        self.assertEqual(list(data.get("keywords") or ()), [])

        # C chooses Option B -> A creates a token copy of Shivan Dragon
        self.assertEqual(session.pending_principals(), ["pilot:C"])
        c_opts = _choice_values(session)
        _submit_choice(session, "C", {"value": c_opts[1]})
        _pass_priority_until_decision(session)

        tokens = [
            c for c in eng.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token and c.printed_name == "Shivan Dragon"
        ]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(eng._numeric_stat(tokens[0].object_id, "power"), 5)
        self.assertEqual(eng._numeric_stat(tokens[0].object_id, "toughness"), 5)

    def test_zero_targets_and_rejects_own_creature(self) -> None:
        session, _ = _build_session(self.db, seed=2832)
        eng = session.engine

        a_bear = _add_card(eng, "Grizzly Bears", "A", "battlefield")
        hunted = _add_card(eng, HUNTED_FAMILY_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 5, "U": 2})

        # Own creature must be rejected
        _refresh_priority(session, "A")
        bad = session.act("pilot:A", {"action_id": f"cast:{hunted.ref}", "pay": "auto", "targets": [a_bear.ref]})
        self.assertFalse(bad.ok)

        # Zero targets is legal ("up to four") and resolves cleanly
        _cast_spell(session, "A", hunted, targets=[])
        _pass_priority_until_decision(session)
        self.assertEqual(eng.state.cards[hunted.object_id].zone, "graveyard")

    def test_transform_persists_across_turn_and_preserves_counters(self) -> None:
        session, _ = _build_session(self.db, seed=2833)
        eng = session.engine
        b_angel = _add_card(eng, "Serra Angel", "B", "battlefield")
        b_angel.counters["+1/+1"] = 2

        hunted = _add_card(eng, HUNTED_FAMILY_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 5, "U": 2})
        _cast_spell(session, "A", hunted, targets=[b_angel.ref])
        _pass_priority_until_decision(session)
        _submit_choice(session, "B", {"value": _choice_values(session)[0]})
        _pass_priority_until_decision(session)

        # Base 1/1 + two +1/+1 counters = 3/3
        self.assertEqual(eng._numeric_stat(b_angel.object_id, "power"), 3)
        self.assertEqual(eng._numeric_stat(b_angel.object_id, "toughness"), 3)
        # Clear end-of-turn continuous effects and verify ZONE_OBJECT persists
        expire_end_of_turn_continuous_effects(eng.state)
        self.assertEqual(eng._numeric_stat(b_angel.object_id, "power"), 3)
        self.assertEqual(eng._numeric_stat(b_angel.object_id, "toughness"), 3)

    def test_hunted_by_the_family_deterministic_replay_hash(self) -> None:
        session, _ = _build_session(self.db, seed=2834)
        eng = session.engine
        b_angel = _add_card(eng, "Serra Angel", "B", "battlefield")
        hunted = _add_card(eng, HUNTED_FAMILY_NAME, "A", "hand")
        _grant_mana(eng, "A", {"C": 5, "U": 2})
        _refresh_priority(session, "A")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions.state = eng.state
            _cast_spell(session, "A", eng.state.cards[hunted.object_id], targets=[b_angel.ref])
            _pass_priority_until_decision(session)
            _submit_choice(session, "B", {"value": _choice_values(session)[0]})
            _pass_priority_until_decision(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
