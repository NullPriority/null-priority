"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-13`` (``p2-b1-19``, ``library.surveil``).

Covers:
1. Case of the Shifting Visage (409697d5-ce3c-46aa-a97d-969d143a2a65, MKM)
   - Upkeep surveil 1 via canonical SurveilChoiceHandler (CR 701.25).
   - To solve intervening-if end-step trigger checking >= 15 cards in graveyard
     at both trigger time and resolution time (CR 603.4, CR 719.3a, Scryfall 2024-02-02).
   - Solved cast trigger copying controller's nonlegendary creature spells onto
     the stack (resolving before the original spell as a token permanent, CR 707.10,
     CR 608.3f, CR 719.2 noncopiable designation).
2. Discovery // Dispersal (8f1c1bd6-8420-4de2-81f4-5faa419da301, split)
   - Discovery: sequential surveil 2 then draw 1 (Scryfall 2024-01-12).
   - Dispersal: APNAP opponent bounce choices (greatest MV among all permanents,
     X=0, lands-only skips bounce), simultaneous bounce to owner's hand, then
     private APNAP discard choices (no prior discard leaked), simultaneous discard
     (Scryfall 2018-10-05).
3. The Grim Captain's Locker (29931e18-9dac-46fe-b9a4-72d838d79882, LCI)
   - ``{T}: Surveil 1.`` via canonical SurveilChoiceHandler.
   - ``{T}: Until end of turn, each creature card in your graveyard gains
     "Escape—{3}{B}, Exile four other cards from your graveyard."``
     CR 611.2c snapshotting, noncreature/opponent exclusions, cleanup expiration,
     non-colliding dual Escape options, and real Escape cast payment (Scryfall 2023-11-10).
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
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.rules.casting.escape_grants import (
    compiled_granted_escape_permission,
    granted_escape_base_options,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.p2_draw_library_02_runtime import (
    CASE_VISAGE_COPY_CAPABILITY,
    CASE_VISAGE_COPY_OP,
    CASE_VISAGE_COPY_RUNTIME_DEPS,
    CASE_VISAGE_COPY_TEMPLATE_ID,
    CASE_VISAGE_ORACLE_ID,
    CASE_VISAGE_SOLVED_ANNOTATION,
    CASE_VISAGE_SOLVE_CAPABILITY,
    CASE_VISAGE_SOLVE_OP,
    CASE_VISAGE_SOLVE_RUNTIME_DEPS,
    CASE_VISAGE_SOLVE_TEMPLATE_ID,
    CASE_VISAGE_UPKEEP_TEMPLATE_ID,
    DISCOVERY_DISPERSAL_ORACLE_ID,
    DISCOVERY_TEMPLATE_ID,
    DISPERSAL_CAPABILITY,
    DISPERSAL_OP,
    DISPERSAL_RUNTIME_DEPS,
    DISPERSAL_TEMPLATE_ID,
    LOCKER_ESCAPE_EXILE_COUNT,
    LOCKER_ESCAPE_MANA_COST,
    LOCKER_ESCAPE_STATS_FIELD,
    LOCKER_ESCAPE_USE_FIELD,
    LOCKER_GRANT_ESCAPE_CAPABILITY,
    LOCKER_GRANT_ESCAPE_OP,
    LOCKER_GRANT_ESCAPE_RUNTIME_DEPS,
    LOCKER_GRANT_ESCAPE_TEMPLATE_ID,
    LOCKER_ORACLE_ID,
    LOCKER_SURVEIL_TEMPLATE_ID,
    P2_B1_19_ORACLE_IDS,
    is_case_solved,
    validate_locker_escape_option,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_13.json"

_TARGET_ORACLE_IDS = P2_B1_19_ORACLE_IDS


def _cloned_registry_with_sb13_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "library.surveil.fixed_controller")
    for cap_id, deps in (
        (CASE_VISAGE_SOLVE_CAPABILITY, list(CASE_VISAGE_SOLVE_RUNTIME_DEPS)),
        (CASE_VISAGE_COPY_CAPABILITY, list(CASE_VISAGE_COPY_RUNTIME_DEPS)),
        (DISPERSAL_CAPABILITY, list(DISPERSAL_RUNTIME_DEPS)),
        (LOCKER_GRANT_ESCAPE_CAPABILITY, list(LOCKER_GRANT_ESCAPE_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB13 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Swamp", 20), DeckEntry("Island", 20)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg = _cloned_registry_with_sb13_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=cap_reg,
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
    return session, cap_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    face_name: str | None = None,
) -> CardInstance:
    seq = getattr(engine, "_p2_sb13_seq", 0) + 1
    engine._p2_sb13_seq = seq  # type: ignore[attr-defined]
    object_id = f"sb13-obj-{seq:06d}"
    slug = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{slug}-{seq:06d}"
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
        active_face=face_name,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=(
            max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None
        ),
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_lands_and_mana(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    colors: dict[str, int],
) -> None:
    player = engine.state.players[seat]
    for color, count in colors.items():
        if color == "GENERIC":
            player.mana_pool["C"] = player.mana_pool.get("C", 0) + count
        else:
            player.mana_pool[color] = player.mana_pool.get(color, 0) + count
    swamp = db.lookup("Swamp")
    for _ in range(sum(colors.values())):
        _attach_card(engine, swamp, seat, "battlefield")


def _program_with_op(engine: CommanderEngine, oracle_id: str, op: str):
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(isinstance(eff, dict) and eff.get("op") == op for eff in prog.effects):
            return prog
    raise AssertionError(f"No program for oracle_id={oracle_id!r} with op={op!r}")


def _flush_triggers(session: CommanderSession) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    begin_pending_trigger_batch(session.engine)


def _pass_one_resolution(session: CommanderSession, *, max_steps: int = 24):
    """Pass priority until the top stack item resolves or a non-priority decision opens."""
    engine = session.engine
    _flush_triggers(session)
    start_len = len(engine.state.stack)
    if start_len == 0:
        return engine.state.pending_decision
    engine.state.pending_decision = None
    engine._grant_priority(engine.state.active_player)
    engine._issue_priority(engine.state.active_player)
    for _ in range(max_steps):
        dec = engine.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if len(engine.state.stack) < start_len:
            return engine.state.pending_decision
        principals = session.pending_principals()
        if not principals:
            engine.pump()
            principals = session.pending_principals()
            if not principals:
                return engine.state.pending_decision
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
        dec = engine.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if len(engine.state.stack) < start_len:
            return dec
    raise AssertionError("Exceeded max steps resolving top stack item")


class P2Sb13ContractAndWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_native_extension_and_no_python_fallback(self) -> None:
        self.assertIsNotNone(_quorune_rules_native)
        self.assertIs(native_rules.native, _quorune_rules_native)
        self.assertFalse(hasattr(executor, "p2_b1_19_case_visage_solve"))

    def test_compile_register_and_bind_all_three_cards_p2_sb_13(self) -> None:
        cap_reg = _cloned_registry_with_sb13_trusted()
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()

        for op in (CASE_VISAGE_SOLVE_OP, CASE_VISAGE_COPY_OP, LOCKER_GRANT_ESCAPE_OP):
            self.assertIsNotNone(hreg.describe(op), f"Handler not registered for {op}")
        self.assertIn(DISPERSAL_OP, creg.operations)
        self.assertIn("surveil", creg.operations)

        case_ir = compile_oracle_card(
            self.db.by_oracle_id(CASE_VISAGE_ORACLE_ID),
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(case_ir.faces[0].nodes[0].template_id, CASE_VISAGE_UPKEEP_TEMPLATE_ID)
        self.assertEqual(case_ir.faces[0].nodes[1].template_id, CASE_VISAGE_SOLVE_TEMPLATE_ID)
        self.assertEqual(case_ir.faces[0].nodes[2].template_id, CASE_VISAGE_COPY_TEMPLATE_ID)

        split_ir = compile_oracle_card(
            self.db.by_oracle_id(DISCOVERY_DISPERSAL_ORACLE_ID),
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        face_map = {f.face_name: f for f in split_ir.faces}
        self.assertEqual(face_map["Discovery"].nodes[0].template_id, DISCOVERY_TEMPLATE_ID)
        self.assertEqual(face_map["Dispersal"].nodes[0].template_id, DISPERSAL_TEMPLATE_ID)

        locker_ir = compile_oracle_card(
            self.db.by_oracle_id(LOCKER_ORACLE_ID),
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(locker_ir.faces[0].nodes[0].template_id, LOCKER_SURVEIL_TEMPLATE_ID)
        self.assertEqual(locker_ir.faces[0].nodes[1].template_id, LOCKER_GRANT_ESCAPE_TEMPLATE_ID)

        sem = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        for oid in _TARGET_ORACLE_IDS:
            programs = sem.programs_for_oracle(oid)
            self.assertTrue(programs, f"Missing registered programs for {oid}")
            for prog in programs:
                bound = bind_semantic_program_runtime(
                    prog,
                    capability_registry=cap_reg,
                    profile="commander_review",
                )
                self.assertIsNotNone(bound)

    def test_cap_fragment_is_well_formed_and_promotion_ready(self) -> None:
        if not _FRAGMENT_PATH.is_file():
            self.skipTest(f"Local fragment {_FRAGMENT_PATH} absent (gitignored on CI)")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["bundle"], "p2-sb-13")
        cap_ids = {row["id"] for row in data["capabilities"]}
        self.assertEqual(
            cap_ids,
            {
                CASE_VISAGE_SOLVE_CAPABILITY,
                CASE_VISAGE_COPY_CAPABILITY,
                DISPERSAL_CAPABILITY,
                LOCKER_GRANT_ESCAPE_CAPABILITY,
            },
        )
        for row in data["capabilities"]:
            self.assertEqual(row["status"], "tested")
            self.assertEqual(row["blockers"], [])
            for field in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                self.assertTrue(row[field], f"{row['id']} missing {field}")


class P2Sb13CaseOfTheShiftingVisageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_intervening_if_solve_and_solved_designation_noncopiable(self) -> None:
        session, _ = _build_session(self.db, seed=1301)
        engine = session.engine
        case_rec = self.db.by_oracle_id(CASE_VISAGE_ORACLE_ID)
        swamp_rec = self.db.lookup("Swamp")
        case_card = _attach_card(engine, case_rec, "A", "battlefield", ref="A-case")
        self.assertFalse(is_case_solved(case_card))

        # 14 cards in graveyard -> To solve MUST NOT trigger (CR 603.4 / 719.3a).
        for i in range(14):
            _attach_card(engine, swamp_rec, "A", "graveyard", ref=f"A-gy-{i}")
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "ending", "step": "end", "player": "A"},
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 0)
        self.assertFalse(is_case_solved(case_card))

        # 15th card -> To solve triggers.
        fifteenth = _attach_card(engine, swamp_rec, "A", "graveyard", ref="A-gy-14")
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "ending", "step": "end", "player": "A"},
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 1)

        # Intervening-if failure at resolution: remove 1 card before resolution (14 left).
        engine.state.players["A"].zones["graveyard"].remove(fifteenth.object_id)
        engine.state.players["A"].zones["exile"].append(fifteenth.object_id)
        fifteenth.zone = "exile"
        _pass_one_resolution(session)
        self.assertFalse(is_case_solved(case_card))

        # Put 15th card back, trigger again, resolve -> becomes solved!
        engine.state.players["A"].zones["exile"].remove(fifteenth.object_id)
        engine.state.players["A"].zones["graveyard"].append(fifteenth.object_id)
        fifteenth.zone = "graveyard"
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "ending", "step": "end", "player": "A"},
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 1)
        _pass_one_resolution(session)
        self.assertTrue(is_case_solved(case_card))

        # Once solved, stays solved even if graveyard drops below 15 (Scryfall 2024-02-02).
        engine.state.players["A"].zones["graveyard"].remove(fifteenth.object_id)
        engine.state.players["A"].zones["exile"].append(fifteenth.object_id)
        fifteenth.zone = "exile"
        self.assertTrue(is_case_solved(case_card))

        # Noncopiable designation check (CR 719.2): copy_overrides does not contain case_solved.
        self.assertNotIn(CASE_VISAGE_SOLVED_ANNOTATION, case_card.annotations.get("copy_overrides", {}))

    def test_solved_copies_nonlegendary_creature_spell_as_token_and_skips_legendary(self) -> None:
        session, _ = _build_session(self.db, seed=1302)
        engine = session.engine
        case_rec = self.db.by_oracle_id(CASE_VISAGE_ORACLE_ID)
        bear_rec = self.db.lookup("Grizzly Bears")
        leg_rec = self.db.lookup("Isamaru, Hound of Konda")

        from quorune.semantics import SemanticProgram

        bear_prog = SemanticProgram(
            key=f"test:permanent:{bear_rec.oracle_id}",
            ability_id="test:permanent:grizzly-bears",
            label=bear_rec.name,
            destination="battlefield",
            trust_level="provisional",
            oracle_id=bear_rec.oracle_id,
        )
        engine.semantics.put(bear_prog)
        case_card = _attach_card(engine, case_rec, "A", "battlefield", ref="A-case")
        bear_card = _attach_card(engine, bear_rec, "A", "stack", ref="A-bear")
        bear_item = StackItem(
            stack_id="sb13-stack-bear-1",
            ref="S-bear-1",
            kind="spell",
            controller="A",
            label=bear_rec.name,
            source_object_id=bear_card.object_id,
            card_object_id=bear_card.object_id,
            semantic_key=bear_prog.key,
        )
        engine.state.stack.append(bear_item)

        # Unsolved Case MUST NOT trigger on nonlegendary creature cast.
        engine._dispatch_semantic_event(
            "spell.cast",
            {
                "controller": "A",
                "types": ["creature"],
                "supertypes": [],
                "stack_ref": bear_item.ref,
                "object_id": bear_card.object_id,
            },
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 1)

        # Mark solved -> legendary creature cast MUST NOT trigger.
        case_card.annotations[CASE_VISAGE_SOLVED_ANNOTATION] = True
        leg_card = _attach_card(engine, leg_rec, "A", "stack", ref="A-leg")
        leg_item = StackItem(
            stack_id="sb13-stack-leg-1",
            ref="S-leg-1",
            kind="spell",
            controller="A",
            label=leg_rec.name,
            source_object_id=leg_card.object_id,
            card_object_id=leg_card.object_id,
        )
        engine.state.stack.append(leg_item)
        engine._dispatch_semantic_event(
            "spell.cast",
            {
                "controller": "A",
                "types": ["creature"],
                "supertypes": ["legendary"],
                "stack_ref": leg_item.ref,
                "object_id": leg_card.object_id,
            },
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 2)

        # Opponent casting nonlegendary creature MUST NOT trigger.
        opp_bear = _attach_card(engine, bear_rec, "B", "stack", ref="B-bear")
        opp_item = StackItem(
            stack_id="sb13-stack-bear-b",
            ref="S-bear-b",
            kind="spell",
            controller="B",
            label=bear_rec.name,
            source_object_id=opp_bear.object_id,
            card_object_id=opp_bear.object_id,
        )
        engine.state.stack.append(opp_item)
        engine._dispatch_semantic_event(
            "spell.cast",
            {
                "controller": "B",
                "types": ["creature"],
                "supertypes": [],
                "stack_ref": opp_item.ref,
                "object_id": opp_bear.object_id,
            },
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 3)

        # Remove leg & opp cards/items so state stays invariant; trigger on A's nonlegendary Grizzly Bears!
        del engine.state.cards[leg_card.object_id]
        del engine.state.cards[opp_bear.object_id]
        engine.state.stack = [bear_item]
        engine._dispatch_semantic_event(
            "spell.cast",
            {
                "controller": "A",
                "types": ["creature"],
                "supertypes": [],
                "stack_ref": bear_item.ref,
                "object_id": bear_card.object_id,
            },
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 2)
        # Resolve trigger (and auto-passed stack items): copy becomes a TOKEN Grizzly Bears
        # BEFORE the original nontoken Grizzly Bears resolves onto the battlefield!
        before_tokens = [
            c for c in engine.state.cards.values() if c.zone == "battlefield" and c.is_token
        ]
        while engine.state.stack:
            _pass_one_resolution(session)
        after_tokens = [
            c for c in engine.state.cards.values() if c.zone == "battlefield" and c.is_token
        ]
        self.assertEqual(len(after_tokens), len(before_tokens) + 1)
        self.assertEqual(after_tokens[-1].controller, "A")
        self.assertIn("Grizzly Bears", after_tokens[-1].printed_name)
        self.assertEqual(bear_card.zone, "battlefield")
        self.assertFalse(bear_card.is_token)
        # Verify the spell copy was created on the stack while the original was still resolving
        # (resolving BEFORE the original per Scryfall 2024-02-02).
        copy_events = [ev for ev in engine.state.events if ev.code == "stack.copy"]
        self.assertTrue(copy_events, "Expected a stack.copy event from solved Case trigger")

    def test_upkeep_surveil_1_trigger(self) -> None:
        session, _ = _build_session(self.db, seed=1303)
        engine = session.engine
        case_rec = self.db.by_oracle_id(CASE_VISAGE_ORACLE_ID)
        _attach_card(engine, case_rec, "A", "battlefield", ref="A-case")
        top_id = engine.state.players["A"].zones["library"][-1]
        top_ref = engine.state.cards[top_id].ref
        gy_before = len(engine.state.players["A"].zones["graveyard"])

        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "beginning", "step": "upkeep", "player": "A"},
        )
        _flush_triggers(session)
        self.assertEqual(len(engine.state.stack), 1)
        dec = _pass_one_resolution(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.actors, ["A"])
        # Opponent B must not see A's private surveil card ref.
        self.assertNotIn("B", dec.payload_by_actor)

        res = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": {"graveyard": [top_ref], "top": []}},
        )
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(len(engine.state.players["A"].zones["graveyard"]), gy_before + 1)
        self.assertEqual(engine.state.cards[top_id].zone, "graveyard")


class P2Sb13DiscoveryDispersalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_discovery_surveils_two_then_draws_one_in_sequence(self) -> None:
        session, _ = _build_session(self.db, seed=1304)
        engine = session.engine
        split_rec = self.db.by_oracle_id(DISCOVERY_DISPERSAL_ORACLE_ID)
        disc_card = _attach_card(engine, split_rec, "A", "stack", ref="A-disc", face_name="Discovery")
        disc_prog = _program_with_op(engine, DISCOVERY_DISPERSAL_ORACLE_ID, "surveil")
        lib = engine.state.players["A"].zones["library"]
        top_two = [engine.state.cards[lib[-1]].ref, engine.state.cards[lib[-2]].ref]
        third_id = lib[-3]
        hand_before = len(engine.state.players["A"].zones["hand"])

        engine.state.stack.append(
            StackItem(
                stack_id="sb13-stack-disc",
                ref="S-disc-1",
                kind="spell",
                controller="A",
                label="Discovery",
                source_object_id=disc_card.object_id,
                card_object_id=disc_card.object_id,
                semantic_key=disc_prog.key,
            )
        )
        dec = _pass_one_resolution(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.actors, ["A"])
        # Put both top cards into graveyard -> then draws the 3rd card!
        res = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": {"graveyard": top_two, "top": []}},
        )
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertEqual(engine.state.cards[third_id].zone, "hand")

    def test_dispersal_apnap_bounce_then_private_simultaneous_discard_and_replay_hash(self) -> None:
        from quorune.permissions import CapabilityManager

        session, _ = _build_session(self.db, seed=1305)
        setup_engine = session.engine
        split_rec = self.db.by_oracle_id(DISCOVERY_DISPERSAL_ORACLE_ID)
        bear_rec = self.db.lookup("Grizzly Bears")  # MV 2
        angel_rec = self.db.lookup("Serra Angel")  # MV 5
        swamp_rec = self.db.lookup("Swamp")  # land

        # Opponent B: Bear (MV 2) + Serra Angel (MV 5) -> MUST bounce Serra Angel!
        b_bear_obj = _attach_card(setup_engine, bear_rec, "B", "battlefield", ref="B-bear").object_id
        b_angel_obj = _attach_card(setup_engine, angel_rec, "B", "battlefield", ref="B-angel").object_id
        b_hand_obj = _attach_card(setup_engine, swamp_rec, "B", "hand", ref="B-hand-card").object_id

        # Opponent C: ONLY lands -> skips bounce, STILL discards!
        _attach_card(setup_engine, swamp_rec, "C", "battlefield", ref="C-land")
        c_hand_obj = _attach_card(setup_engine, swamp_rec, "C", "hand", ref="C-hand-card").object_id

        # Opponent D: Bear (MV 2) -> bounces Bear!
        d_bear_obj = _attach_card(setup_engine, bear_rec, "D", "battlefield", ref="D-bear").object_id
        d_hand_obj = _attach_card(setup_engine, swamp_rec, "D", "hand", ref="D-hand-card").object_id

        disp_card = _attach_card(setup_engine, split_rec, "A", "stack", ref="A-disp", face_name="Dispersal")
        disp_prog = _program_with_op(setup_engine, DISCOVERY_DISPERSAL_ORACLE_ID, DISPERSAL_OP)
        setup_engine.state.stack.append(
            StackItem(
                stack_id="sb13-stack-disp",
                ref="S-disp-1",
                kind="spell",
                controller="A",
                label="Dispersal",
                source_object_id=disp_card.object_id,
                card_object_id=disp_card.object_id,
                semantic_key=disp_prog.key,
            )
        )
        saved_state = copy.deepcopy(setup_engine.state)

        def _run_scenario() -> tuple[str, dict]:
            engine = session.engine
            b_bear = engine.state.cards[b_bear_obj]
            b_angel = engine.state.cards[b_angel_obj]
            b_hand = engine.state.cards[b_hand_obj]
            c_hand = engine.state.cards[c_hand_obj]
            d_bear = engine.state.cards[d_bear_obj]
            d_hand = engine.state.cards[d_hand_obj]
            dec_b = _pass_one_resolution(session)

            # Bounce step 1: Opponent B (only Serra Angel is legal!).
            self.assertIsNotNone(dec_b)
            self.assertEqual(dec_b.actors, ["B"])
            legal_b = dec_b.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]["legal_refs"]
            self.assertEqual(legal_b, ["B-angel"])
            res = session.act("pilot:B", {"action_id": "choose", "cards": ["B-angel"]})
            self.assertTrue(res.ok, res.summary)

            # Bounce step 2: Opponent C skipped (only lands) -> Opponent D!
            # D knows B chose B-angel (Scryfall 2018-10-05).
            dec_d = engine.state.pending_decision
            self.assertIsNotNone(dec_d)
            self.assertEqual(dec_d.actors, ["D"])
            self.assertEqual(dec_d.payload_by_actor["D"]["chosen_by_prior_players"], ["B-angel"])
            # B's Angel is still on battlefield until simultaneous bounce finishes.
            self.assertEqual(b_angel.zone, "battlefield")
            res = session.act("pilot:D", {"action_id": "choose", "cards": ["D-bear"]})
            self.assertTrue(res.ok, res.summary)

            # Simultaneous bounce happened; now both B-angel and D-bear are in owners' hands.
            self.assertEqual(b_angel.zone, "hand")
            self.assertEqual(d_bear.zone, "hand")
            self.assertEqual(b_bear.zone, "battlefield")

            # Private discard step: B -> C -> D (NEVER leak prior discards in payload!).
            dec_disc_b = engine.state.pending_decision
            self.assertIsNotNone(dec_disc_b)
            self.assertEqual(dec_disc_b.actors, ["B"])
            self.assertNotIn("chosen_by_prior_players", dec_disc_b.payload_by_actor["B"])
            res = session.act("pilot:B", {"action_id": "choose", "cards": [b_hand.ref]})
            self.assertTrue(res.ok, res.summary)
            # B's card stays in hand until simultaneous discard finishes!
            self.assertEqual(b_hand.zone, "hand")

            dec_disc_c = engine.state.pending_decision
            self.assertIsNotNone(dec_disc_c)
            self.assertEqual(dec_disc_c.actors, ["C"])
            self.assertNotIn("chosen_by_prior_players", dec_disc_c.payload_by_actor["C"])
            res = session.act("pilot:C", {"action_id": "choose", "cards": [c_hand.ref]})
            self.assertTrue(res.ok, res.summary)

            dec_disc_d = engine.state.pending_decision
            self.assertIsNotNone(dec_disc_d)
            self.assertEqual(dec_disc_d.actors, ["D"])
            self.assertNotIn("chosen_by_prior_players", dec_disc_d.payload_by_actor["D"])
            res = session.act("pilot:D", {"action_id": "choose", "cards": [d_hand.ref]})
            self.assertTrue(res.ok, res.summary)

            # All three discards committed simultaneously!
            summary = {
                "b_hand": b_hand.zone,
                "c_hand": c_hand.zone,
                "d_hand": d_hand.zone,
                "b_angel": b_angel.zone,
                "d_bear": d_bear.zone,
                "b_bear": b_bear.zone,
            }
            return authoritative_state_hash(engine.state), summary

        h1, s1 = _run_scenario()
        session.engine.state = copy.deepcopy(saved_state)
        session.engine.permissions = CapabilityManager(session.engine.state)
        h2, s2 = _run_scenario()
        self.assertEqual(h1, h2)
        self.assertEqual(
            s1,
            {
                "b_hand": "graveyard",
                "c_hand": "graveyard",
                "d_hand": "graveyard",
                "b_angel": "hand",
                "d_bear": "hand",
                "b_bear": "battlefield",
            },
        )
        self.assertEqual(s1, s2)


class P2Sb13GrimCaptainsLockerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_locker_surveil_one_activated_ability(self) -> None:
        session, _ = _build_session(self.db, seed=1306)
        engine = session.engine
        locker_rec = self.db.by_oracle_id(LOCKER_ORACLE_ID)
        locker = _attach_card(engine, locker_rec, "A", "battlefield", ref="A-locker")
        top_id = engine.state.players["A"].zones["library"][-1]
        top_ref = engine.state.cards[top_id].ref

        # Resolve node 0 ({T}: Surveil 1.)
        surveil_prog = _program_with_op(engine, LOCKER_ORACLE_ID, "surveil")
        locker.tapped = True
        engine.state.stack.append(
            StackItem(
                stack_id="sb13-stack-locker-surveil",
                ref="S-locker-surveil",
                kind="activated_ability",
                controller="A",
                label="The Grim Captain's Locker",
                source_object_id=locker.object_id,
                semantic_key=surveil_prog.key,
            )
        )
        dec = _pass_one_resolution(session)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.actors, ["A"])
        res = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": {"graveyard": [], "top": [top_ref]}},
        )
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(engine.state.cards[top_id].zone, "library")
        self.assertEqual(engine.state.players["A"].zones["library"][-1], top_id)

    def test_locker_grant_escape_snapshots_gy_creatures_and_expires_next_turn(self) -> None:
        session, _ = _build_session(self.db, seed=1307)
        engine = session.engine
        locker_rec = self.db.by_oracle_id(LOCKER_ORACLE_ID)
        bear_rec = self.db.lookup("Grizzly Bears")
        swamp_rec = self.db.lookup("Swamp")

        locker = _attach_card(engine, locker_rec, "A", "battlefield", ref="A-locker")
        early_bear = _attach_card(engine, bear_rec, "A", "graveyard", ref="A-early-bear")
        gy_land = _attach_card(engine, swamp_rec, "A", "graveyard", ref="A-gy-land")
        opp_bear = _attach_card(engine, bear_rec, "B", "graveyard", ref="B-opp-bear")
        # 4 other cards to pay Escape exile cost
        exile_fodder = [
            _attach_card(engine, swamp_rec, "A", "graveyard", ref=f"A-fodder-{i}")
            for i in range(4)
        ]

        grant_prog = _program_with_op(engine, LOCKER_ORACLE_ID, LOCKER_GRANT_ESCAPE_OP)
        engine.state.stack.append(
            StackItem(
                stack_id="sb13-stack-locker-grant",
                ref="S-locker-grant",
                kind="activated_ability",
                controller="A",
                label="The Grim Captain's Locker",
                source_object_id=locker.object_id,
                semantic_key=grant_prog.key,
            )
        )
        _pass_one_resolution(session)

        # Early creature in A's graveyard has Escape—{3}{B}, Exile 4 other cards!
        self.assertTrue(compiled_granted_escape_permission(engine, "A", early_bear))
        options = granted_escape_base_options(engine, "A", early_bear, [])
        self.assertEqual(len(options), 1)
        opt = options[0]
        self.assertIn(LOCKER_ESCAPE_USE_FIELD, opt)
        self.assertEqual(opt["fixed_cast_lifecycle"]["exile_count"], LOCKER_ESCAPE_EXILE_COUNT)
        self.assertEqual(opt["fixed_cast_lifecycle"]["cost_text"], LOCKER_ESCAPE_MANA_COST)
        self.assertTrue(
            validate_locker_escape_option(engine, "A", early_bear, opt, origin="graveyard")
        )

        # Noncreature card in A's graveyard does NOT gain Escape.
        self.assertFalse(compiled_granted_escape_permission(engine, "A", gy_land))
        # Opponent's creature in B's graveyard does NOT gain Escape.
        self.assertFalse(compiled_granted_escape_permission(engine, "B", opp_bear))

        # Creature entering A's graveyard AFTER resolution does NOT gain Escape (CR 611.2c).
        late_bear = _attach_card(engine, bear_rec, "A", "graveyard", ref="A-late-bear")
        self.assertFalse(compiled_granted_escape_permission(engine, "A", late_bear))

        # Grant persists even if the Locker leaves the battlefield later this turn!
        engine.state.players["A"].zones["battlefield"].remove(locker.object_id)
        locker.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(locker.object_id)
        self.assertTrue(compiled_granted_escape_permission(engine, "A", early_bear))

        # Real Escape cast option commit: pay {3}{B} + exile 4 other cards from graveyard.
        _add_lands_and_mana(engine, self.db, "A", {"GENERIC": 3, "B": 1})
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        engine._grant_priority("A")
        engine._issue_priority("A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_offer = [
            (action, price)
            for action in actions
            if action.get("card") == early_bear.ref or action.get("id") == f"cast:{early_bear.ref}"
            for price in action.get("cost_options", ())
            if price.get("choice_schema", {}).get("exile_cards", {}).get("count") == 4
        ]
        self.assertTrue(cast_offer, f"Missing Escape cost offer for {early_bear.ref}")
        action, price = cast_offer[0]
        cast_res = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "from": "graveyard",
                "cost_option": price["id"],
                "pay": "auto",
                "targets": [],
                "exile_cards": [c.ref for c in exile_fodder],
            },
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.assertEqual(early_bear.zone, "battlefield")
        for fodder in exile_fodder:
            self.assertEqual(fodder.zone, "exile")

        # Cleanup / next turn expiration: grants from previous turn_sequence are inactive.
        fresh_bear = _attach_card(engine, bear_rec, "A", "graveyard", ref="A-fresh-bear")
        grants = list(engine.state.players["A"].stats.get(LOCKER_ESCAPE_STATS_FIELD, ()))
        grants.append(
            {
                "schema_version": 1,
                "turn_sequence": engine.state.turn_sequence,
                "source_object_id": locker.object_id,
                "source_logical_object_id": locker.logical_object_id,
                "stack_ref": "S-test-expire",
                "target_object_id": fresh_bear.object_id,
                "target_logical_object_id": fresh_bear.logical_object_id,
                "mana_cost": LOCKER_ESCAPE_MANA_COST,
                "exile_count": LOCKER_ESCAPE_EXILE_COUNT,
            }
        )
        engine.state.players["A"].stats[LOCKER_ESCAPE_STATS_FIELD] = grants
        self.assertTrue(compiled_granted_escape_permission(engine, "A", fresh_bear))
        engine.state.turn_sequence += 1
        self.assertFalse(compiled_granted_escape_permission(engine, "A", fresh_bear))


if __name__ == "__main__":
    unittest.main()
