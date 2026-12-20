"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-334``
(``p2-b7-34``).

1. ``InvertChoiceHandler`` — Switch the power and toughness of each of up to
   two target creatures until end of turn.
2. ``InventChoiceHandler`` — Search your library for an instant card and/or a
   sorcery card, reveal them, put them into your hand, then shuffle.
3. ``RakdosRoustaboutBlockedChoiceHandler`` — Whenever this creature becomes
   blocked, it deals 1 damage to the player or planeswalker it's attacking
   (auto-continue).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_34_runtime import (
    INVENT_CAPABILITY,
    INVENT_FACE_NAME,
    INVENT_HANDLER_ID,
    INVENT_OP,
    INVERT_CAPABILITY,
    INVERT_FACE_NAME,
    INVERT_HANDLER_ID,
    INVERT_OP,
    RAKDOS_ROUSTABOUT_CAPABILITY,
    RAKDOS_ROUSTABOUT_HANDLER_ID,
    RAKDOS_ROUSTABOUT_NAME,
    RAKDOS_ROUSTABOUT_OP,
    InventIntent,
    InvertIntent,
    RakdosRoustaboutBlockedIntent,
    _resolve_combat_defender,
    is_valid_invent_selection,
    legal_creature_target_refs,
    legal_invent_library_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Any, field_name: str, label: str) -> tuple[str, ...]:
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(f"Expected list of refs for '{label}', got {response!r}")
        return tuple(response)
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_selected_refs(response[key], field_name, label)
    raise SemanticChoiceError(f"Expected ref selection for '{label}', got {response!r}")


@dataclass(frozen=True)
class InvertChoiceHandler:
    handler_id: str = INVERT_HANDLER_ID
    operation: str = INVERT_OP
    capability: str = INVERT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2",
        "CR 613.4d",
        "CR 709",
    )
    capability_dependencies: tuple[str, ...] = (INVERT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_creature_target_refs(host_or_query)

        explicit_targets = effect.get("target_refs")
        if isinstance(explicit_targets, (list, tuple)):
            chosen = tuple(str(r) for r in explicit_targets if isinstance(r, str) and r)
            if len(chosen) > 2:
                raise SemanticChoiceError(f"{INVERT_FACE_NAME} allows at most 2 targets")
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="invert_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    InvertIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=chosen,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="invert_no_legal_creature_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    InvertIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_refs=(),
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=f"{INVERT_FACE_NAME}: Choose up to two target creatures to switch power and toughness until end of turn.",
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": INVERT_FACE_NAME,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = set(effect.get("legal_refs") or legal_creature_target_refs(host_or_query))
        chosen = _extract_selected_refs(response, "target_refs", INVERT_FACE_NAME)
        if len(chosen) > 2:
            raise SemanticChoiceError(f"{INVERT_FACE_NAME} allows at most 2 target creatures")
        if len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(f"{INVERT_FACE_NAME} targets must be distinct")
        if any(ref not in legal_refs for ref in chosen):
            raise SemanticChoiceError(f"{INVERT_FACE_NAME} illegal target selection: {chosen!r}")
        return SemanticChoiceCompletion(
            intents=(
                InvertIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_refs=chosen,
                ),
            ),
        )


@dataclass(frozen=True)
class InventChoiceHandler:
    handler_id: str = INVENT_HANDLER_ID
    operation: str = INVENT_OP
    capability: str = INVENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 608.2",
        "CR 701.16",
        "CR 701.19",
        "CR 701.20",
        "CR 709",
    )
    capability_dependencies: tuple[str, ...] = (INVENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_invent_library_refs(host_or_query, controller)

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="invent_no_legal_library_cards"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    InventIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_refs=(),
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["legal_refs"] = legal_refs

        request = SemanticChoiceRequest(
            prompt=f"{INVENT_FACE_NAME}: Search your library for an instant card and/or a sorcery card.",
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("library",),
                minimum=0,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": INVENT_FACE_NAME,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = set(effect.get("legal_refs") or legal_invent_library_refs(host_or_query, controller))
        chosen = _extract_selected_refs(response, "selected_refs", INVENT_FACE_NAME)
        if len(chosen) > 2:
            raise SemanticChoiceError(f"{INVENT_FACE_NAME} allows at most 2 cards")
        if any(ref not in legal_refs for ref in chosen):
            raise SemanticChoiceError(f"{INVENT_FACE_NAME} illegal library selection: {chosen!r}")
        if not is_valid_invent_selection(host_or_query, chosen):
            raise SemanticChoiceError(
                f"{INVENT_FACE_NAME} requires an instant card and/or a sorcery card, got {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                InventIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selected_refs=chosen,
                ),
            ),
        )


@dataclass(frozen=True)
class RakdosRoustaboutBlockedChoiceHandler:
    handler_id: str = RAKDOS_ROUSTABOUT_HANDLER_ID
    operation: str = RAKDOS_ROUSTABOUT_OP
    capability: str = RAKDOS_ROUSTABOUT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 509.1",
        "CR 509.5g",
        "CR 603.2",
    )
    capability_dependencies: tuple[str, ...] = (RAKDOS_ROUSTABOUT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        def_player, pw_ref = _resolve_combat_defender(host_or_query, source_ref, effect)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "rakdos_roustabout_damage_planeswalker"
                    if pw_ref
                    else ("rakdos_roustabout_damage_player" if def_player else "rakdos_roustabout_missing_defender")
                )
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                RakdosRoustaboutBlockedIntent(
                    controller=controller,
                    source_ref=source_ref,
                    defending_player=def_player,
                    defender_planeswalker_ref=pw_ref,
                    damage=1,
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
        raise SemanticChoiceError(
            f"{RAKDOS_ROUSTABOUT_NAME} has no interactive choice to complete"
        )


P2_B7_34_CHOICE_HANDLERS = (
    InvertChoiceHandler(),
    InventChoiceHandler(),
    RakdosRoustaboutBlockedChoiceHandler(),
)
