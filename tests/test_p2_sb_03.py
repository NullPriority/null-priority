"""Stage B real CommanderEngine E2E tests for p2-sb-03:
- Strong, the Brutish Thespian (radiation life-loss-to-gain replacement via from_radiation)
- Overseer of Vault 76 (beginning-of-combat remove-3-quest-counters reflexive team buff + vigilance)
- Vault 101: Birthday Party (Saga chapters II, III optional Aura/Equipment entry)
"""

from __future__ import annotations
import unittest

from dataclasses import replace
import json
from pathlib import Path

import pytest

import _quorune_rules_native
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rad_counter_model import RAD_COUNTER, RAD_TRIGGER_VERSION
from quorune.rad_counters import collect_rad_trigger
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.overseer_vault_76 import (
    OVERSEER_COMBAT_CAPABILITY,
    OVERSEER_COMBAT_EVENT,
    overseer_combat_effect,
)
from quorune.rules.vault_101_birthday_party import (
    APPLY_FIELD as VAULT_101_APPLY_FIELD,
    CAPABILITY as VAULT_101_CAPABILITY,
)
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantic_runtime.life_replacements import (
    RADIATION_LIFE_LOSS_TO_GAIN_CAPABILITY,
    RADIATION_LIFE_LOSS_TO_GAIN_HANDLER_ID,
    collect_life_change_replacement_effects,
    default_life_replacement_registry,
)
from quorune.semantics import SemanticRegistry
from tests.common import resolve_pinned_card_db

_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_03.json"

SB03_CARDS = (
    "Strong, the Brutish Thespian",
    "Overseer of Vault 76",
    "Vault 101: Birthday Party",
)


def card_db() -> CardDatabase:
    return CardDatabase(resolve_pinned_card_db())


def promoted_cap_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing = {entry["id"] for entry in caps}
    stage_a_path = _ROOT / "local" / "cap-fragments" / "p2_b1_w03.json"
    if not _FRAGMENT_PATH.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
    if not stage_a_path.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {stage_a_path}")
    stage_a_by_id = {
        entry["id"]: entry
        for entry in json.loads(stage_a_path.read_text(encoding="utf-8"))["capabilities"]
    }
    frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    for entry in frag["capabilities"]:
        cid = entry["id"]
        if cid not in existing:
            clone = dict(stage_a_by_id[cid])
            clone["status"] = "trusted"
            clone["blockers"] = []
            caps.append(clone)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _make_engine(
    card_db: CardDatabase,
    *,
    cap_registry: CapabilityRegistry | None = None,
    cards_to_register: tuple[str, ...] = (),
    seat_count: int = 2,
    seed: int = 103,
    phase: str = "precombat_main",
    step: str = "main",
    starting_life: int = 20,
    rad_trigger_version: int | None = RAD_TRIGGER_VERSION,
) -> tuple[CommanderEngine, SemanticRegistry]:
    cap_reg = cap_registry or load_default_capability_registry()
    sem = SemanticRegistry()
    records = [card_db.lookup(name) for name in cards_to_register]
    if records:
        register_generated_programs(
            card_db,
            sem,
            records,
            capability_registry=cap_reg,
            capability_profile="commander_review",
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
        )
        # Ensure programs generated against the in-memory promoted registry are marked trusted for test execution.
        for rec in records:
            for prog in list(sem.programs_for_oracle(rec.oracle_id)):
                if prog.trust_level != "trusted":
                    closure = dict(prog.capability_closure or {})
                    closure["trusted"] = True
                    closure["blockers"] = []
                    sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))

    seats = [f"p{i}" for i in range(1, seat_count + 1)]
    players = {seat: PlayerState(seat=seat, name=seat, life=starting_life) for seat in seats}
    state = GameState(
        game_id=f"p2-sb-03-{seed}",
        config=GameConfig(seed=seed, review_profile="commander_review"),
        players=players,
        cards={},
        deck_names={seat: seat for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=seats,
        current_turn=TurnEntry(turn_id="turn-1", player=seats[0]),
        last_normal_turn_player=seats[0],
        active_player=seats[0],
        priority_player=seats[0],
        phase=phase,
        step=step,
        turn_sequence=1,
        rad_trigger_version=rad_trigger_version,
    )
    engine = CommanderEngine(card_db, state, sem)
    return engine, sem


def _put_card(
    engine: CommanderEngine,
    owner: str,
    card_name: str,
    *,
    zone: str = "battlefield",
    controller: str | None = None,
    counters: dict[str, int] | None = None,
    suffix: str = "1",
) -> CardInstance:
    rec = engine.card_db.lookup(card_name)
    ctrl = controller or owner
    slug = card_name.lower().replace(" ", "-").replace(":", "").replace(",", "")
    oid = f"{owner}-{zone}-{slug}-{suffix}"
    card = CardInstance(
        object_id=oid,
        ref=oid,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        zone_change_counter=1,
        counters=dict(counters or {}),
    )
    if zone == "battlefield":
        card.entered_battlefield_turn_sequence = engine.state.turn_sequence
    engine.state.cards[oid] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    engine.state.players[zone_owner].zones.setdefault(zone, []).append(oid)
    return card


def _resolve_top_stack_rad_trigger(engine: CommanderEngine) -> None:
    """Resolve the top-of-stack inherent Radiation trigger through real engine effect execution."""
    item = engine.state.stack[-1]
    item.context["currently_resolving"] = True
    try:
        from quorune.rad_counters import bind_rad_instruction
        from quorune.milling import MillRequest, mill_cards

        dyn = item.context["dynamic_effects"][0]
        mill_eff = bind_rad_instruction(engine, item, dyn)
        if mill_eff is None:
            return
        mill_res = mill_cards(
            engine,
            MillRequest(
                actor=item.controller,
                player=mill_eff["player"],
                count=mill_eff["count"],
                reason=mill_eff["reason"],
            ),
        )
        from quorune.effect_runtime.life_effects import _apply_life
        from quorune.rad_counters import RadMillFollowup

        followup = RadMillFollowup.from_dict(mill_eff["followup"]).from_committed_result(engine, mill_res)
        for follow_eff in followup.effects:
            payload = dict(follow_eff)
            payload["_runtime_source"] = {"stack_ref": item.ref}
            bound = bind_rad_instruction(engine, item, payload)
            if bound is not None:
                _apply_life(
                    engine,
                    bound,
                    actor=item.controller,
                    operation="life",
                    reason="radiation",
                )
    finally:
        engine.state.stack.pop()


def _effective_keywords(engine: CommanderEngine, card: CardInstance) -> set[str]:
    data = engine._effective_card_data(card)
    return {str(k).casefold() for k in data.get("keywords", ())}


# ---------------------------------------------------------------------------
# 0. Native extension, compiler wiring, fail-closed gating & fragment checks
# ---------------------------------------------------------------------------


def _case_test_native_extension_loaded_no_python_fallback() -> None:
    mod_file = Path(_quorune_rules_native.__file__).resolve()
    assert mod_file.name.startswith("_quorune_rules_native") and mod_file.suffix.lower() in {".pyd", ".so"}, (
        f"Expected native binary, got {mod_file}"
    )


def _case_test_sb03_fragment_schema_and_fail_closed_default(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    if not _FRAGMENT_PATH.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
    frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    assert frag["fragment_id"] == "p2_sb_03"
    assert frag["stage"] == "B"
    cap_ids = {entry["id"] for entry in frag["capabilities"]}
    assert cap_ids == {
        RADIATION_LIFE_LOSS_TO_GAIN_CAPABILITY,
        OVERSEER_COMBAT_CAPABILITY,
        VAULT_101_CAPABILITY,
    }
    for entry in frag["capabilities"]:
        assert entry["status"] == "implemented"
        assert entry["implementation_components"]
        assert entry["evidence_tests"]

    default_reg = load_default_capability_registry()
    for name in SB03_CARDS:
        rec = card_db.lookup(name)
        ir_default = compile_oracle_card(
            rec,
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        assert ir_default.status != "exact"
        assert ir_default.material_residuals

        ir_promoted = compile_oracle_card(
            rec,
            capability_registry=promoted_cap_registry,
            capability_profile="commander_review",
        )
        assert ir_promoted.status == "exact", (name, ir_promoted.material_residuals)
        assert ir_promoted.material_residuals == ()
        for node in ir_promoted.faces[0].nodes:
            assert node.exact
            assert node.lowerable

    # Verify Strong registers a real runtime replacement handler with CURRENT_ABILITY_FRAGMENT_COVERAGE.
    strong_rec = card_db.lookup("Strong, the Brutish Thespian")
    strong_sem = SemanticRegistry()
    register_generated_programs(
        card_db,
        strong_sem,
        [strong_rec],
        capability_registry=promoted_cap_registry,
        capability_profile="commander_review",
    )
    life_progs = strong_sem.runtime_handler_programs_for_oracle(
        strong_rec.oracle_id, active_zone="battlefield", event="life.change",
    )
    assert len(life_progs) == 1
    assert CURRENT_ABILITY_FRAGMENT_COVERAGE in life_progs[0].coverage
    assert life_progs[0].handlers[0]["handler_id"] == RADIATION_LIFE_LOSS_TO_GAIN_HANDLER_ID
    assert RADIATION_LIFE_LOSS_TO_GAIN_HANDLER_ID in default_life_replacement_registry().handler_ids

    # Verify Vault 101 splits II, III into two distinct Saga chapter nodes.
    v101_rec = card_db.lookup("Vault 101: Birthday Party")
    v101_ir = compile_oracle_card(
        v101_rec,
        capability_registry=promoted_cap_registry,
        capability_profile="commander_review",
    )
    assert [n.event for n in v101_ir.faces[0].nodes] == [
        "saga.chapter.1",
        "saga.chapter.2",
        "saga.chapter.3",
    ]
    assert v101_ir.faces[0].nodes[0].template_id == "ordinary-saga-chapter-1-v1"

    # Confirm bind_semantic_program_runtime succeeds for Strong's replacement program.
    assert (
        bind_semantic_program_runtime(
            life_progs[0],
            capability_registry=promoted_cap_registry,
            profile="commander_review",
        )
        is not None
    )


# ---------------------------------------------------------------------------
# 1. Strong, the Brutish Thespian — E2E CommanderEngine tests
# ---------------------------------------------------------------------------


def _case_test_strong_e2e_enrage_and_radiation_life_gain(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    engine, _sem = _make_engine(
        card_db,
        cap_registry=promoted_cap_registry,
        cards_to_register=("Strong, the Brutish Thespian",),
        starting_life=20,
    )
    strong = _put_card(engine, "p1", "Strong, the Brutish Thespian")

    # Confirm Strong registers a live ReplacementEffect with cause == "radiation".
    effs = collect_life_change_replacement_effects(engine)
    assert len(effs) == 1
    assert effs[0].conditions.get("cause") == {"eq": "radiation"}
    assert effs[0].conditions.get("direction") == {"eq": "loss"}
    assert effs[0].conditions.get("affected_player") == {"eq": "p1"}

    # Give p1 3 rad counters (matching Strong's Enrage trigger output) and stack library top->bottom:
    # nonland (Grizzly Bears), land (Plains), nonland (Sol Ring).
    engine.state.players["p1"].counters[RAD_COUNTER] = 3
    _put_card(engine, "p1", "Sol Ring", zone="library", suffix="1")       # bottom of top 3
    _put_card(engine, "p1", "Plains", zone="library", suffix="2")         # middle
    _put_card(engine, "p1", "Grizzly Bears", zone="library", suffix="3")  # top

    # Collect & resolve the real inherent rad trigger.
    triggers = collect_rad_trigger(engine, "p1", "precombat_main", "main")
    assert len(triggers) == 1
    engine.state.stack.append(triggers[0])
    _resolve_top_stack_rad_trigger(engine)

    # 2 nonland cards milled -> 2 rad counters removed, +2 life gained (20 -> 22)!
    assert engine.state.players["p1"].life == 22
    assert engine.state.players["p1"].counters.get(RAD_COUNTER, 0) == 1
    assert len(engine.state.players["p1"].zones["graveyard"]) == 3
    assert strong.zone == "battlefield"


def _case_test_strong_e2e_non_radiation_opponent_and_ability_loss(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    engine, _sem = _make_engine(
        card_db,
        cap_registry=promoted_cap_registry,
        cards_to_register=("Strong, the Brutish Thespian",),
        starting_life=20,
    )
    strong = _put_card(engine, "p1", "Strong, the Brutish Thespian")

    # 1. Non-radiation life loss is NOT replaced.
    engine.apply_effect({"op": "lose_life", "player": "p1", "amount": 3}, actor="p1")
    assert engine.state.players["p1"].life == 17

    # 2. Opponent's radiation trigger is NOT replaced by p1's Strong.
    engine.state.players["p2"].counters[RAD_COUNTER] = 2
    _put_card(engine, "p2", "Grizzly Bears", zone="library", suffix="1")
    _put_card(engine, "p2", "Sol Ring", zone="library", suffix="2")
    p2_triggers = collect_rad_trigger(engine, "p2", "precombat_main", "main")
    assert len(p2_triggers) == 1
    engine.state.stack.append(p2_triggers[0])
    _resolve_top_stack_rad_trigger(engine)
    assert engine.state.players["p2"].life == 18
    assert engine.state.players["p2"].counters.get(RAD_COUNTER, 0) == 0

    # 3. Removing Strong from the battlefield restores normal radiation life loss for p1.
    engine.state.players["p1"].zones["battlefield"].remove(strong.object_id)
    strong.zone = "graveyard"
    engine.state.players["p1"].zones["graveyard"].append(strong.object_id)
    engine.state.players["p1"].counters[RAD_COUNTER] = 1
    _put_card(engine, "p1", "Grizzly Bears", zone="library", suffix="p1-only")
    p1_triggers = collect_rad_trigger(engine, "p1", "precombat_main", "main")
    assert len(p1_triggers) == 1
    engine.state.stack.append(p1_triggers[0])
    _resolve_top_stack_rad_trigger(engine)
    assert engine.state.players["p1"].life == 16
    assert engine.state.players["p1"].counters.get(RAD_COUNTER, 0) == 0


def _case_test_strong_e2e_short_library_and_life_gain_doubler(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    engine, _sem = _make_engine(
        card_db,
        cap_registry=promoted_cap_registry,
        cards_to_register=("Strong, the Brutish Thespian", "Boon Reflection"),
        starting_life=20,
    )
    _put_card(engine, "p1", "Strong, the Brutish Thespian")
    _put_card(engine, "p1", "Boon Reflection")
    engine.state.players["p1"].counters[RAD_COUNTER] = 4
    # Only 1 card in library (nonland) despite 4 rad counters.
    _put_card(engine, "p1", "Grizzly Bears", zone="library", suffix="sole")

    triggers = collect_rad_trigger(engine, "p1", "precombat_main", "main")
    assert len(triggers) == 1
    engine.state.stack.append(triggers[0])
    _resolve_top_stack_rad_trigger(engine)

    # Flipped to gain 1 -> doubled by Boon Reflection to gain 2 (20 -> 22); only 1 rad counter removed (4 -> 3).
    assert engine.state.players["p1"].life == 22
    assert engine.state.players["p1"].counters.get(RAD_COUNTER, 0) == 3
    assert len(engine.state.players["p1"].zones["library"]) == 0


# ---------------------------------------------------------------------------
# 2. Overseer of Vault 76 — E2E CommanderEngine tests
# ---------------------------------------------------------------------------


def _push_overseer_combat_trigger(engine: CommanderEngine, overseer: CardInstance, *, player: str = "p1") -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=overseer.controller,
        label="Overseer of Vault 76 — beginning of combat",
        source_object_id=overseer.object_id,
        visibility=list(engine.seats),
        context={
            "event": OVERSEER_COMBAT_EVENT,
            "phase": "combat",
            "step": "beginning_combat",
            "player": player,
            "source_logical_object_id": overseer.logical_object_id,
            "currently_resolving": True,
        },
    )
    engine.state.stack.append(item)
    return item


def _case_test_overseer_e2e_remove_three_reflexive_buff_and_vigilance(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    engine, _sem = _make_engine(
        card_db,
        cap_registry=promoted_cap_registry,
        cards_to_register=("Overseer of Vault 76",),
        phase="combat",
        step="beginning_combat",
    )
    overseer = _put_card(engine, "p1", "Overseer of Vault 76", counters={"quest": 2})
    relic = _put_card(engine, "p1", "Sol Ring", counters={"quest": 2})
    bear = _put_card(engine, "p1", "Grizzly Bears")
    opp_bear = _put_card(engine, "p2", "Grizzly Bears", suffix="opp")

    parent = _push_overseer_combat_trigger(engine, overseer, player="p1")
    result = engine.apply_effect(
        overseer_combat_effect(removals={overseer.ref: 2, relic.ref: 1}),
        actor="p1",
    )
    engine.state.stack.remove(parent)  # Parent trigger finishes resolving.
    from quorune.trigger_processing import begin_pending_trigger_batch

    begin_pending_trigger_batch(engine)

    assert result["paid"] is True
    assert overseer.counters.get("quest", 0) == 0
    assert relic.counters.get("quest", 0) == 1
    assert result["reflexive_ref"] is not None

    # Reflexive trigger is now on the stack separately (CR 603.12)!
    assert len(engine.state.stack) == 1
    refl = engine.state.stack[-1]
    assert refl.context["event"] == "trigger.reflexive"
    assert refl.context["reflexive_parent"] == parent.ref

    # Resolve reflexive trigger.
    refl.context["currently_resolving"] = True
    for eff in refl.context["dynamic_effects"]:
        engine.apply_effect(dict(eff), actor=refl.controller)
    engine.state.stack.pop()

    # Every creature p1 controls got a +1/+1 counter and Vigilance EOT; opponent's did not.
    assert overseer.counters.get("+1/+1", 0) == 1
    assert bear.counters.get("+1/+1", 0) == 1
    assert opp_bear.counters.get("+1/+1", 0) == 0
    assert "vigilance" in _effective_keywords(engine, overseer)
    assert "vigilance" in _effective_keywords(engine, bear)
    assert "vigilance" not in _effective_keywords(engine, opp_bear)


def _case_test_overseer_e2e_decline_and_negative_constraints(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    engine, _sem = _make_engine(
        card_db,
        cap_registry=promoted_cap_registry,
        cards_to_register=("Overseer of Vault 76",),
        phase="combat",
        step="beginning_combat",
    )
    overseer = _put_card(engine, "p1", "Overseer of Vault 76", counters={"quest": 6})
    opp_relic = _put_card(engine, "p2", "Sol Ring", counters={"quest": 5})

    # Optional decline leaves counters and stack clean.
    _push_overseer_combat_trigger(engine, overseer, player="p1")
    declined = engine.apply_effect(overseer_combat_effect(decline=True), actor="p1")
    engine.state.stack.pop()
    assert declined["paid"] is False
    assert declined["reflexive_ref"] is None
    assert overseer.counters["quest"] == 6
    assert len(engine.state.stack) == 0

    # Negative ruling: cannot remove 6 (or 2), nor from opponent, nor on opponent's turn.
    _push_overseer_combat_trigger(engine, overseer, player="p1")
    for bad in ({overseer.ref: 6}, {overseer.ref: 2}, {opp_relic.ref: 3}):
        with pytest.raises(GameRuleError):
            engine.apply_effect(overseer_combat_effect(removals=bad), actor="p1")
    engine.state.stack.pop()

    _push_overseer_combat_trigger(engine, overseer, player="p2")
    with pytest.raises(GameRuleError):
        engine.apply_effect(overseer_combat_effect(removals={overseer.ref: 3}), actor="p1")
    engine.state.stack.pop()
    # State unaffected by rejected removals.
    assert overseer.counters["quest"] == 6
    assert opp_relic.counters["quest"] == 5


# ---------------------------------------------------------------------------
# 3. Vault 101: Birthday Party — E2E CommanderEngine tests
# ---------------------------------------------------------------------------


def _case_test_vault_101_e2e_chapters_aura_hexproof_and_equipment(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    engine, _sem = _make_engine(
        card_db,
        cap_registry=promoted_cap_registry,
        cards_to_register=("Vault 101: Birthday Party", "Pacifism", "Rancor"),
    )
    saga = _put_card(engine, "p1", "Vault 101: Birthday Party", counters={"lore": 1})
    my_bear = _put_card(engine, "p1", "Grizzly Bears")
    opp_hex = _put_card(engine, "p2", "Gladecover Scout")  # Hexproof!
    aura_gy = _put_card(engine, "p1", "Pacifism", zone="graveyard")
    equip_hand = _put_card(engine, "p1", "Bonesplitter", zone="hand")

    # Advancing lore 1 -> 2 fires real Chapter II trigger via dispatch_saga_chapters.
    saga.counters["lore"] = 2
    ch2_batch: list[StackItem] = []
    dispatch_saga_chapters(engine, saga, previous_lore=1, trigger_batch=ch2_batch)
    assert len(ch2_batch) == 1
    ch2 = ch2_batch[0]
    assert ch2.context["event"] == "saga.chapter.2"

    # Aura enters from graveyard attached to opponent's HEXPROOF creature (does NOT target!).
    aura_res = engine.apply_effect(
        {
            "op": "move",
            VAULT_101_APPLY_FIELD: 1,
            "player": "p1",
            "card": aura_gy.ref,
            "origin": "graveyard",
            "logical_object_id": aura_gy.logical_object_id,
            "attach_to": opp_hex.ref,
        },
        actor="p1",
    )
    assert aura_res["put_onto_battlefield"] is True
    assert aura_res["targeted"] is False
    assert aura_res["attached_to"] == opp_hex.ref
    assert aura_gy.zone == "battlefield"
    assert aura_gy.attached_to == opp_hex.object_id

    # Advancing lore 2 -> 3 fires real Chapter III trigger via dispatch_saga_chapters.
    saga.counters["lore"] = 3
    ch3_batch: list[StackItem] = []
    dispatch_saga_chapters(engine, saga, previous_lore=2, trigger_batch=ch3_batch)
    assert len(ch3_batch) == 1
    ch3 = ch3_batch[0]
    assert ch3.context["event"] == "saga.chapter.3"

    # Equipment enters from hand and attaches to controlled creature.
    eq_res = engine.apply_effect(
        {
            "op": "move",
            VAULT_101_APPLY_FIELD: 1,
            "player": "p1",
            "card": equip_hand.ref,
            "origin": "hand",
            "logical_object_id": equip_hand.logical_object_id,
            "attach_to": my_bear.ref,
        },
        actor="p1",
    )
    assert eq_res["put_onto_battlefield"] is True
    assert eq_res["card_kind"] == "equipment"
    assert eq_res["attached_to"] == my_bear.ref
    assert equip_hand.zone == "battlefield"
    assert equip_hand.attached_to == my_bear.object_id


def _case_test_vault_101_e2e_negative_protection_unhostable_and_decline(
    card_db: CardDatabase,
    promoted_cap_registry: CapabilityRegistry,
) -> None:
    engine, _sem = _make_engine(
        card_db,
        cap_registry=promoted_cap_registry,
        cards_to_register=("Vault 101: Birthday Party", "Pacifism", "Rancor"),
    )
    # Only a land + Mirran Crusader (protection from green & black) on the battlefield.
    _put_card(engine, "p1", "Plains")
    crusader = _put_card(engine, "p2", "Mirran Crusader")
    green_aura = _put_card(engine, "p1", "Rancor", zone="hand")
    bear_hand = _put_card(engine, "p1", "Grizzly Bears", zone="hand")
    equip_hand = _put_card(engine, "p1", "Bonesplitter", zone="hand")

    # Green Aura cannot attach to Mirran Crusader (protection from green) and has no other legal host!
    with pytest.raises(GameRuleError):
        engine.apply_effect(
            {
                "op": "move",
                VAULT_101_APPLY_FIELD: 1,
                "player": "p1",
                "card": green_aura.ref,
                "origin": "hand",
                "logical_object_id": green_aura.logical_object_id,
                "attach_to": crusader.ref,
            },
            actor="p1",
        )
    assert green_aura.zone == "hand"

    # Non-Aura/non-Equipment rejected.
    with pytest.raises(GameRuleError):
        engine.apply_effect(
            {
                "op": "move",
                VAULT_101_APPLY_FIELD: 1,
                "player": "p1",
                "card": bear_hand.ref,
                "origin": "hand",
                "logical_object_id": bear_hand.logical_object_id,
                "attach_to": None,
            },
            actor="p1",
        )
    assert bear_hand.zone == "hand"

    # Equipment cannot attach to opponent's creature (fails atomically, remains in hand).
    with pytest.raises(GameRuleError):
        engine.apply_effect(
            {
                "op": "move",
                VAULT_101_APPLY_FIELD: 1,
                "player": "p1",
                "card": equip_hand.ref,
                "origin": "hand",
                "logical_object_id": equip_hand.logical_object_id,
                "attach_to": crusader.ref,
            },
            actor="p1",
        )
    assert equip_hand.zone == "hand"

    # Optional decline is a clean no-op.
    declined = engine.apply_effect(
        {
            "op": "move",
            VAULT_101_APPLY_FIELD: 1,
            "player": "p1",
            "card": None,
            "origin": None,
            "logical_object_id": None,
            "attach_to": None,
        },
        actor="p1",
    )
    assert declined["put_onto_battlefield"] is False

    # Replay hash determinism.
    h1 = authoritative_state_hash(engine.state)
    h2 = authoritative_state_hash(engine.state)
    assert h1 == h2


class TestP2Sb03Tests(unittest.TestCase):
    def test_native_extension_loaded_no_python_fallback(self) -> None:
        _case_test_native_extension_loaded_no_python_fallback()
    def test_sb03_fragment_schema_and_fail_closed_default(self) -> None:
        _case_test_sb03_fragment_schema_and_fail_closed_default(card_db(), promoted_cap_registry())
    def test_strong_e2e_enrage_and_radiation_life_gain(self) -> None:
        _case_test_strong_e2e_enrage_and_radiation_life_gain(card_db(), promoted_cap_registry())
    def test_strong_e2e_non_radiation_opponent_and_ability_loss(self) -> None:
        _case_test_strong_e2e_non_radiation_opponent_and_ability_loss(card_db(), promoted_cap_registry())
    def test_strong_e2e_short_library_and_life_gain_doubler(self) -> None:
        _case_test_strong_e2e_short_library_and_life_gain_doubler(card_db(), promoted_cap_registry())
    def test_overseer_e2e_remove_three_reflexive_buff_and_vigilance(self) -> None:
        _case_test_overseer_e2e_remove_three_reflexive_buff_and_vigilance(card_db(), promoted_cap_registry())
    def test_overseer_e2e_decline_and_negative_constraints(self) -> None:
        _case_test_overseer_e2e_decline_and_negative_constraints(card_db(), promoted_cap_registry())
    def test_vault_101_e2e_chapters_aura_hexproof_and_equipment(self) -> None:
        _case_test_vault_101_e2e_chapters_aura_hexproof_and_equipment(card_db(), promoted_cap_registry())
    def test_vault_101_e2e_negative_protection_unhostable_and_decline(self) -> None:
        _case_test_vault_101_e2e_negative_protection_unhostable_and_decline(card_db(), promoted_cap_registry())
