"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-64`` (``p2-b3-04``).

1. ``WarDoctorAttackTargetChoiceHandler`` — Selects any legal target (active
   player, or unphased creature/planeswalker/battle without shroud / opponent
   hexproof) for The War Doctor's attack trigger, then emits
   ``WarDoctorAttackDamageIntent`` carrying the LKI time counter count
   (Scryfall ruling 68814).
2. ``ThisIsHowItEndsChoiceHandler`` — Multi-phase handler with
   ``requires_round_responder = True``:
   - Phase ``"target"``: validates/selects target creature, emits
     ``ThisIsHowItEndsShuffleTargetIntent``, and advances to ``"villainous"``.
   - Phase ``"villainous"``: target creature's owner chooses
     ``"lose_5_life"`` or ``"shuffle_another_creature"`` (both options are
     always legal per Scryfall ruling 26641).
   - Phase ``"choose_second"``: if the owner chose ``"shuffle_another_creature"``
     and owns at least one other unphased creature on the battlefield, the
     owner chooses which one to shuffle into their library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_04_runtime import (
    THE_WAR_DOCTOR_ATTACK_DEPS,
    THE_WAR_DOCTOR_ATTACK_HANDLER_ID,
    THE_WAR_DOCTOR_ATTACK_OP,
    THE_WAR_DOCTOR_TIME_COUNTER_DEPS,
    THE_WAR_DOCTOR_TIME_COUNTER_OP,
    THIS_IS_HOW_IT_ENDS_DEPS,
    THIS_IS_HOW_IT_ENDS_HANDLER_ID,
    THIS_IS_HOW_IT_ENDS_OP,
    THIS_IS_HOW_IT_ENDS_OPTIONS,
    ThisIsHowItEndsLifeLossIntent,
    ThisIsHowItEndsShuffleSecondIntent,
    ThisIsHowItEndsShuffleTargetIntent,
    WarDoctorAttackDamageIntent,
    WarDoctorTimeCounterIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# Query helpers (read-only over SemanticChoiceQuery)
# ---------------------------------------------------------------------------

def _row_types(row: Any) -> set[str]:
    raw_types = getattr(row, "types", None)
    if raw_types:
        return {str(t).casefold() for t in raw_types}
    tl = str(getattr(row, "type_line", "") or "")
    if tl:
        types, _, _ = type_parts(tl)
        return {str(t).casefold() for t in types}
    return set()


def _row_keywords(row: Any) -> set[str]:
    kws = getattr(row, "keywords", None) or ()
    return {str(k).casefold() for k in kws}


def _battlefield_rows(query: Any) -> list[Any]:
    objs_fn = getattr(query, "objects", None)
    if objs_fn is None:
        return []
    rows = objs_fn(zones=("battlefield",), include_phased_out=False) if callable(objs_fn) else objs_fn
    result: list[Any] = []
    for row in rows:
        if getattr(row, "zone", None) == "battlefield" and not getattr(row, "phased_out", False):
            result.append(row)
    return result


def _row_by_ref(query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    for row in _battlefield_rows(query):
        if getattr(row, "ref", None) == ref or getattr(row, "object_id", None) == ref:
            return row
    return None


def _is_legal_creature_row(row: Any, *, actor: str) -> bool:
    if row is None or getattr(row, "zone", None) != "battlefield" or getattr(row, "phased_out", False):
        return False
    if "creature" not in _row_types(row):
        return False
    kws = _row_keywords(row)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and getattr(row, "controller", None) != actor:
        return False
    return True


def _is_legal_any_target_row(row: Any, *, actor: str) -> bool:
    if row is None or getattr(row, "zone", None) != "battlefield" or getattr(row, "phased_out", False):
        return False
    if not (_row_types(row) & {"creature", "planeswalker", "battle"}):
        return False
    kws = _row_keywords(row)
    if "shroud" in kws:
        return False
    if "hexproof" in kws and getattr(row, "controller", None) != actor:
        return False
    return True


def _other_owned_creature_rows(
    query: Any,
    *,
    owner: str,
    excluded_logical: str | None,
) -> list[Any]:
    result: list[Any] = []
    for row in _battlefield_rows(query):
        if getattr(row, "owner", None) != owner:
            continue
        if excluded_logical and getattr(row, "logical_object_id", None) == excluded_logical:
            continue
        if "creature" in _row_types(row):
            result.append(row)
    return result


def _make_war_doctor_intent(
    effect: Mapping[str, Any],
    *,
    actor: str,
    stack_ref: str,
    target_kind: str,
    target_id: str,
    target_logical: str | None,
) -> WarDoctorAttackDamageIntent:
    return WarDoctorAttackDamageIntent(
        actor=actor,
        stack_ref=stack_ref,
        source_object_id=str(effect.get("_source_object_id") or ""),
        source_ref=str(effect.get("_source_ref") or ""),
        source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
        target_kind=target_kind,
        target_id=target_id,
        expected_target_logical_id=target_logical,
        lki_time_counters=int(effect.get("_lki_time_counters") or 0),
    )


# ---------------------------------------------------------------------------
# 1. The War Doctor — attack trigger target selection + LKI damage + death exile
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WarDoctorAttackTargetChoiceHandler:
    operation: str = THE_WAR_DOCTOR_ATTACK_OP
    handler_id: str = THE_WAR_DOCTOR_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 603.2", "CR 608.2h", "CR 614.1")
    capability_dependencies: tuple[str, ...] = THE_WAR_DOCTOR_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_04_version",
        "player",
        "_source_object_id",
        "_source_ref",
        "_source_logical_object_id",
        "_lki_time_counters",
        "_prebound_target",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "resolve_damage_batch",
        "commit_damage_death_exile",
    )
    replay_fixture: str = "the-war-doctor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_64",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("player") or context.actor)
        prebound = effect.get("_prebound_target")
        active_seats = tuple(str(s) for s in context.query.active_seats)

        if isinstance(prebound, str) and prebound:
            if prebound in active_seats:
                intent = _make_war_doctor_intent(
                    effect,
                    actor=actor,
                    stack_ref=str(context.stack_ref),
                    target_kind="player",
                    target_id=prebound,
                    target_logical=None,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason="Resolve prebound player target for The War Doctor.",
                        intents=(intent,),
                    ),
                )
            row = _row_by_ref(context.query, prebound)
            if _is_legal_any_target_row(row, actor=actor):
                intent = _make_war_doctor_intent(
                    effect,
                    actor=actor,
                    stack_ref=str(context.stack_ref),
                    target_kind="permanent",
                    target_id=str(row.ref),
                    target_logical=str(getattr(row, "logical_object_id", "") or "") or None,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason="Resolve prebound permanent target for The War Doctor.",
                        intents=(intent,),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Prebound target for The War Doctor is no longer legal.",
                ),
            )

        legal_options: list[str] = list(active_seats)
        for row in _battlefield_rows(context.query):
            if _is_legal_any_target_row(row, actor=actor):
                legal_options.append(str(row.ref))

        if not legal_options:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal targets for The War Doctor."),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose any target for The War Doctor's attack trigger.",
                choice=ScalarChoice("target", tuple(legal_options)),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = str(effect.get("player") or continuation.actor)
        target = response.get("target")
        if type(target) is not str or not target:
            raise SemanticChoiceError("Choose a valid target for The War Doctor")
        active_seats = {str(s) for s in query.active_seats}
        if target in active_seats:
            return SemanticChoiceCompletion(
                intents=(
                    _make_war_doctor_intent(
                        effect,
                        actor=actor,
                        stack_ref=str(continuation.stack_ref),
                        target_kind="player",
                        target_id=target,
                        target_logical=None,
                    ),
                ),
            )
        row = _row_by_ref(query, target)
        if not _is_legal_any_target_row(row, actor=actor):
            raise SemanticChoiceError(f"Target {target!r} is not a legal target for The War Doctor")
        return SemanticChoiceCompletion(
            intents=(
                _make_war_doctor_intent(
                    effect,
                    actor=actor,
                    stack_ref=str(continuation.stack_ref),
                    target_kind="permanent",
                    target_id=str(row.ref),
                    target_logical=str(getattr(row, "logical_object_id", "") or "") or None,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. This Is How It Ends — target shuffle + owner villainous choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThisIsHowItEndsChoiceHandler:
    requires_round_responder: bool = True
    operation: str = THIS_IS_HOW_IT_ENDS_OP
    handler_id: str = THIS_IS_HOW_IT_ENDS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2b", "CR 701.20a", "CR 701.55a", "CR 701.55b", "CR 701.55c")
    capability_dependencies: tuple[str, ...] = THIS_IS_HOW_IT_ENDS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_04_version",
        "player",
        "life_loss",
        "_phase",
        "_prebound_target",
        "_owner",
        "_excluded_logical",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "chooser",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "ThisIsHowItEndsShuffleTargetIntent",
        "ThisIsHowItEndsLifeLossIntent",
        "ThisIsHowItEndsShuffleSecondIntent",
    )
    replay_fixture: str = "this-is-how-it-ends"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_64",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        phase = str(effect.get("_phase") or "target")
        caster = str(effect.get("player") or context.stack_controller)
        life_loss = int(effect.get("life_loss", 5))
        active_seats = {str(s) for s in context.query.active_seats}

        if phase == "target":
            prebound = effect.get("_prebound_target")
            if isinstance(prebound, str) and prebound:
                row = _row_by_ref(context.query, prebound)
                if not _is_legal_creature_row(row, actor=caster):
                    return SemanticChoicePreparation(
                        request=None,
                        continuation_effect=FrozenMap(dict(effect)),
                        auto_continue=AutoContinue(
                            reason="Target creature for This Is How It Ends is no longer legal (fizzle).",
                        ),
                    )
                owner = str(getattr(row, "owner", "") or "")
                logical_id = str(getattr(row, "logical_object_id", "") or "")
                shuffle_intent = ThisIsHowItEndsShuffleTargetIntent(
                    actor=caster,
                    stack_ref=str(context.stack_ref),
                    target_ref=str(row.ref),
                    expected_logical_object_id=logical_id,
                    owner=owner,
                )
                next_effect = FrozenMap({
                    "op": THIS_IS_HOW_IT_ENDS_OP,
                    "p2_b3_04_version": 1,
                    "player": owner,
                    "life_loss": life_loss,
                    "_phase": "villainous",
                    "_owner": owner,
                    "_excluded_logical": logical_id,
                    "current_player": owner,
                })
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason="Shuffle target creature into its owner's library, then owner faces a villainous choice.",
                        intents=(shuffle_intent,),
                        prepend_effects=(next_effect,),
                    ),
                )

            legal_refs = tuple(
                str(row.ref)
                for row in _battlefield_rows(context.query)
                if _is_legal_creature_row(row, actor=caster)
            )
            if not legal_refs:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No legal creature targets for This Is How It Ends."),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Choose a target creature for This Is How It Ends.",
                    choice=ScalarChoice("target", legal_refs),
                ),
                continuation_effect=FrozenMap(dict(effect)),
            )

        if phase == "villainous":
            owner = str(effect.get("_owner") or "")
            if not owner or owner not in active_seats:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="Target creature's owner is no longer active."),
                )
            if context.actor != owner:
                raise SemanticChoiceError("Only the target creature's owner faces the villainous choice")
            # Per Scryfall ruling 26641: both options are ALWAYS legal, even if impossible.
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        "Face a villainous choice: lose 5 life, or shuffle another creature "
                        "you own into your library."
                    ),
                    choice=ScalarChoice("choice", THIS_IS_HOW_IT_ENDS_OPTIONS),
                ),
                continuation_effect=FrozenMap(dict(effect)),
            )

        if phase == "choose_second":
            owner = str(effect.get("_owner") or "")
            excluded = str(effect.get("_excluded_logical") or "") or None
            if not owner or owner not in active_seats:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="Target creature's owner is no longer active."),
                )
            if context.actor != owner:
                raise SemanticChoiceError("Only the target creature's owner chooses which creature to shuffle")
            other_refs = tuple(
                str(row.ref)
                for row in _other_owned_creature_rows(context.query, owner=owner, excluded_logical=excluded)
            )
            if not other_refs:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason="Owner owns no other creatures on the battlefield to shuffle.",
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Choose another creature you own to shuffle into your library.",
                    choice=ScalarChoice("target", other_refs),
                ),
                continuation_effect=FrozenMap(dict(effect)),
            )

        raise SemanticChoiceError(f"Unknown This Is How It Ends phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        phase = str(effect.get("_phase") or "target")
        life_loss = int(effect.get("life_loss", 5))

        if phase == "target":
            caster = str(effect.get("player") or continuation.actor)
            target = response.get("target")
            if type(target) is not str or not target:
                raise SemanticChoiceError("Choose a valid creature target for This Is How It Ends")
            row = _row_by_ref(query, target)
            if not _is_legal_creature_row(row, actor=caster):
                raise SemanticChoiceError(f"Target {target!r} is not a legal creature target")
            owner = str(getattr(row, "owner", "") or "")
            logical_id = str(getattr(row, "logical_object_id", "") or "")
            shuffle_intent = ThisIsHowItEndsShuffleTargetIntent(
                actor=caster,
                stack_ref=str(continuation.stack_ref),
                target_ref=str(row.ref),
                expected_logical_object_id=logical_id,
                owner=owner,
            )
            next_effect = FrozenMap({
                "op": THIS_IS_HOW_IT_ENDS_OP,
                "p2_b3_04_version": 1,
                "player": owner,
                "life_loss": life_loss,
                "_phase": "villainous",
                "_owner": owner,
                "_excluded_logical": logical_id,
                "current_player": owner,
            })
            return SemanticChoiceCompletion(
                intents=(shuffle_intent,),
                prepend_effects=(next_effect,),
            )

        if phase == "villainous":
            owner = str(effect.get("_owner") or "")
            excluded = str(effect.get("_excluded_logical") or "") or None
            choice = response.get("choice")
            if choice not in THIS_IS_HOW_IT_ENDS_OPTIONS:
                raise SemanticChoiceError("Choose one of the two villainous choice options")
            if choice == "lose_5_life":
                return SemanticChoiceCompletion(
                    intents=(
                        ThisIsHowItEndsLifeLossIntent(
                            actor=owner,
                            stack_ref=str(continuation.stack_ref),
                            player=owner,
                            amount=life_loss,
                        ),
                    ),
                )
            other_rows = _other_owned_creature_rows(query, owner=owner, excluded_logical=excluded)
            if not other_rows:
                # Per ruling 26641: impossible option is legal and does nothing.
                return SemanticChoiceCompletion()
            next_effect = FrozenMap({
                "op": THIS_IS_HOW_IT_ENDS_OP,
                "p2_b3_04_version": 1,
                "player": owner,
                "life_loss": life_loss,
                "_phase": "choose_second",
                "_owner": owner,
                "_excluded_logical": excluded or "",
                "current_player": owner,
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        if phase == "choose_second":
            owner = str(effect.get("_owner") or "")
            excluded = str(effect.get("_excluded_logical") or "") or None
            target = response.get("target")
            if type(target) is not str or not target:
                raise SemanticChoiceError("Choose another creature you own to shuffle")
            other_rows = {
                str(r.ref): r
                for r in _other_owned_creature_rows(query, owner=owner, excluded_logical=excluded)
            }
            row = other_rows.get(target)
            if row is None:
                raise SemanticChoiceError(f"{target!r} is not another creature owned by {owner}")
            return SemanticChoiceCompletion(
                intents=(
                    ThisIsHowItEndsShuffleSecondIntent(
                        actor=owner,
                        stack_ref=str(continuation.stack_ref),
                        target_ref=str(row.ref),
                        expected_logical_object_id=str(getattr(row, "logical_object_id", "") or ""),
                        owner=owner,
                    ),
                ),
            )

        raise SemanticChoiceError(f"Unknown This Is How It Ends phase: {phase!r}")


@dataclass(frozen=True, slots=True)
class WarDoctorTimeCounterChoiceHandler:
    operation: str = THE_WAR_DOCTOR_TIME_COUNTER_OP
    handler_id: str = "choice.p2_b3_04.the_war_doctor_time_counter.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.6", "CR 122.1", "CR 603.2", "CR 702.26b")
    capability_dependencies: tuple[str, ...] = THE_WAR_DOCTOR_TIME_COUNTER_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_04_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("WarDoctorTimeCounterIntent",)
    replay_fixture: str = "the-war-doctor-time-counter"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_64",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        src_oid = str(effect.get("_source_object_id") or "")
        src_logical = str(effect.get("_source_logical_object_id") or "")
        actor = str(effect.get("player") or context.actor)
        intents: tuple[Any, ...] = ()
        if src_oid:
            intents = (
                WarDoctorTimeCounterIntent(
                    actor=actor,
                    stack_ref=str(context.stack_ref),
                    source_object_id=src_oid,
                    expected_logical_object_id=src_logical,
                ),
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(
                reason="Put a time counter on The War Doctor.",
                intents=intents,
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion()


P2_B3_04_CHOICE_HANDLERS: tuple[Any, ...] = (
    WarDoctorTimeCounterChoiceHandler(),
    WarDoctorAttackTargetChoiceHandler(),
    ThisIsHowItEndsChoiceHandler(),
)
