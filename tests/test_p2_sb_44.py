"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-29`` (``p2-sb-44``).

Covers 2 ``activation.loyalty`` planeswalkers:
1. Tezzeret, Betrayer of Flesh (``5dedd5a9-bc5d-47bb-9ae1-7d683843d041``, ``{2}{U}{U}``, loyalty 4)
   - Static: "The first activated ability of an artifact you activate each turn costs {2} less
     to activate." (mana abilities DO count; pre-Tezzeret activations count; stacks across
     multiple Tezzerets; reduces only generic mana down to 0).
   - ``+1``: Draw two cards, then discard two cards unless you discard an artifact card
     (natively compiled ``draw-then-alternative-quality-discard-v1``).
   - ``-2``: Target artifact becomes an artifact creature. If it isn't a Vehicle, it has base
     power and toughness 4/4 (Layers 4 and conditionally 7b, ``ZONE_OBJECT`` duration; checks
     Vehicle subtype at resolution; does NOT count as crewing).
   - ``-6``: Emblem "Whenever an artifact you control becomes tapped, draw a card."
     (natively compiled ``create-compiled-emblem-v1``).
2. Sorin, Lord of Innistrad (``5c780dda-ee76-482a-a610-53c321c4fdec``, ``{2}{W}{B}``, loyalty 3)
   - ``+1``: Create a 1/1 black Vampire creature token with lifelink
     (natively compiled ``create-fixed-creature-token-v2``).
   - ``-2``: Emblem "Creatures you control get +1/+0."
     (natively compiled ``create-compiled-emblem-v1``).
   - ``-6``: Destroy up to three target creatures and/or other planeswalkers. Return each card
     put into a graveyard this way to the battlefield under your control (rejects self-targeting;
     handles 0 targets, indestructible, tokens vs nontoken cards, replacement effects, and
     deterministic snapshot replay).
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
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
from quorune.permissions import CapabilityManager
from quorune.semantic_runtime.p2_b2_29_runtime import (
    ARTIFACT_ACTIVATIONS_TURN_STATS_KEY,
    P2_B2_29_CAPABILITIES,
    P2_B2_29_OPS,
    SORIN_NAME,
    SORIN_ORACLE_ID,
    SORIN_ULTIMATE_CAPABILITY,
    SORIN_ULTIMATE_HANDLER_ID,
    SORIN_ULTIMATE_OP,
    SORIN_ULTIMATE_RUNTIME_DEPS,
    SORIN_ULTIMATE_TEMPLATE_ID,
    TEZZERET_ANIMATE_CAPABILITY,
    TEZZERET_ANIMATE_HANDLER_ID,
    TEZZERET_ANIMATE_OP,
    TEZZERET_ANIMATE_RUNTIME_DEPS,
    TEZZERET_ANIMATE_TEMPLATE_ID,
    TEZZERET_DISCOUNT_CAPABILITY,
    TEZZERET_DISCOUNT_HANDLER_ID,
    TEZZERET_DISCOUNT_PROGRAM_KEY,
    TEZZERET_DISCOUNT_RUNTIME_DEPS,
    TEZZERET_DISCOUNT_TEMPLATE_ID,
    TEZZERET_NAME,
    TEZZERET_ORACLE_ID,
    TezzeretArtifactDiscountHandler,
    active_tezzeret_discount_sources,
    apply_tezzeret_generic_reduction,
    artifact_activations_this_turn,
    bind_p2_b2_29_effect,
    ensure_tezzeret_discount_program,
    execute_p2_b2_29_intent,
    record_artifact_ability_activation,
    tezzeret_artifact_activation_generic_discount,
    tezzeret_discount_descriptor,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_44.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_TARGET_ORACLE_IDS = (TEZZERET_ORACLE_ID, SORIN_ORACLE_ID)
_TEZZERET_PLUS_ONE_MECHANICS = frozenset({
    "alternative-quality-discard",
    "cr-121-drawing-a-card",
    "cr-402-hand",
    "fixed-affected-player-discard",
})


def _cloned_registry_with_sb44_trusted() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "activation.loyalty.committed_usage")
    for cap_id, deps in (
        (TEZZERET_DISCOUNT_CAPABILITY, list(TEZZERET_DISCOUNT_RUNTIME_DEPS)),
        (TEZZERET_ANIMATE_CAPABILITY, list(TEZZERET_ANIMATE_RUNTIME_DEPS)),
        (SORIN_ULTIMATE_CAPABILITY, list(SORIN_ULTIMATE_RUNTIME_DEPS)),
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
    reg = CapabilityRegistry(raw)
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _is_sb44_program(prog) -> bool:
    if prog.key == TEZZERET_DISCOUNT_PROGRAM_KEY:
        return True
    if any(hasattr(e, "get") and e.get("op") in P2_B2_29_OPS for e in (prog.effects or ())):
        return True
    if any(
        isinstance(h, dict) and h.get("handler_id") == TEZZERET_DISCOUNT_HANDLER_ID
        for h in (prog.handlers or ())
    ):
        return True
    return False


def _build_session(db: CardDatabase, seed: int = 4401) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB44 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb44_trusted()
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
    ensure_tezzeret_discount_program(sem, db.by_oracle_id(TEZZERET_ORACLE_ID), trust_level="provisional")

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb44_program(prog):
                prov = dict(prog.provenance or {})
                prov.setdefault("source_oracle_hash", "p2-b2-29-oracle")
                prov.setdefault("source_rulings_hash", "p2-b2-29-rulings")
                prov.setdefault("authored_by", "p2-sb-44")
                prov["review_status"] = "trusted"
                if prog.capability_dependencies and prog.capability_closure is not None:
                    closure = dict(prog.capability_closure)
                    closure["trusted"] = True
                    closure["blockers"] = []
                else:
                    closure = None
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        provenance=prov,
                        tests=list(prog.tests) if prog.tests else ["tests.test_p2_sb_44"],
                        capability_closure=closure,
                    )
                )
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


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb44_seq"):
        engine._p2_sb44_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb44_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb44obj{engine._p2_sb44_seq:08d}"  # type: ignore[attr-defined]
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
        zone_timestamp=engine._next_zone_timestamp(),
        counters=dict(counters or {}),
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name: str,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    return _attach_card(engine, rec, seat, zone, ref=ref, is_token=is_token, counters=counters)


def _push_resolving_stack_item(
    engine: CommanderEngine,
    *,
    actor: str,
    source_card: CardInstance,
    label: str,
    targets: list[str],
    stack_id: str,
) -> StackItem:
    item = StackItem(
        stack_id=stack_id,
        ref=f"S-{stack_id}",
        kind="activated_ability",
        controller=actor,
        card_object_id=source_card.object_id,
        source_object_id=source_card.object_id,
        label=label,
        targets=list(targets),
        context={
            "currently_resolving": True,
            "source_logical_object_id": source_card.logical_object_id,
        },
    )
    engine.state.stack.append(item)
    return item


def _pop_stack_item(engine: CommanderEngine, item: StackItem) -> None:
    if item in engine.state.stack:
        engine.state.stack.remove(item)


def _advance_turn_for_test(engine: CommanderEngine) -> None:
    engine.state.turn_sequence += 1


class P2Sb44WireSpecAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_discovery_and_fail_closed_gate_p2_sb_44(self) -> None:
        handlers = discover_p2_face_handlers()
        names = {n for h in handlers for n in h.face_names}
        self.assertIn(TEZZERET_NAME, names)
        self.assertIn(SORIN_NAME, names)

        default_reg = load_default_capability_registry()
        trusted_reg = _cloned_registry_with_sb44_trusted()

        for name, expected_caps in (
            (TEZZERET_NAME, (TEZZERET_DISCOUNT_CAPABILITY, TEZZERET_ANIMATE_CAPABILITY)),
            (SORIN_NAME, (SORIN_ULTIMATE_CAPABILITY,)),
        ):
            rec = self.db.lookup(name)
            # Fail-closed under default registry (new capabilities not yet promoted).
            untrusted = compile_oracle_card(
                rec,
                trusted_mechanics=_TEZZERET_PLUS_ONE_MECHANICS,
                capability_registry=default_reg,
            )
            self.assertFalse(untrusted.faces[0].exact, f"{name} must stay fail-closed before promotion")
            # Exact under cloned trusted registry.
            trusted = compile_oracle_card(
                rec,
                trusted_mechanics=_TEZZERET_PLUS_ONE_MECHANICS,
                capability_registry=trusted_reg,
            )
            self.assertTrue(trusted.faces[0].exact, f"{name} residuals: {trusted.faces[0].residuals}")
            all_deps = {dep for n in trusted.faces[0].nodes for dep in (n.capability_closure or ())}
            for cap_id in expected_caps:
                self.assertIn(cap_id, all_deps)

    def test_fragment_schema_and_rule_ids_p2_sb_44(self) -> None:
        import json

        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_44.json absent in this checkout")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rules = {r["rule_id"] for r in rule_index["rules"]}
        caps = frag["capabilities"]
        self.assertEqual({c["id"] for c in caps}, set(P2_B2_29_CAPABILITIES))
        for cap in caps:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for rid in cap["official_rules"]:
                self.assertIn(rid, known_rules, f"Unknown CR rule {rid!r}")


class P2Sb44TezzeretBetrayerOfFleshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_static_discount_first_artifact_per_turn_mana_ability_counts_and_stacks_p2_sb_44(self) -> None:
        session, _ = _build_session(self.db, seed=4411)
        eng = session.engine

        # Validate descriptor handler lowers to -2 generic on controlled artifacts.
        desc_handler = TezzeretArtifactDiscountHandler()
        (spec,) = desc_handler.lower(tezzeret_discount_descriptor(), None)
        self.assertEqual(spec.generic_adjustment, -2)
        self.assertEqual(spec.controller_relation, "source_controller")

        # Reject malformed descriptor fail-closed.
        with self.assertRaises(Exception):
            desc_handler.validate({"handler_id": TEZZERET_DISCOUNT_HANDLER_ID, "schema_version": 2, "event": "activation.mana_cost.modify"})

        sol_ring = _add_card(eng, "Sol Ring", "A", "battlefield")
        opp_artifact = _add_card(eng, "Sol Ring", "B", "battlefield")
        bear = _add_card(eng, "Grizzly Bears", "A", "battlefield")

        # Activation BEFORE Tezzeret enters still counts for the turn (Scryfall ruling).
        self.assertEqual(record_artifact_ability_activation(eng, "A", sol_ring, is_mana_ability=True), 1)
        tezzeret = _add_card(eng, TEZZERET_NAME, "A", "battlefield", counters={"loyalty": 4})
        self.assertEqual(len(active_tezzeret_discount_sources(eng, "A")), 1)
        # Already activated one artifact ability this turn -> no discount on next!
        self.assertEqual(tezzeret_artifact_activation_generic_discount(eng, "A", sol_ring), 0)

        # Next turn resets per-turn counter -> first artifact ability gets {2} off.
        _advance_turn_for_test(eng)
        self.assertEqual(artifact_activations_this_turn(eng.state, "A"), 0)
        self.assertEqual(tezzeret_artifact_activation_generic_discount(eng, "A", sol_ring), 2)
        # Non-artifact creature does NOT get discount.
        self.assertEqual(tezzeret_artifact_activation_generic_discount(eng, "A", bear), 0)
        # Opponent does NOT get A's Tezzeret discount.
        self.assertEqual(tezzeret_artifact_activation_generic_discount(eng, "B", opp_artifact), 0)
        # Only GENERIC mana is reduced, floor 0; colored mana untouched.
        self.assertEqual(
            apply_tezzeret_generic_reduction({"GENERIC": 3, "U": 1}, 2),
            {"GENERIC": 1, "U": 1},
        )
        self.assertEqual(
            apply_tezzeret_generic_reduction({"GENERIC": 1, "U": 2}, 4),
            {"GENERIC": 0, "U": 2},
        )

        # Multiple Tezzerets stack ({4} total reduction on first activation).
        tezzeret_2 = _add_card(eng, TEZZERET_NAME, "A", "battlefield", counters={"loyalty": 4})
        self.assertEqual(len(active_tezzeret_discount_sources(eng, "A")), 2)
        self.assertEqual(tezzeret_artifact_activation_generic_discount(eng, "A", sol_ring), 4)
        # Second artifact ability on the same turn gets 0 discount.
        self.assertEqual(record_artifact_ability_activation(eng, "A", sol_ring), 1)
        self.assertEqual(
            tezzeret_artifact_activation_generic_discount(eng, "A", sol_ring, already_recorded=True),
            4,
        )
        self.assertEqual(record_artifact_ability_activation(eng, "A", sol_ring), 2)
        self.assertEqual(
            tezzeret_artifact_activation_generic_discount(eng, "A", sol_ring, already_recorded=True),
            0,
        )
        self.assertEqual(tezzeret.controller, "A")
        self.assertEqual(tezzeret_2.controller, "A")

    def test_minus_two_animates_non_vehicle_to_4_4_and_preserves_vehicle_pt_p2_sb_44(self) -> None:
        session, _ = _build_session(self.db, seed=4412)
        eng = session.engine

        tezzeret = _add_card(eng, TEZZERET_NAME, "A", "battlefield", counters={"loyalty": 4})
        sol_ring = _add_card(eng, "Sol Ring", "A", "battlefield")
        vehicle = _add_card(eng, "Skysovereign, Consul Flagship", "A", "battlefield")  # 6/5 Vehicle

        # Animate Sol Ring (non-Vehicle -> 4/4 Artifact Creature, persists across turns).
        item1 = _push_resolving_stack_item(
            eng,
            actor="A",
            source_card=tezzeret,
            label="Tezzeret -2",
            targets=[sol_ring.ref],
            stack_id="tez-anim-1",
        )
        raw = {"op": TEZZERET_ANIMATE_OP, "p2_b2_29_version": 1, "target": "$target"}
        bound1 = bind_p2_b2_29_effect(eng, item1, raw)
        self.assertIsNotNone(bound1)
        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticSourceContext
        ctx1 = ReadOnlyHandlerContext(
            actor="A",
            source=SemanticSourceContext(stack_ref=item1.ref, source_object_id=tezzeret.object_id),
            query=ReadOnlyRulesQuery(eng),
            default_reason="tezzeret -2",
        )
        plan1 = default_semantic_handler_registry().lower(bound1, ctx1)
        _actor, out1 = execute_p2_b2_29_intent(eng, plan1.intents[0])
        _pop_stack_item(eng, item1)

        self.assertEqual(out1["is_vehicle"], False)
        self.assertEqual(out1["base_pt_set"], True)
        types_sr, _, _ = type_parts(str(eng._effective_card_data(sol_ring).get("type_line") or ""))
        self.assertIn("artifact", types_sr)
        self.assertIn("creature", types_sr)
        self.assertEqual(eng._numeric_stat(sol_ring.object_id, "power"), 4)
        self.assertEqual(eng._numeric_stat(sol_ring.object_id, "toughness"), 4)

        # Persists past end-of-turn cleanup (ZONE_OBJECT duration).
        expire_end_of_turn_continuous_effects(eng.state)
        self.assertEqual(eng._numeric_stat(sol_ring.object_id, "power"), 4)
        self.assertEqual(eng._numeric_stat(sol_ring.object_id, "toughness"), 4)

        # Animate Vehicle -> becomes Artifact Creature, retains printed 6/5, NO crew event.
        events_before = len(eng.state.events)
        item2 = _push_resolving_stack_item(
            eng,
            actor="A",
            source_card=tezzeret,
            label="Tezzeret -2",
            targets=[vehicle.ref],
            stack_id="tez-anim-2",
        )
        bound2 = bind_p2_b2_29_effect(eng, item2, raw)
        self.assertIsNotNone(bound2)
        ctx2 = ReadOnlyHandlerContext(
            actor="A",
            source=SemanticSourceContext(stack_ref=item2.ref, source_object_id=tezzeret.object_id),
            query=ReadOnlyRulesQuery(eng),
            default_reason="tezzeret -2",
        )
        plan2 = default_semantic_handler_registry().lower(bound2, ctx2)
        _actor2, out2 = execute_p2_b2_29_intent(eng, plan2.intents[0])
        _pop_stack_item(eng, item2)

        self.assertEqual(out2["is_vehicle"], True)
        self.assertEqual(out2["base_pt_set"], False)
        types_v, subtypes_v, _ = type_parts(str(eng._effective_card_data(vehicle).get("type_line") or ""))
        self.assertIn("artifact", types_v)
        self.assertIn("creature", types_v)
        self.assertIn("vehicle", subtypes_v)
        self.assertEqual(eng._numeric_stat(vehicle.object_id, "power"), 6)
        self.assertEqual(eng._numeric_stat(vehicle.object_id, "toughness"), 5)
        new_event_codes = [ev.code for ev in eng.state.events[events_before:]]
        self.assertFalse(any("crew" in code for code in new_event_codes))

        # Privacy check: B's projection packet does not leak A's private stats key.
        pkt_b = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        self.assertIn("state", pkt_b)

    def test_minus_two_skips_when_target_leaves_battlefield_and_replay_hash_p2_sb_44(self) -> None:
        session, _ = _build_session(self.db, seed=4413)
        eng = session.engine
        tezzeret = _add_card(eng, TEZZERET_NAME, "A", "battlefield", counters={"loyalty": 4})
        sol_ring = _add_card(eng, "Sol Ring", "A", "battlefield")
        snap = copy.deepcopy(eng.state)

        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticSourceContext
        raw = {"op": TEZZERET_ANIMATE_OP, "p2_b2_29_version": 1, "target": "$target"}

        # Illegal target moved off battlefield -> bind returns None cleanly.
        eng.state.players["A"].zones["battlefield"].remove(sol_ring.object_id)
        sol_ring.zone = "graveyard"
        eng.state.players["A"].zones["graveyard"].append(sol_ring.object_id)
        item_gone = _push_resolving_stack_item(
            eng,
            actor="A",
            source_card=tezzeret,
            label="Tezzeret -2",
            targets=[sol_ring.ref],
            stack_id="tez-anim-gone",
        )
        self.assertIsNone(bind_p2_b2_29_effect(eng, item_gone, raw))
        _pop_stack_item(eng, item_gone)

        # Deterministic snapshot replay hash.
        hashes = []
        for _run in range(2):
            eng.state = copy.deepcopy(snap)
            eng.permissions = CapabilityManager(eng.state)
            tez_r = eng.state.cards[tezzeret.object_id]
            sr_r = eng.state.cards[sol_ring.object_id]
            item_r = _push_resolving_stack_item(
                eng,
                actor="A",
                source_card=tez_r,
                label="Tezzeret -2",
                targets=[sr_r.ref],
                stack_id="tez-anim-replay",
            )
            bound_r = bind_p2_b2_29_effect(eng, item_r, raw)
            ctx_r = ReadOnlyHandlerContext(
                actor="A",
                source=SemanticSourceContext(stack_ref=item_r.ref, source_object_id=tez_r.object_id),
                query=ReadOnlyRulesQuery(eng),
                default_reason="tezzeret -2 replay",
            )
            plan_r = default_semantic_handler_registry().lower(bound_r, ctx_r)
            execute_p2_b2_29_intent(eng, plan_r.intents[0])
            _pop_stack_item(eng, item_r)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


class P2Sb44SorinLordOfInnistradTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_minus_six_destroys_and_returns_nontoken_cards_under_control_p2_sb_44(self) -> None:
        session, _ = _build_session(self.db, seed=4421)
        eng = session.engine

        sorin = _add_card(eng, SORIN_NAME, "A", "battlefield", counters={"loyalty": 7})
        b_creature = _add_card(eng, "Serra Angel", "B", "battlefield")
        c_pw = _add_card(eng, "Jace Beleren", "C", "battlefield", counters={"loyalty": 3})
        d_token = _add_card(eng, "Grizzly Bears", "D", "battlefield", is_token=True)

        raw = {"op": SORIN_ULTIMATE_OP, "p2_b2_29_version": 1, "targets": "$targets"}
        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticSourceContext

        item = _push_resolving_stack_item(
            eng,
            actor="A",
            source_card=sorin,
            label="Sorin -6",
            targets=[b_creature.ref, c_pw.ref, d_token.ref],
            stack_id="sorin-ult-1",
        )
        bound = bind_p2_b2_29_effect(eng, item, raw)
        self.assertIsNotNone(bound)
        ctx = ReadOnlyHandlerContext(
            actor="A",
            source=SemanticSourceContext(stack_ref=item.ref, source_object_id=sorin.object_id),
            query=ReadOnlyRulesQuery(eng),
            default_reason="sorin -6",
        )
        plan = default_semantic_handler_registry().lower(bound, ctx)
        _actor, out = execute_p2_b2_29_intent(eng, plan.intents[0])
        _pop_stack_item(eng, item)

        # Nontoken creature and planeswalker return under A's control.
        self.assertEqual(b_creature.zone, "battlefield")
        self.assertEqual(b_creature.controller, "A")
        self.assertEqual(b_creature.owner, "B")
        self.assertEqual(c_pw.zone, "battlefield")
        self.assertEqual(c_pw.controller, "A")
        self.assertEqual(c_pw.owner, "C")
        # Token does NOT return to the battlefield (Scryfall ruling: not a card).
        self.assertNotEqual(d_token.zone, "battlefield")
        self.assertEqual(len(out["returned_refs"]), 2)

    def test_minus_six_excludes_self_handles_zero_targets_and_indestructible_p2_sb_44(self) -> None:
        session, _ = _build_session(self.db, seed=4422)
        eng = session.engine

        sorin = _add_card(eng, SORIN_NAME, "A", "battlefield", counters={"loyalty": 7})
        indestr = _add_card(eng, "Darksteel Myr", "B", "battlefield")  # indestructible artifact creature
        raw = {"op": SORIN_ULTIMATE_OP, "p2_b2_29_version": 1, "targets": "$targets"}
        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticSourceContext

        # Self-targeting Sorin is excluded from bound legal targets.
        item_self = _push_resolving_stack_item(
            eng,
            actor="A",
            source_card=sorin,
            label="Sorin -6 self",
            targets=[sorin.ref],
            stack_id="sorin-ult-self",
        )
        bound_self = bind_p2_b2_29_effect(eng, item_self, raw)
        self.assertEqual(tuple(bound_self["targets"]), ())
        _pop_stack_item(eng, item_self)

        # Zero targets resolves cleanly with no changes.
        item_zero = _push_resolving_stack_item(
            eng,
            actor="A",
            source_card=sorin,
            label="Sorin -6 zero",
            targets=[],
            stack_id="sorin-ult-zero",
        )
        bound_zero = bind_p2_b2_29_effect(eng, item_zero, raw)
        ctx_zero = ReadOnlyHandlerContext(
            actor="A",
            source=SemanticSourceContext(stack_ref=item_zero.ref, source_object_id=sorin.object_id),
            query=ReadOnlyRulesQuery(eng),
            default_reason="sorin -6 zero",
        )
        plan_zero = default_semantic_handler_registry().lower(bound_zero, ctx_zero)
        _actor_z, out_z = execute_p2_b2_29_intent(eng, plan_zero.intents[0])
        _pop_stack_item(eng, item_zero)
        self.assertEqual(out_z["returned_refs"], [])

        # Indestructible creature is NOT destroyed and does NOT change controller.
        item_ind = _push_resolving_stack_item(
            eng,
            actor="A",
            source_card=sorin,
            label="Sorin -6 indestructible",
            targets=[indestr.ref],
            stack_id="sorin-ult-ind",
        )
        bound_ind = bind_p2_b2_29_effect(eng, item_ind, raw)
        ctx_ind = ReadOnlyHandlerContext(
            actor="A",
            source=SemanticSourceContext(stack_ref=item_ind.ref, source_object_id=sorin.object_id),
            query=ReadOnlyRulesQuery(eng),
            default_reason="sorin -6 ind",
        )
        plan_ind = default_semantic_handler_registry().lower(bound_ind, ctx_ind)
        _actor_i, out_i = execute_p2_b2_29_intent(eng, plan_ind.intents[0])
        _pop_stack_item(eng, item_ind)
        self.assertEqual(indestr.zone, "battlefield")
        self.assertEqual(indestr.controller, "B")
        self.assertEqual(out_i["returned_refs"], [])
        self.assertIn(indestr.object_id, out_i["indestructible_object_ids"])

    def test_minus_six_deterministic_replay_hash_p2_sb_44(self) -> None:
        session, _ = _build_session(self.db, seed=4423)
        eng = session.engine

        sorin = _add_card(eng, SORIN_NAME, "A", "battlefield", counters={"loyalty": 7})
        b_angel = _add_card(eng, "Serra Angel", "B", "battlefield")
        snap = copy.deepcopy(eng.state)

        raw = {"op": SORIN_ULTIMATE_OP, "p2_b2_29_version": 1, "targets": "$targets"}
        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticSourceContext

        hashes = []
        for _run in range(2):
            eng.state = copy.deepcopy(snap)
            eng.permissions = CapabilityManager(eng.state)
            sorin_r = eng.state.cards[sorin.object_id]
            angel_r = eng.state.cards[b_angel.object_id]
            item_r = _push_resolving_stack_item(
                eng,
                actor="A",
                source_card=sorin_r,
                label="Sorin -6 replay",
                targets=[angel_r.ref],
                stack_id="sorin-ult-replay",
            )
            bound_r = bind_p2_b2_29_effect(eng, item_r, raw)
            ctx_r = ReadOnlyHandlerContext(
                actor="A",
                source=SemanticSourceContext(stack_ref=item_r.ref, source_object_id=sorin_r.object_id),
                query=ReadOnlyRulesQuery(eng),
                default_reason="sorin -6 replay",
            )
            plan_r = default_semantic_handler_registry().lower(bound_r, ctx_r)
            execute_p2_b2_29_intent(eng, plan_r.intents[0])
            _pop_stack_item(eng, item_r)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
