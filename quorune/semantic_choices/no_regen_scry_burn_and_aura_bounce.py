"""Semantic choice handlers for Rage of Purphoros (target creature, 4 damage,
no regeneration this turn, scry 1) and Hubris (target creature; return it and
all Auras attached to it to their owners' hands).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.no_regen_scry_burn_and_aura_bounce import (
    HUBRIS_CAPABILITY,
    HUBRIS_HANDLER_ID,
    HUBRIS_NAME,
    HUBRIS_OP,
    RAGE_OF_PURPHOROS_CAPABILITY,
    RAGE_OF_PURPHOROS_HANDLER_ID,
    RAGE_OF_PURPHOROS_NAME,
    RAGE_OF_PURPHOROS_OP,
    HubrisIntent,
    RageOfPurphorosIntent,
    is_legal_creature_target,
    legal_creature_target_refs,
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
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
    shared_extract_str_01e289f5 as _extract_str,
)


def _extract_turn_seq(mapping: Mapping[str, Any]) -> int | None:
    raw = mapping.get("turn_sequence")
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _extract_scry_choice(response: Any) -> bool:
    if isinstance(response, Mapping) and isinstance(response.get("scry_put_bottom"), bool):
        return response["scry_put_bottom"]
    raw = _extract_str(response, "scry_put_bottom").lower()
    if raw not in {"top", "bottom"}:
        raise SemanticChoiceError(
            f"{RAGE_OF_PURPHOROS_NAME}: expected 'top' or 'bottom' for scry_put_bottom, got {raw!r}"
        )
    return raw == "bottom"


# ---------------------------------------------------------------------------
# Rage of Purphoros
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RageOfPurphorosChoiceHandler:
    handler_id: str = RAGE_OF_PURPHOROS_HANDLER_ID
    operation: str = RAGE_OF_PURPHOROS_OP
    capability: str = RAGE_OF_PURPHOROS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3",
        "CR 608.2b",
        "CR 701.19",
        "CR 701.22",
    )
    capability_dependencies: tuple[str, ...] = (RAGE_OF_PURPHOROS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        prevented = int(effect.get("prevented_damage", 0) or 0)
        redirected_to_ref = str(effect.get("redirected_to_ref") or "")
        redirected_to_kind = str(effect.get("redirected_to_kind") or "")
        scry_raw = effect.get("scry_put_bottom")
        scry_put_bottom = scry_raw if isinstance(scry_raw, bool) else None
        turn_seq = _extract_turn_seq(effect)

        # If target is already bound and illegal/missing -> fizzle immediately (no scry).
        if target_illegal or not had_target:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rage_of_purphoros_fizzled"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RageOfPurphorosIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        had_target=had_target,
                        target_illegal=True,
                        prevented_damage=prevented,
                        redirected_to_ref=redirected_to_ref,
                        redirected_to_kind=redirected_to_kind,
                        scry_put_bottom=None,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        if target_ref:
            if not is_legal_creature_target(host_or_query, target_ref):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="rage_of_purphoros_target_illegal"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        RageOfPurphorosIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=target_ref,
                            had_target=True,
                            target_illegal=True,
                            prevented_damage=prevented,
                            redirected_to_ref=redirected_to_ref,
                            redirected_to_kind=redirected_to_kind,
                            scry_put_bottom=None,
                            turn_sequence=turn_seq,
                        ),
                    ),
                )
            if scry_put_bottom is not None:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="rage_of_purphoros_fully_bound"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        RageOfPurphorosIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=target_ref,
                            had_target=True,
                            target_illegal=False,
                            prevented_damage=prevented,
                            redirected_to_ref=redirected_to_ref,
                            redirected_to_kind=redirected_to_kind,
                            scry_put_bottom=scry_put_bottom,
                            turn_sequence=turn_seq,
                        ),
                    ),
                )
            continuation = {
                "op": RAGE_OF_PURPHOROS_OP,
                "stage": "scry",
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
                "prevented_damage": prevented,
                "redirected_to_ref": redirected_to_ref,
                "redirected_to_kind": redirected_to_kind,
                "turn_sequence": turn_seq,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{RAGE_OF_PURPHOROS_NAME}: Scry 1 — put the top card of "
                    "your library on the top or bottom."
                ),
                choice=ScalarChoice(
                    field_name="scry_put_bottom",
                    legal_values=("top", "bottom"),
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "phase": "scry_1",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
                auto_continue=None,
            )

        legal_refs = legal_creature_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rage_of_purphoros_no_legal_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    RageOfPurphorosIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        had_target=False,
                        target_illegal=True,
                        prevented_damage=prevented,
                        redirected_to_ref=redirected_to_ref,
                        redirected_to_kind=redirected_to_kind,
                        scry_put_bottom=None,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        continuation = {
            "op": RAGE_OF_PURPHOROS_OP,
            "stage": "target",
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
            "prevented_damage": prevented,
            "redirected_to_ref": redirected_to_ref,
            "redirected_to_kind": redirected_to_kind,
            "scry_put_bottom": scry_put_bottom,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=f"{RAGE_OF_PURPHOROS_NAME}: Choose target creature to deal 4 damage to.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "choose_target",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        stage = str(continuation_effect.get("stage") or "target")
        prevented = int(continuation_effect.get("prevented_damage", 0) or 0)
        redirected_to_ref = str(continuation_effect.get("redirected_to_ref") or "")
        redirected_to_kind = str(continuation_effect.get("redirected_to_kind") or "")
        turn_seq = _extract_turn_seq(continuation_effect)

        if stage == "scry":
            target_ref = str(continuation_effect.get("target_ref") or "")
            scry_put_bottom = _extract_scry_choice(response)
            target_illegal = not is_legal_creature_target(host_or_query, target_ref)
            return SemanticChoiceCompletion(
                intents=(
                    RageOfPurphorosIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        had_target=bool(target_ref),
                        target_illegal=target_illegal,
                        prevented_damage=prevented,
                        redirected_to_ref=redirected_to_ref,
                        redirected_to_kind=redirected_to_kind,
                        scry_put_bottom=None if target_illegal else scry_put_bottom,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        legal_refs = tuple(continuation_effect.get("legal_refs") or ())
        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{RAGE_OF_PURPHOROS_NAME}: illegal target_ref {chosen!r}"
            )
        target_illegal = not is_legal_creature_target(host_or_query, chosen)
        scry_raw = continuation_effect.get("scry_put_bottom")
        if target_illegal or isinstance(scry_raw, bool):
            return SemanticChoiceCompletion(
                intents=(
                    RageOfPurphorosIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=chosen,
                        had_target=True,
                        target_illegal=target_illegal,
                        prevented_damage=prevented,
                        redirected_to_ref=redirected_to_ref,
                        redirected_to_kind=redirected_to_kind,
                        scry_put_bottom=scry_raw if isinstance(scry_raw, bool) and not target_illegal else None,
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": RAGE_OF_PURPHOROS_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": chosen,
                        "had_target": True,
                        "target_illegal": False,
                        "prevented_damage": prevented,
                        "redirected_to_ref": redirected_to_ref,
                        "redirected_to_kind": redirected_to_kind,
                        "turn_sequence": turn_seq,
                    }
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Hubris
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HubrisChoiceHandler:
    handler_id: str = HUBRIS_HANDLER_ID
    operation: str = HUBRIS_OP
    capability: str = HUBRIS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.7",
        "CR 115.1a",
        "CR 303.4",
        "CR 400.7",
        "CR 608.2b",
        "CR 701.3",
    )
    capability_dependencies: tuple[str, ...] = (HUBRIS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        turn_seq = _extract_turn_seq(effect)

        if target_ref or target_illegal or not had_target:
            if target_ref and not is_legal_creature_target(host_or_query, target_ref):
                target_illegal = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="hubris_target_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    HubrisIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        had_target=had_target,
                        target_illegal=target_illegal,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        legal_refs = legal_creature_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="hubris_no_legal_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    HubrisIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        had_target=False,
                        target_illegal=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        continuation = {
            "op": HUBRIS_OP,
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=f"{HUBRIS_NAME}: Choose target creature to return (with all Auras attached to it) to their owners' hands.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "choose_target",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        legal_refs = tuple(continuation_effect.get("legal_refs") or ())
        turn_seq = _extract_turn_seq(continuation_effect)
        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{HUBRIS_NAME}: illegal target_ref {chosen!r}"
            )
        target_illegal = not is_legal_creature_target(host_or_query, chosen)
        return SemanticChoiceCompletion(
            intents=(
                HubrisIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen,
                    had_target=True,
                    target_illegal=target_illegal,
                    turn_sequence=turn_seq,
                ),
            ),
        )


NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_CHOICE_HANDLERS: tuple[Any, ...] = (
    RageOfPurphorosChoiceHandler(),
    HubrisChoiceHandler(),
)


def register_no_regen_scry_burn_and_aura_bounce_choices(registry: Any) -> None:
    """Register Rage of Purphoros and Hubris choice handlers."""
    for handler in NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "HubrisChoiceHandler",
    "NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_CHOICE_HANDLERS",
    "RageOfPurphorosChoiceHandler",
    "register_no_regen_scry_burn_and_aura_bounce_choices",
)
