"""Neutral owner for combat-damage triggers that remove that many time counters from a chosen suspended card.

CR 122.1, 122.6, 603.2, 608.2d, 702.62b:
- Triggered ability form:
  "Whenever <source> deals combat damage to a player, choose a suspended card
  you own and remove that many time counters from it."
- Does NOT target; the suspended card is chosen at resolution (CR 608.2d).
- If the controller owns 0 suspended cards (or damage amount is 0), resolves as
  a clean no-op.
- If the controller owns 1 suspended card, removes up to ``damage_amount`` time
  counters automatically.
- If the controller owns 2+ suspended cards, offers a public ``ScalarChoice`` so
  the controller selects which suspended card loses time counters.
- Routes removals through canonical ``plan_counter_removal_effect`` /
  ``commit_counter_removal_effect`` so Suspend's last-time-counter cast trigger
  and exile time-counter-removed triggers dispatch automatically.
- Reuses strictly existing trusted capabilities (0 new capabilities).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.counter_permissions import removal_prohibited
from .suspend_external import is_suspended_card


OPERATION = "combat_damage_remove_time_counters"
MECHANIC = "combat-damage-remove-time-counters"
TEMPLATE_ID = "combat-damage-remove-time-counters-v1"
VERSION = 1

ACTIVE_ZONE = "battlefield"
EVENT = "damage.dealt"
EVENT_CODE = "counter.combat_damage_remove_time_counters"
CHOICE_FIELD = "suspended_card"
BOUND_CARD_FIELD = "chosen_suspended_card"
AMOUNT_FIELD = "damage_amount"
REASON_FIELD = "reason"

DEPENDENCIES: tuple[str, ...] = (
    "counter.removal.fixed_effect",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-122-counters",
    "cr-603-handling-triggered-abilities",
    "cr-702-62-suspend",
    MECHANIC,
)

_UNBOUND_KEYS = frozenset({"op", "schema_version", "source", "amount"})
_BOUND_OPTIONAL_KEYS = frozenset({BOUND_CARD_FIELD, REASON_FIELD})
_CONTINUATION_KEYS = frozenset(
    {
        "op",
        "schema_version",
        "source",
        "amount",
        "_choice_actor",
        "_reason",
        "_candidate_refs",
    }
)


def combat_damage_remove_time_counters_condition() -> dict[str, Any]:
    """Return the normalized combat-damage-to-player trigger condition."""
    return {
        "source": "self",
        "combat_only": True,
        "recipient_kind": "player",
        "positive_amount": True,
    }


def combat_damage_remove_time_counters_effect(
    *,
    source: str = "$source",
    amount: str = "$event.amount",
) -> dict[str, Any]:
    """Construct the closed unbound instruction."""
    if type(source) is not str or not source:
        raise ValueError("Source reference must be a nonempty string")
    if type(amount) is not str or not amount:
        raise ValueError("Amount reference must be a nonempty string")
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "source": source,
        "amount": amount,
    }


def decode_combat_damage_remove_time_counters(
    effect: Mapping[str, Any],
    *,
    bound: bool = False,
) -> dict[str, Any]:
    """Strictly validate an unbound or bound instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("combat_damage_remove_time_counters effect must be a mapping")
    allowed = _UNBOUND_KEYS | _BOUND_OPTIONAL_KEYS if bound else _UNBOUND_KEYS
    unknown = sorted(set(effect) - allowed)
    missing = sorted(_UNBOUND_KEYS - set(effect))
    if unknown or missing:
        raise ValueError("combat_damage_remove_time_counters effect fields are malformed")
    if (
        effect["op"] != OPERATION
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != VERSION
    ):
        raise ValueError("combat_damage_remove_time_counters requires its closed instruction")
    source = effect["source"]
    amount = effect["amount"]
    if not bound:
        if source != "$source" or amount != "$event.amount":
            raise ValueError("Unbound instruction requires '$source' and '$event.amount'")
        return {"source": source, "amount": amount, BOUND_CARD_FIELD: None}
    if type(source) is not str or not source or source.startswith("$"):
        raise ValueError("Bound instruction requires a resolved source reference")
    if type(amount) is not int or amount < 0:
        raise ValueError("Bound instruction requires a nonnegative integer amount")
    chosen = effect.get(BOUND_CARD_FIELD)
    if chosen is not None and (type(chosen) is not str or not chosen or chosen.startswith("$")):
        raise ValueError("Bound chosen suspended card must be a resolved ref or None")
    return {"source": source, "amount": amount, BOUND_CARD_FIELD: chosen}


def combat_damage_remove_time_counters_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    del cost_schema
    if target_schema is not None:
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    if not set(CORE_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    try:
        decode_combat_damage_remove_time_counters(effects[0], bound=False)
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def combat_damage_remove_time_counters_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a matching program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    has_op = any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects)
    if not has_op:
        return ()
    if getattr(program, "handlers", ()):
        raise ValueError("combat_damage_remove_time_counters rejects attached handlers")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = combat_damage_remove_time_counters_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
    )
    if not required:
        raise ValueError("combat_damage_remove_time_counters program has invalid shape")
    return required


def owned_suspended_cards(host: Any, owner: str) -> tuple[Any, ...]:
    """Return sorted face-up exiled suspended cards owned by ``owner``."""
    cards = [
        card
        for card in host.state.cards.values()
        if card.zone == "exile"
        and card.owner == owner
        and card.object_kind == "card"
        and not card.face_down
        and is_suspended_card(host, card)
    ]
    cards.sort(key=lambda c: c.ref)
    return tuple(cards)


def _find_owned_suspended(host: Any, owner: str, ref: str) -> Any | None:
    for card in owned_suspended_cards(host, owner):
        if card.ref == ref:
            return card
    return None


def resolve_combat_damage_remove_time_counters(
    host: Any,
    *,
    actor: str,
    source_ref: str | None,
    amount: int,
    chosen_suspended_card: str | None,
    reason: str = OPERATION,
) -> dict[str, Any]:
    """Remove up to ``amount`` time counters from the chosen owned suspended card."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if type(amount) is not int or amount < 0:
        raise GameRuleError("Damage amount must be a nonnegative integer")
    if type(reason) is not str or not reason:
        raise GameRuleError("Reason must be a nonempty string")

    if chosen_suspended_card is None or amount == 0:
        out = {
            "target": chosen_suspended_card,
            "requested": amount,
            "removed": 0,
            "noop": True,
            "skipped_prohibited": False,
            "source_ref": source_ref,
        }
        host._log(actor, EVENT_CODE, f"{actor} removed no time counters (none eligible).", out, importance=1)
        return out

    card = _find_owned_suspended(host, actor, chosen_suspended_card)
    if card is None:
        raise GameRuleError(
            f"{chosen_suspended_card!r} is not a suspended card owned by {actor!r}"
        )

    if removal_prohibited(host, card, "time"):
        out = {
            "target": card.ref,
            "requested": amount,
            "removed": 0,
            "noop": False,
            "skipped_prohibited": True,
            "source_ref": source_ref,
        }
        host._log(
            actor,
            EVENT_CODE,
            f"{actor} could not remove time counters from {card.ref} (prohibited).",
            out,
            importance=1,
        )
        return out

    try:
        plan = plan_counter_removal_effect(
            host,
            CounterRemoval(
                object_id=card.object_id,
                counter_name="time",
                amount=amount,
                expected_zone="exile",
                expected_logical_object_id=card.logical_object_id,
            ),
        )
        result = commit_counter_removal_effect(host, plan, actor=actor)
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc

    removed = int(result.removed)
    out = {
        "target": card.ref,
        "requested": amount,
        "removed": removed,
        "noop": False,
        "skipped_prohibited": False,
        "source_ref": source_ref,
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} removed {removed} time counter(s) from {card.ref}.",
        out,
        importance=2 if removed > 0 else 1,
        changed_objects=(card.object_id,) if removed > 0 else (),
    )
    return out


def _auto_intent(
    *,
    actor: str,
    source_ref: str,
    amount: int,
    chosen_ref: str | None,
    reason: str,
    auto_reason: str,
) -> Any:
    from ..semantic_choices.model import automatic_preparation
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    return automatic_preparation(
        reason=auto_reason,
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect={
                "op": OPERATION,
                "schema_version": VERSION,
                "source": source_ref,
                "amount": amount,
                BOUND_CARD_FIELD: chosen_ref,
            },
            reason=reason,
        ),
    )


def bind_combat_damage_remove_time_counters(
    host: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind ``$event.amount`` from the live ``damage.dealt`` trigger context."""
    del host
    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        return dict(effect)
    if type(effect.get("amount")) is int:
        return dict(effect)
    context = getattr(item, "context", None) or {}
    raw_amount = context.get("amount", context.get("event_amount", 0))
    if isinstance(raw_amount, bool) or type(raw_amount) is not int or raw_amount < 0:
        raise GameRuleError("Combat-damage time-counter removal requires a nonnegative integer amount")
    return {**dict(effect), "amount": raw_amount}


def prepare_combat_damage_remove_time_counters(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Offer a suspended-card choice when the controller owns 2+ suspended cards."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        requested_preparation,
    )

    try:
        decoded = decode_combat_damage_remove_time_counters(effect, bound=True)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    reason = effect.get(REASON_FIELD) or getattr(context, "stack_label", None) or OPERATION
    source_ref = decoded["source"]
    amount = decoded["amount"]
    preselected = decoded[BOUND_CARD_FIELD]

    candidates = owned_suspended_cards(host, context.actor)
    if amount == 0 or not candidates:
        return _auto_intent(
            actor=context.actor,
            source_ref=source_ref,
            amount=amount,
            chosen_ref=None,
            reason=reason,
            auto_reason="no eligible suspended card or zero combat damage",
        )
    if preselected is not None:
        if all(card.ref != preselected for card in candidates):
            raise SemanticChoiceError(f"Preselected card {preselected!r} is not suspended and owned")
        return _auto_intent(
            actor=context.actor,
            source_ref=source_ref,
            amount=amount,
            chosen_ref=preselected,
            reason=reason,
            auto_reason="suspended card already chosen",
        )
    if len(candidates) == 1:
        return _auto_intent(
            actor=context.actor,
            source_ref=source_ref,
            amount=amount,
            chosen_ref=candidates[0].ref,
            reason=reason,
            auto_reason="only one owned suspended card",
        )

    candidate_refs = tuple(card.ref for card in candidates)
    continuation = FrozenMap(
        {
            "op": OPERATION,
            "schema_version": VERSION,
            "source": source_ref,
            "amount": amount,
            "_choice_actor": context.actor,
            "_reason": reason,
            "_candidate_refs": candidate_refs,
        }
    )
    return requested_preparation(
        prompt=f"Choose a suspended card you own to remove {amount} time counter(s) from.",
        choice=ScalarChoice(field_name=CHOICE_FIELD, legal_values=candidate_refs),
        public_context=FrozenMap(
            {
                "operation": OPERATION,
                "amount": amount,
                "candidate_refs": list(candidate_refs),
            }
        ),
        continuation_effect=continuation,
    )


def complete_combat_damage_remove_time_counters(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the controller's chosen suspended card and return its domain intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Response must be a mapping")
    eff = continuation.effect
    if set(eff) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Continuation state is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("Actor is no longer active")
    if set(response) - {"action_id", "action", "choice_schema"} != {CHOICE_FIELD}:
        raise SemanticChoiceError(f"Response must contain only {CHOICE_FIELD!r}")
    chosen = response[CHOICE_FIELD]
    if type(chosen) is not str or chosen not in tuple(eff["_candidate_refs"]):
        raise SemanticChoiceError("Chosen suspended card is not among snapshotted candidates")
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect={
                "op": OPERATION,
                "schema_version": VERSION,
                "source": eff["source"],
                "amount": eff["amount"],
                BOUND_CARD_FIELD: chosen,
            },
            reason=eff["_reason"],
        )
    )


@dataclass(frozen=True, slots=True)
class CombatDamageRemoveTimeCountersChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.counter.combat-damage-remove-time-counters.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = (
        "CR 122.1",
        "CR 122.6",
        "CR 603.2",
        "CR 608.2d",
        "CR 702.62b",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = tuple(sorted(_CONTINUATION_KEYS))
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "amount",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "resolve_combat_damage_remove_time_counters",
    )
    replay_fixture: str = "combat-damage-remove-time-counters"
    test_modules: tuple[str, ...] = ("tests.test_suspend_time_counter_actions_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_combat_damage_remove_time_counters(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_combat_damage_remove_time_counters(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("Handler requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("Handler requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


__all__ = [
    "ACTIVE_ZONE",
    "AMOUNT_FIELD",
    "BOUND_CARD_FIELD",
    "CHOICE_FIELD",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "EVENT_CODE",
    "MECHANIC",
    "OPERATION",
    "REASON_FIELD",
    "TEMPLATE_ID",
    "VERSION",
    "CombatDamageRemoveTimeCountersChoiceHandler",
    "combat_damage_remove_time_counters_condition",
    "combat_damage_remove_time_counters_effect",
    "combat_damage_remove_time_counters_node_capabilities",
    "combat_damage_remove_time_counters_runtime_dependencies",
    "complete_combat_damage_remove_time_counters",
    "decode_combat_damage_remove_time_counters",
    "owned_suspended_cards",
    "prepare_combat_damage_remove_time_counters",
    "resolve_combat_damage_remove_time_counters",
]
