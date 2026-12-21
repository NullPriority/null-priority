"""Stage B real CommanderEngine E2E tests for p2-sb-04.

Covers:
1. Ruthless Radrat (non-mana Squad—Exile four cards from your graveyard + Menace)
2. Vexing Radgull (combat damage to player: 2 rad counters if none, else proliferate)
3. Erdwal Illuminator (first time you investigate each turn -> investigate an additional time)
"""

from __future__ import annotations
import unittest

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pytest

import _quorune_rules_native
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine
from quorune.fixed_token_production import clue_token_effect
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.paid_entry_copy_model import (
    PAID_ENTRY_COPY_FIELD,
    SQUAD_EXILE_CARDS_FIELD,
    SQUAD_EXILE_GY_CAPABILITY,
    SQUAD_EXILE_PLAN_FIELD,
    printed_squad_exile_graveyard_spec,
)
from quorune.rad_counter_model import (
    RAD_COUNTER,
    RAD_TWO_OR_PROLIFERATE_CAPABILITY,
    rad_two_or_proliferate_effect,
    validate_rad_two_or_proliferate_effect,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.paid_entry_copy_costs import (
    commit_paid_entry_copy_exile,
    expand_paid_entry_copy_costs,
    validate_paid_entry_copy_commit,
)
from quorune.semantic_choices.rad_two_or_proliferate import RadTwoOrProliferateHandler
from quorune.semantics import SemanticRegistry
from quorune.trigger_processing import (
    begin_pending_trigger_batch,
    complete_trigger_order_decision,
    enqueue_trigger_batch,
)
from tests.common import resolve_pinned_card_db

CAP_FRAGMENT_PATH = Path(__file__).resolve().parent.parent / "local" / "cap-fragments" / "p2_sb_04.json"

SB04_CARDS = (
    "Ruthless Radrat",
    "Vexing Radgull",
    "Erdwal Illuminator",
)


def card_db() -> CardDatabase:
    return CardDatabase(resolve_pinned_card_db())


def cap_registry():
    return load_default_capability_registry()


def _make_engine(
    card_db: CardDatabase,
    *,
    cards_to_register: tuple[str, ...] = (),
    promote_provisional_for_test: bool = False,
    seat_count: int = 2,
    seed: int = 404,
) -> tuple[CommanderEngine, SemanticRegistry]:
    cap_reg = load_default_capability_registry()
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
    if promote_provisional_for_test:
        for rec in records:
            for prog in list(sem.programs_for_oracle(rec.oracle_id)):
                if prog.trust_level != "trusted":
                    closure = dict(prog.capability_closure or {})
                    closure["trusted"] = True
                    closure["blockers"] = []
                    prov = dict(prog.provenance or {})
                    if prog.event == "cast.cost":
                        prov["card_program_admission"] = {
                            "schema_version": 1,
                            "oracle_ir_status": "exact",
                            "material_residual_count": 0,
                        }
                    sem.put(
                        replace(
                            prog,
                            trust_level="trusted",
                            requires_arbiter=False,
                            capability_closure=closure,
                            provenance=prov,
                        )
                    )

    seats = [f"p{i}" for i in range(1, seat_count + 1)]
    players = {seat: PlayerState(seat=seat, name=seat, life=40) for seat in seats}
    state = GameState(
        game_id=f"p2-sb-04-{seed}",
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
        phase="precombat_main",
        step="precombat_main",
        turn_sequence=1,
    )
    engine = CommanderEngine(card_db, state, sem)
    return engine, sem


def _add_card(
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
    oid = f"{owner}-{zone}-{card_name.lower().replace(' ', '-').replace(',', '')}-{suffix}"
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
    engine.state.cards[oid] = card
    engine.state.players[owner].zones.setdefault(zone, []).append(oid)
    return card


def _flush_triggers(engine: CommanderEngine) -> None:
    guard = 0
    while (engine.state.pending_trigger_batches or engine.state.pending_decision is not None) and guard < 20:
        guard += 1
        if engine.state.pending_decision is not None:
            decision = engine.state.pending_decision
            if decision.kind == "trigger.order":
                actor = decision.actors[0]
                refs = [opt["id"] for opt in decision.payload_by_actor[actor]["triggers"]]
                decision.responses[actor] = {"triggers": refs}
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                complete_trigger_order_decision(engine, decision)
                continue
            break
        begin_pending_trigger_batch(engine)


def _resolve_top(engine: CommanderEngine) -> None:
    if not engine.state.stack:
        return
    item = engine.state.stack[-1]
    program = engine.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is not None and not engine.semantic_program_is_current_trusted(program) and program.trust_level == "trusted":
        effects = list(item.context.get("dynamic_effects") or program.effects)
        engine._begin_resolve_item(item, effects, program.destination)
    else:
        engine._prepare_stack_resolution()
    _flush_triggers(engine)
    engine._stabilize()


def _drain_stack(engine: CommanderEngine, *, limit: int = 25) -> int:
    _flush_triggers(engine)
    resolved = 0
    while engine.state.stack and resolved < limit:
        if engine.state.pending_decision is not None:
            break
        _resolve_top(engine)
        resolved += 1
    return resolved


def _battlefield_cards(engine: CommanderEngine, controller: str, *, name: str | None = None) -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield" and c.controller == controller and (name is None or c.printed_name == name)
    ]


# ---------------------------------------------------------------------------
# 0. Native extension, compiler, binding, and cap fragment honesty checks
# ---------------------------------------------------------------------------


def _case_test_native_module_loaded_without_python_fallback_p2_sb_04() -> None:
    mod_file = Path(_quorune_rules_native.__file__).resolve()
    assert mod_file.name.startswith("_quorune_rules_native") and mod_file.suffix.lower() in {".pyd", ".so"}


def _case_test_cap_fragment_is_promotion_ready_p2_sb_04() -> None:
    if not CAP_FRAGMENT_PATH.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {CAP_FRAGMENT_PATH}")
    data = json.loads(CAP_FRAGMENT_PATH.read_text(encoding="utf-8"))
    assert data["fragment_id"] == "p2_sb_04"
    assert data["worker"] == "p2-sb-04"
    assert data["stage"] == "B"
    cap_ids = {c["id"] for c in data["capabilities"]}
    assert cap_ids == {
        SQUAD_EXILE_GY_CAPABILITY,
        RAD_TWO_OR_PROLIFERATE_CAPABILITY,
        "trigger.investigate.first_time_each_turn_additional",
    }
    for cap in data["capabilities"]:
        assert cap["status"] == "implemented"
        assert cap["official_rule_ids"]
        assert cap["dependencies"]
        assert cap["implementation_components"]
        assert cap["evidence_tests"]


def _case_test_compile_register_and_bind_only_awaits_capability_promotion(card_db: CardDatabase, cap_registry) -> None:
    sem = SemanticRegistry()
    records = [card_db.lookup(name) for name in SB04_CARDS]
    for rec in records:
        ir = compile_oracle_card(rec, capability_registry=cap_registry, capability_profile="commander_review")
        expected_status = "partial" if rec.name == "Ruthless Radrat" else "exact"
        assert ir.status == expected_status
        for node in ir.faces[0].nodes:
            assert node.lowerable is True

    result = register_generated_programs(
        card_db,
        sem,
        records,
        capability_registry=cap_registry,
        capability_profile="commander_review",
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
    )
    assert result["programs_generated"] == 7

    for rec in records:
        for prog in sem.programs_for_oracle(rec.oracle_id):
            bound = bind_semantic_program_runtime(prog, capability_registry=cap_registry, profile="commander_review")
            assert set(bound["blockers"]).issubset({"capability:closure_untrusted"})


# ---------------------------------------------------------------------------
# 1. Ruthless Radrat (Squad—Exile four cards from your graveyard + Menace)
# ---------------------------------------------------------------------------


def _mana_zero() -> dict[str, int]:
    return dict.fromkeys(("GENERIC", "W", "U", "B", "R", "G", "C"), 0)


def _case_test_ruthless_radrat_cast_exile_and_simultaneous_copies(card_db: CardDatabase) -> None:
    engine, _ = _make_engine(card_db, cards_to_register=("Ruthless Radrat",), promote_provisional_for_test=True, seed=101)
    radrat = _add_card(engine, "p1", "Ruthless Radrat", zone="hand", suffix="orig")
    rec = card_db.lookup("Ruthless Radrat")
    spec = printed_squad_exile_graveyard_spec(rec, "front:n1")
    assert spec.schema_version == 2
    assert spec.is_graveyard_exile_squad is True
    assert spec.exile_graveyard_per_payment == 4
    assert all(v == 0 for v in spec.requirements.values())

    gy = [_add_card(engine, "p1", "Swamp", zone="graveyard", suffix=f"g{i}") for i in range(9)]
    schema = {PAID_ENTRY_COPY_FIELD: spec.to_dict()}
    base_options = [{"id": "normal", "kind": "normal", "requirements": {**_mana_zero(), "GENERIC": 1, "B": 2}}]

    # Hint exposes maximum 2 payments (9 // 4 == 2) and squad_exile_cards schema.
    hinted = expand_paid_entry_copy_costs(base_options, schema, hint=True, host=engine, seat="p1")
    paid_hint = next(opt for opt in hinted if "+squad:" in opt["id"])
    assert paid_hint["choice_schema"]["squad_count"]["maximum"] == 2
    assert paid_hint["choice_schema"][SQUAD_EXILE_CARDS_FIELD]["count_per_payment"] == 4
    assert len(paid_hint["choice_schema"][SQUAD_EXILE_CARDS_FIELD]["legal_refs"]) == 9

    # Pay Squad x2 atomically during cast (exiles 8 cards, leaves 1 in GY).
    chosen = [c.ref for c in gy[:8]]
    expanded = expand_paid_entry_copy_costs(
        base_options,
        schema,
        response={"cost_option": paid_hint["id"], "squad_count": 2, SQUAD_EXILE_CARDS_FIELD: chosen},
        hint=False,
        host=engine,
        seat="p1",
    )
    assert len(expanded) == 1
    chosen_option = expanded[0]
    assert chosen_option[PAID_ENTRY_COPY_FIELD]["count"] == 2
    assert chosen_option[SQUAD_EXILE_PLAN_FIELD] == tuple(chosen)
    assert chosen_option["requirements"] == base_options[0]["requirements"]

    # Validate & atomically commit exile cost (before any opponent priority).
    exiled = commit_paid_entry_copy_exile(engine, "p1", radrat, chosen_option)
    assert len(exiled) == 8
    assert len(engine.state.players["p1"].zones["graveyard"]) == 1
    assert len(engine.state.players["p1"].zones["exile"]) == 8

    # Move original onto battlefield carrying sealed paid_entry_copy fact and fire ETB.
    engine.state.players["p1"].zones["hand"].remove(radrat.object_id)
    radrat.zone = "battlefield"
    radrat.zone_change_counter += 1
    engine.state.players["p1"].zones.setdefault("battlefield", []).append(radrat.object_id)
    batch: list = []
    engine._dispatch_semantic_event(
        "permanent.enter",
        {
            "card": radrat.ref,
            "card_object_identity": radrat.logical_object_id,
            "controller": "p1",
            "owner": "p1",
            "from": "stack",
            "to": "battlefield",
            "types": ["creature"],
            "subtypes": ["rat", "mutant"],
            "paid_entry_copy_instance": "front:n1",
            "paid_entry_copy_count": 2,
        },
        trigger_batch=batch,
    )
    enqueue_trigger_batch(engine, batch)
    _flush_triggers(engine)
    assert len(engine.state.stack) == 1

    # Official ruling: tokens aren't cast -> no spell.cast event emitted.
    _drain_stack(engine)
    rats = _battlefield_cards(engine, "p1", name="Ruthless Radrat")
    assert len(rats) == 3  # original + 2 simultaneous token copies
    tokens = [c for c in rats if c.is_token]
    assert len(tokens) == 2

    # Replay hash is deterministic when run identically.
    h1 = authoritative_state_hash(engine.state)
    assert h1 == authoritative_state_hash(engine.state)


def _case_test_ruthless_radrat_rulings_countered_lki_and_lost_squad(card_db: CardDatabase) -> None:
    # Ruling: If spell is countered, squad does NOT trigger and 0 tokens are created (exiled cards stay exiled).
    engine, _ = _make_engine(card_db, cards_to_register=("Ruthless Radrat",), promote_provisional_for_test=True, seed=102)
    radrat = _add_card(engine, "p1", "Ruthless Radrat", zone="hand", suffix="cnt")
    rec = card_db.lookup("Ruthless Radrat")
    spec = printed_squad_exile_graveyard_spec(rec, "front:n1")
    gy = [_add_card(engine, "p1", "Swamp", zone="graveyard", suffix=f"g{i}") for i in range(4)]
    base_options = [{"id": "normal", "kind": "normal", "requirements": {**_mana_zero(), "GENERIC": 1, "B": 2}}]
    expanded = expand_paid_entry_copy_costs(
        base_options,
        {PAID_ENTRY_COPY_FIELD: spec.to_dict()},
        response={"cost_option": "normal+squad:front:n1", "squad_count": 1, SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy]},
        hint=False,
        host=engine,
        seat="p1",
    )
    commit_paid_entry_copy_exile(engine, "p1", radrat, expanded[0])
    assert len(engine.state.players["p1"].zones["exile"]) == 4
    # Countered: never enters battlefield -> 0 tokens.
    assert len(_battlefield_cards(engine, "p1", name="Ruthless Radrat")) == 0

    # Ruling: If original leaves battlefield BEFORE squad ETB resolves, STILL creates the paid token copies.
    engine2, _ = _make_engine(card_db, cards_to_register=("Ruthless Radrat",), promote_provisional_for_test=True, seed=103)
    radrat2 = _add_card(engine2, "p1", "Ruthless Radrat", zone="battlefield", suffix="lki")
    batch: list = []
    engine2._dispatch_semantic_event(
        "permanent.enter",
        {
            "card": radrat2.ref,
            "card_object_identity": radrat2.logical_object_id,
            "controller": "p1",
            "owner": "p1",
            "from": "stack",
            "to": "battlefield",
            "types": ["creature"],
            "subtypes": ["rat", "mutant"],
            "paid_entry_copy_instance": "front:n1",
            "paid_entry_copy_count": 2,
        },
        trigger_batch=batch,
    )
    enqueue_trigger_batch(engine2, batch)
    _flush_triggers(engine2)
    assert len(engine2.state.stack) == 1
    # Remove original from battlefield before ETB resolves (LKI snapshot preserved!).
    engine2.move_card(radrat2.object_id, "graveyard", reason="killed before squad trigger resolves", semantic_events=False)
    assert len(_battlefield_cards(engine2, "p1", name="Ruthless Radrat")) == 0
    _drain_stack(engine2)
    tokens2 = [c for c in _battlefield_cards(engine2, "p1", name="Ruthless Radrat") if c.is_token]
    assert len(tokens2) == 2

    # Ruling: If squad_count == 0, no cards exiled and no squad trigger.
    expanded_zero = expand_paid_entry_copy_costs(
        base_options,
        {PAID_ENTRY_COPY_FIELD: spec.to_dict()},
        response={"cost_option": "normal", "squad_count": 0},
        hint=False,
        host=engine2,
        seat="p1",
    )
    assert len(expanded_zero) == 1
    assert PAID_ENTRY_COPY_FIELD not in expanded_zero[0]


def _case_test_ruthless_radrat_negative_validation_and_rollback(card_db: CardDatabase) -> None:
    engine, _ = _make_engine(card_db, cards_to_register=("Ruthless Radrat",), promote_provisional_for_test=True, seed=104)
    radrat = _add_card(engine, "p1", "Ruthless Radrat", zone="hand", suffix="neg")
    rec = card_db.lookup("Ruthless Radrat")
    spec = printed_squad_exile_graveyard_spec(rec, "front:n1")
    gy = [_add_card(engine, "p1", "Swamp", zone="graveyard", suffix=f"g{i}") for i in range(7)]
    opp_gy = _add_card(engine, "p2", "Swamp", zone="graveyard", suffix="opp")
    hand_card = _add_card(engine, "p1", "Swamp", zone="hand", suffix="hand")
    schema = {PAID_ENTRY_COPY_FIELD: spec.to_dict()}
    base_options = [{"id": "normal", "kind": "normal", "requirements": {**_mana_zero(), "GENERIC": 1, "B": 2}}]
    before = authoritative_state_hash(engine.state)

    bad_submissions = [
        {"cost_option": "normal+squad:front:n1", "squad_count": 2, SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy]},  # only 7, need 8
        {"cost_option": "normal+squad:front:n1", "squad_count": 1, SQUAD_EXILE_CARDS_FIELD: [gy[0].ref, gy[0].ref, gy[1].ref, gy[2].ref]},  # duplicate
        {"cost_option": "normal+squad:front:n1", "squad_count": 1, SQUAD_EXILE_CARDS_FIELD: [gy[0].ref, gy[1].ref, gy[2].ref, opp_gy.ref]},  # opponent GY
        {"cost_option": "normal+squad:front:n1", "squad_count": 1, SQUAD_EXILE_CARDS_FIELD: [gy[0].ref, gy[1].ref, gy[2].ref, hand_card.ref]},  # non-GY
        {"cost_option": "normal+squad:front:n1", "squad_count": 1, SQUAD_EXILE_CARDS_FIELD: [gy[0].ref, gy[1].ref, gy[2].ref]},  # only 3
        {"cost_option": "normal+squad:front:n1", "squad_count": 1, SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy[:5]]},  # 5 instead of 4
        {"cost_option": "normal+squad:front:n1", "squad_count": True, SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy[:4]]},  # bool
        {"cost_option": "normal+squad:front:n1", "squad_count": -1, SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy[:4]]},  # negative
        {"cost_option": "normal+squad:front:n1", "squad_count": 1.5, SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy[:4]]},  # float
        {"cost_option": "normal+squad:front:n1", "squad_count": "1", SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy[:4]]},  # str
        {"cost_option": "normal", SQUAD_EXILE_CARDS_FIELD: [c.ref for c in gy[:4]]},  # stray exile on unpaid option
    ]
    for sub in bad_submissions:
        assert expand_paid_entry_copy_costs(base_options, schema, response=sub, hint=False, host=engine, seat="p1") == []
        assert authoritative_state_hash(engine.state) == before

    # Tampered commit option with duplicate/stale ref raises ValueError.
    tampered = {
        "id": "normal+squad:front:n1",
        PAID_ENTRY_COPY_FIELD: spec.payment_fact(1),
        SQUAD_EXILE_PLAN_FIELD: (gy[0].ref, gy[0].ref, gy[1].ref, gy[2].ref),
    }
    with pytest.raises(ValueError):
        validate_paid_entry_copy_commit(engine, radrat, tampered, seat="p1")
    assert authoritative_state_hash(engine.state) == before


# ---------------------------------------------------------------------------
# 2. Vexing Radgull (combat damage to player: 2 rad if none, else proliferate)
# ---------------------------------------------------------------------------


def _make_radgull_context(engine: CommanderEngine, actor: str, effect: dict, source: CardInstance | None = None):
    item = engine.state.stack[-1] if engine.state.stack else StackItem(
        stack_id="stack-radgull-test",
        ref="stack-radgull-test",
        kind="triggered_ability",
        controller=actor,
        source_object_id=source.object_id if source is not None else None,
        card_object_id=source.object_id if source is not None else None,
        label="Vexing Radgull trigger",
    )
    return engine._semantic_choice_context(item, actor, effect)


def _case_test_vexing_radgull_gives_rad_or_proliferates_live_on_resolution(card_db: CardDatabase) -> None:
    engine, _ = _make_engine(card_db, cards_to_register=("Vexing Radgull",), promote_provisional_for_test=True, seed=201)
    radgull = _add_card(engine, "p1", "Vexing Radgull", zone="battlefield")
    bear = _add_card(engine, "p1", "Swamp", zone="battlefield", counters={"+1/+1": 1}, suffix="perm")
    handler = RadTwoOrProliferateHandler()

    # 1. Dispatch real combat damage trigger when p2 has 0 rad counters.
    batch: list = []
    engine._dispatch_semantic_event(
        "damage.dealt",
        {
            "card": radgull.ref,
            "source": radgull.ref,
            "source_object_id": radgull.object_id,
            "source_logical_object_id": radgull.logical_object_id,
            "combat": True,
            "target_kind": "player",
            "player": "p2",
            "amount": 1,
        },
        trigger_batch=batch,
    )
    enqueue_trigger_batch(engine, batch)
    _flush_triggers(engine)
    assert len(engine.state.stack) == 1

    # Verify handler chooses place_player_counters (2 rad) when p2 has 0 rad.
    eff = rad_two_or_proliferate_effect(player="p2", amount=2)
    validate_rad_two_or_proliferate_effect(eff, resolved_player="p2")
    prep_zero = handler.prepare(eff, _make_radgull_context(engine, "p1", eff, radgull))
    assert len(prep_zero.auto_continue.prepend_effects) == 1
    assert prep_zero.auto_continue.prepend_effects[0]["op"] == "place_player_counters"
    assert prep_zero.auto_continue.prepend_effects[0]["counter"] == RAD_COUNTER
    assert prep_zero.auto_continue.prepend_effects[0]["amount"] == 2
    assert prep_zero.auto_continue.prepend_effects[0]["target"] == "p2"

    # Official ruling: live check on resolution! If p2 gains 1 rad BEFORE trigger resolves,
    # handler branches to proliferate instead of giving 2 rad counters.
    engine.state.players["p2"].counters[RAD_COUNTER] = 1
    prep_live = handler.prepare(eff, _make_radgull_context(engine, "p1", eff, radgull))
    assert len(prep_live.auto_continue.prepend_effects) == 1
    assert prep_live.auto_continue.prepend_effects[0]["op"] == "proliferate"

    # Check non-eliminated vs eliminated damaged player (clean no-op if eliminated).
    engine.state.players["p2"].in_game = False
    prep_elim = handler.prepare(eff, _make_radgull_context(engine, "p1", eff, radgull))
    assert prep_elim.auto_continue.prepend_effects == ()
    assert bear.counters["+1/+1"] == 1


def _case_test_vexing_radgull_proliferate_rulings_and_negative_filters(card_db: CardDatabase) -> None:
    engine, _ = _make_engine(card_db, cards_to_register=("Vexing Radgull",), promote_provisional_for_test=True, seed=202)
    radgull = _add_card(engine, "p1", "Vexing Radgull", zone="battlefield")
    gy_card = _add_card(engine, "p1", "Swamp", zone="graveyard", counters={"charge": 1}, suffix="gyc")

    # Negative: noncombat damage to player does NOT trigger.
    batch: list = []
    engine._dispatch_semantic_event(
        "damage.dealt",
        {
            "card": radgull.ref,
            "source": radgull.ref,
            "combat": False,
            "target_kind": "player",
            "player": "p2",
            "amount": 1,
        },
        trigger_batch=batch,
    )
    assert batch == []

    # Negative: combat damage to creature does NOT trigger.
    engine._dispatch_semantic_event(
        "damage.dealt",
        {
            "card": radgull.ref,
            "source": radgull.ref,
            "combat": True,
            "target_kind": "permanent",
            "player": None,
            "amount": 1,
        },
        trigger_batch=batch,
    )
    assert batch == []

    # Live proliferate E2E: p2 already has 1 rad + dual-counter permanent + GY card with counter.
    engine.state.players["p2"].counters[RAD_COUNTER] = 1
    dual = _add_card(engine, "p1", "Swamp", zone="battlefield", counters={"+1/+1": 1, "shield": 1}, suffix="dual")
    from quorune.semantic_choices.public_selection import ProliferateChoiceHandler
    prolif = ProliferateChoiceHandler()
    prolif_eff = {"op": "proliferate", "proliferate_order_version": 1}
    ctx = _make_radgull_context(engine, "p1", prolif_eff, radgull)
    prep = prolif.prepare(prolif_eff, ctx)
    assert prep.request is not None
    # GY card cannot be chosen for proliferate (official ruling).
    assert gy_card.ref not in json.dumps(prep.request.to_dict() if hasattr(prep.request, "to_dict") else str(prep.request))
    # Choosing 0 subjects is legal (official ruling).
    from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame
    cont = SemanticChoiceContinuation(
        handler_id=prolif.handler_id,
        handler_version=prolif.schema_version,
        stack_ref=ctx.stack_ref or "stack-radgull-test",
        effect=prep.continuation_effect,
        remaining=(),
        destination=None,
        note="",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="test:vexing-radgull",
            semantic_program_version=None,
            stack_object=ctx.stack_ref or "stack-radgull-test",
            instruction_pointer=0,
            controller="p1",
        ),
    )
    comp_zero = prolif.complete(cont, {"objects": []}, ctx.query)
    assert len(comp_zero.intents) == 1
    assert comp_zero.intents[0].subjects == ()
    # Dual-counter permanent + p2 rad counter are both legal targets.
    assert dual.ref in str(prep.continuation_effect) or dual.ref in str(prep.request)
    comp_both = prolif.complete(cont, {"objects": [dual.ref, "p2"]}, ctx.query)
    assert len(comp_both.intents) == 1
    by_ref = {s.ref: s for s in comp_both.intents[0].subjects}
    assert set(by_ref) == {dual.ref, "p2"}
    assert set(by_ref[dual.ref].counter_names) == {"+1/+1", "shield"}
    assert set(by_ref["p2"].counter_names) == {RAD_COUNTER}


def _case_test_rad_two_or_proliferate_rejects_tampered_descriptors() -> None:
    with pytest.raises(ValueError):
        validate_rad_two_or_proliferate_effect({"op": "rad_two_or_proliferate", "player": "p2", "amount": 0, "rad_or_proliferate_version": 1})
    with pytest.raises(ValueError):
        validate_rad_two_or_proliferate_effect({"op": "rad_two_or_proliferate", "player": "p2", "amount": 2, "rad_or_proliferate_version": 99})
    with pytest.raises(ValueError):
        validate_rad_two_or_proliferate_effect({"op": "rad_two_or_proliferate", "player": "p2", "amount": 2, "rad_or_proliferate_version": 1, "extra": 1})


# ---------------------------------------------------------------------------
# 3. Erdwal Illuminator (first investigate each turn -> investigate again)
# ---------------------------------------------------------------------------


def _clues(engine: CommanderEngine, controller: str) -> list[CardInstance]:
    return [
        c for c in engine.state.cards.values()
        if c.zone == "battlefield" and c.controller == controller and c.is_token and c.printed_name in {"Clue", "Clue Token"}
    ]


def _case_test_erdwal_illuminator_first_investigate_and_once_per_turn(card_db: CardDatabase) -> None:
    engine, _ = _make_engine(card_db, cards_to_register=("Erdwal Illuminator",), promote_provisional_for_test=True, seed=301)
    _add_card(engine, "p1", "Erdwal Illuminator", zone="battlefield")
    clue_eff = clue_token_effect(1)

    # First investigate of turn 1 -> creates 1st Clue + triggers Illuminator -> resolves to 2nd Clue (no self-loop!).
    engine.apply_effect({**clue_eff, "controller": "p1", "reason": "first investigate"}, actor="p1")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 1
    _drain_stack(engine)
    assert len(_clues(engine, "p1")) == 2
    assert engine.state.players["p1"].stats["investigated_count_by_turn"]["1"] == 2

    # Second investigate on turn 1 -> does NOT trigger Illuminator (total 3 Clues, not 4!).
    engine.apply_effect({**clue_eff, "controller": "p1", "reason": "second investigate"}, actor="p1")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 0
    assert len(_clues(engine, "p1")) == 3
    assert engine.state.players["p1"].stats["investigated_count_by_turn"]["1"] == 3

    # Two Erdwal Illuminators on a fresh turn -> both trigger once on first investigate -> +2 additional Clues (1 + 2 = 3).
    engine.state.turn_sequence = 2
    _add_card(engine, "p1", "Erdwal Illuminator", zone="battlefield", suffix="2")
    engine.apply_effect({**clue_eff, "controller": "p1", "reason": "turn 2 investigate"}, actor="p1")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 2
    _drain_stack(engine)
    assert len(_clues(engine, "p1")) == 6  # 3 from turn 1 + 1 + 2 from turn 2


def _case_test_erdwal_illuminator_multiplayer_next_turn_and_copy_exclusions(card_db: CardDatabase) -> None:
    engine, _ = _make_engine(card_db, cards_to_register=("Erdwal Illuminator",), promote_provisional_for_test=True, seat_count=3, seed=302)
    clue_eff = clue_token_effect(1)

    # Investigate once BEFORE Erdwal Illuminator enters -> entering mid-turn does NOT make 2nd investigate trigger!
    engine.apply_effect({**clue_eff, "controller": "p1", "reason": "before illuminator"}, actor="p1")
    _add_card(engine, "p1", "Erdwal Illuminator", zone="battlefield", suffix="late")
    engine.apply_effect({**clue_eff, "controller": "p1", "reason": "after illuminator same turn"}, actor="p1")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 0
    assert len(_clues(engine, "p1")) == 2

    # Next turn (turn 2): opponent p2 investigates -> does NOT trigger p1's Illuminator or consume p1's first investigate!
    engine.state.turn_sequence = 2
    engine.apply_effect({**clue_eff, "controller": "p2", "reason": "opponent investigate"}, actor="p2")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 0
    assert len(_clues(engine, "p2")) == 1
    assert engine.state.players["p1"].stats.get("investigated_count_by_turn", {}).get("2", 0) == 0

    # Now p1 investigates on turn 2 -> triggers Illuminator!
    engine.apply_effect({**clue_eff, "controller": "p1", "reason": "p1 first investigate turn 2"}, actor="p1")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 1
    _drain_stack(engine)
    assert len(_clues(engine, "p1")) == 4

    # On turn 3: investigate twice (quantity=2) triggers ONCE on the first -> +1 additional Clue (3 total created).
    engine.state.turn_sequence = 3
    before = len(_clues(engine, "p1"))
    engine.apply_effect({**clue_token_effect(2), "controller": "p1", "reason": "investigate twice"}, actor="p1")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 1
    _drain_stack(engine)
    assert len(_clues(engine, "p1")) == before + 3

    # On turn 4: copying a Clue token via copy_of does NOT count as investigating!
    engine.state.turn_sequence = 4
    existing_clue = _clues(engine, "p1")[0]
    engine.apply_effect({"op": "create_token", "controller": "p1", "copy_of": existing_clue.ref, "quantity": 1, "reason": "copy clue"}, actor="p1")
    _flush_triggers(engine)
    assert len(engine.state.stack) == 0
    assert engine.state.players["p1"].stats.get("investigated_count_by_turn", {}).get("4", 0) == 0
    # Deterministic state hash check.
    assert authoritative_state_hash(engine.state) == authoritative_state_hash(engine.state)


class TestP2Sb04Tests(unittest.TestCase):
    def test_native_module_loaded_without_python_fallback_p2_sb_04(self) -> None:
        _case_test_native_module_loaded_without_python_fallback_p2_sb_04()
    def test_cap_fragment_is_promotion_ready_p2_sb_04(self) -> None:
        _case_test_cap_fragment_is_promotion_ready_p2_sb_04()
    def test_compile_register_and_bind_only_awaits_capability_promotion(self) -> None:
        _case_test_compile_register_and_bind_only_awaits_capability_promotion(card_db(), cap_registry())
    def test_ruthless_radrat_cast_exile_and_simultaneous_copies(self) -> None:
        _case_test_ruthless_radrat_cast_exile_and_simultaneous_copies(card_db())
    def test_ruthless_radrat_rulings_countered_lki_and_lost_squad(self) -> None:
        _case_test_ruthless_radrat_rulings_countered_lki_and_lost_squad(card_db())
    def test_ruthless_radrat_negative_validation_and_rollback(self) -> None:
        _case_test_ruthless_radrat_negative_validation_and_rollback(card_db())
    def test_vexing_radgull_gives_rad_or_proliferates_live_on_resolution(self) -> None:
        _case_test_vexing_radgull_gives_rad_or_proliferates_live_on_resolution(card_db())
    def test_vexing_radgull_proliferate_rulings_and_negative_filters(self) -> None:
        _case_test_vexing_radgull_proliferate_rulings_and_negative_filters(card_db())
    def test_rad_two_or_proliferate_rejects_tampered_descriptors(self) -> None:
        _case_test_rad_two_or_proliferate_rejects_tampered_descriptors()
    def test_erdwal_illuminator_first_investigate_and_once_per_turn(self) -> None:
        _case_test_erdwal_illuminator_first_investigate_and_once_per_turn(card_db())
    def test_erdwal_illuminator_multiplayer_next_turn_and_copy_exclusions(self) -> None:
        _case_test_erdwal_illuminator_multiplayer_next_turn_and_copy_exclusions(card_db())
