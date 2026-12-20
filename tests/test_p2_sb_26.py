"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-26`` (``p2-b2-11``).

Covers:
1. Cult of Skaro (1cf40a30-5b42-4dce-ae4f-699bc879e180, WHO)
   - Whenever Cult of Skaro attacks, choose one at random —
     * Thay — Put a +1/+1 counter on each artifact creature you control.
     * Caan — Draw two cards.
     * Sec — Create a 3/3 black Dalek artifact creature token with menace.
     * Jast — Each opponent loses 4 life.
2. Cyber Conversion (33761c1a-9848-45bf-b934-123cebab566b, WHO)
   - Turn target creature face down. It's a 2/2 Cyberman artifact creature.
   - Scryfall 2023-10-13: DFCs can't be turned face down this way; turning face up
     ends the Cyberman effect; controller can look at it while opponents cannot.
3. Day of the Moon (7ec3aaa4-8b6a-4046-b599-654f9844ca6c, WHO)
   - I, II, III — Choose a creature card name, then goad all creatures with a name
     chosen for this enchantment.
   - Cumulative across chapters I/II/III, validates creature card name, ignores
     face-down creatures, resets across new Saga incarnations (CR 400.7).
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
from random import Random
import re
import unittest

from tests.common import resolve_pinned_card_db

import _quorune_rules_native  # noqa: F401
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_face_registry import reset_p2_face_registry_cache
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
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
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantic_runtime.combat_metadata import active_goading_players
from quorune.semantic_runtime.p2_bounce_exile_03_runtime import CYBERSHIP_EFFECT_PREFIX
from quorune.semantic_runtime.p2_modal_spells_01_runtime import (
    CULT_OF_SKARO_CAPABILITY,
    CULT_OF_SKARO_MODES,
    CULT_OF_SKARO_OP,
    CULT_OF_SKARO_ORACLE_ID,
    CULT_OF_SKARO_RUNTIME_DEPS,
    CYBER_CONVERSION_CAPABILITY,
    CYBER_CONVERSION_OP,
    CYBER_CONVERSION_ORACLE_ID,
    CYBER_CONVERSION_RUNTIME_DEPS,
    DAY_OF_THE_MOON_CAPABILITY,
    DAY_OF_THE_MOON_NAMES_ANNOTATION,
    DAY_OF_THE_MOON_OP,
    DAY_OF_THE_MOON_ORACLE_ID,
    DAY_OF_THE_MOON_RUNTIME_DEPS,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"

_TARGET_ORACLE_IDS = (
    CULT_OF_SKARO_ORACLE_ID,
    CYBER_CONVERSION_ORACLE_ID,
    DAY_OF_THE_MOON_ORACLE_ID,
)
_TARGET_OPS = frozenset({
    CULT_OF_SKARO_OP,
    CYBER_CONVERSION_OP,
    DAY_OF_THE_MOON_OP,
})


def _cloned_registry_with_sb26_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (CULT_OF_SKARO_CAPABILITY, list(CULT_OF_SKARO_RUNTIME_DEPS)),
        (CYBER_CONVERSION_CAPABILITY, list(CYBER_CONVERSION_RUNTIME_DEPS)),
        (DAY_OF_THE_MOON_CAPABILITY, list(DAY_OF_THE_MOON_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb26_program(prog) -> bool:
    return any(hasattr(e, "get") and e.get("op") in _TARGET_OPS for e in (prog.effects or ()))


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    reset_p2_face_registry_cache()
    deck = DeckDefinition(
        "P2 SB26 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb26_trusted()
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
            if _is_sb26_program(prog):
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
    if not hasattr(engine, "_p2_sb26_seq"):
        engine._p2_sb26_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb26_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb26obj{engine._p2_sb26_seq:08d}"  # type: ignore[attr-defined]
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
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref)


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


def _find_cult_seed_for_mode(db: CardDatabase, target_mode: str) -> int:
    for seed in range(1, 200):
        session, _ = _build_session(db, seed)
        engine = session.engine
        cult = _add_card(engine, CULT_OF_SKARO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cult-a")
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": cult.ref, "source": cult.ref, "controller": "A", "defender": "B"},
            sources=[cult],
        )
        _resolve_all_stack(session)
        chosen = [
            ev.details["mode"]
            for ev in engine.state.events
            if ev.code == "cult_of_skaro.mode_chosen"
        ]
        if chosen and chosen[-1] == target_mode:
            return seed
    raise AssertionError(f"Could not find deterministic seed for Cult of Skaro mode {target_mode!r}")


def _cast_cyber_conversion(engine: CommanderEngine, caster: str, target_ref: str) -> CardInstance:
    spell_card = _add_card(engine, CYBER_CONVERSION_ORACLE_ID, seat=caster, zone="stack", by_oid=True)
    progs = [
        p for p in engine.semantics.programs_for_oracle(CYBER_CONVERSION_ORACLE_ID)
        if p.event == "resolve"
    ]
    assert len(progs) == 1, progs
    prog = progs[0]
    engine._next_stack_ref_seq = getattr(engine, "_next_stack_ref_seq", 0) + 1
    stack_ref = f"stack:sb26:{engine._next_stack_ref_seq}"
    item = StackItem(
        stack_id=stack_ref,
        ref=stack_ref,
        kind="spell",
        controller=caster,
        source_object_id=spell_card.object_id,
        card_object_id=spell_card.object_id,
        semantic_key=prog.key,
        label="Cyber Conversion",
        targets=[target_ref],
        default_destination="graveyard",
        context={"card": spell_card.ref, "source": spell_card.ref, "controller": caster},
    )
    engine.state.stack.append(item)
    return spell_card


class P2Sb26CultOfSkaroEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_cult_of_skaro_compile_fail_closed(self) -> None:
        default_reg = load_default_capability_registry()
        card = self.db.by_oracle_id(CULT_OF_SKARO_ORACLE_ID)
        ir = compile_oracle_card(card, capability_registry=default_reg, capability_profile="commander_review")
        self.assertEqual(len(ir.faces[0].nodes), 5)
        self.assertEqual(ir.faces[0].nodes[0].event, "creature.attacks")
        self.assertFalse(ir.faces[0].nodes[0].exact)
        self.assertTrue(ir.faces[0].nodes[0].lowerable)
        self.assertTrue(
            any(
                f"capability:missing:{CULT_OF_SKARO_CAPABILITY}" in r.blockers
                for f in ir.faces
                for r in f.residuals
            )
        )

    def test_cult_of_skaro_thay_counters_only_own_artifact_creatures(self) -> None:
        seed = _find_cult_seed_for_mode(self.db, "Thay")
        session, _ = _build_session(self.db, seed)
        engine = session.engine
        cult = _add_card(engine, CULT_OF_SKARO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cult-a")
        own_art_creature = _add_card(engine, "Ornithopter", seat="A", zone="battlefield", ref="own-thopter")
        own_nonart_creature = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="own-bear")
        own_noncreature_art = _add_card(engine, "Sol Ring", seat="A", zone="battlefield", ref="own-ring")
        opp_art_creature = _add_card(engine, "Ornithopter", seat="B", zone="battlefield", ref="opp-thopter")

        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": cult.ref, "source": cult.ref, "controller": "A", "defender": "B"},
            sources=[cult],
        )
        _resolve_all_stack(session)

        self.assertEqual(cult.counters.get("+1/+1", 0), 1)
        self.assertEqual(own_art_creature.counters.get("+1/+1", 0), 1)
        self.assertEqual(own_nonart_creature.counters.get("+1/+1", 0), 0)
        self.assertEqual(own_noncreature_art.counters.get("+1/+1", 0), 0)
        self.assertEqual(opp_art_creature.counters.get("+1/+1", 0), 0)

    def test_cult_of_skaro_caan_draws_two_privately(self) -> None:
        seed = _find_cult_seed_for_mode(self.db, "Caan")
        session, _ = _build_session(self.db, seed)
        engine = session.engine
        cult = _add_card(engine, CULT_OF_SKARO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cult-a")
        hand_before = len(engine.state.players["A"].zones["hand"])

        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": cult.ref, "source": cult.ref, "controller": "A", "defender": "B"},
            sources=[cult],
        )
        _resolve_all_stack(session)

        hand_after = len(engine.state.players["A"].zones["hand"])
        self.assertEqual(hand_after, hand_before + 2)
        proj = StateProjector(engine.card_db, engine.state)
        last_drawn = engine.state.cards[engine.state.players["A"].zones["hand"][-1]]
        self.assertTrue(proj._card_visible(last_drawn, "pilot:A"))
        self.assertFalse(proj._card_visible(last_drawn, "pilot:B"))

    def test_cult_of_skaro_sec_creates_dalek_token_with_menace(self) -> None:
        seed = _find_cult_seed_for_mode(self.db, "Sec")
        session, _ = _build_session(self.db, seed)
        engine = session.engine
        cult = _add_card(engine, CULT_OF_SKARO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cult-a")

        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": cult.ref, "source": cult.ref, "controller": "A", "defender": "B"},
            sources=[cult],
        )
        _resolve_all_stack(session)

        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token and c.printed_name == "Dalek"
        ]
        self.assertEqual(len(tokens), 1)
        tok = tokens[0]
        eff = engine._effective_card_data(tok)
        self.assertEqual(engine._numeric_stat(tok.object_id, "power"), 3)
        self.assertEqual(engine._numeric_stat(tok.object_id, "toughness"), 3)
        self.assertEqual(list(eff["colors"]), ["B"])
        tline = eff["type_line"].lower()
        self.assertIn("artifact", tline)
        self.assertIn("creature", tline)
        self.assertIn("dalek", tline)
        self.assertIn("menace", [str(k).lower() for k in eff.get("keywords", ())])

    def test_cult_of_skaro_jast_drains_each_opponent_four_and_replays_deterministically(self) -> None:
        seed = _find_cult_seed_for_mode(self.db, "Jast")

        def _run() -> tuple[str, dict[str, int]]:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            cult = _add_card(engine, CULT_OF_SKARO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cult-a")
            life_before = {s: engine.state.players[s].life for s in engine.seats}

            engine._dispatch_semantic_event(
                "creature.attacks",
                {"card": cult.ref, "source": cult.ref, "controller": "A", "defender": "B"},
                sources=[cult],
            )
            _resolve_all_stack(session)

            self.assertEqual(engine.state.players["A"].life, life_before["A"])
            for opp in ("B", "C", "D"):
                self.assertEqual(engine.state.players[opp].life, life_before[opp] - 4)
            chosen_modes = [
                ev.details["mode"]
                for ev in engine.state.events
                if ev.code == "cult_of_skaro.mode_chosen"
            ]
            self.assertEqual(chosen_modes[-1], "Jast")
            h = authoritative_state_hash(engine.state)
            self.assertEqual(len(h), 64)
            self.assertEqual(h, authoritative_state_hash(engine.state))
            return chosen_modes[-1], {s: engine.state.players[s].life for s in engine.seats}

        self.assertEqual(_run(), _run())

    def test_cult_of_skaro_ignores_other_creatures_attacking(self) -> None:
        session, _ = _build_session(self.db, 2601)
        engine = session.engine
        _add_card(engine, CULT_OF_SKARO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="cult-a")
        bear = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-a")
        engine._dispatch_semantic_event(
            "creature.attacks",
            {"card": bear.ref, "source": bear.ref, "controller": "A", "defender": "B"},
            sources=[bear],
        )
        _resolve_all_stack(session)
        self.assertFalse(any(ev.code == "cult_of_skaro.mode_chosen" for ev in engine.state.events))


class P2Sb26CyberConversionEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_cyber_conversion_compile_fail_closed(self) -> None:
        default_reg = load_default_capability_registry()
        card = self.db.by_oracle_id(CYBER_CONVERSION_ORACLE_ID)
        ir = compile_oracle_card(card, capability_registry=default_reg, capability_profile="commander_review")
        self.assertEqual(len(ir.faces[0].nodes), 1)
        self.assertEqual(ir.faces[0].nodes[0].event, "resolve")
        self.assertFalse(ir.faces[0].nodes[0].exact)
        self.assertTrue(ir.faces[0].nodes[0].lowerable)
        self.assertTrue(
            any(
                f"capability:missing:{CYBER_CONVERSION_CAPABILITY}" in r.blockers
                for f in ir.faces
                for r in f.residuals
            )
        )

    def test_cyber_conversion_turns_creature_face_down_as_cyberman_and_expires_face_up(self) -> None:
        def _run() -> str:
            session, _ = _build_session(self.db, 2610)
            engine = session.engine
            bear = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-b")
            _cast_cyber_conversion(engine, "A", bear.ref)
            _resolve_all_stack(session)

            self.assertTrue(bear.face_down)
            self.assertNotIn(MANIFEST_MARKER, bear.annotations)
            eff = engine._effective_card_data(bear)
            self.assertEqual(eff["name"], "")
            self.assertEqual(list(eff["colors"]), [])
            self.assertEqual(engine._numeric_stat(bear.object_id, "power"), 2)
            self.assertEqual(engine._numeric_stat(bear.object_id, "toughness"), 2)
            tline = eff["type_line"].lower()
            self.assertIn("artifact", tline)
            self.assertIn("creature", tline)
            self.assertIn("cyberman", tline)

            # Controller B sees identity; opponents A and C do not.
            proj = StateProjector(engine.card_db, engine.state)
            self.assertTrue(proj._card_visible(bear, "pilot:B"))
            self.assertFalse(proj._card_visible(bear, "pilot:A"))
            self.assertFalse(proj._card_visible(bear, "pilot:C"))

            # Turning face up expires the Cyberman effect (Scryfall 2023-10-13).
            ZoneTransitionOwner(engine).turn_face_up(bear, viewers=tuple(engine.seats))
            self.assertFalse(bear.face_down)
            eff_up = engine._effective_card_data(bear)
            self.assertEqual(eff_up["name"], "Grizzly Bears")
            self.assertNotIn("cyberman", eff_up["type_line"].lower())
            self.assertNotIn("artifact", eff_up["type_line"].lower())
            self.assertFalse(
                any(
                    e.effect_id == f"{CYBERSHIP_EFFECT_PREFIX}{bear.logical_object_id}"
                    for e in engine.state.continuous_effects
                )
            )
            h = authoritative_state_hash(engine.state)
            self.assertEqual(len(h), 64)
            self.assertEqual(h, authoritative_state_hash(engine.state))
            return (eff["name"], eff_up["name"], tuple(eff_up["colors"]), bear.face_down)

        self.assertEqual(_run(), _run())

    def test_cyber_conversion_cannot_turn_double_faced_permanent_face_down(self) -> None:
        session, _ = _build_session(self.db, 2611)
        engine = session.engine
        dfc = _add_card(engine, "Delver of Secrets", seat="B", zone="battlefield", ref="delver-b")
        _cast_cyber_conversion(engine, "A", dfc.ref)
        _resolve_all_stack(session)

        self.assertFalse(dfc.face_down)
        self.assertNotIn("cyberman", engine._effective_card_data(dfc)["type_line"].lower())
        self.assertFalse(
            any(
                e.effect_id == f"{CYBERSHIP_EFFECT_PREFIX}{dfc.logical_object_id}"
                for e in engine.state.continuous_effects
            )
        )

    def test_cyber_conversion_already_face_down_is_no_op(self) -> None:
        session, _ = _build_session(self.db, 2612)
        engine = session.engine
        bear = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-fd")
        owner = ZoneTransitionOwner(engine)
        owner.turn_face_down(bear)
        self.assertTrue(bear.face_down)

        _cast_cyber_conversion(engine, "A", bear.ref)
        _resolve_all_stack(session)

        self.assertTrue(bear.face_down)
        self.assertFalse(
            any(
                e.effect_id == f"{CYBERSHIP_EFFECT_PREFIX}{bear.logical_object_id}"
                for e in engine.state.continuous_effects
            )
        )


class P2Sb26DayOfTheMoonEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _trigger_chapter(self, session: CommanderSession, saga: CardInstance, chapter: int, card_name: str) -> None:
        engine = session.engine
        prev = chapter - 1
        saga.counters["lore"] = chapter
        batch = []
        dispatch_saga_chapters(engine, saga, previous_lore=prev, trigger_batch=batch)
        engine.state.stack.extend(batch)
        _resolve_all_stack(session)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec, f"Expected naming choice for chapter {chapter}")
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        res = session.act("pilot:A", {"action_id": "choose", "card_name": card_name})
        self.assertTrue(res.ok, res)
        _resolve_all_stack(session)

    def test_day_of_the_moon_compile_expands_three_chapters_fail_closed(self) -> None:
        default_reg = load_default_capability_registry()
        card = self.db.by_oracle_id(DAY_OF_THE_MOON_ORACLE_ID)
        ir = compile_oracle_card(card, capability_registry=default_reg, capability_profile="commander_review")
        events = [n.event for n in ir.faces[0].nodes]
        self.assertEqual(events, ["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"])
        self.assertTrue(all(not n.exact and n.lowerable for n in ir.faces[0].nodes))
        self.assertTrue(
            any(
                f"capability:missing:{DAY_OF_THE_MOON_CAPABILITY}" in r.blockers
                for f in ir.faces
                for r in f.residuals
            )
        )

    def test_day_of_the_moon_cumulative_goad_across_chapters_and_ignores_face_down(self) -> None:
        def _run() -> str:
            session, _ = _build_session(self.db, 2620)
            engine = session.engine
            saga = _add_card(engine, DAY_OF_THE_MOON_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="dotm-a")
            bear_b = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-b")
            bear_c = _add_card(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="bear-c")
            bear_fd = _add_card(engine, "Grizzly Bears", seat="D", zone="battlefield", ref="bear-fd")
            ZoneTransitionOwner(engine).turn_face_down(bear_fd)
            elf_b = _add_card(engine, "Llanowar Elves", seat="B", zone="battlefield", ref="elf-b")
            thopter_c = _add_card(engine, "Ornithopter", seat="C", zone="battlefield", ref="thopter-c")

            # Chapter I: choose Grizzly Bears -> goads face-up Bears across B and C, NOT face-down D.
            self._trigger_chapter(session, saga, 1, "Grizzly Bears")
            self.assertIn("A", active_goading_players(engine, bear_b))
            self.assertIn("A", active_goading_players(engine, bear_c))
            self.assertNotIn("A", active_goading_players(engine, bear_fd))
            self.assertNotIn("A", active_goading_players(engine, elf_b))
            self.assertEqual(saga.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION), ["Grizzly Bears"])

            # Chapter II: choose Llanowar Elves -> goads both Grizzly Bears and Llanowar Elves.
            self._trigger_chapter(session, saga, 2, "Llanowar Elves")
            self.assertIn("A", active_goading_players(engine, bear_b))
            self.assertIn("A", active_goading_players(engine, elf_b))
            self.assertNotIn("A", active_goading_players(engine, thopter_c))
            self.assertEqual(
                saga.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION),
                ["Grizzly Bears", "Llanowar Elves"],
            )

            # Chapter III: choose Ornithopter -> goads all three chosen names.
            self._trigger_chapter(session, saga, 3, "Ornithopter")
            self.assertIn("A", active_goading_players(engine, bear_b))
            self.assertIn("A", active_goading_players(engine, elf_b))
            self.assertIn("A", active_goading_players(engine, thopter_c))
            # Check logged chapter event before/independently of CR 714.4 final-chapter sacrifice.
            resolved_events = [
                ev for ev in engine.state.events if ev.code == "day_of_the_moon.chapter_resolved"
            ]
            self.assertEqual(len(resolved_events), 3)
            self.assertEqual(
                resolved_events[-1].details["all_chosen_names"],
                ["Grizzly Bears", "Llanowar Elves", "Ornithopter"],
            )
            # CR 714.4 sacrifices the Saga after Chapter III resolves, resetting annotations (CR 400.7).
            self.assertEqual(saga.zone, "graveyard")
            self.assertFalse(saga.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION))
            h = authoritative_state_hash(engine.state)
            self.assertEqual(len(h), 64)
            self.assertEqual(h, authoritative_state_hash(engine.state))
            return (
                tuple(resolved_events[-1].details["all_chosen_names"]),
                tuple(resolved_events[-1].details["goaded"]),
                saga.zone,
            )

        self.assertEqual(_run(), _run())

    def test_day_of_the_moon_rejects_noncreature_card_name(self) -> None:
        session, _ = _build_session(self.db, 2621)
        engine = session.engine
        saga = _add_card(engine, DAY_OF_THE_MOON_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="dotm-a")
        saga.counters["lore"] = 1
        batch = []
        dispatch_saga_chapters(engine, saga, previous_lore=0, trigger_batch=batch)
        engine.state.stack.extend(batch)
        _resolve_all_stack(session)

        res = session.act("pilot:A", {"action_id": "choose", "card_name": "Sol Ring"})
        self.assertFalse(res.ok)
        self.assertFalse(saga.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION))

    def test_day_of_the_moon_resets_chosen_names_on_new_incarnation(self) -> None:
        session, _ = _build_session(self.db, 2622)
        engine = session.engine
        saga = _add_card(engine, DAY_OF_THE_MOON_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="dotm-a")
        self._trigger_chapter(session, saga, 1, "Grizzly Bears")
        self.assertEqual(saga.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION), ["Grizzly Bears"])

        # Bounce to hand and re-enter (CR 400.7 resets annotations).
        owner = ZoneTransitionOwner(engine)
        owner.move_card(saga.object_id, "hand", reason="bounce", semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY)
        owner.move_card(saga.object_id, "battlefield", controller="A", reason="reenter", semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY)
        self.assertFalse(saga.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION))


if __name__ == "__main__":
    unittest.main()
