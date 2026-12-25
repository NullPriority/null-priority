"""Consolidated P2 Stage B runtime module: tokens_counters_06_runtime.

Bundles: p2_b2_28_runtime, p2_b4_17_runtime
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, replace
import hashlib
from typing import Any, Mapping
from dataclasses import dataclass
from random import Random

from ..replacement.immutable import thaw_value
from .context import (
    ReadOnlyHandlerContext,
    SemanticNodeError,
    shared_require_version_flag,
    shared_resolve_state_player,
)
from .intents import IntentPlan
def _is_targetable_by(host: Any, card: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in host._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True
from ..characteristic_evaluation import effective_type_line, type_parts
from ..rules.p2_common import mana_value_from_cost
from ..entity_models import StackItem
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
def _card_record(host_or_query: Any, card: Any) -> Any | None:
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        rec = getter(card)
        if rec is not None:
            return rec
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        card_db = getattr(host_or_query, "db", None)
    if card_db is not None:
        lookup = getattr(card_db, "lookup", None)
        if callable(lookup):
            try:
                return lookup(card.printed_name)
            except Exception:
                return None
    return None
from .semantic_runtime_helpers_01 import shared_emit_log_fbd20abb as _emit_log
from .semantic_runtime_helpers_04 import shared_is_creature_via_type_line


# === p2_b2_28_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

HEAVEN_SENT_NAME = "Heaven Sent"
HEAVEN_SENT_ORACLE_ID = "1863ba60-f786-4e52-90fc-f3135ca0257f"
HEAVEN_SENT_CH3_TEMPLATE_ID = "p2-b2-28-heaven-sent-ch3-v1"
HEAVEN_SENT_CH3_CAPABILITY = "saga.heaven_sent.ch3_damage_each_opponent_draw7_or_exile_cast"
HEAVEN_SENT_CH3_OP = "p2_b2_28_heaven_sent_ch3"
HEAVEN_SENT_CH3_HANDLER_ID = "p2.b2_28.heaven-sent-ch3.v1"
HEAVEN_SENT_CH3_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "zone.draw.library_to_hand",
    "trigger.placement.apnap",
)

CAVES_NAME = "The Caves of Androzani"
CAVES_ORACLE_ID = "5ce47fb9-4e4f-4419-af75-309d2743f5f9"
CAVES_CH23_TEMPLATE_ID = "p2-b2-28-caves-of-androzani-ch23-v1"
CAVES_CH23_CAPABILITY = "saga.caves_of_androzani.ch23_optional_add_chosen_counter_non_saga_permanents"
CAVES_CH23_OP = "p2_b2_28_caves_of_androzani_ch23"
CAVES_CH23_HANDLER_ID = "choice.p2_b2_28.caves-of-androzani-ch23.v1"
CAVES_CH23_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "trigger.placement.apnap",
)

ELEVENTH_HOUR_NAME = "The Eleventh Hour"
ELEVENTH_HOUR_ORACLE_ID = "6b3e1aaf-6909-400a-88f2-9e9fde9a0cf7"
ELEVENTH_HOUR_CH2_TEMPLATE_ID = "p2-b2-28-eleventh-hour-ch2-v1"
ELEVENTH_HOUR_CH3_TEMPLATE_ID = "p2-b2-28-eleventh-hour-ch3-v1"
ELEVENTH_HOUR_CH2_CAPABILITY = "saga.eleventh_hour.ch2_create_food_and_doctor_cost_reducer_human"
ELEVENTH_HOUR_CH3_CAPABILITY = "saga.eleventh_hour.ch3_copy_target_creature_as_prisoner_zero"
ELEVENTH_HOUR_CH2_OP = "p2_b2_28_eleventh_hour_ch2"
ELEVENTH_HOUR_CH3_OP = "p2_b2_28_eleventh_hour_ch3"
ELEVENTH_HOUR_CH2_HANDLER_ID = "p2.b2_28.eleventh-hour-ch2.v1"
ELEVENTH_HOUR_CH3_HANDLER_ID = "choice.p2_b2_28.eleventh-hour-ch3.v1"
ELEVENTH_HOUR_CH2_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "token.creation.fixed_definition",
    "casting.cost.modifier.fixed_query",
    "trigger.placement.apnap",
)
ELEVENTH_HOUR_CH3_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)
ELEVENTH_HOUR_HUMAN_COST_PROGRAM_KEY = f"{ELEVENTH_HOUR_ORACLE_ID}:static:human-doctor-cost-reduction-v1"
ELEVENTH_HOUR_HUMAN_TOKEN_FACE_ID = "eleventh-hour-human-token"

P2_B2_28_OPS: frozenset[str] = frozenset({
    HEAVEN_SENT_CH3_OP,
    CAVES_CH23_OP,
    ELEVENTH_HOUR_CH2_OP,
    ELEVENTH_HOUR_CH3_OP,
})

P2_B2_28_CAPABILITIES: tuple[str, ...] = (
    HEAVEN_SENT_CH3_CAPABILITY,
    CAVES_CH23_CAPABILITY,
    ELEVENTH_HOUR_CH2_CAPABILITY,
    ELEVENTH_HOUR_CH3_CAPABILITY,
)

P2_B2_28_ORACLE_IDS: dict[str, str] = {
    HEAVEN_SENT_NAME: HEAVEN_SENT_ORACLE_ID,
    CAVES_NAME: CAVES_ORACLE_ID,
    ELEVENTH_HOUR_NAME: ELEVENTH_HOUR_ORACLE_ID,
}

# Non-creature subtypes preserved when replacing creature subtypes with Alien (CR 205.1b / 707.9b).
_NON_CREATURE_SUBTYPES: frozenset[str] = frozenset({
    # Artifact subtypes
    "attraction", "blood", "bobblehead", "clue", "contraption", "equipment",
    "food", "fortification", "gold", "incubator", "junk", "lander", "map",
    "powerstone", "spacecraft", "treasure", "vehicle",
    # Enchantment subtypes
    "aura", "background", "cartouche", "case", "class", "curse", "role",
    "room", "rune", "saga", "shard", "shrine",
    # Land subtypes
    "cave", "desert", "forest", "gate", "island", "lair", "locus", "mine",
    "mountain", "plains", "planet", "power-plant", "sphere", "swamp", "tower",
    "town", "urza's",
    # Battle subtype
    "siege",
})

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _require_resolving_stack_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    """Locate the currently resolving stack item (searching from top)."""
    for candidate in reversed(sink.state.stack):
        if (
            candidate.ref == stack_ref
            and candidate.controller == actor
            and candidate.context.get("currently_resolving") is True
        ):
            return candidate
    raise SemanticNodeError(f"{label} requires its current resolving stack trigger")


def _source_ids_from_item(host: Any, item: Any) -> tuple[str, str]:
    src_oid = str(getattr(item, "source_object_id", None) or "")
    src_lid = str((getattr(item, "context", None) or {}).get("source_logical_object_id") or "")
    if src_oid and not src_lid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            src_lid = src_card.logical_object_id
    return src_oid, src_lid




def _active_opponents_apnap(state: Any, actor: str) -> list[str]:
    order = list(state.turn_order)
    if actor in order:
        idx = order.index(actor)
        rotated = order[idx:] + order[:idx]
    else:
        rotated = order
    return [
        seat
        for seat in rotated
        if seat != actor and seat in state.players and state.players[seat].in_game
    ]


def _lki_damage_source_snapshot(sink: Any, source_object_id: str, item: Any) -> Any | None:
    """Return an LKI DamageSourceSnapshot only if the Saga left the battlefield."""
    from ..damage_source import DamageSourceSnapshot

    if source_object_id:
        live = sink.state.cards.get(source_object_id)
        if live is not None and live.zone == "battlefield" and not live.phased_out:
            return None
    lki = item.context.get("source_snapshot") if isinstance(item.context, Mapping) else None
    if isinstance(lki, Mapping):
        try:
            return DamageSourceSnapshot.from_dict(lki)
        except Exception:
            pass
    return None


# ---------------------------------------------------------------------------
# Multi-chapter registration helper for The Caves of Androzani (II, III)
# ---------------------------------------------------------------------------


def ensure_caves_of_androzani_chapter_programs(semantics: Any) -> tuple[str, ...]:
    """Idempotently ensure chapter III exists for The Caves of Androzani.

    ``compile_oracle_card`` emits one node for ``II, III — ...``; the wire spec
    pins it to ``saga.chapter.2``. Cloning that program under ``saga.chapter.3``
    allows ``saga_progression.py`` to dispatch both chapters natively.
    """
    ch2_programs = [
        p
        for p in semantics.programs_for_oracle(CAVES_ORACLE_ID)
        if p.event == "saga.chapter.2"
    ]
    if not ch2_programs:
        return ()
    base = ch2_programs[0]
    registered: list[str] = [base.key]
    existing_events = {p.event for p in semantics.programs_for_oracle(CAVES_ORACLE_ID)}
    if "saga.chapter.3" not in existing_events:
        cloned_key = f"{base.key}:ch3"
        if semantics.get(cloned_key) is None:
            cloned = replace(
                base,
                key=cloned_key,
                ability_id=f"{base.ability_id}:ch3",
                event="saga.chapter.3",
                provenance={**dict(base.provenance or {}), "expanded_chapter": 3},
            )
            semantics.put(cloned)
        registered.append(cloned_key)
    return tuple(registered)


# ---------------------------------------------------------------------------
# Static cost-reduction program helper for The Eleventh Hour's Human token
# ---------------------------------------------------------------------------


def ensure_eleventh_hour_cost_program(semantics: Any, card_db: Any) -> str:
    """Idempotently register the static Doctor cost-reduction program for the Human token."""
    existing = semantics.get(ELEVENTH_HOUR_HUMAN_COST_PROGRAM_KEY)
    if existing is not None:
        return existing.key

    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..card_programs.validation import rulings_source_hash
    from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierSpec
    from ..object_predicate import ObjectQuerySpec
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram
    from .cast_costs import (
        FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
        FIXED_SPELL_COST_REDUCTION_EVENT,
        FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
    )

    rec = card_db.by_oracle_id(ELEVENTH_HOUR_ORACLE_ID)
    oracle_hash = hashlib.sha256(rec.oracle_text.encode("utf-8")).hexdigest()
    rulings_hash = rulings_source_hash(card_db, rec)
    closure = load_default_capability_registry().closure(
        (FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,),
        profile="commander_review",
    ).to_dict()
    modifier = PublicCastCostModifierSpec(
        affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
        predicates_any=(ObjectQuerySpec(subtypes_any=("doctor",)),),
        generic_adjustment=-1,
    )
    descriptor = {
        "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
        "schema_version": 2,
        "event": FIXED_SPELL_COST_REDUCTION_EVENT,
        "modifier": modifier.to_dict(),
    }
    program = SemanticProgram(
        key=ELEVENTH_HOUR_HUMAN_COST_PROGRAM_KEY,
        ability_id=f"static:{ELEVENTH_HOUR_ORACLE_ID}:human-doctor-cost-reduction",
        oracle_id=ELEVENTH_HOUR_ORACLE_ID,
        label="Human Token — Doctor spells you cast cost {1} less to cast.",
        active_zone="battlefield",
        event=FIXED_SPELL_COST_REDUCTION_EVENT,
        effects=(),
        handlers=(descriptor,),
        coverage=("static_ability", CURRENT_ABILITY_FRAGMENT_COVERAGE),
        capability_dependencies=(FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,),
        capability_closure=closure,
        trust_level="trusted",
        requires_arbiter=False,
        tests=("tests.test_p2_sb_41",),
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-28",
            "review_status": "approved",
            "face_id": ELEVENTH_HOUR_HUMAN_TOKEN_FACE_ID,
        },
    )
    semantics.put(program)
    return program.key


# ---------------------------------------------------------------------------
# 1. Heaven Sent — Chapter III
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HeavenSentCh3Intent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Heaven Sent ch3 intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class HeavenSentCh3Handler:
    operation: str = HEAVEN_SENT_CH3_OP
    handler_id: str = HEAVEN_SENT_CH3_HANDLER_ID
    schema_version: int = 1
    family: str = "damage.branch_draw_or_exile_cast"
    rule_references: tuple[str, ...] = ("120.3", "406.3", "608.2c", "714.2")
    capability_dependencies: tuple[str, ...] = HEAVEN_SENT_CH3_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Heaven Sent ch3 requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        src_oid = str(effect.get("_source_object_id") or context.source.object_id or "")
        src_lid = str(effect.get("_source_logical_object_id") or context.source.logical_object_id or "")
        intent = HeavenSentCh3Intent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_heaven_sent_ch3_intent(sink: Any, intent: HeavenSentCh3Intent) -> dict[str, Any]:
    """Deal 1 damage to each opponent; draw 7 if any opponent has <= 0 life, else exile and allow cast this turn."""
    from ..damage import damage_proposal, resolve_damage_batch
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
    from ..zone_transitions import ZoneTransitionOwner

    item = _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, HEAVEN_SENT_NAME)
    opponents = _active_opponents_apnap(sink.state, intent.actor)
    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    src_ref = src_card.ref if src_card is not None else intent.stack_ref
    src_override = _lki_damage_source_snapshot(sink, intent.source_object_id, item)

    if opponents:
        seq = sink.state.event_sequence + 1
        proposals = tuple(
            damage_proposal(
                sink,
                proposal_id=f"damage.heaven_sent:{sink.state.revision}:{seq}:{idx}",
                actor=intent.actor,
                source_ref=src_ref,
                target=opp,
                amount=1,
                combat=False,
                reason=intent.reason,
                source_override=src_override,
            )
            for idx, opp in enumerate(opponents)
        )
        resolve_damage_batch(sink, proposals)

    # Check before SBAs run: an opponent knocked to 0 or less life by this damage still counts.
    opponent_at_or_below_zero = any(
        seat in sink.state.players
        and sink.state.players[seat].in_game
        and sink.state.players[seat].life <= 0
        for seat in opponents
    )
    if opponent_at_or_below_zero:
        sink.apply_effect(
            {
                "op": "draw",
                "player": intent.actor,
                "count": 7,
                "private": True,
                "reason": intent.reason,
            },
            actor=intent.actor,
        )
        return {"branch": "draw_seven", "opponents_damaged": tuple(opponents)}

    # Otherwise, exile this Saga (if still on the battlefield as the same incarnation)
    # and grant permission to cast it this turn.
    exiled_ref: str | None = None
    live = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        live is not None
        and live.zone == "battlefield"
        and not live.phased_out
        and (not intent.source_logical_object_id or live.logical_object_id == intent.source_logical_object_id)
    ):
        moved = ZoneTransitionOwner(sink).move_card(
            live.object_id,
            "exile",
            reason=intent.reason,
        )
        if moved is not None and moved.zone == "exile" and not moved.face_down:
            exiled_ref = moved.ref
            grant = TemporaryCastPermissionGrant(
                player=intent.actor,
                duration=ImpulseAccessDuration.END_OF_TURN,
                not_before_turn_sequence=None,
                without_mana_cost=False,
                source=f"heaven_sent:{moved.logical_object_id}",
            )
            grant_temporary_cast_permission(
                sink,
                card=moved,
                grant=grant,
                reason=intent.reason,
            )
    return {
        "branch": "exile_and_cast",
        "opponents_damaged": tuple(opponents),
        "exiled_ref": exiled_ref,
    }


# ---------------------------------------------------------------------------
# 2. The Caves of Androzani — Chapters II, III
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CavesOfAndrozaniCh23Intent:
    actor: str
    stack_ref: str
    source_ref: str
    additions: tuple[tuple[str, str, str], ...]  # (card_ref, expected_logical_object_id, counter_name)
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("The Caves of Androzani ch23 intent requires nonempty identities")
        for entry in self.additions:
            if (
                not isinstance(entry, tuple)
                or len(entry) != 3
                or any(type(x) is not str or not x for x in entry)
            ):
                raise SemanticNodeError("The Caves of Androzani additions must be (ref, lid, counter_name) tuples")


def _is_non_saga_permanent(host: Any, card: Any) -> bool:
    if card.zone != "battlefield" or card.phased_out:
        return False
    _, subtypes, _ = host._effective_type_parts(card)
    return "saga" not in subtypes


def execute_caves_of_androzani_ch23_intent(
    sink: Any,
    intent: CavesOfAndrozaniCh23Intent,
) -> tuple[tuple[str, str], ...]:
    """Simultaneously put one additional chosen counter on each selected non-Saga permanent."""
    from ..counter_placement import (
        CounterPlacementError,
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..errors import GameRuleError

    _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, CAVES_NAME)
    if not intent.additions:
        return ()

    requests: list[CounterPlacementRequest] = []
    event_ids: list[str] = []
    applied: list[tuple[str, str]] = []
    for idx, (card_ref, expected_lid, counter_name) in enumerate(intent.additions):
        card = next((c for c in sink.state.cards.values() if c.ref == card_ref), None)
        if (
            card is None
            or card.logical_object_id != expected_lid
            or not _is_non_saga_permanent(sink, card)
            or card.counters.get(counter_name, 0) <= 0
        ):
            continue
        requests.append(
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=card.object_id,
                counter_name=counter_name,
                amount=1,
                placing_player=intent.actor,
                source_ref=intent.source_ref or intent.stack_ref,
                effect_generated=True,
            )
        )
        event_ids.append(f"counter.place:{intent.stack_ref}:{card.ref}:{counter_name}:{idx}")
        applied.append((card.ref, counter_name))

    if not requests:
        return ()
    try:
        prepared = prepare_counter_placements(
            sink,
            tuple(requests),
            selections=(),
            event_ids=tuple(event_ids),
        )
        commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    return tuple(applied)


# ---------------------------------------------------------------------------
# 3. The Eleventh Hour — Chapters II & III
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EleventhHourCh2Intent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("The Eleventh Hour ch2 intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class EleventhHourCh2Handler:
    operation: str = ELEVENTH_HOUR_CH2_OP
    handler_id: str = ELEVENTH_HOUR_CH2_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "601.2f", "714.2")
    capability_dependencies: tuple[str, ...] = ELEVENTH_HOUR_CH2_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        del effect
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Eleventh Hour ch2 requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = EleventhHourCh2Intent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_eleventh_hour_ch2_intent(sink: Any, intent: EleventhHourCh2Intent) -> dict[str, tuple[str, ...]]:
    """Create a Food token and a 1/1 white Human token with 'Doctor spells you cast cost {1} less to cast.'"""
    from ..ability_fragments import StaticComponentSpec, ability_fragment_to_dict
    from ..fixed_token_production import FOOD_TOKEN_CHARACTERISTICS
    from ..token_creation import create_tokens

    _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, ELEVENTH_HOUR_NAME)
    food_refs = create_tokens(
        sink,
        intent.actor,
        name="Food Token",
        quantity=1,
        tapped=False,
        characteristics=dict(FOOD_TOKEN_CHARACTERISTICS),
        reason=intent.reason,
    )

    program_key = ensure_eleventh_hour_cost_program(sink.semantics, sink.card_db)
    static_fragment = ability_fragment_to_dict(
        StaticComponentSpec(semantic_key=program_key)
    )
    human_chars: dict[str, Any] = {
        "type_line": "Token Creature — Human",
        "colors": ["W"],
        "power": "1",
        "toughness": "1",
        "display_text": "Doctor spells you cast cost {1} less to cast.",
        "ability_fragments": [static_fragment],
    }
    human_refs = create_tokens(
        sink,
        intent.actor,
        name="Human Token",
        quantity=1,
        tapped=False,
        characteristics=human_chars,
        reason=intent.reason,
    )
    # Assign The Eleventh Hour's real oracle_id so cast_costs.py resolves host.card_record(token)
    # while static_component_key_map gates the cost reduction strictly to objects carrying this fragment.
    # Because the Human token is not a Saga, saga_progression never triggers chapter abilities on it.
    for ref in human_refs:
        token = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if token is not None:
            token.oracle_id = ELEVENTH_HOUR_ORACLE_ID
            copy_overrides = token.annotations.get("copy_overrides")
            if isinstance(copy_overrides, dict):
                copy_overrides["copiable_oracle_id"] = ELEVENTH_HOUR_ORACLE_ID
                copy_overrides["_copiable_face_id"] = ELEVENTH_HOUR_HUMAN_TOKEN_FACE_ID
            else:
                token.annotations["copy_overrides"] = {
                    **copy.deepcopy(human_chars),
                    "name": token.printed_name,
                    "copiable_oracle_id": ELEVENTH_HOUR_ORACLE_ID,
                    "_copiable_face_id": ELEVENTH_HOUR_HUMAN_TOKEN_FACE_ID,
                }
            # Pin face_id so only this Human token (and copies of it) receives the Doctor cost reduction,
            # never The Eleventh Hour Saga permanent itself.
            token.annotations.setdefault("face_name", ELEVENTH_HOUR_HUMAN_TOKEN_FACE_ID)
    return {
        "food_refs": tuple(food_refs),
        "human_refs": tuple(human_refs),
    }


def _apply_prisoner_zero_exceptions(
    host: Any,
    characteristics: Mapping[str, Any],
) -> dict[str, Any]:
    """Apply CR 707.9b: 'except it's a legendary Alien named Prisoner Zero'."""
    out = copy.deepcopy(dict(characteristics))
    out["name"] = "Prisoner Zero"
    raw_type_line = str(out.get("type_line") or "Creature")
    card_types, subtypes, supertypes = host._type_parts(raw_type_line)
    # Preserve order for readability; always include Legendary supertype and Creature card type.
    ordered_supertypes: list[str] = ["Legendary"]
    for st in sorted(supertypes):
        if st != "legendary":
            ordered_supertypes.append(st.capitalize())
    ordered_types: list[str] = []
    for ct in ("creature", *sorted(card_types)):
        if ct in card_types or ct == "creature":
            cap = ct.capitalize()
            if cap not in ordered_types:
                ordered_types.append(cap)
    # Preserve non-creature subtypes (e.g., Equipment, Food, Vehicle); replace creature subtypes with Alien.
    kept_non_creature = [
        st.capitalize() for st in sorted(subtypes) if st.casefold() in _NON_CREATURE_SUBTYPES
    ]
    new_subtypes = [*kept_non_creature, "Alien"]
    out["type_line"] = f"{' '.join(ordered_supertypes)} {' '.join(ordered_types)} — {' '.join(new_subtypes)}"
    return out


@dataclass(frozen=True, slots=True)
class EleventhHourCh3Intent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.target_ref, self.expected_logical_object_id, self.reason)):
            raise SemanticNodeError("The Eleventh Hour ch3 intent requires nonempty identities")


def execute_eleventh_hour_ch3_intent(sink: Any, intent: EleventhHourCh3Intent) -> tuple[str, ...]:
    """Create a token copy of target creature, except it's a legendary Alien named Prisoner Zero."""
    from ..token_creation import create_tokens
    from ..token_creation_identity import token_copy_snapshot

    _require_resolving_stack_item(sink, intent.stack_ref, intent.actor, ELEVENTH_HOUR_NAME)
    target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.logical_object_id != intent.expected_logical_object_id
    ):
        return ()
    card_types, _, _ = sink._effective_type_parts(target)
    if "creature" not in card_types:
        return ()

    snapshot = token_copy_snapshot(sink, target)
    chars = _apply_prisoner_zero_exceptions(sink, thaw_value(snapshot["characteristics"]))
    modified_snapshot = {
        "oracle_id": snapshot["oracle_id"],
        "printed_name": "Prisoner Zero",
        "annotations": {
            **copy.deepcopy(dict(thaw_value(snapshot["annotations"]))),
            "copy_overrides": copy.deepcopy(chars),
        },
        "characteristics": chars,
    }
    created = create_tokens(
        sink,
        intent.actor,
        name="Prisoner Zero",
        quantity=1,
        tapped=False,
        copy_of=target.ref,
        copy_snapshot=modified_snapshot,
        reason=intent.reason,
    )
    return tuple(created)


# ---------------------------------------------------------------------------
# Binder, handler registry, and intent dispatcher
# ---------------------------------------------------------------------------


def bind_p2_b2_28_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_28_OPS:
        return None
    if "_queue" in raw_effect or "_step" in raw_effect:
        return dict(raw_effect)
    actor = item.controller
    src_oid, src_lid = _source_ids_from_item(host, item)
    if op == HEAVEN_SENT_CH3_OP:
        return {
            **dict(raw_effect),
            "player": actor,
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }
    if op == CAVES_CH23_OP:
        queue: list[dict[str, Any]] = []
        for card in sorted(host.state.cards.values(), key=lambda c: c.ref):
            if not _is_non_saga_permanent(host, card):
                continue
            kinds = sorted(
                str(name)
                for name, count in card.counters.items()
                if type(count) is int and count > 0
            )
            if not kinds:
                continue
            queue.append({
                "ref": card.ref,
                "lid": card.logical_object_id,
                "name": str(host._effective_card_data(card).get("name") or card.printed_name or card.ref),
                "kinds": kinds,
            })
        return {
            **dict(raw_effect),
            "player": actor,
            "_source_ref": (host.state.cards[src_oid].ref if src_oid in host.state.cards else item.ref),
            "_queue": queue,
            "_index": 0,
            "_additions": [],
        }
    if op == ELEVENTH_HOUR_CH2_OP:
        return {
            **dict(raw_effect),
            "player": actor,
        }
    if op == ELEVENTH_HOUR_CH3_OP:
        candidates: dict[str, str] = {}
        for card in sorted(host.state.cards.values(), key=lambda c: c.ref):
            if card.zone != "battlefield" or card.phased_out:
                continue
            card_types, _, _ = host._effective_type_parts(card)
            if "creature" in card_types and _is_targetable_by(host, card, actor):
                candidates[card.ref] = card.logical_object_id
        return {
            **dict(raw_effect),
            "player": actor,
            "_candidates": candidates,
        }
    return None


P2_B2_28_HANDLERS: tuple[Any, ...] = (
    HeavenSentCh3Handler(),
    EleventhHourCh2Handler(),
)

P2_B2_28_INTENT_TYPES = (
    HeavenSentCh3Intent,
    CavesOfAndrozaniCh23Intent,
    EleventhHourCh2Intent,
    EleventhHourCh3Intent,
)


def execute_p2_b2_28_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, HeavenSentCh3Intent):
        return intent.actor, execute_heaven_sent_ch3_intent(sink, intent)
    if isinstance(intent, CavesOfAndrozaniCh23Intent):
        return intent.actor, execute_caves_of_androzani_ch23_intent(sink, intent)
    if isinstance(intent, EleventhHourCh2Intent):
        return intent.actor, execute_eleventh_hour_ch2_intent(sink, intent)
    if isinstance(intent, EleventhHourCh3Intent):
        return intent.actor, execute_eleventh_hour_ch3_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_28 intent {type(intent).__name__}")


# === p2_b4_17_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RIDE_THE_AVALANCHE_ORACLE_ID = "d49c94fa-712a-47c0-b571-4db7e064a590"
RIDE_THE_AVALANCHE_NAME = "Ride the Avalanche"
RIDE_THE_AVALANCHE_CAPABILITY = "spell.ride_the_avalanche.next_spell_flash_and_counters"
RIDE_THE_AVALANCHE_TEMPLATE_ID = "p2-b4-17-ride-the-avalanche-resolve-v1"
RIDE_THE_AVALANCHE_OP = "p2_b4_17_ride_the_avalanche"
RIDE_THE_AVALANCHE_TRIGGER_OP = "p2_b4_17_ride_the_avalanche_trigger"
RIDE_THE_AVALANCHE_HANDLER_ID = "choice.p2_b4_17.ride_the_avalanche.v1"
RIDE_THE_AVALANCHE_TRIGGER_HANDLER_ID = "choice.p2_b4_17.ride_the_avalanche_trigger.v1"
RIDE_THE_AVALANCHE_EVENT = "p2.b4_17.ride_the_avalanche.resolved"
RIDE_THE_AVALANCHE_TRIGGER_EVENT = "p2.b4_17.ride_the_avalanche.triggered"
RIDE_THE_AVALANCHE_RIDER_KEY = "p2_b4_17_ride_the_avalanche_riders"
RIDE_THE_AVALANCHE_ANNOTATION = "p2_b4_17_ride_the_avalanche"

SONG_OF_INSPIRATION_ORACLE_ID = "bdb80d7b-672c-4e2a-b93b-9b96721b93f2"
SONG_OF_INSPIRATION_NAME = "Song of Inspiration"
SONG_OF_INSPIRATION_CAPABILITY = "spell.song_of_inspiration.roll_d20_return_permanents_gain_life"
SONG_OF_INSPIRATION_TEMPLATE_ID = "p2-b4-17-song-of-inspiration-resolve-v1"
SONG_OF_INSPIRATION_OP = "p2_b4_17_song_of_inspiration"
SONG_OF_INSPIRATION_HANDLER_ID = "choice.p2_b4_17.song_of_inspiration.v1"
SONG_OF_INSPIRATION_EVENT = "p2.b4_17.song_of_inspiration.resolved"

PERMANENT_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)

P2_B4_17_ORACLE_IDS: dict[str, str] = {
    RIDE_THE_AVALANCHE_NAME: RIDE_THE_AVALANCHE_ORACLE_ID,
    SONG_OF_INSPIRATION_NAME: SONG_OF_INSPIRATION_ORACLE_ID,
}

P2_B4_17_OPS: frozenset[str] = frozenset(
    {
        RIDE_THE_AVALANCHE_OP,
        RIDE_THE_AVALANCHE_TRIGGER_OP,
        SONG_OF_INSPIRATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------







def _card_type_line(host_or_query: Any, card: Any) -> str:
    return effective_type_line(host_or_query, card)


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    return shared_is_creature_via_type_line(host_or_query, card, type_line_fn=_card_type_line)


def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = type_parts(_card_type_line(host_or_query, card))
    return bool(PERMANENT_TYPES & types)


def card_mana_value(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    rec = _card_record(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            raw = getattr(rec, attr, None)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return max(0, int(raw))
        mc = getattr(rec, "mana_cost", None)
        if isinstance(mc, str) and mc.strip():
            return max(0, int(mana_value_from_cost(mc)))
    mc = getattr(card, "mana_cost", None)
    if isinstance(mc, str) and mc.strip():
        return max(0, int(mana_value_from_cost(mc)))
    return 0


def battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    seen: set[str] = set()
    for seat in state.turn_order:
        player = state.players.get(seat)
        if player is None:
            continue
        bf = player.zones.get("battlefield", ())
        for obj_id in bf:
            card = state.cards.get(obj_id)
            if card is None or card.zone != "battlefield":
                continue
            if card.ref in seen:
                continue
            if _is_creature_card(host_or_query, card):
                seen.add(card.ref)
                refs.append(card.ref)
    return tuple(refs)


def graveyard_permanent_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    state, player = shared_resolve_state_player(host_or_query, seat, _resolve_state)
    if player is None:
        return ()
    refs: list[str] = []
    for obj_id in player.zones.get("graveyard", ()):
        card = state.cards.get(obj_id)
        if card is None or card.zone != "graveyard":
            continue
        if _is_permanent_card(host_or_query, card):
            refs.append(card.ref)
    return tuple(refs)


def deterministic_d20_roll(
    host_or_query: Any,
    *,
    source_object_id: str,
    stack_ref: str,
) -> int:
    state = _resolve_state(host_or_query)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    turn_seq = getattr(state, "turn_sequence", 0)
    roll_key = f"{seed}|p2_b4_17:song_of_inspiration_d20:v1|{source_object_id}|{turn_seq}|{stack_ref}"
    return Random(roll_key).randint(1, 20)




def _add_plus_one_counters(sink: Any, object_id: str, amount: int, *, reason: str) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    card = state.cards.get(object_id)
    if card is None:
        return 0
    add_fn = getattr(sink, "add_counters", None)
    if callable(add_fn):
        try:
            add_fn(object_id, "+1/+1", amount, reason=reason)
            return amount
        except TypeError:
            try:
                add_fn(object_id, "+1/+1", amount)
                return amount
            except TypeError:
                pass
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + amount
        return amount
    return 0


def _gain_life(sink: Any, seat: str, amount: int, *, reason: str) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    player = state.players.get(seat)
    if player is None:
        return 0
    before = int(player.life)
    gain_fn = getattr(sink, "gain_life", None)
    if callable(gain_fn):
        try:
            gain_fn(seat, amount, reason=reason)
            return int(player.life) - before
        except TypeError:
            gain_fn(seat, amount)
            return int(player.life) - before
    change_fn = getattr(sink, "change_life", None)
    if callable(change_fn):
        change_fn(seat, amount, reason=reason)
        return int(player.life) - before
    player.life = before + amount
    return amount


# ---------------------------------------------------------------------------
# Card 1: Ride the Avalanche — CR 400.7 rider helpers
# ---------------------------------------------------------------------------

def _active_riders(player: Any, current_turn: int) -> list[dict[str, Any]]:
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        return []
    raw = stats.get(RIDE_THE_AVALANCHE_RIDER_KEY)
    if not isinstance(raw, list):
        return []
    return [
        dict(entry)
        for entry in raw
        if isinstance(entry, dict) and entry.get("turn_sequence") == current_turn
    ]


def can_cast_with_ride_the_avalanche_flash(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat`` has an active Ride the Avalanche flash permission this turn."""
    state = _resolve_state(host_or_query)
    player = state.players.get(seat)
    if player is None:
        return False
    current_turn = int(getattr(state, "turn_sequence", 0))
    return any(
        not entry.get("flash_used", False)
        for entry in _active_riders(player, current_turn)
    )


def consume_ride_the_avalanche_on_cast(
    sink: Any,
    seat: str,
    *,
    cast_spell_object_id: str,
    cast_spell_mana_value: int,
    reason: str = "Ride the Avalanche delayed trigger",
) -> tuple[str, ...]:
    """Consume active Ride the Avalanche riders for ``seat`` on this turn and
    push delayed triggered abilities onto ``state.stack``.

    Returns the refs of the created ``StackItem`` objects.
    """
    state, player = shared_resolve_state_player(sink, seat, _resolve_state)
    if player is None:
        return ()
    current_turn = int(getattr(state, "turn_sequence", 0))
    riders = _active_riders(player, current_turn)
    if not riders:
        if isinstance(getattr(player, "stats", None), dict):
            player.stats.pop(RIDE_THE_AVALANCHE_RIDER_KEY, None)
        return ()

    consumed = [r for r in riders if not r.get("trigger_used", False)]
    remaining = [r for r in riders if r.get("trigger_used", False)]
    if remaining:
        player.stats[RIDE_THE_AVALANCHE_RIDER_KEY] = remaining
    else:
        player.stats.pop(RIDE_THE_AVALANCHE_RIDER_KEY, None)

    mv = max(0, int(cast_spell_mana_value))
    created_refs: list[str] = []
    for idx, rider in enumerate(consumed):
        source_oid = str(rider.get("source_object_id") or "")
        trigger_id = f"p2_b4_17_rta_trig_{current_turn}_{cast_spell_object_id}_{idx}"
        trigger_ref = f"stack:{trigger_id}"
        effect = {
            "op": RIDE_THE_AVALANCHE_TRIGGER_OP,
            "p2_b4_17_version": 1,
            "player": seat,
            "_actor": seat,
            "_source_object_id": source_oid,
            "_stack_ref": trigger_ref,
            "_spell_object_id": str(cast_spell_object_id),
            "_mana_value": mv,
            "_reason": reason,
        }
        item = StackItem(
            ref=trigger_ref,
            stack_id=trigger_id,
            label=f"{RIDE_THE_AVALANCHE_NAME} delayed trigger",
            kind="triggered_ability",
            controller=seat,
            source_object_id=source_oid,
            card_object_id=None,
            context={"effects": [effect]},
        )
        state.stack.append(item)
        created_refs.append(trigger_ref)
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RideTheAvalancheIntent:
    actor: str
    source_object_id: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_object_id, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "RideTheAvalancheIntent requires nonempty actor, source_object_id, stack_ref, and reason"
            )


@dataclass(frozen=True, slots=True)
class RideTheAvalancheTriggerIntent:
    actor: str
    source_object_id: str
    stack_ref: str
    target_ref: str | None
    mana_value: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_object_id, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "RideTheAvalancheTriggerIntent requires nonempty actor, source_object_id, stack_ref, and reason"
            )
        if self.target_ref is not None and (type(self.target_ref) is not str or not self.target_ref):
            raise SemanticNodeError("RideTheAvalancheTriggerIntent target_ref must be None or a nonempty string")
        if type(self.mana_value) is not int or self.mana_value < 0:
            raise SemanticNodeError("RideTheAvalancheTriggerIntent mana_value must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class SongOfInspirationIntent:
    actor: str
    source_object_id: str
    stack_ref: str
    target_refs: tuple[str, ...]
    d20_roll: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_object_id, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "SongOfInspirationIntent requires nonempty actor, source_object_id, stack_ref, and reason"
            )
        if type(self.d20_roll) is not int or not (1 <= self.d20_roll <= 20):
            raise SemanticNodeError("SongOfInspirationIntent d20_roll must be an integer between 1 and 20")
        if len(self.target_refs) > 2 or any(type(r) is not str or not r for r in self.target_refs):
            raise SemanticNodeError("SongOfInspirationIntent target_refs must contain at most 2 nonempty strings")


P2_B4_17_INTENT_TYPES: tuple[type, ...] = (
    RideTheAvalancheIntent,
    RideTheAvalancheTriggerIntent,
    SongOfInspirationIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_ride_the_avalanche(sink: Any, intent: RideTheAvalancheIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = state.players.get(intent.actor)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat {intent.actor!r} for Ride the Avalanche")
    current_turn = int(getattr(state, "turn_sequence", 0))
    riders = _active_riders(player, current_turn)
    rider = {
        "source_object_id": intent.source_object_id,
        "stack_ref": intent.stack_ref,
        "controller": intent.actor,
        "turn_sequence": current_turn,
        "flash_used": False,
        "trigger_used": False,
    }
    riders.append(rider)
    player.stats[RIDE_THE_AVALANCHE_RIDER_KEY] = riders

    annotations = getattr(state, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(
            {
                "kind": RIDE_THE_AVALANCHE_ANNOTATION,
                "controller": intent.actor,
                "source_object_id": intent.source_object_id,
                "stack_ref": intent.stack_ref,
                "turn_sequence": current_turn,
            }
        )

    result = {
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "turn_sequence": current_turn,
        "active_riders": len(riders),
    }
    _emit_log(
        sink,
        intent.actor,
        RIDE_THE_AVALANCHE_EVENT,
        f"{RIDE_THE_AVALANCHE_NAME}: next spell cast by {intent.actor} this turn may be cast as though it had flash and triggers +{0}/+X counters.".replace("{0}", "X"),
        result,
    )
    return intent.actor, result


def _execute_ride_the_avalanche_trigger(
    sink: Any,
    intent: RideTheAvalancheTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    counters_added = 0
    target_object_id: str | None = None
    if intent.target_ref is not None:
        card = _card_by_ref(sink, intent.target_ref)
        if card is not None and card.zone == "battlefield" and _is_creature_card(sink, card):
            target_object_id = card.object_id
            counters_added = _add_plus_one_counters(
                sink,
                card.object_id,
                intent.mana_value,
                reason=intent.reason,
            )

    result = {
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "target_ref": intent.target_ref,
        "target_object_id": target_object_id,
        "mana_value": intent.mana_value,
        "counters_added": counters_added,
    }
    _emit_log(
        sink,
        intent.actor,
        RIDE_THE_AVALANCHE_TRIGGER_EVENT,
        f"{RIDE_THE_AVALANCHE_NAME} delayed trigger put {counters_added} +1/+1 counter(s) on target creature.",
        result,
    )
    return intent.actor, result


def _execute_song_of_inspiration(
    sink: Any,
    intent: SongOfInspirationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = state.players.get(intent.actor)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat {intent.actor!r} for Song of Inspiration")

    seen: set[str] = set()
    legal_cards: list[Any] = []
    for ref in intent.target_refs:
        if ref in seen:
            continue
        seen.add(ref)
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if card.zone != "graveyard":
            continue
        if card.owner != intent.actor and card.object_id not in player.zones.get("graveyard", ()):
            continue
        if not _is_permanent_card(sink, card):
            continue
        legal_cards.append(card)

    total_mv = sum(card_mana_value(sink, card) for card in legal_cards)
    total_result = intent.d20_roll + total_mv
    tier = "15+" if total_result >= 15 else "1-14"

    returned_refs: list[str] = []
    for card in legal_cards:
        sink.move_card(
            card.object_id,
            "hand",
            controller=intent.actor,
            reason=intent.reason,
        )
        returned_refs.append(card.ref)

    life_gained = 0
    if total_result >= 15 and total_mv > 0:
        life_gained = _gain_life(sink, intent.actor, total_mv, reason=intent.reason)

    result = {
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "roll": intent.d20_roll,
        "total_mana_value": total_mv,
        "total_result": total_result,
        "tier": tier,
        "returned_refs": tuple(returned_refs),
        "life_gained": life_gained,
    }
    _emit_log(
        sink,
        intent.actor,
        SONG_OF_INSPIRATION_EVENT,
        f"{SONG_OF_INSPIRATION_NAME} rolled {intent.d20_roll} + {total_mv} = {total_result} ({tier}), returned {len(returned_refs)} card(s), gained {life_gained} life.",
        result,
    )
    return intent.actor, result


def execute_p2_b4_17_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RideTheAvalancheIntent):
        return _execute_ride_the_avalanche(sink, intent)
    if isinstance(intent, RideTheAvalancheTriggerIntent):
        return _execute_ride_the_avalanche_trigger(sink, intent)
    if isinstance(intent, SongOfInspirationIntent):
        return _execute_song_of_inspiration(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_17 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_17_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_17_OPS:
        return None
    shared_require_version_flag(raw_effect, "p2_b4_17_version", op, repr_op=True)

    bound = dict(raw_effect)
    actor = bound.get("player")
    if actor == "$controller" or not actor:
        actor = item.controller
    bound["_actor"] = actor
    bound["_source_object_id"] = str(
        bound.get("_source_object_id") or getattr(item, "source_object_id", None) or getattr(item, "ref", "")
    )
    bound["_stack_ref"] = str(bound.get("_stack_ref") or getattr(item, "ref", ""))

    if op == SONG_OF_INSPIRATION_OP:
        targets = getattr(item, "targets", None) or getattr(item, "target_refs", None)
        if targets and "_target_refs" not in bound:
            bound["_target_refs"] = tuple(str(t) for t in targets if t)

    return bound


__all__ = [
    "CAVES_CH23_CAPABILITY",
    "CAVES_CH23_HANDLER_ID",
    "CAVES_CH23_OP",
    "CAVES_CH23_RUNTIME_DEPS",
    "CAVES_CH23_TEMPLATE_ID",
    "CAVES_NAME",
    "CAVES_ORACLE_ID",
    "CavesOfAndrozaniCh23Intent",
    "ELEVENTH_HOUR_CH2_CAPABILITY",
    "ELEVENTH_HOUR_CH2_HANDLER_ID",
    "ELEVENTH_HOUR_CH2_OP",
    "ELEVENTH_HOUR_CH2_RUNTIME_DEPS",
    "ELEVENTH_HOUR_CH2_TEMPLATE_ID",
    "ELEVENTH_HOUR_CH3_CAPABILITY",
    "ELEVENTH_HOUR_CH3_HANDLER_ID",
    "ELEVENTH_HOUR_CH3_OP",
    "ELEVENTH_HOUR_CH3_RUNTIME_DEPS",
    "ELEVENTH_HOUR_CH3_TEMPLATE_ID",
    "ELEVENTH_HOUR_HUMAN_COST_PROGRAM_KEY",
    "ELEVENTH_HOUR_NAME",
    "ELEVENTH_HOUR_ORACLE_ID",
    "EleventhHourCh2Handler",
    "EleventhHourCh2Intent",
    "EleventhHourCh3Intent",
    "HEAVEN_SENT_CH3_CAPABILITY",
    "HEAVEN_SENT_CH3_HANDLER_ID",
    "HEAVEN_SENT_CH3_OP",
    "HEAVEN_SENT_CH3_RUNTIME_DEPS",
    "HEAVEN_SENT_CH3_TEMPLATE_ID",
    "HEAVEN_SENT_NAME",
    "HEAVEN_SENT_ORACLE_ID",
    "HeavenSentCh3Handler",
    "HeavenSentCh3Intent",
    "P2_B2_28_CAPABILITIES",
    "P2_B2_28_HANDLERS",
    "P2_B2_28_INTENT_TYPES",
    "P2_B2_28_OPS",
    "P2_B2_28_ORACLE_IDS",
    "bind_p2_b2_28_effect",
    "ensure_caves_of_androzani_chapter_programs",
    "ensure_eleventh_hour_cost_program",
    "execute_caves_of_androzani_ch23_intent",
    "execute_eleventh_hour_ch2_intent",
    "execute_eleventh_hour_ch3_intent",
    "execute_heaven_sent_ch3_intent",
    "execute_p2_b2_28_intent",
]
