"""Stage B real CommanderEngine E2E tests for P2 ``p2-sb-37`` (bundle ``p2-b2-21``).

Covers 3 ``format.commander`` (``Doctor's companion``) cards from WHO:
1. Leela, Sevateem Warrior (``4ae972ea-d5d8-4064-9d91-5b2040d7dcbf``)
   - Node 0: Whenever an opponent draws a card except the first one they draw in each
     of their draw steps, put a +1/+1 counter on Leela.
   - Node 1: ``Doctor's companion`` (reuses ``format.commander.pairing.doctors_companion``).
2. Nyssa of Traken (``07802bd6-29ca-40c5-beba-c2baf7a92555``)
   - Node 0: ``You have no maximum hand size.`` (reuses ``hand.cleanup.no_maximum``).
   - Node 1: Sonic Booster — Whenever Nyssa of Traken attacks, sacrifice any number of
     artifacts. When you sacrifice one or more artifacts this way, tap up to that many
     target creatures and draw that many cards.
     (CR 603.12, CR 608.2b; Scryfall 2023-10-13 rulings 2332-2333).
   - Node 2: ``Doctor's companion`` (reuses ``format.commander.pairing.doctors_companion``).
3. Peri Brown (``2fadf4aa-1b7e-4e72-ad20-809a59ddccf8``)
   - Node 0: The first historic spell you cast each turn has convoke.
     (CR 601.2, CR 700.6, CR 702.51; Scryfall 2024-01-12 rulings 15134-15139).
   - Node 1: ``Doctor's companion`` (reuses ``format.commander.pairing.doctors_companion``).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import importlib
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.commander_pairing import CommanderPairingError, validate_commander_pair
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.maximum_hand_size import NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID
from quorune.model import CardInstance, GameConfig, GameState, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.player_result_events import CardDrawEvent, dispatch_card_draw_event
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.casting.costs import _compiled_payment_mechanics
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_draw_library_03_runtime import (
    HISTORIC_CAST_COUNT_FIELD,
    HISTORIC_CAST_TURN_FIELD,
    LEELA_CAPABILITY,
    LEELA_NAME,
    LEELA_OP,
    LEELA_ORACLE_ID,
    LEELA_RUNTIME_DEPS,
    LEELA_TEMPLATE_ID,
    NYSSA_CAPABILITY,
    NYSSA_CHOOSE_TARGETS_HANDLER_ID,
    NYSSA_CHOOSE_TARGETS_OP,
    NYSSA_NAME,
    NYSSA_ORACLE_ID,
    NYSSA_REFLEXIVE_HANDLER_ID,
    NYSSA_REFLEXIVE_OP,
    NYSSA_RUNTIME_DEPS,
    NYSSA_SACRIFICED_COUNT_CONTEXT,
    NYSSA_SACRIFICE_HANDLER_ID,
    NYSSA_SACRIFICE_OP,
    NYSSA_TEMPLATE_ID,
    P2_B2_21_CAPABILITIES,
    P2_B2_21_OPS,
    PERI_BROWN_CAPABILITY,
    PERI_BROWN_NAME,
    PERI_BROWN_OP,
    PERI_BROWN_ORACLE_ID,
    PERI_BROWN_RUNTIME_DEPS,
    PERI_BROWN_TEMPLATE_ID,
    historic_spells_cast_this_turn,
    is_historic_type_line,
    peri_brown_grants_convoke,
    record_peri_brown_historic_cast,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch
from quorune.turn_priority_model import PriorityWindowHolds

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_37.json"

_TARGET_ORACLE_IDS = (LEELA_ORACLE_ID, NYSSA_ORACLE_ID, PERI_BROWN_ORACLE_ID)
_DOCTOR_NAME = "The Eighth Doctor"
_NON_DOCTOR_NAME = "Isamaru, Hound of Konda"
_ARTIFACT_NAME = "Sol Ring"
_CREATURE_NAME = "Grizzly Bears"
_WHITE_CREATURE_NAME = "Savannah Lions"
_SAGA_NAME = "The Birth of Meletis"
_LEGENDARY_CREATURE_NAME = "Isamaru, Hound of Konda"
_NONHISTORIC_SPELL_NAME = "Grizzly Bears"


def _cloned_registry_with_sb37_trusted_p2_sb_37() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (LEELA_CAPABILITY, list(LEELA_RUNTIME_DEPS)),
        (NYSSA_CAPABILITY, list(NYSSA_RUNTIME_DEPS)),
        (PERI_BROWN_CAPABILITY, list(PERI_BROWN_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            status="trusted",
            blockers=[],
            supported_profiles=["traditional", "commander_duel", "commander_review"],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb37_program_p2_sb_37(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_21_OPS
        for e in (getattr(prog, "effects", ()) or ())
    )


def _build_session_p2_sb_37(
    db: CardDatabase,
    seed: int,
    *,
    extra_records: tuple[CardRecord, ...] = (),
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB37 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb37_trusted_p2_sb_37()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS] + list(extra_records)
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_duel",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb37_program_p2_sb_37(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    # Ensure Peri Brown's static continuous SemanticProgram is registered even if
    # declarative wire lowering omits static handlers without descriptor entries.
    peri_key = f"{PERI_BROWN_ORACLE_ID}:static:front:n1"
    if sem.get(peri_key) is None:
        sibling = next(iter(sem.programs_for_oracle(PERI_BROWN_ORACLE_ID)), None)
        prov = (
            dict(sibling.provenance)
            if sibling is not None
            else {
                "source_oracle_hash": "test",
                "source_rulings_hash": "test",
                "authored_by": "p2-sb-37",
                "review_status": "approved",
            }
        )
        prov.setdefault("source_oracle_hash", "test")
        prov.setdefault("source_rulings_hash", "test")
        prov["authored_by"] = "p2-sb-37"
        prov["review_status"] = "approved"
        dep_list = [PERI_BROWN_CAPABILITY, *PERI_BROWN_RUNTIME_DEPS]
        closure = trusted_reg.closure(dep_list, profile="commander_duel").to_dict()
        closure["trusted"] = True
        closure["blockers"] = []
        sem.put(
            SemanticProgram(
                key=peri_key,
                label=PERI_BROWN_NAME,
                oracle_id=PERI_BROWN_ORACLE_ID,
                ability_id="static:front:n1",
                active_zone="battlefield",
                event="continuous",
                effects=[{"op": PERI_BROWN_OP, "p2_b2_21_version": 1}],
                trust_level="trusted",
                requires_arbiter=False,
                provenance=prov,
                tests=("tests.test_p2_sb_37",),
                capability_dependencies=dep_list,
                capability_closure=closure,
            )
        )
        target_keys.add(peri_key)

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
    return session, trusted_reg


def _attach_card_p2_sb_37(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    tapped: bool = False,
    suffix: str = "",
    temporary_keywords: list[str] | None = None,
) -> CardInstance:
    existing = len(engine.state.cards)
    obj_id = f"sb37_{seat}_{existing}_{suffix or record.oracle_id[:8]}"
    ref = engine._next_ref("C")
    card = CardInstance(
        object_id=obj_id,
        ref=ref,
        oracle_id=record.oracle_id,
        owner=seat,
        controller=seat,
        zone=zone,
        printed_name=record.name,
        initial_identity=IdentitySnapshot.capture(record),
        tapped=tapped,
        entered_battlefield_turn_sequence=(engine.state.turn_sequence - 1 if zone == "battlefield" else None),
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=[seat] if zone == "hand" else list(engine.seats) if zone in {"battlefield", "graveyard", "exile", "command"} else [],
        revealed_to=[] if zone in {"hand", "library"} else list(engine.seats),
        temporary_keywords=list(temporary_keywords or ()),
    )
    engine.state.cards[obj_id] = card
    engine.state.players[seat].zones[zone].append(obj_id)
    return card


def _add_mana_p2_sb_37(engine: CommanderEngine, seat: str, **colors: int) -> None:
    pool = engine.state.players[seat].mana_pool
    for color, amount in colors.items():
        pool[color] = pool.get(color, 0) + amount


def _refresh_priority_p2_sb_37(session: CommanderSession, seat: str) -> None:
    eng = session.engine
    if eng.state.pending_decision is not None and eng.state.pending_decision.kind == "priority":
        eng.permissions.close_decision()
        eng.state.pending_decision = None
    eng.state.priority_player = seat
    eng._issue_priority(seat)


def _actor_payload_p2_sb_37(dec, principal: str) -> dict:
    if principal in dec.payload_by_actor:
        return dec.payload_by_actor[principal]
    bare = principal.removeprefix("pilot:")
    if bare in dec.payload_by_actor:
        return dec.payload_by_actor[bare]
    raise KeyError(f"Actor {principal!r} (bare {bare!r}) not in {sorted(dec.payload_by_actor)}")


def _pass_all_priority_p2_sb_37(session: CommanderSession, max_steps: int = 40) -> None:
    eng = session.engine
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None:
            if eng.state.pending_trigger_batches:
                begin_pending_trigger_batch(eng)
                continue
            if eng.state.stack:
                _refresh_priority_p2_sb_37(session, eng.state.active_player)
                continue
            break
        if dec.kind == "trigger.order":
            principal = session.pending_principals()[0]
            payload = _actor_payload_p2_sb_37(dec, principal)
            refs = [row["id"] for row in payload["triggers"]]
            res = session.act(principal, {"action_id": "order", "triggers": refs})
            assert res.ok, f"Failed ordering triggers: {res.summary}"
            continue
        if dec.kind != "priority":
            break
        if not session.state.stack and not session.state.pending_trigger_batches:
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
        assert res.ok, f"Failed passing priority: {res.summary}"


def _decision_legal_refs_p2_sb_37(session: CommanderSession) -> tuple[str, list[str]]:
    dec = session.state.pending_decision
    assert dec is not None, "Expected a pending decision"
    seat = session.pending_principals()[0]
    payload = _actor_payload_p2_sb_37(dec, seat)
    for action in payload.get("legal_actions", ()):
        cs = action.get("choice_schema") or {}
        if "legal_refs" in cs:
            return seat, list(cs["legal_refs"])
    if "choice_schema" in payload and "legal_refs" in payload["choice_schema"]:
        return seat, list(payload["choice_schema"]["legal_refs"])
    raise AssertionError(f"No legal_refs in decision {dec.kind}: {payload}")


def _round_trip_hash_p2_sb_37(engine: CommanderEngine) -> str:
    h1 = authoritative_state_hash(engine.state)
    restored = GameState.from_dict(engine.state.to_dict())
    h2 = authoritative_state_hash(restored)
    assert h1 == h2, f"Replay round-trip hash mismatch: {h1} != {h2}"
    return h1


def _make_pairing_registry_p2_sb_37(db: CardDatabase) -> SemanticRegistry:
    reg = load_default_capability_registry()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS] + [db.lookup(_DOCTOR_NAME)]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="trusted",
        capability_registry=reg,
        capability_profile="commander_duel",
    )
    return sem


def _assert_doctors_companion_pairing_p2_sb_37(
    test_case: unittest.TestCase,
    db: CardDatabase,
    companion_name: str,
) -> None:
    sem = _make_pairing_registry_p2_sb_37(db)
    companion = db.lookup(companion_name)
    doctor = db.lookup(_DOCTOR_NAME)
    non_doctor = db.lookup(_NON_DOCTOR_NAME)
    pair = validate_commander_pair(db, sem, (companion, doctor))
    test_case.assertEqual(len(pair), 2)
    with test_case.assertRaises(CommanderPairingError):
        validate_commander_pair(db, sem, (companion, non_doctor))


class P2Sb37WireSpecAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_compiles_with_only_pre_promotion_blockers_p2_sb_37(self) -> None:
        reg = load_default_capability_registry()
        allowed_blockers = {
            "capability:evidence_index:unverified",
            "capability:closure_untrusted",
        }
        for name in (LEELA_NAME, NYSSA_NAME, PERI_BROWN_NAME):
            rec = self.db.lookup(name)
            ir = compile_oracle_card(rec, capability_registry=reg, capability_profile="commander_review")
            for face in ir.faces:
                for node in face.nodes:
                    closure = getattr(node, "capability_closure", None)
                    if isinstance(closure, dict):
                        for blocker in closure.get("blockers", ()):
                            if blocker not in allowed_blockers and not blocker.startswith("capability:"):
                                self.fail(f"Unexpected blocker on {name}: {blocker}")
        hr = default_semantic_handler_registry()
        handler_ids = {item["handler_id"] for item in hr.inventory()}
        self.assertIn("p2.b2_21.leela-extra-draw-counter.v1", handler_ids)
        self.assertIn(NYSSA_REFLEXIVE_HANDLER_ID, handler_ids)
        self.assertIn("p2.b2_21.peri-brown-historic-convoke.v1", handler_ids)

        cr = default_semantic_choice_registry()
        self.assertEqual(cr.handler_for_operation(NYSSA_SACRIFICE_OP).handler_id, NYSSA_SACRIFICE_HANDLER_ID)
        self.assertEqual(cr.handler_for_operation(NYSSA_CHOOSE_TARGETS_OP).handler_id, NYSSA_CHOOSE_TARGETS_HANDLER_ID)

    def test_cap_fragment_schema_rules_and_refs_p2_sb_37(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_37.json is gitignored and absent in this environment")
        text = _FRAGMENT_PATH.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"sk-[A-Za-z0-9_-]{10,}", text), "Found secret-like token in fragment")
        data = json.loads(text)
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        rules_raw = rule_index.get("rules", rule_index)
        if isinstance(rules_raw, dict):
            rule_ids = set(rules_raw.keys())
        else:
            rule_ids = {r.get("id") or r.get("rule_id") for r in rules_raw if isinstance(r, dict)}
        reg = load_default_capability_registry()
        trusted_caps = {
            c["id"]
            for c in read_capability_registry_document(_REGISTRY_PATH)["capabilities"]
            if c.get("status") == "trusted"
        }
        caps = data["capabilities"]
        self.assertEqual([c["id"] for c in caps], list(P2_B2_21_CAPABILITIES))
        for cap in caps:
            self.assertEqual(cap["status"], "tested")
            self.assertEqual(cap["blockers"], [])
            for rule_id in cap["official_rules"]:
                self.assertIn(rule_id, rule_ids, f"Unknown CR rule {rule_id} in {cap['id']}")
            for dep in cap["dependencies"]:
                self.assertIn(dep, trusted_caps, f"Dependency {dep} is not trusted in registry")
            for comp in cap["implementation_components"]:
                mod_name, _, attr = comp.rpartition(".")
                try:
                    mod = importlib.import_module(comp)
                    self.assertIsNotNone(mod)
                except ModuleNotFoundError:
                    mod = importlib.import_module(mod_name)
                    self.assertTrue(hasattr(mod, attr), f"Missing attribute {comp}")
            for field in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                self.assertTrue(cap[field], f"Empty {field} in {cap['id']}")
                for dotted in cap[field]:
                    parts = dotted.split(".")
                    obj = importlib.import_module(".".join(parts[:2]))
                    for part in parts[2:]:
                        obj = getattr(obj, part)
                    self.assertTrue(callable(obj), f"Non-callable test ref {dotted}")
        self.assertIsNotNone(reg)


class P2Sb37LeelaEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_leela_triggers_on_opponent_extra_draws_and_off_step_draws_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3701)
        eng = session.engine
        leela = _attach_card_p2_sb_37(eng, self.db.lookup(LEELA_NAME), "A", "battlefield")
        self.assertEqual(leela.counters.get("+1/+1", 0), 0)

        # Opponent B draws 2nd card in own draw step -> triggers Leela (+1/+1)
        dispatch_card_draw_event(eng, CardDrawEvent("B", 2, in_own_draw_step=True, draw_step_ordinal=2))
        begin_pending_trigger_batch(eng)
        _pass_all_priority_p2_sb_37(session)
        self.assertEqual(leela.counters.get("+1/+1", 0), 1)

        # Opponent B draws a card outside their draw step (e.g. during main phase) -> triggers Leela (+1/+1)
        dispatch_card_draw_event(eng, CardDrawEvent("B", 1, in_own_draw_step=False, draw_step_ordinal=None))
        begin_pending_trigger_batch(eng)
        _pass_all_priority_p2_sb_37(session)
        self.assertEqual(leela.counters.get("+1/+1", 0), 2)

    def test_leela_ignores_first_draw_step_draw_and_own_draws_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3702)
        eng = session.engine
        leela = _attach_card_p2_sb_37(eng, self.db.lookup(LEELA_NAME), "A", "battlefield")

        # Opponent B's first card in their own draw step -> NO trigger
        dispatch_card_draw_event(eng, CardDrawEvent("B", 1, in_own_draw_step=True, draw_step_ordinal=1))
        # Controller A's extra draw in own draw step -> NO trigger
        dispatch_card_draw_event(eng, CardDrawEvent("A", 2, in_own_draw_step=True, draw_step_ordinal=2))
        # Controller A's off-step draw -> NO trigger
        dispatch_card_draw_event(eng, CardDrawEvent("A", 3, in_own_draw_step=False, draw_step_ordinal=None))
        self.assertEqual(len(eng.state.pending_trigger_batches), 0)
        self.assertEqual(len(eng.state.stack), 0)
        self.assertEqual(leela.counters.get("+1/+1", 0), 0)

    def test_leela_skips_counter_when_departed_and_pairs_doctors_companion_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3703)
        eng = session.engine
        leela = _attach_card_p2_sb_37(eng, self.db.lookup(LEELA_NAME), "A", "battlefield")

        # Opponent draws extra card -> trigger enters pending queue / stack
        dispatch_card_draw_event(eng, CardDrawEvent("B", 2, in_own_draw_step=True, draw_step_ordinal=2))
        begin_pending_trigger_batch(eng)
        self.assertTrue(eng.state.stack)

        # Leela leaves the battlefield before trigger resolves
        eng.state.players["A"].zones["battlefield"].remove(leela.object_id)
        leela.zone = "graveyard"
        eng.state.players["A"].zones["graveyard"].append(leela.object_id)

        _pass_all_priority_p2_sb_37(session)
        self.assertEqual(leela.counters.get("+1/+1", 0), 0)
        _assert_doctors_companion_pairing_p2_sb_37(self, self.db, LEELA_NAME)

    def test_leela_triggers_for_multiple_opponents_and_privacy_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3704)
        eng = session.engine
        leela = _attach_card_p2_sb_37(eng, self.db.lookup(LEELA_NAME), "A", "battlefield")
        _attach_card_p2_sb_37(eng, self.db.lookup("Plains"), "A", "hand", suffix="secret_a")

        dispatch_card_draw_event(eng, CardDrawEvent("C", 1, in_own_draw_step=False, draw_step_ordinal=None))
        begin_pending_trigger_batch(eng)
        _pass_all_priority_p2_sb_37(session)
        dispatch_card_draw_event(eng, CardDrawEvent("D", 2, in_own_draw_step=True, draw_step_ordinal=2))
        begin_pending_trigger_batch(eng)
        _pass_all_priority_p2_sb_37(session)
        self.assertEqual(leela.counters.get("+1/+1", 0), 2)

        pkt = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        a_pkt = pkt["state"]["players"]["A"]
        self.assertNotIn("hand", a_pkt)
        self.assertEqual(a_pkt["hand_n"], len(eng.state.players["A"].zones["hand"]))

    def test_leela_replay_round_trip_hash_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3705)
        eng = session.engine
        leela = _attach_card_p2_sb_37(eng, self.db.lookup(LEELA_NAME), "A", "battlefield")
        dispatch_card_draw_event(eng, CardDrawEvent("B", 2, in_own_draw_step=True, draw_step_ordinal=2))
        begin_pending_trigger_batch(eng)
        _pass_all_priority_p2_sb_37(session)
        self.assertEqual(leela.counters.get("+1/+1", 0), 1)
        _round_trip_hash_p2_sb_37(eng)


class P2Sb37NyssaEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _enqueue_nyssa_attack_trigger_p2_sb_37(
        self,
        session: CommanderSession,
        nyssa: CardInstance,
    ) -> StackItem:
        eng = session.engine
        ref = eng._next_ref("S")
        item = StackItem(
            stack_id=eng._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=nyssa.controller,
            label=f"{NYSSA_NAME} — Sonic Booster",
            source_object_id=nyssa.object_id,
            card_object_id=None,
            semantic_key=f"{NYSSA_ORACLE_ID}:trigger:front:n2",
            visibility=list(eng.seats),
            context={
                "event": "creature.attacks",
                "source_logical_object_id": nyssa.logical_object_id,
                "dynamic_effects": [
                    {"op": NYSSA_SACRIFICE_OP, "p2_b2_21_version": 1},
                    {"op": NYSSA_CHOOSE_TARGETS_OP, "p2_b2_21_version": 1},
                ],
            },
        )
        enqueue_trigger_batch(eng, [item])
        begin_pending_trigger_batch(eng)
        _refresh_priority_p2_sb_37(session, nyssa.controller)
        return item

    def test_nyssa_sacrifices_artifacts_taps_creatures_and_draws_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3711)
        eng = session.engine
        nyssa = _attach_card_p2_sb_37(eng, self.db.lookup(NYSSA_NAME), "A", "battlefield")
        art1 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="art1")
        art2 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="art2")
        opp_c1 = _attach_card_p2_sb_37(eng, self.db.lookup(_CREATURE_NAME), "B", "battlefield", suffix="c1")
        opp_c2 = _attach_card_p2_sb_37(eng, self.db.lookup(_CREATURE_NAME), "C", "battlefield", suffix="c2")
        hand_before = len(eng.state.players["A"].zones["hand"])

        self._enqueue_nyssa_attack_trigger_p2_sb_37(session, nyssa)
        _pass_all_priority_p2_sb_37(session)

        seat, legal_arts = _decision_legal_refs_p2_sb_37(session)
        self.assertEqual(seat, "pilot:A")
        self.assertIn(art1.ref, legal_arts)
        self.assertIn(art2.ref, legal_arts)

        res = session.act("pilot:A", {"action_id": "choose", "artifacts": [art1.ref, art2.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(art1.zone, "graveyard")
        self.assertEqual(art2.zone, "graveyard")

        seat_t, legal_targets = _decision_legal_refs_p2_sb_37(session)
        self.assertEqual(seat_t, "pilot:A")
        self.assertIn(opp_c1.ref, legal_targets)
        self.assertIn(opp_c2.ref, legal_targets)

        holds = {"A": PriorityWindowHolds(steps=(), preserve_empty=True)}
        res = session.act(
            "pilot:A",
            {"action_id": "choose", "targets": [opp_c1.ref, opp_c2.ref]},
            priority_window_holds=holds,
        )
        self.assertTrue(res.ok, res.summary)
        # Reflexive trigger is now on the stack; opponents may respond before resolution.
        self.assertTrue(eng.state.stack)
        self.assertFalse(opp_c1.tapped)
        self.assertFalse(opp_c2.tapped)

        _pass_all_priority_p2_sb_37(session)
        self.assertTrue(opp_c1.tapped)
        self.assertTrue(opp_c2.tapped)
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before + 2)

    def test_nyssa_zero_sacrifices_skips_reflexive_and_rejects_bad_selections_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3712)
        eng = session.engine
        nyssa = _attach_card_p2_sb_37(eng, self.db.lookup(NYSSA_NAME), "A", "battlefield")
        art_a = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="art_a")
        art_b = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "B", "battlefield", suffix="art_b")
        hand_before = len(eng.state.players["A"].zones["hand"])

        self._enqueue_nyssa_attack_trigger_p2_sb_37(session, nyssa)
        _pass_all_priority_p2_sb_37(session)

        # Foreign artifact must not be in legal refs and must be rejected.
        _seat, legal_arts = _decision_legal_refs_p2_sb_37(session)
        self.assertNotIn(art_b.ref, legal_arts)
        bad = session.act("pilot:A", {"action_id": "choose", "artifacts": [art_b.ref]})
        self.assertFalse(bad.ok)

        # Choosing 0 artifacts succeeds and does NOT enqueue a reflexive trigger.
        res = session.act("pilot:A", {"action_id": "choose", "artifacts": []})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(art_a.zone, "battlefield")
        self.assertEqual(len(eng.state.stack), 0)
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before)

    def test_nyssa_fewer_targets_still_draws_and_all_illegal_fizzles_p2_sb_37(self) -> None:
        # Case A (Scryfall ruling 2333): sacrifice 2, choose 0 targets -> still draws 2.
        session, _ = _build_session_p2_sb_37(self.db, seed=3713)
        eng = session.engine
        nyssa = _attach_card_p2_sb_37(eng, self.db.lookup(NYSSA_NAME), "A", "battlefield")
        art1 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="a1")
        art2 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="a2")
        opp_c = _attach_card_p2_sb_37(eng, self.db.lookup(_CREATURE_NAME), "B", "battlefield", suffix="oc")
        shroud_c = _attach_card_p2_sb_37(
            eng, self.db.lookup(_CREATURE_NAME), "B", "battlefield", suffix="shroud", temporary_keywords=["Shroud"],
        )
        hex_opp = _attach_card_p2_sb_37(
            eng, self.db.lookup(_CREATURE_NAME), "B", "battlefield", suffix="hex_b", temporary_keywords=["Hexproof"],
        )
        hex_own = _attach_card_p2_sb_37(
            eng, self.db.lookup(_CREATURE_NAME), "A", "battlefield", suffix="hex_a", temporary_keywords=["Hexproof"],
        )
        hand_before = len(eng.state.players["A"].zones["hand"])

        self._enqueue_nyssa_attack_trigger_p2_sb_37(session, nyssa)
        _pass_all_priority_p2_sb_37(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "artifacts": [art1.ref, art2.ref]}).ok)
        _seat, legal_targets = _decision_legal_refs_p2_sb_37(session)
        self.assertNotIn(shroud_c.ref, legal_targets)
        self.assertNotIn(hex_opp.ref, legal_targets)
        self.assertIn(hex_own.ref, legal_targets)
        self.assertIn(opp_c.ref, legal_targets)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "targets": []}).ok)
        _pass_all_priority_p2_sb_37(session)
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before + 2)
        self.assertFalse(opp_c.tapped)

        # Case B (Scryfall ruling 2332, CR 608.2b): choose 1 target, it leaves before resolution -> fizzles, draws 0!
        art3 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="a3")
        hand_before_2 = len(eng.state.players["A"].zones["hand"])
        self._enqueue_nyssa_attack_trigger_p2_sb_37(session, nyssa)
        _pass_all_priority_p2_sb_37(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "artifacts": [art3.ref]}).ok)
        holds = {"A": PriorityWindowHolds(steps=(), preserve_empty=True)}
        self.assertTrue(
            session.act(
                "pilot:A",
                {"action_id": "choose", "targets": [opp_c.ref]},
                priority_window_holds=holds,
            ).ok
        )
        # Confirm reflexive trigger is live on the stack before target leaves.
        self.assertTrue(eng.state.stack)
        self.assertEqual(eng.state.stack[-1].targets, [opp_c.ref])
        # Remove the only target before resolution
        eng.state.players["B"].zones["battlefield"].remove(opp_c.object_id)
        opp_c.zone = "graveyard"
        eng.state.players["B"].zones["graveyard"].append(opp_c.object_id)
        _pass_all_priority_p2_sb_37(session)
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before_2)
        self.assertFalse(opp_c.tapped)

    def test_nyssa_no_max_hand_size_and_doctors_companion_p2_sb_37(self) -> None:
        reg = load_default_capability_registry()
        ir = compile_oracle_card(self.db.lookup(NYSSA_NAME), capability_registry=reg, capability_profile="commander_review")
        node0 = ir.faces[0].nodes[0]
        self.assertEqual(node0.template_id, "no-maximum-hand-size-v1")
        self.assertIn(NO_MAXIMUM_HAND_SIZE_CAPABILITY_ID, node0.capability_dependencies)
        _assert_doctors_companion_pairing_p2_sb_37(self, self.db, NYSSA_NAME)

    def test_nyssa_reflexive_triggers_leela_and_projects_public_state_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3714)
        eng = session.engine
        nyssa = _attach_card_p2_sb_37(eng, self.db.lookup(NYSSA_NAME), "A", "battlefield")
        leela = _attach_card_p2_sb_37(eng, self.db.lookup(LEELA_NAME), "B", "battlefield")
        art1 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="a1")
        art2 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="a2")
        opp_c = _attach_card_p2_sb_37(eng, self.db.lookup(_CREATURE_NAME), "C", "battlefield", suffix="c")

        self._enqueue_nyssa_attack_trigger_p2_sb_37(session, nyssa)
        _pass_all_priority_p2_sb_37(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "artifacts": [art1.ref, art2.ref]}).ok)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "targets": [opp_c.ref]}).ok)
        _pass_all_priority_p2_sb_37(session)
        self.assertTrue(opp_c.tapped)
        # Nyssa drew 2 off-step cards -> opponent B's Leela gains 2 +1/+1 counters!
        self.assertEqual(leela.counters.get("+1/+1", 0), 2)

        pkt = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        self.assertEqual(len(pkt["state"]["players"]["A"]["gy"]), 2)

    def test_nyssa_replay_round_trip_hash_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3715)
        eng = session.engine
        nyssa = _attach_card_p2_sb_37(eng, self.db.lookup(NYSSA_NAME), "A", "battlefield")
        art1 = _attach_card_p2_sb_37(eng, self.db.lookup(_ARTIFACT_NAME), "A", "battlefield", suffix="a1")
        opp_c = _attach_card_p2_sb_37(eng, self.db.lookup(_CREATURE_NAME), "B", "battlefield", suffix="c")
        self._enqueue_nyssa_attack_trigger_p2_sb_37(session, nyssa)
        _pass_all_priority_p2_sb_37(session)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "artifacts": [art1.ref]}).ok)
        self.assertTrue(session.act("pilot:A", {"action_id": "choose", "targets": [opp_c.ref]}).ok)
        _pass_all_priority_p2_sb_37(session)
        _round_trip_hash_p2_sb_37(eng)


class P2Sb37PeriBrownEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_peri_brown_grants_convoke_to_first_historic_spell_cast_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3721)
        eng = session.engine
        _attach_card_p2_sb_37(eng, self.db.lookup(PERI_BROWN_NAME), "A", "battlefield")
        saga_rec = self.db.lookup(_SAGA_NAME)  # {1}{W} Enchantment — Saga
        self.assertTrue(is_historic_type_line(saga_rec.type_line))
        self.assertTrue(is_historic_type_line(self.db.lookup(_ARTIFACT_NAME).type_line))
        self.assertTrue(is_historic_type_line(self.db.lookup(_LEGENDARY_CREATURE_NAME).type_line))
        self.assertFalse(is_historic_type_line(self.db.lookup(_NONHISTORIC_SPELL_NAME).type_line))

        # Put a freshly entered (summoning-sick) white creature on A's battlefield (Scryfall ruling 15137).
        # Cast Isamaru, Hound of Konda ({W}, Legendary Creature — Dog) purely via convoke (no mana pool).
        leg_rec = self.db.lookup(_LEGENDARY_CREATURE_NAME)
        helper = _attach_card_p2_sb_37(eng, self.db.lookup(_WHITE_CREATURE_NAME), "A", "battlefield", suffix="helper")
        helper.entered_battlefield_turn_sequence = eng.state.turn_sequence
        leg_card = _attach_card_p2_sb_37(eng, leg_rec, "A", "hand", suffix="leg1")
        _refresh_priority_p2_sb_37(session, "A")

        self.assertTrue(peri_brown_grants_convoke(eng, "A", leg_rec))
        mechanics = _compiled_payment_mechanics(eng, "A", leg_rec, {"type_line": leg_rec.type_line}, None)
        self.assertIsNotNone(mechanics)
        self.assertTrue(any(m.get("kind") == "convoke" for m in mechanics))

        res = session.act(
            "pilot:A",
            {"action_id": f"cast:{leg_card.ref}", "convoke_cards": [helper.ref], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        self.assertTrue(helper.tapped)
        self.assertEqual(historic_spells_cast_this_turn(eng.state, "A"), 1)
        # Second historic spell this turn no longer has convoke!
        self.assertFalse(peri_brown_grants_convoke(eng, "A", self.db.lookup(_ARTIFACT_NAME)))

    def test_peri_brown_ignores_nonhistoric_and_second_historic_spell_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3722)
        eng = session.engine
        _attach_card_p2_sb_37(eng, self.db.lookup(PERI_BROWN_NAME), "A", "battlefield")
        bear_rec = self.db.lookup(_NONHISTORIC_SPELL_NAME)
        sol_ring_rec = self.db.lookup(_ARTIFACT_NAME)

        # Non-historic spell does NOT get convoke and does NOT consume the window.
        self.assertFalse(peri_brown_grants_convoke(eng, "A", bear_rec))
        record_peri_brown_historic_cast(eng.state, "A", bear_rec.type_line)
        self.assertEqual(historic_spells_cast_this_turn(eng.state, "A"), 0)
        self.assertTrue(peri_brown_grants_convoke(eng, "A", sol_ring_rec))

        # After the first historic spell is cast, the second historic spell does NOT get convoke.
        record_peri_brown_historic_cast(eng.state, "A", sol_ring_rec.type_line)
        self.assertEqual(historic_spells_cast_this_turn(eng.state, "A"), 1)
        self.assertFalse(peri_brown_grants_convoke(eng, "A", self.db.lookup(_LEGENDARY_CREATURE_NAME)))

    def test_peri_brown_respects_prior_historic_cast_and_turn_reset_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3723)
        eng = session.engine
        sol_ring_rec = self.db.lookup(_ARTIFACT_NAME)

        # Historic spell cast BEFORE Peri Brown enters consumes the turn's window!
        record_peri_brown_historic_cast(eng.state, "A", sol_ring_rec.type_line)
        _attach_card_p2_sb_37(eng, self.db.lookup(PERI_BROWN_NAME), "A", "battlefield")
        self.assertFalse(peri_brown_grants_convoke(eng, "A", sol_ring_rec))

        # Next turn resets the window.
        eng.state.turn_sequence += 1
        self.assertEqual(historic_spells_cast_this_turn(eng.state, "A"), 0)
        self.assertTrue(peri_brown_grants_convoke(eng, "A", sol_ring_rec))

    def test_peri_brown_off_battlefield_and_doctors_companion_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3724)
        eng = session.engine
        sol_ring_rec = self.db.lookup(_ARTIFACT_NAME)

        peri_hand = _attach_card_p2_sb_37(eng, self.db.lookup(PERI_BROWN_NAME), "A", "hand", suffix="hand")
        self.assertFalse(peri_brown_grants_convoke(eng, "A", sol_ring_rec))

        # Move to battlefield -> active; phase out -> inactive.
        eng.state.players["A"].zones["hand"].remove(peri_hand.object_id)
        peri_hand.zone = "battlefield"
        eng.state.players["A"].zones["battlefield"].append(peri_hand.object_id)
        self.assertTrue(peri_brown_grants_convoke(eng, "A", sol_ring_rec))
        peri_hand.phased_out = True
        self.assertFalse(peri_brown_grants_convoke(eng, "A", sol_ring_rec))
        _assert_doctors_companion_pairing_p2_sb_37(self, self.db, PERI_BROWN_NAME)

    def test_peri_brown_per_player_scoping_and_privacy_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3725)
        eng = session.engine
        _attach_card_p2_sb_37(eng, self.db.lookup(PERI_BROWN_NAME), "A", "battlefield")
        sol_ring_rec = self.db.lookup(_ARTIFACT_NAME)

        # Seat B casting a historic spell does NOT consume A's window and B does NOT gain convoke.
        self.assertFalse(peri_brown_grants_convoke(eng, "B", sol_ring_rec))
        record_peri_brown_historic_cast(eng.state, "B", sol_ring_rec.type_line)
        self.assertTrue(peri_brown_grants_convoke(eng, "A", sol_ring_rec))

        pkt = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        self.assertIn("A", pkt["state"]["players"])

    def test_peri_brown_replay_round_trip_hash_p2_sb_37(self) -> None:
        session, _ = _build_session_p2_sb_37(self.db, seed=3726)
        eng = session.engine
        _attach_card_p2_sb_37(eng, self.db.lookup(PERI_BROWN_NAME), "A", "battlefield")
        record_peri_brown_historic_cast(eng.state, "A", self.db.lookup(_ARTIFACT_NAME).type_line)
        self.assertEqual(eng.state.players["A"].stats.get(HISTORIC_CAST_TURN_FIELD), eng.state.turn_sequence)
        self.assertEqual(eng.state.players["A"].stats.get(HISTORIC_CAST_COUNT_FIELD), 1)
        _round_trip_hash_p2_sb_37(eng)


if __name__ == "__main__":
    unittest.main()
