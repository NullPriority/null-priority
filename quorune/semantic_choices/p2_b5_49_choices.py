"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-229``
(``p2-b5-49``).

1. ``LostDaysChoiceHandler`` — Target a creature or enchantment and choose
   whether its owner puts it into their library ``second_from_top`` or
   ``bottom``, then create a Clue token.
2. ``MatchTheOddsChoiceHandler`` — Auto-continuing spell that creates a 1/1
   white Ally creature token and puts a ``+1/+1`` counter on it for each
   creature opponents control.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_49_runtime import (
    LOST_DAYS_CAPABILITY,
    LOST_DAYS_HANDLER_ID,
    LOST_DAYS_NAME,
    LOST_DAYS_OP,
    LOST_DAYS_POSITION_BOTTOM,
    LOST_DAYS_POSITIONS,
    MATCH_THE_ODDS_CAPABILITY,
    MATCH_THE_ODDS_HANDLER_ID,
    MATCH_THE_ODDS_NAME,
    MATCH_THE_ODDS_OP,
    LostDaysIntent,
    MatchTheOddsIntent,
    _current_turn_sequence,
    legal_lost_days_target_refs,
    validate_lost_days_choice,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_str(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response if response else None
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                return str(val) if val is not None and str(val) else None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Lost Days — tuck target creature or enchantment + create Clue token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LostDaysChoiceHandler:
    operation: str = LOST_DAYS_OP
    handler_id: str = LOST_DAYS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tuck_second_or_bottom_and_clue"
    rule_references: tuple[str, ...] = ("111.10f", "115.1", "401.2", "401.3", "608.2b")
    capability_dependencies: tuple[str, ...] = (LOST_DAYS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_49_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "position",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "legal_positions",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.library",
        "cards",
    )
    replay_fixture: str = "lost_days_tuck_and_clue"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_49_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_49_version for {LOST_DAYS_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_lost_days_target_refs(context)

        if "target_ref" in effect and "position" in effect:
            target_ref = _extract_optional_str(effect.get("target_ref"), "target_ref")
            position = _extract_optional_str(effect.get("position"), "position")
            ok, reason = validate_lost_days_choice(context, target_ref, position)
            if not ok:
                raise SemanticChoiceError(reason)
            assert position is not None
            intent = LostDaysIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                position=position,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LOST_DAYS_OP,
                        "p2_b5_49_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "position": position,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_and_position",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = LostDaysIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                position=LOST_DAYS_POSITION_BOTTOM,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LOST_DAYS_OP,
                        "p2_b5_49_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                        "position": LOST_DAYS_POSITION_BOTTOM,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        presupplied_target = (
            _extract_optional_str(effect.get("target_ref"), "target_ref")
            if "target_ref" in effect
            else None
        )
        if presupplied_target is not None and presupplied_target not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {LOST_DAYS_NAME}: {presupplied_target!r}"
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature or enchantment and whether its owner puts it "
                f"into their library second from the top or on the bottom ({LOST_DAYS_NAME})."
            ),
            choice=ScalarChoice(
                field_name="position",
                legal_values=LOST_DAYS_POSITIONS,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LOST_DAYS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "legal_positions": LOST_DAYS_POSITIONS,
                    "target_ref": presupplied_target,
                }
            ),
        )
        cont: dict[str, Any] = {
            "op": LOST_DAYS_OP,
            "p2_b5_49_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
        }
        if presupplied_target is not None:
            cont["target_ref"] = presupplied_target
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
        if effect.get("p2_b5_49_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_49_version for {LOST_DAYS_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        target_ref = _extract_optional_str(
            response, "target_ref", "selected_ref"
        ) or _extract_optional_str(effect.get("target_ref"), "target_ref")
        position = _extract_optional_str(response, "position", "value")
        if target_ref is None:
            raise SemanticChoiceError(f"Missing target_ref for {LOST_DAYS_NAME}")
        ok, reason = validate_lost_days_choice(context, target_ref, position)
        if not ok:
            raise SemanticChoiceError(reason)
        assert position is not None

        intent = LostDaysIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            position=position,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Match the Odds — 1/1 white Ally token + counters for opponents' creatures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MatchTheOddsChoiceHandler:
    operation: str = MATCH_THE_ODDS_OP
    handler_id: str = MATCH_THE_ODDS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.ally_token_scaled_counters"
    rule_references: tuple[str, ...] = ("111.2", "122.1a", "608.2b")
    capability_dependencies: tuple[str, ...] = (MATCH_THE_ODDS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_49_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "cards",
        "cards.counters",
    )
    replay_fixture: str = "match_the_odds_ally_token"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_49_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_49_version for {MATCH_THE_ODDS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = MatchTheOddsIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": MATCH_THE_ODDS_OP,
                    "p2_b5_49_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_token_creation",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_49_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_49_version for {MATCH_THE_ODDS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = MatchTheOddsIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_49_CHOICE_HANDLERS = (
    LostDaysChoiceHandler(),
    MatchTheOddsChoiceHandler(),
)
