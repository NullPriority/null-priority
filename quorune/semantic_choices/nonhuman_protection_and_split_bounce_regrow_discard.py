"""Semantic choice handlers for:
- Spare from Evil (creatures you control gain protection from non-Human
  creatures until end of turn).
- Rise // Fall:
  - Rise (return target creature card from a graveyard and target creature on
    the battlefield to their owners' hands).
  - Fall (target player reveals two cards at random from their hand, then
    discards each nonland card revealed this way).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.nonhuman_protection_and_split_bounce_regrow_discard import (
    FALL_CAPABILITY,
    FALL_FACE_NAME,
    FALL_HANDLER_ID,
    FALL_OP,
    FALL_REVEAL_COUNT,
    RISE_CAPABILITY,
    RISE_FACE_NAME,
    RISE_HANDLER_ID,
    RISE_OP,
    SPARE_FROM_EVIL_CAPABILITY,
    SPARE_FROM_EVIL_HANDLER_ID,
    SPARE_FROM_EVIL_NAME,
    SPARE_FROM_EVIL_OP,
    FallRandomDiscardIntent,
    RiseBounceRegrowIntent,
    SpareFromEvilIntent,
    choose_fall_random_reveals,
    creature_refs_controlled_by,
    is_fall_player_target_legal,
    is_rise_battlefield_target_legal,
    is_rise_graveyard_target_legal,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


# ---------------------------------------------------------------------------
# Spare from Evil
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpareFromEvilChoiceHandler:
    """Choice handler for Spare from Evil: no interactive choice is required
    on resolution. Snapshots all creatures currently controlled by the caster
    so creatures that enter or change control later in the turn do not gain
    protection (2011-09-22 ruling).
    """

    handler_id: str = SPARE_FROM_EVIL_HANDLER_ID
    operation: str = SPARE_FROM_EVIL_OP
    capability: str = SPARE_FROM_EVIL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 514.2",
        "CR 608.2h",
        "CR 702.16",
    )
    capability_dependencies: tuple[str, ...] = (SPARE_FROM_EVIL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        turn_seq = _optional_int(effect.get("turn_sequence"))
        granted_refs = creature_refs_controlled_by(host_or_query, controller)

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": SPARE_FROM_EVIL_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "granted_refs": granted_refs,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(
                SpareFromEvilIntent(
                    controller=controller,
                    source_ref=source_ref,
                    granted_refs=granted_refs,
                    turn_sequence=turn_seq,
                ),
            ),
            auto_continue=AutoContinue(
                reason="spare_from_evil_no_choice_required",
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{SPARE_FROM_EVIL_NAME} does not require an interactive choice on resolution."
        )


# ---------------------------------------------------------------------------
# Rise (half of Rise // Fall)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RiseBounceRegrowChoiceHandler:
    """Choice handler for Rise (half of Rise // Fall): targets a creature card
    in any graveyard and a creature on the battlefield. No interactive choice
    is required on resolution; both targets are validated independently
    (CR 608.2b).
    """

    handler_id: str = RISE_HANDLER_ID
    operation: str = RISE_OP
    capability: str = RISE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 400.3",
        "CR 608.2b",
        "CR 609.3",
        "CR 709",
    )
    capability_dependencies: tuple[str, ...] = (RISE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        targets = getattr(item, "targets", ()) or ()
        gy_ref = str(
            effect.get("graveyard_card_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        bf_ref = str(
            effect.get("battlefield_card_ref")
            or (targets[1] if len(targets) >= 2 else "")
            or ""
        )
        turn_seq = _optional_int(effect.get("turn_sequence"))

        gy_legal = is_rise_graveyard_target_legal(host_or_query, gy_ref)
        bf_legal = is_rise_battlefield_target_legal(host_or_query, bf_ref)
        reason = (
            "rise_both_targets_illegal_fizzle"
            if (not gy_legal and not bf_legal)
            else "rise_no_choice_required"
        )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": RISE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "graveyard_card_ref": gy_ref,
                    "battlefield_card_ref": bf_ref,
                    "gy_legal": gy_legal,
                    "bf_legal": bf_legal,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(
                RiseBounceRegrowIntent(
                    controller=controller,
                    source_ref=source_ref,
                    graveyard_card_ref=gy_ref,
                    battlefield_card_ref=bf_ref,
                    gy_legal=gy_legal,
                    bf_legal=bf_legal,
                    turn_sequence=turn_seq,
                ),
            ),
            auto_continue=AutoContinue(reason=reason),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{RISE_FACE_NAME} does not require an interactive choice on resolution."
        )


# ---------------------------------------------------------------------------
# Fall (half of Rise // Fall)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FallRandomDiscardChoiceHandler:
    """Choice handler for Fall (half of Rise // Fall): target player reveals
    up to two cards at random from their hand (deterministic replay-safe seed)
    and discards each nonland card revealed this way.
    """

    handler_id: str = FALL_HANDLER_ID
    operation: str = FALL_OP
    capability: str = FALL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2b",
        "CR 701.9",
        "CR 701.12",
        "CR 709",
    )
    capability_dependencies: tuple[str, ...] = (FALL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        targets = getattr(item, "targets", ()) or ()
        target_player = str(
            effect.get("target_player")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        turn_seq = _optional_int(effect.get("turn_sequence"))
        raw_seed = str(effect.get("random_seed") or "")
        explicit_revealed = effect.get("revealed_refs")

        player_legal = is_fall_player_target_legal(host_or_query, target_player)
        if not player_legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FALL_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_player": target_player,
                        "revealed_refs": (),
                        "player_legal": False,
                        "random_seed": raw_seed,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    FallRandomDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        revealed_refs=(),
                        player_legal=False,
                        random_seed=raw_seed,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(reason="fall_target_player_illegal_fizzle"),
            )

        revealed_refs, seed_used = choose_fall_random_reveals(
            host_or_query,
            target_player,
            count=FALL_REVEAL_COUNT,
            source_ref=source_ref,
            turn_sequence=turn_seq,
            random_seed=raw_seed,
            explicit_revealed_refs=explicit_revealed,
        )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": FALL_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "revealed_refs": revealed_refs,
                    "player_legal": True,
                    "random_seed": seed_used,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(
                FallRandomDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    revealed_refs=revealed_refs,
                    player_legal=True,
                    random_seed=seed_used,
                    turn_sequence=turn_seq,
                ),
            ),
            auto_continue=AutoContinue(reason="fall_no_choice_required"),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{FALL_FACE_NAME} does not require an interactive choice on resolution."
        )


NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS: tuple[
    Any, ...
] = (
    SpareFromEvilChoiceHandler(),
    RiseBounceRegrowChoiceHandler(),
    FallRandomDiscardChoiceHandler(),
)

__all__ = [
    "NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_CHOICE_HANDLERS",
    "FallRandomDiscardChoiceHandler",
    "RiseBounceRegrowChoiceHandler",
    "SpareFromEvilChoiceHandler",
]
