"""Semantic choice handlers for Soul Parry and Arashin War Beast."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.creature_damage_parry_and_combat_manifest import (
    ARASHIN_WAR_BEAST_CAPABILITY,
    ARASHIN_WAR_BEAST_HANDLER_ID,
    ARASHIN_WAR_BEAST_NAME,
    ARASHIN_WAR_BEAST_OP,
    SOUL_PARRY_CAPABILITY,
    SOUL_PARRY_HANDLER_ID,
    SOUL_PARRY_MAX_TARGETS,
    SOUL_PARRY_MIN_TARGETS,
    SOUL_PARRY_NAME,
    SOUL_PARRY_OP,
    ArashinWarBeastManifestIntent,
    SoulParryIntent,
    legal_creature_target_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_selected_refs_0afef171 as _extract_selected_refs,
)


def _resolve_controller(effect: Mapping[str, Any], item: Any) -> str:
    raw = str(effect.get("controller") or effect.get("player") or getattr(item, "controller", "") or "")
    if raw == "$controller":
        return str(getattr(item, "controller", "") or "")
    return raw


def _resolve_source_ref(effect: Mapping[str, Any], item: Any) -> str:
    return str(effect.get("source_ref") or getattr(item, "ref", "") or "")


@dataclass(frozen=True)
class SoulParryChoiceHandler:
    """Choose 1 or 2 target creatures; prevent all damage they would deal this turn."""

    handler_id: str = SOUL_PARRY_HANDLER_ID
    operation: str = SOUL_PARRY_OP
    capability: str = SOUL_PARRY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 514.2",
        "CR 608.2b",
        "CR 615.1",
        "CR 615.7",
    )
    capability_dependencies: tuple[str, ...] = (SOUL_PARRY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        explicit = effect.get("target_refs")
        if isinstance(explicit, (list, tuple)) and len(explicit) > 0:
            refs = tuple(str(r) for r in explicit if r)
            if len(set(refs)) != len(refs):
                raise SemanticChoiceError(
                    f"{SOUL_PARRY_NAME} target creatures must be distinct: {refs!r}"
                )
            if not (SOUL_PARRY_MIN_TARGETS <= len(refs) <= SOUL_PARRY_MAX_TARGETS):
                raise SemanticChoiceError(
                    f"{SOUL_PARRY_NAME} requires {SOUL_PARRY_MIN_TARGETS} or "
                    f"{SOUL_PARRY_MAX_TARGETS} target creatures, got {len(refs)}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="soul_parry_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SoulParryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=refs,
                    ),
                ),
            )

        legal_refs = legal_creature_target_refs(
            host_or_query,
            controller=controller,
            source_ref=source_ref,
        )
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="soul_parry_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SoulParryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                    ),
                ),
            )

        max_targets = min(SOUL_PARRY_MAX_TARGETS, len(legal_refs))
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=(
                f"{SOUL_PARRY_NAME}: Choose one or two target creatures. "
                "Prevent all damage they would deal this turn."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=SOUL_PARRY_MIN_TARGETS,
                maximum=max_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SOUL_PARRY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        legal_refs = set(
            effect.get("legal_refs")
            or legal_creature_target_refs(
                host_or_query,
                controller=controller,
                source_ref=source_ref,
            )
        )
        chosen = tuple(_extract_selected_refs(response, "target_refs"))
        if not (SOUL_PARRY_MIN_TARGETS <= len(chosen) <= SOUL_PARRY_MAX_TARGETS):
            raise SemanticChoiceError(
                f"{SOUL_PARRY_NAME} requires {SOUL_PARRY_MIN_TARGETS} or "
                f"{SOUL_PARRY_MAX_TARGETS} target creatures, got {len(chosen)}"
            )
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(
                f"{SOUL_PARRY_NAME} target creatures must be distinct: {chosen!r}"
            )
        illegal = [ref for ref in chosen if ref not in legal_refs]
        if illegal:
            raise SemanticChoiceError(
                f"{SOUL_PARRY_NAME} illegal target creature selection(s): {illegal!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SoulParryIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_refs=chosen,
                ),
            ),
        )


@dataclass(frozen=True)
class ArashinWarBeastChoiceHandler:
    """Trigger handler: manifest top card of library once per combat damage step."""

    handler_id: str = ARASHIN_WAR_BEAST_HANDLER_ID
    operation: str = ARASHIN_WAR_BEAST_OP
    capability: str = ARASHIN_WAR_BEAST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 510.1",
        "CR 510.2",
        "CR 603.2",
        "CR 603.2c",
        "CR 701.40a",
        "CR 701.40b",
        "CR 708.2",
        "CR 708.2a",
    )
    capability_dependencies: tuple[str, ...] = (ARASHIN_WAR_BEAST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        _ = host_or_query
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        step_id = str(effect.get("combat_damage_step_id") or "combat_damage_1")
        raw_blockers = effect.get("blocking_creature_refs")
        if isinstance(raw_blockers, (list, tuple)):
            blocking_refs = tuple(str(r) for r in raw_blockers if r)
            combat_damage_dealt = bool(effect.get("combat_damage_dealt", len(blocking_refs) > 0))
        else:
            blocking_refs = ()
            combat_damage_dealt = bool(effect.get("combat_damage_dealt", True))

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="arashin_war_beast_manifest_trigger"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                ArashinWarBeastManifestIntent(
                    controller=controller,
                    source_ref=source_ref,
                    combat_damage_step_id=step_id,
                    blocking_creature_refs=blocking_refs,
                    combat_damage_dealt=combat_damage_dealt,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        _ = host_or_query, request, response
        controller = _resolve_controller(effect, item)
        source_ref = _resolve_source_ref(effect, item)
        step_id = str(effect.get("combat_damage_step_id") or "combat_damage_1")
        raw_blockers = effect.get("blocking_creature_refs")
        blocking_refs = (
            tuple(str(r) for r in raw_blockers if r)
            if isinstance(raw_blockers, (list, tuple))
            else ()
        )
        combat_damage_dealt = bool(effect.get("combat_damage_dealt", True))
        return SemanticChoiceCompletion(
            intents=(
                ArashinWarBeastManifestIntent(
                    controller=controller,
                    source_ref=source_ref,
                    combat_damage_step_id=step_id,
                    blocking_creature_refs=blocking_refs,
                    combat_damage_dealt=combat_damage_dealt,
                ),
            ),
        )


CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_HANDLERS = (
    SoulParryChoiceHandler(),
    ArashinWarBeastChoiceHandler(),
)
