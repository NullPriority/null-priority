"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-276``
(``p2-b6-36``).

Gandalf the Grey:
1. ``GandalfTheGreyChoiceHandler`` — Chooses one unchosen legal mode for the
   current Gandalf object instance (CR 400.7), records it, and dispatches the
   mode's intent or follow-up choice.
2. ``GandalfTapUntapChoiceHandler`` — Selects up to one battlefield permanent
   for the tap/untap mode.
3. ``GandalfTapActionChoiceHandler`` — Selects ``tap``, ``untap``, or
   ``decline`` for the chosen permanent.
4. ``GandalfCopySpellChoiceHandler`` — Selects an instant or sorcery spell you
   control on the stack to copy (with optional new targets).

Gix's Command:
5. ``GixsCommandChoiceHandler`` — Chooses two distinct modes and prepends them
   in printed order (CR 608.2c).
6. ``GixCountersLifelinkChoiceHandler`` — Selects up to one battlefield
   creature to receive two +1/+1 counters and lifelink until end of turn.
7. ``GixReturnCreaturesChoiceHandler`` — Selects up to two creature cards from
   your graveyard to return to your hand.
8. ``GixSacrificeGreatestChoiceHandler`` — Resolves a tie among an opponent's
   greatest-power creatures for sacrifice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_36_runtime import (
    GANDALF_CAPABILITY,
    GANDALF_COPY_SPELL_HANDLER_ID,
    GANDALF_COPY_SPELL_OP,
    GANDALF_HANDLER_ID,
    GANDALF_MODE_COPY_SPELL,
    GANDALF_MODE_DAMAGE_OPPONENTS,
    GANDALF_MODE_TAP_UNTAP,
    GANDALF_MODE_TOP_LIBRARY,
    GANDALF_NAME,
    GANDALF_OP,
    GANDALF_TAP_ACTION_HANDLER_ID,
    GANDALF_TAP_ACTION_OP,
    GANDALF_TAP_UNTAP_HANDLER_ID,
    GANDALF_TAP_UNTAP_OP,
    GIX_CAPABILITY,
    GIX_COUNTERS_LIFELINK_HANDLER_ID,
    GIX_COUNTERS_LIFELINK_OP,
    GIX_HANDLER_ID,
    GIX_LEGAL_MODE_PAIRS,
    GIX_MODE_COUNTERS_LIFELINK,
    GIX_MODE_DESTROY_SMALL,
    GIX_MODE_OPPONENTS_SACRIFICE,
    GIX_MODE_ORDER,
    GIX_MODE_RETURN_CREATURES,
    GIX_NAME,
    GIX_OP,
    GIX_RETURN_CREATURES_HANDLER_ID,
    GIX_RETURN_CREATURES_OP,
    GIX_SACRIFICE_GREATEST_HANDLER_ID,
    GIX_SACRIFICE_GREATEST_OP,
    GandalfCopySpellIntent,
    GandalfDamageOpponentsIntent,
    GandalfRecordModeIntent,
    GandalfTapUntapIntent,
    GandalfTopLibraryIntent,
    GixCountersLifelinkIntent,
    GixDestroySmallIntent,
    GixReturnCreaturesIntent,
    GixSacrificeGreatestIntent,
    _ordered_seats,
    _resolve_state,
    legal_battlefield_creatures,
    legal_battlefield_permanents,
    legal_controlled_instant_sorcery_stack_refs,
    legal_gandalf_modes,
    legal_graveyard_creature_cards,
    tied_greatest_power_creatures,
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "action", "mode"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "decline", "none"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


def _extract_gix_modes(response: Any) -> tuple[str, str]:
    raw_modes: list[str]
    if isinstance(response, str):
        raw_modes = [m.strip() for m in response.split(",") if m.strip()]
    elif isinstance(response, (list, tuple)):
        if not all(isinstance(m, str) for m in response):
            raise SemanticChoiceError("Mode entries must be strings")
        raw_modes = [m.strip() for m in response if m.strip()]
    elif isinstance(response, Mapping):
        for key in ("modes", "value", "choice", "values"):
            if key in response:
                return _extract_gix_modes(response[key])
        raise SemanticChoiceError("Missing 'modes' in Gix's Command response")
    else:
        raise SemanticChoiceError(
            f"Unsupported modes response: {type(response).__name__}"
        )

    if len(raw_modes) != 2 or raw_modes[0] == raw_modes[1]:
        raise SemanticChoiceError(
            f"Gix's Command requires two distinct modes, got {raw_modes!r}"
        )
    for mode in raw_modes:
        if mode not in GIX_MODE_ORDER:
            raise SemanticChoiceError(f"Unknown Gix's Command mode: {mode!r}")

    ordered = tuple(m for m in GIX_MODE_ORDER if m in raw_modes)
    return (ordered[0], ordered[1])


# ---------------------------------------------------------------------------
# Gandalf the Grey handlers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GandalfTheGreyChoiceHandler:
    handler_id: str = GANDALF_HANDLER_ID
    operation: str = GANDALF_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.1", "CR 700.2", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        modes = legal_gandalf_modes(
            host_or_query, controller, source_object_id, source_ref
        )
        if not modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="all_modes_already_chosen"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Choose one mode that hasn't been chosen.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "source_ref": source_ref,
                    "legal_modes": list(modes),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        mode = _extract_scalar(response, "mode")
        legal = request.choice.legal_values
        if mode not in legal:
            raise SemanticChoiceError(
                f"Mode {mode!r} is not legal for {GANDALF_NAME}; legal={legal!r}"
            )
        record_intent = GandalfRecordModeIntent(
            controller=controller,
            source_object_id=source_object_id,
            source_ref=source_ref,
            mode=mode,
        )
        if mode == GANDALF_MODE_DAMAGE_OPPONENTS:
            return SemanticChoiceCompletion(
                intents=(
                    record_intent,
                    GandalfDamageOpponentsIntent(
                        controller=controller,
                        source_object_id=source_object_id,
                        source_ref=source_ref,
                        amount=3,
                    ),
                ),
            )
        if mode == GANDALF_MODE_TOP_LIBRARY:
            return SemanticChoiceCompletion(
                intents=(
                    record_intent,
                    GandalfTopLibraryIntent(
                        controller=controller,
                        source_object_id=source_object_id,
                        source_ref=source_ref,
                    ),
                ),
            )
        if mode == GANDALF_MODE_TAP_UNTAP:
            return SemanticChoiceCompletion(
                intents=(record_intent,),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": GANDALF_TAP_UNTAP_OP,
                            "controller": controller,
                            "source_object_id": source_object_id,
                            "source_ref": source_ref,
                        }
                    ),
                ),
            )
        if mode == GANDALF_MODE_COPY_SPELL:
            return SemanticChoiceCompletion(
                intents=(record_intent,),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": GANDALF_COPY_SPELL_OP,
                            "controller": controller,
                            "source_object_id": source_object_id,
                            "source_ref": source_ref,
                        }
                    ),
                ),
            )
        raise SemanticChoiceError(f"Unhandled {GANDALF_NAME} mode: {mode!r}")


@dataclass(frozen=True)
class GandalfTapUntapChoiceHandler:
    handler_id: str = GANDALF_TAP_UNTAP_HANDLER_ID
    operation: str = GANDALF_TAP_UNTAP_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.21", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(effect.get("source_object_id") or "")
        legal_refs = legal_battlefield_permanents(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_permanents"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Choose target permanent to tap or untap (or decline).",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        source_object_id = str(effect.get("source_object_id") or "")
        refs = _extract_multi_refs(response, "target_ref")
        if not refs:
            return SemanticChoiceCompletion(
                intents=(
                    GandalfTapUntapIntent(
                        controller=controller,
                        source_object_id=source_object_id,
                        source_ref=source_ref,
                        target_ref="",
                        action="decline",
                    ),
                ),
            )
        if len(refs) > 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal permanent target: {refs!r}")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": GANDALF_TAP_ACTION_OP,
                        "controller": controller,
                        "source_object_id": source_object_id,
                        "source_ref": source_ref,
                        "target_ref": refs[0],
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class GandalfTapActionChoiceHandler:
    handler_id: str = GANDALF_TAP_ACTION_HANDLER_ID
    operation: str = GANDALF_TAP_ACTION_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.21",)
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Tap, untap, or decline for {target_ref}.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("tap", "untap", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "target_ref": target_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        source_object_id = str(effect.get("source_object_id") or "")
        target_ref = str(effect.get("target_ref") or "")
        action = _extract_scalar(response, "action")
        if action not in ("tap", "untap", "decline"):
            raise SemanticChoiceError(f"Illegal tap/untap action: {action!r}")
        return SemanticChoiceCompletion(
            intents=(
                GandalfTapUntapIntent(
                    controller=controller,
                    source_object_id=source_object_id,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    action=action,
                ),
            ),
        )


@dataclass(frozen=True)
class GandalfCopySpellChoiceHandler:
    handler_id: str = GANDALF_COPY_SPELL_HANDLER_ID
    operation: str = GANDALF_COPY_SPELL_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 707.10",)
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(effect.get("source_object_id") or "")
        legal_refs = legal_controlled_instant_sorcery_stack_refs(
            host_or_query, controller, exclude_ref=source_ref
        )
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_spell_to_copy"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Choose target instant or sorcery spell you control to copy.",
            choice=ObjectChoice(
                field_name="target_stack_ref",
                zones=("stack",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        source_object_id = str(effect.get("source_object_id") or "")
        refs = _extract_multi_refs(response, "target_stack_ref")
        if len(refs) != 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal spell target to copy: {refs!r}")
        new_targets: tuple[str, ...] = ()
        if isinstance(response, Mapping) and response.get("new_targets"):
            raw_nt = response.get("new_targets")
            if isinstance(raw_nt, (list, tuple)) and all(isinstance(t, str) for t in raw_nt):
                new_targets = tuple(raw_nt)
        return SemanticChoiceCompletion(
            intents=(
                GandalfCopySpellIntent(
                    controller=controller,
                    source_object_id=source_object_id,
                    source_ref=source_ref,
                    target_stack_ref=refs[0],
                    new_targets=new_targets,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Gix's Command handlers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GixsCommandChoiceHandler:
    handler_id: str = GIX_HANDLER_ID
    operation: str = GIX_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 700.2", "CR 701.7", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: Choose two distinct modes.",
            choice=ScalarChoice(
                field_name="modes",
                legal_values=GIX_LEGAL_MODE_PAIRS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode_order": list(GIX_MODE_ORDER),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        state = _resolve_state(host_or_query)
        mode_a, mode_b = _extract_gix_modes(response)

        immediate_intents: list[Any] = []
        prepended: list[FrozenMap] = []

        for mode in (mode_a, mode_b):
            if mode == GIX_MODE_COUNTERS_LIFELINK:
                prepended.append(
                    FrozenMap(
                        {
                            "op": GIX_COUNTERS_LIFELINK_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    )
                )
            elif mode == GIX_MODE_DESTROY_SMALL:
                if not prepended:
                    immediate_intents.append(
                        GixDestroySmallIntent(
                            controller=controller,
                            source_ref=source_ref,
                            max_power=2,
                        )
                    )
                else:
                    prepended.append(
                        FrozenMap(
                            {
                                "op": GIX_COUNTERS_LIFELINK_OP,
                                "controller": controller,
                                "source_ref": source_ref,
                                "_delegate_destroy_small": True,
                            }
                        )
                    )
            elif mode == GIX_MODE_RETURN_CREATURES:
                prepended.append(
                    FrozenMap(
                        {
                            "op": GIX_RETURN_CREATURES_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    )
                )
            elif mode == GIX_MODE_OPPONENTS_SACRIFICE:
                for seat in _ordered_seats(state, controller):
                    if seat == controller:
                        continue
                    tied = tied_greatest_power_creatures(host_or_query, seat)
                    if not tied:
                        continue
                    if len(tied) == 1 and not prepended:
                        immediate_intents.append(
                            GixSacrificeGreatestIntent(
                                controller=controller,
                                source_ref=source_ref,
                                opponent=seat,
                                chosen_ref=tied[0],
                            )
                        )
                    else:
                        prepended.append(
                            FrozenMap(
                                {
                                    "op": GIX_SACRIFICE_GREATEST_OP,
                                    "controller": controller,
                                    "source_ref": source_ref,
                                    "opponent": seat,
                                }
                            )
                        )

        return SemanticChoiceCompletion(
            intents=tuple(immediate_intents),
            prepend_effects=tuple(prepended),
        )


@dataclass(frozen=True)
class GixCountersLifelinkChoiceHandler:
    handler_id: str = GIX_COUNTERS_LIFELINK_HANDLER_ID
    operation: str = GIX_COUNTERS_LIFELINK_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if effect.get("_delegate_destroy_small"):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="destroy_small_mode"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: Choose up to one creature to get two +1/+1 counters and lifelink until end of turn.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        if effect.get("_delegate_destroy_small"):
            return SemanticChoiceCompletion(
                intents=(
                    GixDestroySmallIntent(
                        controller=controller,
                        source_ref=source_ref,
                        max_power=2,
                    ),
                ),
            )
        refs = _extract_multi_refs(response, "target_ref")
        if len(refs) > 1:
            raise SemanticChoiceError(f"Expected at most 1 creature target, got {refs!r}")
        target_ref = refs[0] if refs else ""
        if target_ref and target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal creature target: {target_ref!r}")
        return SemanticChoiceCompletion(
            intents=(
                GixCountersLifelinkIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    counters=2,
                ),
            ),
        )


@dataclass(frozen=True)
class GixReturnCreaturesChoiceHandler:
    handler_id: str = GIX_RETURN_CREATURES_HANDLER_ID
    operation: str = GIX_RETURN_CREATURES_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2",)
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_graveyard_creature_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_cards_in_graveyard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: Return up to two creature cards from your graveyard to your hand.",
            choice=ObjectChoice(
                field_name="card_refs",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        refs = _extract_multi_refs(response, "card_refs")
        if len(refs) > 2 or len(set(refs)) != len(refs):
            raise SemanticChoiceError(f"Expected up to 2 distinct graveyard creature refs, got {refs!r}")
        for ref in refs:
            if ref not in request.choice.legal_refs:
                raise SemanticChoiceError(f"Illegal graveyard creature ref: {ref!r}")
        return SemanticChoiceCompletion(
            intents=(
                GixReturnCreaturesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_refs=refs,
                ),
            ),
        )


@dataclass(frozen=True)
class GixSacrificeGreatestChoiceHandler:
    handler_id: str = GIX_SACRIFICE_GREATEST_HANDLER_ID
    operation: str = GIX_SACRIFICE_GREATEST_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.17",)
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponent = str(effect.get("opponent") or "")
        tied = tied_greatest_power_creatures(host_or_query, opponent)
        if not tied:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="opponent_has_no_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: {opponent} sacrifices a creature with the greatest power.",
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("battlefield",),
                legal_refs=tied,
                minimum=1,
                maximum=min(1, len(tied)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent": opponent,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        opponent = str(effect.get("opponent") or "")
        refs = _extract_multi_refs(response, "chosen_ref")
        if len(refs) != 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal sacrifice choice for {opponent}: {refs!r}")
        return SemanticChoiceCompletion(
            intents=(
                GixSacrificeGreatestIntent(
                    controller=controller,
                    source_ref=source_ref,
                    opponent=opponent,
                    chosen_ref=refs[0],
                ),
            ),
        )


P2_B6_36_CHOICE_HANDLERS = (
    GandalfTheGreyChoiceHandler(),
    GandalfTapUntapChoiceHandler(),
    GandalfTapActionChoiceHandler(),
    GandalfCopySpellChoiceHandler(),
    GixsCommandChoiceHandler(),
    GixCountersLifelinkChoiceHandler(),
    GixReturnCreaturesChoiceHandler(),
    GixSacrificeGreatestChoiceHandler(),
)
