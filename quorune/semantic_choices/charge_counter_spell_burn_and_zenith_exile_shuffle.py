"""Semantic choice handlers for Sphinx-Bone Wand (optional charge counter
placement and any-target damage) and Red Sun's Zenith (X damage to any target,
death-to-exile replacement, and shuffle into owner's library).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.charge_counter_spell_burn_and_zenith_exile_shuffle import (
    RED_SUNS_ZENITH_CAPABILITY,
    RED_SUNS_ZENITH_HANDLER_ID,
    RED_SUNS_ZENITH_NAME,
    RED_SUNS_ZENITH_OP,
    SPHINX_BONE_WAND_CAPABILITY,
    SPHINX_BONE_WAND_HANDLER_ID,
    SPHINX_BONE_WAND_NAME,
    SPHINX_BONE_WAND_OP,
    RedSunsZenithIntent,
    SphinxBoneWandIntent,
    is_legal_any_target,
    legal_any_target_refs,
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


def _extract_bool_choice(response: Any, field_name: str) -> bool:
    if isinstance(response, Mapping) and field_name in response:
        raw = response[field_name]
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            val = raw.strip().lower()
            if val in ("true", "yes", "1"):
                return True
            if val in ("false", "no", "0"):
                return False
    val = _extract_str(response, field_name).strip().lower()
    if val in ("yes", "true", "1"):
        return True
    if val in ("no", "false", "0"):
        return False
    raise SemanticChoiceError(f"Expected boolean/yes-no choice for {field_name!r}, got {response!r}")


# ---------------------------------------------------------------------------
# Sphinx-Bone Wand
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SphinxBoneWandChoiceHandler:
    handler_id: str = SPHINX_BONE_WAND_HANDLER_ID
    operation: str = SPHINX_BONE_WAND_OP
    capability: str = SPHINX_BONE_WAND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1d",
        "CR 120.3a",
        "CR 120.3b",
        "CR 120.3c",
        "CR 120.3e",
        "CR 122.1",
        "CR 603.2",
        "CR 603.3",
        "CR 603.5",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (SPHINX_BONE_WAND_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        # Step 1: bind a target if not yet chosen.
        if not target_ref:
            legal_targets = legal_any_target_refs(host_or_query)
            if not legal_targets:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="sphinx_bone_wand_no_legal_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        SphinxBoneWandIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref="",
                            put_counter=False,
                            had_target=False,
                            target_illegal=True,
                        ),
                    ),
                )
            continuation = {
                "op": SPHINX_BONE_WAND_OP,
                "phase": "choose_target",
                "controller": controller,
                "source_ref": source_ref,
                "legal_targets": legal_targets,
            }
            request = SemanticChoiceRequest(
                prompt=f"{SPHINX_BONE_WAND_NAME}: Choose any target.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_targets,
                    zones=("battlefield", "players"),
                    minimum=1,
                    maximum=1,
                    visibility="public",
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
            )

        # If target already became illegal before asking "may", fizzle immediately (Ruling 3).
        if not had_target or target_illegal or not is_legal_any_target(host_or_query, target_ref):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sphinx_bone_wand_target_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SphinxBoneWandIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        put_counter=False,
                        had_target=had_target,
                        target_illegal=True,
                    ),
                ),
            )

        # Step 2: if put_counter was already bound, auto-continue.
        if "put_counter" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sphinx_bone_wand_choice_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SphinxBoneWandIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        put_counter=bool(effect.get("put_counter")),
                        had_target=had_target,
                        target_illegal=target_illegal,
                    ),
                ),
            )

        continuation = {
            "op": SPHINX_BONE_WAND_OP,
            "phase": "choose_counter",
            "controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
            "had_target": had_target,
            "target_illegal": target_illegal,
        }
        request = SemanticChoiceRequest(
            prompt=f"{SPHINX_BONE_WAND_NAME}: Put a charge counter on it?",
            choice=ScalarChoice(
                field_name="put_counter",
                legal_values=("yes", "no"),
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "phase": "choose_counter",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        phase = str(continuation_effect.get("phase") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")

        if phase == "choose_target":
            legal_targets = tuple(continuation_effect.get("legal_targets") or ())
            chosen = _extract_single_ref(response, "target_ref")
            if not chosen or (legal_targets and chosen not in legal_targets):
                raise SemanticChoiceError(
                    f"{SPHINX_BONE_WAND_NAME}: target {chosen!r} is not legal."
                )
            next_effect = FrozenMap(
                {
                    "op": SPHINX_BONE_WAND_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": chosen,
                    "had_target": True,
                    "target_illegal": False,
                }
            )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(next_effect,),
            )

        if phase == "choose_counter":
            put_counter = _extract_bool_choice(response, "put_counter")
            target_ref = str(continuation_effect.get("target_ref") or "")
            return SemanticChoiceCompletion(
                intents=(
                    SphinxBoneWandIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        put_counter=put_counter,
                        had_target=bool(continuation_effect.get("had_target", True)),
                        target_illegal=bool(continuation_effect.get("target_illegal", False)),
                    ),
                ),
            )

        raise SemanticChoiceError(f"{SPHINX_BONE_WAND_NAME}: unknown phase {phase!r}.")


# ---------------------------------------------------------------------------
# Red Sun's Zenith
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RedSunsZenithChoiceHandler:
    handler_id: str = RED_SUNS_ZENITH_HANDLER_ID
    operation: str = RED_SUNS_ZENITH_OP
    capability: str = RED_SUNS_ZENITH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3a",
        "CR 120.3b",
        "CR 120.3c",
        "CR 120.3e",
        "CR 608.2b",
        "CR 608.2h",
        "CR 608.2n",
        "CR 614.1",
        "CR 614.1a",
        "CR 614.6",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (RED_SUNS_ZENITH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "card_object_id", "")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        x_raw = effect.get("x_value", 0)
        x_value = max(0, int(x_raw)) if isinstance(x_raw, (int, str)) and not isinstance(x_raw, bool) else 0
        turn_seq_raw = effect.get("turn_sequence")
        turn_sequence = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        if not target_ref:
            legal_targets = legal_any_target_refs(host_or_query)
            if not legal_targets:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="red_suns_zenith_no_legal_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        RedSunsZenithIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref="",
                            x_value=x_value,
                            had_target=False,
                            target_illegal=True,
                            turn_sequence=turn_sequence,
                        ),
                    ),
                )
            continuation = {
                "op": RED_SUNS_ZENITH_OP,
                "phase": "choose_target",
                "controller": controller,
                "source_ref": source_ref,
                "x_value": x_value,
                "turn_sequence": turn_sequence,
                "legal_targets": legal_targets,
            }
            request = SemanticChoiceRequest(
                prompt=f"{RED_SUNS_ZENITH_NAME}: Choose any target for {x_value} damage.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_targets,
                    zones=("battlefield", "players"),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_value,
                        "phase": "choose_target",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "red_suns_zenith_target_illegal"
                    if (not had_target or target_illegal or not is_legal_any_target(host_or_query, target_ref))
                    else "red_suns_zenith_resolve"
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                RedSunsZenithIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    x_value=x_value,
                    had_target=had_target,
                    target_illegal=target_illegal,
                    turn_sequence=turn_sequence,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        phase = str(continuation_effect.get("phase") or "")
        if phase != "choose_target":
            raise SemanticChoiceError(f"{RED_SUNS_ZENITH_NAME}: unknown phase {phase!r}.")
        legal_targets = tuple(continuation_effect.get("legal_targets") or ())
        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or (legal_targets and chosen not in legal_targets):
            raise SemanticChoiceError(
                f"{RED_SUNS_ZENITH_NAME}: target {chosen!r} is not legal."
            )
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_sequence = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        return SemanticChoiceCompletion(
            intents=(
                RedSunsZenithIntent(
                    controller=str(continuation_effect.get("controller") or ""),
                    source_ref=str(continuation_effect.get("source_ref") or ""),
                    target_ref=chosen,
                    x_value=max(0, int(continuation_effect.get("x_value", 0))),
                    had_target=True,
                    target_illegal=False,
                    turn_sequence=turn_sequence,
                ),
            ),
        )


CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS: tuple[Any, ...] = (
    SphinxBoneWandChoiceHandler(),
    RedSunsZenithChoiceHandler(),
)


def register_charge_counter_spell_burn_and_zenith_exile_shuffle_choices(
    registry: Any,
) -> None:
    """Register Sphinx-Bone Wand and Red Sun's Zenith choice handlers."""
    for handler in CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS",
    "RedSunsZenithChoiceHandler",
    "SphinxBoneWandChoiceHandler",
    "register_charge_counter_spell_burn_and_zenith_exile_shuffle_choices",
)
