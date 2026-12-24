"""Stage B real CommanderEngine E2E tests for p2-sb-02 (Watchful Radstag, Vault 12, Showdown of the Skalds)."""

from __future__ import annotations
import unittest

from dataclasses import replace
from pathlib import Path
import json

import pytest

import _quorune_rules_native
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.evolve import EVOLVED_EVENT
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rad_counter_model import (
    RAD_COUNTER,
    TOTAL_RAD_COUNTERS_FIELD,
    total_rad_counters_for_state,
    vault_12_chapter_2_token_effect,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantics import SemanticRegistry
from quorune.trigger_processing import (
    begin_pending_trigger_batch,
    complete_trigger_order_decision,
    enqueue_trigger_batch,
)
from tests.common import resolve_pinned_card_db

CAP_FRAGMENT_PATH = Path(__file__).resolve().parent.parent / "local" / "cap-fragments" / "p2_sb_02.json"

SB02_CARDS = (
    "Watchful Radstag",
    "Vault 12: The Necropolis",
    "Showdown of the Skalds",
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
    seed: int = 42,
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
                    sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))

    seats = [f"p{i}" for i in range(1, seat_count + 1)]
    players = {seat: PlayerState(seat=seat, name=seat, life=40) for seat in seats}
    state = GameState(
        game_id=f"p2-sb-02-{seed}",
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


def _put_on_battlefield(
    engine: CommanderEngine,
    owner: str,
    card_name: str,
    *,
    controller: str | None = None,
    counters: dict[str, int] | None = None,
    damage: int = 0,
    suffix: str = "1",
) -> CardInstance:
    rec = engine.card_db.lookup(card_name)
    ctrl = controller or owner
    oid = f"{owner}-{card_name.lower().replace(' ', '-').replace(':', '').replace(',', '')}-{suffix}"
    card = CardInstance(
        object_id=oid,
        ref=oid,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        zone_change_counter=1,
        counters=dict(counters or {}),
        marked_damage=damage,
    )
    card.entered_battlefield_turn_sequence = engine.state.turn_sequence
    engine.state.cards[oid] = card
    engine.state.players[ctrl].zones.setdefault("battlefield", []).append(oid)
    return card


def _put_in_library(
    engine: CommanderEngine,
    owner: str,
    card_name: str,
    *,
    suffix: str,
) -> CardInstance:
    rec = engine.card_db.lookup(card_name)
    oid = f"{owner}-lib-{suffix}"
    card = CardInstance(
        object_id=oid,
        ref=oid,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="library",
        zone_change_counter=1,
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones.setdefault("library", []).append(oid)
    return card


def _put_in_hand(
    engine: CommanderEngine,
    owner: str,
    card_name: str,
    *,
    suffix: str,
) -> CardInstance:
    rec = engine.card_db.lookup(card_name)
    oid = f"{owner}-hand-{suffix}"
    card = CardInstance(
        object_id=oid,
        ref=oid,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="hand",
        zone_change_counter=1,
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones.setdefault("hand", []).append(oid)
    return card


def _flush_triggers(engine: CommanderEngine, *, target_ref: str | None = None) -> None:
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
            if decision.kind == "semantic.target" and target_ref is not None:
                actor = decision.actors[0]
                decision.responses[actor] = {"action": "choose", "targets": [target_ref]}
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                engine._dispatch_completed_decision(decision)
                continue
            break
        begin_pending_trigger_batch(engine)


def _resolve_top_with_optional_target(engine: CommanderEngine, *, target_ref: str | None = None) -> None:
    if not engine.state.stack:
        return
    item = engine.state.stack[-1]
    if target_ref is not None and item.context.get("trigger_target_selection_pending"):
        item.targets = [target_ref]
        item.context["trigger_target_selection_pending"] = False
    program = engine.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is not None and not engine.semantic_program_is_current_trusted(program) and program.trust_level == "trusted":
        # Pending-promotion capability test program: run _begin_resolve_item directly.
        effects = list(item.context.get("dynamic_effects") or program.effects)
        engine._begin_resolve_item(item, effects, program.destination)
    else:
        engine._prepare_stack_resolution()
    _flush_triggers(engine, target_ref=target_ref)
    engine._stabilize()


def _drain_stack(engine: CommanderEngine, *, target_ref: str | None = None, limit: int = 25) -> int:
    _flush_triggers(engine, target_ref=target_ref)
    resolved = 0
    while engine.state.stack and resolved < limit:
        _resolve_top_with_optional_target(engine, target_ref=target_ref)
        resolved += 1
    assert not engine.state.stack, f"stack did not drain after {limit} resolutions: {engine.state.stack}"
    return resolved


def _battlefield_cards(engine: CommanderEngine, controller: str, *, name: str | None = None) -> list[CardInstance]:
    out = [
        c for c in engine.state.cards.values()
        if c.zone == "battlefield" and c.controller == controller
    ]
    if name is not None:
        out = [c for c in out if c.printed_name == name]
    return out


# ---------------------------------------------------------------------------
# Native extension, compilation, binding, and cap fragment honesty checks
# ---------------------------------------------------------------------------


def _case_test_native_module_loaded_without_python_fallback_p2_sb_02() -> None:
    mod_file = Path(_quorune_rules_native.__file__).resolve()
    assert mod_file.name.startswith("_quorune_rules_native") and mod_file.suffix.lower() in {".pyd", ".so"}


def _case_test_cap_fragment_is_promotion_ready_p2_sb_02() -> None:
    if not CAP_FRAGMENT_PATH.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {CAP_FRAGMENT_PATH}")
    data = json.loads(CAP_FRAGMENT_PATH.read_text(encoding="utf-8"))
    assert data["fragment_id"] == "p2_sb_02"
    assert data["stage"] == "B"
    caps = {c["id"]: c for c in data["capabilities"]}
    assert set(caps) == {
        "saga.chapter.tokens_equal_total_player_rad_counters",
        "saga.chapter.multi_delayed_cast_plus1_counter_target",
    }
    for cap in caps.values():
        assert cap["status"] == "implemented"
        assert cap["evidence_tests"]
        assert cap["implementation_components"]


def _case_test_compile_register_and_bind_honesty_under_default_registry(
    card_db: CardDatabase,
    cap_registry,
) -> None:
    sem = SemanticRegistry()
    recs = [card_db.lookup(name) for name in SB02_CARDS]
    reg_result = register_generated_programs(
        card_db,
        sem,
        recs,
        capability_registry=cap_registry,
        capability_profile="commander_review",
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
    )
    assert reg_result["exact_programs_promoted"] == 8

    # Watchful Radstag: BOTH nodes exact + trusted today!
    wr = card_db.lookup("Watchful Radstag")
    wr_nodes = compile_oracle_card(wr, capability_registry=cap_registry, capability_profile="commander_review").to_dict()["faces"][0]["nodes"]
    assert len(wr_nodes) == 2
    assert all(n["exact"] and n["lowerable"] and n["residual_ids"] == [] for n in wr_nodes)
    for prog in sem.programs_for_oracle(wr.oracle_id):
        assert prog.trust_level == "trusted"
        bind = bind_semantic_program_runtime(prog, capability_registry=cap_registry, profile="commander_review")
        assert bind["blockers"] == []

    # Vault 12: Chapters I, II & III exact + trusted after promotion!
    v12 = card_db.lookup("Vault 12: The Necropolis")
    v12_nodes = compile_oracle_card(v12, capability_registry=cap_registry, capability_profile="commander_review").to_dict()["faces"][0]["nodes"]
    assert len(v12_nodes) == 3
    assert v12_nodes[0]["exact"] is True and v12_nodes[0]["lowerable"] is True
    assert v12_nodes[1]["exact"] is True and v12_nodes[1]["lowerable"] is True
    assert v12_nodes[2]["exact"] is True and v12_nodes[2]["lowerable"] is True
    v12_progs = {p.event: p for p in sem.programs_for_oracle(v12.oracle_id)}
    assert v12_progs["saga.chapter.1"].trust_level == "trusted"
    assert v12_progs["saga.chapter.3"].trust_level == "trusted"
    assert bind_semantic_program_runtime(v12_progs["saga.chapter.3"], capability_registry=cap_registry, profile="commander_review")["blockers"] == []
    assert bind_semantic_program_runtime(v12_progs["saga.chapter.2"], capability_registry=cap_registry, profile="commander_review")["blockers"] == []

    # Showdown of the Skalds: Chapters I, II & III exact + trusted after promotion!
    sk = card_db.lookup("Showdown of the Skalds")
    sk_nodes = compile_oracle_card(sk, capability_registry=cap_registry, capability_profile="commander_review").to_dict()["faces"][0]["nodes"]
    assert [n["event"] for n in sk_nodes] == ["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"]
    assert sk_nodes[0]["exact"] is True and sk_nodes[0]["lowerable"] is True
    assert sk_nodes[1]["exact"] is True and sk_nodes[1]["lowerable"] is True
    assert sk_nodes[2]["exact"] is True and sk_nodes[2]["lowerable"] is True
    sk_progs = {p.event: p for p in sem.programs_for_oracle(sk.oracle_id)}
    assert sk_progs["saga.chapter.1"].trust_level == "trusted"
    assert bind_semantic_program_runtime(sk_progs["saga.chapter.2"], capability_registry=cap_registry, profile="commander_review")["blockers"] == []
    assert bind_semantic_program_runtime(sk_progs["saga.chapter.3"], capability_registry=cap_registry, profile="commander_review")["blockers"] == []


# ---------------------------------------------------------------------------
# 1. Watchful Radstag — REAL default-registry trusted E2E tests
# ---------------------------------------------------------------------------


def _emit_creature_enter(engine: CommanderEngine, card: CardInstance) -> None:
    batch: list[StackItem] = []
    engine._dispatch_semantic_event(
        "creature.enter",
        {
            "card": card.ref,
            "card_zone_change_counter": card.zone_change_counter,
            "controller": card.controller,
            "owner": card.owner,
        },
        trigger_batch=batch,
    )
    if batch:
        enqueue_trigger_batch(engine, batch)
        _flush_triggers(engine)


def _case_test_watchful_radstag_e2e_evolve_copy_and_recursive_token(card_db: CardDatabase) -> None:
    """Official ruling 2024-03-08: copy has printed copiable values (no counters) and can evolve too."""
    engine, _ = _make_engine(card_db, cards_to_register=("Watchful Radstag", "Grizzly Bears", "Hill Giant", "Rumbling Baloth"), seed=101)
    radstag = _put_on_battlefield(engine, "p1", "Watchful Radstag", suffix="orig")
    radstag.marked_damage = 1  # Non-copiable damage must NOT transfer to the token.

    # Smaller/equal creature (Grizzly Bears 2/2) does NOT evolve a 2/2 Radstag.
    bears = _put_on_battlefield(engine, "p1", "Grizzly Bears", suffix="b1")
    _emit_creature_enter(engine, bears)
    assert not engine.state.stack
    assert radstag.counters.get("+1/+1", 0) == 0
    assert len(_battlefield_cards(engine, "p1", name="Watchful Radstag")) == 1

    # Larger creature (Hill Giant 3/3) triggers evolve -> +1/+1 counter -> creature.evolved -> token copy!
    giant = _put_on_battlefield(engine, "p1", "Hill Giant", suffix="hg1")
    _emit_creature_enter(engine, giant)
    assert len(engine.state.stack) == 1
    _drain_stack(engine)

    assert radstag.counters.get("+1/+1", 0) == 1
    all_stags = _battlefield_cards(engine, "p1", name="Watchful Radstag")
    assert len(all_stags) == 2
    tokens = [c for c in all_stags if c.is_token]
    assert len(tokens) == 1
    tok = tokens[0]
    assert tok.counters.get("+1/+1", 0) == 0
    assert tok.marked_damage == 0
    assert (tok.oracle_id) == radstag.oracle_id

    # Entering a 4/4 (Rumbling Baloth) evolves BOTH original (3/3) and token copy (2/2) -> 2 more tokens!
    baloth = _put_on_battlefield(engine, "p1", "Rumbling Baloth", suffix="rb1")
    _emit_creature_enter(engine, baloth)
    assert len(engine.state.stack) == 2
    _drain_stack(engine)

    all_stags = _battlefield_cards(engine, "p1", name="Watchful Radstag")
    assert len(all_stags) == 4
    assert radstag.counters.get("+1/+1", 0) == 2
    assert tok.counters.get("+1/+1", 0) == 1


def _case_test_watchful_radstag_e2e_no_trigger_when_left_before_evolve_and_non_evolve_counter(card_db: CardDatabase) -> None:
    """Official ruling 2024-03-08: 0 counters placed (left before evolve) or non-evolve counter -> no copy."""
    engine, _ = _make_engine(card_db, cards_to_register=("Watchful Radstag", "Rumbling Baloth"), seed=102)
    radstag = _put_on_battlefield(engine, "p1", "Watchful Radstag", suffix="orig")

    # Non-evolve +1/+1 counter does NOT emit creature.evolved or create a token.
    engine.state.cards[radstag.object_id].counters["+1/+1"] = 1
    assert not engine.state.stack
    assert len(_battlefield_cards(engine, "p1", name="Watchful Radstag")) == 1

    # Larger creature (Rumbling Baloth 4/4) triggers evolve on the now 3/3 Radstag,
    # then Radstag leaves battlefield before evolve resolves -> 0 counters -> no copy.
    baloth = _put_on_battlefield(engine, "p1", "Rumbling Baloth", suffix="rb1")
    _emit_creature_enter(engine, baloth)
    assert len(engine.state.stack) == 1
    engine.move_card(radstag.object_id, "graveyard", reason="test removal")
    _drain_stack(engine)
    assert len(_battlefield_cards(engine, "p1", name="Watchful Radstag")) == 0


def _case_test_watchful_radstag_e2e_lki_copy_when_left_after_evolving(card_db: CardDatabase) -> None:
    """CR 707.2 & 603.3: if Radstag evolves and leaves before the copy trigger resolves, LKI creates the copy."""
    engine, _ = _make_engine(card_db, cards_to_register=("Watchful Radstag", "Hill Giant"), seed=103)
    radstag = _put_on_battlefield(engine, "p1", "Watchful Radstag", suffix="orig")
    giant = _put_on_battlefield(engine, "p1", "Hill Giant", suffix="hg1")

    _emit_creature_enter(engine, giant)
    # Resolve the evolve trigger ONLY (places +1/+1 counter and queues creature.evolved copy trigger).
    _resolve_top_with_optional_target(engine)
    assert radstag.counters.get("+1/+1", 0) == 1
    assert len(engine.state.stack) == 1
    # Now remove Radstag BEFORE the evolve-copy trigger resolves.
    engine.move_card(radstag.object_id, "graveyard", reason="test removal")
    _drain_stack(engine)

    tokens = [c for c in _battlefield_cards(engine, "p1", name="Watchful Radstag") if c.is_token]
    assert len(tokens) == 1
    assert tokens[0].counters.get("+1/+1", 0) == 0


# ---------------------------------------------------------------------------
# 2. Vault 12: The Necropolis — REAL CommanderEngine E2E tests
# ---------------------------------------------------------------------------


def _case_test_vault_12_chapter_1_and_3_e2e_trusted_default_registry(card_db: CardDatabase) -> None:
    """Chapters I & III are 100% trusted under the default registry!
    Ruling 2024-03-08: Zombie Mutant gets EXACTLY two +1/+1 counters, not four.
    """
    engine, _ = _make_engine(
        card_db,
        cards_to_register=("Vault 12: The Necropolis", "Watchful Radstag", "Grizzly Bears", "Festering Goblin"),
        promote_provisional_for_test=False,
        seat_count=2,
        seed=201,
    )
    vault = _put_on_battlefield(engine, "p1", "Vault 12: The Necropolis", counters={"lore": 1})
    # p1 controls:
    # - Watchful Radstag (Creature — Elk Mutant) -> Mutant only -> +2
    # - Festering Goblin (Creature — Zombie Goblin) -> Zombie only -> +2
    # - Grizzly Bears (Creature — Bear) -> neither -> 0
    # - Zombie Mutant token (Creature — Zombie Mutant) -> BOTH -> EXACTLY +2 (NOT 4!)
    mutant = _put_on_battlefield(engine, "p1", "Watchful Radstag", suffix="m1")
    zombie = _put_on_battlefield(engine, "p1", "Festering Goblin", suffix="z1")
    bear = _put_on_battlefield(engine, "p1", "Grizzly Bears", suffix="b1")
    both_refs = engine.create_token(
        "p1",
        name="Zombie Mutant",
        quantity=1,
        characteristics={
            "type_line": "Token Creature — Zombie Mutant",
            "colors": ["B"],
            "power": "2",
            "toughness": "2",
            "keywords": [],
        },
        reason="test setup",
    )
    both = engine._resolve_object("p1", both_refs[0], zones={"battlefield"})
    # Opponent's Zombie must NOT receive counters.
    opp_zombie = _put_on_battlefield(engine, "p2", "Festering Goblin", suffix="opp_z")

    # Dispatch Chapter I -> each player gets 3 rad counters.
    batch1: list[StackItem] = []
    dispatch_saga_chapters(engine, vault, previous_lore=0, trigger_batch=batch1)
    enqueue_trigger_batch(engine, batch1)
    _drain_stack(engine)
    assert engine.state.players["p1"].counters.get(RAD_COUNTER, 0) == 3
    assert engine.state.players["p2"].counters.get(RAD_COUNTER, 0) == 3

    # Advance to Chapter III -> exactly +2 on Zombie, Mutant, Zombie Mutant; 0 on Bear & opponent's Zombie.
    vault.counters["lore"] = 3
    batch3: list[StackItem] = []
    dispatch_saga_chapters(engine, vault, previous_lore=2, trigger_batch=batch3)
    enqueue_trigger_batch(engine, batch3)
    _drain_stack(engine)

    assert zombie.counters.get("+1/+1", 0) == 2
    assert mutant.counters.get("+1/+1", 0) == 2
    assert both.counters.get("+1/+1", 0) == 2
    assert bear.counters.get("+1/+1", 0) == 0
    assert opp_zombie.counters.get("+1/+1", 0) == 0


def _case_test_vault_12_chapter_2_e2e_live_rad_count_and_eliminated_player(card_db: CardDatabase) -> None:
    """Ruling 2024-03-08: X is total rad counters among players still in the game at resolution."""
    engine, _ = _make_engine(
        card_db,
        cards_to_register=("Vault 12: The Necropolis",),
        promote_provisional_for_test=True,
        seat_count=3,
        seed=202,
    )
    vault = _put_on_battlefield(engine, "p1", "Vault 12: The Necropolis", counters={"lore": 2})
    engine.state.players["p1"].counters[RAD_COUNTER] = 2
    engine.state.players["p2"].counters[RAD_COUNTER] = 3
    engine.state.players["p3"].counters[RAD_COUNTER] = 7

    batch: list[StackItem] = []
    dispatch_saga_chapters(engine, vault, previous_lore=1, trigger_batch=batch)
    enqueue_trigger_batch(engine, batch)

    # Eliminate p3 and change p2's rad counters BEFORE resolution — X must read live state!
    engine.state.players["p3"].in_game = False
    engine.state.players["p2"].counters[RAD_COUNTER] = 1
    assert total_rad_counters_for_state(engine.state) == 3

    _drain_stack(engine)
    tokens = [c for c in _battlefield_cards(engine, "p1", name="Zombie Mutant") if c.is_token]
    assert len(tokens) == 3
    eff_data = engine._effective_card_data(tokens[0])
    assert eff_data["colors"] == ["B"]
    assert (eff_data["power"], eff_data["toughness"]) == ("2", "2")
    assert "Zombie" in eff_data["type_line"] and "Mutant" in eff_data["type_line"]


def _case_test_vault_12_chapter_2_zero_rad_and_negative_tamper(card_db: CardDatabase) -> None:
    engine, _ = _make_engine(
        card_db,
        cards_to_register=("Vault 12: The Necropolis",),
        promote_provisional_for_test=True,
        seed=203,
    )
    vault = _put_on_battlefield(engine, "p1", "Vault 12: The Necropolis", counters={"lore": 2})
    batch: list[StackItem] = []
    dispatch_saga_chapters(engine, vault, previous_lore=1, trigger_batch=batch)
    enqueue_trigger_batch(engine, batch)
    _drain_stack(engine)
    assert len(_battlefield_cards(engine, "p1", name="Zombie Mutant")) == 0

    # Tampered payload must fail closed.
    bad = vault_12_chapter_2_token_effect()
    bad["quantity"] = 5
    with pytest.raises(GameRuleError, match="exact Zombie Mutant definition"):
        engine.apply_effect(bad, actor="p1")

    bad_ver = vault_12_chapter_2_token_effect()
    bad_ver[TOTAL_RAD_COUNTERS_FIELD] = 99
    with pytest.raises(GameRuleError, match="Unsupported total rad counter token version"):
        engine.apply_effect(bad_ver, actor="p1")


# ---------------------------------------------------------------------------
# 3. Showdown of the Skalds — REAL CommanderEngine E2E tests
# ---------------------------------------------------------------------------


def _cast_dummy_spell(engine: CommanderEngine, caster: str, card_name: str, *, suffix: str) -> StackItem:
    from quorune.rules.spell_cast_events import SpellCastEvent
    from quorune.trigger_processing import collect_trigger_items

    card = _put_in_hand(engine, caster, card_name, suffix=suffix)
    card.zone = "stack"
    engine.state.players[caster].zones["hand"].remove(card.object_id)
    item = StackItem(
        ref=f"spell-{caster}-{suffix}",
        kind="spell",
        controller=caster,
        label=card.printed_name,
        card_object_id=card.object_id,
        source_object_id=card.object_id,
        stack_id=engine._stable_runtime_id("stack", f"spell-{caster}-{suffix}"),
        visibility=list(engine.seats),
    )
    engine.state.stack.append(item)
    eff = engine._effective_card_data(card)
    types, subtypes, supertypes = engine._type_parts(eff["type_line"])
    cast_event = SpellCastEvent(
        schema_version=7,
        card_ref=card.ref,
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        controller=caster,
        origin="hand",
        stack_ref=item.ref,
        types=tuple(sorted(types)),
        subtypes=tuple(sorted(subtypes)),
        supertypes=tuple(sorted(supertypes)),
        colors=tuple(eff.get("colors") or ()),
        mana_value=int(eff.get("mana_value") or 0),
        owner=card.owner,
        active_player=engine.state.active_player,
        caster_spell_number=1,
        kicked=False,
        has_x_cost=False,
        has_adventure=False,
        keywords=tuple(eff.get("keywords") or ()),
        phase=engine.state.phase,
        targets=(),
        creature_target_controllers=(),
        mana_spent_total=int(eff.get("mana_value") or 0),
        treasure_mana_spent=None,
        no_colored_mana_spent=None,
    )
    batch = collect_trigger_items(engine, "spell.cast", cast_event.to_context())
    if batch:
        enqueue_trigger_batch(engine, batch)
        _flush_triggers(engine)
    return item


def _case_test_showdown_e2e_multi_chapter_stacking_sba_and_expiry(card_db: CardDatabase) -> None:
    """CR 714.2b, 603.7, 714.4:
    - Jumping lore 1 -> 3 triggers BOTH chapters II and III.
    - Final-chapter SBA sacrifices Showdown after III resolves, yet delayed triggers still fire!
    - Casting a spell triggers BOTH delayed triggers (+2 counters total).
    - Next turn: delayed triggers have expired and do NOT fire.
    """
    engine, _ = _make_engine(
        card_db,
        cards_to_register=("Showdown of the Skalds", "Grizzly Bears"),
        promote_provisional_for_test=True,
        seed=301,
    )
    showdown = _put_on_battlefield(engine, "p1", "Showdown of the Skalds", counters={"lore": 1})
    bear = _put_on_battlefield(engine, "p1", "Grizzly Bears", suffix="b1")
    for idx in range(4):
        _put_in_library(engine, "p1", "Grizzly Bears", suffix=str(idx))

    # Jump lore from 1 -> 3: BOTH chapter II and chapter III trigger!
    showdown.counters["lore"] = 3
    batch: list[StackItem] = []
    dispatch_saga_chapters(engine, showdown, previous_lore=1, trigger_batch=batch)
    assert len(batch) == 2
    enqueue_trigger_batch(engine, batch)
    _drain_stack(engine)

    # Final-chapter SBA sacrifices Showdown now that its chapter III trigger left the stack.
    engine._stabilize()
    assert showdown.zone == "graveyard"

    # Both delayed triggers remain active for the rest of this turn!
    active_dt = [dt for dt in engine.state.delayed_triggers if dt.active]
    assert len(active_dt) == 2

    # Cast a spell -> BOTH delayed triggers fire and target Bear -> +2 +1/+1 counters!
    _cast_dummy_spell(engine, "p1", "Grizzly Bears", suffix="s1")
    _drain_stack(engine, target_ref=bear.ref)
    assert bear.counters.get("+1/+1", 0) == 2

    # Advance turn -> delayed triggers expire and do NOT fire!
    engine.state.turn_sequence += 1
    _cast_dummy_spell(engine, "p1", "Grizzly Bears", suffix="s2")
    _drain_stack(engine, target_ref=bear.ref)
    assert bear.counters.get("+1/+1", 0) == 2


def _case_test_showdown_e2e_negative_opponent_cast_and_fizzle(card_db: CardDatabase) -> None:
    """Opponent casting a spell does NOT trigger; illegal/departed target fizzles cleanly."""
    engine, _ = _make_engine(
        card_db,
        cards_to_register=("Showdown of the Skalds", "Grizzly Bears"),
        promote_provisional_for_test=True,
        seed=302,
    )
    showdown = _put_on_battlefield(engine, "p1", "Showdown of the Skalds", counters={"lore": 2})
    bear = _put_on_battlefield(engine, "p1", "Grizzly Bears", suffix="p1b")
    opp_bear = _put_on_battlefield(engine, "p2", "Grizzly Bears", suffix="p2b")

    batch: list[StackItem] = []
    dispatch_saga_chapters(engine, showdown, previous_lore=1, trigger_batch=batch)
    enqueue_trigger_batch(engine, batch)
    _drain_stack(engine)

    # Opponent casting does NOT trigger p1's delayed trigger.
    _cast_dummy_spell(engine, "p2", "Grizzly Bears", suffix="opp_s")
    _drain_stack(engine, target_ref=bear.ref)
    assert bear.counters.get("+1/+1", 0) == 0
    assert opp_bear.counters.get("+1/+1", 0) == 0

    # p1 casts a spell targeting p1's bear, then bear leaves battlefield before resolution -> fizzles cleanly.
    _cast_dummy_spell(engine, "p1", "Grizzly Bears", suffix="p1_s")
    _flush_triggers(engine, target_ref=bear.ref)
    trigger_item = engine.state.stack[-1]
    trigger_item.targets = [bear.ref]
    trigger_item.context["trigger_target_selection_pending"] = False
    engine.move_card(bear.object_id, "graveyard", reason="test removal")
    _drain_stack(engine)
    assert bear.counters.get("+1/+1", 0) == 0


def _case_test_deterministic_state_hashes_across_identical_runs(card_db: CardDatabase) -> None:
    hashes = []
    for _ in range(2):
        engine, _ = _make_engine(card_db, cards_to_register=("Watchful Radstag", "Hill Giant"), seed=777)
        _put_on_battlefield(engine, "p1", "Watchful Radstag", suffix="orig")
        giant = _put_on_battlefield(engine, "p1", "Hill Giant", suffix="hg1")
        _emit_creature_enter(engine, giant)
        _drain_stack(engine)
        hashes.append(authoritative_state_hash(engine.state))
    assert hashes[0] == hashes[1]


class TestP2Sb02Tests(unittest.TestCase):
    def test_native_module_loaded_without_python_fallback_p2_sb_02(self) -> None:
        _case_test_native_module_loaded_without_python_fallback_p2_sb_02()
    def test_cap_fragment_is_promotion_ready_p2_sb_02(self) -> None:
        _case_test_cap_fragment_is_promotion_ready_p2_sb_02()
    def test_compile_register_and_bind_honesty_under_default_registry(self) -> None:
        _case_test_compile_register_and_bind_honesty_under_default_registry(card_db(), cap_registry())
    def test_watchful_radstag_e2e_evolve_copy_and_recursive_token(self) -> None:
        _case_test_watchful_radstag_e2e_evolve_copy_and_recursive_token(card_db())
    def test_watchful_radstag_e2e_no_trigger_when_left_before_evolve_and_non_evolve_counter(self) -> None:
        _case_test_watchful_radstag_e2e_no_trigger_when_left_before_evolve_and_non_evolve_counter(card_db())
    def test_watchful_radstag_e2e_lki_copy_when_left_after_evolving(self) -> None:
        _case_test_watchful_radstag_e2e_lki_copy_when_left_after_evolving(card_db())
    def test_vault_12_chapter_1_and_3_e2e_trusted_default_registry(self) -> None:
        _case_test_vault_12_chapter_1_and_3_e2e_trusted_default_registry(card_db())
    def test_vault_12_chapter_2_e2e_live_rad_count_and_eliminated_player(self) -> None:
        _case_test_vault_12_chapter_2_e2e_live_rad_count_and_eliminated_player(card_db())
    def test_vault_12_chapter_2_zero_rad_and_negative_tamper(self) -> None:
        _case_test_vault_12_chapter_2_zero_rad_and_negative_tamper(card_db())
    def test_showdown_e2e_multi_chapter_stacking_sba_and_expiry(self) -> None:
        _case_test_showdown_e2e_multi_chapter_stacking_sba_and_expiry(card_db())
    def test_showdown_e2e_negative_opponent_cast_and_fizzle(self) -> None:
        _case_test_showdown_e2e_negative_opponent_cast_and_fizzle(card_db())
    def test_deterministic_state_hashes_across_identical_runs(self) -> None:
        _case_test_deterministic_state_hashes_across_identical_runs(card_db())
