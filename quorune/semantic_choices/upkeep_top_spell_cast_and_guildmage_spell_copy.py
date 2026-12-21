"""Semantic choice handlers for Galvanoth (optional private look at top card of
library and optional free cast if instant/sorcery) and Izzet Guildmage (copy
target instant or sorcery spell you control with mana value 2 or less, optional
new targets).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.upkeep_top_spell_cast_and_guildmage_spell_copy import (
    GALVANOTH_CAPABILITY,
    GALVANOTH_HANDLER_ID,
    GALVANOTH_NAME,
    GALVANOTH_OP,
    GalvanothUpkeepTopSpellIntent,
    IZZET_GUILDMAGE_ALLOWED_TYPES,
    IZZET_GUILDMAGE_CAPABILITY,
    IZZET_GUILDMAGE_HANDLER_ID,
    IZZET_GUILDMAGE_MAX_MANA_VALUE,
    IZZET_GUILDMAGE_NAME,
    IZZET_GUILDMAGE_OP,
    IzzetGuildmageCopySpellIntent,
    card_has_x_in_mana_cost,
    card_mandatory_additional_costs,
    find_stack_item_by_ref,
    is_instant_or_sorcery_card,
    is_legal_copy_target_spell,
    legal_copy_target_stack_refs,
    top_library_card,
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


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        if field_name in response:
            return str(response[field_name] or "").strip().casefold()
        if "value" in response:
            return str(response["value"] or "").strip().casefold()
    val = getattr(response, field_name, None)
    if val is not None:
        return str(val).strip().casefold()
    return ""


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        raw = response.get(field_name)
        if raw is None and "refs" in response:
            raw = response.get("refs")
        if raw is None and "value" in response:
            raw = response.get("value")
    else:
        raw = getattr(response, field_name, None)
    if isinstance(raw, (list, tuple)):
        if len(raw) > 1:
            raise SemanticChoiceError(f"Expected at most one ref for {field_name}, got {len(raw)}")
        return str(raw[0]) if raw else ""
    return str(raw or "")


def _extract_refs_list(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get(field_name)
    else:
        raw = getattr(response, field_name, None)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if str(x))
    raise SemanticChoiceError(f"Invalid ref list for {field_name}: {raw!r}")


def _parse_bool_choice(response: Any, field_name: str, label: str) -> bool:
    if isinstance(response, Mapping) and isinstance(response.get(field_name), bool):
        return bool(response[field_name])
    raw = _extract_scalar_value(response, field_name)
    if raw in ("yes", "true", "1", "y"):
        return True
    if raw in ("no", "false", "0", "n"):
        return False
    raise SemanticChoiceError(
        f"{label}: expected 'yes' or 'no' for {field_name!r}, got {raw!r}"
    )


def _extract_int_field(source: Any, key: str, default: int = 0) -> int:
    if isinstance(source, Mapping):
        raw = source.get(key, default)
    else:
        raw = getattr(source, key, default)
    if isinstance(raw, bool):
        raise SemanticChoiceError(f"Expected integer for {key!r}, got bool")
    if raw is None:
        return default
    if not isinstance(raw, int):
        raise SemanticChoiceError(f"Expected integer for {key!r}, got {type(raw).__name__}")
    return raw


def _extract_str_tuple(source: Any, key: str) -> tuple[str, ...]:
    if isinstance(source, Mapping):
        raw = source.get(key)
    else:
        raw = getattr(source, key, None)
    if not raw:
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if str(x))
    return ()


# ---------------------------------------------------------------------------
# Galvanoth
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GalvanothUpkeepTopSpellChoiceHandler:
    handler_id: str = GALVANOTH_HANDLER_ID
    operation: str = GALVANOTH_OP
    capability: str = GALVANOTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3b",
        "CR 118.9",
        "CR 401.2",
        "CR 601.2",
        "CR 603.2",
    )
    capability_dependencies: tuple[str, ...] = (GALVANOTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        stage = str(effect.get("stage") or "look")

        top_card = top_library_card(host_or_query, controller)
        if top_card is None:
            continuation = {
                "op": GALVANOTH_OP,
                "controller": controller,
                "source_ref": source_ref,
                "stage": "done",
                "looked": False,
                "top_card_ref": "",
                "cast_spell": False,
            }
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library"),
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        top_ref = str(getattr(top_card, "ref", "") or getattr(top_card, "object_id", "") or "")

        if stage == "look":
            if "looked" in effect:
                looked = bool(effect["looked"])
                if not looked:
                    continuation = {
                        "op": GALVANOTH_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "stage": "done",
                        "looked": False,
                        "top_card_ref": "",
                        "cast_spell": False,
                    }
                    return SemanticChoicePreparation(
                        request=None,
                        auto_continue=AutoContinue(reason="declined_look"),
                        continuation_effect=FrozenMap(continuation),
                        preparation_intents=(),
                    )
                stage = "cast"
            else:
                continuation = {
                    "op": GALVANOTH_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "stage": "look",
                    "top_card_ref": top_ref,
                }
                request = SemanticChoiceRequest(
                    prompt=f"{GALVANOTH_NAME}: Look at the top card of your library?",
                    public_context=FrozenMap(
                        {
                            "card": GALVANOTH_NAME,
                            "controller": controller,
                            "source_ref": source_ref,
                            "stage": "look",
                        }
                    ),
                    choice=ScalarChoice(
                        field_name="look",
                        legal_values=("yes", "no"),
                        nonempty=True,
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(continuation),
                    preparation_intents=(),
                )

        # Stage == "cast": controller looked privately at the top card.
        if not is_instant_or_sorcery_card(host_or_query, top_card):
            # Ruling 2011-06-01: non-instant/non-sorcery stays on top, not revealed.
            continuation = {
                "op": GALVANOTH_OP,
                "controller": controller,
                "source_ref": source_ref,
                "stage": "done",
                "looked": True,
                "top_card_ref": top_ref,
                "cast_spell": False,
            }
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="top_card_not_instant_or_sorcery"),
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        has_x = card_has_x_in_mana_cost(host_or_query, top_card)
        mandatory_costs = card_mandatory_additional_costs(host_or_query, top_card)
        continuation = {
            "op": GALVANOTH_OP,
            "controller": controller,
            "source_ref": source_ref,
            "stage": "cast",
            "looked": True,
            "top_card_ref": top_ref,
            "has_x_in_cost": has_x,
            "mandatory_additional_costs": mandatory_costs,
            "targets": _extract_str_tuple(effect, "targets"),
            "additional_costs_paid": _extract_str_tuple(effect, "additional_costs_paid"),
            "x_value": _extract_int_field(effect, "x_value", 0),
        }
        request = SemanticChoiceRequest(
            prompt=f"{GALVANOTH_NAME}: Cast the top card of your library without paying its mana cost?",
            # Privacy: do NOT put top_card_ref or card identity in public_context.
            public_context=FrozenMap(
                {
                    "card": GALVANOTH_NAME,
                    "controller": controller,
                    "source_ref": source_ref,
                    "stage": "cast",
                    "visibility": "actor_private",
                }
            ),
            choice=ScalarChoice(
                field_name="cast",
                legal_values=("yes", "no"),
                nonempty=True,
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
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
        stage = str(continuation_effect.get("stage") or "done")
        top_ref = str(continuation_effect.get("top_card_ref") or "")

        if stage == "done":
            return SemanticChoiceCompletion(
                intents=(
                    GalvanothUpkeepTopSpellIntent(
                        controller=controller,
                        source_ref=source_ref,
                        looked=bool(continuation_effect.get("looked", False)),
                        top_card_ref=top_ref,
                        cast_spell=False,
                    ),
                ),
            )

        if stage == "look":
            looked = _parse_bool_choice(response, "look", GALVANOTH_NAME)
            if not looked:
                return SemanticChoiceCompletion(
                    intents=(
                        GalvanothUpkeepTopSpellIntent(
                            controller=controller,
                            source_ref=source_ref,
                            looked=False,
                            top_card_ref="",
                            cast_spell=False,
                        ),
                    ),
                )
            top_card = top_library_card(host_or_query, controller)
            if top_card is None or not is_instant_or_sorcery_card(host_or_query, top_card):
                return SemanticChoiceCompletion(
                    intents=(
                        GalvanothUpkeepTopSpellIntent(
                            controller=controller,
                            source_ref=source_ref,
                            looked=True,
                            top_card_ref=top_ref,
                            cast_spell=False,
                        ),
                    ),
                )
            next_effect = {
                "op": GALVANOTH_OP,
                "controller": controller,
                "source_ref": source_ref,
                "stage": "cast",
                "looked": True,
                "top_card_ref": str(getattr(top_card, "ref", "") or getattr(top_card, "object_id", "") or ""),
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        # Stage == "cast"
        cast_spell = _parse_bool_choice(response, "cast", GALVANOTH_NAME)
        if not cast_spell:
            return SemanticChoiceCompletion(
                intents=(
                    GalvanothUpkeepTopSpellIntent(
                        controller=controller,
                        source_ref=source_ref,
                        looked=True,
                        top_card_ref=top_ref,
                        cast_spell=False,
                    ),
                ),
            )

        x_value = _extract_int_field(
            response if isinstance(response, Mapping) and "x_value" in response else continuation_effect,
            "x_value",
            0,
        )
        if bool(continuation_effect.get("has_x_in_cost")) and x_value != 0:
            raise SemanticChoiceError(
                f"{GALVANOTH_NAME}: X must be 0 when casting without paying mana cost"
            )

        paid_costs = _extract_str_tuple(
            response if isinstance(response, Mapping) and "additional_costs_paid" in response else continuation_effect,
            "additional_costs_paid",
        )
        mandatory = tuple(str(c) for c in (continuation_effect.get("mandatory_additional_costs") or ()))
        missing = [c for c in mandatory if c not in paid_costs]
        if missing:
            raise SemanticChoiceError(
                f"{GALVANOTH_NAME}: mandatory additional cost(s) must be paid: {missing!r}"
            )

        targets = _extract_str_tuple(
            response if isinstance(response, Mapping) and "targets" in response else continuation_effect,
            "targets",
        )
        return SemanticChoiceCompletion(
            intents=(
                GalvanothUpkeepTopSpellIntent(
                    controller=controller,
                    source_ref=source_ref,
                    looked=True,
                    top_card_ref=top_ref,
                    cast_spell=True,
                    targets=targets,
                    x_value=x_value,
                    additional_costs_paid=paid_costs,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Izzet Guildmage
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IzzetGuildmageCopySpellChoiceHandler:
    handler_id: str = IZZET_GUILDMAGE_HANDLER_ID
    operation: str = IZZET_GUILDMAGE_OP
    capability: str = IZZET_GUILDMAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 202.3e",
        "CR 602.2",
        "CR 608.2b",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (IZZET_GUILDMAGE_CAPABILITY,)

    def _validate_target_ref(
        self,
        host_or_query: Any,
        controller: str,
        required_spell_type: str,
        max_mv: int,
        target_ref: str,
    ) -> str:
        legal_refs = legal_copy_target_stack_refs(
            host_or_query, controller, required_spell_type, max_mv
        )
        if not target_ref:
            raise SemanticChoiceError(
                f"{IZZET_GUILDMAGE_NAME}: must choose a target {required_spell_type} spell you control with mana value {max_mv} or less"
            )
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{IZZET_GUILDMAGE_NAME}: illegal copy target {target_ref!r} (expected controlled {required_spell_type} spell with mana value <= {max_mv})"
            )
        return target_ref

    def _validate_new_targets(
        self,
        original_targets: tuple[str, ...],
        chosen_targets: tuple[str, ...],
        legal_new_targets: tuple[str, ...],
    ) -> tuple[str, ...]:
        if len(chosen_targets) != len(original_targets):
            raise SemanticChoiceError(
                f"{IZZET_GUILDMAGE_NAME}: copy must have {len(original_targets)} target(s), got {len(chosen_targets)}"
            )
        if not legal_new_targets:
            return chosen_targets
        legal_set = set(legal_new_targets)
        for orig, chosen in zip(original_targets, chosen_targets):
            # Ruling 2024-01-12: keeping an unchanged target is allowed even if illegal.
            if chosen == orig:
                continue
            if chosen not in legal_set:
                raise SemanticChoiceError(
                    f"{IZZET_GUILDMAGE_NAME}: illegal new target {chosen!r} for copy"
                )
        return chosen_targets

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        req_type = str(effect.get("required_spell_type") or "instant").casefold()
        if req_type not in IZZET_GUILDMAGE_ALLOWED_TYPES:
            raise SemanticChoiceError(
                f"{IZZET_GUILDMAGE_NAME}: invalid required_spell_type {req_type!r}"
            )
        max_mv = _extract_int_field(effect, "max_mana_value", IZZET_GUILDMAGE_MAX_MANA_VALUE)
        stage = str(effect.get("stage") or "target")
        explicit_target = str(effect.get("target_stack_ref") or "")
        legal_new_targets = _extract_str_tuple(effect, "legal_new_targets")

        if stage == "target" and not explicit_target:
            legal_refs = legal_copy_target_stack_refs(
                host_or_query, controller, req_type, max_mv
            )
            if not legal_refs:
                continuation = {
                    "op": IZZET_GUILDMAGE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "required_spell_type": req_type,
                    "max_mana_value": max_mv,
                    "stage": "done",
                    "target_stack_ref": "",
                    "had_target": False,
                }
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_copy_target"),
                    continuation_effect=FrozenMap(continuation),
                    preparation_intents=(),
                )
            continuation = {
                "op": IZZET_GUILDMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "required_spell_type": req_type,
                "max_mana_value": max_mv,
                "stage": "target",
                "legal_refs": legal_refs,
                "legal_new_targets": legal_new_targets,
            }
            request = SemanticChoiceRequest(
                prompt=f"{IZZET_GUILDMAGE_NAME}: Choose target {req_type} spell you control with mana value {max_mv} or less to copy.",
                public_context=FrozenMap(
                    {
                        "card": IZZET_GUILDMAGE_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "required_spell_type": req_type,
                        "max_mana_value": max_mv,
                        "stage": "target",
                    }
                ),
                choice=ObjectChoice(
                    field_name="target_stack_ref",
                    legal_refs=legal_refs,
                    zones=("stack",),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        # Target already supplied: validate or fizzle on resolution if gone.
        target_item = find_stack_item_by_ref(host_or_query, explicit_target)
        if target_item is None or not is_legal_copy_target_spell(
            host_or_query, target_item, controller, req_type, max_mv
        ):
            continuation = {
                "op": IZZET_GUILDMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "required_spell_type": req_type,
                "max_mana_value": max_mv,
                "stage": "done",
                "target_stack_ref": explicit_target,
                "had_target": bool(explicit_target),
            }
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="copy_target_illegal_on_resolution"),
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        orig_targets = tuple(str(t) for t in (getattr(target_item, "targets", None) or ()))
        if not orig_targets:
            # Ruling 2024-01-12: targetless instant/sorcery spells can be copied.
            continuation = {
                "op": IZZET_GUILDMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "required_spell_type": req_type,
                "max_mana_value": max_mv,
                "stage": "done",
                "target_stack_ref": explicit_target,
                "had_target": True,
                "new_targets": (),
            }
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="targetless_spell_copy"),
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        if "new_targets" in effect:
            chosen = _extract_str_tuple(effect, "new_targets")
            validated = self._validate_new_targets(orig_targets, chosen, legal_new_targets)
            continuation = {
                "op": IZZET_GUILDMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "required_spell_type": req_type,
                "max_mana_value": max_mv,
                "stage": "done",
                "target_stack_ref": explicit_target,
                "had_target": True,
                "new_targets": validated,
            }
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="new_targets_supplied"),
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        continuation = {
            "op": IZZET_GUILDMAGE_OP,
            "controller": controller,
            "source_ref": source_ref,
            "required_spell_type": req_type,
            "max_mana_value": max_mv,
            "stage": "new_targets",
            "target_stack_ref": explicit_target,
            "original_targets": orig_targets,
            "legal_new_targets": legal_new_targets,
        }
        pool = tuple(dict.fromkeys((*orig_targets, *legal_new_targets)))
        request = SemanticChoiceRequest(
            prompt=f"{IZZET_GUILDMAGE_NAME}: You may choose new targets for the copy of {explicit_target}.",
            public_context=FrozenMap(
                {
                    "card": IZZET_GUILDMAGE_NAME,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_stack_ref": explicit_target,
                    "original_targets": orig_targets,
                    "stage": "new_targets",
                }
            ),
            choice=ObjectChoice(
                field_name="new_targets",
                legal_refs=pool,
                zones=("battlefield", "stack", "players"),
                minimum=len(orig_targets),
                maximum=len(orig_targets),
                visibility="public",
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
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
        req_type = str(continuation_effect.get("required_spell_type") or "instant").casefold()
        max_mv = _extract_int_field(
            continuation_effect, "max_mana_value", IZZET_GUILDMAGE_MAX_MANA_VALUE
        )
        stage = str(continuation_effect.get("stage") or "done")

        if stage == "done":
            raw_new = continuation_effect.get("new_targets")
            new_targets = (
                tuple(str(t) for t in raw_new) if isinstance(raw_new, (list, tuple)) else None
            )
            return SemanticChoiceCompletion(
                intents=(
                    IzzetGuildmageCopySpellIntent(
                        controller=controller,
                        source_ref=source_ref,
                        required_spell_type=req_type,
                        target_stack_ref=str(continuation_effect.get("target_stack_ref") or ""),
                        max_mana_value=max_mv,
                        new_targets=new_targets,
                        had_target=bool(continuation_effect.get("had_target", False)),
                    ),
                ),
            )

        if stage == "target":
            target_ref = _extract_single_ref(response, "target_stack_ref")
            validated_ref = self._validate_target_ref(
                host_or_query, controller, req_type, max_mv, target_ref
            )
            target_item = find_stack_item_by_ref(host_or_query, validated_ref)
            orig_targets = tuple(str(t) for t in (getattr(target_item, "targets", None) or ()))
            if not orig_targets:
                return SemanticChoiceCompletion(
                    intents=(
                        IzzetGuildmageCopySpellIntent(
                            controller=controller,
                            source_ref=source_ref,
                            required_spell_type=req_type,
                            target_stack_ref=validated_ref,
                            max_mana_value=max_mv,
                            new_targets=(),
                            had_target=True,
                        ),
                    ),
                )
            next_effect = {
                "op": IZZET_GUILDMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "required_spell_type": req_type,
                "max_mana_value": max_mv,
                "stage": "new_targets",
                "target_stack_ref": validated_ref,
                "legal_new_targets": _extract_str_tuple(continuation_effect, "legal_new_targets"),
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        # Stage == "new_targets"
        orig_targets = tuple(str(t) for t in (continuation_effect.get("original_targets") or ()))
        legal_new_targets = _extract_str_tuple(continuation_effect, "legal_new_targets")
        chosen = _extract_refs_list(response, "new_targets")
        if not chosen and (response is None or (isinstance(response, Mapping) and "new_targets" not in response)):
            chosen = orig_targets
        validated = self._validate_new_targets(orig_targets, chosen, legal_new_targets)
        return SemanticChoiceCompletion(
            intents=(
                IzzetGuildmageCopySpellIntent(
                    controller=controller,
                    source_ref=source_ref,
                    required_spell_type=req_type,
                    target_stack_ref=str(continuation_effect.get("target_stack_ref") or ""),
                    max_mana_value=max_mv,
                    new_targets=validated,
                    had_target=True,
                ),
            ),
        )


UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS: tuple[Any, ...] = (
    GalvanothUpkeepTopSpellChoiceHandler(),
    IzzetGuildmageCopySpellChoiceHandler(),
)


def register_upkeep_top_spell_cast_and_guildmage_spell_copy_choices(registry: Any) -> None:
    """Register Galvanoth and Izzet Guildmage semantic choice handlers."""
    for handler in UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "GalvanothUpkeepTopSpellChoiceHandler",
    "IzzetGuildmageCopySpellChoiceHandler",
    "UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_CHOICE_HANDLERS",
    "register_upkeep_top_spell_cast_and_guildmage_spell_copy_choices",
)
