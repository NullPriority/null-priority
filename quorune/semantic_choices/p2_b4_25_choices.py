"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-145``
(``p2-b4-25``).

1. ``TromokratisConditionalHexproofChoiceHandler`` — Auto-continues with
   ``TromokratisConditionalHexproofIntent`` evaluating whether Tromokratis
   currently has hexproof (true unless attacking or blocking).
2. ``TromokratisAllBlockRestrictionChoiceHandler`` — Auto-continues with
   ``TromokratisAllBlockRestrictionIntent`` validating CR 509.1b block
   assignments against all creatures controlled by the defending player.
3. ``OpenIntoWonderChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to select X target creatures on the battlefield (or auto-continues if X == 0,
   targets are already supplied, or fewer/no legal creatures exist).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_25_runtime import (
    OPEN_INTO_WONDER_CAPABILITY,
    OPEN_INTO_WONDER_HANDLER_ID,
    OPEN_INTO_WONDER_NAME,
    OPEN_INTO_WONDER_OP,
    TROMOKRATIS_ALL_BLOCK_CAPABILITY,
    TROMOKRATIS_ALL_BLOCK_HANDLER_ID,
    TROMOKRATIS_ALL_BLOCK_OP,
    TROMOKRATIS_HEXPROOF_CAPABILITY,
    TROMOKRATIS_HEXPROOF_HANDLER_ID,
    TROMOKRATIS_HEXPROOF_OP,
    TROMOKRATIS_NAME,
    OpenIntoWonderIntent,
    TromokratisAllBlockRestrictionIntent,
    TromokratisConditionalHexproofIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "target_refs" in response:
            raw = response["target_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "target_ref" in response:
            raw = (response["target_ref"],)
        elif "object_ref" in response:
            raw = (response["object_ref"],)
        elif "selected_ref" in response:
            raw = (response["selected_ref"],)
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


# ---------------------------------------------------------------------------
# 1. Tromokratis — conditional hexproof
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TromokratisConditionalHexproofChoiceHandler:
    operation: str = TROMOKRATIS_HEXPROOF_OP
    handler_id: str = TROMOKRATIS_HEXPROOF_HANDLER_ID
    schema_version: int = 1
    family: str = "static.conditional_hexproof_unless_attacking_or_blocking"
    rule_references: tuple[str, ...] = ("604.1", "613.1f", "702.11")
    capability_dependencies: tuple[str, ...] = (TROMOKRATIS_HEXPROOF_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_25_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "tromokratis-conditional-hexproof"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_145",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (conditional hexproof)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TROMOKRATIS_HEXPROOF_OP,
                    "p2_b4_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(
                TromokratisConditionalHexproofIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TROMOKRATIS_NAME}: evaluate conditional hexproof",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (conditional hexproof)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                TromokratisConditionalHexproofIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Tromokratis — all-or-nothing block restriction
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TromokratisAllBlockRestrictionChoiceHandler:
    operation: str = TROMOKRATIS_ALL_BLOCK_OP
    handler_id: str = TROMOKRATIS_ALL_BLOCK_HANDLER_ID
    schema_version: int = 1
    family: str = "static.cant_be_blocked_unless_all_block"
    rule_references: tuple[str, ...] = ("509.1b", "604.1", "604.2")
    capability_dependencies: tuple[str, ...] = (TROMOKRATIS_ALL_BLOCK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_25_version",
        "_actor",
        "_source_ref",
        "defending_player",
        "assigned_blocker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "defending_player",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "tromokratis-all-block-restriction"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_145",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (all-block restriction)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = str(effect.get("defending_player") or "")
        assigned = tuple(
            str(r) for r in (effect.get("assigned_blocker_refs") or ())
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TROMOKRATIS_ALL_BLOCK_OP,
                    "p2_b4_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "defending_player": defending_player,
                    "assigned_blocker_refs": assigned,
                }
            ),
            preparation_intents=(
                TromokratisAllBlockRestrictionIntent(
                    actor=actor,
                    source_ref=source_ref,
                    defending_player=defending_player,
                    assigned_blocker_refs=assigned,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TROMOKRATIS_NAME}: evaluate all-block restriction",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Tromokratis (all-block restriction)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = str(effect.get("defending_player") or "")
        assigned = tuple(
            str(r) for r in (effect.get("assigned_blocker_refs") or ())
        )
        return SemanticChoiceCompletion(
            intents=(
                TromokratisAllBlockRestrictionIntent(
                    actor=actor,
                    source_ref=source_ref,
                    defending_player=defending_player,
                    assigned_blocker_refs=assigned,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Open into Wonder
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class OpenIntoWonderChoiceHandler:
    operation: str = OPEN_INTO_WONDER_OP
    handler_id: str = OPEN_INTO_WONDER_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_targets_unblockable_combat_draw"
    rule_references: tuple[str, ...] = (
        "107.3a",
        "509.1b",
        "603.2",
        "611.2a",
        "613.1f",
    )
    capability_dependencies: tuple[str, ...] = (OPEN_INTO_WONDER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_25_version",
        "_actor",
        "_source_ref",
        "x_value",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("players.stats", "annotations")
    replay_fixture: str = "open-into-wonder-unblockable-draw"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_145",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Open into Wonder"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_raw = effect.get("x_value", 0)
        x_value = max(0, int(x_raw)) if x_raw is not None else 0
        turn_seq = _current_turn_sequence(context)

        preset_targets = tuple(
            str(r) for r in (effect.get("target_refs") or ()) if r
        )
        if x_value == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": OPEN_INTO_WONDER_OP,
                        "p2_b4_25_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": 0,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(
                    OpenIntoWonderIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=0,
                        target_refs=(),
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{OPEN_INTO_WONDER_NAME}: X is 0 (no targets)",
                    prepend_effects=(),
                ),
            )

        if preset_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": OPEN_INTO_WONDER_OP,
                        "p2_b4_25_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "target_refs": preset_targets[:x_value],
                    }
                ),
                preparation_intents=(
                    OpenIntoWonderIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_refs=preset_targets[:x_value],
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{OPEN_INTO_WONDER_NAME}: targets pre-selected on cast",
                    prepend_effects=(),
                ),
            )

        candidates = legal_battlefield_creatures(context)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": OPEN_INTO_WONDER_OP,
                        "p2_b4_25_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(
                    OpenIntoWonderIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_refs=(),
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{OPEN_INTO_WONDER_NAME}: no legal creature targets",
                    prepend_effects=(),
                ),
            )

        max_select = min(x_value, len(candidate_refs))
        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=max_select,
            maximum=max_select,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose {max_select} target creature(s) for {OPEN_INTO_WONDER_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": OPEN_INTO_WONDER_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": OPEN_INTO_WONDER_OP,
                    "p2_b4_25_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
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
        if effect.get("p2_b4_25_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_25_version for Open into Wonder"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_raw = effect.get("x_value", 0)
        x_value = max(0, int(x_raw)) if x_raw is not None else 0
        turn_seq = _current_turn_sequence(context)

        selected = _extract_selected_refs(response, "target_refs")
        legal_refs = {str(c.ref) for c in legal_battlefield_creatures(context)}
        valid_unique: list[str] = []
        seen: set[str] = set()
        for ref in selected:
            if ref in legal_refs and ref not in seen:
                seen.add(ref)
                valid_unique.append(ref)
        if x_value >= 0:
            valid_unique = valid_unique[:x_value]

        return SemanticChoiceCompletion(
            intents=(
                OpenIntoWonderIntent(
                    actor=actor,
                    source_ref=source_ref,
                    x_value=x_value,
                    target_refs=tuple(valid_unique),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_25_CHOICE_HANDLERS = (
    TromokratisConditionalHexproofChoiceHandler(),
    TromokratisAllBlockRestrictionChoiceHandler(),
    OpenIntoWonderChoiceHandler(),
)
