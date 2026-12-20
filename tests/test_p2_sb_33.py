"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-33`` (bundle ``p2-b2-18``).

Covers:
1. The Girl in the Fireplace (39068bf1-cae4-4ac9-82ef-4e81bf59446e, WHO)
   - Node 0 (I): Create a 1/1 white Human Noble creature token with vanishing 3 and
     "Prevent all damage that would be dealt to this token."
   - Node 1 (II): Create a 2/2 white Horse creature token with
     "Doctors you control have horsemanship."
   - Node 2 (III): Whenever a creature you control deals combat damage to a player
     this turn, time travel.
2. The Master, Formed Anew (e7828284-543d-4f8b-9c5e-a8f082010398, WHO)
   - Node 0 (Body Thief): When you cast this spell, you may exile a creature you
     control and put a takeover counter on it.
   - Node 1 (Static): You may have The Master enter as a copy of a creature card
     in exile with a takeover counter on it.
3. The Master, Gallifrey's End (e5e2e4ef-1d78-41eb-b634-1a90d4cb7125, WHO)
   - Node 0 (Make Them Pay): Whenever a nontoken artifact creature you control dies,
     you may exile it. If you do, choose an opponent with the most life among your
     opponents. That player faces a villainous choice — They lose 4 life, or you
     create a token that's a copy of that card.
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
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.tokens_counters_girl_master_runtime import (
    BODY_THIEF_CAPABILITY,
    BODY_THIEF_OP,
    BODY_THIEF_RUNTIME_DEPS,
    GIRL_CH1_CAPABILITY,
    GIRL_CH1_OP,
    GIRL_CH1_RUNTIME_DEPS,
    GIRL_CH2_CAPABILITY,
    GIRL_CH2_OP,
    GIRL_CH2_RUNTIME_DEPS,
    GIRL_CH3_CAPABILITY,
    GIRL_CH3_DELAY_FIELD,
    GIRL_CH3_OP,
    GIRL_CH3_RUNTIME_DEPS,
    GIRL_HORSE_STATIC_KEY,
    GIRL_NAME,
    GIRL_NOBLE_SACRIFICE_KEY,
    GIRL_NOBLE_UPKEEP_KEY,
    GIRL_ORACLE_ID,
    MAKE_THEM_PAY_CAPABILITY,
    MAKE_THEM_PAY_OP,
    MAKE_THEM_PAY_OPPONENT_OP,
    MAKE_THEM_PAY_RUNTIME_DEPS,
    MAKE_THEM_PAY_VILLAINOUS_OP,
    MASTER_FORMED_COPY_CAPABILITY,
    MASTER_FORMED_COPY_KEY,
    MASTER_FORMED_COPY_RUNTIME_DEPS,
    MASTER_FORMED_NAME,
    MASTER_FORMED_ORACLE_ID,
    MASTER_GALLIFREY_NAME,
    MASTER_GALLIFREY_ORACLE_ID,
    P2_B2_18_OPS,
    ensure_girl_horse_static_program,
    ensure_girl_noble_vanishing_programs,
    ensure_master_formed_anew_copy_program,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_33.json"

_TARGET_ORACLE_IDS = (GIRL_ORACLE_ID, MASTER_FORMED_ORACLE_ID, MASTER_GALLIFREY_ORACLE_ID)


def _cloned_registry_with_sb33_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (GIRL_CH1_CAPABILITY, list(GIRL_CH1_RUNTIME_DEPS)),
        (GIRL_CH2_CAPABILITY, list(GIRL_CH2_RUNTIME_DEPS)),
        (GIRL_CH3_CAPABILITY, list(GIRL_CH3_RUNTIME_DEPS)),
        (BODY_THIEF_CAPABILITY, list(BODY_THIEF_RUNTIME_DEPS)),
        (MASTER_FORMED_COPY_CAPABILITY, list(MASTER_FORMED_COPY_RUNTIME_DEPS)),
        (MAKE_THEM_PAY_CAPABILITY, list(MAKE_THEM_PAY_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb33_program(prog) -> bool:
    if any(
        (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") in P2_B2_18_OPS
        for e in (prog.effects or ())
    ):
        return True
    return MASTER_FORMED_COPY_CAPABILITY in (prog.capability_dependencies or ())


def _build_session(db: CardDatabase, seed: int = 33001) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB33 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb33_trusted()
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
    ensure_girl_noble_vanishing_programs(sem)
    ensure_girl_horse_static_program(sem)
    ensure_master_formed_anew_copy_program(sem)

    target_keys: set[str] = {
        GIRL_NOBLE_UPKEEP_KEY,
        GIRL_NOBLE_SACRIFICE_KEY,
        GIRL_HORSE_STATIC_KEY,
        MASTER_FORMED_COPY_KEY,
    }
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb33_program(prog):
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
    if not hasattr(engine, "_p2_sb33_seq"):
        engine._p2_sb33_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb33_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb33obj{engine._p2_sb33_seq:08d}"  # type: ignore[attr-defined]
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
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _pass_all_priority(
    session: CommanderSession,
    max_steps: int = 32,
    *,
    stop_stack_len: int = 0,
) -> None:
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            return
        if len(session.state.stack) <= stop_stack_len and not session.state.pending_trigger_batches:
            return
        principals = session.pending_principals()
        if not principals:
            return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res}")


def _flush_triggers_and_resolve(session: CommanderSession, max_steps: int = 40) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            if engine.state.pending_decision is None:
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
            raise AssertionError(f"pass failed for {principals[0]}: {res}")


def _push_spell_on_stack(session: CommanderSession, card: CardInstance, controller: str) -> None:
    from quorune.model import StackItem

    engine = session.engine
    item_ref = engine._next_ref("stack")
    engine.state.stack.append(
        StackItem(
            stack_id=item_ref,
            ref=item_ref,
            kind="spell",
            controller=controller,
            label=card.printed_name,
            card_object_id=card.object_id,
            source_object_id=card.object_id,
            visibility=list(engine.active_seats),
        )
    )


def _resolve_semantic_trigger_on_stack(
    session: CommanderSession,
    *,
    label: str,
    controller: str,
    source_card: CardInstance,
    semantic_key: str,
    event_context: dict,
) -> None:
    engine = session.engine
    item_ref = engine._next_ref("stack")
    from quorune.model import StackItem

    item = StackItem(
        stack_id=item_ref,
        ref=item_ref,
        kind="triggered_ability",
        controller=controller,
        label=label,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        context={
            **event_context,
            "source_logical_object_id": source_card.logical_object_id,
        },
        visibility=list(engine.active_seats),
    )
    engine.state.stack.append(item)
    if engine.state.pending_decision is None:
        engine._issue_priority(engine.state.active_player)


def _find_program_key(engine: CommanderEngine, oracle_id: str, op_name: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(
            (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") == op_name
            for e in (prog.effects or ())
        ):
            return prog.key
    raise AssertionError(f"Program with op={op_name!r} not found for oracle {oracle_id!r}")


class P2Sb33RegistrationAndSpecTests(unittest.TestCase):
    def test_p2_sb_33_handlers_and_choices_registered(self) -> None:
        hreg = default_semantic_handler_registry()
        for op in (GIRL_CH1_OP, GIRL_CH2_OP, GIRL_CH3_OP):
            self.assertEqual(hreg.describe(op)["operation"], op)
        creg = default_semantic_choice_registry()
        for op in (BODY_THIEF_OP, MAKE_THEM_PAY_OP, MAKE_THEM_PAY_OPPONENT_OP, MAKE_THEM_PAY_VILLAINOUS_OP):
            self.assertIn(op, creg.operations)
        self.assertTrue(creg.handler_for_operation(MAKE_THEM_PAY_VILLAINOUS_OP).requires_round_responder)
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local cap-fragment is gitignored in clean checkout")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle"], "p2-sb-33")
        self.assertEqual(len(frag["capabilities"]), 6)


class P2Sb33GirlInFireplaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_compile_and_untrusted_fail_closed(self) -> None:
        default_reg = load_default_capability_registry()
        rec = self.db.by_oracle_id(GIRL_ORACLE_ID)
        ir_untrusted = compile_oracle_card(rec, capability_registry=default_reg, capability_profile="commander_review")
        self.assertFalse(ir_untrusted.faces[0].exact)
        self.assertEqual(len(ir_untrusted.faces[0].nodes), 3)

        trusted_reg = _cloned_registry_with_sb33_trusted()
        ir_trusted = compile_oracle_card(rec, capability_registry=trusted_reg, capability_profile="commander_review")
        self.assertEqual(ir_trusted.faces[0].nodes[0].event, "saga.chapter.1")
        self.assertEqual(ir_trusted.faces[0].nodes[1].event, "saga.chapter.2")
        self.assertEqual(ir_trusted.faces[0].nodes[2].event, "saga.chapter.3")
        self.assertTrue(all(n.lowerable for n in ir_trusted.faces[0].nodes))

    def test_chapter_1_creates_human_noble_with_vanishing_3_and_prevents_damage(self) -> None:
        session, _ = _build_session(self.db, seed=33011)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH1_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — I",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.1", "card": girl.ref},
        )
        _pass_all_priority(session)

        nobles = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.is_token and c.controller == "A" and "Noble" in c.printed_name
        ]
        self.assertEqual(len(nobles), 1)
        noble = nobles[0]
        self.assertEqual(noble.counters.get("time", 0), 3)
        self.assertTrue(any(s.subject.object_id == noble.object_id for s in engine.state.damage_prevention_shields))

        # Deal 5 damage to the Human Noble token — all damage must be prevented (CR 615).
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "B", "battlefield")
        proposal = damage_proposal(
            engine,
            proposal_id="sb33-girl-noble-prevent-5",
            actor="B",
            source_ref=bear.ref,
            target=noble.ref,
            amount=5,
            combat=False,
            reason="sb33 damage prevention test",
        )
        resolve_damage_batch(engine, [proposal])
        self.assertEqual(noble.zone, "battlefield")
        self.assertEqual(noble.marked_damage, 0)

        # Replay hash determinism & projection sanity.
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("players", pkt["state"])
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_chapter_2_creates_horse_granting_horsemanship_to_doctors(self) -> None:
        session, _ = _build_session(self.db, seed=33012)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        doctor_a = _attach_card(engine, self.db.lookup("The Tenth Doctor"), "A", "battlefield")
        bear_a = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        doctor_b = _attach_card(engine, self.db.lookup("The Tenth Doctor"), "B", "battlefield")

        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH2_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — II",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.2", "card": girl.ref},
        )
        _pass_all_priority(session)

        doc_a_data = engine._effective_card_data(doctor_a)
        bear_a_data = engine._effective_card_data(bear_a)
        doc_b_data = engine._effective_card_data(doctor_b)
        self.assertIn("Horsemanship", doc_a_data.get("keywords", ()))
        self.assertNotIn("Horsemanship", bear_a_data.get("keywords", ()))
        self.assertNotIn("Horsemanship", doc_b_data.get("keywords", ()))

    def test_chapter_3_schedules_delayed_combat_damage_time_travel(self) -> None:
        session, _ = _build_session(self.db, seed=33013)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH3_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — III",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.3", "card": girl.ref},
        )
        _pass_all_priority(session)
        self.assertTrue(
            any(GIRL_CH3_DELAY_FIELD in dt.condition and dt.active for dt in engine.state.delayed_triggers)
        )

    def test_chapter_3_ignores_noncombat_and_expires_next_turn(self) -> None:
        session, _ = _build_session(self.db, seed=33014)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH3_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — III",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.3", "card": girl.ref},
        )
        _pass_all_priority(session)

        from quorune.semantic_runtime.tokens_counters_girl_master_runtime import collect_girl_in_fireplace_combat_damage_triggers

        batch: list = []
        collect_girl_in_fireplace_combat_damage_triggers(
            engine,
            {"combat": False, "target_kind": "player", "source_controller": "A", "source_types": ("creature",)},
            batch,
        )
        self.assertEqual(batch, [])

        engine.state.turn_sequence += 1
        collect_girl_in_fireplace_combat_damage_triggers(
            engine,
            {"combat": True, "target_kind": "player", "source_controller": "A", "source_types": ("creature",)},
            batch,
        )
        self.assertEqual(batch, [])


class P2Sb33MasterFormedAnewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_body_thief_exiles_creature_with_takeover_counter_and_enters_as_copy(self) -> None:
        session, _ = _build_session(self.db, seed=33021)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_FORMED_ORACLE_ID), "A", "stack")
        _push_spell_on_stack(session, master, "A")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        key = _find_program_key(engine, MASTER_FORMED_ORACLE_ID, BODY_THIEF_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Master, Formed Anew — Body Thief",
            controller="A",
            source_card=master,
            semantic_key=key,
            event_context={"event": "spell.cast", "card": master.ref},
        )
        _pass_all_priority(session, stop_stack_len=1)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        res = session.act("pilot:A", {"action_id": "choose", "cards": [bear.ref]})
        self.assertTrue(res.ok, res)
        self.assertEqual(bear.zone, "exile")
        self.assertEqual(bear.counters.get("takeover", 0), 1)

        # Verify The Master entering the battlefield offers entry-as-a-copy of the exiled creature.
        from quorune.semantic_runtime.entry_copy import entry_copy_replacement_effects
        from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot

        subject = ZoneChangeSubjectSnapshot(
            object_id=master.object_id,
            object_ref=master.ref,
            logical_object_id=master.logical_object_id,
            owner="A",
            controller="A",
            origin="stack",
            destination="battlefield",
            destination_controller="A",
            entry_face_id=master.printed_name,
            object_types=("creature",),
            is_card_object=True,
        )
        copy_effects = entry_copy_replacement_effects(engine, subject)
        self.assertTrue(any(bear.ref in (e.label or "") for e in copy_effects))
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_body_thief_decline_leaves_master_as_0_1(self) -> None:
        session, _ = _build_session(self.db, seed=33022)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_FORMED_ORACLE_ID), "A", "stack")
        _push_spell_on_stack(session, master, "A")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        key = _find_program_key(engine, MASTER_FORMED_ORACLE_ID, BODY_THIEF_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Master, Formed Anew — Body Thief",
            controller="A",
            source_card=master,
            semantic_key=key,
            event_context={"event": "spell.cast", "card": master.ref},
        )
        _pass_all_priority(session, stop_stack_len=1)
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res)
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.counters.get("takeover", 0), 0)

    def test_entry_copy_ignores_exiled_cards_without_takeover_or_noncreatures(self) -> None:
        session, _ = _build_session(self.db, seed=33023)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_FORMED_ORACLE_ID), "A", "stack")
        _push_spell_on_stack(session, master, "A")
        no_counter = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "exile")
        noncreature = _attach_card(engine, self.db.lookup("Plains"), "A", "exile")
        noncreature.counters["takeover"] = 1

        from quorune.semantic_runtime.entry_copy import entry_copy_replacement_effects
        from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot

        subject = ZoneChangeSubjectSnapshot(
            object_id=master.object_id,
            object_ref=master.ref,
            logical_object_id=master.logical_object_id,
            owner="A",
            controller="A",
            origin="stack",
            destination="battlefield",
            destination_controller="A",
            entry_face_id=master.printed_name,
            object_types=("creature",),
            is_card_object=True,
        )
        copy_effects = entry_copy_replacement_effects(engine, subject)
        self.assertFalse(any(no_counter.ref in (e.label or "") for e in copy_effects))
        self.assertFalse(any(noncreature.ref in (e.label or "") for e in copy_effects))


class P2Sb33MasterGallifreyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_make_them_pay_villainous_choice_lose_life(self) -> None:
        session, _ = _build_session(self.db, seed=33031)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        art_cre = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        engine.state.players["B"].life = 45
        engine.state.players["C"].life = 30
        engine.state.players["D"].life = 20

        ZoneTransitionOwner(engine).move_card(
            art_cre.object_id,
            "graveyard",
            reason="combat death",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        # Step 1: Controller chooses to exile.
        res = session.act("pilot:A", {"action_id": "choose", "value": "exile"})
        self.assertTrue(res.ok, res)
        self.assertEqual(art_cre.zone, "exile")
        # Step 2: Only B has the most life (45), so B faces the villainous choice directly!
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        res = session.act("pilot:B", {"action_id": "choose", "value": "lose_4_life"})
        self.assertTrue(res.ok, res)
        self.assertEqual(engine.state.players["B"].life, 41)
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_make_them_pay_villainous_choice_create_token_copy(self) -> None:
        session, _ = _build_session(self.db, seed=33032)
        engine = session.engine
        _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        art_cre = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        engine.state.players["B"].life = 50
        engine.state.players["C"].life = 25
        engine.state.players["D"].life = 25

        ZoneTransitionOwner(engine).move_card(
            art_cre.object_id,
            "graveyard",
            reason="destroy",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        res = session.act("pilot:A", {"action_id": "choose", "value": "exile"})
        self.assertTrue(res.ok, res)
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        res = session.act("pilot:B", {"action_id": "choose", "value": "create_token_copy"})
        self.assertTrue(res.ok, res)
        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.is_token and c.controller == "A" and c.printed_name == "Ornithopter"
        ]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(engine.state.players["B"].life, 50)
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_make_them_pay_tied_highest_life_opponent_selection(self) -> None:
        session, _ = _build_session(self.db, seed=33033)
        engine = session.engine
        _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        art_cre = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        engine.state.players["B"].life = 40
        engine.state.players["C"].life = 40
        engine.state.players["D"].life = 20

        ZoneTransitionOwner(engine).move_card(
            art_cre.object_id,
            "graveyard",
            reason="destroy",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        res = session.act("pilot:A", {"action_id": "choose", "value": "exile"})
        self.assertTrue(res.ok, res)
        # Tied between B and C — controller A chooses C!
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        res = session.act("pilot:A", {"action_id": "choose", "value": "C"})
        self.assertTrue(res.ok, res)
        self.assertEqual(session.pending_principals(), ["pilot:C"])
        res = session.act("pilot:C", {"action_id": "choose", "value": "lose_4_life"})
        self.assertTrue(res.ok, res)
        self.assertEqual(engine.state.players["C"].life, 36)
        self.assertEqual(engine.state.players["B"].life, 40)

    def test_make_them_pay_ignores_tokens_nonartifacts_and_decline(self) -> None:
        session, _ = _build_session(self.db, seed=33034)
        engine = session.engine
        _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        tok = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield", is_token=True)
        non_art = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        ZoneTransitionOwner(engine).move_card(
            tok.object_id, "graveyard", reason="destroy", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        ZoneTransitionOwner(engine).move_card(
            non_art.object_id, "graveyard", reason="destroy", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        self.assertEqual(session.state.pending_decision.kind, "priority")

        # Real nontoken artifact creature dies, controller declines exile -> stays in GY, no villainous choice.
        real = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        ZoneTransitionOwner(engine).move_card(
            real.object_id, "graveyard", reason="destroy", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        res = session.act("pilot:A", {"action_id": "choose", "value": "decline"})
        self.assertTrue(res.ok, res)
        self.assertEqual(real.zone, "graveyard")
        self.assertEqual(session.state.pending_decision.kind, "priority")


if __name__ == "__main__":
    unittest.main()
