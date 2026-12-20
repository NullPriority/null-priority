"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-194``
(``p2-b5-14``).

1. ``HeroicTeamworkKeywordChoiceHandler`` — Auto-continues for the ``Teamwork 3``
   keyword node (actual declaration/payment uses ``TeamworkDeclaration``).
2. ``HeroicTeamworkChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to select one or two target creatures on the battlefield; emits
   ``HeroicTeamworkIntent`` carrying the teamwork declaration state.
3. ``BeastModeKeywordChoiceHandler`` — Auto-continues for the ``Teamwork 1``
   keyword node (actual declaration/payment uses ``TeamworkDeclaration``).
4. ``BeastModeChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   select one target creature on the battlefield; emits ``BeastModeIntent``
   carrying the teamwork declaration state.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_14_runtime import (
    BEAST_MODE_CAPABILITY,
    BEAST_MODE_HANDLER_ID,
    BEAST_MODE_KEYWORD_HANDLER_ID,
    BEAST_MODE_KEYWORD_OP,
    BEAST_MODE_NAME,
    BEAST_MODE_OP,
    BEAST_MODE_THRESHOLD,
    HEROIC_TEAMWORK_CAPABILITY,
    HEROIC_TEAMWORK_HANDLER_ID,
    HEROIC_TEAMWORK_KEYWORD_HANDLER_ID,
    HEROIC_TEAMWORK_KEYWORD_OP,
    HEROIC_TEAMWORK_NAME,
    HEROIC_TEAMWORK_OP,
    HEROIC_TEAMWORK_THRESHOLD,
    TEAMWORK_KEYWORD_CAPABILITY,
    BeastModeIntent,
    HeroicTeamworkIntent,
    _current_turn_sequence,
    legal_creatures_on_battlefield,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(item) for item in response if item is not None and str(item))
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_teamwork_fields(
    effect: Mapping[str, Any],
    default_threshold: int,
) -> tuple[int, bool, tuple[str, ...], bool]:
    threshold = int(effect.get("threshold", default_threshold))
    used_teamwork = bool(effect.get("used_teamwork", False))
    raw_refs = effect.get("teamwork_refs") or ()
    teamwork_refs = tuple(str(r) for r in raw_refs if r)
    already_paid = bool(effect.get("teamwork_already_paid", False))
    return threshold, used_teamwork, teamwork_refs, already_paid


# ---------------------------------------------------------------------------
# 1. Teamwork keyword nodes (auto-continue)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HeroicTeamworkKeywordChoiceHandler:
    operation: str = HEROIC_TEAMWORK_KEYWORD_OP
    handler_id: str = HEROIC_TEAMWORK_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork"
    rule_references: tuple[str, ...] = ("702.194",)
    capability_dependencies: tuple[str, ...] = (TEAMWORK_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    replay_fixture: str = "heroic_teamwork_keyword"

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


@dataclass(frozen=True, slots=True)
class BeastModeKeywordChoiceHandler:
    operation: str = BEAST_MODE_KEYWORD_OP
    handler_id: str = BEAST_MODE_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork"
    rule_references: tuple[str, ...] = ("702.194",)
    capability_dependencies: tuple[str, ...] = (TEAMWORK_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    replay_fixture: str = "beast_mode_keyword"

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
# 2. Heroic Teamwork — one or two target creatures get +2/+1, conditional draw
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HeroicTeamworkChoiceHandler:
    operation: str = HEROIC_TEAMWORK_OP
    handler_id: str = HEROIC_TEAMWORK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_conditional_teamwork"
    rule_references: tuple[str, ...] = ("608.2b", "608.2c", "613.4c", "702.194")
    capability_dependencies: tuple[str, ...] = (HEROIC_TEAMWORK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_14_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "heroic_teamwork_pump_draw"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_14_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_14_version for {HEROIC_TEAMWORK_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, HEROIC_TEAMWORK_THRESHOLD
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": HEROIC_TEAMWORK_OP,
                "p2_b5_14_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
            }
        )

        if not legal:
            intent = HeroicTeamworkIntent(
                source_ref=source_ref,
                controller=actor,
                target_refs=(),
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
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        max_targets = min(2, len(legal))
        request = SemanticChoiceRequest(
            prompt=f"Choose one or two target creatures for {HEROIC_TEAMWORK_NAME}.",
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=max_targets,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": HEROIC_TEAMWORK_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_14_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_14_version for {HEROIC_TEAMWORK_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, HEROIC_TEAMWORK_THRESHOLD
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        chosen = _extract_refs(response, "target_refs")
        if not chosen or len(chosen) > 2:
            raise SemanticChoiceError(
                f"{HEROIC_TEAMWORK_NAME}: must choose 1 or 2 target creatures, got {len(chosen)}"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(
                f"{HEROIC_TEAMWORK_NAME}: target creatures must be distinct"
            )
        for ref in chosen:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"{HEROIC_TEAMWORK_NAME}: illegal target creature {ref!r}"
                )

        intent = HeroicTeamworkIntent(
            source_ref=source_ref,
            controller=actor,
            target_refs=chosen,
            teamwork_threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Beast Mode — target creature gets +2/+2 and trample, conditional +1/+1 counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BeastModeChoiceHandler:
    operation: str = BEAST_MODE_OP
    handler_id: str = BEAST_MODE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_conditional_teamwork"
    rule_references: tuple[str, ...] = ("608.2b", "608.2c", "613.4c", "702.194")
    capability_dependencies: tuple[str, ...] = (BEAST_MODE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_14_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "beast_mode_pump_trample_counter"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_14_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_14_version for {BEAST_MODE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, BEAST_MODE_THRESHOLD
        )
        legal = tuple(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        continuation = FrozenMap(
            {
                "op": BEAST_MODE_OP,
                "p2_b5_14_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
            }
        )

        if not legal:
            intent = BeastModeIntent(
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
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {BEAST_MODE_NAME}.",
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
                    "card_name": BEAST_MODE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_14_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_14_version for {BEAST_MODE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, BEAST_MODE_THRESHOLD
        )
        legal = set(effect.get("legal_creature_refs") or legal_creatures_on_battlefield(context))

        chosen = _extract_refs(response, "target_ref")
        if len(chosen) != 1:
            raise SemanticChoiceError(
                f"{BEAST_MODE_NAME}: must choose exactly 1 target creature, got {len(chosen)}"
            )
        target_ref = chosen[0]
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{BEAST_MODE_NAME}: illegal target creature {target_ref!r}"
            )

        intent = BeastModeIntent(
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


P2_B5_14_CHOICE_HANDLERS = (
    HeroicTeamworkKeywordChoiceHandler(),
    HeroicTeamworkChoiceHandler(),
    BeastModeKeywordChoiceHandler(),
    BeastModeChoiceHandler(),
)
