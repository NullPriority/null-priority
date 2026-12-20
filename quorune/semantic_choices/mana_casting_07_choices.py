"""Consolidated P2 Stage B choices module: mana_casting_07_choices.

Bundles: p2_b3_17_choices, p2_b3_23_choices, p2_b5_34_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mana_casting_08_runtime import (
    SUMMONS_CAST_CHOICE_OP,
    SUMMONS_CAST_HANDLER_ID,
    SUMMONS_DEPS,
    SUMMONS_NAME,
    SummonsOfSarumanCastChoiceIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.mana_casting_rise_saint_runtime import (
    RISE_AND_SHINE_DEPS,
    RISE_AND_SHINE_NAME,
    RISE_AND_SHINE_RESOLVE_OP,
    RISE_AND_SHINE_TARGET_HANDLER_ID,
    RiseAndShineResolveIntent,
)
from ..semantic_runtime.mana_casting_04_runtime import (
    FF_MODE_COUNTERS,
    TEAMWORK_KEYWORD_CAPABILITY,
    THE_FANTASTIC_FOUR_CAPABILITY,
    THE_FANTASTIC_FOUR_HANDLER_ID,
    THE_FANTASTIC_FOUR_NAME,
    THE_FANTASTIC_FOUR_OP,
    TOO_EVIL_TO_STAY_DEAD_CAPABILITY,
    TOO_EVIL_TO_STAY_DEAD_HANDLER_ID,
    TOO_EVIL_TO_STAY_DEAD_KEYWORD_HANDLER_ID,
    TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP,
    TOO_EVIL_TO_STAY_DEAD_NAME,
    TOO_EVIL_TO_STAY_DEAD_OP,
    TOO_EVIL_TO_STAY_DEAD_THRESHOLD,
    TheFantasticFourIntent,
    TooEvilToStayDeadIntent,
    _current_turn_sequence,
    legal_battlefield_creature_refs,
    legal_fantastic_four_modes,
    legal_reanimate_targets,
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
from .semantic_choice_helpers_01 import shared_extract_teamwork_fields_30ac214a as _extract_teamwork_fields


# === p2_b3_17_choices ===
def _extract_optional_ref(response: Mapping[str, Any], field_name: str = "selected_ref") -> str | None:
    raw = response.get(field_name)
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        if not raw:
            return None
        if len(raw) != 1 or not isinstance(raw[0], str) or not raw[0]:
            raise SemanticChoiceError(f"Expected 0 or 1 card ref for {field_name!r}, got {raw!r}")
        return raw[0]
    if isinstance(raw, str):
        return raw or None
    raise SemanticChoiceError(f"Expected string, list, or None for {field_name!r}, got {raw!r}")


@dataclass(frozen=True, slots=True)
class SummonsOfSarumanCastChoiceHandler:
    requires_round_responder: bool = False
    operation: str = SUMMONS_CAST_CHOICE_OP
    handler_id: str = SUMMONS_CAST_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.47", "701.13", "118.9", "608.2")
    capability_dependencies: tuple[str, ...] = SUMMONS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_17_version",
        "controller",
        "stack_ref",
        "x_value",
        "eligible_cast_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SummonsOfSarumanCastChoiceIntent",)
    replay_fixture: str = "summons-of-saruman-free-cast-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_77",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the spell controller may choose a milled spell to cast")

        x_value = int(effect.get("x_value", 0))
        eligible = tuple(str(ref) for ref in (effect.get("eligible_cast_refs") or ()) if ref)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)

        cont = FrozenMap({
            "p2_b3_17_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "x_value": x_value,
            "eligible_cast_refs": eligible,
        })

        if not eligible:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"{SUMMONS_NAME}: no eligible instant or sorcery with mana value {x_value} or less was milled.",
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{SUMMONS_NAME}: You may cast an instant or sorcery spell with mana value "
                f"{x_value} or less from among the milled cards without paying its mana cost."
            ),
            choice=ObjectChoice(
                field_name="selected_ref",
                legal_refs=eligible,
                zones=("graveyard", "exile"),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap({
                "source": SUMMONS_NAME,
                "stack_ref": stack_ref,
                "x_value": x_value,
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=cont,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation["controller"])
        stack_ref = str(continuation["stack_ref"])
        x_value = int(continuation["x_value"])
        eligible = tuple(str(ref) for ref in (continuation.get("eligible_cast_refs") or ()) if ref)
        selected_ref = _extract_optional_ref(response, "selected_ref")
        if selected_ref is not None and selected_ref not in eligible:
            raise SemanticChoiceError(
                f"{selected_ref!r} is not an eligible card milled by {SUMMONS_NAME}"
            )
        intent = SummonsOfSarumanCastChoiceIntent(
            actor=controller,
            stack_ref=stack_ref,
            selected_ref=selected_ref,
            x_value=x_value,
            candidate_refs=eligible,
            reason=SUMMONS_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_17_CHOICE_HANDLERS: tuple[Any, ...] = (
    SummonsOfSarumanCastChoiceHandler(),
)


# === p2_b3_23_choices ===
@dataclass(frozen=True, slots=True)
class RiseAndShineTargetChoiceHandler:
    requires_round_responder: bool = False
    operation: str = RISE_AND_SHINE_RESOLVE_OP
    handler_id: str = RISE_AND_SHINE_TARGET_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1a", "613.1d", "613.4b", "702.96a")
    capability_dependencies: tuple[str, ...] = RISE_AND_SHINE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_23_version",
        "controller",
        "player",
        "stack_ref",
        "overloaded",
        "target_object_id",
        "target_ref",
        "eligible_refs",
        "eligible_object_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("RiseAndShineResolveIntent",)
    replay_fixture: str = "rise-and-shine-target-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_83",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or effect.get("player") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the spell controller may resolve Rise and Shine")

        overloaded = bool(effect.get("overloaded"))
        target_object_id = effect.get("target_object_id")
        target_ref = effect.get("target_ref")
        eligible_refs = tuple(str(r) for r in (effect.get("eligible_refs") or ()))

        cont = FrozenMap({
            "p2_b3_23_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect.get("stack_ref") or context.stack_ref),
            "overloaded": overloaded,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": eligible_refs,
            "eligible_object_ids": tuple(str(o) for o in (effect.get("eligible_object_ids") or ())),
        })

        if overloaded:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{RISE_AND_SHINE_NAME} was overloaded; affects each noncreature artifact you control."),
            )

        if target_object_id or target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{RISE_AND_SHINE_NAME} target is already bound."),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"No eligible noncreature artifacts controlled by {controller}."),
            )

        request = SemanticChoiceRequest(
            prompt="Choose a target noncreature artifact you control for Rise and Shine.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
                controller_relation="controller",
            ),
        )
        return SemanticChoicePreparation(request=request, continuation_effect=cont)

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or context.stack_controller)
        stack_ref = str(continuation_effect.get("stack_ref") or context.stack_ref)
        overloaded = bool(continuation_effect.get("overloaded"))
        target_object_id = continuation_effect.get("target_object_id")
        target_ref = continuation_effect.get("target_ref")

        if not overloaded and not target_object_id and not target_ref:
            eligible_refs = tuple(str(r) for r in (continuation_effect.get("eligible_refs") or ()))
            eligible_oids = tuple(str(o) for o in (continuation_effect.get("eligible_object_ids") or ()))
            if eligible_refs:
                raw_choice = response.get("target_ref")
                if isinstance(raw_choice, (list, tuple)):
                    chosen = str(raw_choice[0]) if raw_choice else ""
                else:
                    chosen = str(raw_choice or "")
                if chosen not in eligible_refs:
                    raise SemanticChoiceError(f"Illegal Rise and Shine target: {chosen!r}")
                target_ref = chosen
                idx = eligible_refs.index(chosen)
                if idx < len(eligible_oids):
                    target_object_id = eligible_oids[idx]

        intent = RiseAndShineResolveIntent(
            actor=controller,
            stack_ref=stack_ref,
            overloaded=overloaded,
            target_object_id=target_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_23_CHOICE_HANDLERS: tuple[Any, ...] = (
    RiseAndShineTargetChoiceHandler(),
)


# === p2_b5_34_choices ===
# ---------------------------------------------------------------------------
# 1. The Fantastic Four (modal once-per-turn trigger)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheFantasticFourChoiceHandler:
    operation: str = THE_FANTASTIC_FOUR_OP
    handler_id: str = THE_FANTASTIC_FOUR_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_once_per_turn"
    rule_references: tuple[str, ...] = ("111.1", "120.3a", "122.1a", "603.2", "700.2")
    capability_dependencies: tuple[str, ...] = (THE_FANTASTIC_FOUR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_34_version",
        "_actor",
        "_source_ref",
        "trigger_kind",
        "trigger_spell_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.stats")
    replay_fixture: str = "the_fantastic_four_modal_trigger"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_34_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_34_version for {THE_FANTASTIC_FOUR_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        trigger_kind = str(effect.get("trigger_kind") or "etb")
        trigger_spell_ref = str(effect.get("trigger_spell_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_modes = effect.get("legal_modes")
        if raw_modes is not None:
            legal_modes = tuple(str(m) for m in raw_modes if m)
        else:
            legal_modes = legal_fantastic_four_modes(context, actor, source_ref, turn_seq)
        legal_creatures = tuple(
            effect.get("legal_creature_refs") or legal_battlefield_creature_refs(context)
        )

        continuation = FrozenMap(
            {
                "op": THE_FANTASTIC_FOUR_OP,
                "p2_b5_34_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "trigger_kind": trigger_kind,
                "trigger_spell_ref": trigger_spell_ref,
            }
        )

        if not legal_modes:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_unchosen_modes_this_turn",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one unchosen mode this turn for {THE_FANTASTIC_FOUR_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": THE_FANTASTIC_FOUR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": legal_modes,
                    "legal_creature_refs": legal_creatures,
                    "trigger_kind": trigger_kind,
                    "trigger_spell_ref": trigger_spell_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_34_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_34_version for {THE_FANTASTIC_FOUR_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        trigger_kind = str(effect.get("trigger_kind") or "etb")
        trigger_spell_ref = str(effect.get("trigger_spell_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_modes = set(legal_fantastic_four_modes(context, actor, source_ref, turn_seq))

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{THE_FANTASTIC_FOUR_NAME}: expected mapping response, got {type(response).__name__}"
            )

        mode = str(response.get("mode") or "")
        if mode not in legal_modes:
            raise SemanticChoiceError(
                f"{THE_FANTASTIC_FOUR_NAME}: mode {mode!r} is illegal or already chosen this turn"
            )

        target_ref = str(response.get("target_ref") or "")
        if mode == FF_MODE_COUNTERS:
            legal_creatures = set(legal_battlefield_creature_refs(context))
            if not target_ref or target_ref not in legal_creatures:
                raise SemanticChoiceError(
                    f"{THE_FANTASTIC_FOUR_NAME}: mode {FF_MODE_COUNTERS} requires a legal battlefield creature target_ref"
                )
        else:
            target_ref = ""

        intent = TheFantasticFourIntent(
            source_ref=source_ref,
            controller=actor,
            mode=mode,
            target_ref=target_ref,
            trigger_kind=trigger_kind,
            trigger_spell_ref=trigger_spell_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Too Evil to Stay Dead keyword node (auto-continue)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TooEvilToStayDeadKeywordChoiceHandler:
    operation: str = TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP
    handler_id: str = TOO_EVIL_TO_STAY_DEAD_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork"
    rule_references: tuple[str, ...] = ("702.194",)
    capability_dependencies: tuple[str, ...] = (TEAMWORK_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    replay_fixture: str = "too_evil_to_stay_dead_keyword"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason="teamwork_keyword_cast_time_cost",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Too Evil to Stay Dead (reanimate MV <= 4, or any creature with teamwork)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TooEvilToStayDeadChoiceHandler:
    operation: str = TOO_EVIL_TO_STAY_DEAD_OP
    handler_id: str = TOO_EVIL_TO_STAY_DEAD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.reanimate_teamwork"
    rule_references: tuple[str, ...] = ("400.7", "608.2b", "702.194")
    capability_dependencies: tuple[str, ...] = (TOO_EVIL_TO_STAY_DEAD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_34_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
    )
    reads_paths: tuple[str, ...] = ("players.zones.graveyard", "players.zones.battlefield")
    replay_fixture: str = "too_evil_to_stay_dead_reanimate"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_34_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_34_version for {TOO_EVIL_TO_STAY_DEAD_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, TOO_EVIL_TO_STAY_DEAD_THRESHOLD
        )
        raw_targets = effect.get("legal_target_refs")
        if raw_targets is not None:
            legal_targets = tuple(str(r) for r in raw_targets if r)
        else:
            legal_targets = legal_reanimate_targets(context, actor, used_teamwork=used_teamwork)

        continuation = FrozenMap(
            {
                "op": TOO_EVIL_TO_STAY_DEAD_OP,
                "p2_b5_34_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
            }
        )

        if not legal_targets:
            intent = TooEvilToStayDeadIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                teamwork_threshold=threshold,
                used_teamwork=used_teamwork,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature card in your graveyard to return to the battlefield ({TOO_EVIL_TO_STAY_DEAD_NAME}, teamwork)."
                if used_teamwork
                else f"Choose target creature card with mana value 4 or less in your graveyard ({TOO_EVIL_TO_STAY_DEAD_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_targets,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TOO_EVIL_TO_STAY_DEAD_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_target_refs": legal_targets,
                    "threshold": threshold,
                    "used_teamwork": used_teamwork,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_34_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_34_version for {TOO_EVIL_TO_STAY_DEAD_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, TOO_EVIL_TO_STAY_DEAD_THRESHOLD
        )
        legal_targets = set(
            effect.get("legal_target_refs")
            or legal_reanimate_targets(context, actor, used_teamwork=used_teamwork)
        )

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{TOO_EVIL_TO_STAY_DEAD_NAME}: expected mapping response, got {type(response).__name__}"
            )

        target_ref = str(response.get("target_ref") or "")
        if not target_ref or target_ref not in legal_targets:
            raise SemanticChoiceError(
                f"{TOO_EVIL_TO_STAY_DEAD_NAME}: illegal graveyard target {target_ref!r}"
            )

        intent = TooEvilToStayDeadIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            teamwork_threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_34_CHOICE_HANDLERS: tuple[Any, ...] = (
    TheFantasticFourChoiceHandler(),
    TooEvilToStayDeadKeywordChoiceHandler(),
    TooEvilToStayDeadChoiceHandler(),
)


__all__ = [
    "P2_B3_23_CHOICE_HANDLERS",
    "RiseAndShineTargetChoiceHandler",
]
