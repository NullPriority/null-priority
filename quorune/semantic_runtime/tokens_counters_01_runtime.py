"""Consolidated P2 Stage B runtime module: tokens_counters_01_runtime.

Bundles: p2_b2_17_runtime, p2_b4_04_runtime
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import random
from typing import Any, Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .semantic_runtime_helpers_02 import shared_is_targetable_by_3d89c6d0 as _is_targetable_by
from .semantic_runtime_helpers_01 import shared_source_ids_from_item_272b61e2 as _source_ids_from_item
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_card_type_line_80ceb73c as _card_type_line
from .semantic_runtime_helpers_01 import shared_emit_event_6db84374 as _emit_event


# === p2_b2_17_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

CURSE_OF_FENRIC_NAME = "The Curse of Fenric"
CURSE_OF_FENRIC_ORACLE_ID = "ef7fce1b-0d95-4f92-a8ad-09d9756fa0e4"
CURSE_OF_FENRIC_CH1_TEMPLATE_ID = "p2-b2-17-curse-of-fenric-ch1-v1"
CURSE_OF_FENRIC_CH2_TEMPLATE_ID = "p2-b2-17-curse-of-fenric-ch2-v1"
CURSE_OF_FENRIC_CH3_TEMPLATE_ID = "p2-b2-17-curse-of-fenric-ch3-v1"
CURSE_OF_FENRIC_CH1_CAPABILITY = "saga.curse_of_fenric.ch1_destroy_up_to_one_each_player_mutant_tokens"
CURSE_OF_FENRIC_CH2_CAPABILITY = "saga.curse_of_fenric.ch2_transform_target_to_fenric_horror"
CURSE_OF_FENRIC_CH3_CAPABILITY = "saga.curse_of_fenric.ch3_mutant_fights_other_fenric"
CURSE_OF_FENRIC_CH1_OP = "p2_b2_17_curse_of_fenric_ch1"
CURSE_OF_FENRIC_CH2_OP = "p2_b2_17_curse_of_fenric_ch2"
CURSE_OF_FENRIC_CH3_OP = "p2_b2_17_curse_of_fenric_ch3"
CURSE_OF_FENRIC_CH1_HANDLER_ID = "choice.p2_b2_17.curse-of-fenric-ch1.v1"
CURSE_OF_FENRIC_CH2_HANDLER_ID = "choice.p2_b2_17.curse-of-fenric-ch2.v1"
CURSE_OF_FENRIC_CH3_HANDLER_ID = "choice.p2_b2_17.curse-of-fenric-ch3.v1"
CURSE_OF_FENRIC_CH1_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)
CURSE_OF_FENRIC_CH2_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "trigger.placement.apnap",
)
CURSE_OF_FENRIC_CH3_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "trigger.placement.apnap",
)

DAY_OF_DOCTOR_NAME = "The Day of the Doctor"
DAY_OF_DOCTOR_ORACLE_ID = "c2ee17b2-6119-4ade-b806-1add64513c3a"
DAY_OF_DOCTOR_CH123_TEMPLATE_ID = "p2-b2-17-day-of-the-doctor-ch123-v1"
DAY_OF_DOCTOR_CH4_TEMPLATE_ID = "p2-b2-17-day-of-the-doctor-ch4-v1"
DAY_OF_DOCTOR_CH123_CAPABILITY = "saga.day_of_the_doctor.ch123_exile_until_legendary_play_while_present"
DAY_OF_DOCTOR_CH4_CAPABILITY = "saga.day_of_the_doctor.ch4_choose_doctors_exile_others_deal_13"
DAY_OF_DOCTOR_CH123_OP = "p2_b2_17_day_of_doctor_ch123"
DAY_OF_DOCTOR_CH4_OP = "p2_b2_17_day_of_doctor_ch4"
DAY_OF_DOCTOR_CH123_HANDLER_ID = "p2.b2_17.day-of-the-doctor-ch123.v1"
DAY_OF_DOCTOR_CH4_HANDLER_ID = "choice.p2_b2_17.day-of-the-doctor-ch4.v1"
DAY_OF_DOCTOR_CH123_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "trigger.placement.apnap",
)
DAY_OF_DOCTOR_CH4_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "trigger.placement.apnap",
)
DAY_OF_DOCTOR_SOURCE_OID_FIELD = "day_of_doctor_source_object_id"
DAY_OF_DOCTOR_SOURCE_LID_FIELD = "day_of_doctor_source_logical_object_id"
DAY_OF_DOCTOR_EXILED_LID_FIELD = "day_of_doctor_exiled_logical_object_id"
DAY_OF_DOCTOR_PLAY_DURATION = "while_day_of_doctor_on_battlefield"

FIFTH_DOCTOR_NAME = "The Fifth Doctor"
FIFTH_DOCTOR_ORACLE_ID = "992ddd9f-e0db-4383-909c-6dacca41d188"
FIFTH_DOCTOR_TEMPLATE_ID = "p2-b2-17-fifth-doctor-end-step-v1"
FIFTH_DOCTOR_CAPABILITY = "trigger.end_step.fifth_doctor_counter_and_untap_idle_creatures"
FIFTH_DOCTOR_OP = "p2_b2_17_fifth_doctor_end_step"
FIFTH_DOCTOR_HANDLER_ID = "p2.b2_17.fifth-doctor-end-step.v1"
FIFTH_DOCTOR_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

P2_B2_17_OPS = frozenset({
    CURSE_OF_FENRIC_CH1_OP,
    CURSE_OF_FENRIC_CH2_OP,
    CURSE_OF_FENRIC_CH3_OP,
    DAY_OF_DOCTOR_CH123_OP,
    DAY_OF_DOCTOR_CH4_OP,
    FIFTH_DOCTOR_OP,
})

P2_B2_17_CAPABILITIES: tuple[str, ...] = (
    CURSE_OF_FENRIC_CH1_CAPABILITY,
    CURSE_OF_FENRIC_CH2_CAPABILITY,
    CURSE_OF_FENRIC_CH3_CAPABILITY,
    DAY_OF_DOCTOR_CH123_CAPABILITY,
    DAY_OF_DOCTOR_CH4_CAPABILITY,
    FIFTH_DOCTOR_CAPABILITY,
)

P2_B2_17_ORACLE_IDS: dict[str, str] = {
    CURSE_OF_FENRIC_NAME: CURSE_OF_FENRIC_ORACLE_ID,
    DAY_OF_DOCTOR_NAME: DAY_OF_DOCTOR_ORACLE_ID,
    FIFTH_DOCTOR_NAME: FIFTH_DOCTOR_ORACLE_ID,
}

_MUTANT_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Mutant",
    "colors": ["G"],
    "power": "3",
    "toughness": "3",
    "keywords": ["Deathtouch"],
}

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _require_resolving_stack_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack trigger")
    return item




def _effective_name(host: Any, card: Any) -> str:
    data = host._effective_card_data(card)
    return str(data.get("name") or card.printed_name or "")


def _is_legendary_card(host: Any, card: Any) -> bool:
    type_line = ""
    card_db = getattr(host, "card_db", None)
    if card_db is not None and getattr(card, "oracle_id", None):
        rec = card_db.by_oracle_id(card.oracle_id)
        if rec is not None:
            type_line = str(getattr(rec, "type_line", "") or "")
    if not type_line:
        type_line = str(host._effective_card_data(card).get("type_line") or "")
    _, _, supertypes = host._type_parts(type_line)
    return "legendary" in supertypes


def _active_seat_order(host: Any, starting_seat: str) -> list[str]:
    active = list(host.active_seats)
    if starting_seat in active:
        idx = active.index(starting_seat)
        return active[idx:] + active[:idx]
    return active


def _game_seed(sink: Any) -> int:
    seed = getattr(sink.state, "rng_seed", None)
    if seed is None:
        seed = getattr(sink.state, "seed", None)
    if seed is None:
        cfg = getattr(sink, "config", None) or getattr(sink.state, "config", None)
        seed = getattr(cfg, "seed", 0)
    return int(seed) if seed is not None else 0




# ---------------------------------------------------------------------------
# Multi-chapter registration helper for The Day of the Doctor (I, II, III)
# ---------------------------------------------------------------------------


def ensure_day_of_the_doctor_chapter_programs(semantics: Any) -> tuple[str, ...]:
    """Idempotently ensure chapters II and III exist for The Day of the Doctor.

    ``compile_oracle_card`` emits one node for ``I, II, III — ...``; the wire
    spec pins it to ``saga.chapter.1``. Cloning that trusted program under
    ``saga.chapter.2`` and ``saga.chapter.3`` allows ``saga_progression.py``
    to dispatch all three chapters natively.
    """
    ch1_programs = [
        p
        for p in semantics.programs_for_oracle(DAY_OF_DOCTOR_ORACLE_ID)
        if p.event == "saga.chapter.1"
    ]
    if not ch1_programs:
        return ()
    base = ch1_programs[0]
    registered: list[str] = [base.key]
    existing_events = {p.event for p in semantics.programs_for_oracle(DAY_OF_DOCTOR_ORACLE_ID)}
    for ch in (2, 3):
        ev = f"saga.chapter.{ch}"
        if ev in existing_events:
            continue
        cloned_key = f"{base.key}:ch{ch}"
        if semantics.get(cloned_key) is None:
            cloned = replace(
                base,
                key=cloned_key,
                ability_id=f"{base.ability_id}:ch{ch}",
                event=ev,
                provenance={**dict(base.provenance or {}), "expanded_chapter": ch},
            )
            semantics.put(cloned)
        registered.append(cloned_key)
    return tuple(registered)


def day_of_the_doctor_play_permission_is_current(
    state: Any,
    seat: str,
    card: Any,
    permission: Mapping[str, Any],
) -> bool | None:
    """Validate The Day of the Doctor's source-presence exile play permission.

    Returns ``None`` if ``permission`` is not a Day of the Doctor grant.
    """
    if permission.get("duration") != DAY_OF_DOCTOR_PLAY_DURATION:
        return None
    if str(permission.get("player") or "") != seat:
        return False
    if card.zone != "exile" or card.face_down:
        return False
    if permission.get(DAY_OF_DOCTOR_EXILED_LID_FIELD) != card.logical_object_id:
        return False
    src_oid = permission.get(DAY_OF_DOCTOR_SOURCE_OID_FIELD)
    src_lid = permission.get(DAY_OF_DOCTOR_SOURCE_LID_FIELD)
    if type(src_oid) is not str or not src_oid or type(src_lid) is not str or not src_lid:
        return False
    src = state.cards.get(src_oid)
    return (
        src is not None
        and src.zone == "battlefield"
        and not src.phased_out
        and src.logical_object_id == src_lid
    )


# ---------------------------------------------------------------------------
# Stack-resolution binder (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_17_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_17_OPS:
        return None
    # Continuation effects emitted by prepend_effects already carry snapshotted state.
    if "_current_seat" in raw_effect or "_step" in raw_effect:
        return dict(raw_effect)
    actor = item.controller
    src_oid, src_lid = _source_ids_from_item(host, item)

    if op == CURSE_OF_FENRIC_CH1_OP:
        seat_order = _active_seat_order(host, actor)
        seat_candidates: dict[str, dict[str, str]] = {}
        for seat in seat_order:
            cands: dict[str, str] = {}
            for card in host.state.cards.values():
                if card.zone != "battlefield" or card.phased_out or card.controller != seat:
                    continue
                types, _, _ = host._effective_type_parts(card)
                if "creature" in types and _is_targetable_by(host, card, actor):
                    cands[card.ref] = card.logical_object_id
            seat_candidates[seat] = cands
        return {
            **dict(raw_effect),
            "player": actor,
            "_seat_order": seat_order,
            "_seat_candidates": seat_candidates,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }

    if op == CURSE_OF_FENRIC_CH2_OP:
        candidates: dict[str, str] = {}
        for card in host.state.cards.values():
            if card.zone != "battlefield" or card.phased_out or card.is_token:
                continue
            types, _, _ = host._effective_type_parts(card)
            if "creature" in types and _is_targetable_by(host, card, actor):
                candidates[card.ref] = card.logical_object_id
        return {
            **dict(raw_effect),
            "player": actor,
            "_candidates": candidates,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }

    if op == CURSE_OF_FENRIC_CH3_OP:
        mutants: dict[str, str] = {}
        fenrics: dict[str, str] = {}
        for card in host.state.cards.values():
            if card.zone != "battlefield" or card.phased_out:
                continue
            types, subtypes, _ = host._effective_type_parts(card)
            if "creature" not in types or not _is_targetable_by(host, card, actor):
                continue
            if "mutant" in subtypes:
                mutants[card.ref] = card.logical_object_id
            if _effective_name(host, card).casefold() == "fenric":
                fenrics[card.ref] = card.logical_object_id
        return {
            **dict(raw_effect),
            "player": actor,
            "_mutant_candidates": mutants,
            "_fenric_candidates": fenrics,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }

    if op == DAY_OF_DOCTOR_CH123_OP:
        return {
            **dict(raw_effect),
            "player": actor,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }

    if op == DAY_OF_DOCTOR_CH4_OP:
        # "Choose up to three Doctors." does NOT target — hexproof/shroud do not block it.
        doctors: dict[str, str] = {}
        for card in host.state.cards.values():
            if card.zone != "battlefield" or card.phased_out:
                continue
            types, subtypes, _ = host._effective_type_parts(card)
            if "creature" in types and "doctor" in subtypes:
                doctors[card.ref] = card.logical_object_id
        return {
            **dict(raw_effect),
            "player": actor,
            "_doctor_candidates": doctors,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }

    if op == FIFTH_DOCTOR_OP:
        return {
            **dict(raw_effect),
            "player": actor,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }

    return None


# ---------------------------------------------------------------------------
# 1. The Curse of Fenric — Chapter I / II / III intents & executors
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CurseOfFenricCh1Intent:
    actor: str
    stack_ref: str
    # Sequence of (seat, card_ref, expected_logical_object_id)
    targets: tuple[tuple[str, str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor or type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Curse of Fenric ch1 intent requires nonempty identities")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Curse of Fenric ch1 intent requires nonempty reason")


def execute_curse_of_fenric_ch1_intent(sink: Any, intent: CurseOfFenricCh1Intent) -> dict[str, Any]:
    """Destroy up to one target creature per player; create 3/3 Mutant w/ deathtouch for each destroyed."""
    from ..destruction import destroy_permanent_refs
    from ..token_creation import create_tokens

    _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, CURSE_OF_FENRIC_NAME)

    legal_cards: list[tuple[Any, str]] = []
    seen_oids: set[str] = set()
    for seat, ref, expected_lid in intent.targets:
        card = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.logical_object_id != expected_lid
            or card.controller != seat
            or card.object_id in seen_oids
        ):
            continue
        types, _, _ = sink._effective_type_parts(card)
        if "creature" not in types or not _is_targetable_by(sink, card, intent.actor):
            continue
        seen_oids.add(card.object_id)
        legal_cards.append((card, card.controller))

    if not legal_cards:
        return {"destroyed_refs": (), "tokens_by_player": {}}

    oid_to_controller = {card.object_id: ctrl for card, ctrl in legal_cards}
    oid_to_ref = {card.object_id: card.ref for card, _ in legal_cards}
    result = destroy_permanent_refs(
        sink,
        tuple(card.ref for card, _ in legal_cards),
        actor=intent.actor,
        reason=intent.reason,
    )
    destroyed_ids = tuple(result.destroyed_object_ids)
    tokens_by_player: dict[str, list[str]] = {}
    for oid in destroyed_ids:
        ctrl = oid_to_controller.get(oid)
        if ctrl is None or ctrl not in sink.state.players or not sink.state.players[ctrl].in_game:
            continue
        created = create_tokens(
            sink,
            ctrl,
            name="Mutant",
            quantity=1,
            tapped=False,
            characteristics=dict(_MUTANT_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        tokens_by_player.setdefault(ctrl, []).extend(created)

    return {
        "destroyed_refs": tuple(oid_to_ref[oid] for oid in destroyed_ids if oid in oid_to_ref),
        "tokens_by_player": {seat: tuple(refs) for seat, refs in tokens_by_player.items()},
    }


@dataclass(frozen=True, slots=True)
class CurseOfFenricCh2Intent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.target_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Curse of Fenric ch2 intent requires nonempty identities")


def execute_curse_of_fenric_ch2_intent(sink: Any, intent: CurseOfFenricCh2Intent) -> str | None:
    """Make target nontoken creature a 6/6 legendary Horror creature named Fenric with no abilities."""
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

    item = _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, CURSE_OF_FENRIC_NAME)

    card = next((c for c in sink.state.cards.values() if c.ref == intent.target_ref), None)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.is_token
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    types, _, _ = sink._effective_type_parts(card)
    if "creature" not in types or not _is_targetable_by(sink, card, intent.actor):
        return None

    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=intent.source_object_id or None,
        logical_object_id=intent.source_logical_object_id or None,
    )
    # Layer 3: Name -> "Fenric"
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=(card,),
        layer=Layer.TEXT,
        sublayer="3",
        operations=(ContinuousOperation("set_name", "Fenric"),),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    # Layer 4: Type -> Legendary Creature — Horror (CR 205.1b)
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=(card,),
        layer=Layer.TYPE,
        sublayer="4",
        operations=(
            ContinuousOperation("add_types", ("Legendary",), field="supertypes"),
            ContinuousOperation("set_types", ("Creature",), field="card_types"),
            ContinuousOperation("set_types", ("Horror",), field="subtypes"),
        ),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    # Layer 6: Remove all abilities
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=(card,),
        layer=Layer.ABILITY,
        sublayer="6",
        operations=(ContinuousOperation("remove_all_abilities"),),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    # Layer 7b: Base power/toughness 6/6
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=(card,),
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7b",
        operations=(ContinuousOperation("set_power_toughness", (6, 6)),),
        duration=ContinuousEffectDuration.ZONE_OBJECT,
    )
    sink._log(
        intent.actor,
        "effect.fenric_transform",
        f"{card.printed_name} became a 6/6 legendary Horror creature named Fenric and lost all abilities.",
        {"object": card.ref, "name": "Fenric", "reason": intent.reason},
        importance=2,
        changed_objects=[card.object_id],
    )
    return card.ref


@dataclass(frozen=True, slots=True)
class CurseOfFenricCh3Intent:
    actor: str
    stack_ref: str
    mutant_ref: str
    mutant_logical_object_id: str
    fenric_ref: str
    fenric_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.mutant_ref,
                self.mutant_logical_object_id,
                self.fenric_ref,
                self.fenric_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Curse of Fenric ch3 intent requires nonempty identities")


def execute_curse_of_fenric_ch3_intent(sink: Any, intent: CurseOfFenricCh3Intent) -> dict[str, Any]:
    """Target Mutant fights another target creature named Fenric (CR 701.12)."""
    from ..damage import damage_proposal, resolve_damage_batch

    _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, CURSE_OF_FENRIC_NAME)

    mutant = next((c for c in sink.state.cards.values() if c.ref == intent.mutant_ref), None)
    fenric = next((c for c in sink.state.cards.values() if c.ref == intent.fenric_ref), None)

    def _valid_mutant(c: Any) -> bool:
        if (
            c is None
            or c.zone != "battlefield"
            or c.phased_out
            or c.logical_object_id != intent.mutant_logical_object_id
            or not _is_targetable_by(sink, c, intent.actor)
        ):
            return False
        types, subtypes, _ = sink._effective_type_parts(c)
        return "creature" in types and "mutant" in subtypes

    def _valid_fenric(c: Any) -> bool:
        if (
            c is None
            or c.zone != "battlefield"
            or c.phased_out
            or c.logical_object_id != intent.fenric_logical_object_id
            or not _is_targetable_by(sink, c, intent.actor)
        ):
            return False
        types, _, _ = sink._effective_type_parts(c)
        return "creature" in types and _effective_name(sink, c).casefold() == "fenric"

    # CR 701.12b: If either creature is illegal or not on battlefield as a creature, neither fights.
    if (
        not _valid_mutant(mutant)
        or not _valid_fenric(fenric)
        or mutant.object_id == fenric.object_id
    ):
        return {"fought": False, "mutant_damage": 0, "fenric_damage": 0}

    mutant_power = max(0, int(sink._numeric_stat(mutant.object_id, "power")))
    fenric_power = max(0, int(sink._numeric_stat(fenric.object_id, "power")))

    proposals = []
    seq = sink.state.event_sequence + 1
    if mutant_power > 0:
        proposals.append(
            damage_proposal(
                sink,
                proposal_id=f"damage.fenric_fight:{sink.state.revision}:{seq}:0",
                actor=intent.actor,
                source_ref=mutant.ref,
                target=fenric.ref,
                amount=mutant_power,
                combat=False,
                reason=intent.reason,
            )
        )
    if fenric_power > 0:
        proposals.append(
            damage_proposal(
                sink,
                proposal_id=f"damage.fenric_fight:{sink.state.revision}:{seq}:1",
                actor=intent.actor,
                source_ref=fenric.ref,
                target=mutant.ref,
                amount=fenric_power,
                combat=False,
                reason=intent.reason,
            )
        )
    if proposals:
        resolve_damage_batch(sink, tuple(proposals))
    return {"fought": True, "mutant_damage": mutant_power, "fenric_damage": fenric_power}


# ---------------------------------------------------------------------------
# 2. The Day of the Doctor — Chapters I/II/III handler + Chapter IV intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DayOfTheDoctorCh123Intent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("The Day of the Doctor ch123 intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class DayOfTheDoctorCh123Handler:
    operation: str = DAY_OF_DOCTOR_CH123_OP
    handler_id: str = DAY_OF_DOCTOR_CH123_HANDLER_ID
    schema_version: int = 1
    family: str = "exile.impulse"
    rule_references: tuple[str, ...] = ("406.3", "610.3", "714.2")
    capability_dependencies: tuple[str, ...] = DAY_OF_DOCTOR_CH123_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Day of the Doctor ch123 requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        src_oid = str(effect.get("_source_object_id") or context.source.object_id or "")
        src_lid = str(effect.get("_source_logical_object_id") or context.source.logical_object_id or "")
        intent = DayOfTheDoctorCh123Intent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_day_of_the_doctor_ch123_intent(sink: Any, intent: DayOfTheDoctorCh123Intent) -> dict[str, Any]:
    """Exile from top of library until a legendary card; grant play permission while Saga remains; bottom rest randomly."""
    from ..zone_transitions import ZoneTransitionOwner

    _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, DAY_OF_DOCTOR_NAME)

    if intent.actor not in sink.state.players:
        return {"legendary_ref": None, "bottomed_count": 0}

    library = list(sink.state.players[intent.actor].zones["library"])
    if not library:
        return {"legendary_ref": None, "bottomed_count": 0}

    owner = ZoneTransitionOwner(sink)
    exiled_nonlegendary: list[Any] = []
    legendary_card: Any | None = None

    for oid in reversed(library):
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "library" or card.owner != intent.actor:
            continue
        is_leg = _is_legendary_card(sink, card)
        moved = owner.move_card(
            card.object_id,
            "exile",
            reason=intent.reason,
        )
        if moved is None:
            continue
        if is_leg:
            legendary_card = moved
            break
        exiled_nonlegendary.append(moved)

    legendary_ref: str | None = None
    if legendary_card is not None and legendary_card.zone == "exile" and not legendary_card.face_down:
        legendary_ref = legendary_card.ref
        src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
        if (
            src_card is not None
            and src_card.zone == "battlefield"
            and not src_card.phased_out
            and src_card.logical_object_id == intent.source_logical_object_id
        ):
            permission = {
                "player": intent.actor,
                "zone": "exile",
                "without_mana_cost": False,
                "allow_land": True,
                "allow_spell": True,
                "duration": DAY_OF_DOCTOR_PLAY_DURATION,
                "granted_turn_sequence": sink.state.turn_sequence,
                DAY_OF_DOCTOR_SOURCE_OID_FIELD: intent.source_object_id,
                DAY_OF_DOCTOR_SOURCE_LID_FIELD: intent.source_logical_object_id,
                DAY_OF_DOCTOR_EXILED_LID_FIELD: legendary_card.logical_object_id,
            }
            legendary_card.annotations["temporary_play_permission"] = permission
            sink._log(
                intent.actor,
                "permission.play",
                f"{intent.actor} may play {legendary_card.printed_name} from exile while {DAY_OF_DOCTOR_NAME} remains on the battlefield.",
                {
                    "player": intent.actor,
                    "object": legendary_card.ref,
                    "duration": DAY_OF_DOCTOR_PLAY_DURATION,
                    "source": intent.source_object_id,
                },
                importance=2,
                changed_objects=[legendary_card.object_id],
                changed_players=[intent.actor],
            )

    still_exiled = [
        c
        for c in exiled_nonlegendary
        if c.zone == "exile" and c.owner == intent.actor
    ]
    if still_exiled:
        rng = random.Random(f"p2_b2_17:day_of_doctor:{_game_seed(sink)}:{intent.stack_ref}:{sink.state.event_sequence}")
        rng.shuffle(still_exiled)
        for card in still_exiled:
            owner.move_card(
                card.object_id,
                "library",
                position="bottom",
                reason=intent.reason,
            )

    return {"legendary_ref": legendary_ref, "bottomed_count": len(still_exiled)}


@dataclass(frozen=True, slots=True)
class DayOfTheDoctorCh4Intent:
    actor: str
    stack_ref: str
    chosen_doctors: tuple[tuple[str, str], ...]
    exile_others: bool
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("The Day of the Doctor ch4 intent requires nonempty identities")
        if type(self.exile_others) is not bool:
            raise SemanticNodeError("The Day of the Doctor ch4 exile_others must be bool")
        if len(self.chosen_doctors) > 3:
            raise SemanticNodeError("The Day of the Doctor ch4 allows at most three Doctors")


def _day_of_doctor_damage_source_snapshot(sink: Any, intent: DayOfTheDoctorCh4Intent, item: Any) -> Any | None:
    """Return an LKI DamageSourceSnapshot only if The Day of the Doctor left the battlefield."""
    from ..damage_source import DamageSourceSnapshot

    if intent.source_object_id:
        live = sink.state.cards.get(intent.source_object_id)
        if live is not None and live.zone == "battlefield" and not live.phased_out:
            return None
    lki = item.context.get("source_snapshot") if isinstance(item.context, Mapping) else None
    if isinstance(lki, Mapping):
        try:
            return DamageSourceSnapshot.from_dict(lki)
        except Exception:
            pass
    return None


def execute_day_of_the_doctor_ch4_intent(sink: Any, intent: DayOfTheDoctorCh4Intent) -> dict[str, Any]:
    """Optionally exile all creatures except up to three chosen Doctors; if chosen, deal 13 damage to actor."""
    from ..damage import damage_proposal, resolve_damage_batch
    from ..zone_transitions import ZoneTransitionOwner

    item = _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, DAY_OF_DOCTOR_NAME)

    if not intent.exile_others:
        return {"exiled_refs": (), "damage_dealt": 0}

    chosen_oids: set[str] = set()
    for ref, expected_lid in intent.chosen_doctors:
        card = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if card is None or card.zone != "battlefield" or card.phased_out or card.logical_object_id != expected_lid:
            continue
        types, subtypes, _ = sink._effective_type_parts(card)
        if "creature" in types and "doctor" in subtypes:
            chosen_oids.add(card.object_id)

    to_exile = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.object_id in chosen_oids:
            continue
        types, _, _ = sink._effective_type_parts(card)
        if "creature" in types:
            to_exile.append(card)
    to_exile.sort(key=lambda c: c.ref)

    exiled_refs: tuple[str, ...] = ()
    if to_exile:
        ZoneTransitionOwner(sink).move_cards_simultaneously(
            [(c.object_id, "exile") for c in to_exile],
            reason=intent.reason,
        )
        exiled_refs = tuple(c.ref for c in to_exile)

    # Scryfall/CR: Choosing to exile all other creatures always triggers the 13 damage to you.
    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    src_ref = src_card.ref if src_card is not None else intent.stack_ref
    src_override = _day_of_doctor_damage_source_snapshot(sink, intent, item)
    proposal = damage_proposal(
        sink,
        proposal_id=f"damage.day_of_doctor:{sink.state.revision}:{sink.state.event_sequence + 1}:0",
        actor=intent.actor,
        source_ref=src_ref,
        target=intent.actor,
        amount=13,
        combat=False,
        reason=intent.reason,
        source_override=src_override,
    )
    resolve_damage_batch(sink, (proposal,))
    return {"exiled_refs": exiled_refs, "damage_dealt": 13}


# ---------------------------------------------------------------------------
# 3. The Fifth Doctor — Peaceful Coexistence end-step trigger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FifthDoctorEndStepIntent:
    actor: str
    stack_ref: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("The Fifth Doctor intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class FifthDoctorEndStepHandler:
    operation: str = FIFTH_DOCTOR_OP
    handler_id: str = FIFTH_DOCTOR_HANDLER_ID
    schema_version: int = 1
    family: str = "counter.placement"
    rule_references: tuple[str, ...] = ("122.1a", "513.1", "603.2")
    capability_dependencies: tuple[str, ...] = FIFTH_DOCTOR_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Fifth Doctor end-step trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = str(context.source.card_ref or context.source.stack_ref)
        intent = FifthDoctorEndStepIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _attacked_incarnations_this_turn(state: Any) -> set[str]:
    history = getattr(state, "turn_history", None)
    if history is None or getattr(history, "turn_sequence", None) != state.turn_sequence:
        return set()
    attacked: set[str] = set()
    for fact in getattr(history, "events", ()):
        if getattr(fact, "kind", None) == "creature_attacked":
            inc = getattr(fact, "object_incarnation", None)
            if isinstance(inc, str) and inc:
                attacked.add(inc)
    return attacked


def execute_fifth_doctor_end_step_intent(sink: Any, intent: FifthDoctorEndStepIntent) -> tuple[str, ...]:
    """Put a +1/+1 counter on and untap each creature you control that didn't attack or enter this turn."""
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..tap_state import set_permanent_tapped

    _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, FIFTH_DOCTOR_NAME)

    turn_seq = sink.state.turn_sequence
    attacked = _attacked_incarnations_this_turn(sink.state)

    qualifying = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        types, _, _ = sink._effective_type_parts(card)
        if "creature" not in types:
            continue
        if card.entered_battlefield_turn_sequence == turn_seq:
            continue
        if card.logical_object_id in attacked:
            continue
        qualifying.append(card)
    qualifying.sort(key=lambda c: c.ref)
    if not qualifying:
        return ()

    requests = tuple(
        CounterPlacementRequest(
            subject_kind="permanent",
            subject_id=card.object_id,
            counter_name="+1/+1",
            amount=1,
            placing_player=intent.actor,
            source_ref=intent.source_ref,
        )
        for card in qualifying
    )
    event_ids = tuple(
        f"counter.place:{intent.stack_ref}:{card.ref}:fifth_doctor"
        for card in qualifying
    )
    prepared = prepare_counter_placements(sink, requests, event_ids=event_ids)
    commit_prepared_counter_placements(sink, prepared, reason=intent.reason)

    for card in qualifying:
        if card.zone == "battlefield" and not card.phased_out and card.tapped:
            set_permanent_tapped(
                sink,
                card.ref,
                actor=intent.actor,
                tapped=False,
                reason=intent.reason,
                logical_object_id=card.logical_object_id,
            )

    return tuple(card.ref for card in qualifying)


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B2_17_HANDLERS = (
    DayOfTheDoctorCh123Handler(),
    FifthDoctorEndStepHandler(),
)

P2_B2_17_INTENT_TYPES = (
    CurseOfFenricCh1Intent,
    CurseOfFenricCh2Intent,
    CurseOfFenricCh3Intent,
    DayOfTheDoctorCh123Intent,
    DayOfTheDoctorCh4Intent,
    FifthDoctorEndStepIntent,
)


def execute_p2_b2_17_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, CurseOfFenricCh1Intent):
        return intent.actor, execute_curse_of_fenric_ch1_intent(sink, intent)
    if isinstance(intent, CurseOfFenricCh2Intent):
        return intent.actor, execute_curse_of_fenric_ch2_intent(sink, intent)
    if isinstance(intent, CurseOfFenricCh3Intent):
        return intent.actor, execute_curse_of_fenric_ch3_intent(sink, intent)
    if isinstance(intent, DayOfTheDoctorCh123Intent):
        return intent.actor, execute_day_of_the_doctor_ch123_intent(sink, intent)
    if isinstance(intent, DayOfTheDoctorCh4Intent):
        return intent.actor, execute_day_of_the_doctor_ch4_intent(sink, intent)
    if isinstance(intent, FifthDoctorEndStepIntent):
        return intent.actor, execute_fifth_doctor_end_step_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_17 intent {type(intent).__name__}")


# === p2_b4_04_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID = "726dbbce-cd5e-4605-aa1d-ae5ec80cc8cf"
PRIEST_OF_THE_BLESSED_GRAF_NAME = "Priest of the Blessed Graf"
PRIEST_OF_THE_BLESSED_GRAF_CAPABILITY = (
    "trigger.priest_of_the_blessed_graf.end_step_spirit_tokens"
)
PRIEST_OF_THE_BLESSED_GRAF_TEMPLATE_ID = "p2-b4-04-priest-of-the-blessed-graf-v1"
PRIEST_OF_THE_BLESSED_GRAF_OP = "p2_b4_04_priest_of_the_blessed_graf"
PRIEST_OF_THE_BLESSED_GRAF_HANDLER_ID = "choice.p2_b4_04.priest_of_the_blessed_graf.v1"
PRIEST_OF_THE_BLESSED_GRAF_EVENT = "p2.b4_04.priest_of_the_blessed_graf.resolved"

PROMISE_OF_BUNREI_ORACLE_ID = "6158ab85-a929-472c-9618-8e76d2d4b228"
PROMISE_OF_BUNREI_NAME = "Promise of Bunrei"
PROMISE_OF_BUNREI_CAPABILITY = (
    "trigger.promise_of_bunrei.sacrifice_create_four_spirits"
)
PROMISE_OF_BUNREI_TEMPLATE_ID = "p2-b4-04-promise-of-bunrei-v1"
PROMISE_OF_BUNREI_OP = "p2_b4_04_promise_of_bunrei"
PROMISE_OF_BUNREI_HANDLER_ID = "choice.p2_b4_04.promise_of_bunrei.v1"
PROMISE_OF_BUNREI_EVENT = "p2.b4_04.promise_of_bunrei.resolved"

WHITE_SPIRIT_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature \u2014 Spirit",
    "colors": ["W"],
    "power": "1",
    "toughness": "1",
    "keywords": ["Flying"],
}

COLORLESS_SPIRIT_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature \u2014 Spirit",
    "colors": [],
    "power": "1",
    "toughness": "1",
    "keywords": [],
}

P2_B4_04_ORACLE_IDS: dict[str, str] = {
    PRIEST_OF_THE_BLESSED_GRAF_NAME: PRIEST_OF_THE_BLESSED_GRAF_ORACLE_ID,
    PROMISE_OF_BUNREI_NAME: PROMISE_OF_BUNREI_ORACLE_ID,
}

P2_B4_04_OPS: frozenset[str] = frozenset(
    {
        PRIEST_OF_THE_BLESSED_GRAF_OP,
        PROMISE_OF_BUNREI_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def _is_land_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "land" in types


def _count_controlled_lands(sink: Any, seat: str) -> int:
    state = sink.state
    player = state.players.get(seat)
    if player is None:
        return 0
    bf_ids = player.zones.get("battlefield", ())
    count = 0
    for oid in bf_ids:
        card = state.cards.get(oid)
        if card is None or getattr(card, "zone", None) != "battlefield":
            continue
        if _is_land_card(sink, card):
            count += 1
    return count


def _is_active_player(player: Any) -> bool:
    if not bool(getattr(player, "in_game", True)):
        return False
    return True


def _find_card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    cards = getattr(sink.state, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None




# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PriestOfTheBlessedGrafIntent:
    actor: str
    source_ref: str = ""
    reason: str = PRIEST_OF_THE_BLESSED_GRAF_NAME


@dataclass(frozen=True, slots=True)
class PromiseOfBunreiIntent:
    actor: str
    source_ref: str = ""
    reason: str = PROMISE_OF_BUNREI_NAME


P2_B4_04_INTENT_TYPES = (
    PriestOfTheBlessedGrafIntent,
    PromiseOfBunreiIntent,
)


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------

def execute_p2_b4_04_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PriestOfTheBlessedGrafIntent):
        return intent.actor, _execute_priest_of_the_blessed_graf(sink, intent)
    if isinstance(intent, PromiseOfBunreiIntent):
        return intent.actor, _execute_promise_of_bunrei(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_04 intent type: {type(intent).__name__}")


def _execute_priest_of_the_blessed_graf(
    sink: Any, intent: PriestOfTheBlessedGrafIntent
) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or PRIEST_OF_THE_BLESSED_GRAF_NAME
    my_lands = _count_controlled_lands(sink, intent.actor)
    opponent_land_counts: dict[str, int] = {}
    more_lands_count = 0

    seats = list(getattr(state, "turn_order", None) or state.players.keys())
    for seat in seats:
        if seat == intent.actor:
            continue
        opp = state.players.get(seat)
        if opp is None or not _is_active_player(opp):
            continue
        opp_lands = _count_controlled_lands(sink, seat)
        opponent_land_counts[seat] = opp_lands
        if opp_lands > my_lands:
            more_lands_count += 1

    created_ids: list[str] = []
    if more_lands_count > 0:
        created_ids = list(
            sink.create_token(
                intent.actor,
                name="Spirit",
                quantity=more_lands_count,
                characteristics=dict(WHITE_SPIRIT_TOKEN_CHARACTERISTICS),
                reason=reason,
            )
        )

    _emit_event(
        sink,
        PRIEST_OF_THE_BLESSED_GRAF_EVENT,
        (
            f"{PRIEST_OF_THE_BLESSED_GRAF_NAME}: {intent.actor} created "
            f"{len(created_ids)} 1/1 white Spirit token(s) with flying "
            f"({more_lands_count} opponent(s) control more lands than {my_lands})."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "your_land_count": my_lands,
            "opponent_land_counts": opponent_land_counts,
            "opponents_with_more_lands": more_lands_count,
            "tokens_created": tuple(created_ids),
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "your_land_count": my_lands,
        "opponent_land_counts": opponent_land_counts,
        "opponents_with_more_lands": more_lands_count,
        "tokens_created": tuple(created_ids),
    }


def _execute_promise_of_bunrei(
    sink: Any, intent: PromiseOfBunreiIntent
) -> dict[str, Any]:
    reason = intent.reason or PROMISE_OF_BUNREI_NAME
    source_card = _find_card_by_ref(sink, intent.source_ref)

    sacrificed = False
    created_ids: list[str] = []

    if (
        source_card is not None
        and getattr(source_card, "zone", None) == "battlefield"
        and getattr(source_card, "controller", None) == intent.actor
    ):
        owner = getattr(source_card, "owner", intent.actor)
        moved = sink.move_card(
            source_card.object_id,
            "graveyard",
            controller=owner,
            reason=f"{reason}:sacrifice",
        )
        moved_zone = (
            getattr(moved, "zone", None)
            if moved is not None
            else getattr(source_card, "zone", None)
        )
        if moved_zone != "battlefield":
            sacrificed = True

    if sacrificed:
        created_ids = list(
            sink.create_token(
                intent.actor,
                name="Spirit",
                quantity=4,
                characteristics=dict(COLORLESS_SPIRIT_TOKEN_CHARACTERISTICS),
                reason=reason,
            )
        )

    _emit_event(
        sink,
        PROMISE_OF_BUNREI_EVENT,
        (
            f"{PROMISE_OF_BUNREI_NAME}: {intent.actor} sacrificed it and created "
            f"{len(created_ids)} 1/1 colorless Spirit token(s)."
            if sacrificed
            else f"{PROMISE_OF_BUNREI_NAME}: could not sacrifice source; no tokens created."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "sacrificed": sacrificed,
            "tokens_created": tuple(created_ids),
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return {
        "sacrificed": sacrificed,
        "tokens_created": tuple(created_ids),
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_04_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_04_OPS:
        return None
    if raw_effect.get("p2_b4_04_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_04_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    ctx = getattr(item, "context", None)
    source_ref = (
        getattr(item, "source_object_id", None)
        or getattr(item, "card_object_id", None)
        or (ctx.get("source_ref") if isinstance(ctx, Mapping) else None)
        or getattr(item, "ref", None)
    )
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    return bound


__all__ = [
    "CURSE_OF_FENRIC_CH1_CAPABILITY",
    "CURSE_OF_FENRIC_CH1_HANDLER_ID",
    "CURSE_OF_FENRIC_CH1_OP",
    "CURSE_OF_FENRIC_CH1_RUNTIME_DEPS",
    "CURSE_OF_FENRIC_CH1_TEMPLATE_ID",
    "CURSE_OF_FENRIC_CH2_CAPABILITY",
    "CURSE_OF_FENRIC_CH2_HANDLER_ID",
    "CURSE_OF_FENRIC_CH2_OP",
    "CURSE_OF_FENRIC_CH2_RUNTIME_DEPS",
    "CURSE_OF_FENRIC_CH2_TEMPLATE_ID",
    "CURSE_OF_FENRIC_CH3_CAPABILITY",
    "CURSE_OF_FENRIC_CH3_HANDLER_ID",
    "CURSE_OF_FENRIC_CH3_OP",
    "CURSE_OF_FENRIC_CH3_RUNTIME_DEPS",
    "CURSE_OF_FENRIC_CH3_TEMPLATE_ID",
    "CURSE_OF_FENRIC_NAME",
    "CURSE_OF_FENRIC_ORACLE_ID",
    "CurseOfFenricCh1Intent",
    "CurseOfFenricCh2Intent",
    "CurseOfFenricCh3Intent",
    "DAY_OF_DOCTOR_CH123_CAPABILITY",
    "DAY_OF_DOCTOR_CH123_HANDLER_ID",
    "DAY_OF_DOCTOR_CH123_OP",
    "DAY_OF_DOCTOR_CH123_RUNTIME_DEPS",
    "DAY_OF_DOCTOR_CH123_TEMPLATE_ID",
    "DAY_OF_DOCTOR_CH4_CAPABILITY",
    "DAY_OF_DOCTOR_CH4_HANDLER_ID",
    "DAY_OF_DOCTOR_CH4_OP",
    "DAY_OF_DOCTOR_CH4_RUNTIME_DEPS",
    "DAY_OF_DOCTOR_CH4_TEMPLATE_ID",
    "DAY_OF_DOCTOR_EXILED_LID_FIELD",
    "DAY_OF_DOCTOR_NAME",
    "DAY_OF_DOCTOR_ORACLE_ID",
    "DAY_OF_DOCTOR_PLAY_DURATION",
    "DAY_OF_DOCTOR_SOURCE_LID_FIELD",
    "DAY_OF_DOCTOR_SOURCE_OID_FIELD",
    "DayOfTheDoctorCh123Handler",
    "DayOfTheDoctorCh123Intent",
    "DayOfTheDoctorCh4Intent",
    "FIFTH_DOCTOR_CAPABILITY",
    "FIFTH_DOCTOR_HANDLER_ID",
    "FIFTH_DOCTOR_NAME",
    "FIFTH_DOCTOR_OP",
    "FIFTH_DOCTOR_ORACLE_ID",
    "FIFTH_DOCTOR_RUNTIME_DEPS",
    "FIFTH_DOCTOR_TEMPLATE_ID",
    "FifthDoctorEndStepHandler",
    "FifthDoctorEndStepIntent",
    "P2_B2_17_CAPABILITIES",
    "P2_B2_17_HANDLERS",
    "P2_B2_17_INTENT_TYPES",
    "P2_B2_17_OPS",
    "P2_B2_17_ORACLE_IDS",
    "bind_p2_b2_17_effect",
    "day_of_the_doctor_play_permission_is_current",
    "ensure_day_of_the_doctor_chapter_programs",
    "execute_curse_of_fenric_ch1_intent",
    "execute_curse_of_fenric_ch2_intent",
    "execute_curse_of_fenric_ch3_intent",
    "execute_day_of_the_doctor_ch123_intent",
    "execute_day_of_the_doctor_ch4_intent",
    "execute_fifth_doctor_end_step_intent",
    "execute_p2_b2_17_intent",
]
