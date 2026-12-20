"""Consolidated P2 Stage B choices module: p2_combat_triggers_01_choices.

Bundles: p2_b2_07_choices, p2_b3_12_choices, p2_b3_25_choices, p2_b5_06_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.p2_combat_triggers_12_runtime import (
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
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_combat_triggers_08_runtime import (
    COMMON_GOAL_CAPABILITY,
    COMMON_GOAL_HANDLER_ID,
    COMMON_GOAL_NAME,
    COMMON_GOAL_OP,
    COMMON_GOAL_TARGET_HANDLER_ID,
    COMMON_GOAL_TARGET_OP,
    DATHON_CAPABILITY,
    DATHON_HANDLER_ID,
    DATHON_MODE_SHAKA,
    DATHON_MODE_TEMBA,
    DATHON_MODES,
    DATHON_NAME,
    DATHON_OP,
    DATHON_SHAKA_HANDLER_ID,
    DATHON_SHAKA_OP,
    DATHON_TEMBA_HANDLER_ID,
    DATHON_TEMBA_OP,
    CommonGoalIntent,
    DathonShakaIntent,
    DathonTembaIntent,
    _current_turn_sequence,
    _opponents_in_apnap_order,
    legal_all_creatures,
    legal_controlled_creatures,
    legal_nontoken_artifacts_or_enchantments,
    legal_opponent_creatures,
)


# === p2_b2_07_choices ===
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


# === p2_b3_12_choices ===
P2_B3_12_CHOICE_HANDLERS: tuple[Any, ...] = ()


# === p2_b3_25_choices ===
P2_B3_25_CHOICE_HANDLERS: tuple[Any, ...] = ()


# === p2_b5_06_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for item in response:
            s = str(item) if item is not None else ""
            if s and s not in out:
                out.append(s)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "source_refs",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("mode", "value", "choice", "selected"):
            if key in response and isinstance(response[key], str):
                return response[key]
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Common Goal — step 1: choose 1 or 2 creatures you control
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CommonGoalChoiceHandler:
    operation: str = COMMON_GOAL_OP
    handler_id: str = COMMON_GOAL_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.bite.multi_source"
    rule_references: tuple[str, ...] = ("120.3", "120.8", "608.2b")
    capability_dependencies: tuple[str, ...] = (COMMON_GOAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "source_refs",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "common_goal_choose_sources"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_own = legal_controlled_creatures(context, actor)
        legal_opp = legal_opponent_creatures(context, actor)

        if "source_refs" in effect and "target_ref" in effect:
            source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
            target_ref = _extract_optional_ref(effect.get("target_ref"), "target_ref")
            if source_refs and (len(source_refs) > 2 or any(r not in legal_own for r in source_refs)):
                raise SemanticChoiceError(
                    f"Illegal source creatures for {COMMON_GOAL_NAME}: {source_refs}"
                )
            if target_ref is not None and target_ref not in legal_opp:
                raise SemanticChoiceError(
                    f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
                )
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=source_refs,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": source_refs,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        if not legal_own or not legal_opp:
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=(),
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": (),
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        if "source_refs" in effect:
            source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
            if not source_refs or len(source_refs) > 2 or any(r not in legal_own for r in source_refs):
                raise SemanticChoiceError(
                    f"Illegal source creatures for {COMMON_GOAL_NAME}: {source_refs}"
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="proceed_to_opponent_target",
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": COMMON_GOAL_TARGET_OP,
                                "p2_b5_06_version": 1,
                                "_actor": actor,
                                "_source_ref": source_ref,
                                "source_refs": source_refs,
                            }
                        ),
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one or two target creatures you control for {COMMON_GOAL_NAME}.",
            choice=ObjectChoice(
                field_name="source_refs",
                legal_refs=legal_own,
                zones=("battlefield",),
                minimum=1,
                maximum=min(2, len(legal_own)),
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMMON_GOAL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_own,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": COMMON_GOAL_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_own = legal_controlled_creatures(context, actor)
        chosen = _extract_refs(response, "source_refs")
        if not chosen or len(chosen) > 2 or any(r not in legal_own for r in chosen):
            raise SemanticChoiceError(
                f"Illegal source creatures for {COMMON_GOAL_NAME}: {chosen}"
            )
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
            legal_opp = legal_opponent_creatures(context, actor)
            if target_ref not in legal_opp:
                raise SemanticChoiceError(
                    f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
                )
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=chosen,
                target_ref=target_ref,
                turn_sequence=_current_turn_sequence(context),
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": COMMON_GOAL_TARGET_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": chosen,
                    }
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Common Goal — step 2: choose target creature an opponent controls
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CommonGoalTargetChoiceHandler:
    operation: str = COMMON_GOAL_TARGET_OP
    handler_id: str = COMMON_GOAL_TARGET_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.bite.multi_source.target"
    rule_references: tuple[str, ...] = ("120.3", "120.8", "608.2b")
    capability_dependencies: tuple[str, ...] = (COMMON_GOAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "source_refs",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "source_refs",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "common_goal_choose_target"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME} (target)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
        turn_seq = _current_turn_sequence(context)
        legal_opp = legal_opponent_creatures(context, actor)

        if "target_ref" in effect:
            target_ref = _extract_optional_ref(effect.get("target_ref"), "target_ref")
            if target_ref is not None and target_ref not in legal_opp:
                raise SemanticChoiceError(
                    f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
                )
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=source_refs,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_TARGET_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": source_refs,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_opponent_target",
                    prepend_effects=(),
                ),
            )

        if not legal_opp:
            intent = CommonGoalIntent(
                actor=actor,
                source_ref=source_ref,
                source_refs=source_refs,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": COMMON_GOAL_TARGET_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "source_refs": source_refs,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature an opponent controls for {COMMON_GOAL_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_opp,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COMMON_GOAL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "source_refs": source_refs,
                    "legal_refs": legal_opp,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": COMMON_GOAL_TARGET_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "source_refs": source_refs,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {COMMON_GOAL_NAME} (target)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_refs = _extract_refs(effect.get("source_refs"), "source_refs")
        legal_opp = legal_opponent_creatures(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal_opp:
            raise SemanticChoiceError(
                f"Illegal target creature for {COMMON_GOAL_NAME}: {target_ref}"
            )
        intent = CommonGoalIntent(
            actor=actor,
            source_ref=source_ref,
            source_refs=source_refs,
            target_ref=target_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Dathon and Picard at El-Adrel — modal choice
# ---------------------------------------------------------------------------

def _mode_followup_effects(
    mode: str,
    actor: str,
    source_ref: str,
    context: Any,
    *,
    target_ref: str | None = None,
) -> tuple[FrozenMap, ...]:
    if mode == DATHON_MODE_TEMBA:
        payload: dict[str, Any] = {
            "op": DATHON_TEMBA_OP,
            "p2_b5_06_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if target_ref is not None:
            payload["target_ref"] = target_ref
        return (FrozenMap(payload),)
    if mode == DATHON_MODE_SHAKA:
        opponents = _opponents_in_apnap_order(context, actor)
        return tuple(
            FrozenMap(
                {
                    "op": DATHON_SHAKA_OP,
                    "p2_b5_06_version": 1,
                    "_actor": opp,
                    "_controller": actor,
                    "_source_ref": source_ref,
                }
            )
            for opp in opponents
        )
    raise SemanticChoiceError(f"Unsupported mode for {DATHON_NAME}: {mode}")


@dataclass(frozen=True, slots=True)
class DathonModeChoiceHandler:
    operation: str = DATHON_OP
    handler_id: str = DATHON_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal.choose_one"
    rule_references: tuple[str, ...] = ("101.4", "608.2", "700.2")
    capability_dependencies: tuple[str, ...] = (DATHON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "mode",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "modes",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "dathon_choose_mode"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        if "mode" in effect and effect.get("mode"):
            mode = str(effect["mode"])
            if mode not in DATHON_MODES:
                raise SemanticChoiceError(f"Illegal mode for {DATHON_NAME}: {mode}")
            target_ref = (
                str(effect["target_ref"])
                if effect.get("target_ref")
                else None
            )
            followup = _mode_followup_effects(
                mode, actor, source_ref, context, target_ref=target_ref
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="presupplied_mode",
                    prepend_effects=followup,
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one mode for {DATHON_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=DATHON_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DATHON_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": DATHON_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DATHON_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mode = _extract_mode(response)
        if mode not in DATHON_MODES:
            raise SemanticChoiceError(f"Illegal mode for {DATHON_NAME}: {mode}")
        target_ref = (
            str(effect["target_ref"])
            if effect.get("target_ref")
            else None
        )
        followup = _mode_followup_effects(
            mode, actor, source_ref, context, target_ref=target_ref
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=followup)


# ---------------------------------------------------------------------------
# 4. Dathon — Mode 1: Temba, His Arms Wide (+3/+3 and trample until EOT)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DathonTembaChoiceHandler:
    operation: str = DATHON_TEMBA_OP
    handler_id: str = DATHON_TEMBA_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_trample_eot"
    rule_references: tuple[str, ...] = ("400.7", "613.4c")
    capability_dependencies: tuple[str, ...] = (DATHON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "dathon_temba_pump_trample"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Temba)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_all_creatures(context)

        if "target_ref" in effect:
            target_ref = _extract_optional_ref(effect.get("target_ref"), "target_ref")
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {DATHON_NAME} (Temba): {target_ref}"
                )
            intent = DathonTembaIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_TEMBA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DathonTembaIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_TEMBA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature to get +3/+3 and gain trample ({DATHON_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DATHON_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DATHON_TEMBA_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Temba)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_all_creatures(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {DATHON_NAME} (Temba): {target_ref}"
            )
        intent = DathonTembaIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Dathon — Mode 2: Shaka, When the Walls Fell (opponent sacrifices)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DathonShakaChoiceHandler:
    operation: str = DATHON_SHAKA_OP
    handler_id: str = DATHON_SHAKA_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.each_opponent_sacrifice_nontoken"
    rule_references: tuple[str, ...] = ("101.4", "608.2", "701.17")
    capability_dependencies: tuple[str, ...] = (DATHON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_06_version",
        "_actor",
        "_controller",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "opponent",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
    )
    replay_fixture: str = "dathon_shaka_sacrifice"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Shaka)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_nontoken_artifacts_or_enchantments(context, actor)

        if "card_ref" in effect:
            card_ref = _extract_optional_ref(effect.get("card_ref"), "card_ref")
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal sacrifice choice for {DATHON_NAME} (Shaka): {card_ref}"
                )
            intent = DathonShakaIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_SHAKA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_sacrifice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DathonShakaIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DATHON_SHAKA_OP,
                        "p2_b5_06_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_nontoken_artifact_or_enchantment",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose a nontoken artifact or enchantment you control to sacrifice "
                f"({DATHON_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DATHON_NAME,
                    "source_ref": source_ref,
                    "opponent": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DATHON_SHAKA_OP,
                    "p2_b5_06_version": 1,
                    "_actor": actor,
                    "_controller": controller,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_06_version for {DATHON_NAME} (Shaka)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_nontoken_artifacts_or_enchantments(context, actor)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is None or card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal sacrifice choice for {DATHON_NAME} (Shaka): {card_ref}"
            )
        intent = DathonShakaIntent(
            actor=actor,
            controller=controller,
            source_ref=source_ref,
            card_ref=card_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_06_CHOICE_HANDLERS = (
    CommonGoalChoiceHandler(),
    CommonGoalTargetChoiceHandler(),
    DathonModeChoiceHandler(),
    DathonTembaChoiceHandler(),
    DathonShakaChoiceHandler(),
)


__all__ = [
    "NacatlWarPrideAttackChoiceHandler",
    "UnexplainedAbsenceChoiceHandler",
]
