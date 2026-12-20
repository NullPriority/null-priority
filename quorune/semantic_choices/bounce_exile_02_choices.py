"""Consolidated P2 Stage B choices module: bounce_exile_02_choices.

Bundles: p2_b3_04_choices, p2_b5_04_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.bounce_exile_war_how_runtime import (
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
from ..semantic_runtime.bounce_exile_genesis_70_runtime import (
    GENESIS_CAPABILITY,
    GENESIS_HANDLER_ID,
    GENESIS_NAME,
    GENESIS_OP,
    GENESIS_RETURN_HANDLER_ID,
    GENESIS_RETURN_OP,
    LIGHT_YEARS_CAPABILITY,
    LIGHT_YEARS_HANDLER_ID,
    LIGHT_YEARS_NAME,
    LIGHT_YEARS_OP,
    LIGHT_YEARS_SEARCH_HANDLER_ID,
    LIGHT_YEARS_SEARCH_OP,
    GenesisIntent,
    GenesisReturnIntent,
    LightYearsIntent,
    LightYearsSearchIntent,
    _card_by_ref,
    _card_controller,
    _current_turn_sequence,
    can_pay_genesis_cost,
    genesis_in_owner_graveyard,
    legal_basic_lands_in_library,
    legal_graveyard_creatures_for_player,
    legal_targets_for_light_years,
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


# === p2_b3_04_choices ===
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


# === p2_b5_04_choices ===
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


def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, Mapping) and field_name in response:
        val = response[field_name]
        if isinstance(val, bool):
            return val
        raise SemanticChoiceError(f"{field_name} must be a bool")
    raise SemanticChoiceError(f"Unsupported boolean response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Genesis — upkeep intervening-if + optional {2}{G} payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GenesisChoiceHandler:
    operation: str = GENESIS_OP
    handler_id: str = GENESIS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.graveyard_pay_return_creature"
    rule_references: tuple[str, ...] = (
        "118.12",
        "400.7",
        "603.4",
        "603.5",
    )
    capability_dependencies: tuple[str, ...] = (GENESIS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
        "_actor",
        "_source_ref",
        "pay",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_cost",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool",)
    replay_fixture: str = "genesis_upkeep_pay_decision"

    def _return_effect(
        self,
        actor: str,
        source_ref: str,
        effect: Mapping[str, Any],
    ) -> FrozenMap:
        payload: dict[str, Any] = {
            "op": GENESIS_RETURN_OP,
            "p2_b5_04_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if "card_ref" in effect:
            payload["card_ref"] = effect.get("card_ref")
        return FrozenMap(payload)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        # CR 603.4 intervening-if check.
        if not genesis_in_owner_graveyard(context, source_ref, actor):
            intent = GenesisIntent(
                actor=actor,
                source_ref=source_ref,
                pay=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "pay": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="genesis_not_in_graveyard",
                    prepend_effects=(),
                ),
            )

        if "pay" in effect:
            want_pay = bool(effect.get("pay"))
            can_pay = can_pay_genesis_cost(context, actor) if want_pay else False
            effective_pay = want_pay and can_pay
            intent = GenesisIntent(
                actor=actor,
                source_ref=source_ref,
                pay=want_pay,
                turn_sequence=turn_seq,
            )
            prepend = (
                (self._return_effect(actor, source_ref, effect),)
                if effective_pay
                else ()
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "pay": want_pay,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_pay" if not want_pay or can_pay else "insufficient_mana",
                    prepend_effects=prepend,
                ),
            )

        if not can_pay_genesis_cost(context, actor):
            intent = GenesisIntent(
                actor=actor,
                source_ref=source_ref,
                pay=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "pay": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="insufficient_mana",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Pay {{2}}{{G}} for {GENESIS_NAME} to return a creature card from your graveyard to your hand?",
            choice=ScalarChoice(
                field_name="pay",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GENESIS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mana_cost": "{2}{G}",
                }
            ),
        )
        cont: dict[str, Any] = {
            "op": GENESIS_OP,
            "p2_b5_04_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if "card_ref" in effect:
            cont["card_ref"] = effect.get("card_ref")
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        want_pay = _extract_bool(response, "pay")
        turn_seq = _current_turn_sequence(context)
        intent = GenesisIntent(
            actor=actor,
            source_ref=source_ref,
            pay=want_pay,
            turn_sequence=turn_seq,
        )
        prepend = (
            (self._return_effect(actor, source_ref, effect),)
            if want_pay and genesis_in_owner_graveyard(context, source_ref, actor) and can_pay_genesis_cost(context, actor)
            else ()
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Genesis return — choose creature card from graveyard to return to hand
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GenesisReturnChoiceHandler:
    operation: str = GENESIS_RETURN_OP
    handler_id: str = GENESIS_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.genesis_return_to_hand"
    rule_references: tuple[str, ...] = ("400.7", "603.5")
    capability_dependencies: tuple[str, ...] = (GENESIS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
        "_actor",
        "_source_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
    )
    replay_fixture: str = "genesis_return_creature_to_hand"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_graveyard_creatures_for_player(context, actor)

        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard creature card for {GENESIS_NAME}: {card_ref}"
                )
            intent = GenesisReturnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_RETURN_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_graveyard_creature",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = GenesisReturnIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GENESIS_RETURN_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creature_cards_in_graveyard",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a creature card from your graveyard to return to your hand ({GENESIS_NAME}).",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GENESIS_NAME,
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
                    "op": GENESIS_RETURN_OP,
                    "p2_b5_04_version": 1,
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
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {GENESIS_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_graveyard_creatures_for_player(context, actor)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is None or card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard creature card for {GENESIS_NAME}: {card_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = GenesisReturnIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. 70,000 Light-Years from Home — exile target creature or Spacecraft
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LightYearsChoiceHandler:
    operation: str = LIGHT_YEARS_OP
    handler_id: str = LIGHT_YEARS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_creature_or_spacecraft_controller_search"
    rule_references: tuple[str, ...] = (
        "400.7",
        "608.2b",
        "608.2c",
        "608.2h",
        "701.13",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_YEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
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
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.exile",
    )
    replay_fixture: str = "light_years_exile_target"

    def _search_effect(
        self,
        target_controller: str,
        source_ref: str,
    ) -> FrozenMap:
        return FrozenMap(
            {
                "op": LIGHT_YEARS_SEARCH_OP,
                "p2_b5_04_version": 1,
                "_actor": target_controller,
                "_source_ref": source_ref,
            }
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_targets_for_light_years(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {LIGHT_YEARS_NAME}: {target_ref}"
                )
            prepend: tuple[FrozenMap, ...] = ()
            if target_ref is not None:
                target_card = _card_by_ref(context, target_ref)
                if target_card is not None:
                    target_ctrl = _card_controller(target_card)
                    if target_ctrl:
                        prepend = (self._search_effect(target_ctrl, source_ref),)
            intent = LightYearsIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            intent = LightYearsIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature or Spacecraft to exile ({LIGHT_YEARS_NAME}).",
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
                    "card_name": LIGHT_YEARS_NAME,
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
                    "op": LIGHT_YEARS_OP,
                    "p2_b5_04_version": 1,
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
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_targets_for_light_years(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {LIGHT_YEARS_NAME}: {target_ref}"
            )
        prepend: tuple[FrozenMap, ...] = ()
        target_card = _card_by_ref(context, target_ref)
        if target_card is not None:
            target_ctrl = _card_controller(target_card)
            if target_ctrl:
                prepend = (self._search_effect(target_ctrl, source_ref),)
        turn_seq = _current_turn_sequence(context)
        intent = LightYearsIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 4. 70,000 Light-Years from Home — controller may search library for basic
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LightYearsSearchChoiceHandler:
    operation: str = LIGHT_YEARS_SEARCH_OP
    handler_id: str = LIGHT_YEARS_SEARCH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_basic_land_reveal_hand_shuffle"
    rule_references: tuple[str, ...] = (
        "608.2c",
        "701.20",
        "701.23",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_YEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_04_version",
        "_actor",
        "_source_ref",
        "card_ref",
        "decline",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "light_years_search_basic_land"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME} (search)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_basic_lands_in_library(context, actor)

        if effect.get("decline") is True:
            intent = LightYearsSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                decline=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_SEARCH_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": None,
                        "decline": True,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="search_declined",
                    prepend_effects=(),
                ),
            )

        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal basic land card for {LIGHT_YEARS_NAME}: {card_ref}"
                )
            intent = LightYearsSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=card_ref,
                decline=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LIGHT_YEARS_SEARCH_OP,
                        "p2_b5_04_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "card_ref": card_ref,
                        "decline": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_search_result",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may search your library for a basic land card, reveal it, "
                f"put it into your hand, then shuffle ({LIGHT_YEARS_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("library",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIGHT_YEARS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": LIGHT_YEARS_SEARCH_OP,
                    "p2_b5_04_version": 1,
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
        if effect.get("p2_b5_04_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_04_version for {LIGHT_YEARS_NAME} (search)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_basic_lands_in_library(context, actor)
        if isinstance(response, Mapping) and response.get("decline") is True:
            intent = LightYearsSearchIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                decline=True,
                turn_sequence=_current_turn_sequence(context),
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is not None and card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal basic land card for {LIGHT_YEARS_NAME}: {card_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = LightYearsSearchIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=card_ref,
            decline=False,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_04_CHOICE_HANDLERS = (
    GenesisChoiceHandler(),
    GenesisReturnChoiceHandler(),
    LightYearsChoiceHandler(),
    LightYearsSearchChoiceHandler(),
)
