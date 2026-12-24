"""Ashling, the Limitless: granted evoke {4} for Elemental permanents from hand and sacrifice-copy trigger."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..evoke import (
    EVOKE_PAYMENT_FIELD,
    evoke_payment_marker,
    validate_evoke_payment_marker,
)
from .p2_common import PERMANENT_TYPES
from .rdup_2_common import (
    effective_card_name,
    effective_type_line,
    split_host_type_parts,
    validate_effect_operation_and_actor,
)

ASHLING_NAME = "Ashling, the Limitless"
ASHLING_GRANT_LINE = (
    "Elemental permanent spells you cast from your hand gain evoke {4} as you cast them."
)
ASHLING_GRANT_LINE_WITH_REMINDER = (
    "Elemental permanent spells you cast from your hand gain evoke {4} as you cast them. "
    "(If you cast a spell for its evoke cost, it's sacrificed when it enters.)"
)
ASHLING_TRIGGER_LINE = (
    "Whenever you sacrifice a nontoken Elemental, create a token that's a copy of it. "
    "The token gains haste until end of turn. "
    "At the beginning of your next end step, sacrifice it unless you pay {W}{U}{B}{R}{G}."
)

CAPABILITY_GRANT = "casting.evoke.granted_from_hand_type_filter"
CAPABILITY_TRIGGER = "trigger.sacrifice.nontoken_elemental_token_copy_delayed_pay_sac"
MECHANIC = "ashling-the-limitless-elemental-evoke"
GRANTED_EVOKE_SOURCE_FIELD = "ashling_evoke_grant_source"
GRANTED_EVOKE_OPTION_ID = "ashling-evoke-4"
GRANTED_EVOKE_COST_TEXT = "{4}"
GRANTED_EVOKE_REQUIREMENTS: dict[str, int] = {"GENERIC": 4}
END_STEP_PAYMENT_COST_TEXT = "{W}{U}{B}{R}{G}"
END_STEP_PAYMENT_REQUIREMENTS: dict[str, int] = {"W": 1, "U": 1, "B": 1, "R": 1, "G": 1}
END_STEP_PAYMENT_OPERATION = "ashling_end_step_sacrifice_or_pay"
END_STEP_PAYMENT_HANDLER_ID = "semantic_choice.ashling_end_step_sacrifice_or_pay"
TOKEN_COPY_OPERATION = "create_token_copy_with_haste_and_delayed_sac_unless_pay"
COPY_TRIGGER_MARKER_FIELD = "ashling_the_limitless_copy_version"

DEPENDENCIES = (
    CAPABILITY_GRANT,
    CAPABILITY_TRIGGER,
    "casting.evoke.fixed_mana",
    "token.creation.fixed_copy",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "effect.choice.optional_fixed",
)


@dataclass(frozen=True, slots=True)
class AshlingTokenCopyPlan:
    controller: str
    source_ref: str
    copied_object_id: str
    copied_name: str
    gains_haste_until_eot: bool = True
    delayed_end_step_sacrifice_unless_cost: str = END_STEP_PAYMENT_COST_TEXT
    delayed_end_step_owner: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "source_ref": self.source_ref,
            "copied_object_id": self.copied_object_id,
            "copied_name": self.copied_name,
            "gains_haste_until_eot": self.gains_haste_until_eot,
            "delayed_end_step_sacrifice_unless_cost": self.delayed_end_step_sacrifice_unless_cost,
            "delayed_end_step_owner": self.delayed_end_step_owner or self.controller,
        }


def grant_static_spec() -> dict[str, Any]:
    return {
        "kind": "granted_evoke_from_hand",
        "subtype_filter": "elemental",
        "permanent_only": True,
        "origin": "hand",
        "cost_text": GRANTED_EVOKE_COST_TEXT,
        "requirements": dict(GRANTED_EVOKE_REQUIREMENTS),
        "schema_version": 1,
    }


def trigger_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "token", "op": "eq", "value": False},
            {"field": "subtypes", "op": "contains_any", "value": ["elemental"]},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            # The typed permanent.sacrificed event owns the distinction. Its cause is a display label.
        ]
    }


def trigger_effect_spec() -> dict[str, Any]:
    return {
        "op": "create_token_copy_with_haste_and_delayed_sac_unless_pay",
        COPY_TRIGGER_MARKER_FIELD: 1,
        "haste_until_end_of_turn": True,
        "delayed_step": "next_end_step",
        "pay_cost": END_STEP_PAYMENT_COST_TEXT,
    }


def is_elemental_permanent_type(host: Any, type_line: str) -> bool:
    types, subtypes, _ = split_host_type_parts(host, type_line)
    return "elemental" in subtypes and bool(types & PERMANENT_TYPES)


def active_ashling_sources(host: Any, seat: str) -> list[Any]:
    """Return active Ashling, the Limitless permanents controlled by `seat`."""
    from ..semantic_runtime.battlefield_evoke_grants import current_elemental_evoke_sources

    return current_elemental_evoke_sources(host, seat)


def eligible_for_ashling_evoke(
    host: Any,
    seat: str,
    *,
    origin: str,
    type_line: str,
) -> list[Any]:
    """Return active Ashling sources granting evoke {4} for this cast."""
    if origin != "hand":
        return []
    if not is_elemental_permanent_type(host, type_line):
        return []
    return active_ashling_sources(host, seat)


def granted_evoke_cost_option(source_ref: str) -> dict[str, Any]:
    """Build the typed alternate cost option for Ashling's granted evoke {4}."""
    if type(source_ref) is not str or not source_ref:
        raise GameRuleError("Ashling evoke grant requires a valid source_ref")
    return {
        "id": GRANTED_EVOKE_OPTION_ID,
        "kind": "alternate",
        "label": f"Evoke {GRANTED_EVOKE_COST_TEXT} (Ashling, the Limitless)",
        "requirements": dict(GRANTED_EVOKE_REQUIREMENTS),
        EVOKE_PAYMENT_FIELD: evoke_payment_marker(schema_version=2),
        GRANTED_EVOKE_SOURCE_FIELD: source_ref,
    }


def ashling_evoke_offer_options(
    host: Any,
    seat: str,
    *,
    origin: str,
    type_line: str,
) -> tuple[dict[str, Any], ...]:
    """Return the granted evoke {4} option if the caster controls Ashling and casts an Elemental permanent from hand."""
    sources = eligible_for_ashling_evoke(host, seat, origin=origin, type_line=type_line)
    if not sources:
        return ()
    return (granted_evoke_cost_option(str(sources[0].ref)),)


def is_ashling_granted_evoke_option(selected_option: Mapping[str, Any]) -> bool:
    return (
        isinstance(selected_option, Mapping)
        and GRANTED_EVOKE_SOURCE_FIELD in selected_option
    )


def validate_ashling_granted_evoke_option(
    host: Any,
    seat: str,
    selected_option: Mapping[str, Any],
    *,
    origin: str,
    type_line: str,
) -> bool:
    """Validate that a selected granted-evoke option is still legal at casting commit time.

    Intended 1-line hook in `quorune/rules/casting/commit.py` inside `_revalidate_cast_contracts`
    at the evoke check (around line 1667): bypass `compiled_evoke_specs` when
    `is_ashling_granted_evoke_option(selected_option)` and call this validator instead.
    """
    if not is_ashling_granted_evoke_option(selected_option):
        return False
    marker = selected_option.get(EVOKE_PAYMENT_FIELD)
    if not validate_evoke_payment_marker(marker) or marker["schema_version"] != 2:
        raise GameRuleError("The Ashling Evoke payment marker is malformed")
    if selected_option.get("id") != GRANTED_EVOKE_OPTION_ID:
        raise GameRuleError("The Ashling Evoke option id does not match contract")
    price = selected_option.get("requirements")
    if (not isinstance(price, Mapping) or price != GRANTED_EVOKE_REQUIREMENTS
            or type(price["GENERIC"]) is not int):
        raise GameRuleError("The Ashling Evoke cost requirements do not match {4}")
    source_ref = selected_option.get(GRANTED_EVOKE_SOURCE_FIELD)
    if type(source_ref) is not str or not source_ref:
        raise GameRuleError("The Ashling Evoke grant source is missing")
    eligible = eligible_for_ashling_evoke(host, seat, origin=origin, type_line=type_line)
    if not any(str(card.ref) == source_ref for card in eligible):
        raise GameRuleError("Ashling, the Limitless no longer grants evoke {4} for this spell")
    return True


def should_trigger_ashling_sacrifice(
    host: Any,
    *,
    source_card: Any,
    sacrificed_card: Any,
    sacrificed_controller: str,
    cause: str,
) -> bool:
    """Return True if Ashling's sacrifice trigger fires for this event."""
    if source_card is None or sacrificed_card is None:
        return False
    if getattr(source_card, "zone", None) != "battlefield" or getattr(source_card, "phased_out", False):
        return False
    if cause != "sacrifice":
        return False
    if getattr(sacrificed_card, "is_token", False):
        return False
    if sacrificed_controller != getattr(source_card, "controller", None):
        return False
    _, subtypes, _ = split_host_type_parts(host, effective_type_line(host, sacrificed_card))
    return "elemental" in subtypes


def build_ashling_token_copy_plan(
    host: Any,
    *,
    source_card: Any,
    sacrificed_card: Any,
) -> AshlingTokenCopyPlan:
    controller = str(getattr(source_card, "controller", ""))
    copied_name = effective_card_name(host, sacrificed_card)
    return AshlingTokenCopyPlan(
        controller=controller,
        source_ref=str(getattr(source_card, "ref", "")),
        copied_object_id=str(getattr(sacrificed_card, "object_id", "")),
        copied_name=copied_name,
        gains_haste_until_eot=True,
        delayed_end_step_sacrifice_unless_cost=END_STEP_PAYMENT_COST_TEXT,
        delayed_end_step_owner=controller,
    )


def apply_ashling_end_step_sacrifice_or_pay(
    *,
    token_card: Any,
    accept_pay: bool,
    mana_paid: Mapping[str, int] | None = None,
    sacrifice_fn: Any = None,
) -> str:
    """Resolve Ashling's delayed end-step trigger: pay {W}{U}{B}{R}{G} or sacrifice the token."""
    if accept_pay:
        paid = dict(mana_paid or {})
        for color, needed in END_STEP_PAYMENT_REQUIREMENTS.items():
            if int(paid.get(color, 0)) < needed:
                raise GameRuleError(
                    f"Insufficient mana to pay {END_STEP_PAYMENT_COST_TEXT} for Ashling token"
                )
        return "kept"
    if callable(sacrifice_fn) and token_card is not None:
        sacrifice_fn(token_card)
    return "sacrificed"


def apply_ashling_token_copy_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = TOKEN_COPY_OPERATION,
    reason: str = "Ashling, the Limitless token copy",
) -> dict[str, Any]:
    """Execute ``create_token_copy_with_haste_and_delayed_sac_unless_pay``.

    Intended 3-line hook in ``quorune/effect_runtime/objects_stack_and_tokens.py``
    inside ``HANDLERS`` (which ``execute_intent_plan`` routes ``objects-stack-and-tokens.v1``
    ``DomainEffectIntent``s to without touching ``quorune/engine.py``):
        from ..rules.ashling_the_limitless import ASHLING_EFFECT_HANDLERS
        HANDLERS.update(ASHLING_EFFECT_HANDLERS)
    """
    from ..token_creation import create_tokens
    from ..token_creation_identity import token_copy_snapshot

    validate_effect_operation_and_actor(
        effect,
        actor=actor,
        operation=operation,
        expected_operation=TOKEN_COPY_OPERATION,
        operation_error=f"Unsupported Ashling operation {operation!r}",
        controller_error="Ashling token copy controller does not match actor",
    )

    if COPY_TRIGGER_MARKER_FIELD in effect:
        from ..replacement.immutable import thaw_value

        item = host.state.stack[-1] if host.state.stack else None
        if (item is None or item.kind != "triggered_ability" or item.controller != actor
                or item.context.get("event") != "permanent.sacrificed"
                or item.context.get("currently_resolving") is not True
                or item.context.get("token") is not False or item.context.get("controller") != actor
                or "elemental" not in item.context.get("subtypes", ())):
            raise GameRuleError("Expected the resolving nontoken Elemental sacrifice trigger")
        snapshot = thaw_value(item.context.get("copiable_snapshot"))
        copied_ref = item.context.get("card")
        if not isinstance(snapshot, dict) or not copied_ref:
            raise GameRuleError("Missing pre-sacrifice copiable values")
        copy_source_zone = "battlefield"
    else:
        # Direct effect callers supply the object explicitly.
        copied_object_id = effect.get("copied_object_id")
        copied_ref = effect.get("copied_ref")
        sacrificed_card = None
        if isinstance(copied_object_id, str) and copied_object_id:
            sacrificed_card = host.state.cards.get(copied_object_id)
        elif isinstance(copied_ref, str) and copied_ref:
            sacrificed_card = next((c for c in host.state.cards.values() if c.ref == copied_ref), None)
        if sacrificed_card is None or sacrificed_card.is_token:
            raise GameRuleError("Ashling token copy requires a sacrificed nontoken Elemental")
        copied_ref = sacrificed_card.ref
        copy_source_zone = sacrificed_card.zone
        snapshot = token_copy_snapshot(host, sacrificed_card)
    created_refs = create_tokens(
        host,
        actor,
        name="",
        quantity=1,
        copy_of=copied_ref,
        copy_source_zone=copy_source_zone,
        copy_snapshot=snapshot,
        temporary_keywords=("Haste",),
        reason=reason,
    )
    delayed_trigger_ids: list[str] = []
    tokens_by_ref = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield"}
    tokens = [tokens_by_ref[ref] for ref in created_refs if ref in tokens_by_ref]
    if tokens:
        from ..trigger_processing import schedule_delayed_trigger

        token_name = tokens[0].printed_name
        subject = token_name if len(tokens) == 1 else f"{len(tokens)} {token_name} tokens"
        label = f"{ASHLING_NAME} \u2014 sacrifice {subject} unless you pay {END_STEP_PAYMENT_COST_TEXT}"
        instruction = {
            "op": END_STEP_PAYMENT_OPERATION,
            "schema_version": 3,
            "player": actor,
            "token_name": token_name,
            "tokens": [
                {"ref": token.ref, "identity": token.logical_object_id} for token in tokens
            ],
            "pay_cost": END_STEP_PAYMENT_COST_TEXT,
            "cost": dict(END_STEP_PAYMENT_REQUIREMENTS),
        }
        delayed = schedule_delayed_trigger(
            host, controller=actor, label=label, event_kind="step.begin",
            condition={"step": "end_step", "player": actor},
            stack_template={"label": label, "context": {"dynamic_effects": [instruction]}},
            once=True, referred_object_ids=[token.object_id for token in tokens],
        )
        delayed_trigger_ids.append(delayed.trigger_id)
    return {
        "created_refs": list(created_refs),
        "delayed_trigger_ids": delayed_trigger_ids,
        "haste_until_end_of_turn": True,
        "pay_cost": END_STEP_PAYMENT_COST_TEXT,
    }


ASHLING_EFFECT_HANDLERS: dict[str, Any] = {
    TOKEN_COPY_OPERATION: apply_ashling_token_copy_effect,
}
