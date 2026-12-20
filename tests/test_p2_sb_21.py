"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-21`` (``p2-b2-06``).

Covers:
1. Obscuring Aether (``70bfb805-2009-44c8-b5bd-2ca281637566``, DTK)
   - Static: Face-down creature spells you cast cost {1} less to cast.
     No effect on manifest instructions or face-up casts; lost when turned face down;
     stacks across multiple copies.
   - Activated ({1}{G}): Turn this enchantment face down (becomes a 2/2 creature with
     no morph cost, so no turn-face-up special action is offered).
2. Panoptic Projektor (``1e1a787a-2294-472d-908d-d4d72821a7cc``, MKC)
   - Activated ({T}): The next face-down creature spell you cast this turn costs {3}
     less to cast. Stacks with Obscuring Aether; never consumed by preview or face-up
     casts; expires when the turn ends.
   - Static: If turning a face-down permanent face up causes a triggered ability of a
     permanent you control to trigger, that ability triggers an additional time.
     Two copies cause 3 triggers (not 4). Does not double opponents' triggers.
3. Showstopping Surprise (``e16cbcbd-b03a-404c-8d1e-0a05848181d9``, MKC)
   - Instant ({3}{R}{R}): Choose target creature you control. Turn it face up if it's
     face down. Then it deals damage equal to its power to each other creature.
     Per Scryfall 2024-02-02 ruling, an unflippable face-down creature (e.g. manifested
     instant/sorcery) stays face down and still deals damage equal to its power (2) to
     each other creature. Respects deathtouch/lifelink and interacts with Panoptic
     Projektor's turn-face-up trigger multiplier.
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
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.manifest import MANIFEST_MARKER
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.morph import (
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_METHOD_ANNOTATION,
    MorphError,
    face_down_characteristics,
    morph_face_down_annotation,
)
from quorune.next_spell_costs import consume_next_spell_rules
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.morph_actions import dispatch_permanent_turn_face_up
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.cast_costs import active_fixed_spell_cost_reductions
from quorune.semantic_runtime.mana_casting_obscuring_panoptic_runtime import (
    NEXT_FACE_DOWN_COST_STATS_KEY,
    OBSCURING_AETHER_COST_CAPABILITY,
    OBSCURING_AETHER_COST_HANDLER_ID,
    OBSCURING_AETHER_FACE_DOWN_CAPABILITY,
    OBSCURING_AETHER_FACE_DOWN_DEPS,
    OBSCURING_AETHER_FACE_DOWN_OP,
    OBSCURING_AETHER_ORACLE_ID,
    P2_B2_06_CAPABILITIES,
    P2_B2_06_HANDLERS,
    P2_B2_06_OPS,
    PANOPTIC_PROJEKTOR_COST_CAPABILITY,
    PANOPTIC_PROJEKTOR_COST_DEPS,
    PANOPTIC_PROJEKTOR_COST_OP,
    PANOPTIC_PROJEKTOR_MULTIPLIER_CAPABILITY,
    PANOPTIC_PROJEKTOR_MULTIPLIER_HANDLER_ID,
    PANOPTIC_PROJEKTOR_ORACLE_ID,
    SHOWSTOPPING_SURPRISE_CAPABILITY,
    SHOWSTOPPING_SURPRISE_DEPS,
    SHOWSTOPPING_SURPRISE_OP,
    SHOWSTOPPING_SURPRISE_ORACLE_ID,
    active_p2_b2_06_face_down_cost_reductions,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_discovery import additional_trigger_count
from quorune.zone_transitions import ZoneTransitionOwner

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_21.json"

_TARGET_ORACLE_IDS = (
    OBSCURING_AETHER_ORACLE_ID,
    PANOPTIC_PROJEKTOR_ORACLE_ID,
    SHOWSTOPPING_SURPRISE_ORACLE_ID,
)
_STATIC_HANDLER_IDS = frozenset({
    OBSCURING_AETHER_COST_HANDLER_ID,
    PANOPTIC_PROJEKTOR_MULTIPLIER_HANDLER_ID,
})


def _cloned_registry_with_sb21_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (OBSCURING_AETHER_COST_CAPABILITY, []),
        (OBSCURING_AETHER_FACE_DOWN_CAPABILITY, list(OBSCURING_AETHER_FACE_DOWN_DEPS)),
        (PANOPTIC_PROJEKTOR_COST_CAPABILITY, list(PANOPTIC_PROJEKTOR_COST_DEPS)),
        (PANOPTIC_PROJEKTOR_MULTIPLIER_CAPABILITY, ["trigger.participation.typed_source_event"]),
        (SHOWSTOPPING_SURPRISE_CAPABILITY, list(SHOWSTOPPING_SURPRISE_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb21_program(prog: SemanticProgram) -> bool:
    if any(isinstance(e, dict) and e.get("op") in P2_B2_06_OPS for e in (prog.effects or ())):
        return True
    return any(
        isinstance(h, dict) and h.get("handler_id") in _STATIC_HANDLER_IDS
        for h in (prog.handlers or ())
    )


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB21 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb21_trusted()
    sem = SemanticRegistry()
    morph_records = [db.lookup("Daru Lancer"), db.lookup("Glacial Stalker")]
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS] + morph_records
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
            if _is_sb21_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)
    # Trust compiled programs for test morph creatures so CommanderEngine offers cast-morph.
    for rec in morph_records:
        for prog in list(sem.programs_for_oracle(rec.oracle_id)):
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
    face_down: bool = False,
    face_down_method: str | None = None,
) -> CardInstance:
    seq = getattr(engine, "_p2_sb21_seq", 0) + 1
    engine._p2_sb21_seq = seq  # type: ignore[attr-defined]
    object_id = f"sb21-obj-{seq:06d}"
    slug = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{slug}-{seq:06d}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"} and not face_down
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        face_down=face_down,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    if face_down:
        if face_down_method == "manifest":
            card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        else:
            method = face_down_method or "morph"
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(method)
            engine.state.cards[object_id] = card
            from quorune.compiled_morph import compiled_fixed_mana_face_down_method_spec

            spec = compiled_fixed_mana_face_down_method_spec(engine, card, method=method)
            if spec is not None:
                card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)
            else:
                card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
                card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
    engine.state.cards[object_id] = card
    if zone in engine.state.players[seat].zones:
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
    face_down: bool = False,
    face_down_method: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(
        engine,
        record,
        seat,
        zone,
        ref=ref,
        face_down=face_down,
        face_down_method=face_down_method,
    )


def _enter_main_phase(session: CommanderSession, seat: str = "A") -> None:
    session.state.active_player = seat
    session.state.priority_player = seat
    session.state.phase = "precombat_main"
    session.state.turn_sequence = max(1, session.state.turn_sequence)
    session.engine._grant_priority(seat)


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


def _resolve_one_stack_item(session: CommanderSession, max_passes: int = 8) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    start_len = len(engine.state.stack)
    engine._grant_priority(engine.state.active_player)
    for _ in range(max_passes):
        if len(engine.state.stack) != start_len or engine.state.pending_trigger_batches:
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
    if engine.state.pending_trigger_batches and (
        engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
    ):
        begin_pending_trigger_batch(engine)
        engine._grant_priority(engine.state.active_player)


def _action_ids(session: CommanderSession, seat: str = "A") -> list[str]:
    if session.state.pending_decision is not None and session.state.pending_decision.kind == "priority":
        session.state.pending_decision = None
        session.engine._issue_priority(seat)
    pkt = session.packet(f"pilot:{seat}", full=True)
    decision = pkt.get("decision") or {}
    ctx = decision.get("ctx") or {}
    legal = ctx.get("legal") or pkt.get("legal_actions") or {}
    return [row["id"] for row in legal.get("actions", ())]


def _grant_mana(engine: CommanderEngine, seat: str, pool: dict[str, int]) -> None:
    for color, amt in pool.items():
        engine.state.players[seat].mana_pool[color] = engine.state.players[seat].mana_pool.get(color, 0) + amt


def _install_turn_up_observer(engine: CommanderEngine, card: CardInstance) -> str:
    """Attach a trusted test observer triggered ability on ``card`` for ``permanent.turned_face_up``."""
    sem_key = f"test:sb21:turn_up_observer:{card.object_id}"
    engine.semantics.put(
        SemanticProgram(
            key=sem_key,
            label=f"SB21 Turn-Face-Up Observer ({card.printed_name})",
            effects=({"op": "draw", "player": "$source.controller", "count": 1},),
            oracle_id=card.oracle_id,
            ability_id="triggered:front:n99",
            active_zone="battlefield",
            event="permanent.turned_face_up",
            trust_level="trusted",
            requires_arbiter=False,
            tests=("tests.test_p2_sb_21",),
            provenance={
                "authored_by": "test",
                "review_status": "approved",
                "source_oracle_hash": "0" * 64,
                "source_rulings_hash": "0" * 64,
            },
        )
    )
    orig_trusted = engine.semantic_program_is_current_trusted
    engine.semantic_program_is_current_trusted = (  # type: ignore[method-assign]
        lambda p, _k=sem_key, _o=orig_trusted: True if (p is not None and p.key == _k) else _o(p)
    )
    return sem_key


class P2Sb21MetadataTests(unittest.TestCase):
    def test_wire_spec_handlers_and_cap_fragment_consistency(self) -> None:
        handlers = default_semantic_handler_registry()
        by_op = {entry["operation"]: entry["handler_id"] for entry in handlers.inventory()}
        for handler in P2_B2_06_HANDLERS:
            self.assertIn(handler.operation, by_op)
            self.assertEqual(by_op[handler.operation], handler.handler_id)

        face_handlers = [h for h in discover_p2_face_handlers() if "p2_b2_06" in str(h)]
        self.assertEqual(len(face_handlers), 3)

        if not _FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_21.json is gitignored")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual({c["id"] for c in frag["capabilities"]}, set(P2_B2_06_CAPABILITIES))


class P2Sb21ObscuringAetherEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_obscuring_aether_reduces_face_down_creature_cast_cost_and_stacks(self) -> None:
        session, _ = _build_session(self.db, 210101)
        engine = session.engine
        _enter_main_phase(session, "A")
        _add_card(engine, OBSCURING_AETHER_ORACLE_ID, "A", "battlefield", by_oid=True, ref="oa-1")
        _add_card(engine, OBSCURING_AETHER_ORACLE_ID, "A", "battlefield", by_oid=True, ref="oa-2")
        morph_card = _add_card(engine, "Daru Lancer", "A", "hand", ref="secret-lancer")
        wastes = _add_card(engine, "Plains", "A", "battlefield", ref="w-1")

        # Two Obscuring Aethers reduce {3} -> {1}.
        mods = active_fixed_spell_cost_reductions(
            engine, "A", morph_card, cast_type_line="Creature", face_down_method="morph"
        )
        self.assertEqual(sum(m.generic_reduction for m in mods), 2)

        before_hash = authoritative_state_hash(session.state)
        self.assertIsInstance(before_hash, str)
        self.assertIn(f"cast-morph:{morph_card.ref}", _action_ids(session, "A"))
        res = session.act("pilot:A", {"action_id": f"cast-morph:{morph_card.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertTrue(engine.state.cards[wastes.object_id].tapped)
        _resolve_all_stack(session)

        placed = engine.state.cards[morph_card.object_id]
        self.assertEqual(placed.zone, "battlefield")
        self.assertTrue(placed.face_down)
        # Opponents must not see the hidden identity of the face-down permanent.
        for viewer in ("B", "C", "D"):
            pkt = json.dumps(session.packet(f"pilot:{viewer}", full=True))
            self.assertNotIn("Daru Lancer", pkt)

    def test_obscuring_aether_turns_self_face_down_as_2_2_with_no_morph_cost(self) -> None:
        session, _ = _build_session(self.db, 210102)
        engine = session.engine
        _enter_main_phase(session, "A")
        oa = _add_card(engine, OBSCURING_AETHER_ORACLE_ID, "A", "battlefield", by_oid=True, ref="oa-self")
        _grant_mana(engine, "A", {"C": 1, "G": 1})

        # Resolve the real activated ability on the stack.
        ab_key = f"{OBSCURING_AETHER_ORACLE_ID}:ability:ab2"
        ref = engine._next_ref("S")
        engine.state.stack.append(
            StackItem(
                stack_id=engine._stable_runtime_id("stack", ref),
                ref=ref,
                kind="activated_ability",
                controller="A",
                label="Obscuring Aether — turn face down",
                source_object_id=oa.object_id,
                semantic_key=ab_key,
                visibility=list(engine.seats),
            )
        )
        _resolve_all_stack(session)

        current = engine.state.cards[oa.object_id]
        self.assertTrue(current.face_down)
        eff = engine._effective_card_data(current)
        self.assertEqual((eff.get("power"), eff.get("toughness")), ("2", "2"))
        self.assertNotIn(MORPH_METHOD_ANNOTATION, current.annotations)
        self.assertNotIn(MANIFEST_MARKER, current.annotations)
        # No morph turn-face-up special action may be offered for face-down Obscuring Aether.
        turn_up_actions = [a for a in _action_ids(session, "A") if "turn-face-up" in a and oa.ref in a]
        self.assertEqual(turn_up_actions, [])

    def test_obscuring_aether_does_not_reduce_face_up_or_manifest_and_loses_reduction_when_face_down(self) -> None:
        session, _ = _build_session(self.db, 210103)
        engine = session.engine
        _enter_main_phase(session, "A")
        oa = _add_card(engine, OBSCURING_AETHER_ORACLE_ID, "A", "battlefield", by_oid=True, ref="oa-check")
        morph_card = _add_card(engine, "Daru Lancer", "A", "hand", ref="lancer-2")

        # Face-up cast receives no reduction.
        face_up_mods = active_fixed_spell_cost_reductions(
            engine, "A", morph_card, cast_type_line="Creature", face_down_method=None
        )
        self.assertEqual(sum(m.generic_reduction for m in face_up_mods), 0)

        # Manifest is not a face-down cast method -> p2_b2_06 returns no reduction and cast_costs rejects it.
        self.assertEqual(
            active_p2_b2_06_face_down_cost_reductions(
                engine, "A", morph_card, cast_type_line="Creature", face_down_method="manifest"
            ),
            (),
        )
        with self.assertRaises(MorphError):
            active_fixed_spell_cost_reductions(
                engine, "A", morph_card, cast_type_line="Creature", face_down_method="manifest"
            )

        # Turning Obscuring Aether face down removes its static ability.
        self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(oa))
        down_mods = active_fixed_spell_cost_reductions(
            engine, "A", morph_card, cast_type_line="Creature", face_down_method="morph"
        )
        self.assertEqual(sum(m.generic_reduction for m in down_mods), 0)


class P2Sb21PanopticProjektorEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _activate_projektor(self, session: CommanderSession, projektor: CardInstance, seat: str = "A") -> None:
        engine = session.engine
        ref = engine._next_ref("S")
        projektor.tapped = True
        engine.state.stack.append(
            StackItem(
                stack_id=engine._stable_runtime_id("stack", ref),
                ref=ref,
                kind="activated_ability",
                controller=seat,
                label="Panoptic Projektor — next face-down cost reduction",
                source_object_id=projektor.object_id,
                semantic_key=f"{PANOPTIC_PROJEKTOR_ORACLE_ID}:ability:ab1",
                visibility=list(engine.seats),
            )
        )
        _resolve_all_stack(session)

    def test_panoptic_projektor_reduces_next_face_down_spell_by_3_and_consumes_once(self) -> None:
        session, _ = _build_session(self.db, 210201)
        engine = session.engine
        _enter_main_phase(session, "A")
        projektor = _add_card(engine, PANOPTIC_PROJEKTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="pp-1")
        first = _add_card(engine, "Daru Lancer", "A", "hand", ref="pp-lancer-1")
        second = _add_card(engine, "Glacial Stalker", "A", "hand", ref="pp-stalker-2")

        self._activate_projektor(session, projektor, "A")
        mods = active_fixed_spell_cost_reductions(
            engine, "A", first, cast_type_line="Creature", face_down_method="morph"
        )
        self.assertEqual(sum(m.generic_reduction for m in mods), 3)

        # First face-down cast is free ({3} - {3} = {0}).
        self.assertIn(f"cast-morph:{first.ref}", _action_ids(session, "A"))
        res = session.act("pilot:A", {"action_id": f"cast-morph:{first.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        _resolve_all_stack(session)

        # Reduction is consumed; second face-down cast has 0 reduction.
        self.assertNotIn(NEXT_FACE_DOWN_COST_STATS_KEY, engine.state.players["A"].stats)
        after_mods = active_fixed_spell_cost_reductions(
            engine, "A", second, cast_type_line="Creature", face_down_method="morph"
        )
        self.assertEqual(sum(m.generic_reduction for m in after_mods), 0)

    def test_panoptic_projektor_not_consumed_by_face_up_or_preview_and_expires_next_turn(self) -> None:
        session, _ = _build_session(self.db, 210202)
        engine = session.engine
        _enter_main_phase(session, "A")
        projektor = _add_card(engine, PANOPTIC_PROJEKTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="pp-2")
        morph_card = _add_card(engine, "Daru Lancer", "A", "hand", ref="pp-preview")

        self._activate_projektor(session, projektor, "A")
        # Preview (preparing=True) does not consume.
        consume_next_spell_rules(
            engine,
            SimpleNamespace(seat="A", type_line="Creature", cast_method="morph", details={}),
            morph_card,
            preparing=True,
        )
        # Committed face-up cast does not consume.
        consume_next_spell_rules(
            engine,
            SimpleNamespace(seat="A", type_line="Creature", cast_method=None, details={}),
            morph_card,
            preparing=False,
        )
        self.assertEqual(
            sum(
                m.generic_reduction
                for m in active_fixed_spell_cost_reductions(
                    engine, "A", morph_card, cast_type_line="Creature", face_down_method="morph"
                )
            ),
            3,
        )

        # Turn advances -> expires automatically.
        engine.state.turn_sequence += 1
        self.assertEqual(
            sum(
                m.generic_reduction
                for m in active_fixed_spell_cost_reductions(
                    engine, "A", morph_card, cast_type_line="Creature", face_down_method="morph"
                )
            ),
            0,
        )

    def test_panoptic_projektor_stacks_with_obscuring_aether_to_zero(self) -> None:
        session, _ = _build_session(self.db, 210203)
        engine = session.engine
        _enter_main_phase(session, "A")
        _add_card(engine, OBSCURING_AETHER_ORACLE_ID, "A", "battlefield", by_oid=True, ref="oa-stack")
        projektor = _add_card(engine, PANOPTIC_PROJEKTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="pp-stack")
        morph_card = _add_card(engine, "Daru Lancer", "A", "hand", ref="pp-oa-card")
        self._activate_projektor(session, projektor, "A")

        mods = active_fixed_spell_cost_reductions(
            engine, "A", morph_card, cast_type_line="Creature", face_down_method="morph"
        )
        self.assertEqual(sum(m.generic_reduction for m in mods), 4)
        self.assertIn(f"cast-morph:{morph_card.ref}", _action_ids(session, "A"))
        res = session.act("pilot:A", {"action_id": f"cast-morph:{morph_card.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        _resolve_all_stack(session)
        self.assertTrue(engine.state.cards[morph_card.object_id].face_down)

    def test_panoptic_projektor_doubles_turn_face_up_triggers_and_two_copies_trigger_three_times(self) -> None:
        session, _ = _build_session(self.db, 210204)
        engine = session.engine
        _enter_main_phase(session, "A")
        pp1 = _add_card(engine, PANOPTIC_PROJEKTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="pp-m1")
        observer = _add_card(engine, "Isamaru, Hound of Konda", "A", "battlefield", ref="obs-a")
        _install_turn_up_observer(engine, observer)
        fd = _add_card(engine, "Daru Lancer", "A", "battlefield", ref="fd-a", face_down=True, face_down_method="morph")

        count_one = additional_trigger_count(
            engine,
            source=observer,
            controller="A",
            event="permanent.turned_face_up",
            context={"card": fd.ref, "object_id": fd.object_id, "logical_object_id": fd.logical_object_id, "controller": "A"},
        )
        self.assertEqual(count_one, 2)

        # Second copy -> 3 triggers total (1 + 2), NOT 4 (2 * 2).
        _add_card(engine, PANOPTIC_PROJEKTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="pp-m2")
        count_two = additional_trigger_count(
            engine,
            source=observer,
            controller="A",
            event="permanent.turned_face_up",
            context={"card": fd.ref, "object_id": fd.object_id, "logical_object_id": fd.logical_object_id, "controller": "A"},
        )
        self.assertEqual(count_two, 3)

        # Turning face down disables that Projektor's multiplier.
        self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(pp1))
        count_after_fd = additional_trigger_count(
            engine,
            source=observer,
            controller="A",
            event="permanent.turned_face_up",
            context={"card": fd.ref, "object_id": fd.object_id, "logical_object_id": fd.logical_object_id, "controller": "A"},
        )
        self.assertEqual(count_after_fd, 2)

    def test_panoptic_projektor_does_not_double_opponent_triggers_or_non_flip_events(self) -> None:
        session, _ = _build_session(self.db, 210205)
        engine = session.engine
        _enter_main_phase(session, "A")
        _add_card(engine, PANOPTIC_PROJEKTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="pp-neg")
        opp_obs = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield", ref="obs-b")
        own_obs = _add_card(engine, "Isamaru, Hound of Konda", "A", "battlefield", ref="obs-a-neg")
        fd = _add_card(engine, "Daru Lancer", "B", "battlefield", ref="fd-b", face_down=True, face_down_method="morph")

        self.assertEqual(
            additional_trigger_count(
                engine,
                source=opp_obs,
                controller="B",
                event="permanent.turned_face_up",
                context={"card": fd.ref, "object_id": fd.object_id, "logical_object_id": fd.logical_object_id, "controller": "B"},
            ),
            1,
        )
        self.assertEqual(
            additional_trigger_count(
                engine,
                source=own_obs,
                controller="A",
                event="creature.attacks",
                context={"card": own_obs.ref, "object_id": own_obs.object_id, "controller": "A"},
            ),
            1,
        )


class P2Sb21ShowstoppingSurpriseEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _cast_showstopping(self, engine: CommanderEngine, target: CardInstance, actor: str = "A") -> StackItem:
        spell_card = _add_card(engine, SHOWSTOPPING_SURPRISE_ORACLE_ID, actor, "stack", by_oid=True)
        ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=actor,
            label="Showstopping Surprise",
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
            semantic_key=f"{SHOWSTOPPING_SURPRISE_ORACLE_ID}:spell:front",
            targets=[target.ref],
            visibility=list(engine.seats),
            context={
                "target_groups": {"target_0": [target.ref]},
                "target_snapshots": {target.ref: engine._target_snapshot(target.ref)},
            },
        )
        engine.state.stack.append(item)
        return item

    def test_showstopping_surprise_turns_face_up_and_deals_power_damage_to_other_creatures(self) -> None:
        session, _ = _build_session(self.db, 210301)
        engine = session.engine
        _enter_main_phase(session, "A")
        # Daru Lancer is a 3/4 morph creature.
        fd = _add_card(engine, "Daru Lancer", "A", "battlefield", ref="ss-lancer", face_down=True, face_down_method="morph")
        opp_small = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield", ref="opp-2-2")
        opp_big = _add_card(engine, "Shivan Dragon", "C", "battlefield", ref="opp-5-5")

        self._cast_showstopping(engine, fd, "A")
        _resolve_all_stack(session)

        self.assertFalse(engine.state.cards[fd.object_id].face_down)
        # Daru Lancer survives with 0 damage to itself.
        self.assertEqual(engine.state.cards[fd.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[fd.object_id].marked_damage, 0)
        # 2/2 dies to 3 damage; 5/5 takes 3 damage and survives.
        self.assertEqual(engine.state.cards[opp_small.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[opp_big.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[opp_big.object_id].marked_damage, 3)

    def test_showstopping_surprise_unflippable_face_down_still_deals_2_damage(self) -> None:
        session, _ = _build_session(self.db, 210302)
        engine = session.engine
        _enter_main_phase(session, "A")
        # Manifested Lightning Bolt cannot be turned face up (instant card).
        fd_instant = _add_card(
            engine, "Lightning Bolt", "A", "battlefield", ref="ss-bolt", face_down=True, face_down_method="manifest"
        )
        opp_small = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield", ref="opp-bolt-2-2")
        opp_big = _add_card(engine, "Shivan Dragon", "C", "battlefield", ref="opp-bolt-5-5")

        self._cast_showstopping(engine, fd_instant, "A")
        _resolve_all_stack(session)

        # Per Scryfall 2024-02-02 ruling: stays face down AND deals 2 damage to each other creature.
        self.assertTrue(engine.state.cards[fd_instant.object_id].face_down)
        self.assertEqual(engine.state.cards[fd_instant.object_id].marked_damage, 0)
        self.assertEqual(engine.state.cards[opp_small.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[opp_big.object_id].marked_damage, 2)

    def test_showstopping_surprise_fizzles_if_target_leaves_and_works_on_face_up_creature(self) -> None:
        session, _ = _build_session(self.db, 210303)
        engine = session.engine
        _enter_main_phase(session, "A")
        dragon = _add_card(engine, "Shivan Dragon", "A", "battlefield", ref="ss-dragon")
        opp_bear = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield", ref="opp-bear-fu")

        # Face-up target still deals its power (5) to each other creature.
        self._cast_showstopping(engine, dragon, "A")
        _resolve_all_stack(session)
        self.assertEqual(engine.state.cards[dragon.object_id].marked_damage, 0)
        self.assertEqual(engine.state.cards[opp_bear.object_id].zone, "graveyard")

        # If target leaves before resolution, spell fizzles and deals no damage.
        second_target = _add_card(engine, "Shivan Dragon", "A", "battlefield", ref="ss-gone")
        survivor = _add_card(engine, "Isamaru, Hound of Konda", "B", "battlefield", ref="opp-survives")
        self._cast_showstopping(engine, second_target, "A")
        engine.state.players["A"].zones["battlefield"].remove(second_target.object_id)
        second_target.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(second_target.object_id)
        _resolve_all_stack(session)
        self.assertEqual(engine.state.cards[survivor.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[survivor.object_id].marked_damage, 0)

    def test_showstopping_surprise_respects_deathtouch_and_lifelink(self) -> None:
        session, _ = _build_session(self.db, 210304)
        engine = session.engine
        _enter_main_phase(session, "A")
        source = _add_card(engine, "Vampire Nighthawk", "A", "battlefield", ref="ss-nighthawk")
        opp_big = _add_card(engine, "Shivan Dragon", "B", "battlefield", ref="opp-dt-dragon")
        life_before = engine.state.players["A"].life

        self._cast_showstopping(engine, source, "A")
        _resolve_all_stack(session)

        # 2-power deathtouch kills 5/5; lifelink gains 2 life.
        self.assertEqual(engine.state.cards[opp_big.object_id].zone, "graveyard")
        self.assertEqual(engine.state.players["A"].life, life_before + 2)

    def test_showstopping_surprise_triggers_panoptic_projektor_multiplier(self) -> None:
        session, _ = _build_session(self.db, 210305)
        engine = session.engine
        _enter_main_phase(session, "A")
        _add_card(engine, PANOPTIC_PROJEKTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="pp-ss")
        observer = _add_card(engine, "Isamaru, Hound of Konda", "A", "battlefield", ref="obs-ss")
        _install_turn_up_observer(engine, observer)
        fd = _add_card(engine, "Daru Lancer", "A", "battlefield", ref="fd-ss-pp", face_down=True, face_down_method="morph")
        hand_before = len(engine.state.players["A"].zones["hand"])

        self._cast_showstopping(engine, fd, "A")
        _resolve_one_stack_item(session)
        # Showstopping Surprise turns Daru Lancer face up -> observer triggers TWICE (Panoptic Projektor)!
        self.assertEqual(len(engine.state.stack), 2)
        _resolve_all_stack(session)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 2)
        # Note: Isamaru died to 3 damage from Daru Lancer only after SBAs; observer still triggered twice!
        self.assertEqual(engine.state.cards[observer.object_id].zone, "graveyard")
        self.assertFalse(engine.state.cards[fd.object_id].face_down)


if __name__ == "__main__":
    unittest.main()
