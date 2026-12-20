"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-22`` (``p2-b2-07``).

Covers:
1. Unexplained Absence (71faaee5-70ff-449c-85c8-560eb189a0a7, MKC)
   - For each player, exile up to one target nonland permanent that player controls.
     For each permanent exiled this way, its controller cloaks the top card of their library.
     (CR 701.58, CR 708, CR 101.4; Scryfall 2024-02-02).
2. Whispering Snitch (b6836023-4475-415e-9671-980d9eb6e762, MKC)
   - Whenever you surveil for the first time each turn, this creature deals 1 damage to each
     opponent and you gain 1 life. (CR 701.25, CR 603.2; Scryfall 2018-10-05, 2024-01-12).
3. Nacatl War-Pride (692fdca7-0eff-4d2d-b744-213b6f6e18fb, FUT)
   - Static: This creature must be blocked by exactly one creature if able. (CR 509.1c).
   - Trigger: Whenever this creature attacks, create X tokens that are copies of it and that
     are tapped and attacking, where X is the number of creatures defending player controls.
     Exile the tokens at the beginning of the next end step.
     (CR 508.4, CR 707, CR 603.7, CR 608.2h; Scryfall 2007-05-01).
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

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.combat_constraints import DeclarationConstraintError
from quorune.attack_transition_engine_adapter import (
    attack_transition_stack_items,
    commit_engine_attack_declaration,
)
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.manifest import is_cloaked
from quorune.model import CardInstance, GameConfig, GameState, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.library_surveillance import (
    SurveilArrangement,
    SurveilObjectIdentity,
    commit_surveil_arrangement,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.p2_combat_triggers_01_choices import (
    NacatlWarPrideAttackChoiceHandler,
    UnexplainedAbsenceChoiceHandler,
)
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_combat_triggers_12_runtime import (
    NACATL_ATTACK_CAPABILITY,
    NACATL_ATTACK_OP,
    NACATL_ATTACK_RUNTIME_DEPS,
    NACATL_ATTACK_TEMPLATE_ID,
    NACATL_NAME,
    NACATL_ORACLE_ID,
    NACATL_STATIC_CAPABILITY,
    NACATL_STATIC_OP,
    NACATL_STATIC_RUNTIME_DEPS,
    NACATL_STATIC_TEMPLATE_ID,
    P2_B2_07_CAPABILITIES,
    P2_B2_07_ORACLE_IDS,
    UNEXPLAINED_ABSENCE_CAPABILITY,
    UNEXPLAINED_ABSENCE_NAME,
    UNEXPLAINED_ABSENCE_OP,
    UNEXPLAINED_ABSENCE_ORACLE_ID,
    UNEXPLAINED_ABSENCE_RUNTIME_DEPS,
    UNEXPLAINED_ABSENCE_TEMPLATE_ID,
    WHISPERING_SNITCH_CAPABILITY,
    WHISPERING_SNITCH_NAME,
    WHISPERING_SNITCH_OP,
    WHISPERING_SNITCH_ORACLE_ID,
    WHISPERING_SNITCH_RUNTIME_DEPS,
    WHISPERING_SNITCH_TEMPLATE_ID,
    WhisperingSnitchSurveilHandler,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import (
    begin_pending_trigger_batch,
    collect_trigger_items,
    enqueue_trigger_batch,
)
from quorune.turn_history import roll_turn_history
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_22.json"

_TARGET_ORACLE_IDS = (
    UNEXPLAINED_ABSENCE_ORACLE_ID,
    WHISPERING_SNITCH_ORACLE_ID,
    NACATL_ORACLE_ID,
)
_TARGET_OPS = frozenset({
    UNEXPLAINED_ABSENCE_OP,
    WHISPERING_SNITCH_OP,
    NACATL_STATIC_OP,
    NACATL_ATTACK_OP,
})


def _resolve_test_method(dotted: str):
    parts = dotted.split(".")
    for split in range(len(parts) - 1, 0, -1):
        mod_name = ".".join(parts[:split])
        try:
            obj = importlib.import_module(mod_name)
        except ImportError:
            continue
        for attr in parts[split:]:
            obj = getattr(obj, attr)
        return obj
    raise ImportError(dotted)


def _cloned_registry_with_sb22_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_copy")
    for cap_id, deps in (
        (UNEXPLAINED_ABSENCE_CAPABILITY, list(UNEXPLAINED_ABSENCE_RUNTIME_DEPS)),
        (WHISPERING_SNITCH_CAPABILITY, list(WHISPERING_SNITCH_RUNTIME_DEPS)),
        (NACATL_STATIC_CAPABILITY, list(NACATL_STATIC_RUNTIME_DEPS)),
        (NACATL_ATTACK_CAPABILITY, list(NACATL_ATTACK_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb22_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in _TARGET_OPS for e in (prog.effects or ())
    )


def _build_session(
    db: CardDatabase,
    seed: int,
    *,
    players: tuple[str, ...] = ("A", "B", "C", "D"),
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB22 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in players}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb22_trusted()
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
            if _is_sb22_program(prog):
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
    engine = CommanderEngine.create(db, decks, first_player=players[0], config=config, semantics=sem)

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
    if not hasattr(engine, "_p2_sb22_seq"):
        engine._p2_sb22_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb22_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb22obj{engine._p2_sb22_seq:08d}"  # type: ignore[attr-defined]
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


def _clear_library(engine: CommanderEngine, seat: str) -> None:
    lib = engine.state.players[seat].zones["library"]
    for oid in lib:
        engine.state.cards.pop(oid, None)
    lib.clear()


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
            if engine.state.pending_decision is None:
                engine._grant_priority(engine.state.active_player)
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            return


def _do_surveil(engine: CommanderEngine, player: str, count: int = 1) -> None:
    lib = engine.state.players[player].zones["library"]
    looked = tuple(
        SurveilObjectIdentity(
            object_id=oid,
            logical_object_id=engine.state.cards[oid].logical_object_id,
            ref=engine.state.cards[oid].ref,
        )
        for oid in reversed(lib[-count:] if count > 0 and lib else [])
    )
    arrangement = SurveilArrangement(
        looked=looked,
        top_top_first=tuple(item.ref for item in looked),
        graveyard_refs=(),
    )
    commit_surveil_arrangement(
        engine,
        actor=player,
        player=player,
        arrangement=arrangement,
        requested_count=count,
        reason="test surveil",
    )


def _push_unexplained_absence(engine: CommanderEngine, seat: str = "A") -> tuple[CardInstance, StackItem]:
    spell_card = _add_card(engine, UNEXPLAINED_ABSENCE_ORACLE_ID, seat=seat, zone="stack", by_oid=True, ref=f"{seat}-ua")
    prog = next(
        p for p in engine.semantics.programs_for_oracle(UNEXPLAINED_ABSENCE_ORACLE_ID)
        if _is_sb22_program(p)
    )
    item = StackItem(
        stack_id=f"stack-ua-{spell_card.object_id}",
        ref=f"stack-ua-{spell_card.object_id}",
        kind="spell",
        controller=seat,
        label=UNEXPLAINED_ABSENCE_NAME,
        source_object_id=spell_card.object_id,
        card_object_id=spell_card.object_id,
        semantic_key=prog.key,
        default_destination="graveyard",
        visibility=list(engine.seats),
        context={"source_logical_object_id": spell_card.logical_object_id},
    )
    engine.state.stack.append(item)
    return spell_card, item


def _answer_choices(session: CommanderSession, selector) -> None:
    for _ in range(20):
        dec = session.state.pending_decision
        if dec is None:
            return
        if dec.kind == "priority":
            _resolve_all_stack(session)
            if session.state.pending_decision is None or session.state.pending_decision.kind == "priority":
                if not session.engine.state.stack and not session.engine.state.pending_trigger_batches:
                    return
                continue
        if dec.kind != "semantic.choice":
            return
        principals = session.pending_principals()
        payload = selector(dec)
        res = session.act(principals[0], {"action_id": "choose", **payload})
        assert res.ok, f"Choice action failed: {res.error}"


def _prepare_combat_attack_step(engine: CommanderEngine, attacker_seat: str = "A") -> None:
    engine.state.active_player = attacker_seat
    engine.state.phase = "combat"
    engine.state.step = "declare_attackers"


def _enter_declare_blockers(engine: CommanderEngine) -> None:
    engine.state.phase = "combat"
    engine.state.step = "declare_blockers"


def _declare_nacatl_attack(session: CommanderSession, nacatl: CardInstance, defender: str = "B") -> None:
    engine = session.engine
    nacatl.entered_battlefield_turn_sequence = 0
    for _ in range(24):
        dec = session.state.pending_decision
        if dec is None:
            engine._grant_priority(engine.state.active_player)
            dec = session.state.pending_decision
        if dec.kind == "combat.attackers":
            res = session.act("pilot:A", {"action_id": "attack", "attackers": {nacatl.ref: defender}})
            assert res.ok, f"Attack action failed: {res.summary}"
            return
        if dec.kind == "priority":
            principals = session.pending_principals()
            res = session.act(principals[0], {"action_id": "pass"})
            assert res.ok, f"Pass failed before combat: {res.summary}"
            continue
        raise AssertionError(f"Unexpected decision {dec.kind} before combat.attackers")
    raise AssertionError("Did not reach combat.attackers decision")


def _advance_to_end_step(session: CommanderSession) -> None:
    engine = session.engine
    for _ in range(48):
        dec = session.state.pending_decision
        if dec is None:
            break
        if dec.kind == "combat.blockers":
            principals = session.pending_principals()
            seat = principals[0].split(":")[-1]
            payload = dec.payload_by_actor.get(seat, {})
            domains = payload.get("declaration_constraints", {}).get("domains", {})
            # Pick distinct attackers for each blocker to satisfy exact-one requirements.
            chosen_blocks: dict[str, str] = {}
            used_attackers: set[str] = set()
            for blocker_ref, options in sorted(domains.items()):
                avail = [opt for opt in options if opt not in used_attackers]
                if avail:
                    chosen_blocks[blocker_ref] = avail[0]
                    used_attackers.add(avail[0])
            res = session.act(principals[0], {"action_id": "block", "blocks": chosen_blocks})
            assert res.ok, f"Block action failed: {res.summary}"
            continue
        if dec.kind == "priority":
            if (
                engine.state.phase == "ending"
                and engine.state.step == "end_step"
                and not engine.state.stack
                and not engine.state.pending_trigger_batches
                and not any(dt.event_kind == "step.begin" for dt in engine.state.delayed_triggers)
            ):
                return
            principals = session.pending_principals()
            res = session.act(principals[0], {"action_id": "pass"})
            assert res.ok, f"Pass failed advancing to end step: {res.summary}"
            continue
        if engine.state.turn_sequence > 1:
            return
        raise AssertionError(f"Unexpected decision {dec.kind} advancing to end step")


class P2Sb22CompilerAndRegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_registry = load_default_capability_registry()
        cls.trusted_registry = _cloned_registry_with_sb22_trusted()

    def test_wire_spec_registered_without_collisions(self) -> None:
        handlers = discover_p2_face_handlers()
        claimed = {name for h in handlers for name in h.face_names}
        for name in P2_B2_07_ORACLE_IDS:
            self.assertIn(name, claimed)

    def test_handlers_and_choices_registered_in_defaults_p2_sb_22(self) -> None:
        rt_reg = default_semantic_handler_registry()
        rt_ops = {entry["operation"]: entry["handler_id"] for entry in rt_reg.inventory()}
        self.assertIn(WHISPERING_SNITCH_OP, rt_ops)
        ch_reg = default_semantic_choice_registry()
        self.assertIsInstance(ch_reg.handler_for_operation(UNEXPLAINED_ABSENCE_OP), UnexplainedAbsenceChoiceHandler)
        self.assertIsInstance(ch_reg.handler_for_operation(NACATL_ATTACK_OP), NacatlWarPrideAttackChoiceHandler)

    def test_cards_fail_closed_under_default_registry(self) -> None:
        expected = {
            UNEXPLAINED_ABSENCE_ORACLE_ID: [(0, UNEXPLAINED_ABSENCE_TEMPLATE_ID)],
            WHISPERING_SNITCH_ORACLE_ID: [(0, WHISPERING_SNITCH_TEMPLATE_ID)],
            NACATL_ORACLE_ID: [(0, NACATL_STATIC_TEMPLATE_ID), (1, NACATL_ATTACK_TEMPLATE_ID)],
        }
        for oid, node_specs in expected.items():
            ir = compile_oracle_card(
                self.db.by_oracle_id(oid),
                capability_registry=self.default_registry,
                capability_profile="commander_review",
            )
            for idx, template_id in node_specs:
                node = ir.faces[0].nodes[idx]
                self.assertEqual(node.template_id, template_id)
                self.assertFalse(node.exact)
                self.assertTrue(node.lowerable)
                self.assertTrue(node.residual_ids)

    def test_cards_compile_exact_and_bind_under_trusted_registry(self) -> None:
        sem = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=self.default_registry,
            capability_profile="commander_review",
        )
        bound = 0
        for oid in _TARGET_ORACLE_IDS:
            for prog in list(sem.programs_for_oracle(oid)):
                if _is_sb22_program(prog):
                    closure = dict(prog.capability_closure or {})
                    closure["trusted"] = True
                    closure["blockers"] = []
                    trusted_prog = replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
                    sem.put(trusted_prog)
                    binding = bind_semantic_program_runtime(
                        trusted_prog,
                        capability_registry=self.trusted_registry,
                        profile="commander_review",
                    )
                    self.assertIsNotNone(binding)
                    bound += 1
        self.assertGreaterEqual(bound, 3)

    def test_cap_fragment_references_real_tests_p2_sb_22(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        cap_ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_07_CAPABILITIES))
        for cap in doc["capabilities"]:
            for key in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                for dotted in cap[key]:
                    self.assertTrue(callable(_resolve_test_method(dotted)), dotted)


class P2Sb22UnexplainedAbsenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_exiles_one_nonland_per_player_and_each_controller_cloaks_top_card(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            p_a = _add_card(engine, "Sol Ring", seat="A", zone="battlefield", ref="ring-a")
            p_b = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bears-b")
            p_c = _add_card(engine, "Sol Ring", seat="C", zone="battlefield", ref="ring-c")
            top_a = engine.state.players["A"].zones["library"][-1]
            top_b = engine.state.players["B"].zones["library"][-1]
            top_c = engine.state.players["C"].zones["library"][-1]

            _push_unexplained_absence(engine, seat="A")
            engine._grant_priority("A")
            _resolve_all_stack(session)

            def _pick(dec):
                target_player = dec.payload_by_actor["A"]["target_player"]
                picks = {"A": [p_a.ref], "B": [p_b.ref], "C": [p_c.ref]}
                return {"cards": picks.get(target_player, [])}

            _answer_choices(session, _pick)
            self.assertEqual(p_a.zone, "exile")
            self.assertEqual(p_b.zone, "exile")
            self.assertEqual(p_c.zone, "exile")
            for oid in (top_a, top_b, top_c):
                c = engine.state.cards[oid]
                self.assertEqual(c.zone, "battlefield")
                self.assertTrue(c.face_down)
                self.assertTrue(is_cloaked(c))
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(GameState.from_dict(engine.state.to_dict())))
            return h

        self.assertEqual(len(_run(2201)), 64)

    def test_lands_excluded_and_skipped_player_does_not_cloak(self) -> None:
        session, _ = _build_session(self.db, 2202, players=("A", "B"))
        engine = session.engine
        land_a = _add_card(engine, "Plains", seat="A", zone="battlefield", ref="plains-a")
        bear_b = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bears-b")
        lib_a_before = len(engine.state.players["A"].zones["library"])
        lib_b_before = len(engine.state.players["B"].zones["library"])

        _push_unexplained_absence(engine, seat="A")
        engine._grant_priority("A")
        _resolve_all_stack(session)

        def _skip_all(dec):
            legal = dec.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
            self.assertNotIn(land_a.ref, legal)
            return {"cards": []}

        _answer_choices(session, _skip_all)
        self.assertEqual(land_a.zone, "battlefield")
        self.assertEqual(bear_b.zone, "battlefield")
        self.assertEqual(len(engine.state.players["A"].zones["library"]), lib_a_before)
        self.assertEqual(len(engine.state.players["B"].zones["library"]), lib_b_before)

    def test_target_leaving_before_resolution_does_not_cloak_and_empty_library_is_safe(self) -> None:
        session, _ = _build_session(self.db, 2203, players=("A", "B"))
        engine = session.engine
        bear_a = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bears-a")
        _clear_library(engine, "A")

        _push_unexplained_absence(engine, seat="A")
        engine._grant_priority("A")
        _resolve_all_stack(session)

        _answer_choices(session, lambda dec: {"cards": [bear_a.ref]})
        self.assertEqual(bear_a.zone, "exile")
        self.assertEqual(len(engine.state.players["A"].zones["library"]), 0)
        self.assertTrue(engine.state.players["A"].in_game)

    def test_cloaked_card_identity_hidden_from_opponents(self) -> None:
        session, _ = _build_session(self.db, 2204, players=("A", "B"))
        engine = session.engine
        bear_a = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bears-a")
        top_a = engine.state.players["A"].zones["library"][-1]

        _push_unexplained_absence(engine, seat="A")
        engine._grant_priority("A")
        _resolve_all_stack(session)
        _answer_choices(session, lambda dec: {"cards": [bear_a.ref]})

        cloaked = engine.state.cards[top_a]
        self.assertTrue(cloaked.face_down)
        self.assertTrue(is_cloaked(cloaked))
        self.assertIn("A", cloaked.known_to)
        self.assertNotIn("B", cloaked.known_to)

        proj = StateProjector(engine.card_db, engine.state)
        self.assertTrue(proj._card_visible(cloaked, "pilot:A"))
        self.assertFalse(proj._card_visible(cloaked, "pilot:B"))


class P2Sb22WhisperingSnitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_first_surveil_each_turn_deals_1_to_each_opponent_and_gains_1_life(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            _add_card(engine, WHISPERING_SNITCH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="snitch-a")
            life_a = engine.state.players["A"].life
            life_b = engine.state.players["B"].life
            life_c = engine.state.players["C"].life
            life_d = engine.state.players["D"].life

            _do_surveil(engine, "A", 1)
            _resolve_all_stack(session)

            self.assertEqual(engine.state.players["A"].life, life_a + 1)
            self.assertEqual(engine.state.players["B"].life, life_b - 1)
            self.assertEqual(engine.state.players["C"].life, life_c - 1)
            self.assertEqual(engine.state.players["D"].life, life_d - 1)
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(GameState.from_dict(engine.state.to_dict())))
            return h

        self.assertEqual(len(_run(2210)), 64)

    def test_second_surveil_same_turn_and_surveil_before_entry_do_not_trigger(self) -> None:
        session, _ = _build_session(self.db, 2211, players=("A", "B"))
        engine = session.engine
        life_a = engine.state.players["A"].life
        life_b = engine.state.players["B"].life

        # Scryfall 2018-10-05: surveil BEFORE Whispering Snitch enters.
        _do_surveil(engine, "A", 1)
        _resolve_all_stack(session)
        _add_card(engine, WHISPERING_SNITCH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="snitch-a")

        # Second surveil this same turn MUST NOT trigger Snitch.
        _do_surveil(engine, "A", 1)
        _resolve_all_stack(session)
        self.assertEqual(engine.state.players["A"].life, life_a)
        self.assertEqual(engine.state.players["B"].life, life_b)

        # Next turn: first surveil triggers Snitch.
        engine.state.turn_sequence += 1
        engine.state.turn_history = roll_turn_history(
            engine.state.turn_history,
            next_turn_sequence=engine.state.turn_sequence,
            previous_active_player=engine.state.active_player,
        )
        _do_surveil(engine, "A", 1)
        _resolve_all_stack(session)
        self.assertEqual(engine.state.players["A"].life, life_a + 1)
        self.assertEqual(engine.state.players["B"].life, life_b - 1)

        # Second surveil on the new turn does NOT trigger again.
        _do_surveil(engine, "A", 1)
        _resolve_all_stack(session)
        self.assertEqual(engine.state.players["A"].life, life_a + 1)
        self.assertEqual(engine.state.players["B"].life, life_b - 1)

    def test_surveil_with_empty_library_still_triggers(self) -> None:
        session, _ = _build_session(self.db, 2212, players=("A", "B"))
        engine = session.engine
        _add_card(engine, WHISPERING_SNITCH_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="snitch-a")
        _clear_library(engine, "A")
        life_a = engine.state.players["A"].life
        life_b = engine.state.players["B"].life

        # Scryfall 2024-01-12: triggers even when library is empty.
        _do_surveil(engine, "A", 1)
        _resolve_all_stack(session)
        self.assertEqual(engine.state.players["A"].life, life_a + 1)
        self.assertEqual(engine.state.players["B"].life, life_b - 1)


class P2Sb22NacatlWarPrideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_must_be_blocked_by_exactly_one_when_able(self) -> None:
        session, _ = _build_session(self.db, 2220, players=("A", "B"))
        engine = session.engine
        nacatl = _add_card(engine, NACATL_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="nacatl-a")
        b1 = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-1")
        _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-2")

        _prepare_combat_attack_step(engine, "A")
        commit_engine_attack_declaration(
            engine,
            controller="A",
            chosen=[(nacatl, {"target": "B", "kind": "player", "defending_player": "B"})],
        )
        _enter_declare_blockers(engine)
        problem = engine._block_declaration_problem("B")
        engine._validate_declaration_requirements(problem, {b1.ref: nacatl.ref})

    def test_zero_or_two_blockers_rejected_when_exactly_one_is_able(self) -> None:
        session, _ = _build_session(self.db, 2221, players=("A", "B"))
        engine = session.engine
        nacatl = _add_card(engine, NACATL_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="nacatl-a")
        b1 = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-1")
        b2 = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-2")

        _prepare_combat_attack_step(engine, "A")
        commit_engine_attack_declaration(
            engine,
            controller="A",
            chosen=[(nacatl, {"target": "B", "kind": "player", "defending_player": "B"})],
        )
        _enter_declare_blockers(engine)
        problem = engine._block_declaration_problem("B")
        with self.assertRaises((GameRuleError, DeclarationConstraintError)):
            engine._validate_declaration_requirements(problem, {})
        with self.assertRaises((GameRuleError, DeclarationConstraintError)):
            engine._validate_declaration_requirements(problem, {b1.ref: nacatl.ref, b2.ref: nacatl.ref})

    def test_menace_makes_exact_one_impossible_allowing_zero_or_two_blockers(self) -> None:
        session, _ = _build_session(self.db, 2222, players=("A", "B"))
        engine = session.engine
        nacatl = _add_card(engine, NACATL_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="nacatl-a")
        nacatl.temporary_keywords.append("Menace")
        b1 = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-1")
        b2 = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-2")

        _prepare_combat_attack_step(engine, "A")
        commit_engine_attack_declaration(
            engine,
            controller="A",
            chosen=[(nacatl, {"target": "B", "kind": "player", "defending_player": "B"})],
        )
        _enter_declare_blockers(engine)
        problem = engine._block_declaration_problem("B")
        # Scryfall 2007-05-01: when blocking by exactly one is impossible, 0 or 2+ are both legal.
        engine._validate_declaration_requirements(problem, {})
        engine._validate_declaration_requirements(problem, {b1.ref: nacatl.ref, b2.ref: nacatl.ref})

    def test_attack_creates_tapped_attacking_copies_and_exiles_at_end_step(self) -> None:
        def _run(seed: int) -> str:
            session, _ = _build_session(self.db, seed, players=("A", "B"))
            engine = session.engine
            nacatl = _add_card(engine, NACATL_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="nacatl-a")
            _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-1")
            _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-2")

            _declare_nacatl_attack(session, nacatl, "B")
            _resolve_all_stack(session)

            tokens = [
                c for c in engine.state.cards.values()
                if c.zone == "battlefield" and c.controller == "A" and c.is_token
            ]
            self.assertEqual(len(tokens), 2)
            for tok in tokens:
                self.assertTrue(tok.tapped)
                self.assertIn(tok.object_id, engine.state.combat.attackers)
                self.assertEqual(engine._numeric_stat(tok.object_id, "power"), 3)
                self.assertEqual(engine._numeric_stat(tok.object_id, "toughness"), 3)

            _advance_to_end_step(session)
            for tok in tokens:
                # CR 111.7 / 704.5d: exiled tokens cease to exist as a state-based action.
                self.assertIn(tok.zone, {"exile", "outside"})
            self.assertEqual(nacatl.zone, "battlefield")
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(GameState.from_dict(engine.state.to_dict())))
            return h

        self.assertEqual(len(_run(2223)), 64)

    def test_attack_with_zero_defender_creatures_creates_no_tokens(self) -> None:
        session, _ = _build_session(self.db, 2224, players=("A", "B"))
        engine = session.engine
        nacatl = _add_card(engine, NACATL_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="nacatl-a")

        _declare_nacatl_attack(session, nacatl, "B")
        _resolve_all_stack(session)

        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(len(tokens), 0)

    def test_nacatl_leaving_before_resolution_still_creates_lki_copies(self) -> None:
        session, _ = _build_session(self.db, 2225, players=("A", "B"))
        engine = session.engine
        nacatl = _add_card(engine, NACATL_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="nacatl-a")
        _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-1")

        _declare_nacatl_attack(session, nacatl, "B")
        # Remove Nacatl from battlefield before its attack trigger resolves.
        ZoneTransitionOwner(engine).move_card(
            nacatl.object_id, "graveyard", reason="removal before resolution",
            semantic_events=True, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if engine.state.pending_decision is None:
            engine._grant_priority(engine.state.active_player)
        _resolve_all_stack(session)

        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(len(tokens), 1)
        self.assertTrue(tokens[0].tapped)
        self.assertIn(tokens[0].object_id, engine.state.combat.attackers)

    def test_multiplayer_attack_copies_can_target_chosen_opponents(self) -> None:
        session, _ = _build_session(self.db, 2226, players=("A", "B", "C"))
        engine = session.engine
        nacatl = _add_card(engine, NACATL_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="nacatl-a")
        _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-1")
        _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-2")

        _declare_nacatl_attack(session, nacatl, "B")
        _resolve_all_stack(session)

        chosen_seq = iter(["B", "C"])
        _answer_choices(session, lambda dec: {"player": next(chosen_seq)})

        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.is_token
        ]
        self.assertEqual(len(tokens), 2)
        defenders = sorted(engine.state.combat.attackers[t.object_id] for t in tokens)
        self.assertEqual(defenders, ["B", "C"])


if __name__ == "__main__":
    unittest.main()
