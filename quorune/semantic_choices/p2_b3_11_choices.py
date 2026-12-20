"""Stage B semantic choice handler for Sparkshaper Visionary (``p2-b3-11`` / ``p2-sb-71``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_11_runtime import (
    SPARKSHAPER_ANIMATE_DEPS,
    SPARKSHAPER_ANIMATE_HANDLER_ID,
    SPARKSHAPER_ANIMATE_OP,
    SparkshaperVisionaryAnimateIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_planeswalkers(query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != controller:
            continue
        types = {str(t).casefold() for t in row.types}
        if "planeswalker" in types:
            refs.append(row.ref)
    return tuple(sorted(refs))


@dataclass(frozen=True, slots=True)
class SparkshaperVisionaryAnimateChoiceHandler:
    operation: str = SPARKSHAPER_ANIMATE_OP
    handler_id: str = SPARKSHAPER_ANIMATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "507.1",
        "603.2",
        "606.2",
        "611.2c",
        "613.1d",
        "613.1e",
        "613.1f",
        "613.4b",
        "701.18",
        "702.9",
        "702.11",
    )
    capability_dependencies: tuple[str, ...] = SPARKSHAPER_ANIMATE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_11_version",
        "power",
        "toughness",
        "colors",
        "card_types",
        "subtypes",
        "keywords",
        "scry_count",
        "_source_object_id",
        "_source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("create_resolution_continuous_effect_components",)
    replay_fixture: str = "sparkshaper-visionary"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_71",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = context.actor
        if actor not in context.query.active_seats:
            raise SemanticChoiceError("Sparkshaper Visionary requires an active controller")
        candidates = _eligible_planeswalkers(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": ()}),
                auto_continue=AutoContinue(
                    reason="No planeswalkers you control to animate with Sparkshaper Visionary.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose any number of target planeswalkers you control to become "
                    "3/3 blue Bird creatures with flying, hexproof, and combat-damage scry 1 until end of turn."
                ),
                kind="choose_objects",
                actor=actor,
                choice=ObjectChoice(
                    legal_refs=candidates,
                    min_count=0,
                    max_count=len(candidates),
                    ordered=False,
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        selection: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if context.source is None or not context.source.stack_ref:
            raise SemanticChoiceError("Sparkshaper Visionary requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        candidates = set(effect.get("_candidates") or ())
        if selection is None:
            chosen: tuple[str, ...] = ()
        elif isinstance(selection, Mapping):
            raw = selection.get("refs", selection.get("targets", selection.get("selected", ())))
            chosen = tuple(str(r) for r in raw) if isinstance(raw, (list, tuple)) else ()
        elif isinstance(selection, (list, tuple)):
            chosen = tuple(str(r) for r in selection)
        else:
            raise SemanticChoiceError(f"Unsupported Sparkshaper Visionary selection {selection!r}")

        if len(chosen) != len(set(chosen)):
            raise SemanticChoiceError("Sparkshaper Visionary target selection must not contain duplicates")
        invalid = [ref for ref in chosen if ref not in candidates]
        if invalid:
            raise SemanticChoiceError(f"Illegal Sparkshaper Visionary target(s): {invalid!r}")

        power = effect.get("power", 3)
        toughness = effect.get("toughness", 3)
        colors = tuple(str(c) for c in (effect.get("colors") or ("U",)))
        card_types = tuple(str(t) for t in (effect.get("card_types") or ("Creature",)))
        subtypes = tuple(str(t) for t in (effect.get("subtypes") or ("Bird",)))
        keywords = tuple(str(k) for k in (effect.get("keywords") or ("Flying", "Hexproof")))
        scry_count = effect.get("scry_count", 1)
        raw_src_oid = effect.get("_source_object_id")
        raw_src_lid = effect.get("_source_logical_object_id")
        intent = SparkshaperVisionaryAnimateIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=raw_src_oid if isinstance(raw_src_oid, str) and raw_src_oid else None,
            source_logical_object_id=raw_src_lid if isinstance(raw_src_lid, str) and raw_src_lid else None,
            target_refs=chosen,
            power=power,
            toughness=toughness,
            colors=colors,
            card_types=card_types,
            subtypes=subtypes,
            keywords=keywords,
            scry_count=scry_count,
            reason=context.default_reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    SparkshaperVisionaryAnimateChoiceHandler(),
)

__all__ = [
    "P2_B3_11_CHOICE_HANDLERS",
    "SparkshaperVisionaryAnimateChoiceHandler",
]
