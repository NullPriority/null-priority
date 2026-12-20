"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-27`` (``p2-b2-12``).

Covers:
1. Death in Heaven (``f2bf5014-677a-4880-b926-d93457348bdc``, WHO)
   - I, II — Target player mills two cards, then exiles their graveyard.
   - III — Put all creature cards exiled with this enchantment onto the battlefield
     face down under your control. They're 2/2 Cyberman artifact creatures.
2. Displaced Dinosaurs (``bc0daba2-c51c-44b0-a4a3-806f2acd9aa6``, WHO)
   - As a historic permanent you control enters, it becomes a 7/7 Dinosaur creature
     in addition to its other types. (Artifacts, legendaries, and Sagas are historic.)
3. Doomsday Confluence (``01bc8bfa-2e46-4324-a848-cc68bc9330d0``, WHO)
   - Choose X. You may choose the same mode more than once.
     • Each player sacrifices a nonartifact creature of their choice.
     • Create a 3/3 black Dalek artifact creature token with menace.
     • Each opponent discards a card.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

import _quorune_rules_native  # noqa: F401
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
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
from quorune.semantic_runtime.bounce_exile_03_runtime import CYBERSHIP_EFFECT_PREFIX
from quorune.semantic_runtime.modal_spells_death_displaced_runtime import (
    DEATH_IN_HEAVEN_CH12_CAPABILITY,
    DEATH_IN_HEAVEN_CH12_OP,
    DEATH_IN_HEAVEN_CH12_RUNTIME_DEPS,
    DEATH_IN_HEAVEN_CH3_CAPABILITY,
    DEATH_IN_HEAVEN_CH3_OP,
    DEATH_IN_HEAVEN_CH3_RUNTIME_DEPS,
    DEATH_IN_HEAVEN_LINKED_SOURCE_KEY,
    DEATH_IN_HEAVEN_NAME,
    DEATH_IN_HEAVEN_ORACLE_ID,
    DISPLACED_DINOSAURS_CAPABILITY,
    DISPLACED_DINOSAURS_NAME,
    DISPLACED_DINOSAURS_OP,
    DISPLACED_DINOSAURS_ORACLE_ID,
    DISPLACED_DINOSAURS_RUNTIME_DEPS,
    DOOMSDAY_CONFLUENCE_CAPABILITY,
    DOOMSDAY_CONFLUENCE_NAME,
    DOOMSDAY_CONFLUENCE_OP,
    DOOMSDAY_CONFLUENCE_ORACLE_ID,
    DOOMSDAY_CONFLUENCE_RUNTIME_DEPS,
    MODE_CREATE_DALEK,
    MODE_DISCARD,
    MODE_SACRIFICE,
    P2_B2_12_CAPABILITIES,
    P2_B2_12_OPS,
    canonicalize_confluence_modes,
    copy_confluence_modes,
    ensure_death_in_heaven_chapter_programs,
    ensure_displaced_dinosaurs_program,
    ensure_doomsday_confluence_program,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.token_creation import create_tokens
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_27.json"

_TARGET_ORACLE_IDS = (
    DEATH_IN_HEAVEN_ORACLE_ID,
    DISPLACED_DINOSAURS_ORACLE_ID,
    DOOMSDAY_CONFLUENCE_ORACLE_ID,
)


def _cloned_registry_with_sb27_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    for cap_id, deps in (
        (DEATH_IN_HEAVEN_CH12_CAPABILITY, list(DEATH_IN_HEAVEN_CH12_RUNTIME_DEPS)),
        (DEATH_IN_HEAVEN_CH3_CAPABILITY, list(DEATH_IN_HEAVEN_CH3_RUNTIME_DEPS)),
        (DISPLACED_DINOSAURS_CAPABILITY, list(DISPLACED_DINOSAURS_RUNTIME_DEPS)),
        (DOOMSDAY_CONFLUENCE_CAPABILITY, list(DOOMSDAY_CONFLUENCE_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb27_program(prog) -> bool:
    return any(hasattr(e, "get") and e.get("op") in P2_B2_12_OPS for e in (prog.effects or ()))


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB27 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb27_trusted()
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
    ensure_death_in_heaven_chapter_programs(sem)
    ensure_displaced_dinosaurs_program(sem)
    ensure_doomsday_confluence_program(sem)

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb27_program(prog):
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
    if not hasattr(engine, "_p2_sb27_seq"):
        engine._p2_sb27_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb27_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb27obj{engine._p2_sb27_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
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
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    real_name: str,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(real_name)
    return _attach_card(engine, rec, seat, zone, ref=ref, is_token=is_token)


def _clear_zone(engine: CommanderEngine, seat: str, zone: str) -> None:
    for oid in list(engine.state.players[seat].zones[zone]):
        engine.state.cards.pop(oid, None)
    engine.state.players[seat].zones[zone].clear()


def _resolve_all_stack(session: CommanderSession, max_steps: int = 40) -> None:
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


def _push_and_resolve_item(
    session: CommanderSession,
    *,
    semantic_key: str,
    source_card: CardInstance,
    controller: str,
    label: str,
    kind: str = "triggered_ability",
    targets: tuple[str, ...] = (),
    modes: tuple[str, ...] = (),
    x_value: int | None = None,
    context: dict | None = None,
) -> None:
    engine = session.engine
    if not hasattr(engine, "_p2_sb27_stk_seq"):
        engine._p2_sb27_stk_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb27_stk_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb27_stk_seq  # type: ignore[attr-defined]
    ctx = dict(context or {})
    ctx.setdefault("source_logical_object_id", source_card.logical_object_id)
    item = StackItem(
        stack_id=f"sb27-stk-{seq:06d}",
        ref=f"stk-{seq:06d}",
        kind=kind,
        controller=controller,
        label=label,
        card_object_id=source_card.object_id if kind == "spell" else None,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        targets=list(targets),
        modes=list(modes),
        x_value=x_value,
        context=ctx,
    )
    engine.state.stack.append(item)
    engine._grant_priority(engine.state.active_player)
    _resolve_all_stack(session)


def _extract_legal_refs(payload: dict) -> tuple[str, ...]:
    schema = payload.get("choice_schema")
    if isinstance(schema, dict) and "legal_refs" in schema:
        return tuple(schema["legal_refs"])
    legal_actions = payload.get("legal_actions")
    if isinstance(legal_actions, dict):
        nested = legal_actions.get("choice_schema")
        if isinstance(nested, dict) and "legal_refs" in nested:
            return tuple(nested["legal_refs"])
    if isinstance(legal_actions, list):
        for act in legal_actions:
            if isinstance(act, dict):
                nested = act.get("choice_schema")
                if isinstance(nested, dict) and "legal_refs" in nested:
                    return tuple(nested["legal_refs"])
                if "legal_refs" in act:
                    return tuple(act["legal_refs"])
    return ()


def _drive_semantic_choices(session: CommanderSession, chooser_fn, *, max_steps: int = 20) -> list[str]:
    seen_actors: list[str] = []
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None or dec.kind != "semantic.choice":
            break
        principals = session.pending_principals()
        assert principals, f"No principal for decision {dec}"
        principal = principals[0]
        seat = principal.split(":", 1)[1] if ":" in principal else principal
        seen_actors.append(seat)
        actor_payload = dec.payload_by_actor.get(seat) or {}
        legal_refs = _extract_legal_refs(actor_payload)
        selected = chooser_fn(seat, actor_payload, legal_refs)
        res = session.act(principal, {"action_id": "choose", "cards": list(selected)})
        assert res.ok, f"Choice action failed for {principal}: {res.summary}"
        _resolve_all_stack(session)
    return seen_actors


class P2Sb27DeathInHeavenEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _chapter_key(self, engine: CommanderEngine, op: str, chapter: int | None = None) -> str:
        for prog in engine.semantics.programs_for_oracle(DEATH_IN_HEAVEN_ORACLE_ID):
            if chapter is not None and prog.event != f"saga.chapter.{chapter}":
                continue
            if any(hasattr(e, "get") and e.get("op") == op for e in (prog.effects or ())):
                return prog.key
        raise AssertionError(f"Missing Death in Heaven program op={op} chapter={chapter}")

    def test_death_in_heaven_ch1_ch2_mill_and_linked_exile_ch3_face_down_cybermen_with_privacy(self) -> None:
        def _run_once(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            eng = session.engine
            saga = _attach_card(eng, self.db.by_oracle_id(DEATH_IN_HEAVEN_ORACLE_ID), "A", "battlefield", ref="A-death-in-heaven")

            # Seed B's graveyard with a creature and a noncreature, and C's with a creature.
            b_crea = _add_card(eng, "Grizzly Bears", "B", "graveyard", ref="B-gy-bear")
            b_sorc = _add_card(eng, "Divination", "B", "graveyard", ref="B-gy-sorc")
            c_crea = _add_card(eng, "Llanowar Elves", "C", "graveyard", ref="C-gy-elf")
            b_lib_before = len(eng.state.players["B"].zones["library"])
            c_lib_before = len(eng.state.players["C"].zones["library"])

            ch1_key = self._chapter_key(eng, DEATH_IN_HEAVEN_CH12_OP, 1)
            ch2_key = self._chapter_key(eng, DEATH_IN_HEAVEN_CH12_OP, 2)
            ch3_key = self._chapter_key(eng, DEATH_IN_HEAVEN_CH3_OP, 3)

            _push_and_resolve_item(session, semantic_key=ch1_key, source_card=saga, controller="A", label="Death in Heaven I", targets=("B",))
            self.assertEqual(len(eng.state.players["B"].zones["library"]), b_lib_before - 2)
            self.assertEqual(len(eng.state.players["B"].zones["graveyard"]), 0)
            self.assertEqual(b_crea.zone, "exile")
            self.assertEqual(b_sorc.zone, "exile")
            self.assertEqual(b_crea.annotations.get(DEATH_IN_HEAVEN_LINKED_SOURCE_KEY), saga.logical_object_id)

            _push_and_resolve_item(session, semantic_key=ch2_key, source_card=saga, controller="A", label="Death in Heaven II", targets=("C",))
            self.assertEqual(len(eng.state.players["C"].zones["library"]), c_lib_before - 2)
            self.assertEqual(len(eng.state.players["C"].zones["graveyard"]), 0)
            self.assertEqual(c_crea.zone, "exile")
            self.assertEqual(c_crea.annotations.get(DEATH_IN_HEAVEN_LINKED_SOURCE_KEY), saga.logical_object_id)

            _push_and_resolve_item(session, semantic_key=ch3_key, source_card=saga, controller="A", label="Death in Heaven III")
            self.assertEqual(b_sorc.zone, "exile")
            self.assertEqual(b_crea.zone, "battlefield")
            self.assertEqual(c_crea.zone, "battlefield")
            for cyb in (b_crea, c_crea):
                self.assertTrue(cyb.face_down)
                self.assertEqual(cyb.controller, "A")
                self.assertNotIn(MANIFEST_MARKER, cyb.annotations)
                self.assertEqual(cyb.known_to, ["A"])
                self.assertEqual(cyb.revealed_to, [])
                eff = eng._effective_card_data(cyb)
                self.assertEqual(eff["name"], "")
                self.assertEqual(list(eff["colors"]), [])
                self.assertEqual(eng._numeric_stat(cyb.object_id, "power"), 2)
                self.assertEqual(eng._numeric_stat(cyb.object_id, "toughness"), 2)
                tl = eff["type_line"].lower()
                self.assertIn("artifact", tl)
                self.assertIn("cyberman", tl)
                self.assertIn("creature", tl)

            # Privacy check via StateProjector: controller A sees identity; owners B/C and D do not.
            proj = StateProjector(eng.card_db, eng.state)
            self.assertTrue(proj._card_visible(b_crea, "pilot:A"))
            self.assertFalse(proj._card_visible(b_crea, "pilot:B"))
            self.assertFalse(proj._card_visible(b_crea, "pilot:D"))
            self.assertTrue(proj._card_visible(c_crea, "pilot:A"))
            self.assertFalse(proj._card_visible(c_crea, "pilot:C"))

            # Verify authoritative state hash is well-formed and snapshot-deterministic.
            digest = authoritative_state_hash(eng.state)
            self.assertEqual(len(digest), 64)
            self.assertEqual(digest, authoritative_state_hash(copy.deepcopy(eng.state)))
            return digest

        _run_once(2701)

    def test_death_in_heaven_turn_face_up_ends_cyberman_effect(self) -> None:
        session, _ = _build_session(self.db, 2702)
        eng = session.engine
        saga = _attach_card(eng, self.db.by_oracle_id(DEATH_IN_HEAVEN_ORACLE_ID), "A", "battlefield")
        b_crea = _add_card(eng, "Serra Angel", "B", "graveyard", ref="B-gy-angel")

        _push_and_resolve_item(session, semantic_key=self._chapter_key(eng, DEATH_IN_HEAVEN_CH12_OP, 1), source_card=saga, controller="A", label="Death in Heaven I", targets=("B",))
        _push_and_resolve_item(session, semantic_key=self._chapter_key(eng, DEATH_IN_HEAVEN_CH3_OP, 3), source_card=saga, controller="A", label="Death in Heaven III")

        self.assertTrue(b_crea.face_down)
        prefix = f"{CYBERSHIP_EFFECT_PREFIX}{b_crea.logical_object_id}"
        self.assertTrue(any(e.effect_id == prefix for e in eng.state.continuous_effects))

        ZoneTransitionOwner(eng).turn_face_up(b_crea, viewers=tuple(eng.seats))
        self.assertFalse(b_crea.face_down)
        self.assertFalse(any(e.effect_id == prefix for e in eng.state.continuous_effects))
        eff = eng._effective_card_data(b_crea)
        self.assertEqual(eff["name"], "Serra Angel")
        self.assertEqual(eng._numeric_stat(b_crea.object_id, "power"), 4)
        self.assertEqual(eng._numeric_stat(b_crea.object_id, "toughness"), 4)
        self.assertNotIn("cyberman", eff["type_line"].lower())
        self.assertNotIn("artifact", eff["type_line"].lower())

    def test_death_in_heaven_blink_isolates_exile_and_ltb_keeps_cards_exiled(self) -> None:
        session, _ = _build_session(self.db, 2703)
        eng = session.engine
        saga = _attach_card(eng, self.db.by_oracle_id(DEATH_IN_HEAVEN_ORACLE_ID), "A", "battlefield")
        b_crea = _add_card(eng, "Grizzly Bears", "B", "graveyard", ref="B-exiled-bear")

        _push_and_resolve_item(session, semantic_key=self._chapter_key(eng, DEATH_IN_HEAVEN_CH12_OP, 1), source_card=saga, controller="A", label="Death in Heaven I", targets=("B",))
        self.assertEqual(b_crea.zone, "exile")

        old_logical = saga.logical_object_id
        owner = ZoneTransitionOwner(eng)
        owner.move_card(saga.object_id, "exile", reason="blink out", semantic_events=False, transition_kind=ZoneTransitionKind.ORDINARY)
        # Card exiled with Death in Heaven stays exiled when Saga leaves.
        self.assertEqual(b_crea.zone, "exile")
        owner.move_card(saga.object_id, "battlefield", controller="A", reason="blink in", semantic_events=False, transition_kind=ZoneTransitionKind.ORDINARY)
        self.assertNotEqual(saga.logical_object_id, old_logical)
        # New incarnation must NOT see card exiled by prior incarnation (CR 400.7).
        _push_and_resolve_item(session, semantic_key=self._chapter_key(eng, DEATH_IN_HEAVEN_CH3_OP, 3), source_card=saga, controller="A", label="Death in Heaven III")
        self.assertEqual(b_crea.zone, "exile")

    def test_death_in_heaven_dfc_enters_face_down_and_target_left_no_op(self) -> None:
        session, _ = _build_session(self.db, 2704)
        eng = session.engine
        saga = _attach_card(eng, self.db.by_oracle_id(DEATH_IN_HEAVEN_ORACLE_ID), "A", "battlefield")
        dfc = _add_card(eng, "Delver of Secrets // Insectile Aberration", "B", "graveyard", ref="B-gy-dfc")

        _push_and_resolve_item(session, semantic_key=self._chapter_key(eng, DEATH_IN_HEAVEN_CH12_OP, 1), source_card=saga, controller="A", label="Death in Heaven I", targets=("B",))
        _push_and_resolve_item(session, semantic_key=self._chapter_key(eng, DEATH_IN_HEAVEN_CH3_OP, 3), source_card=saga, controller="A", label="Death in Heaven III")
        self.assertEqual(dfc.zone, "battlefield")
        self.assertTrue(dfc.face_down)

        # Target player who already left the game is a no-op.
        eng.state.players["D"].in_game = False
        d_lib_before = len(eng.state.players["D"].zones["library"])
        _push_and_resolve_item(session, semantic_key=self._chapter_key(eng, DEATH_IN_HEAVEN_CH12_OP, 2), source_card=saga, controller="A", label="Death in Heaven II", targets=("D",))
        self.assertEqual(len(eng.state.players["D"].zones["library"]), d_lib_before)


class P2Sb27DisplacedDinosaursEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_displaced_dinosaurs_artifact_legendary_saga_and_token_enter_as_7_7_dinosaurs(self) -> None:
        session, _ = _build_session(self.db, 2710)
        eng = session.engine
        dinos = _attach_card(eng, self.db.by_oracle_id(DISPLACED_DINOSAURS_ORACLE_ID), "A", "battlefield")
        owner = ZoneTransitionOwner(eng)

        art = _add_card(eng, "Sol Ring", "A", "hand", ref="A-sol-ring")
        leg = _add_card(eng, "Yavimaya, Cradle of Growth", "A", "hand", ref="A-yavimaya")
        saga = _add_card(eng, "Death in Heaven", "A", "hand", ref="A-dih-saga")

        for card in (art, leg, saga):
            owner.move_card(card.object_id, "battlefield", controller="A", reason="test entry", semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY)
            self.assertEqual(eng._numeric_stat(card.object_id, "power"), 7, f"{card.printed_name} power")
            self.assertEqual(eng._numeric_stat(card.object_id, "toughness"), 7, f"{card.printed_name} toughness")
            tl = eng._effective_card_data(card)["type_line"].lower()
            self.assertIn("creature", tl)
            self.assertIn("dinosaur", tl)

        self.assertIn("artifact", eng._effective_card_data(art)["type_line"].lower())
        self.assertIn("legendary", eng._effective_card_data(leg)["type_line"].lower())
        self.assertIn("saga", eng._effective_card_data(saga)["type_line"].lower())

        # Historic token (Treasure) enters as a 7/7 Dinosaur artifact creature.
        refs = create_tokens(
            eng,
            "A",
            name="Treasure",
            quantity=1,
            tapped=False,
            characteristics={"type_line": "Token Artifact — Treasure", "colors": (), "power": None, "toughness": None, "keywords": ()},
            reason="treasure test",
        )
        tok = next(c for c in eng.state.cards.values() if c.ref == refs[0])
        self.assertEqual(eng._numeric_stat(tok.object_id, "power"), 7)
        self.assertEqual(eng._numeric_stat(tok.object_id, "toughness"), 7)
        tok_tl = eng._effective_card_data(tok)["type_line"].lower()
        self.assertIn("dinosaur", tok_tl)
        self.assertIn("creature", tok_tl)
        self.assertIn("artifact", tok_tl)

        # Removing Displaced Dinosaurs later leaves already-entered permanents as 7/7 Dinosaurs.
        owner.move_card(dinos.object_id, "graveyard", reason="removal", semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY)
        self.assertEqual(eng._numeric_stat(art.object_id, "power"), 7)
        self.assertEqual(eng._numeric_stat(art.object_id, "toughness"), 7)
        self.assertIn("dinosaur", eng._effective_card_data(art)["type_line"].lower())

    def test_displaced_dinosaurs_ignores_nonhistoric_opponents_and_simultaneous_entry(self) -> None:
        session, _ = _build_session(self.db, 2711)
        eng = session.engine
        owner = ZoneTransitionOwner(eng)

        # Simultaneous entry (CR 614.12): Displaced Dinosaurs does NOT modify an artifact entering at the same time.
        dinos_hand = _attach_card(eng, self.db.by_oracle_id(DISPLACED_DINOSAURS_ORACLE_ID), "A", "hand")
        sim_art = _add_card(eng, "Sol Ring", "A", "hand", ref="A-sim-sol")
        owner.move_cards_simultaneously(
            [(dinos_hand.object_id, "battlefield"), (sim_art.object_id, "battlefield")],
            reason="simultaneous entry",
        )
        self.assertNotIn("dinosaur", eng._effective_card_data(sim_art)["type_line"].lower())

        # Nonhistoric permanent under A is untouched.
        bear = _add_card(eng, "Grizzly Bears", "A", "hand", ref="A-plain-bear")
        owner.move_card(bear.object_id, "battlefield", controller="A", reason="nonhistoric", semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY)
        self.assertEqual(eng._numeric_stat(bear.object_id, "power"), 2)
        self.assertNotIn("dinosaur", eng._effective_card_data(bear)["type_line"].lower())

        # Opponent B's historic permanent is untouched.
        opp_art = _add_card(eng, "Mind Stone", "B", "hand", ref="B-opp-relic")
        owner.move_card(opp_art.object_id, "battlefield", controller="B", reason="opponent artifact", semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY)
        self.assertNotIn("dinosaur", eng._effective_card_data(opp_art)["type_line"].lower())

    def test_displaced_dinosaurs_etb_sees_7_7_characteristics_before_trigger(self) -> None:
        session, _ = _build_session(self.db, 2712)
        eng = session.engine
        _attach_card(eng, self.db.by_oracle_id(DISPLACED_DINOSAURS_ORACLE_ID), "A", "battlefield")
        seen: list[tuple[int, int, str]] = []
        orig_dispatch = eng._dispatch_zone_change_events

        def _spy(card, *args, **kwargs):
            if card.zone == "battlefield" and card.ref == "A-spy-sol":
                seen.append((
                    eng._numeric_stat(card.object_id, "power"),
                    eng._numeric_stat(card.object_id, "toughness"),
                    str(eng._effective_card_data(card).get("type_line") or ""),
                ))
            return orig_dispatch(card, *args, **kwargs)

        eng._dispatch_zone_change_events = _spy  # type: ignore[method-assign]
        spy_art = _add_card(eng, "Sol Ring", "A", "hand", ref="A-spy-sol")
        ZoneTransitionOwner(eng).move_card(spy_art.object_id, "battlefield", controller="A", reason="spy entry", semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], 7)
        self.assertEqual(seen[0][1], 7)
        self.assertIn("dinosaur", seen[0][2].lower())


class P2Sb27DoomsdayConfluenceEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _resolve_key(self, engine: CommanderEngine) -> str:
        for prog in engine.semantics.programs_for_oracle(DOOMSDAY_CONFLUENCE_ORACLE_ID):
            if any(hasattr(e, "get") and e.get("op") == DOOMSDAY_CONFLUENCE_OP for e in (prog.effects or ())):
                return prog.key
        raise AssertionError("Missing Doomsday Confluence resolve program")

    def test_doomsday_confluence_written_order_repeated_modes_and_artifact_immunity(self) -> None:
        def _run_once(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            eng = session.engine
            spell = _attach_card(eng, self.db.by_oracle_id(DOOMSDAY_CONFLUENCE_ORACLE_ID), "A", "stack")

            # A has 1 nonartifact creature and 1 artifact creature (immune).
            a_bio = _add_card(eng, "Grizzly Bears", "A", "battlefield", ref="A-bio")
            a_art = _add_card(eng, "Ornithopter", "A", "battlefield", ref="A-art")
            # B has 2 nonartifact creatures (must choose which to sacrifice).
            b_bio1 = _add_card(eng, "Llanowar Elves", "B", "battlefield", ref="B-bio-1")
            b_bio2 = _add_card(eng, "Raging Goblin", "B", "battlefield", ref="B-bio-2")
            # Clear hands cleanly so discards are deterministic.
            for seat in eng.seats:
                _clear_zone(eng, seat, "hand")
            a_hand = _add_card(eng, "Plains", "A", "hand", ref="A-hand-1")
            b_h1 = _add_card(eng, "Forest", "B", "hand", ref="B-hand-1")
            b_h2 = _add_card(eng, "Plains", "B", "hand", ref="B-hand-2")

            # Supply modes OUT of written order; engine must canonicalize to [sac, dalek, discard].
            raw_modes = (MODE_DISCARD, MODE_CREATE_DALEK, MODE_SACRIFICE)
            self.assertEqual(
                canonicalize_confluence_modes(raw_modes, cast_x=3),
                (MODE_SACRIFICE, MODE_CREATE_DALEK, MODE_DISCARD),
            )
            _push_and_resolve_item(
                session,
                semantic_key=self._resolve_key(eng),
                source_card=spell,
                controller="A",
                label="Doomsday Confluence",
                kind="spell",
                modes=raw_modes,
                x_value=3,
                context={"chosen_x": 3, "chosen_modes": raw_modes},
            )
            actors = _drive_semantic_choices(
                session,
                lambda actor, payload, legal_refs: (sorted(legal_refs)[0],),
            )
            self.assertIn("B", actors)
            self.assertEqual(a_bio.zone, "graveyard")
            self.assertEqual(a_art.zone, "battlefield")
            self.assertEqual(b_bio1.zone, "graveyard")
            self.assertEqual(b_bio2.zone, "battlefield")
            # Controller A keeps hand; opponent B discards 1 card.
            self.assertEqual(a_hand.zone, "hand")
            self.assertEqual(b_h1.zone, "graveyard")
            self.assertEqual(b_h2.zone, "hand")
            # Exactly one 3/3 black Dalek artifact creature token with menace created for A.
            daleks = [
                c for c in eng.state.cards.values()
                if c.zone == "battlefield" and c.controller == "A" and c.is_token and "dalek" in c.printed_name.lower()
            ]
            self.assertEqual(len(daleks), 1)
            eff = eng._effective_card_data(daleks[0])
            self.assertEqual(eng._numeric_stat(daleks[0].object_id, "power"), 3)
            self.assertEqual(eng._numeric_stat(daleks[0].object_id, "toughness"), 3)
            self.assertIn("artifact", eff["type_line"].lower())
            self.assertIn("menace", [k.lower() for k in eff.get("keywords", ())])
            digest = authoritative_state_hash(eng.state)
            self.assertEqual(len(digest), 64)
            self.assertEqual(digest, authoritative_state_hash(copy.deepcopy(eng.state)))
            return digest

        _run_once(2720)

    def test_doomsday_confluence_repeated_same_mode_x_zero_and_copy(self) -> None:
        session, _ = _build_session(self.db, 2721)
        eng = session.engine
        spell = _attach_card(eng, self.db.by_oracle_id(DOOMSDAY_CONFLUENCE_ORACLE_ID), "A", "stack")

        # X = 2, two Dalek tokens.
        _push_and_resolve_item(
            session,
            semantic_key=self._resolve_key(eng),
            source_card=spell,
            controller="A",
            label="Doomsday Confluence",
            kind="spell",
            modes=(MODE_CREATE_DALEK, MODE_CREATE_DALEK),
            x_value=2,
            context={"chosen_x": 2, "chosen_modes": (MODE_CREATE_DALEK, MODE_CREATE_DALEK)},
        )
        daleks = [
            c for c in eng.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token and "dalek" in c.printed_name.lower()
        ]
        self.assertEqual(len(daleks), 2)

        # Copy preserves exact modes and counts.
        src_item = StackItem(
            stack_id="sb27-copy-src",
            ref="stk-src",
            kind="spell",
            controller="A",
            label="Doomsday Confluence",
            modes=[MODE_DISCARD, MODE_DISCARD, MODE_SACRIFICE],
            x_value=3,
            context={"chosen_x": 3, "chosen_modes": (MODE_DISCARD, MODE_DISCARD, MODE_SACRIFICE)},
        )
        self.assertEqual(copy_confluence_modes(src_item), (MODE_SACRIFICE, MODE_DISCARD, MODE_DISCARD))

        # X = 0 resolves cleanly doing nothing.
        spell2 = _attach_card(eng, self.db.by_oracle_id(DOOMSDAY_CONFLUENCE_ORACLE_ID), "A", "stack")
        _push_and_resolve_item(
            session,
            semantic_key=self._resolve_key(eng),
            source_card=spell2,
            controller="A",
            label="Doomsday Confluence",
            kind="spell",
            modes=(),
            x_value=0,
            context={"chosen_x": 0, "chosen_modes": ()},
        )

        # Invalid mode count or unknown mode fail closed.
        with self.assertRaises(ValueError):
            canonicalize_confluence_modes((MODE_CREATE_DALEK,), cast_x=2)
        with self.assertRaises(ValueError):
            canonicalize_confluence_modes(("bogus_mode",), cast_x=1)


class P2Sb27BundleContractTests(unittest.TestCase):
    def test_wire_spec_registry_and_fragment_integrity(self) -> None:
        handlers = discover_p2_face_handlers()
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_specs.p2_b2_12:p2-b2-12-death-in-heaven", sources)
        self.assertIn("p2_wire_specs.p2_b2_12:p2-b2-12-displaced-dinosaurs", sources)
        self.assertIn("p2_wire_specs.p2_b2_12:p2-b2-12-doomsday-confluence", sources)

        db = CardDatabase(resolve_pinned_card_db())
        caps = load_default_capability_registry()
        for name in (DEATH_IN_HEAVEN_NAME, DISPLACED_DINOSAURS_NAME, DOOMSDAY_CONFLUENCE_NAME):
            compiled = compile_oracle_card(db.lookup(name), capability_registry=caps)
            self.assertEqual(len(compiled.faces), 1)
            for node in compiled.faces[0].nodes:
                self.assertTrue(node.lowerable, f"{name} node {node.node_id} not lowerable")

        h_reg = default_semantic_handler_registry()
        h_ops = {row["operation"] for row in h_reg.inventory()}
        self.assertIn(DEATH_IN_HEAVEN_CH12_OP, h_ops)
        self.assertIn(DEATH_IN_HEAVEN_CH3_OP, h_ops)
        self.assertIn(DISPLACED_DINOSAURS_OP, h_ops)
        c_reg = default_semantic_choice_registry()
        self.assertIn(DOOMSDAY_CONFLUENCE_OP, c_reg.operations)

        if _FRAGMENT_PATH.exists():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            frag_ids = {c["id"] for c in frag["capabilities"]}
            self.assertEqual(frag_ids, set(P2_B2_12_CAPABILITIES))


if __name__ == "__main__":
    unittest.main()
