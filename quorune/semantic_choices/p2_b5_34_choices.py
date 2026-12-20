"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-214``
(``p2-b5-34``).

1. ``TheFantasticFourChoiceHandler`` — Modal trigger (ETB or cast spell with
   power, toughness, or mana value 4): chooses one mode that hasn't been chosen
   this turn (create 0/4 Wall token with defender, deal 3 damage to each
   opponent, put two +1/+1 counters on target creature, or draw a card).
2. ``TooEvilToStayDeadKeywordChoiceHandler`` — Auto-continues for the
   ``Teamwork 4`` keyword node (actual declaration/payment uses
   ``TeamworkDeclaration``).
3. ``TooEvilToStayDeadChoiceHandler`` — Reanimation sorcery: chooses target
   creature card in controller's graveyard with MV <= 4, or any creature card
   in controller's graveyard if cast using teamwork 4.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_34_runtime import (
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
