"""Stage B real runtime handlers, binders, and intents for P2 Batch 1 ``p2-sb-13`` (``p2-b1-19``).

Covers ``library.surveil`` bundle (3 cards, zero churn in ``executor.py``):
1. Case of the Shifting Visage (``409697d5-ce3c-46aa-a97d-969d143a2a65``, MKM)
   - Upkeep surveil 1 reuses canonical ``SurveilChoiceHandler``.
   - ``To solve`` intervening-if end-step trigger -> ``CaseVisageSolveHandler``
     / ``CaseVisageSolveIntent`` (CR 719.3a, CR 603.4, Scryfall 2024-02-02).
   - ``Solved`` cast trigger for nonlegendary creature spells ->
     ``CaseVisageCopySpellHandler`` / ``CaseVisageCopySpellIntent`` delegating
     to canonical ``_copy_stack_item`` (CR 719.3b, CR 707.10, CR 608.3f).
2. Discovery // Dispersal (``8f1c1bd6-8420-4de2-81f4-5faa419da301``, split)
   - ``Discovery`` reuses canonical ``SurveilChoiceHandler`` then ``draw``.
   - ``Dispersal`` choice handler lives in ``quorune.semantic_choices.p2_b1_19_choices``;
     simultaneous bounce and discard execute here via ``DispersalBounceIntent``
     and ``DispersalDiscardIntent`` (Scryfall 2018-10-05).
3. The Grim Captain's Locker (``29931e18-9dac-46fe-b9a4-72d838d79882``, LCI)
   - ``{T}: Surveil 1.`` reuses canonical ``SurveilChoiceHandler``.
   - ``{T}: Until end of turn, each creature card in your graveyard gains
     "Escape—{3}{B}, Exile four other cards from your graveyard."`` ->
     ``LockerGrantEscapeHandler`` / ``LockerGrantEscapeIntent`` snapshotting
     current graveyard creature incarnations per CR 611.2c and exposing Escape
     cast options through ``quorune.rules.casting.escape_grants``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from typing import Any, Mapping

from ..cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    escape_other_card_cost_descriptor,
)
from ..mana import mana_cost_to_vector
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import stable_json
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

CASE_VISAGE_NAME = "Case of the Shifting Visage"
CASE_VISAGE_ORACLE_ID = "409697d5-ce3c-46aa-a97d-969d143a2a65"
CASE_VISAGE_UPKEEP_TEMPLATE_ID = "p2-b1-19-case-visage-upkeep-surveil-v1"
CASE_VISAGE_SOLVE_TEMPLATE_ID = "p2-b1-19-case-visage-to-solve-v1"
CASE_VISAGE_COPY_TEMPLATE_ID = "p2-b1-19-case-visage-solved-copy-v1"
CASE_VISAGE_SOLVE_OP = "p2_b1_19_case_visage_solve"
CASE_VISAGE_COPY_OP = "p2_b1_19_case_visage_copy_spell"
CASE_VISAGE_SOLVE_HANDLER_ID = "trigger.p2-b1-19.case-visage-to-solve.v1"
CASE_VISAGE_COPY_HANDLER_ID = "trigger.p2-b1-19.case-visage-solved-copy.v1"
CASE_VISAGE_SOLVE_CAPABILITY = "trigger.case.visage_to_solve_fifteen_graveyard"
CASE_VISAGE_COPY_CAPABILITY = "trigger.case.visage_solved_copy_nonlegendary_creature_spell"
CASE_VISAGE_CAN_SOLVE_FIELD = "p2_b1_19_case_visage_can_solve"
CASE_VISAGE_SOLVED_NONLEG_CAST_FIELD = "p2_b1_19_case_visage_solved_nonlegendary_cast"
CASE_VISAGE_SOLVED_ANNOTATION = "case_solved"
CASE_VISAGE_SOLVE_THRESHOLD = 15
CASE_VISAGE_SOLVE_RUNTIME_DEPS: tuple[str, ...] = ("trigger.placement.apnap",)
CASE_VISAGE_COPY_RUNTIME_DEPS: tuple[str, ...] = (
    "stack.copy.additional_spell_copy",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

DISCOVERY_DISPERSAL_NAME = "Discovery // Dispersal"
DISCOVERY_DISPERSAL_ORACLE_ID = "8f1c1bd6-8420-4de2-81f4-5faa419da301"
DISCOVERY_TEMPLATE_ID = "p2-b1-19-discovery-surveil-draw-v1"
DISPERSAL_TEMPLATE_ID = "p2-b1-19-dispersal-bounce-discard-v1"
DISPERSAL_OP = "p2_b1_19_dispersal_bounce_and_discard"
DISPERSAL_HANDLER_ID = "choice.p2-b1-19.dispersal-bounce-and-discard.v1"
DISPERSAL_CAPABILITY = "spell.dispersal.opponents_bounce_greatest_mv_then_discard"
DISPERSAL_RUNTIME_DEPS: tuple[str, ...] = ("choice.controller.fixed_return_owner_hand",)

LOCKER_NAME = "The Grim Captain's Locker"
LOCKER_ORACLE_ID = "29931e18-9dac-46fe-b9a4-72d838d79882"
LOCKER_SURVEIL_TEMPLATE_ID = "p2-b1-19-locker-surveil-v1"
LOCKER_GRANT_ESCAPE_TEMPLATE_ID = "p2-b1-19-locker-grant-escape-v1"
LOCKER_GRANT_ESCAPE_OP = "p2_b1_19_locker_grant_escape"
LOCKER_GRANT_ESCAPE_HANDLER_ID = "activation.p2-b1-19.locker-grant-escape.v1"
LOCKER_GRANT_ESCAPE_CAPABILITY = "activation.locker.grant_graveyard_creatures_escape_eot"
LOCKER_GRANT_ESCAPE_RUNTIME_DEPS: tuple[str, ...] = ()
LOCKER_ESCAPE_MANA_COST = "{3}{B}"
LOCKER_ESCAPE_EXILE_COUNT = 4
LOCKER_ESCAPE_ORACLE_LINE = "Escape—{3}{B}, Exile four other cards from your graveyard."
LOCKER_ESCAPE_STATS_FIELD = "p2_b1_19_locker_escape_grants"
LOCKER_ESCAPE_USE_FIELD = "p2_b1_19_locker_escape_grant"

P2_B1_19_ORACLE_IDS: tuple[str, ...] = (
    CASE_VISAGE_ORACLE_ID,
    DISCOVERY_DISPERSAL_ORACLE_ID,
    LOCKER_ORACLE_ID,
)

P2_B1_19_CAPABILITIES: tuple[str, ...] = (
    CASE_VISAGE_SOLVE_CAPABILITY,
    CASE_VISAGE_COPY_CAPABILITY,
    DISPERSAL_CAPABILITY,
    LOCKER_GRANT_ESCAPE_CAPABILITY,
)

P2_B1_19_OPS: frozenset[str] = frozenset(
    {
        CASE_VISAGE_SOLVE_OP,
        CASE_VISAGE_COPY_OP,
        DISPERSAL_OP,
        LOCKER_GRANT_ESCAPE_OP,
    }
)


# ---------------------------------------------------------------------------
# Case of the Shifting Visage helpers (CR 719)
# ---------------------------------------------------------------------------


def is_case_solved(card: Any) -> bool:
    """Return True iff ``card`` has the noncopiable ``solved`` designation (CR 719.2)."""
    annotations = getattr(card, "annotations", None)
    return isinstance(annotations, Mapping) and annotations.get(CASE_VISAGE_SOLVED_ANNOTATION) is True


def case_visage_can_solve(host: Any, source: Any) -> bool:
    """CR 719.3a intervening-if: unsolved Case on battlefield and >= 15 cards in graveyard."""
    if source is None or source.zone != "battlefield" or source.phased_out:
        return False
    if is_case_solved(source):
        return False
    player = host.state.players.get(source.controller)
    if player is None or not player.in_game:
        return False
    return len(player.zones["graveyard"]) >= CASE_VISAGE_SOLVE_THRESHOLD


def _event_spell_is_nonlegendary_creature(host: Any, context: Mapping[str, Any]) -> bool:
    stack_ref = context.get("stack_ref")
    if isinstance(stack_ref, str) and stack_ref:
        stack_item = next(
            (candidate for candidate in host.state.stack if candidate.ref == stack_ref),
            None,
        )
        if stack_item is not None and stack_item.card_object_id:
            card = host.state.cards.get(stack_item.card_object_id)
            if card is not None:
                effective = host._effective_card_data(card)
                types, _, supertypes = host._type_parts(str(effective.get("type_line") or ""))
                return "creature" in types and "legendary" not in supertypes
    card_obj = None
    oid = context.get("object_id")
    if isinstance(oid, str) and oid:
        card_obj = host.state.cards.get(oid)
    if card_obj is not None:
        effective = host._effective_card_data(card_obj)
        types, _, supertypes = host._type_parts(str(effective.get("type_line") or ""))
        return "creature" in types and "legendary" not in supertypes
    raw_types = {str(t).casefold() for t in (context.get("types") or ())}
    raw_supertypes = {str(s).casefold() for s in (context.get("supertypes") or ())}
    return "creature" in raw_types and "legendary" not in raw_supertypes


def case_visage_solved_nonlegendary_cast(
    host: Any,
    source: Any,
    context: Mapping[str, Any],
) -> bool:
    """CR 719.3b: solved Case triggers only on controller's nonlegendary creature spell cast."""
    if source is None or source.zone != "battlefield" or source.phased_out:
        return False
    if not is_case_solved(source):
        return False
    if context.get("controller") != source.controller:
        return False
    return _event_spell_is_nonlegendary_creature(host, context)


# ---------------------------------------------------------------------------
# The Grim Captain's Locker escape grant helpers (CR 611.2c / CR 702.138)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def locker_escape_spec() -> FixedCastLifecycleSpec:
    mana_vec, complex_symbols = mana_cost_to_vector(LOCKER_ESCAPE_MANA_COST)
    if complex_symbols:
        raise ValueError("Locker escape cost must be ordinary mana")
    return FixedCastLifecycleSpec(
        ability_id="ab1",
        line_index=0,
        oracle_line=LOCKER_ESCAPE_ORACLE_LINE,
        kind=FixedCastLifecycleKind.ESCAPE,
        cost_text=LOCKER_ESCAPE_MANA_COST,
        mana_cost=mana_vec,
        exile_count=LOCKER_ESCAPE_EXILE_COUNT,
        schema_version=3,
    )


def locker_escape_grants_for_card(state: Any, seat: str, card: Any) -> tuple[dict[str, Any], ...]:
    """Return active Locker escape grants matching this exact graveyard incarnation this turn."""
    if card.zone != "graveyard" or card.owner != seat:
        return ()
    player = state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    raw_grants = player.stats.get(LOCKER_ESCAPE_STATS_FIELD, ())
    if not isinstance(raw_grants, (list, tuple)):
        return ()
    matches: list[dict[str, Any]] = []
    for raw in raw_grants:
        if not isinstance(raw, Mapping):
            continue
        if (
            raw.get("schema_version") == 1
            and raw.get("turn_sequence") == state.turn_sequence
            and raw.get("target_object_id") == card.object_id
            and raw.get("target_logical_object_id") == card.logical_object_id
            and raw.get("mana_cost") == LOCKER_ESCAPE_MANA_COST
            and raw.get("exile_count") == LOCKER_ESCAPE_EXILE_COUNT
        ):
            matches.append(dict(raw))
    return tuple(matches)


def locker_escape_base_options(host: Any, seat: str, card: Any) -> list[dict[str, Any]]:
    """Build Escape cast option(s) granted by The Grim Captain's Locker."""
    grants = locker_escape_grants_for_card(host.state, seat, card)
    if not grants:
        return []
    spec = locker_escape_spec()
    options: list[dict[str, Any]] = []
    for grant in grants:
        use = {
            "schema_version": 1,
            "source_object_id": str(grant.get("source_object_id") or ""),
            "source_logical_object_id": str(grant.get("source_logical_object_id") or ""),
            "stack_ref": str(grant.get("stack_ref") or ""),
            "controller": seat,
            "target_object_id": card.object_id,
            "target_logical_object_id": card.logical_object_id,
            "turn_sequence": int(grant["turn_sequence"]),
            "mana_cost": LOCKER_ESCAPE_MANA_COST,
            "exile_count": LOCKER_ESCAPE_EXILE_COUNT,
        }
        identifier = sha256(stable_json(use).encode("utf-8")).hexdigest()
        option = dict(spec.fixed_cost_option())
        option.update(
            {
                "id": f"p2_b1_19_locker_escape:{identifier}",
                "kind": "alternate",
                "label": f"Escape {LOCKER_ESCAPE_MANA_COST} (exile {LOCKER_ESCAPE_EXILE_COUNT} other cards)",
                "source_zone": "graveyard",
                LOCKER_ESCAPE_USE_FIELD: use,
                FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: spec.to_dict(),
                "fixed_cast_lifecycle_fingerprint": spec.fingerprint,
            }
        )
        options.append(option)
    return options


def validate_locker_escape_option(
    host: Any,
    seat: str,
    card: Any,
    option: Mapping[str, Any],
    *,
    origin: str,
) -> bool:
    """Validate a sealed Locker Escape cast option before any payment mutates state."""
    if LOCKER_ESCAPE_USE_FIELD not in option:
        return False
    use = option[LOCKER_ESCAPE_USE_FIELD]
    if (
        not isinstance(use, Mapping)
        or type(use.get("schema_version")) is not int
        or use.get("schema_version") != 1
        or origin != "graveyard"
        or option.get("source_zone") != "graveyard"
        or use.get("controller") != seat
        or use.get("target_object_id") != card.object_id
        or use.get("target_logical_object_id") != card.logical_object_id
    ):
        raise ValueError("Locker Escape option requires its sealed graveyard incarnation")
    spec = locker_escape_spec()
    expected_spec = FixedCastLifecycleSpec.from_dict(option.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD))
    if (
        expected_spec != spec
        or option.get("fixed_cast_lifecycle_fingerprint") != spec.fingerprint
    ):
        raise ValueError("Locker Escape lifecycle receipt changed")
    live_grants = locker_escape_grants_for_card(host.state, seat, card)
    if not any(
        grant.get("source_object_id") == use.get("source_object_id")
        and grant.get("source_logical_object_id") == use.get("source_logical_object_id")
        and grant.get("stack_ref") == use.get("stack_ref")
        and grant.get("turn_sequence") == use.get("turn_sequence")
        for grant in live_grants
    ):
        raise ValueError("The Locker Escape grant is no longer active for this creature card")
    return True


# ---------------------------------------------------------------------------
# Stack-effect binding hook (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def _source_ids(host: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = item.source_object_id
    src_lid = (
        item.context.get("source_logical_object_id")
        if isinstance(item.context, Mapping)
        else None
    )
    if not src_lid and src_oid:
        source_card = host.state.cards.get(src_oid)
        if source_card is not None:
            src_lid = source_card.logical_object_id
    return (
        src_oid if isinstance(src_oid, str) and src_oid else None,
        src_lid if isinstance(src_lid, str) and src_lid else None,
    )


def _dispersal_opponent_order(host: Any, controller: str) -> list[str]:
    """Scryfall 2018-10-05: start with active player if opponent, else next opponent in turn order."""
    turn_order = list(host.state.turn_order)
    if not turn_order:
        return []
    active = host.state.active_player
    if active in turn_order and active != controller:
        start_seat = active
    else:
        start_seat = controller
    idx = turn_order.index(start_seat) if start_seat in turn_order else 0
    ordered: list[str] = []
    for offset in range(len(turn_order)):
        seat = turn_order[(idx + offset) % len(turn_order)]
        if seat == controller:
            continue
        player = host.state.players.get(seat)
        if player is not None and player.in_game:
            ordered.append(seat)
    return ordered


def bind_p2_b1_19_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind resolving stack-item metadata for ``p2-b1-19`` operations."""
    op = raw_effect.get("op")
    if op == CASE_VISAGE_SOLVE_OP:
        if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
            raise ValueError("Case of the Shifting Visage To solve trigger requires a resolving trigger")
        source_oid, source_lid = _source_ids(host, item)
        return {
            **dict(raw_effect),
            "_controller": item.controller,
            "_source_object_id": source_oid,
            "_source_logical_object_id": source_lid,
        }
    if op == CASE_VISAGE_COPY_OP:
        if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
            raise ValueError("Case of the Shifting Visage Solved trigger requires a resolving trigger")
        source_oid, source_lid = _source_ids(host, item)
        target_stack_ref = item.context.get("stack_ref")
        return {
            **dict(raw_effect),
            "_controller": item.controller,
            "_source_object_id": source_oid,
            "_source_logical_object_id": source_lid,
            "_target_stack_ref": target_stack_ref,
        }
    if op == DISPERSAL_OP:
        if item.context.get("currently_resolving") is not True:
            raise ValueError("Dispersal requires a resolving spell")
        if "_remaining_seats" in raw_effect and "phase" in raw_effect:
            return dict(raw_effect)
        seat_order = _dispersal_opponent_order(host, item.controller)
        return {
            **dict(raw_effect),
            "phase": "bounce",
            "player": seat_order[0] if seat_order else item.controller,
            "_controller": item.controller,
            "stack_ref": item.ref,
            "seat_order": seat_order,
            "_remaining_seats": seat_order,
            "_chosen_bounces": [],
            "_chosen_discards": [],
        }
    if op == LOCKER_GRANT_ESCAPE_OP:
        if item.context.get("currently_resolving") is not True:
            raise ValueError("The Grim Captain's Locker requires a resolving activated ability")
        source_oid, source_lid = _source_ids(host, item)
        return {
            **dict(raw_effect),
            "_controller": item.controller,
            "_source_object_id": source_oid,
            "_source_logical_object_id": source_lid,
            "_stack_ref": item.ref,
        }
    return None


# ---------------------------------------------------------------------------
# Case of the Shifting Visage intents & handlers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CaseVisageSolveIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("CaseVisageSolveIntent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class CaseVisageSolveHandler:
    operation: str = CASE_VISAGE_SOLVE_OP
    handler_id: str = CASE_VISAGE_SOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "case.solve"
    rule_references: tuple[str, ...] = ("603.4", "719.2", "719.3a")
    capability_dependencies: tuple[str, ...] = CASE_VISAGE_SOLVE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Case of the Shifting Visage To solve requires a resolving trigger")
        actor = context.query.require_active_seat(str(effect.get("_controller") or context.actor))
        src_oid = effect.get("_source_object_id")
        src_lid = effect.get("_source_logical_object_id")
        return IntentPlan(
            self.operation,
            self.handler_id,
            (
                CaseVisageSolveIntent(
                    actor=actor,
                    stack_ref=context.source.stack_ref,
                    source_object_id=src_oid if isinstance(src_oid, str) and src_oid else None,
                    source_logical_object_id=src_lid if isinstance(src_lid, str) and src_lid else None,
                    reason=context.default_reason,
                ),
            ),
        )


def execute_case_visage_solve_intent(sink: Any, intent: CaseVisageSolveIntent) -> bool:
    """Resolve To solve intervening-if: mark Case solved only if still unsolved and >= 15 in GY."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Case of the Shifting Visage solve requires its current resolving trigger")
    if not intent.source_object_id:
        return False
    source = sink.state.cards.get(intent.source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or (intent.source_logical_object_id and source.logical_object_id != intent.source_logical_object_id)
    ):
        return False
    if is_case_solved(source):
        return False
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return False
    if len(player.zones["graveyard"]) < CASE_VISAGE_SOLVE_THRESHOLD:
        return False
    source.annotations[CASE_VISAGE_SOLVED_ANNOTATION] = True
    sink._log(
        intent.actor,
        "case.solved",
        f"{source.ref} became solved.",
        {"object": source.ref, "graveyard_count": len(player.zones["graveyard"]), "reason": intent.reason},
        importance=2,
        changed_objects=[source.object_id],
    )
    return True


@dataclass(frozen=True, slots=True)
class CaseVisageCopySpellIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    target_stack_ref: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("CaseVisageCopySpellIntent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class CaseVisageCopySpellHandler:
    operation: str = CASE_VISAGE_COPY_OP
    handler_id: str = CASE_VISAGE_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    rule_references: tuple[str, ...] = ("608.3f", "707.10", "707.10f", "719.3b")
    capability_dependencies: tuple[str, ...] = CASE_VISAGE_COPY_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Case of the Shifting Visage copy requires a resolving trigger")
        actor = context.query.require_active_seat(str(effect.get("_controller") or context.actor))
        src_oid = effect.get("_source_object_id")
        src_lid = effect.get("_source_logical_object_id")
        target_stack_ref = effect.get("_target_stack_ref")
        return IntentPlan(
            self.operation,
            self.handler_id,
            (
                CaseVisageCopySpellIntent(
                    actor=actor,
                    stack_ref=context.source.stack_ref,
                    source_object_id=src_oid if isinstance(src_oid, str) and src_oid else None,
                    source_logical_object_id=src_lid if isinstance(src_lid, str) and src_lid else None,
                    target_stack_ref=(
                        target_stack_ref
                        if isinstance(target_stack_ref, str) and target_stack_ref
                        else None
                    ),
                    reason=context.default_reason,
                ),
            ),
        )


def execute_case_visage_copy_spell_intent(sink: Any, intent: CaseVisageCopySpellIntent) -> str | None:
    """Copy the triggering nonlegendary creature spell on top of the stack (CR 707.10 / 608.3f)."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Case of the Shifting Visage copy requires its current resolving trigger")
    if not intent.target_stack_ref:
        return None
    target = next(
        (candidate for candidate in sink.state.stack if candidate.ref == intent.target_stack_ref),
        None,
    )
    if target is None or target.kind not in {"spell", "spell_copy"}:
        return None
    from ..rules.announced_ability_copies import copy_prohibited

    if copy_prohibited(sink, target):
        return None
    target_groups = copy.deepcopy(dict(target.context.get("target_groups") or {}))
    target_snapshots = (
        copy.deepcopy(dict(target.context.get("target_snapshots")))
        if isinstance(target.context.get("target_snapshots"), Mapping)
        else None
    )
    copied = sink._copy_stack_item(
        controller=intent.actor,
        target=target,
        targets=list(target.targets),
        target_groups=target_groups,
        reason=intent.reason,
        target_snapshots=target_snapshots,
    )
    return copied.ref


# ---------------------------------------------------------------------------
# Dispersal simultaneous bounce & discard intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DispersalBounceIntent:
    actor: str
    stack_ref: str
    entries: tuple[tuple[str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("DispersalBounceIntent requires nonempty identities")


def execute_dispersal_bounce_intent(sink: Any, intent: DispersalBounceIntent) -> tuple[str, ...]:
    """Return all chosen nonland permanents to their owners' hands simultaneously."""
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Dispersal bounce requires its current resolving spell")
    changes: list[tuple[str, str]] = []
    moved_refs: list[str] = []
    by_ref = {card.ref: card for card in sink.state.cards.values()}
    seen_oids: set[str] = set()
    for ref, expected_logical in intent.entries:
        card = by_ref.get(ref)
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.logical_object_id != expected_logical
            or card.object_id in seen_oids
        ):
            continue
        seen_oids.add(card.object_id)
        changes.append((card.object_id, "hand"))
        moved_refs.append(ref)
    if changes:
        ZoneTransitionOwner(sink).move_cards_simultaneously(
            changes,
            reason=intent.reason,
            log=True,
            publish_events=True,
        )
    return tuple(moved_refs)


@dataclass(frozen=True, slots=True)
class DispersalDiscardIntent:
    actor: str
    stack_ref: str
    entries: tuple[tuple[str, str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("DispersalDiscardIntent requires nonempty identities")


def execute_dispersal_discard_intent(sink: Any, intent: DispersalDiscardIntent) -> tuple[str, ...]:
    """Discard all privately chosen hand cards simultaneously (CR 701.9, Scryfall 2018-10-05)."""
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Dispersal discard requires its current resolving spell")
    changes: list[tuple[str, str]] = []
    transition_kinds: dict[str, ZoneTransitionKind] = {}
    moved_refs: list[str] = []
    by_ref = {card.ref: card for card in sink.state.cards.values()}
    seen_oids: set[str] = set()
    for seat, ref, expected_logical in intent.entries:
        card = by_ref.get(ref)
        if (
            card is None
            or card.zone != "hand"
            or card.owner != seat
            or card.logical_object_id != expected_logical
            or card.object_id in seen_oids
        ):
            continue
        seen_oids.add(card.object_id)
        changes.append((card.object_id, "graveyard"))
        transition_kinds[card.object_id] = ZoneTransitionKind.DISCARD
        moved_refs.append(ref)
    if changes:
        ZoneTransitionOwner(sink).move_cards_simultaneously(
            changes,
            reason=intent.reason,
            log=True,
            publish_events=True,
            transition_kinds=transition_kinds,
        )
    return tuple(moved_refs)


# ---------------------------------------------------------------------------
# The Grim Captain's Locker grant escape intent & handler
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LockerGrantEscapeIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    mana_cost: str
    exile_count: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.mana_cost, self.reason)
        ):
            raise SemanticNodeError("LockerGrantEscapeIntent requires nonempty identities")
        if type(self.exile_count) is not int or self.exile_count != LOCKER_ESCAPE_EXILE_COUNT:
            raise SemanticNodeError("Locker escape exile_count must be 4")


@dataclass(frozen=True, slots=True)
class LockerGrantEscapeHandler:
    operation: str = LOCKER_GRANT_ESCAPE_OP
    handler_id: str = LOCKER_GRANT_ESCAPE_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.escape_grant"
    rule_references: tuple[str, ...] = ("611.2c", "702.138")
    capability_dependencies: tuple[str, ...] = LOCKER_GRANT_ESCAPE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Grim Captain's Locker grant requires a resolving ability")
        actor = context.query.require_active_seat(str(effect.get("_controller") or context.actor))
        src_oid = effect.get("_source_object_id")
        src_lid = effect.get("_source_logical_object_id")
        mana_cost = str(effect.get("mana_cost") or LOCKER_ESCAPE_MANA_COST)
        exile_count = effect.get("exile_count", LOCKER_ESCAPE_EXILE_COUNT)
        if mana_cost != LOCKER_ESCAPE_MANA_COST or exile_count != LOCKER_ESCAPE_EXILE_COUNT:
            raise SemanticNodeError("Locker escape cost must be {3}{B} and exile 4 other cards")
        return IntentPlan(
            self.operation,
            self.handler_id,
            (
                LockerGrantEscapeIntent(
                    actor=actor,
                    stack_ref=context.source.stack_ref,
                    source_object_id=src_oid if isinstance(src_oid, str) and src_oid else None,
                    source_logical_object_id=src_lid if isinstance(src_lid, str) and src_lid else None,
                    mana_cost=mana_cost,
                    exile_count=exile_count,
                    reason=context.default_reason,
                ),
            ),
        )


def execute_locker_grant_escape_intent(sink: Any, intent: LockerGrantEscapeIntent) -> tuple[str, ...]:
    """Snapshot current creature cards in controller's graveyard and grant Escape until cleanup (CR 611.2c)."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("The Grim Captain's Locker requires its current resolving ability")
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return ()
    existing = [
        dict(entry)
        for entry in (player.stats.get(LOCKER_ESCAPE_STATS_FIELD) or ())
        if isinstance(entry, Mapping) and entry.get("turn_sequence") == sink.state.turn_sequence
    ]
    granted_refs: list[str] = []
    for object_id in list(player.zones["graveyard"]):
        card = sink.state.cards.get(object_id)
        if card is None or card.zone != "graveyard" or card.owner != intent.actor:
            continue
        effective = sink._effective_card_data(card)
        types, _, _ = sink._type_parts(str(effective.get("type_line") or ""))
        if "creature" not in types:
            continue
        existing.append(
            {
                "schema_version": 1,
                "turn_sequence": sink.state.turn_sequence,
                "source_object_id": intent.source_object_id or "",
                "source_logical_object_id": intent.source_logical_object_id or "",
                "stack_ref": intent.stack_ref,
                "target_object_id": card.object_id,
                "target_logical_object_id": card.logical_object_id,
                "mana_cost": intent.mana_cost,
                "exile_count": intent.exile_count,
            }
        )
        granted_refs.append(card.ref)
    player.stats[LOCKER_ESCAPE_STATS_FIELD] = existing
    sink._log(
        intent.actor,
        "graveyard.grant_escape",
        f"Granted Escape—{intent.mana_cost}, Exile {intent.exile_count} other cards to {len(granted_refs)} creature card(s).",
        {"cards": granted_refs, "mana_cost": intent.mana_cost, "exile_count": intent.exile_count, "reason": intent.reason},
        importance=2,
    )
    return tuple(granted_refs)


# ---------------------------------------------------------------------------
# Registries & dispatcher
# ---------------------------------------------------------------------------

P2_B1_19_HANDLERS = (
    CaseVisageSolveHandler(),
    CaseVisageCopySpellHandler(),
    LockerGrantEscapeHandler(),
)

P2_B1_19_INTENT_TYPES = (
    CaseVisageSolveIntent,
    CaseVisageCopySpellIntent,
    DispersalBounceIntent,
    DispersalDiscardIntent,
    LockerGrantEscapeIntent,
)


def execute_p2_b1_19_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, CaseVisageSolveIntent):
        return intent.actor, execute_case_visage_solve_intent(sink, intent)
    if isinstance(intent, CaseVisageCopySpellIntent):
        return intent.actor, execute_case_visage_copy_spell_intent(sink, intent)
    if isinstance(intent, DispersalBounceIntent):
        return intent.actor, execute_dispersal_bounce_intent(sink, intent)
    if isinstance(intent, DispersalDiscardIntent):
        return intent.actor, execute_dispersal_discard_intent(sink, intent)
    if isinstance(intent, LockerGrantEscapeIntent):
        return intent.actor, execute_locker_grant_escape_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_19 intent {type(intent).__name__}")


__all__ = [
    "CASE_VISAGE_CAN_SOLVE_FIELD",
    "CASE_VISAGE_COPY_CAPABILITY",
    "CASE_VISAGE_COPY_HANDLER_ID",
    "CASE_VISAGE_COPY_OP",
    "CASE_VISAGE_COPY_RUNTIME_DEPS",
    "CASE_VISAGE_COPY_TEMPLATE_ID",
    "CASE_VISAGE_NAME",
    "CASE_VISAGE_ORACLE_ID",
    "CASE_VISAGE_SOLVED_ANNOTATION",
    "CASE_VISAGE_SOLVED_NONLEG_CAST_FIELD",
    "CASE_VISAGE_SOLVE_CAPABILITY",
    "CASE_VISAGE_SOLVE_HANDLER_ID",
    "CASE_VISAGE_SOLVE_OP",
    "CASE_VISAGE_SOLVE_RUNTIME_DEPS",
    "CASE_VISAGE_SOLVE_TEMPLATE_ID",
    "CASE_VISAGE_SOLVE_THRESHOLD",
    "CASE_VISAGE_UPKEEP_TEMPLATE_ID",
    "CaseVisageCopySpellHandler",
    "CaseVisageCopySpellIntent",
    "CaseVisageSolveHandler",
    "CaseVisageSolveIntent",
    "DISCOVERY_DISPERSAL_NAME",
    "DISCOVERY_DISPERSAL_ORACLE_ID",
    "DISCOVERY_TEMPLATE_ID",
    "DISPERSAL_CAPABILITY",
    "DISPERSAL_HANDLER_ID",
    "DISPERSAL_OP",
    "DISPERSAL_RUNTIME_DEPS",
    "DISPERSAL_TEMPLATE_ID",
    "DispersalBounceIntent",
    "DispersalDiscardIntent",
    "LOCKER_ESCAPE_EXILE_COUNT",
    "LOCKER_ESCAPE_MANA_COST",
    "LOCKER_ESCAPE_ORACLE_LINE",
    "LOCKER_ESCAPE_STATS_FIELD",
    "LOCKER_ESCAPE_USE_FIELD",
    "LOCKER_GRANT_ESCAPE_CAPABILITY",
    "LOCKER_GRANT_ESCAPE_HANDLER_ID",
    "LOCKER_GRANT_ESCAPE_OP",
    "LOCKER_GRANT_ESCAPE_RUNTIME_DEPS",
    "LOCKER_GRANT_ESCAPE_TEMPLATE_ID",
    "LOCKER_NAME",
    "LOCKER_ORACLE_ID",
    "LOCKER_SURVEIL_TEMPLATE_ID",
    "LockerGrantEscapeHandler",
    "LockerGrantEscapeIntent",
    "P2_B1_19_CAPABILITIES",
    "P2_B1_19_HANDLERS",
    "P2_B1_19_INTENT_TYPES",
    "P2_B1_19_OPS",
    "P2_B1_19_ORACLE_IDS",
    "bind_p2_b1_19_effect",
    "case_visage_can_solve",
    "case_visage_solved_nonlegendary_cast",
    "execute_case_visage_copy_spell_intent",
    "execute_case_visage_solve_intent",
    "execute_dispersal_bounce_intent",
    "execute_dispersal_discard_intent",
    "execute_locker_grant_escape_intent",
    "execute_p2_b1_19_intent",
    "is_case_solved",
    "locker_escape_base_options",
    "locker_escape_grants_for_card",
    "locker_escape_spec",
    "validate_locker_escape_option",
]
