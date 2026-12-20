"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-168``
(``p2-b4-48``).

1. ``LorthosAttacksChoiceHandler`` — Attack trigger: controller may pay {8};
   if paid, taps up to eight target permanents and prevents them from untapping
   during their controllers' next untap steps.
2. ``PromiseOfPowerChoiceHandler`` — Modal sorcery with Entwine {4}: draw five
   cards and lose 5 life, and/or create an X/X black Demon creature token with
   flying where X is the number of cards in controller's hand at resolution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_48_runtime import (
    LORTHOS_CAPABILITY,
    LORTHOS_HANDLER_ID,
    LORTHOS_MANA_COST,
    LORTHOS_MAX_TARGETS,
    LORTHOS_NAME,
    LORTHOS_OP,
    PROMISE_CAPABILITY,
    PROMISE_HANDLER_ID,
    PROMISE_LEGAL_MODES,
    PROMISE_MODE_BOTH,
    PROMISE_MODE_DRAW,
    PROMISE_NAME,
    PROMISE_OP,
    LorthosAttacksIntent,
    PromiseOfPowerIntent,
    available_mana_total,
    legal_permanent_refs,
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


def _extract_bool(response: Any) -> bool:
    if isinstance(response, Mapping):
        for key in ("pay_mana", "pay", "value", "choice"):
            if key in response:
                val = response[key]
                if isinstance(val, bool):
                    return val
                if isinstance(val, str):
                    return val.strip().lower() in ("yes", "true", "1", "pay")
        return False
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        return response.strip().lower() in ("yes", "true", "1", "pay")
    if response is None:
        return False
    raise SemanticChoiceError(f"Unsupported boolean response: {type(response).__name__}")


def _extract_ref_tuple(response: Any, legal_set: set[str]) -> tuple[str, ...]:
    if response is None:
        return ()
    raw: Any = response
    if isinstance(response, Mapping):
        for key in ("target_refs", "selected_refs", "refs", "object_refs"):
            if key in response:
                raw = response[key]
                break
        else:
            raw = ()
    if isinstance(raw, str):
        items = [raw] if raw else []
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise SemanticChoiceError(f"target_refs must be a sequence of refs, got {type(raw).__name__}")
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if type(item) is not str or not item:
            raise SemanticChoiceError("target_refs entries must be non-empty strings")
        if item not in legal_set:
            raise SemanticChoiceError(f"Illegal target permanent ref {item!r}")
        if item in seen:
            raise SemanticChoiceError(f"Duplicate target permanent ref {item!r}")
        seen.add(item)
        result.append(item)
    if len(result) > LORTHOS_MAX_TARGETS:
        raise SemanticChoiceError(
            f"{LORTHOS_NAME} allows at most {LORTHOS_MAX_TARGETS} targets, got {len(result)}"
        )
    return tuple(result)


def _extract_mode(response: Any) -> str:
    if isinstance(response, Mapping):
        for key in ("mode", "selected_mode", "value"):
            if key in response and response[key]:
                return str(response[key])
        return ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Lorthos, the Tidemaker
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LorthosAttacksChoiceHandler:
    operation: str = LORTHOS_OP
    handler_id: str = LORTHOS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_pay_mana_tap_freeze_permanents"
    rule_references: tuple[str, ...] = ("508.1m", "603.2", "603.3d", "603.5", "611.2a", "701.21")
    capability_dependencies: tuple[str, ...] = (LORTHOS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_48_version",
        "_actor",
        "_source_ref",
        "pay_mana",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "pay_mana",
        "candidate_refs",
        "max_targets",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool", "battlefield.tapped", "battlefield.annotations")
    replay_fixture: str = "lorthos_the_tidemaker_attacks"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_168",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {LORTHOS_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        pay_mana = effect.get("pay_mana")
        target_refs = effect.get("target_refs")

        if pay_mana is False:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="declined_pay"),
                continuation_effect=None,
            )

        if pay_mana is None:
            if available_mana_total(context, actor) < LORTHOS_MANA_COST:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="insufficient_mana"),
                    continuation_effect=None,
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{LORTHOS_NAME}: You may pay {{{LORTHOS_MANA_COST}}}.",
                    choice=ScalarChoice(
                        field_name="pay_mana",
                        legal_values=("yes", "no"),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": LORTHOS_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "mana_cost": LORTHOS_MANA_COST,
                        }
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap({**effect, "_actor": actor, "_source_ref": source_ref}),
            )

        if pay_mana is True and target_refs is None:
            candidates = legal_permanent_refs(context)
            if not candidates:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_targets"),
                    continuation_effect=None,
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{LORTHOS_NAME}: Tap up to {LORTHOS_MAX_TARGETS} target permanents.",
                    choice=ObjectChoice(
                        field_name="target_refs",
                        legal_refs=candidates,
                        zones=("battlefield",),
                        minimum=0,
                        maximum=min(LORTHOS_MAX_TARGETS, len(candidates)),
                        optional=True,
                        distinct=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": LORTHOS_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "pay_mana": True,
                            "candidate_refs": list(candidates),
                            "max_targets": LORTHOS_MAX_TARGETS,
                        }
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap({**effect, "_actor": actor, "_source_ref": source_ref, "pay_mana": True}),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="prepared_targets"),
            continuation_effect=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {LORTHOS_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")

        pay_mana_val = effect.get("pay_mana")
        if pay_mana_val is None:
            pay_mana_val = _extract_bool(response)

        if not pay_mana_val:
            return SemanticChoiceCompletion(
                intents=(
                    LorthosAttacksIntent(
                        actor=actor,
                        source_ref=source_ref,
                        pay_mana=False,
                        target_refs=(),
                    ),
                )
            )

        if available_mana_total(context, actor) < LORTHOS_MANA_COST:
            raise SemanticChoiceError(
                f"{actor!r} cannot pay {{{LORTHOS_MANA_COST}}} for {LORTHOS_NAME}"
            )

        candidates = legal_permanent_refs(context)
        legal_set = set(candidates)
        raw_targets = effect.get("target_refs")
        if raw_targets is None:
            raw_targets = response
        target_refs = _extract_ref_tuple(raw_targets, legal_set)

        return SemanticChoiceCompletion(
            intents=(
                LorthosAttacksIntent(
                    actor=actor,
                    source_ref=source_ref,
                    pay_mana=True,
                    target_refs=target_refs,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Promise of Power
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PromiseOfPowerChoiceHandler:
    operation: str = PROMISE_OP
    handler_id: str = PROMISE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_entwine_draw_life_or_demon_token"
    rule_references: tuple[str, ...] = ("608.2c", "700.2", "702.42")
    capability_dependencies: tuple[str, ...] = (PROMISE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_48_version",
        "_actor",
        "_source_ref",
        "mode",
        "entwined",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "entwined",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.hand", "players.life", "zones.battlefield")
    replay_fixture: str = "promise_of_power_modal_entwine"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_168",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {PROMISE_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mode = effect.get("mode")
        entwined = bool(effect.get("entwined") or mode == PROMISE_MODE_BOTH)

        if entwined or mode in PROMISE_LEGAL_MODES:
            resolved_mode = PROMISE_MODE_BOTH if entwined else str(mode)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=f"mode_preselected:{resolved_mode}"),
                continuation_effect=None,
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{PROMISE_NAME}: Choose one (or both if entwined).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=PROMISE_LEGAL_MODES,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": PROMISE_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "entwined": False,
                    }
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap({**effect, "_actor": actor, "_source_ref": source_ref}),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {PROMISE_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")

        raw_mode = effect.get("mode") or _extract_mode(response) or PROMISE_MODE_DRAW
        entwined = bool(effect.get("entwined") or raw_mode == PROMISE_MODE_BOTH)
        if isinstance(response, Mapping) and "entwined" in response:
            entwined = bool(response["entwined"] or entwined)

        if raw_mode not in PROMISE_LEGAL_MODES:
            raise SemanticChoiceError(f"Illegal mode {raw_mode!r} for {PROMISE_NAME}")

        return SemanticChoiceCompletion(
            intents=(
                PromiseOfPowerIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=PROMISE_MODE_BOTH if entwined else raw_mode,
                    entwined=entwined,
                ),
            )
        )


P2_B4_48_CHOICE_HANDLERS = (
    LorthosAttacksChoiceHandler(),
    PromiseOfPowerChoiceHandler(),
)

__all__ = [
    "LorthosAttacksChoiceHandler",
    "P2_B4_48_CHOICE_HANDLERS",
    "PromiseOfPowerChoiceHandler",
]
