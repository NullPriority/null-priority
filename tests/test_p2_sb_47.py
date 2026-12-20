"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-32`` (``p2-sb-47``).

Cards covered (``continuous.control``):
1. Vault 87: Forced Evolution (``1eb22223-edd4-42bf-a127-e16191cbd1c1``, PIP)
   - I: Gain control of target non-Mutant creature for as long as you control this Saga.
     Ruling 9704: control effect won't end if target later becomes a Mutant.
     Ruling 9705: if Vault 87 leaves battlefield before I resolves, no control change.
   - II: Put a +1/+1 counter on target creature you control. It becomes a Mutant in
     addition to its other types (Layer 4, ``ZONE_OBJECT``).
   - III: Draw cards equal to the greatest power among Mutants you control (Ruling 9706).
2. Connive // Concoct (``6e07e7ae-1bb7-4831-adb9-a5e71b7d79e3``, GRN)
   - Connive: Gain control of target creature with power 2 or less (indefinite
     ``zone_object`` duration; Ruling 34795: doesn't wear off or expire when power grows).
   - Concoct: Surveil 3, then return a creature card from your graveyard to the
     battlefield (Ruling 34794: may return a creature just surveilled; Ruling 34796:
     no priority window between surveil and reanimation; no finality counter).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.control_effects import change_control
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_b2_32_runtime import (
    CONCOCT_CAPABILITY,
    CONCOCT_FACE_NAME,
    CONCOCT_REANIMATE_HANDLER_ID,
    CONCOCT_REANIMATE_OP,
    CONCOCT_RUNTIME_DEPS,
    CONCOCT_TEMPLATE_ID,
    CONNIVE_CONCOCT_NAME,
    CONNIVE_CONCOCT_ORACLE_ID,
    CONNIVE_FACE_NAME,
    P2_B2_32_CAPABILITIES,
    P2_B2_32_OPS,
    VAULT_87_CH2_CAPABILITY,
    VAULT_87_CH2_HANDLER_ID,
    VAULT_87_CH2_OP,
    VAULT_87_CH2_RUNTIME_DEPS,
    VAULT_87_CH2_TEMPLATE_ID,
    VAULT_87_NAME,
    VAULT_87_ORACLE_ID,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_47.json"
_TARGET_ORACLE_IDS = (VAULT_87_ORACLE_ID, CONNIVE_CONCOCT_ORACLE_ID)


def _cloned_registry_with_sb47_trusted_p2_sb_47() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (VAULT_87_CH2_CAPABILITY, list(VAULT_87_CH2_RUNTIME_DEPS)),
        (CONCOCT_CAPABILITY, list(CONCOCT_RUNTIME_DEPS)),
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


def _build_session_p2_sb_47(
    db: CardDatabase,
    seed: int = 4701,
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB47 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb47_trusted_p2_sb_47()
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
            closure = dict(prog.capability_closure or {})
            closure["trusted"] = True
            closure["blockers"] = []
            sem.put(
                replace(
                    prog,
                    trust_level="trusted",
                    requires_arbiter=False,
                    capability_closure=closure,
                )
            )
            target_keys.add(prog.key)

    engine = CommanderEngine.create(
        db,
        decks,
        first_player="A",
        config=GameConfig(seed=seed),
        semantics=sem,
    )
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


def _attach_card_p2_sb_47(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    top_of_library: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb47_seq"):
        engine._p2_sb47_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb47_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb47obj{engine._p2_sb47_seq:08d}"  # type: ignore[attr-defined]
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
    if top_of_library and zone == "library":
        engine.state.players[seat].zones["library"].append(object_id)
    else:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card_p2_sb_47(
    engine: CommanderEngine,
    name: str,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    top_of_library: bool = False,
) -> CardInstance:
    return _attach_card_p2_sb_47(
        engine,
        engine.card_db.lookup(name),
        seat,
        zone,
        ref=ref,
        top_of_library=top_of_library,
    )


def _grant_mana_p2_sb_47(engine: CommanderEngine, seat: str, mana: dict[str, int]) -> None:
    pool = engine.state.players[seat].mana_pool
    for color, amount in mana.items():
        pool[color] = pool.get(color, 0) + amount


def _refresh_priority_p2_sb_47(session: CommanderSession, seat: str) -> None:
    session.engine.state.pending_decision = None
    session.engine._issue_priority(seat)


def _pass_priority_until_non_priority_or_empty_p2_sb_47(
    session: CommanderSession,
    max_steps: int = 40,
) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None
            or engine.state.pending_decision.kind == "priority"
        ):
            if (
                engine.state.pending_decision is not None
                and engine.state.pending_decision.kind == "priority"
            ):
                engine.permissions.close_decision()
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is None:
                engine._grant_priority(engine.state.active_player)
                if (
                    engine.state.pending_decision is None
                    and not engine.state.pending_trigger_batches
                ):
                    engine._issue_priority(engine.state.active_player)
            continue
        dec = session.state.pending_decision
        if dec is None:
            if not session.state.stack:
                if not engine.state.pending_trigger_batches:
                    break
                continue
            _refresh_priority_p2_sb_47(session, session.state.active_player)
            dec = session.state.pending_decision
            if dec is None:
                break
        if dec.kind != "priority":
            break
        if not session.state.stack:
            if not engine.state.pending_trigger_batches:
                break
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            if engine.state.pending_decision is None:
                break
            continue
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            break


def _choice_legal_refs_p2_sb_47(session: CommanderSession, seat: str) -> list[str]:
    dec = session.state.pending_decision
    assert dec is not None
    payload = dec.payload_by_actor[seat]
    return list(payload["legal_actions"][0]["choice_schema"]["legal_refs"])


def _add_lore_and_dispatch_p2_sb_47(engine: CommanderEngine, saga: CardInstance, target_lore: int) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

    prev = saga.counters.get("lore", 0)
    saga.counters["lore"] = target_lore
    batch: list = []
    dispatch_saga_chapters(engine, saga, previous_lore=prev, trigger_batch=batch)
    if batch:
        enqueue_trigger_batch(engine, batch)
        if (
            engine.state.pending_decision is not None
            and engine.state.pending_decision.kind == "priority"
        ):
            engine.permissions.close_decision()
        begin_pending_trigger_batch(engine)
    if engine.state.pending_decision is None:
        engine._grant_priority(engine.state.active_player)
        if engine.state.pending_decision is None:
            engine._issue_priority(engine.state.active_player)


def _split_offer_p2_sb_47(session: CommanderSession, seat: str, card_ref: str, face: str) -> dict:
    pkt = session.packet(f"pilot:{seat}", full=True)
    actions = pkt["decision"]["ctx"]["legal"]["actions"]
    return next(a for a in actions if a.get("card") == card_ref and a.get("face") == face)


class P2Sb47ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_handlers_choices_and_compile_p2_sb_47(self) -> None:
        handlers = discover_p2_face_handlers()
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_specs.p2_b2_32:p2-b2-32-vault-87-forced-evolution", sources)
        self.assertIn("p2_wire_specs.p2_b2_32:p2-b2-32-connive-concoct-concoct", sources)

        vault_prog = compile_oracle_card(self.db.by_oracle_id(VAULT_87_ORACLE_ID))
        ch2 = vault_prog.faces[0].nodes[1]
        self.assertEqual(ch2.event, "saga.chapter.2")
        self.assertEqual(ch2.template_id, VAULT_87_CH2_TEMPLATE_ID)
        self.assertEqual(ch2.effects[0]["op"], VAULT_87_CH2_OP)
        self.assertTrue(ch2.lowerable)

        cc_prog = compile_oracle_card(self.db.by_oracle_id(CONNIVE_CONCOCT_ORACLE_ID))
        by_face = {f.face_name: f for f in cc_prog.faces}
        connive_node = by_face[CONNIVE_FACE_NAME].nodes[0]
        self.assertEqual(connive_node.effects[0]["op"], "gain_control")
        self.assertEqual(connive_node.effects[0]["duration"], "zone_object")

        concoct_node = by_face[CONCOCT_FACE_NAME].nodes[0]
        self.assertEqual(concoct_node.template_id, CONCOCT_TEMPLATE_ID)
        self.assertEqual([e["op"] for e in concoct_node.effects], ["surveil", CONCOCT_REANIMATE_OP])
        self.assertTrue(concoct_node.lowerable)

        choices = default_semantic_choice_registry()
        self.assertEqual(choices.handler_for_operation(VAULT_87_CH2_OP).handler_id, VAULT_87_CH2_HANDLER_ID)
        self.assertEqual(choices.handler_for_operation(CONCOCT_REANIMATE_OP).handler_id, CONCOCT_REANIMATE_HANDLER_ID)
        self.assertEqual(P2_B2_32_OPS, frozenset({VAULT_87_CH2_OP, CONCOCT_REANIMATE_OP}))

    def test_cap_fragment_rules_and_hygiene_p2_sb_47(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_47.json is gitignored and absent in this checkout")
        raw_text = _FRAGMENT_PATH.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"sk-[A-Za-z0-9_-]{10,}", raw_text))
        frag = json.loads(raw_text)
        self.assertEqual(frag["bundle"], "p2-sb-47")
        self.assertEqual(frag["base_bundle"], "p2-b2-32")

        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rules = {r["rule_id"] for r in rule_index["rules"]}
        default_reg = load_default_capability_registry()

        cap_ids = {c["id"] for c in frag["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_32_CAPABILITIES))
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for rule_id in cap["official_rules"]:
                self.assertIn(rule_id, known_rules, f"Unknown CR rule {rule_id}")
            for dep in cap["dependencies"]:
                self.assertIsNotNone(default_reg.capability(dep), f"Unknown dependency {dep}")


class P2Sb47Vault87Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_full_saga_ch1_ch2_ch3_and_rulings_9704_9706_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4711)
        eng = session.engine

        b_bear = _add_card_p2_sb_47(eng, "Grizzly Bears", "B", "battlefield")
        vault = _add_card_p2_sb_47(eng, VAULT_87_NAME, "A", "hand")
        _grant_mana_p2_sb_47(eng, "A", {"C": 3, "G": 1, "U": 1})
        _refresh_priority_p2_sb_47(session, "A")

        res = session.act("pilot:A", {"action_id": f"cast:{vault.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)

        # Chapter I triggers on entry and asks A to choose target non-Mutant creature
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.target")
        self.assertEqual(session.pending_principals(), ["pilot:A"])

        res = session.act("pilot:A", {"action_id": "choose", "targets": [b_bear.ref]})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        self.assertEqual(eng.state.cards[b_bear.object_id].controller, "A")

        # Chapter II: +1/+1 counter and Mutant subtype in addition to Bear
        _add_lore_and_dispatch_p2_sb_47(eng, eng.state.cards[vault.object_id], 2)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertIn(b_bear.ref, _choice_legal_refs_p2_sb_47(session, "A"))
        res = session.act("pilot:A", {"action_id": "choose", "cards": [b_bear.ref]})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)

        bear_now = eng.state.cards[b_bear.object_id]
        # Ruling 9704: becoming a Mutant does NOT end chapter I's control effect
        self.assertEqual(bear_now.controller, "A")
        self.assertEqual(bear_now.counters.get("+1/+1", 0), 1)
        _, subtypes, _ = eng._effective_type_parts(bear_now)
        self.assertIn("bear", subtypes)
        self.assertIn("mutant", subtypes)
        self.assertEqual(eng._numeric_stat(bear_now.object_id, "power"), 3)

        # Chapter III: draw cards equal to greatest power among Mutants you control (3!)
        hand_before = len(eng.state.players["A"].zones["hand"])
        _add_lore_and_dispatch_p2_sb_47(eng, eng.state.cards[vault.object_id], 3)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        self.assertEqual(len(eng.state.players["A"].zones["hand"]), hand_before + 3)

        # Vault 87 sacrificed after chapter III -> control of bear reverts to B
        eng._grant_priority(eng.state.active_player)
        self.assertEqual(eng.state.cards[vault.object_id].zone, "graveyard")
        self.assertEqual(eng.state.cards[b_bear.object_id].controller, "B")

    def test_ch1_does_not_steal_if_saga_leaves_before_resolution_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4712)
        eng = session.engine

        b_bear = _add_card_p2_sb_47(eng, "Grizzly Bears", "B", "battlefield")
        vault = _add_card_p2_sb_47(eng, VAULT_87_NAME, "A", "hand")
        _grant_mana_p2_sb_47(eng, "A", {"C": 3, "G": 1, "U": 1})
        _refresh_priority_p2_sb_47(session, "A")

        res = session.act("pilot:A", {"action_id": f"cast:{vault.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        res = session.act("pilot:A", {"action_id": "choose", "targets": [b_bear.ref]})
        self.assertTrue(res.ok, res.summary)

        # Ruling 9705: remove Vault 87 before chapter I resolves
        eng.move_card(vault.object_id, "graveyard", reason="test_removed", log=False)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        self.assertEqual(eng.state.cards[b_bear.object_id].controller, "B")

    def test_ch1_ends_on_saga_control_change_and_ch3_zero_mutants_draws_zero_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4713)
        eng = session.engine

        b_bear = _add_card_p2_sb_47(eng, "Grizzly Bears", "B", "battlefield")
        vault = _add_card_p2_sb_47(eng, VAULT_87_NAME, "A", "hand")
        _grant_mana_p2_sb_47(eng, "A", {"C": 3, "G": 1, "U": 1})
        _refresh_priority_p2_sb_47(session, "A")

        res = session.act("pilot:A", {"action_id": f"cast:{vault.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        res = session.act("pilot:A", {"action_id": "choose", "targets": [b_bear.ref]})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        self.assertEqual(eng.state.cards[b_bear.object_id].controller, "A")

        # Losing control of Vault 87 ends chapter I's control effect immediately
        change_control(eng, vault.object_id, "C", reason="test_steal_saga")
        self.assertEqual(eng.state.cards[b_bear.object_id].controller, "B")

        # Chapter III with zero Mutants draws zero cards
        c_hand_before = len(eng.state.players["C"].zones["hand"])
        _add_lore_and_dispatch_p2_sb_47(eng, eng.state.cards[vault.object_id], 3)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        self.assertEqual(len(eng.state.players["C"].zones["hand"]), c_hand_before)

    def test_ch2_excludes_shroud_and_autocontinues_when_empty_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4714)
        eng = session.engine

        shroud_wall = _add_card_p2_sb_47(eng, "Wall of Denial", "A", "battlefield")
        vault = _add_card_p2_sb_47(eng, VAULT_87_NAME, "A", "battlefield")
        vault.counters["lore"] = 1

        _add_lore_and_dispatch_p2_sb_47(eng, vault, 2)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
        # Only creature is shroud -> auto-continues cleanly with no counter added
        self.assertEqual(eng.state.cards[shroud_wall.object_id].counters.get("+1/+1", 0), 0)

    def test_vault_87_deterministic_replay_hash_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4715)
        eng = session.engine
        a_bear = _add_card_p2_sb_47(eng, "Grizzly Bears", "A", "battlefield")
        vault = _add_card_p2_sb_47(eng, VAULT_87_NAME, "A", "battlefield")
        vault.counters["lore"] = 1
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions = CapabilityManager(eng.state)
            _add_lore_and_dispatch_p2_sb_47(eng, eng.state.cards[vault.object_id], 2)
            _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
            dec = session.state.pending_decision
            self.assertIsNotNone(dec)
            self.assertEqual(dec.kind, "semantic.choice")
            res = session.act("pilot:A", {"action_id": "choose", "cards": [a_bear.ref]})
            self.assertTrue(res.ok, res.summary)
            _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb47ConniveConcoctTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_connive_steals_power_2_rejects_power_3_and_persists_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4721)
        eng = session.engine

        b_bear = _add_card_p2_sb_47(eng, "Grizzly Bears", "B", "battlefield")
        b_angel = _add_card_p2_sb_47(eng, "Serra Angel", "B", "battlefield")
        cc = _add_card_p2_sb_47(eng, CONNIVE_CONCOCT_NAME, "A", "hand")
        _grant_mana_p2_sb_47(eng, "A", {"C": 3, "U": 2, "B": 1})
        _refresh_priority_p2_sb_47(session, "A")

        connive_offer = _split_offer_p2_sb_47(session, "A", cc.ref, CONNIVE_FACE_NAME)
        concoct_offer = _split_offer_p2_sb_47(session, "A", cc.ref, CONCOCT_FACE_NAME)
        self.assertNotEqual(connive_offer["id"], concoct_offer["id"])
        self.assertIn(b_bear.ref, connive_offer["target_schema"]["legal_refs"])
        self.assertNotIn(b_angel.ref, connive_offer["target_schema"]["legal_refs"])
        connive_cost_option = connive_offer["cost_options"][0]["id"]

        # Power 3+ creature must be rejected even with a valid hybrid cost_option
        bad = session.act(
            "pilot:A",
            {
                "action_id": connive_offer["id"],
                "cost_option": connive_cost_option,
                "targets": [b_angel.ref],
                "pay": "auto",
            },
        )
        self.assertFalse(bad.ok)

        res = session.act(
            "pilot:A",
            {
                "action_id": connive_offer["id"],
                "cost_option": connive_cost_option,
                "targets": [b_bear.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)

        bear_now = eng.state.cards[b_bear.object_id]
        self.assertEqual(bear_now.controller, "A")
        self.assertEqual(eng.state.cards[cc.object_id].zone, "graveyard")

        # Ruling 34795: persists across cleanup and even after power exceeds 2
        bear_now.counters["+1/+1"] = 3
        self.assertEqual(eng._numeric_stat(bear_now.object_id, "power"), 5)
        expire_end_of_turn_continuous_effects(eng.state)
        self.assertEqual(bear_now.controller, "A")

    def test_concoct_surveil_3_can_reanimate_surveilled_creature_private_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4722)
        eng = session.engine

        top_a = _add_card_p2_sb_47(eng, "Plains", "A", "library", top_of_library=True)
        top_b = _add_card_p2_sb_47(eng, "Island", "A", "library", top_of_library=True)
        top_creature = _add_card_p2_sb_47(eng, "Serra Angel", "A", "library", top_of_library=True)
        cc = _add_card_p2_sb_47(eng, CONNIVE_CONCOCT_NAME, "A", "hand")
        _grant_mana_p2_sb_47(eng, "A", {"C": 3, "U": 1, "B": 1})
        _refresh_priority_p2_sb_47(session, "A")

        concoct_offer = _split_offer_p2_sb_47(session, "A", cc.ref, CONCOCT_FACE_NAME)
        res = session.act("pilot:A", {"action_id": concoct_offer["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)

        # Surveil 3 decision must be actor-private to pilot:A
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(session.pending_principals(), ["pilot:A"])

        b_pkt = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn(top_creature.ref, json.dumps(b_pkt))

        # Put Serra Angel into graveyard and keep Plains + Island on top
        res = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {
                    "top": [top_b.ref, top_a.ref],
                    "graveyard": [top_creature.ref],
                },
            },
        )
        self.assertTrue(res.ok, res.summary)

        # Ruling 34794 & 34796: immediately offered reanimation choice with no priority yield
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        legal_refs = _choice_legal_refs_p2_sb_47(session, "A")
        self.assertIn(top_creature.ref, legal_refs)

        res = session.act("pilot:A", {"action_id": "choose", "cards": [top_creature.ref]})
        self.assertTrue(res.ok, res.summary)
        _pass_priority_until_non_priority_or_empty_p2_sb_47(session)

        angel_now = eng.state.cards[top_creature.object_id]
        self.assertEqual(angel_now.zone, "battlefield")
        self.assertEqual(angel_now.controller, "A")
        self.assertFalse(angel_now.tapped)
        # Concoct does NOT add a finality counter
        self.assertEqual(angel_now.counters.get("finality", 0), 0)
        self.assertEqual(eng.state.cards[cc.object_id].zone, "graveyard")

    def test_concoct_empty_graveyard_autocontinues_and_replay_hash_p2_sb_47(self) -> None:
        session, _ = _build_session_p2_sb_47(self.db, seed=4723)
        eng = session.engine

        top_a = _add_card_p2_sb_47(eng, "Plains", "A", "library", top_of_library=True)
        top_b = _add_card_p2_sb_47(eng, "Island", "A", "library", top_of_library=True)
        top_c = _add_card_p2_sb_47(eng, "Swamp", "A", "library", top_of_library=True)
        cc = _add_card_p2_sb_47(eng, CONNIVE_CONCOCT_NAME, "A", "hand")
        _grant_mana_p2_sb_47(eng, "A", {"C": 3, "U": 1, "B": 1})
        _refresh_priority_p2_sb_47(session, "A")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions = CapabilityManager(eng.state)
            concoct_offer = _split_offer_p2_sb_47(session, "A", cc.ref, CONCOCT_FACE_NAME)
            res = session.act("pilot:A", {"action_id": concoct_offer["id"], "pay": "auto"})
            self.assertTrue(res.ok, res.summary)
            _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
            res = session.act(
                "pilot:A",
                {
                    "action_id": "choose",
                    "cards": {
                        "top": [top_c.ref, top_b.ref, top_a.ref],
                        "graveyard": [],
                    },
                },
            )
            self.assertTrue(res.ok, res.summary)
            _pass_priority_until_non_priority_or_empty_p2_sb_47(session)
            self.assertEqual(eng.state.cards[cc.object_id].zone, "graveyard")
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
