"""Stage B semantic choice handlers for ``p2-sb-22`` (``p2-b2-07``).

1. ``UnexplainedAbsenceChoiceHandler`` — Caster chooses up to one target nonland
   permanent each active player controls (in APNAP order, respecting hexproof/shroud),
   then exiles them simultaneously and each controller cloaks the top card of their
   library in APNAP order.
2. ``NacatlWarPrideAttackChoiceHandler`` — Counts creatures defending player controls
   at resolution. In 1v1 (or when X == 0), auto-continues with no prompt. In multiplayer
   with multiple attackable opponents, lets the controller choose which opponent each
   attacking token copy attacks (Scryfall 2007-05-01).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.p2_b2_07_runtime import (
    NACATL_ATTACK_HANDLER_ID,
    NACATL_ATTACK_OP,
    NACATL_ATTACK_RUNTIME_DEPS,
    NACATL_LKI_SNAPSHOT_CONTEXT,
    NacatlWarPrideAttackIntent,
    UNEXPLAINED_ABSENCE_HANDLER_ID,
    UNEXPLAINED_ABSENCE_OP,
    UNEXPLAINED_ABSENCE_RUNTIME_DEPS,
    UnexplainedAbsenceExileCloakIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _apnap_seats_from_query(query: Any) -> tuple[str, ...]:
    active = tuple(query.active_seats)
    if not active:
        return ()
    active_player = getattr(query, "active_player", None)
    if active_player in active:
        idx = active.index(active_player)
        return tuple(active[idx:] + active[:idx])
    return active


def _eligible_nonland_permanents(query: Any, owner_seat: str, caster: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != owner_seat:
            continue
        types = {str(t).casefold() for t in row.types}
        if "land" in types:
            continue
        keywords = {str(k).casefold() for k in row.keywords}
        if "shroud" in keywords:
            continue
        if "hexproof" in keywords and row.controller != caster:
            continue
        result[row.ref] = row.logical_object_id
    return result


def _unexplained_next_step(
    *,
    effect: Mapping[str, Any],
    remaining_seats: list[str],
    chosen_so_far: list[list[str]],
    query: Any,
    actor: str,
    stack_ref: str,
    reason: str,
) -> SemanticChoicePreparation | SemanticChoiceCompletion:
    while remaining_seats:
        seat = remaining_seats[0]
        if seat not in query.active_seats:
            remaining_seats = remaining_seats[1:]
            continue
        eligible = _eligible_nonland_permanents(query, seat, actor)
        if not eligible:
            remaining_seats = remaining_seats[1:]
            continue
        legal_refs = tuple(sorted(eligible))
        cont = FrozenMap({
            **dict(effect),
            "_caster": actor,
            "_current_seat": seat,
            "_remaining_seats": remaining_seats[1:],
            "_chosen_so_far": chosen_so_far,
            "_current_candidates": FrozenMap(eligible),
            "_stack_label": reason,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose up to one target nonland permanent controlled by player {seat} "
                    f"to exile (its controller will cloak the top card of their library)."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
                public_context=FrozenMap({"target_player": seat}),
            ),
            continuation_effect=cont,
        )

    targets = tuple((entry[0], entry[1], entry[2]) for entry in chosen_so_far)
    intent = UnexplainedAbsenceExileCloakIntent(
        actor=actor,
        stack_ref=stack_ref,
        targets=targets,
        reason=reason,
    )
    if not targets:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(reason="No nonland permanent chosen to exile."),
            preparation_intents=(intent,),
        )
    return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class UnexplainedAbsenceChoiceHandler:
    operation: str = UNEXPLAINED_ABSENCE_OP
    handler_id: str = UNEXPLAINED_ABSENCE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "115.1", "701.58", "708.2")
    capability_dependencies: tuple[str, ...] = UNEXPLAINED_ABSENCE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b2_07_version",
        "_caster",
        "_current_seat",
        "_remaining_seats",
        "_chosen_so_far",
        "_current_candidates",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "target_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("UnexplainedAbsenceExileCloakIntent",)
    replay_fixture: str = "unexplained-absence"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_22",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if "_remaining_seats" in effect:
            actor = str(effect.get("_caster") or context.actor)
            seats = list(effect.get("_remaining_seats") or ())
            chosen_so_far = [list(entry) for entry in (effect.get("_chosen_so_far") or ())]
            reason = str(effect.get("_stack_label") or context.stack_label or "Unexplained Absence")
            # If this effect was already prepared as a continuation for a specific player,
            # emit its request directly without skipping `_current_seat`.
            current_seat = effect.get("_current_seat")
            current_candidates = effect.get("_current_candidates")
            if type(current_seat) is str and isinstance(current_candidates, Mapping) and current_candidates:
                legal_refs = tuple(sorted(current_candidates))
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"Choose up to one target nonland permanent controlled by player {current_seat} "
                            f"to exile (its controller will cloak the top card of their library)."
                        ),
                        choice=ObjectChoice(
                            "cards",
                            legal_refs,
                            ("battlefield",),
                            minimum=0,
                            maximum=1,
                            optional=True,
                        ),
                        public_context=FrozenMap({"target_player": current_seat}),
                    ),
                    continuation_effect=FrozenMap({**dict(effect), "_stack_label": reason}),
                )
        else:
            actor = context.actor
            seats = list(_apnap_seats_from_query(context.query))
            chosen_so_far = []
            reason = str(context.stack_label or "Unexplained Absence")
        step = _unexplained_next_step(
            effect=effect,
            remaining_seats=seats,
            chosen_so_far=chosen_so_far,
            query=context.query,
            actor=actor,
            stack_ref=context.stack_ref,
            reason=reason,
        )
        if isinstance(step, SemanticChoiceCompletion):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No eligible nonland permanent to exile."),
                preparation_intents=step.intents,
            )
        return step

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_caster")
        current_seat = effect.get("_current_seat")
        candidates = effect.get("_current_candidates")
        remaining = list(effect.get("_remaining_seats") or ())
        chosen_so_far = [list(entry) for entry in (effect.get("_chosen_so_far") or ())]
        reason = str(effect.get("_stack_label") or "Unexplained Absence")
        if (
            type(actor) is not str
            or actor not in query.active_seats
            or type(current_seat) is not str
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Unexplained Absence continuation is malformed")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one nonland permanent per player")
        if selected:
            ref = selected[0]
            if type(ref) is not str or ref not in candidates:
                raise SemanticChoiceError(f"Permanent {ref!r} is not a legal target for player {current_seat}")
            chosen_so_far.append([ref, str(candidates[ref]), current_seat])

        next_step = _unexplained_next_step(
            effect=effect,
            remaining_seats=remaining,
            chosen_so_far=chosen_so_far,
            query=query,
            actor=actor,
            stack_ref=continuation.stack_ref,
            reason=reason,
        )
        if isinstance(next_step, SemanticChoiceCompletion):
            return next_step
        if next_step.request is None:
            return SemanticChoiceCompletion(intents=next_step.preparation_intents)
        return SemanticChoiceCompletion(prepend_effects=(next_step.continuation_effect,))


def _count_defender_creatures_from_query(query: Any, defender: str) -> int:
    count = 0
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != defender:
            continue
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            count += 1
    return count


def _attackable_opponents_from_query(query: Any, controller: str) -> tuple[str, ...]:
    seats = _apnap_seats_from_query(query)
    return tuple(seat for seat in seats if seat != controller)


@dataclass(frozen=True, slots=True)
class NacatlWarPrideAttackChoiceHandler:
    operation: str = NACATL_ATTACK_OP
    handler_id: str = NACATL_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "603.7", "608.2h", "707.2")
    capability_dependencies: tuple[str, ...] = NACATL_ATTACK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b2_07_version",
        "player",
        "defending_player",
        "source_object_id",
        "source_ref",
        "source_logical_object_id",
        NACATL_LKI_SNAPSHOT_CONTEXT,
        "_token_total",
        "_assigned_opponents",
        "_legal_opponents",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "token_index",
        "token_total",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("NacatlWarPrideAttackIntent",)
    replay_fixture: str = "nacatl-war-pride"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_22",)

    def _build_intent(
        self,
        *,
        actor: str,
        stack_ref: str,
        effect: Mapping[str, Any],
        assignments: tuple[str, ...],
        reason: str,
    ) -> NacatlWarPrideAttackIntent:
        raw_snap = effect.get(NACATL_LKI_SNAPSHOT_CONTEXT)
        frozen_snap = FrozenMap(thaw_value(raw_snap)) if isinstance(raw_snap, Mapping) else None
        return NacatlWarPrideAttackIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=str(effect.get("source_object_id") or ""),
            source_ref=str(effect.get("source_ref") or ""),
            source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
            defending_player=str(effect.get("defending_player") or ""),
            attacking_assignments=assignments,
            copy_snapshot=frozen_snap,
            reason=reason,
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or context.actor)
        defender = str(effect.get("defending_player") or "")
        reason = str(effect.get("_stack_label") or context.stack_label or "Nacatl War-Pride")
        if actor != context.actor or actor not in context.query.active_seats:
            raise SemanticChoiceError("Nacatl War-Pride attack effect has invalid controller")

        if "_token_total" in effect:
            total = int(effect["_token_total"])
            assigned = list(effect.get("_assigned_opponents") or ())
            opponents = tuple(effect.get("_legal_opponents") or ())
            if len(assigned) >= total or len(opponents) <= 1:
                final = tuple(assigned) if len(assigned) == total else (defender,) * total
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="All Nacatl War-Pride token attackers assigned."),
                    preparation_intents=(
                        self._build_intent(
                            actor=actor,
                            stack_ref=context.stack_ref,
                            effect=effect,
                            assignments=final,
                            reason=reason,
                        ),
                    ),
                )
            token_index = len(assigned) + 1
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"Choose which opponent Nacatl War-Pride token {token_index} of {total} enters attacking.",
                    choice=ScalarChoice(field_name="player", legal_values=opponents),
                    public_context=FrozenMap({"token_index": token_index, "token_total": total}),
                ),
                continuation_effect=FrozenMap({**dict(effect), "_stack_label": reason}),
            )

        total = _count_defender_creatures_from_query(context.query, defender)
        if total <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Defending player controls no creatures."),
            )
        opponents = _attackable_opponents_from_query(context.query, actor)
        if len(opponents) <= 1:
            target = opponents[0] if opponents else defender
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"Creating {total} attacking Nacatl War-Pride token(s)."),
                preparation_intents=(
                    self._build_intent(
                        actor=actor,
                        stack_ref=context.stack_ref,
                        effect=effect,
                        assignments=(target,) * total,
                        reason=reason,
                    ),
                ),
            )
        cont = FrozenMap({
            **dict(effect),
            "_token_total": total,
            "_assigned_opponents": [],
            "_legal_opponents": list(opponents),
            "_stack_label": reason,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose which opponent Nacatl War-Pride token 1 of {total} enters attacking.",
                choice=ScalarChoice(field_name="player", legal_values=opponents),
                public_context=FrozenMap({"token_index": 1, "token_total": total}),
            ),
            continuation_effect=cont,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = str(effect.get("player") or "")
        total = effect.get("_token_total")
        assigned = list(effect.get("_assigned_opponents") or ())
        opponents = tuple(effect.get("_legal_opponents") or ())
        reason = str(effect.get("_stack_label") or "Nacatl War-Pride")
        if (
            actor not in query.active_seats
            or type(total) is not int
            or total < 1
            or not opponents
        ):
            raise SemanticChoiceError("Nacatl War-Pride continuation is malformed")
        choice = response.get("player")
        if type(choice) is not str or choice not in opponents:
            raise SemanticChoiceError(f"Opponent {choice!r} is not a legal attacking target")
        assigned.append(choice)
        if len(assigned) < total:
            next_effect = FrozenMap({
                **dict(effect),
                "_assigned_opponents": assigned,
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))
        return SemanticChoiceCompletion(
            intents=(
                self._build_intent(
                    actor=actor,
                    stack_ref=continuation.stack_ref,
                    effect=effect,
                    assignments=tuple(assigned),
                    reason=reason,
                ),
            )
        )


__all__ = [
    "NacatlWarPrideAttackChoiceHandler",
    "UnexplainedAbsenceChoiceHandler",
]
