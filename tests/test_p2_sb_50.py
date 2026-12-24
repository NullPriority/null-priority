"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-35`` (``p2-sb-50``).

Covers 2 ``token.creation`` cards:
1. Thrill-Kill Disciple (``7273118b-08af-41cd-a316-6bf61dc45b6c``, PIP, ``{2}{R}``, 3/2)
   - Node 0 (``p2-b2-35-thrill-kill-disciple-squad-v1``): ``Squad—{1}, Discard a card.``
     (CR 702.157a-b, CR 601.2f, CR 601.2h, CR 701.9a, CR 707.2, CR 603.6a, CR 608.2h).
   - Node 1 (already exact): ``When this creature dies, create a Junk token.``
2. Kate Stewart (``c1b9475e-a272-4820-b5f0-25f7a94ff834``, WHO, ``{1}{U}{R}{W}``, 3/3)
   - Node 0 (already exact): ``Whenever you put one or more time counters on a permanent
     you control, create a 1/1 white Soldier creature token.``
   - Node 1 (``p2-b2-35-kate-stewart-attack-pump-v1``): ``Whenever Kate Stewart attacks,
     you may pay {8}. If you do, attacking creatures get +X/+X until end of turn, where X
     is the number of time counters among permanents you control.``
     (CR 508.1, CR 508.3a, CR 603.2, CR 118.12, CR 611.2c, CR 613.4c, CR 122.1).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.counter_placement import place_counters_on_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.combat_triggers_10_choices import (
    KateStewartAttackChoiceHandler,
    ThrillKillSquadDiscardChoiceHandler,
)
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.combat_triggers_05_runtime import (
    KATE_STEWART_ATTACK_HANDLER_ID,
    KATE_STEWART_ATTACK_OP,
    KATE_STEWART_CAPABILITY,
    KATE_STEWART_NAME,
    KATE_STEWART_ORACLE_ID,
    KATE_STEWART_RUNTIME_DEPS,
    KATE_STEWART_TEMPLATE_ID,
    KateStewartPayAndPumpIntent,
    P2_B2_35_OPS,
    THRILL_KILL_CAPABILITY,
    THRILL_KILL_DISCARD_HANDLER_ID,
    THRILL_KILL_DISCARD_OP,
    THRILL_KILL_INSTANCE_ID,
    THRILL_KILL_LKI_SNAPSHOT_CONTEXT,
    THRILL_KILL_NAME,
    THRILL_KILL_ORACLE_ID,
    THRILL_KILL_RUNTIME_DEPS,
    THRILL_KILL_SQUAD_ANNOTATION,
    THRILL_KILL_SQUAD_HANDLER_ID,
    THRILL_KILL_SQUAD_OP,
    THRILL_KILL_TEMPLATE_ID,
    ThrillKillSquadEtbIntent,
    bind_kate_stewart_attack_pump,
    bind_thrill_kill_squad_discard,
    bind_thrill_kill_squad_etb,
    count_controlled_time_counters,
    eligible_squad_discard_refs,
    execute_kate_stewart_pay_and_pump_intent,
    execute_thrill_kill_squad_etb_intent,
    max_squad_payments,
    pay_thrill_kill_squad_cost,
    queue_thrill_kill_squad_etb_trigger,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_50.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_TARGET_ORACLE_IDS = (
    THRILL_KILL_ORACLE_ID,
    KATE_STEWART_ORACLE_ID,
)


def _cloned_registry_with_sb50_trusted_p2_sb_50() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    existing_ids = {c["id"] for c in raw["capabilities"]}
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (THRILL_KILL_CAPABILITY, list(THRILL_KILL_RUNTIME_DEPS)),
        (KATE_STEWART_CAPABILITY, list(KATE_STEWART_RUNTIME_DEPS)),
    ):
        if cap_id in existing_ids:
            continue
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
        existing_ids.add(cap_id)
    return CapabilityRegistry(raw)


def _is_sb50_program_p2_sb_50(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_35_OPS for e in (prog.effects or ())
    )


def _build_session_p2_sb_50(db: CardDatabase, seed: int = 5001) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB50 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb50_trusted_p2_sb_50()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb50_program_p2_sb_50(prog):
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


def _attach_card_p2_sb_50(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb50_seq"):
        engine._p2_sb50_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb50_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb50obj{engine._p2_sb50_seq:08d}"  # type: ignore[attr-defined]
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
        zone_timestamp=engine._next_zone_timestamp(),
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card_p2_sb_50(
    engine: CommanderEngine,
    db: CardDatabase,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    ref: str | None = None,
    by_oid: bool = False,
) -> CardInstance:
    rec = db.by_oracle_id(name_or_oid) if by_oid else db.lookup(name_or_oid)
    return _attach_card_p2_sb_50(engine, rec, seat, zone, ref=ref)


def _grant_mana_p2_sb_50(engine: CommanderEngine, seat: str, **mana: int) -> None:
    pool = engine.state.players[seat].mana_pool
    for color, amount in mana.items():
        pool[color] = pool.get(color, 0) + amount


def _push_resolving_trigger_p2_sb_50(
    engine: CommanderEngine,
    source_card: CardInstance,
    *,
    label: str,
    context: dict | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    ctx = {
        "currently_resolving": True,
        "source_logical_object_id": source_card.logical_object_id,
        "source_ref": source_card.ref,
    }
    if context:
        ctx.update(context)
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=source_card.controller,
        label=label,
        source_object_id=source_card.object_id,
        visibility=list(engine.seats),
        context=ctx,
    )
    engine.state.stack.append(item)
    return item


def _battlefield_tokens_p2_sb_50(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        engine.state.cards[oid]
        for oid in engine.state.players[seat].zones["battlefield"]
        if engine.state.cards[oid].is_token
    ]


def _drain_pending_triggers_p2_sb_50(engine: CommanderEngine) -> None:
    for _ in range(16):
        if not engine.state.pending_trigger_batches:
            break
        begin_pending_trigger_batch(engine)


def _resolve_all_stack_p2_sb_50(session: CommanderSession, max_steps: int = 40) -> None:
    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches:
            _drain_pending_triggers_p2_sb_50(engine)
            continue
        if not session.state.stack and (
            session.state.pending_decision is None or session.state.pending_decision.kind == "priority"
        ):
            break
        dec = session.state.pending_decision
        if dec is None:
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "priority":
            res = session.act(principals[0], {"action_id": "pass"})
        else:
            break
        if not res.ok:
            break


def _mark_attackers_p2_sb_50(engine: CommanderEngine, attacker_targets: dict[str, str]) -> None:
    engine.state.phase = "combat"
    engine.state.step = "declare_attackers"
    by_ref = {card.ref: card for card in engine.state.cards.values()}
    for ref, defender in attacker_targets.items():
        card = by_ref[ref]
        engine.state.combat.attackers[card.object_id] = defender
        engine.state.combat.attack_target_context[card.object_id] = {
            "target": defender,
            "kind": "player",
            "defending_player": defender,
        }
        card.attacking = defender


def _effective_pt_p2_sb_50(engine: CommanderEngine, card: CardInstance) -> tuple[int, int]:
    data = engine._effective_card_data(card)
    return int(data["power"]), int(data["toughness"])


class P2Sb50WireAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = load_default_capability_registry()
        cls.trusted_reg = _cloned_registry_with_sb50_trusted_p2_sb_50()

    def test_wire_spec_compiles_both_cards_and_preserves_exact_siblings_p2_sb_50(self) -> None:
        tk_rec = self.db.by_oracle_id(THRILL_KILL_ORACLE_ID)
        tk_ir = compile_oracle_card(tk_rec, capability_registry=self.trusted_reg)
        tk_nodes = tk_ir.faces[0].nodes
        self.assertEqual(len(tk_nodes), 2)
        self.assertEqual(tk_nodes[0].template_id, THRILL_KILL_TEMPLATE_ID)
        self.assertTrue(tk_nodes[0].lowerable)
        self.assertEqual(tk_nodes[0].event, "permanent.enter.self")
        self.assertEqual(tk_nodes[0].effects[0]["op"], THRILL_KILL_SQUAD_OP)
        self.assertIn(THRILL_KILL_CAPABILITY, tk_nodes[0].capability_dependencies)
        self.assertEqual(tk_nodes[1].template_id, "create-fixed-junk-token-v1")
        self.assertTrue(tk_nodes[1].lowerable)

        ks_rec = self.db.by_oracle_id(KATE_STEWART_ORACLE_ID)
        ks_ir = compile_oracle_card(ks_rec, capability_registry=self.trusted_reg)
        ks_nodes = ks_ir.faces[0].nodes
        self.assertEqual(len(ks_nodes), 2)
        self.assertEqual(ks_nodes[0].template_id, "fixed-typed-effect-placement-occurrence-trigger-v1")
        self.assertTrue(ks_nodes[0].lowerable)
        self.assertEqual(ks_nodes[1].template_id, KATE_STEWART_TEMPLATE_ID)
        self.assertTrue(ks_nodes[1].lowerable)
        self.assertEqual(ks_nodes[1].event, "creature.attacks")
        self.assertEqual(ks_nodes[1].effects[0]["op"], KATE_STEWART_ATTACK_OP)
        self.assertIn(KATE_STEWART_CAPABILITY, ks_nodes[1].capability_dependencies)

    def test_fail_closed_without_promoted_capabilities_p2_sb_50(self) -> None:
        raw = read_capability_registry_document(_REGISTRY_PATH)
        raw["capabilities"] = [
            c for c in raw["capabilities"] if c["id"] not in {THRILL_KILL_CAPABILITY, KATE_STEWART_CAPABILITY}
        ]
        unpromoted_reg = CapabilityRegistry(raw)
        tk_ir = compile_oracle_card(
            self.db.by_oracle_id(THRILL_KILL_ORACLE_ID),
            capability_registry=unpromoted_reg,
        )
        self.assertFalse(tk_ir.faces[0].nodes[0].exact)
        self.assertTrue(tk_ir.faces[0].nodes[0].residual_ids)

        ks_ir = compile_oracle_card(
            self.db.by_oracle_id(KATE_STEWART_ORACLE_ID),
            capability_registry=unpromoted_reg,
        )
        self.assertFalse(ks_ir.faces[0].nodes[1].exact)
        self.assertTrue(ks_ir.faces[0].nodes[1].residual_ids)

    def test_runtime_and_choice_registries_include_p2_b2_35_handlers_p2_sb_50(self) -> None:
        runtime_reg = default_semantic_handler_registry()
        choice_reg = default_semantic_choice_registry()
        tk_desc = runtime_reg.describe(THRILL_KILL_SQUAD_OP)
        self.assertIsNotNone(tk_desc)
        self.assertEqual(tk_desc["handler_id"], THRILL_KILL_SQUAD_HANDLER_ID)
        self.assertEqual(
            choice_reg.handler_for_operation(THRILL_KILL_DISCARD_OP).handler_id,
            THRILL_KILL_DISCARD_HANDLER_ID,
        )
        self.assertEqual(
            choice_reg.handler_for_operation(KATE_STEWART_ATTACK_OP).handler_id,
            KATE_STEWART_ATTACK_HANDLER_ID,
        )

    def test_cap_fragment_schema_and_rules_valid_p2_sb_50(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_50.json is absent")
        text = _FRAGMENT_PATH.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"sk-[A-Za-z0-9_-]{10,}", text))
        frag = json.loads(text)
        idx = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        rule_ids = {r["rule_id"] for r in idx["rules"]}
        caps = {c["id"]: c for c in frag["capabilities"]}
        self.assertIn(THRILL_KILL_CAPABILITY, caps)
        self.assertIn(KATE_STEWART_CAPABILITY, caps)
        for cap in caps.values():
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for rid in cap["official_rules"]:
                self.assertIn(rid, rule_ids, f"CR rule {rid} missing from rule-index.json")


class P2Sb50ThrillKillDiscipleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_squad_paid_zero_creates_no_tokens_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5010)
        engine = session.engine
        tk = _add_card_p2_sb_50(engine, self.db, THRILL_KILL_ORACLE_ID, "A", "battlefield", by_oid=True)
        before_hand = list(engine.state.players["A"].zones["hand"])

        payment = pay_thrill_kill_squad_cost(engine, "A", tk, squad_count=0, discard_refs=())
        self.assertEqual(payment["squad_count"], 0)
        self.assertEqual(payment["mana_paid"], 0)
        self.assertEqual(list(engine.state.players["A"].zones["hand"]), before_hand)
        self.assertIsNone(queue_thrill_kill_squad_etb_trigger(engine, tk))
        self.assertEqual(_battlefield_tokens_p2_sb_50(engine, "A"), [])

    def test_squad_paid_twice_discards_pays_mana_and_creates_two_copies_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5011)
        engine = session.engine
        tk = _add_card_p2_sb_50(engine, self.db, THRILL_KILL_ORACLE_ID, "A", "battlefield", by_oid=True)
        tk.counters["+1/+1"] = 2
        d1 = _add_card_p2_sb_50(engine, self.db, "Plains", "A", "hand")
        d2 = _add_card_p2_sb_50(engine, self.db, "Mountain", "A", "hand")
        _grant_mana_p2_sb_50(engine, "A", C=2)

        payment = pay_thrill_kill_squad_cost(
            engine, "A", tk, squad_count=2, discard_refs=(d1.ref, d2.ref)
        )
        self.assertEqual(payment["squad_count"], 2)
        self.assertEqual(payment["mana_paid"], 2)
        self.assertEqual(d1.zone, "graveyard")
        self.assertEqual(d2.zone, "graveyard")
        self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 0)

        trig_ref = queue_thrill_kill_squad_etb_trigger(engine, tk)
        self.assertIsNotNone(trig_ref)
        _drain_pending_triggers_p2_sb_50(engine)
        item = next(e for e in engine.state.stack if e.ref == trig_ref)
        item.context["currently_resolving"] = True

        bound = bind_thrill_kill_squad_etb(
            engine, item, {"op": THRILL_KILL_SQUAD_OP, "p2_b2_35_version": 1}
        )
        self.assertEqual(bound["_squad_count"], 2)
        created = execute_thrill_kill_squad_etb_intent(
            engine,
            ThrillKillSquadEtbIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=bound["_source_object_id"],
                source_logical_object_id=bound["_source_logical_object_id"],
                source_ref=bound["_source_ref"],
                squad_count=bound["_squad_count"],
                reason=THRILL_KILL_NAME,
            ),
        )
        self.assertEqual(len(created), 2)
        tokens = _battlefield_tokens_p2_sb_50(engine, "A")
        self.assertEqual(len(tokens), 2)
        for tok in tokens:
            self.assertEqual(tok.printed_name, THRILL_KILL_NAME)
            self.assertEqual(_effective_pt_p2_sb_50(engine, tok), (3, 2))
            self.assertEqual(tok.counters.get("+1/+1", 0), 0)
            self.assertNotIn("paid_entry_copy", tok.annotations)
            self.assertNotIn(THRILL_KILL_SQUAD_ANNOTATION, tok.annotations)

    def test_squad_copy_dies_creates_junk_token_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5012)
        engine = session.engine
        tk = _add_card_p2_sb_50(engine, self.db, THRILL_KILL_ORACLE_ID, "A", "battlefield", by_oid=True)
        d1 = _add_card_p2_sb_50(engine, self.db, "Plains", "A", "hand")
        _grant_mana_p2_sb_50(engine, "A", C=1)
        pay_thrill_kill_squad_cost(engine, "A", tk, squad_count=1, discard_refs=(d1.ref,))

        trig_ref = queue_thrill_kill_squad_etb_trigger(engine, tk)
        _drain_pending_triggers_p2_sb_50(engine)
        item = next(e for e in engine.state.stack if e.ref == trig_ref)
        item.context["currently_resolving"] = True
        bound = bind_thrill_kill_squad_etb(
            engine, item, {"op": THRILL_KILL_SQUAD_OP, "p2_b2_35_version": 1}
        )
        created = execute_thrill_kill_squad_etb_intent(
            engine,
            ThrillKillSquadEtbIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=bound["_source_object_id"],
                source_logical_object_id=bound["_source_logical_object_id"],
                source_ref=bound["_source_ref"],
                squad_count=bound["_squad_count"],
                reason=THRILL_KILL_NAME,
            ),
        )
        engine.state.stack.remove(item)
        tok = next(c for c in engine.state.cards.values() if c.ref == created[0])
        self.assertEqual(tok.printed_name, THRILL_KILL_NAME)

        # Destroy the original Thrill-Kill Disciple -> creates a Junk token via exact sibling node.
        engine.move_card(
            tk.object_id,
            "graveyard",
            reason="test-death",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _resolve_all_stack_p2_sb_50(session)
        junk_tokens = [
            t for t in _battlefield_tokens_p2_sb_50(engine, "A")
            if "junk" in (engine._effective_card_data(t).get("type_line") or "").lower()
        ]
        self.assertEqual(len(junk_tokens), 1)

    def test_squad_etb_uses_lki_if_source_leaves_before_resolution_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5013)
        engine = session.engine
        tk = _add_card_p2_sb_50(engine, self.db, THRILL_KILL_ORACLE_ID, "A", "battlefield", by_oid=True)
        d1 = _add_card_p2_sb_50(engine, self.db, "Plains", "A", "hand")
        _grant_mana_p2_sb_50(engine, "A", C=1)
        pay_thrill_kill_squad_cost(engine, "A", tk, squad_count=1, discard_refs=(d1.ref,))

        trig_ref = queue_thrill_kill_squad_etb_trigger(engine, tk)
        _drain_pending_triggers_p2_sb_50(engine)
        item = next(e for e in engine.state.stack if e.ref == trig_ref)
        self.assertIn(THRILL_KILL_LKI_SNAPSHOT_CONTEXT, item.context)

        # Remove Thrill-Kill Disciple from battlefield before Squad ETB trigger resolves (CR 608.2h).
        engine.move_card(tk.object_id, "exile", reason="test-removal")
        self.assertEqual(tk.zone, "exile")

        item.context["currently_resolving"] = True
        created = execute_thrill_kill_squad_etb_intent(
            engine,
            ThrillKillSquadEtbIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=tk.object_id,
                source_logical_object_id=item.context["source_logical_object_id"],
                source_ref=item.context["source_ref"],
                squad_count=1,
                reason=THRILL_KILL_NAME,
            ),
        )
        self.assertEqual(len(created), 1)
        tok = next(c for c in engine.state.cards.values() if c.ref == created[0])
        self.assertEqual(tok.printed_name, THRILL_KILL_NAME)
        self.assertEqual(_effective_pt_p2_sb_50(engine, tok), (3, 2))

    def test_squad_rejects_unaffordable_mana_or_insufficient_hand_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5014)
        engine = session.engine
        tk = _add_card_p2_sb_50(engine, self.db, THRILL_KILL_ORACLE_ID, "A", "hand", by_oid=True)
        d1 = _add_card_p2_sb_50(engine, self.db, "Plains", "A", "hand")
        self.assertNotIn(tk.ref, eligible_squad_discard_refs(engine, "A", exclude_ref=tk.ref))

        with self.assertRaises(SemanticNodeError):
            pay_thrill_kill_squad_cost(engine, "A", tk, squad_count=1, discard_refs=(tk.ref,))
        with self.assertRaises(SemanticNodeError):
            pay_thrill_kill_squad_cost(engine, "A", tk, squad_count=2, discard_refs=(d1.ref, d1.ref))
        # Drain all mana sources so {1} is unaffordable.
        for oid in list(engine.state.players["A"].zones["battlefield"]):
            engine.state.cards[oid].tapped = True
        engine.state.players["A"].mana_pool.clear()
        self.assertEqual(max_squad_payments(engine, "A", exclude_ref=tk.ref), 0)
        with self.assertRaises(SemanticNodeError):
            pay_thrill_kill_squad_cost(engine, "A", tk, squad_count=1, discard_refs=(d1.ref,))

    def test_squad_discard_choice_handler_privacy_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5015)
        engine = session.engine
        tk = _add_card_p2_sb_50(engine, self.db, THRILL_KILL_ORACLE_ID, "A", "hand", by_oid=True)
        d1 = _add_card_p2_sb_50(engine, self.db, "Mountain", "A", "hand")
        _grant_mana_p2_sb_50(engine, "A", C=1)
        item = _push_resolving_trigger_p2_sb_50(engine, tk, label="squad-discard-test")
        bound = bind_thrill_kill_squad_discard(
            engine,
            item,
            {"op": THRILL_KILL_DISCARD_OP, "p2_b2_35_version": 1, "squad_count": 1, "spell_ref": tk.ref},
        )
        handler = ThrillKillSquadDiscardChoiceHandler()
        query = SimpleNamespace(active_seats=tuple(engine.seats))
        ctx = SimpleNamespace(actor="A", query=query)
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertIn(d1.ref, prep.request.choice.legal_refs)
        self.assertNotIn(tk.ref, prep.request.choice.legal_refs)

        # Verify StateProjector never leaks A's hidden hand card ref to opponent B.
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn(d1.ref, json.dumps(pkt_b))
        self.assertNotIn(tk.ref, json.dumps(pkt_b))

        # Completing with invalid card fails closed.
        cont = SimpleNamespace(effect=prep.continuation_effect, stack_ref=item.ref)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"cards": [tk.ref]}, query)
        done = handler.complete(cont, {"cards": [d1.ref]}, query)
        self.assertEqual(len(done.intents), 1)
        self.assertEqual(done.intents[0].discard_refs, (d1.ref,))

    def test_thrill_kill_deterministic_replay_hash_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5019)
        engine = session.engine
        tk = _add_card_p2_sb_50(engine, self.db, THRILL_KILL_ORACLE_ID, "A", "battlefield", by_oid=True)
        d1 = _add_card_p2_sb_50(engine, self.db, "Plains", "A", "hand")
        _grant_mana_p2_sb_50(engine, "A", C=1)
        snap = copy.deepcopy(engine.state)

        hashes = []
        for run in range(2):
            if run == 1:
                engine.state = copy.deepcopy(snap)
                engine.permissions = CapabilityManager(engine.state)
            tk_cur = engine.state.cards[tk.object_id]
            d1_cur = engine.state.cards[d1.object_id]
            pay_thrill_kill_squad_cost(engine, "A", tk_cur, squad_count=1, discard_refs=(d1_cur.ref,))
            trig_ref = queue_thrill_kill_squad_etb_trigger(engine, tk_cur)
            _drain_pending_triggers_p2_sb_50(engine)
            item = next(e for e in engine.state.stack if e.ref == trig_ref)
            item.context["currently_resolving"] = True
            execute_thrill_kill_squad_etb_intent(
                engine,
                ThrillKillSquadEtbIntent(
                    actor="A",
                    stack_ref=item.ref,
                    source_object_id=tk_cur.object_id,
                    source_logical_object_id=tk_cur.logical_object_id,
                    source_ref=tk_cur.ref,
                    squad_count=1,
                    reason=THRILL_KILL_NAME,
                ),
            )
            hashes.append(authoritative_state_hash(engine.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb50KateStewartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_time_counter_placement_creates_one_soldier_per_batch_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5020)
        engine = session.engine
        ks = _add_card_p2_sb_50(engine, self.db, KATE_STEWART_ORACLE_ID, "A", "battlefield", by_oid=True)
        perm = _add_card_p2_sb_50(engine, self.db, "Sol Ring", "A", "battlefield")

        place_counters_on_refs(
            engine,
            actor="A",
            object_refs=(perm.ref,),
            counter_name="time",
            amount=1,
            reason="test-single-time-counter",
        )
        _resolve_all_stack_p2_sb_50(session)
        soldiers = _battlefield_tokens_p2_sb_50(engine, "A")
        self.assertEqual(len(soldiers), 1)
        self.assertEqual(_effective_pt_p2_sb_50(engine, soldiers[0]), (1, 1))
        self.assertIn("soldier", (engine._effective_card_data(soldiers[0]).get("type_line") or "").lower())

        # Putting 3 time counters at once still creates only ONE Soldier token ("one or more").
        place_counters_on_refs(
            engine,
            actor="A",
            object_refs=(ks.ref,),
            counter_name="time",
            amount=3,
            reason="test-batch-time-counters",
        )
        _resolve_all_stack_p2_sb_50(session)
        self.assertEqual(len(_battlefield_tokens_p2_sb_50(engine, "A")), 2)

    def test_time_counter_trigger_ignores_opponent_and_other_counters_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5021)
        engine = session.engine
        _add_card_p2_sb_50(engine, self.db, KATE_STEWART_ORACLE_ID, "A", "battlefield", by_oid=True)
        a_perm = _add_card_p2_sb_50(engine, self.db, "Sol Ring", "A", "battlefield")
        b_perm = _add_card_p2_sb_50(engine, self.db, "Sol Ring", "B", "battlefield")

        # Opponent puts time counter on A's permanent -> no trigger.
        place_counters_on_refs(engine, actor="B", object_refs=(a_perm.ref,), counter_name="time", amount=2, reason="opp-on-a")
        # A puts time counter on B's permanent -> no trigger.
        place_counters_on_refs(engine, actor="A", object_refs=(b_perm.ref,), counter_name="time", amount=2, reason="a-on-b")
        # A puts +1/+1 counter on A's permanent -> no trigger.
        place_counters_on_refs(engine, actor="A", object_refs=(a_perm.ref,), counter_name="+1/+1", amount=2, reason="plus-one")
        _resolve_all_stack_p2_sb_50(session)
        self.assertEqual(_battlefield_tokens_p2_sb_50(engine, "A"), [])

    def test_attack_trigger_pay_8_pumps_attackers_by_time_counters_and_expires_eot_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5022)
        engine = session.engine
        ks = _add_card_p2_sb_50(engine, self.db, KATE_STEWART_ORACLE_ID, "A", "battlefield", by_oid=True)
        ally = _add_card_p2_sb_50(engine, self.db, "Isamaru, Hound of Konda", "A", "battlefield")
        bystander = _add_card_p2_sb_50(engine, self.db, "Grizzly Bears", "A", "battlefield")
        opp_perm = _add_card_p2_sb_50(engine, self.db, "Sol Ring", "B", "battlefield")
        exiled = _add_card_p2_sb_50(engine, self.db, "Sol Ring", "A", "exile")

        # Controlled permanent time counters: 2 on ks + 1 on ally = X = 3.
        # Non-time counters, opponent permanents, and exiled cards MUST NOT be counted.
        ks.counters["time"] = 2
        ally.counters["time"] = 1
        ks.counters["+1/+1"] = 1
        opp_perm.counters["time"] = 5
        exiled.counters["time"] = 4
        self.assertEqual(count_controlled_time_counters(engine, "A"), 3)

        _mark_attackers_p2_sb_50(engine, {ks.ref: "B", ally.ref: "B"})
        _grant_mana_p2_sb_50(engine, "A", C=8)

        item = _push_resolving_trigger_p2_sb_50(engine, ks, label=f"{KATE_STEWART_NAME} — attacks")
        bound = bind_kate_stewart_attack_pump(
            engine, item, {"op": KATE_STEWART_ATTACK_OP, "p2_b2_35_version": 1}
        )
        self.assertTrue(bound["_can_pay_eight"])
        self.assertEqual(bound["_current_x"], 3)

        handler = KateStewartAttackChoiceHandler()
        query = SimpleNamespace(active_seats=tuple(engine.seats))
        prep = handler.prepare(bound, SimpleNamespace(actor="A", query=query))
        self.assertIsNotNone(prep.request)
        cont = SimpleNamespace(effect=prep.continuation_effect, stack_ref=item.ref)
        done = handler.complete(cont, {"decision": "pay"}, query)
        self.assertEqual(len(done.intents), 1)
        result = execute_kate_stewart_pay_and_pump_intent(engine, done.intents[0])
        self.assertEqual(result["x"], 3)
        self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 0)

        # Attackers pumped +3/+3 via Layer 7c continuous effect (ks: 3/3 base + 3 pump = 6/6,
        # plus its +1/+1 counter tracked separately; ally: 2/2 base + 3 pump = 5/5).
        self.assertEqual(_effective_pt_p2_sb_50(engine, ks), (6, 6))
        self.assertEqual(ks.counters.get("+1/+1", 0), 1)
        self.assertEqual(_effective_pt_p2_sb_50(engine, ally), (5, 5))
        # Non-attacker unaffected.
        self.assertEqual(_effective_pt_p2_sb_50(engine, bystander), (2, 2))

        # CR 611.2c: removing time counters later in the turn does NOT shrink the bonus.
        ks.counters["time"] = 0
        self.assertEqual(_effective_pt_p2_sb_50(engine, ally), (5, 5))

        # Cleanup step removes EoT pump.
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(_effective_pt_p2_sb_50(engine, ks), (3, 3))
        self.assertEqual(ks.counters.get("+1/+1", 0), 1)
        self.assertEqual(_effective_pt_p2_sb_50(engine, ally), (2, 2))

    def test_attack_trigger_decline_or_unaffordable_skips_pump_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5023)
        engine = session.engine
        ks = _add_card_p2_sb_50(engine, self.db, KATE_STEWART_ORACLE_ID, "A", "battlefield", by_oid=True)
        ks.counters["time"] = 3
        _mark_attackers_p2_sb_50(engine, {ks.ref: "B"})

        # Unaffordable -> auto-continue.
        for oid in list(engine.state.players["A"].zones["battlefield"]):
            engine.state.cards[oid].tapped = True
        engine.state.players["A"].mana_pool.clear()
        item = _push_resolving_trigger_p2_sb_50(engine, ks, label=f"{KATE_STEWART_NAME} — attacks")
        bound = bind_kate_stewart_attack_pump(
            engine, item, {"op": KATE_STEWART_ATTACK_OP, "p2_b2_35_version": 1}
        )
        self.assertFalse(bound["_can_pay_eight"])
        handler = KateStewartAttackChoiceHandler()
        query = SimpleNamespace(active_seats=tuple(engine.seats))
        prep = handler.prepare(bound, SimpleNamespace(actor="A", query=query))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        # Affordable but declined -> pays nothing, no pump.
        _grant_mana_p2_sb_50(engine, "A", C=8)
        bound2 = bind_kate_stewart_attack_pump(
            engine, item, {"op": KATE_STEWART_ATTACK_OP, "p2_b2_35_version": 1}
        )
        prep2 = handler.prepare(bound2, SimpleNamespace(actor="A", query=query))
        cont2 = SimpleNamespace(effect=prep2.continuation_effect, stack_ref=item.ref)
        done2 = handler.complete(cont2, {"decision": "decline"}, query)
        self.assertEqual(done2.intents, ())
        self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 8)
        self.assertEqual(_effective_pt_p2_sb_50(engine, ks), (3, 3))

    def test_attack_trigger_zero_time_counters_still_pays_cleanly_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5024)
        engine = session.engine
        ks = _add_card_p2_sb_50(engine, self.db, KATE_STEWART_ORACLE_ID, "A", "battlefield", by_oid=True)
        _mark_attackers_p2_sb_50(engine, {ks.ref: "B"})
        _grant_mana_p2_sb_50(engine, "A", C=8)
        item = _push_resolving_trigger_p2_sb_50(engine, ks, label=f"{KATE_STEWART_NAME} — attacks")
        res = execute_kate_stewart_pay_and_pump_intent(
            engine,
            KateStewartPayAndPumpIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=ks.object_id,
                source_logical_object_id=ks.logical_object_id,
                source_ref=ks.ref,
                reason=KATE_STEWART_NAME,
            ),
        )
        self.assertTrue(res["paid"])
        self.assertEqual(res["x"], 0)
        self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 0)
        self.assertEqual(_effective_pt_p2_sb_50(engine, ks), (3, 3))

    def test_attack_trigger_lki_when_kate_leaves_before_resolution_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5025)
        engine = session.engine
        ks = _add_card_p2_sb_50(engine, self.db, KATE_STEWART_ORACLE_ID, "A", "battlefield", by_oid=True)
        ally = _add_card_p2_sb_50(engine, self.db, "Isamaru, Hound of Konda", "A", "battlefield")
        ally.counters["time"] = 2
        _mark_attackers_p2_sb_50(engine, {ks.ref: "B", ally.ref: "B"})
        _grant_mana_p2_sb_50(engine, "A", C=8)
        item = _push_resolving_trigger_p2_sb_50(engine, ks, label=f"{KATE_STEWART_NAME} — attacks")
        src_lid = ks.logical_object_id
        src_ref = ks.ref
        engine.move_card(ks.object_id, "graveyard", reason="test-removal")

        res = execute_kate_stewart_pay_and_pump_intent(
            engine,
            KateStewartPayAndPumpIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=ks.object_id,
                source_logical_object_id=src_lid,
                source_ref=src_ref,
                reason=KATE_STEWART_NAME,
            ),
        )
        self.assertEqual(res["x"], 2)
        self.assertEqual(_effective_pt_p2_sb_50(engine, ally), (4, 4))

    def test_kate_stewart_privacy_and_deterministic_replay_hash_p2_sb_50(self) -> None:
        session, _ = _build_session_p2_sb_50(self.db, seed=5029)
        engine = session.engine
        ks = _add_card_p2_sb_50(engine, self.db, KATE_STEWART_ORACLE_ID, "A", "battlefield", by_oid=True)
        ks.counters["time"] = 2
        _mark_attackers_p2_sb_50(engine, {ks.ref: "B"})
        _grant_mana_p2_sb_50(engine, "A", C=8)
        snap = copy.deepcopy(engine.state)

        hashes = []
        for run in range(2):
            if run == 1:
                engine.state = copy.deepcopy(snap)
                engine.permissions = CapabilityManager(engine.state)
            ks_cur = engine.state.cards[ks.object_id]
            item = _push_resolving_trigger_p2_sb_50(engine, ks_cur, label=f"{KATE_STEWART_NAME} — attacks")
            execute_kate_stewart_pay_and_pump_intent(
                engine,
                KateStewartPayAndPumpIntent(
                    actor="A",
                    stack_ref=item.ref,
                    source_object_id=ks_cur.object_id,
                    source_logical_object_id=ks_cur.logical_object_id,
                    source_ref=ks_cur.ref,
                    reason=KATE_STEWART_NAME,
                ),
            )
            pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
            self.assertIn("players", pkt_b["state"])
            hashes.append(authoritative_state_hash(engine.state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
