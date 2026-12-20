"""Stage B real CommanderEngine E2E tests for ``p2-sb-30`` (bundle ``p2-b2-15``).

Covers:
1. Rassilon, the War President (``ebec9957-b777-42ae-a394-85c7ed84d00a``, WHO)
   - Node 0: At the beginning of your upkeep, you lose 2 life and exile the top card
     of your library. You may play that card for as long as it remains exiled.
   - Node 1: Each noncreature spell you cast from exile has conspire.
2. Renegade Silent (``6b5565a2-be5c-46b1-99df-8094e77446cc``, WHO)
   - Node 0: At the beginning of your end step, goad up to one target creature you
     don't control and put a +1/+1 counter on this creature. This creature phases out.
3. Return the Past (``be2b3954-e4d7-438c-a549-252bd7f4a9bd``, WHO)
   - Node 0: During your turn, each instant and sorcery card in your graveyard has
     flashback. Its flashback cost is equal to its mana cost.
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
from quorune.compiler.program_generation import register_generated_programs
from quorune.conspire_model import CONSPIRE_FIELD
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.impulse_access import temporary_play_permission_is_current
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.phasing import commit_untap_phasing, plan_untap_phasing
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.casting.conspire_costs import (
    conspire_candidates,
    effective_conspire_specs,
    expand_conspire_options,
)
from quorune.rules.casting.flashback_grants import (
    GRANTED_FLASHBACK_OPTION_FIELD,
    granted_flashback_base_options,
    granted_flashback_permission,
    is_flashback_cast_option,
)
from quorune.rules.zone_action_permissions import (
    compiled_land_play_permission,
    compiled_zone_cast_permission,
)
from quorune.semantic_runtime.p2_mana_casting_06_runtime import (
    P2_B2_15_CAPABILITIES,
    RASSILON_CONSPIRE_CAPABILITY,
    RASSILON_CONSPIRE_RUNTIME_DEPS,
    RASSILON_NAME,
    RASSILON_ORACLE_ID,
    RASSILON_UPKEEP_CAPABILITY,
    RASSILON_UPKEEP_OP,
    RASSILON_UPKEEP_RUNTIME_DEPS,
    RENEGADE_SILENT_CAPABILITY,
    RENEGADE_SILENT_END_STEP_OP,
    RENEGADE_SILENT_NAME,
    RENEGADE_SILENT_ORACLE_ID,
    RENEGADE_SILENT_RUNTIME_DEPS,
    RETURN_THE_PAST_CAPABILITY,
    RETURN_THE_PAST_NAME,
    RETURN_THE_PAST_ORACLE_ID,
    RETURN_THE_PAST_RUNTIME_DEPS,
    RenegadeSilentEndStepIntent,
    execute_renegade_silent_end_step_intent,
    rassilon_conspire_specs,
    return_the_past_flashback_grants,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_30.json"

_TARGET_ORACLE_IDS = (
    RASSILON_ORACLE_ID,
    RENEGADE_SILENT_ORACLE_ID,
    RETURN_THE_PAST_ORACLE_ID,
)
_TARGET_OPS = frozenset({
    RASSILON_UPKEEP_OP,
    RENEGADE_SILENT_END_STEP_OP,
})


def _cloned_registry_with_sb30_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (RASSILON_UPKEEP_CAPABILITY, list(RASSILON_UPKEEP_RUNTIME_DEPS)),
        (RASSILON_CONSPIRE_CAPABILITY, list(RASSILON_CONSPIRE_RUNTIME_DEPS)),
        (RENEGADE_SILENT_CAPABILITY, list(RENEGADE_SILENT_RUNTIME_DEPS)),
        (RETURN_THE_PAST_CAPABILITY, list(RETURN_THE_PAST_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb30_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in _TARGET_OPS
        for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB30 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb30_trusted()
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
            if _is_sb30_program(prog):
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
    if not hasattr(engine, "_p2_sb30_seq"):
        engine._p2_sb30_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb30_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb30obj{engine._p2_sb30_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:10]}"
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


def _trigger_step_begin(engine: CommanderEngine, source: CardInstance, player: str, phase: str, step: str) -> None:
    engine.state.active_player = player
    engine.state.phase = phase
    engine.state.step = step
    engine._dispatch_semantic_event(
        "step.begin",
        {"phase": phase, "step": step, "player": player},
        sources=(source,),
    )
    if engine.state.pending_trigger_batches:
        begin_pending_trigger_batch(engine)


def _decision_legal_refs(dec, seat: str = "A") -> set[str]:
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload:
        return set(payload["choice_schema"]["legal_refs"])
    if "legal_actions" in payload and payload["legal_actions"]:
        return set(payload["legal_actions"][0]["choice_schema"]["legal_refs"])
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return set(payload["choice"]["legal_refs"])
    raise AssertionError(f"Unexpected semantic.choice payload keys: {sorted(payload.keys())}")


def _perm_is_current(state, seat: str, card: CardInstance) -> bool:
    perm = card.annotations.get("temporary_play_permission")
    return perm is not None and temporary_play_permission_is_current(state, seat, card, perm)


class _BaseSb30Test(unittest.TestCase):
    db: CardDatabase

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_fragment_manifest_is_valid_json(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["bundle"], "p2-sb-30")
        cap_ids = {c["id"] for c in data["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_15_CAPABILITIES))


class P2Sb30RassilonEngineTests(_BaseSb30Test):
    def test_rassilon_compiles_both_nodes_cleanly(self) -> None:
        reg = _cloned_registry_with_sb30_trusted()
        rec = self.db.by_oracle_id(RASSILON_ORACLE_ID)
        ir = compile_oracle_card(rec, capability_registry=reg)
        self.assertEqual(len(ir.faces[0].nodes), 2)
        self.assertTrue(all(node.lowerable for node in ir.faces[0].nodes))

    def test_rassilon_upkeep_loses_2_life_exiles_top_and_remains_playable_across_turns(self) -> None:
        session, _ = _build_session(self.db, seed=3001)
        engine = session.engine
        rassilon = _add_card(engine, RASSILON_NAME, seat="A", zone="battlefield")
        top_spell = _add_card(engine, "Lightning Bolt", seat="A", zone="library")
        life_before = engine.state.players["A"].life

        _trigger_step_begin(engine, rassilon, "A", "beginning", "upkeep")
        _resolve_all_stack(session)

        self.assertEqual(engine.state.players["A"].life, life_before - 2)
        self.assertEqual(top_spell.zone, "exile")
        self.assertTrue(_perm_is_current(engine.state, "A", top_spell))
        self.assertTrue(compiled_zone_cast_permission(engine, "A", top_spell))
        self.assertTrue(compiled_land_play_permission(engine, "A", top_spell))

        # Advances to a future turn AND removes Rassilon from battlefield: card stays playable.
        engine.state.turn_sequence += 3
        engine.state.players["A"].zones["battlefield"].remove(rassilon.object_id)
        rassilon.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(rassilon.object_id)
        self.assertTrue(_perm_is_current(engine.state, "A", top_spell))
        self.assertTrue(compiled_zone_cast_permission(engine, "A", top_spell))

        # Leaving exile revokes the permission immediately.
        engine.state.players["A"].zones["exile"].remove(top_spell.object_id)
        top_spell.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(top_spell.object_id)
        self.assertFalse(_perm_is_current(engine.state, "A", top_spell))

    def test_rassilon_upkeep_with_empty_library_still_loses_2_life(self) -> None:
        session, _ = _build_session(self.db, seed=3002)
        engine = session.engine
        rassilon = _add_card(engine, RASSILON_NAME, seat="A", zone="battlefield")
        while engine.state.players["A"].zones["library"]:
            oid = engine.state.players["A"].zones["library"].pop()
            engine.state.cards.pop(oid, None)
        life_before = engine.state.players["A"].life

        _trigger_step_begin(engine, rassilon, "A", "beginning", "upkeep")
        _resolve_all_stack(session)

        self.assertEqual(engine.state.players["A"].life, life_before - 2)

    def test_rassilon_grants_conspire_only_to_noncreature_spells_from_exile(self) -> None:
        session, _ = _build_session(self.db, seed=3003)
        engine = session.engine
        rassilon = _add_card(engine, RASSILON_NAME, seat="A", zone="battlefield")
        _add_card(engine, "Storm Crow", seat="A", zone="battlefield")
        _add_card(engine, "Fugitive Wizard", seat="A", zone="battlefield")

        exiled_instant = _add_card(engine, "Brainstorm", seat="A", zone="exile")
        hand_instant = _add_card(engine, "Brainstorm", seat="A", zone="hand")
        exiled_creature = _add_card(engine, "Grizzly Bears", seat="A", zone="exile")
        exiled_colorless = _add_card(engine, "Sol Ring", seat="A", zone="exile")

        specs_exile = effective_conspire_specs(engine, "A", exiled_instant, origin="exile")
        self.assertEqual(len(specs_exile), 1)
        self.assertEqual(len(effective_conspire_specs(engine, "A", hand_instant, origin="hand")), 0)
        self.assertEqual(len(effective_conspire_specs(engine, "A", exiled_creature, origin="exile")), 0)

        self.assertEqual(len(rassilon_conspire_specs(engine, "A", exiled_colorless, origin="exile")), 1)
        self.assertEqual(conspire_candidates(engine, "A", exiled_colorless), ())

        base_opt = [{"id": "mana:0", "kind": "mana", "label": "Cast", "requirements": {"U": 1}}]
        expanded = expand_conspire_options(
            engine, "A", exiled_instant, base_opt,
            suppress_source_costs=False, mechanics=(), mandatory=False,
        )
        paid = [opt for opt in expanded if CONSPIRE_FIELD in opt]
        # Rassilon ({3}{U}{B}), Storm Crow ({1}{U}), and Fugitive Wizard ({U}) all share Blue -> C(3,2)=3 pairs.
        self.assertEqual(len(paid), 3)

        # Tapping Rassilon leaves only Storm Crow + Fugitive Wizard -> C(2,2)=1 pair.
        rassilon.tapped = True
        expanded_after_tap = expand_conspire_options(
            engine, "A", exiled_instant, base_opt,
            suppress_source_costs=False, mechanics=(), mandatory=False,
        )
        paid_after_tap = [opt for opt in expanded_after_tap if CONSPIRE_FIELD in opt]
        self.assertEqual(len(paid_after_tap), 1)

        opp_exiled = _add_card(engine, "Brainstorm", seat="B", zone="exile")
        self.assertEqual(rassilon_conspire_specs(engine, "B", opp_exiled, origin="exile"), ())

    def test_rassilon_phased_out_does_not_grant_conspire(self) -> None:
        session, _ = _build_session(self.db, seed=3004)
        engine = session.engine
        rassilon = _add_card(engine, RASSILON_NAME, seat="A", zone="battlefield")
        exiled_instant = _add_card(engine, "Brainstorm", seat="A", zone="exile")
        rassilon.phased_out = True
        self.assertEqual(rassilon_conspire_specs(engine, "A", exiled_instant, origin="exile"), ())

    def test_rassilon_multiple_instances_stack_conspire_deterministically(self) -> None:
        session, _ = _build_session(self.db, seed=3005)
        engine = session.engine
        _add_card(engine, RASSILON_NAME, seat="A", zone="battlefield")
        _add_card(engine, RASSILON_NAME, seat="A", zone="battlefield")
        exiled_instant = _add_card(engine, "Brainstorm", seat="A", zone="exile")
        specs = rassilon_conspire_specs(engine, "A", exiled_instant, origin="exile")
        self.assertEqual(len(specs), 2)
        self.assertNotEqual(specs[0].instance_id, specs[1].instance_id)


class P2Sb30RenegadeSilentEngineTests(_BaseSb30Test):
    def test_renegade_silent_compiles_cleanly(self) -> None:
        reg = _cloned_registry_with_sb30_trusted()
        rec = self.db.by_oracle_id(RENEGADE_SILENT_ORACLE_ID)
        ir = compile_oracle_card(rec, capability_registry=reg)
        self.assertEqual(len(ir.faces[0].nodes), 1)
        self.assertTrue(ir.faces[0].nodes[0].lowerable)

    def test_renegade_silent_goads_target_adds_counter_and_phases_out_then_in(self) -> None:
        session, _ = _build_session(self.db, seed=3011)
        engine = session.engine
        silent = _add_card(engine, RENEGADE_SILENT_NAME, seat="A", zone="battlefield")
        opp_creature = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")

        _trigger_step_begin(engine, silent, "A", "ending", "end_step")
        _resolve_all_stack(session)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertIn(opp_creature.ref, _decision_legal_refs(dec))

        res = session.act("pilot:A", {"action_id": "choose", "cards": [opp_creature.ref]})
        self.assertTrue(res.ok, res.summary)
        _resolve_all_stack(session)

        self.assertEqual(silent.counters.get("+1/+1", 0), 1)
        self.assertTrue(silent.phased_out)
        self.assertTrue(any(d.player == "A" for d in engine._active_goad_designations(opp_creature)))

        engine.state.active_player = "A"
        plan = plan_untap_phasing(engine, "A")
        commit_untap_phasing(engine, plan)
        self.assertFalse(silent.phased_out)
        self.assertEqual(silent.counters.get("+1/+1", 0), 1)

    def test_renegade_silent_with_zero_targets_still_gets_counter_and_phases_out(self) -> None:
        session, _ = _build_session(self.db, seed=3012)
        engine = session.engine
        silent = _add_card(engine, RENEGADE_SILENT_NAME, seat="A", zone="battlefield")
        _trigger_step_begin(engine, silent, "A", "ending", "end_step")
        _resolve_all_stack(session)
        self.assertEqual(silent.counters.get("+1/+1", 0), 1)
        self.assertTrue(silent.phased_out)

    def test_renegade_silent_fizzles_entire_ability_when_chosen_target_becomes_illegal(self) -> None:
        session, _ = _build_session(self.db, seed=3013)
        engine = session.engine
        silent = _add_card(engine, RENEGADE_SILENT_NAME, seat="A", zone="battlefield")
        opp_creature = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield")

        ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller="A",
            label="Renegade Silent",
            source_object_id=silent.object_id,
            semantic_key="test:renegade-fizzle",
            visibility=list(engine.seats),
            context={"currently_resolving": True},
        )
        engine.state.stack.append(item)
        engine.state.players["B"].zones["battlefield"].remove(opp_creature.object_id)
        opp_creature.zone = "graveyard"
        engine.state.players["B"].zones["graveyard"].append(opp_creature.object_id)

        result = execute_renegade_silent_end_step_intent(
            engine,
            RenegadeSilentEndStepIntent(
                actor="A",
                stack_ref=ref,
                source_object_id=silent.object_id,
                source_logical_object_id=silent.logical_object_id,
                source_ref=silent.ref,
                target_ref=opp_creature.ref,
                target_logical_object_id=opp_creature.logical_object_id,
                reason="Renegade Silent",
            ),
        )
        self.assertTrue(result["fizzled"])
        self.assertEqual(silent.counters.get("+1/+1", 0), 0)
        self.assertFalse(silent.phased_out)

    def test_renegade_silent_excludes_own_and_hexproof_creatures(self) -> None:
        session, _ = _build_session(self.db, seed=3014)
        engine = session.engine
        silent = _add_card(engine, RENEGADE_SILENT_NAME, seat="A", zone="battlefield")
        own_creature = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield")
        hexproof_opp = _add_card(engine, "Slippery Bogle", seat="B", zone="battlefield")
        legal_opp = _add_card(engine, "Isamaru, Hound of Konda", seat="C", zone="battlefield")

        _trigger_step_begin(engine, silent, "A", "ending", "end_step")
        _resolve_all_stack(session)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        legal_refs = _decision_legal_refs(dec)
        self.assertIn(legal_opp.ref, legal_refs)
        self.assertNotIn(own_creature.ref, legal_refs)
        self.assertNotIn(hexproof_opp.ref, legal_refs)


class P2Sb30ReturnThePastEngineTests(_BaseSb30Test):
    def test_return_the_past_compiles_cleanly(self) -> None:
        reg = _cloned_registry_with_sb30_trusted()
        rec = self.db.by_oracle_id(RETURN_THE_PAST_ORACLE_ID)
        ir = compile_oracle_card(rec, capability_registry=reg)
        self.assertEqual(len(ir.faces[0].nodes), 1)
        self.assertTrue(ir.faces[0].nodes[0].lowerable)

    def test_return_the_past_grants_flashback_only_on_own_turn_to_instants_and_sorceries(self) -> None:
        session, _ = _build_session(self.db, seed=3021)
        engine = session.engine
        rtp = _add_card(engine, RETURN_THE_PAST_NAME, seat="A", zone="battlefield")
        gy_instant = _add_card(engine, "Lightning Bolt", seat="A", zone="graveyard")
        gy_sorcery = _add_card(engine, "Divination", seat="A", zone="graveyard")
        gy_creature = _add_card(engine, "Grizzly Bears", seat="A", zone="graveyard")
        opp_gy_instant = _add_card(engine, "Lightning Bolt", seat="B", zone="graveyard")

        engine.state.active_player = "A"
        self.assertTrue(granted_flashback_permission(engine, "A", gy_instant))
        self.assertTrue(granted_flashback_permission(engine, "A", gy_sorcery))
        self.assertTrue(compiled_zone_cast_permission(engine, "A", gy_instant))
        self.assertFalse(granted_flashback_permission(engine, "A", gy_creature))
        self.assertFalse(granted_flashback_permission(engine, "A", opp_gy_instant))
        self.assertFalse(granted_flashback_permission(engine, "B", opp_gy_instant))

        printed, _ = engine._compiled_printed_cost_options("A", gy_instant, x_value=None, hint=False)
        fb_options = granted_flashback_base_options(engine, "A", gy_instant, printed)
        self.assertEqual(len(fb_options), 1)
        self.assertTrue(is_flashback_cast_option(fb_options[0]))
        self.assertIn(GRANTED_FLASHBACK_OPTION_FIELD, fb_options[0])

        engine.state.active_player = "B"
        self.assertFalse(granted_flashback_permission(engine, "A", gy_instant))
        self.assertEqual(return_the_past_flashback_grants(engine.state, "A", gy_instant, host=engine), ())

        engine.state.active_player = "A"
        rtp.phased_out = True
        self.assertFalse(granted_flashback_permission(engine, "A", gy_instant))

        rtp.phased_out = False
        engine.state.players["A"].zones["battlefield"].remove(rtp.object_id)
        rtp.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(rtp.object_id)
        self.assertFalse(granted_flashback_permission(engine, "A", gy_instant))

    def test_return_the_past_no_mana_cost_card_has_no_flashback_cost(self) -> None:
        session, _ = _build_session(self.db, seed=3022)
        engine = session.engine
        _add_card(engine, RETURN_THE_PAST_NAME, seat="A", zone="battlefield")
        living_end = _add_card(engine, "Living End", seat="A", zone="graveyard")
        engine.state.active_player = "A"
        self.assertFalse(granted_flashback_permission(engine, "A", living_end))

    def test_determinism_and_public_projection_hash_stability(self) -> None:
        s1, _ = _build_session(self.db, seed=3099)
        s2, _ = _build_session(self.db, seed=3099)
        exiled_cards = []
        for sess in (s1, s2):
            eng = sess.engine
            rassilon = _add_card(eng, RASSILON_NAME, seat="A", zone="battlefield")
            bolt = _add_card(eng, "Lightning Bolt", seat="A", zone="library")
            _trigger_step_begin(eng, rassilon, "A", "beginning", "upkeep")
            _resolve_all_stack(sess)
            exiled_cards.append(bolt)
        self.assertEqual(s1.engine.state.players["A"].life, s2.engine.state.players["A"].life)
        self.assertEqual(exiled_cards[0].zone, "exile")
        self.assertEqual(exiled_cards[1].zone, "exile")
        self.assertEqual(
            exiled_cards[0].annotations.get("temporary_play_permission"),
            exiled_cards[1].annotations.get("temporary_play_permission"),
        )
        h_before = authoritative_state_hash(s1.engine.state)
        self.assertEqual(len(h_before), 64)
        proj = StateProjector(s1.engine.card_db, s1.engine.state)
        self.assertTrue(proj._card_visible(exiled_cards[0], "pilot:A"))
        self.assertTrue(proj._card_visible(exiled_cards[0], "pilot:B"))
        self.assertEqual(authoritative_state_hash(s1.engine.state), h_before)


if __name__ == "__main__":
    unittest.main()
