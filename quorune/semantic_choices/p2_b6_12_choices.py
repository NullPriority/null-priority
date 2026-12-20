"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-252``
(``p2-b6-12``).

1. ``AlaniaDivergentStormChoiceHandler`` — Optionally selects target opponent
   to draw a card so that Alania copies the triggering spell.
2. ``AlaniaNewTargetsChoiceHandler`` — Optionally chooses a new target for the
   copied spell on the stack and emits ``AlaniaDivergentStormIntent``.
3. ``BlackSunsTwilightChoiceHandler`` — Selects up to one target creature to
   get -X/-X until end of turn; if X >= 5 and legal graveyard creature cards
   with mana value X or less exist, prepends reanimation choice.
4. ``BlackSunsTwilightReanimateChoiceHandler`` — Selects a creature card with
   mana value X or less from the controller's graveyard to return tapped and
   emits ``BlackSunsTwilightIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_12_runtime import (
    ALANIA_CAPABILITY,
    ALANIA_HANDLER_ID,
    ALANIA_NAME,
    ALANIA_NEW_TARGETS_HANDLER_ID,
    ALANIA_NEW_TARGETS_OP,
    ALANIA_OP,
    ALANIA_OPTION_DECLINE,
    ALANIA_OPTION_KEEP,
    BLACK_SUNS_TWILIGHT_CAPABILITY,
    BLACK_SUNS_TWILIGHT_HANDLER_ID,
    BLACK_SUNS_TWILIGHT_NAME,
    BLACK_SUNS_TWILIGHT_OP,
    BLACK_SUNS_TWILIGHT_REANIMATE_HANDLER_ID,
    BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X,
    BLACK_SUNS_TWILIGHT_REANIMATE_OP,
    AlaniaDivergentStormIntent,
    BlackSunsTwilightIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_graveyard_reanimate_candidates,
    legal_opponents,
    resolve_x_value,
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
        for key in (field_name, "value", "choice", "option", "seat", "target"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        raise SemanticChoiceError(
            f"Expected 0 or 1 ref for {field_name}, got {len(response)}"
        )
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported optional-ref response for {field_name}: {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    ref = _extract_optional_ref(response, field_name)
    if not ref:
        raise SemanticChoiceError(f"Expected a single non-empty ref for {field_name}")
    return ref


@dataclass(frozen=True)
class AlaniaDivergentStormChoiceHandler:
    handler_id: str = ALANIA_HANDLER_ID
    operation: str = ALANIA_OP
    capability: str = ALANIA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 201.5",
        "CR 603.2",
        "CR 603.4",
        "CR 603.12",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (ALANIA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponents = legal_opponents(host_or_query, controller)
        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent"),
                continuation_effect=None,
            )
        legal_values = (ALANIA_OPTION_DECLINE, *opponents)
        request = SemanticChoiceRequest(
            prompt=(
                f"{ALANIA_NAME}: You may have target opponent draw a card. "
                "If you do, copy that spell."
            ),
            choice=ScalarChoice(
                field_name="opponent_seat",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ALANIA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "original_spell_ref": str(
                        effect.get("original_spell_ref")
                        or (getattr(item, "context", None) or {}).get(
                            "original_spell_ref", ""
                        )
                    ),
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        ctx = getattr(item, "context", None) or {}
        original_spell_ref = str(
            effect.get("original_spell_ref") or ctx.get("original_spell_ref") or ""
        )
        original_spell_label = str(
            effect.get("original_spell_label") or ctx.get("original_spell_label") or ""
        )
        chosen = _extract_scalar(response, "opponent_seat")
        opponents = set(legal_opponents(host_or_query, controller))
        if chosen != ALANIA_OPTION_DECLINE and chosen not in opponents:
            raise SemanticChoiceError(f"Illegal opponent selection for Alania: {chosen!r}")

        if chosen == ALANIA_OPTION_DECLINE:
            return SemanticChoiceCompletion(
                intents=(
                    AlaniaDivergentStormIntent(
                        controller=controller,
                        source_ref=source_ref,
                        opponent_seat=ALANIA_OPTION_DECLINE,
                        original_spell_ref=original_spell_ref,
                        original_spell_label=original_spell_label,
                    ),
                ),
            )

        raw_new_targets = effect.get("legal_new_targets") or ctx.get("legal_new_targets")
        if isinstance(raw_new_targets, (list, tuple)) and len(raw_new_targets) > 0:
            next_effect = FrozenMap(
                {
                    "op": ALANIA_NEW_TARGETS_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent_seat": chosen,
                    "original_spell_ref": original_spell_ref,
                    "original_spell_label": original_spell_label,
                    "legal_new_targets": tuple(str(t) for t in raw_new_targets),
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        return SemanticChoiceCompletion(
            intents=(
                AlaniaDivergentStormIntent(
                    controller=controller,
                    source_ref=source_ref,
                    opponent_seat=chosen,
                    original_spell_ref=original_spell_ref,
                    original_spell_label=original_spell_label,
                ),
            ),
        )


@dataclass(frozen=True)
class AlaniaNewTargetsChoiceHandler:
    handler_id: str = ALANIA_NEW_TARGETS_HANDLER_ID
    operation: str = ALANIA_NEW_TARGETS_OP
    capability: str = ALANIA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 707.10", "CR 707.10c")
    capability_dependencies: tuple[str, ...] = (ALANIA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_targets = effect.get("legal_new_targets") or ()
        legal_targets = tuple(str(t) for t in raw_targets if isinstance(t, str) and t)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_new_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{ALANIA_NAME}: You may choose a new target for the copy.",
            choice=ScalarChoice(
                field_name="new_target_ref",
                legal_values=(ALANIA_OPTION_KEEP, *legal_targets),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ALANIA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent_seat": str(effect.get("opponent_seat") or ""),
                    "original_spell_ref": str(effect.get("original_spell_ref") or ""),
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponent_seat = str(effect.get("opponent_seat") or "")
        original_spell_ref = str(effect.get("original_spell_ref") or "")
        original_spell_label = str(effect.get("original_spell_label") or "")
        raw_targets = effect.get("legal_new_targets") or ()
        legal_targets = {str(t) for t in raw_targets if isinstance(t, str) and t}
        chosen = _extract_scalar(response, "new_target_ref")
        if chosen != ALANIA_OPTION_KEEP and chosen not in legal_targets:
            raise SemanticChoiceError(f"Illegal new target for Alania copy: {chosen!r}")
        new_target_ref = "" if chosen == ALANIA_OPTION_KEEP else chosen
        return SemanticChoiceCompletion(
            intents=(
                AlaniaDivergentStormIntent(
                    controller=controller,
                    source_ref=source_ref,
                    opponent_seat=opponent_seat,
                    original_spell_ref=original_spell_ref,
                    original_spell_label=original_spell_label,
                    new_target_ref=new_target_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class BlackSunsTwilightChoiceHandler:
    handler_id: str = BLACK_SUNS_TWILIGHT_HANDLER_ID
    operation: str = BLACK_SUNS_TWILIGHT_OP
    capability: str = BLACK_SUNS_TWILIGHT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 115.1",
        "CR 608.2b",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (BLACK_SUNS_TWILIGHT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLACK_SUNS_TWILIGHT_NAME}: Choose up to one target creature "
                f"to get -{x_val}/-{x_val} until end of turn."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=0,
                maximum=min(1, len(creatures)),
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLACK_SUNS_TWILIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "x_value": x_val}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        target_ref = _extract_optional_ref(response, "target_creature_ref")
        if target_ref:
            legal = set(legal_battlefield_creatures(host_or_query))
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for Black Sun's Twilight: {target_ref!r}"
                )

        if x_val >= BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X:
            gy_candidates = legal_graveyard_reanimate_candidates(
                host_or_query, controller, x_val
            )
            if gy_candidates:
                next_effect = FrozenMap(
                    {
                        "op": BLACK_SUNS_TWILIGHT_REANIMATE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_val,
                        "target_creature_ref": target_ref,
                    }
                )
                return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        return SemanticChoiceCompletion(
            intents=(
                BlackSunsTwilightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_val,
                    target_creature_ref=target_ref,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


@dataclass(frozen=True)
class BlackSunsTwilightReanimateChoiceHandler:
    handler_id: str = BLACK_SUNS_TWILIGHT_REANIMATE_HANDLER_ID
    operation: str = BLACK_SUNS_TWILIGHT_REANIMATE_OP
    capability: str = BLACK_SUNS_TWILIGHT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 400.7", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (BLACK_SUNS_TWILIGHT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        gy_candidates = legal_graveyard_reanimate_candidates(
            host_or_query, controller, x_val
        )
        if not gy_candidates or x_val < BLACK_SUNS_TWILIGHT_REANIMATE_MIN_X:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_reanimate_candidate"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLACK_SUNS_TWILIGHT_NAME}: Return a creature card with mana "
                f"value {x_val} or less from your graveyard to the battlefield tapped."
            ),
            choice=ObjectChoice(
                field_name="reanimate_card_ref",
                legal_refs=gy_candidates,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BLACK_SUNS_TWILIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_val,
                    "target_creature_ref": str(
                        effect.get("target_creature_ref") or ""
                    ),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "x_value": x_val}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_val = resolve_x_value(item, effect)
        target_ref = str(effect.get("target_creature_ref") or "")
        reanimate_ref = _extract_single_ref(response, "reanimate_card_ref")
        legal = set(
            legal_graveyard_reanimate_candidates(host_or_query, controller, x_val)
        )
        if reanimate_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard creature card for Black Sun's Twilight: {reanimate_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BlackSunsTwilightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_val,
                    target_creature_ref=target_ref,
                    reanimate_card_ref=reanimate_ref,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


P2_B6_12_CHOICE_HANDLERS = (
    AlaniaDivergentStormChoiceHandler(),
    AlaniaNewTargetsChoiceHandler(),
    BlackSunsTwilightChoiceHandler(),
    BlackSunsTwilightReanimateChoiceHandler(),
)
