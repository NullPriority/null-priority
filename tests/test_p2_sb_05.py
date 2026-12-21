"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-05`` (3 cards from ``p2-b1-w02``).

Covers:
1. Havoc Eater (769c511c-37ce-4a9d-85f8-1ba91c2daf82)
   - ETB: for each opponent, goad up to one target creature that opponent controls, then put X
     +1/+1 counters on Havoc Eater where X is the total power of creatures goaded this way
     (CR 701.38, CR 107.1b clamp negative to 0).
2. Fathom Fleet Captain (7bcf3090-95c6-4384-a857-9fe571e6da85)
   - Attack trigger with intervening-if controlling another nontoken Pirate (CR 603.4, Rulings
     39164-39165): pay {2} once to create a 2/2 black Pirate creature token with menace.
3. Breeches, Brazen Plunderer (eb77f7dc-e9e4-44ef-8616-9f4e737e8ca5)
   - Damage-batch trigger whenever one or more Pirates you control deal damage (combat or
     noncombat) to your opponents: exile top card of each damaged opponent's library, play this
     turn, spend mana as though it were mana of any color (CR 406.3, Rulings 74337-74341).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
import re
import unittest
import uuid
from pathlib import Path

from tests.common import resolve_pinned_card_db

import _quorune_rules_native
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.impulse_access import current_temporary_play_permission
from quorune.model import CardInstance, GameConfig, GoadDesignation, IdentitySnapshot
from quorune.opponent_library_exile import opponent_library_exile_spend_context
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.p2_b1_w02 import (
    BREECHES_EXILE_PLAY_INCARNATION_FIELD,
    BREECHES_IMPULSE_OP,
    BREECHES_RUNTIME_DEPS,
    CAP_BREECHES_PIRATE_IMPULSE,
    CAP_FATHOM_FLEET_CAPTAIN,
    CAP_HAVOC_EATER,
    FATHOM_CAPTAIN_ATTACK_OP,
    FATHOM_CAPTAIN_RUNTIME_DEPS,
    FATHOM_CAPTAIN_TOKEN_OP,
    HAVOC_EATER_ETB_OP,
    HAVOC_EATER_RUNTIME_DEPS,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_05.json"

HAVOC_EATER_OID = "769c511c-37ce-4a9d-85f8-1ba91c2daf82"
FATHOM_CAPTAIN_OID = "7bcf3090-95c6-4384-a857-9fe571e6da85"
BREECHES_OID = "eb77f7dc-e9e4-44ef-8616-9f4e737e8ca5"
_TARGET_OIDS = (HAVOC_EATER_OID, FATHOM_CAPTAIN_OID, BREECHES_OID)


def _cloned_registry_with_sb05_trusted() -> CapabilityRegistry:
    base = load_default_capability_registry()
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (CAP_HAVOC_EATER, list(HAVOC_EATER_RUNTIME_DEPS)),
        (CAP_FATHOM_FLEET_CAPTAIN, list(FATHOM_CAPTAIN_RUNTIME_DEPS)),
        (CAP_BREECHES_PIRATE_IMPULSE, list(BREECHES_RUNTIME_DEPS)),
    ):
        if any(item["id"] == cap_id for item in raw["capabilities"]):
            continue
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _target_trigger_programs(sem: SemanticRegistry) -> list:
    ops = {HAVOC_EATER_ETB_OP, FATHOM_CAPTAIN_ATTACK_OP, BREECHES_IMPULSE_OP}
    found = []
    for oid in _TARGET_OIDS:
        for prog in sem.programs_for_oracle(oid):
            if any(isinstance(e, dict) and e.get("op") in ops for e in prog.effects):
                found.append(prog)
    return found


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB05 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Mountain", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg = _cloned_registry_with_sb05_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_OIDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=cap_reg,
        capability_profile="commander_review",
    )
    target_keys = set()
    for prog in _target_trigger_programs(sem):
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
    engine._p2_sb05_synth = {}  # type: ignore[attr-defined]
    orig_by_oid = engine.card_db.by_oracle_id
    orig_require_oid = engine.card_db.require_oracle_id

    def _by_oid(oid: str):
        if oid in engine._p2_sb05_synth:  # type: ignore[attr-defined]
            return engine._p2_sb05_synth[oid]  # type: ignore[attr-defined]
        return orig_by_oid(oid)

    def _require_oid(oid: str):
        if oid in engine._p2_sb05_synth:  # type: ignore[attr-defined]
            return engine._p2_sb05_synth[oid]  # type: ignore[attr-defined]
        return orig_require_oid(oid)

    engine.card_db.by_oracle_id = _by_oid  # type: ignore[method-assign]
    engine.card_db.require_oracle_id = _require_oid  # type: ignore[method-assign]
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
    return session, cap_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    is_token: bool = False,
) -> CardInstance:
    object_id = uuid.uuid4().hex
    card_ref = f"{seat}-{record.name.lower().replace(' ', '-').replace(',', '')}-{object_id[:6]}"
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
    is_token: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, is_token=is_token)


def _add_synthetic(
    engine: CommanderEngine,
    seat: str,
    zone: str,
    *,
    name: str,
    type_line: str = "Creature — Bear",
    mana_cost: str = "{1}",
    power: str | None = "2",
    toughness: str | None = "2",
    colors: tuple[str, ...] = (),
    keywords: tuple[str, ...] = (),
    is_token: bool = False,
) -> CardInstance:
    mv = sum(int(x) for x in re.findall(r"\{(\d+)\}", mana_cost)) + len(re.findall(r"\{[WUBRGC]\}", mana_cost))
    rec = CardRecord(
        oracle_id=f"synth-sb05-{name.lower().replace(' ', '-')}-{mv}",
        name=name,
        mana_cost=mana_cost,
        mana_value=float(mv),
        type_line=type_line,
        oracle_text="",
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=colors,
        color_identity=colors,
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2024-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )
    engine._p2_sb05_synth[rec.oracle_id] = rec  # type: ignore[attr-defined]
    return _attach_card(engine, rec, seat, zone, is_token=is_token)


def _legal_refs(session: CommanderSession, seat: str = "A") -> list[str]:
    dec = session.state.pending_decision
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload:
        return list(payload["choice_schema"]["legal_refs"])
    if "legal_actions" in payload and payload["legal_actions"]:
        return list(payload["legal_actions"][0]["choice_schema"]["legal_refs"])
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return list(payload["choice"]["legal_refs"])
    raise AssertionError(f"Could not find legal_refs in payload: {payload}")


def _pass_until_semantic_choice(session: CommanderSession, *, max_steps: int = 24) -> None:
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "semantic.choice":
            return
        if dec.kind != "priority":
            return
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed: {res}")


def _pass_all_priority(session: CommanderSession, *, max_steps: int = 24) -> None:
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority" or not session.engine.state.stack:
            return
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed: {res}")


def _move_to_phase_step(engine: CommanderEngine, phase: str, step: str, active: str = "A") -> None:
    engine.state.pending_decision = None
    engine._enter_step(phase=phase, step=step, active=active)


# ---------------------------------------------------------------------------
# 0. Wiring, native module, compilation & fragment checks
# ---------------------------------------------------------------------------


class P2Sb05WiringAndCompilationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.base_reg = load_default_capability_registry()
        cls.trusted_reg = _cloned_registry_with_sb05_trusted()

    def test_native_module_loaded_without_python_fallback_p2_sb_05(self) -> None:
        self.assertIn("_quorune_rules_native", _quorune_rules_native.__file__)
        from importlib.machinery import EXTENSION_SUFFIXES
        self.assertTrue(Path(_quorune_rules_native.__file__).name.endswith(tuple(EXTENSION_SUFFIXES)))
        self.assertIs(native_rules.native, _quorune_rules_native)

    def test_handlers_and_choices_registered_p2_sb_05(self) -> None:
        handler_reg = default_semantic_handler_registry()
        choice_reg = default_semantic_choice_registry()
        self.assertIn(HAVOC_EATER_ETB_OP, choice_reg.operations)
        self.assertIn(FATHOM_CAPTAIN_ATTACK_OP, choice_reg.operations)
        self.assertIsNotNone(handler_reg.describe(FATHOM_CAPTAIN_TOKEN_OP))
        self.assertIsNotNone(handler_reg.describe(BREECHES_IMPULSE_OP))

    def test_compile_bind_and_fail_closed_all_three(self) -> None:
        from tests.common import registry_without_capability
        withdrawn = registry_without_capability(CAP_HAVOC_EATER, CAP_FATHOM_FLEET_CAPTAIN, CAP_BREECHES_PIRATE_IMPULSE)
        for oid in _TARGET_OIDS:
            rec = self.db.by_oracle_id(oid)
            base_ir = compile_oracle_card(rec, capability_registry=withdrawn, capability_profile="commander_review")
            self.assertEqual(base_ir.status, "partial", f"{rec.name} should stay partial before promotion")
            # Exact under trusted candidate registry
            ok_ir = compile_oracle_card(rec, capability_registry=self.trusted_reg, capability_profile="commander_review")
            self.assertEqual(ok_ir.status, "exact", f"{rec.name} should compile exact once promoted")
            self.assertTrue(all(n.exact for n in ok_ir.faces[0].nodes))
            # Program generation + runtime binding
            sem = SemanticRegistry()
            register_generated_programs(
                self.db,
                sem,
                [rec],
                trust_level="provisional",
                capability_registry=self.trusted_reg,
                capability_profile="commander_review",
            )
            progs = list(sem.programs_for_oracle(oid))
            self.assertTrue(progs, f"Expected generated programs for {rec.name}")
            for prog in progs:
                bound = bind_semantic_program_runtime(
                    prog,
                    capability_registry=self.trusted_reg,
                    profile="commander_review",
                )
                self.assertIsNotNone(bound)

    def test_fragment_exists_and_valid_json(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        ids = {entry["id"] for entry in data["capabilities"]}
        self.assertEqual(ids, {CAP_HAVOC_EATER, CAP_FATHOM_FLEET_CAPTAIN, CAP_BREECHES_PIRATE_IMPULSE})


# ---------------------------------------------------------------------------
# 1. Havoc Eater — Real CommanderEngine E2E Tests
# ---------------------------------------------------------------------------


class P2Sb05HavocEaterEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _trigger_havoc_etb(self, session: CommanderSession, havoc: CardInstance) -> None:
        eng = session.engine
        batch = []
        eng._dispatch_semantic_event(
            "permanent.enter",
            {"card": havoc.ref, "zone": "battlefield"},
            sources=[havoc],
            trigger_batch=batch,
        )
        self.assertEqual(len(batch), 1, "Expected exactly 1 Havoc Eater ETB trigger")
        enqueue_trigger_batch(eng, batch)
        begin_pending_trigger_batch(eng)
        eng._grant_priority(eng.state.active_player)
        _pass_until_semantic_choice(session)

    def test_etb_goads_one_per_opponent_adds_total_power_and_skips_hexproof(self) -> None:
        session, _ = _build_session(self.db, seed=501)
        eng = session.engine
        havoc = _add_card(eng, HAVOC_EATER_OID, seat="A", by_oid=True)
        b_small = _add_synthetic(eng, "B", "battlefield", name="B Bear", power="2", toughness="2")
        b_big = _add_synthetic(eng, "B", "battlefield", name="B Beast", power="4", toughness="4")
        c_hex = _add_synthetic(eng, "C", "battlefield", name="C Hexproof", power="7", toughness="7", keywords=("Hexproof",))
        d_gob = _add_synthetic(eng, "D", "battlefield", name="D Goblin", power="3", toughness="1")

        self._trigger_havoc_etb(session, havoc)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        legal = _legal_refs(session, "A")
        self.assertIn(b_small.ref, legal)
        self.assertIn(b_big.ref, legal)
        self.assertIn(d_gob.ref, legal)
        self.assertNotIn(c_hex.ref, legal, "Hexproof opponent creature must not be targetable")

        # Negative: picking two creatures controlled by B must fail closed.
        bad_two = session.act("pilot:A", {"action_id": "choose", "cards": [b_small.ref, b_big.ref]})
        self.assertFalse(bad_two.ok)

        # Negative: duplicate ref must fail closed.
        bad_dup = session.act("pilot:A", {"action_id": "choose", "cards": [b_big.ref, b_big.ref]})
        self.assertFalse(bad_dup.ok)

        # Positive: pick b_big (power 4) and d_gob (power 3) -> 7 +1/+1 counters on Havoc Eater.
        b_big_id, d_gob_id, b_small_id, havoc_id = b_big.object_id, d_gob.object_id, b_small.object_id, havoc.object_id
        res = session.act("pilot:A", {"action_id": "choose", "cards": [b_big.ref, d_gob.ref]})
        self.assertTrue(res.ok, res)
        b_big = eng.state.cards[b_big_id]
        d_gob = eng.state.cards[d_gob_id]
        b_small = eng.state.cards[b_small_id]
        havoc = eng.state.cards[havoc_id]
        self.assertEqual([g.player for g in b_big.goaded_by], ["A"])
        self.assertEqual([g.player for g in d_gob.goaded_by], ["A"])
        self.assertEqual(b_small.goaded_by, [])
        self.assertEqual(havoc.counters.get("+1/+1", 0), 7)

    def test_etb_negative_power_clamps_to_zero_and_already_goaded_still_counts(self) -> None:
        session, _ = _build_session(self.db, seed=502)
        eng = session.engine
        havoc = _add_card(eng, HAVOC_EATER_OID, seat="A", by_oid=True)
        b_neg = _add_synthetic(eng, "B", "battlefield", name="Neg Plant", power="-3", toughness="4")
        c_goaded = _add_synthetic(eng, "C", "battlefield", name="Pre Goaded", power="2", toughness="2")
        c_goaded.goaded_by.append(
            GoadDesignation(
                player="A",
                expires_at_turns_begun=eng.state.players["A"].turns_begun + 1,
                created_turn_sequence=eng.state.turn_sequence,
            )
        )

        # Case 1: Only negative-power creature goaded -> clamp total -3 to 0 counters (CR 107.1b).
        self._trigger_havoc_etb(session, havoc)
        res = session.act("pilot:A", {"action_id": "choose", "cards": [b_neg.ref]})
        self.assertTrue(res.ok, res)
        self.assertEqual([g.player for g in b_neg.goaded_by], ["A"])
        self.assertEqual(havoc.counters.get("+1/+1", 0), 0)

        # Case 2: Already goaded by A is still targetable, no duplicate designation, still adds +2 counters.
        _pass_all_priority(session)
        self._trigger_havoc_etb(session, havoc)
        res2 = session.act("pilot:A", {"action_id": "choose", "cards": [c_goaded.ref]})
        self.assertTrue(res2.ok, res2)
        self.assertEqual(len(c_goaded.goaded_by), 1)
        self.assertEqual(havoc.counters.get("+1/+1", 0), 2)

    def test_etb_no_legal_targets_auto_continues_with_zero_counters(self) -> None:
        session, _ = _build_session(self.db, seed=503)
        eng = session.engine
        havoc = _add_card(eng, HAVOC_EATER_OID, seat="A", by_oid=True)
        # No opponent creatures on battlefield
        self._trigger_havoc_etb(session, havoc)
        _pass_all_priority(session)
        self.assertEqual(havoc.counters.get("+1/+1", 0), 0)


# ---------------------------------------------------------------------------
# 2. Fathom Fleet Captain — Real CommanderEngine E2E Tests
# ---------------------------------------------------------------------------


class P2Sb05FathomFleetCaptainEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _attack_with_captain(self, session: CommanderSession, captain: CardInstance) -> None:
        eng = session.engine
        _move_to_phase_step(eng, "combat", "declare_attackers", active="A")
        captain.entered_battlefield_turn_sequence = 0
        res = session.act(
            "pilot:A",
            {
                "action_id": "attack",
                "attackers": {captain.ref: "B"},
            },
        )
        self.assertTrue(res.ok, res)

    def test_intervening_if_no_trigger_alone_or_with_only_pirate_token(self) -> None:
        session, _ = _build_session(self.db, seed=510)
        eng = session.engine
        captain = _add_card(eng, FATHOM_CAPTAIN_OID, seat="A", by_oid=True)
        # Alone -> no trigger
        self._attack_with_captain(session, captain)
        self.assertEqual(len(eng.state.stack), 0, "Alone Fathom Fleet Captain must not trigger")

        # Add a TOKEN Pirate -> still must NOT trigger (Ruling 39165)
        session2, _ = _build_session(self.db, seed=511)
        eng2 = session2.engine
        captain2 = _add_card(eng2, FATHOM_CAPTAIN_OID, seat="A", by_oid=True)
        _add_synthetic(
            eng2,
            "A",
            "battlefield",
            name="Pirate Token",
            type_line="Token Creature — Pirate",
            power="2",
            toughness="2",
            is_token=True,
        )
        self._attack_with_captain(session2, captain2)
        self.assertEqual(len(eng2.state.stack), 0, "Token Pirate must not satisfy intervening-if")

    def test_pay_two_once_creates_2_2_black_pirate_with_menace_and_decline_creates_none(self) -> None:
        # Positive: pay {2} with abundant mana -> spends 2, creates exactly ONE 2/2 black Pirate w/ menace
        session, _ = _build_session(self.db, seed=512)
        eng = session.engine
        captain = _add_card(eng, FATHOM_CAPTAIN_OID, seat="A", by_oid=True)
        _add_synthetic(eng, "A", "battlefield", name="Deckhand", type_line="Creature — Human Pirate", power="1", toughness="1")
        eng.state.players["A"].mana_pool["C"] = 6

        self._attack_with_captain(session, captain)
        self.assertEqual(len(eng.state.stack), 1, "Expected Fathom Fleet Captain attack trigger")
        _pass_until_semantic_choice(session)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        res = session.act("pilot:A", {"action_id": "choose", "pay": True})
        self.assertTrue(res.ok, res)
        _pass_all_priority(session)

        self.assertEqual(eng.state.players["A"].mana_pool["C"], 4, "Should pay {2} exactly once")
        tokens = [
            c
            for c in eng.state.cards.values()
            if c.controller == "A" and c.zone == "battlefield" and c.is_token and c.printed_name == "Pirate"
        ]
        self.assertEqual(len(tokens), 1, "Should create exactly 1 Pirate token per trigger (Ruling 39164)")
        data = eng._effective_card_data(tokens[0])
        self.assertEqual(str(data.get("power")), "2")
        self.assertEqual(str(data.get("toughness")), "2")
        self.assertIn("B", data.get("colors") or ())
        self.assertIn("menace", {str(k).casefold() for k in (data.get("keywords") or ())})

        # Negative: decline -> 0 tokens, 0 mana spent
        session_d, _ = _build_session(self.db, seed=513)
        eng_d = session_d.engine
        captain_d = _add_card(eng_d, FATHOM_CAPTAIN_OID, seat="A", by_oid=True)
        _add_synthetic(eng_d, "A", "battlefield", name="Deckhand", type_line="Creature — Human Pirate")
        eng_d.state.players["A"].mana_pool["C"] = 4
        self._attack_with_captain(session_d, captain_d)
        _pass_until_semantic_choice(session_d)
        res_d = session_d.act("pilot:A", {"action_id": "choose", "pay": False})
        self.assertTrue(res_d.ok, res_d)
        _pass_all_priority(session_d)
        self.assertEqual(eng_d.state.players["A"].mana_pool["C"], 4)
        tokens_d = [c for c in eng_d.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(tokens_d, [])

    def test_intervening_if_lost_before_resolution_skips_payment_and_token(self) -> None:
        session, _ = _build_session(self.db, seed=514)
        eng = session.engine
        captain = _add_card(eng, FATHOM_CAPTAIN_OID, seat="A", by_oid=True)
        mate = _add_synthetic(eng, "A", "battlefield", name="Mate", type_line="Creature — Human Pirate")
        eng.state.players["A"].mana_pool["C"] = 4

        self._attack_with_captain(session, captain)
        self.assertEqual(len(eng.state.stack), 1)
        # Remove the other nontoken Pirate before resolution (Ruling 39165)
        eng.state.players["A"].zones["battlefield"].remove(mate.object_id)
        eng.state.players["A"].zones["graveyard"].append(mate.object_id)
        mate.zone = "graveyard"

        _pass_all_priority(session)
        self.assertEqual(eng.state.players["A"].mana_pool["C"], 4)
        self.assertFalse(any(c.is_token and c.zone == "battlefield" for c in eng.state.cards.values()))


# ---------------------------------------------------------------------------
# 3. Breeches, Brazen Plunderer — Real CommanderEngine E2E Tests
# ---------------------------------------------------------------------------


class P2Sb05BreechesEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_pirate_damage_batch_exiles_once_per_damaged_opponent_and_grants_any_color_play(self) -> None:
        session, _ = _build_session(self.db, seed=520)
        eng = session.engine
        breeches = _add_card(eng, BREECHES_OID, seat="A", by_oid=True)
        pirate2 = _add_synthetic(eng, "A", "battlefield", name="Deckmate", type_line="Creature — Human Pirate", power="2", toughness="2")
        non_pirate = _add_synthetic(eng, "A", "battlefield", name="Bear", type_line="Creature — Bear", power="2", toughness="2")

        b_top = _add_synthetic(eng, "B", "library", name="Blue Bolt", type_line="Instant", mana_cost="{U}", colors=("U",), power=None, toughness=None)
        c_top = _add_synthetic(eng, "C", "library", name="Exiled Island", type_line="Basic Land — Island", mana_cost="", power=None, toughness=None)
        d_top = _add_synthetic(eng, "D", "library", name="Safe Card", type_line="Instant", mana_cost="{G}", colors=("G",), power=None, toughness=None)

        # Batch: 2 Pirates hit B (combat + noncombat!), 1 Pirate hits C, non-Pirate hits D -> trigger ONCE for [B, C]
        resolve_damage_batch(
            eng,
            [
                damage_proposal(eng, proposal_id="p1", actor="A", source_ref=breeches.ref, target="B", amount=3, combat=True, reason="combat"),
                damage_proposal(eng, proposal_id="p2", actor="A", source_ref=pirate2.ref, target="B", amount=1, combat=False, reason="ping"),
                damage_proposal(eng, proposal_id="p3", actor="A", source_ref=pirate2.ref, target="C", amount=2, combat=True, reason="combat"),
                damage_proposal(eng, proposal_id="p4", actor="A", source_ref=non_pirate.ref, target="D", amount=2, combat=True, reason="combat"),
            ],
        )
        begin_pending_trigger_batch(eng)
        eng._grant_priority(eng.state.active_player)
        breeches_items = [it for it in eng.state.stack if it.source_object_id == breeches.object_id]
        self.assertEqual(len(breeches_items), 1, "Batch damage from multiple Pirates must trigger Breeches ONCE")
        self.assertEqual(breeches_items[0].context.get("damaged_opponents"), ["B", "C"])

        _pass_all_priority(session)

        # B and C top cards exiled; D untouched (Ruling 74340)
        self.assertEqual(b_top.zone, "exile")
        self.assertEqual(c_top.zone, "exile")
        self.assertEqual(d_top.zone, "library")

        perm_b = current_temporary_play_permission(eng.state, "A", b_top)
        perm_c = current_temporary_play_permission(eng.state, "A", c_top)
        self.assertIsNotNone(perm_b)
        self.assertIsNotNone(perm_c)
        self.assertIn(BREECHES_EXILE_PLAY_INCARNATION_FIELD, perm_b)
        self.assertTrue(perm_b["allow_land"])
        self.assertTrue(perm_b["allow_spell"])
        self.assertFalse(perm_b["without_mana_cost"])

        # Any-color mana spend context is active for A casting b_top (CR 406.3)
        from quorune.rules.casting.spell_mana_payments import cast_mana_spend_context
        base_ctx = cast_mana_spend_context(eng, "A", b_top, "Instant")
        spend_ctx = opponent_library_exile_spend_context(eng.state, "A", b_top, base_ctx, selected_type_line="Instant")
        self.assertNotEqual(spend_ctx, base_ctx, "Expected any-color mana spend context for Breeches-exiled spell")
        self.assertIn("color", spend_ctx.casefold())

        # Ruling 74337: advance turn -> permission expires
        saved_turn = eng.state.turn_sequence
        eng.state.turn_sequence += 1
        self.assertIsNone(current_temporary_play_permission(eng.state, "A", b_top))
        eng.state.turn_sequence = saved_turn
        self.assertIsNotNone(current_temporary_play_permission(eng.state, "A", b_top))

        # Ruling 74341: owner leaving game revokes permission
        eng.state.players["B"].in_game = False
        self.assertIsNone(current_temporary_play_permission(eng.state, "A", b_top))
        eng.state.players["B"].in_game = True

    def test_noncombat_pirate_damage_triggers_and_empty_library_skips_safely(self) -> None:
        session, _ = _build_session(self.db, seed=521)
        eng = session.engine
        breeches = _add_card(eng, BREECHES_OID, seat="A", by_oid=True)
        # Empty B's library cleanly (moving cards to graveyard to preserve single-zone invariant)
        for oid in list(eng.state.players["B"].zones["library"]):
            eng.state.players["B"].zones["library"].remove(oid)
            eng.state.players["B"].zones["graveyard"].append(oid)
            eng.state.cards[oid].zone = "graveyard"
        c_top = _add_synthetic(eng, "C", "library", name="C Spell", type_line="Sorcery", mana_cost="{B}", colors=("B",), power=None, toughness=None)

        resolve_damage_batch(
            eng,
            [
                damage_proposal(eng, proposal_id="nc1", actor="A", source_ref=breeches.ref, target="B", amount=1, combat=False, reason="ping"),
                damage_proposal(eng, proposal_id="nc2", actor="A", source_ref=breeches.ref, target="C", amount=1, combat=False, reason="ping"),
            ],
        )
        begin_pending_trigger_batch(eng)
        eng._grant_priority(eng.state.active_player)
        self.assertEqual(len([it for it in eng.state.stack if it.source_object_id == breeches.object_id]), 1)
        _pass_all_priority(session)
        self.assertEqual(c_top.zone, "exile")
        self.assertIsNotNone(current_temporary_play_permission(eng.state, "A", c_top))


if __name__ == "__main__":
    unittest.main()
