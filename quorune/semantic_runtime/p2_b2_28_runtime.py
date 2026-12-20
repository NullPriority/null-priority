"""Stage B real runtime handlers, bindings, and intents for P2 Bundle ``p2-b2-28`` (``p2-sb-41``).

Cards covered (Doctor Who Sagas, ``counter.producer``):
1. Heaven Sent (``1863ba60-f786-4e52-90fc-f3135ca0257f``, ``{U}{R}``)
   - I, II (already exact+trusted): Investigate.
   - III: This Saga deals 1 damage to each opponent. Then if an opponent has 0 or
     less life, draw seven cards. Otherwise, exile this Saga and you may cast it
     this turn.
2. The Caves of Androzani (``5ce47fb9-4e4f-4419-af75-309d2743f5f9``, ``{3}{W}``)
   - I (already exact+trusted): Put two stun counters on each of up to two
     target tapped creatures.
   - II, III: For each non-Saga permanent, choose a counter on it. You may put
     an additional counter of that kind on that permanent.
   - IV (already exact+trusted): Search your library for a Doctor card, reveal
     it, put it into your hand, then shuffle.
3. The Eleventh Hour (``6b3e1aaf-6909-400a-88f2-9e9fde9a0cf7``, ``{3}{U}``)
   - I (already exact+trusted): Search your library for a Doctor card, reveal
     it, put it into your hand, then shuffle.
   - II: Create a Food token and a 1/1 white Human creature token with
     "Doctor spells you cast cost {1} less to cast."
   - III: Create a token that's a copy of target creature, except it's a
     legendary Alien named Prisoner Zero.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, replace
import hashlib
from typing import Any, Mapping

from ..replacement.immutable import thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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


def _is_targetable_by(host: Any, card: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in host._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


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
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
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
