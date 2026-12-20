"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-29`` (``p2-b2-14``).

Covers:
1. Last Night Together (``0ad48edf-49e2-4f3a-b50e-11231a616752``, WHO)
   - Choose two target creatures. Untap them. Put two +1/+1 counters on each of them.
     They gain vigilance, indestructible, and haste until end of turn. After this main
     phase, there is an additional combat phase. Only the chosen creatures can attack
     during that combat phase.
2. Memory Worm (``8fb39f48-10a1-4d9c-870a-eeda070bf12b``, WHO)
   - Paradox — Whenever you cast a spell from anywhere other than your hand, this
     creature deals 2 damage to target player. That player discards a card, then draws
     a card. Put a +1/+1 counter on this creature.
3. Missy (``905610cd-1461-4f5a-b9c8-19b193b9d513``, WHO)
   - Node 0: Whenever another nonartifact creature dies, return it to the battlefield
     under your control face down and tapped. It's a 2/2 Cyberman artifact creature.
   - Node 1: At the beginning of your end step, each opponent faces a villainous choice —
     Each artifact creature you control deals 1 damage to that opponent, or you draw a
     card and chaos ensues.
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
from quorune.manifest import MANIFEST_MARKER
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_bounce_exile_03_runtime import CYBERSHIP_EFFECT_PREFIX
from quorune.semantic_runtime.p2_bounce_exile_01_runtime import (
    LAST_NIGHT_CAPABILITY,
    LAST_NIGHT_NAME,
    LAST_NIGHT_ORACLE_ID,
    LAST_NIGHT_RUNTIME_DEPS,
    LAST_NIGHT_TEMPLATE_ID,
    MEMORY_WORM_CAPABILITY,
    MEMORY_WORM_DAMAGE_OP,
    MEMORY_WORM_DISCARD_OP,
    MEMORY_WORM_NAME,
    MEMORY_WORM_ORACLE_ID,
    MEMORY_WORM_RUNTIME_DEPS,
    MEMORY_WORM_TEMPLATE_ID,
    MISSY_END_STEP_CAPABILITY,
    MISSY_END_STEP_OP,
    MISSY_END_STEP_RUNTIME_DEPS,
    MISSY_END_STEP_TEMPLATE_ID,
    MISSY_NAME,
    MISSY_ORACLE_ID,
    MISSY_RETURN_CAPABILITY,
    MISSY_RETURN_OP,
    MISSY_RETURN_RUNTIME_DEPS,
    MISSY_RETURN_TEMPLATE_ID,
    P2_B2_14_OPS,
    last_night_together_attack_prohibits,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_discovery import semantic_event_condition_matches
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_TARGET_ORACLE_IDS = (LAST_NIGHT_ORACLE_ID, MEMORY_WORM_ORACLE_ID, MISSY_ORACLE_ID)


def _cloned_registry_with_sb29_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (LAST_NIGHT_CAPABILITY, list(LAST_NIGHT_RUNTIME_DEPS)),
        (MEMORY_WORM_CAPABILITY, list(MEMORY_WORM_RUNTIME_DEPS)),
        (MISSY_RETURN_CAPABILITY, list(MISSY_RETURN_RUNTIME_DEPS)),
        (MISSY_END_STEP_CAPABILITY, list(MISSY_END_STEP_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb29_program(prog) -> bool:
    return any(hasattr(e, "get") and e.get("op") in P2_B2_14_OPS for e in (prog.effects or ()))


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB29 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb29_trusted()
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
            if _is_sb29_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    engine.capability_registry = trusted_reg
    engine.semantic_handlers = default_semantic_handler_registry()
    engine.semantic_choices = default_semantic_choice_registry()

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
    # Position engine in seat A's precombat main phase.
    engine.state.active_player = "A"
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine.state.phase_index = 3
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    tapped: bool = False,
    is_token: bool = False,
    ref: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb29_seq"):
        engine._p2_sb29_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb29_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb29obj{engine._p2_sb29_seq:08d}"  # type: ignore[attr-defined]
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
        tapped=tapped,
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _spawn_card(
    engine: CommanderEngine,
    db: CardDatabase,
    name: str,
    seat: str,
    zone: str,
    *,
    tapped: bool = False,
    is_token: bool = False,
) -> CardInstance:
    return _attach_card(engine, db.lookup(name), seat, zone, tapped=tapped, is_token=is_token)


def _restore_state(engine: CommanderEngine, saved_state) -> None:
    from quorune.permissions import CapabilityManager

    engine.state = copy.deepcopy(saved_state)
    engine.permissions = CapabilityManager(engine.state)
    engine._p2_sb29_stk_seq = 0  # type: ignore[attr-defined]


def _clear_hand_to_library(engine: CommanderEngine, seat: str) -> None:
    """Move all cards currently in ``seat``'s hand onto their library preserving zone invariants."""
    hand = list(engine.state.players[seat].zones["hand"])
    owner = ZoneTransitionOwner(engine)
    for oid in hand:
        owner.move_card(
            oid,
            "library",
            reason="test hand setup",
            log=False,
            semantic_events=False,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )


def _program_for_template(engine: CommanderEngine, oracle_id: str, template_id: str):
    matches = [
        p for p in engine.semantics.programs_for_oracle(oracle_id)
        if p.provenance.get("template_id") == template_id
    ]
    assert len(matches) == 1, f"Expected 1 program for {oracle_id}/{template_id}, found {len(matches)}"
    return matches[0]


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


def _push_and_resolve(
    session: CommanderSession,
    *,
    controller: str,
    source_card: CardInstance,
    program,
    kind: str = "triggered_ability",
    targets: tuple[str, ...] = (),
    context: dict | None = None,
) -> None:
    engine = session.engine
    if not hasattr(engine, "_p2_sb29_stk_seq"):
        engine._p2_sb29_stk_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb29_stk_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb29_stk_seq  # type: ignore[attr-defined]
    item = StackItem(
        stack_id=f"sb29-stk-{seq:04d}",
        ref=f"stack-{seq:04d}",
        kind=kind,
        controller=controller,
        label=source_card.printed_name or source_card.ref,
        card_object_id=source_card.object_id if kind == "spell" else None,
        source_object_id=source_card.object_id,
        semantic_key=program.key,
        targets=list(targets),
        context={
            **(context or {}),
            "source_logical_object_id": source_card.logical_object_id,
        },
    )
    engine.state.stack.append(item)
    engine._grant_priority(engine.state.active_player)
    _resolve_all_stack(session)


class P2Sb29CompileAndGatingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_all_four_nodes_and_fails_closed_without_trust(self) -> None:
        default_reg = load_default_capability_registry()
        for name, oid, expected_templates in (
            (LAST_NIGHT_NAME, LAST_NIGHT_ORACLE_ID, (LAST_NIGHT_TEMPLATE_ID,)),
            (MEMORY_WORM_NAME, MEMORY_WORM_ORACLE_ID, (MEMORY_WORM_TEMPLATE_ID,)),
            (MISSY_NAME, MISSY_ORACLE_ID, (MISSY_RETURN_TEMPLATE_ID, MISSY_END_STEP_TEMPLATE_ID)),
        ):
            rec = self.db.lookup(name)
            self.assertEqual(rec.oracle_id, oid)
            compiled = compile_oracle_card(rec)
            nodes = compiled.faces[0].nodes
            self.assertEqual(tuple(n.template_id for n in nodes), expected_templates)
            for node in nodes:
                self.assertTrue(node.lowerable)
                ops = [e.get("op") for e in node.effects]
                self.assertTrue(all(op in P2_B2_14_OPS for op in ops))

        # Fail-closed check: default registry does NOT trust the 4 new capabilities.
        sem = SemanticRegistry()
        records = [self.db.lookup(n) for n in (LAST_NIGHT_NAME, MEMORY_WORM_NAME, MISSY_NAME)]
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        for oid in _TARGET_ORACLE_IDS:
            for prog in sem.programs_for_oracle(oid):
                self.assertNotEqual(
                    prog.trust_level,
                    "trusted",
                    f"{prog.key} must remain untrusted without promotion",
                )


class P2Sb29LastNightTogetherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.session, _ = _build_session(self.db, seed=2901)
        self.engine = self.session.engine

    def test_last_night_together_untaps_counters_keywords_and_schedules_extra_combat(self) -> None:
        c1 = _spawn_card(self.engine, self.db, "Isamaru, Hound of Konda", "A", "battlefield", tapped=True)
        c2 = _spawn_card(self.engine, self.db, "Grizzly Bears", "A", "battlefield", tapped=True)
        other = _spawn_card(self.engine, self.db, "Savannah Lions", "A", "battlefield", tapped=False)
        spell = _spawn_card(self.engine, self.db, LAST_NIGHT_NAME, "A", "stack")
        prog = _program_for_template(self.engine, LAST_NIGHT_ORACLE_ID, LAST_NIGHT_TEMPLATE_ID)

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=spell,
            program=prog,
            kind="spell",
            targets=(c1.ref, c2.ref),
        )

        self.assertFalse(c1.tapped)
        self.assertFalse(c2.tapped)
        self.assertEqual(c1.counters.get("+1/+1"), 2)
        self.assertEqual(c2.counters.get("+1/+1"), 2)
        self.assertEqual(other.counters.get("+1/+1", 0), 0)
        for target in (c1, c2):
            kws = {k.casefold() for k in self.engine._effective_card_data(target).get("keywords", ())}
            self.assertTrue({"vigilance", "indestructible", "haste"} <= kws)
        self.assertIsNotNone(self.engine.state.main_phase_extra_combats)

    def test_last_night_together_forbids_unchosen_creatures_during_extra_combat(self) -> None:
        c1 = _spawn_card(self.engine, self.db, "Isamaru, Hound of Konda", "A", "battlefield", tapped=True)
        c2 = _spawn_card(self.engine, self.db, "Grizzly Bears", "A", "battlefield", tapped=True)
        unchosen = _spawn_card(self.engine, self.db, "Savannah Lions", "A", "battlefield", tapped=False)
        spell = _spawn_card(self.engine, self.db, LAST_NIGHT_NAME, "A", "stack")
        prog = _program_for_template(self.engine, LAST_NIGHT_ORACLE_ID, LAST_NIGHT_TEMPLATE_ID)

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=spell,
            program=prog,
            kind="spell",
            targets=(c1.ref, c2.ref),
        )

        # Advance into the scheduled extra combat phase.
        self.engine.turn_steps._next_main_phase_insertion()
        self.assertFalse(last_night_together_attack_prohibits(self.engine.state, c1))
        self.assertFalse(last_night_together_attack_prohibits(self.engine.state, c2))
        self.assertTrue(last_night_together_attack_prohibits(self.engine.state, unchosen))
        self.assertIsNone(self.engine._attack_declaration_error(c1, "A"))
        self.assertIsNotNone(self.engine._attack_declaration_error(unchosen, "A"))

    def test_last_night_together_partial_target_legality(self) -> None:
        c1 = _spawn_card(self.engine, self.db, "Isamaru, Hound of Konda", "A", "battlefield", tapped=True)
        c2 = _spawn_card(self.engine, self.db, "Grizzly Bears", "A", "graveyard")
        spell = _spawn_card(self.engine, self.db, LAST_NIGHT_NAME, "A", "stack")
        prog = _program_for_template(self.engine, LAST_NIGHT_ORACLE_ID, LAST_NIGHT_TEMPLATE_ID)

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=spell,
            program=prog,
            kind="spell",
            targets=(c1.ref, c2.ref),
        )
        self.assertFalse(c1.tapped)
        self.assertEqual(c1.counters.get("+1/+1"), 2)
        self.assertEqual(c2.counters.get("+1/+1", 0), 0)

    def test_last_night_together_no_extra_combat_outside_main_phase(self) -> None:
        self.engine.state.phase = "combat"
        self.engine.state.step = "declare_attackers"
        c1 = _spawn_card(self.engine, self.db, "Isamaru, Hound of Konda", "A", "battlefield", tapped=True)
        c2 = _spawn_card(self.engine, self.db, "Grizzly Bears", "A", "battlefield", tapped=True)
        spell = _spawn_card(self.engine, self.db, LAST_NIGHT_NAME, "A", "stack")
        prog = _program_for_template(self.engine, LAST_NIGHT_ORACLE_ID, LAST_NIGHT_TEMPLATE_ID)

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=spell,
            program=prog,
            kind="spell",
            targets=(c1.ref, c2.ref),
        )
        self.assertEqual(c1.counters.get("+1/+1"), 2)
        self.assertIsNone(self.engine.state.main_phase_extra_combats)

    def test_last_night_together_replay_determinism(self) -> None:
        sess, _ = _build_session(self.db, seed=2902)
        eng = sess.engine
        c1 = _spawn_card(eng, self.db, "Isamaru, Hound of Konda", "A", "battlefield", tapped=True)
        c2 = _spawn_card(eng, self.db, "Grizzly Bears", "A", "battlefield", tapped=True)
        spell = _spawn_card(eng, self.db, LAST_NIGHT_NAME, "A", "stack")
        prog = _program_for_template(eng, LAST_NIGHT_ORACLE_ID, LAST_NIGHT_TEMPLATE_ID)
        saved_state = copy.deepcopy(eng.state)

        def _run() -> str:
            c1_cur = eng.state.cards[c1.object_id]
            c2_cur = eng.state.cards[c2.object_id]
            spell_cur = eng.state.cards[spell.object_id]
            _push_and_resolve(
                sess,
                controller="A",
                source_card=spell_cur,
                program=prog,
                kind="spell",
                targets=(c1_cur.ref, c2_cur.ref),
            )
            return authoritative_state_hash(eng.state)

        h1 = _run()
        _restore_state(eng, saved_state)
        h2 = _run()
        self.assertEqual(h1, h2)


class P2Sb29MemoryWormTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.session, _ = _build_session(self.db, seed=2903)
        self.engine = self.session.engine

    def test_memory_worm_triggers_from_exile_damage_discard_draw_counter(self) -> None:
        worm = _spawn_card(self.engine, self.db, MEMORY_WORM_NAME, "A", "battlefield")
        _clear_hand_to_library(self.engine, "B")
        h1 = _spawn_card(self.engine, self.db, "Plains", "B", "hand")
        h2 = _spawn_card(self.engine, self.db, "Mountain", "B", "hand")
        _spawn_card(self.engine, self.db, "Island", "B", "library")
        prog = _program_for_template(self.engine, MEMORY_WORM_ORACLE_ID, MEMORY_WORM_TEMPLATE_ID)
        self.assertEqual([e.get("op") for e in prog.effects], [MEMORY_WORM_DAMAGE_OP, MEMORY_WORM_DISCARD_OP])

        # Verify event_condition matches non-hand and rejects hand / opponent casts.
        self.assertTrue(
            semantic_event_condition_matches(
                self.engine, prog.event_condition, source=worm, context={"controller": "A", "from": "exile"},
            )
        )
        self.assertFalse(
            semantic_event_condition_matches(
                self.engine, prog.event_condition, source=worm, context={"controller": "A", "from": "hand"},
            )
        )
        self.assertFalse(
            semantic_event_condition_matches(
                self.engine, prog.event_condition, source=worm, context={"controller": "B", "from": "exile"},
            )
        )

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=worm,
            program=prog,
            kind="triggered_ability",
            targets=("B",),
        )
        # Damage applied immediately before discard pause.
        self.assertEqual(self.engine.state.players["B"].life, 38)
        self.assertIsNotNone(self.engine.state.pending_decision)
        self.assertEqual(self.session.pending_principals(), ["pilot:B"])
        res = self.session.act("pilot:B", {"action_id": "choose", "cards": [h1.ref]})
        self.assertTrue(res.ok, res.summary)
        _resolve_all_stack(self.session)

        self.assertEqual(h1.zone, "graveyard")
        self.assertEqual(h2.zone, "hand")
        self.assertEqual(len(self.engine.state.players["B"].zones["hand"]), 2)
        self.assertEqual(worm.counters.get("+1/+1"), 1)

    def test_memory_worm_does_not_trigger_from_hand(self) -> None:
        worm = _spawn_card(self.engine, self.db, MEMORY_WORM_NAME, "A", "battlefield")
        prog = _program_for_template(self.engine, MEMORY_WORM_ORACLE_ID, MEMORY_WORM_TEMPLATE_ID)
        self.assertFalse(
            semantic_event_condition_matches(
                self.engine, prog.event_condition, source=worm, context={"controller": "A", "from": "hand"},
            )
        )

    def test_memory_worm_empty_hand_skips_discard_still_draws_and_counters(self) -> None:
        worm = _spawn_card(self.engine, self.db, MEMORY_WORM_NAME, "A", "battlefield")
        _clear_hand_to_library(self.engine, "B")
        _spawn_card(self.engine, self.db, "Island", "B", "library")
        prog = _program_for_template(self.engine, MEMORY_WORM_ORACLE_ID, MEMORY_WORM_TEMPLATE_ID)

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=worm,
            program=prog,
            kind="triggered_ability",
            targets=("B",),
        )
        self.assertEqual(self.engine.state.players["B"].life, 38)
        self.assertEqual(len(self.engine.state.players["B"].zones["hand"]), 1)
        self.assertEqual(worm.counters.get("+1/+1"), 1)

    def test_memory_worm_leaves_battlefield_still_damages_and_loots(self) -> None:
        worm = _spawn_card(self.engine, self.db, MEMORY_WORM_NAME, "A", "battlefield")
        _clear_hand_to_library(self.engine, "B")
        only_hand = _spawn_card(self.engine, self.db, "Plains", "B", "hand")
        _spawn_card(self.engine, self.db, "Island", "B", "library")
        prog = _program_for_template(self.engine, MEMORY_WORM_ORACLE_ID, MEMORY_WORM_TEMPLATE_ID)
        ZoneTransitionOwner(self.engine).move_card(
            worm.object_id, "graveyard", reason="removal", transition_kind=ZoneTransitionKind.ORDINARY,
        )

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=worm,
            program=prog,
            kind="triggered_ability",
            targets=("B",),
        )
        self.assertEqual(self.engine.state.players["B"].life, 38)
        self.assertEqual(only_hand.zone, "graveyard")
        self.assertEqual(len(self.engine.state.players["B"].zones["hand"]), 1)
        self.assertEqual(worm.counters.get("+1/+1", 0), 0)

    def test_memory_worm_replay_determinism(self) -> None:
        sess, _ = _build_session(self.db, seed=2904)
        eng = sess.engine
        worm = _spawn_card(eng, self.db, MEMORY_WORM_NAME, "A", "battlefield")
        _clear_hand_to_library(eng, "B")
        _spawn_card(eng, self.db, "Plains", "B", "hand")
        _spawn_card(eng, self.db, "Island", "B", "library")
        prog = _program_for_template(eng, MEMORY_WORM_ORACLE_ID, MEMORY_WORM_TEMPLATE_ID)
        saved_state = copy.deepcopy(eng.state)

        def _run() -> str:
            worm_cur = eng.state.cards[worm.object_id]
            _push_and_resolve(
                sess,
                controller="A",
                source_card=worm_cur,
                program=prog,
                kind="triggered_ability",
                targets=("B",),
            )
            return authoritative_state_hash(eng.state)

        h1 = _run()
        _restore_state(eng, saved_state)
        h2 = _run()
        self.assertEqual(h1, h2)


class P2Sb29MissyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())
        self.session, _ = _build_session(self.db, seed=2905)
        self.engine = self.session.engine

    def test_missy_returns_dead_nonartifact_creature_face_down_tapped_cyberman(self) -> None:
        missy = _spawn_card(self.engine, self.db, MISSY_NAME, "A", "battlefield")
        victim = _spawn_card(self.engine, self.db, "Grizzly Bears", "B", "battlefield")
        ZoneTransitionOwner(self.engine).move_card(
            victim.object_id, "graveyard", reason="destroy", transition_kind=ZoneTransitionKind.ORDINARY,
        )
        prog = _program_for_template(self.engine, MISSY_ORACLE_ID, MISSY_RETURN_TEMPLATE_ID)
        self.assertEqual([e.get("op") for e in prog.effects], [MISSY_RETURN_OP])

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=missy,
            program=prog,
            kind="triggered_ability",
            context={
                "card": victim.ref,
                "card_object_identity": victim.logical_object_id,
                "card_zone_change_counter": victim.zone_change_counter,
                "token": False,
            },
        )
        self.assertEqual(victim.zone, "battlefield")
        self.assertEqual(victim.controller, "A")
        self.assertTrue(victim.face_down)
        self.assertTrue(victim.tapped)
        self.assertNotIn(MANIFEST_MARKER, victim.annotations)
        self.assertTrue(
            any(
                eff.effect_id == f"{CYBERSHIP_EFFECT_PREFIX}{victim.logical_object_id}"
                for eff in self.engine.state.continuous_effects
            )
        )

    def test_missy_face_down_privacy_owner_cannot_inspect(self) -> None:
        missy = _spawn_card(self.engine, self.db, MISSY_NAME, "A", "battlefield")
        victim = _spawn_card(self.engine, self.db, "Grizzly Bears", "B", "battlefield")
        ZoneTransitionOwner(self.engine).move_card(
            victim.object_id, "graveyard", reason="destroy", transition_kind=ZoneTransitionKind.ORDINARY,
        )
        prog = _program_for_template(self.engine, MISSY_ORACLE_ID, MISSY_RETURN_TEMPLATE_ID)
        _push_and_resolve(
            self.session,
            controller="A",
            source_card=missy,
            program=prog,
            kind="triggered_ability",
            context={
                "card": victim.ref,
                "card_object_identity": victim.logical_object_id,
                "card_zone_change_counter": victim.zone_change_counter,
                "token": False,
            },
        )
        proj = StateProjector(self.engine.card_db, self.engine.state)
        self.assertTrue(proj._card_visible(victim, "pilot:A"))
        self.assertFalse(proj._card_visible(victim, "pilot:B"))
        self.assertFalse(proj._card_visible(victim, "pilot:C"))

    def test_missy_ignores_artifact_creatures_self_and_tokens(self) -> None:
        missy = _spawn_card(self.engine, self.db, MISSY_NAME, "A", "battlefield")
        prog = _program_for_template(self.engine, MISSY_ORACLE_ID, MISSY_RETURN_TEMPLATE_ID)
        self.assertFalse(
            semantic_event_condition_matches(
                self.engine,
                prog.event_condition,
                source=missy,
                context={"types": ["artifact", "creature"], "card": "other-ref"},
            )
        )
        self.assertFalse(
            semantic_event_condition_matches(
                self.engine,
                prog.event_condition,
                source=missy,
                context={"types": ["creature"], "card": missy.ref},
            )
        )

    def test_missy_no_return_if_card_left_graveyard(self) -> None:
        missy = _spawn_card(self.engine, self.db, MISSY_NAME, "A", "battlefield")
        victim = _spawn_card(self.engine, self.db, "Grizzly Bears", "B", "battlefield")
        ZoneTransitionOwner(self.engine).move_card(
            victim.object_id, "graveyard", reason="destroy", transition_kind=ZoneTransitionKind.ORDINARY,
        )
        stale_zcc = victim.zone_change_counter
        ZoneTransitionOwner(self.engine).move_card(
            victim.object_id, "exile", reason="gravehate", transition_kind=ZoneTransitionKind.ORDINARY,
        )
        prog = _program_for_template(self.engine, MISSY_ORACLE_ID, MISSY_RETURN_TEMPLATE_ID)
        _push_and_resolve(
            self.session,
            controller="A",
            source_card=missy,
            program=prog,
            kind="triggered_ability",
            context={
                "card": victim.ref,
                "card_object_identity": victim.logical_object_id,
                "card_zone_change_counter": stale_zcc,
                "token": False,
            },
        )
        self.assertEqual(victim.zone, "exile")

    def test_missy_end_step_villainous_choices_sequential_in_turn_order(self) -> None:
        missy = _spawn_card(self.engine, self.db, MISSY_NAME, "A", "battlefield")
        _spawn_card(self.engine, self.db, "Solemn Simulacrum", "A", "battlefield")
        _spawn_card(self.engine, self.db, "Myr Battlesphere", "A", "battlefield")
        _spawn_card(self.engine, self.db, "Plains", "A", "library")
        _spawn_card(self.engine, self.db, "Island", "A", "library")
        prog = _program_for_template(self.engine, MISSY_ORACLE_ID, MISSY_END_STEP_TEMPLATE_ID)
        self.assertEqual([e.get("op") for e in prog.effects], [MISSY_END_STEP_OP])

        _push_and_resolve(
            self.session,
            controller="A",
            source_card=missy,
            program=prog,
            kind="triggered_ability",
        )
        # B chooses first in turn order -> takes 2 damage immediately.
        self.assertEqual(self.session.pending_principals(), ["pilot:B"])
        res_b = self.session.act("pilot:B", {"action_id": "choose", "choice": "damage"})
        self.assertTrue(res_b.ok, res_b.summary)
        self.assertEqual(self.engine.state.players["B"].life, 38)

        # C chooses second -> A draws 1 card and chaos ensues immediately.
        self.assertEqual(self.session.pending_principals(), ["pilot:C"])
        hand_before = len(self.engine.state.players["A"].zones["hand"])
        res_c = self.session.act("pilot:C", {"action_id": "choose", "choice": "draw_chaos"})
        self.assertTrue(res_c.ok, res_c.summary)
        self.assertEqual(len(self.engine.state.players["A"].zones["hand"]), hand_before + 1)

        # D chooses third -> takes 2 damage.
        self.assertEqual(self.session.pending_principals(), ["pilot:D"])
        res_d = self.session.act("pilot:D", {"action_id": "choose", "choice": "damage"})
        self.assertTrue(res_d.ok, res_d.summary)
        _resolve_all_stack(self.session)
        self.assertEqual(self.engine.state.players["D"].life, 38)
        self.assertTrue(any(ev.code == "chaos.ensues" for ev in self.engine.state.events))

    def test_missy_end_step_damage_option_legal_with_zero_artifact_creatures(self) -> None:
        missy = _spawn_card(self.engine, self.db, MISSY_NAME, "A", "battlefield")
        prog = _program_for_template(self.engine, MISSY_ORACLE_ID, MISSY_END_STEP_TEMPLATE_ID)
        _push_and_resolve(
            self.session,
            controller="A",
            source_card=missy,
            program=prog,
            kind="triggered_ability",
        )
        for opp in ("B", "C", "D"):
            self.assertEqual(self.session.pending_principals(), [f"pilot:{opp}"])
            res = self.session.act(f"pilot:{opp}", {"action_id": "choose", "choice": "damage"})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual(self.engine.state.players[opp].life, 40)

    def test_missy_replay_determinism(self) -> None:
        sess, _ = _build_session(self.db, seed=2906)
        eng = sess.engine
        missy = _spawn_card(eng, self.db, MISSY_NAME, "A", "battlefield")
        victim = _spawn_card(eng, self.db, "Grizzly Bears", "B", "battlefield")
        ZoneTransitionOwner(eng).move_card(
            victim.object_id, "graveyard", reason="destroy", transition_kind=ZoneTransitionKind.ORDINARY,
        )
        prog = _program_for_template(eng, MISSY_ORACLE_ID, MISSY_RETURN_TEMPLATE_ID)
        saved_state = copy.deepcopy(eng.state)

        def _run() -> str:
            missy_cur = eng.state.cards[missy.object_id]
            victim_cur = eng.state.cards[victim.object_id]
            _push_and_resolve(
                sess,
                controller="A",
                source_card=missy_cur,
                program=prog,
                kind="triggered_ability",
                context={
                    "card": victim_cur.ref,
                    "card_object_identity": victim_cur.logical_object_id,
                    "card_zone_change_counter": victim_cur.zone_change_counter,
                    "token": False,
                },
            )
            return authoritative_state_hash(eng.state)

        h1 = _run()
        _restore_state(eng, saved_state)
        h2 = _run()
        self.assertEqual(h1, h2)
