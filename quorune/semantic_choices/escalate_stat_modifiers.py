"""Semantic choice handlers for two-mode Escalate stat-modifier spells:
- Borrowed Grace
- Borrowed Malevolence
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, freeze_value
from ..semantic_runtime.escalate_stat_modifiers import (
    BORROWED_GRACE_CAPABILITY,
    BORROWED_GRACE_HANDLER_ID,
    BORROWED_GRACE_NAME,
    BORROWED_GRACE_OP,
    BORROWED_MALEVOLENCE_CAPABILITY,
    BORROWED_MALEVOLENCE_HANDLER_ID,
    BORROWED_MALEVOLENCE_NAME,
    BORROWED_MALEVOLENCE_OP,
    ESCALATE_RULE_REFS,
    MODE_1,
    MODE_2,
    TWO_MODE_SELECTION_VALUES,
    BorrowedGraceResolveIntent,
    BorrowedMalevolenceResolveIntent,
    canonical_escalate_modes,
    legal_creature_target_refs,
)
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _source_ref(context_or_continuation: Any) -> str:
    frame = getattr(context_or_continuation, "semantic_frame", None)
    if frame is not None:
        return str(getattr(frame, "stack_object", None) or getattr(context_or_continuation, "stack_ref", "stack:0"))
    return str(getattr(context_or_continuation, "stack_ref", "stack:0"))


def _controller(context_or_continuation: Any, effect: Mapping[str, Any]) -> str:
    raw = effect.get("controller") or effect.get("player")
    if isinstance(raw, str) and raw and not raw.startswith("$"):
        return raw
    frame = getattr(context_or_continuation, "semantic_frame", None)
    if frame is not None:
        ctrl = getattr(frame, "controller", None)
        if isinstance(ctrl, str) and ctrl:
            return ctrl
    for attr in ("stack_controller", "controller", "actor"):
        ctrl = getattr(context_or_continuation, attr, None)
        if isinstance(ctrl, str) and ctrl:
            return ctrl
    raise SemanticChoiceError("Escalate stat modifier choice requires a controller seat")


def _extract_selected_modes(raw: Any) -> tuple[str, ...]:
    try:
        return canonical_escalate_modes(raw)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class BorrowedGraceChoiceHandler:
    operation: str = BORROWED_GRACE_OP
    handler_id: str = BORROWED_GRACE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ESCALATE_RULE_REFS
    capability_dependencies: tuple[str, ...] = (
        "casting.escalate.fixed_mana",
        "choice.modal.fixed_nonrepeating",
        BORROWED_GRACE_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "controller",
        "source_ref",
        "selected_modes",
        "without_paying_mana_cost",
        "cost_reduction",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("modes",)
    mutation_path: tuple[str, ...] = ("borrowed_grace_resolve",)
    replay_fixture: str = "tests/test_escalate_stat_modifiers.py"
    test_modules: tuple[str, ...] = ("tests/test_escalate_stat_modifiers.py",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        controller = _controller(context, effect)
        source_ref = str(effect.get("source_ref") or _source_ref(context))
        without_paying = bool(effect.get("without_paying_mana_cost", False))
        cost_reduction = freeze_value(effect.get("cost_reduction") or {})
        base_effect: dict[str, Any] = {
            **dict(effect),
            "controller": controller,
            "source_ref": source_ref,
            "without_paying_mana_cost": without_paying,
            "cost_reduction": cost_reduction,
        }

        bound_modes = effect.get("selected_modes")
        if bound_modes is not None:
            modes = _extract_selected_modes(bound_modes)
            base_effect["selected_modes"] = list(modes)
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(base_effect),
                auto_continue=AutoContinue(reason=f"{BORROWED_GRACE_NAME} modes bound at cast time"),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose one or both modes for {BORROWED_GRACE_NAME} (Escalate {{1}}{{W}}).",
                choice=ScalarChoice(
                    field_name="modes",
                    legal_values=TWO_MODE_SELECTION_VALUES,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BORROWED_GRACE_NAME,
                        "escalate_cost": "{1}{W}",
                        "mode_1": "Creatures you control get +2/+0 until end of turn.",
                        "mode_2": "Creatures you control get +0/+2 until end of turn.",
                    }
                ),
            ),
            continuation_effect=FrozenMap(base_effect),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        controller = _controller(continuation, effect)
        source_ref = str(effect.get("source_ref") or _source_ref(continuation))
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Borrowed Grace response must be a mapping")
        if "modes" in response:
            modes = _extract_selected_modes(response["modes"])
        elif effect.get("selected_modes") is not None:
            modes = _extract_selected_modes(effect["selected_modes"])
        else:
            raise SemanticChoiceError("Borrowed Grace requires a 'modes' selection")

        intent = BorrowedGraceResolveIntent(
            controller=controller,
            source_ref=source_ref,
            selected_modes=modes,
            without_paying_mana_cost=bool(effect.get("without_paying_mana_cost", False)),
            cost_reduction=FrozenMap(effect.get("cost_reduction") or {}),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class BorrowedMalevolenceChoiceHandler:
    operation: str = BORROWED_MALEVOLENCE_OP
    handler_id: str = BORROWED_MALEVOLENCE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ESCALATE_RULE_REFS
    capability_dependencies: tuple[str, ...] = (
        "casting.escalate.fixed_mana",
        "choice.modal.fixed_nonrepeating",
        "target.revalidate_resolution",
        BORROWED_MALEVOLENCE_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "controller",
        "source_ref",
        "selected_modes",
        "mode_targets",
        "without_paying_mana_cost",
        "cost_reduction",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("modes", "target_ref", "mode_1_target", "mode_2_target")
    mutation_path: tuple[str, ...] = ("borrowed_malevolence_resolve",)
    replay_fixture: str = "tests/test_escalate_stat_modifiers.py"
    test_modules: tuple[str, ...] = ("tests/test_escalate_stat_modifiers.py",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        controller = _controller(context, effect)
        source_ref = str(effect.get("source_ref") or _source_ref(context))
        without_paying = bool(effect.get("without_paying_mana_cost", False))
        cost_reduction = freeze_value(effect.get("cost_reduction") or {})
        base_effect: dict[str, Any] = {
            **dict(effect),
            "controller": controller,
            "source_ref": source_ref,
            "without_paying_mana_cost": without_paying,
            "cost_reduction": cost_reduction,
        }

        bound_modes = effect.get("selected_modes")
        bound_targets = effect.get("mode_targets")
        if bound_modes is not None and isinstance(bound_targets, Mapping):
            modes = _extract_selected_modes(bound_modes)
            if all(isinstance(bound_targets.get(m), str) and bound_targets.get(m) for m in modes):
                base_effect["selected_modes"] = list(modes)
                base_effect["mode_targets"] = FrozenMap({m: str(bound_targets[m]) for m in modes})
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(base_effect),
                    auto_continue=AutoContinue(
                        reason=f"{BORROWED_MALEVOLENCE_NAME} modes and targets bound at cast time"
                    ),
                )

        query = getattr(context, "query", None)
        legal_refs = legal_creature_target_refs(query, controller) if query is not None else ()
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(base_effect),
                auto_continue=AutoContinue(reason=f"No legal creature targets for {BORROWED_MALEVOLENCE_NAME}"),
            )

        if bound_modes is None:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"Choose one or both modes for {BORROWED_MALEVOLENCE_NAME} (Escalate {{2}}).",
                    choice=ScalarChoice(
                        field_name="modes",
                        legal_values=TWO_MODE_SELECTION_VALUES,
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BORROWED_MALEVOLENCE_NAME,
                            "escalate_cost": "{2}",
                            "mode_1": "Target creature gets +1/+1 until end of turn.",
                            "mode_2": "Target creature gets -1/-1 until end of turn.",
                            "allow_same_target": True,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(base_effect),
            )

        modes = _extract_selected_modes(bound_modes)
        base_effect["selected_modes"] = list(modes)
        # ObjectChoice enforces maximum <= len(legal_refs) even when distinct=False.
        # Prompt one mode target at a time so both modes can legally target the sole creature.
        existing_targets = dict(bound_targets) if isinstance(bound_targets, Mapping) else {}
        next_mode = next(
            (m for m in modes if not (isinstance(existing_targets.get(m), str) and existing_targets.get(m))),
            modes[0],
        )
        field_name = f"{next_mode}_target"
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose a target creature for {BORROWED_MALEVOLENCE_NAME} ({next_mode}).",
                choice=ObjectChoice(
                    field_name=field_name,
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    distinct=False,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BORROWED_MALEVOLENCE_NAME,
                        "selected_modes": list(modes),
                        "current_mode": next_mode,
                        "allow_same_target": True,
                    }
                ),
            ),
            continuation_effect=FrozenMap(base_effect),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = _controller(continuation, effect)
        source_ref = str(effect.get("source_ref") or _source_ref(continuation))
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Borrowed Malevolence response must be a mapping")

        if "modes" in response:
            modes = _extract_selected_modes(response["modes"])
        elif effect.get("selected_modes") is not None:
            modes = _extract_selected_modes(effect["selected_modes"])
        else:
            raise SemanticChoiceError("Borrowed Malevolence requires a 'modes' selection")

        raw_targets = response.get("mode_targets") or effect.get("mode_targets")
        mode_targets: dict[str, str] = {}
        if isinstance(raw_targets, Mapping):
            for mode in modes:
                val = raw_targets.get(mode)
                if isinstance(val, str) and val.strip():
                    mode_targets[mode] = val.strip()
        elif "targets" in response and isinstance(response["targets"], (list, tuple)):
            seq = [str(item).strip() for item in response["targets"]]
            if len(seq) != len(modes):
                raise SemanticChoiceError(
                    f"Expected {len(modes)} target(s) for modes {modes!r}, got {len(seq)}"
                )
            for mode, ref in zip(modes, seq):
                mode_targets[mode] = ref
        else:
            if MODE_1 in modes and isinstance(response.get("mode_1_target"), str):
                mode_targets[MODE_1] = response["mode_1_target"].strip()
            if MODE_2 in modes and isinstance(response.get("mode_2_target"), str):
                mode_targets[MODE_2] = response["mode_2_target"].strip()

        if len(mode_targets) != len(modes):
            raise SemanticChoiceError(
                f"Borrowed Malevolence requires targets for all chosen modes {modes!r}"
            )

        # If a live query with cards is present, validate that target refs exist
        # at declaration time (note: resolution revalidates independently).
        if not effect.get("skip_declaration_target_check", False):
            legal_refs = set(legal_creature_target_refs(query, controller))
            if legal_refs:
                for mode, ref in mode_targets.items():
                    if ref not in legal_refs:
                        raise SemanticChoiceError(
                            f"Target {ref!r} for {mode} is not a legal creature target"
                        )

        try:
            intent = BorrowedMalevolenceResolveIntent(
                controller=controller,
                source_ref=source_ref,
                selected_modes=modes,
                mode_targets=FrozenMap(mode_targets),
                without_paying_mana_cost=bool(effect.get("without_paying_mana_cost", False)),
                cost_reduction=FrozenMap(effect.get("cost_reduction") or {}),
            )
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return SemanticChoiceCompletion(intents=(intent,))


ESCALATE_STAT_MODIFIER_CHOICE_HANDLERS = (
    BorrowedGraceChoiceHandler(),
    BorrowedMalevolenceChoiceHandler(),
)
